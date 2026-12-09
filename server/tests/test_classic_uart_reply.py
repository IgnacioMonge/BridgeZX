"""Run the Classic BridgeZX payload against UartZX's one-byte UART model."""

import re
import subprocess
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER.parent / "vendor/UartZX/tests"))
from harness import Driver
from test_divmmc import ZxUnoUart


class ReplyUart(ZxUnoUart):
    command = b"AT+CIPSEND=3,4\r\n"

    def __init__(self):
        super().__init__()
        self.status_reads = 0
        self.last_byte_polls = 0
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
                self.feed(b">")
            elif self.sent == self.command + b"OK\r":
                # Keep the final LF waiting long enough for both RX bytes.
                self.busy_until = self.clock() + 2000


class ClassicReply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["make", "-C", str(SERVER), "brzx"], check=True)
        build = SERVER / "build"
        symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9a-fA-F]+)$",
                (build / "brzx-audit.sym").read_text(),
                re.M,
            )
        }
        cls.linked = (
            {symbols["PAYLOAD_ADDR"]: (build / "brzx.bin").read_bytes()},
            symbols,
        )

    def setUp(self):
        self.uart = ReplyUart()
        self.driver = Driver((), self.uart, linked=self.linked)

    def tearDown(self):
        self.assertEqual(self.uart.errors, [])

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
