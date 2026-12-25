"""Run the Classic BridgeZX payload against UartZX's one-byte UART model."""

import binascii
import re
import sys
import unittest
from itertools import cycle
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER.parent / "vendor/UartZX/tests"))
from harness import Driver
from test_divmmc import ZxUnoUart


class ReplyUart(ZxUnoUart):
    command = b"AT+CIPSEND=3,4\r\n"
    prompt = b">"

    def __init__(self):
        super().__init__()
        self.status_reads = 0
        self.last_byte_polls = 0
        self.tail_busy = 2000
        self.payload_busy = 0
        self.on_tail = None
        self.rx_while_busy = []

    def inp(self, port):
        if port == 0xFD3B and self.reg == 0xC7:
            self.status_reads += 1
            if self.sent == self.command + b"OK\r":
                self.last_byte_polls += 1
                if self.last_byte_polls == 2:
                    self.feed(b"\x00\xa5")
        value = super().inp(port)
        if port == 0xFD3B and self.reg == 0xC6 and self.clock() < self.busy_until:
            self.rx_while_busy.append(value)
        return value

    def out(self, port, value):
        super().out(port, value)
        if port == 0xFD3B and self.reg == 0xC6:
            if self.sent == self.command:
                self.feed(self.prompt)
            elif self.payload_busy and len(self.sent) > len(self.command):
                self.busy_until = self.clock() + self.payload_busy
            elif self.sent == self.command + b"OK\r":
                # Keep the final LF waiting long enough for both RX bytes.
                self.busy_until = self.clock() + self.tail_busy
                if self.on_tail:
                    self.on_tail()


