"""Execute startup argument parsing and the standalone baud probe's RX bounds.

UART availability and HALT frames are modeled, without hardware timing claims.
Build the probe from server with sjasmplus --inc=. --sym=build/brzbaud.sym
--lst=build/brzbaud.lst experiments/classic_baud_probe.asm.
"""

import re
import unittest
from collections import deque
from pathlib import Path

from z80_control import Cpu


SERVER = Path(__file__).resolve().parents[1]


class BootProbeCpu(Cpu):
    def __init__(self, next_uart=False, *, probe=False):
        super().__init__(next_uart)
        self.ix = 0
        self.halts = 0
        self.esx_handler = None
        if probe:
            self.symbols = {
                name: int(value, 16)
                for name, value in re.findall(
                    r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                    (SERVER / "build/brzbaud.sym").read_text(), re.M,
                )
            }
            binary = (SERVER / "build/brzbaud").read_bytes()
            self.mem = bytearray(65536)
            self.mem[0x2000:0x2000 + len(binary)] = binary

    def step(self):
        op = self.mem[self.pc]
        if op in (0x76, 0xFB):  # HALT/EI: count logical frames only.
            self.steps += 1
            self.halts += int(op == 0x76)
            self.pc += 1
        elif op == 0xFD and self.mem[self.pc + 1] == 0x21:  # LD IY,nn
            self.steps += 1
            self.pc += 4
        elif op == 0xCF:  # esxDOS RST #08 followed by API number.
            self.steps += 1
            self.pc += 1
            api = self.fetch()
            assert self.esx_handler is not None, f"unexpected esxDOS API {api:02x}"
            self.esx_handler(self, api)
        elif op == 0x2F:  # CPL in the raw keyboard wait before UART startup.
            self.steps += 1
            self.r[7] ^= 255
            self.pc += 1
        elif op == 0xDD:
            self.steps += 1
            self.pc += 1
            indexed = self.fetch()
            if indexed == 0xE1:
                self.ix = self.pop()
            elif indexed == 0xE5:
                self.push(self.ix)
            elif indexed == 0x23:
                self.ix = (self.ix + 1) & 65535
            elif indexed == 0x21:  # LD IX,nn
                self.ix = self.fetch() | self.fetch() << 8
            elif indexed == 0x22:  # LD (nn),IX: Classic start saves its caller
                address = self.fetch() | self.fetch() << 8
                self.mem[address : address + 2] = self.ix.to_bytes(2, "little")
            elif indexed == 0x7E:
                displacement = self.fetch()
                if displacement >= 128:
                    displacement -= 256
                self.r[7] = self.mem[(self.ix + displacement) & 65535]
            else:
                raise AssertionError(f"unmodeled DD {indexed:02x}")
        else:
            super().step()


