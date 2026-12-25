"""Small host checks for the banner metadata and disk bar."""

from pathlib import Path
import re
import unittest

from test_sender_execution import SenderCpu


SERVER = Path(__file__).resolve().parents[1]
ROOT = SERVER.parent


def source(relative: str) -> str:
    return (SERVER / relative).read_text(encoding="utf-8")


DISK_FIELD_COL64 = 44
DISK_BAR_COL64 = 52
DISK_BAR_SEGMENTS = 12
DISK_FIELD_END_COL64 = 64
DISK_GLYPH_FULL = 128
DISK_GLYPH_THREE_QUARTER = 129
DISK_GLYPH_HALF = 130
DISK_GLYPH_QUARTER = 131
DISK_GLYPH_EMPTY = 132


def used_quarters(free: int, total: int, quarters: int) -> int:
    shift = 16 if total >> 24 else 8 if total >> 16 else 0
    free >>= shift
    total >>= shift
    while total > 1023:
        free >>= 1
        total >>= 1
    return 0 if not total or free >= total else quarters - free * quarters // total


def disk_total_label(total: int, drive: str = "C:>") -> str:
    gb = total >> 21
    if gb >= 1000:
        size = "1TB"
    else:
        size = f"{gb}GB"
    prefix = " " if len(size) == 3 else ""
    if drive.startswith("hd"):  # the name takes a cell more, the unit one less
        size = size[:-1]
        prefix += " "
    return f"{drive}{prefix}{size}".ljust(DISK_BAR_COL64 - DISK_FIELD_COL64)


def disk_bar_glyphs(used: int, segments: int) -> list[int]:
    result = []
    for _ in range(segments):
        if used >= 4:
            result.append(DISK_GLYPH_FULL)
            used -= 4
        elif used == 3:
            result.append(DISK_GLYPH_THREE_QUARTER)
            used = 0
        elif used == 2:
            result.append(DISK_GLYPH_HALF)
            used = 0
        elif used == 1:
            result.append(DISK_GLYPH_QUARTER)
            used = 0
        else:
            result.append(DISK_GLYPH_EMPTY)
    return result


