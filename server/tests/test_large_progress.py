"""Execute the full unsigned-file UI arithmetic in both assembled targets."""

import random
import unittest

import test_control_execution
from z80_control import Cpu


class TestLargeProgress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_control_execution.TestControlExecution.setUpClass()

    def test_progress_gate_ceil_does_not_wrap(self):
        cases = (0, 1, 31, 32, 33, 0x1FFFC0, 0x1FFFC1, 0x200000,
                 0x7FFFFFFF, 0xFFFFFFE0, 0xFFFFFFE1, 0xFFFFFFFF)
        for next_uart in (False, True):
            cpu = Cpu(next_uart)
            for total in cases:
                with self.subTest(next=next_uart, total=total):
                    cpu.write("total_size_lo", total, 4)
                    stack = cpu.sp
                    cpu.run("InitProgressGate")
                    expected = max(1, min(65535, (total + 31) // 32))
                    self.assertEqual(cpu.read("bar_step", 2), expected)
                    self.assertEqual(cpu.read("bar_countdown", 2), expected)
                    self.assertEqual(cpu.sp, stack)

    def test_large_file_minibar_saturates_without_wrapping(self):
        # Near-complete values can normalize to equal numerator/denominator.
        cases = (
            (0x03FFFFFF, 0x03FC0000, 8, 254),
            (0x7FFFFFFF, 0x7FFFFFFE, 9, 254),
            (0xFFFFFFFF, 0xFFFFFFFE, 9, 254),
            (0x80000000, 0x60000000, 6, 192),
            (0xFFFFFFFF, 0xFFFFFFFF, 9, 254),
            (0xFFFFFFFF, 0, 0, 0),
        )
        for next_uart in (False, True):
            cpu = Cpu(next_uart)
            for total, done, classic_fill, next_fill in cases:
                with self.subTest(next=next_uart, total=total, done=done):
                    cpu.write("total_size_lo", total, 4)
                    cpu.write("xfer_rem_lo", total - done, 4)
                    stack = cpu.sp
                    cpu.run("QueueCalcMiniBlocks")
                    self.assertEqual(cpu.r[7], next_fill if next_uart else classic_fill)
                    self.assertEqual(cpu.sp, stack)

    def test_large_file_speed_and_eta_remain_exact(self):
        rng = random.Random(935)
        # Cover old multiply-overflow boundaries and the denominator's 33rd bit.
        cases = [(done, ticks, 0xFFFFFFFF - done)
                 for done in (0x200001, 0x04444444, 0x08888888, 0x0AAAAAAA,
                              0x10000000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
                 for ticks in (1, 50, 0x7FFFFF, 0x800000, 0xFFFFFF, 0x1000000, 0x80000000, 0xFFFFFFFF)]
        cases += [(rng.randint(1, 0xFFFFFFFF), rng.randint(1, 0xFFFFFFFF), None)
                  for _ in range(60)]
        cases = [(done, ticks, rng.randint(0, 0xFFFFFFFF - done)
                  if remaining is None else remaining)
                 for done, ticks, remaining in cases]
        active = random.Random(32)
        for next_uart, hz in ((False, 50), (True, 50), (True, 60)):
            cpu = Cpu(next_uart)
            if next_uart:
                cpu.write("stats_tick_hz", hz)
            cpu.hook("QueuePaintSpeedEta")
            for done, ticks, remaining in cases:
                for manifest in (False, True):
                    with self.subTest(next=next_uart, hz=hz, done=done,
                                      ticks=ticks, remaining=remaining, manifest=manifest):
                        cpu.write("done_lo", done, 4)
                        cpu.write("total_size_lo", done + remaining, 4)
                        cpu.write("xfer_rem_lo", remaining, 4)
                        cpu.write("operation_state_total_bytes", done + remaining, 4)
                        cpu.write("session_bytes_lo", 0, 4)
                        cpu.write("queue_manifest_loaded", int(manifest))
                        # Every live sample must initialize its extension bytes
                        # (Next holds l2_rate_high/l2_den_high/l2_rem_high in the L2 driver page,
                        # covered by test_next_l2_driver.py).
                        if not next_uart:
                            for label in ("rate_high", "denominator_high", "remainder_high"):
                                cpu.write(label, 0xA5)
                        # Classic divides by its UART time, ETA by the whole time.
                        rate_ticks = ticks
                        if not next_uart:
                            rate_ticks = active.choice((ticks, active.randint(0, ticks)))
                            cpu.write("rx_ticks", rate_ticks, 4)
                            cpu.write("xfer_speed_kbs", 170)
                        cpu.pair(2, ticks & 65535)
                        cpu.pair(1, ticks >> 16)
                        stack = cpu.sp
                        cpu.run("UpdateTransferInfoAtTicks")
                        expected_eta = min(359999, remaining * ticks // (done * hz))
                        actual_eta = (cpu.read("xfer_eta_hour") * 3600
                                      + cpu.read("xfer_eta_min") * 60
                                      + cpu.read("xfer_eta_sec"))
                        self.assertEqual(actual_eta, expected_eta)
                        expected_speed = (170 if not next_uart and rate_ticks < 5 else
                                          0 if done * hz < rate_ticks * 1024 else
                                          min(199 if next_uart else 99, (done * hz + rate_ticks * 512) // (rate_ticks * 1024)))
                        self.assertEqual(cpu.read("xfer_speed_kbs"), expected_speed)
                        self.assertEqual(cpu.sp, stack)


if __name__ == "__main__":
    unittest.main()
