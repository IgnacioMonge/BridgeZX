"""Executable checks for the one-byte IM2 transfer deadline."""

from __future__ import annotations

import unittest
from pathlib import Path

TIMEOUT_TICKS = 181
AT_TIMEOUT_TICKS = 4
RESET_READY_TICKS = 251
GPIO_READY_TICKS = 251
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
            ("GPIO_READY_TICKS    =", GPIO_READY_TICKS),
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

    def test_gpio_ready_window_is_cpu_speed_independent(self):
        self.assertGreaterEqual((GPIO_READY_TICKS - 1) / 60, 4.0)
        self.assertGreaterEqual((GPIO_READY_TICKS - 1) / 50, 5.0)

    def test_ready_matcher_owns_its_budget_and_result_flags(self):
        wait = NET_SOURCE.split("Wifi_WaitReady:", 1)[1].split(
            "Wifi_ReadBcUntilDeadline:", 1
        )[0]
        self.assertIn("ld bc, 4096", wait)
        self.assertIn("call StartTimeout", wait)
        self.assertIn("ld hl, seq_ready_core", wait)
        self.assertIn("jr nc, .timeout", wait)
        self.assertIn(".ready:\n    or a\n    ret", wait)
        self.assertIn(".timeout:\n    scf\n    ret", wait)

    def test_at_uart_read_preserves_outer_retry_counter(self):
        routine = NET_SOURCE.split("readByteAtTimeout:", 1)[1].split(
            "; =============================================================================", 1
        )[0]
        self.assertIn("push bc\n    call @Uart.uartRead\n    pop bc", routine)

    def test_im2_isr_preserves_interrupted_flags(self):
        isr = NET_SOURCE.split(".isr_data:", 1)[1].split(".isr_end:", 1)[0]

        self.assertLess(isr.index("push af"), isr.index("push hl"))
        self.assertLess(isr.index("pop hl"), isr.index("pop af"))
        self.assertEqual(isr.count("inc (hl)"), 4)
        self.assertIn("ld hl, IM2_TICKS", isr)
        self.assertIn("IM2 ISR overlaps vector table", NET_SOURCE)

    def test_long_statistics_use_a_stable_32_bit_tick(self):
        setup = NET_SOURCE.split("setup_im2:", 1)[1].split(".isr_data:", 1)[0]
        read = NET_SOURCE.split("ReadIm2Ticks32:", 1)[1].split("StartFileTimer:", 1)[0]
        self.assertIn("ld (IM2_TICKS + 2), hl", setup)
        self.assertLess(read.index("ld de, (IM2_TICKS + 2)"), read.index("ld hl, (IM2_TICKS)"))
        self.assertLess(read.index("ld hl, (IM2_TICKS)"), read.index("ld bc, (IM2_TICKS + 2)"))
        self.assertIn("ld a, d : cp b", read)
        self.assertIn("ld a, e : cp c", read)
        self.assertEqual(read.count("jr nz, .retry"), 2)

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
        self.assertIn("ld de, (UI.xfer_start_frames)", wait)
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
        self.assertIn("ld (UI.xfer_start_frames), hl", keep)

    def test_foreign_drain_checks_absolute_lease_during_busy_and_idle_receive(self):
        guard = NET_SOURCE.split("CheckDiscardLease:", 1)[1].split(
            "StartDiscardUnrelated:", 1
        )[0]
        self.assertIn("cp 4\n    ret nz", guard)
        self.assertIn("ld a, (operation_state_active)", guard)
        self.assertIn("ld de, (UI.xfer_start_frames)", guard)
        self.assertIn("cp MANIFEST_IDLE_TICK_HI", guard)
        self.assertIn("jp nc, Wifi_ManifestIdleAbort", guard)
        self.assertNotIn("ld (UI.xfer_start_frames)", guard)
        for start, end, helper in (
            ("readByteTimeout:", "readByteAtTimeout:", "call CheckDiscardLease"),
            ("readByteDeadline:", "matchSeq:", "call CheckDiscardLeaseOnly"),
            (".waitIPD_loop:", ".waitIPD_manifest:", "call CheckDiscardLease"),
            (".readChunk:", ".fast_recv_arm_timeout:", "call CheckDiscardLease"),
            (".fast_recv_poll:", ".fast_recv_user_cancel:", "call CheckDiscardLease"),
            (".gen_recv_poll:", ".gen_recv_user_cancel:", "call CheckDiscardLease"),
        ):
            with self.subTest(path=start):
                loop = NET_SOURCE.split(start, 1)[1].split(end, 1)[0]
                self.assertIn(helper, loop)
        deadline = NET_SOURCE.split("readByteDeadline:", 1)[1].split("matchSeq:", 1)[0]
        self.assertIn("ld a, (@Uart._rx_errors)\n    or a\n    ret nz", deadline)
        self.assertNotIn("call CheckDiscardLease\n", deadline)

    def test_match_seq_uses_wall_clock_deadline_instead_of_poll_count(self):
        # Z80-09: poll-count readByteShortTimeout collapsed to ~0.5 ms at 28 MHz.
        self.assertNotIn("readByteShortTimeout", NET_SOURCE)
        self.assertNotIn("AT_SHORT_POLLS", NET_SOURCE)
        match_seq = NET_SOURCE.split("matchSeq:", 1)[1].split("matchSeqDeadline:", 1)[0]
        self.assertIn("call StartAtTimeout", match_seq)


if __name__ == "__main__":
    unittest.main()
