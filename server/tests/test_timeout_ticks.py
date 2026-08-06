"""Executable checks for the one-byte IM2 transfer deadline."""

from __future__ import annotations

import unittest
from pathlib import Path

TIMEOUT_TICKS = 181
AT_TIMEOUT_TICKS = 4
RESET_READY_TICKS = 251
MANIFEST_IDLE_TICKS = 4 << 8
NET_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "net.asm"
).read_text(encoding="utf-8")


def pending(start: int, now: int) -> bool:
    return ((now - start) & 0xFF) < TIMEOUT_TICKS


def manifest_pending(start: int, now: int) -> bool:
    return ((now - start) & 0xFFFF) < MANIFEST_IDLE_TICKS


class TestTimeoutTicks(unittest.TestCase):
    def test_model_constants_match_source(self):
        for prefix, value in (
            ("AT_TIMEOUT_TICKS   =", AT_TIMEOUT_TICKS),
            ("XFER_TIMEOUT_TICKS =", TIMEOUT_TICKS),
            ("RESET_READY_TICKS   =", RESET_READY_TICKS),
            ("MANIFEST_IDLE_TICK_HI =", MANIFEST_IDLE_TICKS >> 8),
        ):
            assignment = f"{prefix} {value}"
            with self.subTest(assignment=assignment):
                self.assertIn(assignment, NET_SOURCE)

    def test_boundary_and_byte_wrap(self):
        self.assertTrue(pending(10, 190))
        self.assertFalse(pending(10, 191))
        self.assertTrue(pending(250, 174))
        self.assertFalse(pending(250, 175))

    def test_timeout_is_never_shorter_than_three_seconds(self):
        self.assertEqual((TIMEOUT_TICKS - 1) / 60, 3.0)
        self.assertEqual((TIMEOUT_TICKS - 1) / 50, 3.6)

    def test_at_timeout_is_cpu_speed_independent(self):
        self.assertEqual((AT_TIMEOUT_TICKS - 1) / 60, 0.05)
        self.assertEqual((AT_TIMEOUT_TICKS - 1) / 50, 0.06)

    def test_reset_ready_window_is_cpu_speed_independent(self):
        self.assertGreaterEqual((RESET_READY_TICKS - 1) / 60, 4.0)
        self.assertGreaterEqual((RESET_READY_TICKS - 1) / 50, 5.0)

    def test_at_uart_read_preserves_outer_retry_counter(self):
        routine = NET_SOURCE.split("readByteAtTimeout:", 1)[1].split(
            "; =============================================================================", 1
        )[0]
        self.assertIn("push bc\n    call @Uart.uartRead\n    pop bc", routine)

    def test_im2_isr_preserves_interrupted_flags(self):
        isr = NET_SOURCE.split(".isr_data:", 1)[1].split(".isr_end:", 1)[0]

        self.assertLess(isr.index("db #F5"), isr.index("db #E5"))
        self.assertLess(isr.index("db #E1"), isr.index("db #F1"))
        self.assertIn("IM2 ISR overlaps vector table", NET_SOURCE)

    def test_manifest_idle_lease_boundary_and_word_wrap(self):
        self.assertGreaterEqual(MANIFEST_IDLE_TICKS / 60, 15)
        self.assertLessEqual(MANIFEST_IDLE_TICKS / 50, 30)
        self.assertTrue(manifest_pending(10, 10 + MANIFEST_IDLE_TICKS - 1))
        self.assertFalse(manifest_pending(10, 10 + MANIFEST_IDLE_TICKS))
        self.assertTrue(manifest_pending(0xFE00, 0x01FF))
        self.assertFalse(manifest_pending(0xFE00, 0x0200))

    def test_manifest_idle_lease_is_absolute_and_not_uart_renewed(self):
        wait = NET_SOURCE.split(".waitIPD:", 1)[1].split(
            ".waitIPD_gotByte:", 1
        )[0]
        keep = NET_SOURCE.split("recv_keep_ui:", 1)[1].split(
            "recv_no_ui:", 1
        )[0]

        self.assertIn("MANIFEST_IDLE_TICK_HI = 4", NET_SOURCE)
        self.assertIn("ld a, (queue_manifest_loaded)", wait)
        self.assertIn("call ReadIm2Ticks", wait)
        self.assertIn("ld de, (xfer_start_frames)", wait)
        self.assertIn("sbc hl, de", wait)
        self.assertIn("cp MANIFEST_IDLE_TICK_HI", wait)
        manifest = wait.split(".waitIPD_manifest:", 1)[1].split(
            ".waitIPD_slow:", 1
        )[0]
        self.assertNotIn("call Wifi.readByteTimeout", manifest)
        self.assertLess(
            manifest.index("call ReadIm2Ticks"),
            manifest.index("call @Uart.uartRead"),
        )
        self.assertIn("call ReadIm2Ticks", keep)
        self.assertIn("ld (xfer_start_frames), hl", keep)


if __name__ == "__main__":
    unittest.main()
