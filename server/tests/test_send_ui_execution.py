"""Execute the unified sender and its ULA renderers on Next and Classic.

SD, UART and keypresses are modeled; these tests do not establish hardware
timing. The resident API deliberately uses IX rather than dot-command HL.
"""
import unittest
from collections import deque

import test_control_execution
from bridgezx.crc import crc16_ccitt_bytes
from bridgezx.names import format_spectrum_size
from bridgezx.protocol import count_remote_directories, validate_queue_manifest_payload
from test_sender_execution import SenderCpu, _asciiz
from test_shrink_ui import UiCpu


class NextSendCpu(SenderCpu, UiCpu):
    def __init__(self, next_uart=True):
        super().__init__(next_uart, embedded=True)
        self.lowest_sp = self.sp
        self.halts = 0

    def step(self):
        halted = self.mem[self.pc] == 0x76
        super().step()
        self.halts += int(halted)
        # Logical clock only: execute deadline/wrap behavior, not real timing.
        if halted or self.steps % 64 == 0:
            address = self.addr("Wifi.IM2_TICKS")
            ticks = int.from_bytes(self.mem[address:address + 3], "little")
            self.mem[address:address + 3] = ((ticks + 1) & 0xFFFFFF).to_bytes(3, "little")


class TestSendUIExecution(unittest.TestCase):
    NEXT = True
    DIR_CLOSES = [4]
    # esxDOS 0.9.0 shows unmappable long-name characters as '?', which Classic sends as '_'.
    BAD_NAME = "BAD?.BIN"
    # Both senders put the selected folder and its descendants on the wire.
    FOLDER = True
    # The manifest op_id names the sender for the computer's banner.
    OP_ID = 3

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

    def cpu(self, argument):
        cpu = NextSendCpu(self.NEXT)
        start, end = self.unused_ram(cpu)
        if self.NEXT:
            start = cpu.addr("Uart.CAP_BASE")  # the capture pages hold the sender buffers
        cpu.mem[start:end] = b"\xa5" * (end - start)
        text = argument.encode("latin1") + b"\0"
        cpu.mem[0x6000:0x6000 + len(text)] = text
        cpu.pair(2, 0x6000)
        # Existing 6px scroll-arrow glyphs run in the full emulator check;
        # this instruction harness executes the 4px queue renderer.
        cpu.hook("Display.putC")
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
             manifest_receipts=None, connect=None):
        files = data if isinstance(data, list) else [data]
        cpu.dials, cpu.dial_frames, cpu.late = 0, [], None
        incoming = deque()
        written = bytearray()
        command = bytearray()
        application = bytearray()
        block = bytearray()
        file_index, manifest_index, send_bytes = 0, 0, 0
        cpu.sent_frames = []

        def reply(value):
            if not value or value == b"BREAK":
                return
            incoming.extend(
                b"+IPD,2:" + value + b"+IPD,2:\r\n"
                if fragmented
                else b"+IPD,4:" + value + b"\r\n"
            )

        def complete_frames():
            nonlocal file_index, manifest_index
            while len(application) >= 15:
                self.assertEqual(application[:4], b"LAIN")
                size = int.from_bytes(application[4:8], "little")
                name_len = application[14]
                # A file (FT) ends with its CRC; a manifest (FN) carries it in the header.
                frame_len = 15 + name_len + size + 2 * (application[10:12] == b"FT")
                if len(application) < frame_len:
                    return
                frame = bytes(application[:frame_len])
                del application[:frame_len]
                cpu.sent_frames.append(frame)
                name = frame[15:15 + name_len]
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
                self.assertEqual(cpu.esx_closed, [3])
                self.assertEqual(cpu.printed, b"")  # no ROM text over the browser
                self.assertLess(cpu.sp - cpu.lowest_sp, cpu.addr("STACK_MIN_GAP"))
                expected = b"Transfer Completed" if receipt == b"OK" else b"Rejected" if receipt else b"Unconfirmed"
                self.assertTrue(statuses[-1].startswith(expected), statuses)
                if receipt == b"OK" and data and self.NEXT:  # Layer 2 chart end
                    chart = [a for entry, a in far if entry == cpu.addr("L2E_CHART_TO")]
                    self.assertEqual(chart[-1], 255)
                elif receipt == b"OK" and data:
                    self.assertEqual(cpu.mem[0x5A80:0x5AA0], bytes([0x03]) * 16 + bytes([0x43]) * 16)

    def test_final_block_defers_graphics_until_receipt(self):
        cpu = self.cpu("")
        cpu.write("remaining", 0, 4)
        cpu.hook("UI.UpdateProgressBar", lambda c: self.fail("drawing before final ACK"))
        cpu.run("UI.SendProgress")
        cpu.write("remaining", 2048, 4)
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
        self.assertEqual(written.count(b"AT+CIPSTART="), 1)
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
                cpu.hook("UI.WaitKey")
                self.send_start(cpu, 3_000_000)
                self.assertEqual(cpu.read("Sender.exit_code"), 1)
                frame_names = [frame[15:15 + frame[14]] for frame in cpu.sent_frames]
                self.assertEqual(frame_names, [b"BRXQUEUE"] + self.wire("BATCH", ["ONE", "TWO"]))
                self.assertEqual(cpu.esx_closed[-len(self.DIR_CLOSES):], self.DIR_CLOSES)
                self.assertEqual(cpu.esx_dir_cursors, {})
                self.assertEqual(written.count(b"AT+CIPSTART="), 1)
                self.assertEqual(written.count(b"AT+CIPCLOSE\r\n"), 1)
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
        self.assertEqual(cpu.dials, 4)
        self.assertLess(seen.index(b"Connecting..."), seen.index(self.WAITING))
        self.assertNotIn(self.PROMPT, seen)
        self.assertTrue(seen[-1].startswith(b"Transfer Completed"), seen)

    def test_a_late_refusal_is_waited_for_and_redialled(self):
        # Past the 500-frame read timeout, within the dial's 1500.
        cpu, seen = self.connect_run(
            lambda n, _: (800, b"ERROR\r\n") if n == 0 else b"OK\r\n")
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.dials, 2)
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
        self.assertEqual(written.count(b"AT+CIPCLOSE\r\n"), 1)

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
        self.assertEqual(written.count(b"AT+CIPSTART="), 1)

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
                 1310720, 1835008, 2097152, 2097152 * 999]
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
                self.assertEqual(written.count(b"AT+CIPSTART="), 1)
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
        cpu.hook("UI.WaitKey")
        rendered = []
        cpu.hook("UI.DrawWord2Or3_64", lambda c: rendered.append(c.pair(2)))
        self.send_start(cpu, 12_000_000)
        self.assertEqual(cpu.read("Sender.exit_code"), 1)
        self.assertEqual(cpu.read("Wifi.operation_state_processed", 2), 0)
        self.assertEqual(cpu.read("Wifi.session_bytes_lo", 4), 0)
        self.assertEqual(rendered[-3:], [0, 0, 0])
        self.assertEqual([frame[15:15 + frame[14]] for frame in cpu.sent_frames],
                         [b"BRXQUEUE", b"BRXQUEUE"])
        self.assertEqual(written.count(b"AT+CIPSTART="), 1)

    def test_invalid_or_oversize_entry_fails_before_network(self):
        for name, data in ((self.BAD_NAME, b""), ("HUGE", bytes(2097153))):
            with self.subTest(name=name):
                cpu = self.cpu('pc 6144 "BATCH"')
                cpu.esx_directories.add("BATCH")
                cpu.esx_dir_entries = [(0, "FIRST"), (0, name)]
                cpu.esx_files = {"BATCH/FIRST": b"ok", "BATCH/" + name: data}
                written = self.uart(cpu, [])
                cpu.hook("Display.showStatus")
                cpu.run("Sender.start", limit=1_000_000)
                self.assertEqual(cpu.r[7], 1)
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
        self.assertEqual(written.count(b"AT+CIPSTART="), 1)
        self.assertEqual(written.count(b"AT+CIPCLOSE\r\n"), 1)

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
                    self.assertEqual(written.count(b"AT+CIPSTART="), 1)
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


