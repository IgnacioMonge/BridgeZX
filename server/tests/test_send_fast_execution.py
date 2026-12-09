"""Execute the Next sender's 2 Mbaud switch, its refusal and a lost byte.

The ESP and the UART are modeled: no rate is proved here, nor that a real ESP
keeps every byte (see the NXSEND probe result in the changelog).
"""

import re
import unittest

import test_send_ui_execution as shared  # module import: its tests run once

DATA = bytes(range(251)) * 20  # 5020 bytes: two full blocks and a short one


class TestSendFastExecution(unittest.TestCase):
    NEXT = True
    uart = shared.TestSendUIExecution.uart

    def send(self, esp=None):
        """Send DATA as one file. esp(cpu, state) adjusts the scripted ESP."""
        cpu = shared.NextSendCpu()
        text = b'pc 6144 "ONE"\0'
        cpu.mem[0x6000 : 0x6000 + len(text)] = text
        cpu.pair(2, 0x6000)
        cpu.hook("Display.putC")
        cpu.esx_files = {"ONE": DATA}
        state = {"bursts": [], "resets": 0, "statuses": [], "silent": False}
        state["reads_at_send_ok"] = []
        state["written"] = self.uart(cpu, DATA)
        cpu.hook("Uart.formatBaud2000000")  # reads the video timing NextReg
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
        cpu.run("Sender.start", limit=6_000_000)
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
        self.assertEqual(sum(state["bursts"]), sum(len(f) for f in cpu.sent_frames))
        self.assertEqual(written.count(b"AT+UART_CUR=115200"), 1)
        self.assertEqual(cpu.read("Wifi.fast_baud_active"), 0)
        self.assertEqual(state["resets"], 0)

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


if __name__ == "__main__":
    unittest.main()
