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
    def test_host_and_server_share_payload_contract(self) -> None:
        layout = source("payload_layout.inc")
        client = source("../client/bridgezx/constants.py")
        for assembly_name, client_name in (
            ("PAYLOAD_ADDR", "BRZX_PAYLOAD_ADDRESS"),
            ("PAYLOAD_HEADER_LEN", "BRZX_PAYLOAD_HEADER_BYTES"),
            ("PAYLOAD_MAX", "SERVER_PAYLOAD_MAX_BYTES"),
        ):
            with self.subTest(assembly_name=assembly_name):
                self.assertEqual(
                    constant_value(layout, assembly_name),
                    constant_value(client, client_name),
                )
        self.assertEqual(constant_value(client, "QUEUE_BUF_BYTES"), 0x1000)
        self.assertNotIn("PAYLOAD_MAX_CLASSIC", layout)
        self.assertNotIn("PAYLOAD_MAX_NEXT", layout)

    def test_assembler_owns_memory_layout_bounds(self) -> None:
        dot = source("dot.asm")
        for assertion in (
            "ASSERT PAYLOAD_ADDR + PAYLOAD_MAX + CODE_RX_MIN_GAP <= buffer",
            "ASSERT $ <= PAYLOAD_ADDR + PAYLOAD_MAX",
            "ASSERT $ + CODE_RX_MIN_GAP <= buffer",
            "ASSERT buffer + MAX_CHUNK <= Wifi.crc16_table",
            "ASSERT Wifi.crc16_table + Wifi.CRC16_TABLE_SIZE <= Wifi.file_line",
            "ASSERT Wifi.file_line + Wifi.QUEUE_MAX_FILES + 1 <= queue_buf",
            "ASSERT queue_buf + QUEUE_BUF_SIZE + STACK_MIN_GAP <= stack_top",
            "ASSERT stack_top < #FC00",
        ):
            self.assertIn(assertion, dot)
        self.assertIn("queue_buf = #E300\nQUEUE_BUF_SIZE = #1000", dot)

    def test_update_commit_precedes_ack_and_restart(self) -> None:
        finalize = section(
            "modules/net.asm", ".finalize_transfer:", ".finalize_close_fail:"
        )
        ordered = (
            "call EsxDOS.installUpdate",
            "call sendAck",
            "call checkOkErr",
            "call WaitUpdateClientClose",
            "jr .update_success",
        )
        positions = [finalize.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))

        committed = finalize.split(".finalize_update_rejected:", 1)[0].split(
            "call sendAck", 1
        )[1]
        self.assertNotIn("Wifi_ProtoAbort", committed)
        self.assertGreaterEqual(committed.count("jr c, .update_success"), 2)

        probe = section("modules/net.asm", ".p3_done:", ".p3_normal:")
        self.assertIn("call sendProbeAck", probe)
        self.assertNotIn("installUpdate", probe)
        self.assertNotIn("update_pending", source("boot.asm") + source("modules/net.asm"))

    def test_update_install_has_recoverable_rename_order(self) -> None:
        install = section("modules/esxdos.asm", "installUpdate:", "; HL = path (ASCIIZ).")
        steps = (
            "ld hl, path_update_final\n    push hl : pop ix",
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
        self.assertIn(".lenParseInvalid:\n    jp Wifi_ProtoAbort", active)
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
        self.assertIn("call Wifi_RearmServer", abort)
        self.assertIn("call nc, getMyIp", abort)
        self.assertIn("call Wifi_RestoreListen", abort)
        self.assertLess(
            abort.index("call Wifi_RearmServer"),
            abort.index("call Wifi_RestoreListen"),
        )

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
            gate.index("call QueueDrawCurrentFile"),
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
        self.assertNotIn("call QueueResetLocalManifest", expected_close)
        self.assertNotIn("call Wifi_RearmServer", expected_close)

        local_complete = section(
            "modules/net.asm", ".local_manifest_complete:", ".crc_fail_link_dead:"
        )
        self.assertLess(
            local_complete.index("call QueueResetLocalManifest"),
            local_complete.index("call ResetActiveSocket"),
        )
        self.assertIn('db " q3"', net)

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
        for field in (
            "file_opened",
            "manifest_mode",
            "hdr_phase",
            "hdr_pos",
            "queue_manifest_loaded",
        ):
            self.assertIn(f"({field})", local_state)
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
            "call QueueCommitManifestView",
            "ld a, 1\n    ld (batch_curr), a",
            "call showStatusReceivingFile",
            "xor a\n    ld (batch_curr), a",
            "call sendAck",
        )
        positions = [ready.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))

        receiving = section(
            "modules/ui.asm", "showStatusReceivingFile:", "last_status_global_current:"
        )
        self.assertIn("STATUS_COUNT_BYTES = 6", source("modules/ui.asm"))
        self.assertIn("ld hl, (Display.last_status_ptr)", receiving)
        self.assertIn("jp nz, Display.showStatus", receiving)

    def test_delete_cleanup_reports_unlink_and_never_retries_close(self) -> None:
        esxdos = source("modules/esxdos.asm")
        delete_file = section("modules/esxdos.asm", "deleteFile:", "prepareFile:")
        delete_update = section(
            "modules/esxdos.asm", "deleteUpdateTemp:", "msg_upd_ren:"
        )
        for cleanup in (delete_file, delete_update):
            self.assertEqual(cleanup.count("call closeOnly"), 1)
            self.assertNotIn("push af", cleanup)
        self.assertIn("ESX ESX_UNLINK", delete_file)
        self.assertIn("call unlink_path", delete_update)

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
            "PAYLOAD_JP_OPCODE = #C3",
            "PAYLOAD_ENTRY_OFF = 1",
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
