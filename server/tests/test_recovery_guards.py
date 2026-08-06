"""Static guards for recovery paths that are easy to regress in Z80 ASM."""

from pathlib import Path
import re
import unittest

SERVER = Path(__file__).resolve().parents[1]


def section(relative: str, start: str, end: str) -> str:
    text = (SERVER / relative).read_text(encoding="utf-8")
    return text.split(start, 1)[1].split(end, 1)[0]


def constant_value(source: str, name: str) -> int:
    match = re.search(
        rf"^\s*{re.escape(name)}\s*=\s*(?:#([0-9A-Fa-f]+)|0x([0-9A-Fa-f]+)|([0-9]+))",
        source,
        re.MULTILINE,
    )
    if not match:
        raise AssertionError(f"missing numeric constant: {name}")
    value = next(group for group in match.groups() if group is not None)
    return int(value, 16 if match.group(1) or match.group(2) else 10)


class TestRecoveryGuards(unittest.TestCase):
    def test_next_server_enables_28mhz_and_guards_230400_transition(self):
        next_uart = (SERVER / "drivers/next.asm").read_text(encoding="utf-8")
        boot = (SERVER / "boot.asm").read_text(encoding="utf-8")
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        setup = section("modules/net.asm", "setup_im2:", ".isr_data:")
        turbo = section("drivers/next.asm", "enableTurbo:", "; INIT")
        restart = section(
            "modules/net.asm", "RestartUpdatedPayload:", "restart_blob_src:"
        )
        reset = section("modules/net.asm", "Wifi_ResetESP:", ".readBcUntilDeadline:")
        transition = section("modules/net.asm", "Enable230400:", "Normalize115200:")
        self.assertIn("call @Uart.enableTurbo", setup)
        self.assertIn("NEXTREG_CPU_SPEED  = #07", next_uart)
        self.assertIn("or #03", turbo)
        self.assertIn("call setBaud115200", next_uart)
        self.assertIn("dw 122, 124, 128, 130, 135, 139, 143, 117", next_uart)
        self.assertIn("call Wifi.Enable230400", boot)
        self.assertIn("call Wifi.init\n    jr .ready", boot)
        self.assertIn("call @Uart.setBaud230400", net)
        self.assertIn("call @Uart.espHardReset", net)
        self.assertLess(
            reset.index("call @Uart.espHardReset"),
            reset.index("ld hl, msg_at_rst"),
        )
        self.assertIn("call Wifi_RestoreListen\n    ret", transition)
        self.assertIn("call Normalize115200", restart)
        self.assertIn("ret c", restart)

    def test_next_passive_recovery_is_bounded(self):
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        passive = section("modules/net.asm", ".passiveRequest:", "; TIGHT RECV LOOP")
        slow = section("modules/net.asm", ".waitIPD_slow:", ".waitIPD_gotByte:")
        self.assertIn("PASSIVE_RETRIES  = 3", net)
        self.assertIn("cp 'I'\n    jp z, .passiveGotIpd", passive)
        self.assertIn("call .passiveMatchLong", passive)
        self.assertIn("jp .passiveRetryOrWait", passive)
        self.assertIn('db "IPRECVDATA", 0', passive)
        self.assertNotIn("call matchSeq", passive)
        self.assertIn("ld a, (passive_recovery_used)", slow)
        self.assertIn("ld (passive_recovery_used), a", slow)
        self.assertIn("jp .passiveRequest", slow)
        self.assertIn("jp Wifi_PayloadTimeoutAbort", slow)
        self.assertEqual(net.count("ld (passive_recovery_used), a"), 2)
        self.assertIn("passive_recovery_used = passive_retry_count + 1", net)

    def test_next_stats_follow_the_frame_irq_rate(self):
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        util = (SERVER / "modules/util.asm").read_text(encoding="utf-8")
        ui = (SERVER / "modules/ui.asm").read_text(encoding="utf-8")
        setup = section("modules/net.asm", "ReadStatsTickHz:", ".isr_data:")
        self.assertIn("ld a, #05", setup)
        self.assertIn("and #04", setup)
        self.assertIn("ld a, 50", setup)
        self.assertIn("ld a, 60", setup)
        self.assertIn("call ReadStatsTickHz", setup)
        self.assertIn("ld a, (stats_tick_hz)", util)
        self.assertGreaterEqual(ui.count("ld a, (stats_tick_hz)"), 3)
        for tick_hz in (50, 60):
            scale = tick_hz // 2
            self.assertEqual(512 * scale // (600 // 2), 512 * tick_hz // 600)
        self.assertLessEqual(2048 * (60 // 2), 0xFFFF)

    def test_uart_init_flush_is_bounded(self):
        body = section("drivers/divmmc.asm", "init:", "; WRITE")
        self.assertIn("ld b, 0", body)
        self.assertIn("djnz .flush\n    or a", body)
        self.assertNotIn("jr c, .flush", body)

    def test_ack_is_not_retried_after_an_ambiguous_send(self):
        text = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        self.assertNotIn(".retry_ack:", text)
        self.assertNotIn("call c, .retry_ack", text)

    def test_reply_payload_stays_balanced_on_both_exits(self):
        text = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        body = section("modules/net.asm", "sendReply4:", "ack_cipsend:")
        self.assertNotIn("reply_payload_ptr", text)
        self.assertIn("push hl", body)
        self.assertIn(".fail:\n    pop hl\n    scf", body)
        self.assertIn(
            ".sendPayload:\n"
            "    pop hl\n"
            "    jp espSendZ",
            body,
        )
        self.assertIn("ld hl, ack_cipsend : call espSendZ\n    jr c, .fail", body)
        self.assertNotIn("checkOkErr", body)
        self.assertIn("call StartAtTimeout", body)
        self.assertIn("call readByteDeadline", body)
        self.assertNotIn("readByteShortTimeout", body)
        self.assertIn("cp 'l' : jr z, .fail      ; \"link is not\"\n    jr .waitPrompt", body)
        self.assertNotIn("jr .fail                  ; +IPD arriving", body)

    def test_at_helpers_propagate_uart_send_failure(self):
        body = section("modules/net.asm", "espSendAtCmdZ:", "; matchSeq")
        self.assertIn("call espSendZ\n    pop hl\n    ret c", body)
        self.assertIn("espSendCmdZ:\n    call espSendZ\n    ret c", body)

    def test_wait_parser_only_accepts_validated_socket_ids(self):
        wait = section("modules/net.asm", ".waitIPD_gotByte:", ".maybeReady:")
        closed = section("modules/net.asm", ".maybeClosedPrefix:", ".maybeClosed:")
        self.assertIn(
            "IFDEF NEXT_UART\n"
            "    jp .maybeClosedPrefix\n"
            "    ELSE\n"
            "    ld (incoming_socket_id), a",
            wait,
        )
        self.assertIn("cp ','", closed)
        self.assertIn("cp 'C'", closed)
        self.assertIn("ld (incoming_socket_id), a\n    jr .maybeClosed", closed)

    def test_close_all_connections_reuses_one_command_buffer(self):
        text = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        body = section("modules/net.asm", "closeAllConnections:", "; COMUNICACIÓN AT")
        self.assertNotIn("msg_at_close5", text)
        self.assertEqual(body.count("call espSendCmdZ"), 1)
        self.assertIn(
            "ld a, '5'\n.loop:\n    ld (msg_at_close_id + 12), a",
            body,
        )
        self.assertIn("cp '5'\n    jr nz, .next\n    ld a, '0'", body)

    def test_loader_preserves_primary_diagnostic(self):
        body = section("brzx_loader.asm", "load_failed:", "print_msg:")
        self.assertLess(body.index("ld (read_ptr), hl"), body.index("payload_backup_abs"))
        self.assertGreater(body.index("ld hl, (read_ptr)"), body.rindex("call open_payload"))

    def test_loader_restores_rom_iy_before_printing(self):
        body = section("brzx_loader.asm", "print_msg:", "payload_path_abs:")
        self.assertLess(body.index("ld iy, #5C3A"), body.index("rst #10"))
        self.assertIn("jr .loop", body)

    def test_manifest_keeps_every_failed_entry(self):
        text = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        remember = section("modules/queue_ui.asm", "QueueRememberCurrentFail:", "; Soft-update")
        redraw = section("modules/queue_ui.asm", "QueueDrawManifestPage:", "QueueVisibleRowForIndex:")
        self.assertNotIn("queue_failed_idx", text)
        self.assertIn("set 7, (hl)", remember)
        self.assertIn("and #7F", redraw)
        self.assertIn("and #80", redraw)

    def test_file_results_only_color_marker_and_crc(self):
        completed = section(
            "modules/queue_ui.asm",
            "QueueMarkCurrentDone:",
            "; Fatal/cancelled current file",
        )
        marker = section(
            "modules/queue_ui.asm",
            "QueueDrawResultMarkerAtRow:",
            "; A=row, C=attribute. FAIL",
        )
        clear_marker = section(
            "modules/queue_ui.asm",
            "QueueClearMarkerAtRow:",
            "; A=row, E=ULA attribute column",
        )
        clear_rect = section(
            "modules/queue_ui.asm",
            "QueueClearRect8:",
            "; A=row — clear the complete",
        )
        entry_attr = section(
            "modules/queue_ui.asm",
            "QueueAttrForEntry:",
            "QueueRowForIndex:",
        )
        error = section(
            "modules/queue_ui.asm",
            "QueueMarkCurrentError:",
            "; Persist CRC failure",
        )
        abort = section(
            "modules/net.asm",
            "generic_abort_status:",
            "; --- Entry points for abort ---",
        )

        self.assertIn("ld c, #47\n    push af\n    call Display.setAttr", completed)
        self.assertIn("call QueueSetCrcAttrAtRow", completed)
        self.assertIn("call QueueDrawResultMarkerAtRow", completed)
        self.assertIn("ld hl, queue_result_marker_bitmap", marker)
        self.assertIn("db #00, #00, #30, #78, #78, #30, #00, #00", marker)
        self.assertIn("ld (font64_y), a", marker)
        self.assertIn("ld (font64_y_offset), a", marker)
        self.assertNotIn("drawChar64", marker)
        self.assertNotIn("'o'", marker)
        self.assertIn("ld c, 1\n    call QueueClearRect8", clear_marker)
        self.assertIn("xor a\n.byte:\n    ld (hl), a", clear_rect)
        self.assertNotIn("and #F0", clear_marker)
        self.assertNotIn("#44", entry_attr)
        self.assertNotIn("#42", entry_attr)
        self.assertIn("call QueueMarkCurrentError", abort)
        self.assertIn("ld a, (queue_marker_idx)", error)
        self.assertIn("ld c, #47\n    push af\n    call Display.setAttr", error)

    def test_active_marker_is_one_pixel_left_arrow(self):
        fallback = section(
            "modules/queue_ui.asm", "QueueDrawCurrentFile:", "QueueMarkCurrentOk:"
        )
        soft = section(
            "modules/queue_ui.asm",
            "QueueSoftHighlightCurrent:",
            "; A=row, C=attr — set only",
        )
        marker = section(
            "modules/queue_ui.asm",
            "QueueDrawActiveMarkerAtRow:",
            "; A=row, E=ULA attribute column",
        )

        self.assertIn("call QueueDrawActiveMarkerAtRow", fallback)
        self.assertIn("jr QueueDrawActiveMarkerAtRow", soft)
        self.assertIn("db #00, #00, #10, #08, #04, #08, #10, #00", marker)

    def test_font64_packed_nibbles_fit_lut(self):
        lut = section("modules/queue_ui.asm", "font64_lut:", "font64_packed:")
        packed = section("modules/queue_ui.asm", "font64_packed:", "endmodule")
        lut_size = len(re.findall(r"#[0-9A-Fa-f]{2}", lut))
        values = [int(value, 16) for value in re.findall(r"#([0-9A-Fa-f]{2})", packed)]
        highest_nibble = max(
            nibble for value in values for nibble in (value >> 4, value & 0x0F)
        )
        self.assertLess(highest_nibble, lut_size)

    def test_partial_write_has_distinct_diagnostic(self):
        body = section("modules/esxdos.asm", ".partial_write:", ".fwrite_err_ptr:")
        self.assertIn("msg_fwrite_partial", body)
        self.assertNotIn("ld a, #FF", body)

    def test_esxdos_does_not_depend_on_wifi_or_display(self):
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        self.assertNotIn("@Wifi.", esx)
        self.assertNotIn("Display.", esx)
        self.assertNotIn("printMsg", esx)
        self.assertIn("setFilenameFromWifi:", esx)

    def test_progress_bars_have_ula_safe_color_states(self):
        ui = (SERVER / "modules/ui.asm").read_text(encoding="utf-8")
        queue = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        global_bar = section("modules/ui.asm", "; GLOBAL PROGRESS", "InitProgressGate:")
        global_cell = section("modules/ui.asm", "PaintTotalBarCell:", "InitProgressGate:")
        mini_bar = section(
            "modules/queue_ui.asm",
            "; Per-file PROGRESS minibar",
            "QueueClearMiniBarAtRow:",
        )
        completed_row = section(
            "modules/queue_ui.asm",
            "QueueMarkCurrentDone:",
            "; Persist CRC failure",
        )

        self.assertIn("BAR_BLOCKS = 32", ui)
        self.assertNotIn("BAR_STEP_BASE", global_bar)
        self.assertIn("BAR_HEIGHT = 8", global_bar)
        self.assertIn("BAR_PAIR_PATTERN = #EE", global_bar)
        self.assertIn("ATTR_BAR_PENDING = #01", global_bar)
        self.assertIn("ATTR_BAR_DONE = #44", global_bar)
        self.assertIn("ATTR_BAR_HEAD = #46", global_bar)
        self.assertNotIn("BAR_LEFT_PATTERN", global_bar)
        self.assertNotIn("BAR_RIGHT_PATTERN", global_bar)
        self.assertNotIn("bit 0, a", global_bar)
        self.assertIn("ld b, BAR_HEIGHT", global_cell)
        self.assertNotIn("xor a", global_cell)

        self.assertIn("QUEUE_MINIBAR_HEIGHT = 6", queue)
        self.assertIn("QUEUE_MINIBAR_PATTERN = #EE", queue)
        self.assertIn("ATTR_MINIBAR_PENDING = #01", queue)
        self.assertIn("ATTR_MINIBAR_DONE = #44", queue)
        self.assertIn("ATTR_MINIBAR_HEAD = #46", queue)
        self.assertIn("ld c, QUEUE_MINIBAR_HEIGHT", mini_bar)
        self.assertIn("QUEUE_MINIBAR_COL = 28", queue)
        self.assertIn("QUEUE_MINIBAR_BYTES = 11", queue)
        self.assertIn("call QueueClearMiniBarAtRow", completed_row)
        self.assertNotIn("call nz, QueueClearMiniBarAtRow", completed_row)
        self.assertIn(
            'db "NO  FILENAME                PROGRESS                SIZE    CRC"',
            queue,
        )

        for completed in range(12):
            cells = ["green"] * completed
            if completed < 11:
                cells.append("yellow-pair")
            cells.extend(["blue"] * (11 - len(cells)))
            self.assertEqual(len(cells), 11)
            self.assertEqual(cells.count("yellow-pair"), completed < 11)

        for blocks in range(33):
            cells = ["green"] * blocks
            if blocks < 32:
                cells.append("yellow-pair")
            cells.extend(["blue"] * (32 - len(cells)))
            self.assertEqual(len(cells), 32)
            self.assertEqual(cells.count("yellow-pair"), blocks < 32)

    def test_transfer_info_is_magenta(self):
        info = section("modules/queue_ui.asm", "QueueDrawInfo:", "QueueDrawCurrentFile:")
        self.assertGreaterEqual(info.count("#43"), 3)
        self.assertNotIn("#45", info)

    def test_abort_status_has_no_single_height_flash(self):
        status = section("modules/display.asm", "showStatus:", "clearRow:")
        abort = section("modules/net.asm", "generic_abort_status:", "; --- Entry points")
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")

        hide = "ld a, #40\n    ld (currentAttr), a"
        restore = "pop af\n    ld (currentAttr), a"
        self.assertLess(status.index(hide), status.index("call putStr"))
        self.assertLess(status.index("call putStr"), status.index(restore))
        self.assertEqual(abort.count("call Display.showStatus"), 1)
        self.assertNotIn("call showPressKey", abort)
        self.assertNotIn("msg_status_canceling", net)
        self.assertIn("call WaitNetworkOrRecv", abort)
        self.assertNotIn("call WaitKeyOrNetwork", abort)
        self.assertNotIn("call WaitKey\n", abort)
        self.assertLess(
            abort.index("call WaitNetworkOrRecv"),
            abort.index("call Wifi_FlushSilence"),
        )

    def test_batch_total_is_limited_to_two_digits(self):
        body = section("modules/net.asm", ".phase2:", ".phase3:")
        self.assertIn("cp 100 : jp nc, Wifi_ProtoAbort", body)

    def test_manifest_disk_rejection_sends_er_before_pausing(self):
        full = section("modules/net.asm", ".manifest_disk_full:", ".manifest_disk_query:")
        query = section("modules/net.asm", ".manifest_disk_query:", ".badFn:")
        pause = section("modules/net.asm", ".diskAbort:", ".space_ok:")
        self.assertLess(full.index("call sendNak"), full.index("jp .err_disk_full_mode"))
        self.assertLess(query.index("call sendNak"), query.index("jp .err_disk_query_mode"))
        self.assertIn("scf", full)
        self.assertIn("scf", query)
        self.assertIn("call Wifi_FlushSilence", pause)
        self.assertIn("jp c, WaitNetworkResetToRecv", pause)
        self.assertIn("call ResetActiveSocket\n    jp Wifi_FullRestoreWait", pause)
        self.assertNotIn("jp WaitKeyResetToRecv", pause)
        restore = section("modules/net.asm", "Wifi_FullRestoreWait:", "; --- Entry points")
        self.assertIn("call Wifi_RestoreListen", restore)
        self.assertIn("call WaitNetworkOrRecv", restore)
        self.assertLess(restore.index("call Wifi_RestoreListen"), restore.index("call WaitNetworkOrRecv"))

    def test_legacy_file_path_does_not_scan_fat_mid_stream(self):
        file_path = section("modules/net.asm", ".p3_file:", ".space_normal_file:")
        manifest = section(
            "modules/net.asm", ".manifest_complete:", ".manifest_invalid:"
        )
        disk = section(
            "modules/esxdos.asm", "checkDiskSpace:", "; Comprobar límite de tamaño"
        )

        self.assertNotIn("call EsxDOS.checkDiskSpace", file_path)
        self.assertIn("call EsxDOS.checkDiskSpace", manifest)
        self.assertIn("ld a, @EsxDOS.BIN_PATH_DRIVE", manifest)
        self.assertIn(".manifest_current_drive:\n    ld a, '*'", manifest)
        self.assertIn("call IsAutoUpdateAtHL", manifest)
        self.assertLess(
            manifest.index("ld a, @EsxDOS.BIN_PATH_DRIVE"),
            manifest.index("call EsxDOS.checkDiskSpace"),
        )
        self.assertTrue(disk.startswith("\n    push af"))
        self.assertNotIn("ld a, '*'", disk)

    def test_invalid_manifest_paths_reply_only_after_payload_boundary(self):
        complete = section("modules/net.asm", ".manifest_complete:", ".badFn:")
        starter = section("modules/net.asm", "StartQueueManifest:", "; Bind each")
        invalid_start = starter.split(".invalid:", 1)[1]
        discard = section("modules/net.asm", ".discard_complete:", ".manifest_payload:")
        manifest_discard = section(
            "modules/net.asm", ".discard_not_update:", ".discard_protected:"
        )

        self.assertIn("jr c, .manifest_invalid", complete)
        self.assertIn(
            ".manifest_invalid:\n    call sendNak\n    jp c, Wifi_ProtoAbort\n    jp recv_keep_ui",
            complete,
        )
        self.assertIn("jr nz, .invalid", starter)
        self.assertIn("jr nc, .invalid", starter)
        self.assertIn("ld a, 2\n    ld (discard_mode), a", invalid_start)
        self.assertIn("ld a, 4\n    ld (hdr_phase), a\n    ret", invalid_start)
        self.assertNotIn("sendNak", invalid_start)
        self.assertNotIn("ld hl, queue_buf", invalid_start)
        self.assertNotIn("ld (manifest_ptr)", invalid_start)
        self.assertNotIn("ld (manifest_mode)", invalid_start)
        self.assertIn(
            "ld a, (discard_mode)\n    cp 2\n    jr nz, .discard_protected",
            discard,
        )
        self.assertIn(
            "call sendNak\n    jp c, Wifi_ProtoAbort\n    jp recv_keep_ui",
            manifest_discard,
        )

    def test_live_payload_is_protected_but_update_temp_is_not(self):
        protected = section("modules/esxdos.asm", "checkProtectedDir:", "; Compara directorio")
        esxdos = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")

        self.assertIn("cp '/'\n    jr z, .rooted", protected)
        self.assertIn("cp ':'\n    jr nz, .is_protected", protected)
        self.assertIn("cp 'Z' + 1\n    jr nc, .is_protected", protected)
        self.assertIn("cp '/'\n    jr nz, .is_protected", protected)
        self.assertIn("ld de, prot_bin", protected)
        self.assertIn("ld de, live_payload_name", protected)
        self.assertIn("cp '/'\n    jr nz, .not_protected", protected)
        self.assertIn("cp 'a'\n    jr c, .cmp_live_char", protected)
        self.assertIn("cp 'z' + 1\n    jr nc, .cmp_live_char", protected)
        self.assertIn("db \"BRZX.BIN\", 0", esxdos)
        self.assertIn("db \"BRZXN.BIN\", 0", esxdos)
        self.assertIn("db \"/BIN/BRZX.NEW\", 0", esxdos)
        self.assertIn("db \"/BIN/BRZXN.NEW\", 0", esxdos)

    def test_crc_failure_finishes_status_before_er(self):
        crc = section("modules/net.asm", ".crc_fail_after_del:", ".crc_fail_link_dead:")
        send = crc.index("call sendNak")

        self.assertLess(crc.index("call Display.showStatus"), send)
        self.assertNotIn("call Display.showStatus", crc[send:])
        self.assertNotIn("call showStatusFail", crc[send:])

    def test_manifest_page_does_not_parse_without_manifest(self):
        page = section("modules/queue_ui.asm", "QueueDrawManifestPage:", "QueueVisibleRowForIndex:")

        self.assertTrue(page.startswith("\n    ld a, (queue_manifest_loaded)\n    or a\n    ret z"))

    def test_bad_update_prefix_drains_before_er(self):
        payload = section("modules/net.asm", ".payload:", ".discard_complete:")
        discard = section("modules/net.asm", ".discard_complete:", ".manifest_payload:")

        self.assertIn("jr nc, .update_prefix_ok", payload)
        self.assertIn("ld (discard_mode), a", payload)
        self.assertIn("ld a, (update_mode)\n    or a\n    jr z, .discard_not_update", discard)
        self.assertLess(discard.index("call EsxDOS.deleteUpdateTemp"), discard.index("call sendNak"))
        self.assertIn("jp recv_keep_ui", discard)

    def test_recv_keep_ui_clears_reply_state(self):
        recv = section("modules/net.asm", "recv_keep_ui:", "recv_no_ui:")
        zero = section(
            "modules/net.asm", "recv_zero_start =", "; --- Variables NOT cleared"
        )

        self.assertIn("ld hl, recv_zero_start", recv)
        self.assertIn("ld bc, recv_zero_end - recv_zero_start - 1\n    ldir", recv)
        for state in ("discard_mode", "file_opened", "update_mode"):
            self.assertIn(f"{state}", zero)
        shell = section(
            "modules/queue_ui.asm", "QueueResetShellState:", "QueueDrawShell:"
        )
        self.assertIn("ld (update_mode), a", shell)

    def test_connection_and_errors_keep_bottom_status(self):
        initial = section(
            "modules/queue_ui.asm", "QueueDrawInitialShell:", "QueueResetShellState:"
        )
        recv = section("modules/net.asm", "recv:", "recv_keep_ui:")
        disk = section("modules/net.asm", ".err_size_limit:", ".space_ok:")
        protected = section("modules/net.asm", ".discard_complete:", ".manifest_payload:")
        press = section("modules/ui.asm", "showPressKey:", "msg_press_key:")

        self.assertIn("jp showStatusConnecting", initial)
        self.assertIn("call Wifi_UiResetToWaiting", recv)
        self.assertIn("call Display.showStatus", disk)
        self.assertNotIn("call Wifi_UiResetToWaiting", disk)
        self.assertIn("jp QueueDrawTopStatus", press)
        self.assertIn("call Display.showStatus", protected)

    def test_batch_completion_keeps_labeled_session_summary(self):
        batch = section("modules/net.asm", ".batch_complete:", ".crc_fail:")
        queue = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        util = (SERVER / "modules/util.asm").read_text(encoding="utf-8")
        summary = section(
            "modules/queue_ui.asm", "QueueDrawCompletionInfo:", "QueueDrawInfo:"
        )
        stats = section(
            "modules/queue_ui.asm", "QueuePrepareCompletionStats:", "QueueDrawInfo:"
        )
        failed = section(
            "modules/queue_ui.asm", "QueueMarkCurrentFail:", "QueueMarkCurrentDone:"
        )
        timing = section("modules/net.asm", ".space_opened:", ".payload:")
        success = section("modules/net.asm", ".finalize_not_upd:", ".update_success:")
        failed_batch = section(
            "modules/net.asm", ".crc_fail_after_del:", ".crc_fail_batch_end:"
        )
        ui = (SERVER / "modules/ui.asm").read_text(encoding="utf-8")

        self.assertLess(
            batch.index("call QueueClearLowerPanel"),
            batch.index("call nz, QueueDrawCompletionInfo"),
        )
        self.assertLess(
            batch.index("call nz, QueueDrawCompletionInfo"),
            batch.index("call Display.showStatus"),
        )
        self.assertIn("session_failed_files", summary)
        self.assertIn("call DrawByte2_64", summary)
        self.assertIn("call QueuePrepareCompletionLayout", summary)
        self.assertEqual(summary.count("call QueueDrawCompletionGap"), 3)
        self.assertIn("ld a, 19\n    jp drawSeparatorRow", summary)
        for symbol in (
            "completion_size_chars",
            "completion_gap_width",
            "completion_gap_extra",
            "QueuePrepareCompletionLayout:",
            "QueueDrawCompletionGap:",
        ):
            self.assertIn(symbol, queue)
        for label in (
            "msg_completion_files",
            "msg_completion_fail",
            "msg_completion_size",
            "msg_completion_time",
            "msg_completion_avg",
            "msg_completion_speed_unit",
        ):
            self.assertIn(label, queue)
        self.assertLess(failed.index("inc (hl)"), failed.index("call QueueRememberCurrentFail"))
        self.assertIn("ld (session_elapsed_sec), hl", timing)
        self.assertIn("ld (session_elapsed_sec_hi), hl", timing)
        self.assertIn("ld (session_elapsed_ticks), a", timing)
        self.assertIn("ld bc, 50", util)
        self.assertIn("ld de, (xfer_start_frames)\n    or a\n    sbc hl, de", util)
        self.assertIn("session_elapsed_sec_hi: dw 0", util)
        self.assertIn("session_elapsed_ticks: db 0", util)
        self.assertIn("call AddSessionBytes", success)
        self.assertIn("call AddSessionBytes", failed_batch)
        self.assertNotIn("session_start_frames", queue + batch + stats + timing)
        self.assertNotIn("msg_completion_ok", summary)
        self.assertIn("msg_completion_time", summary)
        self.assertIn("completion_avg_kbs", summary)
        self.assertIn("call DrawWordCompact64", summary)
        self.assertIn("ld bc, (session_elapsed_sec_hi)", stats)
        self.assertIn("jr z, .rate_max", stats)
        self.assertLess(stats.index("jr z, .rate_max"), stats.index("call Div16"))
        self.assertIn(".rate_zero:\n    ld hl, 0", stats)
        self.assertIn("ld de, 1000", stats)
        self.assertIn('msg_status_ok:         db "Transfer Completed", 0', ui)

    def test_progress_gate_is_clamped_and_recovers_once(self):
        gate = section("modules/ui.asm", "InitProgressGate:", "MaybeUpdateProgressBar:")
        update = section("modules/ui.asm", "MaybeUpdateProgressBar:", "; =============================================================================")

        self.assertIn("call ShiftRightN_32", gate)
        self.assertIn("ld hl, #ffff", gate)
        self.assertNotIn("BAR_STEP_BASE", gate)
        self.assertNotIn(".mup_add", update)
        self.assertNotIn("jr nz", update)
        self.assertIn("ld hl, (bar_step)\n    ld (bar_countdown), hl", update)

    def test_terminal_error_wait_is_network_wakeable_and_preserves_cached_byte(self):
        crc = section("modules/net.asm", ".crc_fail_batch_end:", ".crc_fail_link_dead:")
        key_wait = section(
            "modules/net.asm",
            "WaitKeyResetToRecv:",
            "WaitNetworkResetToRecv:",
        )
        network_wait = section(
            "modules/net.asm",
            "WaitNetworkResetToRecv:",
            "; =============================================================================",
        )
        network_fast = network_wait.split("WaitResetToRecv:", 1)[0]
        shared_fast = section(
            "modules/net.asm",
            "WaitNetworkOrRecv:",
            "WaitKeyResetToRecv:",
        )
        batch = section("modules/net.asm", ".batch_complete:", ".crc_fail:")
        abort = section("modules/net.asm", "generic_abort_status:", "; --- Entry points")

        self.assertIn("jp WaitNetworkResetToRecv", crc)
        self.assertIn("call WaitKey\n", key_wait)
        self.assertNotIn("call WaitKeyOrNetwork", key_wait)
        self.assertIn("call ResetActiveSocket", network_wait)
        self.assertLess(
            network_wait.index("call ResetActiveSocket"),
            network_wait.index("call WaitNetworkOrRecv"),
        )
        self.assertIn("call WaitNetworkOrRecv", network_fast)
        self.assertNotIn("call QueueDrawShell", network_fast)
        self.assertNotIn("call Wifi_FlushSilence", network_wait)
        self.assertIn("call WaitKeyOrNetwork\n    ret nc", shared_fast)
        self.assertIn("call QueueResetShellState", shared_fast)
        self.assertIn("jp recv_keep_ui", shared_fast)
        self.assertNotIn("call QueueDrawShell", shared_fast)
        ui = section("modules/ui.asm", ".wk_network_ready:", "; showPressKey")
        for marker in ("cp '+'", "cp 'W'", "cp 'r'"):
            self.assertIn(marker, ui)
        ready_call = "call @Uart.uartReady\n"
        read_call = "call @Uart.uartRead\n"
        self.assertIn("push bc\n    push de\n    ld d, 16\n.wk_network_poll:", ui)
        self.assertLess(ui.index(ready_call), ui.index(read_call))
        for marker in (
            "cp '+'\n    jr z, .wk_network_yes",
            "cp 'W'\n    jr z, .wk_network_yes",
            "cp 'r'\n    jr z, .wk_network_yes",
        ):
            self.assertLess(ui.index(marker), ui.index(read_call))
        self.assertLess(ui.index(read_call), ui.index("dec d\n    jr nz, .wk_network_poll"))
        self.assertIn(
            "call @Uart.uartRead\n    dec d\n    jr nz, .wk_network_poll\n"
            "    or a                    ; CF=0: let the caller scan the keyboard\n"
            "    jr .wk_network_done",
            ui,
        )
        self.assertIn(".wk_network_yes:\n    scf\n.wk_network_done:", ui)
        self.assertIn(".wk_network_done:\n    pop de\n    pop bc\n    ret", ui)
        for driver in ("drivers/divmmc.asm", "drivers/next.asm"):
            uart = section(driver, "uartReady:", "; =============================================================================")
            self.assertIn(".yes:\n    ld a, (_rx_byte)\n    scf\n    ret", uart)
        for caller in (batch, abort, network_fast):
            self.assertIn("call WaitNetworkOrRecv", caller)
        self.assertLess(batch.index("call WaitNetworkOrRecv"), batch.index("call Wifi_FlushSilence"))
        self.assertLess(abort.index("call WaitNetworkOrRecv"), abort.index("call Wifi_FlushSilence"))

    def test_receive_length_parsers_are_bounded_and_abort_invalid_headers(self):
        top = section("modules/net.asm", ".waitIPD_gotPlus:", ".storeAvail:")
        active = section("modules/net.asm", ".readSock:", ".chunkLoop:")
        passive = section("modules/net.asm", ".passiveRequest:", "; TIGHT RECV LOOP")

        self.assertIn("ld d, 6", active)
        self.assertIn("ld a, d\n    cp 6\n    jr z, .lenParseInvalid", active)
        self.assertIn("dec d\n    jr z, .lenParseInvalid", active)
        self.assertIn(".lenParseInvalid:\n    jp Wifi_ProtoAbort", active)
        self.assertEqual(active.count(" : jr c, .lenParseInvalid"), 3)
        self.assertIn("ld d, 5", passive)
        self.assertIn("ld a, d\n    cp 5\n    jr z, .passiveLenAbort", passive)
        self.assertIn("dec d\n    jr z, .passiveLenAbort", passive)
        self.assertNotIn(" : jp c, Wifi_ProtoAbort", passive)
        passive_abort = passive.split(".passiveLenAbort:", 1)[1].split(
            ".passiveLenDone:", 1
        )[0]
        self.assertIn("jp Wifi_ProtoAbort", passive_abort)
        self.assertIn("ld de, 2049", passive)
        self.assertIn("jr nc, .passiveLenAbort", passive)
        self.assertIn("call StartXferTimeout", top)
        self.assertIn("call matchSeqDeadline", top)
        self.assertGreaterEqual(active.count("call readByteDeadline"), 2)

    def test_next_receive_is_pull_driven(self):
        text = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        pull = section("modules/net.asm", ".passiveRequest:", "; TIGHT RECV LOOP")
        done = section("modules/net.asm", ".fast_recv_done:", ".maybeClosed:")
        self.assertIn('msg_at_ciprecvmode1: db "+CIPRECVMODE=1"', text)
        self.assertIn('msg_at_ciprecvdata: db "AT+CIPRECVDATA="', text)
        self.assertIn("passive_recv_id: db '0', \",2048\"", text)
        self.assertNotIn('seq_ciprecvdata:', text)
        self.assertIn("cp ':'", pull)
        self.assertIn("ld a, ','", pull)
        self.assertIn("ld a, ':'", pull)
        self.assertIn("ld (.passiveLenSep + 1), a", pull)
        self.assertIn("ld de, 0\n    ld (data_avail), de", pull)
        self.assertNotIn("sbc hl, bc\n    jp c, Wifi_ProtoAbort\n    ld (data_avail), hl", pull)
        self.assertIn('.passiveErrorTail: db "RROR", 0', pull)
        self.assertIn("jp z, .waitIPD", pull)
        self.assertLess(pull.index("call espSendCmdZ"), pull.index("call readByteTimeout"))
        self.assertIn(
            "ld a, (incoming_socket_id)\n    ld (passive_recv_id), a",
            pull,
        )
        self.assertNotIn(
            "ld a, (socket_id)\n    ld (passive_recv_id), a",
            pull,
        )
        self.assertIn("call checkOkErr", done)
        self.assertIn("jp z, .passiveRequest", done)

    def test_closed_event_must_match_active_socket(self):
        dispatch = section("modules/net.asm", ".waitIPD_gotByte:", ".maybeReady:")
        passive = section("modules/net.asm", ".passiveWaitPlus:", ".passiveGotPlus:")
        closed = section(
            "modules/net.asm",
            ".closedConfirmed:",
            "; RUTINAS DE ABORTO",
        )
        self.assertIn("cp '0'", dispatch)
        self.assertIn("jp .maybeClosedPrefix", dispatch)
        prefix = section("modules/net.asm", ".maybeClosedPrefix:", ".maybeClosed:")
        self.assertIn("ld (incoming_socket_id), a", prefix)
        guard = (
            "ld a, (incoming_socket_id)\n"
            "    ld hl, active_socket_id\n"
            "    cp (hl)\n"
            "    jp nz, .waitIPD"
        )
        self.assertIn(guard, closed)
        self.assertIn(".passiveMaybeClosed:", passive)
        self.assertIn('.passiveClosedTail: db "LOSED", 0', passive)
        self.assertIn("ld hl, active_socket_id\n    cp (hl)", passive)
        self.assertIn("jp .closedConfirmed", passive)
        self.assertLess(closed.index(guard), closed.index("ld a, (xfer_done)"))

    def test_transfer_timeouts_use_im2_wall_clock(self):
        text = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        timeout = section(
            "modules/net.asm",
            "StartXferTimeout:",
            "; Fail-fast timeout",
        )
        chunk = section("modules/net.asm", ".readChunk:", ".fast_recv_done:")
        self.assertIn("XFER_TIMEOUT_TICKS = 181", text)
        self.assertIn("AT_TIMEOUT_TICKS   = 4", text)
        self.assertIn("ld a, (IM2_TICKS)", timeout)
        self.assertIn("xfer_timeout_delta:\n    sub 0", timeout)
        self.assertIn("ld (xfer_timeout_delta + 1), a", timeout)
        self.assertIn("timeout_limit:\n    cp XFER_TIMEOUT_TICKS", timeout)
        self.assertGreaterEqual(chunk.count("call StartXferTimeout"), 2)
        self.assertGreaterEqual(chunk.count("call XferTimeoutPending"), 2)
        self.assertNotIn("XFER_BYTE_TIMEOUT", text)
        self.assertNotIn("AT_BYTE_TIMEOUT", text)
        self.assertNotIn("fast_recv_timeout", text)

    def test_next_receive_drains_uart_burst_before_timeout_rearm(self):
        body = section("modules/net.asm", ".gen_recv_got_byte:", "    ENDIF")

        self.assertIn(
            "push de\n"
            "    push hl\n"
            "    call @Uart.uartRead\n"
            "    pop hl\n"
            "    pop de",
            body,
        )
        self.assertLess(
            body.index("call @Uart.uartRead"), body.index("jr .gen_recv_reset")
        )
        self.assertIn("jr c, .gen_recv_got_byte", body)

    def test_loader_copies_dot_command_arguments_before_file_io(self):
        body = (SERVER / "brzx_loader.asm").read_text(encoding="utf-8")
        copy = body.split("start:", 1)[1].split("open_ok:", 1)[0]
        self.assertIn("ld de, command_line_buffer", copy)
        self.assertIn("ld b, COMMAND_LINE_MAX", copy)
        self.assertIn("cp 13", copy)
        self.assertIn("ld (de), a", copy)
        self.assertLess(copy.index("ld de, command_line_buffer"), copy.index("call open_payload"))
        self.assertIn("ld hl, command_line_buffer\n    jp PAYLOAD_ADDR", body)

    def test_runtime_port_is_shared_by_listener_and_ui(self):
        boot = (SERVER / "boot.asm").read_text(encoding="utf-8")
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        ui = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        self.assertIn("call ConfigureServerPort", boot)
        self.assertIn("cp '1'", boot)
        self.assertIn("add hl, de\n    ret c", boot)
        self.assertIn('msg_at_server_on: db "+CIPSERVER=1,"', net)
        self.assertIn('server_port_text: db "6144", 0, 0', net)
        self.assertIn("ld a, ':'\n    call putChar64", ui)
        self.assertIn("ld hl, server_port_text", ui)

    def test_download_directory_is_configurable_and_visible(self):
        boot = (SERVER / "boot.asm").read_text(encoding="utf-8")
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        ui = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")

        startup = section("boot.asm", "start:", "; HL = esxDOS/NextZXOS")
        dir_error = section("boot.asm", "jr nc, .dir_ready", ".dir_ready:")
        configure = section("modules/esxdos.asm", "configureDownloadDir:", "; Build filename")
        mkdir = configure.split("jr nc, .getcwd", 1)[1].split(".getcwd:", 1)[0]
        destination = section("modules/queue_ui.asm", "QueueDrawDestination:", "; Wipe full status")

        self.assertIn("ld hl, (download_arg_ptr)", startup)
        self.assertIn("call EsxDOS.configureDownloadDir", startup)
        self.assertLess(
            startup.index("call EsxDOS.configureDownloadDir"),
            startup.index(".close_handles:"),
        )
        self.assertIn("ld (download_arg_ptr), hl", boot)
        self.assertIn("ld b, DIR_BUFFER_SIZE - 1", configure)
        self.assertIn("ESX ESX_CHDIR", configure)
        self.assertNotIn("cp 5", configure)
        self.assertIn("cp 13\n    jr z, .copied", configure)
        self.assertIn("cp ' '\n    jr z, .copied", configure)
        self.assertIn(".copied:\n    xor a\n    ld (de), a", configure)
        self.assertIn("ld hl, dir_buffer\n    push hl : pop ix\n    ld a, '*'", mkdir)
        self.assertIn("ESX ESX_MKDIR", configure)
        self.assertNotIn("ESX ESX_EXECCMD", configure)
        self.assertNotIn('db "mkdir "', configure)
        self.assertIn("ESX ESX_GETCD", configure)
        self.assertIn("ESX ESX_GETSETDRV", configure)
        self.assertLess(configure.index("ESX ESX_GETSETDRV"), configure.index("ESX ESX_GETCD"))
        self.assertIn("ld c, Wifi.ATTR_STATUS_FAIL", startup)
        self.assertIn("call Display.showStatus", startup)
        self.assertIn('db "DIR ERR", 0', boot)
        self.assertNotIn("dir_stage", esx)
        self.assertNotIn("Wifi.patchByte2", dir_error)
        self.assertNotIn(".dir_err_hold", dir_error)
        self.assertIn("ld hl, 0", dir_error)
        self.assertIn("ld (download_arg_ptr), hl", dir_error)
        self.assertNotIn("jr .configure_dir", dir_error)
        self.assertEqual(dir_error.count("call EsxDOS.configureDownloadDir"), 1)
        self.assertIn("ld (EsxDOS.dir_buffer), a", dir_error)
        self.assertIn('msg_destination: db "  > ", 0', ui)
        self.assertIn('msg_tilde: db "~", 0', ui)
        self.assertIn("#00,#66,#00,#36,#00,#00,#88,#88,#88", ui)
        self.assertIn("DEST_NAME_MAX = 16", ui)
        self.assertIn("DEST_TAIL_CHARS = 15", ui)
        self.assertIn("ld hl, EsxDOS.dir_buffer", destination)
        self.assertIn("ld a, (update_mode)", destination)
        self.assertIn("ld hl, EsxDOS.path_update_final", destination)
        self.assertIn("ld b, DEST_TAIL_CHARS", destination)
        self.assertNotIn("msg_ellipsis", destination)

    def test_updates_self_reload_on_both_targets(self):
        dot = (SERVER / "dot.asm").read_text(encoding="utf-8")
        loader = (SERVER / "brzx_loader.asm").read_text(encoding="utf-8")
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        boot = (SERVER / "boot.asm").read_text(encoding="utf-8")
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        self.assertIn('db "BRN1"', dot)
        self.assertIn('db "BRX1"', dot)
        self.assertIn('db "BRN1"', loader)
        self.assertIn('db "BRX1"', loader)
        update = section("modules/net.asm", ".update_success:", ".batch_complete:")
        detect = section("modules/net.asm", ".p3_normal:", ".p3_not_upd:")
        self.assertLess(detect.index("ld (update_mode), a"), detect.index("call QueueDrawListeningStatus"))
        self.assertIn("call RestartUpdatedPayload", update)
        self.assertNotIn("IFDEF NEXT_UART", update)
        self.assertIn("ld (restart_port_args), a", net)
        self.assertIn("ld de, restart_port_args + 1", net)
        self.assertIn("cp '!'", boot)
        self.assertIn("cp '?'", boot)
        self.assertIn("ld (update_pending), a", boot)
        self.assertIn("call Wifi.Wifi_RestoreListen", boot)
        startup = section("boot.asm", "start:", "; HL = esxDOS/NextZXOS")
        configure = section("boot.asm", "ConfigureServerPort:", "port_arg_start:")
        warm = section("boot.asm", ".warm_restart:", ".warm_ready:")
        self.assertIn("ld a, 3", configure)
        self.assertIn("dec a", warm)
        self.assertIn("djnz .warm_retry_wait", warm)
        self.assertLess(
            warm.index("call Wifi.Wifi_RestoreListen"),
            warm.index("call Wifi.init"),
        )
        self.assertNotIn("IFDEF NEXT_UART", startup.split(".ready:", 1)[0])
        status = section("modules/net.asm", ".p3_file:", "; --- MANEJADORES")
        self.assertIn("jr nz, .space_ok", status)
        self.assertIn('"UPDATING SERVER..."', net)
        self.assertIn("DISP queue_buf", net)
        self.assertIn("ld hl, @EsxDOS.path_update_tmp", net)
        reload = section("modules/net.asm", "RestartUpdatedPayload:", "; MENSAJES")
        self.assertIn(".signature:", reload)
        self.assertIn('db "BRN1"', reload)
        self.assertIn('db "BRX1"', reload)
        prefix = section("modules/net.asm", "ValidateUpdatePrefix:", "validateHeader:")
        validate = section(
            "brzx_loader.asm",
            "validate_payload_len:",
            "verify_payload:",
        )
        verify = section("brzx_loader.asm", "verify_payload:", "open_payload:")
        layout = (SERVER / "payload_layout.inc").read_text(encoding="utf-8")
        self.assertIn("PAYLOAD_JP_OPCODE = #C3", layout)
        self.assertIn("PAYLOAD_ENTRY_OFF = 1", layout)
        self.assertIn("cp PAYLOAD_JP_OPCODE", prefix)
        self.assertIn("PAYLOAD_ADDR + PAYLOAD_HEADER_LEN", prefix)
        self.assertIn("hdr_buf + PAYLOAD_ENTRY_OFF", prefix)
        self.assertIn("PAYLOAD_ADDR + PAYLOAD_HEADER_LEN", validate)
        self.assertIn("PAYLOAD_ADDR + PAYLOAD_ENTRY_OFF", validate)
        self.assertIn("cp PAYLOAD_JP_OPCODE", verify)
        self.assertIn("PAYLOAD_ADDR + PAYLOAD_HEADER_LEN", reload)
        self.assertIn("PAYLOAD_ADDR + PAYLOAD_ENTRY_OFF", reload)
        self.assertIn("cp PAYLOAD_JP_OPCODE", reload)
        self.assertIn('db "/BIN/BRZXN.NEW", 0', esx)
        self.assertIn('db "/BIN/BRZXN.BIN", 0', esx)
        self.assertIn('db "/BIN/BRZXN.BAK", 0', esx)

    def test_update_commit_is_deferred_until_the_ready_probe(self):
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")

        finalize = section(
            "modules/net.asm", ".finalize_transfer:", ".finalize_close_fail:"
        )
        update = section("modules/net.asm", ".update_success:", ".batch_complete:")
        probe = section("modules/net.asm", ".p3_done:", ".p3_normal:")
        stop = section("modules/net.asm", "UpdateRollbackStop:", "sendAck:")
        restart = section(
            "modules/net.asm", "RestartUpdatedPayload:", "restart_blob_end:"
        )
        install = section(
            "modules/esxdos.asm", "installUpdate:", "; HL = path (ASCIIZ)."
        )

        self.assertNotIn("installUpdate", finalize)
        self.assertIn("call sendAck", finalize)
        self.assertIn("call EsxDOS.installUpdate", probe)
        self.assertLess(
            probe.index("call EsxDOS.installUpdate"),
            probe.index("call sendProbeAck"),
        )
        self.assertIn("jp UpdateRollbackStop", probe)
        self.assertIn("ld (update_pending), a", probe)
        self.assertNotIn("Wifi_ProtoAbort", update)
        self.assertIn("ld hl, EsxDOS.msg_upd_ren", update)
        self.assertIn("jp UpdateRollbackStop", update)
        self.assertIn("call Display.showStatus", stop)
        self.assertIn("halt\n    jr .halt", stop)

        self.assertEqual(net.count("restart_blob_src:"), 1)
        self.assertIn("ld a, '?'", restart)
        self.assertIn("ld hl, @EsxDOS.path_update_tmp", restart)
        self.assertNotIn("RestartPreviousPayload", net)

        verify_final = (
            "ld hl, path_update_final\n"
            "    push hl : pop ix\n"
            "    ld b, FMODE_READ\n"
            "    ld a, BIN_PATH_DRIVE\n"
            "    ESX ESX_FOPEN\n"
            "    jr c, .ren_fail\n"
            "    ld (fhandle), a\n"
            "    call closeOnly\n"
            "    jr c, .ren_fail"
        )
        drop_bak = "ld hl, path_update_bak\n    call unlink_path"
        save_final = (
            "ld hl, path_update_final\n"
            "    ld de, path_update_bak\n"
            "    call rename_paths\n"
            "    jr c, .ren_fail"
        )
        promote_new = (
            "ld hl, path_update_tmp\n"
            "    ld de, path_update_final\n"
            "    call rename_paths\n"
            "    jr c, .restore"
        )
        restore_bak = (
            ".restore:\n"
            "    ; NEW still present; try to put BAK back as final so .brzx stays bootable\n"
            "    ld hl, path_update_bak\n"
            "    ld de, path_update_final\n"
            "    call rename_paths"
        )
        for guard in (verify_final, drop_bak, save_final, promote_new, restore_bak):
            self.assertIn(guard, install)
        self.assertLess(install.index(verify_final), install.index(drop_bak))
        self.assertLess(install.index(drop_bak), install.index(save_final))
        self.assertLess(install.index(save_final), install.index(promote_new))
        self.assertLess(install.index(promote_new), install.index(restore_bak))

    def test_cold_backup_load_repairs_final_best_effort(self):
        loader = (SERVER / "brzx_loader.asm").read_text(encoding="utf-8")
        loaded = section("brzx_loader.asm", "read_done:", "read_exact:")
        fallback = section("brzx_loader.asm", "load_failed:", "print_msg:")
        repair = section("brzx_loader.asm", "repair_backup:", "open_payload:")

        self.assertLess(loaded.index("call verify_payload"), loaded.index("call nz, repair_backup"))
        self.assertLess(loaded.index("call nz, repair_backup"), loaded.index("jp PAYLOAD_ADDR"))
        self.assertIn("ld a, 2", fallback)
        self.assertIn("ld (backup_mode), a", fallback)
        self.assertIn("rst #8 : db ESX_UNLINK", repair)
        self.assertIn("rst #8 : db ESX_RENAME", repair)
        self.assertLess(repair.index("ESX_UNLINK"), repair.index("ESX_RENAME"))
        self.assertNotIn("jp ", repair)

    def test_cold_start_uses_guarded_command_mode_recovery(self):
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        init = section("modules/net.asm", "init:", "showListeningInfo:")
        ensure = section(
            "modules/net.asm",
            "Wifi_EnsureCommandMode:",
            "; Restore TCP listen",
        )
        restore = section(
            "modules/net.asm",
            "Wifi_RestoreListen:",
            "; Full ESP reset",
        )
        next_uart = (SERVER / "drivers/next.asm").read_text(encoding="utf-8")

        self.assertIn("call Wifi_RestoreListen", init)
        self.assertNotIn("call getMyIp", init)
        self.assertNotIn(".findChar", init)
        self.assertLess(ensure.index("call .try_at"), ensure.index('db "+++", 0'))
        self.assertIn("ld b, 50", ensure)
        self.assertIn("ld b, 75", ensure)
        self.assertIn("call Wifi_EnsureCommandMode", restore)
        self.assertIn("jp getMyIp", restore)
        self.assertIn("call Uart.espHardReset", restore)
        self.assertEqual(net.count("call Wifi_RearmServer"), 3)
        rearm = section("modules/net.asm", "Wifi_RearmServer:", "; Full ESP reset")
        self.assertEqual(rearm.count("ret c"), 2)
        self.assertLess(
            rearm.index("msg_at_server_off"),
            rearm.index("msg_at_server_on"),
        )
        self.assertLess(
            rearm.index("msg_at_server_off"),
            rearm.index("cmd_list_basic"),
        )
        self.assertIn("espHardReset:", next_uart)
        self.assertIn("ld a, UART_SELECT_ESP | #10", next_uart)
        self.assertIn(
            "ld b, 180                    ; at least 3 s at 60 Hz",
            next_uart,
        )
        event = section("modules/net.asm", ".handleEspEvent:", ".seq_wifi_disconnect:")
        self.assertLess(event.index("call Wifi.init"), event.index("call QueueDrawListeningStatus"))
        self.assertIn("jr nc, .esp_event_restored", event)
        get_ip = section("modules/net.asm", "getMyIp:", "; HELPERS AT/UART")
        self.assertIn("call Wifi.readByteAtTimeout", get_ip)
        self.assertNotIn("call Wifi.readByteTimeout", get_ip)

    def test_manifest_idle_abort_tries_clean_rearm_before_full_restore(self):
        wait = section("modules/net.asm", ".waitIPD_manifest:", ".waitIPD_slow:")
        entry = section("modules/net.asm", "Wifi_ManifestIdleAbort:", "generic_abort_status:")
        user = section("modules/net.asm", "Wifi_UserCancel:", "Wifi_ManifestIdleAbort:")
        normal = section("modules/net.asm", "generic_abort:", "generic_abort_reason:")
        abort = section("modules/net.asm", "generic_abort_status:", "; --- Entry points")

        self.assertIn("jp nc, Wifi_ManifestIdleAbort", wait)
        self.assertIn("scf", entry)
        self.assertIn("or a", user)
        self.assertIn("or a", normal)
        self.assertIn("push af", abort)
        self.assertLess(abort.index("pop af"), abort.index("call Wifi_RearmServer"))
        self.assertLess(
            abort.index("call Wifi_RearmServer"),
            abort.index("call nc, getMyIp"),
        )
        self.assertLess(
            abort.index("call nc, getMyIp"),
            abort.index("call Wifi_RestoreListen"),
        )
        self.assertIn("jr nc, Wifi_RestoredWait", abort)
        self.assertIn("jr nc, Wifi_FullRestoreWait", abort)

    def test_failed_fclose_invalidates_handle_and_still_attempts_unlink(self):
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        close = section("modules/esxdos.asm", "closeOnly:", ";; ====================================================================")
        failed = close.split(".finish_error:", 1)[1]
        self.assertIn("ld a, 255", failed)
        self.assertIn("ld (fhandle), a", failed)
        self.assertIn("xor a", failed)
        self.assertIn("scf\n    ret", failed)

        guarded_opens = (
            ("prepareFile:", "writeChunkPtr:"),
            ("prepareUpdateFile:", "; After CRC-validated"),
        )
        for start, end in guarded_opens:
            with self.subTest(start=start):
                body = section("modules/esxdos.asm", start, end)
                self.assertIn("call closeOnly\n    jr nc,", body)
                self.assertIn("ld c, 0", body)

        install = section("modules/esxdos.asm", "installUpdate:", ".closed:")
        self.assertIn("call closeOnly\n    jr nc,", install)
        self.assertIn("ld c, 0", install)

        for start, end, unlink in (
            ("deleteFile:", "; Preparar archivo", "ESX ESX_UNLINK"),
            ("deleteUpdateTemp:", "msg_upd_ren:", "call unlink_path"),
        ):
            with self.subTest(start=start):
                body = section("modules/esxdos.asm", start, end)
                self.assertIn("call closeOnly\n    push af", body)
                self.assertIn(unlink, body)
                self.assertIn("pop af", body)
                self.assertIn("scf\n    ret", body)
                self.assertNotIn("call closeOnly\n    ret c", body)
        self.assertNotIn("closeForDelete", esx)

        abort = section("modules/net.asm", "generic_abort_status:", ".ga_after_del:")
        self.assertIn(".ga_del_done:", abort)
        self.assertNotIn("jr c, .ga_after_del", abort)
        self.assertIn("xor a\n    ld (file_opened), a", abort)
        crc = section("modules/net.asm", ".crc_fail:", ".crc_fail_after_del:")
        self.assertEqual(crc.count("jp c, Wifi_ProtoAbort"), 2)

    def test_at_reply_parser_has_total_byte_budget(self):
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        parser = section(
            "modules/net.asm",
            "checkOkErr:",
            "; UART drain until silence",
        )
        reset = section(
            "modules/net.asm",
            "Wifi_ResetESP:",
            "; AT COMMAND STRINGS",
        )
        self.assertNotIn("checkOkErrTimeout", net)
        self.assertIn("ld c, AT_OK_TRIES + 1", parser)
        self.assertIn(
            ".readByte:\n    dec c\n    jp nz, readByteAtTimeout\n    or a\n    ret",
            parser,
        )
        self.assertIn("ld hl, recv_no_ui.seq_ready", reset)
        self.assertIn(
            ".match_ready_tail:\n"
            "    ld a, (hl)\n"
            "    or a\n"
            "    jr z, .ready_found\n"
            "    call .readBcUntilDeadline\n"
            "    jr nc, .rst_fail",
            reset,
        )
        self.assertLess(
            reset.index("ld a, RESET_READY_TICKS"), reset.index("call StartTimeout")
        )
        self.assertIn(
            ".wait_ready:\n    call .readBcUntilDeadline\n    jr nc, .rst_fail",
            reset,
        )
        reader = reset.split(".readBcUntilDeadline:", 1)[1]
        self.assertIn("call @Uart.uartRead", reader)
        self.assertIn("call XferTimeoutPending", reader)
        self.assertNotIn("ready_miss", reset)

    def test_partial_lain_header_is_an_active_transfer(self):
        wait = section(
            "modules/net.asm",
            ".waitIPD_loop:",
            ".waitIPD_gotByte:",
        )
        event = section(
            "modules/net.asm",
            ".handleEspEvent:",
            ".seq_wifi_disconnect:",
        )
        cancel = section(
            "modules/net.asm",
            "CheckUserCancel:",
            "ResetActiveSocket:",
        )
        state = section(
            "modules/net.asm",
            "TransferStateActive:",
            "ResetActiveSocket:",
        )
        closed = section(
            "modules/net.asm",
            ".closed_continue:",
            "; RUTINAS DE ABORTO",
        )
        self.assertIn(
            "ld a, (hdr_pos)\n    or a\n    jr nz, .waitIPD_slow",
            wait,
        )
        for body in (event, cancel):
            self.assertIn("call TransferStateActive", body)
        self.assertIn("ld a, (hdr_pos)\n    or b\n    ld b, a", state)
        self.assertIn(
            "ld a, (hdr_pos) : or a : jp nz, Wifi_ClosedAbort",
            closed,
        )

    def test_next_bin_paths_and_cwd_use_target_specific_storage(self):
        loader = (SERVER / "brzx_loader.asm").read_text(encoding="utf-8")
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        dot = (SERVER / "dot.asm").read_text(encoding="utf-8")

        self.assertIn(
            "IFDEF NEXT_UART\nBIN_PATH_DRIVE = '$'\n"
            "    ELSE\nBIN_PATH_DRIVE = '*'",
            loader,
        )
        self.assertEqual(
            loader.count("ld a, BIN_PATH_DRIVE\n    call open_payload"),
            2,
        )
        self.assertEqual(loader.count("ld a, '*'\n    call open_payload"), 2)
        opened = section("brzx_loader.asm", "open_payload:", "read_error:")
        self.assertNotIn("ld a, '*'", opened)

        self.assertIn("ld a, BIN_PATH_DRIVE\n    ESX ESX_FOPEN", esx)
        self.assertGreaterEqual(esx.count("ld a, BIN_PATH_DRIVE"), 3)
        self.assertIn("ld a, @EsxDOS.BIN_PATH_DRIVE", net)
        self.assertIn("DIR_BUFFER_SIZE = 256\ndir_buffer = #7E00", esx)
        self.assertNotIn("DIR_BUFFER_SIZE = 128", esx)
        self.assertNotIn("dir_buffer = #7E80", esx)
        self.assertNotIn("ShiftRightN_32:", esx)
        self.assertIn("call Wifi.ShiftRightN_32", esx)
        self.assertIn(
            "EsxDOS.dir_buffer + EsxDOS.DIR_BUFFER_SIZE <= Display.glyph_buf",
            dot,
        )

    def test_protected_directory_check_fails_closed(self):
        protected = section(
            "modules/esxdos.asm",
            "checkProtectedDir:",
            "; Compara directorio",
        )
        self.assertIn(
            "call getCurrentDir\n    jr c, .is_protected",
            protected,
        )
        self.assertIn(
            "cp '/'\n    jr z, .rooted\n    IFDEF NEXT_UART",
            protected,
        )
        self.assertIn(
            "cp ':'\n    jr nz, .is_protected",
            protected,
        )
        self.assertIn(
            "ELSE\n    jr .is_protected\n    ENDIF",
            protected,
        )

    def test_destructive_paths_do_not_reuse_drive_lookup_errors(self):
        delete = section(
            "modules/esxdos.asm",
            "deleteFile:",
            "; ====================================================================",
        )
        unlink = section(
            "modules/esxdos.asm",
            "unlink_path:",
            "; HL = old path",
        )
        rename = section(
            "modules/esxdos.asm",
            "rename_paths:",
            "; Delete temp update file",
        )

        for body in (delete, unlink, rename):
            self.assertNotIn("ESX ESX_GETSETDRV", body)
        self.assertIn("ld a, '*'\n    ld hl, filename", delete)
        self.assertIn("ld a, BIN_PATH_DRIVE\n    push hl : pop ix", unlink)
        self.assertIn("ld a, BIN_PATH_DRIVE\n    push hl : pop ix", rename)

    def test_manifest_binds_entries_and_file_frames(self):
        meta = section("modules/net.asm", ".phase2:", ".phase3:")
        gate = section("modules/net.asm", ".p3_file:", "; --- MANEJADORES")
        budget = section(
            "modules/net.asm",
            "ValidateManifestBudget:",
            "; VALIDACIÓN DE HEADER",
        )
        manifest = section(
            "modules/queue_ui.asm",
            "QueueLoadManifest:",
            "QueueDrawManifestPage:",
        )
        closed = section(
            "modules/net.asm",
            ".closed_continue:",
            "; RUTINAS DE ABORTO",
        )
        reset = section(
            "modules/net.asm",
            "WaitKeyResetToRecv:",
            "; RUTINA GENÉRICA",
        )

        self.assertIn("ld a, (probe_mode)\n    or a\n    jp nz, Wifi_ProtoAbort", meta)
        self.assertIn("ld a, (batch_curr)\n    inc a\n    cp b", meta)
        self.assertIn("ld a, (batch_total)\n    cp c", meta)
        self.assertLess(
            gate.index("call ValidateManifestBudget"),
            gate.index("call QueueDrawCurrentFile"),
        )
        self.assertNotIn("call EsxDOS.checkDiskSpace", gate)
        for token in (
            "session_bytes_lo",
            "session_bytes_hi",
            "total_size_lo",
            "total_size_hi",
            "queue_buf + 6",
            "queue_buf + 8",
        ):
            self.assertIn(token, budget)
        self.assertIn(
            "ld a, (queue_buf + 5)\n    sub c\n    inc a\n    cp (hl)",
            manifest,
        )
        manifest_close = closed.split("ld a, (queue_manifest_loaded)", 1)[1].split(
            "call ResetActiveSocket", 1
        )[0]
        self.assertIn("or a", manifest_close)
        self.assertIn("Wifi_ClosedAbort", manifest_close)
        self.assertIn("call QueueDrawShell", reset)

    def test_memory_layout_and_payload_limit_follow_target(self):
        dot = (SERVER / "dot.asm").read_text(encoding="utf-8")
        layout = (SERVER / "payload_layout.inc").read_text(encoding="utf-8")
        client = (SERVER.parent / "client/bridgezx/constants.py").read_text(encoding="utf-8")
        # Both targets share the upper-memory layout and the payload ceiling.
        self.assertIn("PAYLOAD_MAX_CLASSIC = #2FC0", layout)
        self.assertIn("PAYLOAD_MAX_NEXT    = #2FC0", layout)
        self.assertIn("BRZX_PAYLOAD_MAX_BYTES = 0x2FC0", client)
        self.assertIn("BRZXN_PAYLOAD_MAX_BYTES = 0x2FC0", client)
        self.assertIn("PAYLOAD_MAX = PAYLOAD_MAX_NEXT", layout)
        self.assertIn("PAYLOAD_MAX = PAYLOAD_MAX_CLASSIC", layout)
        self.assertIn("queue_buf = #B000", dot)
        self.assertIn("stack_top = #FBFE", dot)
        self.assertNotIn("queue_buf = #AB20", dot)
        self.assertNotIn("stack_top = #BFFE", dot)
        self.assertIn("CODE_QUEUE_MIN_MARGIN = 64", dot)
        self.assertIn("STACK_MIN_GAP = #0400", dot)

    def test_payload_constants_match_host_contract(self):
        layout = (SERVER / "payload_layout.inc").read_text(encoding="utf-8")
        client = (SERVER.parent / "client/bridgezx/constants.py").read_text(
            encoding="utf-8"
        )
        for assembly_name, client_name in (
            ("PAYLOAD_ADDR", "BRZX_PAYLOAD_ADDRESS"),
            ("PAYLOAD_HEADER_LEN", "BRZX_PAYLOAD_HEADER_BYTES"),
            ("PAYLOAD_MAX_CLASSIC", "BRZX_PAYLOAD_MAX_BYTES"),
            ("PAYLOAD_MAX_NEXT", "BRZXN_PAYLOAD_MAX_BYTES"),
        ):
            with self.subTest(assembly_name=assembly_name):
                self.assertEqual(
                    constant_value(layout, assembly_name),
                    constant_value(client, client_name),
                )


if __name__ == "__main__":
    unittest.main()
