"""Next Layer 2 driver page: load from the /DOT/BRZXN tail, call, free.

The CPU swaps 8 KiB pages through #4000 on NEXTREG #52 and answers only the
NextZXOS calls L2.Load makes. It claims no Layer 2 drawing, timing or real
firmware behaviour; experiments/next_emulator.py runs the pair under NextZXOS.
"""

import re
import sys
import unittest
from pathlib import Path

from z80_control import Cpu

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
import next_ui_c  # noqa: E402

LOADER = SERVER / "build/next/brzxn"
DRIVER_SYM = SERVER / "build/next/next_l2drv.sym"
L2E_END = int(re.search(r"^L2E_END = (\d+)", (SERVER / "next_l2abi.inc").read_text(), re.M)[1])
PAGE, HANDLE, PROBE = 42, 5, 0xF000


class PageCpu(Cpu):
    def __init__(self, dot_file, free_pages=(PAGE,)):
        super().__init__(True, mount_l2=False)
        self.ix = 0
        self.interrupts = True
        self.slot2 = 10
        self.pages = {}
        self.dot, self.pos = dot_file, 0
        self.free_pages = list(free_pages)
        self.calls, self.mapped = [], []

    def nextreg(self, reg, value):
        if reg == 0x52:
            self.mapped.append(value)
            self.pages[self.slot2] = bytes(self.mem[0x4000:0x6000])
            self.mem[0x4000:0x6000] = self.pages.get(value, bytes(0x2000))
            self.slot2 = value

    def step(self):
        op, nxt = self.mem[self.pc : self.pc + 2]
        if op == 0xFD and nxt == 0x21:  # LD IY,nn
            self.pc += 4
        elif op == 0xDD and nxt == 0x21:  # LD IX,nn
            self.pc += 2
            self.ix = self.word()
        elif op == 0xDD and nxt == 0xE1:  # POP IX
            self.pc += 2
            self.ix = self.pop()
        elif op == 0xCF:  # RST 8; DB call
            self.pc += 2
            self.esx(nxt)
        else:
            super().step()

    def esx(self, call):
        self.calls.append(call)
        if call == 0x94:  # M_P3DOS IDE_BANK: H', L', E' in; Fc=1 success
            assert not self.interrupts, "+3DOS hides the interrupt table"
            assert (self.pair(1), self.r[1], self.alt[4]) == (0x01BD, 7, 0)
            reason, page = self.alt[5], self.alt[3]
            if reason == 1:
                ok = bool(self.free_pages)
                if ok:
                    self.r[3] = self.free_pages.pop()
            else:
                assert reason == 3
                self.free_pages.append(page)
                ok = True
            self.f = int(ok)
        elif call == 0x8D:  # M_GETHANDLE; NextZXOS 2.06 also returns Fc=1
            self.r[7], self.f = HANDLE, 1
        elif call == 0x9F:  # F_SEEK from the start (L for dot code, IXL else)
            assert (self.r[7], self.r[5], self.ix & 255) == (HANDLE, 0, 0)
            self.pos, self.f = self.pair(0) << 16 | self.pair(1), 0
        elif call == 0x9D:  # F_READ BC bytes to IX
            assert self.r[7] == HANDLE and self.ix == self.pair(2)
            data = self.dot[self.pos : self.pos + self.pair(0)]
            self.mem[self.ix : self.ix + len(data)] = data
            self.pos += len(data)
            self.pair(0, len(data))
            self.f = 0
        else:
            raise AssertionError(f"unexpected NextZXOS call {call:02x}")

    def page(self, number):
        return self.mem[0x4000:0x6000] if number == self.slot2 else self.pages[number]