class TestStagedLoader(unittest.TestCase):
    """EsxDOS.promoteLoader against stubbed firmware replies."""

    PATHS = {
        False: (b"BRZX.LDR", b"/BIN/BRZX.NEW", b"/BIN/BRZX", b"/BIN/BRZX.LBK"),
        True: (b"BRZXN.LDR", b"/DOT/BRZXN.NEW", b"/DOT/BRZXN", b"/DOT/BRZXN.LBK"),
    }

    def promote(self, next_uart, failed=(), header=None, *, error_code=5, read_len=None):
        cpu, calls = BootProbeCpu(next_uart), []
        if header is None and next_uart:
            header = bytes(cpu.mem[cpu.addr("L2.magic"):][:5])

        def text(c, address):
            return bytes(c.mem[address:address + 32]).split(b"\0", 1)[0]

        def esx(c, api):
            if api in (0x9A, 0xAD, 0xB0):  # F_OPEN, F_UNLINK, F_RENAME
                self.assertEqual(c.r[7], ord("*"))
                self.assertEqual(c.ix, c.pair(2))
                extra = (text(c, c.pair(1)),) if api == 0xB0 else ()
                calls.append((api, text(c, c.ix)) + extra)
            else:
                self.assertEqual(c.r[7], 3)  # the handle F_OPEN returned
                if api == 0x9F:  # F_SEEK to the driver after the first 8 KiB
                    calls.append((api, c.pair(0) << 16 | c.pair(1)))
                elif api == 0x9D:
                    self.assertEqual(c.pair(0), len(header))
                    actual = len(header) if read_len is None else read_len
                    data = header[:actual]
                    c.mem[c.ix:c.ix + len(data)] = data
                    c.pair(0, actual)
                    calls.append((api,))
                else:
                    calls.append((api,))
            bad = len(calls) in failed
            c.f = int(bad)
            code = failed.get(len(calls), error_code) if isinstance(failed, dict) else error_code
            c.r[7] = code if bad else 3

        cpu.esx_handler = esx
        self.assertIsNone(cpu.run("EsxDOS.promoteLoader"))
        self.last_cf = bool(cpu.f & 1)
        return calls

    def test_staged_loader_replaces_the_live_one_only_once_beside_it(self):
        for next_uart, (name, beside, live, lbk) in self.PATHS.items():
            move = [(0xAD, beside), (0xB0, name, beside)]
            check = [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)] if next_uart else []
            install = [(0xAD, lbk), (0xB0, live, lbk), (0xB0, beside, live), (0xAD, lbk)]
            with self.subTest(next_uart=next_uart):
                self.assertEqual(self.promote(next_uart), move + check + install)
                self.assertFalse(self.last_cf)
                # Absent stale backup (ENOENT) still promotes cleanly.
                self.assertEqual(
                    self.promote(next_uart, failed=(len(move + check) + 1,), error_code=5),
                    move + check + install,
                )
                self.assertFalse(self.last_cf)
                # Absent live loader (ENOENT) promotes without deleting a backup.
                self.assertEqual(
                    self.promote(next_uart, failed=(len(move + check) + 2,), error_code=5),
                    move + check + install[:-1],
                )
                self.assertFalse(self.last_cf)
                # Nothing staged: the live loader is never touched.
                self.assertEqual(self.promote(next_uart, failed=(2,)), move)
                self.assertTrue(self.last_cf)

    def test_next_keeps_its_loader_and_unlinks_temp_on_validation_failure(self):
        name, beside, live, lbk = self.PATHS[True]
        move = [(0xAD, beside), (0xB0, name, beside)]
        cases = (
            ("bad_magic", {"header": b"BRL2\xff"}, [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)]),
            ("open_fail", {"failed": (3,)}, [(0x9A, beside)]),
            ("seek_fail", {"failed": (4,)}, [(0x9A, beside), (0x9F, 0x2000), (0x9B,)]),
            ("read_fail", {"failed": (5,)}, [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)]),
            ("short_read", {"read_len": 4}, [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)]),
            ("over_read", {"read_len": 6}, [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)]),
            ("close_fail", {"failed": (6,)}, [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)]),
        )
        for label, kwargs, tail in cases:
            with self.subTest(case=label):
                calls = self.promote(True, **kwargs)
                self.assertTrue(self.last_cf)
                self.assertEqual(calls, move + tail + [(0xAD, beside)])
                self.assertFalse(any(live in call[1:] or lbk in call[1:] for call in calls))

    def test_failed_backup_or_final_rename_keeps_or_restores_live_loader(self):
        for next_uart, (name, beside, live, lbk) in self.PATHS.items():
            move = [(0xAD, beside), (0xB0, name, beside)]
            check = [(0x9A, beside), (0x9F, 0x2000), (0x9D,), (0x9B,)] if next_uart else []
            base = len(move + check)
            with self.subTest(next_uart=next_uart):
                # I/O error unlinking stale backup never touches live loader.
                calls = self.promote(next_uart, failed=(base + 1,), error_code=6)
                self.assertTrue(self.last_cf)
                self.assertEqual(calls, move + check + [(0xAD, lbk)])
                # I/O error renaming live -> backup never deletes live loader.
                calls = self.promote(next_uart, failed=(base + 2,), error_code=6)
                self.assertTrue(self.last_cf)
                self.assertEqual(calls, move + check + [(0xAD, lbk), (0xB0, live, lbk)])
                # Failed final rename restores live loader from backup.
                calls = self.promote(next_uart, failed=(base + 3,))
                self.assertTrue(self.last_cf)
                self.assertEqual(
                    calls,
                    move + check + [(0xAD, lbk), (0xB0, live, lbk), (0xB0, beside, live), (0xB0, lbk, live)],
                )


