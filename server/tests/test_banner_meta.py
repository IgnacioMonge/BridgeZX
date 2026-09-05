"""Small host checks for the banner metadata and disk bar."""

from pathlib import Path
import re
import unittest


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


def disk_total_label(total: int) -> str:
    gb = total >> 21
    if gb >= 1000:
        size = "1TB"
    else:
        size = f"{gb}GB"
    prefix = " " if len(size) == 3 else ""
    return f"SD:{prefix}{size}".ljust(DISK_BAR_COL64 - DISK_FIELD_COL64)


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

    def test_title_patch_and_platform_fit_before_the_badge(self) -> None:
        boot = source("boot.asm")
        versions = (ROOT / "client/bridgezx/versions.py").read_text(encoding="utf-8")
        version = re.search(r'^SERVER_VERSION = "([^"]+)"$', versions, re.MULTILINE)
        self.assertIsNotNone(version)
        parts = re.fullmatch(r"([0-9])\.([0-9])\.([0-8])", version.group(1))
        self.assertIsNotNone(parts)
        major, minor, patch = map(int, parts.groups())
        stretch = int(re.search(r"BANNER_STRETCH_COLS = (\d+)", boot).group(1))
        patch_cell = int(re.search(r"BANNER_PATCH_CELL = (\d+)", boot).group(1))
        meta_col64 = int(re.search(r"BANNER_META_COL64 = (\d+)", boot).group(1))
        meta_cell = int(re.search(r"BANNER_META_CELL = (\d+)", boot).group(1))
        title = f"BridgeZX {major}.{minor}"
        self.assertEqual(len(title) * 6, stretch * 8)
        self.assertEqual(stretch, patch_cell)
        self.assertEqual(meta_cell, patch_cell + 1)
        self.assertEqual(meta_col64, meta_cell * 2 + 1)
        meta_cells = int(re.search(r"BANNER_META_CELLS = (\d+)", boot).group(1))
        self.assertEqual((meta_cell + meta_cells) * 8, 216)
        lines = (
            "for divMMC (esxDOS 0.8.9)",
            "for Spectrum Next (NextZXOS 2.08)",
            "M.I. MONGE GARCIA (2026)",
        )
        for line in lines:
            self.assertLessEqual(len(line), (meta_cell + meta_cells) * 2 - meta_col64)
            self.assertIn(line.split(" 0.", 1)[0].split(" 2.", 1)[0], boot)

        patch_draw = boot.split("drawBannerMeta:", 1)[1].split("drawBannerPlatform:", 1)[0]
        self.assertIn("BANNER_PATCH_COL64 = BANNER_PATCH_CELL * 2", boot)
        self.assertNotIn("IF BANNER_PATCH_LEVEL", patch_draw)
        self.assertIn("ld a, BANNER_PATCH_COL64", patch_draw)
        self.assertIn("ld a, '.'\n    call Wifi.putChar64", patch_draw)
        self.assertIn("ld a, '0' + BANNER_PATCH_LEVEL", patch_draw)
        self.assertIn("call Wifi.drawChar64", patch_draw)
        self.assertIn("ld hl, #4100 + BANNER_PATCH_CELL", patch_draw)
        self.assertIn("srl (hl)", patch_draw)
        self.assertIn("call shiftBannerCellRight", patch_draw)
        shift = boot.split("shiftBannerCellRight:", 1)[1].split(
            "drawBannerPlatform:", 1
        )[0]
        self.assertIn("srl (hl)", shift)
        self.assertIn("set 7, (hl)", shift)
        self.assertIn("res 7, (hl)", shift)
        self.assertLess(
            patch_draw.index("ld a, '.'"),
            patch_draw.index("ld a, '0' + BANNER_PATCH_LEVEL"),
        )
        self.assertNotIn("bannerPatchDigits", boot)
        self.assertNotIn("drawBannerPatchMarks", boot)

        makefile = source("Makefile")
        self.assertIn("banner_patch.inc", makefile)
        self.assertIn("banner version must be N.N.0 through N.N.8", makefile)

    def test_reduced_font_reuses_the_packed_glyphs_without_collapsing_0_8_g(self) -> None:
        queue = source("modules/queue_ui.asm")
        font = queue.split("font64_packed:", 1)[1].split("msg_destination:", 1)[0]
        packed = [int(token[1:], 16) for token in re.findall(r"#[0-9A-Fa-f]{2}", font)]
        lut = (0x00, 0x22, 0x44, 0x55, 0x66, 0x88, 0xAA, 0xCC, 0xEE, 0xFF)

        def reduced(char: str) -> tuple[int, ...]:
            glyph = packed[(ord(char) - 32) * 3 : (ord(char) - 31) * 3]
            rows = [lut[nibble] for byte in glyph for nibble in (byte >> 4, byte & 15)]
            return rows[0], rows[1], rows[2], rows[3] | rows[4], rows[5]

        patterns = {char: reduced(char) for char in "08G"}
        self.assertEqual(len(set(patterns.values())), 3)
        self.assertEqual(patterns["0"], (0x44, 0xAA, 0xAA, 0xEE, 0x44))
        self.assertEqual(patterns["8"], (0x44, 0xAA, 0x44, 0xAA, 0x44))
        self.assertEqual(patterns["G"], (0x44, 0xAA, 0x88, 0xEE, 0x44))
        self.assertIn("font64_reduced: db 0", queue)
        self.assertIn("call font64Lookup          ; row 4", queue)
        self.assertIn("call draw64Pattern         ; merged row 3+4", queue)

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
        self.assertEqual(disk_total_label(7 << 21), "SD: 7GB ")
        self.assertEqual(disk_total_label(32 << 21), "SD:32GB ")
        self.assertEqual(disk_total_label(128 << 21), "SD:128GB")
        self.assertEqual(disk_total_label(999 << 21), "SD:999GB")
        self.assertEqual(disk_total_label(1000 << 21), "SD: 1TB ")
        self.assertEqual(disk_total_label(1024 << 21), "SD: 1TB ")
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
        self.assertIn('msg_disk_prefix: db "SD:", 0', boot)
        self.assertIn('msg_disk_virtual: db "SD:virtual", 0', boot)
        self.assertNotIn("DISK_BAR_ATTR", boot)

        bar = boot.split("drawDiskUsageBar:", 1)[1].split("paintBannerMetaAttr:", 1)[0]
        self.assertIn("call Wifi.putChar64", bar)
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
            "    call EsxDOS.usedDiskQuarters",
            boot,
        )
        self.assertNotIn("drawDiskUsageCaps", boot)
        self.assertIn("ld a, DISK_BAR_COL64\n    ld (Wifi.font64_col), a", boot)
        self.assertIn("ld b, DISK_BAR_SEGMENTS", boot)
        self.assertIn("cp 10\n    jr nc, .number", boot)
        one_digit_padding = boot.split("cp 10", 1)[1].split(".number:", 1)[0]
        self.assertNotIn("call Wifi.putChar64", one_digit_padding)
        self.assertIn("ld (Wifi.font64_col), a", one_digit_padding)
        self.assertIn("cp 133", queue)
        self.assertIn(
            "db #88,#88,#88,#86,#88,#88,#86,#68,#88,#86,#66,#88,#86,#66,#68",
            queue,
        )

        # Five exact box states: solid, 3/4, 1/2, 1/4, outline.
        lut = (0x00, 0x22, 0x44, 0x55, 0x66, 0x88, 0xAA, 0xCC, 0xEE, 0xFF)
        decode = lambda packed: [
            lut[nibble]
            for byte in packed
            for nibble in (byte >> 4, byte & 15)
        ]
        self.assertEqual(decode((0x88, 0x88, 0x88)), [0xEE] * 6)
        self.assertEqual(decode((0x86, 0x88, 0x88)), [0xEE, 0xAA] + [0xEE] * 4)
        self.assertEqual(decode((0x86, 0x68, 0x88)), [0xEE, 0xAA, 0xAA, 0xEE, 0xEE, 0xEE])
        self.assertEqual(decode((0x86, 0x66, 0x88)), [0xEE, 0xAA, 0xAA, 0xAA, 0xEE, 0xEE])
        self.assertEqual(decode((0x86, 0x66, 0x68)), [0xEE, 0xAA, 0xAA, 0xAA, 0xAA, 0xEE])

        self.assertIn("ATTR_BANNER_META_TOP = 01000111b", display)
        self.assertIn("ATTR_BANNER_META_BOT = 00000111b", display)
        self.assertIn("ld c, Display.ATTR_BANNER_META_TOP", boot)
        self.assertIn("ld c, Display.ATTR_BANNER_META_BOT", boot)
        banner = boot.split("drawBannerMeta:", 1)[1].split("drawBannerPlatform:", 1)[0]
        self.assertLess(banner.index("call drawBannerPlatform"), banner.index("ld hl, msg_credit"))
        self.assertIn("ld (Wifi.font64_reduced), a", banner)
        platform_draw = boot.split("drawBannerPlatform:", 1)[1].split("drawDiskUsage:", 1)[0]
        self.assertIn("xor a\n    ld e, BANNER_META_COL64", platform_draw)
        self.assertNotIn("drawBannerCopyright:", boot)
        self.assertNotIn("metaStr1:", boot)
        self.assertNotIn("detected", boot)
        self.assertIn('msg_credit: db "M.I. MONGE GARCIA (2026)", 0', boot)
        self.assertNotIn("(C)", boot)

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
        drive_info = esx.split("queryDiskUsage:", 1)[1].split(".ok:", 1)[0]
        self.assertIn(
            "ld hl, path_buf\n"
            "    push hl : pop ix             ; external esxDOS calls take pointers in IX\n"
            "    ESX ESX_DRIVEINFO",
            drive_info,
        )
        self.assertNotIn("dir_buffer", drive_info)
        classic_usage = esx.split(".store_total:", 1)[1].split("ENDIF", 1)[0]
        self.assertIn("call refreshDiskFree", classic_usage)
        self.assertLess(esx.index("refreshDiskFree:"), esx.index("IFDEF NEXT_UART\n; A=unit"))
        self.assertIn("ESX ESX_P3DOS", esx)
        self.assertNotIn("ld sp, dir_buffer", esx)
        start = boot.split("start:", 1)[1].split("ConfigureServerPort:", 1)[0]
        self.assertLess(start.index("djnz .close_handles"), start.index("call drawBannerMeta"))
        net = source("modules/net.asm")
        preflight = net.split(".manifest_space_check:", 1)[1].split(".manifest_space_ok:", 1)[0]
        self.assertIn("call refreshDiskUsageBar", preflight)
        completion = net.split(".batch_complete_status:", 1)[1].split(".crc_fail:", 1)[0]
        self.assertLess(
            completion.index("call QueueDrawCompletionInfo"),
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
