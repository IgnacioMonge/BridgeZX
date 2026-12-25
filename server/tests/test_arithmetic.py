"""Host checks for compact Z80 arithmetic routines."""

import unittest
from pathlib import Path
from typing import Optional


QUEUE_UI_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "queue_ui.asm"
).read_text(encoding="utf-8")
UI_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "ui.asm"
).read_text(encoding="utf-8")
ESXDOS_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "esxdos.asm"
).read_text(encoding="utf-8")
NET_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "net.asm"
).read_text(encoding="utf-8")

ETA_MAX_SECONDS = 99 * 3600 + 59 * 60 + 59


def disk_blocks_z80(byte_count: int) -> int:
    """Model EsxDOS.checkDiskSpace's ceil(bytes / 512) conversion."""
    low_word = byte_count & 0xFFFF
    remainder = (low_word & 0xFF) or ((low_word >> 8) & 1)
    return (byte_count >> 9) + bool(remainder)


def eta_seconds_z80(
    total_bytes: int, done_bytes: int, speed_kbs: int
) -> Optional[int]:
    """Reference ETA at an unsaturated rate; binary arithmetic is tested separately."""
    if speed_kbs <= 0:
        return None
    remaining = max(0, total_bytes - done_bytes)
    return min(int(remaining / (speed_kbs * 1024)), ETA_MAX_SECONDS)


def eta_hms_z80(
    total_bytes: int, done_bytes: int, speed_kbs: int
) -> Optional[tuple[int, int, int]]:
    seconds = eta_seconds_z80(total_bytes, done_bytes, speed_kbs)
    if seconds is None:
        return None
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return hours, minutes, seconds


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
    files: list[tuple[int, int]], initial_seconds: int = 0, tick_hz: int = 50
) -> tuple[int, int, int]:
    """Model 32-bit file ticks and the session's carried fractional ticks."""
    seconds = initial_seconds
    ticks = 0
    for start, end in files:
        whole_seconds, remainder = divmod((end - start) & 0xFFFFFFFF, tick_hz)
        seconds = (seconds + whole_seconds) & 0xFFFFFFFF
        ticks += remainder
        if ticks >= tick_hz:
            seconds = (seconds + 1) & 0xFFFFFFFF
            ticks -= tick_hz
    return seconds & 0xFFFF, seconds >> 16, ticks