class TestNextL2Driver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not LOADER.exists():
            raise unittest.SkipTest(
                "Build the Next pair first: make -C server next-poc"
            )
        cls.dot = LOADER.read_bytes()
        size = (SERVER / "build/next/next_l2drv.bin").stat().st_size
        cls.driver = cls.dot[0x2000 : 0x2000 + size]

    def load(self, cpu):
        self.assertIsNone(cpu.run("L2.Load"))
        self.assertEqual(cpu.slot2, 10)
        return not cpu.f & 1

    def test_loader_carries_the_driver_after_its_first_8k(self):
        self.assertEqual(self.driver[:5], b"BRL2\x0c")
        for entry in range(5, L2E_END, 3):
            self.assertEqual(self.driver[entry], 0xC3, entry)  # JP per ABI entry
        self.assertLessEqual(len(self.driver), 0x2000)

    def test_abi12_used_disk_quarters_matches_exact_windows_and_unknown(self):
        cpu = DrawCpu(self.driver)
        buf = 0x9000
        # Unknown when disk_have_free == 0
        cpu.mem[buf:buf + 11] = bytes(11)
        cpu.call("L2UsedDiskQuarters", a=48, hl=buf)
        self.assertTrue(cpu.f & 1)
        cases = (
            (0, 0, 0),
            (1000, 1000, 0),
            (1000, 1200, 0),
            (1000, 500, 24),
            (1000, 0, 48),
            (16 << 21, 8 << 21, 24),
            (0xFFFFFFFF, 0x80000000, 24),
            (0xFFFFFFFF, 0x7FFFFFFF, 25),
            (0xFFFFFFFF, 0x00000001, 48),
        )
        for total, free, expected in cases:
            with self.subTest(total=total, free=free):
                cpu.mem[buf] = 1
                cpu.mem[buf + 3:buf + 7] = free.to_bytes(4, "little")
                cpu.mem[buf + 7:buf + 11] = total.to_bytes(4, "little")
                cpu.call("L2UsedDiskQuarters", a=48, hl=buf)
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.r[7], expected)

    def test_abi12_transfer_stats_ignores_poisoned_driver_extension_bytes(self):
        cpu = DrawCpu(self.driver)
        for sym in ("l2_rate_high", "l2_den_high", "l2_rem_high"):
            cpu.write(sym, 0xA5)
        cpu.mem[cpu.addr("L2_FILE_SIZE"):cpu.addr("L2_FILE_SIZE") + 4] = (2 << 20).to_bytes(4, "little")
        cpu.mem[cpu.addr("L2_XFER_REM"):cpu.addr("L2_XFER_REM") + 4] = (1 << 20).to_bytes(4, "little")
        cpu.mem[cpu.addr("L2_ETA_PRODUCT"):cpu.addr("L2_ETA_PRODUCT") + 4] = (50 * 10).to_bytes(4, "little")
        sess, out = 0x9100, 0x9120
        cpu.mem[sess:sess + 9] = bytes(9)
        cpu.call("L2TransferStats", bc=(50 << 8) | 0, hl=sess, de=out)
        self.assertFalse(cpu.f & 64)
        self.assertEqual(list(cpu.mem[out:out + 4]), [102, 0, 0, 10])

    def test_abi12_calc_eta_32_bit_product_boundaries(self):
        cpu = DrawCpu(self.driver)
        eta_prod = cpu.addr("L2_ETA_PRODUCT")
        rate_bytes = cpu.addr("L2_RATE_BYTES")
        for ticks in (1, 255, 256, 65535, 65536, 0x7FFFFF, 0xFFFFFF, 0x1000000, 0xFFFFFFFF):
            for remaining in (0, 1, 255, 256, 65535, 65536, 0xFFFFFFFF):
                for denominator in (25, 30, (2 << 20) * 30, (1 << 32) + 25):
                    cpu.mem[eta_prod:eta_prod + 4] = ticks.to_bytes(4, "little")
                    cpu.mem[rate_bytes:rate_bytes + 4] = (denominator & 0xFFFFFFFF).to_bytes(4, "little")
                    initial_sp = cpu.sp
                    cpu.call(
                        "L2CalcEta",
                        a=denominator >> 32,
                        de=remaining >> 16,
                        hl=remaining & 0xFFFF,
                    )
                    quotient = remaining * ticks // denominator
                    expected = 0xFFFFFFFF if quotient > 0xFFFFFFFF else quotient // 2
                    self.assertEqual(
                        cpu.pair(2) | cpu.pair(1) << 16,
                        expected,
                        (ticks, remaining, denominator),
                    )
                    self.assertEqual(cpu.sp, initial_sp)

    def test_cold_start_copies_the_tail_into_a_new_page(self):
        cpu = PageCpu(self.dot)
        self.assertTrue(self.load(cpu))
        self.assertEqual(cpu.calls[:3], [0x94, 0x8D, 0x9F])
        self.assertEqual(set(cpu.calls[3:]), {0x9D})
        self.assertEqual((cpu.read("L2.page"), cpu.read("L2.PAGE_PARK")), (PAGE, PAGE))
        self.assertEqual(bytes(cpu.page(PAGE)[: len(self.driver)]), self.driver)
        self.assertEqual(bytes(cpu.page(10)), bytes(0x2000))  # bank 5 page intact
        self.assertEqual(cpu.free_pages, [])

    def test_old_loader_or_driver_version_frees_the_page(self):
        stale = bytearray(self.dot)
        stale[0x2004] ^= 0xFF
        for dot in (self.dot[:0x2000], bytes(stale)):
            with self.subTest(size=len(dot)):
                cpu = PageCpu(dot)
                self.assertFalse(self.load(cpu))
                self.assertEqual(cpu.free_pages, [PAGE])
                self.assertEqual(
                    (cpu.read("L2.page"), cpu.read("L2.PAGE_PARK")), (0, 0)
                )

    def test_magic_or_partial_driver_cannot_execute_stale_page_bytes(self):
        size = (SERVER / "build/next/next_l2drv.bin").stat().st_size
        for n in (1, 4, 5, 8, 2048, size - 1, size):
            with self.subTest(length=n):
                cpu = PageCpu(self.dot[:0x2000 + n])
                cpu.pages[PAGE] = self.driver.ljust(0x2000, b"\0")
                self.assertEqual(self.load(cpu), n == size)
                self.assertEqual(cpu.free_pages, [] if n == size else [PAGE])
                self.assertEqual(cpu.read("L2.PAGE_PARK"), PAGE if n == size else 0)

    def test_no_free_page_stops_before_reading(self):
        cpu = PageCpu(self.dot, free_pages=())
        self.assertFalse(self.load(cpu))
        self.assertEqual(cpu.calls, [0x94])
        self.assertEqual(cpu.read("L2.page"), 0)

    def test_far_maps_the_page_for_one_call_and_free_returns_it(self):
        cpu = PageCpu(self.dot)
        far = cpu.addr("L2.Far")
        cpu.mem[PROBE : PROBE + 5] = bytes((0xCD, far & 255, far >> 8, 5, 0xC9))
        cpu.symbols["probe"] = PROBE
        cpu.r[0], cpu.r[1], cpu.r[7] = 0x12, 0x34, 0x77
        self.assertIsNone(cpu.run("probe"))  # page 0: no driver, no mapping
        self.assertEqual((cpu.r[7], cpu.mapped), (0x77, []))

        self.assertTrue(self.load(cpu))
        stub = bytes((0x78, 0x41, 0xC9))  # entry 5: LD A,B / LD B,C / RET
        cpu.pages[PAGE] = stub.join((cpu.pages[PAGE][:5], cpu.pages[PAGE][8:]))
        cpu.mapped.clear()
        cpu.r[0], cpu.r[1] = 0x12, 0x34
        self.assertIsNone(cpu.run("probe"))
        self.assertEqual(cpu.mapped, [PAGE, 10])
        self.assertEqual((cpu.r[7], cpu.r[0]), (0x12, 0x34))

        cpu.calls.clear()
        self.assertIsNone(cpu.run("L2.Free"))
        self.assertEqual((cpu.calls, cpu.free_pages), ([0x94], [PAGE]))
        self.assertEqual((cpu.read("L2.page"), cpu.read("L2.PAGE_PARK")), (0, 0))
        self.assertIsNone(cpu.run("L2.Free"))  # nothing left to free
        self.assertEqual(cpu.calls, [0x94])

    def test_short_reads_clamp_at_page_end_and_empty_tail_rejects(self):
        # Short chunk shifts subsequent read boundaries off 2 KiB alignment;
        # the last chunk must clamp at #6000 instead of writing into slot 3.
        dot = self.dot[:0x2000] + self.driver.ljust(0x2000, b"\0")
        cpu = PageCpu(dot)
        cpu.mem[0x6000:0x6020] = b"\x5A" * 0x20
        original_esx = cpu.esx
        reads, actual = [], []

        def short_first_esx(call):
            if call == 0x9D:
                requested = cpu.pair(0)
                reads.append(requested)
                limit = 100 if len(reads) == 1 else requested
                data = cpu.dot[cpu.pos : cpu.pos + limit]
                cpu.mem[cpu.ix : cpu.ix + len(data)] = data
                cpu.pos += len(data)
                actual.append(len(data))
                cpu.pair(0, len(data))
                cpu.f = 0
                return
            original_esx(call)

        cpu.esx = short_first_esx
        self.assertTrue(self.load(cpu))
        self.assertEqual(reads[-1], 0x2000 - (100 + 3 * 0x800))
        self.assertTrue(all(r <= 0x800 for r in reads))
        self.assertEqual(sum(actual), 0x2000)
        self.assertEqual(bytes(cpu.mem[0x6000:0x6020]), b"\x5A" * 0x20)
        self.assertEqual(bytes(cpu.page(PAGE)[: len(self.driver)]), self.driver)

        # Even if the allocated page held stale "BRL2\x0a" magic, 0 bytes read must fail.
        cpu = PageCpu(self.dot[:0x2000])
        cpu.pages[PAGE] = b"BRL2\x0a" + bytes(0x2000 - 5)
        self.assertFalse(self.load(cpu))
        self.assertEqual(cpu.free_pages, [PAGE])
        self.assertEqual((cpu.read("L2.page"), cpu.read("L2.PAGE_PARK")), (0, 0))



