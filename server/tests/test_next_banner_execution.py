"""Execute the real tilemap loader with NextREG/palette I/O and bank-5 RAM.

Pixel decoding models the documented tilemap layout. It is not a video,
interrupt, UART or NextZXOS emulator.
"""
import subprocess
import sys
import unittest
from pathlib import Path

from z80_control import Cpu

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
import banner_next as banner


class TileCpu(Cpu):
    def __init__(self):
        super().__init__(True, loader=True)
        self.regs = {
            0x43: 0x82, 0x40: 77, 0x6B: 0x11, 0x6E: 0x12, 0x6F: 0x18,
            0x4C: 15, 0x2F: 1, 0x30: 123, 0x31: 45, 0x14: 0,
            0x69: 0xC4, 0x15: 0x81, 0x68: 0x81,
        }
        self.clip = [2, 150, 3, 190]
        self.clip_index = 2
        self.other_clip_indices = 0x39
        self.palettes = [bytearray(v for i in range(256) for v in (i, i & 1))
                         for _ in range(8)]
        self.phase = 0
        self.selected = None
        self.writes = []
        self.iff = True
        self.input = self.read_port
        self.output = self.write_port

    def read_port(self, port):
        assert port == 0x253B, hex(port)
        if self.selected == 0x1C:
            return self.clip_index << 6 | self.other_clip_indices
        if self.selected == 0x1B:
            return self.clip[self.clip_index]
        if self.selected in (0x41, 0x44):
            offset = self.regs[0x40] * 2 + int(self.selected == 0x44)
            return self.palettes[self.regs[0x43] >> 4 & 7][offset]
        return self.regs.get(self.selected, 0)

    def write_port(self, port, value):
        if port == 0x243B:
            self.selected = value
            return
        assert port == 0x253B, hex(port)
        register = self.selected
        assert register in (7, 0x69, 0x15, 0x68, 0x40, 0x43, 0x44, 0x6B, 0x6E, 0x6F,
                            0x4C, 0x2F, 0x30, 0x31, 0x1C, 0x1B), hex(register)
        self.writes.append((register, value))
        if register == 0x1C:
            assert value == 8, "must preserve other layers' clip indices"
            self.clip_index = 0
        elif register == 0x1B:
            self.clip[self.clip_index] = value
            self.clip_index = (self.clip_index + 1) % 4
        elif register == 0x44:
            palette = self.palettes[self.regs[0x43] >> 4 & 7]
            palette[self.regs[0x40] * 2 + self.phase] = value
            self.phase ^= 1
            if self.phase == 0 and not self.regs[0x43] & 128:
                self.regs[0x40] = (self.regs[0x40] + 1) & 255
        else:
            self.regs[register] = value
            if register in (0x40, 0x43):
                self.phase = 0

    def step(self):
        op, nxt = self.mem[self.pc:self.pc + 2]
        if op in (0xF3, 0xFB):
            self.iff = op == 0xFB
            self.pc += 1
        elif op == 0x76:
            assert self.iff, "HALT with interrupts disabled"
            self.pc += 1
        elif op == 0xFD and nxt == 0x21:
            self.pc += 4
        elif op == 0xED and nxt == 0x56:
            self.pc += 2
        elif op == 0xED and nxt == 0x23:  # SWAPNIB
            self.r[7] = (self.r[7] >> 4) | (self.r[7] << 4 & 255)
            self.pc += 2
        elif op == 0xCF and nxt == 0x9B:  # boot closes stale file handles
            self.f = 0
            self.pc += 2
        elif op == 0xD3:  # OUT (n),A: startup border
            assert nxt == 0xFE
            self.pc += 2
        elif op == 0xE9:
            self.pc = self.pair(2)
        elif op == 0xDF:
            self.pc = 0  # ROM CLS boundary; the remaining exit is unchanged
        else:
            super().step()

    def pixel(self, x, y):
        tilemap = 0x4000 + (self.regs[0x6E] & 63) * 256
        definitions = 0x4000 + (self.regs[0x6F] & 63) * 256
        address = tilemap + (y // 8 * 80 + x // 8) * 2
        tile, attr = self.mem[address:address + 2]
        value = self.mem[definitions + tile * 32 + y % 8 * 4 + x % 8 // 2]
        index = value >> 4 if x % 2 == 0 else value & 15
        if index == self.regs[0x4C]:
            return None
        index |= attr & 0xF0
        rgb8, blue = self.palettes[3][2 * index:2 * index + 2]
        return (banner.LEVELS[rgb8 >> 5], banner.LEVELS[rgb8 >> 2 & 7],
                banner.LEVELS[(rgb8 & 3) * 2 + (blue & 1)])


def call(cpu, name, *, a=0):
    cpu.r[7] = a
    assert cpu.run(name, limit=1_000_000) is None


def opened():
    cpu = TileCpu()
    call(cpu, "NextBanner.open")
    return cpu


class TestNextBannerExecution(unittest.TestCase):
    def test_generated_data_matches_and_fits_before_filesystem_scratch(self):
        subprocess.run([sys.executable, str(SERVER / "banner_next.py"), "--check"], check=True)
        tilemap, tiles, palettes, states = banner.pack()
        self.assertEqual(len(tilemap), 1280)
        self.assertEqual(len(states), 14 * 48)
        self.assertLessEqual(banner.TILES + len(tiles), banner.LIMIT)
        self.assertEqual(banner.LIMIT, Cpu(True).addr("EsxDOS.path_buf"))

    def test_loader_contract_rejects_the_old_layer2_signature(self):
        cpu = TileCpu()
        self.assertEqual(cpu.addr("nextzxos_return"), 0x2003)
        self.assertEqual(bytes(cpu.mem[0x200C:0x200E]), b"TM")
        for address, label in ((0x2006, "NextBanner.show"), (0x2009, "NextBanner.bar")):
            self.assertEqual(cpu.mem[address], 0xC3)
            self.assertEqual(int.from_bytes(cpu.mem[address + 1:address + 3], "little"),
                             cpu.addr(label))

    def test_open_preserves_ram_and_uses_no_firmware_or_memory_allocation(self):
        cpu = TileCpu()
        ram = bytes(cpu.mem[0x4000:])
        palettes = list(map(bytes, cpu.palettes))
        control, index = cpu.regs[0x43], cpu.regs[0x40]
        call(cpu, "NextBanner.open")
        self.assertEqual(bytes(cpu.mem[0x4000:0xFAF0]), ram[:0xBAF0])
        self.assertEqual(list(map(bytes, cpu.palettes)), palettes)
        self.assertEqual((cpu.regs[0x43], cpu.regs[0x40]), (control, index))
        self.assertEqual(cpu.other_clip_indices, 0x39)

    def test_show_draws_the_accepted_art_and_leaves_other_memory_untouched(self):
        cpu = opened()
        cpu.mem[0x4000:0x8000] = bytes([0xA5]) * 0x4000
        before = bytes(cpu.mem)
        call(cpu, "NextBanner.show")
        self.assertEqual(cpu.regs[0x6B], 0xC1)
        self.assertEqual([cpu.regs[r] for r in (0x69, 0x15, 0x68)], [0, 0, 0])
        self.assertEqual(cpu.clip, [16, 143, 32, 56])
        self.assertEqual(cpu.regs[0x14], 0)  # opaque black survives global transparency
        self.assertEqual(cpu.regs[0x43], 0x82)
        self.assertEqual(bytes(cpu.mem[0x4000:banner.MAP]), before[0x4000:banner.MAP])
        end = cpu.addr("NextBanner.TM_END")
        self.assertEqual(bytes(cpu.mem[end:0x8000]), before[end:0x8000])
        raw = banner.SOURCE.read_text().split()
        hues = banner.rule_row()
        for y in range(25):
            for x in range(512):
                if y < 16:
                    palette = banner.BANNER_TOP if y < 8 else banner.BANNER
                    expected = None if 256 <= x < 456 else palette[int(raw[y][x], 16)]
                elif y == 16:
                    expected = banner.rule_palette()[int(raw[y][x], 16) or hues[x]]
                else:
                    expected = None
                self.assertEqual(cpu.pixel(64 + x, 32 + y), expected, (x, y))
        self.assertEqual(cpu.writes[-1], (0x6B, 0xC1))

    def test_bar_all_49_values_preserve_registers_and_the_rainbow(self):
        cpu = opened()
        call(cpu, "NextBanner.show")
        rule = [cpu.pixel(64 + x, 48) for x in range(512)]
        for quarters in range(49):
            cpu.r[:6] = [1, 2, 3, 4, 5, 6]
            cpu.r[7], cpu.f = quarters, 65
            before = bytes(cpu.mem[0x6000:0x8000])
            self.assertIsNone(cpu.run("NextBanner.bar"))
            self.assertEqual((cpu.r[:6], cpu.r[7], cpu.f), ([1, 2, 3, 4, 5, 6], quarters, 65))
            lit = (13 * quarters + 24) // 48
            expected = [(0, 0, 0)] * 96
            for segment in range(13):
                colour = banner.GRADIENT[min(segment, 11)] if segment < lit else (73, 73, 73)
                expected[5 + segment * 7:10 + segment * 7] = [colour] * 5
            for y in range(19, 25):
                self.assertEqual([cpu.pixel(480 + x, 32 + y) for x in range(96)], expected)
            self.assertEqual([cpu.pixel(64 + x, 48) for x in range(512)], rule)
            changed = {i for i, (a, b) in enumerate(zip(before, cpu.mem[0x6000:0x8000]))
                       if a != b}
            allowed = {cpu.addr("NextBanner.TM_BAR_ADDR") - 0x6000 + row * 160 + i
                       for row in range(2) for i in range(24)}
            self.assertLessEqual(changed, allowed)
        call(cpu, "NextBanner.show")  # warm restart hides the bar until sampled
        self.assertTrue(all(cpu.pixel(480 + x, 51) is None for x in range(96)))

    def test_exit_restores_every_changed_register_palette_and_clip_index(self):
        cpu = TileCpu()
        initial = dict(cpu.regs)
        palettes = list(map(bytes, cpu.palettes))
        clip, index = cpu.clip.copy(), cpu.clip_index
        call(cpu, "NextBanner.open")
        call(cpu, "NextBanner.show")
        cpu.write("nextzxos_sp", 0xFB00, 2)
        self.assertIsNone(cpu.run("nextzxos_return"))
        for register, value in initial.items():
            self.assertEqual(cpu.regs[register], value, hex(register))
        self.assertEqual(list(map(bytes, cpu.palettes)), palettes)
        self.assertEqual((cpu.clip, cpu.clip_index), (clip, index))
        self.assertEqual(cpu.other_clip_indices, 0x39)


class PayloadCpu(Cpu):
    def __init__(self):
        super().__init__(True)

    def step(self):
        op, nxt = self.mem[self.pc:self.pc + 2]
        if op == 0xFD and nxt == 0x21:
            self.pc += 4
        elif op == 0xED and nxt == 0x23:  # SWAPNIB
            self.r[7] = (self.r[7] >> 4) | (self.r[7] << 4 & 255)
            self.pc += 2
        else:
            super().step()


class TestNextPayloadBanner(unittest.TestCase):
    def test_complete_banner_startup_reaches_uart_with_the_real_loader_and_payload(self):
        cpu = opened()
        payload = PayloadCpu()
        cpu.mem[0x8000:0xE000] = payload.mem[0x8000:0xE000]
        cpu.symbols.update(payload.symbols)
        cpu.hook("ConfigureServerPort")
        cpu.hook("Wifi.setup_im2")  # IRQ delivery is outside this CPU model
        cpu.hook("EsxDOS.configureDownloadDir", lambda c: setattr(c, "f", 0))
        cpu.hook("L2.Load", lambda c: (c.mount_l2_driver(), setattr(c, "f", 0)))  # test_next_l2_driver
        directory = cpu.addr("EsxDOS.dir_buffer")
        cpu.mem[directory:directory + 2] = b"/\0"

        def disk(c):
            c.write("EsxDOS.disk_total", 16 * 2**21, 4)
            c.write("EsxDOS.disk_free", 8 * 2**21, 4)
            c.write("EsxDOS.disk_have_free", 1)
        cpu.hook("queryDiskUsage", disk)

        def version(c):
            c.r[0], c.r[1] = ord("N"), ord("X")
            c.pair(1, 0x0210)
            c.f &= ~1
        cpu.hook("queryDosVersion", version)
        self.assertEqual(cpu.run("start", ("Uart.init",), limit=1_000_000), "Uart.init")
        self.assertEqual(cpu.regs[0x6B], 0xC1)
        self.assertEqual(cpu.read("disk_bar_quarters"), 24)
        self.assertEqual(cpu.regs[0x14], 0)

    def test_bar_and_rule_have_no_ula_fallback(self):
        cpu = Cpu(True)
        calls = []
        cpu.hooks[0x2009] = lambda c: calls.append(c.r[7])
        cpu.write("disk_bar_quarters", 48)
        call(cpu, "drawDiskUsageBar")
        self.assertEqual(calls, [48])
        before = bytes(cpu.mem[0x4000:0x5B00])
        call(cpu, "drawTopRule")
        self.assertEqual(bytes(cpu.mem[0x4000:0x5B00]), before)
        for label in ("banner_text", "msg_banner", "drawBadge", "stretchBannerTitle",
                      "shiftBannerCellRight", "paintBannerMetaAttr", "msg_credit", "badge_pattern"):
            self.assertNotIn(label, cpu.symbols)

    def test_disk_refresh_updates_the_tilemap_without_setting_glyph_coordinates(self):
        cpu = Cpu(True)
        cpu.write("disk_bar_max_quarters", 48)
        cpu.write("disk_bar_quarters", 24)
        cpu.write("font64_col", 9)
        cpu.write("font64_y_offset", 7)
        cpu.hook("usedDiskQuarters", lambda c: (setattr(c, "f", 0), c.r.__setitem__(7, 25)))
        calls = []
        cpu.hooks[0x2009] = lambda c: calls.append(c.r[7])
        call(cpu, "refreshDiskUsageBar")
        self.assertEqual(calls, [25])
        self.assertFalse(cpu.f & 1)
        self.assertEqual(cpu.read("disk_bar_quarters"), 25)
        self.assertEqual((cpu.read("font64_col"), cpu.read("font64_y_offset")), (9, 7))

    def test_missing_or_old_loader_stops_before_starting_the_server(self):
        cases = ((b"\0\0", True, ["error"]), (b"L2", True, ["error"]),
                 (b"TM", False, ["im2", "show", "error"]),
                 (b"TM", True, ["im2", "show", "l2init"]))
        for signature, driver, expected in cases:
            cpu = PayloadCpu()
            calls = []
            cpu.mem[0x200C:0x200E] = signature
            for label in ("ConfigureServerPort", "Display.clrscr"):
                cpu.hook(label)
            cpu.hook("Wifi.setup_im2", lambda c: calls.append("im2"))
            cpu.hook("missingBannerLoader", lambda c: calls.append("error"))
            cpu.hooks[0x2006] = lambda c: calls.append("show")
            # An old loader carries no Layer 2 driver tail (test_next_l2_driver).
            cpu.hook("L2.Load", lambda c, ok=driver: setattr(c, "f", 0 if ok else 1))
            def l2_far(c):
                entry = c.mem[c.mem[c.sp] | (c.mem[c.sp + 1] << 8)]
                ret = ((c.mem[c.sp] | (c.mem[c.sp + 1] << 8)) + 1) & 0xFFFF
                c.mem[c.sp] = ret & 0xFF
                c.mem[c.sp + 1] = ret >> 8
                calls.append("l2init" if entry == c.addr("L2E_INIT") else f"l2:{entry}")
            cpu.hook("L2.Far", l2_far)
            stop = "Display.setAttr" if expected[-1] == "l2init" else None
            if stop:
                self.assertEqual(cpu.run("start", (stop,)), stop)
            else:
                self.assertIsNone(cpu.run("start"))
            self.assertEqual(calls, expected)

    def test_metadata_uses_the_shared_font_at_the_accepted_baseline(self):
        cpu = PayloadCpu()
        cpu.hook("queryDiskUsage")
        cpu.hook("drawDiskUsage")
        def version(c):
            c.r[0], c.r[1] = ord("N"), ord("X")
            c.pair(1, 0x0210)
            c.f &= ~1
        cpu.hook("queryDosVersion", version)
        glyphs = []
        cpu.hook("drawChar64", lambda c: glyphs.append(c.r[7]))
        call(cpu, "drawBannerMeta")
        self.assertEqual(bytes(glyphs), b"1.4.0 (NextZXOS 2.10)")
        self.assertEqual(cpu.read("font64_reduced"), 0)
        self.assertEqual(cpu.read("font64_y_offset"), 0)


if __name__ == "__main__":
    unittest.main()