class ClassicReply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = SERVER / "build"
        binary = build / "brzx.bin"
        sym_path = build / "brzx-audit.sym"
        if not binary.exists() or not sym_path.exists():
            raise unittest.SkipTest("Build Classic server first: make -C server brzx")
        inputs = (
            list(SERVER.glob("modules/*.asm"))
            + [
                SERVER / name
                for name in (
                    "dot.asm", "boot.asm", "brzx_loader.asm", "next_send_host.asm",
                    "payload_layout.inc", "sender_core.inc", "send_endpoint.inc",
                    "font64_bowl.inc", "send_selection.inc", "send_host_store.inc",
                    "dzx0_v2.inc", "crc16_fast.inc", "banner_logo.inc",
                    "drivers/divmmc.asm", "pack_container.py", "zx0.py",
                )
            ]
            + [SERVER.parent / "client/bridgezx/versions.py"]
            + list((SERVER.parent / "vendor/UartZX/src").glob("divmmc_*.inc"))
            + [SERVER.parent / "vendor/UartZX/examples/divmmc_duplex_shared.inc"]
        )
        newest = max(p.stat().st_mtime for p in inputs if p.exists())
        if newest > min(binary.stat().st_mtime, sym_path.stat().st_mtime):
            raise AssertionError("Stale Classic server binary: run make -C server brzx")
        symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9a-fA-F]+)$",
                sym_path.read_text(),
                re.M,
            )
        }
        raw = binary.read_bytes()
        if str(SERVER) not in sys.path:
            sys.path.insert(0, str(SERVER))
        from pack_container import materialize_ram_image
        cls.linked = (
            {symbols["PAYLOAD_ADDR"]: materialize_ram_image(raw, mode="recv")},
            symbols,
        )
        cls.linked_send = (
            {symbols["PAYLOAD_ADDR"]: materialize_ram_image(raw, mode="send")},
            symbols,
        )

    def setUp(self):
        self.uart = ReplyUart()
        self.driver = Driver((), self.uart, linked=self.linked)

    def tearDown(self):
        self.assertEqual(self.uart.errors, [])

    def run_file_tx(self, uart, payload):
        d = Driver((), uart, linked=self.linked_send)
        d.call("Wifi.CrcInitTable")
        start = d.symbols["Sender.tx_buffer"]
        d.m.set_memory_block(start, payload)
        d.m.set_memory_block(d.symbols["Sender.crc_work"], b"\xff\xff")
        d.m.memory[d.symbols["Sender.fold_crc"]] = 1
        ticks = d.call("Sender.write_bytes", hl=start, bc=len(payload))
        self.assertEqual(d.m.hl, start + len(uart.sent))
        self.assertEqual(uart.errors, [])
        return d, ticks

    def test_break_owns_the_four_bytes_even_with_a_delayed_prompt(self):
        for entry, reply, expected in (
            ("sendCancel", b"x" * 1536 + b"\r\nOK\r\n>", b"CA\r\n"),
            ("sendCancel", b"\r\nOK\r\n>", b"CA\r\n"),
            ("sendCancel", b"ERROR\r\n", b""),
            ("sendAck", b"x" * 1536 + b"\r\nOK\r\n>", b""),
        ):
            with self.subTest(entry=entry, response=reply[:8]):
                uart = ReplyUart()
                uart.prompt = reply
                d = Driver((), uart, linked=self.linked)
                d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
                d.call("Wifi." + entry)
                self.assertEqual(uart.sent, uart.command + expected)
                self.assertEqual(d.carry, not expected)
                if expected:
                    self.assertFalse(uart.queue)  # consumed the delayed prompt
                self.assertEqual(uart.errors, [])

    def test_file_tx_handles_early_and_late_ready_edges_with_rx_held(self):
        class FileUart(ZxUnoUart):
            def out(self, port, value):
                super().out(port, value)
                if port == 0xFD3B and self.reg == 0xC6:
                    self.busy_until = self.clock() + self.slot

        payload = bytes(i % 251 for i in range(2048))
        # A shorter fifth poll must not miss the sixth and seventh ready edges.
        for slot, limit in (
            (308, 360), (312, 360), (313, 360), (342, 393), (346, 393), (382, 443),
        ):
            with self.subTest(slot=slot):
                uart = FileUart()
                uart.slot = slot
                uart.feed(b" ")
                d, ticks = self.run_file_tx(uart, payload)
                self.assertEqual((d.carry, uart.sent), (False, payload))
                self.assertEqual(uart.waiting, 32)
                self.assertEqual(d.word("Sender.crc_work"), binascii.crc_hqx(payload, 0xFFFF))
                self.assertLessEqual(ticks, limit * len(payload))

    def test_file_tx_last_poll_and_no_partial_crc_on_timeout(self):
        class StalledUart(ZxUnoUart):
            polls = 0

            def inp(self, port):
                status = super().inp(port)
                if port == 0xFD3B and self.reg == 0xC7 and self.sent:
                    self.polls += 1
                    if self.polls <= self.busy_polls:
                        status |= 0x40
                return status

        for busy_polls, timeout in ((1535, False), (1536, True)):
            with self.subTest(busy_polls=busy_polls):
                uart = StalledUart()
                uart.busy_polls = busy_polls
                d, _ = self.run_file_tx(uart, b"AB")
                self.assertEqual(uart.polls, 1536)
                self.assertEqual((d.carry, d.byte("Uart.uart_tx_failed")), (timeout, int(timeout)))
                self.assertEqual(uart.sent, b"A" if timeout else b"AB")
                crc = 0xFFFF if timeout else binascii.crc_hqx(b"AB", 0xFFFF)
                self.assertEqual(d.word("Sender.crc_work"), crc)

    def test_file_rx_paces_status_and_preserves_count_crc_and_next_byte(self):
        class FileUart(ZxUnoUart):
            def inp(self, port):
                value = super().inp(port)
                if port == 0xFD3B and self.reg == 0xC6:
                    self.next_at = self.clock() + next(self.slots)
                return value

        payload = bytes(range(256)) * 8
        # A late byte must not shift the next +312 T poll earlier.
        for slots, limit in (
            ((308,), 345), ((312,), 345), ((313,), 383), ((342,), 383),
            ((346,), 415), ((313, 312, 312, 312), 355), ((650,), None),
        ):
            with self.subTest(slots=slots):
                uart = FileUart()
                uart.slots = cycle(slots)
                d = Driver((), uart, linked=self.linked)
                d.call("Wifi.CrcInitTable")
                mem, sym = d.m.memory, d.symbols
                # Stop after the provisional CRC decision, before consumeChunk.
                mem[sym["Wifi.recv_no_ui.recv_crc_ready"]] = 0xC9
                mem[sym["Wifi.hdr_phase"]] = 4
                mem[sym["Wifi.xfer_poll_divider"]] = 1
                mem[sym["Uart._is_recv"]] = 1
                mem[sym["Uart._rx_byte"]] = payload[0]
                d.m.set_memory_block(sym["Wifi.raw_pending"], (37).to_bytes(2, "little"))
                d.m.set_memory_block(sym["Wifi.xfer_rem_lo"], len(payload).to_bytes(2, "little"))
                d.m.set_memory_block(sym["Wifi.crc_cur"], b"\xff\xff")
                uart.feed(payload[1:] + b"+")
                ticks = d.call("Wifi.recv_no_ui.readChunk", hl=len(payload))
                start = sym["buffer"] + 37
                self.assertEqual(bytes(mem[start:start + len(payload)]), payload)
                self.assertEqual(d.m.bc, len(payload))
                self.assertEqual(d.word("Wifi.crc_cur"), binascii.crc_hqx(payload, 0xffff))
                self.assertEqual(d.byte("Uart._is_recv"), 0)
                self.assertEqual(bytes(uart.queue), b"+")
                self.assertEqual(uart.errors, [])
                if limit is not None:
                    self.assertLess(ticks, limit * len(payload))

    def test_rx_during_last_ack_byte(self):
        d = self.driver
        d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
        d.call("Wifi.sendAck")
        self.assertFalse(d.carry)
        self.assertEqual(self.uart.sent, self.uart.command + b"OK\r\n")
        self.assertIn(0, self.uart.rx_while_busy)
        # No later write can mask a missed RX poll during the final byte.
        self.assertEqual(d.byte("Uart._is_recv"), 1)
        self.assertEqual(self.uart.waiting, 0xA5)
        for entry in ("Uart.uartReady", "Uart.uartReady", "Uart.uartRead"):
            d.call(entry)
            self.assertEqual((d.carry, d.m.a), (True, 0))
            self.assertEqual(self.uart.waiting, 0xA5)
        d.call("Uart.uartRead")
        self.assertEqual((d.carry, d.m.a), (True, 0xA5))
        d.call("Uart.uartRead")
        self.assertFalse(d.carry)

    def test_ack_resumes_only_the_pending_lf_through_busy_windows(self):
        d = self.driver
        d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
        self.uart.tail_busy = 12000
        d.call("Wifi.sendAck", de=0x789A)
        self.assertFalse(d.carry)
        self.assertGreater(self.uart.last_byte_polls, 32)
        self.assertEqual(self.uart.sent, self.uart.command + b"OK\r\n")
        self.assertEqual((d.m.de, d.m.b), (0x789A, 0))
        self.assertEqual(d.m.hl, d.symbols["Wifi.ack_payload"] + 4)
        self.assertEqual(d.byte("Uart._is_recv"), 1)
        for expected in (0, 0xA5):
            d.call("Uart.uartRead")
            self.assertEqual((d.carry, d.m.a), (True, expected))

    def test_busy_budget_is_per_pending_byte(self):
        d = self.driver
        d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
        self.uart.payload_busy = 100_000
        d.call("Wifi.sendAck")
        self.assertFalse(d.carry)
        self.assertGreater(self.uart.status_reads, 1024)
        self.assertEqual(self.uart.sent, self.uart.command + b"OK\r\n")

    def test_frozen_clock_still_bounds_busy_with_cached_rx(self):
        d = self.driver
        self.uart.feed(b"xy")
        d.call("Uart.uartReady")
        self.uart.busy_until = 1_000_000
        start = d.symbols["Wifi.ack_payload"]
        polls = self.uart.status_reads
        d.call("Wifi.espSendReply", hl=start, b=4, de=0x789A)
        self.assertTrue(d.carry)
        self.assertEqual(self.uart.status_reads - polls, 1024)
        self.assertEqual((d.m.hl, d.m.b, d.m.de), (start, 4, 0x789A))
        self.assertEqual(self.uart.sent, b"")
        self.assertEqual(self.uart.waiting, ord("y"))
        d.call("Uart.uartRead")
        self.assertEqual((d.carry, d.m.a), (True, ord("x")))

    def test_ack_expiry_preserves_cache_and_unsent_suffix(self):
        d = self.driver
        d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
        d.m.memory[d.symbols["Wifi.IM2_TICKS"]] = 211
        self.uart.tail_busy = 1_000_000
        def expire():
            d.m.memory[d.symbols["Wifi.IM2_TICKS"]] = (211 + d.symbols["Wifi.XFER_TIMEOUT_TICKS"]) & 255
        self.uart.on_tail = expire
        d.call("Wifi.sendAck")
        self.assertTrue(d.carry)
        self.assertLessEqual(self.uart.last_byte_polls, 16)
        self.assertEqual(self.uart.sent, self.uart.command + b"OK\r")
        self.assertEqual((d.m.hl, d.m.b), (d.symbols["Wifi.ack_payload"] + 3, 1))
        self.assertEqual(d.byte("Uart._is_recv"), 1)
        d.call("Uart.uartRead")
        self.assertEqual((d.carry, d.m.a), (True, 0))

    def test_cache_precedes_hardware_and_both_cursors_survive_busy(self):
        d = self.driver
        tx, rx = 0xC100, 0xC200
        d.m.set_memory_block(tx, b"abcd")
        d.m.set_memory_block(rx, b"....")
        self.uart.feed(b"\x00XY")
        d.call("Uart.uartReady")
        self.uart.busy_until = 1_000_000
        d.call("Uart.duplexSend", hl=tx, b=4, de=rx, c=2)
        self.assertTrue(d.carry)
        self.assertEqual((d.m.hl, d.m.b, d.m.de, d.m.c), (tx, 4, rx + 2, 0))
        self.assertEqual(bytes(d.m.memory[rx:rx+4]), b"\x00X..")
        self.assertEqual(d.byte("Uart._is_recv"), 0)
        self.uart.busy_until = 0
        d.call("Uart.duplexSend")
        self.assertFalse(d.carry)
        self.assertEqual(self.uart.sent, b"abcd")
        self.assertEqual((d.m.hl, d.m.b, d.m.de, d.m.c), (tx + 4, 0, rx + 2, 0))
        self.assertEqual(self.uart.waiting, ord("Y"))

    def test_zero_room_keeps_cached_byte_and_hardware_byte(self):
        d = self.driver
        self.uart.feed(b"xy")
        d.call("Uart.uartReady")
        d.call("Uart.duplexSend", hl=d.symbols["Wifi.ack_payload"], b=4, de=0xC200, c=0)
        self.assertFalse(d.carry)
        self.assertEqual((d.m.de, d.m.c, d.byte("Uart._is_recv")), (0xC200, 0, 1))
        self.assertEqual(self.uart.sent, b"OK\r\n")
        self.assertEqual(self.uart.waiting, ord("y"))
        for expected in b"xy":
            d.call("Uart.uartRead")
            self.assertEqual((d.carry, d.m.a), (True, expected))

    def test_latched_failure_does_not_poll_or_lose_the_cache(self):
        d = self.driver
        self.uart.feed(b"X")
        d.call("Uart.uartReady")
        before = d.io
        for failure in (1, 2):
            d.m.memory[d.symbols["Uart.uart_tx_failed"]] = failure
            d.call("Wifi.espSendReply", hl=d.symbols["Wifi.ack_payload"], b=4)
            self.assertTrue(d.carry)
            self.assertEqual((d.io, d.m.hl, d.m.b), (before, d.symbols["Wifi.ack_payload"], 4))
            self.assertEqual(d.byte("Uart.uart_tx_failed"), failure)
            self.assertEqual((d.byte("Uart._is_recv"), d.byte("Uart._rx_byte")), (1, ord("X")))

    def test_rx1_file_replies_include_binary_ticks_only_on_request(self):
        d = self.driver
        d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
        ticks = b"\x00\r\n\xff"
        d.m.set_memory_block(d.symbols["Wifi.rx_ticks"], ticks)
        for marker, reply, status in (
            (b"RN", "sendAckFile", b"OK"), (b"RL", "sendNakFile", b"ER"),
            (b"FN", "sendAckFile", b"OK"), (b"FL", "sendNakFile", b"ER"),
        ):
            d.m.set_memory_block(d.symbols["Wifi.fn_buf"], marker)
            payload = status + b"\r\n" + (ticks if marker.startswith(b"R") else b"")
            self.uart.sent.clear()
            self.uart.command = f"AT+CIPSEND=3,{len(payload)}\r\n".encode()
            d.call("Wifi." + reply)
            self.assertFalse(d.carry)
            self.assertEqual(self.uart.sent, self.uart.command + payload)

    def test_probe_sends_exact_announced_length_after_prompt(self):
        d = self.driver
        d.m.memory[d.symbols["Wifi.socket_id"]] = ord("3")
        size = d.symbols["Wifi.PROBE_REPLY_LEN"]
        start = d.symbols["Wifi.probe_payload"]
        self.uart.command = f"AT+CIPSEND=3,{size}\r\n".encode()
        d.call("Wifi.sendProbeAck")
        self.assertFalse(d.carry)
        self.assertEqual(self.uart.sent, self.uart.command + bytes(d.m.memory[start:start + size]))

    def test_busy_timeout_then_retry_with_full_cache(self):
        d = self.driver
        self.uart.feed(b"xy")
        d.call("Uart.uartReady")
        self.uart.busy_until = 1_000_000
        polls = self.uart.status_reads
        registers = dict(bc=0x4567, de=0x89AB, hl=0xCDEF)
        d.call("Uart.write", a=ord("C"), **registers)
        self.assertTrue(d.carry)
        self.assertEqual(self.uart.sent, b"")
        self.assertEqual(self.uart.status_reads - polls, 256)
        self.assertEqual(self.uart.waiting, ord("y"))
        self.assertEqual((d.m.bc, d.m.de, d.m.hl), tuple(registers.values()))

        self.uart.busy_until = 0
        d.call("Uart.write", a=ord("C"))
        self.assertFalse(d.carry)
        self.assertEqual(self.uart.sent, b"C")
        self.assertEqual((d.m.bc, d.m.de, d.m.hl), tuple(registers.values()))
        for value in b"xy":
            d.call("Uart.uartRead")
            self.assertEqual((d.carry, d.m.a), (True, value))
        d.call("Uart.uartRead")
        self.assertFalse(d.carry)
