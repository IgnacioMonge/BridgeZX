"""Small, high-value structural guards for Z80 recovery contracts.

The assembler owns instruction-level layout checks through ``ASSERT``.  These
tests cover only relationships that cross modules or host/server boundaries.
"""

from pathlib import Path
import re
import unittest


SERVER = Path(__file__).resolve().parents[1]


def source(relative: str) -> str:
    return (SERVER / relative).read_text(encoding="utf-8")


def section(relative: str, start: str, end: str) -> str:
    return source(relative).split(start, 1)[1].split(end, 1)[0]


def constant_value(text: str, name: str) -> int:
    match = re.search(
        rf"^\s*{re.escape(name)}\s*=\s*(?:#([0-9A-Fa-f]+)|0x([0-9A-Fa-f]+)|([0-9]+))",
        text,
        re.MULTILINE,
    )
    if not match:
        raise AssertionError(f"missing numeric constant: {name}")
    value = next(group for group in match.groups() if group is not None)
    return int(value, 16 if match.group(1) or match.group(2) else 10)


class TestRecoveryGuards(unittest.TestCase):
    def test_next_break_exit_leaves_dot_mode_for_nextzxos_menu(self) -> None:
        layout = source("payload_layout.inc")
        loader = source("brzx_loader.asm")
        net = source("modules/net.asm")
        ui = source("modules/ui.asm")

        self.assertEqual(constant_value(layout, "NEXTZXOS_RETURN_ADDR"), 0x2003)
        self.assertIn("ASSERT nextzxos_return = NEXTZXOS_RETURN_ADDR", loader)
        self.assertIn("rst #18\n    dw #0D6B", loader)
        for state in (
            "nextzxos_sp",
            "nextzxos_ix",
            "nextzxos_iy",
            "nextzxos_cpu_speed",
            "nextzxos_attr_p",
            "nextzxos_attr_t",
            "nextzxos_bordcr",
            "nextzxos_screen_attr",
        ):
            self.assertIn(f"ld ({state}),", loader)
        self.assertIn("ld ix, (nextzxos_ix)\n    ld iy, (nextzxos_iy)", loader)
        exit_loader = section("brzx_loader.asm", "nextzxos_return:", "start:")
        self.assertIn("ld hl, 0\n    ei\n    rst #20", exit_loader)
        self.assertNotRegex(exit_loader, r"(?m)^\s*(?:ret|rst\s+(?:0|#0))\s*(?:;.*)?$")
        self.assertIn("ld a, (23693)\n    ld (nextzxos_attr_p), a", loader)
        self.assertIn("ld a, (23695)\n    ld (nextzxos_attr_t), a", loader)
        self.assertIn("ld a, (23624)\n    ld (nextzxos_bordcr), a", loader)
        self.assertIn("ld a, (#5800)\n    ld (nextzxos_screen_attr), a", loader)
        self.assertLess(
            loader.index("ld a, (nextzxos_screen_attr)"),
            loader.index("rst #18\n    dw #0D6B"),
        )
        self.assertGreater(
            loader.index("ld a, (nextzxos_attr_p)\n    ld (23693), a"),
            loader.index("rst #18\n    dw #0D6B"),
        )
        self.assertIn("ld a, (nextzxos_attr_p)\n    ld (23693), a", loader)
        self.assertIn("ld a, (nextzxos_attr_t)\n    ld (23695), a", loader)
        self.assertIn("ld a, (nextzxos_bordcr)\n    ld (23624), a", loader)
        self.assertIn("ld a, 2\n    ld (23659), a", loader)
        cancel = section("modules/net.asm", "CheckUserCancel:", "; Z=0 when")
        self.assertIn("call UI.AskExit", cancel)
        self.assertIn("call CheckUserCancel   ; BREAK aborts active transfer/queue; Z: idle BREAK\n    call z, AskIdleExit", net)
        self.assertNotIn("ExitTo", cancel.split("IFDEF NEXT_UART\nExitToNextZXOS:")[0])
        self.assertIn("jp Wifi_UserCancel", cancel)
        user_cancel = section("modules/net.asm", "Wifi_UserCancel:", "Wifi_ManifestIdleAbort:")
        self.assertLess(
            user_cancel.index("call Wifi_FlushSilence"),
            user_cancel.index("call sendCancel"),
        )
        self.assertIn("call sendCancel", user_cancel)
        self.assertIn("call checkSendOkErr", user_cancel)
        self.assertIn("call WaitUpdateClientClose", user_cancel)
        replies = section("modules/net.asm", "sendAck:", "probe_cipsend:")
        self.assertIn('cancel_payload: db "CA", 13, 10, 0', replies)
        exit_path = section("modules/net.asm", "ExitToNextZXOS:", "msg_status_exit:")
        self.assertIn("call Normalize115200", exit_path)
        self.assertIn("call Wifi_HardReset115200", exit_path)
        self.assertNotIn("(23659)", exit_path)
        self.assertNotIn("(23693)", exit_path)
        self.assertNotIn("(23624)", exit_path)
        self.assertIn("jp NEXTZXOS_RETURN_ADDR", exit_path)
        self.assertIn('msg_status_exit: db "Returning to NextZXOS", 0', net)
        self.assertNotIn("BREAK:", ui)

    def test_peer_close_is_cancelled_but_transport_failures_stay_aborted(self) -> None:
        net = source("modules/net.asm")
        wifi_event = net.split(".handleEspEvent:", 1)[1].split(
            ".seq_wifi_disconnect:", 1
        )[0]
        aborts = net.split("; --- Entry points for abort ---", 1)[1].split(
            "; BREAK cancels active work", 1
        )[0]

        self.assertIn("jp nz, Wifi_ProtoAbort", wifi_event)
        peer_close = aborts.split("Wifi_ClosedAbort:", 1)[1].split(
            "Wifi_ProtoAbort:", 1
        )[0]
        self.assertIn("ld hl, msg_status_cancel", peer_close)
        self.assertIn("jr generic_abort_status", peer_close)
        self.assertIn("Wifi_ProtoAbort:\n    jr generic_abort", aborts)
        timeout = aborts.split("Wifi_PayloadTimeoutAbort:", 1)[1].split(
            "CheckDiscardLease:", 1
        )[0]
        self.assertIn("cp 4\n    jr z, DropUnrelatedSocket", timeout)
        self.assertIn("jr Wifi_ProtoAbort", timeout)

    def test_next_install_paths_use_dot_and_classic_stays_in_bin(self) -> None:
        loader = source("brzx_loader.asm")
        esxdos = source("modules/esxdos.asm")

        for name in ("BIN", "BAK"):
            self.assertIn(f'"/DOT/BRZXN.{name}"', loader)
            self.assertIn(f'"/BIN/BRZX.{name}"', loader)
        for name in ("NEW", "BIN", "BAK"):
            self.assertIn(f'"/DOT/BRZXN.{name}"', esxdos)
            self.assertIn(f'"/BIN/BRZX.{name}"', esxdos)
        self.assertNotIn('"/BIN/BRZXN.', loader + esxdos)
        self.assertIn('prot_live_dir:\n    IFDEF NEXT_UART\n    db "DOT", 0', esxdos)

    def test_host_and_server_share_payload_contract(self) -> None:
        layout = source("payload_layout.inc")
        client = source("../client/bridgezx/constants.py")
        for assembly_name, client_name in (
            ("PAYLOAD_ADDR", "BRZX_PAYLOAD_ADDRESS"),
            ("PAYLOAD_CORE_ADDR", "BRZX_PAYLOAD_CORE_ADDRESS"),
            ("PAYLOAD_PREFIX_LEN", "BRZX_PAYLOAD_PREFIX_BYTES"),
            ("PAYLOAD_HEADER_LEN", "BRZX_PAYLOAD_HEADER_BYTES"),
            ("PAYLOAD_RAM_MAX_CLASSIC", "BRZX_PAYLOAD_RAM_MAX_BYTES"),
            ("PAYLOAD_RAM_MAX_NEXT", "BRZXN_PAYLOAD_RAM_MAX_BYTES"),
            ("SEC_ENTRY_SIZE", "BRZX_SECTION_ENTRY_BYTES"),
            ("MAX_SECTIONS", "BRZX_MAX_SECTIONS"),
        ):
            with self.subTest(assembly_name=assembly_name):
                self.assertEqual(
                    constant_value(layout, assembly_name),
                    constant_value(client, client_name),
                )
        self.assertEqual(
            constant_value(layout, "PAYLOAD_MAX_CLASSIC"),
            constant_value(client, "BRZX_PAYLOAD_MAX_BYTES"),
        )
        self.assertEqual(
            constant_value(layout, "PAYLOAD_MAX_NEXT"),
            constant_value(client, "BRZXN_PAYLOAD_MAX_BYTES"),
        )
        self.assertEqual(constant_value(client, "QUEUE_BUF_BYTES"), 0x1000)

    def test_assembler_owns_memory_layout_bounds(self) -> None:
        dot = source("dot.asm")
        for assertion in (
            "ASSERT PAYLOAD_ADDR + PAYLOAD_RAM_MAX + CODE_RX_MIN_GAP <= send_tx_buffer",
            "ASSERT rcv_end + CODE_RX_MIN_GAP <= buffer",
            "ASSERT snd_end + CODE_RX_MIN_GAP <= send_tx_buffer",
            "ASSERT buffer + MAX_CHUNK <= Wifi.crc16_table",
            "ASSERT Wifi.crc16_table + Wifi.CRC16_TABLE_SIZE <= UI.file_line",
            "ASSERT UI.file_line + UI.QUEUE_MAX_FILES + 1 <= queue_buf",
            "ASSERT queue_buf + QUEUE_BUF_SIZE + STACK_MIN_GAP <= stack_top",
            "ASSERT stack_top < #FC00",
        ):
            self.assertIn(assertion, dot)
        self.assertIn("MAX_CHUNK = #0800", dot)
        self.assertIn(
            "LEGACY_FLOW_1K_BLOCK_BYTES = #0400\nbuffer = #D800", dot
        )
        self.assertIn("MAX_CHUNK = #2000\nbuffer = #C000", dot)
        self.assertIn("queue_buf = #E300\nQUEUE_BUF_SIZE = #1000", dot)
        client = source("../client/bridgezx/constants.py")
        self.assertLessEqual(
            constant_value(client, "LEGACY_FLOW_BLOCK_BYTES"),
            constant_value(dot, "MAX_CHUNK"),
        )
        self.assertEqual(
            constant_value(client, "LEGACY_FLOW_1K_BLOCK_BYTES"),
            constant_value(dot, "LEGACY_FLOW_1K_BLOCK_BYTES"),
        )
        self.assertIn('passive_recv_id: db \'0\', ",2048"', source("modules/net.asm"))

    def test_update_commit_precedes_ack_and_restart(self) -> None:
        finalize = section(
            "modules/net.asm", ".finalize_transfer:", ".finalize_close_fail:"
        )
        ordered = (
            "call @LoadOverlay",
            "call EsxDOS.installUpdate",
            "call sendAck",
            "call checkSendOkErr",
            "call WaitUpdateClientClose",
            "jr .update_success",
        )
        positions = [finalize.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))

        committed = finalize.split(".finalize_update_rejected:", 1)[0].split(
            "call sendAck", 1
        )[1]
        self.assertNotIn("Wifi_ProtoAbort", committed)
        self.assertGreaterEqual(
            committed.count("jr c, .update_success")
            + committed.count("jp c, .update_success"),
            2,
        )

        probe = section("modules/net.asm", ".p3_done:", ".p3_normal:")
        self.assertIn("call sendProbeAck", probe)
        self.assertNotIn("installUpdate", probe)
        self.assertNotIn("update_pending", source("boot.asm") + source("modules/net.asm"))

    def test_update_reload_failure_never_returns_to_replaced_payload(self) -> None:
        net = source("modules/net.asm")
        restart = net.split("restart_blob_src:", 1)[1].split("restart_blob_end:", 1)[0]
        fatal = restart.split(".fatal:", 1)[1].split(".signature:", 1)[0]
        terminal = fatal.split(".draw_half:", 1)[0]
        self.assertIn("rst #8 : db #9B", fatal)
        self.assertNotRegex(terminal, r"(?m)^\s*ret\b")
        self.assertIn("di", terminal)
        # Next shows the message for a bounded delay and soft-resets; Classic stops.
        nxt, classic = terminal.split("IFDEF NEXT_UART", 1)[1].split("ELSE", 1)
        self.assertNotIn("halt", nxt)
        self.assertIn("jr nz, .stop", nxt)
        self.assertIn("nextreg #02, #01", nxt)
        self.assertIn(".stop:\n    halt", classic)
        self.assertIn("jr .stop", classic)
        # Every software call/jump in the failure renderer stays in the blob.
        for target in re.findall(r"(?m)^\s*(?:call|jp|jr)\s+(?:\w+,\s*)?(\.\w+|\w[\w.]*)", fatal):
            self.assertTrue(target.startswith("."), target)
            self.assertIn(target + ":", fatal)
        self.assertNotIn("rst #10", fatal)
        self.assertIn("ld hl, #50C0", fatal)
        self.assertIn("ld hl, #5AC0", fatal)
        self.assertIn("ld a, UI.ATTR_STATUS_FAIL", fatal)
        cache = section("modules/net.asm", "RestartInstalledPayload:", "restart_blob_src:")
        self.assertLess(cache.index("ldir"), cache.index("call EsxDOS.expandReloadMessage"))
        self.assertLess(cache.index("call EsxDOS.expandReloadMessage"), cache.index("jp queue_buf"))
        self.assertIn("ld de, restart_blob_src.error_glyphs", cache)
        self.assertIn(".error_glyphs = .args + 13", restart)
        # A committed update always reaches the reload: no stop screen is left.
        self.assertNotIn("UpdateRollbackStop", net)
        self.assertIn(".update_success:\n    jp RestartInstalledPayload", net)
        normalize = cache.split("call Normalize115200", 1)[1].split("ENDIF", 1)[0]
        self.assertNotRegex(normalize, r"(?m)^\s*ret\b")
        self.assertIn("call @L2.Free", normalize)
        self.assertIn("ld (@L2.PAGE_PARK), a", normalize)
        entry = restart.split(".entry:", 1)[1].split(".opened:", 1)[0]
        self.assertIn("di", entry)
        self.assertIn("call @Uart.capDisarm", entry)
        self.assertIn("ld hl, #EDFB", entry)
        self.assertIn("ld (IM2_ISR), hl", entry)
        self.assertIn("ld a, #4D", entry)
        self.assertIn("ld (IM2_ISR + 2), a", entry)
        self.assertNotIn("UI.printMsgCR", net)
        exit_path = section("modules/net.asm", "ExitToNextZXOS:", "TransferSocketStateActive:")
        exit_guard = exit_path.split("call Display.showStatus", 1)[1]
        self.assertIn("ld a, (@Uart.initialized)", exit_guard)
        self.assertIn("jr z, .release_wait_start", exit_guard)
        pull = section("modules/net.asm", "PullAhead:", "FinishPassivePull:")
        self.assertIn("ld a, (@Uart.cap_on)", pull)

    def test_all_foreign_discard_entries_share_size_and_socket_guards(self) -> None:
        gate = section("modules/net.asm", "StartDiscardUnrelated:", "DropUnrelatedSocket:")
        self.assertLess(gate.index("jr c, DropUnrelatedSocket"), gate.index("ld (discard_mode), a"))
        for start, end in (
            (".p3_reject_unrelated:", ".p3_update_idle:"),
            ("StartQueueManifest:", "StartCancelFrame:"),
            ("StartCancelFrame:", "ValidateManifestBudget:"),
        ):
            with self.subTest(entry=start):
                self.assertIn("StartDiscardUnrelated", section("modules/net.asm", start, end))
        drop = section("modules/net.asm", "DropUnrelatedSocket:", "CheckUserCancel:")
        self.assertIn("ld a, (active_socket_id)", drop)
        self.assertIn("ld (msg_at_close_id + 12), a", drop)
        self.assertIn("call espSendCmdZ", drop)
        self.assertIn("jp recv_keep_ui_preserve_lease", drop)
        for forbidden in ("closeAllConnections", "Wifi_RestoreListen", "OperationStateInit", "ld (UI.xfer_start_frames)"):
            self.assertNotIn(forbidden, drop)

    def test_update_install_has_recoverable_rename_order(self) -> None:
        install = section("modules/esxdos.asm", "installUpdate:", "; HL = path (ASCIIZ).")
        steps = (
            "ld hl, path_update_final\n    ld b, FMODE_READ\n    ld a, BIN_PATH_DRIVE\n    call openFile",
            "ld hl, path_update_bak\n    call unlink_path",
            "ld hl, path_update_final\n    ld de, path_update_bak",
            "ld hl, path_update_tmp\n    ld de, path_update_final",
            ".restore:",
        )
        positions = [install.index(step) for step in steps]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("call rename_paths", install)

    def test_receive_length_parsers_are_bounded(self) -> None:
        active = section("modules/net.asm", ".readSock:", ".chunkLoop:")
        passive = section("modules/net.asm", ".passiveRequest:", "; TIGHT RECV LOOP")
        self.assertIn("ld d, 6", active)
        self.assertIn("dec d\n    jr z, .lenParseInvalid", active)
        self.assertIn(".lenParseInvalid:\n    jp .inter_manifest_local_drop", active)
        self.assertGreaterEqual(active.count("call readByteDeadline"), 2)
        self.assertIn("ld d, 5", passive)
        self.assertIn("dec d\n    jr z, .passiveLenAbort", passive)
        self.assertIn("ld de, 2049", passive)
        self.assertIn("jr nc, .passiveLenAbort", passive)

    def test_ipd_prefix_uses_one_wallclock_deadline_on_both_targets(self) -> None:
        net = source("modules/net.asm")
        matcher = section(
            "modules/net.asm", "matchSeqDeadline:", "; ============================================================================="
        )
        prefix = section("modules/net.asm", ".waitIPD_gotPlus:", ".chunkLoop:")
        self.assertIn("call readByteDeadline", matcher)
        self.assertNotIn("IFDEF NEXT_UART", matcher)
        self.assertIn("call StartXferTimeout", prefix)
        self.assertIn("call matchSeqDeadline", prefix)
        self.assertNotIn("call readByteShortTimeout", prefix)

    def test_passive_pull_does_not_drain_the_next_ipd_notification(self) -> None:
        passive = section(
            "modules/net.asm", ".passiveRequest:", "; TIGHT RECV LOOP"
        )
        fast_done = section(
            "modules/net.asm", ".fast_recv_done:", ".recv_crc_ready:"
        )
        empty_pull = passive.split(".passiveLenDone:", 1)[1].split(
            ".passiveLenNonzero:", 1
        )[0]
        self.assertNotIn("call checkOkErr", empty_pull)
        self.assertNotIn("call checkOkErr", fast_done)

    def test_cipsend_prompt_uses_patient_transfer_deadline(self) -> None:
        reply = section("modules/net.asm", "sendReplyCommand:", "ack_cipsend:")
        self.assertIn("call StartXferTimeout", reply)
        self.assertNotIn("call StartAtTimeout", reply)

    def test_recovery_is_bounded_and_falls_back_to_full_restore(self) -> None:
        net = source("modules/net.asm")
        passive = section("modules/net.asm", ".passiveRequest:", "; TIGHT RECV LOOP")
        abort = section("modules/net.asm", "generic_abort_status:", "; --- Entry points")
        self.assertIn("PASSIVE_RETRIES  = 3", net)
        self.assertIn("call .passiveMatchLong", passive)
        self.assertIn("jp .passiveRetryOrWait", passive)
        self.assertIn("call Wifi_RearmServerVerified", abort)
        self.assertIn("call Wifi_RearmServer", abort)
        self.assertIn("call nc, getMyIp", abort)
        self.assertIn("call Wifi_RestoreListen", abort)
        self.assertLess(
            abort.index("call Wifi_RearmServerVerified"),
            abort.index("call Wifi_RestoreListen"),
        )

    def test_next_cold_start_resets_inherited_esp_session(self) -> None:
        init = section("modules/net.asm", "init:", ".err_msg:")
        self.assertIn("call Wifi_StartupListen", init)
        self.assertIn("call Wifi_RestoreListen", init)
        self.assertIn(
            "call Wifi_ResetInheritedEsp\n    jr c, .err\n    jp showListeningInfo",
            init,
        )

        # Next startup accepts only a live 115200 ESP: one short probe, then
        # an immediate GPIO reset. No escape sequence and no other baud.
        startup = section(
            "modules/net.asm", "Wifi_StartupListen:", "Wifi_RestoreListen:"
        )
        self.assertIn("call VerifyAt115200", startup)
        self.assertEqual(startup.count("Wifi_ResetInheritedEsp"), 3)
        self.assertIn("call Wifi_RearmServerVerified", startup)
        self.assertIn("call getMyIp\n    ret nc", startup)
        self.assertNotIn("Wifi_EnsureCommandMode", startup)
        self.assertNotIn("setBaud2000000", startup)

        inherited = section(
            "modules/net.asm", "Wifi_ResetInheritedEsp:", "Wifi_RestoreListen:"
        )
        self.assertIn("call Wifi_HardReset115200", inherited)
        self.assertIn("call Wifi_WaitForIp", inherited)
        self.assertIn("jp Wifi_RearmServer", inherited)
        self.assertNotIn("Wifi_AfterEspReset", inherited)
        self.assertLess(
            inherited.index("call Wifi_HardReset115200"),
            inherited.index("call Wifi_WaitForIp"),
        )

        hard_reset = section(
            "modules/net.asm", "Wifi_HardReset115200:", "Enable230400:"
        )
        for token in (
            "ld b, GPIO_RESET_TRIES",
            "push bc",
            "call @Uart.espResetPulse",
            "call @Uart.init",
            "ld (fast_baud_active), a",
            "ld a, GPIO_READY_TICKS",
            "call Wifi_WaitReady",
            "pop bc",
            "ret nc",
            "djnz .reset",
        ):
            self.assertIn(token, hard_reset)
        self.assertIn("GPIO_RESET_TRIES    = 2", source("modules/net.asm"))
        self.assertLess(
            hard_reset.index("call @Uart.init"),
            hard_reset.index("call @Uart.espResetPulse"),
        )
        self.assertLess(
            hard_reset.index("call @Uart.espResetPulse"),
            hard_reset.index("ld a, GPIO_READY_TICKS"),
        )

        self.assertEqual(
            source("modules/net.asm").count("call Wifi_HardReset115200"), 3
        )
        self.assertEqual(
            source("modules/net.asm").count(
                "call Wifi_HardReset115200\n    ret c"
            ),
            2,
        )

        wait_ip = section(
            "modules/net.asm", "Wifi_WaitForIp:", "Wifi_StartupListen:"
        )
        for token in (
            "ld e, 12",
            "push de",
            "call getMyIp",
            "pop de",
            "ret nc",
            "dec e",
            "ld b, 25",
            "halt",
            "djnz .pause",
        ):
            self.assertIn(token, wait_ip)
        self.assertNotIn("cp 'P'", wait_ip)
        reset = section(
            "modules/net.asm", "Wifi_ResetESP:", "Wifi_AfterEspReset:"
        )
        self.assertIn(
            "IFDEF NEXT_UART\n    jp Wifi_ResetInheritedEsp\n    ELSE",
            reset,
        )

    def test_cifsr_parser_is_anchored_to_exact_staip_asm(self) -> None:
        get_ip = section("modules/net.asm", "getMyIp:", "; HELPERS AT/UART")
        for token in (
            "ld hl, .seq_staip",
            "call matchSeq",
            "call checkOkErr",
            '.seq_staip: db "CIFSR:STAIP,\\\"", 0',
        ):
            self.assertIn(token, get_ip)
        self.assertNotIn("cp 'P'", get_ip)

    def test_next_soft_rearm_is_verified_but_reset_configuration_stays_raw(self) -> None:
        net = source("modules/net.asm")
        restore = section(
            "modules/net.asm", "Wifi_RestoreListen:", "Wifi_RearmServer:"
        )
        self.assertIn("jp Wifi_ResetInheritedEsp", restore)
        self.assertIn("call Wifi_RearmServerVerified", restore)
        self.assertIn("call Wifi_RearmServer\n    ENDIF", restore)

        verified = section(
            "modules/net.asm", "Wifi_RearmServerVerified:", "Wifi_VerifyServer:"
        )
        self.assertIn(
            "call Wifi_RearmServer\n    ret c",
            verified,
        )

        raw = section(
            "modules/net.asm", "Wifi_RearmServer:", "Wifi_RearmServerVerified:"
        )
        self.assertNotIn("Wifi_VerifyServer", raw)
        configure = section(
            "modules/net.asm", "Wifi_ConfigureListen:", ".configure_failed:"
        )
        self.assertIn("call Wifi_RearmServer", configure)
        self.assertNotIn("Wifi_RearmServerVerified", configure)

        verify = section(
            "modules/net.asm", "Wifi_VerifyServer:", "Wifi_ResetESP:"
        )
        self.assertIn('msg_cipserver_status: db "+CIPSERVER:1,", 0', net)
        for token in (
            "call espSendAtCmdZ\n    ret c",
            "call StartXferTimeout",
            "call matchSeqDeadline",
            "ld hl, server_port_text",
            "cp 13",
            "cp 10",
            "cp ','",
            "call checkOkErr",
            "ld hl, checkAtReply.errTail",
            "ld hl, checkAtReply.failTail",
            "call Wifi_FlushSilence\n    or a\n    ret",
        ):
            self.assertIn(token, verify)
        self.assertNotIn("call StartAtTimeout", verify)
        self.assertLess(
            verify.index("call espSendAtCmdZ"),
            verify.index("call StartXferTimeout"),
        )
        self.assertLess(
            verify.index("call StartXferTimeout"),
            verify.index("call matchSeqDeadline"),
        )
        self.assertLess(
            verify.index("call matchSeqDeadline"),
            verify.index("call checkOkErr"),
        )

    def test_next_baud_failure_resets_directly(self) -> None:
        verify = section("modules/net.asm", "VerifyAt115200:", "Enable230400:")
        enable = section("modules/net.asm", "Enable230400:", "Normalize115200:")
        normalize = section("modules/net.asm", "Normalize115200:", "WaitTwoFrames:")

        verify_order = (
            "call @Uart.setBaud115200",
            "call Wifi_FlushSilence",
            "call espSendAtCmdZ",
            "call checkOkErr",
            "ld (fast_baud_active), a",
        )
        verify_positions = [verify.index(token) for token in verify_order]
        self.assertEqual(verify_positions, sorted(verify_positions))
        self.assertIn("call espSendAtCmdZ\n    ret c", verify)
        self.assertIn("call checkOkErr\n    ret c", verify)

        self.assertTrue(enable.startswith("\n    ld a, 1\n    jr EnableBaud"))
        self.assertIn("Enable2000000:\n    ld a, 2\n\nEnableBaud:", enable)
        enable_setup_order = (
            "call espSendAtCmdZ",
            "call WaitTwoFrames",
            "call @Uart.setBaud230400",
        )
        enable_setup_positions = [
            enable.index(token) for token in enable_setup_order
        ]
        self.assertEqual(enable_setup_positions, sorted(enable_setup_positions))
        self.assertIn("call @Uart.setBaud2000000", enable)
        enable_probe = enable.split(".verify:", 1)[1]
        enable_order = (
            "call Wifi_FlushSilence",
            "call espSendAtCmdZ",
            "call checkOkErr",
            "call Wifi_ResetInheritedEsp",
            "ret c",
            "xor a",
        )
        enable_positions = [enable_probe.index(token) for token in enable_order]
        self.assertEqual(enable_positions, sorted(enable_positions))
        self.assertIn(
            "call espSendAtCmdZ\n    jr c, .recover115200\n    call checkOkErr",
            enable_probe,
        )
        self.assertNotIn("call VerifyAt115200", enable)
        self.assertNotIn("call Wifi_HardReset115200", enable)
        self.assertNotIn("Wifi_RestoreListen", enable)
        self.assertIn(
            'msg_at_uart_2000000: db "+UART_CUR=2000000,8,1,0,0", 0',
            source("modules/net.asm"),
        )
        self.assertIn(
            'msg_at_uart_230400: db "+UART_CUR=230400,8,1,0,0", 0',
            source("modules/net.asm"),
        )

        normalize_order = (
            "call espSendAtCmdZ",
            "call WaitTwoFrames",
            "call VerifyAt115200",
            "ret nc",
            "call Wifi_HardReset115200",
        )
        normalize_positions = [normalize.index(token) for token in normalize_order]
        self.assertEqual(normalize_positions, sorted(normalize_positions))
        self.assertEqual(normalize.count("call VerifyAt115200"), 1)
        self.assertIn("call espSendAtCmdZ\n    jr c, .hardReset115200", normalize)

        ready = section("boot.asm", ".ready:", ".recv:")
        self.assertIn("call Wifi.Enable2000000", ready)
        self.assertIn("call Wifi.Enable230400", ready)
        self.assertIn("ld (safe_mode_notice_pending), a", ready)
        self.assertNotIn("call drawSafeMode", ready)
        self.assertNotIn("drawFastSpeedBadge", ready)
        self.assertNotIn("call Wifi.init\n    jr .ready", ready)

        parser = section("boot.asm", "ConfigureServerPort:", "port_arg_start:")
        self.assertIn('.optFast: db "FAST", 0', parser)
        self.assertIn('.optSafe: db "SAFE", 0', parser)
        self.assertIn("and #DF", parser)
        self.assertIn("ld (baud_preference), a", parser)
        startup = section("boot.asm", "start:", ".configure_dir:")
        self.assertIn("call ConfigureServerPort", startup)
        self.assertNotIn("call Wifi.OperationStateInit", startup)

    def test_next_restore_probes_inherited_baud_before_gpio(self) -> None:
        restore = section(
            "modules/net.asm", "Wifi_RestoreListen:", "Wifi_RearmServer:"
        )
        fault, restore = restore.split("ENDIF", 1)
        self.assertIn("ld a, (@Uart._rx_errors)", fault)
        self.assertIn("jp nz, Wifi_ResetInheritedEsp", fault)
        next_path = restore.split("IFDEF NEXT_UART", 1)[1].split("ENDIF", 1)[0]
        ordered = (
            "ld a, (fast_baud_active)",
            "or a",
            "jr nz, .gpio_reset",
            "call @Uart.setBaud2000000",
            "ld a, 2\n    ld (fast_baud_active), a",
            "call Wifi_EnsureCommandMode",
            "jr nc, .soft_path",
            "jp Wifi_ResetInheritedEsp",
        )
        positions = [next_path.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))
        self.assertIn(
            "call Wifi_EnsureCommandMode\n    jr nc, .soft_path", next_path
        )

    def test_rearm_exits_transparent_mode_before_mux(self) -> None:
        net = source("modules/net.asm")
        rearm = section(
            "modules/net.asm", "Wifi_RearmServer:", "Wifi_ResetESP:"
        )
        self.assertIn('msg_cipmode0: db "+CIPMODE=0", 0', net)
        self.assertIn("ld hl, msg_cipmode0", rearm)
        self.assertLess(
            rearm.index("ld hl, msg_cipmode0"),
            rearm.index("ld hl, msg_at_server_off"),
        )
        self.assertLess(
            rearm.index("ld hl, msg_at_server_off"),
            rearm.index("ld hl, cmd_list_basic"),
        )
        self.assertNotIn("msg_cipmode0", section(
            "modules/net.asm", "cmd_list_basic:", "SendCmdListCheck:"
        ))

    def test_closed_event_must_match_active_socket(self) -> None:
        prefix = section("modules/net.asm", ".maybeClosedPrefix:", ".maybeClosed:")
        closed = section("modules/net.asm", ".closedConfirmed:", "; RUTINAS DE ABORTO")
        self.assertIn("cp ','", prefix)
        self.assertIn("cp 'C'", prefix)
        guard = (
            "ld a, (incoming_socket_id)\n"
            "    ld hl, active_socket_id\n"
            "    cp (hl)\n"
            "    jp nz, .waitIPD"
        )
        self.assertIn(guard, closed)
        self.assertLess(closed.index(guard), closed.index("ld a, (xfer_done)"))

    def test_manifest_frames_are_bound_to_v3_operation_state(self) -> None:
        queue = source("modules/queue_ui.asm")
        net = source("modules/net.asm")
        self.assertIn("QUEUE_MANIFEST_VERSION = 3", queue)
        self.assertIn("QUEUE_MANIFEST_HEADER_BYTES = 40", queue)
        self.assertIn("OperationStateAcceptManifest:", queue)
        self.assertIn("call QueueFindCurrentName", net)

        gate = section("modules/net.asm", ".p3_file:", "; --- MANEJADORES")
        self.assertLess(
            gate.index("call ValidateManifestBudget"),
            gate.index("call UI.QueueDrawCurrentFile"),
        )
        requirement = gate.split(".p3_file_owned:", 1)[1].split(
            "ld a, (queue_manifest_loaded)", 1
        )[0]
        self.assertIn("ld a, (update_mode)", requirement)

    def test_multibatch_close_preserves_global_operation(self) -> None:
        net = source("modules/net.asm")
        expected_close = section("modules/net.asm", ".closedConfirmed:", ".closedActive:")
        self.assertIn("ld hl, operation_state_expected_socket", expected_close)
        self.assertIn("jp .waitIPD", expected_close)
        self.assertNotIn("call UI.QueueResetLocalManifest", expected_close)
        self.assertNotIn("call Wifi_RearmServer", expected_close)

        local_complete = section(
            "modules/net.asm", ".local_manifest_complete:", ".crc_fail_link_dead:"
        )
        self.assertLess(
            local_complete.index("call QueueResetLocalManifest"),
            local_complete.index("call ResetActiveSocket"),
        )
        self.assertIn('db " q3"', net)

    def test_next_runtime_fallback_uses_explicit_flow_control(self) -> None:
        self.assertIn("DEFINE NEXT_PASSIVE_RECV", source("dot_next.asm"))
        self.assertIn("DEFINE NEXT_DUAL_RECV", source("dot_next.asm"))
        self.assertFalse((SERVER / "dot_next_legacy.asm").exists())
        self.assertFalse((SERVER / "brzxl_loader.asm").exists())
        self.assertNotIn("brzxl", source("Makefile").lower())
        net = source("modules/net.asm")
        self.assertIn("IFDEF NEXT_PASSIVE_RECV\nmsg_at_ciprecvmode1", net)
        rearm = section("modules/net.asm", "Wifi_RearmServer:", "Wifi_RearmServerVerified:")
        self.assertIn("IFDEF NEXT_FORCE_LEGACY_FLOW", rearm)
        self.assertIn("jr .legacy_receive_mode", rearm)
        self.assertIn("call checkOkErr\n    jr nc, .receive_mode_ready", rearm)
        self.assertIn("or a\n    scf\n    ret z", rearm)
        self.assertIn("ld (legacy_flow_mode), a", rearm)
        self.assertIn("ld hl, 'f' | ('1' << 8)", rearm)
        self.assertIn("ld (probe_flow_suffix), hl", rearm)
        self.assertIn("ld (probe_flow_suffix + 2), a", rearm)
        self.assertNotIn("drawLegacyBannerMark", rearm)
        checker = section("modules/net.asm", "checkOkErr:", "Wifi_FlushSilence:")
        self.assertIn(".timeout_err:\n    xor a", checker)
        self.assertIn("ld b, 1", checker)
        self.assertIn("ld a, b\n    or a\n    ret z", checker)
        self.assertIn("probe_flow_suffix: db ','", net)
        dual_receive = section("modules/net.asm", ".haveData:", ".passiveRequest:")
        self.assertIn("ld de, (block_part)", dual_receive)
        self.assertIn("ld (data_avail), hl\n        ex de, hl\n        jp .readChunk", dual_receive)
        slow_wait = section("modules/net.asm", ".waitIPD_slow:", ".slow_timeout_abort:")
        self.assertIn("ld a, (legacy_flow_mode)", slow_wait)
        self.assertIn("jr nz, .slow_timeout_abort", slow_wait)
        self.assertLess(
            slow_wait.index("ld a, (legacy_flow_mode)"),
            slow_wait.index("jp .passiveRequest"),
        )
        payload = section("modules/net.asm", ".payload:", ".manifest_payload:")
        manifest = section("modules/net.asm", ".manifest_payload:", ".manifest_complete:")
        self.assertIn("call MaybeLegacyFlowAck", payload)
        self.assertIn("call MaybeLegacyFlowAck", manifest)
        self.assertLess(
            payload.index("call UI.MaybeUpdateTransferInfo"),
            payload.index("call MaybeLegacyFlowAck"),
        )
        self.assertLess(
            manifest.index("call UpdateCountersBC"),
            manifest.index("call MaybeLegacyFlowAck"),
        )
        flow_ack = section("modules/net.asm", "MaybeLegacyFlowAck:", "UpdateCountersBC:")
        self.assertIn("ld hl, (done_lo)", flow_ack)
        self.assertIn("and ((LEGACY_FLOW_1K_BLOCK_BYTES >> 8) - 1)", flow_ack)
        self.assertIn("SendLegacyFlowCredit:", flow_ack)
        self.assertNotIn("jp SendLegacyFlowCredit", flow_ack)
        credit = section("modules/net.asm", "SendLegacyFlowCredit:", "UpdateCountersBC:")
        self.assertIn("ld a, (legacy_flow_mode)", credit)
        self.assertIn("call flushUartQuick", credit)
        self.assertIn("jp sendAck", credit)
        manifest_header = section(
            "modules/net.asm", ".queue_manifest_index_ok:", ".p3_file:"
        )
        self.assertIn(
            "call StartQueueManifest\n    IFDEF NEXT_DUAL_RECV\n"
            "    call SendLegacyFlowCredit",
            manifest_header,
        )
        file_header = section("modules/net.asm", ".session_tick_ready:", ".payload:")
        self.assertIn(
            "IFDEF NEXT_DUAL_RECV\n    ld a, 4 : ld (hdr_phase), a\n"
            "    call SendLegacyFlowCredit",
            file_header,
        )
        banner = source("boot.asm")
        self.assertNotIn("drawFastSpeedBadge", banner)
        self.assertNotIn("speedBadgeFastGlyph", banner)
        safe_mode = section("boot.asm", "drawSafeModeIfPending:", "drawBannerMeta:")
        self.assertIn(
            "ld a, (safe_mode_notice_pending)\n    or a\n    ret z\n", safe_mode
        )
        self.assertNotIn("ld (safe_mode_notice_pending), a", safe_mode)
        self.assertIn("ld (UI.font64_reduced), a", safe_mode)
        self.assertIn("ld a, 5", safe_mode)
        self.assertIn("ld (UI.font64_y_offset), a", safe_mode)
        self.assertIn("ld a, 20", safe_mode)
        self.assertIn("ld e, SAFE_MODE_COL64", safe_mode)
        self.assertIn('msg_safe_mode: db "SAFE MODE", 0', safe_mode)
        self.assertIn("SAFE_MODE_COL64 = 64 - 9", banner)

        waiting = section("modules/ui.asm", "Wifi_UiResetToWaiting:", "msg_status_receiving_file:")
        self.assertIn("call @drawSafeModeIfPending", waiting)
        self.assertLess(
            waiting.index("call QueueClearRows"),
            waiting.index("call @drawSafeModeIfPending"),
        )
        self.assertLess(
            waiting.index("call @drawSafeModeIfPending"),
            waiting.index("jp showStatusConnecting.neutral"),
        )

    def test_wifi_events_preserve_an_idle_continuation_lease(self) -> None:
        event = section("modules/net.asm", ".handleEspEvent:", ".seq_wifi_disconnect:")
        local_state = section(
            "modules/net.asm", "TransferSocketStateActive:", "TransferStateActive:"
        )
        global_state = section(
            "modules/net.asm", "TransferStateActive:", "ResetActiveSocket:"
        )
        self.assertIn("call TransferSocketStateActive", event)
        self.assertNotIn("call TransferStateActive", event)
        self.assertNotIn("call Wifi.init", event)
        self.assertIn("call HeaderOrFileActive", local_state)
        self.assertIn("(queue_manifest_loaded)", local_state)
        self.assertNotIn("operation_state_active", local_state)
        self.assertIn("call TransferSocketStateActive", global_state)
        self.assertIn("(operation_state_active)", global_state)

    def test_crc_failure_tracks_close_only_for_a_global_operation(self) -> None:
        status = section(
            "modules/net.asm", ".crc_fail_last_status:", ".crc_fail_show_status:"
        )
        guard = "ld a, (operation_state_active)\n    or a\n    jr z, .crc_fail_wait_status"
        self.assertIn(guard, status)
        self.assertLess(
            status.index(guard),
            status.index("ld (operation_state_expected_close), a"),
        )

    def test_inter_manifest_foreign_header_timeout_is_local_only(self) -> None:
        parser = section("modules/net.asm", ".waitIPD_gotPlus:", ".chunkLoop:")
        self.assertIn("jp .inter_manifest_local_drop", parser)
        drop = section(
            "modules/net.asm", ".inter_manifest_local_drop:",
            "; =============================================================================\n; RUTINAS DE ABORTO",
        )
        self.assertIn("ld a, (operation_state_active)", drop)
        self.assertIn("call PendingSocketUnrelated", drop)
        self.assertIn("jp nc, Wifi_ProtoAbort", drop)
        self.assertIn("call QueueResetLocalManifest", drop)
        self.assertIn("call ResetActiveSocket", drop)
        self.assertIn("jp recv_keep_ui_preserve_lease", drop)
        closed = section("modules/net.asm", ".closed_continue:", ".closed_continue_local:")
        self.assertIn("call PendingSocketUnrelated", closed)
        self.assertIn("jr c, .inter_manifest_local_drop", closed)
        ownership = section("modules/net.asm", "PendingSocketUnrelated:", "CheckDiscardLease:")
        for flag in ("operation_state_active", "queue_manifest_loaded", "update_mode",
                     "manifest_mode", "cancel_mode"):
            self.assertIn(f"ld a, ({flag})", ownership)
        self.assertIn("jp ManifestMatchesActiveOperation", ownership)

    def test_active_manifest_index_mismatch_drains_without_lease_reset(self) -> None:
        gate = section("modules/net.asm", ".p3_not_cancel:", ".p3_file:")
        self.assertIn("ld a, (batch_curr)", gate)
        self.assertIn("ld a, (operation_state_active)", gate)
        self.assertIn("jp .p3_reject_unrelated", gate)
        reject = section("modules/net.asm", ".p3_reject_unrelated:", ".p3_update_idle:")
        self.assertIn("call StartDiscardUnrelated", reject)
        shared = section("modules/net.asm", "StartDiscardUnrelated:", "DropUnrelatedSocket:")
        self.assertIn("ld (hdr_phase), a", shared)
        self.assertNotIn("Wifi_ProtoAbort", reject)

    def test_cancel_envelope_requires_fixed_index_and_total(self) -> None:
        phase2 = section("modules/net.asm", ".phase2:", ".phase3:")
        self.assertIn("cp 9", phase2)
        self.assertIn("jr nz, .meta_cancel_candidate", phase2)
        candidate = section(
            "modules/net.asm", ".meta_cancel_candidate:", ".phase3:"
        )
        self.assertIn("ld (name_pos), a", candidate)
        self.assertIn("ld a, 3", candidate)
        self.assertNotIn("ld a, 4", candidate)
        cancel = section("modules/net.asm", "StartCancelFrame:", "ValidateManifestBudget:")
        self.assertIn("ld a, (batch_curr)", cancel)
        self.assertIn("ld a, (batch_total)", cancel)
        self.assertIn("cp 1", cancel)
        self.assertIn("ld de, 12", cancel)
        self.assertIn("jp StartDiscardUnrelated", cancel)
        payload = section("modules/net.asm", "ValidateCancelPayload:", "ManifestMatchesActiveOperation:")
        self.assertIn("msg_cancel_magic", payload)
        self.assertIn("operation_state_op_id", payload)

    def test_crc_failed_update_reports_rejection_not_wait_next(self) -> None:
        status = section("modules/net.asm", ".crc_fail_last_status:", ".crc_fail_show_status:")
        update = status.split(".crc_fail_operation_status:", 1)[0]
        self.assertIn("ld a, (update_mode)", update)
        self.assertIn("ld hl, msg_err_update", update)
        batch_end = section("modules/net.asm", ".crc_fail_batch_end:", ".local_manifest_complete:")
        self.assertIn("jp nz, CleanupRejectedUpdate", batch_end)
        cleanup = section("modules/net.asm", "CleanupRejectedUpdate:", "SelectLainNameBuffer:")
        self.assertIn("ld (update_mode), a", cleanup)
        self.assertNotIn("msg_status_wait_next", update)

    def test_internal_esxdos_classifications_are_named_and_out_of_band(self) -> None:
        esxdos = source("modules/esxdos.asm")
        net = source("modules/net.asm")
        for name, value in (
            ("ESXDOS_INTERNAL_PROTECTED", "#E0"),
            ("ESXDOS_INTERNAL_BAD_PATH", "#E1"),
            ("ESXDOS_INTERNAL_LEAF_MISMATCH", "#E2"),
            ("ESXDOS_INTERNAL_DISK_QUERY", "#E3"),
            ("ESXDOS_INTERNAL_CWD_FAILURE", "#E4"),
        ):
            self.assertRegex(esxdos, rf"{name}\s+=\s+{value}")
        self.assertIn("cp @EsxDOS.ESXDOS_INTERNAL_PROTECTED", net)
        self.assertIn("cp @EsxDOS.ESXDOS_INTERNAL_BAD_PATH", net)
        self.assertIn("cp @EsxDOS.ESXDOS_INTERNAL_LEAF_MISMATCH", net)
        self.assertNotIn("ld a, 2\n    scf", esxdos)
        protected = section(
            "modules/esxdos.asm", "prepareFileProtectedResult:", ".dir_ok:"
        )
        self.assertIn("cp ESXDOS_INTERNAL_PROTECTED", protected)
        self.assertIn("ret nz", protected)
        self.assertIn("ESXDOS_INTERNAL_CWD_FAILURE", esxdos)

    def test_autoupdate_name_is_exact_and_manifest_brzx_stays_data(self) -> None:
        net = source("modules/net.asm")
        update = section("modules/net.asm", "IsAutoUpdateAtHL:", "IsQueueManifest:")
        self.assertIn("ld de, msg_autoupdate_name", update)
        self.assertIn("jp CompareAsciiz", update)
        self.assertIn('msg_autoupdate_name: db "BRZX", 0', net)
        compare = section("modules/net.asm", "CompareAsciiz:", "ValidateCancelPayload:")
        self.assertIn("ld a, (de)", compare)
        self.assertIn("cp (hl)", compare)
        self.assertIn("ld a, (hl)", compare)
        self.assertNotIn("and #DF", update)
        normal = section("modules/net.asm", ".p3_normal:", ".p3_classify:")
        self.assertIn("queue_manifest_loaded", normal)
        self.assertIn("jr .p3_file", normal)

    def test_crc_reply_link_failure_performs_a_full_listener_restore(self) -> None:
        dead_link = section("modules/net.asm", ".crc_fail_link_dead:", ".haveData:")
        self.assertIn("jp Wifi_ProtoAbort", dead_link)
        self.assertNotIn("WaitKeyResetToRecv", dead_link)
        self.assertNotIn("Wifi_FullRestoreWait", dead_link)

        classified = section(
            "modules/net.asm", ".crc_fail_after_del:", ".crc_fail_batch_end:"
        )
        self.assertLess(
            classified.index("ld (file_opened), a"),
            classified.index("call sendNak"),
        )

    def test_first_receiving_status_is_painted_before_manifest_ack(self) -> None:
        ready = section("modules/net.asm", ".manifest_space_ok:", ".manifest_disk_full:")
        ordered = (
            "call UI.QueueCommitManifestView",
            "ld a, 1\n    ld (batch_curr), a",
            "call UI.showStatusReceivingFile",
            "xor a\n    ld (batch_curr), a",
            "call sendManifestAck",
        )
        positions = [ready.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))

        receiving = section(
            "modules/ui.asm", "showStatusReceivingFile:", "last_status_global_current:"
        )
        for refresh in ("Display.RefreshStatus", "StatusPercent.refresh"):  # Next, Classic
            self.assertRegex(
                receiving, rf"call {refresh}  ; shown already: no frame wait mid-stream\n(    ENDIF\n|    ELSE\n)"
            )
        self.assertIn("    ENDIF\n    ret z\n", receiving)
        self.assertIn("jp showStatusConnecting.neutral", receiving)

    def test_delete_cleanup_reports_unlink_and_never_retries_close(self) -> None:
        esxdos = source("modules/esxdos.asm")
        delete_file = section("modules/esxdos.asm", "deleteFile:", "prepareFileProtectedResult:")
        delete_update = section(
            "modules/esxdos.asm", "deleteUpdateTemp:", "msg_upd_ren:"
        )
        for cleanup in (delete_file, delete_update):
            self.assertEqual(cleanup.count("call closeOnly"), 1)
            self.assertNotIn("push af", cleanup)
        self.assertIn("ESX ESX_UNLINK", delete_file)
        self.assertRegex(delete_update, r"\b(?:call|jp)\s+unlink_path\b")

        close = section(
            "modules/esxdos.asm", "closeOnly:", ";; ===================================================================="
        )
        self.assertLess(close.index("ESX ESX_FCLOSE"), close.index("ld (fhandle), a"))
        self.assertEqual(close.count("ESX ESX_FCLOSE"), 1)

        failure = section(
            "modules/net.asm", ".finalize_close_fail:", ".finalize_not_upd:"
        )
        self.assertIn("call EsxDOS.deleteUpdateTemp", failure)
        self.assertIn("ld (update_mode), a", failure)
        self.assertIn("ld (file_opened), a", failure)
        self.assertLess(
            failure.index("call EsxDOS.deleteUpdateTemp"),
            failure.index("jp Wifi_ProtoAbort"),
        )

    def test_loader_validates_payload_and_keeps_backup_path(self) -> None:
        loader = source("brzx_loader.asm")
        layout = source("payload_layout.inc")
        verify = section("brzx_loader.asm", "verify_payload:", "open_payload:")
        for token in (
            "PAYLOAD_JP_OPCODE  = #C3",
            "PAYLOAD_ENTRY_OFF  = 1",
            "PAYLOAD_SIG_OFF    = 3",
            "PAYLOAD_LEN_OFF    = 7",
        ):
            self.assertIn(token, layout)
        self.assertIn("cp PAYLOAD_JP_OPCODE", verify)
        self.assertIn("PAYLOAD_ADDR + PAYLOAD_SIG_OFF", verify)
        self.assertIn("payload_backup_abs", loader)
        self.assertLess(
            loader.index("call verify_payload"),
            loader.index("jp PAYLOAD_ADDR"),
        )


if __name__ == "__main__":
    unittest.main()