class TestClassicSendUIExecution(TestSendUIExecution):
    """The same sender inside BRZX.BIN's Classic send section."""

    NEXT = False
    DIR_CLOSES = [4]
    BAD_NAME = "BAD:.BIN"
    FOLDER = True
    OP_ID = 2

    def test_file_and_global_progress_keep_their_colours_and_separate_counts(self):
        for sending, ink in ((False, 4), (True, 3)):
            cpu = self.cpu("")
            if sending:
                cpu.run("UI.SendInit")
            cpu.run("UI.DrawEmptyBar")
            cpu.write("Wifi.queue_manifest_loaded", 1)
            cpu.write("Wifi.operation_state_total_bytes", 2048, 4)
            cpu.write("Wifi.total_size_lo", 1024, 4)
            cpu.write("UI.qmb_row", 8)
            cpu.write("UI.queue_last_mini_blocks", 255)
            for remaining, previous, file_cells, global_cells in (
                (1024, 0, 0, 0), (256, 512, 6, 20), (0, 1024, 9, 32)
            ):
                cpu.write("Wifi.xfer_rem_lo", remaining, 4)
                cpu.write("Wifi.session_bytes_lo", previous, 4)
                cpu.run("UI.QueueDrawMiniBarCached")
                cpu.run("UI.UpdateProgressBar")
                for address, width, filled in ((0x5910, 9, file_cells), (0x5A80, 32, global_cells)):
                    with self.subTest(sending=sending, width=width, filled=filled):
                        expected = [ink if i < width // 2 else ink | 0x40 for i in range(filled)]
                        if not sending and width == 9:
                            expected = [0x44] * filled
                        if filled < width:
                            expected += [0x46] + [1] * (width - filled - 1)
                        self.assertEqual(cpu.mem[address:address + width], bytes(expected))

    def test_bowl_message_wraps_and_applies_ink_to_its_ula_cell(self):
        cpu = self.cpu("")
        cpu.write("Display.coords", (6 << 8) | 63, 2)
        cpu.mem[0x6000:0x6008] = b"\x10\x02ZZ\rZ!\0"
        cpu.pair(2, 0x6000)
        cpu.run("Display.putStr")
        self.assertEqual(cpu.read("Display.coords", 2), (8 << 8) | 2)
        for row, col in ((6, 63), (7, 0), (8, 0)):
            self.assertEqual(cpu.mem[0x5800 + row * 32 + col // 2], 0x42)
            pixels = []
            for y in range(row * 8 + 1, row * 8 + 7):
                address = 0x4000 | (y & 0xC0) << 5 | (y & 7) << 8 | (y & 0x38) << 2 | col // 2
                pixels.append(cpu.mem[address] >> (0 if col & 1 else 4) & 15)
            self.assertEqual(pixels, [14, 2, 4, 8, 8, 14])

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
        self.assertEqual(written.count(b"AT+CIPSTART="), 1)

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
        cpu.hook("UI.WaitKey")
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
                cpu.hook("UI.WaitKey")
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
                cpu.hook("UI.WaitKey")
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
        cpu.hook("UI.WaitKey")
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
        cpu.hook("UI.WaitKey")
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


if __name__ == "__main__":
    unittest.main()
