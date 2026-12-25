"""Executable checks for the embedded senders and the Next text-sender fixture.

``assembled_lain_frame`` runs the assembled argument, CRC, and header routines
and returns the complete bytes a successful sender emits after ESP-AT framing.
It is intentionally reusable by the PC receiver's loopback integration tests.
"""

import re
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER.parent / "client"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bridgezx.crc import crc16_ccitt_bytes
from bridgezx.protocol import lain_data_header
from z80_control import Cpu


class SenderCpu(Cpu):
    def __init__(self, next_uart=False, *, embedded=False, mode="send", extra_sections=()):
        # Classic sends only from BRZX.BIN; the text sender is the Next fixture.
        embedded = embedded or not next_uart
        if embedded:
            target = "next/brzxn" if next_uart else "brzx"
        else:
            target = "next/brzxns"
        stem = SERVER / "build" / target
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                stem.with_name(stem.name + "-audit.sym").read_text(),
                re.M,
            )
        }
        self.mem = bytearray(65536)
        binary = (stem.with_suffix(".bin") if embedded else stem).read_bytes()
        if embedded:
            from pack_container import load_container_into_mem
            load_container_into_mem(self.mem, binary, mode=mode, extra_ids=tuple(extra_sections))
        else:
            origin = 0x2000
            self.mem[origin : origin + len(binary)] = binary
            end = self.symbols["Sender.sender_end"]
            self.mem[origin + len(binary):end] = b"\xa5" * (end - origin - len(binary))
        self.embedded = embedded
        self.r = [0] * 8
        self.alt = [0] * 6
        self.ix = 0x1234
        self.iy = 0x5678
        self.f = 0
        self.sp = 0xFB00
        self.pc = 0
        self.hooks = {}
        self.input = lambda port: 0xFF
        self.output = lambda port, value: None
        self.steps = 0
        self.esx_file = b""
        self.esx_files = None
        self.esx_stat_size = None  # F_STAT's size when it differs from the file
        self.esx_pos = 0
        self.esx_dir_entries = []
        self.esx_directories = set()
        self.next_uart = next_uart
        self.esx_dir_cursors = {}  # open directory handle -> next entry
        self.esx_dir_lists = {}
        self.esx_dir_opened = []
        self.esx_dir_mode = None
        self.esx_drive = 0x40  # hd0
        self.esx_closed = []
        self.esx_calls = []
        self.printed = bytearray()
        # Classic waits poll the UART until the IM2 frame tick moves; here a
        # frame passes every POLLS_PER_FRAME turns of that polling loop.
        self.wait_loop = None if next_uart else self.addr("read_byte.frame")
        self.wait_polls = 0
        if next_uart and embedded:
            # Exercise the real Far trampoline and selector code from the installed pair.
            # Drawing is modeled separately, so graphics entries return immediately.
            off = self.symbols["L2_DRV_FILE_OFFSET"]
            size = self.symbols["L2_DRIVER_SIZE"]
            driver = bytearray(stem.read_bytes()[off : off + size])
            for entry in range(self.symbols["L2E_INIT"], self.symbols["L2E_SPLIT_SELECTION"], 3):
                driver[entry] = 0xC9
            self.driver_page = driver.ljust(0x2000, b"\0")
            self.slot2 = self.symbols["L2_DRV_MMU2"]
            self.write("L2.page", 42)

    def nextreg(self, reg, value):
        if reg == 0x52 and hasattr(self, "driver_page") and self.slot2 != value:
            assert value in (42, self.symbols["L2_DRV_MMU2"])
            self.driver_page, self.mem[0x4000:0x6000] = self.mem[0x4000:0x6000], self.driver_page
            self.slot2 = value

    # ZX-Uno UART registers behind #FC3B (select) and #FD3B (value). The
    # Classic file loop writes them directly; each accepted byte reaches the
    # Uart.write hook, so every scripted ESP sees one ordered byte stream.
    # The status reads idle: replies arrive through the hooked Uart.uartRead.
    # The Next file loop does the same through #133B: status in, data out.
    zxuno_reg = 0
    _keyboard_in = staticmethod(lambda port: 0xFF)
    _other_out = staticmethod(lambda port, value: None)

    @property
    def input(self):
        return self._port_in

    @input.setter
    def input(self, action):
        self._keyboard_in = action

    @property
    def output(self):
        return self._port_out

    @output.setter
    def output(self, action):
        self._other_out = action

    uart_status = 0x00

    def _port_in(self, port):
        if port == 0x133B if self.next_uart else port == 0xFD3B and self.zxuno_reg == 0xC7:
            self.status_reads += 1
            return self.uart_status
        return self._keyboard_in(port)

    status_reads = 0

    def _port_out(self, port, value):
        if port == 0xFC3B:
            self.zxuno_reg = value
        elif port == 0x133B if self.next_uart else port == 0xFD3B and self.zxuno_reg == 0xC6:
            action = self.hooks.get(self.addr("Uart.write"))
            if action is not None:
                saved = self.r[:], self.f
                self.r[7] = value
                action(self)
                self.r[:], self.f = saved
        else:
            self._other_out(port, value)

    def frame(self):
        ticks = self.addr("Wifi.IM2_TICKS")
        value = int.from_bytes(self.mem[ticks : ticks + 4], "little") + 1
        self.mem[ticks : ticks + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    def esx_listing(self, path):
        """Entries of folder ``path``, or None. A dict lists each folder; a
        list serves every folder in esx_directories, and a folder it lists
        without a listing of its own opens empty."""
        if isinstance(self.esx_dir_entries, dict):
            return self.esx_dir_entries.get(path)
        if path in self.esx_directories:
            return self.esx_dir_entries
        parent, _, leaf = path.rpartition("/")
        if parent in self.esx_directories and any(
            attrs & 0x10 and name == leaf for attrs, name in self.esx_dir_entries
        ):
            return []
        return None

    def addr(self, name):
        # The combined Classic binary also has loader start/handle labels.
        if "." not in name and "Sender." + name in self.symbols:
            return self.symbols["Sender." + name]
        if name in self.symbols:
            return self.symbols[name]
        return self.symbols["Sender." + name]

    POLLS_PER_FRAME = 4

    def step(self):
        if self.pc == self.wait_loop:
            self.wait_polls += 1
            if self.wait_polls == self.POLLS_PER_FRAME:
                self.wait_polls = 0
                self.frame()
        prefix = self.mem[self.pc]
        indexed = self.mem[(self.pc + 1) & 0xFFFF] if prefix in (0xDD, 0xFD) else None
        if prefix == 0xDD and indexed in (0x23, 0x7E):
            self.steps += 1
            self.pc += 2
            if indexed == 0x23:
                self.ix = (self.ix + 1) & 0xFFFF
            else:
                displacement = self.fetch()
                if displacement >= 128:
                    displacement -= 256
                self.r[7] = self.mem[(self.ix + displacement) & 0xFFFF]
            return
        if prefix in (0xDD, 0xFD) and indexed in (0x21, 0x22, 0x2A, 0xE1, 0xE5):
            self.steps += 1
            register = "ix" if prefix == 0xDD else "iy"
            if indexed == 0xE5:
                self.push(getattr(self, register))
                self.pc = (self.pc + 2) & 0xFFFF
                return
            if indexed == 0xE1:
                setattr(self, register, self.pop())
                self.pc = (self.pc + 2) & 0xFFFF
                return
            address = (
                self.mem[(self.pc + 2) & 0xFFFF] | self.mem[(self.pc + 3) & 0xFFFF] << 8
            )
            if indexed == 0x21:
                setattr(self, register, address)
            elif indexed == 0x2A:
                setattr(
                    self,
                    register,
                    int.from_bytes(self.mem[address : address + 2], "little"),
                )
            else:
                self.mem[address : address + 2] = getattr(self, register).to_bytes(
                    2, "little"
                )
            self.pc = (self.pc + 4) & 0xFFFF
            return
        if prefix in (0xFB, 0xF3):  # EI/DI; interrupt timing is outside this runner.
            self.steps += 1
            self.pc = (self.pc + 1) & 0xFFFF
            return
        if prefix == 0xDB:  # IN A,(n), used only by the BREAK keyboard poll here.
            self.steps += 1
            low = self.mem[(self.pc + 1) & 0xFFFF]
            self.r[7] = self.input(self.r[7] << 8 | low)
            self.pc = (self.pc + 2) & 0xFFFF
            return
        if prefix == 0x76:  # HALT: one scripted frame elapses immediately.
            self.steps += 1
            self.pc = (self.pc + 1) & 0xFFFF
            return
        if prefix == 0xCF:  # RST #08 followed by the esxDOS function byte.
            self.steps += 1
            call = self.mem[(self.pc + 1) & 0xFFFF]
            self.pc = (self.pc + 2) & 0xFFFF
            self.esx_calls.append(call)
            if call == 0xAC:  # F_STAT: metadata buffer is passed in DE.
                address = self.ix if self.embedded else self.pair(2)
                path = (
                    bytes(self.mem[address:])
                    .split(b"\0", 1)[0]
                    .decode("latin1")
                    .replace("\\", "/")
                )
                directory = self.esx_listing(path.rstrip("/")) is not None
                if directory and self.next_uart:
                    self.r[7] = (
                        7  # NextZXOS F_STAT opens files; directories are EINVAL.
                    )
                    self.f = 1
                    return
                if (
                    not directory
                    and self.esx_files is not None
                    and path not in self.esx_files
                ):
                    self.r[7] = 5  # ENOENT
                    self.f = 1
                    return
                address = self.pair(1)
                size = (
                    len(self.esx_files[path])
                    if self.esx_files is not None and not directory
                    else len(self.esx_file)
                )
                if self.esx_stat_size is not None:
                    size = self.esx_stat_size
                self.mem[address : address + 11] = (
                    bytes((42, 0x81, 0x10 if directory else 0))
                    + bytes(4)
                    + size.to_bytes(4, "little")
                )
                self.f = 0
            elif call == 0x9A:  # F_OPEN
                if self.esx_files is not None:
                    address = self.ix if self.embedded else self.pair(2)
                    path = (
                        bytes(self.mem[address:])
                        .split(b"\0", 1)[0]
                        .decode("latin1")
                        .replace("\\", "/")
                    )
                    error = getattr(self, "esx_open_errors", {}).get(path)
                    if error:
                        self.r[7], self.f = error, 1
                        return
                    if self.r[0] & 0x02:  # FA_WRITE: create or truncate
                        self.esx_files[path] = b""
                        self.esx_write_path = path
                    if path not in self.esx_files:
                        self.r[7] = 5  # ENOENT
                        self.f = 1
                        return
                    self.esx_file = self.esx_files[path]
                    self.esx_pos = 0
                self.r[7] = 3
                self.f = 0
            elif call == 0x9E:  # F_WRITE
                count = getattr(self, "esx_write_count", self.pair(0))
                address = self.ix if self.embedded else self.pair(2)
                self.esx_files[self.esx_write_path] += bytes(
                    self.mem[address : address + count]
                )
                self.pair(0, count)
                self.f = int(getattr(self, "esx_write_error", False))
            elif call == 0x9D:  # F_READ
                count = self.pair(0)
                chunk = self.esx_file[self.esx_pos : self.esx_pos + count]
                # Dot-command hooks use HL; IX is the API for code above #3FFF.
                address = self.ix if self.embedded else self.pair(2)
                for offset, value in enumerate(chunk):
                    self.mem[(address + offset) & 0xFFFF] = value
                self.esx_pos += len(chunk)
                self.pair(0, len(chunk))
                self.f = 0
            elif call == 0x9F:  # F_SEEK (SEEK_SET: L=0 for dot, IXL=0 for main RAM)
                mode = (self.ix & 0xFF) if self.embedded else self.r[5]
                if mode != 0 or self.r[5] != 0:
                    raise AssertionError("F_SEEK did not pass SEEK_SET (0)")
                self.esx_pos = (self.pair(0) << 16) | self.pair(1)
                self.f = 0
            elif call == 0x9B:  # F_CLOSE
                self.esx_closed.append(self.r[7])
                self.esx_dir_cursors.pop(self.r[7], None)
                self.esx_dir_lists.pop(self.r[7], None)
                self.f = int(len(self.esx_closed) == getattr(self, "esx_close_error_at", None))
            elif call in (0xAD, 0xB0):  # F_UNLINK / F_RENAME, no replacement
                address = self.ix if self.embedded else self.pair(2)
                path = bytes(self.mem[address:]).split(b"\0", 1)[0].decode("latin1")
                self.f = 1
                if call == 0xAD:
                    if path in self.esx_files:
                        del self.esx_files[path]
                        self.f = 0
                else:
                    dest = bytes(self.mem[self.pair(1):]).split(b"\0", 1)[0].decode("latin1")
                    if (path in self.esx_files and dest not in self.esx_files
                            and (path, dest) not in getattr(self, "esx_rename_fail", ())):
                        self.esx_files[dest] = self.esx_files.pop(path)
                        self.f = 0
            elif call == 0xA3:  # F_OPENDIR
                address = self.ix if self.embedded else self.pair(2)
                path = (
                    bytes(self.mem[address:])
                    .split(b"\0", 1)[0]
                    .decode("latin1")
                    .replace("\\", "/")
                    .rstrip("/")
                )
                entries = self.esx_listing(path)
                if entries is None:
                    self.f = 1
                    return
                self.esx_dir_mode = self.r[0]
                handle = next(h for h in range(4, 256) if h not in self.esx_dir_cursors)
                self.esx_dir_cursors[handle] = 0
                self.esx_dir_lists[handle] = entries
                self.esx_dir_opened.append(bytes(self.mem[address:]).split(b"\0", 1)[0])
                self.r[7] = handle
                self.f = 0
            elif call == 0xA4:  # F_READDIR, one cursor per open handle
                handle = self.r[7]
                position = self.esx_dir_cursors.setdefault(handle, 0)
                entries = self.esx_dir_lists.get(handle, self.esx_dir_entries)
                if position >= len(entries):
                    self.r[7] = 0
                    self.f = 0
                    return
                attrs, name = entries[position]
                self.esx_dir_cursors[handle] = position + 1
                entry = bytes((attrs,)) + name.encode("latin1") + b"\0" + bytes(8)
                address = self.ix if self.embedded else self.pair(2)
                self.mem[address : address + len(entry)] = entry
                self.r[7] = 1
                self.f = 0
            elif call == 0x89:  # M_GETSETDRV: 0 reads, anything else sets
                self.esx_drive = self.r[7] = self.r[7] or self.esx_drive
                self.f = 0
            else:
                raise AssertionError(f"unexpected esxDOS call {call:02x}")
            return
        if prefix == 0xD7:  # RST #10 ROM print
            if 0x2000 <= self.sp < 0x4000:
                raise AssertionError("RST #10 cannot use a stack in dot-command RAM")
            self.steps += 1
            self.printed.append(self.r[7])
            self.pc = (self.pc + 1) & 0xFFFF
            return
        super().step()


def _asciiz(cpu, name):
    start = cpu.addr(name)
    return bytes(cpu.mem[start:]).split(b"\0", 1)[0]


class ClassicLoaderCpu(SenderCpu):
    """The Classic dot entry at #2000: it copies arguments and loads BRZX.BIN."""

    def __init__(self):
        super().__init__()
        stem = SERVER / "build" / "brzx"
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                stem.with_name("brzx-loader.sym").read_text(),
                re.M,
            )
        }
        self.mem = bytearray(65536)
        binary = stem.read_bytes()
        self.mem[0x2000 : 0x2000 + len(binary)] = binary
        self.embedded = False  # dot-command esxDOS calls pass HL


