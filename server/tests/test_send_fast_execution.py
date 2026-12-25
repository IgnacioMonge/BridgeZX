"""Execute the Next sender's 2 Mbaud switch, its refusal and a lost byte.

The ESP and the UART are modeled: no rate is proved here, nor that a real ESP
keeps every byte (see the NXSEND probe result in the changelog).
"""

import re
import unittest

import test_send_ui_execution as shared  # module import: its tests run once
from bridgezx.crc import crc16_ccitt_bytes
from bridgezx.protocol import unmask_received

DATA = bytes(range(251)) * 20  # 5020 bytes: two full blocks and a short one


class TestSendFastExecution(unittest.TestCase):
    NEXT = True
    uart = shared.TestSendUIExecution.uart

    def send(self, esp=None, data=DATA, manifest=b"OK"):
        """Send data as one file. esp(cpu, state) adjusts the scripted ESP."""
        cpu = shared.NextSendCpu()
        text = b'pc 6144 "ONE"\0'
        cpu.mem[0x6000 : 0x6000 + len(text)] = text
        cpu.pair(2, 0x6000)
        cpu.esx_files = {"ONE": data}
        state = {"bursts": [], "resets": 0, "statuses": [], "silent": False}
        state["reads_at_send_ok"] = []
        state["written"] = self.uart(cpu, data, manifest_receipts=[manifest])
        scripted = cpu.hooks[cpu.addr("Uart.write")]
        read = cpu.hooks[cpu.addr("Uart.uartRead")]

        def traced_read(c):
            read(c)
            if c.f & 1 and c.r[7] == ord("S"):  # only SEND OK has one
                state["reads_at_send_ok"].append(c.esx_calls.count(0x9D))

        def write(c):
            # A silent ESP takes bytes and answers nothing until it is reset.
            scripted(c)
            if state["silent"]:
                c.uart_incoming.clear()

        def hard_reset(c):
            state["resets"] += 1
            state["silent"] = False
            c.uart_incoming.clear()
            c.write("Wifi.fast_baud_active", 0)
            c.f = 0

        def status(c):
            state["statuses"].append(bytes(c.mem[c.pair(2) :]).split(b"\0", 1)[0])

        cpu.hook("Uart.write", write)
        cpu.hook("Uart.uartRead", traced_read)
        cpu.hook("Wifi.Wifi_HardReset115200", hard_reset)
        cpu.hook("Display.showStatus", status)
        if esp:
            esp(cpu, state)
        far = shared.TestSendUIExecution.far_calls(cpu)
        cpu.run("Sender.start", limit=6_000_000)
        # The chart starts once: its first speed sets the scale at any baud.
        self.assertLessEqual([entry for entry, _ in far].count(cpu.addr("L2E_CHART_INIT")), 1)
        # Only AT+CIPSEND has carried long sends on a real Next.
        self.assertNotIn(b"AT+CIPSENDBUF=", state["written"])
        sizes = re.findall(rb"AT\+CIPSEND=(\d+)\r\n", bytes(state["written"]))
        state["bursts"] = [int(size) for size in sizes]
        return cpu, state

    def test_fast_rate_sends_whole_blocks_and_returns_to_115200(self):
        cpu, state = self.send()
        written = state["written"]
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.sent_frames[-1][-len(DATA) - 2 : -2], DATA)  # its CRC follows
        self.assertLess(written.index(b"AT+UART_CUR=2"), written.index(b"AT+CIPSTART="))
        self.assertEqual(state["bursts"].count(2048), 2)
        # Each block's successor, then the end-of-file check, is read from the
        # card before the ESP's SEND OK for it is collected; the CRC reads none.
        self.assertEqual(state["reads_at_send_ok"][-4:], [2, 3, 4, 4])
        self.assertEqual(cpu.probed, 1)
        self.assertEqual(sum(state["bursts"]), 19 + sum(len(f) for f in cpu.sent_frames))
        self.assertEqual(written.count(b"AT+UART_CUR=115200"), 1)
        self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)
        self.assertEqual(state["resets"], 0)

    def test_a_computer_that_takes_the_mask_gets_whole_blocks_without_ff_runs(self):
        image = b"\xff" * 4096 + bytes(range(256)) * 3 + b"\0" * 700 + b"\xff"
        for data in (image, DATA, b"\xff", b""):
            with self.subTest(size=len(data)):
                lengths = []

                def esp(cpu, state):
                    write_block = cpu.hooks[cpu.addr("Uart.writeBlock")]
                    cpu.hook("Uart.writeBlock", lambda c: (lengths.append(c.pair(0)), write_block(c)))

                cpu, state = self.send(esp, data, manifest=b"OX")
                self.assertEqual(cpu.r[7], 0)
                queue, frame = cpu.sent_frames
                self.assertEqual(int.from_bytes(queue[15 + 8 + 18 :][:8], "little"), 0x103)
                self.assertEqual(frame[10:12], b"FX")
                wire = frame[18:-2]
                self.assertEqual(len(wire), len(data))
                self.assertEqual(unmask_received(wire, 0), data)
                self.assertEqual(int.from_bytes(frame[-2:], "little"), crc16_ccitt_bytes(wire))
                self.assertNotIn(b"\xff" * 4, wire)
                self.assertNotIn(64, lengths)  # no bursts
                self.assertEqual(state["bursts"].count(2048), len(data) // 2048)

    def test_a_short_read_fails_instead_of_shifting_the_mask(self):
        def esp(cpu, state):
            limits = [100]

            def read_chunk(c):
                count = min(c.pair(0), limits.pop() if limits else 2048)
                chunk = c.esx_file[c.esx_pos : c.esx_pos + count]
                start = c.addr("Sender.tx_buffer")
                c.mem[start : start + len(chunk)] = chunk
                c.esx_pos += len(chunk)
                c.pair(0, len(chunk))
                c.f = 0

            cpu.hook("Sender.read_chunk", read_chunk)

        cpu, state = self.send(esp, manifest=b"OX")
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(len(cpu.sent_frames), 1)  # the manifest alone arrived whole

    def test_blocks_of_ff_go_in_bursts_and_their_last_byte_alone(self):
        ff, text = b"\xff", bytes(range(1, 252)) * 9
        cases = {
            "full, plain, short": (ff * 2048 + text[:2048] + ff * 700, [2048, 700]),
            "one byte over a burst": (text[:2048] + ff * 194, [194]),
            # The run is still in the buffer behind the 99 bytes read over it.
            "a run of 160": (text[:900] + ff * 160 + text[:988] + text[:99], [2048, 99]),
            "a few": (text[:1000] + ff * 60 + text[:988], []),
            "only the last byte": (text[:2047] + ff + text[:98] + ff, [2048, 99]),
        }
        for name, (data, paced) in cases.items():
            with self.subTest(name):
                lengths = []

                def esp(cpu, state):
                    write_block = cpu.hooks[cpu.addr("Uart.writeBlock")]

                    def traced(c):
                        lengths.append(c.pair(0))
                        write_block(c)

                    cpu.hook("Uart.writeBlock", traced)
                    cpu.hook("Uart.waitTxIdle", lambda c: lengths.append("idle"))

                cpu, state = self.send(esp, data)
                self.assertEqual(cpu.r[7], 0)
                frame = cpu.sent_frames[-1]
                self.assertEqual(frame[-len(data) - 2 : -2], data)
                self.assertEqual(int.from_bytes(frame[-2:], "little"), crc16_ccitt_bytes(data))
                expected = []
                for size in paced:
                    bursts = (size - 2) // 64
                    expected += [64] * bursts + [size - 1 - 64 * bursts, "idle", 1]
                # Behind the file header, before the CRC and the return to 115200.
                first = lengths.index(expected[0]) if expected else 0
                self.assertEqual(lengths[first : first + len(expected)], expected)
                self.assertEqual(lengths.count(64), expected.count(64))

    def test_refused_fast_rate_resets_once_and_sends_whole_blocks_at_115200(self):
        def esp(cpu, state):
            # The ESP takes the command but never answers at the new rate.
            write = cpu.hooks[cpu.addr("Uart.write")]

            def refuse(c):
                if state["written"].endswith(b"AT+UART_CUR=2"):
                    state["silent"] = True
                write(c)

            cpu.hook("Uart.write", refuse)

        cpu, state = self.send(esp)
        written = state["written"]
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(state["resets"], 1)
        self.assertIn(b"Resetting ESP...", state["statuses"])
        self.assertEqual(written.count(b"AT+UART_CUR="), 1)  # no retry, nothing to undo
        self.assertIn(b'AT+CIPSTART="TCP","PC",6144', written)
        self.assertEqual(max(state["bursts"]), 2048)
        self.assertEqual(
            [frame[15 : 15 + frame[14]] for frame in cpu.sent_frames],
            [b"BRXQUEUE", b"ONE"],
        )
        self.assertEqual(cpu.sent_frames[-1][-len(DATA) - 2 : -2], DATA)  # its CRC follows

    def old_esp(self, board, events):
        """An ESP-AT without passive receive in a Next whose NextReg #0F is board."""

        def esp(cpu, state):
            write = cpu.hooks[cpu.addr("Uart.write")]
            write_block = cpu.hooks[cpu.addr("Uart.writeBlock")]
            unknown = (b"AT+CIPRECVMODE?\r\n", b"AT+CIPRECVMODE=0\r\n")
            read_port, write_port = cpu._keyboard_in, cpu._other_out
            selected = [0]

            def old(c):
                write(c)
                if state["written"].endswith(unknown):
                    c.uart_incoming.clear()
                    c.uart_incoming.extend(b"\r\nERROR\r\n")

            def output(port, value):
                if port == 0x163B:
                    events.append(("frame", value))
                if port == 0x243B:
                    selected[0] = value
                write_port(port, value)

            cpu.hook("Uart.write", old)
            cpu.hook("Uart.writeBlock", lambda c: (events.append(c.pair(0)), write_block(c)))
            cpu.hook("Uart.waitTxIdle", lambda c: events.append(("idle", len(state["written"]))))
            for rate in (115200, 230400, 2000000):
                cpu.hook(f"Uart.setBaud{rate}", lambda c, rate=rate: events.append(("baud", rate)))
            cpu.input = lambda port: (
                board if port == 0x253B and selected[0] == 0x0F else read_port(port))
            cpu.output = output

        return esp

    def test_an_old_esp_without_passive_receive_sends_at_230400_before_the_ks2(self):
        for board in (0, 1):
            with self.subTest(board=board):
                events = []
                cpu, state = self.send(self.old_esp(board, events))
                self.delivered(cpu)
                setup = [e for e in events if isinstance(e, tuple) and e[0] != "idle"]
                self.assertEqual(setup, [("baud", 230400), ("baud", 115200)])
                self.assertEqual(
                    re.findall(rb"UART_CUR=(\S+)", state["written"]),
                    [b"230400,8,1,0,0", b"115200,8,1,0,0"],
                )
                self.assertEqual((state["resets"], cpu.read("Wifi.fast_baud_active")), (0, 0))
                self.assertEqual(max(state["bursts"]), 2048)

    def test_an_old_esp_on_a_ks2_or_ks3_sets_the_pace_at_2_mbaud(self):
        ones = b"\xff" * 2048 + DATA[:2048] + b"\xff"
        for board, data, manifest in (
            (2, DATA, b"OX"), (3, ones, b"OX"), (2, ones, b"OK"), (3, b"\xff", b"OX"),
        ):
            with self.subTest(board=board, size=len(data), manifest=manifest):
                events = []
                cpu, state = self.send(self.old_esp(board, events), data, manifest)
                written = bytes(state["written"])
                self.assertEqual(cpu.r[7], 0)
                wire = cpu.sent_frames[-1][-len(data) - 2 : -2]
                self.assertEqual(unmask_received(wire, 0) if manifest == b"OX" else wire, data)
                rates = re.findall(rb"UART_CUR=(\d+),8,1,0,(\d)\r", written)
                self.assertEqual([flow for _, flow in rates], [b"1", b"0"])
                self.assertAlmostEqual(int(rates[0][0]), 2000000, delta=80000)
                # This UART obeys the RTS from the switch on; no bursts of 64.
                setup = [e for e in events if isinstance(e, tuple) and e[0] != "idle"]
                self.assertEqual(
                    setup, [("baud", 2000000), ("frame", 0x38), ("baud", 115200)])
                self.assertNotIn(64, events)
                self.assertEqual(cpu.mem[cpu.addr("Uart.uart_write_full") + 3], 0x80)
                # The line rests before the last byte of every block.
                rests = {at for name, at in (e for e in events if isinstance(e, tuple))
                         if name == "idle"}
                blocks = list(re.finditer(rb"AT\+CIPSEND=(\d+)\r\n", written))
                self.assertGreater(len(blocks), 2)
                for block in blocks:
                    self.assertIn(block.end() + int(block[1]) - 1, rests)
                self.assertEqual((state["resets"], cpu.read("Wifi.fast_baud_active")), (0, 0))

    def test_silence_to_the_firmware_question_or_at_the_new_rate_resets_once(self):
        for question, board, rate in ((True, 2, None), (False, 1, b"230400"), (False, 2, b"2000000")):
            with self.subTest(question=question, board=board):
                def esp(cpu, state):
                    self.old_esp(board, [])(cpu, state)
                    write = cpu.hooks[cpu.addr("Uart.write")]

                    def mute(c):
                        ask = b"AT+CIPRECVMODE?" if question else b"AT+UART_CUR=2"
                        if state["written"].endswith(ask) and not state["resets"]:
                            state["silent"] = True
                        write(c)
                        if state["silent"]:
                            c.uart_incoming.clear()

                    cpu.hook("Uart.write", mute)

                cpu, state = self.send(esp)
                self.delivered(cpu)
                self.assertEqual(state["resets"], 1)
                self.assertEqual(
                    re.findall(rb"UART_CUR=(\d+)", state["written"]),
                    [] if question else [rate],
                )
                self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)

    def test_break_while_the_new_rate_is_checked_returns_the_esp_to_115200(self):
        def esp(cpu, state):
            self.old_esp(2, [])(cpu, state)
            write = cpu.hooks[cpu.addr("Uart.write")]

            def broken(c):
                write(c)
                if re.search(rb"UART_CUR=2\d+,8,1,0,1\r\nAT\r\n$", bytes(state["written"][-40:])):
                    c.uart_incoming.clear()  # no answer, and BREAK during the wait
                    c.uart_incoming.extend(b"\r\nERROR\r\n")
                    c.write("cancelled", 1)

            cpu.hook("Uart.write", broken)

        cpu, state = self.send(esp)
        self.assertEqual(cpu.r[7], 1)
        self.assertEqual(cpu.sent_frames, [])
        self.assertTrue(state["resets"] or b"UART_CUR=115200" in state["written"])
        self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)

    def delivered(self, cpu):
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(
            [frame[15 : 15 + frame[14]] for frame in cpu.sent_frames],
            [b"BRXQUEUE", b"ONE"],
        )
        self.assertEqual(cpu.sent_frames[-1][-len(DATA) - 2 : -2], DATA)

    def test_a_byte_lost_by_the_esp_fails_the_file_and_resets_to_115200(self):
        def esp(cpu, state):
            write = cpu.hooks[cpu.addr("Uart.write")]
            head = b"AT+CIPSEND=2048\r\n"

            def lossy(c):
                # Drop the last byte of the first 2048-byte block.
                written = state["written"]
                if "lost" not in state and written.count(head) == 1:
                    if len(written) - written.index(head) - len(head) == 2047:
                        state["lost"] = state["silent"] = True
                        return
                write(c)

            cpu.hook("Uart.write", lossy)

        cpu, state = self.send(esp)
        self.assertIn("lost", state)
        self.assertEqual(cpu.r[7], 1)
        self.assertTrue(
            state["statuses"][-1].startswith(b"Send failed"), state["statuses"]
        )
        self.assertEqual(cpu.read("pending_ack"), 0)
        self.assertEqual(len(cpu.sent_frames), 1)  # the manifest only
        self.assertEqual(state["resets"], 1)  # the ESP still waited for payload
        self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)

    def test_failed_enable_fast_clears_rts_esp_flow_flag(self):
        # Z80-06: if 2 Mbaud switch fails after setting RTS esp_flow on KS2, fallback
        # at 115200 must clear esp_flow bit 0 instead of keeping RTS-split framing.
        events = []
        base = self.old_esp(2, events)

        def esp(cpu, state):
            base(cpu, state)
            write = cpu.hooks[cpu.addr("Uart.write")]

            def refuse(c):
                if state["written"].endswith(b"AT+UART_CUR=2"):
                    state["silent"] = True
                write(c)

            cpu.hook("Uart.write", refuse)

        cpu, state = self.send(esp)
        self.assertEqual(cpu.r[7], 0)
        self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)
        self.assertEqual(cpu.read("Sender.esp_flow") & 1, 0)
        self.assertEqual(state["resets"], 1)
        self.assertEqual(max(state["bursts"]), 2048)
        self.assertIn(18, events)  # whole 18-byte LAIN header, not 17+1 RTS split
        self.assertNotIn(17, events)


if __name__ == "__main__":
    unittest.main()