def redrawn_disk_bar_segments(old: int, new: int, segments: int) -> list[int]:
    if old == new:
        return []
    if old < 0:
        return list(range(segments))
    return list(range(min(old, new) // 4, segments))


def manifest_crosses_disk_bar_state(
    free: int, total: int, quarters: int, displayed: int, manifest_bytes: int
) -> bool:
    """Model the pre-ACK gate; sub-sector tails stay for the final sample."""
    sectors = manifest_bytes >> 9
    return sectors > free or used_quarters(free - sectors, total, quarters) > displayed


def esxdos_version(raw: int) -> str:
    return f"{raw >> 12}.{raw >> 8 & 15}.{raw >> 4 & 15}"


class TestBannerMeta(unittest.TestCase):
    def test_esxdos_version_packing(self) -> None:
        self.assertEqual(esxdos_version(0x0873), "0.8.7")
        self.assertEqual(esxdos_version(0x0880), "0.8.8")
        self.assertEqual(esxdos_version(0x0890), "0.8.9")

    def test_version_and_platform_fit_before_the_badge(self) -> None:
        boot = source("boot.asm")
        versions = (ROOT / "client/bridgezx/versions.py").read_text(encoding="utf-8")
        version = re.search(r'^SERVER_VERSION = "([^"]+)"$', versions, re.MULTILINE).group(1)
        self.assertIn("BANNER_META_COL64 = 32\nBANNER_META_ROW = 1\n", boot)
        for platform in ("esxDOS 0.8.9", "NextZXOS 2.10"):
            self.assertLessEqual(32 + len(f"{version} ({platform})"), 57)
        self.assertIn('include "probe_version.inc"', boot)
        self.assertNotIn("BANNER_PATCH", boot)
        self.assertNotIn("banner_patch.inc", source("Makefile"))

    def test_reduced_font_reuses_the_packed_glyphs_without_collapsing_0_8_g(self) -> None:
        queue = source("modules/queue_ui.asm")
        font = source("font64_bowl.inc").split("font64_packed:", 1)[1]
        bowl = [int(token[1:], 16) for token in re.findall(r"#[0-9A-Fa-f]{2}", font)]

        def bowl_reduced(char: str) -> tuple[int, ...]:
            glyph = bowl[(ord(char) - 32) * 3 : (ord(char) - 31) * 3]
            rows = [nibble for byte in glyph for nibble in (byte >> 4, byte & 15)]
            return rows[0], rows[1], rows[2], rows[3], rows[5]

        self.assertEqual(len({bowl_reduced(char) for char in "0123456789"}), 10)
        # BridgeZX's own Z: Bow's repeats its 2; this one keeps its diagonal.
        self.assertEqual(bowl_reduced("Z"), (0xE, 0x2, 0x4, 0x8, 0xE))
        self.assertEqual(len({bowl_reduced(char) for char in "08G"}), 3)
        self.assertIn('include "font64_bowl.inc"', queue)

    def test_disk_usage_fills_the_credit_field_without_shrinking_pwd(self) -> None:
        boot = source("boot.asm")
        display = source("modules/display.asm")
        queue = source("modules/queue_ui.asm")
        field_cell = int(re.search(r"DISK_FIELD_CELL = (\d+)", boot).group(1))
        field_cells = int(re.search(r"DISK_FIELD_CELLS = (\d+)", boot).group(1))
        field_col64 = int(re.search(r"DISK_FIELD_COL64 = (\d+)", boot).group(1))
        bar_col64 = int(re.search(r"DISK_BAR_COL64 = (\d+)", boot).group(1))
        bar_segments = int(re.search(r"DISK_BAR_SEGMENTS = (\d+)", boot).group(1))
        field_end_col64 = int(re.search(r"DISK_FIELD_END_COL64 = (\d+)", boot).group(1))
        self.assertEqual(field_cell * 2, field_col64)
        self.assertEqual(field_col64 + field_cells * 2, field_end_col64)
        self.assertEqual(bar_col64 - field_col64, 8)
        self.assertEqual(bar_col64 + bar_segments, field_end_col64)
        for gb, on_next, on_classic in (
            (7, "C:> 7GB ", "hd0  7G "), (32, "C:>32GB ", "hd0 32G "),
            (128, "C:>128GB", "hd0 128G"), (999, "C:>999GB", "hd0 999G"),
            (1000, "C:> 1TB ", "hd0  1T "), (1024, "C:> 1TB ", "hd0  1T "),
        ):
            for next_uart, drive, label in ((True, "C:>", on_next), (False, "hd0", on_classic)):
                self.assertEqual(disk_total_label(gb << 21, drive), label)
                cpu = SenderCpu(next_uart, embedded=True)
                drawn = bytearray(b" " * 64)

                def put(c, drawn=drawn):
                    drawn[c.read("UI.font64_col")] = c.r[7]

                cpu.hook("clearDiskUsageField")
                cpu.hook("drawDiskUsageBar")
                cpu.hook("UI.drawChar64", put)
                cpu.write("EsxDOS.disk_total", gb << 21, 4)
                cpu.run("drawDiskUsage")
                self.assertEqual(drawn[field_col64:bar_col64].decode(), label)
        self.assertEqual(used_quarters(23 << 21, 32 << 21, 48), 14)
        self.assertEqual(
            disk_bar_glyphs(15, 12),
            [DISK_GLYPH_FULL] * 3
            + [DISK_GLYPH_THREE_QUARTER]
            + [DISK_GLYPH_EMPTY] * 8,
        )
        self.assertEqual(
            disk_bar_glyphs(10, 4),
            [DISK_GLYPH_FULL, DISK_GLYPH_FULL, DISK_GLYPH_HALF, DISK_GLYPH_EMPTY],
        )
        self.assertEqual(
            disk_bar_glyphs(5, 4),
            [DISK_GLYPH_FULL, DISK_GLYPH_QUARTER] + [DISK_GLYPH_EMPTY] * 2,
        )
        for old in range(49):
            for new in range(49):
                old_glyphs = disk_bar_glyphs(old, 12)
                new_glyphs = disk_bar_glyphs(new, 12)
                changed = [
                    index
                    for index, (before, after) in enumerate(zip(old_glyphs, new_glyphs))
                    if before != after
                ]
                redrawn = redrawn_disk_bar_segments(old, new, 12)
                self.assertTrue(set(changed) <= set(redrawn))
                if changed:
                    self.assertEqual(redrawn[0], changed[0])
                else:
                    self.assertEqual(redrawn, [])
        self.assertEqual(redrawn_disk_bar_segments(-1, 7, 12), list(range(12)))
        for quarters in (44, 48, 52):
            for total in (65535, 65536, (1 << 24) - 1, 1 << 24, (1 << 32) - 1):
                for free in range(0, total + 1, max(1, total // 97)):
                    exact = 0 if free >= total else quarters - free * quarters // total
                    self.assertLessEqual(abs(used_quarters(free, total, quarters) - exact), 1)
        self.assertIn("call EsxDOS.usedDiskQuarters", boot)
        self.assertNotIn("DISK_BAR_ATTR", boot)

        bar = boot.split("drawDiskUsageBar:", 1)[1].split("; disk_total contains", 1)[0]
        self.assertIn("call UI.putChar64", bar)
        self.assertIn("sub 4\n    jr nc, .full", bar)
        self.assertIn("add a, DISK_GLYPH_FULL", bar)
        self.assertIn("cp c\n    ret z", boot)
        self.assertIn("call drawDiskUsageBarSegments", boot)
        self.assertIn(
            "rrca\n"
            "    rrca\n"
            "    ld b, a\n"
            "    ld a, (disk_bar_max_quarters)\n"
            "    push bc\n"
            "    ENDIF\n"
            "    call EsxDOS.usedDiskQuarters",
            boot,
        )
        self.assertNotIn("drawDiskUsageCaps", boot)
        self.assertIn("ld a, DISK_BAR_COL64\n    ld (UI.font64_col), a", boot)
        self.assertIn("ld b, DISK_BAR_SEGMENTS", boot)
        self.assertIn("cp 10\n    jr nc, .number", boot)
        one_digit_padding = boot.split("cp 10", 1)[1].split(".number:", 1)[0]
        self.assertNotIn("call UI.putChar64", one_digit_padding)
        self.assertIn("ld (UI.font64_col), a", one_digit_padding)
        boxes = queue.split("; Disk usage boxes:", 1)[1].splitlines()[1]
        packed = [int(x, 16) for x in re.findall(r"#([0-9A-Fa-f]{2})", boxes)]
        rows = [n for byte in packed for n in (byte >> 4, byte & 15)]
        self.assertEqual(len(rows), 30)
        for empty in range(5):  # outline sides above the bottom-up fill
            self.assertEqual(rows[6 * empty:6 * empty + 6],
                             [14] + [10] * empty + [14] * (5 - empty))

        banner = boot.split("drawBannerMeta:", 1)[1].split("drawBannerPlatform:", 1)[0]
        self.assertIn("call drawBannerPlatform", banner)
        self.assertIn("ld (UI.font64_reduced), a", banner)
        self.assertIn("BANNER_META_Y_OFFSET = -1", boot)
        self.assertNotIn("msg_credit", boot)
        self.assertNotIn("paintBannerMetaAttr:", boot)

        left_cells = int(re.search(r"TOP_STATUS_LEFT_CELLS = (\d+)", queue).group(1))
        destination_max = int(re.search(r"DEST_NAME_MAX = (\d+)", queue).group(1))
        self.assertEqual(destination_max, 19)
        self.assertEqual(15 + 1 + 5 + len("  > ") + destination_max, left_cells * 2)
        self.assertNotIn("msg_listening_on", queue)
        self.assertNotIn("QueueDrawCredit", queue)
        self.assertNotIn("msg_credit", queue)

    def test_target_specific_calls_are_safe(self) -> None:
        esx = source("modules/esxdos.asm")
        boot = source("boot.asm")
        query = esx.split("queryDosVersion:", 1)[1].split("queryDiskUsage:", 1)[0]
        self.assertIn("ZESARUX_ESXDOS_VERSION = #0850", esx)
        self.assertIn("ld hl, ZESARUX_ESXDOS_VERSION", query)
        self.assertLess(query.index("disk_virtual"), query.index("ESX ESX_DOSVERSION"))
        self.assertLess(query.index("disk_total"), query.index("ESX ESX_DOSVERSION"))
        self.assertIn("ESX ESX_DRIVEINFO", esx)
        # Classic reads the mounted drives of esxDOS (test_classic_drives) into
        # send_tx_buffer (2 KiB) so many drives never overflow into dir_buffer.
        drive_info = esx.split("queryDiskUsage:", 1)[1].split("nextDriveEntry:", 1)[0]
        self.assertIn("ld hl, send_tx_buffer\n    ESX ESX_DRIVEINFO", drive_info)
        self.assertNotIn("dir_buffer", drive_info)
        # Next asks the driver for the card of the default drive (test_next_drives).
        self.assertIn("call @L2.Far : db L2E_DRIVE", esx)
        self.assertNotIn("ld sp, dir_buffer", esx)
        platform = boot.split("drawBannerPlatform:", 1)[1].split("drawDiskUsage:", 1)[0]
        # Long-name detection runs once at startup and only on esxDOS 0.9.0+.
        self.assertLess(
            platform.index("call EsxDOS.queryDosVersion"),
            platform.index("cp #09                      ; long names start with esxDOS 0.9.0\n"
                           "        jr c, .version\n"),
        )
        start = boot.split("start:", 1)[1].split("ConfigureServerPort:", 1)[0]
        self.assertLess(start.index("djnz .close_handles"), start.index("call drawBannerMeta"))
        net = source("modules/net.asm")
        preflight = net.split(".manifest_space_check:", 1)[1].split(".manifest_space_ok:", 1)[0]
        self.assertIn("call refreshDiskUsageBar", preflight)
        completion = net.split(".batch_complete_status:", 1)[1].split(".crc_fail:", 1)[0]
        self.assertLess(
            completion.index("call UI.QueueDrawCompletionInfo"),
            completion.index("call queryAndRefreshDiskUsageBar"),
        )
        self.assertLess(
            completion.index("call queryAndRefreshDiskUsageBar"),
            completion.index("call OperationStateInit"),
        )
        refresh = boot.split("queryAndRefreshDiskUsageBar:", 1)[1].split(
            "refreshDiskUsageBar:", 1
        )[0]
        self.assertIn("call EsxDOS.refreshDiskFree\n    ret c", refresh)

    def test_intermediate_disk_query_runs_only_on_a_visual_transition(self) -> None:
        for quarters in (44, 48, 52):
            total = quarters * 61 + 7  # below normalization: exact sector boundary
            for free in range(1, total + 1):
                displayed = used_quarters(free, total, quarters)
                if displayed == quarters:
                    continue
                sectors = next(
                    count
                    for count in range(1, free + 1)
                    if used_quarters(free - count, total, quarters) > displayed
                )
                self.assertFalse(
                    manifest_crosses_disk_bar_state(
                        free, total, quarters, displayed, sectors * 512 - 1
                    )
                )
                self.assertTrue(
                    manifest_crosses_disk_bar_state(
                        free, total, quarters, displayed, sectors * 512
                    )
                )

    def test_intermediate_disk_query_stays_in_the_pre_reply_idle_window(self) -> None:
        boot = source("boot.asm")
        net = source("modules/net.asm")
        gate = boot.split("maybeQueryAndRefreshDiskUsageBar:", 1)[1].split(
            "; A=occupied quarter-segments", 1
        )[0]
        self.assertIn("ld hl, (queue_buf + 6)", gate)
        self.assertIn("ld b, 9\n    call Wifi.ShiftRightN_32", gate)
        self.assertIn("call EsxDOS.usedDiskQuarters", gate)
        self.assertIn("cp c\n    ret nc", gate)
        self.assertIn("jp queryAndRefreshDiskUsageBar", gate)
        self.assertNotIn("ESX_GETFREE", gate)
        self.assertEqual(net.count("call maybeQueryAndRefreshDiskUsageBar"), 2)

        success = net.split(".finalize_not_upd:", 1)[1].split(
            "call QueueMarkCurrentOk", 1
        )[0]
        self.assertLess(
            success.index("ld a, (operation_state_final_manifest)"),
            success.index("call maybeQueryAndRefreshDiskUsageBar"),
        )
        self.assertLess(
            success.index("call maybeQueryAndRefreshDiskUsageBar"),
            success.index("call sendAck"),
        )
        failed = net.split(".crc_fail_last_status:", 1)[1].split(
            ".crc_fail_batch_end:", 1
        )[0]
        self.assertLess(
            failed.index("ld a, (operation_state_final_manifest)"),
            failed.index("call maybeQueryAndRefreshDiskUsageBar"),
        )
        self.assertIn("ld a, (operation_state_active)", failed)
        self.assertLess(
            failed.index("call maybeQueryAndRefreshDiskUsageBar"),
            failed.index("call sendNak"),
        )

        completion = net.split(".batch_complete_status:", 1)[1].split(
            ".crc_fail:", 1
        )[0]
        self.assertIn("call queryAndRefreshDiskUsageBar", completion)


if __name__ == "__main__":
    unittest.main()
