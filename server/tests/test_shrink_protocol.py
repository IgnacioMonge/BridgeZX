"""Binary path, disk and admission contracts; build Classic and Next first.

Only F_GETFREE and presentation are stubbed. These checks make no SD, UART,
interrupt or timing claims and need no historical checkout or report artifacts.
"""

import copy
import itertools
import re
import unittest

import test_control_execution
from z80_control import Cpu


class DiskCpu(Cpu):
    """Expose the documented F_GETFREE firmware boundary to the binary runner."""

    def step(self):
        if self.mem[self.pc:self.pc + 2] == b"\xfd\x21":  # LD IY,nn
            self.iy = int.from_bytes(self.mem[self.pc + 2:self.pc + 4], "little")
            self.pc += 4
            self.steps += 1
        elif self.mem[self.pc:self.pc + 2] == b"\xdd\xe1":  # POP IX
            self.pop()
            self.pc += 2
            self.steps += 1
        elif self.mem[self.pc] == 0xCF:  # RST 8; inline esxDOS function
            assert self.mem[self.pc + 1] == 0xB1, "unexpected disk operation"
            assert self.iy == 0x5C3A
            self.syscalls.append((self.r[7], 0xB1))
            self.pair(0, self.free_blocks >> 16)
            self.pair(1, self.free_blocks & 0xFFFF)
            self.r[7] = 0x42 if self.disk_error else 0
            self.f = int(self.disk_error)
            self.pc += 2
            self.steps += 1
        else:
            super().step()


class TestShrinkProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_control_execution.TestControlExecution.setUpClass()
        cls.templates = (DiskCpu(False), DiskCpu(True))

    def cpu(self, next_uart):
        cpu = copy.copy(self.templates[next_uart])
        cpu.mem = bytearray(cpu.mem)
        cpu.r = list(cpu.r)
        cpu.alt = list(cpu.alt)
        cpu.hooks = {}
        cpu.syscalls = []
        cpu.iy = None
        return cpu

    # Classic 8.3, Classic with esxDOS 0.9.0+, and Next.
    PATH_MODES = ((False, False), (False, True), (True, False))

    def check_path(self, next_uart, path, lfn=False):
        parts = path.split(b"/")
        accepted = 1 <= len(path) <= 127 and all(parts)
        if next_uart or lfn:
            accepted = accepted and all(
                not part.startswith(b".") and not part.endswith((b".", b" ")) and
                all(32 <= c < 127 and c not in b'\\*?<>|":' for c in part)
                for part in parts)
        else:
            accepted = accepted and all(
                re.fullmatch(rb"[A-Z0-9_]{1,8}(?:\.[A-Z0-9_]{1,3})?", part)
                for part in parts)
        cpu = self.cpu(next_uart)
        if lfn:
            cpu.write("Wifi.probe_lfn", ord("l"))
        cpu.mem[0x6000:0x6100] = b"\xcc" * 256
        cpu.mem[0x6000:0x6000 + len(path)] = path
        dest = cpu.addr("EsxDOS.path_buf")
        cpu.mem[dest - 1:dest + 129] = b"\xa5" * 130
        cpu.pair(2, 0x6000)
        cpu.pair(0, len(path) << 8 | 0x5A)
        cpu.f = 65
        sp = cpu.sp
        cpu.run("EsxDOS.buildPathBuf")
        self.assertEqual(cpu.sp, sp)
        self.assertEqual(bool(cpu.f & 1), not accepted)
        if accepted:
            self.assertEqual(cpu.mem[dest:dest + len(path) + 1], path + b"\0")
        else:
            self.assertEqual(cpu.r[7], cpu.addr("EsxDOS.ESXDOS_INTERNAL_BAD_PATH"))
        self.assertEqual((cpu.mem[dest - 1], cpu.mem[dest + 128]), (0xA5, 0xA5))

    def test_path_byte_alphabet_in_component_positions(self):
        for (next_uart, lfn), value in itertools.product(self.PATH_MODES, range(256)):
            byte = bytes([value])
            for path in (byte, b"A" + byte, b"A." + byte, b"DIR/" + byte + b"A"):
                with self.subTest(next_uart=next_uart, lfn=lfn, path=path):
                    self.check_path(next_uart, path, lfn)

    def test_path_component_and_total_length_boundaries(self):
        paths = (b"", b"A.", b".", b"..", b"A..B", b"/A", b"A/", b"A//B",
                 b"A/./B", b"A/../B", b"A/.B", b"a.txt", b"A B.TXT",
                 b" A", b"A ", b"ABCDEFGH.XYZ", b"ABCDEFGHI.XYZ",
                 b"ABCDEFGH.WXYZ", b"ABCDEFGH/ABCDEFGH.XYZ",
                 b"SYS./X", b"BIN/BRZX.BIN.", b"Long Dir Name/Created long name.txt",
                 *(b"A" * n for n in (7, 8, 9, 126, 127, 128, 255)),
                 *(b"A/" * 63 + tail for tail in (b"A", b"AA", b"")))
        for (next_uart, lfn), path in itertools.product(self.PATH_MODES, paths):
            with self.subTest(next_uart=next_uart, lfn=lfn, path=path):
                self.check_path(next_uart, path, lfn)

    def check_disk(self, next_uart, entry, required, free, error, have, virtual):
        cpu = self.cpu(next_uart)
        cpu.free_blocks, cpu.disk_error = free, error
        cpu.write("EsxDOS.disk_free", 0x12345678, 4)
        cpu.write("EsxDOS.disk_have_free", have)
        cpu.write("EsxDOS.disk_virtual", virtual)
        cpu.write("EsxDOS.disk_total", 0x23456789, 4)
        cpu.pair(0, 0xABCD)
        cpu.pair(1, required >> 16)
        cpu.pair(2, required & 0xFFFF)
        cpu.r[7], cpu.f = ord("*"), 65
        sp = cpu.sp
        cpu.run("EsxDOS." + entry)
        self.assertEqual(cpu.sp, sp)
        self.assertEqual(cpu.syscalls, [(ord("*"), 0xB1)])
        sentinel = free == 0x7FFFFFFF
        cached = not error and not sentinel
        self.assertEqual(cpu.read("EsxDOS.disk_free", 4), free if cached else 0x12345678)
        self.assertEqual(cpu.read("EsxDOS.disk_have_free"), 1 if cached else have)
        self.assertEqual(cpu.read("EsxDOS.disk_virtual"),
                         1 if entry == "refreshDiskFree" and not error and sentinel else virtual)
        self.assertEqual(cpu.read("EsxDOS.disk_total", 4), 0x23456789)
        if entry == "checkDiskSpace":
            expected = (cpu.addr("EsxDOS.ESXDOS_INTERNAL_DISK_QUERY") if error else
                        int(free < (required + 511) // 512))
            self.assertEqual(cpu.r[7], expected)
        else:
            self.assertEqual(bool(cpu.f & 1), error)

    def test_virtual_disk_sentinel_requires_every_byte(self):
        sentinel = 0x7FFFFFFF
        values = {sentinel}
        for shift, byte in itertools.product((0, 8, 16, 24), range(256)):
            values.add((sentinel & ~(255 << shift)) | byte << shift)
        for next_uart, entry, free in itertools.product(
                (False, True), ("checkDiskSpace", "refreshDiskFree"), sorted(values)):
            with self.subTest(next_uart=next_uart, entry=entry, free=free):
                self.check_disk(next_uart, entry, 513, free, False, 0, 0)

    def test_disk_space_rounds_up_at_512_byte_boundaries(self):
        requirements = (0, 1, 511, 512, 513, 65535, 65536, 65537,
                        0x1FFFFF, 0x200000, 0x200001, 0x1FFFFFE, 0x2000000, 0x2000001, 0xFFFFFFFF)
        for next_uart, required in itertools.product((False, True), requirements):
            need = (required + 511) // 512
            for free, have, virtual in itertools.product(
                    {0, max(0, need - 1), need, need + 1, 0x7FFFFFFF}, (0, 1), (0, 1)):
                with self.subTest(next_uart=next_uart, required=required, free=free,
                                  have=have, virtual=virtual):
                    self.check_disk(next_uart, "checkDiskSpace", required, free,
                                    False, have, virtual)

    def test_disk_refresh_and_failures_preserve_cache_and_flags(self):
        for next_uart, entry, free, error, have, virtual in itertools.product(
                (False, True), ("checkDiskSpace", "refreshDiskFree"),
                (0, 1, 0x7FFFFFFF, 0xFFFFFFFF), (False, True), (0, 1), (0, 1)):
            with self.subTest(next_uart=next_uart, entry=entry, free=free,
                              error=error, have=have, virtual=virtual):
                self.check_disk(next_uart, entry, 513, free, error, have, virtual)

    def test_manifest_admission_keeps_control_and_data_routes_separate(self):
        stops = ("Wifi_ProtoAbort", "consumeChunk.p3_reject_unrelated",
                 "OpenHierarchicalFile", "EsxDOS.prepareUpdateFile",
                 "StartQueueManifest", "StartCancelFrame")
        names = ((b"FILE.TXT", 1), (b"BRZX", 1), (b"brzx", 1),
                 (b"BRXQUEUE", 0), (b"BRXQUEUE", 1),
                 (b"BRXCANCEL", 0), (b"BRXCANCEL", 1))
        for next_uart, manifest, active, (name, index) in itertools.product(
                (False, True), (0, 1), (0, 1), names):
            with self.subTest(next_uart=next_uart, manifest=manifest, active=active,
                              name=name, index=index):
                cpu = self.cpu(next_uart)
                for symbol, value in (("queue_manifest_loaded", manifest),
                                      ("operation_state_active", active), ("update_mode", 0),
                                      ("batch_curr", index), ("batch_total", 1)):
                    cpu.write(symbol, value)
                cpu.write("xfer_rem_lo", 512, 4)
                cpu.write("total_size_lo", 512, 4)
                start = cpu.addr("fname_buf")
                cpu.mem[start:start + len(name) + 1] = name + b"\0"
                for routine in ("UI.QueueDrawCurrentFile",
                                "UI.QueueDrawListeningStatus", "UI.showStatusReceivingFile",
                                "Display.showStatus", "EsxDOS.homeDrive", "EsxDOS.getCurrentDir"):
                    cpu.hook(routine)
                # Budget arithmetic is outside envelope admission; classifiers run.
                cpu.hook("ValidateManifestBudget", lambda c: setattr(c, "f", 0))
                rejected = "consumeChunk.p3_reject_unrelated" if active else "Wifi_ProtoAbort"
                if manifest and index:
                    expected = "OpenHierarchicalFile"
                elif name == b"BRZX":
                    expected = rejected if active else "EsxDOS.prepareUpdateFile"
                elif name == b"BRXQUEUE":
                    expected = "StartQueueManifest" if index == 0 else rejected
                elif name == b"BRXCANCEL":
                    expected = "StartCancelFrame"
                else:
                    expected = rejected
                self.assertEqual(cpu.run("consumeChunk.p3_normal", stops), expected)
                self.assertEqual(cpu.read("queue_manifest_loaded"), manifest)
                self.assertEqual(cpu.read("operation_state_active"), active)
                self.assertEqual(cpu.read("update_mode"), int(expected == "EsxDOS.prepareUpdateFile"))


if __name__ == "__main__":
    unittest.main()
