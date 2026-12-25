"""Direct SD write (Next): the built brzxn.bin and its driver page on a CPU model.

The instructions are the real ones. The ESP, the UART, NextZXOS and the SD card
are timed host models: they prove the logic, the bytes on the card and every way
back to F_WRITE, not how the FPGA, a card or NextZXOS behave.
Run `make -C server next-poc` first.
"""

from collections import OrderedDict
import re
import struct
import unittest

import test_next_overlap
from sd_card_model import Card
from test_next_overlap import BUILD, LOOP, MS, Receiver, crc16, payload, z80

KIB = 1024
PAGE, NORMAL = 40, 10
PATH = b"BIG.BIN"
HOOKS = (  # drawing, manifest bookkeeping and the socket, around the file itself
    "UI.QueueDrawCurrentFile",
    "UI.showStatusReceivingFile",
    "UI.InitProgressGate",
    "UI.LoadBatchProgress",
    "Wifi.ValidateManifestBudget",
    "UI.QueueMarkCurrentError",
    "Wifi.ResetActiveSocket",
    "Display.showStatus",
    "Wifi.BeepError",
)


class NextZXOS(Receiver if z80 else object):
    """A queued file from its LAIN header on, received onto a modelled SD card."""

    def __init__(self, data: bytes, *, driver: bool = True, **faults):
        super().__init__(data, **faults)
        cpu = self.cpu
        image = (BUILD / "next_l2drv.bin").read_bytes()
        self.pages = {PAGE: image.ljust(0x2000, b"\xa5"), NORMAL: bytes(0x2000)}
        self.page = NORMAL
        self.driver = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\w+): EQU 0x([0-9A-Fa-f]+)$", (BUILD / "next_l2drv.sym").read_text(), re.M)
        }
        self.poke("L2.page", PAGE if driver else 0)
        self.hooks |= {self.at(name) for name in HOOKS}
        self.stops = {
            self.at("Wifi.recv_no_ui.finalize_transfer"): "complete",
            self.at("UI.showReconnecting"): "aborted",  # after the file is deleted
        }
        self.opener = self.at("Wifi.OpenHierarchicalFile")
        for address in (*self.hooks, *self.stops, self.opener):
            cpu.set_breakpoint(address)
        self.disk: dict[str, bytearray] = {}
        self.lru: OrderedDict[tuple, list] = OrderedDict()  # 2-slot NextZXOS LRU cache
        self.handles: dict[int, list] = {}
        self.caps = 0
        self.calls: list[tuple] = []
        self.card = Card(self)
        self.cmd25_opens = 0

    time = Receiver.clock if z80 else None

    def _lru_load(self, key: tuple, fetch) -> list:
        if key in self.lru:
            self.lru.move_to_end(key)
            return self.lru[key]
        if len(self.lru) >= 2:
            old_k, (dirty, buf) = self.lru.popitem(last=False)
            if dirty and old_k[0] == "DATA":
                _, nm, sec = old_k
                if nm in self.disk:
                    d = self.disk[nm]
                    end = min(len(d), (sec + 1) * 512)
                    if end > sec * 512:
                        d[sec * 512 : end] = buf[: end - sec * 512]
        val = [False, bytearray(fetch())]
        self.lru[key] = val
        return val

    def _lru_flush_all(self) -> None:
        for key, val in list(self.lru.items()):
            if val[0] and key[0] == "DATA":
                _, nm, sec = key
                if nm in self.disk:
                    d = self.disk[nm]
                    end = min(len(d), (sec + 1) * 512)
                    if end > sec * 512:
                        d[sec * 512 : end] = val[1][: end - sec * 512]
                val[0] = False

    # ------------------------------------------------------------ hardware
    def register(self, number: int, value: int) -> None:
        if number == 0x52:
            assert value in self.pages
            memory = self.cpu.memory
            self.pages[self.page] = bytes(memory[0x4000:0x6000])
            memory[0x4000:0x6000] = self.pages[value]
            self.page = value
        super().register(number, value)

    def read(self, port: int) -> int:
        return self.card.read() if port & 0xFF == 0xEB else super().read(port)

    def write(self, port: int, value: int) -> None:
        if port & 0xFF == 0xEB:
            assert self.page == PAGE
            prev_mode = self.card.mode
            self.card.write(value)
            if prev_mode != 0x59 and self.card.mode == 0x59:
                self.cmd25_opens += 1
        elif port & 0xFF == 0xE7:
            assert value in (self.faults.get("card_id", 0xFE), 0xFF)
            self.card.select = value
            self.card.reply.clear()
        else:
            super().write(port, value)

    def breakpoint(self) -> None:
        if self.cpu.pc == self.opener:  # the manifest's path, checked and created
            self.cpu.set_memory_block(0x7D80, PATH + b"\0")
            self.poke("EsxDOS.open_path", 0x7D80, 2)
            self.poke("EsxDOS.fhandle", self.create(PATH.decode()))
            return self.ret()
        return super().breakpoint()

    # ------------------------------------------------------------ NextZXOS
    def create(self, name: str) -> int:
        self.disk[name] = bytearray()
        self.lru = OrderedDict(
            (k, v) for k, v in self.lru.items()
            if not (k[0] == "DATA" and k[1] == name)
        )
        return self.handle(name)

    def handle(self, name: str) -> int:
        number = next(n for n in range(1, 9) if n not in self.handles)
        # [name, position, cluster_at_end]
        self.handles[number] = [name, 0, False]
        return number

    def view(self, name: str) -> bytes:
        """The file as NextZXOS reads it back through its 2-slot sector cache."""
        data = bytearray(self.disk[name])
        for key, (_dirty, kept) in self.lru.items():
            if key[0] == "DATA" and key[1] == name:
                sector = key[2]
                end = min(len(data), sector * 512 + 512)
                if end > sector * 512:
                    data[sector * 512 : end] = kept[: end - sector * 512]
        return bytes(data)

    def esxdos(self) -> None:
        cpu, faults, card = self.cpu, self.faults, self.card
        returned = self.pop()
        operation = cpu.memory[returned]
        cpu.sp = (cpu.sp - 2) & 0xFFFF
        cpu.memory[cpu.sp] = (returned + 1) & 0xFF
        cpu.memory[(cpu.sp + 1) & 0xFFFF] = (returned + 1) >> 8
        assert self.page == NORMAL and cpu.iy == 0x5C3A
        assert card.select == 0xFF and not card.mode and self.clock() >= card.busy, "card in use"
        a, bc, de, ix = cpu.a, cpu.bc, cpu.de, cpu.ix
        size, out, ms, failed = bc << 16 | de, {}, 1, False
        text = bytes(cpu.memory[ix : ix + 64]).split(b"\0")[0].decode("latin-1")
        self.calls.append((operation, a, size))
        if operation in faults.get("refuse", ()):
            failed, out = True, {"a": 9}
        elif operation == 0x91:
            out, self.caps = {"de": self.caps}, a
        elif operation == 0x9A:
            assert a == ord("*") and cpu.hl == ix
            if bc >> 8 in (0x0E, 0x0F):
                out, ms = {"a": self.create(text)}, 75
            else:
                assert bc >> 8 == 3 and text in self.disk
                out, ms = {"a": self.handle(text)}, 10
        elif operation == 0xAD:
            assert not any(name == text for name, _, _ in self.handles.values())
            del self.disk[text]
        else:
            entry = self.handles[a]
            name, position = entry[0], entry[1]
            disk = self.disk[name]
            if operation == 0x9B:
                self._lru_flush_all()
                self._lru_load(("DIR", name), lambda: bytes(512))
                del self.handles[a]
                ms = 6
            elif operation == 0x9D:
                assert ix >= 0x8000
                avail = max(0, len(disk) - position)
                n = min(bc, avail)
                entry[2] = False  # NextZXOS $14AB restores cluster cursor to cluster 0
                buf = bytearray()
                pos = position
                rem = n
                while rem > 0:
                    sec = pos // 512
                    off = pos % 512
                    take = min(rem, 512 - off)
                    slot = self._lru_load(
                        ("DATA", name, sec),
                        lambda s=sec: disk[s * 512 : s * 512 + 512].ljust(512, b"\0"),
                    )
                    buf.extend(slot[1][off : off + take])
                    pos += take
                    rem -= take
                cpu.set_memory_block(ix, bytes(buf))
                entry[1] += n
                ms = 0.4
                out = {"bc": n}
            elif operation == 0x9E:
                assert ix >= 0x8000
                data = bytes(cpu.memory[ix : ix + bc])
                if position + bc > len(disk):
                    disk.extend(bytes(position + bc - len(disk)))
                pos = position
                idx = 0
                while idx < bc:
                    sec = pos // 512
                    off = pos % 512
                    take = min(bc - idx, 512 - off)
                    slot = self._lru_load(
                        ("DATA", name, sec),
                        lambda s=sec: disk[s * 512 : s * 512 + 512].ljust(512, b"\0"),
                    )
                    slot[1][off : off + take] = data[idx : idx + take]
                    slot[0] = True
                    idx += take
                    pos += take
                entry[1] += bc
                self.writes += 1
                ms = 19.5 * bc / (2 * KIB) + 0.5
                out = {"bc": bc}
            elif operation == 0xA2:
                assert self.caps == 0x80
                disk[size:] = b"\xdb" * max(0, size - len(disk))
                # NextZXOS $37F1 writes 1 byte at size-1, dirtying FAT + last sector
                # and leaving the handle's current-cluster cursor at the last cluster.
                self._lru_load(("FAT", 0), lambda: bytes(512))[0] = True
                if size > 0:
                    last_sec = (size - 1) // 512
                    slot = self._lru_load(
                        ("DATA", name, last_sec),
                        lambda s=last_sec: disk[s * 512 : s * 512 + 512].ljust(512, b"\0"),
                    )
                    slot[1][(size - 1) % 512] = 0x5A
                    slot[0] = True
                    entry[2] = True
                ms = 16 * size / (256 * KIB)
            elif operation == 0x9F:
                assert ix & 0xFF == cpu.hl & 0xFF == 0 and size <= len(disk)
                entry[1] = size
            elif operation == 0x85:
                assert position == 0 and de == 1
                assert not entry[2], "DISK_FILEMAP called while cluster cursor is at EOF!"
                self._lru_load(("FAT", 0), lambda: bytes(512))
                start, _, sectors = card.map(name)[0]
                start += faults.get("wrong_map", 0)
                cpu.memory[ix : ix + 6] = struct.pack("<IH", start, min(sectors, 0xFFFF))
                kind = faults.get("card_kind", 2)
                out, ms = {"a": kind, "de": 0, "hl": ix + 6}, 4
            else:
                raise AssertionError(f"Unexpected esxDOS call {operation:02X}")
        self.job = dict(left=max(1, int(ms * MS) // LOOP), before=0, masked=0,
                        out=out, failed=failed)
        self.delay_next()

    def delay_done(self) -> None:
        job, cpu = self.job, self.cpu
        if job["left"]:
            return self.delay_next()
        cpu.iff1 = cpu.iff2 = True
        cpu.bc = cpu.de = cpu.hl = cpu.ix = 0xDEAD  # what NextZXOS does not promise
        for name, value in job["out"].items():
            setattr(cpu, name, value)
        self.ret(carry=job["failed"])

    # ------------------------------------------------------------ scenario
    def transfer(self, size: int | None = None, *, seconds: float = 60, crc=None) -> str:
        data = self.data
        size = len(data) if size is None else size
        self.payload = data
        self.data = (b"LAIN" + struct.pack("<IH", size, crc16(data) if crc is None else crc)
                     + b"FN" + bytes((1, 1, len(PATH))) + PATH + data)
        self.position = 0
        for name in ("file_opened", "hdr_phase", "hdr_pos", "fn_pos", "meta_pos", "name_pos",
                     "discard_mode", "batch_curr", "operation_state_active", "probe_mode",
                     "manifest_mode", "cancel_mode", "update_mode"):
            self.poke("Wifi." + name, 0)
        start = self.at("Wifi.recv_zero_start")  # as recv does after any abort
        self.poke("Wifi.recv_zero_start", 0, self.at("Wifi.recv_zero_end") - start)
        self.poke("Wifi.queue_manifest_loaded", 1)
        # receive() enters inside a payload; the header is parsed instead.
        result = self.receive(0, seconds=seconds, **{
            "Wifi.hdr_phase": 0, "Wifi.file_opened": 0, "Wifi.batch_curr": 0,
            "EsxDOS.fhandle": 255})
        if result == "complete":
            self.call("EsxDOS.closeOnly")
            assert not self.cpu.f & 1
        return result

    def again(self, data: bytes) -> str:
        self.data = data
        self.pending.clear()
        self.fifo.clear()
        self.poke("Uart._rx_errors", 0)
        self.calls.clear()
        return self.transfer()

    def asked(self) -> list[int]:
        return [call[0] for call in self.calls]


class LegacyNextZXOS(NextZXOS):
    """An old ESP-AT without passive receive: q3f1k, one block per OK.

    The sender marks a file FB, after seeing b2, to use blocks of 2 KiB.
    """

    def at(self, name: str) -> int:  # nothing is asked for: the header comes by itself
        start = "Wifi.recv_no_ui"
        return super().at(start if name == start + ".passiveRequest" else name)

    def receive(self, *args, **state) -> str:
        self.poke("Wifi.legacy_flow_mode", 1)
        self.credits = 0
        if self.faults.get("block") == 2 * KIB:
            assert self.data[10:12] == b"FN"
            self.data = self.data[:10] + b"FB" + self.data[12:]
        self.active(len(self.data) - len(self.payload), MS)  # the LAIN header
        return super().receive(*args, **state)

    def active(self, count: int, delay: int) -> None:
        end = self.position + count
        while self.position < min(end, len(self.data)):
            size = min(self.faults.get("segment", 1460), end - self.position)
            chunk = self.data[self.position : self.position + size]
            self.position += len(chunk)
            self.queue(b"\r\n+IPD,0,%d:" % len(chunk) + chunk, delay)

    def command(self, line: bytes) -> None:
        assert not line.startswith(b"AT+CIPRECV"), line
        if line != b"OK":
            return super().command(line)
        assert not self.pending and not self.fifo  # the block before is read whole
        self.credits += 1
        self.pulls += 1
        self.queue(b"\r\nRecv 4 bytes\r\n\r\nSEND OK\r\n", MS)
        if self.pulls == self.faults.get("closed_at"):
            return self.queue(b"0,CLOSED\r\n", MS)
        self.active(self.faults.get("block", KIB), self.faults.get("round_trip", 3 * MS))


@unittest.skipUnless(z80, "needs the z80 CPU model package")
class NextDirect(unittest.TestCase):
    def received(self, model: NextZXOS, data: bytes, *, direct: bool) -> None:
        self.assertEqual(model.view("BIG.BIN"), data)
        self.assertEqual(model.peek("Wifi.crc_cur", 2), crc16(data))
        self.assertEqual((model.card.foreign, model.handles, model.caps), ([], {}, 0))
        self.assertEqual((model.overflows, model.peek("Uart._rx_errors")), (0, 0))
        self.assertEqual(model.peek("EsxDOS.direct"), 0)
        self.assertEqual(model.peek("EsxDOS.fhandle"), 255)
        self.assertEqual(model.page, NORMAL)
        self.assertEqual(bool(model.card.writes), direct)
        if direct:
            self.assertEqual(bytes(model.disk["BIG.BIN"]), data)

    def receive(self, data: bytes, *, direct: bool = True, **faults) -> NextZXOS:
        model = NextZXOS(data, **faults)
        self.assertEqual(model.transfer(), "complete")
        self.received(model, data, direct=direct)
        return model

    def test_a_large_file_goes_to_the_card_and_is_faster(self):
        data = payload(200 * KIB + 700)
        model = self.receive(data)
        self.assertEqual(model.card.writes, (len(data) - 1) // 512 - 1)  # Path A: all but sector 0 and last
        self.assertEqual(model.cmd25_opens, 1)  # single open CMD25 across all 2 KiB chunks
        self.assertEqual(model.writes, 3)  # marker, last sector/tail, sector 0
        self.assertEqual(model.arms, 0)
        plain = self.receive(data, direct=False, driver=False)
        self.assertGreater(plain.arms, 90)
        self.assertLess(model.now, plain.now * 0.75)

    def test_verified_drive_skips_marker_and_reopen_from_4kib(self):
        # File 1 (Path A) proves DISK_FILEMAP once on the drive; subsequent
        # >= 4 KiB files (Path B) use F_READ(1)+F_SEEK(0)+DISK_FILEMAP with
        # one open CMD25 for sectors 0..N-2 and a single F_WRITE for sector N-1.
        first = payload(4 * KIB)
        model = self.receive(first)
        self.assertIn(0x9A, model.asked())  # Path A reopened RW
        self.assertEqual(model.card.writes, 6)  # sectors 1..6 (0 via DiskEnd, 7 via .full)
        self.assertEqual(sum(c[2] >> 16 for c in model.calls if c[0] == 0x9E), 16 + 512 + 512)
        for size in (4 * KIB, 4 * KIB + 1, 8 * KIB, 16 * KIB, 30001, 30 * KIB, 64 * KIB):
            with self.subTest(size=size):
                data = payload(size)
                model.writes = 0
                model.card.writes = 0
                model.cmd25_opens = 0
                self.assertEqual(model.again(data), "complete")
                self.received(model, data, direct=True)
                self.assertNotIn(0x9A, model.asked())
                self.assertIn(0x9D, model.asked())
                self.assertEqual(
                    sum(c[2] >> 16 for c in model.calls if c[0] == 0x9E),
                    (size % 512) or 512,
                )
                self.assertEqual(model.card.writes, (size - 1) // 512)
                self.assertEqual(model.cmd25_opens, 1)

    def test_path_b_refuses_on_read_failure_or_card_mismatch(self):
        first = payload(8 * KIB)
        for fault in (dict(refuse=(0x9D,)), dict(card_kind=3, card_id=0xFD)):
            with self.subTest(fault=fault):
                model = self.receive(first)
                model.faults = fault
                model.card.writes = 0
                self.assertEqual(model.again(first), "complete")
                self.received(model, first, direct=False)
                # Refusal sticks for the session without retrying M_SETCAPS.
                model.faults = {}
                self.assertEqual(model.again(first), "complete")
                self.received(model, first, direct=False)
                self.assertNotIn(0x91, model.asked())

    def test_every_size_and_split_ends_with_the_same_bytes(self):
        whole = (4 * KIB, 4 * KIB + 1, 30 * KIB, 32 * KIB, 32 * KIB + 1, 40 * KIB, 40 * KIB + 511, 40 * KIB + 513)
        cases = [(size, None) for size in whole]
        cases += [(50 * KIB + 77, lambda pull: 1460 if pull % 3 == 0 else 2048),
                  (40 * KIB, lambda pull: (238, 494, 750, 1774)[pull % 4]),
                  (33 * KIB, lambda pull: 100 if pull < 9 else 2048),
                  (36 * KIB, lambda pull: 512 + 22 if pull == 1 else 512)]
        for size, sizes in cases:
            with self.subTest(size=size, split=bool(sizes)):
                self.receive(payload(size), **({"sizes": sizes} if sizes else {}))

    def test_small_files_keep_f_write(self):
        for size in (1, 512, 2 * KIB, 4 * KIB - 1):
            with self.subTest(size=size):
                model = self.receive(payload(size), direct=False)
                self.assertNotIn(0xA2, model.asked())

    def test_the_rest_of_a_file_in_pieces_goes_through_f_write(self):
        data = payload(90 * KIB + 5)
        for first in (7, 32, 64, 99, 180):
            with self.subTest(first=first):
                model = self.receive(data, pieces=(first, 40, 10_000))
                self.assertEqual(model.card.writes, first - 1)
                self.assertEqual(model.arms > 0, first < 180)

    def test_small_pieces_cost_only_that_file(self):
        data = payload(60 * KIB)
        model = self.receive(data, direct=False, pieces=(6, 10_000))
        model.faults.pop("pieces")
        self.assertEqual(model.again(data), "complete")
        self.received(model, data, direct=True)

    def test_any_doubt_returns_to_f_write_for_the_session(self):
        data = payload(60 * KIB + 9)
        cases = dict(
            old_system=dict(refuse=(0x91,)),
            no_truncate=dict(refuse=(0xA2,)),
            no_map=dict(refuse=(0x85,)),
            byte_card=dict(card_kind=0),
            wrong_map=dict(wrong_map=7),
            one_off=dict(wrong_map=1),
        )
        for name, faults in cases.items():
            with self.subTest(name):
                model = self.receive(data, direct=False, **faults)
                self.assertGreater(model.arms, 20)
                self.assertEqual(model.again(data), "complete")
                self.received(model, data, direct=False)
                self.assertNotIn(0x91, model.asked())

    def test_a_slow_card_is_ready_before_anything_else_uses_it(self):
        for busy in (5, 40, 240):  # ms after the end of a write; 250 is the most allowed
            for size in (40 * KIB, 40 * KIB + 5, 50 * KIB + 700):
                with self.subTest(busy=busy, size=size):
                    self.receive(payload(size), card_busy=busy * MS)

    def test_the_second_card(self):
        self.receive(payload(40 * KIB), card_kind=3, card_id=0xFD)

    def test_a_card_error_deletes_the_file_and_later_ones_use_f_write(self):
        data = payload(80 * KIB)
        for fault in (dict(card_reject=50), dict(card_stall=50), dict(card_stall=48)):
            with self.subTest(fault):
                model = NextZXOS(data, **fault)
                self.assertEqual(model.transfer(), "aborted")
                self.assertEqual((model.disk, model.handles), ({}, {}))
                self.assertEqual(model.card.foreign, [])
                writes = model.card.writes
                self.assertEqual(model.again(data), "complete")
                self.assertEqual(model.view("BIG.BIN"), data)
                self.assertEqual(model.card.writes, writes)

    def test_break_or_a_closed_link_leaves_the_card_to_nextzxos(self):
        data = payload(120 * KIB)
        cases = [dict(break_at=ms * MS) for ms in range(200, 700, 47)]
        cases += [dict(closed_at=pull) for pull in (2, 9, 40)]
        for fault in cases:
            with self.subTest(fault):
                model = NextZXOS(data, **fault)
                self.assertEqual(model.transfer(), "aborted")
                self.assertEqual((model.disk, model.handles), ({}, {}))
                self.assertEqual(model.caps, 0)
                self.assertTrue(model.quiet())
                model.faults.clear()
                self.assertEqual(model.again(data), "complete")
                self.received(model, data, direct=True)

    def test_a_file_that_cannot_be_reopened_is_an_error(self):
        model = NextZXOS(payload(40 * KIB), refuse=(0x9A,))
        self.assertEqual(model.transfer(), "aborted")
        self.assertEqual((model.disk, model.handles), ({}, {}))

    def test_an_old_esp_without_passive_receive(self):
        data = payload(200 * KIB + 700)
        cases = [(size, {}) for size in (32 * KIB, 32 * KIB + 1, 40 * KIB + 513)]
        cases += [(len(data), {}), (40 * KIB + 7, dict(segment=536)),
                  (40 * KIB + 7, dict(segment=KIB)), (40 * KIB, dict(segment=512)),
                  (40 * KIB, dict(round_trip=0)), (40 * KIB, dict(card_kind=3, card_id=0xFD)),
                  (90 * KIB + 5, dict(pieces=(99, 40, 10_000)))]
        for block in (KIB, 2 * KIB):
            for size, faults in cases:
                with self.subTest(block=block, size=size, faults=faults):
                    model = LegacyNextZXOS(data[:size], block=block, **faults)
                    self.assertEqual(model.transfer(), "complete")
                    self.received(model, data[:size], direct=True)
                    self.assertEqual(model.credits, -(-size // block))
                    self.assertEqual(model.arms, 0)

    def test_an_old_esp_keeps_f_write_serial(self):
        data = payload(4 * KIB - 1)
        for block in (KIB, 2 * KIB):
            for size in (1, KIB - 1, KIB, KIB + 1, 2 * KIB, 3 * KIB, 3 * KIB + 1, len(data)):
                for faults in ({}, dict(segment=536), dict(segment=KIB), dict(segment=512), dict(round_trip=0)):
                    with self.subTest(block=block, size=size, faults=faults):
                        model = LegacyNextZXOS(data[:size], block=block, **faults)
                        self.assertEqual(model.transfer(), "complete")
                        self.received(model, data[:size], direct=False)
                        self.assertEqual(model.credits, -(-size // block))
                        # Active q3f1k keeps F_WRITE serial so early credits never race the 512 B FIFO.
                        self.assertEqual(model.arms, 0)

    def test_an_old_esp_survives_28mhz_m1_wait_states_without_overflow(self):
        prev_byte = test_next_overlap.BYTE
        test_next_overlap.BYTE = 115
        try:
            for size, direct in ((3584, False), (30 * KIB, True)):
                data = payload(size)
                for seg in (1460, 1024, 536, 512):
                    for rt in (0, 3 * MS, 20 * MS):
                        with self.subTest(size=size, seg=seg, rt=rt // MS):
                            model = LegacyNextZXOS(data, block=2 * KIB, segment=seg, round_trip=rt)
                            self.assertEqual(model.transfer(), "complete")
                            self.received(model, data, direct=direct)
                            self.assertEqual(model.arms, 0)
                            self.assertEqual(model.overflows, 0)
        finally:
            test_next_overlap.BYTE = prev_byte

    def test_an_old_esp_after_a_failure(self):
        data = payload(80 * KIB)
        for block in (KIB, 2 * KIB):
            for fault in (dict(card_reject=50), dict(card_stall=50), dict(closed_at=2),
                          dict(closed_at=20), dict(break_at=300 * MS), dict(break_at=451 * MS),
                          dict(pieces=(6, 10_000), break_at=300 * MS),
                          dict(pieces=(6, 10_000), closed_at=9)):
                with self.subTest(fault, block=block):
                    model = LegacyNextZXOS(data, block=block, **fault)
                    self.assertEqual(model.transfer(), "aborted")
                    self.assertEqual((model.disk, model.handles, model.caps), ({}, {}, 0))
                    self.assertEqual(model.card.foreign, [])
                    if "break_at" in fault:
                        self.assertIn(b"CA", model.commands)
                        self.assertTrue(model.cancel_clean)
                    model.faults = {"block": block}
                    self.assertEqual(model.again(data), "complete")
                    self.assertEqual(model.view("BIG.BIN"), data)

    def test_very_large_files_get_sixteen_mib_at_first(self):
        model = NextZXOS(payload(64 * KIB), closed_at=20)
        self.assertEqual(model.transfer(40 << 20), "aborted")
        self.assertIn((0xA2, 1, 1 << 24), model.calls)
        # The seek after a full 16 MiB piece, and after the largest 24-bit one.
        for area in (0x8000, 0x7FFF, 0x0041):
            with self.subTest(area=area):
                model = NextZXOS(payload(40 * KIB), closed_at=10)
                model.transfer()
                memory, at = bytearray(model.pages[PAGE]), model.driver
                for name, value, size in (("d_state", 1, 1), ("d_left", 0, 2),
                                          ("d_area", area, 2), ("d_handle", 1, 1)):
                    start = at[name] - 0x4000
                    memory[start : start + size] = value.to_bytes(size, "little")
                model.pages[PAGE] = bytes(memory)
                model.disk["BIG.BIN"] = bytearray(1 << 24)
                model.handles = {1: ["BIG.BIN", 0, False]}
                model.poke("EsxDOS.direct", 1)
                model.poke("EsxDOS.fhandle", 1)
                model.cpu.hl, model.cpu.bc = model.at("buffer"), 300
                model.calls.clear()
                model.call("EsxDOS.writeChunkPtr")
                self.assertEqual(model.calls, [(0x9F, 1, area * 512), (0x9E, 1, model.calls[1][2])])
                self.assertEqual(model.handles[1][1], area * 512 + 300)
                self.assertEqual(model.peek("EsxDOS.direct"), 0)


if __name__ == "__main__":
    unittest.main()