class DrawCpu(Cpu):
    """The driver page at #4000; Layer 2 pages 18..23 map through NEXTREG #53."""

    def __init__(self, driver):
        super().__init__(True, mount_l2=False)
        self.mem[0x4000 : 0x4000 + len(driver)] = driver
        self.symbols.update(
            (name, int(value, 16))
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$", DRIVER_SYM.read_text(), re.M
            )
        )
        self.slot3, self.pages = 11, {}
        self.palette, self.entry, self.half = {}, 0, None
        self.regs, self.selected_reg = {}, 0
        self.output = lambda port, value: setattr(self, "selected_reg", value) if port == 0x243B else None
        self.input = lambda port: self.regs.get(self.selected_reg, 0) if port == 0x253B else 0

    def nextreg(self, reg, value):
        if reg == 0x53:
            self.pages[self.slot3] = bytes(self.mem[0x6000:0x8000])
            self.mem[0x6000:0x8000] = self.pages.get(value, bytes(0x2000))
            self.slot3 = value
        elif reg == 0x40:  # Layer 2 palette (the only one the tests read)
            self.entry, self.half = value, None
        elif reg == 0x44:
            if self.half is None:
                self.half = value
            else:
                self.palette[self.entry] = (self.half, value & 1)
                self.entry, self.half = (self.entry + 1) & 255, None

    def call(self, name, a=0, bc=0, hl=0, de=0, limit=1_000_000):
        self.r[7] = a
        self.pair(0, bc)
        self.pair(1, de)
        self.pair(2, hl)
        self.run(name, limit=limit)
        assert self.slot3 == 11, "Layer 2 page left mapped"

    def screen(self):
        return b"".join(self.pages.get(18 + p, bytes(0x2000)) for p in range(6))


