"""Execute the Classic wordmark banner and compare it with its artwork."""

import re
import subprocess
import sys
import unittest
from pathlib import Path

from test_sender_execution import SenderCpu
from z80_control import Cpu

SERVER = Path(__file__).resolve().parents[1]
ART = (SERVER / "banner_logo.txt").read_text(encoding="ascii").split()
NL = "\n"
BADGE_X = 216  # first pixel of the badge's bottom row (cell 27)


def scanline(cpu, y, first=0, count=32):
    a = 0x4000 | (y & 0xC0) << 5 | (y & 7) << 8 | (y & 0x38) << 2
    return bytes(cpu.mem[a + first : a + first + count])


def art(y, first=0, count=16):
    row = ART[y][first * 8 : (first + count) * 8]
    return bytes(
        int(row[i : i + 8].replace("#", "1").replace(".", "0"), 2)
        for i in range(0, len(row), 8)
    )


class BannerCpu(SenderCpu):
    """Supply the FAT driver's F_STAT result and return from a frame IRQ."""
    def step(self):
        op = self.mem[self.pc:self.pc + 2]
        if op == b"\xcf\xac":
            assert self.iy == 0x5C3A and self.r[7] == ord("*")
            assert self.ix == self.pair(2)
            assert bytes(self.mem[self.ix:]).split(b"\0", 1)[0] == b"/BRZX.LFNX"
            self.esx_calls.append(0xAC)
            self.f, self.r[7] = self.stat_result
            self.pc += 2
        elif op == b"\xed\x4d":  # RETI
            self.pc = self.pop()
        else:
            super().step()