class TestBootArguments(unittest.TestCase):
    def test_port_and_directory_tokens(self):
        cases = (
            ("", b"6144", None),
            ("/GAMES", b"6144", "/GAMES"),
            ("-unsafe", b"6144", None),
            ("-UnSaFe 7001 /SYS", b"7001", "/SYS"),
            ("-unsafe /TMP", b"6144", "/TMP"),
            ("-unsafeX", b"6144", "-unsafeX"),
            ("1GAMES", b"6144", "1GAMES"),
            ("48K", b"6144", "48K"),
            ("1982_GAMES", b"6144", "1982_GAMES"),
            ("0GAMES", b"6144", "0GAMES"),
            ("999999_GAMES", b"6144", "999999_GAMES"),
            ("7000 /GAMES", b"7000", "/GAMES"),
            ("65535:/GAMES", b"65535", "/GAMES"),
            ("70000 /GAMES", b"6144", "/GAMES"),
            ("65536:/GAMES", b"6144", "/GAMES"),
            ("0 /GAMES", b"6144", "/GAMES"),
            ("000000 /GAMES", b"6144", "/GAMES"),
            ("0000006144 /GAMES", b"6144", "/GAMES"),
            ("0000000001 /GAMES", b"1", "/GAMES"),
            ("00065535 /GAMES", b"65535", "/GAMES"),
            ("70000", b"6144", None),
            ("1\r", b"1", None),
            ("! 7000 /GAMES", b"7000", "/GAMES"),
        )
        for next_uart in (False, True):
            for argument, port, directory in cases:
                with self.subTest(next_uart=next_uart, argument=argument):
                    cpu = BootProbeCpu(next_uart)
                    data = argument.encode("ascii") + b"\0"
                    cpu.mem[0x6000:0x6000 + len(data)] = data
                    cpu.pair(2, 0x6000)
                    start = cpu.addr("Wifi.server_port_text")
                    following = bytes(cpu.mem[start + 6:start + 22])
                    cpu.run("ConfigureServerPort")
                    self.assertEqual(bytes(cpu.mem[start:start + 6]).split(b"\0", 1)[0], port)
                    self.assertEqual(bytes(cpu.mem[start + 6:start + 22]), following)
                    pointer = cpu.read("download_arg_ptr", 2)
                    self.assertEqual(pointer, 0 if directory is None else 0x6000 + argument.index(directory))
                    self.assertEqual(cpu.read("warm_restart_mode"), int(argument.startswith("!")) * 3)

    def test_next_unsafe_combines_with_baud_options_in_either_order(self):
        for args, preference in ((b"-unsafe -safe", "SAFE"), (b"-fast -unsafe", "FAST")):
            with self.subTest(args=args):
                cpu = BootProbeCpu(next_uart=True)
                line = args + b" 7001 /TMP\0"
                cpu.mem[0x6000:0x6000 + len(line)] = line
                cpu.pair(2, 0x6000)
                cpu.run("ConfigureServerPort")
                self.assertEqual(cpu.read("baud_preference"), cpu.addr("BAUD_PREF_" + preference))
                self.assertEqual(cpu.read("download_arg_ptr", 2), 0x6000 + line.index(b"/TMP"))
                self.assertEqual(cpu.read("allow_system_dirs"), 1)


