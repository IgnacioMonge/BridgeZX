"""Binary UI regression checks; build Classic and Next before running.

The local CPU extensions model only functional instruction effects. Manifest
esxDOS calls accept fixture paths; no disk, interrupt, ULA timing or hardware
claims. Scratch first-write coverage is limited to the exercised entry paths.
"""

import hashlib
import re
import unittest
from pathlib import Path

import test_control_execution
from test_banner_logo_execution import scanline
from z80_control import Cpu


SCRATCH = {
    "font64_addr": 2, "entry_dir_len": 1, "prev_dir_ptr": 2,
    "prev_dir_len": 1, "completion_avg_kbs": 2, "queue_parse_remaining": 1,
    "entry_idx": 1, "entry_name_len": 1, "entry_size_ptr": 2,
    "entry_name_ptr": 2, "entry_row": 1, "eta_product": 4,
}


class UiCpu(Cpu):
    def push(self, value):
        super().push(value)
        self.lowest_sp = min(self.lowest_sp, self.sp)

    def step(self):
        op, second = self.mem[self.pc:self.pc + 2]
        if op == 0xED and second == 0x23:  # SWAPNIB; flags unchanged
            self.pc += 2
            self.steps += 1
            a = self.r[7]
            self.r[7] = ((a << 4) | (a >> 4)) & 255
        elif op == 0xDD and second in (0x21, 0x23, 0x77):
            self.pc += 2
            self.steps += 1
            if second == 0x21:  # LD IX,nn
                self.ix = self.word()
            elif second == 0x23:  # INC IX
                self.ix = (self.ix + 1) & 65535
            else:  # LD (IX+d),A
                d = self.fetch()
                self.mem[(self.ix + (d if d < 128 else d - 256)) & 65535] = self.r[7]
        else:
            super().step()  # All other unknown instructions fail closed.


class StatusCpu(UiCpu):
    """Runs the status renderer: DI/EI/HALT are no-ops, interrupts are unmodelled."""

    def step(self):
        if self.mem[self.pc] in (0x76, 0xF3, 0xFB):
            self.pc += 1
            self.steps += 1
        else:
            super().step()


class WatchedRam(bytearray):
    def __init__(self, data, addresses):
        super().__init__(data)
        self.addresses = addresses
        self.active = False
        self.written = set()
        self.reads = set()

    def touched(self, key):
        indices = range(*key.indices(len(self))) if isinstance(key, slice) else (key,)
        return self.addresses.intersection(indices)

    def __getitem__(self, key):
        if self.active:
            touched = self.touched(key)
            missing = touched - self.written
            assert not missing, f"Scratch read before write: {sorted(missing)}"
            self.reads.update(touched)
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if self.active:
            self.written.update(self.touched(key))
        super().__setitem__(key, value)

    def poison(self, value):
        assert not self.active
        for address in self.addresses:
            self[address] = value
        self.written.clear()
        self.reads.clear()


def capture(cpu):
    glyphs = []

    def draw(c):
        glyphs.append((c.r[7], c.read("font64_y"), c.read("font64_col")))
        c.r[:] = [0xA5] * 8  # Real drawChar64 may destroy AF/BC/DE/HL.
        c.f = 1

    cpu.hook("drawChar64", draw)
    return glyphs


def stats(cpu):
    start = cpu.addr("xfer_speed_kbs")
    return bytes(cpu.mem[start:start + 8])


def manifest(cpu, nested=b"other/nested"):
    names = [b"root.tap", b"dir/a.tap", b"dir/b.tap", nested + b"/c.tap"]
    names += [nested + f"/file-{n:02d}-with-long-name.tap".encode() for n in range(13)]
    header = bytearray(40)
    header[:6] = b"BRXQ\x03\x11"
    header[6:10] = (17 * 1024).to_bytes(4, "little")
    header[10:18] = b"   17 KB"
    header[18:26] = b"TESTOP01"
    header[26:28] = (17).to_bytes(2, "little")
    header[30:34] = b"\x01\x00\x01\x00"
    header[34:38] = (17 * 1024).to_bytes(4, "little")
    header[38:40] = b"\x03\x00"
    data = header + b"".join(bytes((i,)) + b"  1 KB" + bytes((len(name),)) + name
                             for i, name in enumerate(names, 1))
    queue = cpu.addr("queue_buf")
    cpu.mem[queue:queue + len(data)] = data
    cpu.write("manifest_ptr", queue + len(data), 2)
    cpu.write("batch_total", 17)
    cpu.write("batch_curr", 8)
    for name in ("EsxDOS.getCurrentDir", "EsxDOS.buildPathBuf", "EsxDOS.checkProtectedPath"):
        cpu.hook(name, lambda c: setattr(c, "f", 0))


class TestShrinkUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse the suite's build freshness gate without inheriting its tests.
        test_control_execution.TestControlExecution.setUpClass()

    def run_cpu(self, cpu, entry, stack_limit=1024):
        sp = cpu.sp
        cpu.lowest_sp = sp
        watched = isinstance(cpu.mem, WatchedRam)
        if watched:
            cpu.mem.active = True
        try:
            cpu.run(entry, limit=1500000)
            self.assertEqual(cpu.sp, sp, entry)
            self.assertLessEqual(sp - cpu.lowest_sp, stack_limit, entry)
        finally:
            if watched:
                cpu.mem.active = False

    def test_reload_message_keeps_every_glyph_before_the_payload_is_replaced(self):
        source = Path(__file__).resolve().parents[1] / "experiments/trace_font.inc"
        if not source.exists():  # development-only source, absent from public trees
            self.skipTest("server/experiments/trace_font.inc is not in this tree")
        font = bytes.fromhex(
            " ".join(re.findall(r"#([0-9A-F]{2})", source.read_text()))
        )
        self.assertEqual(len(font), 96 * 8)
        for target in (False, True):
            cpu = UiCpu(target) if target else UiCpu(False, extra_sections=(4,))
            message = b"Reload fail - reset"
            expected = b"".join(font[(c - 32) * 8:(c - 31) * 8] for c in message)
            dest = cpu.addr("Wifi.restart_blob_src.error_glyphs")
            cpu.mem[dest - 1:dest + len(expected) + 1] = bytes([0xA5]) * (len(expected) + 2)
            cpu.pair(1, dest)
            self.run_cpu(cpu, "EsxDOS.expandReloadMessage", 12)
            self.assertEqual(cpu.pair(1), dest + len(expected))
            self.assertEqual(cpu.mem[dest - 1:dest + len(expected) + 1],
                             bytes([0xA5]) + expected + bytes([0xA5]))

    def test_saturated_time_storage_and_completion_preserve_eta_and_stack(self):
        cases = set(range(61)) | {255, 256, 65535, 65536, 0xFFFFFF, 0xFFFFFFFF}
        for hour in (1, 18, 19, 98, 99, 100):
            cases.update(hour * 3600 + delta for delta in (-1, 0, 1, 59, 60, 3599))
        seed = bytes((17, 12, 34, 56, 23, 45, 56, 7))
        for target in (False, True):
            cpu = UiCpu(target)
            glyphs = capture(cpu)
            start = cpu.addr("xfer_speed_kbs")
            for seconds in sorted(cases):
                with self.subTest(next=target, seconds=seconds):
                    hour, rem = divmod(min(seconds, 359999), 3600)
                    minute, second = divmod(rem, 60)
                    cpu.mem[start:start + 8] = seed
                    cpu.pair(2, seconds & 65535)
                    cpu.pair(1, seconds >> 16)
                    if not target:
                        self.run_cpu(cpu, "StoreEtaSeconds32", 8)
                        self.assertEqual(stats(cpu), seed[:1] + bytes((hour, minute, second)) + seed[4:])
                    else:
                        self.run_cpu(cpu, "ConvertSeconds32", 8)
                        self.assertEqual((cpu.r[7], cpu.r[5], cpu.r[3]), (hour, minute, second))
                        self.assertEqual(stats(cpu), seed)
                    cpu.mem[start:start + 8] = seed
                    cpu.write("session_elapsed_sec", seconds, 4)
                    cpu.write("font64_y", 18)
                    cpu.write("font64_col", 43)
                    cpu.write("font64_y_offset", 0)
                    glyphs.clear()
                    self.run_cpu(cpu, "QueueDrawCompletionTime", 16)
                    expected = f"{hour:02}:{minute:02}:{second:02}".encode()
                    self.assertEqual(glyphs, [(char, 18, 43 + i) for i, char in enumerate(expected)])
                    self.assertEqual(cpu.read("font64_col"), 51)
                    self.assertEqual(stats(cpu), seed)

    def test_receive_failure_rows_survive_manifest_reuse_and_stop_at_one_screen(self):
        for target, limit in ((False, 10), (True, 8)):
            cpu = UiCpu(target)
            glyphs = capture(cpu)
            cpu.hook("QueueMarkCurrentDone")
            if target:
                cpu.hook("L2.Far", lambda c: c.push(c.pop() + 1))
            end = cpu.addr("UI.failed_rows") + 32 * limit
            cpu.mem[end:end + 4] = b"STOP"
            queue = cpu.addr("queue_buf")
            for count in (limit, limit + 1, 257, 2):
                with self.subTest(next=target, failures=count):
                    self.run_cpu(cpu, "OperationStateInit")
                    cpu.write("operation_state_active", 1)
                    cpu.write("operation_state_processed", 254, 2)
                    for i in range(count):
                        self.run_cpu(cpu, "QueueResetLocalManifest")
                        cpu.write("queue_manifest_loaded", 1)
                        cpu.write("batch_curr", 1)
                        cpu.mem[queue + 5] = 1
                        name = b"D/" + b"x" * 115 + f"/F{i:03d}.BIN".encode()
                        row = b"\x01    1K" + bytes([len(name)]) + name
                        cpu.mem[queue + 40:queue + 40 + len(row)] = row
                        self.run_cpu(cpu, "QueueMarkReceiveFail")
                    self.assertEqual(cpu.read("operation_state_failed", 2), count)
                    self.assertEqual(cpu.mem[end:end + 4], b"STOP")
                    glyphs.clear()
                    cpu.pair(2, count)
                    self.run_cpu(cpu, "QueueDrawFailures")
                    status = bytes(cpu.mem[cpu.pair(2):cpu.pair(2) + 32]).split(b"\0")[0]
                    self.assertEqual(status, f"First {limit} errors - see PC".encode()
                                     if count > limit else b"Completed with errors")
                    rows = [[" "] * 64 for _ in range(limit)]
                    for char, row, col in glyphs:
                        rows[row - 6][col] = chr(char)
                    for i, line in enumerate(map("".join, rows)):
                        if i >= count:
                            self.assertFalse(line.strip())
                            continue
                        self.assertEqual(line[:3], str(255 + i))
                        self.assertEqual(line[6:30], f"D/xxxxxxxxx...x/F{i:03d}.BIN")
                        self.assertEqual(line[52:], "    1K  FAIL")

    def test_completion_average_renders_wire_rate_and_subone(self):
        for target in (False, True):
            for payload, seconds, expected, stored in (
                (0, 0, " 0", 0), (512, 0, "--", 0xFF00), (512, 1, "<1", 0xFFFF),
                (1024, 1, " 1", 1), (16 * 1024, 1, "16", 16),
                *(((115 * 1024, 1, "115", 115), (300 * 1024, 1, "199", 199)) if target
                  else ((100 * 1024, 1, "99", 99),)),
            ):
                with self.subTest(next=target, payload=payload, seconds=seconds):
                    cpu = UiCpu(target)
                    glyphs = capture(cpu)
                    info = cpu.addr("UI.QUEUE_INFO_ROW")  
                    cpu.write("session_bytes_lo", payload if target else payload * 8, 4)
                    cpu.write("operation_state_wire_bytes", 0 if target else payload, 4)
                    cpu.write("session_elapsed_sec", seconds, 4)
                    cpu.write("session_elapsed_ticks", 0)
                    if target:
                        cpu.write("stats_tick_hz", 50)
                    else:
                        cpu.write("operation_state_rx_ticks", seconds * 50, 4)
                    self.run_cpu(cpu, "QueueDrawCompletionInfo")
                    actual = "".join(chr(char) for char, row, col in glyphs
                                     if row == info and col >= 53)
                    self.assertEqual(actual, f"AVG {expected:3}KB/s")
                    self.assertLessEqual(max(g[2] for g in glyphs), 63)
                    self.assertEqual(cpu.read("completion_avg_kbs", 2), stored)

    def test_next_info_row_inks_labels_values_and_failures(self):
        cpu = UiCpu(True)
        glyphs, far = [], []

        def draw(c):
            glyphs.append((chr(c.r[7]), c.read("font64_y"), c.read("info_ink")))
            c.r[:] = [0xA5] * 8

        def call(c):
            back = c.pop()
            far.append((c.mem[back], c.pair(2)))
            c.push(back + 1)

        cpu.hook("drawChar64", draw)
        cpu.hook("L2.Far", call)
        info = cpu.addr("UI.QUEUE_INFO_ROW")
        for failed in (0, 2):
            with self.subTest(failed=failed):
                glyphs.clear()
                far.clear()
                cpu.write("operation_state_processed", 3, 2)
                cpu.write("operation_state_failed", failed, 2)
                cpu.write("stats_tick_hz", 50)
                cpu.write("Display.status_owner", 0, 2)
                self.run_cpu(cpu, "QueueDrawCompletionInfo")
                self.assertIn(cpu.addr("L2E_DONE"), [entry for entry, _ in far])
                # Failures give "Completed with errors" its " (N ERR)" suffix.
                owner = cpu.addr("UI.msg_status_done_errors") if failed else 0
                self.assertEqual(cpu.read("Display.status_owner", 2), owner)
                if failed:
                    text = cpu.addr("UI.status_text")
                    self.assertEqual(bytes(cpu.mem[text : text + 9]), b" (2 ERR)\0")
                row = [g for g in glyphs if g[1] == info]
                labels = "".join(ch for ch, _, ink in row if ink == 0 and ch != " ")
                self.assertEqual(labels, "FILESDIRERRSIZETIMEAVG")
                alert = "".join(ch for ch, _, ink in row if ink == 2)
                self.assertEqual(alert, "02" if failed else "")
                self.assertEqual(cpu.read("info_ink"), 1)
        glyphs.clear()
        start = cpu.addr("xfer_speed_kbs")
        cpu.mem[start:start + 8] = bytes((9, 255, 255, 255, 0, 0, 0, 0))
        self.run_cpu(cpu, "QueuePaintSpeedEta")
        self.assertEqual("".join(ch for ch, _, ink in glyphs if ink == 0), "--:--:--")
        self.assertEqual("".join(ch for ch, _, ink in glyphs if ink == 1), "09KB/s")

    def test_classic_status_refresh_matches_a_full_status_redraw(self):
        for prefix in (b"Receiving ", b"  Sending "):
            cpu = StatusCpu()
            msg = cpu.addr("UI.msg_status_receiving_file")
            cpu.mem[msg:msg + len(prefix)] = prefix
            cpu.write("Display.last_status_ptr", msg, 2)
            percent = 0
            for total, current in ((32, 1), (32, 9), (32, 10), (99, 99),
                                   (100, 99), (100, 100), (999, 101), (999, 999), (9, 1)):
                with self.subTest(prefix=prefix, total=total, current=current):
                    prior = (current - 1) // 99 * 99
                    queue = cpu.addr("queue_buf")
                    cpu.mem[queue + 28:queue + 30] = prior.to_bytes(2, "little")
                    cpu.write("Wifi.batch_curr", current - prior)
                    cpu.write("Wifi.operation_state_global_files", total, 2)
                    self.run_cpu(cpu, "UI.showStatusReceivingFile")
                    count = f"{current:02}/{total:02}" if total < 100 else f"{current:02}".rjust(3) + f"/{total}"
                    for shown in (percent, percent + 1, percent + 11):
                        cpu.r[7] = shown
                        self.run_cpu(cpu, "UI.StatusPercent")
                        want = prefix + count.encode() + b" (%02d%%)\0" % shown
                        self.assertEqual(cpu.mem[msg:msg + len(want)], want)
                        partial = cpu.mem[0x4000:0x5B00]
                        self.run_cpu(cpu, "Display.StatusMeasure")
                        self.run_cpu(cpu, "Display.StatusWipe")
                        self.run_cpu(cpu, "Display.StatusDraw")
                        self.assertEqual(cpu.mem[0x4000:0x5B00], partial)
                        self.assertEqual(cpu.read("UI.draw64Pattern.scans"), 1)
                    percent += 11

    def test_next_status_percentage_rounds_and_redraws_only_its_message(self):
        cpu = UiCpu(True)
        refreshed = []
        cpu.hook("Display.RefreshStatus", lambda c: refreshed.append(c.pair(2)))
        msg, text = cpu.addr("UI.msg_status_receiving_file"), cpu.addr("UI.status_text")
        cpu.write("UI.status_pct", 0xFF)
        for progress, shown in ((0, b" (0%)"), (1, None), (25, b" (10%)"), (128, b" (50%)"), (255, b" (100%)")):
            with self.subTest(progress=progress):
                refreshed.clear()
                cpu.r[7] = progress
                self.run_cpu(cpu, "UI.StatusPercent")
                self.assertEqual(refreshed, [msg] if shown else [])  # rounded figure unchanged
                if shown:
                    self.assertEqual(bytes(cpu.mem[text : text + len(shown) + 1]), shown + b"\0")
                    self.assertEqual(cpu.read("Display.status_owner", 2), msg)
                    self.assertEqual(cpu.read("Display.status_suffix", 2), text)

        font = Path(__file__).resolve().parents[1].joinpath("font64_bowl.inc").read_text()
        packed = [int(v, 16) for v in re.findall(r"#([0-9A-Fa-f]{2})", font.split("font64_packed:", 1)[1])]
        rows = {chr(c): tuple(n for b in packed[(c - 32) * 3 : (c - 31) * 3] for n in (b >> 4, b & 15)) for c in range(32, 127)}
        bowl = {glyph: ch for ch, glyph in reversed(rows.items())}  # BOWL's S is its 5: the first wins

        def lines():  # pixel lines 176..191, ULA rows 22 and 23
            return [bytes(cpu.mem[0x5000 | (y & 7) << 8 | (y & 0x38) << 2 :][:32]) for y in range(176, 192)]

        def shown():
            rows = lines()[1:13:2]
            return "".join(bowl.get(tuple(r[col >> 1] >> (0 if col & 1 else 4) & 15 for r in rows), "?") for col in range(64))

        cpu = StatusCpu(True)
        cpu.write("Display.last_status_ptr", msg, 2)
        cpu.write("Display.status_owner", msg, 2)
        cpu.write("Display.status_suffix", text, 2)
        cpu.mem[text : text + 7] = b" (50%)\0"
        cpu.pair(2, cpu.addr("UI.msg_status_ok"))
        self.run_cpu(cpu, "Display.RefreshStatus")
        self.assertEqual((set(b"".join(lines())), cpu.f & 0x40), ({0}, 0))  # another status: NZ, untouched
        send_cpu = UiCpu(True, mode="send")
        prefix = send_cpu.addr("UI.msg_send_prefix")
        for head, tail in ((b"", b" (50%)"), (b"", b" (51%)"), (bytes(send_cpu.mem[prefix : prefix + 10]), b" (51%)")):
            with self.subTest(head=head, tail=tail):
                if head:  # "  Sending ": the leading blanks are not shown
                    cpu.mem[msg : msg + 10] = head
                cpu.mem[text : text + len(tail) + 1] = tail + b"\0"
                cpu.pair(2, msg)
                self.run_cpu(cpu, "Display.RefreshStatus")
                self.assertTrue(cpu.f & 0x40)
                want = "".join(bowl[rows[ch]] for ch in bytes(cpu.mem[msg : msg + 17]).decode().lstrip() + tail.decode())
                self.assertEqual(shown(), (" " * ((64 - len(want)) // 2) + want).ljust(64))
                pixels = lines()
                self.assertEqual(pixels[1:13:2], pixels[2:13:2])  # each glyph row twice
                self.assertEqual(set(pixels[0] + b"".join(pixels[13:])), {0})  # clear of the bottom
                self.assertEqual(cpu.read("UI.draw64Pattern.scans"), 1)

    def test_eta_renderer_known_unknown_and_speed_limits(self):
        for target in (False, True):
            cpu = UiCpu(target)
            glyphs = capture(cpu)
            most = "100" if target else "99"
            for speed, text in ((0, "<1"), (1, "01"), (99, "99"), (100, most), (255, "--")):
                for hms in ((0, 0, 0), (1, 2, 3), (99, 59, 59), (255, 255, 255)):
                    with self.subTest(next=target, speed=speed, hms=hms):
                        start = cpu.addr("xfer_speed_kbs")
                        seed = bytes((speed, *hms, 23, 45, 56, 7))
                        cpu.mem[start:start + 8] = seed
                        cpu.write("font64_y_offset", 5)
                        glyphs.clear()
                        self.run_cpu(cpu, "QueuePaintSpeedEta")
                        eta = "--:--:--" if hms[0] == 255 else "%02d:%02d:%02d" % hms
                        self.assertEqual(bytes(g[0] for g in glyphs), (text + "KB/s" + eta).encode())
                        self.assertEqual(stats(cpu), seed)
                        self.assertEqual(cpu.read("font64_y_offset"), 0)

    def test_the_safe_mode_notice_stays_whole_until_the_first_transfer(self):
        cpu = UiCpu(True)
        cpu.hook("L2.Far", lambda c: c.push(c.pop() + 1))
        for name in ("QueueDrawListeningStatus", "showStatusConnecting.neutral", "QueueDrawInfo"):
            cpu.hook(name)

        def rows():  # screen rows 20 and 21, one line after another
            return b"".join(bytes(cpu.mem[0x5000 | line << 8 | row << 5:][:32])
                            for row in (4, 5) for line in range(8))

        cpu.write("safe_mode_notice_pending", 1)
        self.run_cpu(cpu, "Wifi_UiResetToWaiting")
        whole = rows()
        self.assertTrue(any(whole[:256]) and any(whole[256:]))  # it spans both rows
        for _ in range(3):  # an identity check returns to the waiting screen
            self.run_cpu(cpu, "Wifi_UiResetToWaiting")
            self.assertEqual(rows(), whole)
        self.run_cpu(cpu, "Wifi_UiClearTransferArea")  # no room for the first file
        self.assertFalse(any(rows()))
        self.run_cpu(cpu, "Wifi_UiResetToWaiting")
        self.assertEqual(rows(), whole)
        self.run_cpu(cpu, "QueueDrawLowerPanel")
        self.assertFalse(any(rows()))
        self.run_cpu(cpu, "Wifi_UiResetToWaiting")
        self.assertFalse(any(rows()))

    def test_cancel_keeps_progress_and_clears_only_the_live_eta(self):
        for target in (False, True):
            cpu = UiCpu(target)
            glyphs = capture(cpu)
            far = []

            def record(c):
                back = c.pop()
                far.append((c.mem[back], c.r[7], c.r[1]))
                c.push(back + 1)

            if target:
                cpu.hook("L2.Far", record)
            row = cpu.addr("UI.QUEUE_FIRST_ROW")
            bar = 0x5800 + row * 32 + cpu.addr("UI.QUEUE_MINIBAR_COL") // 2
            colors = bytes(range(1, 10))
            cpu.mem[bar:bar + len(colors)] = colors
            self.run_cpu(cpu, "QueueMarkCurrentError")
            self.assertFalse(glyphs)  # idle screen or a completed summary
            cpu.write("queue_lower_panel_drawn", 1)
            cpu.write("qmb_row", row)
            cpu.write("queue_last_mini_blocks", 128 if target else 4)
            for active in (1, 0):  # during a file and between two files
                cpu.write("queue_marker_idx", active)
                glyphs.clear()
                far.clear()
                self.run_cpu(cpu, "QueueMarkCurrentError")
                eta = cpu.addr("UI.INFO_COL_ETA_DIGITS")
                self.assertEqual(bytes(ch for ch, y, x in glyphs
                                       if y == cpu.addr("UI.QUEUE_INFO_ROW") and x >= eta),
                                 b"--:--:--")
                self.assertEqual(cpu.read("queue_marker_idx"), 0)
                if target and active:
                    self.assertIn((cpu.addr("L2E_FILL"), row, 128), far)
                elif not target:
                    self.assertEqual(cpu.mem[bar:bar + len(colors)], colors)
                if not active:
                    self.assertFalse(far)

    def test_each_cached_statistic_triggers_one_paint_after_copy(self):
        for target in (False, True):
            cpu = UiCpu(target)
            calls = []
            cpu.hook("QueuePaintSpeedEta", lambda c: calls.append(stats(c)))
            live = bytes((17, 3, 4, 5))
            start = cpu.addr("xfer_speed_kbs")
            for changed in (None, 0, 1, 2, 3, "all"):
                cached = bytearray(live)
                if changed == "all":
                    cached[:] = b"\xff" * 4
                elif changed is not None:
                    cached[changed] ^= 128
                cpu.mem[start:start + 8] = live + cached
                calls.clear()
                self.run_cpu(cpu, "UpdateTransferInfoAtTicks.paint")
                self.assertEqual(calls, [] if changed is None else [live + live])
                self.assertEqual(stats(cpu), live + live)
                calls.clear()
                self.run_cpu(cpu, "UpdateTransferInfoAtTicks.paint")
                self.assertEqual(calls, [])

    def test_only_target_bcd_helpers_are_linked_and_keep_banner_text(self):
        for target in (False, True):
            cpu = UiCpu(target)
            present = ("putBcd2",) if target else ("putBcdDotted", "maybePutEsxVersion")
            absent = ("putBcdDotted", "maybePutEsxVersion") if target else ("putBcd2",)
            for name in present:
                self.assertIn(name, cpu.symbols)
            for name in absent:
                self.assertNotIn(name, cpu.symbols)
            glyphs = capture(cpu)
            for number in range(100):
                tens, units = divmod(number, 10)
                cpu.r[7] = tens * 16 + units
                glyphs.clear()
                self.run_cpu(cpu, present[0])
                expected = f"{tens}{units}" if target else f"{tens}.{units}"
                self.assertEqual(bytes(g[0] for g in glyphs), expected.encode())
            if not target:
                for value, text in ((0, b""), (0x0890, b" 0.8.9"), (0x1230, b" 1.2.3"), (0x999F, b" 9.9.9")):
                    cpu.pair(2, value)
                    glyphs.clear()
                    self.run_cpu(cpu, "maybePutEsxVersion")
                    self.assertEqual(bytes(g[0] for g in glyphs), text)

    def test_classic_glyph_preserves_neighbour_and_crosses_ula_rows(self):
        cpu = UiCpu()
        start = cpu.addr("UI.font64_packed") + 3 * (ord("R") - 32)
        glyph = [n for b in cpu.mem[start : start + 3] for n in (b >> 4, b & 15)]
        for col in (62, 63):
            for row, offset, reduced, scans in (
                (7, 0, 0, 1),
                (7, 4, 1, 1),
                (22, 0, 0, 2),
            ):
                with self.subTest(col=col, row=row, offset=offset, scans=scans):
                    cpu.mem[0x4000:0x5B00] = b"\xa5" * 6912
                    cpu.write("font64_y", row)
                    cpu.write("font64_col", col)
                    cpu.write("font64_y_offset", offset)
                    cpu.write("font64_reduced", reduced)
                    cpu.write("UI.draw64Pattern.scans", scans)
                    cpu.r[7] = ord("R")
                    self.run_cpu(cpu, "UI.drawChar64")

                    expected = bytearray(b"\xa5" * 192)
                    rows = glyph[:4] + glyph[5:] if reduced else glyph
                    for i, nibble in enumerate(rows):
                        y = row * 8 + 1 + offset + i * scans
                        value = 0xA0 | nibble if col & 1 else nibble << 4 | 5
                        expected[y : y + scans] = bytes([value]) * scans
                    self.assertEqual(
                        bytes(scanline(cpu, y, 31, 1)[0] for y in range(192)), expected
                    )

    def test_classic_clear_row_stops_at_low_byte_wrap(self):
        cpu = UiCpu()
        cpu.mem[0x4000:0x5B00] = b"\xa5" * 6912
        expected = cpu.mem[0x4000:0x5B00]
        cpu.pair(2, 0x50E0)
        self.run_cpu(cpu, "Display.clearRow")
        for start in range(0x10E0, 0x1800, 256):
            expected[start : start + 32] = bytes(32)
        self.assertEqual(cpu.mem[0x4000:0x5B00], expected)

    def test_classic_folder_pixels_and_name_columns(self):
        def pixels(cpu, row, x, width):
            mask = (1 << width) - 1
            return [
                int.from_bytes(scanline(cpu, row * 8 + y), "big") >> (256 - x - width) & mask
                for y in range(8)
            ]

        for nested, nested_x in ((b"other/nested", 24), (b"a/b/nested", 28), (b"a/b/c/nested", 28)):
            with self.subTest(path=nested):
                cpu = UiCpu(False)
                manifest(cpu, nested)
                self.run_cpu(cpu, "QueueLoadManifest")
                self.run_cpu(cpu, "QueueDrawManifestPage")
                for row, name_x in ((7, 20), (10, nested_x)):
                    icon_x = name_x - 8
                    dot = [0, 0, 0, 6, 6, 0, 0, 0] if row == 10 else [0] * 8
                    self.assertEqual(pixels(cpu, row, 0, icon_x), dot)
                    self.assertEqual(cpu.mem[0x5800 + row * 32 + (icon_x - 4) // 8], 0x45)
                    self.assertEqual(pixels(cpu, row, icon_x, 8),
                                     [0, 0xE0, 0x9E, 0xFE, 0x82, 0x82, 0xFE, 0])
                    self.assertTrue(any(pixels(cpu, row, name_x, 4)))
                    self.assertFalse(any(pixels(cpu, row + 1, 20, name_x + 4 - 20)))
                    self.assertTrue(any(pixels(cpu, row + 1, name_x + 4, 4)))

    def test_poisoned_scratch_is_initialized_and_pixels_match_golden(self):
        # Classic BOWL glyphs and five disk-meter shapes, hashed across
        # successive 6912-byte ULA snapshots of each renderer.
        goldens = {
            "glyphs": "6a5965c8090103722cbca7ad0131706d3a915fba28dc52eaecba48f2e64cefb6",
            "pages": "e1c55b51326e2a037808589382c7bc0ca6fedc664274106fe760a786ac8465dc",
            "completion": "1a1dc9cdd6fa681078f317d1eb5d9d9c522087f33572e19015d1791a1296fcde",
            "eta": "08327dec1026156ae41d3c4042477c8fe865d120117d0f0207788f42177dd2fc",
        }
        # Next draws header, list and info rows in Layer 2, so its ULA pages,
        # completion and ETA differ. Captured from the Layer 2 build after the
        # text and ink checks above and the emulator screenshots.
        next_goldens = {
            "pages": "38f4fc4963599ba0e4cf20744508112f3f678ae7bb3ebd64e2cbcc36a40fe34f",
            "completion": "61054b82ff093978647d2a7cb0259af2c75e452d74bc4f9aaed816095d51710d",
            "eta": "a819bbbe94954eac0a13d2436e56ecdd3fb5f60e163bc4b7429b95a628a52109",
        }
        for target in (False, True):
            cpu = UiCpu(target)
            addresses = {cpu.addr(name) + i for name, size in SCRATCH.items() for i in range(size)}
            self.assertEqual(addresses, set(range(0xE2C0, 0xE2D4)))
            cpu.mem = WatchedRam(cpu.mem, addresses)
            writes, reads = set(), set()

            def prepare(poison):
                cpu.mem.poison(poison)
                cpu.mem[0x4000:0x5B00] = b"\xa5" * 0x1B00

            def collect(digest):
                writes.update(cpu.mem.written)
                reads.update(cpu.mem.reads)
                digest.update(cpu.mem[0x4000:0x5B00])

            digest = hashlib.sha256()
            # Next row 6 is a Layer 2 row; status row 22 sits at the same offset
            # in the last third, so swapping it back keeps the row 6 oracle.
            row = 22 if target else 6
            for reduced in (0, 1):
                for offset in (0, 5):
                    for col in (10, 11):
                        for char in (32, 48, 57, 58, 65, 97, 127, 128, 136):
                            prepare(0xA5)
                            for name, value in (("font64_y", row), ("font64_col", col),
                                                ("font64_y_offset", offset), ("font64_reduced", reduced)):
                                cpu.write(name, value)
                            cpu.r[7] = char
                            self.run_cpu(cpu, "drawChar64")
                            if target and char == 128:
                                self.assertEqual(cpu.mem[0x4000:0x5B00], b"\xa5" * 0x1B00)
                            if target:
                                vram = cpu.mem[0x4000:0x5B00]
                                vram[:0x800], vram[0x1000:0x1800] = vram[0x1000:0x1800], vram[:0x800]
                                a6, a22 = 0x1800 + 6 * 32, 0x1800 + 22 * 32
                                vram[a6:a6 + 32], vram[a22:a22 + 32] = vram[a22:a22 + 32], vram[a6:a6 + 32]
                                cpu.mem[0x4000:0x5B00] = vram
                            collect(digest)
            # Next draws font64_bowl.inc (BOWL glyphs, raw rows; reduced keeps row 3
            # alone) and has no disk glyph 128.
            expected = "73be10c9e4fb9a91c2d8a4f23e2e29f53a85a03d4dc38392757422dff0e85438" if target else goldens["glyphs"]
            self.assertEqual(digest.hexdigest(), expected, (target, "glyphs"))
            if target:  # Layer 2 rows reach the driver page, absent here.
                prepare(0xA5)
                cpu.write("font64_y", 6)
                cpu.r[7] = 65
                self.run_cpu(cpu, "drawChar64")
                self.assertEqual(cpu.mem[0x4000:0x5B00], b"\xa5" * 0x1B00)
            final = next_goldens if target else goldens

            # Fresh instance prevents font cases from warming parser state.
            cpu = UiCpu(target)
            cpu.mem = WatchedRam(cpu.mem, addresses)
            prepare(0x5A)
            manifest(cpu)
            self.run_cpu(cpu, "QueueLoadManifest")
            self.assertFalse(cpu.f & 1, "Fixture manifest rejected")
            self.assertEqual(cpu.read("queue_manifest_loaded"), 1)
            self.assertEqual(cpu.read("queue_total_lines"), 19)
            writes.update(cpu.mem.written)
            reads.update(cpu.mem.reads)
            digest = hashlib.sha256()
            for top in (0, cpu.addr("UI.QUEUE_VISIBLE_FILES") if not target else 11):
                prepare(0xC3)
                cpu.write("queue_top_line", top)
                cpu.mem[cpu.addr("queue_buf") + 40] |= 0x80
                self.run_cpu(cpu, "QueueDrawManifestPage")
                collect(digest)
            self.assertEqual(digest.hexdigest(), final["pages"], (target, "pages"))

            digest = hashlib.sha256()
            for seconds in (0, 60, 3600, 359999, 360000, 0xFFFFFFFF):
                prepare(0x69)
                for name, value, size in (("font64_y_offset", 0, 1), ("session_elapsed_sec", seconds, 4),
                                         ("session_elapsed_ticks", 0, 1), ("session_bytes_lo", 17 * 1024, 4),
                                         ("operation_state_wire_bytes", 9 * 1024, 4),
                                         ("operation_state_processed", 17, 2), ("operation_state_failed", 1, 2)):
                    cpu.write(name, value, size)
                if target:
                    cpu.write("stats_tick_hz", 50)
                else:
                    cpu.write("operation_state_rx_ticks", min(seconds * 50, 0xFFFFFFFF), 4)
                self.run_cpu(cpu, "QueueDrawCompletionInfo")
                collect(digest)
            self.assertEqual(digest.hexdigest(), final["completion"], (target, "completion"))

            digest = hashlib.sha256()
            for done, ticks in ((128 * 1024, 50), (1024, 500), (1, 0xFFFFFF)):
                prepare(0x96)
                for name, value, size in (("queue_manifest_loaded", 0, 1), ("done_lo", done, 4),
                                         ("total_size_lo", 1 << 20, 4), ("xfer_rem_lo", (1 << 20) - done, 4)):
                    cpu.write(name, value, size)
                if target:
                    cpu.write("stats_tick_hz", 50)
                else:
                    cpu.write("rx_ticks", ticks, 4)
                self.run_cpu(cpu, "ResetTransferStats")
                cpu.pair(2, ticks & 65535)
                cpu.pair(1, ticks >> 16)
                self.run_cpu(cpu, "UpdateTransferInfoAtTicks")
                collect(digest)
            self.assertEqual(digest.hexdigest(), final["eta"], (target, "eta"))
            # Classic keeps the ULA address on the stack, Next uses font64_addr.
            active = addresses if target else addresses - {cpu.addr("font64_addr"), cpu.addr("font64_addr") + 1}
            self.assertEqual(writes, active, (target, "unexercised scratch writes"))
            self.assertEqual(reads, active, (target, "unexercised scratch reads"))

    def test_scroll_glyphs_and_page_tail_bounds(self):
        for target in (False, True):
            cpu = UiCpu(target)
            first = cpu.addr("UI.QUEUE_FIRST_ROW")
            count = cpu.addr("UI.QUEUE_VISIBLE_FILES")
            base = cpu.addr("UI.SCROLL_BITMAP")
            start = 4 if target else 2
            cpu.write("Wifi.batch_total", 32)
            cpu.write("UI.queue_total_lines", count * 2 + 1)
            for page in range(3):
                cpu.write("UI.queue_top_line", page * count)
                cpu.mem[0x4000:0x5B00] = bytes(6912)
                expected = bytearray(6912)
                for i in range(3):
                    cell = base - 0x4000 + (start + i) * 256
                    if page < 2:
                        expected[cell] = (124, 56, 16)[i]
                    if page:
                        expected[cell + 31] = (64, 224, 240)[i]
                        expected[cell + 30] = int(i == 2)
                self.run_cpu(cpu, "UI.QueueDrawScrollIndicators")
                self.assertEqual(cpu.mem[0x4000:0x5B00], expected)
            cleared = []
            cpu.hook("UI.QueueClearRow", lambda c: cleared.append((c.r[7], c.r[1])))
            for used in range(count + 1):
                cleared.clear()
                cpu.write("UI.entry_row", first + used - 1 if used else 0)
                self.run_cpu(cpu, "UI.QueueClearUnusedPageRows")
                rows = range(first + used, first + count) if used else ()
                self.assertEqual(cleared, [(row, 0x47) for row in rows])

    def test_next_warning_clamps_at_row_23(self):
        cpu = UiCpu(True)
        for row, expected_row in ((0, 1), (22, 23), (23, 23), (24, 24)):
            with self.subTest(row=row):
                cpu.write("Display.coords", (row << 8) | 37, 2)
                self.run_cpu(cpu, "Display.putStr.crLine", 8)
                self.assertEqual(cpu.read("Display.coords", 2), expected_row << 8)

        cpu.mem[0x5800:0x5820] = b"\xa5" * 32
        cpu.write("font64_y_offset", 0)
        cpu.write("font64_reduced", 0)
        cpu.write("Display.coords", (23 << 8) | 63, 2)
        cpu.mem[0x6000:0x6003] = b"AB\0"
        cpu.pair(2, 0x6000)
        self.run_cpu(cpu, "Display.putStr")
        self.assertEqual(cpu.read("Display.coords", 2), (23 << 8) | 1)
        self.assertEqual(cpu.mem[0x5800:0x5820], b"\xa5" * 32)

    def test_next_display_put_str_skips_control_and_sanitizes_high_chars(self):
        cpu = UiCpu(True)
        cpu.mem[0x4000:0x5800] = b"\xff" * 0x1800
        cpu.write("font64_y_offset", 0)
        cpu.write("font64_reduced", 0)
        cpu.write("Display.coords", (22 << 8) | 0, 2)
        text = b"\x01\x10\x02\x1f!\x80\xff\rA\0"
        cpu.mem[0x6000:0x6000 + len(text)] = text
        cpu.pair(2, 0x6000)
        self.run_cpu(cpu, "Display.putStr")
        self.assertEqual(cpu.read("Display.coords", 2), (23 << 8) | 1)
        row22 = [scanline(cpu, 22 * 8 + 1 + r) for r in range(6)]
        self.assertEqual([line[0] >> 4 for line in row22], [4, 4, 4, 4, 0, 4])  # '!'
        self.assertEqual([line[0] & 0x0F for line in row22], [0] * 6)  # 0x80 -> ' '
        self.assertEqual([line[1] >> 4 for line in row22], [0] * 6)  # 0xFF -> ' '
        self.assertEqual([line[1] & 0x0F for line in row22], [0x0F] * 6)
        row23 = [scanline(cpu, 23 * 8 + 1 + r) for r in range(6)]
        self.assertNotEqual([line[0] >> 4 for line in row23], [0x0F] * 6)  # 'A'
        self.assertEqual([line[0] & 0x0F for line in row23], [0x0F] * 6)

    def test_queue_draw_file_range_renders_unknown_without_manifest(self):
        for target in (False, True):
            cpu = UiCpu(target)
            glyphs = capture(cpu)
            queue = cpu.addr("queue_buf")
            cpu.mem[queue + 28:queue + 30] = (0x55AA).to_bytes(2, "little")
            cpu.write("operation_state_global_files", 150, 2)
            cpu.write("queue_page_start", 1)
            cpu.write("queue_page_end", 8)
            cpu.write("batch_total", 1)
            cpu.write("queue_manifest_loaded", 0)
            self.run_cpu(cpu, "QueueDrawFileRange")
            self.assertEqual("".join(chr(g[0]) for g in glyphs), "FILES --/--")

            glyphs.clear()
            cpu.write("queue_manifest_loaded", 1)
            cpu.mem[queue + 28:queue + 30] = (100).to_bytes(2, "little")
            self.run_cpu(cpu, "QueueDrawFileRange")
            self.assertEqual("".join(chr(g[0]) for g in glyphs), "FILES 101-108/150")

    def test_continuation_enforces_cumulative_bytes_and_overflow(self):
        cases = (
            (0x80000000, 0x80000000, 0xFFFFFFFF, 2, 2, 198, 99, 99, False),
            (0xFFFFFFFF, 1, 0xFFFFFFFF, 2, 2, 198, 99, 99, False),
            (1000, 1000, 2000, 2, 2, 198, 99, 99, True),
            (1000, 999, 2000, 2, 2, 198, 99, 99, False),
            (1000, 1001, 2000, 2, 2, 198, 99, 99, False),
            (0x10000, 0x10000, 0x20000, 2, 2, 198, 99, 99, True),
            (0x10000, 0x0FFFF, 0x20000, 2, 2, 198, 99, 99, False),
            (0, 0, 0, 2, 2, 100, 99, 1, True),
            (1000, 1000, 3000, 2, 3, 250, 99, 99, True),
            (1000, 2000, 3000, 2, 3, 250, 99, 99, True),
            (1000, 2001, 3000, 2, 3, 250, 99, 99, False),
        )
        for target in (False, True):
            for (session_bytes, local_bytes, global_bytes, ordinal,
                 total_manifests, global_files, offset, local_n, accept) in cases:
                with self.subTest(next=target, session=session_bytes, local=local_bytes,
                                  global_b=global_bytes, ordinal=ordinal, total=total_manifests):
                    cpu = UiCpu(target)
                    queue = cpu.addr("queue_buf")
                    cpu.write("operation_state_active", 1)
                    cpu.write("operation_state_final_manifest", 9)
                    cpu.write("operation_state_batch_base", 0x12345678, 4)
                    cpu.write("session_bytes_lo", session_bytes, 4)

                    header = bytearray(40)
                    header[:6] = b"BRXQ\x03" + bytes((local_n,))
                    header[6:10] = local_bytes.to_bytes(4, "little")
                    header[10:18] = b"  10 KB "
                    header[18:26] = b"TESTOP01"
                    header[26:28] = global_files.to_bytes(2, "little")
                    header[28:30] = offset.to_bytes(2, "little")
                    header[30:32] = ordinal.to_bytes(2, "little")
                    header[32:34] = total_manifests.to_bytes(2, "little")
                    header[34:38] = global_bytes.to_bytes(4, "little")
                    header[38:40] = (1).to_bytes(2, "little")
                    cpu.mem[queue:queue + 40] = header

                    state = cpu.addr("operation_state_op_id")
                    text = cpu.addr("operation_state_global_ascii")
                    cpu.mem[state:state + 22] = header[18:40]
                    cpu.mem[text:text + 8] = header[10:18]

                    self.run_cpu(cpu, "OperationStateAcceptManifest")
                    self.assertEqual(not (cpu.f & 1), accept)
                    if accept:
                        self.assertEqual(cpu.read("operation_state_next_offset", 2), offset + local_n)
                        self.assertEqual(cpu.read("operation_state_next_ordinal", 2), ordinal + 1)
                        self.assertEqual(cpu.read("operation_state_final_manifest"), int(ordinal == total_manifests))
                        self.assertEqual(cpu.read("operation_state_batch_base", 4), session_bytes)
                    else:
                        self.assertEqual(cpu.read("operation_state_next_offset", 2), offset)
                        self.assertEqual(cpu.read("operation_state_next_ordinal", 2), ordinal)
                        self.assertEqual(cpu.read("operation_state_final_manifest"), 9)
                        self.assertEqual(cpu.read("operation_state_batch_base", 4), 0x12345678)

    @staticmethod
    def _brxq_header(*, op_id=b"TESTOP01", global_files=5, offset=0, ordinal=1,
                     total_manifests=2, local_n=2, local_bytes=1000,
                     global_bytes=5000, global_dirs=2, global_ascii=b"  4.9 KB"):
        header = bytearray(40)
        header[:6] = b"BRXQ\x03" + bytes((local_n,))
        header[6:10] = local_bytes.to_bytes(4, "little")
        header[10:18] = global_ascii
        header[18:26] = op_id
        header[26:28] = global_files.to_bytes(2, "little")
        header[28:30] = offset.to_bytes(2, "little")
        header[30:32] = ordinal.to_bytes(2, "little")
        header[32:34] = total_manifests.to_bytes(2, "little")
        header[34:38] = global_bytes.to_bytes(4, "little")
        header[38:40] = global_dirs.to_bytes(2, "little")
        return header

    def test_fresh_manifest_boundaries_and_state_copy(self):
        invalid_cases = (
            ("op_id==0", dict(op_id=b"\x00" * 8)),
            ("global_files==0", dict(global_files=0, local_n=1, total_manifests=1)),
            ("global_files==1000", dict(global_files=1000, total_manifests=11, local_n=99)),
            ("ordinal==0", dict(ordinal=0, total_manifests=1, global_files=1, local_n=1)),
            ("total==0", dict(ordinal=1, total_manifests=0, global_files=1, local_n=1)),
            ("ordinal>total", dict(ordinal=2, total_manifests=1, global_files=2, local_n=1)),
            ("batch_count==0 single", dict(ordinal=1, total_manifests=1, global_files=1, local_n=0)),
            ("offset!=0 on ordinal==1", dict(ordinal=1, total_manifests=2, global_files=2, offset=1, local_n=1)),
            ("ordinal!=1 on fresh", dict(ordinal=2, total_manifests=2, global_files=2, offset=1, local_n=1)),
            ("offset+local_n overflow", dict(offset=0xFFFF, local_n=1, global_files=2, total_manifests=2)),
            ("offset+local_n>global_files", dict(ordinal=1, total_manifests=2, global_files=2, offset=1, local_n=2)),
            ("total>global_files", dict(ordinal=1, total_manifests=3, global_files=2, offset=0, local_n=1)),
            ("total<ceil(global/99) 100", dict(ordinal=1, total_manifests=1, global_files=100, offset=0, local_n=99)),
            ("total<ceil(global/99) 199", dict(ordinal=1, total_manifests=2, global_files=199, offset=0, local_n=99)),
            ("non-final closes range", dict(ordinal=1, total_manifests=2, global_files=2, offset=0, local_n=2)),
            ("final leaves files pending", dict(ordinal=1, total_manifests=1, global_files=2, offset=0, local_n=1)),
            ("local_bytes>global_bytes lo", dict(local_bytes=2001, global_bytes=2000)),
            ("local_bytes>global_bytes hi", dict(local_bytes=0x20000, global_bytes=0x1FFFF)),
        )
        for target in (False, True):
            for label, overrides in invalid_cases:
                with self.subTest(next=target, case=label):
                    cpu = UiCpu(target)
                    queue = cpu.addr("queue_buf")
                    cpu.mem[queue:queue + 40] = self._brxq_header(**overrides)
                    self.run_cpu(cpu, "OperationStateAcceptManifest")
                    self.assertTrue(cpu.f & 1)
                    self.assertEqual(cpu.read("operation_state_active"), 0)

            # batch_count == 0 in a multi-manifest header is gated by QueueLoadManifest.
            with self.subTest(next=target, case="QueueLoadManifest batch_count==0"):
                cpu = UiCpu(target)
                queue = cpu.addr("queue_buf")
                cpu.mem[queue:queue + 40] = self._brxq_header(
                    ordinal=1, total_manifests=2, global_files=2, offset=0, local_n=0
                )
                cpu.write("manifest_ptr", queue + 40, 2)
                cpu.write("batch_total", 0)
                self.run_cpu(cpu, "QueueLoadManifest")
                self.assertTrue(cpu.f & 1)
                self.assertEqual(cpu.read("operation_state_active"), 0)

            # Valid fresh first manifest (multi-manifest, ordinal == 1) copies all metadata and clears stats.
            with self.subTest(next=target, case="valid fresh multi-manifest"):
                cpu = UiCpu(target)
                queue = cpu.addr("queue_buf")
                header = self._brxq_header(
                    op_id=b"FRESH001", global_files=5, offset=0, ordinal=1,
                    total_manifests=2, local_n=2, local_bytes=1234,
                    global_bytes=5678, global_dirs=3, global_ascii=b"  5.5 KB",
                )
                cpu.mem[queue:queue + 40] = header
                cpu.write("session_bytes_lo", 0xCAFEBABE, 4)
                cpu.write("operation_state_processed", 7, 2)
                cpu.write("operation_state_ok", 6, 2)
                cpu.write("operation_state_failed", 1, 2)
                cpu.write("operation_state_batch_base", 0xDEADBEEF, 4)
                start = cpu.addr("xfer_speed_kbs")
                cpu.mem[start:start + 8] = bytes(range(1, 9))
                self.run_cpu(cpu, "OperationStateAcceptManifest")
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.read("operation_state_active"), 1)
                self.assertEqual(cpu.read("operation_state_final_manifest"), 0)
                op_id = cpu.addr("operation_state_op_id")
                ascii_addr = cpu.addr("operation_state_global_ascii")
                self.assertEqual(cpu.mem[op_id:op_id + 8], b"FRESH001")
                self.assertEqual(cpu.read("operation_state_global_files", 2), 5)
                self.assertEqual(cpu.read("operation_state_next_offset", 2), 2)
                self.assertEqual(cpu.read("operation_state_next_ordinal", 2), 2)
                self.assertEqual(cpu.read("operation_state_total_manifests", 2), 2)
                self.assertEqual(cpu.read("operation_state_total_bytes", 4), 5678)
                self.assertEqual(cpu.read("operation_state_global_dirs", 2), 3)
                self.assertEqual(cpu.mem[ascii_addr:ascii_addr + 8], b"  5.5 KB")
                self.assertEqual(cpu.read("session_bytes_lo", 4), 0)
                self.assertEqual(cpu.read("operation_state_batch_base", 4), 0)
                self.assertEqual(cpu.read("operation_state_processed", 2), 0)
                self.assertEqual(cpu.read("operation_state_ok", 2), 0)
                self.assertEqual(cpu.read("operation_state_failed", 2), 0)
                self.assertEqual(stats(cpu), b"\xff" * 8)

            # Valid single-manifest and 999-file max boundary.
            for label, kw in (
                ("single final", dict(global_files=99, total_manifests=1, offset=0, ordinal=1, local_n=99, local_bytes=5678, global_bytes=5678)),
                ("max 999 files", dict(global_files=999, total_manifests=11, offset=0, ordinal=1, local_n=99, local_bytes=100, global_bytes=99900)),
            ):
                with self.subTest(next=target, case=label):
                    cpu = UiCpu(target)
                    queue = cpu.addr("queue_buf")
                    cpu.mem[queue:queue + 40] = self._brxq_header(**kw)
                    self.run_cpu(cpu, "OperationStateAcceptManifest")
                    self.assertFalse(cpu.f & 1)
                    self.assertEqual(cpu.read("operation_state_active"), 1)
                    self.assertEqual(cpu.read("operation_state_final_manifest"), int(kw["total_manifests"] == 1))

    def test_continuation_manifest_boundaries_and_invariants(self):
        seed_stats = bytes((17, 1, 2, 3, 17, 1, 2, 3))

        def setup_active(cpu, *, next_offset=2, next_ordinal=2, session_bytes=2000):
            cpu.write("operation_state_active", 1)
            cpu.write("operation_state_final_manifest", 0)
            cpu.write("operation_state_batch_base", 0, 4)
            cpu.write("operation_state_processed", next_offset, 2)
            cpu.write("operation_state_ok", next_offset, 2)
            cpu.write("operation_state_failed", 0, 2)
            cpu.write("session_bytes_lo", session_bytes, 4)
            start = cpu.addr("xfer_speed_kbs")
            cpu.mem[start:start + 8] = seed_stats
            base_hdr = self._brxq_header(
                op_id=b"TESTOP01", global_files=5, offset=next_offset,
                ordinal=next_ordinal, total_manifests=3, local_n=2,
                local_bytes=1500, global_bytes=5000, global_dirs=2,
                global_ascii=b"  4.9 KB",
            )
            state = cpu.addr("operation_state_op_id")
            text = cpu.addr("operation_state_global_ascii")
            cpu.mem[state:state + 22] = base_hdr[18:40]
            cpu.mem[text:text + 8] = base_hdr[10:18]
            return base_hdr

        reject_cases = (
            ("op_id mismatch", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(op_id=b"TESTOP02", ordinal=2, total_manifests=3, offset=2, local_n=2, local_bytes=1500)),
            ("total mismatch higher", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=2, total_manifests=4, offset=2, local_n=2, local_bytes=1500)),
            ("total mismatch lower", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=2, total_manifests=2, offset=2, local_n=3, local_bytes=1500)),
            ("global_bytes mismatch", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=2, total_manifests=3, offset=2, local_n=2, local_bytes=1500, global_bytes=5001)),
            ("global_ascii mismatch", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=2, total_manifests=3, offset=2, local_n=2, local_bytes=1500, global_ascii=b"  5.0 KB")),
            ("stale ordinal < expected (offset=0)", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=1, total_manifests=3, offset=0, local_n=2, local_bytes=1500)),
            ("stale ordinal < expected (offset=2)", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=1, total_manifests=3, offset=2, local_n=2, local_bytes=1500)),
            ("duplicate ordinal when expecting 3", dict(next_ordinal=3, next_offset=4, session_bytes=3500),
             dict(ordinal=2, total_manifests=3, offset=2, local_n=2, local_bytes=1500)),
            ("skipped ordinal > expected", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=3, total_manifests=3, offset=2, local_n=3, local_bytes=3000)),
            ("ordinal > total", dict(next_ordinal=3, next_offset=4, session_bytes=3500),
             dict(ordinal=4, total_manifests=3, offset=4, local_n=1, local_bytes=1500)),
            ("offset mismatch", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=2, total_manifests=3, offset=3, local_n=1, local_bytes=1500)),
            ("session+local > global", dict(next_ordinal=2, next_offset=2, session_bytes=2000),
             dict(ordinal=2, total_manifests=3, offset=2, local_n=2, local_bytes=3001)),
            ("final manifest short of global_bytes", dict(next_ordinal=3, next_offset=4, session_bytes=3500),
             dict(ordinal=3, total_manifests=3, offset=4, local_n=1, local_bytes=1499)),
            ("final manifest over global_bytes", dict(next_ordinal=3, next_offset=4, session_bytes=3500),
             dict(ordinal=3, total_manifests=3, offset=4, local_n=1, local_bytes=1501)),
        )

        for target in (False, True):
            for label, state_kw, hdr_kw in reject_cases:
                with self.subTest(next=target, case=label):
                    cpu = UiCpu(target)
                    setup_active(cpu, **state_kw)
                    base, end = cpu.addr("operation_state_base"), cpu.addr("operation_state_end")
                    snapshot = bytes(cpu.mem[base:end])
                    queue = cpu.addr("queue_buf")
                    cpu.mem[queue:queue + 40] = self._brxq_header(**hdr_kw)
                    self.run_cpu(cpu, "OperationStateAcceptManifest")
                    self.assertTrue(cpu.f & 1)
                    self.assertEqual(bytes(cpu.mem[base:end]), snapshot)
                    self.assertEqual(stats(cpu), seed_stats)

            # Valid intermediate continuation keeps stats intact and updates cursor/base.
            with self.subTest(next=target, case="valid intermediate continuation"):
                cpu = UiCpu(target)
                setup_active(cpu, next_offset=2, next_ordinal=2, session_bytes=2000)
                queue = cpu.addr("queue_buf")
                cpu.mem[queue:queue + 40] = self._brxq_header(
                    ordinal=2, total_manifests=3, offset=2, local_n=2, local_bytes=1500
                )
                self.run_cpu(cpu, "OperationStateAcceptManifest")
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.read("operation_state_next_offset", 2), 4)
                self.assertEqual(cpu.read("operation_state_next_ordinal", 2), 3)
                self.assertEqual(cpu.read("operation_state_final_manifest"), 0)
                self.assertEqual(cpu.read("operation_state_batch_base", 4), 2000)
                self.assertEqual(cpu.read("operation_state_processed", 2), 2)
                self.assertEqual(stats(cpu), seed_stats)

            # Valid final manifest (ordinal == total) with exact global_bytes sets final_manifest=1.
            with self.subTest(next=target, case="valid final continuation"):
                cpu = UiCpu(target)
                setup_active(cpu, next_offset=4, next_ordinal=3, session_bytes=3500)
                queue = cpu.addr("queue_buf")
                cpu.mem[queue:queue + 40] = self._brxq_header(
                    ordinal=3, total_manifests=3, offset=4, local_n=1, local_bytes=1500
                )
                self.run_cpu(cpu, "OperationStateAcceptManifest")
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.read("operation_state_next_offset", 2), 5)
                self.assertEqual(cpu.read("operation_state_next_ordinal", 2), 4)
                self.assertEqual(cpu.read("operation_state_final_manifest"), 1)
                self.assertEqual(cpu.read("operation_state_batch_base", 4), 3500)
                self.assertEqual(stats(cpu), seed_stats)

