"""Host checks for compact Z80 arithmetic routines."""

import unittest
from pathlib import Path
from typing import Optional


UTIL_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "util.asm"
).read_text(encoding="utf-8")
QUEUE_UI_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "queue_ui.asm"
).read_text(encoding="utf-8")


def disk_blocks_z80(byte_count: int) -> int:
    """Model EsxDOS.checkDiskSpace's ceil(bytes / 512) conversion."""
    low_word = byte_count & 0xFFFF
    remainder = (low_word & 0xFF) or ((low_word >> 8) & 1)
    return (byte_count >> 9) + bool(remainder)


def eta_seconds_z80(
    total_bytes: int, done_bytes: int, speed_kbs: int
) -> Optional[int]:
    """Model the server's integer remaining-KB / average-KB/s ETA."""
    if speed_kbs <= 0:
        return None
    return ((total_bytes >> 10) - (done_bytes >> 10)) // speed_kbs


def manifest_step_valid(
    previous_index: int,
    manifest_files: int,
    manifest_bytes: int,
    completed_bytes: int,
    index: int,
    total: int,
    size: int,
) -> bool:
    candidate = completed_bytes + size
    return (
        index == previous_index + 1
        and total == manifest_files
        and candidate <= manifest_bytes
        and ((index == total) == (candidate == manifest_bytes))
    )


def progress_gate_z80(total_bytes: int) -> int:
    """Model InitProgressGate's clamped ceil(total_bytes / 32)."""
    return max(1, min(0xFFFF, (total_bytes + 31) >> 5))


def session_elapsed_z80(
    files: list[tuple[int, int]], initial_seconds: int = 0
) -> tuple[int, int, int]:
    """Model 32-bit session seconds plus the carried 0..49 tick remainder."""
    seconds = initial_seconds
    ticks = 0
    for start, end in files:
        whole_seconds, remainder = divmod((end - start) & 0xFFFF, 50)
        seconds = (seconds + whole_seconds) & 0xFFFFFFFF
        ticks += remainder
        if ticks >= 50:
            seconds = (seconds + 1) & 0xFFFFFFFF
            ticks -= 50
    return seconds & 0xFFFF, seconds >> 16, ticks


def decimal_length_z80(text: str, max_digits: int, max_value: int) -> Optional[int]:
    """Model the bounded decimal lengths accepted by the receive parsers."""
    if not 1 <= len(text) <= max_digits or not text.isascii() or not text.isdecimal():
        return None
    value = 0
    for digit in text:
        value = value * 10 + ord(digit) - ord("0")
        if value > max_value:
            return None
    return value


def div16_z80(dividend: int, divisor: int) -> tuple[int, int]:
    """Model the restoring 16-bit division, including the 17-bit remainder."""
    if not 0 < divisor <= 0xFFFF:
        raise ValueError("divisor must be a non-zero 16-bit value")
    quotient = dividend & 0xFFFF
    remainder = 0
    for _ in range(16):
        remainder = (remainder << 1) | (quotient >> 15)
        quotient = (quotient << 1) & 0xFFFF
        if remainder >= divisor:
            remainder -= divisor
            quotient |= 1
    return quotient, remainder


def completion_row_z80(
    files: int, errors: int, size: str, seconds: int, average_kbs: int
) -> str:
    """Model the compact groups justified across the 64-column summary."""
    hours, remainder = divmod(min(seconds, 99 * 3600 + 59 * 60 + 59), 3600)
    minutes, seconds = divmod(remainder, 60)
    groups = (
        f"FILES {files:02d} ERR {errors:02d}",
        f"SIZE {size[:8].rstrip()}",
        f"TIME {hours:02d}:{minutes:02d}:{seconds:02d}",
        f"AVG {min(average_kbs, 999)} KB/s",
    )
    gap, extra = divmod(64 - sum(map(len, groups)), 3)
    gaps = tuple(" " * (gap + (index < extra)) for index in range(3))
    return gaps[0].join(groups[:2]) + gaps[1] + groups[2] + gaps[2] + groups[3]


