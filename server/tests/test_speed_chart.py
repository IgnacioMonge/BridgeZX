"""Classic speed chart and status percentage against a model of the screen."""

import random
import unittest

from test_banner_logo_execution import scanline
from test_shrink_ui import StatusCpu, capture, manifest

WIDTH, HEIGHT, STEP = 240, 15, 12

# Dots at the top, the middle and 0 of the scale.
GRID = {(x, y) for x in range(0, WIDTH, 4) for y in (152, 159, 166)}
MIDPOINTS = {(x, 159) for x in range(0, WIDTH, 4)}


class Chart:
    """Columns follow the progress of the operation; speeds are 1/15 KB/s."""

    def __init__(self, total):
        self.total, self.rates, self.scale, self.rate = total, [], 0, 0

    def progress(self, done):
        total = self.total
        while total > 0xFFFF:  # whole bytes, as the Z80 drops them
            total, done = total >> 8, done >> 8
        if total > 0x7FFF:
            total, done = total >> 1, done >> 1
        return min(255, done * 256 // total)

    def fill(self, done):
        x = self.progress(done)
        self.rates += [self.rate] * (x - x // 16 - len(self.rates))
        if self.rates:
            self.scale = max(self.rates) // HEIGHT + 1

    def sample(self, ticks, count, done):
        rate = min(255, count // 64 * 47 // min(ticks, 255))
        self.rate = (self.rate + rate) // 2 if self.rate else rate
        self.fill(done)

    def pixels(self):
        lines = {(x, 166 - y) for x, rate in enumerate(self.rates) for y in range(rate // self.scale + 1)}
        return (lines | GRID) - (lines & MIDPOINTS)


class TestSpeedChart(unittest.TestCase):
    def start(self, total=1 << 20, *, mode="recv"):
        cpu = StatusCpu(mode=mode)
        cpu.mem[0xFC00:0xFCFC] = bytes([0xA5]) * 0xFC  # uninitialized RAM
        cpu.lowest_sp = cpu.sp
        self.now, self.total, self.before, self.done, self.active = 0xFFFFF0, total, 0, 0, 0
        cpu.write("Wifi.queue_manifest_loaded", 1)
        cpu.write("Wifi.operation_state_total_bytes", total, 4)
        self.clock(cpu)
        cpu.run("UI.DrawEmptyBar")
        return cpu

    def clock(self, cpu):
        """One raw file after the bytes of the earlier ones."""
        cpu.write("Wifi.IM2_TICKS", self.now, 4)
        for name, value in (("session_bytes_lo", self.before), ("operation_state_wire_bytes", self.before),
                            ("total_size_lo", self.total - self.before),
                            ("xfer_rem_lo", self.total - self.before - self.done), ("done_lo", self.done),
                            ("rx_ticks", self.active)):
            cpu.write("Wifi." + name, value, 4)

    def next_file(self, cpu):
        self.before, self.done = self.before + self.done, 0
        cpu.run("Wifi.StartFileTimer")  # takes the last count of the file
        self.active = 0
        self.clock(cpu)

    def drawn(self, cpu):
        return {(x, y) for y in range(152, 168) for x in range(WIDTH)
                if scanline(cpu, y)[x // 8] & 128 >> x % 8}

    def label(self, cpu):
        return b"".join(scanline(cpu, y, 30, 2) for y in range(152, 168))

    def test_the_chart_spans_the_operation_whatever_its_size_and_speed(self):
        for total, peak in ((700, 700), (9000, 1460), (70000, 5000), (400000, 1500), (1 << 20, 5900),
                            (3 << 20, 40000), ((1 << 32) - 1, 60000)):
            with self.subTest(total=total):
                rng = random.Random(total)
                cpu, chart = self.start(total), Chart(total)
                self.assertEqual(self.drawn(cpu), GRID)
                self.now += 5000  # the peer may take long to open the first file
                self.clock(cpu)
                cpu.run("Wifi.StartFileTimer")
                window, pending, widths = 0, 0, []
                for i in range(400):
                    step = rng.randrange(1, peak + 1) if total < 1 << 24 else total // 400
                    count = min(step, total - self.before - self.done)
                    ticks = rng.choice((1, 7, 9, 26, 31, 60))
                    self.now += ticks * 7  # decoding and SD writes take no part
                    self.active += ticks
                    self.done += count
                    self.clock(cpu)
                    window, pending = window + ticks, pending + count
                    before = bytes(cpu.mem[0x4000:0x5B00])
                    cpu.run("UI.ChartSample", limit=3_000_000)
                    done = self.before + self.done
                    if window < STEP:
                        self.assertEqual(bytes(cpu.mem[0x4000:0x5B00]), before)
                    else:
                        chart.sample(window, pending & 0xFFFF, done)
                        window = pending = 0
                        self.assertEqual(cpu.read("UI.chart_scale"), chart.scale)
                        if i % 8 == 0:
                            self.assertEqual(self.drawn(cpu), chart.pixels(), i)
                    widths.append(len(chart.rates))
                    if done == total:
                        break
                    if i % 40 == 39:
                        self.next_file(cpu)
                self.now += 3
                self.done = total - self.before
                self.clock(cpu)
                cpu.run("UI.UpdateProgressBar", limit=3_000_000)
                if not chart.rates:
                    chart.sample(max(window, 1), pending, total)
                chart.fill(total)
                self.assertEqual(len(chart.rates), WIDTH)
                self.assertEqual(cpu.read("UI.chart_x"), WIDTH)
                self.assertEqual(self.drawn(cpu), chart.pixels())
                self.assertEqual(widths, sorted(widths))
                self.assertGreater(cpu.lowest_sp, 0xFAC0)
                # The neighbours: tick counter, notice countdown and IM2 routine.
                self.assertEqual(cpu.read("Wifi.IM2_TICKS", 4), self.now)
                self.assertEqual(cpu.read("Wifi.LFN_NOTICE_TICKS"), 0)
                self.assertEqual(cpu.addr("UI.chart_rate") + 1, cpu.addr("Wifi.IM2_ISR"))
                screen = bytes(cpu.mem[0x5000:0x5800])
                for _ in range(2):  # nothing is added after the end
                    self.now += 300
                    self.clock(cpu)
                    cpu.run("UI.ChartSample")
                    cpu.run("UI.UpdateProgressBar")
                self.assertEqual(bytes(cpu.mem[0x5000:0x5800]), screen)

    def test_middle_dots_invert_only_inside_the_fill_and_follow_rescaling(self):
        cpu = self.start()
        cpu.run("Wifi.StartFileTimer")
        # Below, exactly at, then above the centre, crossing a byte boundary.
        # The last sample doubles the scale and uncovers the dot at x=4.
        for width, rate, middle in (
            (3, 6, b"\x88\x88"),
            (7, 7, b"\x96\x88"),
            (9, 14, b"\x97\x08"),
            (10, 15, b"\x89\x48"),
        ):
            cpu.write("UI.chart_rate", rate)
            cpu.r[7] = width  # progress and column count coincide below 16
            cpu.run("UI.ChartSample.fill")
            self.assertEqual(scanline(cpu, 159, 0, 2), middle)
            self.assertEqual(scanline(cpu, 159, 2, 28), b"\x88" * 28)

    def test_a_new_operation_starts_an_empty_chart(self):
        cpu = self.start(40000)
        cpu.run("Wifi.StartFileTimer")
        self.active, self.done = 100, 20000
        self.clock(cpu)
        cpu.run("UI.ChartSample", limit=2_000_000)
        self.assertTrue(self.drawn(cpu) - GRID)
        cpu.run("UI.DrawEmptyBar")
        self.assertEqual(self.drawn(cpu), GRID)
        self.assertEqual(self.label(cpu), bytes(32))
        cpu.run("UI.UpdateProgressBar")  # not started: no columns
        self.assertEqual(self.drawn(cpu), GRID)
        self.done = 0  # a file header clears it before the timer starts
        self.clock(cpu)
        cpu.run("Wifi.StartFileTimer")
        self.active = 0
        chart = Chart(40000)
        self.active, self.done = 25, 5000
        self.clock(cpu)
        cpu.run("UI.ChartSample", limit=2_000_000)
        chart.sample(25, 5000, 5000)
        self.assertEqual(self.drawn(cpu), chart.pixels())
        self.assertEqual(len(chart.rates), 31 - 1)

    def test_blocks_and_file_ends_reach_the_chart(self):
        for entry in ("UI.MaybeUpdateTransferInfo", "Wifi.consumeChunk.mark_done", "UI.SendResult"):
            with self.subTest(entry=entry):
                cpu = self.start(8192, mode="send" if entry == "UI.SendResult" else "recv")
                cpu.run("Wifi.StartFileTimer")
                # Both callers date the first rate from the low tick word.
                self.assertEqual(cpu.pair(2), self.now & 0xFFFF)
                for name in ("UI.UpdateTransferInfo", "UI.QueueDrawMiniBarCached", "Wifi.QueueMarkCurrentOk"):
                    cpu.hook(name)
                self.now, self.active, self.done = self.now + 25, 25, 2048
                self.clock(cpu)
                cpu.write("Sender.exit_code", 0)
                cpu.run(entry)
                columns = {(x, 166 - y) for x in range(60) for y in range(60 // 5 + 1)}
                self.assertEqual(self.drawn(cpu), (GRID | columns) - (columns & MIDPOINTS))

    def test_only_the_last_file_of_a_batch_draws_its_end_before_the_reply(self):
        drawing = ["ChartSample", "UpdateProgressBar", "UpdateTransferInfoAtTicks"]
        for current, valid, expected in (
            (1, True, ["OK", *drawing, "AddSessionBytes", "page 2"]),
            (2, True, [*drawing, "OK", "AddSessionBytes"]),
            (1, False, [*drawing, "AddSessionBytes", "ER", "page 2"]),
            (2, False, [*drawing, "AddSessionBytes", "ER"]),
        ):
            with self.subTest(current=current, valid=valid):
                cpu = self.start(8192)
                cpu.run("Wifi.StartFileTimer")
                self.now, self.done = self.now + 25, 4096
                self.clock(cpu)
                for name, value in (("batch_curr", current), ("batch_total", 2), ("operation_state_final_manifest", 1)):
                    cpu.write("Wifi." + name, value)
                events = []

                def reply(text):
                    def hook(c):
                        events.append(text)
                        c.write("Wifi.IM2_TICKS", self.now + 9, 4)  # not part of the file
                        c.f = 0
                    return hook

                def info(c):
                    events.append(drawing[2])
                    self.assertEqual((c.pair(2), c.pair(1)), (25, 0))

                for name in drawing[:2]:
                    cpu.hook("UI." + name, lambda c, name=name: events.append(name))
                cpu.hook("UI." + drawing[2], info)
                cpu.hook("Wifi.AddSessionBytes", lambda c: events.append("AddSessionBytes"))
                cpu.hook("UI.QueueEnsurePage", lambda c: events.append(f"page {c.r[7]}"))
                cpu.hook("Wifi.sendAckFile", reply("OK"))
                cpu.hook("Wifi.sendNakFile", reply("ER"))
                cpu.hook("Wifi.CrcVerify", lambda c: setattr(c, "f", int(not valid)))
                for name in ("EsxDOS.closeOnly", "EsxDOS.deleteFile"):
                    cpu.hook(name, lambda c: setattr(c, "f", 0))
                for name in ("UI.QueueDrawMiniBarCached", "UI.showStatusDeleting", "Wifi.QueueMarkCurrentOk",
                             "Wifi.QueueMarkReceiveFail", "Display.showStatus", "BeepSuccess", "BeepError"):
                    cpu.hook(name)
                self.assertIsNone(cpu.run("Wifi.consumeChunk.mark_done"))
                stop = "Wifi.recv_keep_ui" if current == 1 else "Wifi.recv_no_ui.check_batch_end"
                self.assertEqual(cpu.run("Wifi.recv_no_ui.finalize_transfer", (stop,)), stop)
                self.assertEqual(events, expected)

    def test_the_page_turned_after_a_reply_matches_the_one_drawn_on_arrival(self):
        turned = 0
        for current in range(1, 17):
            screens = []
            for early in (True, False):
                cpu = StatusCpu()
                cpu.lowest_sp = cpu.sp
                manifest(cpu)
                cpu.run("Wifi.QueueManifestReady", limit=2_000_000)
                cpu.write("Wifi.batch_curr", 0)
                cpu.run("UI.QueueCommitManifestView", limit=4_000_000)
                cpu.write("Wifi.batch_curr", current)
                cpu.run("UI.QueueDrawCurrentFile", limit=4_000_000)
                cpu.run("Wifi.QueueMarkCurrentOk", limit=2_000_000)
                top = cpu.read("UI.queue_top_line")
                if early:
                    cpu.r[0] = current
                    stop = "Wifi.recv_keep_ui"
                    self.assertEqual(cpu.run("Wifi.recv_no_ui.next_file", (stop,), 4_000_000), stop)
                    self.assertEqual(cpu.read("Wifi.batch_curr"), current)
                    turned += cpu.read("UI.queue_top_line") != top
                    cpu.hook("UI.QueueDrawManifestPage", lambda c: self.fail("page drawn twice"))
                cpu.write("Wifi.batch_curr", current + 1)
                cpu.run("UI.QueueDrawCurrentFile", limit=4_000_000)
                screens.append(bytearray(cpu.mem[0x4000:0x5B00]))
            if cpu.read("UI.queue_top_line") != top:
                # Size and CRC of the page's first file: white, as in the other rows.
                row = 0x1800 + 32 * cpu.addr("UI.QUEUE_FIRST_ROW")
                self.assertEqual(screens[1][row + 25:row + 32], b"\x46" * 7)
                screens[1][row + 25:row + 32] = b"\x47" * 7
            with self.subTest(current=current):
                self.assertEqual([hex(0x4000 + i) for i in range(0x1B00) if screens[0][i] != screens[1][i]], [])
        self.assertEqual(turned, 1)

    def test_scale_labels(self):
        cpu = self.start(100000)
        cpu.run("Wifi.StartFileTimer")
        glyphs = capture(cpu)
        for count, labels in ((2048, [" ", "5"]), (2048, None), (9000, ["1", "1"])):
            glyphs.clear()
            self.active, self.done = self.active + 25, self.done + count
            self.clock(cpu)
            cpu.run("UI.ChartSample", limit=2_000_000)
            # The scale is drawn again only when it grows.
            self.assertEqual([(chr(c), y, x) for c, y, x in glyphs],
                             labels and [(labels[0], 19, 61), (labels[1], 19, 62), ("K", 19, 63), ("0", 20, 63)] or [])
            self.assertEqual(cpu.read("UI.font64_y_offset"), 0)

    def test_rules_and_columns_never_share_attributes(self):
        cpu = self.start()
        cpu.hook("UI.QueueDrawScrollIndicators")
        cpu.mem[0x5800:0x5B00] = bytes([0x47]) * 0x300
        cpu.run("UI.QueueDrawLowerPanel", limit=2_000_000)
        cpu.run("Wifi.StartFileTimer")
        self.active, self.done = 250, 60000
        self.clock(cpu)
        cpu.run("UI.ChartSample", limit=2_000_000)
        for ink in ("OK", "FAIL", "WARN"):  # no status ink reaches a rule
            cpu.pair(2, cpu.addr("UI.msg_status_ok"))
            cpu.r[1] = cpu.addr("UI.ATTR_STATUS_" + ink)
            cpu.run("Display.showStatus")
            self.assertEqual(cpu.mem[0x5AC0:0x5AE0], bytes([cpu.addr("UI.ATTR_STATUS_" + ink)]) * 32)
        for y in (146, 173):
            self.assertEqual(scanline(cpu, y), b"\xff" * 32)
            row = 0x5800 + (y >> 3) * 32
            self.assertEqual(cpu.mem[row:row + 32], b"\x47" * 32)
            for other in range(y & ~7, (y | 7) + 1):
                if other != y:
                    self.assertFalse(any(scanline(cpu, other)), other)

    def test_the_whole_chart_is_cleared_after_a_transfer_or_an_error(self):
        for entry in ("UI.Wifi_UiClearTransferArea", "UI.QueueClearLowerPanel"):
            with self.subTest(entry=entry):
                cpu = self.start(8192)
                cpu.run("Wifi.StartFileTimer")
                self.active, self.done = 60, 8192
                self.clock(cpu)
                cpu.run("UI.UpdateProgressBar", limit=2_000_000)
                self.assertEqual({x for x, y in self.drawn(cpu)}, set(range(WIDTH)))
                cpu.run(entry)
                for y in range(136, 176):
                    self.assertEqual(scanline(cpu, y), bytes([255 * (y == 173)]) * 32, y)
                self.assertEqual(cpu.mem[0x5A20:0x5AC0], b"\x47" * 160)

    def test_a_rejected_update_leaves_no_chart_for_the_next_queue(self):
        for next_uart in (False, True):
            with self.subTest(next=next_uart):
                cpu = StatusCpu(next_uart)
                cpu.lowest_sp = cpu.sp
                cpu.write("UI.queue_lower_panel_drawn", 1)
                for name in ("Wifi.sendNak", "Wifi.ResetActiveSocket"):
                    cpu.hook(name, lambda c: setattr(c, "f", 0))
                if next_uart:
                    cpu.hook("L2.Far", lambda c: c.push(c.pop() + 1))
                self.assertEqual(cpu.run("Wifi.recv_no_ui.finalize_update_rejected", ("Wifi.recv",),
                                         limit=2_000_000), "Wifi.recv")
                self.assertEqual(cpu.read("UI.queue_lower_panel_drawn"), 0)

    def test_percentage_never_wraps_and_restarts_with_the_operation(self):
        cpu = self.start()
        for total in (255, 256, 511, 512, 767, 768, 1023, 1024, 3071, 1 << 20, (1 << 32) - 1):
            for part in (1, 2, 3, 4, 7, 9):
                done = total * part // 10
                cpu.write("Wifi.operation_state_total_bytes", total, 4)
                cpu.write("Wifi.total_size_lo", total, 4)
                cpu.write("Wifi.xfer_rem_lo", total - done, 4)
                cpu.run("UI.UpdateProgressBar")
                self.assertAlmostEqual(cpu.read("Wifi.last_progress"), done * 100 // total, delta=1)
        cpu.run("UI.DrawEmptyBar")
        text = cpu.addr("UI.msg_status_percent")
        self.assertEqual(bytes(cpu.mem[text:text + 7]), b" (00%)\0")

    def test_a_status_refresh_draws_only_changed_glyphs(self):
        cpu = self.start()
        cpu.write("Display.last_status_ptr", cpu.addr("UI.msg_status_receiving_file"), 2)
        cpu.r[7] = 41
        cpu.run("UI.StatusPercent")
        drawn = []
        cpu.hook("UI.drawChar64.ula", lambda c: drawn.append(chr(c.r[0])))
        cpu.r[7] = 42
        cpu.run("UI.StatusPercent")
        self.assertEqual(drawn, ["2"])


if __name__ == "__main__":
    unittest.main()