def transfer_speed_z80(
    bytes_done: int, elapsed_ticks: int, tick_hz: int
) -> Optional[tuple[int, bool]]:
    """Model the exact-byte live rate: (stored display value, render-as-<1)."""
    if bytes_done <= 0 or elapsed_ticks <= 0:
        return None
    numerator = bytes_done * (tick_hz // 2)
    denominator = elapsed_ticks * 512
    if numerator < denominator:
        return 0, True
    return min(99, (numerator + denominator // 2) // denominator), False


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


def div32_by8_z80(dividend: int, divisor: int) -> tuple[int, int]:
    """Model Div32By8's restoring quotient register and byte remainder."""
    if not 0 < divisor < 128:
        raise ValueError("divisor must fit the routine's bounded byte contract")
    quotient = dividend & 0xFFFFFFFF
    remainder = 0
    for _ in range(32):
        remainder = (remainder << 1) | (quotient >> 31)
        quotient = (quotient << 1) & 0xFFFFFFFF
        if remainder >= divisor:
            remainder -= divisor
            quotient |= 1
    return quotient, remainder


def completion_row_z80(
    files: int,
    directories: int,
    errors: int,
    size: str,
    seconds: int,
    average_kbs: int,
) -> str:
    """Model the fixed four-field, 64-column completion summary."""
    count3 = lambda value: f"{value:02d}" if value < 100 else f"{value:03d}"
    hours, remainder = divmod(min(seconds, 99 * 3600 + 59 * 60 + 59), 3600)
    minutes, seconds = divmod(remainder, 60)
    dirs = count3(directories) if directories < 1000 else "999+"
    fields = [" "] * 64

    def place(column: int, text: str) -> None:
        fields[column : column + len(text)] = text

    place(0, f"FILES {count3(files)} DIR {dirs} ERR {count3(errors)}")
    place(26, f"SIZE {size[:7].rstrip()}")
    place(38, f"TIME {hours:02d}:{minutes:02d}:{seconds:02d}")
    average = "<1" if average_kbs == 0xFFFF else f"{min(average_kbs, 99):>2}"
    place(53, f"AVG {average} KB/s")
    return "".join(fields)


def completion_average_z80(
    total_bytes: int, total_seconds: int, ticks: int = 0, tick_hz: int = 50
) -> int:
    """Model the completion average, including display saturation."""
    if total_bytes <= 0:
        return 0
    denominator = total_seconds * 1024
    if ticks:
        denominator += (ticks * 1024 + tick_hz - 1) // tick_hz
    if denominator <= 0:
        return 0xFF00
    return 0xFFFF if total_bytes < denominator else min(99, total_bytes // denominator)


class TestServerArithmetic(unittest.TestCase):
    def test_completion_average_uses_total_bytes_without_early_kib_truncation(self):
        self.assertEqual(completion_average_z80(512, 0), 0xFF00)
        self.assertEqual(completion_average_z80(512, 1), 0xFFFF)
        self.assertEqual(completion_average_z80(1536, 1), 1)
        self.assertEqual(completion_average_z80(10 * 1024, 2), 5)
        self.assertEqual(completion_average_z80(512, 0, 25), 1)
        self.assertEqual(completion_average_z80(100 * 1024, 0, 25), 99)
        self.assertEqual(completion_average_z80(2 * 1024 * 1024, 1), 99)
        self.assertEqual(completion_average_z80(0, 1), 0)
        stats = QUEUE_UI_SOURCE.split("QueuePrepareCompletionStats:", 1)[1].split(
            "QueueDrawInfo:", 1
        )[0]
        next_drv = (Path(__file__).resolve().parents[1] / "next_l2drv.asm").read_text(
            encoding="utf-8"
        )
        next_stats = next_drv.split("L2CompletionStats:", 1)[1].split(
            "L2TransferStats:", 1
        )[0]
        self.assertNotIn("call ShiftRightN_32", stats)
        self.assertNotIn("call ShiftRightN_32", next_stats)
        self.assertIn("ld (calc_done_lo), hl", stats)
        self.assertIn("ld (calc_total_lo), hl", stats)
        self.assertIn("L2E_COMPLETION_STATS", stats)
        self.assertIn("session_elapsed_sec", next_stats)
        self.assertIn("session_elapsed_ticks", next_stats)
        self.assertIn(".rate_min:\n    ld hl, #FFFF", stats)
        self.assertNotIn("operation_state_sd_write_ticks", QUEUE_UI_SOURCE)
        self.assertNotIn("StartSdIoTimer", NET_SOURCE)
        self.assertNotIn("StopSdIoTimer", NET_SOURCE)
        self.assertNotIn("StartSdIoTimer", ESXDOS_SOURCE)
        self.assertNotIn("StopSdIoTimer", ESXDOS_SOURCE)

    def test_completion_row_is_operation_wide_and_saturates_time(self):
        row = completion_row_z80(40, 6, 8, "14.2M", 14 * 60 + 31, 16)
        self.assertEqual(
            row,
            "FILES 40 DIR 06 ERR 08    SIZE 14.2M  TIME 00:14:31  AVG 16 KB/s",
        )
        self.assertTrue(row.startswith("FILES 40 DIR 06 ERR 08"))
        self.assertEqual(len(row), 64)
        wide = completion_row_z80(999, 1000, 999, "1998.0M", 0xFFFFFFFF, 999)
        self.assertLessEqual(len(wide), 64)
        self.assertEqual(
            wide,
            "FILES 999 DIR 999+ ERR 999SIZE 1998.0MTIME 99:59:59  AVG 99 KB/s",
        )
        self.assertTrue(wide.startswith("FILES 999 DIR 999+ ERR 999"))
        self.assertNotIn("|", wide)
        self.assertIn("ld de, (Wifi.session_elapsed_sec_hi)", QUEUE_UI_SOURCE)
        self.assertIn("call ConvertSeconds32", QUEUE_UI_SOURCE)
        self.assertIn("ld a, 99\n    ld l, 59\n    ld e, l", UI_SOURCE)
        self.assertNotIn("msg_completion_time_max", QUEUE_UI_SOURCE)
        self.assertIn("TIME 99:59:59", wide)

    def test_completion_elements_keep_one_static_distribution(self):
        cases = (
            (50, 100, 2, "800B", 5, "AVG  5 KB/s"),
            (600, 100, 20, "512K", 64, "AVG 64 KB/s"),
            (999, 2, 0, "1.4M", 999, "AVG 99 KB/s"),
        )
        for files, directories, errors, size, average, avg_field in cases:
            with self.subTest(files=files, directories=directories, size=size):
                row = completion_row_z80(
                    files, directories, errors, size, 14 * 60 + 31, average
                )
                self.assertEqual(len(row), 64)
                self.assertEqual(row[0:5], "FILES")
                self.assertEqual(row[26:30], "SIZE")
                self.assertEqual(row[38:42], "TIME")
                self.assertEqual(row[53:], avg_field)
                self.assertTrue(row.endswith("KB/s"))

    def test_div32_by8_covers_global_eta_range(self):
        for dividend, divisor in (
            (0, 1),
            (1, 1),
            (0xFFFF, 99),
            (0x10000, 16),
            (0x3FFFFF, 1),
            (0xFFFFFFFF, 99),
        ):
            with self.subTest(dividend=dividend, divisor=divisor):
                self.assertEqual(
                    div32_by8_z80(dividend, divisor),
                    divmod(dividend, divisor),
                )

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

    def test_eta_uses_global_remaining_bytes_and_saturates_hhmmss(self):
        self.assertEqual(eta_seconds_z80(1024 << 10, 512 << 10, 25), 20)
        self.assertEqual(eta_seconds_z80(2048 << 10, 256 << 10, 10), 179)
        self.assertEqual(
            eta_hms_z80(1 << 30, 512 << 20, 25),
            (5, 49, 31),
        )
        self.assertEqual(eta_hms_z80(0xFFFFFFFF, 0, 1), (99, 59, 59))
        self.assertEqual(eta_hms_z80(1024, 2048, 1), (0, 0, 0))
        self.assertIsNone(eta_seconds_z80(1024, 0, 0))
        self.assertEqual(eta_seconds_z80(1 << 20, 0, 0.25), 4096)
        self.assertEqual(eta_seconds_z80(1 << 20, 0, 150), 6)

        transfer = UI_SOURCE.split("UpdateTransferInfoAtTicks:", 1)[1].split(
            ".paint:", 1
        )[0]
        self.assertIn("ld a, (Wifi.queue_manifest_loaded)", transfer)
        self.assertIn("ld hl, (Wifi.operation_state_total_bytes)", transfer)
        self.assertIn("ld de, (Wifi.session_bytes_lo)", transfer)
        self.assertIn("ld bc, (calc_done_lo)", transfer)
        self.assertIn("call CalculateEtaSeconds", transfer)
        self.assertIn("call StoreEtaSeconds32", transfer)
        self.assertIn(".eta_file_remaining:", transfer)

        divider = UI_SOURCE.split("Div32By8:", 1)[1].split(
            "StoreEtaSeconds32:", 1
        )[0]
        self.assertIn("ld b, 32", divider)
        self.assertIn("rla\n    cp c", divider)
        renderer = QUEUE_UI_SOURCE.split("QueuePaintSpeedEta:", 1)[1].split(
            "QueueDrawScrollIndicators:", 1
        )[0]
        self.assertIn("ld a, (xfer_eta_hour)", renderer)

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
        for size in (0xFFFFFFE0, 0xFFFFFFE1, 0xFFFFFFFF):
            self.assertEqual(progress_gate_z80(size), 0xFFFF)

    def test_large_live_speed_keeps_the_full_byte_numerator(self):
        for hz in (50, 60):
            for done in (0x08000000, 0x10000000, 0x80000000, 0xFFFFFFFF):
                for ticks in (1, 0x7FFFFF, 0x800000, 0xFFFFFF):
                    with self.subTest(done=done, ticks=ticks, hz=hz):
                        expected = min(99, (done * hz + ticks * 512) // (ticks * 1024))
                        if done * hz < ticks * 1024:
                            expected = 0
                        self.assertEqual(transfer_speed_z80(done, ticks, hz)[0], expected)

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
        self.assertEqual(session_elapsed_z80(((0x00FFF0, 0x010030),)), (1, 0, 14))
        self.assertEqual(session_elapsed_z80(((0, 50),), 0xFFFF), (0, 1, 0))

        elapsed = 0x10000 + 50
        seconds, remainder = divmod(elapsed, 50)
        self.assertEqual(
            session_elapsed_z80(((0, elapsed),)),
            (seconds & 0xFFFF, seconds >> 16, remainder),
        )
        self.assertEqual(
            session_elapsed_z80(((0xFFFFFFF0, 0x000030),)),
            (1, 0, 14),
        )

    def test_live_speed_uses_exact_bytes_and_marks_sub_one(self):
        self.assertEqual(transfer_speed_z80(500, 10, 50), (2, False))
        self.assertEqual(transfer_speed_z80(500, 10, 60), (3, False))
        self.assertEqual(transfer_speed_z80(10, 50, 50), (0, True))
        self.assertEqual(transfer_speed_z80(1, 1, 50), (0, True))
        self.assertIsNone(transfer_speed_z80(500, 0, 50))

    def test_live_speed_does_not_alias_at_the_16_bit_tick_wrap(self):
        max_file = 2 * 1024 * 1024
        self.assertEqual(transfer_speed_z80(max_file, 0x10000, 50), (2, False))
        self.assertEqual(transfer_speed_z80(max_file, 0x10000, 60), (2, False))
        self.assertEqual(transfer_speed_z80(max_file, 0x20000, 50), (0, True))

        transfer = UI_SOURCE.split("UpdateTransferInfoAtTicks:", 1)[1].split(
            ".paint:", 1
        )[0]
        self.assertIn("ld de, (RATE_TICKS + 2)", transfer)
        self.assertIn("ld b, 9", transfer)
        self.assertIn("jr c, .speed_subone", transfer)
        self.assertNotIn("ld b, 10 : call ShiftRightN_32   ; HL = KB done", transfer)

    def test_live_speed_accepts_short_samples_and_preserves_last_value(self):
        transfer = UI_SOURCE.split("UpdateTransferInfoAtTicks:", 1)[1].split(
            ".eta_file_remaining:", 1
        )[0]
        self.assertIn("or h : or l : ret z", transfer)
        self.assertNotIn("cp 50", transfer)
        self.assertNotIn("stats_tick_hz", transfer.split("; Scale the byte numerator", 1)[0])
        eta_paths = UI_SOURCE.split("UpdateTransferInfoAtTicks:", 1)[1].split(
            ".paint:", 1
        )[0]
        eta = eta_paths.split(".eta_remaining:", 1)[1]
        self.assertNotIn("xfer_speed_kbs", eta)
        self.assertIn("call CalculateEtaSeconds", eta)
        self.assertIn("ld bc, (calc_done_lo)", eta)
        self.assertNotIn("ld bc, (Wifi.done_lo)", eta)
        self.assertIn('msg_speed_subone: db "<1", 0', QUEUE_UI_SOURCE)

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