class TestServerArithmetic(unittest.TestCase):
    def test_completion_row_justifies_compact_groups_and_saturates_time(self):
        row = completion_row_z80(40, 8, "14.2M", 14 * 60 + 31, 16)
        self.assertEqual(
            row,
            "FILES 40 ERR 08     SIZE 14.2M     TIME 00:14:31     AVG 16 KB/s",
        )
        self.assertEqual((len(row), row[0], row[-1]), (64, "F", "s"))
        wide = completion_row_z80(99, 99, "2048.0K", 0xFFFFFFFF, 999)
        self.assertEqual(len(wide), 64)
        self.assertNotIn("|", wide)
        self.assertIn("ld de, (session_elapsed_sec_hi)", QUEUE_UI_SOURCE)
        self.assertIn("cp 100\n    jr nz, .hour_loop", QUEUE_UI_SOURCE)
        self.assertIn('msg_completion_time_max: db "99:59:59", 0', QUEUE_UI_SOURCE)
        self.assertIn("TIME 99:59:59", wide)

    def test_div16_handles_full_unsigned_divisor_range(self):
        for dividend, divisor in (
            (0, 1),
            (0x7FFF, 0x8000),
            (0x8000, 0x8000),
            (0xFFFF, 0x8001),
            (0xFFFF, 0xFFFF),
        ):
            with self.subTest(dividend=dividend, divisor=divisor):
                self.assertEqual(div16_z80(dividend, divisor), divmod(dividend, divisor))
        routine = UTIL_SOURCE.split("Div16:", 1)[1].split(
            "; Shift right 32 bits", 1
        )[0]
        self.assertIn("adc hl, hl\n    jr c, .div_overflow", routine)
        self.assertIn(".div_overflow:\n", routine)

    def test_disk_blocks_round_up(self):
        for byte_count in (
            0,
            1,
            511,
            512,
            513,
            65535,
            65536,
            2 * 1024 * 1024,
            99 * 2 * 1024 * 1024,
            0xFFFFFFFF,
        ):
            with self.subTest(byte_count=byte_count):
                self.assertEqual(
                    disk_blocks_z80(byte_count),
                    (byte_count + 511) // 512,
                )

    def test_eta_uses_average_speed_without_losing_high_bytes(self):
        self.assertEqual(eta_seconds_z80(1024 << 10, 512 << 10, 25), 20)
        self.assertEqual(eta_seconds_z80(2048 << 10, 256 << 10, 10), 179)
        self.assertIsNone(eta_seconds_z80(1024, 0, 0))

    def test_manifest_step_binds_sequence_total_and_byte_budget(self):
        valid = (0, 3, 600, 0, 1, 3, 100)
        self.assertTrue(manifest_step_valid(*valid))
        self.assertFalse(manifest_step_valid(0, 3, 600, 0, 2, 3, 100))
        self.assertFalse(manifest_step_valid(0, 3, 600, 0, 1, 2, 100))
        self.assertFalse(manifest_step_valid(1, 3, 600, 100, 2, 3, 500))
        self.assertFalse(manifest_step_valid(1, 3, 600, 100, 2, 3, 600))
        self.assertFalse(manifest_step_valid(2, 3, 600, 400, 3, 3, 100))
        self.assertTrue(manifest_step_valid(2, 3, 600, 400, 3, 3, 200))

    def test_progress_gate_clamps_zero_and_two_mebibytes(self):
        self.assertEqual(progress_gate_z80(0), 1)
        self.assertEqual(progress_gate_z80(2 * 1024 * 1024), 0xFFFF)

    def test_session_time_keeps_subsecond_ticks_across_files(self):
        for ticks, expected in (
            (0, (0, 0, 0)),
            (1, (0, 0, 1)),
            (49, (0, 0, 49)),
            (50, (1, 0, 0)),
        ):
            with self.subTest(ticks=ticks):
                self.assertEqual(session_elapsed_z80(((0, ticks),)), expected)
        self.assertEqual(session_elapsed_z80(((0, 49), (100, 101))), (1, 0, 0))

    def test_session_time_accumulates_across_tick_wrap_and_seconds_carry(self):
        self.assertEqual(session_elapsed_z80(((0xFFF0, 0x0030),)), (1, 0, 14))
        self.assertEqual(session_elapsed_z80(((0, 50),), 0xFFFF), (0, 1, 0))

    def test_active_ipd_length_accepts_only_bounded_decimal(self):
        self.assertEqual(decimal_length_z80("65535", 5, 65535), 65535)
        for text in ("", "x", "12x", "65536", "000000"):
            with self.subTest(text=text):
                self.assertIsNone(decimal_length_z80(text, 5, 65535))

    def test_passive_length_accepts_only_bounded_decimal(self):
        self.assertEqual(decimal_length_z80("2048", 4, 2048), 2048)
        for text in ("", "x", "12x", "2049", "00000"):
            with self.subTest(text=text):
                self.assertIsNone(decimal_length_z80(text, 4, 2048))


if __name__ == "__main__":
    unittest.main()
