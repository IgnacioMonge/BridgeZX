"""Run the Next BridgeZX payload against UartZX's Next UART hardware model."""

import binascii
import hashlib
import re
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER.parent / "vendor/UartZX/tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SERVER.parent / "client"))

from harness import Driver
from test_next import NextUart
from bridgezx.protocol import unmask_received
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
        from pack_container import materialize_ram_image
        cls.linked = (
            {symbols["PAYLOAD_ADDR"]: materialize_ram_image(binary.read_bytes(), mode="send")},
            symbols,
        )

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

    def test_file_bytes_keep_crc_when_the_tx_fifo_fills(self):
        d = self.d
        self.uart.byte = 140  # 2 Mbaud at 28 MHz
        payload = bytes((i * 19 + 7) & 0xFF for i in range(2048))
        buf = d.symbols["Sender.tx_buffer"]
        d.m.set_memory_block(buf, payload)
        d.call("Wifi.CrcInitTable")
        d.m.set_memory_block(d.symbols["Sender.crc_work"], b"\xff\xff")
        d.call("Sender.write_file_bytes", hl=buf, bc=len(payload))
        self.assertFalse(d.carry)
        self.assertGreater(self.uart.full_seen, 0)
        self.assertEqual(bytes(self.uart.sent), payload)
        self.assertEqual(d.word("Sender.crc_work"), binascii.crc_hqx(payload, 0xFFFF))

    def test_file_bytes_outlast_an_esp_that_holds_the_line(self):
        d = self.d
        payload = bytes((i * 19 + 7) & 0xFF for i in range(300))
        buf = d.symbols["Sender.tx_buffer"]
        d.m.set_memory_block(buf, payload)
        d.call("Wifi.CrcInitTable")
        room = self.uart._tx_full
        # The switch to an ESP with RTS on patches the wait of the driver.
        wait = d.symbols["Uart.uart_write_full"]
        self.assertEqual(bytes(d.m.memory[wait : wait + 4]), b"\xd5\x11\x00\x10")
        d.m.set_memory_block(wait + 3, b"\x80")
        for milliseconds, delivered in ((60, True), (500, False)):
            with self.subTest(milliseconds=milliseconds):
                free = 0
                self.uart._tx_full = lambda: self.uart.clock() < free or room()
                for entry in ("Sender.write_file_bytes", "Uart.writeBlock"):
                    free = self.uart.clock() + milliseconds * 28000
                    d.call("Uart.init")
                    self.uart.sent.clear()
                    d.call(entry, hl=buf, bc=len(payload))
                    self.assertEqual(d.carry, not delivered)
                    self.assertEqual(d.byte("Uart.uart_tx_failed"), int(not delivered))
                    self.assertEqual(bytes(self.uart.sent), payload if delivered else b"")

    def test_the_return_to_115200_turns_flow_control_off(self):
        self.uart.out(0x163B, 0x38)
        self.d.call("Uart.setBaud115200")
        self.assertEqual(self.uart.frame_registers[0], 0x18)

    def test_masked_file_bytes_match_the_computer_at_every_length(self):
        d = self.d
        buf = d.symbols["Sender.tx_buffer"]
        d.call("Wifi.CrcInitTable")
        plain = d.m.memory[d.symbols["Sender.write_file_bytes.mask"]], d.byte(
            "Sender.write_file_bytes.masked")
        for byte in (1, 140, 1220):  # an idle FIFO, 2 Mbaud and 230400
            self.uart.byte = byte
            for masked in (False, True):
                d.m.set_memory_block(d.symbols["Sender.write_file_bytes.mask"],
                                     b"\x5d\x1a" if masked else bytes(plain))
                for length in (1, 2, 255, 256, 257, 511, 513, 2047, 2048):
                    with self.subTest(byte=byte, masked=masked, length=length):
                        payload = b"\xff" * (length - length // 3) + bytes(length // 3)
                        d.m.set_memory_block(buf, payload)
                        d.m.set_memory_block(d.symbols["Sender.crc_work"], b"\xff\xff")
                        self.uart.sent.clear()
                        d.call("Sender.write_file_bytes", hl=buf, bc=length)
                        self.assertFalse(d.carry)
                        wire = bytes(self.uart.sent)
                        self.assertEqual(unmask_received(wire, 0) if masked else wire, payload)
                        self.assertEqual(d.word("Sender.crc_work"),
                                         binascii.crc_hqx(wire, 0xFFFF))

    def test_paired_file_bytes_handle_even_odd_tx_full_and_rx_faults(self):
        d = self.d
        buf = d.symbols["Sender.tx_buffer"]
        d.call("Wifi.CrcInitTable")
        plain = d.m.memory[d.symbols["Sender.write_file_bytes.mask"]], d.byte(
            "Sender.write_file_bytes.masked")
        payload = bytes((i * 37 + 11) & 0xFF for i in range(513))
        for masked in (False, True):
            d.m.set_memory_block(d.symbols["Sender.write_file_bytes.mask"],
                                 b"\x5d\x1a" if masked else bytes(plain))
            for fault_at in (0, 1, 255, 256, 257):
                with self.subTest(masked=masked, fault_at=fault_at):
                    d.call("Uart.init")
                    self.uart.byte = 1
                    self.uart.sent.clear()
                    d.m.set_memory_block(buf, payload)
                    d.m.set_memory_block(d.symbols["Sender.crc_work"], b"\xff\xff")
                    # Inject one transient TX_FULL stall at exact even/odd byte position.
                    stalled = [False]
                    orig_full = self.uart._tx_full
                    def one_stall(idx=fault_at, stalled=stalled, orig=orig_full):
                        if not stalled[0] and len(self.uart.sent) == idx:
                            stalled[0] = True
                            return True
                        return orig()
                    self.uart._tx_full = one_stall
                    d.call("Sender.write_file_bytes", hl=buf, bc=len(payload))
                    self.uart._tx_full = orig_full
                    self.assertFalse(d.carry)
                    self.assertTrue(stalled[0])
                    wire = bytes(self.uart.sent)
                    self.assertEqual(unmask_received(wire, 0) if masked else wire, payload)
                    self.assertEqual(d.word("Sender.crc_work"),
                                     binascii.crc_hqx(wire, 0xFFFF))
            # RX error injected mid-pair must latch and return CF=1.
            for fault_at in (2, 3):
                with self.subTest(masked=masked, rx_err_at=fault_at):
                    d.call("Uart.init")
                    self.uart.byte = 1
                    self.uart.sent.clear()
                    d.m.set_memory_block(buf, payload[:256])
                    d.m.set_memory_block(d.symbols["Sender.crc_work"], b"\xff\xff")
                    self.uart.framing = True
                    d.call("Sender.write_file_bytes", hl=buf, bc=256)
                    self.assertTrue(d.carry)
                    self.assertEqual(d.byte("Uart.uart_rx_errors"), 0x40)
        # Restore plain mask state for subsequent tests.
        d.m.set_memory_block(d.symbols["Sender.write_file_bytes.mask"], bytes(plain))

    def test_write_block_empty_and_counter_boundaries_preserve_rx_and_iff(self):
        d = self.d
        buf = d.symbols["Sender.tx_buffer"]
        self.uart.byte = 1
        self.uart.feed(b"OK")
        for enabled in (False, True):
            for length in (0, 1, 255, 256, 257, 2048):
                with self.subTest(enabled=enabled, length=length):
                    payload = bytes((i * 19 + 7) & 0xFF for i in range(length))
                    d.m.memory[buf : buf + length] = payload
                    d.m.iff1 = d.m.iff2 = enabled
                    self.uart.sent.clear()
                    io_before = d.io
                    d.call("Uart.writeBlock", hl=buf, bc=length)
                    self.assertFalse(d.carry)
                    self.assertEqual((d.m.hl, d.m.bc), (buf + length, 0))
                    self.assertEqual(bytes(self.uart.sent), payload)
                    self.assertEqual(d.io - io_before, length * 2)
                    self.assertEqual((d.m.iff1, d.m.iff2), (enabled, enabled))
        d.call("Uart.uartRead")
        self.assertTrue(d.carry)
        self.assertEqual(d.m.a, ord("O"))
        d.call("Uart.uartRead")
        self.assertTrue(d.carry)
        self.assertEqual(d.m.a, ord("K"))

    def test_write_block_partial_timeout_reports_first_unsent_byte(self):
        d = self.d
        buf = d.symbols["Sender.tx_buffer"]
        payload = bytes((i * 19 + 7) & 0xFF for i in range(513))
        d.m.memory[buf : buf + len(payload)] = payload
        self.uart.byte = 1
        self.uart.stick_at = 257
        d.call("Uart.writeBlock", hl=buf, bc=len(payload))
        self.assertTrue(d.carry)
        self.assertEqual((d.m.hl, d.m.bc), (buf + 257, 256))
        self.assertEqual(bytes(self.uart.sent), payload[:257])
        self.assertEqual(d.byte("Uart.uart_tx_failed"), 1)
        io_before = d.io
        d.call("Uart.writeBlock", hl=buf + 257, bc=256)
        self.assertTrue(d.carry)
        self.assertEqual((d.m.hl, d.m.bc), (buf + 257, 256))
        self.assertEqual(d.io, io_before)

    def test_write_block_reports_clear_on_read_rx_faults_without_consuming_rx(self):
        d = self.d
        buf = d.symbols["Sender.tx_buffer"]
        d.m.memory[buf : buf + 4] = b"TEST"
        self.uart.byte = 1
        for fault, mask in (("framing", 0x40), ("overflow", 0x04)):
            with self.subTest(fault=fault):
                d.call("Uart.init")
                self.uart.sent.clear()
                self.uart.feed(b"OK")
                setattr(self.uart, fault, True)
                d.call("Uart.writeBlock", hl=buf, bc=4)
                self.assertTrue(d.carry)
                self.assertEqual((d.m.hl, d.m.bc), (buf + 4, 0))
                self.assertEqual(bytes(self.uart.sent), b"TEST")
                self.assertEqual(d.byte("Uart.uart_rx_errors"), mask)
                self.assertFalse(getattr(self.uart, fault))
                self.assertEqual(bytes(byte for byte, _ in self.uart.fifo), b"OK")
                io_before = d.io
                d.call("Uart.writeBlock", hl=buf, bc=4)
                self.assertTrue(d.carry)
                self.assertEqual(d.io, io_before)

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

    def test_esp_and_uart_share_init_timing_without_reselecting_nextreg(self):
        d = self.d
        msg_addr = d.symbols["Wifi.msg_at_uart_2000000"]
        for timing in range(8):
            with self.subTest(timing=timing):
                self.uart.timing = timing
                d.call("Uart.init")
                self.uart.nextreg = 7
                enabled = bool(timing & 1)
                d.m.iff1 = d.m.iff2 = enabled
                d.call("Uart.formatBaud2000000", de=msg_addr + 10)
                cmd = bytes(d.m.memory[msg_addr : msg_addr + 25])
                self.assertEqual(
                    cmd, b"+UART_CUR=" + EXPECTED_KHZ_2M[timing] + b"000,8,1,0,0"
                )
                d.call("Uart.setBaud2000000")
                self.assertEqual(self.uart.divisors[0], EXPECTED_DIV_2M[timing])
                self.assertEqual(self.uart.nextreg, 7)
                self.assertEqual((d.m.iff1, d.m.iff2), (enabled, enabled))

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
