"""Execute Next startup binaries with fake I/O; HALTs count logical waits only.

No physical IRQ timing, UART timing, ESP firmware or hardware is emulated.
"""

import unittest

import test_control_execution
from z80_control import Cpu


class StartupCpu(Cpu):
    def __init__(self, mode=0, pending=0, errors=0):
        super().__init__(True)
        self.mode = mode
        self.pending = pending  # None means an inexhaustible fake RX stream.
        self.errors = errors
        self.selected = None
        self.interrupts = False
        self.trace = []
        self.input = self.read_port
        self.output = self.write_port
        for name in ("_is_recv", "_rx_byte", "_rx_errors", "fast_baud_active"):
            self.write(name, 0xA5)

    def read_port(self, port):
        if port == 0x243B:
            assert self.selected is not None
            value = self.selected
        elif port == 0x253B:
            assert self.selected == 0x11
            value = self.mode
        elif port == 0x133B:
            value = self.errors | int(self.pending is None or self.pending > 0)
        elif port == 0x143B:
            assert self.pending is None or self.pending > 0
            if self.pending is not None:
                self.pending -= 1
            value = 0x5A
        else:
            raise AssertionError(f"unexpected input port {port:04x}")
        self.trace.append(("in", port, value))
        return value

    def write_port(self, port, value):
        assert port in (0x153B, 0x163B, 0x143B, 0x243B, 0x253B), hex(port)
        if port == 0x243B:
            self.selected = value
        elif port == 0x253B:
            assert self.selected == 2 and not self.interrupts
        self.trace.append(("out", port, value))

    def step(self):
        op = self.mem[self.pc]
        if op in (0xF3, 0xFB, 0x76):  # DI, EI, HALT; no interrupt delivery.
            self.steps += 1
            self.pc = (self.pc + 1) & 65535
            if op == 0x76:
                assert self.interrupts, "HALT reached with interrupts disabled"
                self.trace.append(("halt",))
            else:
                self.interrupts = op == 0xFB
        else:
            super().step()  # All other unknown opcodes still fail closed.


class ReadyCpu(Cpu):
    """Fake UART events and logical ticks; execute the real ready matcher."""

    def __init__(self, events=(), continuous_error=0, tick_period=64):
        super().__init__(True)
        self.events = list(events)  # Negative values inject status error bits.
        self.continuous_error = continuous_error
        self.tick_period = tick_period
        self.elapsed_ticks = 0
        self.consumed = 0
        self.trace = []
        self.input = self.read_port
        self.output = self.write_port
        self.write("_is_recv", 0)
        self.write("_rx_errors", 0)
        self.write("IM2_TICKS", 250)  # Exercise the deadline across byte wrap.
        self.r[7] = 251

    def read_port(self, port):
        if port == 0x133B:
            if self.events and self.events[0] < 0:
                value = -self.events.pop(0)
                self.consumed += 1
            elif self.events:
                value = 1
            else:
                value = self.continuous_error
                self.consumed += int(bool(value))
        elif port == 0x143B:
            assert self.events and self.events[0] >= 0
            value = self.events.pop(0)
            self.consumed += 1
        else:
            raise AssertionError(f"unexpected input port {port:04x}")
        self.trace.append((port, value))
        return value

    def write_port(self, port, value):
        raise AssertionError(f"unexpected output port {port:04x}")

    def step(self):
        super().step()
        if self.steps % self.tick_period == 0:
            self.elapsed_ticks += 1
            self.write("IM2_TICKS", (250 + self.elapsed_ticks) & 255)


def configuration_trace(mode, divisor):
    return [
        ("out", 0x153B, 0x30),
        ("out", 0x163B, 0x98),
        ("out", 0x163B, 0x18),
        ("out", 0x243B, 0x11),
        ("in", 0x253B, mode),
        ("in", 0x243B, 0x11),
        ("out", 0x153B, 0x30),
        ("out", 0x143B, divisor & 0x7F),
        ("out", 0x143B, 0x80 | (divisor >> 7)),
    ]


class TestNextStartupExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_control_execution.TestControlExecution.setUpClass()

    def assert_uart_state(self, cpu, errors=0):
        for name in ("_is_recv", "_rx_byte", "Uart.uart_tx_failed"):
            self.assertEqual(cpu.read(name), 0, name)
        self.assertEqual(cpu.read("_rx_errors"), errors)
        self.assertTrue(cpu.interrupts)

    def test_init_sets_115200_for_all_timings_and_fallback(self):
        cases = list(enumerate((243, 248, 256, 260, 269, 278, 286, 234)))
        for mode, divisor in cases + [(8, 243), (255, 234)]:
            with self.subTest(mode=mode):
                cpu = StartupCpu(mode=mode, errors=0x44)
                sp = cpu.sp
                cpu.run("Uart.init", limit=500)
                # Uart.init drains via uart_read_raw even while hardware error bits stay set,
                # then samples status once in clearRxErrors and resets _rx_errors to zero.
                expected = configuration_trace(mode, divisor)
                expected += ([("in", 0x133B, 0x44), ("halt",)] * 10
                             + [("in", 0x133B, 0x44), ("in", 0x133B, 0x44)])
                self.assertEqual(cpu.trace, expected)
                self.assert_uart_state(cpu, errors=0)
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.sp, sp)

    def test_init_retains_ten_waits_and_bounded_pending_drain(self):
        for pending, received, polls in ((0, 0, 12), (17, 17, 19), (None, 266, 267)):
            with self.subTest(pending=pending):
                cpu = StartupCpu(pending=pending)
                sp = cpu.sp
                cpu.run("Uart.init", limit=10000)
                status = int(pending is None or pending > 0)
                self.assertEqual(cpu.trace[:9], configuration_trace(0, 243))
                tail = cpu.trace[9:]
                self.assertEqual(tail.count(("halt",)), 10)
                self.assertEqual(sum(t[:2] == ("in", 0x133B) for t in tail), polls)
                self.assertEqual(tail.count(("in", 0x143B, 0x5A)), received)
                # Every startup wait reads once first; the drain contains no HALT.
                stride = 3 if status else 2
                for index in range(10):
                    expected = [("in", 0x133B, status)]
                    if status:
                        expected.append(("in", 0x143B, 0x5A))
                    expected.append(("halt",))
                    self.assertEqual(tail[index * stride:(index + 1) * stride], expected)
                self.assert_uart_state(cpu)
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.sp, sp)

    def test_hard_reset_initializes_then_pulses_and_preserves_ready_retry_budget(self):
        for outcomes in ((True,), (False, True), (False, False)):
            with self.subTest(outcomes=outcomes):
                cpu = StartupCpu(errors=0x44)
                ready_calls = []

                def ready(c):
                    self.assertEqual(c.r[7], 251)
                    self.assertEqual(c.read("fast_baud_active"), 0)
                    self.assert_uart_state(c)
                    c.trace.append(("ready", c.r[7]))
                    success = outcomes[len(ready_calls)]
                    ready_calls.append(success)
                    c.pair(0, 0xA5A5)  # Caller must preserve its retry counter.
                    c.f = 0 if success else 1

                cpu.hook("Wifi_WaitReady", ready)
                sp = cpu.sp
                cpu.run("Wifi_HardReset115200", limit=1000)
                attempt = configuration_trace(0, 243)
                attempt += ([("in", 0x133B, 0x44), ("halt",)] * 10
                            + [("in", 0x133B, 0x44), ("in", 0x133B, 0x44)])
                attempt += [
                    ("out", 0x243B, 2), ("out", 0x253B, 0x80),
                ] + [("halt",)] * 25 + [
                    ("out", 0x243B, 2), ("out", 0x253B, 0),
                    ("in", 0x133B, 0x44), ("ready", 251),
                ]
                self.assertEqual(cpu.trace, attempt * len(outcomes))
                self.assertEqual(tuple(ready_calls), outcomes)
                self.assertEqual(bool(cpu.f & 1), not outcomes[-1])
                self.assertEqual(cpu.read("fast_baud_active"), 0)
                self.assert_uart_state(cpu)
                self.assertEqual(cpu.sp, sp)


    def test_wait_ready_recovers_errors_but_rejects_broken_banners(self):
        cases = [(list(b"ready"), True)]
        for error in (4, 0x40, 0x44):
            cases.append(([-error] + list(b"ready"), True))
            for split in (1, 2, 3):
                broken = list(b"ready"[:split]) + [-error] + list(b"ready"[split:])
                cases.extend(((broken, False), (broken + list(b"ready"), True)))
        for events, success in cases:
            with self.subTest(events=events, success=success):
                cpu = ReadyCpu(events)
                sp = cpu.sp
                cpu.run("Wifi_WaitReady", limit=30000)
                self.assertEqual(bool(cpu.f & 1), not success)
                self.assertEqual(cpu.consumed, len(events))
                self.assertEqual(cpu.pair(0), 4096 - len(events))
                self.assertEqual(cpu.read("_rx_errors"), 0)
                self.assertEqual(cpu.sp, sp)
                if success:
                    self.assertLess(cpu.elapsed_ticks, 251)
                else:
                    self.assertEqual(cpu.elapsed_ticks, 251)

    def test_wait_ready_bounds_silence_and_continuous_errors(self):
        cases = [(error, 64, "deadline") for error in (0, 4, 0x40, 0x44)]
        cases += [(error, 4096, "budget") for error in (4, 0x40, 0x44)]
        for error, tick_period, boundary in cases:
            with self.subTest(error=error, boundary=boundary):
                cpu = ReadyCpu(continuous_error=error, tick_period=tick_period)
                sp = cpu.sp
                cpu.run("Wifi_WaitReady", limit=500000)
                self.assertTrue(cpu.f & 1)
                self.assertEqual(cpu.sp, sp)
                self.assertEqual(cpu.pair(0), 4096 - cpu.consumed)
                self.assertFalse(any(port == 0x143B for port, _ in cpu.trace))
                if boundary == "deadline":
                    self.assertEqual(cpu.elapsed_ticks, 251)
                    self.assertLess(cpu.consumed, 4096)
                else:
                    self.assertEqual(cpu.consumed, 4096)
                    self.assertLess(cpu.elapsed_ticks, 251)

    def test_uart_read_outside_ready_keeps_sticky_error_rejection(self):
        for error in (4, 0x40, 0x44):
            with self.subTest(error=error):
                cpu = ReadyCpu([-error] + list(b"ready"))
                sp = cpu.sp
                cpu.run("Uart.uartRead", limit=100)
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.read("_rx_errors"), error)
                self.assertEqual(cpu.trace, [(0x133B, error)])
                cpu.run("Uart.uartRead", limit=100)
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.read("_rx_errors"), error)
                self.assertEqual(cpu.trace, [(0x133B, error)])
                self.assertEqual(cpu.events, list(b"ready"))
                self.assertEqual(cpu.sp, sp)


if __name__ == "__main__":
    unittest.main()