def _hook_embedded_ui(cpu):
    """Replace the shared send UI with captured status text."""

    def status(c):
        c.printed.extend(bytes(c.mem[c.pair(2) :]).split(b"\0", 1)[0])

    cpu.hook("UI.SendInit")
    cpu.hook("UI.SendStatus", status)
    cpu.hook("Display.showStatus", status)
    if cpu.next_uart:
        cpu.hook("Wifi.Normalize115200")


def _parse(cpu, source_path):
    args = f'192.168.1.10 6144 "{source_path}"'.encode("ascii") + b"\0"
    cpu.mem[0x6000 : 0x6000 + len(args)] = args
    cpu.pair(2, 0x6000)
    cpu.run("parse_args")
    if cpu.f & 1:
        raise ValueError("assembled sender rejected fixture path")


def assembled_lain_frame(data, source_path="fixture.bin", *, next_uart=False):
    """Return header+payload+CRC using the actual assembled sender routines."""
    data = bytes(data)
    cpu = SenderCpu(next_uart)
    _parse(cpu, source_path)
    cpu.run("validate_leaf")
    if cpu.f & 1:
        raise ValueError("assembled sender rejected fixture file name")
    cpu.write("file_size", len(data), 4)
    cpu.write("crc_work", 0xFFFF, 2)
    if cpu.embedded:  # the queue numbers embedded frames
        cpu.write("Wifi.batch_curr", 1)
        cpu.write("Wifi.batch_total", 1)
    cpu.run("CrcInitTable")
    buffer = cpu.addr("tx_buffer")
    for offset in range(0, len(data), 2048):
        chunk = data[offset : offset + 2048]
        cpu.mem[buffer : buffer + len(chunk)] = chunk
        cpu.pair(2, buffer)
        cpu.pair(0, len(chunk))
        cpu.run("CrcUpdate")
    crc = cpu.read("crc_work", 2)
    cpu.write("file_crc", 0, 2)  # send_path: the CRC follows the data
    cpu.run("BuildHeader")
    header = bytearray(cpu.mem[buffer : buffer + 15 + cpu.read("name_len")])
    header[11] = ord("T")
    return bytes(header) + data + crc.to_bytes(2, "little")


class TestSenderExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for target, source, driver in (
            ("brzx.bin", "dot.asm", "divmmc"),
            ("next/brzxn.bin", "dot.asm", "next"),
            ("next/brzxns", "sender_next.asm", "next"),
        ):
            inputs = [
                SERVER / name
                for name in (source, "sender_core.inc", "send_endpoint.inc", "Makefile")
            ]
            inputs += [SERVER / f"drivers/{driver}.asm"]
            if target.endswith(".bin"):
                inputs += list(SERVER.glob("modules/*.asm"))
                inputs += [SERVER / name for name in ("boot.asm", "payload_layout.inc", "font64_bowl.inc")]
                inputs += [SERVER.parent / "client/bridgezx/versions.py"]
            if target == "brzx.bin":
                inputs += [SERVER / "send_selection.inc", SERVER / "send_host_store.inc"]
            if target == "next/brzxn.bin":
                inputs += [SERVER / "dot_next.asm", SERVER / "next_l2abi.inc"]
                loader = SERVER / "build/next/brzxn"
                if not loader.exists() or (SERVER / "send_selection.inc").stat().st_mtime > loader.stat().st_mtime:
                    raise AssertionError("Rebuild the Next loader with its sender selection routines")
            binary = SERVER / "build" / target
            if not binary.exists():
                raise unittest.SkipTest(
                    "Build both payloads and the Next sender fixture first"
                )
            if any(path.stat().st_mtime > binary.stat().st_mtime for path in inputs):
                raise AssertionError(
                    "Stale sender binaries: run make -C server brzx next-poc senders"
                )

    def test_complete_frames_match_python_contract(self):
        fixtures = (
            (b"", "empty.bin"),
            (b"A\0B\xff" * 517, "C:/folder/NUL payload.bin"),
            (bytes(range(256)) * 9, "dir/" + "x" * 123 + ".bin"),
        )
        for next_uart in (False, True):
            for data, path in fixtures:
                with self.subTest(next=next_uart, size=len(data), path=path):
                    leaf = path.replace("\\", "/").rsplit("/", 1)[-1]
                    frame = assembled_lain_frame(data, path, next_uart=next_uart)
                    # A file: marker FT, no CRC in the header, CRC after the data.
                    header = bytearray(lain_data_header(len(data), 0, 1, 1, leaf))
                    header[10:12] = b"FT"
                    expected = (
                        bytes(header) + data + crc16_ccitt_bytes(data).to_bytes(2, "little")
                    )
                    self.assertEqual(frame, expected)

    def test_embedded_sender_reuses_receiver_crc_code_and_state(self):
        cpu = SenderCpu(next_uart=True, embedded=True)
        for sender, receiver in (
            ("CrcInitTable", "Wifi.CrcInitTable"),
            ("CrcUpdate", "Wifi.CrcUpdateBuf"),
            ("crc_work", "Wifi.crc_cur"),
        ):
            self.assertEqual(cpu.addr(sender), cpu.addr(receiver))
        cpu.run("CrcInitTable")
        data = bytes(range(256)) * 8
        for count in (0, 1, 255, 256, 257, 2048):
            with self.subTest(count=count):
                address = cpu.addr("tx_buffer")
                cpu.mem[address : address + len(data)] = data
                cpu.write("crc_work", 0xFFFF, 2)
                cpu.pair(2, address)
                cpu.pair(0, count)
                before = cpu.pair(0), cpu.pair(1), cpu.pair(2)
                cpu.run("CrcUpdate")
                self.assertEqual(
                    cpu.read("crc_work", 2), crc16_ccitt_bytes(data[:count])
                )
                self.assertEqual((cpu.pair(0), cpu.pair(1), cpu.pair(2)), before)

    def test_argument_parser_preserves_quoted_colon_for_file_validation(self):
        for next_uart in (False, True):
            cpu = SenderCpu(next_uart)
            _parse(cpu, "C:/folder/a file.bin")
            self.assertEqual(_asciiz(cpu, "host_buf"), b"192.168.1.10")
            self.assertEqual(_asciiz(cpu, "port_buf"), b"6144")
            self.assertEqual(_asciiz(cpu, "path_buf"), b"C:/folder/a file.bin")
            cpu.run("validate_leaf")
            self.assertFalse(cpu.f & 1)
            leaf = cpu.read("leaf_ptr", 2)
            self.assertEqual(
                bytes(cpu.mem[leaf : leaf + cpu.read("name_len")]), b"a file.bin"
            )

    def test_entrypoint_preserves_argument_pointer_until_parse(self):
        for next_uart in (False, True):
            cpu = SenderCpu(next_uart)
            if cpu.embedded:
                _hook_embedded_ui(cpu)
            args = b'pc.local 6144 "C:/folder/a file.bin"\0'
            cpu.mem[0x6000 : 0x6000 + len(args)] = args
            cpu.pair(2, 0x6000)
            original_sp, original_ix, original_iy = cpu.sp, cpu.ix, cpu.iy
            stop = (
                "send_single" if cpu.embedded else "open_file"
            )  # the queue plans first
            self.assertEqual(cpu.run("start", stops=(stop,)), stop)
            self.assertEqual(_asciiz(cpu, "host_buf"), b"PC.LOCAL")
            leaf = cpu.read("leaf_ptr", 2)
            self.assertEqual(
                bytes(cpu.mem[leaf : leaf + cpu.read("name_len")]), b"a file.bin"
            )
            self.assertEqual(cpu.read("saved_sp", 2), original_sp - 2)
            self.assertEqual(cpu.read("saved_ix", 2), original_ix)
            self.assertEqual(cpu.read("saved_iy", 2), original_iy)

    def test_explicit_directory_separator_remains_supported(self):
        for path in ("dir/", "C:\\folder\\"):
            cpu = SenderCpu()
            _parse(cpu, path)
            self.assertTrue(cpu.read("directory_mode"))
            self.assertEqual(cpu.read("dir_len"), len(path))

    def test_entrypoint_detects_local_directories_before_validating_wire_leaf(self):
        for next_uart in (False, True):
            for path in (b".", b"..", b"M\xa3sica"):
                for separator in (b"", b"/", b"\\"):
                    with self.subTest(next=next_uart, path=path, separator=separator):
                        cpu = SenderCpu(next_uart, embedded=True)
                        cpu.esx_directories.add(path.decode("latin1"))
                        args = b'pc 6144 "' + path + separator + b'"\0'
                        cpu.mem[0x6000 : 0x6000 + len(args)] = args
                        cpu.pair(2, 0x6000)
                        _hook_embedded_ui(cpu)
                        written = bytearray()
                        cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
                        self.assertEqual(
                            cpu.run("start", stops=("send_directory",)),
                            "send_directory",
                        )
                        self.assertEqual(
                            cpu.esx_calls, ([0xAC] if not separator else []) + [0xA3]
                        )
                        self.assertEqual(cpu.esx_dir_mode, 0x10 if next_uart else 0)
                        self.assertEqual(
                            _asciiz(cpu, "path_buf"), path + b"/"  # one spelling for wire folders
                        )
                        self.assertEqual(written, b"")

    def test_entrypoint_rejects_unsupported_single_file_leaf_before_open_or_network(
        self,
    ):
        for next_uart in (False, True):
            # Classic opens Latin-1 leaves and sends an ASCII copy instead.
            for leaf in (
                b".",
                b"..",
                b"bad:name",
                b"trailing.",
                b"x" * 128,
                b"ctl\x1fname",
            ) + ((b"f\xa3le.bin",) if next_uart else ()):
                with self.subTest(next=next_uart, leaf=leaf):
                    cpu = SenderCpu(next_uart, embedded=True)
                    args = b'pc 6144 "dir/' + leaf + b'"\0'
                    cpu.mem[0x6000 : 0x6000 + len(args)] = args
                    cpu.pair(2, 0x6000)
                    _hook_embedded_ui(cpu)
                    written = bytearray()
                    cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
                    cpu.run("start")
                    self.assertEqual(cpu.r[7], 1)
                    self.assertEqual(cpu.esx_calls, [0xAC])
                    self.assertEqual(written, b"")
                    self.assertIn(b"Unsupported file name/path", bytes(cpu.printed))

    def test_entrypoint_rejects_unsupported_directory_entry_before_open_or_network(
        self,
    ):
        for next_uart in (False, True):
            for leaf in (
                ".",
                "..",
                "bad:name",
                "trailing.",
                "x" * 128,
                "ctl\x1fname",
            ) + (("f\xa3le.bin",) if next_uart else ()):
                with self.subTest(next=next_uart, leaf=leaf):
                    cpu = SenderCpu(next_uart, embedded=True)
                    cpu.esx_directories.add("M\xa3sica")
                    cpu.esx_dir_entries = [(0, leaf)]
                    args = b'pc 6144 "M\xa3sica"\0'
                    cpu.mem[0x6000 : 0x6000 + len(args)] = args
                    cpu.pair(2, 0x6000)
                    _hook_embedded_ui(cpu)
                    written = bytearray()
                    cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
                    cpu.run("start")
                    self.assertEqual(cpu.r[7], 1)
                    self.assertEqual(cpu.esx_calls, [0xAC, 0xA3, 0xA4, 0x9B])
                    self.assertEqual(cpu.esx_closed, [4])
                    self.assertEqual(written, b"")
                    self.assertIn(b"Unsupported file name/path", bytes(cpu.printed))

    def _parse_raw(self, cpu, args):
        cpu.mem[0x6000 : 0x6000 + len(args) + 1] = args + b"\0"
        cpu.pair(2, 0x6000)
        cpu.run("parse_args")
        return bytes(cpu.mem[cpu.read("result_msg", 2) :]).split(b"\0", 1)[0]

    def test_leaf_validation_scans_only_the_leaf_and_syntax_errors_keep_usage(self):
        # Only the wire leaf matters; a NextZXOS long directory name with an
        # accented byte is opened locally and never transmitted. Next rejects
        # a non-ASCII leaf; Classic accepts it and wire_leaf maps it later.
        for next_uart in (False, True):
            with self.subTest(next=next_uart):
                cpu = SenderCpu(next_uart)
                self._parse_raw(cpu, b'pc 6144 "M\xa3sica/file.bin"')
                self.assertFalse(cpu.f & 1)
                self.assertEqual(_asciiz(cpu, "path_buf"), b"M\xa3sica/file.bin")
                cpu.run("validate_leaf")
                self.assertFalse(cpu.f & 1)
                leaf = cpu.read("leaf_ptr", 2)
                self.assertEqual(
                    bytes(cpu.mem[leaf : leaf + cpu.read("name_len")]), b"file.bin"
                )
                for args, rejected in (
                    (b'pc 6144 "dir/f\xa3le.bin"', next_uart),
                    (b'pc 6144 "dir/f?le.bin"', next_uart),
                    (b'pc 6144 "dir/bad:name"', True),
                    (b'pc 6144 "dir/ctl\x1fname"', True),
                ):
                    cpu = SenderCpu(next_uart)
                    self._parse_raw(cpu, args)
                    self.assertFalse(cpu.f & 1, args)
                    if cpu.embedded and b"?" in args:
                        self.assertEqual(_asciiz(cpu, "selection_mask"), b"f?le.bin")
                        self.assertEqual(_asciiz(cpu, "path_buf"), b"dir/")
                    else:
                        cpu.run("validate_leaf")
                        self.assertEqual(bool(cpu.f & 1), rejected, args)
                cpu = SenderCpu(next_uart)
                message = self._parse_raw(cpu, b"pc")
                self.assertTrue(cpu.f & 1)
                # Classic may omit HOST: the last one is kept in /BIN/BRZX.CFG.
                self.assertIn(b'HOST [PORT] "FILE|DIR"' if next_uart
                              else b'[HOST [PORT]] "PATH|MASK"', message)

    def test_port_is_optional_when_the_second_token_is_the_path(self):
        cases = (
            (b'pc "file.bin"', b"6144", b"file.bin"),
            (b"pc file.bin", b"6144", b"file.bin"),
            (b"pc 7000 file.bin", b"7000", b"file.bin"),
            (b"pc 1942", b"6144", b"1942"),
            (b"pc 1942 x.bin", b"1942", b"x.bin"),
            (b"pc 65535 x.bin", b"65535", b"x.bin"),
            (b'pc 1942 "x.bin":PRINT 1', b"1942", b"x.bin"),
            (b"pc 99999 x.bin", None, None),
            (b"pc 0 x.bin", None, None),
            (b"pc 123456 x.bin", None, None),
            (b"pc", None, None),
        )
        for next_uart in (False, True):
            for args, port, path in cases:
                with self.subTest(next=next_uart, args=args):
                    cpu = SenderCpu(next_uart)
                    self._parse_raw(cpu, args)
                    self.assertEqual(bool(cpu.f & 1), port is None)
                    if port is not None:
                        self.assertEqual(_asciiz(cpu, "port_buf"), port)
                        self.assertEqual(_asciiz(cpu, "path_buf"), path)
                        self.assertEqual(cpu.read("directory_mode"), 0)

    def test_directory_path_construction_is_bounded(self):
        cpu = SenderCpu(next_uart=True)
        _parse(cpu, "x" * 249 + "/")
        cpu.esx_dir_entries = [(0, "TOOLONG.BIN")]
        cpu.write("dir_handle", 4)
        cpu.run("next_directory_file")
        self.assertTrue(cpu.f & 1)
        message = bytes(cpu.mem[cpu.read("result_msg", 2) :]).split(b"\0", 1)[0]
        self.assertIn(b"Unsupported file name/path", message)

    def test_detected_directory_cannot_overflow_path_when_adding_separator(self):
        for next_uart in (False, True):
            cpu = SenderCpu(next_uart)
            if cpu.embedded:
                _hook_embedded_ui(cpu)
            path = "x/" * 127 + "d"
            cpu.esx_directories.add(path)
            args = f'pc 6144 "{path}"'.encode("ascii") + b"\0"
            cpu.mem[0x6000 : 0x6000 + len(args)] = args
            cpu.pair(2, 0x6000)
            cpu.run("start")
            self.assertEqual(cpu.r[7], 1)
            self.assertEqual(_asciiz(cpu, "path_buf"), path.encode("ascii"))
            self.assertEqual(cpu.esx_closed, [4])
            self.assertNotIn(0x9A, cpu.esx_calls)

    def test_missing_source_does_not_open_a_directory_or_connect(self):
        for next_uart in (False, True):
            cpu = SenderCpu(next_uart)
            if cpu.embedded:
                _hook_embedded_ui(cpu)
            cpu.esx_files = {}
            args = b'pc 6144 "missing"\0'
            cpu.mem[0x6000 : 0x6000 + len(args)] = args
            cpu.pair(2, 0x6000)
            cpu.run("start")
            self.assertEqual(cpu.r[7], 1)
            self.assertEqual(cpu.esx_calls, [0xAC])
            self.assertIn(b"Open failed", bytes(cpu.printed))

    def test_next_invalid_name_requires_successful_directory_open(self):
        for next_uart in (False, True):
            for error in (5, 6, 7):
                with self.subTest(next=next_uart, error=error):
                    cpu = SenderCpu(next_uart)
                    if cpu.embedded:
                        _hook_embedded_ui(cpu)
                    args = b'pc 6144 "invalid"\0'
                    cpu.mem[0x6000 : 0x6000 + len(args)] = args
                    cpu.pair(2, 0x6000)

                    def stat_error(c):
                        c.r[7] = error
                        c.f = 1

                    cpu.hook("source_is_directory", stat_error)
                    written = bytearray()
                    cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
                    cpu.run("start")
                    self.assertEqual(cpu.r[7], 1)
                    self.assertEqual(
                        cpu.esx_calls, [0xA3] if next_uart and error == 7 else []
                    )
                    self.assertEqual(cpu.esx_closed, [])
                    self.assertEqual(written, b"")

    def test_break_stops_directory_scan_before_next_entry(self):
        cpu = SenderCpu(next_uart=True)
        cpu.write("dir_handle", 4)
        cpu.input = lambda port: 0xFE
        cpu.run("next_directory_file")
        self.assertTrue(cpu.f & 1)
        self.assertNotIn(0xA4, cpu.esx_calls)
        message = bytes(cpu.mem[cpu.read("result_msg", 2) :]).split(b"\0", 1)[0]
        self.assertIn(b"Cancelled", message)

    def test_cipsend_lengths_are_decimal_and_bounded(self):
        for next_uart, embedded, prefix in ((False, True, ""), (True, True, ""), (True, False, "AT")):
            for length in (1, 15 + 127, 2048):
                cpu = SenderCpu(next_uart=next_uart, embedded=embedded)
                cpu.write("send_len", length, 2)
                cpu.run("build_cipsend")
                self.assertEqual(
                    _asciiz(cpu, "command_buf"), f"{prefix}+CIPSEND={length}".encode()
                )
        self.assertEqual(SenderCpu().symbols["TX_BUFFER_SIZE"], 2048)

    def _feed_uart(self, cpu, payload):
        incoming = iter(payload)

        def read_byte(c):
            value = next(incoming, None)
            c.pair(0, 0xFD3B)  # both real UART backends clobber BC
            c.r[7] = value or 0
            c.f = int(value is not None)

        cpu.hook("Uart.uartRead", read_byte)

    def test_cipsend_error_reply_fails_without_waiting_for_prompt(self):
        for next_uart in (False, True):
            cpu = SenderCpu(next_uart)
            payload = b"link is not valid\r\nERROR\r\n"
            incoming = iter(payload)
            polls = []

            def read_byte(c):
                polls.append(1)
                value = next(incoming, None)
                c.pair(0, 0xFD3B)
                c.r[7] = value or 0
                c.f = int(value is not None)

            cpu.hook("Uart.uartRead", read_byte)
            cpu.hook("Uart.write", lambda c: setattr(c, "f", 0))
            cpu.pair(2, cpu.addr("tx_buffer"))
            cpu.pair(0, 16)
            cpu.run("send_block")
            self.assertTrue(cpu.f & 1)
            # No silent-timeout polling after the explicit ERROR line.
            self.assertEqual(len(polls), len(payload))

    def test_file_receipt_waits_three_times_longer_than_at_replies(self):
        for name, frames in (("wait_final_ack", 500), ("wait_receipt", 1500)):
            for next_uart in (False, True):
                cpu = SenderCpu(next_uart)
                polls = []
                cpu.hook("Uart.uartRead", lambda c: (polls.append(1), setattr(c, "f", 0)))
                cpu.run(name, limit=1_000_000)
                self.assertTrue(cpu.f & 1)
                if next_uart:  # one poll, then HALT
                    self.assertEqual(len(polls), frames, name)
                else:  # polls until the IM2 tick moves
                    self.assertEqual(cpu.read("Wifi.IM2_TICKS", 3), frames, name)
                    self.assertGreater(len(polls), 2 * frames)

    def test_pc_ack_before_send_ok_is_latched(self):
        for payload, pending in (
            (b"+IPD,2:OK+IPD,2:\r\nSEND OK\r\n", 1),
            (b"+IPD,1:E+IPD,3:R\r\nSEND OK\r\n", 2),
        ):
            cpu = SenderCpu()
            self._feed_uart(cpu, payload)
            cpu.run("wait_send_ok")
            self.assertFalse(cpu.f & 1)
            self.assertEqual(cpu.read("pending_ack"), pending)
            cpu.run("wait_final_ack")
            self.assertEqual(bool(cpu.f & 1), pending == 2)

    def test_send_ok_and_at_ok_are_not_pc_receipts(self):
        cpu = SenderCpu()
        self._feed_uart(cpu, b"SEND OK\r\nOK\r\n+IPD,1:E+IPD,3:R\r\n")
        cpu.run("wait_send_ok")
        self.assertFalse(cpu.f & 1)
        cpu.run("wait_final_ack")
        self.assertTrue(cpu.f & 1)
        self.assertEqual(cpu.read("pending_ack"), 2)

    def test_fragmented_pc_ok_after_send_ok_clears_carry(self):
        for payload in (b"+IPD,4:OK\r\n", b"+IPD,2:OK+IPD,2:\r\n"):
            cpu = SenderCpu()
            self._feed_uart(cpu, b"SEND OK\r\n" + payload)
            cpu.run("wait_send_ok")
            self.assertFalse(cpu.f & 1)
            cpu.run("wait_final_ack")
            self.assertFalse(cpu.f & 1)
            self.assertEqual(cpu.read("pending_ack"), 1)

    def test_truncated_pc_receipt_is_not_success(self):
        cpu = SenderCpu()
        incoming = iter(b"+IPD,4:OK")

        def bounded_read(c):
            value = next(incoming, None)
            c.pair(0, 0x143B)
            c.r[7] = value or 0
            c.f = int(value is not None)

        cpu.hook("read_byte", bounded_read)
        cpu.run("wait_final_ack")
        self.assertTrue(cpu.f & 1)
        self.assertEqual(cpu.read("pending_ack"), 0)

    def _hook_uart_write(self, cpu, written):
        def write_byte(c):
            written.append(c.r[7])
            c.f = 0

        cpu.hook("Uart.write", write_byte)
        if cpu.next_uart:

            def write_block(c):
                start, length = c.pair(2), c.pair(0)
                written.extend(c.mem[start : start + length])
                c.pair(2, start + length)
                c.pair(0, 0)
                c.f = 0

            cpu.hook("Uart.writeBlock", write_block)

    def test_full_entrypoint_scripts_file_uart_and_cleanup(self):
        for receipt in (b"OK", b"ER"):
            cpu = SenderCpu(next_uart=True)
            cpu.esx_file = b"A\0B\xff"
            args = b'pc.local 6144 "C:/folder/a file.bin"\0'
            cpu.mem[0x6000 : 0x6000 + len(args)] = args
            cpu.pair(2, 0x6000)
            original_sp, original_ix, original_iy = cpu.sp, cpu.ix, cpu.iy
            replies = b"".join(
                (
                    b"OK\r\n",
                    b"OK\r\n",
                    b"OK\r\n",
                    b"ERROR\r\n",
                    b"ERROR\r\n",
                    b"ERROR\r\n",
                    b"OK\r\n",
                    b"OK\r\n",
                    b"CONNECT\r\nOK\r\n",
                    b"OK\r\n>",
                    b"SEND OK\r\n",
                    b"OK\r\n>",
                    b"SEND OK\r\n",
                    b"OK\r\n>",
                    b"+IPD,2:" + receipt + b"+IPD,2:\r\nSEND OK\r\n",
                )
            )
            self._feed_uart(cpu, replies)
            written = bytearray()
            cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
            self._hook_uart_write(cpu, written)
            cpu.run("start", limit=1_000_000)

            blocks = []
            position = 0
            prefix = b"AT+CIPSEND="
            while (start := written.find(prefix, position)) >= 0:
                end = written.index(b"\r\n", start)
                length = int(written[start + len(prefix) : end])
                payload_start = end + 2
                blocks.append(bytes(written[payload_start : payload_start + length]))
                position = payload_start + length
            self.assertEqual(len(blocks), 3)  # header, data, CRC
            self.assertEqual(
                b"".join(blocks),
                assembled_lain_frame(
                    cpu.esx_file, "C:/folder/a file.bin", next_uart=True
                ),
            )
            self.assertEqual(cpu.esx_calls.count(0x9D), 2)  # one pass and its EOF check
            self.assertNotIn(0x9F, cpu.esx_calls)
            self.assertEqual(cpu.esx_calls.count(0x9B), 1)
            self.assertTrue(bytes(written).endswith(b"AT+CIPCLOSE\r\n"))
            self.assertEqual(cpu.r[7], 1 if receipt == b"ER" else 0)
            self.assertEqual(
                (cpu.sp, cpu.ix, cpu.iy), (original_sp, original_ix, original_iy)
            )
            phases = bytes(cpu.printed).split(b"\r")
            self.assertLess(phases.index(b"Checking ESP..."), phases.index(b"Connecting..."))
            self.assertLess(
                phases.index(b"Connecting..."), phases.index(b"Sending (.=64 KiB)")
            )
            result = b"Sent OK" if receipt == b"OK" else b"Receiver rejected file"
            self.assertLess(
                phases.index(b"Waiting for confirmation..."), phases.index(result)
            )

    def test_flat_directory_sends_two_files_and_skips_non_files(self):
        for separator in ("", "/", "\\"):
            with self.subTest(separator=separator):
                cpu = SenderCpu(next_uart=True)
                cpu.esx_directories.add("batch")
                second = "Long file name.bin"
                cpu.esx_dir_entries = [
                    (0x10, "SUBDIR"),
                    (0x08, "VOLUME"),
                    (0, "ONE.BIN"),
                    (0, second),
                ]
                cpu.esx_files = {
                    "batch/ONE.BIN": b"one",
                    f"batch/{second}": b"two\0bytes",
                }
                args = f'pc 6144 "batch{separator}"'.encode("ascii") + b"\0"
                cpu.mem[0x6000 : 0x6000 + len(args)] = args
                cpu.pair(2, 0x6000)

                def replies(receipt=b"OK", *, configure=True):
                    setup = (
                        (
                            b"OK\r\n",
                            b"OK\r\n",
                            b"OK\r\n",
                            b"ERROR\r\n",
                            b"ERROR\r\n",
                            b"ERROR\r\n",
                            b"OK\r\n",
                            b"OK\r\n",
                        )
                        if configure
                        else ()
                    )
                    return b"".join(
                        setup
                        + (
                            b"CONNECT\r\nOK\r\n",
                            b"OK\r\n>",
                            b"SEND OK\r\n",
                            b"OK\r\n>",
                            b"SEND OK\r\n",
                            b"OK\r\n>",
                            b"+IPD,2:" + receipt + b"+IPD,2:\r\nSEND OK\r\n",
                        )
                    )

                # The ESP is configured once per command; later files only connect.
                self._feed_uart(cpu, replies() + replies(configure=False))
                written = bytearray()
                cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
                self._hook_uart_write(cpu, written)
                cpu.run("start", limit=2_000_000)

                blocks = []
                position = 0
                prefix = b"AT+CIPSEND="
                while (start := written.find(prefix, position)) >= 0:
                    end = written.index(b"\r\n", start)
                    length = int(written[start + len(prefix) : end])
                    payload_start = end + 2
                    blocks.append(
                        bytes(written[payload_start : payload_start + length])
                    )
                    position = payload_start + length
                expected = []
                for data, path in ((b"one", "batch/ONE.BIN"), (b"two\0bytes", f"batch/{second}")):
                    frame = assembled_lain_frame(data, path, next_uart=True)
                    expected += [frame[: -len(data) - 2], data, frame[-2:]]  # header, data, CRC
                self.assertEqual(blocks, expected)
                self.assertEqual(cpu.esx_dir_mode, 0x10)
                self.assertEqual(cpu.esx_closed.count(3), 2)
                self.assertEqual(cpu.esx_closed.count(4), 1)
                self.assertEqual(bytes(written).count(b"AT+CIPSTART="), 2)
                self.assertEqual(bytes(written).count(b"AT+CIPMUX=0\r\n"), 1)
                self.assertEqual(bytes(written).count(b"AT+CIPCLOSE\r\n"), 2)
                self.assertEqual(bytes(cpu.printed).count(b"Sent OK"), 2)
                self.assertEqual(bytes(cpu.printed).count(b"Checking ESP..."), 1)
                self.assertEqual(bytes(cpu.printed).count(b"Connecting..."), 2)
                self.assertIn(b"Directory sent; subdirs skipped", bytes(cpu.printed))
                self.assertNotIn(b"SUBDIR", bytes(cpu.printed))

    def test_classic_wire_leaf_maps_every_byte_and_folds_lossy_names(self):
        upper = "AAAAAAACEEEEIIIIDNOOOOOxOUUUUYTs"
        cases = (
            (bytes(range(0x7F, 0xC0)), "_" * 65),
            (bytes(range(0xC0, 0x100)), upper + "aaaaaaaceeeeiiiidnoooooxouuuuyts"),
            (b"Ab\xd1.TXT", "AbN.TXT"),
            # '?' marks a lost character: F_OPEN ignores case, so fold it.
            (b"Ab?[Z]_.TXT", "ab_[z]_.txt"),
        )
        for raw, wire in cases:
            with self.subTest(raw=raw):
                cpu = SenderCpu()
                leaf = cpu.addr("path_buf")
                cpu.mem[leaf : leaf + len(raw) + 1] = raw + b"\0"
                cpu.write("leaf_ptr", leaf, 2)
                cpu.write("name_len", len(raw), 1)
                cpu.write("path_len", len(raw), 1)
                cpu.run("wire_leaf")
                self.assertEqual(
                    bytes(cpu.mem[leaf : leaf + len(raw) + 1]), raw + b"\0"
                )
                copy = cpu.addr("wire_buf")
                self.assertEqual(cpu.read("leaf_ptr", 2), copy)
                self.assertEqual(
                    bytes(cpu.mem[copy : copy + len(raw) + 1]),
                    wire.encode("ascii") + b"\0",
                )

    def test_directory_stops_after_er_unknown_or_cancel(self):
        def replies(receipt=b"OK", *, configure=True):
            final = (
                b"SEND OK\r\n"
                if receipt is None
                else (b"+IPD,2:" + receipt + b"+IPD,2:\r\nSEND OK\r\n")
            )
            setup = (
                (
                    b"OK\r\n",
                    b"OK\r\n",
                    b"OK\r\n",
                    b"ERROR\r\n",
                    b"ERROR\r\n",
                    b"ERROR\r\n",
                    b"OK\r\n",
                    b"OK\r\n",
                )
                if configure
                else ()
            )
            return b"".join(
                setup
                + (
                    b"CONNECT\r\nOK\r\n",
                    b"OK\r\n>",
                    b"SEND OK\r\n",
                    b"OK\r\n>",
                    b"SEND OK\r\n",
                    b"OK\r\n>",
                    final,
                )
            )

        for outcome in (b"ER", None, b"CANCEL"):
            with self.subTest(outcome=outcome):
                cpu = SenderCpu(next_uart=True)
                cpu.esx_directories.add("batch")
                cpu.esx_dir_entries = [
                    (0, name) for name in ("ONE.BIN", "TWO.BIN", "THREE.BIN")
                ]
                cpu.esx_files = {
                    f"batch/{name}": name.encode() for _, name in cpu.esx_dir_entries
                }
                args = b'pc 6144 "batch/"\0'
                cpu.mem[0x6000 : 0x6000 + len(args)] = args
                cpu.pair(2, 0x6000)
                incoming = (
                    replies()
                    if outcome == b"CANCEL"
                    else (replies() + replies(outcome, configure=False))
                )
                self._feed_uart(cpu, incoming)
                written = bytearray()
                cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
                self._hook_uart_write(cpu, written)
                if outcome == b"CANCEL":
                    cpu.input = lambda port: 0xFE if cpu.esx_closed.count(3) else 0xFF
                cpu.run("start", limit=2_000_000)
                self.assertEqual(cpu.r[7], 1)
                self.assertNotIn(b"THREE.BIN", bytes(cpu.printed))
                expected_connections = 1 if outcome == b"CANCEL" else 2
                self.assertEqual(
                    bytes(written).count(b"AT+CIPSTART="), expected_connections
                )
                expected = {
                    b"ER": b"Receiver rejected file",
                    None: b"Final status unknown",
                    b"CANCEL": b"Cancelled",
                }[outcome]
                self.assertIn(expected, bytes(cpu.printed))

    def test_directory_with_no_regular_files_is_explicit(self):
        cpu = SenderCpu(next_uart=True)
        cpu.esx_directories.add("empty")
        cpu.esx_dir_entries = [
            (0x10, "."),
            (0x10, ".."),
            (0x10, "SUBDIR"),
            (0x08, "VOLUME"),
        ]
        args = b'pc 6144 "empty/"\0'
        cpu.mem[0x6000 : 0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        written = bytearray()
        cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
        cpu.run("start", limit=1_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(written, b"")
        self.assertIn(b"No regular files; subdirs skipped", bytes(cpu.printed))

    def test_break_after_payload_reports_unknown_for_text_sender_and_empty_file(self):
        for payload in (b"", b"A\0B\xff"):
            with self.subTest(payload=payload):
                cpu = SenderCpu(next_uart=True)
                cpu.esx_file = payload
                args = b'pc 6144 "late.bin"\0'
                cpu.mem[0x6000 : 0x6000 + len(args)] = args
                cpu.pair(2, 0x6000)
                setup = b"OK\r\n" * 9
                blocks = b"OK\r\n>SEND OK\r\n" * (3 if payload else 2)
                self._feed_uart(cpu, setup + blocks)
                written = bytearray()
                cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
                self._hook_uart_write(cpu, written)
                reads = 2 if payload else 1  # the data and the EOF check
                # Press BREAK only once the 2-byte CRC block starts transmission.
                cpu.input = lambda port: (
                    0xFE if cpu.read("delivery_possible") else 0xFF
                )
                cpu.run("start", limit=1_000_000)
                self.assertEqual(cpu.r[7], 1)
                self.assertEqual(cpu.esx_calls.count(0x9D), reads)
                self.assertEqual(cpu.read("cancelled"), 1)
                self.assertIn(b"Final status unknown", bytes(cpu.printed))
                self.assertNotIn(b"Cancelled", bytes(cpu.printed))
                self.assertIn(b"Check destination before resending", bytes(cpu.printed))
                self.assertTrue(bytes(written).endswith(b"AT+CIPCLOSE\r\n"))

    def test_final_block_failure_uses_pc_receipt_or_reports_uncertainty(self):
        for ack, expected, exit_code in (
            (0, b"Final status unknown", 1),
            (1, b"Sent OK", 0),
            (2, b"Receiver rejected file", 1),
        ):
            cpu = SenderCpu(next_uart=True)
            cpu.write("delivery_possible", 1)
            cpu.write("cancelled", 1)
            cpu.write("pending_ack", ack)
            cpu.run("classify_send_failure")
            self.assertEqual(cpu.r[7], exit_code)
            message = bytes(cpu.mem[cpu.pair(2) :]).split(b"\0", 1)[0]
            self.assertIn(expected, message)

    def test_progress_counts_bytes_and_preserves_registers(self):
        cpu = SenderCpu(next_uart=True)
        # Short SD reads must count their actual bytes, not assume 2 KiB.
        for count in (2048,) * 31 + (2047, 1, 1):
            cpu.pair(0, count)
            original_ix, original_iy = cpu.ix, cpu.iy
            cpu.run("advance_progress")
            self.assertEqual(cpu.pair(0), count)
            self.assertEqual((cpu.ix, cpu.iy), (original_ix, original_iy))
        self.assertEqual(bytes(cpu.printed), b".")
        self.assertEqual(cpu.read("progress_bytes", 2), 1)

    def test_rom_output_refreshes_scroll_counter(self):
        cpu = SenderCpu(next_uart=True)
        cpu.mem[0x5C8C] = 1
        cpu.r[7] = ord("X")
        cpu.run("print_char")
        self.assertEqual(cpu.mem[0x5C8C], 0xFF)
        self.assertEqual(bytes(cpu.printed), b"X")

    def test_setup_errors_identify_esp_or_pc_boundary(self):
        # A Classic setup failure restarts the ESP once and reports the retry.
        restarted = b"ready\r\nWIFI GOT IP\r\n"
        for replies, expected in (
            (b"ERROR\r\n", b"ESP not responding"),
            (b"OK\r\nERROR\r\n" + restarted + b"OK\r\nERROR\r\n", b"ESP setup failed"),
            (b"OK\r\n" * 8 + b"ERROR\r\n", b"Cannot connect"),
        ):
            cpu = SenderCpu()
            _hook_embedded_ui(cpu)
            self._feed_uart(cpu, replies)
            cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
            cpu.hook("Uart.write", lambda c: setattr(c, "f", 0))
            cpu.run("setup_esp")
            self.assertTrue(cpu.f & 1)
            message = bytes(cpu.mem[cpu.read("network_message", 2) :]).split(b"\0", 1)[
                0
            ]
            self.assertIn(expected, message)

    def _scripted_esp(self, cpu, answer):
        """answer(command, restarts) gives the ESP reply; returns the commands."""
        incoming = bytearray()
        commands = []
        line = bytearray()

        def write(c):
            c.f = 0
            line.extend((c.r[7],))
            if line.endswith(b"\r\n"):
                commands.append(bytes(line[:-2]))
                line.clear()
                incoming.extend(answer(commands[-1], commands.count(b"AT+RST")))

        def read(c):
            c.pair(0, 0xFD3B)
            c.f = int(bool(incoming))
            c.r[7] = incoming.pop(0) if incoming else 0

        _hook_embedded_ui(cpu)
        cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
        cpu.hook("Uart.write", write)
        cpu.hook("Uart.uartRead", read)
        return commands

    def test_classic_setup_restarts_an_inherited_esp_once(self):
        # A warm reset after receiving leaves CIPMUX=1 and the server running;
        # some ESP-AT builds refuse single-link mode until they restart.
        boot = b"OK\r\n\xfe\x00junk\r\nready\r\nWIFI CONNECTED\r\nWIFI GOT IP\r\n"
        for case, refuse, cancelled in (
            ("clean", lambda restarts: False, 0),
            ("inherited", lambda restarts: restarts == 0, 0),
            ("refuses", lambda restarts: True, 0),
            ("break", lambda restarts: True, 1),
        ):
            with self.subTest(case=case):
                cpu = SenderCpu()

                def answer(command, restarts, refuse=refuse):
                    if command == b"AT+RST":
                        return boot
                    if command == b"AT+CIPMUX=0" and refuse(restarts):
                        return b"ERROR\r\n"
                    if command.startswith(b"AT+CIPSTART="):
                        return b"CONNECT\r\n\r\nOK\r\n"
                    return b"OK\r\n"

                commands = self._scripted_esp(cpu, answer)
                cpu.write("cancelled", cancelled)
                cpu.run("setup_esp", limit=1_000_000)
                restarts = commands.count(b"AT+RST")
                self.assertEqual(restarts, {"clean": 0, "break": 0}.get(case, 1))
                connected = case in ("clean", "inherited")
                self.assertEqual(not cpu.f & 1, connected)
                self.assertEqual(
                    sum(c.startswith(b"AT+CIPSTART=") for c in commands), connected
                )
                if restarts:
                    self.assertIn(b"Resetting ESP...", bytes(cpu.printed))
                    after = commands[commands.index(b"AT+RST") + 1 :]
                    self.assertEqual(after[:2], [b"AT", b"ATE0"])
                if case == "refuses":
                    message = bytes(cpu.mem[cpu.read("network_message", 2) :])
                    self.assertTrue(message.startswith(b"ESP setup failed"))

    def test_classic_file_bytes_stop_when_the_uart_stays_busy(self):
        cpu = SenderCpu()
        written = []
        cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
        cpu.uart_status = 0x40  # TX sending, never finishes
        cpu.write("fold_crc", 1)
        cpu.write("Wifi.crc_cur", 0x1234, 2)
        cpu.pair(2, cpu.addr("tx_buffer"))
        cpu.pair(0, 4)
        cpu.run("write_bytes", limit=100_000)
        self.assertTrue(cpu.f & 1)
        self.assertEqual(written, [])
        self.assertEqual(cpu.status_reads, 1536)
        self.assertEqual(cpu.ix, 0x1234)
        self.assertEqual(cpu.read("Uart.uart_tx_failed"), 1)
        self.assertEqual(cpu.read("Wifi.crc_cur", 2), 0x1234)

    def test_classic_file_bytes_fold_into_the_crc_only_for_file_blocks(self):
        data = b"BridgeZX \x00\xff"
        for fold in (0, 1):
            cpu = SenderCpu()
            cpu.run("Wifi.CrcInitTable")  # the payload builds it at boot
            written = bytearray()
            cpu.hook("Uart.write", lambda c: written.append(c.r[7]))
            cpu.write("fold_crc", fold)
            cpu.write("Wifi.crc_cur", 0xFFFF, 2)
            start = cpu.addr("tx_buffer")
            cpu.mem[start : start + len(data)] = data
            cpu.pair(2, start)
            cpu.pair(0, len(data))
            cpu.run("write_bytes")
            self.assertFalse(cpu.f & 1)
            self.assertEqual(bytes(written), data)
            self.assertEqual(
                cpu.read("Wifi.crc_cur", 2), crc16_ccitt_bytes(data) if fold else 0xFFFF
            )

    def test_next_file_bytes_fold_into_the_crc_and_keep_the_uart_checks(self):
        data = b"BridgeZX \x00\xff"
        cases = (  # status read, error latched before, bytes sent, error after
            (0x00, 0x00, data, 0x00),
            (0x02, 0x00, data, 0x00),  # FIFO full: each byte waits in Uart.write
            (0x04, 0x00, b"", 0x04),  # an overflow seen while sending stops it
            (0x00, 0x40, None, 0x40),  # an earlier error still fails the block
        )
        for status, before, sent, after in cases:
            with self.subTest(status=status, before=before):
                cpu = SenderCpu(next_uart=True, embedded=True)
                cpu.run("Wifi.CrcInitTable")  # the payload builds it at boot
                written = bytearray()

                def write(c):
                    # Uart.write refuses once a receive error is latched.
                    c.f = int(c.read("Uart.uart_rx_errors") != 0)
                    if not c.f:
                        written.append(c.r[7])

                cpu.hook("Uart.write", write)
                cpu.uart_status = status
                cpu.write("Uart.uart_rx_errors", before)
                cpu.write("Wifi.crc_cur", 0xFFFF, 2)
                start = cpu.addr("tx_buffer")
                cpu.mem[start : start + len(data)] = data
                cpu.pair(2, start)
                cpu.pair(0, len(data))
                cpu.run("write_file_bytes")
                self.assertEqual(bool(cpu.f & 1), bool(after))
                if sent is not None:
                    self.assertEqual(bytes(written), sent)
                self.assertEqual(cpu.read("Uart.uart_rx_errors"), after)
                if sent:
                    self.assertEqual(cpu.read("Wifi.crc_cur", 2), crc16_ccitt_bytes(data))

    def test_classic_setup_restarts_a_silent_esp_once_then_reports_it(self):
        cpu = SenderCpu()
        commands = self._scripted_esp(cpu, lambda command, restarts: b"")
        cpu.run("setup_esp", limit=1_000_000)
        self.assertTrue(cpu.f & 1)
        self.assertEqual(commands, [b"AT", b"AT+RST", b"AT"])
        message = bytes(cpu.mem[cpu.read("network_message", 2) :])
        self.assertTrue(message.startswith(b"ESP not responding"))

    def test_classic_reads_ahead_but_reports_only_confirmed_blocks(self):
        data = bytes(range(256)) * 8 + b"tail"
        for reply in (b"SEND OK", b"SEND FAIL", b"CLOSED"):
            with self.subTest(reply=reply):
                cpu = SenderCpu()
                cpu.esx_file = data
                cpu.write("file_size", len(data), 4)
                cpu.run("CrcInitTable")
                written = bytearray()
                self._hook_uart_write(cpu, written)
                progress = []
                cpu.hook(
                    "advance_progress",
                    lambda c: progress.append(c.read("remaining", 4)),
                )

                def replies():
                    yield from b"OK\r\n>"
                    self.assertEqual(cpu.esx_pos, len(data))
                    self.assertEqual(progress, [])
                    yield from reply + b"\r\n"
                    yield from b"OK\r\n>SEND OK\r\n" * 2

                self._feed_uart(cpu, replies())
                cpu.run("send_file", limit=1_000_000)
                expected = b"AT+CIPSEND=2048\r\n" + data[:2048]
                ok = reply == b"SEND OK"
                if ok:
                    expected += b"AT+CIPSEND=4\r\ntailAT+CIPSEND=2\r\n"
                    expected += crc16_ccitt_bytes(data).to_bytes(2, "little")
                self.assertEqual(written, expected)
                self.assertEqual(progress, [4, 0] if ok else [])
                self.assertEqual(cpu.read("delivery_possible"), int(ok))
                self.assertEqual(cpu.f & 1, int(not ok))

    def test_classic_drains_send_ok_before_cancelling_or_reporting_short_source(self):
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                cpu = SenderCpu()
                cpu.esx_file = b"A" * 2048 + (b"B" if cancel else b"")
                cpu.write("file_size", 2049, 4)
                cpu.run("CrcInitTable")
                cpu.hook("advance_progress")
                written = bytearray()
                self._hook_uart_write(cpu, written)
                if cancel:
                    cpu.input = lambda port: 0xFE if cpu.esx_pos == 2049 else 0xFF
                incoming = iter(b"OK\r\n>Recv 2048 bytes\r\nSEND OK\r\n")
                self._feed_uart(cpu, incoming)
                cpu.run("send_file", limit=1_000_000)
                self.assertIsNone(next(incoming, None))
                self.assertTrue(cpu.f & 1)
                reason = "msg_cancel" if cancel else "msg_changed"
                self.assertEqual(cpu.read("result_msg", 2), cpu.addr(reason))
                self.assertEqual(written, b"AT+CIPSEND=2048\r\n" + b"A" * 2048)
                self.assertEqual(cpu.read("delivery_possible"), 0)

    def test_a_length_other_than_the_announced_one_fails_without_the_crc(self):
        # One pass: the header announces F_STAT's size and the read must match
        # it. Without the CRC that ends a file the computer publishes nothing.
        for stat_size in (5, 3):
            with self.subTest(stat_size=stat_size):
                self.changed_length(stat_size)

    def changed_length(self, stat_size):
        cpu = SenderCpu(next_uart=True)
        cpu.esx_file = b"ABCD"
        cpu.esx_stat_size = stat_size
        args = b'pc 6144 "change.bin"\0'
        cpu.mem[0x6000 : 0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        replies = b"".join(
            (
                b"OK\r\n",
                b"OK\r\n",
                b"OK\r\n",
                b"ERROR\r\n",
                b"ERROR\r\n",
                b"ERROR\r\n",
                b"OK\r\n",
                b"OK\r\n",
                b"CONNECT\r\nOK\r\n",
                b"OK\r\n>",
                b"SEND OK\r\n",
                b"OK\r\n>",
                b"SEND OK\r\n",
            )
        )
        self._feed_uart(cpu, replies)
        written = bytearray()
        cpu.hook("Uart.init")
        self._hook_uart_write(cpu, written)
        cpu.run("start", limit=1_000_000)
        self.assertEqual(cpu.r[7], 1)
        self.assertIn(b"Source changed", bytes(cpu.printed))
        self.assertEqual(bytes(written).count(b"AT+CIPSTART="), 1)
        self.assertEqual(cpu.esx_calls.count(0x9B), 1)
        # The header, and the data unless its read already came short.
        self.assertEqual(bytes(written).count(b"AT+CIPSEND="), 1 if stat_size > 4 else 2)
        self.assertNotIn(b"AT+CIPSEND=2\r\n", bytes(written))

    def test_break_during_setup_reports_cancel(self):
        cpu = SenderCpu(next_uart=True)
        args = b'pc 6144 "empty.bin"\0'
        cpu.mem[0x6000 : 0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        space_polls = 0

        def keyboard(port):
            nonlocal space_polls
            if port == 0x7FFE:
                space_polls += 1
                return 0xFF if space_polls == 1 else 0xFE
            return 0xFE

        cpu.input = keyboard
        self._feed_uart(cpu, b"")
        cpu.hook("Uart.init")
        cpu.hook("Uart.write", lambda c: setattr(c, "f", 0))
        cpu.run("start", limit=1_000_000)
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(cpu.esx_calls.count(0x9B), 1)
        self.assertIn(b"Cancelled", bytes(cpu.printed))

    def test_private_memory_fits_dot_command_window(self):
        cpu = SenderCpu(next_uart=True)
        self.assertEqual(cpu.addr("tx_buffer_end") - cpu.addr("tx_buffer"), 2048)
        self.assertLessEqual(cpu.addr("sender_end"), 0x3C00)
        self.assertLess(cpu.addr("code_end"), cpu.addr("tx_buffer_end"))

    def test_classic_send_section_fits_the_receiver_buffers(self):
        cpu = SenderCpu()
        self.assertEqual(cpu.addr("send_section"), cpu.addr("core_end"))
        self.assertEqual(cpu.addr("tx_buffer"), 0xD800)
        self.assertEqual(cpu.addr("tx_buffer_end"), cpu.addr("buffer") + 0x2000)
        self.assertLessEqual(cpu.addr("snd_end") + 64, cpu.addr("tx_buffer"))
        self.assertEqual(
            cpu.addr("host_buf"), cpu.addr("queue_buf") + cpu.addr("QUEUE_BUF_SIZE")
        )
        self.assertLessEqual(cpu.addr("send_work_used"), cpu.addr("stack_top") - 0x400)

    def test_break_before_crc_cancels_before_setting_delivery_possible(self):
        for payload in (b"", b"A\0B\xff"):
            with self.subTest(payload=payload):
                cpu = SenderCpu(next_uart=True)
                cpu.esx_file = payload
                args = b'pc 6144 "early.bin"\0'
                cpu.mem[0x6000 : 0x6000 + len(args)] = args
                cpu.pair(2, 0x6000)
                setup = b"OK\r\n" * 9
                blocks = b"OK\r\n>SEND OK\r\n" * (2 if payload else 1)
                self._feed_uart(cpu, setup + blocks)
                written = bytearray()
                cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
                self._hook_uart_write(cpu, written)
                reads = 2 if payload else 1
                cpu.input = lambda port: (
                    0xFE if cpu.esx_calls.count(0x9D) == reads else 0xFF
                )
                cpu.run("start", limit=1_000_000)
                self.assertEqual(cpu.r[7], 1)
                self.assertEqual(cpu.read("delivery_possible"), 0)
                self.assertEqual(cpu.read("cancelled"), 1)
                self.assertIn(b"Cancelled", bytes(cpu.printed))
                self.assertNotIn(b"Final status unknown", bytes(cpu.printed))
                self.assertNotIn(b"AT+CIPSEND=2\r\n", bytes(written))

    def test_wait_ok_and_wait_prompt_capture_ipd_and_fail_fast_on_closed_or_error(self):
        cpu = SenderCpu()
        self._feed_uart(cpu, b"+IPD,4:ER\r\nOK\r\n")
        cpu.run("wait_ok")
        self.assertFalse(cpu.f & 1)
        self.assertEqual(cpu.read("pending_ack"), 2)

        cpu = SenderCpu()
        self._feed_uart(cpu, b"+IPD,4:ER\r\n+IPD,1:>>")
        cpu.run("wait_prompt")
        self.assertFalse(cpu.f & 1)
        self.assertEqual(cpu.read("pending_ack"), 2)

        for err in (b"CLOSED\r\n", b"ERROR\r\n"):
            cpu = SenderCpu()
            incoming = iter(err)
            polls = []

            def read_byte(c, incoming=incoming, polls=polls):
                polls.append(1)
                v = next(incoming, None)
                c.r[7] = v or 0
                c.f = int(v is not None)

            cpu.hook("Uart.uartRead", read_byte)
            cpu.run("wait_prompt")
            self.assertTrue(cpu.f & 1, err)
            self.assertEqual(len(polls), len(err), err)

        # If AT+CIPSEND=2 fails in wait_prompt with CLOSED, CRC was never sent -> delivery_possible == 0.
        cpu = SenderCpu()
        cpu.esx_file = b""
        args = b'pc 6144 "crc.bin"\0'
        cpu.mem[0x6000 : 0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        _hook_embedded_ui(cpu)
        cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
        cpu.hook("Uart.write", lambda c: setattr(c, "f", 0))
        self._feed_uart(cpu, b"OK\r\nCLOSED\r\n")
        cpu.run("send_file", limit=1_000_000)
        self.assertTrue(cpu.f & 1)
        self.assertEqual(cpu.read("delivery_possible"), 0)

    def test_wait_send_ok_and_wait_final_ack_fail_fast_on_closed(self):
        for fn in ("wait_send_ok", "wait_final_ack"):
            cpu = SenderCpu()
            incoming = iter(b"CLOSED\r\n")
            polls = []

            def read_byte(c, incoming=incoming, polls=polls):
                polls.append(1)
                v = next(incoming, None)
                c.r[7] = v or 0
                c.f = int(v is not None)

            cpu.hook("Uart.uartRead", read_byte)
            cpu.run(fn)
            self.assertTrue(cpu.f & 1, fn)
            self.assertEqual(len(polls), 8, fn)

    def test_run_command_tx_failure_returns_zero_in_a(self):
        cpu = SenderCpu()
        cpu.hook("Uart.write", lambda c: (setattr(c, "r", c.r[:7] + [0x55]), setattr(c, "f", 1)))
        cpu.pair(2, cpu.addr("cmd_at"))
        cpu.run("run_command")
        self.assertTrue(cpu.f & 1)
        self.assertEqual(cpu.r[7], 0)

    def test_next_setup_esp_honors_latched_cancel_before_reset_or_connect(self):
        cpu = SenderCpu(next_uart=True, embedded=True)
        _hook_embedded_ui(cpu)
        cpu.hook("Uart.init", lambda c: setattr(c, "f", 0))
        cpu.hook("Uart.write", lambda c: setattr(c, "f", 0))
        cpu.hook("Wifi.Wifi_HardReset115200", lambda c: self.fail("should not reset when cancelled"))
        cpu.hook("Uart.uartRead", lambda c: (c.frame(), setattr(c, "f", 0)))
        cpu.write("cancelled", 1)
        cpu.run("setup_esp", limit=200_000)
        self.assertTrue(cpu.f & 1)


if __name__ == "__main__":
    unittest.main()
