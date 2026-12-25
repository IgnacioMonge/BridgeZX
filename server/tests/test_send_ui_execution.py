"""Execute the unified sender and its ULA renderers on Next and Classic.

SD, UART and keypresses are modeled; these tests do not establish hardware
timing. The resident API deliberately uses IX rather than dot-command HL.
"""
import unittest
from collections import deque

import test_control_execution
from bridgezx.crc import crc16_ccitt_bytes
from bridgezx.names import format_manifest_file_size, format_spectrum_size
from bridgezx.protocol import count_remote_directories, validate_queue_manifest_payload
from test_sender_execution import SenderCpu, _asciiz
from test_shrink_ui import UiCpu


class NextSendCpu(SenderCpu, UiCpu):
    def __init__(self, next_uart=True, *, mode="send"):
        super().__init__(next_uart, embedded=True, mode=mode)
        self.lowest_sp = self.sp
        self.halts = 0

    def step(self):
        halted = self.mem[self.pc] == 0x76
        super().step()
        self.halts += int(halted)
        # Logical clock only: execute deadline/wrap behavior, not real timing.
        if halted or self.steps % 64 == 0:
            self.frame()


class TestSendUIExecution(unittest.TestCase):
    NEXT = True
    DIR_CLOSES = [4]
    # esxDOS 0.9.0 shows unmappable long-name characters as '?', which Classic sends as '_'.
    BAD_NAME = "BAD?.BIN"
    # Both senders put the selected folder and its descendants on the wire.
    FOLDER = True
    # The manifest op_id names the sender for the computer's banner.
    OP_ID = 0x103  # a Next offers to mask its files

    @classmethod
    def setUpClass(cls):
        test_control_execution.TestControlExecution.setUpClass()

    def unused_ram(self, cpu):
        """RAM past the sender's buffers: Next capture pages, Classic stack gap."""
        end = cpu.addr("Uart.CAP_END") if self.NEXT else cpu.addr("send_work_end")
        return cpu.addr("Sender.send_work_used"), end

    def wire(self, folder, names):
        """Wire names of a folder send: the sent folder's own name leads."""
        return [f"{folder}/{name}".encode() for name in names]

    def tree(self, cpu, node, path="BATCH"):
        """Model a folder: {name: bytes | dict | (attrs, dict)}, in F_READDIR order."""
        if not isinstance(cpu.esx_dir_entries, dict):
            cpu.esx_dir_entries, cpu.esx_files = {}, {}
        entries = cpu.esx_dir_entries[path] = []
        for name, child in node.items():
            attrs, child = child if isinstance(child, tuple) else (
                0x10 if isinstance(child, dict) else 0, child)
            entries.append((attrs, name))
            if isinstance(child, dict):
                self.tree(cpu, child, f"{path}/{name}")
            else:
                cpu.esx_files[f"{path}/{name}"] = child

    def send_start(self, cpu, limit):
        """Run the send UI to its exit: Next leaves to NextZXOS, Classic returns."""
        if self.NEXT:
            self.assertEqual(cpu.run("UI.SendStart", ("Wifi.ExitToNextZXOS",), limit=limit),
                             "Wifi.ExitToNextZXOS")
        else:
            self.assertIsNone(cpu.run("UI.SendStart", limit=limit))

    def cpu(self, argument, *, mode="send"):
        cpu = NextSendCpu(self.NEXT, mode=mode)
        start, end = self.unused_ram(cpu)
        if self.NEXT:
            start = cpu.addr("Uart.CAP_BASE")  # the capture pages hold the sender buffers
        cpu.mem[start:end] = b"\xa5" * (end - start)
        text = argument.encode("latin1") + b"\0"
        cpu.mem[0x6000:0x6000 + len(text)] = text
        cpu.pair(2, 0x6000)
        return cpu

    @staticmethod
    def far_calls(cpu):
        """Capture the graphics calls while the sender executes the banked selector."""
        calls = []
        for entry in range(cpu.symbols["L2E_INIT"], cpu.symbols["L2E_SPLIT_SELECTION"], 3):
            cpu.hooks[cpu.symbols["L2_DRV_ADDR"] + entry] = (
                lambda c, entry=entry: calls.append((entry, c.r[7])))
        return calls

    def uart(self, cpu, data, receipt=b"OK", *, fragmented=False,
             manifest_receipts=None, connect=None,
             probe_reply=b"OK\r\nBRIDGEZX/2 pc 1.4.0 q3,lfn,u32\r\n"):
        files = data if isinstance(data, list) else [data]
        cpu.dials, cpu.dial_frames, cpu.late = 0, [], None
        incoming = deque()
        written = bytearray()
        command = bytearray()
        application = bytearray()
        block = bytearray()
        file_index, manifest_index, send_bytes = 0, 0, 0
        cpu.sent_frames = []
        cpu.probed = 0

        def reply(value):
            if not value or value == b"BREAK":
                return
            incoming.extend(
                b"+IPD,2:" + value + b"+IPD,2:\r\n"
                if fragmented
                else b"+IPD,4:" + value + b"\r\n"
            )

        def reply_raw(payload):
            if not payload:
                return
            if fragmented and len(payload) > 4:
                p1, p2 = payload[:4], payload[4:]
                incoming.extend(f"+IPD,{len(p1)}:".encode() + p1
                                + f"+IPD,{len(p2)}:".encode() + p2)
            else:
                incoming.extend(f"+IPD,{len(payload)}:".encode() + payload)

        def complete_frames():
            nonlocal file_index, manifest_index
            while len(application) >= 15:
                self.assertEqual(application[:4], b"LAIN")
                size = int.from_bytes(application[4:8], "little")
                name_len = application[14]
                # A file (FT/FX or P2P T*/X*) ends with its CRC; FN/FB/FC
                # carries it in the header.
                marker = application[10:12]
                trailing = marker in (b"FT", b"FX") or marker[:1] in (b"T", b"X")
                frame_len = 15 + name_len + size + 2 * trailing
                if len(application) < frame_len:
                    return
                frame = bytes(application[:frame_len])
                del application[:frame_len]
                name = frame[15:15 + name_len]
                if name == b"PING" and frame[12] == 0 and frame[13] == 1 and size == 0:
                    cpu.probed += 1
                    reply_raw(probe_reply)
                    continue
                cpu.sent_frames.append(frame)
                if name == b"BRXQUEUE" and frame[12] == 0:
                    result = (manifest_receipts[manifest_index]
                              if manifest_receipts is not None else b"OK")
                    manifest_index += 1
                    reply(result)
                    continue
                result = receipt if file_index == len(files) - 1 else b"OK"
                file_index += 1
                reply(result)

        def clear(c):
            incoming.clear()
            c.f = 0

        def read(c):
            if c.late and self.frames(c) >= c.late[0]:
                incoming.extend(c.late[1])
                c.late = None
            value = incoming.popleft() if incoming else None
            c.pair(0, 0x143B)
            c.r[7] = value or 0
            c.f = int(value is not None)

        def write(c):
            nonlocal send_bytes
            written.append(c.r[7])
            c.f = 0
            if send_bytes:
                block.append(c.r[7])
                send_bytes -= 1
                if not send_bytes:
                    incoming.extend(b"SEND OK\r\n")
                    application.extend(block)
                    block.clear()
                    complete_frames()
                return
            command.append(c.r[7])
            if not command.endswith(b"\r\n"):
                return
            if command.startswith(b"AT+CIPSEND="):
                send_bytes = int(command[11:-2])
                self.assertLessEqual(send_bytes, 2048)
                block.clear()
                incoming.extend(b"OK\r\n>")
            elif command.startswith(b"AT+CIPSTART=") and connect is not None:
                answer = connect(cpu.dials)
                cpu.dial_frames.append(self.frames(cpu))
                if isinstance(answer, tuple):
                    cpu.late = (self.frames(cpu) + answer[0], answer[1])
                else:
                    incoming.extend(answer)
                cpu.dials += 1
            else:
                incoming.extend(b"OK\r\n")
            command.clear()

        def write_block(c):
            start = c.pair(2)
            length = c.pair(0)
            for addr in range(start, start + length):
                c.r[7] = c.mem[addr]
                write(c)
                if c.f & 1:
                    c.pair(2, addr)
                    c.pair(0, start + length - addr)
                    return
            c.pair(2, start + length)
            c.pair(0, 0)
            c.f = 0

        cpu.uart_incoming = incoming
        cpu.hook("Uart.init", clear)
        cpu.hook("Uart.uartRead", read)
        cpu.hook("Uart.write", write)
        cpu.hook("Wifi.Wifi_FlushSilence", clear)
        if self.NEXT:
            cpu.hook("Uart.writeBlock", write_block)
            # Run the real shared baud negotiation/normalization. The model only
            # replaces hardware divisor writes and silence-drain timing.
            cpu.hook("Uart.setBaud2000000")
            cpu.hook("Uart.setBaud230400")
            cpu.hook("Uart.setBaud115200")
            cpu.hook("Uart.waitTxIdle")
        return written

    def test_dispatch_keeps_receive_options_and_selects_shared_send_ui(self):
        for arg, send, port in (("", False, b"6144"), ("-safe 7000 /IN", False, b"7000"),
                                ('-send pc 6144 "BATCH"', True, b"6144"),
                                ('-SeNd pc 6144 "a file.bin"', True, b"6144")):
            with self.subTest(arg=arg):
                cpu = self.cpu(arg)
                cpu.run("ConfigureServerPort")
                self.assertEqual(bool(cpu.read("send_arg_ptr", 2)), send)
                self.assertEqual(_asciiz(cpu, "Wifi.server_port_text"), port)
                if send:
                    cpu.pair(2, cpu.read("send_arg_ptr", 2))
                    cpu.run("Sender.parse_args")
                    self.assertFalse(cpu.f & 1)

    def test_embedded_engine_renders_results_and_requires_receiver_receipt(self):
        for data, receipt in ((b"", b"OK"), (bytes(range(256)) * 17, b"OK"),
                              (b"data", b"ER"), (b"data", b"")):
            with self.subTest(size=len(data), receipt=receipt):
                cpu = self.cpu('pc 6144 "Long file name.bin"')
                cpu.esx_files = {"Long file name.bin": data}
                written = self.uart(cpu, data, receipt, fragmented=True)
                far = self.far_calls(cpu) if self.NEXT else []
                statuses = []
                cpu.hook("Display.showStatus", lambda c: statuses.append(
                    bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
                cpu.run("Sender.start", limit=3_000_000)
                self.assertEqual(cpu.r[7], int(receipt != b"OK"))
                self.assertEqual(cpu.read("Wifi.operation_state_processed", 2), 1)
                self.assertEqual(cpu.read("Wifi.operation_state_global_files", 2), 1)
                self.assertEqual(cpu.read("pending_ack"), {b"OK": 1, b"ER": 2, b"": 0}[receipt])
                self.assertIn(b"AT+CIPCLOSE\r\n", written)
                # Next: to 2 Mbaud before connecting, back to 115200 on exit.
                self.assertEqual(written.count(b"AT+UART_CUR="), 2 * self.NEXT)
                if self.NEXT:
                    self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)
                if data:
                    trailer = crc16_ccitt_bytes(data).to_bytes(2, "little")
                    self.assertTrue(cpu.sent_frames[-1].endswith(data + trailer))
                self.assertEqual(cpu.esx_closed, [3])
                self.assertEqual(cpu.printed, b"")  # no ROM text over the browser
                self.assertLess(cpu.sp - cpu.lowest_sp, cpu.addr("STACK_MIN_GAP"))
                expected = b"Transfer Completed" if receipt == b"OK" else b"Rejected" if receipt else b"Unconfirmed"
                self.assertTrue(statuses[-1].startswith(expected), statuses)
                if receipt == b"OK" and data and self.NEXT:  # Layer 2 chart end
                    chart = [a for entry, a in far if entry == cpu.addr("L2E_CHART_TO")]
                    self.assertEqual(chart[-1], 255)
                elif receipt == b"OK" and data:
                    # White rules and scale; one magenta, bright above and normal below.
                    self.assertEqual(cpu.mem[0x5A40:0x5AC0], b"\x47" * 32 + b"\x43" * 30 + b"\x47" * 2
                                     + b"\x03" * 30 + b"\x47" * 34)

    def test_the_next_chart_forwards_session_stats_to_driver(self):
        if not self.NEXT:
            self.skipTest("Classic draws its columns from its own samples")
        for size, end in ((100 << 10, "Wifi.consumeChunk.mark_done"), (1000, "Wifi.consumeChunk.mark_done"),
                          (1000, "UI.SendResult")):
            with self.subTest(size=size, end=end):
                cpu = self.cpu("", mode="send" if end == "UI.SendResult" else "recv")
                chart = []
                self.far_calls(cpu)
                cpu.hooks[cpu.addr("L2_DRV_ADDR") + cpu.addr("L2E_CHART_TO")] = (
                    lambda c: chart.append((c.r[7], c.r[1], c.pair(2))))
                for name in ("UI.QueueDrawMiniBarCached", "UI.QueuePaintSpeedEta", "Wifi.QueueMarkCurrentOk"):
                    cpu.hook(name)
                for name in ("total_size_lo", "xfer_rem_lo", "operation_state_total_bytes"):
                    cpu.write("Wifi." + name, size, 4)
                cpu.write("Wifi.queue_manifest_loaded", 1)
                cpu.write("Sender.exit_code", 0)
                cpu.run("UI.ResetTransferStats")
                cpu.run("Wifi.StartFileTimer")
                cpu.write("Wifi.last_info_ticks", cpu.pair(2) - 45 & 0xFFFF, 2)
                cpu.run("UI.InitProgressGate")
                left = size
                while left:
                    step = min(left, 2048)
                    left -= step
                    cpu.write("Wifi.xfer_rem_lo", left, 4)
                    cpu.frame()
                    if left:
                        for name in ("UI.MaybeUpdateProgressBar", "UI.MaybeUpdateTransferInfo"):
                            cpu.pair(0, step)
                            cpu.run(name)
                cpu.run(end)
                self.assertTrue(chart)
                sess = cpu.addr("Wifi.session_bytes_lo")
                self.assertTrue(all((m, hl) == (1, sess) for _, m, hl in chart), chart)
                self.assertEqual([p for p, _, _ in chart], sorted(p for p, _, _ in chart))
                self.assertEqual(chart[-1][0], 255)

    def test_the_next_chart_reaches_mark_done_once_per_small_file(self):
        if not self.NEXT:
            self.skipTest("Classic draws its columns from its own samples")
        cpu = self.cpu("", mode="recv")
        chart = []
        self.far_calls(cpu)
        cpu.hooks[cpu.addr("L2_DRV_ADDR") + cpu.addr("L2E_CHART_TO")] = (
            lambda c: chart.append((c.r[7], c.r[1], c.pair(2))))
        for name in ("UI.QueueDrawMiniBarCached", "UI.QueuePaintSpeedEta", "Wifi.MaybeLegacyFlowAck"):
            cpu.hook(name)
        sizes = (20, 1000, 20)
        cpu.write("Wifi.operation_state_total_bytes", sum(sizes), 4)
        cpu.write("Wifi.queue_manifest_loaded", 1)
        cpu.write("Wifi.discard_mode", 0)
        cpu.write("Wifi.manifest_mode", 0)
        cpu.write("Wifi.stats_tick_hz", 50)
        cpu.run("UI.ResetTransferStats")
        session_bytes = 0
        for size in sizes:
            cpu.write("Wifi.session_bytes_lo", session_bytes, 4)
            cpu.write("Wifi.total_size_lo", size, 4)
            cpu.write("Wifi.xfer_rem_lo", size, 4)
            cpu.write("Wifi.done_lo", 0, 4)
            cpu.write("Wifi.xfer_done", 0)
            cpu.write("Wifi.buf_ptr", cpu.addr("buffer"), 2)
            cpu.run("Wifi.StartFileTimer")
            cpu.run("UI.InitProgressGate")
            cpu.write("Wifi.last_info_ticks", (cpu.pair(2) - 45) & 0xFFFF, 2)
            cpu.frame()
            cpu.pair(0, size)
            cpu.run("Wifi.consumeChunk.update_counters")
            session_bytes += size
        sess = cpu.addr("Wifi.session_bytes_lo")
        self.assertEqual(len(chart), 3)
        self.assertTrue(all((m, hl) == (1, sess) for _, m, hl in chart), chart)
        self.assertEqual([p for p, _, _ in chart], sorted(p for p, _, _ in chart))
        self.assertEqual(chart[-1][0], 255)

    def test_completion_distinguishes_a_missing_receipt_from_rejection(self):
        for receipt, label in ((b"OK", b" ERR 00"), (b"ER", b" ERR 01"), (b"", b" CHK 01")):
            with self.subTest(receipt=receipt):
                cpu = self.cpu('pc 6144 "ONE.BIN"')
                cpu.esx_files = {"ONE.BIN": b"data"}
                self.uart(cpu, b"data", receipt)
                rows = [bytearray(b" " * 64) for _ in range(24)]

                def draw(c):
                    rows[c.read("UI.font64_y")][c.read("UI.font64_col")] = c.r[7]

                cpu.hook("UI.drawChar64", draw)
                cpu.hook("UI.WaitLastKey")
                self.send_start(cpu, 3_000_000)
                info = rows[cpu.addr("UI.QUEUE_INFO_ROW")]
                self.assertIn(label, info)
                if not receipt:
                    self.assertIn(b"AVG -- KB/s", info)
                    self.assertIn(b"PC:6144", rows[2])
                else:
                    self.assertIn(b"Press any key", rows[2])

    def test_waiting_for_pc_only_during_slow_file_receipts(self):
        for entry, delay, reply, notice in (
            ("wait_receipt", 24, b"OK", False),
            ("wait_receipt", 25, b"OK", True),
            ("wait_receipt", 70, b"ER", True),
            ("wait_final_ack", 70, b"OK", False),
            ("wait_ok.line", 70, b"OK", False),  # CIPSTART also uses 1500 frames
        ):
            with self.subTest(entry=entry, delay=delay):
                cpu = self.cpu("")
                cpu.run("reset_ack_state")
                cpu.run("start_timeout")
                cpu.write("timeout_frames", 1500, 2)
                initial = 500 if entry == "wait_final_ack" else 1500
                incoming = deque(b"OK\r\n" if entry == "wait_ok.line"
                                 else b"+IPD,2:" + reply + b"+IPD,2:\r\n")
                notices = []

                def read(c):
                    ready = c.read("timeout_frames", 2) <= initial - delay
                    c.r[7], c.f = (incoming.popleft(), 1) if ready else (0, 0)

                def refresh(c):
                    self.assertEqual(c.pair(2), c.addr("UI.msg_wait_receipt"))
                    self.assertEqual(c.read("Display.last_status_ptr", 2), c.pair(2))
                    notices.append(c.read("timeout_frames", 2))

                cpu.hook("Uart.uartRead", read)
                cpu.hook("Display.RefreshStatus", refresh)
                cpu.run(entry)
                self.assertEqual(notices, [1475] if notice else [])
                self.assertEqual(bool(cpu.f & 1), reply == b"ER")
                self.assertFalse(incoming)
                self.assertEqual(cpu.halts, 0)

    def test_final_block_defers_graphics_until_receipt(self):
        cpu = self.cpu("")
        cpu.write("remaining", 0, 4)
        cpu.hook("UI.UpdateProgressBar", lambda c: self.fail("drawing before final ACK"))
        cpu.run("UI.SendProgress")
        cpu.write("remaining", 2048, 4)
        if not self.NEXT:
            cpu.write("Sender.send_len", 2048, 2)
            cpu.write("Wifi.bar_step", 2048, 2)
            cpu.write("Wifi.bar_countdown", 2048, 2)
        calls = []
        cpu.hook("UI.UpdateProgressBar", lambda c: calls.append("bar"))
        cpu.hook("UI.QueueDrawMiniBarCached", lambda c: calls.append("file"))
        cpu.hook("UI.MaybeUpdateTransferInfo", lambda c: calls.append("info"))
        cpu.run("UI.SendProgress")
        self.assertEqual(calls, ["bar", "file", "info"])

    def test_directory_uses_native_stat_fallback_and_new_result_page(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        cpu.esx_directories.add("BATCH")
        names = [f"File number {i}.bin" for i in range(12)]
        cpu.esx_dir_entries = [(0x10, "SUBDIR")] + [(0, name) for name in names]
        cpu.esx_files = {f"BATCH/{name}": bytes(range(i)) for i, name in enumerate(names)}
        written = self.uart(cpu, list(cpu.esx_files.values()))
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.read("Wifi.operation_state_processed", 2), 12)
        self.assertEqual(cpu.read("Wifi.batch_curr"), 12)
        self.assertEqual(cpu.read("UI.queue_top_line"), cpu.addr("UI.QUEUE_VISIBLE_FILES"))
        self.assertEqual(cpu.esx_closed.count(3), 12)
        self.assertEqual(cpu.esx_closed[-1], 4)
        self.assertEqual(cpu.esx_dir_cursors, {})
        self.assertEqual(written.count(b"AT+CIPSTART="), 2)  # 1 probe + 1 transfer
        frame_names = [frame[15:15 + frame[14]] for frame in cpu.sent_frames]
        self.assertEqual(frame_names, [b"BRXQUEUE"] + self.wire("BATCH", names))
        self.assertNotIn(b"SUBDIR", written)
        self.assertEqual(cpu.printed, b"")

    def test_directory_stops_on_rejection_lost_receipt_or_break(self):
        for receipt in (b"ER", b"", b"BREAK"):
            with self.subTest(receipt=receipt):
                cpu = self.cpu('pc 6144 "BATCH"')
                cpu.esx_directories.add("BATCH")
                cpu.esx_dir_entries = [(0, name) for name in ("ONE", "TWO", "THREE")]
                cpu.esx_files = {"BATCH/" + name: b"data" for _, name in cpu.esx_dir_entries}
                written = self.uart(cpu, [b"data", b"data"], receipt)
                cpu.hook("Display.showStatus")
                if receipt == b"BREAK":
                    cpu.input = lambda port: 0xFE if len(cpu.sent_frames) >= 3 else 0xFF
                cpu.hook("UI.WaitLastKey")
                self.send_start(cpu, 3_000_000)
                self.assertEqual(cpu.read("Sender.exit_code"), 1)
                frame_names = [frame[15:15 + frame[14]] for frame in cpu.sent_frames]
                self.assertEqual(frame_names, [b"BRXQUEUE"] + self.wire("BATCH", ["ONE", "TWO"]))
                self.assertEqual(cpu.esx_closed[-len(self.DIR_CLOSES):], self.DIR_CLOSES)
                self.assertEqual(cpu.esx_dir_cursors, {})
                self.assertEqual(written.count(b"AT+CIPSTART="), 2)  # 1 probe + 1 transfer
                self.assertEqual(written.count(b"AT+CIPCLOSE\r\n"), 2)
                if receipt == b"BREAK":
                    self.assertEqual(cpu.read("cancelled"), 1)

    def test_a_root_name_the_pc_would_refuse_is_left_out(self):
        # Next sends names as stored, so its non-ASCII root goes without its
        # name, as before; Classic maps it. A drive is no folder on either.
        for root, mapped in (("M\xa3sica", "M_sica"), ("C:", None)):
            with self.subTest(root=root):
                cpu = self.cpu(f'pc 6144 "{root}"')
                self.tree(cpu, {"A.BIN": b"a", "SUB": {"B.BIN": b"b"}}, root)
                sent = ["A.BIN", "SUB/B.BIN"]
                self.uart(cpu, [b"a", b"b"])
                cpu.hook("Display.showStatus")
                cpu.run("Sender.start", limit=3_000_000)
                self.assertEqual(cpu.r[7], 0)
                folder = None if self.NEXT else mapped
                wire = self.wire(folder, sent) if folder else [n.encode() for n in sent]
                self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                                 [b"BRXQUEUE"] + wire)
                body = cpu.sent_frames[0][15 + cpu.sent_frames[0][14]:]
                validate_queue_manifest_payload(
                    body, expected_local_bytes=2, expected_op_id=self.OP_ID,
                    expected_global_files=2, expected_global_bytes=2,
                    expected_global_unique_dirs=count_remote_directories(
                        [name.decode() for name in wire]),
                    expected_offset=0, expected_ordinal=1, expected_total_manifests=1,
                )

    WAITING = b"Waiting for the computer (BREAK cancels)"
    PROMPT = b"Not listening: key retries, BREAK exits"

    def frames(self, cpu):
        """Logical IM2 clock, also advanced during the UART polling loop."""
        address = cpu.addr("Wifi.IM2_TICKS")
        return int.from_bytes(cpu.mem[address:address + 3], "little")

    def connect_run(self, connect, key=None, when="prompt", start_ticks=0):
        """Send a folder of one file; the ESP answers the nth CIPSTART with connect(n, prompted).
        key ("break" or "other") is pressed once `when` comes: "prompt" (the retry
        prompt), "waiting" (the pause between dials) or "dial" (a dial in progress)."""
        cpu = self.cpu('pc 6144 "BATCH"')
        self.tree(cpu, {"ONE.BIN": b"1"})
        cpu.write("Wifi.IM2_TICKS", start_ticks, 3)
        prompt = {"reads": 0}

        def dial(n):
            answer = connect(n, bool(prompt["reads"]))
            if when == "dial":
                prompt["reads"] = prompt["reads"] or 1
            return answer

        self.uart(cpu, b"1", connect=dial)
        statuses = []
        cpu.status_frames = {}
        arm = cpu.addr({"prompt": "msg_retry", "waiting": "msg_waiting"}.get(when, "msg_retry"))

        def status(c):
            text = bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]
            statuses.append(text)
            c.status_frames[text] = self.frames(c)
            if c.pair(2) == arm and when != "dial":
                prompt["reads"] = prompt["reads"] or 1

        def keyboard(port):
            if not prompt["reads"] or key is None:
                return 0xFF
            prompt["reads"] += 1
            if not 4 <= prompt["reads"] < 24:  # released, held, then released
                return 0xFF
            return 0xFE if key == "break" or port == 0x00FE else 0xFF

        cpu.hook("Display.showStatus", status)
        cpu.input = keyboard
        cpu.run("Sender.start", limit=20_000_000)
        return cpu, [s for i, s in enumerate(statuses) if not i or s != statuses[i - 1]]

    def test_a_computer_not_listening_yet_is_redialled(self):
        cpu, seen = self.connect_run(lambda n, _: b"ERROR\r\n" if n < 3 else b"OK\r\n")
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.dials, 5)  # 3 refusals + 1 probe + 1 transfer
        self.assertLess(seen.index(b"Connecting..."), seen.index(self.WAITING))
        self.assertNotIn(self.PROMPT, seen)
        self.assertTrue(seen[-1].startswith(b"Transfer Completed"), seen)

    def test_a_late_refusal_is_waited_for_and_redialled(self):
        # Past the 500-frame read timeout, within the dial's 1500.
        cpu, seen = self.connect_run(
            lambda n, _: (800, b"ERROR\r\n") if n == 0 else b"OK\r\n")
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.dials, 3)  # 1 refusal + 1 probe + 1 transfer
        self.assertIn(self.WAITING, seen)
        self.assertTrue(seen[-1].startswith(b"Transfer Completed"), seen)

    def test_a_dial_without_a_final_answer_is_not_repeated(self):
        cpu, seen = self.connect_run(lambda n, _: b"")
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(cpu.dials, 1)
        self.assertNotIn(self.WAITING, seen)
        failure = b"Cannot connect: check IP/listener/firewall"
        self.assertEqual(seen[-1], failure)
        waited = cpu.status_frames[failure] - cpu.dial_frames[0]
        self.assertGreaterEqual(waited, 1500)  # CONNECT_TIMEOUT_FRAMES
        # The logical clock ticks every 64 steps, also inside Classic's poll loop.
        self.assertLess(waited, 1600 if self.NEXT else 2000)

    def test_break_while_waiting_cancels_through_the_normal_exit(self):
        cpu, seen = self.connect_run(lambda n, _: b"ERROR\r\n", key="break", when="waiting")
        self.assertEqual(cpu.r[7], 1)
        self.assertLessEqual(cpu.dials, 2)
        self.assertEqual(seen[-2:], [self.WAITING, b"Cancelled"])
        self.assertEqual(cpu.esx_dir_cursors, {})

    def test_break_during_a_silent_dial_cancels_when_the_dial_ends(self):
        cpu, seen = self.connect_run(lambda n, _: b"", key="break", when="dial")
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(cpu.dials, 1)
        self.assertEqual(seen[-1], b"Cancelled")
        self.assertEqual(cpu.esx_dir_cursors, {})

    def test_break_at_the_retry_prompt_cancels_through_the_normal_exit(self):
        cpu, seen = self.connect_run(lambda n, _: b"ERROR\r\n", key="break")
        self.assertEqual(cpu.r[7], 1)
        self.assertGreater(cpu.dials, 10)  # redialled for the whole wait
        self.assertEqual(seen[-3:], [self.WAITING, self.PROMPT, b"Cancelled"])
        self.assertEqual(cpu.esx_dir_cursors, {})  # the folder handle was closed

    def test_another_key_at_the_retry_prompt_dials_again(self):
        cpu, seen = self.connect_run(
            lambda n, prompted: b"OK\r\n" if prompted else b"ERROR\r\n", key="other")
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(seen[seen.index(self.PROMPT) + 1], b"Connecting...")
        self.assertTrue(seen[-1].startswith(b"Transfer Completed"), seen)

    def test_retry_deadline_survives_the_16_bit_frame_wrap(self):
        cpu, seen = self.connect_run(
            lambda n, prompted: b"OK\r\n" if prompted else b"ERROR\r\n",
            key="other", start_ticks=65530)
        self.assertEqual(cpu.r[7], 0)
        self.assertGreaterEqual(cpu.status_frames[self.PROMPT] - 65530, 3000)
        self.assertTrue(seen[-1].startswith(b"Transfer Completed"), seen)

    def test_a_subfolder_removed_after_the_manifest_closes_every_handle(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        self.tree(cpu, {"SUB": {"ONE.BIN": b"1"}})
        written = self.uart(cpu, b"1")
        scripted_read = cpu.hooks[cpu.addr("Uart.uartRead")]

        def read(c):
            if c.sent_frames:
                c.esx_dir_entries.pop("BATCH/SUB", None)
            scripted_read(c)

        cpu.hook("Uart.uartRead", read)
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(cpu.read("result_msg", 2), cpu.addr("msg_dir_open"))
        self.assertEqual(len(cpu.sent_frames), 1)  # manifest only
        self.assertEqual(cpu.esx_dir_cursors, {})
        self.assertEqual(written.count(b"AT+CIPCLOSE\r\n"), 2)

    def test_subfolders_keep_their_path_and_count_folders_with_files(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        self.tree(cpu, {
            "A.BIN": b"a",
            "EMPTY": {},                                  # no file: no folder on the PC
            "SUB": {"B.BIN": b"b", "DEEP": {"C.BIN": b"c"}, "D.BIN": b"d"},
            ".git": {"X": b"x"},                          # dot folders stay local
            "SYS": (0x16, {"Y": b"y"}),                  # so do hidden/system ones
            "ONLY": {"INNER": {"E.BIN": b"e"}},
            "Z.BIN": b"z",
        })
        sent = ["A.BIN", "SUB/B.BIN", "SUB/DEEP/C.BIN", "SUB/D.BIN", "ONLY/INNER/E.BIN",
                "Z.BIN"]
        written = self.uart(cpu, [cpu.esx_files["BATCH/" + name] for name in sent])
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=6_000_000)
        self.assertEqual(cpu.r[7], 0)
        wire = self.wire("BATCH", sent)
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE"] + wire)
        self.assertEqual([frame[15 + frame[14]:-2] for frame in cpu.sent_frames[1:]],
                         [cpu.esx_files["BATCH/" + name] for name in sent])
        body = cpu.sent_frames[0][15 + cpu.sent_frames[0][14]:]
        validate_queue_manifest_payload(
            body, expected_local_bytes=6, expected_op_id=self.OP_ID,
            expected_global_files=6, expected_global_bytes=6,
            expected_global_unique_dirs=count_remote_directories(
                [name.decode() for name in wire]),
            expected_offset=0, expected_ordinal=1, expected_total_manifests=1,
        )
        self.assertEqual(int.from_bytes(body[38:40], "little"), 5)
        self.assertEqual(cpu.esx_dir_cursors, {})  # every folder handle closed
        self.assertEqual(written.count(b"AT+CIPSTART="), 2)

    def test_selection_folds_only_ascii_letters(self):
        cpu = self.cpu('pc "*"')
        mask = cpu.addr("Sender.selection_mask")
        leaf = cpu.addr("Sender.tx_buffer") + 1
        for pattern, name, matches in (
            (b"*a.TaP", b"DATA.tap", True),
            (b"*[@", b"x[@", True),
            (b"*[@", b"x{@", False),
            (b"@", b"`", False),
            (bytes([0xC1]), bytes([0xE1]), False),
        ):
            with self.subTest(pattern=pattern, name=name):
                cpu.mem[mask:mask + len(pattern) + 1] = pattern + b"\0"
                cpu.mem[leaf:leaf + len(name) + 1] = name + b"\0"
                cpu.run("Sender.selection_matches")
                self.assertEqual(bool(cpu.f & 0x40), matches)

    def test_selectors_send_only_matching_files_with_their_relative_paths(self):
        tree = {"A.TAP": b"1", "ab.tap": b"2", "NO.BIN": b"3", "README": b"4",
                "SUB": {"c.Tap": b"5", "DEEP": {"C.TAP": b"6"}},
                "NOMATCH": {"D.BIN": b"7"}, ".HIDDEN": {"X.TAP": b"8"}}
        cases = (
            (".", ".", ["A.TAP", "ab.tap", "NO.BIN", "README", "SUB/c.Tap",
                         "SUB/DEEP/C.TAP", "NOMATCH/D.BIN"]),
            ("*", ".", ["A.TAP", "ab.tap", "NO.BIN", "README"]),
            ("?.tap", ".", ["A.TAP"]),
            ("**/*.tap", ".", ["A.TAP", "ab.tap", "SUB/c.Tap", "SUB/DEEP/C.TAP"]),
            ("My Games/*b*.T?P", "My Games", ["ab.tap"]),
            ("My Games/**/C.tap", "My Games", ["SUB/c.Tap", "SUB/DEEP/C.TAP"]),
        )
        for selection, root, names in cases:
            with self.subTest(selection=selection):
                cpu = self.cpu(f'pc 7000 "{selection}"')
                self.tree(cpu, tree, root)
                data = [cpu.esx_files[f"{root}/{name}"] for name in names]
                self.uart(cpu, data)
                cpu.hook("Display.showStatus")
                cpu.run("Sender.start", limit=4_000_000)
                self.assertEqual(cpu.r[7], 0)
                manifest, *files = cpu.sent_frames
                wire = [n if root == "." else f"{root}/{n}" for n in names]
                self.assertEqual([frame[15:15 + frame[14]].decode() for frame in files], wire)
                self.assertEqual([frame[15 + frame[14]:-2] for frame in files], data)
                validate_queue_manifest_payload(
                    manifest[15 + manifest[14]:], expected_local_bytes=len(data),
                    expected_op_id=self.OP_ID, expected_global_files=len(data),
                    expected_global_bytes=len(data), expected_offset=0,
                    expected_global_unique_dirs=count_remote_directories(wire),
                    expected_ordinal=1, expected_total_manifests=1)
                if selection in ("*", "?.tap", "My Games/*b*.T?P"):
                    self.assertEqual({p.rstrip(b"/") for p in cpu.esx_dir_opened},
                                     {root.encode()})
                self.assertEqual(cpu.esx_dir_cursors, {})

    def test_empty_and_invalid_masks_never_connect(self):
        for selection, valid in (("nothing*.tap", True), ("**", False),
                                 ("DIR/**/", False), ("test*/x", False),
                                 ("DIR/**/nested/x", False), ("a**/x", False)):
            with self.subTest(selection=selection):
                cpu = self.cpu(f'pc "{selection}"')
                self.tree(cpu, {"NO.BIN": b"x", "bad:name": b"skip before validation"}, ".")
                written = self.uart(cpu, [])
                cpu.hook("Display.showStatus")
                cpu.run("Sender.start")
                self.assertEqual(cpu.r[7], int(not valid))
                self.assertEqual(written, b"")
                if not valid:
                    self.assertEqual(cpu.read("result_msg", 2), cpu.addr("msg_usage"))
                    self.assertEqual(cpu.esx_calls, [])

    def test_batches_split_inside_and_at_the_end_of_subfolders(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        # 99 files per batch: F0 and S1 end the first batch together, the
        # second ends inside S3.
        groups = {"S1": 98, "S2": 70, "S3": 40}
        self.tree(cpu, {"F0": b"F0", **{
            folder: {f"{folder[1]}{i}": f"{folder}/{i}".encode() for i in range(count)}
            for folder, count in groups.items()}})
        sent = ["F0"] + [f"{folder}/{folder[1]}{i}"
                         for folder, count in groups.items() for i in range(count)]
        self.uart(cpu, [cpu.esx_files["BATCH/" + name] for name in sent])
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=60_000_000)
        self.assertEqual(cpu.r[7], 0)
        names = [frame[15:15 + frame[14]] for frame in cpu.sent_frames]
        manifests = names.count(b"BRXQUEUE")
        self.assertEqual(names[manifests:], self.wire("BATCH", sent))
        self.assertEqual([frame[13] for frame in cpu.sent_frames[:manifests]], [99, 99, 11])
        self.assertEqual([frame[15 + frame[14]:-2] for frame in cpu.sent_frames[manifests:]],
                         [cpu.esx_files["BATCH/" + name] for name in sent])
        body = cpu.sent_frames[0][15 + cpu.sent_frames[0][14]:]
        self.assertEqual(int.from_bytes(body[38:40], "little"), 4)
        self.assertEqual(cpu.esx_dir_cursors, {})

    def test_a_too_deep_subfolder_stops_before_the_network(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        deep = {"x": b"x"}
        for _ in range(3):
            deep = {"D" * 40: deep}  # "BATCH/" and three 41-byte folders: 129 bytes
        self.tree(cpu, deep)
        written = self.uart(cpu, [])
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(cpu.read("result_msg", 2), cpu.addr("msg_dir_name"))
        self.assertEqual(written, b"")
        self.assertEqual(cpu.esx_dir_cursors, {})

    def test_sizes_use_the_receivers_units_and_rounding(self):
        sizes = [0, 31, 1023, 1024, 1025, 65536, 1048575, 1048576,
                 1310720, 1835008, 2097152, 2097152 * 999, 0x80000000, 0xFFFFFFFF]
        for size in sizes:
            with self.subTest(size=size):
                cpu = self.cpu("")
                cpu.pair(2, size & 65535)
                cpu.pair(1, size >> 16)
                cpu.pair(0, 0x7000)
                cpu.run("Sender.format_size")
                self.assertEqual(bytes(cpu.mem[0x7000:0x7008]).split(b"\0")[0].decode(),
                                 format_spectrum_size(size))

    def test_global_plan_precedes_connection_and_complete_metadata_precedes_payload(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        cpu.esx_directories.add("BATCH")
        cpu.esx_dir_entries = [(0, "FIRST.BIN"), (0, "Long name.bin"), (0x10, "SUBDIR")]
        cpu.esx_files = {"BATCH/FIRST.BIN": bytes(65536), "BATCH/Long name.bin": bytes(31)}
        self.uart(cpu, list(cpu.esx_files.values()))
        far = self.far_calls(cpu) if self.NEXT else []
        plans = []

        def before_network(c):
            plans.append(1)
            self.assertEqual(c.read("Wifi.operation_state_total_bytes", 4), 65567)
            self.assertEqual(c.read("Wifi.operation_state_global_files", 2), 2)
            self.assertEqual(c.read("Wifi.operation_state_total_manifests", 2), 1)
            self.assertEqual(c.read("UI.queue_lower_panel_drawn"), 1)
            self.assertEqual(c.read("UI.queue_page_end"), 2)
            if self.NEXT:  # the first pending row is a Layer 2 band
                self.assertIn((c.addr("L2E_PENDING"), 7), far)
            else:
                row = 0x58D0 + 32 * self.FOLDER  # below the folder header on Classic
                head = bytes([c.addr("UI.ATTR_BAR_HEAD")])
                self.assertEqual(c.mem[row:row + 9], head + b"\x01" * 8)
            c.f = 0

        cpu.hook("Uart.init", before_network)
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=6_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(plans, [1])
        leaves = self.wire("BATCH", ["FIRST.BIN", "Long name.bin"])
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE"] + leaves)
        manifest = cpu.sent_frames[0]
        body = manifest[15 + manifest[14]:]
        self.assertEqual(int.from_bytes(manifest[4:8], "little"), len(body))
        self.assertEqual(int.from_bytes(manifest[8:10], "little"),
                         crc16_ccitt_bytes(body))
        self.assertEqual((manifest[12], manifest[13]), (0, 2))
        validate_queue_manifest_payload(
            body, expected_local_bytes=65567, expected_op_id=self.OP_ID,
            expected_global_files=2, expected_global_bytes=65567,
            expected_global_unique_dirs=1, expected_offset=0,
            expected_ordinal=1, expected_total_manifests=1,
        )
        self.assertEqual(body[:6], b"BRXQ\x03\x02")
        self.assertEqual(body[6:10], (65567).to_bytes(4, "little"))
        ptr, entries = 40, []
        for _ in range(body[5]):
            size = body[ptr + 1:ptr + 7].rstrip(b" ")
            length = body[ptr + 7]
            entries.append((body[ptr + 8:ptr + 8 + length], size))
            ptr += 8 + length
        self.assertEqual(entries, list(zip(leaves, [b"64K", b"31B"])))
        self.assertEqual(cpu.read("UI.queue_lower_panel_drawn"), 1)
        self.assertEqual(cpu.read("UI.queue_page_end"), 2)
        self.assertEqual(cpu.read("Wifi.session_bytes_lo", 4), 65567)
        if not self.NEXT:
            self.assertEqual(cpu.read("Wifi.operation_state_wire_bytes", 4), 65567)

    def test_large_selection_uses_bounded_manifests_with_global_counts(self):
        for names in ([f"f{i}" for i in range(100)],
                      # "BATCH/" + 121 bytes is the 127-byte limit.
                      [f"{i:02d}" + "n" * 119 for i in range(40)]):
            with self.subTest(files=len(names), name_length=len(names[0])):
                cpu = self.cpu('pc 6144 "BATCH"')
                cpu.esx_directories.add("BATCH")
                cpu.esx_dir_entries = [(0, name) for name in names]
                cpu.esx_files = {"BATCH/" + name: b"" for name in names}
                written = self.uart(cpu, list(cpu.esx_files.values()))
                cpu.hook("Display.showStatus")
                scratch_end, capture_end = self.unused_ram(cpu)
                cpu.run("Sender.start", limit=12_000_000)
                self.assertEqual(cpu.r[7], 0)
                self.assertEqual(cpu.read("Wifi.operation_state_processed", 2), len(names))
                base = cpu.addr("queue_buf") + 28
                self.assertGreater(int.from_bytes(cpu.mem[base:base + 2], "little"), 0)
                self.assertEqual(cpu.mem[scratch_end:capture_end],
                                 b"\xa5" * (capture_end - scratch_end))
                self.assertEqual(written.count(b"AT+CIPSTART="), 2)
                frame_names = [frame[15:15 + frame[14]] for frame in cpu.sent_frames]
                manifest_count = next(i for i, name in enumerate(frame_names)
                                      if name != b"BRXQUEUE")
                self.assertEqual(frame_names[:manifest_count], [b"BRXQUEUE"] * manifest_count)
                self.assertEqual(frame_names[manifest_count:], self.wire("BATCH", names))
                self.assertGreater(manifest_count, 1)
                totals = [frame[13] for frame in cpu.sent_frames[:manifest_count]]
                offset = 0
                for ordinal, frame in enumerate(cpu.sent_frames[:manifest_count], 1):
                    body = frame[15 + frame[14]:]
                    self.assertEqual(int.from_bytes(frame[4:8], "little"), len(body))
                    self.assertEqual(int.from_bytes(frame[8:10], "little"),
                                     crc16_ccitt_bytes(body))
                    self.assertEqual((frame[12], frame[13]), (0, body[5]))
                    validate_queue_manifest_payload(
                        body, expected_local_bytes=0, expected_op_id=self.OP_ID,
                        expected_global_files=len(names), expected_global_bytes=0,
                        expected_global_unique_dirs=1, expected_offset=offset,
                        expected_ordinal=ordinal,
                        expected_total_manifests=manifest_count,
                    )
                    offset += body[5]
                payload = cpu.sent_frames[manifest_count:]
                offset = 0
                for total in totals:
                    batch = payload[offset:offset + total]
                    self.assertEqual([frame[12] for frame in batch], list(range(1, total + 1)))
                    self.assertEqual([frame[13] for frame in batch], [total] * total)
                    offset += total
                self.assertEqual(offset, len(names))

    def test_second_manifest_rejection_prevents_all_file_payloads(self):
        names = [f"f{i}" for i in range(100)]
        cpu = self.cpu('pc 6144 "BATCH"')
        cpu.esx_directories.add("BATCH")
        cpu.esx_dir_entries = [(0, name) for name in names]
        cpu.esx_files = {"BATCH/" + name: b"" for name in names}
        written = self.uart(cpu, list(cpu.esx_files.values()),
                            manifest_receipts=[b"OK", b"ER"])
        cpu.hook("Display.showStatus")
        cpu.hook("UI.WaitLastKey")
        rendered = []
        cpu.hook("UI.DrawWord2Or3_64", lambda c: rendered.append(c.pair(2)))
        self.send_start(cpu, 12_000_000)
        self.assertEqual(cpu.read("Sender.exit_code"), 1)
        self.assertEqual(cpu.read("Wifi.operation_state_processed", 2), 0)
        self.assertEqual(cpu.read("Wifi.session_bytes_lo", 4), 0)
        self.assertEqual(rendered[-3:], [0, 0, 0])
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE", b"BRXQUEUE"])
        self.assertEqual(written.count(b"AT+CIPSTART="), 2)

    def test_large_file_plans_exact_u32_size_before_network(self):
        for size in (0x200001, (1000 << 20) - 1, (1024 << 20) + 524288, 0x80000000, 0xFFFFFFFF):
            with self.subTest(size=size):
                cpu = self.cpu('pc 6144 "BIG.BIN"')
                cpu.esx_stat_size = size
                cpu.hook("Display.showStatus")
                cpu.hook("UI.QueueCommitManifestView")
                cpu.hook("UI.SendFile")
                self.assertEqual(cpu.run("Sender.start", ("Sender.setup_esp",)), "Sender.setup_esp")
                start = cpu.addr("queue_buf")
                body = bytes(cpu.mem[start:cpu.read("plan_ptr", 2)])
                validate_queue_manifest_payload(body, expected_local_bytes=size, expected_global_bytes=size)
                self.assertEqual(body[41:47].decode().strip(), format_manifest_file_size(size))
                self.assertEqual(body[47:], b"\x07BIG.BIN")

    def test_invalid_entry_or_u32_total_overflow_fails_before_network(self):
        for name, size in ((self.BAD_NAME, 1), ("HUGE", 1 << 31)):
            with self.subTest(name=name):
                cpu = self.cpu('pc 6144 "BATCH"')
                self.tree(cpu, {"FIRST": b"", name: b""})
                cpu.esx_stat_size = size
                written = self.uart(cpu, [])
                cpu.hook("Display.showStatus")
                cpu.run("Sender.start", limit=1_000_000)
                self.assertEqual(cpu.r[7], 1)
                if name == "HUGE":
                    self.assertEqual(cpu.read("result_msg", 2), cpu.addr("msg_too_large"))
                self.assertEqual(written, b"")

    def test_selection_limit_matches_receiver_and_empty_directory_is_safe(self):
        for count in (0, 999, 1000):
            with self.subTest(count=count):
                cpu = self.cpu('pc 6144 "BATCH"')
                cpu.esx_directories.add("BATCH")
                cpu.esx_dir_entries = [(0, f"F{i}") for i in range(count)]
                cpu.esx_files = {"BATCH/" + name: b"" for _, name in cpu.esx_dir_entries}
                written = self.uart(cpu, [])
                cpu.hook("Display.showStatus")
                if count == 999:
                    # Boundary of catalogue acceptance, without 999 TCP mocks.
                    cpu.hook("Sender.send_batches", lambda c: c.write("exit_code", 0))
                cpu.run("Sender.start", limit=3_000_000)
                self.assertEqual(cpu.r[7], int(count == 1000))
                self.assertEqual(written, b"")

    def test_one_baud_switch_and_one_connection_serve_the_batch(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        cpu.esx_directories.add("BATCH")
        cpu.esx_dir_entries = [(0, "ONE"), (0, "TWO")]
        cpu.esx_files = {"BATCH/ONE": b"data", "BATCH/TWO": b""}
        written = self.uart(cpu, list(cpu.esx_files.values()))
        trace = []
        cpu.hook("Uart.setBaud2000000", lambda c: trace.append("fast"))
        cpu.hook("Uart.setBaud115200", lambda c: trace.append("normal"))
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(trace, ["fast", "normal"])
        self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)
        self.assertLess(written.index(b"AT+UART_CUR="), written.index(b"AT+CIPSTART="))
        self.assertTrue(written.endswith(b"AT+UART_CUR=115200,8,1,0,0\r\nAT\r\n"))
        self.assertEqual(written.count(b"AT+CIPSTART="), 2)  # 1 probe + 1 transfer
        self.assertEqual(written.count(b"AT+CIPCLOSE\r\n"), 2)

    def test_initial_115200_probe_failure_resets_the_esp_once_then_retries(self):
        # An ESP left at another baud by a previous tool answers nothing at
        # 115200. Sending recovers with the receiver's GPIO reset instead of
        # asking the user to run plain .brzxn first.
        for reset_ok, banner in ((True, b"WIFI CONNECTED\r\nWIFI GOT IP\r\n"),
                                 (True, b""), (False, b"")):
            with self.subTest(reset_ok=reset_ok, banner=banner):
                cpu = self.cpu('pc 6144 "ONE"')
                cpu.esx_files = {"ONE": b"data"}
                written = self.uart(cpu, b"data")
                statuses, resets, ticks_at_reset = [], [], []
                scripted_write = cpu.hooks[cpu.addr("Uart.write")]
                command = bytearray()

                def write(c):
                    # The scripted ESP answers every command; swallow only the
                    # reply to the first AT so the sender sees a silent module.
                    scripted_write(c)
                    command.append(c.r[7])
                    if command == b"AT\r\n" and not resets:
                        c.uart_incoming.clear()
                    if command.endswith(b"\r\n"):
                        command.clear()

                def hard_reset(c):
                    resets.append(1)
                    ticks_at_reset.append(c.read("Wifi.IM2_TICKS", 3))
                    c.uart_incoming.clear()
                    c.uart_incoming.extend(banner)
                    c.f = int(not reset_ok)

                cpu.hook("Uart.write", write)
                cpu.hook("Wifi.Wifi_HardReset115200", hard_reset)
                cpu.hook("Display.showStatus", lambda c: statuses.append(
                    bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
                cpu.run("Sender.start", limit=3_000_000)
                self.assertEqual(resets, [1])
                self.assertIn(b"Resetting ESP...", statuses)
                self.assertEqual(written.count(b"AT\r\n"), 2 if reset_ok else 1)
                if reset_ok:
                    self.assertEqual(cpu.r[7], 0)
                    self.assertEqual(written.count(b"AT+CIPSTART="), 2)
                    self.assertTrue(statuses[-1].startswith(b"Transfer Completed"), statuses)
                    # GOT IP ends the wait at once; silence falls through after 500 frames.
                    waited = cpu.read("Wifi.IM2_TICKS", 3) - ticks_at_reset[0]
                    self.assertEqual(waited >= 500, banner == b"")
                else:
                    self.assertEqual(cpu.r[7], 1)
                    self.assertNotIn(b"AT+CIPSTART=", written)
                    self.assertEqual(cpu.read("pending_ack"), 0)
                    self.assertTrue(statuses[-1].startswith(b"ESP not responding"), statuses)

    def test_reply_polling_never_halts_keeps_the_frame_bound_and_latches_break(self):
        for outcome in ("byte", "silence", "error", "break", "break_then_byte"):
            with self.subTest(outcome=outcome):
                cpu = self.cpu("")
                cpu.write("Wifi.IM2_TICKS", 65530, 3)
                cpu.run("Sender.start_timeout")
                polls = []

                def read(c):
                    polls.append(1)
                    ready = outcome in ("byte", "break_then_byte") and len(polls) == 3
                    c.r[7], c.f = 0x5A, int(ready)
                    if outcome == "error":
                        c.write("Uart._rx_errors", 0x44)

                cpu.hook("Uart.uartRead", read)
                if outcome.startswith("break"):
                    cpu.input = lambda port: 0
                cpu.run("Sender.read_byte", limit=100_000)
                self.assertEqual(bool(cpu.f & 1), outcome.endswith("byte"))
                if outcome.startswith("break"):  # latched; the reply still counts
                    self.assertEqual(cpu.read("cancelled"), 1)
                if outcome.endswith("byte"):
                    self.assertEqual((cpu.r[7], len(polls)), (0x5A, 3))
                    self.assertEqual(cpu.read("byte_budget", 2), 16383)
                elif outcome == "error":
                    self.assertEqual(len(polls), 1)
                    self.assertEqual(cpu.read("timeout_frames", 2), 500)
                    self.assertEqual(cpu.read("Wifi.IM2_TICKS", 3), 65530)
                    self.assertEqual(cpu.read("Uart._rx_errors"), 0x44)
                else:  # silence or BREAK alone: the frame bound ends it
                    self.assertGreaterEqual(len(polls), 500)
                    self.assertIn(cpu.read("Wifi.IM2_TICKS", 3) - 65530, (500, 501))
                    self.assertEqual(cpu.read("timeout_frames", 2), 0)
                self.assertEqual(cpu.halts, 0)  # a reply never waits for the next frame

    def test_reply_byte_budget_still_bounds_continuous_chatter(self):
        cpu = self.cpu("")
        cpu.run("Sender.start_timeout")
        cpu.write("byte_budget", 2, 2)
        cpu.hook("Uart.uartRead", lambda c: setattr(c, "f", 1))
        for expected in (True, True, False):
            cpu.run("Sender.read_byte")
            self.assertEqual(bool(cpu.f & 1), expected)
        self.assertEqual(cpu.read("byte_budget", 2), 0)

    def test_single_manifest_skips_redundant_pass3_directory_walk(self):
        # One-manifest sends must open the directory only 3 times (count +
        # first_batch + payload file walk), not 4 (skipping redundant build_batch).
        cpu = self.cpu('pc 6144 "DIR"')
        self.tree(cpu, {"A.TXT": b"123", "B.TXT": b"4567"}, "DIR")
        self.uart(cpu, list(cpu.esx_files.values()))
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE", b"DIR/A.TXT", b"DIR/B.TXT"])
        opened = [p.rstrip(b"/") for p in cpu.esx_dir_opened]
        self.assertEqual(opened.count(b"DIR"), 3)

    def test_legacy_pc_13x_er_to_ping_falls_back_to_pc_mode(self):
        cpu = self.cpu('pc 6144 "DIR"')
        self.tree(cpu, {"A.TXT": b"hello"}, "DIR")
        written = self.uart(cpu, [b"hello"], probe_reply=b"ER\r\n")
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.probed, 1)
        self.assertEqual(cpu.read("peer_kind"), 0)
        self.assertEqual(written.count(b"AT+CIPSTART="), 2)
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE", b"DIR/A.TXT"])
        body = cpu.sent_frames[0][15 + cpu.sent_frames[0][14]:]
        self.assertEqual(int.from_bytes(body[18:26], "little"), self.OP_ID)

    def test_probe_parser_classifies_all_peer_banners_and_capabilities(self):
        Q3F1K, B2, B16, LFN, U32 = 1, 2, 4, 8, 16
        cases = (
            (b"OK\r\nBRIDGEZX/2 pc 1.4.0 q3,lfn,u32\r\n", 0, LFN | U32),
            (b"OK\r\nBRIDGEZX/2 classic 1.4.0 q3,u32,pairinactive,z1,z2,rx1,lfn\r\n", 1, LFN | U32),
            (b"OK\r\nBRIDGEZX/2 classic 1.4.0 q3,u32,pairinactive,z1,z2,rx1,sfn\r\n", 1, U32),
            (b"OK\r\nBRIDGEZX/2 classic 1.3.0 q3,z1,sfn\r\n", 1, 0),
            (b"OK\r\nBRIDGEZX/2 next 1.4.0 q3,,,b2,,,,u32,pairinactive\r\n", 2, LFN | B2 | U32),
            (b"OK\r\nBRIDGEZX/2 next 1.4.0 q3f1k,b2,b16,u32,pairinactive\r\n", 2, Q3F1K | B2 | B16 | LFN | U32),
            (b"OK\r\nBRIDGEZX/2 next 1.4.0 q3f1k,b2,,,,u32,pairinactive\r\n", 2, Q3F1K | B2 | LFN | U32),
            (b"OK\r\nBRIDGEZX/2 next 1.3.0 q3f1k\r\n", 2, Q3F1K | LFN),
            (b"ER\r\n", 0, LFN | U32),
            (b"", 0, LFN | U32),
        )
        for banner, kind, caps in cases:
            with self.subTest(banner=banner):
                cpu = self.cpu("")
                cpu.write("peer_kind", 0)
                cpu.write("peer_caps", LFN | U32)
                buf = cpu.addr("tx_buffer")
                cpu.mem[buf:buf + len(banner) + 1] = banner + b"\0"
                cpu.write("probe_len", len(banner))
                cpu.run("Sender.parse_probe_reply")
                self.assertEqual(cpu.read("peer_kind"), kind)
                self.assertEqual(cpu.read("peer_caps"), caps)

    def test_p2p_peer_cancel_reports_receiver_cancel_without_unconfirmed_marker(self):
        cpu = self.cpu('192.168.0.64 6144 "ONE.BIN"')
        cpu.esx_files = {"ONE.BIN": b"data"}
        self.uart(
            cpu, b"data", receipt=b"CA",
            manifest_receipts=[b"OT"],
            probe_reply=b"OK\r\nBRIDGEZX/2 classic 1.4.0 q3,u32,lfn\r\n",
        )
        statuses = []
        cpu.hook("Display.showStatus", lambda c: statuses.append(
            bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
        cpu.hook("UI.WaitLastKey")
        self.send_start(cpu, 3_000_000)
        self.assertEqual(cpu.read("Sender.exit_code"), 1)
        self.assertEqual(cpu.read("Sender.pending_ack"), 3)
        self.assertEqual(cpu.read("UI.send_unconfirmed"), 0)
        self.assertEqual(statuses[-1], b"Cancelled by receiver")

    def test_p2p_rejects_pre_131_spectrum_receivers_and_keeps_pc_13x(self):
        # 1) Spectrum probe without u32 stops after probe connection.
        cpu = self.cpu('192.168.0.198 6144 "ONE.BIN"')
        cpu.esx_files = {"ONE.BIN": b"data"}
        written = self.uart(
            cpu, b"data",
            probe_reply=b"OK\r\nBRIDGEZX/2 classic 1.3.0 q3,lfn\r\n",
        )
        statuses = []
        cpu.hook("Display.showStatus", lambda c: statuses.append(
            bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
        cpu.hook("UI.WaitLastKey")
        self.send_start(cpu, 3_000_000)
        self.assertEqual(written.count(b"AT+CIPSTART="), 1)
        self.assertEqual(cpu.read("Sender.exit_code"), 1)
        self.assertEqual(statuses[-1], b"Update receiver to 1.4.0+")

        # 2) Spectrum probe with u32, plain OK on manifest -> rejected cleanly.
        cpu = self.cpu('192.168.0.198 6144 "ONE.BIN"')
        cpu.esx_files = {"ONE.BIN": b"data"}
        self.uart(
            cpu, b"data",
            manifest_receipts=[b"OK"],
            probe_reply=b"OK\r\nBRIDGEZX/2 classic 1.4.0 q3,u32,lfn\r\n",
        )
        statuses = []
        cpu.hook("Display.showStatus", lambda c: statuses.append(
            bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
        cpu.hook("UI.WaitLastKey")
        self.send_start(cpu, 3_000_000)
        self.assertEqual(cpu.read("Sender.exit_code"), 1)
        self.assertEqual(statuses[-1], b"Update receiver to 1.4.0+")

        # 3) PC 1.3.x (no BRIDGEZX/2 banner, plain OK) still completes 1-pass unmasked FT.
        cpu = self.cpu('192.168.0.10 6144 "ONE.BIN"')
        cpu.esx_files = {"ONE.BIN": b"hello"}
        self.uart(cpu, b"hello", probe_reply=b"OK\r\n")
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.sent_frames[1][10:12], b"FT")

    def test_classify_send_failure_requires_delivery_possible_for_ok_receipt(self):
        """A2 regression: pending_ack=1 before final bytes is only a q3f1k credit."""
        cases = (
            (0, 0, 0, 1, "msg_send"),
            (0, 0, 1, 1, "msg_cancel"),
            (0, 1, 0, 1, "msg_unknown"),
            (0, 1, 1, 1, "msg_unknown"),
            (1, 0, 0, 1, "msg_send"),
            (1, 0, 1, 1, "msg_cancel"),
            (1, 1, 0, 0, "msg_ok"),
            (1, 1, 1, 0, "msg_ok"),
            (2, 0, 0, 1, "msg_remote"),
            (2, 1, 0, 1, "msg_remote"),
            (3, 0, 0, 1, "msg_peer_cancel"),
            (3, 1, 0, 1, "msg_peer_cancel"),
        )
        for pending, delivered, cancelled, expect_a, expect_msg in cases:
            with self.subTest(pending=pending, delivered=delivered, cancelled=cancelled):
                cpu = self.cpu("")
                cpu.write("pending_ack", pending)
                cpu.write("delivery_possible", delivered)
                cpu.write("cancelled", cancelled)
                cpu.run("Sender.classify_send_failure")
                self.assertEqual(cpu.r[7], expect_a)
                self.assertEqual(cpu.pair(2), cpu.addr(expect_msg))


class TestClassicSendUIExecution(TestSendUIExecution):
    """The same sender inside BRZX.BIN's Classic send section."""

    NEXT = False
    DIR_CLOSES = [4]
    BAD_NAME = "BAD:.BIN"
    FOLDER = True
    OP_ID = 2

    def test_file_bar_and_global_percentage_keep_separate_counts(self):
        for sending, ink, chart in ((False, 4, 4), (True, 3, 3)):
            cpu = self.cpu("")
            if sending:
                cpu.run("UI.SendInit")
            cpu.run("UI.DrawEmptyBar")
            cpu.write("Wifi.queue_manifest_loaded", 1)
            cpu.write("Wifi.operation_state_total_bytes", 2048, 4)
            cpu.write("Wifi.total_size_lo", 1024, 4)
            cpu.write("UI.qmb_row", 8)
            cpu.write("UI.queue_last_mini_blocks", 255)
            for remaining, previous, filled, percent in (
                (1024, 0, 0, 0), (256, 512, 6, 62), (0, 1024, 9, 99)
            ):
                cpu.write("Wifi.xfer_rem_lo", remaining, 4)
                cpu.write("Wifi.session_bytes_lo", previous, 4)
                cpu.run("UI.QueueDrawMiniBarCached")
                cpu.run("UI.UpdateProgressBar")
                with self.subTest(sending=sending, filled=filled):
                    expected = [ink if i < 4 and sending else ink | 0x40 for i in range(filled)]
                    if filled < 9:
                        expected += [0x46] + [1] * (8 - filled)
                    self.assertEqual(cpu.mem[0x5910:0x5919], bytes(expected))
                    self.assertEqual(cpu.mem[0x5A60:0x5AA0], bytes([chart | 0x40]) * 30 + b"\x47" * 2
                                     + bytes([chart]) * 30 + b"\x47" * 2)
                    text = cpu.addr("UI.msg_status_percent")
                    self.assertEqual(bytes(cpu.mem[text:text + 7]), b" (%02d%%)\0" % percent)

    def test_classic_footer_arrows_follow_page_changes(self):
        cpu = self.cpu("")
        count = cpu.addr("UI.QUEUE_VISIBLE_FILES")
        row = cpu.addr("UI.QUEUE_INFO_ROW")
        cpu.write("Wifi.batch_total", 32)
        cpu.write("UI.queue_total_lines", 2 * count + 1)
        cpu.write("Wifi.queue_manifest_loaded", 0)
        cpu.mem[0x5800 + row * 32:0x5820 + row * 32] = bytes([0x43]) * 32
        for top in (0, count, 2 * count, 0):
            cpu.write("UI.queue_top_line", top)
            cpu.run("UI.QueueDrawPageInfo")
            base = cpu.addr("UI.SCROLL_BITMAP")
            for line in range(8):
                addr = base + line * 256
                left = [0, 0, 124, 56, 16, 0, 0, 0][line] if top < 2 * count else 0
                right = [0, 0, 64, 224, 496, 0, 0, 0][line] if top else 0
                self.assertEqual(cpu.mem[addr], left)
                self.assertEqual(int.from_bytes(cpu.mem[addr + 30:addr + 32], "big"), right)

    def test_dispatch_keeps_receive_options_and_selects_shared_send_ui(self):
        self.skipTest("Classic -send dispatch belongs to the loader")

    def test_one_baud_switch_and_one_connection_serve_the_batch(self):
        self.skipTest("Next UART baud switching")

    def test_initial_115200_probe_failure_resets_the_esp_once_then_retries(self):
        self.skipTest("Next ESP GPIO reset")

    def test_reply_polling_never_halts_keeps_the_frame_bound_and_latches_break(self):
        self.skipTest("Next UART error latch")

    def test_latin1_directory_opens_stored_names_and_sends_ascii_copies(self):
        # esxDOS 0.9.0 LFN=1 returns Latin-1 long names. Sending opens the stored
        # name and puts its ASCII copy on the wire; a folder keeps its case.
        cpu = self.cpu('pc 6144 "LFN"')
        names = ["\xd1and\xfa.txt", "PLAIN.TXT", "caf\xe9.txt", "Caf\xe9/Q?B"]
        self.tree(cpu, {"\xd1and\xfa.txt": b"1", "PLAIN.TXT": b"2", "caf\xe9.txt": b"3",
                        "Caf\xe9": {"Q?B": b"4"}}, "LFN")
        written = self.uart(cpu, list(cpu.esx_files.values()))
        cpu.hook("Display.showStatus")
        cpu.run("Sender.start", limit=3_000_000)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE", b"LFN/Nandu.txt", b"LFN/PLAIN.TXT", b"LFN/cafe.txt",
                          b"LFN/Cafe/q_b"])
        payloads = [frame[15 + frame[14]:-2] for frame in cpu.sent_frames[1:]]
        self.assertEqual(payloads, [cpu.esx_files["LFN/" + name] for name in names])
        self.assertEqual({path.rstrip(b"/") for path in cpu.esx_dir_opened},
                         {b"LFN", b"LFN/Caf\xe9"})
        self.assertEqual(cpu.esx_dir_cursors, {})  # every directory handle closed
        self.assertEqual(written.count(b"AT+CIPSTART="), 2)

    def test_wire_names_keep_only_the_sent_folders_name(self):
        wire = self.cpu("").addr("wire_buf")
        for mode, path, dir_len, expected in (
            (0, "GAMES/Zosya.tap", 6, "Zosya.tap"),
            (1, "GAMES/Zosya/A.TAP", 12, "Zosya/A.TAP"),
            (1, "GAMES\\Zosya/A.TAP", 12, "Zosya/A.TAP"),  # parsing ends it in '/'
            (1, "Zosya/A.TAP", 6, "Zosya/A.TAP"),
            (1, "/A.TAP", 1, "A.TAP"),                 # the root goes flat
            (1, ".hid/A.TAP", 5, "A.TAP"),             # so does a dot folder
            (1, "Caf\xe9/Q?B", 5, "Cafe/q_b"),        # only the leaf is lower-cased
            (1, "B" * 125 + "/x", 126, "B" * 125 + "/x"),
            (1, "BATCH/" + "n" * 121, 6, "BATCH/" + "n" * 121),
            (1, "B" * 126 + "/x", 127, None),
            (1, "BATCH/" + "n" * 122, 6, None),
        ):
            with self.subTest(path=path[:12], length=len(path)):
                cpu = self.cpu("")
                cpu.mem[wire:wire + 130] = b"\xa5" * 130
                stored = path.encode("latin1") + b"\0"
                base = cpu.addr("path_buf")
                cpu.mem[base:base + len(stored)] = stored
                cpu.write("dir_len", dir_len)
                cpu.write("path_len", len(stored) - 1)
                cpu.write("directory_mode", mode)
                cpu.run("Sender.set_wire_base")
                cpu.run("Sender.wire_leaf")
                self.assertEqual(cpu.mem[wire + 128], 0xA5)  # never past wire_buf
                if expected is None:
                    self.assertTrue(cpu.f & 1)
                    self.assertEqual(cpu.read("result_msg", 2), cpu.addr("msg_dir_name"))
                    continue
                self.assertFalse(cpu.f & 1)
                self.assertEqual(_asciiz(cpu, "wire_buf"), expected.encode())
                self.assertEqual(cpu.read("name_len"), len(expected))
                self.assertEqual(cpu.read("leaf_ptr", 2), wire)

    def test_a_name_too_long_with_its_folder_stops_before_the_network(self):
        cpu = self.cpu('pc 6144 "BATCH"')
        cpu.esx_directories.add("BATCH")
        cpu.esx_dir_entries = [(0, "ONE"), (0, "n" * 122)]
        cpu.esx_files = {"BATCH/" + name: b"" for _, name in cpu.esx_dir_entries}
        written = self.uart(cpu, [])
        cpu.hook("Display.showStatus")
        scratch_end, capture_end = self.unused_ram(cpu)
        cpu.run("Sender.start", limit=1_000_000)
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(written, b"")
        self.assertEqual(cpu.mem[scratch_end:capture_end],
                         b"\xa5" * (capture_end - scratch_end))

    CFG = "/BIN/BRZX.CFG"

    def send_with_saved_host(self, argument, files, cfg=None):
        """Run ClassicSend's LoadSendHost then SendStart, as BRZX.BIN does."""
        cpu = self.cpu(argument)
        cpu.esx_files = dict(files)
        if cfg is not None:
            cpu.esx_files[self.CFG] = cfg
        written = self.uart(cpu, list(files.values()))
        cpu.hook("Display.showStatus")
        cpu.hook("UI.WaitLastKey")
        cpu.run("UI.LoadSendHost")
        self.send_start(cpu, 3_000_000)
        return cpu, written

    def test_a_quoted_first_argument_reuses_the_saved_host(self):
        for cfg, connect in ((b"192.168.0.211 6147\r\n", b'"192.168.0.211",6147'),
                             (b"pc 7000", b'"PC",7000')):
            with self.subTest(cfg=cfg):
                cpu, written = self.send_with_saved_host('"ONE"', {"ONE": b"data"}, cfg)
                self.assertEqual(cpu.read("Sender.exit_code"), 0)
                self.assertIn(connect, written)
                self.assertEqual(cpu.esx_files[self.CFG], cfg)  # a saved host is not rewritten

    def test_single_unambiguous_source_reuses_the_saved_endpoint(self):
        for source in (".", "..", "*.tap", "file?.bin", "GAMES/ONE",
                       "./ONE", "../GAMES", "/GAMES", "GAMES\\ONE"):
            with self.subTest(source=source):
                cpu = self.cpu(source + "  ")
                cpu.esx_files = {self.CFG: b"pc.lan 7000"}
                cpu.run("UI.LoadSendHost")
                self.assertEqual(cpu.read("UI.host_typed"), 0)
                joined = bytes(cpu.mem[cpu.pair(2):]).split(b"\0", 1)[0]
                self.assertEqual(joined, b"pc.lan 7000 " + source.encode() + b"  ")

    def test_ambiguous_names_keep_the_typed_host_convention(self):
        for args in ("NAME", "1942", "pc *.tap", "-pc ONE"):
            with self.subTest(args=args):
                cpu = self.cpu(args)
                cpu.esx_files = {self.CFG: b"old-pc.lan 7000"}
                cpu.run("UI.LoadSendHost")
                self.assertEqual(cpu.read("UI.host_typed"), 1)
                self.assertEqual(cpu.esx_calls, [])
                self.assertEqual(cpu.pair(2), 0x6000)

    def test_interrupted_endpoint_promotion_recovers_only_a_missing_config(self):
        for error, expected in ((5, b'old-pc.lan 7000 "ONE"'), (8, b'"ONE"')):
            with self.subTest(error=error):
                cpu = self.cpu('"ONE"')
                cpu.esx_files = {"/BIN/BRZX.CFB": b"old-pc.lan 7000"}

                def unavailable(c):
                    c.r[7], c.f = error, c.f | 1

                cpu.hook("UI.open_host_cfg", unavailable)
                cpu.run("UI.LoadSendHost")
                joined = bytes(cpu.mem[cpu.pair(2):]).split(b"\0", 1)[0]
                self.assertEqual(joined, expected)

    def test_no_or_bad_saved_host_ends_in_usage_without_connecting(self):
        for cfg in (None, b"", b"\0pc 6144", b"bad:host 6144", b" 7000",
                    b"pc 0", b"pc 65536", b"pc 7000 extra", b"a" * 128,
                    b"a" * 127 + b" 65535x"):
            with self.subTest(cfg=cfg):
                cpu, written = self.send_with_saved_host('"My Folder"', {}, cfg)
                self.assertEqual(cpu.read("Sender.exit_code"), 1)
                self.assertNotIn(b"AT+CIPSTART=", written)
                self.assertEqual(cpu.read("result_msg", 2), cpu.addr("msg_usage"))

    def test_a_typed_host_is_saved_only_after_a_successful_send(self):
        for argument, receipt, saved in (('pc 7000 "ONE"', b"OK", b"PC 7000"),
                                         ('pc "ONE"', b"OK", b"PC 6144"),
                                         ('pc 7000 "ONE"', b"ER", None)):
            with self.subTest(argument=argument, receipt=receipt):
                cpu = self.cpu(argument)
                cpu.esx_files = {"ONE": b"data"}
                self.uart(cpu, b"data", receipt)
                cpu.hook("Display.showStatus")
                cpu.hook("UI.WaitLastKey")
                cpu.run("UI.LoadSendHost")
                self.send_start(cpu, 3_000_000)
                self.assertEqual(cpu.esx_files.get(self.CFG), saved)
                if saved is None:
                    continue
                again, written = self.send_with_saved_host('"ONE"', {"ONE": b"data"}, saved)
                self.assertEqual(again.read("Sender.exit_code"), 0)
                self.assertIn(b'"PC",' + saved[3:], written)  # hosts are kept upper-case

    def test_autosave_failures_preserve_the_previous_endpoint_after_a_successful_send(self):
        backup, pending = "/BIN/BRZX.CFB", "/BIN/BRZX.CFN"
        for failure in ({"esx_write_count": 2}, {"esx_write_error": True},
                        {"esx_close_error_at": 2},
                        {"esx_rename_fail": ((self.CFG, backup),)},
                        {"esx_rename_fail": ((pending, self.CFG),)},
                        {"esx_open_errors": {self.CFG: 8}}):
            with self.subTest(failure=failure):
                cpu = self.cpu('pc 7000 "ONE"')
                cpu.esx_files = {"ONE": b"data", self.CFG: b"old-pc.lan 7001"}
                for name, value in failure.items():
                    setattr(cpu, name, value)
                self.uart(cpu, b"data")
                cpu.hook("Display.showStatus")
                cpu.hook("UI.WaitLastKey")
                cpu.run("UI.LoadSendHost")
                self.send_start(cpu, 3_000_000)
                self.assertEqual(cpu.read("Sender.exit_code"), 0)
                self.assertEqual(cpu.esx_files[self.CFG], b"old-pc.lan 7001")

    def test_successful_autosave_clears_a_stale_endpoint_backup(self):
        cpu = self.cpu('pc 7000 "ONE"')
        cpu.esx_files = {"ONE": b"data", self.CFG: b"old-pc.lan 7001",
                         "/BIN/BRZX.CFB": b"older-pc.lan 7002"}
        self.uart(cpu, b"data")
        cpu.hook("Display.showStatus")
        cpu.hook("UI.WaitLastKey")
        cpu.run("UI.LoadSendHost")
        self.send_start(cpu, 3_000_000)
        self.assertEqual(cpu.read("Sender.exit_code"), 0)
        self.assertEqual(cpu.esx_files[self.CFG], b"PC 7000")
        self.assertNotIn("/BIN/BRZX.CFB", cpu.esx_files)
        self.assertNotIn("/BIN/BRZX.CFN", cpu.esx_files)

    def test_unconfirmed_failure_clears_classic_crc_cell_and_manifest_never_shows_ok_red(self):
        cpu = self.cpu("")
        cpu.write("Sender.exit_code", 1)
        cpu.write("Sender.delivery_possible", 1)
        cpu.write("Sender.pending_ack", 0)
        cpu.write("UI.font64_y", 6)
        events = []
        cpu.hook("Wifi.QueueMarkCurrentFail")
        cpu.hook("UI.QueuePrintCrcAtCol", lambda c: events.append(("print", c.pair(2))))
        cpu.hook("Display.showStatus")
        if self.NEXT:
            def far_hook(c):
                ret = c.pop()
                events.append(("far", c.mem[ret]))
                c.push(ret + 1)
            cpu.hook("L2.Far", far_hook)
        else:
            cpu.hook("UI.QueueClearCrcAtRow", lambda c: events.append(("clear", c.r[7])))
        cpu.pair(2, cpu.addr("Sender.msg_unknown"))
        cpu.run("UI.SendResult")
        if self.NEXT:
            self.assertEqual(events[0], ("far", cpu.addr("L2E_UNCERTAIN")))
        else:
            self.assertEqual(events[0], ("clear", 6))
        self.assertEqual(events[1], ("print", cpu.addr("UI.msg_send_unknown")))

        # send_manifest:.failed must accept confirmation (A=0 from classify_send_failure) instead of red OK.
        cpu = self.cpu("")

        def fake_confirm(c):
            c.pair(2, c.addr("Sender.msg_ok"))
            c.r[7] = 0
            c.f = 64

        cpu.hook("Sender.classify_send_failure", fake_confirm)
        cpu.run("Sender.send_manifest.failed")
        self.assertFalse(cpu.f & 1)

    def test_sender_start_clears_stale_cancelled_and_break_overrides_network_msg(self):
        cpu = self.cpu('pc 6144 "ONE"')
        cpu.write("Sender.cancelled", 1)
        cpu.esx_files = {"ONE": b"data"}
        self.uart(cpu, b"data")
        cpu.hook("Display.showStatus")
        cpu.hook("UI.WaitLastKey")
        self.send_start(cpu, 3_000_000)
        self.assertEqual(cpu.read("Sender.exit_code"), 0)

        cpu = self.cpu('pc 6144 "ONE"')
        cpu.write("Sender.network_message", cpu.addr("Sender.msg_esp"), 2)
        cpu.write("Sender.cancelled", 1)
        statuses = []
        cpu.hook("Display.showStatus", lambda c: statuses.append(bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
        cpu.run("Sender.send_network_error")
        self.assertEqual(cpu.read("Sender.exit_code"), 1)
        self.assertEqual(statuses[-1], b"Cancelled")

    def test_classic_send_progress_gates_bar_redraws_to_32_steps(self):
        cpu = self.cpu("")
        size = 128 << 10
        cpu.write("Sender.file_size", size, 4)
        cpu.write("Sender.send_len", 2048, 2)
        cpu.hook("UI.ResetTransferStats")
        cpu.hook("UI.QueuePaintSpeedEta")
        cpu.hook("UI.showStatusReceivingFile")
        cpu.run("UI.SendBegin")
        calls = []
        cpu.hook("UI.UpdateProgressBar", lambda c: calls.append("bar"))
        cpu.hook("UI.QueueDrawMiniBarCached", lambda c: calls.append("file"))
        cpu.hook("UI.MaybeUpdateTransferInfo", lambda c: calls.append("info"))
        start_ticks = cpu.read("Wifi.IM2_TICKS", 4)
        for sent in range(2048, size, 2048):
            tick = start_ticks + (sent // 2048) * 32
            cpu.write("Wifi.IM2_TICKS", tick, 4)
            cpu.write("Wifi.rx_burst", 11, 2)
            cpu.write("Sender.remaining", size - sent, 4)
            cpu.run("UI.SendProgress")
            self.assertEqual(cpu.read("Wifi.rx_burst", 2), 0)
            self.assertEqual(cpu.read("Wifi.rx_ticks", 4), (sent // 2048) * 11)
        self.assertEqual(calls.count("info"), 63)
        self.assertEqual(calls.count("bar"), 31)
        self.assertEqual(calls.count("file"), 31)

    def test_classic_transmit_block_counts_only_payload_uart_ticks_across_wrap(self):
        cpu = self.cpu("")
        cpu.frame = lambda: None
        size = 128 << 10
        cpu.write("Wifi.IM2_TICKS", 0, 4)
        cpu.write("Sender.file_size", size, 4)
        for sym in (
            "UI.ResetTransferStats", "UI.QueuePaintSpeedEta", "UI.showStatusReceivingFile",
            "UI.MaybeUpdateProgressBar", "UI.MaybeUpdateTransferInfo",
            "UI.ChartSample", "UI.UpdateProgressBar", "Wifi.QueueMarkCurrentOk",
        ):
            cpu.hook(sym)
        cpu.run("UI.SendBegin")

        # Case A: fold_crc=1 times only write_bytes across a 16-bit IM2_TICKS wrap.
        cpu.write("Wifi.IM2_TICKS", 0xFFFA, 4)
        cpu.write("Sender.fold_crc", 1)
        cpu.write("Sender.send_ptr", cpu.addr("Sender.tx_buffer"), 2)
        cpu.write("Sender.send_len", 2048, 2)

        def write_payload(c):
            c.write("Wifi.IM2_TICKS", (c.read("Wifi.IM2_TICKS", 4) + 11) & 0xFFFFFFFF, 4)
            c.f &= ~1

        cpu.hook("Sender.write_bytes", write_payload)
        cpu.run("Sender.transmit_block")
        self.assertFalse(cpu.f & 1)
        self.assertEqual(cpu.read("Wifi.rx_burst", 2), 11)

        # Non-UART ticks before SendProgress must not enter rx_ticks.
        cpu.write("Wifi.IM2_TICKS", (cpu.read("Wifi.IM2_TICKS", 4) + 25) & 0xFFFFFFFF, 4)
        cpu.write("Sender.remaining", size - 2048, 4)
        cpu.run("UI.SendProgress")
        self.assertEqual(cpu.read("Wifi.rx_burst", 2), 0)
        self.assertEqual(cpu.read("Wifi.rx_ticks", 4), 11)

        # Case B: fold_crc=0 (headers/CRC) never updates rx_burst or rx_ticks.
        cpu.write("Sender.fold_crc", 0)
        cpu.hook("Sender.write_bytes", lambda c: (
            c.write("Wifi.IM2_TICKS", (c.read("Wifi.IM2_TICKS", 4) + 15) & 0xFFFFFFFF, 4),
            setattr(c, "f", c.f & ~1),
        ))
        cpu.run("Sender.transmit_block")
        self.assertFalse(cpu.f & 1)
        self.assertEqual(cpu.read("Wifi.rx_burst", 2), 0)
        self.assertEqual(cpu.read("Wifi.rx_ticks", 4), 11)

        # Case C: AVG uses UART rx_ticks (9 KB/s) while TIME keeps wall-clock elapsed (16 s).
        cpu.write("Wifi.rx_ticks", 672, 4)
        cpu.write("Wifi.done_lo", size, 4)
        cpu.write("Wifi.rx_burst", 0, 2)
        cpu.write("Wifi.IM2_TICKS", 800, 4)
        cpu.write("Sender.exit_code", 0)
        cpu.run("UI.SendResult")
        cpu.run("UI.QueuePrepareCompletionStats")
        self.assertEqual(cpu.read("Wifi.operation_state_rx_ticks", 4), 672)
        self.assertEqual(cpu.read("Wifi.session_elapsed_sec", 4), 16)
        self.assertEqual(cpu.read("UI.completion_avg_kbs", 2), 9)


if __name__ == "__main__":
    unittest.main()
