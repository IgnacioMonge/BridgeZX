"""Run the Next BridgeZX payload against UartZX's Next UART hardware model."""

import hashlib
import re
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER.parent / "vendor/UartZX/tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import Driver
from test_next import NextUart
from z80_control import Cpu

EXPECTED_KHZ_2M = (
    b"2000",
    b"2041",
    b"1964",
    b"2000",
    b"1938",
    b"2000",
    b"1941",
    b"1929",
)
EXPECTED_DIV_2M = (14, 14, 15, 15, 16, 16, 17, 14)


class BridgeNextUart(NextUart):
    def __init__(self, core_ver=0x32, core_sub=0x04):
        super().__init__()
        self.core_ver = core_ver
        self.core_sub = core_sub
        self.dma_writes = []

    def inp(self, port):
        if port == 0x253B:
            if self.nextreg == 0x01:
                return self.core_ver
            if self.nextreg == 0x0E:
                return self.core_sub
        return super().inp(port)

    def out(self, port, value):
        if port == 0x6B:
            self.dma_writes.append(value)
            return
        super().out(port, value)


class NextUartZX(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = SERVER / "build/next"
        binary = build / "brzxn.bin"
        if not binary.exists():
            raise unittest.SkipTest("Build the Next server first (make -C server next-poc)")
        symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                (build / "brzxn-audit.sym").read_text(encoding="utf-8"),
                re.M,
            )
        }
        cls.linked = ({symbols["PAYLOAD_ADDR"]: binary.read_bytes()}, symbols)

    def setUp(self):
        self.uart = BridgeNextUart()
        self.d = Driver((), self.uart, linked=self.linked)
        self.d.m.iff1 = self.d.m.iff2 = True
        self.d.call("Uart.init")

    def tearDown(self):
        self.assertEqual(self.uart.errors, [])
        self.assertEqual(self.uart.dma_writes, [])

    def test_init_write_read_ready_and_register_preservation(self):
        d = self.d
        regs = dict(bc=0x1234, de=0x5678, hl=0x9ABC)
        d.call("Uart.write", a=0x5A, **regs)
        self.assertFalse(d.carry)
        self.assertEqual((d.m.bc, d.m.de, d.m.hl), tuple(regs.values()))
        self.assertEqual(bytes(self.uart.sent), b"\x5a")

        d.call("Uart.uartReady")
        self.assertFalse(d.carry)
        self.uart.feed(b"\x00\xa5")
        d.call("Uart.uartReady")
        self.assertTrue(d.carry)
        self.assertEqual(d.m.a, 0x00)
        self.assertEqual(d.byte("Uart._is_recv"), 1)
        d.call("Uart.uartRead")
        self.assertTrue(d.carry)
        self.assertEqual(d.m.a, 0x00)
        d.call("Uart.uartRead")
        self.assertTrue(d.carry)
        self.assertEqual(d.m.a, 0xA5)
        d.call("Uart.uartRead")
        self.assertFalse(d.carry)

    def test_write_block_2048_cpu_only_sha256_and_fail_stop_recovery(self):
        d = self.d
        payload = bytes((i * 19 + 7) & 0xFF for i in range(2048))
        buf = d.symbols["Sender.tx_buffer"]
        d.m.memory[buf : buf + 2048] = payload
        self.uart.byte = 1  # keep TX FIFO draining fast so 2048 B succeed
        d.call("Uart.writeBlock", hl=buf, bc=2048)
        self.assertFalse(d.carry)
        self.assertEqual(d.m.bc, 0)
        self.assertEqual(d.m.hl, buf + 2048)
        self.assertEqual(bytes(self.uart.sent), payload)
        self.assertEqual(
            hashlib.sha256(bytes(self.uart.sent)).hexdigest(),
            hashlib.sha256(payload).hexdigest(),
        )
        self.assertEqual(self.uart.dma_writes, [])

        # Sustained TX FIFO full latches uart_tx_failed; subsequent writes refuse
        # without touching ports until Uart.init clears the latch.
        self.uart.tx_stuck = True
        self.uart.sent.clear()
        d.m.memory[buf : buf + 4] = b"TEST"
        d.call("Uart.writeBlock", hl=buf, bc=4)
        self.assertTrue(d.carry)
        self.assertEqual(d.byte("Uart.uart_tx_failed"), 1)
        self.assertEqual(d.m.bc, 4)
        self.assertEqual(d.m.hl, buf)
        self.assertEqual(bytes(self.uart.sent), b"")

        io_before = d.io
        d.call("Uart.write", a=ord("X"))
        self.assertTrue(d.carry)
        self.assertEqual(d.io, io_before)

        # Wifi_RestoreListen routes directly to Wifi_ResetInheritedEsp when
        # uart_tx_failed is latched, and Uart.init clears it.
        cpu = Cpu(True)
        cpu.write("Uart.uart_tx_failed", 1)
        self.assertEqual(
            cpu.run("Wifi_RestoreListen", ("Wifi_ResetInheritedEsp",)),
            "Wifi_ResetInheritedEsp",
        )

        self.uart.tx_stuck = False
        d.call("Uart.init")
        self.assertEqual(d.byte("Uart.uart_tx_failed"), 0)
        d.call("Uart.write", a=ord("Y"))
        self.assertFalse(d.carry)
        self.assertEqual(bytes(self.uart.sent), b"Y")

    def test_sticky_rx_errors_block_until_flush_budget_completes(self):
        d = self.d
        buf = d.symbols["Sender.tx_buffer"]
        for err_bit, inject in ((0x40, lambda: setattr(self.uart, "framing", True)),
                                (0x04, lambda: setattr(self.uart, "overflow", True))):
            with self.subTest(err_bit=hex(err_bit)):
                d.call("Uart.init")
                inject()
                self.uart.feed(b"AB")
                d.call("Uart.uartRead")
                self.assertFalse(d.carry)
                self.assertEqual(d.byte("Uart.uart_rx_errors"), err_bit)

                d.call("Uart.uartReady")
                self.assertFalse(d.carry)
                d.call("Uart.write", a=ord("Z"))
                self.assertTrue(d.carry)
                d.call("Uart.writeBlock", hl=buf, bc=2)
                self.assertTrue(d.carry)

                # Exhausted budget leaves UART_RX_OVERFLOW latched and reads gated.
                self.uart.overflow = True
                d.call("Uart.flushBudget", de=2048)
                self.assertTrue(d.carry)
                self.assertTrue(d.byte("Uart.uart_rx_errors") & 0x04)
                d.call("Uart.uartRead")
                self.assertFalse(d.carry)

                # Sufficient budget drains residual bytes and clears uart_rx_errors.
                d.call("Uart.flushBudget", de=4096)
                self.assertFalse(d.carry)
                self.assertEqual(d.byte("Uart.uart_rx_errors"), 0)
                self.uart.feed(b"OK")
                d.call("Uart.uartRead")
                self.assertTrue(d.carry)
                self.assertEqual(d.m.a, ord("O"))
                d.call("Uart.uartRead")
                self.assertTrue(d.carry)
                self.assertEqual(d.m.a, ord("K"))

    def test_format_and_set_baud_2m_across_all_timings(self):
        d = self.d
        msg_addr = d.symbols["Wifi.msg_at_uart_2000000"]
        for timing in range(8):
            with self.subTest(timing=timing):
                self.uart.timing = timing
                d.call("Uart.formatBaud2000000", de=msg_addr + 10)
                cmd = bytes(d.m.memory[msg_addr : msg_addr + 25])
                self.assertEqual(cmd, b"+UART_CUR=" + EXPECTED_KHZ_2M[timing] + b"000,8,1,0,0")
                d.call("Uart.setBaud2000000")
                self.assertEqual(self.uart.divisors[0], EXPECTED_DIV_2M[timing])

    def test_wait_tx_idle_gates_on_core_version(self):
        # Core >= 3.01.10 polls status bit 4 until TX FIFO empties.
        for ver, sub, should_poll in ((0x31, 10, True), (0x32, 4, True), (0x31, 9, False), (0x00, 0, False)):
            with self.subTest(ver=hex(ver), sub=sub):
                uart = BridgeNextUart(core_ver=ver, core_sub=sub)
                uart.byte = 2000
                d = Driver((), uart, linked=self.linked)
                d.m.iff1 = d.m.iff2 = True
                d.call("Uart.init")
                d.call("Uart.write", a=ord("A"))
                self.assertTrue(uart.tx_done)
                io_before = d.io
                d.call("Uart.waitTxIdle")
                if should_poll:
                    self.assertFalse(uart.tx_done)
                    self.assertGreater(d.io - io_before, 4)
                else:
                    self.assertTrue(uart.tx_done)
                    self.assertLessEqual(d.io - io_before, 4)


if __name__ == "__main__":
    unittest.main()