class TestBannerLogoExecution(unittest.TestCase):
    def test_generated_include_matches_the_artwork(self):
        subprocess.run(
            [sys.executable, str(SERVER / "banner_logo.py"), "--check"],
            check=True,
        )

    def test_wordmark_pixels_and_cyan_cells(self):
        cpu = Cpu()
        cpu.mem[0x5800:0x5840] = bytes([0x47] * 64)  # startup banner attributes
        self.assertIsNone(cpu.run("drawLogo", ("Wifi_ProtoAbort",)))
        for y in range(16):
            self.assertEqual(scanline(cpu, y, 0, 16), art(y), y)
            self.assertEqual(scanline(cpu, y, 16, 16), bytes(16), y)
        self.assertEqual(scanline(cpu, 16), bytes(32))  # drawLogo leaves the rule alone
        for row in (0, 1):
            attrs = cpu.mem[0x5800 + row * 32 : 0x5800 + row * 32 + 32]
            self.assertEqual(attrs[:11], bytes([0x47 if row else 0x07] * 11), row)
            self.assertEqual(attrs[11:16], bytes([0x45 if row else 0x05] * 5), row)
            self.assertEqual(attrs[16:], bytes([0x47] * 16), row)
        # "bridge" stays left of the cyan cells and "zx" inside them.
        for y in range(16):
            self.assertFalse(any(art(y)[16:]))
        self.assertTrue(any(art(y, 11, 5) != bytes(5) for y in range(16)))

    def test_failed_version_query_keeps_short_names(self):
        cpu = BannerCpu()

        def failed_version(c):
            c.pair(2, 0x0900)
            c.f = 1

        cpu.hook("EsxDOS.queryDosVersion", failed_version)
        cpu.hook("UI.drawStr64At")
        cpu.hook("UI.putChar64")
        cpu.run("drawBannerPlatform")
        self.assertEqual(cpu.esx_calls, [])
        self.assertEqual(cpu.read("Wifi.probe_lfn"), ord("s"))
        self.assertEqual(cpu.read("Wifi.LFN_NOTICE_TICKS"), 0)

    def test_lfn_notice_above_bottom_rule_expires_after_150_frames(self):
        for version, stat, active in (
            (0, None, False),
            (0x0890, None, False),
            (0x1000, (1, 5), True),
            (0x0900, (1, 7), False),   # short-name mode
            (0x0900, (1, 6), False),   # I/O error
            (0x0900, (1, 5), True),    # valid long name, missing file
            (0x0900, (0, 7), True),    # the probe file already exists
        ):
            with self.subTest(version=version, stat=stat):
                cpu = BannerCpu()
                cpu.stat_result = stat
                cpu.hook("EsxDOS.queryDiskUsage")
                cpu.hook("drawDiskUsage")

                def dos_version(c):
                    c.pair(2, version)
                    c.f = 0

                cpu.hook("EsxDOS.queryDosVersion", dos_version)
                cpu.mem[0x5800:0x5B00] = bytes([0x47]) * 768
                cpu.run("Display.drawStatusSeparator")
                cpu.run("drawBannerMeta")
                self.assertEqual(cpu.esx_calls, [0xAC] if stat else [])
                reply = bytes(cpu.mem[cpu.addr("Wifi.probe_payload"):cpu.addr("Wifi.probe_payload_end")])
                self.assertTrue(reply.endswith(b",lfn\r\n" if version >= 0x0900 else b",sfn\r\n"), reply)
                self.assertEqual(cpu.read("Wifi.LFN_NOTICE_TICKS"), 150 if active else 0)
                self.assertFalse(any(any(scanline(cpu, y)) for y in range(8)))
                def lower_ink():
                    return {(x, y) for y in range(160, 176) if y != 173
                            for x in range(256)
                            if scanline(cpu, y)[x // 8] & (128 >> (x % 8))}
                ink = lower_ink()
                if active:
                    xs, ys = zip(*ink)
                    self.assertEqual((min(xs), max(xs), min(ys), max(ys)),
                                     (204, 254, 167, 171))
                else:
                    self.assertFalse(ink)
                cpu.run("UI.QueueClearLowerPanel")
                cpu.run("UI.Wifi_UiClearTransferArea")
                self.assertEqual(lower_ink(), ink)
                self.assertEqual(scanline(cpu, 173), bytes([255]) * 32)
                self.assertTrue(any(any(scanline(cpu, y, 16)) for y in range(8, 16)))
                if active:
                    msg = cpu.addr("msg_lfn_supported")
                    self.assertEqual(cpu.mem[msg:msg + 14], b"LFN SUPPORTED\0")

                start = cpu.addr("Wifi.setup_im2.isr_data")
                end = cpu.addr("Wifi.setup_im2.isr_end")
                irq = cpu.addr("Wifi.IM2_ISR")
                cpu.mem[irq:irq + end - start] = cpu.mem[start:end]
                before = bytes(cpu.mem[0x4000:0x5B00])
                for _ in range(149):
                    cpu.run("Wifi.IM2_ISR")
                self.assertEqual(cpu.mem[0x4000:0x5B00], before)
                if stat == (0, 7):
                    # An immediate transfer replaces the notice.
                    cpu.run("UI.DrawEmptyBar")
                    self.assertEqual(cpu.read("Wifi.LFN_NOTICE_TICKS"), 0)
                    for y in range(152, 176):  # the dotted scale and the rule
                        dots = b"\x88" if y in (152, 159, 166) else b"\0"
                        self.assertEqual(scanline(cpu, y), b"\xff" * 32 if y == 173 else dots * 30 + b"\0\0", y)
                else:
                    # Guard pixels left of the first glyph and above the footer.
                    cpu.mem[0x5799] |= 0xF0
                    cpu.mem[0x54BF] = 0xA5
                expected = bytearray(cpu.mem[0x4000:0x5B00])
                if active and stat != (0, 7):
                    for x, y in ink:
                        offset = ((y & 0xC0) << 5 | (y & 7) << 8 |
                                  (y & 0x38) << 2 | x // 8)
                        expected[offset] &= ~(128 >> (x % 8))
                cpu.run("Wifi.IM2_ISR")
                self.assertEqual(cpu.mem[0x4000:0x5B00], expected)
                self.assertEqual(cpu.read("Wifi.LFN_NOTICE_TICKS"), 0)
                self.assertEqual(cpu.read("Wifi.IM2_TICKS", 2), 150)

    def test_tail_of_the_g_survives_every_top_rule_repaint(self):
        cpu = Cpu()
        for _ in range(2):
            self.assertIsNone(cpu.run("drawTopRule"))
            self.assertEqual(scanline(cpu, 16, 0, 16), art(16))
            self.assertEqual(scanline(cpu, 16, 16, 16), b"\xff" * 16)
        queue = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        # Both repaint paths share the routine: the status wipe falls into it.
        self.assertIn(
            "call clearTopStatusField\n", queue.split("drawTopRule:", 1)[0][-400:]
        )
        self.assertIn(
            "call drawTopRule", queue.split("QueueEnsureTopChrome:", 1)[1][:400]
        )

    def test_version_and_platform_line_sits_on_the_baseline_before_the_badge(self):
        cpu = Cpu()
        cpu.hook("queryDiskUsage")
        cpu.hook("drawDiskUsage")

        def dos_version(c):
            c.pair(2, 0x0890)  # esxDOS 0.8.9
            c.f &= ~1

        cpu.hook("queryDosVersion", dos_version)
        self.assertIsNone(cpu.run("drawBannerMeta"))
        self.assertEqual(cpu.read("font64_reduced"), 0)
        self.assertEqual(cpu.read("font64_y_offset"), 0)
        lit = [
            (x, y)
            for y in range(24)
            for x in range(256)
            if scanline(cpu, y)[x >> 3] >> (7 - (x & 7)) & 1
        ]
        self.assertTrue(lit)
        xs, ys = [p[0] for p in lit], [p[1] for p in lit]
        self.assertEqual(
            (min(ys), max(ys)), (8, 12)
        )  # x-height baseline of the wordmark
        self.assertEqual(min(xs) // 4, 32)  # col64 32: right after the wordmark
        version = re.search(
            r'db "([^"]+)"', (SERVER / "build/probe_version.inc").read_text()
        ).group(1)
        text = f"{version} (esxDOS 0.8.9)"
        self.assertEqual(max(xs) // 4, 32 + len(text) - 1)
        self.assertLess(max(xs), BADGE_X)


    def test_decoder_bound_left_by_the_wordmark_is_cleared_before_receiving(self):
        # UpdateCountersBC reads compressed_end as "compressed transfer active".
        # drawLogo leaves it pointing at the wordmark; every boot path reaches
        # Wifi.recv, which falls into the receive-state wipe covering it.
        cpu = Cpu()
        cpu.run("drawLogo")
        self.assertNotEqual(cpu.read("compressed_end", 2), 0)
        self.assertLessEqual(cpu.addr("recv_zero_start"), cpu.addr("compressed_end"))
        self.assertLessEqual(cpu.addr("compressed_end") + 2, cpu.addr("recv_zero_end"))
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        entry = net.split(NL + "recv:" + NL, 1)[1].split("recv_keep_ui:" + NL, 1)
        self.assertNotRegex(entry[0], r"(?m)^ +(ret|jp|jr)" + chr(92) + "b")
        self.assertIn("ld hl, recv_zero_start", entry[1][:200])
        boot = (SERVER / "boot.asm").read_text(encoding="utf-8")
        self.assertIn(".recv:" + NL + "    ei" + NL + "    jp Wifi.recv", boot)


if __name__ == "__main__":
    unittest.main()