class TestBootDestination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_control_execution import TestControlExecution
        TestControlExecution.setUpClass()

    def test_dot_entry_rejects_drive_destinations_before_opening_the_payload(self):
        from test_next_send_host import NextLoaderCpu
        from test_sender_execution import ClassicLoaderCpu, _asciiz

        for loader in (ClassicLoaderCpu, NextLoaderCpu):
            for args in (b"D:/GAMES", b"6144 d:\\GAMES", b"d:relative", b"6144 D:"):
                with self.subTest(loader=loader.__name__, args=args):
                    cpu = loader()
                    cpu.mem[0x6000:0x6001 + len(args)] = args + b"\r"
                    cpu.pair(2, 0x6000)
                    self.assertIsNone(cpu.run("text", ("open_payload",)))
                    self.assertIn(b"DIR ERR", bytes(cpu.printed))
                    self.assertEqual(cpu.esx_calls, [])

            # One-letter directory followed by BASIC, in text or tokenized form.
            for args, expected in ((b"D :PRINT 1", b"D "), (b"D:\xf5 1", b"D"),
                                   (b"6144 /GAMES:PRINT 1", b"6144 /GAMES")):
                with self.subTest(loader=loader.__name__, args=args):
                    cpu = loader()
                    cpu.mem[0x6000:0x6001 + len(args)] = args + b"\r"
                    cpu.pair(2, 0x6000)
                    self.assertEqual(cpu.run("text", ("open_payload",)), "open_payload")
                    self.assertEqual(_asciiz(cpu, "command_line_buffer"), expected)

    def startup(self, next_uart, argument, results):
        cpu = BootProbeCpu(next_uart)
        data = argument.encode("ascii") + b"\0"
        cpu.mem[0x6000:0x6000 + len(data)] = data
        cpu.pair(2, 0x6000)
        for label in ("Display.clrscr", "Wifi.setup_im2", "Display.setAttr",
                      "UI.QueueDrawInitialShell", "drawBannerMeta"):
            cpu.hook(label)
        if next_uart:
            cpu.write("NEXT_BANNER_MAGIC_ADDR", cpu.addr("NEXT_BANNER_MAGIC"), 2)
            cpu.hook("NEXT_BANNER_SHOW_ADDR")
            cpu.hook("L2.Load", lambda c: setattr(c, "f", 0))  # test_next_l2_driver
        else:
            cpu.hook("drawLogo")
            cpu.hook("drawBadge")
        statuses, calls = [], []
        cpu.hook("Display.showStatus", lambda c: statuses.append(
            bytes(c.mem[c.pair(2):c.pair(2) + 32]).split(b"\0", 1)[0]))

        def init_message(c):
            pointer = c.pop()
            while c.mem[pointer]:
                pointer += 1
            c.push(pointer + 1)
        cpu.hook("showInitMsg", init_message)
        results = iter(results)

        def esx(c, api):
            expected, failed = next(results)
            self.assertEqual(api, expected)
            if api in (0xA9, 0xAA):
                self.assertEqual(c.r[7], ord("*"))
                self.assertEqual(c.ix, c.pair(2))
                path = bytes(c.mem[c.ix:c.ix + 256]).split(b"\0", 1)[0]
            else:
                path = None
            calls.append((api, path))
            c.f = int(failed)
            c.r[7] = 7 if failed else 2
            if api == 0xA8 and not failed:
                path = b"/GAMES\0" if argument else b"/PREVIOUS\0"
                c.mem[c.ix:c.ix + len(path)] = path

        cpu.esx_handler = esx
        return cpu, statuses, calls

    def test_failed_destination_never_falls_back_or_starts_uart(self):
        # Actual configureDownloadDir executes; only firmware replies are stubbed.
        cases = (
            ("1GAMES", ((0xA9, True), (0xAA, True))),
            ("/GAMES", ((0xA9, True), (0xAA, False), (0xA9, True))),
            ("/GAMES", ((0xA9, False), (0x89, True))),
            ("/GAMES", ((0xA9, False), (0x89, False), (0xA8, True))),
            ("", ((0x89, True),)),
            ("", ((0x89, False), (0xA8, True))),
            ("/A:B", ()),  # invalid destination fails before touching the disk
        )
        for next_uart in (False, True):
            for argument, results in cases:
                with self.subTest(next_uart=next_uart, argument=argument, results=results):
                    cpu, statuses, calls = self.startup(next_uart, argument, results)
                    forbidden = ["Uart.init", "Wifi.init", "Wifi.recv", "UI.WaitKey"]
                    if next_uart:
                        forbidden += ["Wifi.ExitToNextZXOS", "UI.SendStart"]
                    def unexpected(c):
                        self.fail(f"startup failure reached UART/listener or send path at {c.pc:04x}")
                    for label in forbidden:
                        cpu.hook(label, unexpected)
                    if next_uart:
                        keys = iter((0xFF, 0xFF, 0xFE))
                        cpu.input = lambda port: next(keys)
                        stop = "NEXTZXOS_RETURN_ADDR"
                    else:
                        stop = "start.dir_failed"
                    self.assertEqual(cpu.run("start", (stop,)), stop)
                    self.assertEqual(statuses, [b"DIR ERR - press key" if next_uart
                                                else b"DIR ERR - reset"])
                    self.assertEqual([api for api, _ in calls], [api for api, _ in results])
                    for api, path in calls:
                        if api in (0xA9, 0xAA):
                            self.assertEqual(path, argument.encode("ascii"))
                    if not next_uart:
                        for _ in range(6):
                            cpu.step()
                        self.assertEqual(cpu.halts, 3)
                        self.assertEqual(cpu.pc, cpu.addr(stop))

    def test_existing_created_and_default_destinations_reach_uart(self):
        cases = (
            ("1GAMES", ((0xA9, False), (0x89, False), (0xA8, False))),
            ("/GAMES", ((0xA9, True), (0xAA, False), (0xA9, False),
                        (0x89, False), (0xA8, False))),
            ("", ((0x89, False), (0xA8, False))),
        )
        for next_uart in (False, True):
            for argument, results in cases:
                with self.subTest(next_uart=next_uart, argument=argument):
                    # Successful startup closes the sixteen stale file handles.
                    results += ((0x9B, False),) * 16
                    cpu, statuses, calls = self.startup(next_uart, argument, results)
                    self.assertEqual(cpu.run("start", ("Uart.init",)), "Uart.init")
                    self.assertEqual(statuses, [])
                    self.assertEqual([api for api, _ in calls], [api for api, _ in results])

    def test_next_send_keeps_current_directory(self):
        cpu, statuses, calls = self.startup(True, "-send pc file.tap", ((0x9B, False),) * 16)
        self.assertEqual(cpu.run("start", ("UI.SendStart",)), "UI.SendStart")
        self.assertEqual(statuses, [])
        self.assertEqual([api for api, _ in calls], [0x9B] * 16)

    def test_relaunch_bounds_options_and_resets_tilemap(self):
        cpu = BootProbeCpu(True)
        regs = []
        cpu.nextreg = lambda reg, val: regs.append((reg, val))
        for label in ("EsxDOS.promoteLoader", "Uart.capDisarm"):
            cpu.hook(label)
        cpu.hook("L2.Check", lambda c: setattr(c, "f", c.f | 1))
        args = b"!-fast 65535_EXTRA\0"
        cpu.mem[0x6000:0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        end = cpu.addr("relaunch_code.end")
        sentinel = bytes(cpu.mem[end:end + 16])
        self.assertEqual(cpu.run("RelaunchLoader", ("RelaunchLoader.leave",)), "RelaunchLoader.leave")
        self.assertEqual(bytes(cpu.mem[end:end + 16]), sentinel)
        base = cpu.addr("queue_buf")
        cmd = cpu.mem[base + 2] | cpu.mem[base + 3] << 8
        self.assertEqual(bytes(cpu.mem[cmd:cmd + 19]), b"BRZXN -fast 65535_\0")
        self.assertEqual(regs, [(0x69, 0), (0x15, 0), (0x68, 0), (0x43, 0), (0x6B, 0)])

    def test_wait_key_return_waits_for_release_and_is_bounded(self):
        cpu = BootProbeCpu(True)
        cpu.hook("L2.Free")
        keys = iter((0xFE, 0xFE, 0xFF, 0xFF, 0xEF))
        reads = []
        def poll(_port):
            val = next(keys)
            reads.append(val)
            return val
        cpu.input = poll
        self.assertEqual(
            cpu.run("waitKeyReturnToLoader", ("NEXTZXOS_RETURN_ADDR",)),
            "NEXTZXOS_RETURN_ADDR",
        )
        self.assertEqual(reads, [0xFE, 0xFE, 0xFF, 0xFF, 0xEF])
        self.assertEqual(cpu.halts, 0)

        cpu = BootProbeCpu(True)
        cpu.hook("L2.Free")
        cpu.input = lambda _port: 0xFE
        self.assertEqual(
            cpu.run("waitKeyReturnToLoader", ("NEXTZXOS_RETURN_ADDR",), limit=2_000_000),
            "NEXTZXOS_RETURN_ADDR",
        )
        self.assertEqual(cpu.halts, 0)


class TestBaudProbeBounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (SERVER / "build/brzbaud.sym").exists():
            raise unittest.SkipTest("Build standalone classic_baud_probe.asm first")
        inputs = (SERVER / "experiments/classic_baud_probe.asm", SERVER / "drivers/divmmc.asm")
        if any(source.stat().st_mtime > (SERVER / "build/brzbaud").stat().st_mtime for source in inputs):
            raise AssertionError("Stale baud probe: assemble classic_baud_probe.asm first")

    def cpu(self, data=b"", *, chatter=False):
        cpu = BootProbeCpu(probe=True)
        incoming = deque(data)
        cpu.reads = 0

        def read(c):
            c.reads += 1
            value = incoming.popleft() if incoming else (ord("x") if chatter else None)
            c.pair(0, 0xFD3B)  # Real Classic UART read destroys BC.
            c.r[7] = value or 0
            c.f = int(value is not None)

        cpu.hook("Uart.uartRead", read)
        return cpu

    def test_continuous_rx_returns_from_both_waits(self):
        for routine in ("wait_ok", "flush_silence"):
            with self.subTest(routine=routine):
                cpu = self.cpu(chatter=True)
                cpu.run(routine, limit=150000)
                self.assertLessEqual(cpu.reads, 4096)
                if routine == "wait_ok":
                    self.assertTrue(cpu.f & 1)

    def test_ok_requires_adjacent_bytes_and_accepts_repeated_o(self):
        for data, accepted in ((b"OK", True), (b"OOOK", True),
                               (b"OxK", False), (b"", False),
                               (b"x" * 4094 + b"OK", True)):
            with self.subTest(data=data):
                cpu = self.cpu(data)
                cpu.run("wait_ok")
                self.assertEqual(bool(cpu.f & 1), not accepted)
                self.assertEqual(cpu.halts, 0 if accepted else 100)

    def test_flush_preserves_two_silent_frame_contract(self):
        for data in (b"", b"chatter"):
            with self.subTest(data=data):
                cpu = self.cpu(data)
                cpu.run("flush_silence")
                self.assertEqual(cpu.halts, 2)
                self.assertEqual(cpu.reads, len(data) + 2)


if __name__ == "__main__":
    unittest.main()
