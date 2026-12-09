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
        super().__init__(True)
        self.ix = 0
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
        cls.driver = cls.dot[0x2000:]

    def load(self, cpu, warm=0):
        cpu.write("warm_restart_mode", warm)
        self.assertIsNone(cpu.run("L2.Load"))
        self.assertEqual(cpu.slot2, 10)
        return not cpu.f & 1

    def test_loader_carries_the_driver_after_its_first_8k(self):
        self.assertEqual(self.driver[:5], b"BRL2\x06")
        for entry in range(5, L2E_END, 3):
            self.assertEqual(self.driver[entry], 0xC3, entry)  # JP per ABI entry
        self.assertLessEqual(len(self.driver), 0x2000)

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

    def test_no_free_page_stops_before_reading(self):
        cpu = PageCpu(self.dot, free_pages=())
        self.assertFalse(self.load(cpu))
        self.assertEqual(cpu.calls, [0x94])
        self.assertEqual(cpu.read("L2.page"), 0)

    def test_warm_restart_keeps_the_parked_page(self):
        cpu = PageCpu(self.dot, free_pages=())
        cpu.pages[PAGE] = self.driver + bytes(0x2000 - len(self.driver))
        cpu.write("L2.PAGE_PARK", PAGE)
        self.assertTrue(self.load(cpu, warm=3))
        self.assertEqual(cpu.calls, [])
        self.assertEqual(cpu.read("L2.page"), PAGE)
        # A parked page without the driver falls back to a cold load.
        cpu = PageCpu(self.dot)
        cpu.write("L2.PAGE_PARK", 7)
        self.assertTrue(self.load(cpu, warm=3))
        self.assertEqual(cpu.calls[0], 0x94)
        self.assertEqual(cpu.read("L2.page"), PAGE)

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

        # Even if the allocated page held stale "BRL2\x06" magic, 0 bytes read must fail.
        cpu = PageCpu(self.dot[:0x2000])
        cpu.pages[PAGE] = b"BRL2\x06" + bytes(0x2000 - 5)
        self.assertFalse(self.load(cpu))
        self.assertEqual(cpu.free_pages, [PAGE])
        self.assertEqual((cpu.read("L2.page"), cpu.read("L2.PAGE_PARK")), (0, 0))



class DrawCpu(Cpu):
    """The driver page at #4000; Layer 2 pages 18..23 map through NEXTREG #53."""

    def __init__(self, driver):
        super().__init__(True)
        self.mem[0x4000 : 0x4000 + len(driver)] = driver
        self.symbols.update(
            (name, int(value, 16))
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$", DRIVER_SYM.read_text(), re.M
            )
        )
        self.slot3, self.pages = 11, {}
        self.palette, self.entry, self.half = {}, 0, None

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

    def call(self, name, a=0, bc=0, hl=0, de=0):
        self.r[7] = a
        self.pair(0, bc)
        self.pair(1, de)
        self.pair(2, hl)
        self.run(name)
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
        cls.driver = LOADER.read_bytes()[0x2000:]

    def test_first_column_gradient_at_every_height_across_mmu_pages(self):
        for height in range(18):
            with self.subTest(height=height):
                cpu = DrawCpu(self.driver)
                cpu.write("chart_fast", 2)
                # At 2 Mbaud the chart height is floor(13 * speed / 64).
                cpu.call("L2ChartTo", a=1, bc=(64 * height + 12) // 13)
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

    def test_progress_bar_shades_its_zone_dark_to_bright(self):
        cpu = DrawCpu(self.driver)
        row = cpu.addr("QUEUE_FIRST_ROW") + 1
        top = cpu.addr("L2_LIST_Y") + 11 - 2  # the line's 10-line band
        x0, w = cpu.addr("L2_BAR_X"), cpu.addr("L2_BAR_W")
        base = cpu.addr("L2_SET_ACTIVE")
        dither = cpu.mem[cpu.addr("l2_dither") : cpu.addr("l2_dither") + 16]
        for fill in (0, 128, 254):
            cpu.call("L2ActiveFill", a=row, bc=fill)
            s = cpu.screen()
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
        cpu.call("L2ChartInit", a=2)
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
        grid = [x for x in range(256) if s[(base - 8) * 256 + x] == cpu.addr("L2_GRID")]
        self.assertEqual(min(grid), 0)  # the chart starts at the left edge
        self.assertLess(max(grid), cpu.addr("L2_LABEL_X"))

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
        self.assertEqual(changed, {*range(active, active + 12), line, *range(grad, grad + 8), cpu.addr("L2_HEAD")})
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


if __name__ == "__main__":
    unittest.main()