class TestNextL2Drawing(unittest.TestCase):
    """Driver routines on a 256x192 byte screen; palette and timing unmodelled."""

    @classmethod
    def setUpClass(cls):
        if not LOADER.exists():
            raise unittest.SkipTest(
                "Build the Next pair first: make -C server next-poc"
            )
        size = (SERVER / "build/next/next_l2drv.bin").stat().st_size
        cls.driver = LOADER.read_bytes()[0x2000 : 0x2000 + size]

    def test_first_column_gradient_at_every_height_across_mmu_pages(self):
        for height in range(17):
            with self.subTest(height=height):
                cpu = DrawCpu(self.driver)
                cpu.write("chart_top", 16)  # 160 KB/s: 10 KB/s per line
                cpu.call("L2ChartTo", a=1, bc=10 * height)
                top = cpu.addr("L2_CHART_BASE") - height
                expected = bytearray(256 * 192)
                expected[top * 256] = cpu.addr("L2_CHART_LINE")
                step = min(255, 448 // max(1, height))
                for row in range(1, height + 1):
                    y = top + row
                    level, fraction = divmod(row * step, 64)
                    threshold = (15, 3, 12, 0)[y % 4]  # Bayer matrix at x = 0
                    shade = min(7, level + (threshold + fraction // 4 >= 16))
                    expected[y * 256] = cpu.addr("L2_CHART_GRAD") + shade
                if height > 8:
                    expected[(cpu.addr("L2_CHART_BASE") - 8) * 256] = 0
                self.assertEqual(cpu.screen(), expected)

    def test_chart_head_follows_the_last_column_and_leaves_nothing(self):
        cpu = DrawCpu(self.driver)
        head = {cpu.addr(n) for n in ("L2_WHITE", "L2_HEAD", "L2_HALO")}
        chart = set(range(cpu.addr("L2_CHART_LINE"), cpu.addr("L2_CHART_GRAD") + 8))
        panel = {0, cpu.addr("L2_SET_ACTIVE") + 10, cpu.addr("L2_SET_ACTIVE") + 11}

        panel_y, base = cpu.addr("L2_PANEL_Y"), cpu.addr("L2_CHART_BASE")

        def marks(s):
            return [(x, y) for y in range(panel_y - 2, base + 1) for x in range(256) if s[y * 256 + x] in head]

        cpu.call("L2ChartInit", a=0)
        self.assertEqual(cpu.read("chart_x"), 0xFF)  # no column yet
        s = cpu.screen()
        for y in (cpu.addr("L2_INFO_RULE"), panel_y - 1, cpu.addr("L2_STATUS_RULE")):  # info line, status
            self.assertEqual(s[y * 256 : y * 256 + 256], bytes([cpu.addr("L2_FAINT")]) * 256)
        self.assertEqual(marks(s), [])
        cpu.call("L2ChartTo", a=1, bc=6)
        self.assertEqual(cpu.read("chart_x"), 0)
        self.assertEqual(marks(cpu.screen()), [])  # no head on column 0: its halo would wrap
        for g, kbs in ((40, 6), (90, 9), (91, 255), (150, 4), (151, 12)):
            cpu.call("L2ChartTo", a=g, bc=kbs)
            x = cpu.read("chart_x")
            self.assertEqual(x, g * cpu.addr("L2_CHART_END") // 256)  # from x 0
            found = marks(cpu.screen())
            self.assertTrue(found, g)
            self.assertTrue(all(abs(mx - x) <= 1 for mx, _ in found), (g, found))
            self.assertGreaterEqual(min(y for _, y in found), panel_y)  # below the rule

        cpu.call("L2HeadErase")
        bare = cpu.screen()
        self.assertEqual(marks(bare), [])
        for col in range(x + 1):
            for y in range(panel_y, base + 1):
                self.assertIn(bare[y * 256 + col], chart | panel | {cpu.addr("L2_GRID"), 0x2F, 0x30}, (col, y))
        cpu.call("L2HeadDraw")
        cpu.call("L2HeadErase")
        self.assertEqual(cpu.screen(), bare)  # the head restores what it covered

        cpu.call("L2HeadDraw")
        cpu.call("L2ChartFail")
        s = cpu.screen()
        self.assertEqual(marks(s), [])
        fail_x = x
        self.assertEqual(s[base * 256 + fail_x], cpu.addr("L2_FAIL_MARK"))
        cpu.call("L2ChartTo", a=200, bc=9)
        s = cpu.screen()
        self.assertEqual(s[base * 256 + fail_x], cpu.addr("L2_FAIL_MARK"))
        rule = cpu.addr("L2_STATUS_RULE")
        self.assertEqual(set(s[(rule + 1) * 256 :]), {0})  # the ULA status shows through
        cpu.call("L2HeadErase")  # L2E_DONE: the chart loses its head
        self.assertEqual(marks(cpu.screen()), [])
        cpu.call("L2PanelClear")  # idle: only the status rule stays
        s = cpu.screen()
        self.assertEqual(set(s[cpu.addr("L2_INFO_RULE") * 256 : rule * 256]), {0})
        self.assertEqual(s[rule * 256 : rule * 256 + 256], bytes([cpu.addr("L2_FAINT")]) * 256)
        self.assertEqual(set(s[(rule + 1) * 256 :]), {0})

    def test_info_glyphs_take_their_ink_and_replace_their_cell(self):
        cpu = DrawCpu(self.driver)
        top = cpu.addr("L2_INFO_Y")

        def cell(x):
            s = cpu.screen()
            return {s[(top + r) * 256 + x + c] for r in range(6) for c in range(4)}

        inks = [cpu.addr(n) for n in ("L2_DIM", "L2_WHITE", "L2_RED")]
        for ink, colour in enumerate(inks):
            cpu.call("L2Char64", a=ord("8"), hl=10 << 8 | 17, bc=ink)
            self.assertEqual(cell(40), {0, colour})
        cpu.call("L2InfoRect", bc=1, de=5)  # ULA cell 5: x 40..47
        self.assertEqual(cell(40), {0})
        cpu.call("L2Char64", a=ord("8"), hl=10 << 8 | 17, bc=1)
        cpu.call("L2ClearRow", a=17)
        s = cpu.screen()
        info = cpu.addr("L2_INFO_TOP")
        self.assertEqual(set(s[info * 256 : (info + cpu.addr("L2_INFO_LINES")) * 256]), {0})

    def percent(self, cpu, row, value):
        """The figure on the bar is value, drawn with its line's text entry."""
        line = row - cpu.addr("QUEUE_FIRST_ROW")
        top, x0 = cpu.addr("L2_LIST_Y") + 11 * line, cpu.addr("L2_PCT_X")
        s, ink = cpu.screen(), cpu.addr("L2_MAIN") + line
        shown = {(x, y) for y in range(192) for x in range(128, 208) if s[y * 256 + x] == ink}
        want = set()
        for i, char in enumerate("%2d%%" % value):
            at = cpu.addr("font64_packed") + 3 * (ord(char) - 32)
            bits = int.from_bytes(cpu.mem[at : at + 3], "big")
            want |= {(x0 + 4 * i + c, top + r) for r in range(6) for c in range(4) if bits >> (23 - 4 * r - c) & 1}
        self.assertEqual(shown, want, value)

    def test_percentage_stays_on_screen_while_the_bar_moves(self):
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 1
        drawn = []
        cpu.hook("L2Bar", lambda c: drawn.append(self.percent(c, row, expected)))
        glyphs = []
        for fill in range(255):
            expected = fill * 100 >> 8
            before = cpu.read("bar_percent")
            cpu.call("L2ActiveFill", a=row, bc=fill)
            glyphs.append(before != expected)
        self.assertEqual(len(drawn), 255)  # complete before each bar is drawn
        self.assertEqual(sum(glyphs), 100)  # and redrawn only when it changes
        cpu.call("L2ResultMarker", a=row, bc=0x44)
        row, expected = row + 1, 50  # the next file
        cpu.call("L2ActiveFill", a=row, bc=128)
        self.percent(cpu, row, 50)

    def test_progress_bar_shades_its_zone_dark_to_bright(self):
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 1
        top = cpu.addr("L2_LIST_Y") + 11 - 2  # the line's 10-line band
        x0, w = cpu.addr("L2_BAR_X"), cpu.addr("L2_BAR_W")
        base = cpu.addr("L2_SET_ACTIVE")
        dither = cpu.mem[cpu.addr("l2_dither") : cpu.addr("l2_dither") + 16]
        for fill in (0, 128, 254):
            cpu.call("L2ActiveFill", a=row, bc=fill)
            self.percent(cpu, row, fill * 100 >> 8)
            s = cpu.screen()
            ink = cpu.addr("L2_MAIN") + 1
            written, edge = max(0, fill - 15) * w >> 8, fill * w >> 8
            for y in range(top, top + 10):
                for x in range(256):
                    i = x - x0
                    if not 0 <= i < w or y in (top, top + 9):
                        want = 10
                    elif i < written:  # 1.5 per pixel, top line lighter, bottom darker
                        bevel = {top + 1: 32, top + 8: 0}.get(y, 16)
                        level = (i + i // 2 + dither[(y & 3) * 4 + (x & 3)] + bevel - 16) >> 4
                        want = min(7, max(0, level))
                    else:
                        want = 8 if i < edge else 9 if i == edge else 11
                    if want == 10 and (x + y) % 2 == 0:
                        want = cpu.addr("L2_SHADE_ALT") - base
                    if s[y * 256 + x] != ink:
                        self.assertEqual(s[y * 256 + x] - base, want, (fill, x, y))

    def test_spinner_ring_is_centred_in_the_icon_cell(self):
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 1
        top, x0 = cpu.addr("L2_LIST_Y") + 11 - 1, cpu.addr("L2_ICON_X")
        cpu.call("L2Spinner", a=row)
        s, spin = cpu.screen(), cpu.addr("L2_SPIN")
        px = [(x - x0, y - top, v - spin) for y in range(192) for x in range(256) if spin <= (v := s[y * 256 + x]) < spin + 16]
        self.assertEqual(len(px), cpu.addr("L2_SPIN_PIXELS"))
        self.assertEqual({e for _, _, e in px}, set(range(16)))  # every comet slot
        self.assertTrue(all(0 <= x < 8 and 0 <= y < 8 for x, y, _ in px), px)
        self.assertEqual(sum(x for x, _, _ in px) * 2, 7 * len(px))  # centre 3.5, as the icons
        self.assertEqual(sum(y for _, y, _ in px) * 2, 7 * len(px))

    def test_result_icon_replaces_the_spinner_bar_and_figure(self):
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 1
        top = cpu.addr("L2_LIST_Y") + 11 - 2
        cpu.call("L2Spinner", a=row)
        cpu.call("L2ActiveFill", a=row, bc=200)
        cpu.call("L2Char64", a=ord("7"), hl=cpu.addr("QUEUE_PCT_COL") << 8 | row)
        cpu.call("L2ResultMarker", a=row, bc=0x44)
        s = cpu.screen()
        spin = range(cpu.addr("L2_SPIN"), cpu.addr("L2_SPIN") + 16)
        self.assertFalse([v for v in s if v in spin])
        zone = [s[y * 256 + x] for y in range(top, top + 10) for x in range(32, 256)]
        self.assertEqual(set(zone), {0})
        icon = range(cpu.addr("L2_ICON_OK"), cpu.addr("L2_ICON_OK") + 3)
        self.assertTrue([v for v in s[top * 256 : (top + 10) * 256] if v in icon])

    def test_chart_scale_shows_three_small_labels_on_black(self):
        cpu = DrawCpu(self.driver)
        cpu.call("L2ChartInit")
        cpu.call("L2ChartTo", a=1, bc=120)
        s = cpu.screen()
        dim, base = cpu.addr("L2_DIM"), cpu.addr("L2_CHART_BASE")
        lines = {y for y in range(192) for x in range(232, 256) if s[y * 256 + x] == dim}
        bands = [range(base - 18, base - 13), range(base - 10, base - 5), range(base - 2, base + 3)]
        self.assertTrue(lines <= set().union(*bands), sorted(lines))
        self.assertTrue(all(lines & set(b) for b in bands), sorted(lines))
        navy = {cpu.addr("L2_SET_ACTIVE") + 10, cpu.addr("L2_SET_ACTIVE") + 11}
        panel = s[cpu.addr("L2_PANEL_Y") * 256 :]
        self.assertFalse(navy & set(panel))
        ink = [x for y in range(192) for x in range(256) if s[y * 256 + x] == dim]
        self.assertEqual((min(ink), max(ink)), (cpu.addr("L2_LABEL_X"), 254))  # flush right
        cpu.call("L2ChartInit")  # no column over the dots
        s = cpu.screen()
        grid = [x for x in range(256) if s[(base - 8) * 256 + x] == cpu.addr("L2_GRID")]
        self.assertEqual(min(grid), 0)  # the chart starts at the left edge
        self.assertLess(max(grid), cpu.addr("L2_LABEL_X"))

    def scale_text(self, cpu, y):
        """The label whose top line is y, read back through its glyphs."""
        glyphs = {}
        for i, char in enumerate(" 0123456789K"):
            at = cpu.addr("l2_tiny") + 3 * i
            glyphs[bytes(cpu.mem[at : at + 3]).hex()] = char
        s, dim, text = cpu.screen(), cpu.addr("L2_DIM"), ""
        for x in range(cpu.addr("L2_LABEL_X"), 256, 4):
            rows = [sum((s[(y + r) * 256 + x + c] == dim) << (3 - c) for c in range(4)) for r in range(6)]
            text += glyphs["".join("%x" % r for r in rows)]
        return text.strip()

    def test_chart_scale_follows_the_highest_speed(self):
        cpu = DrawCpu(self.driver)
        base = cpu.addr("L2_CHART_BASE")
        labels = lambda: tuple(self.scale_text(cpu, base - d) for d in (18, 10, 2))
        tops = lambda s, x: next(y for y in range(base - 16, base + 1) if s[y * 256 + x] == cpu.addr("L2_CHART_LINE"))
        cpu.call("L2ChartInit")
        self.assertEqual(labels(), ("", "", "0"))
        speeds, top, progress = {}, 0, 0
        for kbs in (255, 0, 6, 10, 22, 19, 255, 67, 93, 40, 100, 101, 199, 3):
            progress += 17
            first = 0 if not speeds else max(speeds) + 1
            cpu.call("L2ChartTo", a=progress, bc=kbs)
            known = kbs if kbs != 255 else speeds.get(first - 1, 0)
            speeds.update(dict.fromkeys(range(first, cpu.read("chart_x") + 1), known))
            top = max(top, -(-known // 10) * 10)
            if kbs == 67:
                cpu.call("L2ChartFail")
                fail_x = cpu.read("chart_x")
            label = lambda v: "" if not v else f"{v}K" if v < 100 else str(v)
            self.assertEqual(labels(), (label(top), label(top // 2), "0"), kbs)
            cpu.call("L2HeadErase")
            s = cpu.screen()
            fail = () if 67 not in speeds.values() else (fail_x - 1, fail_x, fail_x + 1)
            for x, speed in speeds.items():
                if x not in fail:
                    height = int(speed * 16 / top + 0.5) if top else 0
                    self.assertEqual(tops(s, x), base - height, (kbs, x))
            if fail:  # the tick survives every new scale
                self.assertEqual(s[base * 256 + fail_x], cpu.addr("L2_FAIL_MARK"))
                self.assertEqual({s[base * 256 + fail_x], *s[(base - 4 - int(67 * 16 / top + 0.5)) * 256 + fail_x - 1 :][:2]},
                                 {cpu.addr("L2_FAIL_MARK"), cpu.addr("L2_FAIL_CAP")})
            rule = cpu.addr("L2_STATUS_RULE")
            self.assertEqual(s[rule * 256 : rule * 256 + 256], bytes([cpu.addr("L2_FAINT")]) * 256)

    def test_marks_before_the_first_column_stay_left_of_the_scale(self):
        cpu = DrawCpu(self.driver)
        base = cpu.addr("L2_CHART_BASE")
        for mark, call in (("L2_FAIL_MARK", "L2ChartFail"), ("L2_PALE_MARK", "L2Uncertain")):
            with self.subTest(call=call):
                cpu.call("L2ChartInit", a=2)
                cpu.call("L2FileStart")
                scale = [cpu.screen()[y * 256 + 240 : y * 256 + 256] for y in range(192)]
                cpu.call(call, a=cpu.addr("QUEUE_FIRST_ROW"))  # ends: no column to recolour
                s = cpu.screen()
                self.assertEqual(s[base * 256 + 1], cpu.addr(mark))  # tick at x 1, cap from x 0
                self.assertEqual([s[y * 256 + 240 : y * 256 + 256] for y in range(192)], scale)

    def test_receiving_uses_a_green_file_bar_and_yellow_front(self):
        cpu = DrawCpu(self.driver)
        cpu.call("L2Palette", hl=cpu.addr("l2_palette_static"), bc=cpu.addr("L2_STATIC_ENTRIES") // 8 << 8)
        active = cpu.addr("L2_SET_ACTIVE")
        ramp = [cpu.palette[active + i] for i in range(8)]
        self.assertEqual(ramp, [(g << 2, 0) for g in range(1, 8)] + [(0x3C, 1)])
        self.assertEqual(cpu.palette[active + 8], (0xF8, 1))  # received tail
        self.assertEqual(cpu.palette[active + 9], (0xFC, 1))  # leading pixel
        self.assertEqual(cpu.palette[active + 10], next_ui_c.nine((0, 0, 73)))  # dark blue row
        self.assertEqual(cpu.palette[cpu.addr("L2_SHADE_ALT")], next_ui_c.nine((0, 0, 36)))
        phases = set()
        for tick in range(4, 36, 4):
            cpu.call("L2Animate", a=tick)
            phases.add((cpu.palette[active + 9], cpu.palette[cpu.addr("L2_HALO")]))
        self.assertEqual(phases, {((0xFC, 1), (0x9F, 1)), ((0xF8, 1), (0x5B, 1))})

    def test_sending_recolours_the_active_band_chart_and_head(self):
        cpu = DrawCpu(self.driver)
        static = cpu.addr("L2_STATIC_ENTRIES") // 8
        cpu.call("L2Palette", hl=cpu.addr("l2_palette_static"), bc=static << 8)
        receive = dict(cpu.palette)
        cpu.call("L2Send")
        active, line, grad = (cpu.addr(n) for n in ("L2_SET_ACTIVE", "L2_CHART_LINE", "L2_CHART_GRAD"))
        changed = {i for i in receive if cpu.palette[i] != receive[i]}
        self.assertEqual(changed, {*range(active, active + 12), line, *range(grad, grad + 8), cpu.addr("L2_HEAD"),
                                   cpu.addr("L2_SHADE_ALT")})
        self.assertEqual(cpu.palette[cpu.addr("L2_SHADE_ALT")], cpu.palette[active + 10])  # plain purple
        send = next_ui_c.send_palette(next_ui_c.build()[0])
        self.assertEqual(cpu.palette, {**receive, **{i: next_ui_c.nine(c) for i, c in enumerate(send)}})
        self.assertEqual(cpu.palette[active + 8], next_ui_c.nine((219, 0, 255)))  # violet tail
        inks = []
        for tick in range(4, 40, 4):
            cpu.call("L2Animate", a=tick)
            inks.append((cpu.palette[active + 9], cpu.palette[cpu.addr("L2_HALO")]))
        self.assertEqual(set(inks), {((0xF3, 1), (0xF3, 1)), ((0xFF, 1), (0xCB, 1))})  # magenta blink

    def test_folder_leader_dots_follow_the_name_to_the_edge(self):
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 2
        cpu.call("L2Char64", a=127, hl=8 << 8 | row)
        for col, ch in enumerate("DIR", 9):
            cpu.call("L2Char64", a=ord(ch), hl=col << 8 | row)
        y = cpu.addr("L2_LIST_Y") + 2 * 11 + 3
        s = cpu.screen()
        line = s[y * 256 : y * 256 + 256]
        icon = range(cpu.addr("L2_ICON_FOLDER"), cpu.addr("L2_ICON_FOLDER") + 3)
        xs = {x for x in range(256) for r in range(192) if s[r * 256 + x] in icon}
        x_icon = cpu.addr("L2_ICON_X")
        self.assertTrue(xs and xs <= set(range(x_icon, x_icon + 8)), xs)  # the icon column
        dots = [x for x in range(256) if line[x] == cpu.addr("L2_FAINT")]
        self.assertEqual(dots, list(range(11 * 4 + 6, 252, 2)))  # as the mockup
        cpu.call("L2ClearRow", a=row)
        self.assertNotIn(cpu.addr("L2_FAINT"), cpu.screen()[y * 256 : y * 256 + 256])

    def test_failed_active_fill_preserves_red_band_and_draws_red_bar(self):
        # Z80-10: L2ResultMarker(FAIL) followed by L2ActiveFill must keep L2_SET_RED.
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 1
        cpu.call("L2ResultMarker", a=row, bc=cpu.addr("ATTR_MARKER_FAIL"))
        cpu.call("L2ActiveFill", a=row, bc=128)
        y = cpu.addr("L2_LIST_Y") + 11
        s = cpu.screen()
        red = cpu.addr("L2_SET_RED")
        active = cpu.addr("L2_SET_ACTIVE")
        band = s[y * 256 : y * 256 + 10]
        self.assertEqual(set(band), {red + 10})
        bar_x = cpu.addr("L2_BAR_X")
        bar_w = cpu.addr("L2_BAR_W")
        bar_pixels = set(s[y * 256 + bar_x : y * 256 + bar_x + bar_w])
        self.assertTrue(bar_pixels - {cpu.addr("L2_MAIN") + 1} <= set(range(red, red + 12)), bar_pixels)
        self.assertFalse(bar_pixels & set(range(active, active + 12)), bar_pixels)
        # Subsequent active fill on the same row repaints active blue cleanly.
        cpu.call("L2ActiveFill", a=row, bc=64)
        self.assertIn(active + 10, set(cpu.screen()[y * 256 : y * 256 + 10]))

    def write_u32(self, cpu, addr, value):
        cpu.mem[addr : addr + 4] = int(value).to_bytes(4, "little")

    def sample(self, cpu, progress, *, manifest=1, sess_addr=0xB800,
               file_size=0, file_rem=0, start_tick=0, now_tick=0,
               sess_bytes=0, sess_sec=0, sess_ticks=0):
        self.write_u32(cpu, cpu.addr("L2_FILE_SIZE"), file_size)
        self.write_u32(cpu, cpu.addr("L2_XFER_REM"), file_rem)
        self.write_u32(cpu, cpu.addr("L2_XFER_START"), start_tick)
        self.write_u32(cpu, cpu.addr("L2_IM2_TICKS"), now_tick)
        self.write_u32(cpu, sess_addr, sess_bytes)
        self.write_u32(cpu, sess_addr + 4, sess_sec)
        cpu.mem[sess_addr + 8] = sess_ticks
        cpu.call("L2ChartSample", a=progress, bc=manifest, hl=sess_addr)

    def test_chart_sample_accumulates_tiny_files_without_slits_or_spikes(self):
        cpu = DrawCpu(self.driver)
        cpu.call("L2ChartInit")
        self.assertEqual(cpu.read("chart_hz"), 50)
        sizes = [20, 1000] * 6
        total = sum(sizes)
        sess_bytes, sess_ticks = 0, 0
        for index, size in enumerate(sizes):
            start = 100 + index * 3
            progress = 255 if index == len(sizes) - 1 else min(254, (sess_bytes + size) * 256 // total)
            self.sample(
                cpu, progress, file_size=size, file_rem=0,
                start_tick=start, now_tick=start + 1,
                sess_bytes=sess_bytes, sess_sec=sess_ticks // 50, sess_ticks=sess_ticks % 50,
            )
            if sess_ticks + 1 < 12:
                self.assertEqual(cpu.read("chart_x"), 0xFF)
            sess_bytes += size
            sess_ticks += 3  # 1 tick active + 2 ticks close/beep/reply -> ~9 KB/s average

        end_x = cpu.addr("L2_CHART_END") - 1
        self.assertEqual(cpu.read("chart_x"), end_x)
        self.assertEqual(cpu.read("chart_top"), 1)  # 10K scale matches 9 KB/s average
        rates = list(cpu.mem[cpu.addr("chart_rates") : cpu.addr("chart_rates") + end_x + 1])
        self.assertTrue(all(7 <= rate <= 10 for rate in rates), rates)
        s = cpu.screen()
        base = cpu.addr("L2_CHART_BASE")
        self.assertTrue(all(s[base * 256 + x] != cpu.addr("L2_CHART_LINE") for x in range(end_x + 1)))

    def test_chart_sample_draws_single_short_file_at_completion(self):
        for size, elapsed, want_rate in ((1000, 1, 49), (500, 0, 24), (20, 1, 0)):
            with self.subTest(size=size, elapsed=elapsed):
                cpu = DrawCpu(self.driver)
                cpu.call("L2ChartInit")
                self.sample(cpu, 255, manifest=0, file_size=size, file_rem=0,
                            start_tick=500, now_tick=500 + elapsed)
                self.assertEqual(cpu.read("chart_x"), cpu.addr("L2_CHART_END") - 1)
                self.assertEqual(cpu.read("chart_rate"), want_rate)

    def test_chart_sample_handles_large_files_60hz_and_unmanifested(self):
        # 50 Hz 1 MiB stream (32 KiB / 19 ticks ~ 84 KB/s) with an SD stall dip & recovery.
        cpu = DrawCpu(self.driver)
        cpu.call("L2ChartInit")
        steps = ((64, 32768, 19), (128, 65536, 38), (192, 98304, 88), (255, 131072, 107))
        for prog, done, now in steps:
            self.sample(cpu, prog, file_size=131072, file_rem=131072 - done,
                        start_tick=1000, now_tick=1000 + now)
        self.assertEqual(cpu.read("chart_x"), cpu.addr("L2_CHART_END") - 1)
        rates = list(cpu.mem[cpu.addr("chart_rates") : cpu.addr("chart_rates") + cpu.addr("L2_CHART_END")])
        self.assertEqual(rates[0], 84)
        self.assertEqual(rates[70], 84)
        self.assertEqual(rates[140], 58)  # EMA (84 + 32) / 2
        self.assertEqual(rates[-1], 71)   # EMA (58 + 84) / 2

        # > 32 MiB delta triggers right shift without overflowing 32-bit multiply.
        cpu = DrawCpu(self.driver)
        cpu.call("L2ChartInit")
        big = 40 << 20
        self.sample(cpu, 255, manifest=0, file_size=big, file_rem=0,
                    start_tick=0, now_tick=512000)  # 40 MiB / 10240s = 4 KB/s
        self.assertEqual(cpu.read("chart_rate"), 4)

        # 60 Hz sampled via NextReg #05, and unmanifested C=0 ignores stale session stats.
        cpu = DrawCpu(self.driver)
        cpu.regs[5] = 4
        cpu.call("L2ChartInit")
        self.assertEqual(cpu.read("chart_hz"), 60)
        self.sample(cpu, 255, manifest=0, file_size=10240, file_rem=0,
                    start_tick=0xFFFFFFF0, now_tick=2,  # 18 ticks @ 60 Hz -> 33 KB/s
                    sess_bytes=999999, sess_sec=999, sess_ticks=50)
        self.assertEqual(cpu.read("chart_rate"), 33)

    def test_format_size_matches_units_rounding_and_whole_mib_fallback(self):
        cases = (
            (0, "0B"),
            (1023, "1023B"),
            (1024, "1K"),
            (1025, "2K"),
            (1048575, "1024K"),
            (1048576, "1.0M"),
            (1310720, "1.2M"),   # ties-to-even at 1.25 MiB
            (1835008, "1.8M"),   # ties-to-even at 1.75 MiB
            (0x80000000, "2048.0M"),
            (0xFFFFFFFF, "4096.0M"),
        )
        cpu = DrawCpu(self.driver)
        for size, expected in cases:
            with self.subTest(size=size):
                cpu.mem[0x7000:0x700C] = b"\xAA" * 12
                cpu.call(
                    "L2FormatSize",
                    a=0,
                    bc=0x7000,
                    de=size >> 16,
                    hl=size & 0xFFFF,
                )
                got = bytes(cpu.mem[0x7000:0x700C]).split(b"\0", 1)[0].decode()
                self.assertEqual(got, expected)
                self.assertEqual(cpu.pair(1), 0x7000 + len(expected))

        # A=1 rounds the saved whole MiB for 6-byte manifest entries (>= 1000 MiB).
        for size, expected in ((1000 << 20, "1000M"), ((1000 << 20) + (512 << 10), "1001M")):
            with self.subTest(compact=size):
                cpu.mem[0x7000:0x700C] = b"\xAA" * 12
                cpu.call("L2FormatSize", a=0, bc=0x7000, de=size >> 16, hl=size & 0xFFFF)
                cpu.call("L2FormatSize", a=1, bc=(size >> 16) & 0xFF)
                got = bytes(cpu.mem[0x7000:0x700C]).split(b"\0", 1)[0].decode()
                self.assertEqual(got, expected)

    def test_middle_scale_dots_appear_inside_filled_columns_for_receive_and_send(self):
        base = None
        for sending in (False, True):
            with self.subTest(sending=sending):
                cpu = DrawCpu(self.driver)
                cpu.regs[0x12] = 9
                cpu.call("L2Init")
                if sending:
                    cpu.call("L2Send")
                cpu.call("L2ChartInit")
                base = cpu.addr("L2_CHART_BASE")
                mid_y = base - 8
                # Below midpoint (height 5 at 3 KB/s on scale 10): L2_GRID remains visible on empty background.
                cpu.call("L2ChartTo", a=10, bc=3)
                cpu.call("L2HeadErase")
                s = cpu.screen()
                for x in range(cpu.read("chart_x") + 1):
                    self.assertEqual(s[mid_y * 256 + x], cpu.addr("L2_GRID") if x % 3 == 0 else 0, x)

                # Exactly at midpoint (height 8 at 5 KB/s on scale 10): top contour line stays unbroken.
                first_mid = cpu.read("chart_x") + 1
                cpu.call("L2ChartTo", a=20, bc=5)
                cpu.call("L2HeadErase")
                s = cpu.screen()
                for x in range(first_mid, cpu.read("chart_x") + 1):
                    self.assertEqual(s[mid_y * 256 + x], cpu.addr("L2_CHART_LINE"), x)

                # Above midpoint (height 14): x % 3 == 0 shows black dot inside fill, restored on head erase & redraw.
                cpu.call("L2ChartTo", a=40, bc=10)
                first_high = 20 * cpu.addr("L2_CHART_END") // 256 + 1
                s_with_head = cpu.screen()
                self.assertEqual(s_with_head[mid_y * 256 + cpu.read("chart_x")], cpu.addr("L2_HEAD"))
                cpu.call("L2HeadErase")
                s = cpu.screen()
                grad_range = set(range(cpu.addr("L2_CHART_GRAD"), cpu.addr("L2_CHART_GRAD") + 8))
                for x in range(first_high, cpu.read("chart_x") + 1):
                    if x % 3 == 0:
                        self.assertEqual(s[mid_y * 256 + x], 0, (sending, x))
                    else:
                        self.assertIn(s[mid_y * 256 + x], grad_range, (sending, x))
                # Rescale higher (scale 10 -> 40) drops height 10 below midpoint, revealing L2_GRID again.
                cpu.call("L2ChartTo", a=60, bc=40)
                cpu.call("L2HeadErase")
                s = cpu.screen()
                for x in range(first_high, 40 * cpu.addr("L2_CHART_END") // 256 + 1):
                    self.assertEqual(s[mid_y * 256 + x], cpu.addr("L2_GRID") if x % 3 == 0 else 0, x)


if __name__ == "__main__":
    unittest.main()
