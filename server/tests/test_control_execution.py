"""Execute current Classic/Next binaries; run make brzx next-poc first."""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "client"))
from bridgezx.protocol import build_cancel_frame, lain_data_header
from test_sender_execution import SenderCpu
from z80_control import Cpu


class TestControlExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = Path(__file__).resolve().parents[1]
        shared = list(server.glob("modules/*.asm"))
        shared += [server / name for name in ("dot.asm", "boot.asm", "payload_layout.inc",
                                               "sender_core.inc", "send_endpoint.inc", "font64_bowl.inc")]
        shared += [server.parent / "client/bridgezx/versions.py"]
        for binary, backend in ((server / "build/brzx.bin", "divmmc"),
                                (server / "build/next/brzxn.bin", "next")):
            if not binary.exists():
                raise unittest.SkipTest("Build both server targets for binary execution tests")
            inputs = shared + [server / f"drivers/{backend}.asm"]
            if backend == "divmmc":
                inputs += [server / "send_selection.inc", server / "send_host_store.inc"]
            if backend == "next":
                inputs += [server / "dot_next.asm", server / "next_l2abi.inc"]
            if any(p.stat().st_mtime > binary.stat().st_mtime for p in inputs):
                raise AssertionError("Stale server binaries: run make -C server brzx next-poc")
            loader = binary.with_suffix("")
            loader_inputs = [server / name for name in (
                "brzx_loader.asm", "payload_layout.inc", "next_send_host.asm", "send_endpoint.inc", "send_host_store.inc")]
            if backend == "next":
                loader_inputs += [server / name for name in (
                    "brzxn_loader.asm", "send_selection.inc", "next_l2drv.asm", "next_l2abi.inc",
                    "next_ui_c.inc", "font64_bowl.inc")]
            if not loader.exists() or any(p.stat().st_mtime > loader.stat().st_mtime for p in loader_inputs):
                raise AssertionError("Missing/stale loaders: run make -C server brzx next-poc")

    def cpus(self):
        return (Cpu(False), Cpu(True))

    def test_div16_handles_full_unsigned_divisor_range(self):
        for target, cpu in zip(("Classic", "Next"), self.cpus()):
            for divisor in (1, 2, 3, 10, 255, 256, 257, 0x7FFF, 0x8000, 0x8001, 0xFFFE, 0xFFFF):
                for dividend in sorted({0, 1, divisor - 1, divisor, min(divisor + 1, 0xFFFF),
                                        0x7FFF, 0x8000, 0xAAAA, 0xFFFF}):
                    with self.subTest(target=target, dividend=dividend, divisor=divisor):
                        cpu.pair(2, dividend)
                        cpu.pair(0, divisor)
                        stack = cpu.sp
                        self.assertIsNone(cpu.run("Wifi.Div16"))
                        self.assertEqual((cpu.pair(2), cpu.pair(1)), divmod(dividend, divisor))
                        self.assertEqual(cpu.pair(0), divisor)
                        self.assertEqual(cpu.sp, stack)

    def relaunch(self, cpu, preference):
        """From RelaunchLoader to the RST #20 that leaves the dot command."""
        order = []
        def step(c, label):
            order.append(label)
            if label == "L2.Check":
                c.f |= 1  # the parked page is not this payload's driver

        for label in ("EsxDOS.promoteLoader", "L2.Check", "Uart.capDisarm"):
            cpu.hook(label, lambda c, label=label: step(c, label))
        cpu.hook("L2.Free", lambda c: self.fail("no driver page was parked"))
        leave = "RelaunchLoader.leave"
        cpu.iy = 0x1234
        self.assertEqual(cpu.run("RelaunchLoader", (leave,)), leave)
        self.assertEqual(cpu.iy, 0x5C3A)
        self.assertEqual(cpu.mem[cpu.addr(leave) - 1], 0xFB)  # EI before RST #20
        # No ticket in the stock image: never consume an abandoned .LDR.
        self.assertEqual(order, ["L2.Check", "Uart.capDisarm"])
        base = cpu.addr("queue_buf")
        self.assertEqual((cpu.sp, cpu.pair(2)), (cpu.addr("stack_top"), base))
        self.assertEqual(bytes(cpu.mem[base:base + 2]), b"\xdd\x21")  # LD IX,command
        self.assertEqual(bytes(cpu.mem[base + 4:base + 6]), b"\xcf\x8f")  # M_EXECCMD
        self.assertEqual(bytes(cpu.mem[base + 6:base + 10]), b"\xed\x91\x02\x01")  # soft reset
        command = cpu.mem[base + 2] | cpu.mem[base + 3] << 8
        option = {"SAFE": b"-safe "}.get(preference, b"")
        expected = b"BRZXN " + option + b"65535\0"
        self.assertEqual(bytes(cpu.mem[command:command + len(expected)]), expected)

    def test_warm_reload_preserves_port_and_next_baud_preference(self):
        for target, preference in (("Classic", None), ("Next", "AUTO"),
                                   ("Next", "SAFE")):
            with self.subTest(target=target, preference=preference):
                extra = () if target == "Next" else (4,)  # SEC_UPD loaded at #C000 on Classic
                cpu = SenderCpu(target == "Next", embedded=True, mode="recv", extra_sections=extra)
                # F_READ replaces the whole running payload, including its old options.
                server_dir = Path(__file__).resolve().parents[1]
                binary = server_dir / ("build/next/brzxn.bin" if target == "Next" else "build/brzx.bin")
                cpu.esx_file = binary.read_bytes()
                cpu.write("allow_system_dirs", 1)
                if preference:
                    mode = cpu.addr("BAUD_PREF_" + preference)
                    cpu.write("baud_preference", mode)
                port = cpu.addr("Wifi.server_port_text")
                cpu.mem[port:port + 6] = b"65535\0"
                freed = []
                if target == "Next":
                    cpu.write("L2.PAGE_PARK", 42)
                    cpu.write("Uart.cap_on", 0xF3)

                    def fake_bank(c):
                        freed.append((c.alt[3], c.alt[4] << 8 | c.alt[5]))
                        c.f = 1

                    cpu.hook("L2.Bank", fake_bank)
                # Next never continues under the previous image's resident loader.
                entry = "RelaunchLoader" if target == "Next" else "Display.clrscr"
                self.assertEqual(
                    cpu.run("Wifi.RestartInstalledPayload", (entry,), limit=2000000),
                    entry,
                )
                self.assertEqual(cpu.esx_closed, [3])
                if target == "Next":
                    self.assertEqual(freed, [(42, 3)])
                    self.assertEqual((cpu.read("L2.page"), cpu.read("L2.PAGE_PARK")), (0, 0))
                    self.assertEqual(cpu.read("Uart.cap_on"), 0)
                    isr = cpu.addr("Wifi.IM2_ISR")
                    self.assertEqual(bytes(cpu.mem[isr : isr + 3]), b"\xfb\xed\x4d")
                    self.relaunch(cpu, preference)
                    continue
                self.assertEqual(cpu.read("warm_restart_mode"), 3)
                self.assertEqual(cpu.read("allow_system_dirs"), 0)
                self.assertEqual(cpu.mem[port:port + 6], b"65535\0")
                if preference:
                    self.assertEqual(cpu.read("baud_preference"), mode)

    def test_info_labels_preserve_render_arguments_and_continuations(self):
        labels = (
            ("COMPLETION_COL_FILES", "msg_completion_files"),
            ("COMPLETION_COL_SIZE", "msg_completion_size"),
            ("COMPLETION_COL_TIME", "msg_completion_time"),
            ("COMPLETION_COL_AVG", "msg_completion_avg"),
            ("INFO_COL_FILES", "msg_footer_files"),
            ("INFO_COL_SIZE", "msg_footer_size"),
            ("INFO_COL_VEL_LABEL", "msg_speed_label"),
            ("INFO_COL_ETA_LABEL", "msg_eta_label"),
            ("INFO_COL_ETA_DIGITS", "msg_eta_unknown"),
        )
        for cpu in self.cpus():
            call = b"\xcd" + cpu.addr("DrawInfoLabel").to_bytes(2, "little")
            sites = [i for i in range(0x8000, cpu.addr("rcv_end"))
                     if cpu.mem[i:i + 3] == call]
            self.assertEqual(len(sites), len(labels))
            for site, (column, text) in zip(sites, labels):
                observed = []
                def render(c):
                    observed.append((c.r[7], c.r[3], c.pair(2)))
                    c.r[:] = [0xA5] * 8  # Renderer may destroy descriptor registers.
                cpu.hook("drawStr64At", render)
                cpu.symbols["label_fixture"] = 0x6000
                cpu.mem[0x6000:0x6007] = cpu.mem[site:site + 6] + b"\xc9"
                sp = cpu.sp
                cpu.run("label_fixture")
                self.assertEqual(observed, [(cpu.addr("QUEUE_INFO_ROW"),
                                             cpu.addr(column), cpu.addr(text))])
                self.assertEqual(cpu.sp, sp)

    def test_stats_reset_changes_only_live_and_painted_statistics(self):
        for cpu in self.cpus():
            start = cpu.addr("xfer_speed_kbs")
            cpu.mem[start:start + 8] = bytes(range(8))
            before = bytes(cpu.mem)
            sp = cpu.sp
            cpu.run("ResetTransferStats")
            self.assertEqual(cpu.mem[start:start + 8], b"\xff" * 8)
            self.assertEqual(cpu.mem[:start], before[:start])
            self.assertEqual(cpu.mem[start + 8:sp - 2], before[start + 8:sp - 2])
            self.assertEqual(cpu.sp, sp)

    def feed(self, cpu, data, reader="readByteAtTimeout"):
        data = iter(data)

        def read(c):
            value = next(data, None)
            c.r[7] = value or 0
            c.f = int(value is not None)

        cpu.hook(reader, read)

    def test_exact_control_names(self):
        for cpu in self.cpus():
            for pattern in (b"BRZX", b"BRXQUEUE", b"BRXCANCEL"):
                for candidate in (pattern, pattern + b"X", pattern[:-1], b"X" + pattern):
                    cpu.mem[0x6000:0x6000 + len(candidate) + 1] = candidate + b"\0"
                    cpu.mem[0x6100:0x6100 + len(pattern) + 1] = pattern + b"\0"
                    cpu.pair(2, 0x6000)
                    cpu.pair(1, 0x6100)
                    cpu.run("CompareAsciiz")
                    self.assertEqual(bool(cpu.f & 64), candidate == pattern)

    def test_at_lines_and_truncation(self):
        for next_uart in (False, True):
            for data, success, explicit in (
                (b"OK\r\n", True, False), (b"\r\nAT\r\nOK\r\n", True, False),
                (b"OK", False, False), (b"OK\r", False, False),
                (b"OKjunk\r\n", False, False), (b"junkOK\r\n", False, False),
                (b"OKjunk\r\nOK\r\n", True, False), (b"O\nOK\r\n", True, False),
                (b"ERROR\r\n", False, True), (b"FAIL\r\n", False, True),
                (b"ERROR", False, False), (b"FAILjunk\n", False, False),
                (b"X" * 81 + b"OK\r\n", False, False),
            ):
                with self.subTest(next=next_uart, data=data):
                    cpu = Cpu(next_uart)
                    self.feed(cpu, data)
                    cpu.run("checkOkErr")
                    self.assertEqual(not cpu.f & 1, success)
                    if not success:
                        self.assertEqual(cpu.r[7], int(explicit))

    def test_classic_rearm_restores_active_receive_before_listening(self):
        for inherited_passive, mode_reply, success in (
            (True, b"OK\r\n", True),
            (False, b"OK\r\n", True),
            (False, b"ERROR\r\n", True),  # Firmware with active receive only.
            (True, b"", False),
        ):
            with self.subTest(inherited_passive=inherited_passive, mode_reply=mode_reply):
                cpu = Cpu()
                commands = []
                passive = inherited_passive

                def send(c):
                    nonlocal passive
                    start = c.pair(2)
                    command = bytes(c.mem[start:c.mem.index(0, start)])
                    commands.append(command)
                    reply = b"OK\r\n"
                    if command == b"+CIPRECVMODE=0":
                        reply = mode_reply
                        if reply == b"OK\r\n":
                            passive = False
                    elif command == b"+CIPSERVER=1,6144":
                        self.assertFalse(passive, "listener would receive bare +IPD notices")
                    self.feed(c, reply)
                    c.f = 0

                cpu.hook("closeAllConnections")
                cpu.hook("Wifi_FlushSilence")
                cpu.hook("espSendAtCmdZ", send)
                cpu.run("Wifi_RearmServer")
                self.assertEqual(not cpu.f & 1, success)
                self.assertIn(b"+CIPRECVMODE=0", commands)
                mode = commands.index(b"+CIPRECVMODE=0")
                self.assertLess(commands.index(b"+CIPSERVER=0"), mode)
                self.assertEqual(commands[mode + 1:], [b"+CIPSERVER=1,6144"] if success else [])

    def test_deadline_precedes_available_uart_byte(self):
        for cpu in self.cpus():
            cpu.write("IM2_TICKS", 20)
            cpu.mem[cpu.addr("xfer_timeout_delta") + 1] = 10
            cpu.mem[cpu.addr("timeout_limit") + 1] = 10
            reads = []
            cpu.hook("Uart.uartRead", lambda c: reads.append(True))
            cpu.run("readByteDeadline")
            self.assertFalse(cpu.f & 1)
            self.assertEqual(reads, [])

    def test_partial_continuation_timeout_closes_only_foreign_socket(self):
        frame = b"LAIN" + (100).to_bytes(4, "little") + b"\0\0FN\0\1\10BRXQUEUE"
        for next_uart, legacy in ((False, 0), (True, 0), (True, 1)):
            for length in range(1, len(frame)):
                with self.subTest(next=next_uart, legacy=legacy, length=length):
                    cpu = Cpu(next_uart)
                    cpu.write("operation_state_active", 1)
                    cpu.write("operation_state_op_id", 0x12345678, 8)
                    cpu.write("active_socket_id", ord("1"))
                    cpu.write("socket_id", ord("1"))
                    cpu.write("incoming_socket_id", ord("1"))
                    cpu.write("xfer_start_frames", 100, 2)
                    cpu.write("IM2_TICKS", 100, 3)
                    if next_uart:
                        cpu.write("legacy_flow_mode", legacy)
                    start, end = cpu.addr("operation_state_base"), cpu.addr("operation_state_end")
                    operation = bytes(cpu.mem[start:end])
                    buffer = cpu.addr("buffer")
                    cpu.mem[buffer:buffer + length] = frame[:length]
                    cpu.pair(0, length)
                    initial_sp = cpu.sp
                    cpu.run("consumeChunk")
                    self.assertEqual(cpu.sp, initial_sp)
                    self.assertEqual(cpu.read("manifest_mode"), 0)

                    def silent(c):
                        c.write("IM2_TICKS", c.read("IM2_TICKS", 3) + 1, 3)
                        c.r[7] = c.f = 0

                    commands = []

                    def send(c):
                        commands.append(bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0])
                        c.f = 0

                    cpu.hook("Uart.uartRead", silent)
                    cpu.hook("CheckUserCancel")
                    cpu.hook("espSendCmdZ", send)
                    cpu.hook("Wifi_FlushSilence")
                    stop = cpu.run("recv_no_ui.waitIPD", ("generic_abort", "Wifi_ManifestIdleAbort",
                                                          "recv_keep_ui_preserve_lease"))
                    self.assertEqual(stop, "recv_keep_ui_preserve_lease")
                    self.assertEqual(commands[-1], b"AT+CIPCLOSE=1")
                    self.assertEqual(cpu.read("active_socket_id"), 255)
                    self.assertEqual(bytes(cpu.mem[start:end]), operation)
                    self.assertEqual(cpu.read("xfer_start_frames", 2), 100)

            for owned in (None, "queue_manifest_loaded", "update_mode"):
                cpu = Cpu(next_uart)
                if owned:
                    cpu.write("operation_state_active", 1)
                    cpu.write(owned, 1)
                self.assertEqual(cpu.run("Wifi_PayloadTimeoutAbort", ("generic_abort", "DropUnrelatedSocket")),
                                 "generic_abort", (next_uart, owned))

    def waiting_cpu(self, next_uart, legacy):
        cpu = Cpu(next_uart)
        cpu.run("CrcInitTable")
        cpu.write("operation_state_active", 1)
        cpu.write("operation_state_op_id", 0x12345678, 8)
        for name in ("active_socket_id", "socket_id", "incoming_socket_id"):
            cpu.write(name, ord("1"))
        cpu.write("xfer_start_frames", 100, 2)
        cpu.write("IM2_TICKS", 100, 3)
        if next_uart:
            cpu.write("legacy_flow_mode", legacy)
            # Credit transmission is outside this parser/ownership test.
            cpu.hook("SendLegacyFlowCredit", lambda c: setattr(c, "f", 0))
            cpu.hook("MaybeLegacyFlowAck", lambda c: setattr(c, "f", 0))
        return cpu

    def consume_frame(self, cpu, frame, stops):
        buffer = cpu.addr("buffer")
        cpu.mem[buffer:buffer + len(frame)] = frame
        cpu.pair(0, len(frame))
        return cpu.run("consumeChunk", stops)

    def test_receivers_advertise_large_file_support(self):
        for cpu in self.cpus():
            reply = bytes(cpu.mem[cpu.addr("probe_payload"):cpu.addr("probe_payload_end")])
            self.assertIn(b"u32", reply.strip().split()[-1].split(b","))

    def test_large_queued_headers_use_the_whole_manifest_budget(self):
        stops = ("OpenHierarchicalFile", "Wifi_ProtoAbort", "Wifi_EnvelopeAbort")
        for next_uart in (False, True):
            for size in (0x200000, 0x200001, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF):
                with self.subTest(next=next_uart, size=size):
                    cpu = self.waiting_cpu(next_uart, 0)
                    cpu.write("queue_manifest_loaded", 1)
                    cpu.write("batch_total", 1)
                    cpu.write("done_lo", 0xDEADBEEF, 4)
                    queue = cpu.addr("queue_buf")
                    cpu.mem[queue + 6 : queue + 10] = size.to_bytes(4, "little")
                    for name in (
                        "UI.QueueDrawCurrentFile",
                        "UI.showStatusReceivingFile",
                    ):
                        cpu.hook(name)
                    frame = lain_data_header(size, 0x1234, 1, 1, "BIG.BIN", classic_z1=not next_uart)
                    self.assertIsNone(self.consume_frame(cpu, frame[:11], stops))
                    self.assertEqual(
                        self.consume_frame(cpu, frame[11:], stops),
                        "OpenHierarchicalFile",
                    )
                    self.assertEqual(cpu.read("xfer_rem_lo", 4), size)
                    self.assertEqual(cpu.read("total_size_lo", 4), size)
                    self.assertEqual(cpu.read("done_lo", 4), 0)
                    self.assertEqual(cpu.read("probe_mode"), 0)
                    if not next_uart:
                        self.assertEqual(cpu.read("compressed_mode"), 0)
                    cpu.write("session_bytes_lo", 1, 4)
                    cpu.run("ValidateManifestBudget")
                    self.assertTrue(cpu.f & 1)

    def test_large_file_marker_is_classic_only_and_requires_bit_31(self):
        for next_uart, size in ((False, 1), (True, 1 << 31)):
            cpu = self.waiting_cpu(next_uart, 0)
            cpu.write("queue_manifest_loaded", 1)
            frame = lain_data_header(size, 0, 1, 1, "BIG.BIN")
            self.assertEqual(
                self.consume_frame(cpu, frame[:10] + b"FL", ("Wifi_EnvelopeAbort",)),
                "Wifi_EnvelopeAbort",
            )

    def test_foreign_drain_stays_bounded(self):
        for cpu in self.cpus():
            for size in (0x1FFFFF, 0x200000, 0x200001, 0xFFFFFFFF):
                cpu.write("discard_mode", 0)
                cpu.write("xfer_rem_lo", size, 4)
                stop = cpu.run("StartDiscardUnrelated", ("DropUnrelatedSocket",))
                self.assertEqual(
                    stop, "DropUnrelatedSocket" if size > 0x200000 else None
                )
                self.assertEqual(cpu.read("discard_mode"), 0 if stop else 4)

    def test_waiting_operation_requires_attribution_before_abort(self):
        header = lain_data_header(100, 0, 0, 1, "BRXQUEUE")
        malformed = [b"FAIL" + header[4:10], header[:10] + b"XX"]
        malformed += [header[:12] + bytes(meta) for meta in
                      ((0, 0, 8), (0, 100, 8), (2, 1, 8), (0, 1, 0), (0, 1, 13))]
        cases = [(frame, None, owned) for frame in malformed
                 for owned in (None, "queue_manifest_loaded", "update_mode")]
        cancel = build_cancel_frame(0x12345678)
        manifest = bytearray(41)
        manifest[:5] = b"BRXQ\3"
        manifest[18:26] = (0x12345678).to_bytes(8, "little")
        for event in ("recv_no_ui.closedConfirmed", "Wifi_PayloadTimeoutAbort"):
            cases += [(cancel[:24 + n], event, None) for n in range(12)]
            cases += [(header + manifest[:n], event, "manifest" if n == 40 else None)
                      for n in (0, 4, 25, 26, 39, 40)]
            for offset in (0, 4, 18):  # wrong magic, version, or op_id
                foreign = bytearray(manifest[:40])
                foreign[offset] ^= 1
                cases.append((header + foreign, event, None))
        stops = ("generic_abort", "Wifi_ClosedAbort", "recv_keep_ui_preserve_lease")
        for next_uart, legacy in ((False, 0), (True, 0), (True, 1)):
            for frame, event, owned in cases:
                with self.subTest(next=next_uart, legacy=legacy, frame=frame, event=event, owned=owned):
                    cpu = self.waiting_cpu(next_uart, legacy)
                    if owned and owned != "manifest":
                        cpu.write(owned, 1)
                    start, end = cpu.addr("operation_state_base"), cpu.addr("operation_state_end")
                    operation = bytes(cpu.mem[start:end])
                    commands = []
                    cpu.hook("espSendCmdZ", lambda c: commands.append(
                        bytes(c.mem[c.pair(2):]).split(b"\0", 1)[0]))
                    cpu.hook("Wifi_FlushSilence")
                    stop = self.consume_frame(cpu, frame, stops)
                    if event:
                        self.assertIsNone(stop)
                        stop = cpu.run(event, stops)
                    expected = ("Wifi_ClosedAbort" if event == "recv_no_ui.closedConfirmed"
                                else "generic_abort") if owned else "recv_keep_ui_preserve_lease"
                    self.assertEqual(stop, expected)
                    self.assertEqual(bytes(cpu.mem[start:end]), operation)
                    self.assertEqual(cpu.read("xfer_start_frames", 2), 100)
                    if not owned:
                        self.assertEqual(cpu.read("active_socket_id"), 255)
                        self.assertEqual(cpu.read("manifest_mode"), 0)
                        if event != "recv_no_ui.closedConfirmed":
                            self.assertEqual(commands, [b"AT+CIPCLOSE=1"])

    def test_local_socket_state_excludes_the_operation_lease(self):
        for nxt in (False, True):
            cpu = Cpu(nxt)
            cpu.write("operation_state_active", 1)
            for name in (
                "manifest_mode",
                "file_opened",
                "hdr_phase",
                "hdr_pos",
                "queue_manifest_loaded",
            ):
                cpu.write(name, 1)
                cpu.run("TransferSocketStateActive")
                self.assertFalse(cpu.f & 0x40, name)
                cpu.write(name, 0)
            cpu.run("TransferSocketStateActive")
            self.assertTrue(cpu.f & 0x40)
            cpu.run("TransferStateActive")
            self.assertFalse(cpu.f & 0x40)

    def test_cancel_ready_requires_successful_restore(self):
        for nxt in (False, True):
            for failures in (0, 1, 2):
                with self.subTest(next=nxt, failures=failures):
                    cpu = Cpu(nxt)
                    events = []

                    def restore(c):
                        events.append("restore")
                        c.f = int(events.count("restore") <= failures)

                    if nxt:
                        cpu.hook("L2.Far", lambda c: c.push(c.pop() + 1))
                        cpu.hook("OverlapAbort")
                        cpu.hook("Wifi_StartupListen", restore)
                        cpu.hook("RestoreSessionBaud", lambda c: events.append("baud"))
                    cpu.hook("UI.QueueMarkCurrentError")
                    cpu.hook("BeepError")
                    cpu.hook("Display.showStatus", lambda c: events.append(c.pair(2)))
                    cpu.hook(
                        "UI.QueueDrawTopStatus",
                        lambda c: events.append(
                            bytes(c.mem[c.pair(2) : c.pair(2) + 32]).split(b"\0", 1)[0]
                        ),
                    )
                    cpu.hook("Wifi_RestoreListen", restore)
                    cpu.hook(
                        "UI.QueueDrawReadyStatus", lambda c: events.append("ready")
                    )
                    stop = cpu.run(
                        "Wifi_ClosedAbort", ("WaitNetworkOrRecv", "UI.WaitKey")
                    )
                    expected = [cpu.addr("msg_status_cancel"), b"Reconnecting..."]
                    expected += ["restore"] * min(2, failures + 1)
                    if failures == 2:
                        self.assertEqual(stop, "UI.WaitKey")
                        expected += [b"Press any key", cpu.addr("Wifi.init.err_msg")]
                    else:
                        self.assertEqual(stop, "WaitNetworkOrRecv")
                        if nxt:
                            expected.append("baud")
                        expected.append("ready")
                    self.assertEqual(events, expected)

    def test_cancel_sends_one_reply_and_keeps_delivery_barrier(self):
        for next_uart, legacy in ((False, 0), (True, 0), (True, 1)):
            for kind in ("network", "break", "foreign", "bad_crc"):
                for send_ok in (False, True):
                    with self.subTest(next=next_uart, legacy=legacy, kind=kind, send_ok=send_ok):
                        cpu = self.waiting_cpu(next_uart, legacy)
                        wire, events = bytearray(), []

                        def write(c):
                            wire.append(c.r[7])
                            c.f = 0

                        def receipt(c):
                            events.append("SEND OK")
                            c.f = int(not send_ok)

                        def duplex_write(c):
                            start, count = c.pair(2), c.r[0]
                            wire.extend(c.mem[start:start + count])
                            c.pair(2, start + count)
                            c.r[0] = c.f = 0

                        cpu.hook("Uart.write", write)
                        if not next_uart:
                            cpu.hook("Uart.duplexSend", duplex_write)
                        self.feed(cpu, b">>", reader="readByteDeadline")
                        cpu.hook("flushUartQuick", lambda c: events.append("flush"))
                        # Next waits for silence: a reply asked for ahead may still be arriving.
                        cpu.hook("Wifi_FlushSilence", lambda c: events.append("flush"))
                        cpu.hook("checkSendOkErr", receipt)
                        cpu.hook("WaitUpdateClientClose", lambda c: events.append("CLOSED"))
                        stops = ("generic_abort_status", "recv_keep_ui_preserve_lease")
                        if kind == "break":
                            stop = cpu.run("Wifi_UserCancel", stops)
                        else:
                            frame = bytearray(build_cancel_frame(0x12345679 if kind == "foreign" else 0x12345678))
                            if kind == "bad_crc":
                                frame[8] ^= 1
                            stop = self.consume_frame(cpu, frame, stops)
                        rejected = kind in ("foreign", "bad_crc")
                        reply = b"ER" if rejected else b"CA" if kind == "break" else b"OK"
                        self.assertEqual(wire, b"AT+CIPSEND=1,4\r\n" + reply + b"\r\n")
                        self.assertEqual(stop, "recv_keep_ui_preserve_lease" if rejected else "generic_abort_status")
                        expected = [] if rejected else (["flush"] if kind == "break" else []) + ["SEND OK"] + (["CLOSED"] if send_ok else [])
                        self.assertEqual(events, expected)
                        if rejected:
                            self.assertEqual(cpu.read("operation_state_active"), 1)
                            self.assertEqual(cpu.read("operation_state_op_id", 8), 0x12345678)
                            self.assertEqual(cpu.read("xfer_start_frames", 2), 100)

    def test_dot_loader_stops_at_unquoted_colon(self):
        cases = ((b"7000 /GAMES\0tail", b"7000 /GAMES"),
                 (b"7000 /GAMES\rtail", b"7000 /GAMES"),
                 (b"7000 /GAMES:\r", b"7000 /GAMES"),
                 (b"7000:PRINT 1\r", b"7000"),
                 (b"-safe 6144 /DOWNLOADS:tail\r", b"-safe 6144 /DOWNLOADS"),
                 (b'7000 "A:B":tail\r', b'7000 "A:B"'),
                 (b'"A:B" "C:D":tail\r', b'"A:B" "C:D"'),
                 (b":tail\r", b""))
        for next_uart in (False, True):
            long_args = ((b"x" * 127 + b"\0", b"x" * 127),) if not next_uart else (
                (b'-send pc 6144 "' + b"a/" * 110 + b'long name.bin":pause 0',
                 b'-send pc 6144 "' + b"a/" * 110 + b'long name.bin"'),
                (b"x" * 511 + b"\0", b"x" * 511),
            )
            for data, expected in cases + long_args:
                with self.subTest(next=next_uart, data=data):
                    cpu = Cpu(next_uart, loader=True)
                    destination = cpu.addr("command_line_buffer")
                    capacity = cpu.addr("COMMAND_LINE_MAX") + 1
                    cpu.mem[destination:destination + capacity + 1] = b"\xA5" * (capacity + 1)
                    cpu.mem[0x6000:0x6000 + len(data)] = data
                    cpu.pair(2, 0x6000)
                    cpu.pair(1, destination)
                    cpu.pair(0, 511 if next_uart else 127 << 8)
                    cpu.run("start.copy_args", ("start.args_done",))
                    cpu.step()  # XOR A
                    cpu.step()  # LD (DE),A: terminate the copied argument string
                    actual = bytes(cpu.mem[destination:destination + capacity]).split(b"\0", 1)[0]
                    self.assertEqual(actual, expected)
                    self.assertEqual(cpu.mem[destination + capacity], 0xA5)

    def test_next_loader_rejects_overlong_arguments_before_opening_payload(self):
        cpu = Cpu(True, loader=True)
        cpu.mem[0x6000:0x6201] = b"x" * 512 + b"\0"
        cpu.pair(2, 0x6000)
        cpu.pair(1, cpu.addr("command_line_buffer"))
        cpu.pair(0, 511)
        self.assertEqual(cpu.run("start.copy_args", ("print_msg",)), "print_msg")
        self.assertEqual(cpu.pair(2), cpu.addr("msg_args_long"))

    def test_next_listener_requires_complete_reply_lines(self):
        status = b"+CIPSERVER:1,6144\r\nOK\r\n"
        cases = [(status, True), (b"AT+CIPSERVER?\r\n" + status, True),
                 (b"+CIPSERVER:1,6144,0\r\nOK\r\n", True),
                 (b"+CIPSERVER:1,6145\r\nOK\r\n", False),
                 (b"+CIPSERVER:1,61440\r\nOK\r\n", False),
                 (b"+CIPSERVER:1,6144\r\nERROR\r\n", False),
                 (b"SEND FAIL\r\n", False), (b"noise" + status, False),
                 (b"", False), (b"OK\r\n", False)]
        for token in (b"ERROR", b"FAIL"):
            cases += [(token + ending, True) for ending in (b"\r\n", b"\n")]
            cases += [(token[:length], False) for length in range(1, len(token) + 1)]
            cases += [(token + b"\r", False), (b"noise" + token + b"\r\n", False),
                      (token + b"junk\r\n", False), (b"noise\r\n" + token + b"\r\n", True),
                      (token + b"junk\r\n" + status, True),
                      (token[:2] + b"\n" + status, True)]
        for data, success in cases:
            with self.subTest(data=data):
                cpu = Cpu(True)
                pending = iter(data)

                def read(c):
                    value = next(pending, None)
                    # Advance the real parser deadline even when UART is silent.
                    c.write("IM2_TICKS", (c.read("IM2_TICKS") + 1) & 255)
                    c.pair(0, 0x143B if value is not None else 0x133B)
                    c.r[7] = value or 0
                    c.f = int(value is not None)

                cpu.hook("espSendAtCmdZ", lambda c: setattr(c, "f", 0))
                cpu.hook("Uart.uartRead", read)
                cpu.hook("Wifi_FlushSilence")
                initial_sp = cpu.sp
                cpu.run("Wifi_VerifyServer")
                self.assertEqual(not cpu.f & 1, success)
                self.assertEqual(cpu.sp, initial_sp)
                if success:
                    self.assertIsNone(next(pending, None), "accepted an incomplete reply")

    def test_send_result_is_not_command_acceptance(self):
        for next_uart in (False, True):
            for reader, data, success in (
                ("checkOkErr", b"SEND OK\r\n", False),
                ("checkSendOkErr", b"SEND OK\r\n", True),
                ("checkSendOkErr", b"OK\r\n", False),
                ("checkSendOkErr", b"SEND OK", False),
                ("checkSendOkErr", b"SEND OKjunk\r\n", False),
                ("checkSendOkErr", b"SEND FAIL\r\n", False),
            ):
                cpu = Cpu(next_uart)
                self.feed(
                    cpu,
                    data,
                    "readByteDeadline" if reader == "checkSendOkErr" else "readByteAtTimeout",
                )
                cpu.run(reader)
                self.assertEqual(not cpu.f & 1, success, (reader, data))

        # Delivery waits tolerate gaps longer than the 4-tick AT byte timeout.
        for reader, expected_ok in (("checkOkErr", False), ("checkSendOkErr", True)):
            cpu = Cpu(True)
            data = iter(b"SEND OK\r\n" if reader == "checkSendOkErr" else b"OK\r\n")
            silences = 0

            def slow_read(c):
                nonlocal silences
                ticks = c.read("IM2_TICKS")
                c.write("IM2_TICKS", (ticks + 1) & 255)
                if silences < 12:
                    silences += 1
                    c.f = 0
                    return
                value = next(data, None)
                c.r[7] = value or 0
                c.f = int(value is not None)

            cpu.hook("Uart.uartRead", slow_read)
            cpu.run(reader)
            self.assertEqual(not cpu.f & 1, expected_ok, reader)

    def test_passive_parser_validates_original_separator(self):
        for separator, tail, valid in ((b":", b"1,", True), (b",", b"1:", True),
                                       (b";", b"1:", False), (b"X", b"1:", False)):
            cpu = Cpu(True)
            self.feed(cpu, b"CIPRECVDATA" + separator + tail, "readByteTimeout")
            stop = cpu.run("recv_no_ui.passiveGotPlus", ("recv_no_ui.readChunk", "Wifi_ProtoAbort"))
            self.assertEqual(stop, "recv_no_ui.readChunk" if valid else "Wifi_ProtoAbort")
            if valid:
                self.assertEqual(cpu.pair(2), 1)

    def test_bare_ok_ends_an_empty_pull_only_after_the_owed_trailer(self):
        # Hardware ring capture: a data reply's trailer, then a bare OK for the
        # empty re-pull, then the +IPD hint for data that arrived afterwards.
        stops = ("recv_no_ui.passiveRetryOrWait", "recv_no_ui.readChunk",
                 "recv_no_ui.passiveRetryOrAbort")
        for owed, data, stop, owed_after, length in (
            (0, b"\r\nOK\r\n", "recv_no_ui.passiveRetryOrWait", 0, None),
            (1, b"\r\nOK\r\n\r\nOK\r\n", "recv_no_ui.passiveRetryOrWait", 0, None),
            (1, b"\r\nOK\r\n", "recv_no_ui.passiveRetryOrAbort", 0, None),
            (1, b"\r\nOK\r\n+CIPRECVDATA,5:", "recv_no_ui.readChunk", 1, 5),
            (0, b"O+CIPRECVDATA,5:", "recv_no_ui.readChunk", 1, 5),
            (0, b"+CIPRECVDATA,0:", "recv_no_ui.passiveRetryOrWait", 1, None),
            (0, b"WIFI DISCONNECT\r\n", "recv_no_ui.passiveRetryOrAbort", 0, None),
        ):
            with self.subTest(owed=owed, data=data):
                cpu = Cpu(True)
                cpu.write("passive_ok_owed", owed)
                self.feed(cpu, data, "readByteTimeout")
                self.assertEqual(cpu.run("recv_no_ui.passiveWaitPlus", stops), stop)
                self.assertEqual(cpu.read("passive_ok_owed"), owed_after)
                if length is not None:
                    self.assertEqual(cpu.pair(2), length)

    def test_rejected_file_drains_accounts_and_accepts_next_budget(self):
        for next_uart in (False, True):
            for last, final, send_ok in ((False, False, True), (True, False, True),
                                         (True, True, True), (False, False, False)):
                cpu = Cpu(next_uart)
                cpu.write("queue_manifest_loaded", 1)
                cpu.write("operation_state_active", 1)
                cpu.write("operation_state_final_manifest", int(final))
                cpu.write("batch_curr", 1)
                cpu.write("batch_total", 1 if last else 2)
                cpu.write("total_size_lo", 1000, 4)
                cpu.write("xfer_rem_lo", 1000, 4)
                cpu.write("operation_state_total_bytes", 1000 if last else 3000, 4)
                cpu.write("stats_tick_hz", 50) if next_uart else None
                queue = cpu.addr("queue_buf")
                cpu.mem[queue + 6:queue + 10] = (1000 if last else 3000).to_bytes(4, "little")
                cpu.mem[queue + 30:queue + 32] = b"\1\0"
                cpu.write("session_elapsed_sec", 999, 4)
                cpu.mem[queue + 5] = 1 if last else 2
                cpu.mem[queue + 40:queue + 53] = b"\x01    1K\x05A.BIN"
                for name in ("QueueMarkCurrentDone", "Display.showStatus",
                             "BeepError", "maybeQueryAndRefreshDiskUsageBar"):
                    cpu.hook(name)
                def tick(c):
                    c.pair(2, 50)
                    c.pair(1, 0)
                cpu.hook("ReadIm2Ticks32", tick)
                cpu.hook("ReadXferElapsedTicks32", tick)
                credits = []
                if next_uart:
                    cpu.hook("SendLegacyFlowCredit", lambda c: (credits.append(True), setattr(c, "f", 0)))
                    cpu.hook("MaybeLegacyFlowAck", lambda c: setattr(c, "f", 0))
                cpu.run("consumeChunk.hier_soft_er", ("consumeChunk.loop",))
                self.assertEqual(cpu.read("discard_mode"), 3)
                self.assertEqual(credits, [True] if next_uart else [])
                replies = []
                def reply(c):
                    replies.append((c.read("operation_state_processed", 2), c.read("session_bytes_lo", 4)))
                    c.f = int(not send_ok)
                cpu.hook("sendNak", reply)
                stops = ("recv_keep_ui", "recv_no_ui.local_manifest_complete",
                         "recv_no_ui.batch_complete", "Wifi_ProtoAbort")
                cpu.write("chunk_work", 400, 2)
                self.assertIsNone(cpu.run("consumeChunk.payload", stops))
                self.assertEqual(cpu.read("xfer_rem_lo", 4), 600)
                self.assertEqual(replies, [])
                cpu.write("chunk_work", 600, 2)
                stop = cpu.run("consumeChunk.payload", stops)
                expected = ("Wifi_ProtoAbort" if not send_ok else "recv_keep_ui" if not last else
                            "recv_no_ui.batch_complete" if final else "recv_no_ui.local_manifest_complete")
                self.assertEqual(stop, expected)
                self.assertEqual(replies, [(1, 1000)])
                saved = cpu.addr("UI.failed_rows")
                self.assertEqual(cpu.mem[saved:saved + 14], b"\x01\x00    1KA.BIN\x00")
                self.assertEqual(cpu.read("operation_state_failed", 2), 1)
                self.assertEqual(cpu.read("file_opened"), 0)
                self.assertEqual(cpu.read("session_elapsed_sec", 4), 1)
                if not last and send_ok:
                    cpu.write("batch_curr", 2)
                    cpu.write("total_size_lo", 2000, 4)
                    cpu.run("ValidateManifestBudget")
                    self.assertFalse(cpu.f & 1)

    def test_bad_continuation_remains_fatal(self):
        for cpu in self.cpus():
            cpu.write("operation_state_active", 1)
            cpu.write("discard_mode", 2)
            cpu.hook("BeepError")
            cpu.hook("sendNak", lambda c: setattr(c, "f", 0))
            self.assertEqual(cpu.run("consumeChunk.discard_not_update", ("Wifi_ProtoAbort",)), "Wifi_ProtoAbort")
            self.assertEqual(cpu.read("operation_state_processed", 2), 0)

    def test_continuation_checks_every_metadata_byte(self):
        rng = random.Random(772)
        for next_uart in (False, True):
            for _ in range(10):
                metadata = rng.randbytes(22)
                size_text = bytes(rng.randrange(32, 127) for _ in range(8))
                for changed in (None, *range(10, 40)):
                    with self.subTest(next=next_uart, changed=changed):
                        cpu = Cpu(next_uart)
                        queue = cpu.addr("queue_buf")
                        state = cpu.addr("operation_state_op_id")
                        text = cpu.addr("operation_state_global_ascii")
                        cpu.mem[queue + 18:queue + 40] = cpu.mem[state:state + 22] = metadata
                        cpu.mem[queue + 10:queue + 18] = cpu.mem[text:text + 8] = size_text
                        if changed is not None:
                            cpu.mem[queue + changed] ^= 1
                        initial_sp = cpu.sp
                        accepted = "OperationStateAcceptManifest.accepted"
                        rejected = "OperationStateAcceptManifest.reject"
                        stop = cpu.run("OperationStateAcceptManifest.continuation", (accepted, rejected))
                        self.assertEqual(stop, accepted if changed is None else rejected)
                        self.assertEqual(cpu.sp, initial_sp - 2)  # return address remains at either stop
                        self.assertEqual(cpu.mem[state:state + 22], metadata)
                        self.assertEqual(cpu.mem[text:text + 8], size_text)

    def test_queue_resets_preserve_the_other_owners_state(self):
        common = ("queue_manifest_loaded", "entry_failed", "queue_marker_idx", "queue_total_lines",
                  "queue_top_line", "batch_curr", "batch_total")
        shell = ("queue_table_drawn", "queue_lower_panel_drawn", "update_mode")
        local = ("manifest_mode", "file_opened")
        pages = ("queue_page_start", "queue_page_end")
        fields = common + shell + local + pages
        for next_uart in (False, True):
            for full in (False, True):
                for initial in (0, 1, 90, 255):
                    with self.subTest(next=next_uart, full=full, initial=initial):
                        cpu = Cpu(next_uart)
                        for field in fields:
                            cpu.write(field, initial)
                        start, end = cpu.addr("operation_state_base"), cpu.addr("operation_state_end")
                        cpu.mem[start:end] = bytes([initial]) * (end - start)
                        initial_sp = cpu.sp
                        cpu.run("QueueResetShellState" if full else "QueueResetLocalManifest")
                        cleared = common + (shell if full else local)
                        for field in fields:
                            expected = 0 if field in cleared else 1 if full and field in pages else initial
                            self.assertEqual(cpu.read(field), expected, field)
                        self.assertEqual(cpu.mem[start:end], bytes([0 if full else initial]) * (end - start))
                        self.assertEqual(cpu.sp, initial_sp)
                        self.assertEqual(cpu.f & 65, 64)  # both reset entries return A=0, Z=1, C=0
                        self.assertEqual(cpu.r[7], 0)

    def test_progress_exact_and_multiple_thresholds(self):
        rng = random.Random(408)
        cases = [(1024, 1024, 1024), (1024, 500, 1024), (1, 1, 8192),
                 (500, 500, 1), (500, 100, 1100)]
        for step in (1, 2, 255, 256, 1024, 32768, 65535):
            for excess in (0, step - 1, step, step + 1):
                if excess < 65535:
                    cases.append((step, 1, excess + 1))
        for _ in range(100):
            step = rng.randint(1, 65535)
            cases.append((step, rng.randint(1, step), rng.randint(0, 65535)))
        for cpu in self.cpus():
            updates = []
            cpu.hook("UpdateProgressBar", lambda c: updates.append(True))
            cpu.hook("QueueDrawMiniBarCached")
            for step, countdown, chunk in cases:
                cpu.write("bar_step", step, 2)
                cpu.write("bar_countdown", countdown, 2)
                cpu.pair(0, chunk)
                updates.clear()
                before = cpu.steps
                initial_sp = cpu.sp
                cpu.run("MaybeUpdateProgressBar")
                self.assertEqual(cpu.sp, initial_sp)
                self.assertEqual(len(updates), int(chunk >= countdown))
                expected = countdown - chunk if chunk < countdown else step - (chunk - countdown) % step
                self.assertEqual(cpu.read("bar_countdown", 2), expected)
                if countdown <= chunk < countdown + step:
                    # No 16-round divider for a remainder already below step.
                    self.assertLess(cpu.steps - before, 40)

    def test_eta_executes_full_rate_and_display_path(self):
        rng = random.Random(784)
        cases = [(256, 50, 1 << 20), (150 * 1024, 50, 1 << 20),
                 (1, 0xFFFFFF, 0xFFFFFFFF - 1), (1, 1, 100), (1024, 50, 0)]
        cases += [(rng.randint(1, 2 << 20), rng.randint(1, 0xFFFFFF),
                   rng.randint(0, 0xFFFFFFFF - (2 << 20))) for _ in range(40)]
        # Exercise every displayed quotient and both sides of rounding/cap edges.
        cases += [((2 * speed + 1) * 512 + delta, 50, 1 << 20)
                  for speed in range(100) for delta in (-1, 0, 1)]
        for next_uart, hz in ((False, 50), (True, 50), (True, 60)):
            for done, ticks, remaining in cases:
                for manifest in (False, True):
                    cpu = Cpu(next_uart)
                    cpu.write("stats_tick_hz", hz) if next_uart else None
                    cpu.write("done_lo", done, 4)
                    cpu.write("total_size_lo", done + remaining if not manifest else done, 4)
                    cpu.write("xfer_rem_lo", 0 if manifest else remaining, 4)
                    cpu.write("operation_state_total_bytes", done + remaining, 4)
                    cpu.write("queue_manifest_loaded", int(manifest))
                    cpu.hook("QueuePaintSpeedEta")
                    if not next_uart:
                        cpu.write("rx_ticks", ticks, 4)
                    cpu.pair(2, ticks & 65535)
                    cpu.pair(1, ticks >> 16)
                    cpu.run("UpdateTransferInfoAtTicks")
                    expected = min(remaining * ticks // (done * hz), 359999)
                    actual = (cpu.read("xfer_eta_hour") * 3600 + cpu.read("xfer_eta_min") * 60
                              + cpu.read("xfer_eta_sec"))
                    self.assertEqual(actual, expected, (next_uart, hz, done, ticks, remaining))
                    speed = 0 if done * hz < ticks * 1024 else min(
                        199 if next_uart else 99, (done * hz + ticks * 512) // (ticks * 1024))
                    if not next_uart and ticks < 5:
                        speed = 255  # no speed yet
                    self.assertEqual(cpu.read("xfer_speed_kbs"), speed)

    def test_eta_32_bit_product_boundaries(self):
        # Next runs L2CalcEta inside the Layer 2 driver page; its matching
        # 64/40 boundary cases live in TestNextL2Driver.
        cpu = Cpu(False)
        for ticks in (1, 255, 256, 65535, 65536, 0x7FFFFF, 0xFFFFFF, 0x1000000, 0xFFFFFFFF):
            for remaining in (0, 1, 255, 256, 65535, 65536, 0xFFFFFFFF):
                for denominator in (25, 30, (2 << 20) * 30):
                    cpu.write("eta_product", ticks, 4)
                    cpu.write("operation_state_rate_bytes", denominator, 4)
                    cpu.pair(2, remaining & 65535)
                    cpu.pair(1, remaining >> 16)
                    initial_sp = cpu.sp
                    cpu.run("CalculateEtaSeconds")
                    quotient = remaining * ticks // denominator
                    expected = 0xFFFFFFFF if quotient > 0xFFFFFFFF else quotient // 2
                    self.assertEqual(cpu.pair(2) | cpu.pair(1) << 16, expected,
                                     (ticks, remaining, denominator))
                    self.assertEqual(cpu.sp, initial_sp)

    def test_classic_compressed_speed_uses_wire_bytes_and_eta_uses_original_bytes(self):
        cpu = Cpu(False)
        logical_done = 256 * 1024
        wire_done = 8512
        remaining = 256 * 1024
        ticks = 50 * 16
        cpu.write("done_lo", wire_done, 4)
        cpu.write("total_size_lo", logical_done + remaining, 4)
        cpu.write("xfer_rem_lo", remaining, 4)
        cpu.write("queue_manifest_loaded", 0)
        cpu.hook("QueuePaintSpeedEta")
        # 8512 bytes took 45 of those 800 ticks on the UART: 9 KB/s, not <1.
        for active, speed in ((4, 255), (45, 9), (ticks, 0)):
            cpu.write("rx_ticks", active, 4)
            cpu.pair(2, ticks)
            cpu.pair(1, 0)
            cpu.run("UpdateTransferInfoAtTicks")
            self.assertEqual(cpu.read("xfer_speed_kbs"), speed)
            self.assertEqual(cpu.read("xfer_eta_min"), 0)
            self.assertEqual(cpu.read("xfer_eta_sec"), 16)

    def test_classic_receive_clock_spans_file_and_manifest_gaps(self):
        cpu = Cpu()
        cpu.hook("Display.showStatus")
        cpu.write("xfer_rem_lo", 48, 4)
        cpu.write("IM2_TICKS", 0xFFFFFFF0, 4)
        cpu.run("StartQueueManifest")
        cpu.write("operation_state_active", 1)
        cpu.write("IM2_TICKS", 62, 4)
        cpu.run("StartQueueManifest")
        cpu.run("StartFileTimer")
        cpu.write("IM2_TICKS", 87, 4)
        cpu.run("FinishReceiveTimer")
        self.assertEqual(cpu.read("session_elapsed_sec", 4), 2)
        self.assertEqual(cpu.read("session_elapsed_ticks"), 3)
        # TIME spans the gaps; AVG counts the time on the UART.
        for size, ticks, rate in ((4096, 4, 0xFF00), (4096, 22, 9), (1023, 5, 9),
                                  (186896, 971, 9), (4096, 5000, 0xFFFF)):
            cpu.write("operation_state_wire_bytes", size, 4)
            cpu.write("operation_state_rx_ticks", ticks, 4)
            cpu.run("QueuePrepareCompletionStats")
            self.assertEqual(cpu.read("completion_avg_kbs", 2), rate)
        self.assertEqual(cpu.read("session_elapsed_sec", 4), 2)

    def test_classic_average_adds_the_uart_time_of_each_file(self):
        cpu = Cpu(False)
        cpu.write("operation_state_rx_ticks", 0xA5A5A5A5, 4)
        cpu.run("OperationStateInit")
        wire_total = active_total = 0
        for wire, active in ((8512, 45), (4096, 21), (70000, 0x10003)):
            cpu.write("rx_ticks", 0xA5A5A5A5, 4)
            cpu.run("StartFileTimer")
            self.assertEqual(cpu.read("rx_ticks", 4), 0)
            cpu.write("rx_ticks", active, 4)
            cpu.write("done_lo", wire, 4)
            cpu.run("AddSessionBytes")
            wire_total += wire
            active_total += active
            self.assertEqual(cpu.read("operation_state_wire_bytes", 4), wire_total)
            self.assertEqual(cpu.read("operation_state_rx_ticks", 4), active_total)

    def test_success_tone_precedes_ack_only_at_operation_end(self):
        for next_uart in (False, True):
            for current, final in ((1, 0), (1, 1), (2, 0), (2, 1)):
                with self.subTest(next=next_uart, current=current, final=final):
                    cpu = Cpu(next_uart)
                    cpu.write("batch_curr", current)
                    cpu.write("batch_total", 2)
                    cpu.write("operation_state_final_manifest", final)
                    events = []
                    cpu.hook("BeepSuccess", lambda c: events.append("tone"))
                    cpu.hook("Display.showStatus")
                    cpu.hook("maybeQueryAndRefreshDiskUsageBar")
                    cpu.hook("sendAck", lambda c: (events.append("OK"), setattr(c, "f", 0)))
                    stop = cpu.run("recv_no_ui.finalize_not_upd", ("QueueMarkCurrentOk",))
                    self.assertEqual(stop, "QueueMarkCurrentOk")
                    tone = bool(current == 2 and final)
                    self.assertEqual(events, ["tone", "OK"] if tone else ["OK"])

    def test_multiday_file_duration_includes_the_high_tick_byte(self):
        for cpu in self.cpus():
            ticks = (1 << 24) + 77
            cpu.write("IM2_TICKS", 0xFFFFFFF0, 4)
            cpu.run("StartFileTimer")
            cpu.write("IM2_TICKS", ticks - 16, 4)
            cpu.run("AddSessionBytes")
            self.assertEqual(cpu.read("session_elapsed_sec", 4), ticks // 50)
            self.assertEqual(cpu.read("session_elapsed_ticks"), ticks % 50)

    def test_completion_average_uses_framed_classic_or_raw_next_bytes(self):
        for next_uart in (False, True):
            cpu = Cpu(next_uart)
            cpu.write("session_bytes_lo", 256 * 1024, 4)
            cpu.write("operation_state_wire_bytes", 8512, 4)
            cpu.write("session_elapsed_sec", 16, 4)
            cpu.write("session_elapsed_ticks", 0)
            cpu.write("stats_tick_hz", 50) if next_uart else cpu.write("operation_state_rx_ticks", 45, 4)
            cpu.run("QueuePrepareCompletionStats")
            self.assertEqual(cpu.read("completion_avg_kbs", 2), 16 if next_uart else 9)

    def test_live_speed_gate_uses_wire_bytes_across_tick_wraps(self):
        for next_uart, hz in ((False, 50), (True, 50), (True, 60)):
            samples = [(7168, 7168, 1)]
            if not next_uart:
                samples.extend([(256 * 1024, 8512, 16), (512 * 1024, 96 * 1024, 32)])
            for logical, wire, seconds in samples:
                for start in (0, 0xFFFE, 0xFFFFFE, 0xFFFFFFFE):
                    with self.subTest(next=next_uart, hz=hz, logical=logical, start=start):
                        cpu = Cpu(next_uart)
                        if next_uart:
                            cpu.write("stats_tick_hz", hz)
                        now = (start + seconds * hz) & 0xFFFFFFFF
                        cpu.write("xfer_start_frames", start, 4)
                        cpu.write("IM2_TICKS", now, 4)
                        cpu.write("last_info_ticks", (now - hz) & 0xFFFF, 2)
                        cpu.write("total_size_lo", 1 << 20, 4)
                        cpu.write("xfer_rem_lo", (1 << 20) - logical, 4)
                        cpu.write("done_lo", wire, 4)
                        if not next_uart:
                            cpu.write("rx_ticks", seconds * hz, 4)
                        cpu.hook("QueuePaintSpeedEta")
                        stack = cpu.sp
                        cpu.run("MaybeUpdateTransferInfo")
                        self.assertEqual(cpu.read("xfer_speed_kbs"),
                                         wire // (seconds * 1024))
                        self.assertEqual(cpu.read("done_lo", 4), wire)
                        self.assertEqual(cpu.read("last_info_ticks", 2), now & 0xFFFF)
                        eta = (cpu.read("xfer_eta_hour") * 3600 +
                               cpu.read("xfer_eta_min") * 60 + cpu.read("xfer_eta_sec"))
                        self.assertEqual(eta, ((1 << 20) - logical) * seconds // logical)
                        self.assertEqual(cpu.sp, stack)

    def test_next_uart_latches_both_errors_even_during_tx(self):
        for status in (4, 64, 68):
            for name in ("Uart.write", "Uart.uartRead"):
                cpu = Cpu(True)
                cpu.input = lambda port: status
                sent = []
                cpu.output = lambda port, value: sent.append(value)
                cpu.r[7] = 65
                cpu.run(name)
                self.assertEqual(cpu.read("Uart._rx_errors"), status)
                self.assertEqual(bool(cpu.f & 1), name == "Uart.write")
                if name == "Uart.write":
                    # First Uart.write saw TX room and queued the byte, then
                    # surfaced the newly latched RX error; a subsequent write
                    # refuses TX before touching the hardware port.
                    self.assertEqual(sent, [65])
                    sent.clear()
                    cpu.r[7] = 66
                    cpu.run("Uart.write")
                    self.assertTrue(cpu.f & 1)
                    self.assertFalse(sent)
                else:
                    self.assertFalse(sent)
                cpu.input = lambda port: 1 if port == 0x133B else 99
                cpu.run("Uart.uartRead")
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.read("Uart._rx_errors"), status)

    def test_classic_fast_chunk_consumes_cache_first(self):
        cpu = Cpu()
        cpu.write("Uart._is_recv", 1)
        cpu.write("Uart._rx_byte", 0xA5)
        cpu.pair(2, 1)
        reads = []
        cpu.input = lambda port: reads.append(port) or 0
        stop = cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_done",))
        self.assertEqual(stop, "recv_no_ui.fast_recv_done")
        self.assertEqual(cpu.read("buffer"), 0xA5)
        self.assertEqual(cpu.read("Uart._is_recv"), 0)
        self.assertFalse(reads)

    def test_classic_short_polls_read_ready_byte_and_keep_idle_checks(self):
        for empty in (0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 16, 2055, 2056):
            cpu = Cpu()
            cpu.pair(2, 1)  # Enter through readChunk to initialize both register banks.
            cpu.write("xfer_poll_divider", 1)
            reads, checks = [], []
            def status(port):
                self.assertEqual(port, 0xFD3B)
                reads.append(port)
                if len(reads) == empty + 2:
                    return 0xA5
                return 0x80 if len(reads) > empty else 0
            cpu.input = status
            cpu.hook("UI.CheckBreak", lambda c: (checks.append(len(reads)), setattr(c, "f", 0)))
            cpu.hook("CheckDiscardLease", lambda c: None)
            cpu.hook("XferTimeoutPending", lambda c: setattr(c, "f", 1))
            self.assertEqual(cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_store_byte",)),
                             "recv_no_ui.fast_recv_store_byte")
            self.assertEqual((len(reads), cpu.r[7], cpu.pair(0)), (empty + 2, 0xA5, 0xFC3B))
            self.assertEqual(checks, [n for n in (8, 2056) if n <= empty])
        for cancelled, expected in ((True, "Wifi_UserCancel"),
                                    (False, "Wifi_PayloadTimeoutAbort")):
            cpu = Cpu()
            cpu.pair(2, 1)
            cpu.write("xfer_poll_divider", 1)
            cpu.hook("UI.CheckBreak", lambda c: setattr(c, "f", 64 if cancelled else 0))
            cpu.hook("CheckDiscardLease", lambda c: None)
            cpu.hook("XferTimeoutPending", lambda c: setattr(c, "f", 0))
            self.assertEqual(cpu.run("recv_no_ui.readChunk", (expected,)), expected)

    def test_next_inline_rx_error_reaches_recovery(self):
        cpu = Cpu(True)
        cpu.r[7] = 65
        cpu.pair(1, cpu.addr("buffer"))
        cpu.pair(2, 2)
        cpu.input = lambda port: 0x45
        self.assertEqual(cpu.run("recv_no_ui.gen_recv_got_byte", ("Wifi_ProtoAbort",)), "Wifi_ProtoAbort")
        self.assertEqual(cpu.read("Uart._rx_errors"), 0x44)
        self.assertEqual(cpu.run("Wifi_RestoreListen", ("Wifi_ResetInheritedEsp",)), "Wifi_ResetInheritedEsp")
        cpu.run("Uart.clearRxErrors")
        self.assertEqual(cpu.read("Uart._rx_errors"), 0)

    def test_socket_id_is_one_digit_in_range(self):
        for next_uart in (False, True):
            for data in (b"0,", b"4,", b",", b"5,", b"12,", b"x1,", b"1x,", b"1"):
                cpu = Cpu(next_uart)
                self.feed(cpu, data, "readByteDeadline")
                stop = cpu.run("recv_no_ui.readSock", ("recv_no_ui.sockDone", "recv_no_ui.inter_manifest_local_drop"))
                valid = data in (b"0,", b"4,")
                self.assertEqual(stop, "recv_no_ui.sockDone" if valid else "recv_no_ui.inter_manifest_local_drop")

    def test_send_failure_cannot_be_hidden_by_residual_ok(self):
        for cpu in self.cpus():
            cpu.pair(2, 0x6000)
            cpu.mem[0x6000:0x6004] = cpu.addr("msg_at_cmd").to_bytes(2, "little") + b"\0\0"
            cpu.hook("espSendAtCmdZ", lambda c: setattr(c, "f", 1))
            parsed = []
            cpu.hook("checkOkErr", lambda c: (parsed.append(True), setattr(c, "f", 0)))
            cpu.run("SendCmdListCheck")
            self.assertTrue(cpu.f & 1)
            self.assertEqual(parsed, [])


    def test_next_inline_status_classification(self):
        for status in range(256):
            cpu = Cpu(True)
            cpu.pair(1, cpu.addr("buffer"))
            cpu.pair(2, 2)
            cpu.input = lambda port: status
            # An idle line re-arms the timeout without revisiting the capture.
            stops = (
                "recv_no_ui.gen_recv_hw_byte",
                "recv_no_ui.gen_recv_near_full",
                "recv_no_ui.gen_recv_rearm",
                "Wifi_ProtoAbort",
            )
            expected = (
                "Wifi_ProtoAbort"
                if status & 0x44
                else "recv_no_ui.gen_recv_near_full"
                if (status & 0x09) == 0x09
                else "recv_no_ui.gen_recv_hw_byte"
                if status & 1
                else "recv_no_ui.gen_recv_rearm"
            )
            self.assertEqual(cpu.run("recv_no_ui.gen_recv_got_byte", stops), expected, status)
            self.assertEqual(cpu.read("Uart._rx_errors"), status & 0x44)


    def test_next_cached_entry_and_burst_ports(self):
        from binascii import crc_hqx
        for cached in (False, True):
            cpu = Cpu(True)
            cpu.run("CrcInitTable")
            payload = bytes(range(256)) * 8
            pending = iter(payload[1:] if cached else payload)
            cpu.write("Uart._is_recv", int(cached))
            cpu.write("Uart._rx_byte", payload[0])
            cpu.pair(0, 0xDEAD)
            cpu.write("crc_cur", 0xFFFF, 2)
            cpu.pair(2, len(payload))
            ports = []
            def read(port):
                ports.append(port)
                if port == 0x133B:
                    return 1
                self.assertEqual(port, 0x143B)
                return next(pending)
            cpu.input = read
            cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_done",))
            start = cpu.addr("buffer")
            self.assertEqual(cpu.mem[start:start + len(payload)], payload)
            self.assertEqual(cpu.pair(2), 0)
            self.assertEqual(ports.count(0x143B), len(payload) - int(cached))
            self.assertEqual(cpu.alt[2] * 256 + cpu.alt[3], crc_hqx(payload, 0xFFFF))
            self.assertEqual(cpu.read("Uart._is_recv"), 0)

    def test_passive_wait_anchors_tokens_handles_len0_cr_and_ignored_closes(self):
        # SEND OK must not trip OK matching, and +CIPRECVDATA:0\r\n is valid empty pull.
        stops = ("recv_no_ui.passiveRetryOrWait", "recv_no_ui.readChunk",
                 "recv_no_ui.passiveRetryOrAbort", "recv_no_ui.waitIPD")
        cpu = Cpu(True)
        self.feed(cpu, b"SEND OK\r\n+CIPRECVDATA,5:", "readByteTimeout")
        self.assertEqual(cpu.run("recv_no_ui.passiveWaitPlus", stops), "recv_no_ui.readChunk")
        self.assertEqual(cpu.pair(2), 5)

        cpu = Cpu(True)
        self.feed(cpu, b"+CIPRECVDATA:0\r\n", "readByteTimeout")
        self.assertEqual(cpu.run("recv_no_ui.passiveWaitPlus", stops), "recv_no_ui.passiveRetryOrWait")
        self.assertEqual(cpu.read("passive_ok_owed"), 1)

        # Expected old-socket close clears expectation; closing ignored pull exits cleanly.
        cpu = Cpu(True)
        cpu.write("operation_state_expected_close", 1)
        cpu.write("operation_state_expected_socket", ord("1"))
        cpu.write("active_socket_id", 0xFF)
        cpu.write("ignore_chunk", 1)
        cpu.write("passive_recv_id", ord("2"))
        cpu.write("passive_ok_owed", 1)
        cpu.write("data_avail", 12, 2)
        self.feed(cpu, b"1,CLOSED\r\n2,CLOSED\r\n", "readByteTimeout")
        self.assertEqual(cpu.run("recv_no_ui.passiveWaitPlus", stops), "recv_no_ui.waitIPD")
        self.assertEqual(cpu.read("operation_state_expected_close"), 0)
        self.assertEqual(cpu.read("ignore_chunk"), 0)
        self.assertEqual(cpu.read("passive_ok_owed"), 0)
        self.assertEqual(cpu.read("data_avail", 2), 0)

        # Exhausting retries on an ignored chunk aborts back to .waitIPD, not PayloadTimeoutAbort.
        cpu = Cpu(True)
        cpu.write("ignore_chunk", 1)
        cpu.write("passive_retry_count", 0)
        self.assertEqual(cpu.run("recv_no_ui.passiveRetryOrAbort", ("recv_no_ui.waitIPD", "Wifi_PayloadTimeoutAbort")), "recv_no_ui.waitIPD")

    def test_wait_ipd_reconciles_owed_ok_forwards_prefix_mismatch_and_slow_polls_hdr_phase(self):
        # Exhausting passive retries clears passive_ok_owed before returning to waitIPD.
        cpu = Cpu(True)
        cpu.write("passive_ok_owed", 1)
        cpu.write("passive_retry_count", 0)
        self.assertEqual(cpu.run("recv_no_ui.passiveRetryOrWait", ("recv_no_ui.waitIPD",)), "recv_no_ui.waitIPD")
        self.assertEqual(cpu.read("passive_ok_owed"), 0)

        # Digit followed by '+' skips slow timeout wait and forwards '+' to .waitIPD_gotPlus.
        cpu3 = Cpu(True)
        self.feed(cpu3, b"+", "readByteAtTimeout")
        cpu3.r[7] = ord("0")
        self.assertEqual(cpu3.run("recv_no_ui.maybeClosedPrefix", ("recv_no_ui.waitIPD_gotPlus", "recv_no_ui.waitIPD")), "recv_no_ui.waitIPD_gotPlus")

        # Partial header phase > 0 must select slow polling instead of manifest fast loop.
        cpu4 = Cpu(True)
        cpu4.write("hdr_phase", 1)
        cpu4.hook("CheckDiscardLease")
        cpu4.hook("CheckUserCancel")
        self.assertEqual(cpu4.run("recv_no_ui.waitIPD_loop", ("recv_no_ui.waitIPD_slow", "recv_no_ui.waitIPD_manifest")), "recv_no_ui.waitIPD_slow")

    def test_send_reply_command_anchors_error_lines_and_allows_midline_e_or_l(self):
        for next_uart in (False, True):
            cpu = Cpu(next_uart)
            self.feed(cpu, b"Recvd\r\nHello\r\n>", "readByteDeadline")
            written = []
            def capture(c):
                written.append(c.pair(2))
                c.f = 0
            cpu.hook("espSendZ", capture)
            if not next_uart:
                cpu.hook("espSendReply", capture)
            cpu.write("socket_id", ord("0"))
            cpu.run("sendAck")
            self.assertFalse(cpu.f & 1)
            self.assertEqual(written, [cpu.addr("ack_cipsend"), cpu.addr("ack_payload")])

            for err in (b"ERROR\r\n", b"FAIL\r\n", b"link is not valid\r\n"):
                cpu = Cpu(next_uart)
                self.feed(cpu, err, "readByteDeadline")
                cpu.hook("espSendZ", lambda c: setattr(c, "f", 0))
                cpu.write("socket_id", ord("0"))
                cpu.run("sendAck")
                self.assertTrue(cpu.f & 1, err)

    def test_rejected_update_and_size_abort_clean_ui_state(self):
        for next_uart in (False, True):
            # Case A: keypress after Bad BRZX returns to Waiting and clears the rejected file row.
            cpu = Cpu(next_uart)
            cpu.write("update_mode", 1)
            cpu.write("last_progress", 7)
            cpu.write("UI.queue_lower_panel_drawn", 1)
            cpu.write("operation_state_wire_bytes", (100 << 32) | 22000, 8)
            calls = []
            for sym in ("UI.QueueMarkCurrentError", "UI.QueueClearLowerPanel", "UI.showPressKey",
                        "ResetActiveSocket", "UI.QueueDrawShell", "UI.ResetTransferStats"):
                cpu.hook(sym, lambda c, s=sym: calls.append(s))
            cpu.hook("UI.WaitKeyOrNetwork", lambda c: setattr(c, "f", c.f & ~1))  # keypress (CF=0)
            if next_uart:
                far_calls = []

                def mock_far(c):
                    ret = c.pop()
                    far_calls.append(c.mem[ret])
                    c.push(ret + 1)

                cpu.hook("L2.Far", mock_far)
            self.assertEqual(cpu.run("CleanupRejectedUpdate", ("recv",)), "recv")
            self.assertEqual(cpu.read("update_mode"), 0)
            self.assertEqual(cpu.read("last_progress"), 0)
            self.assertEqual(calls, [
                "UI.QueueMarkCurrentError", "UI.QueueClearLowerPanel", "UI.showPressKey",
                "ResetActiveSocket", "UI.QueueDrawShell", "UI.ResetTransferStats",
            ])
            if next_uart:
                self.assertEqual(far_calls, [cpu.addr("L2E_DONE")])

            # Case B: incoming network probe while waiting keeps listening and drops rejected bytes.
            cpu = Cpu(next_uart)
            cpu.write("update_mode", 1)
            cpu.write("last_progress", 7)
            cpu.write("UI.queue_lower_panel_drawn", 1)
            cpu.write("operation_state_wire_bytes", (100 << 32) | 22000, 8)
            calls = []
            for sym in ("UI.QueueMarkCurrentError", "UI.QueueClearLowerPanel", "UI.showPressKey",
                        "ResetActiveSocket", "UI.QueueDrawListeningStatus"):
                cpu.hook(sym, lambda c, s=sym: calls.append(s))
            cpu.hook("UI.WaitKeyOrNetwork", lambda c: setattr(c, "f", c.f | 1))  # network wake (CF=1)
            if next_uart:
                far_calls = []

                def mock_far_net(c):
                    ret = c.pop()
                    far_calls.append(c.mem[ret])
                    c.push(ret + 1)

                cpu.hook("L2.Far", mock_far_net)
            self.assertEqual(cpu.run("CleanupRejectedUpdate", ("recv_keep_ui",)), "recv_keep_ui")
            self.assertEqual(cpu.read("update_mode"), 0)
            self.assertEqual(cpu.read("last_progress"), 0)
            self.assertEqual(calls, [
                "UI.QueueMarkCurrentError", "UI.QueueClearLowerPanel", "UI.showPressKey",
                "ResetActiveSocket", "UI.QueueDrawListeningStatus",
            ])
            self.assertEqual(cpu.read("operation_state_wire_bytes", 8), 0)
            if next_uart:
                self.assertEqual(far_calls, [cpu.addr("L2E_DONE")])

            # An oversized update still clears the active row and resets the socket.
            cpu = Cpu(next_uart)
            cpu.write("UI.queue_lower_panel_drawn", 1)
            abort_calls = []
            cpu.hook("Wifi_FlushSilence", lambda c: setattr(c, "f", 0))
            for sym in ("UI.QueueMarkCurrentError", "UI.Wifi_UiClearTransferArea", "Display.showStatus", "BeepError", "ResetActiveSocket"):
                cpu.hook(sym, lambda c, s=sym: abort_calls.append(s))
            if next_uart:
                abort_far = []

                def mock_far2(c):
                    ret = c.pop()
                    abort_far.append(c.mem[ret])
                    c.push(ret + 1)

                cpu.hook("L2.Far", mock_far2)
            cpu.write("update_mode", 1)
            cpu.write("xfer_rem_lo", 0x200001, 4)
            self.assertEqual(cpu.run("consumeChunk.space_ok", ("WaitNetworkResetToRecv", "Wifi_FullRestoreWait")), "Wifi_FullRestoreWait")
            self.assertIn("UI.QueueMarkCurrentError", abort_calls)
            if next_uart:
                self.assertEqual(abort_far, [cpu.addr("L2E_DONE")])

    def test_exit_skips_esp_probes_when_uart_was_never_initialized(self):
        for next_uart in (False, True):
            cpu = SenderCpu(next_uart, embedded=True)
            if not next_uart:
                cpu.write("caller_sp", 0xFF02, 2)
            cpu.write("Uart.initialized", 0)
            probed = []
            for sym in ("Display.showStatus", "UI.CheckBreak", "L2.Free"):
                try:
                    cpu.hook(sym, lambda c: setattr(c, "f", c.f & ~64))
                except KeyError:
                    pass
            for sym in ("Wifi_EnsureCommandMode", "Normalize115200", "Wifi_HardReset115200", "Uart.setBaud115200"):
                try:
                    cpu.hook(sym, lambda c, s=sym: probed.append(s))
                except KeyError:
                    pass
            cpu.hook("Display.showStatus")
            cpu.hook("UI.CheckBreak", lambda c: setattr(c, "f", 0))  # NZ = BREAK released
            stop = "NEXTZXOS_RETURN_ADDR" if next_uart else "ReturnToBasic"
            entry = "Wifi.ExitToNextZXOS" if next_uart else "Wifi.ExitToBasic"
            self.assertEqual(cpu.run(entry, (stop,)), stop)
            self.assertEqual(probed, [])

    def test_next_near_full_burst_drains_256_bytes_with_exact_crc(self):
        from binascii import crc_hqx
        from collections import deque

        for length in (2048, 642):
            with self.subTest(length=length):
                cpu = Cpu(True)
                cpu.run("CrcInitTable")
                payload = bytes((i * 7 + (i >> 8) * 13) & 0xFF for i in range(length))
                fifo = deque(payload)
                status_reads = 0
                data_reads = 0

                def read(port):
                    nonlocal status_reads, data_reads
                    if port == 0x133B:
                        status_reads += 1
                        if len(fifo) >= 384:
                            return 0x09
                        return 0x01 if fifo else 0x00
                    if port == 0x143B:
                        data_reads += 1
                        return fifo.popleft()
                    return 0xFF

                cpu.write("crc_cur", 0xFFFF, 2)
                cpu.pair(2, length)
                cpu.input = read
                stop = cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_done",))
                self.assertEqual(stop, "recv_no_ui.fast_recv_done")
                start = cpu.addr("buffer")
                self.assertEqual(bytes(cpu.mem[start : start + length]), payload)
                self.assertEqual(cpu.pair(2), 0)
                self.assertEqual(cpu.alt[2] * 256 + cpu.alt[3], crc_hqx(payload, 0xFFFF))
                self.assertEqual(cpu.read("Uart._rx_errors"), 0)
                self.assertEqual(len(fifo), 0)
                self.assertEqual(data_reads, length)
                self.assertLess(status_reads, length // 2)

    def test_next_near_full_final_burst_checks_sticky_error(self):
        cpu = Cpu(True)
        cpu.run("CrcInitTable")
        payload = bytes((i * 3) & 0xFF for i in range(257))
        idx = 0

        def read(port):
            nonlocal idx
            if port == 0x133B:
                if idx == 0:
                    return 0x01  # uartRead byte 0
                if idx < len(payload):
                    return 0x09  # .gen_recv_status + uart_read_near_full entry
                return 0x04      # sticky UART_RX_OVERFLOW after final burst
            if port == 0x143B:
                val = payload[idx]
                idx += 1
                return val
            return 0xFF

        cpu.write("crc_cur", 0xFFFF, 2)
        cpu.pair(2, len(payload))
        cpu.input = read
        stop = cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_done", "Wifi_ProtoAbort"))
        self.assertEqual(stop, "Wifi_ProtoAbort")
        self.assertEqual(idx, len(payload))
        self.assertEqual(cpu.read("Uart._rx_errors"), 0x04)

    def test_next_near_full_clean_refusal_resumes_without_losing_bytes(self):
        from binascii import crc_hqx

        cpu = Cpu(True)
        cpu.run("CrcInitTable")
        payload = bytes((i * 11 + 5) & 0xFF for i in range(16))
        idx = 0
        near_full_once = False

        def read(port):
            nonlocal idx, near_full_once
            if port == 0x133B:
                if idx == 1 and not near_full_once:
                    near_full_once = True
                    return 0x09  # enters .gen_recv_near_full; entry check then sees 0x01 (<384 B)
                return 0x01 if idx < len(payload) else 0x00
            if port == 0x143B:
                val = payload[idx]
                idx += 1
                return val
            return 0xFF

        cpu.write("crc_cur", 0xFFFF, 2)
        cpu.pair(2, len(payload))
        cpu.input = read
        stop = cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_done", "Wifi_ProtoAbort"))
        self.assertEqual(stop, "recv_no_ui.fast_recv_done")
        start = cpu.addr("buffer")
        self.assertEqual(bytes(cpu.mem[start : start + len(payload)]), payload)
        self.assertEqual(cpu.pair(2), 0)
        self.assertEqual(cpu.alt[2] * 256 + cpu.alt[3], crc_hqx(payload, 0xFFFF))
        self.assertEqual(cpu.read("Uart._rx_errors"), 0)

    def test_next_near_full_entry_error_aborts_and_latches(self):
        cpu = Cpu(True)
        cpu.run("CrcInitTable")
        payload = bytes(range(16))
        idx = 0
        seen_09 = False

        def read(port):
            nonlocal idx, seen_09
            if port == 0x133B:
                if idx == 0:
                    return 0x01
                if not seen_09:
                    seen_09 = True
                    return 0x09  # .gen_recv_status dispatches to .gen_recv_near_full
                return 0x40      # framing error sampled on uart_read_near_full entry
            if port == 0x143B:
                val = payload[idx]
                idx += 1
                return val
            return 0xFF

        cpu.write("crc_cur", 0xFFFF, 2)
        cpu.pair(2, len(payload))
        cpu.input = read
        stop = cpu.run("recv_no_ui.readChunk", ("recv_no_ui.fast_recv_done", "Wifi_ProtoAbort"))
        self.assertEqual(stop, "Wifi_ProtoAbort")
        self.assertEqual(idx, 1)
        self.assertEqual(cpu.read("Uart._rx_errors"), 0x40)

    def test_next_restore_session_baud_paths(self):
        cases = (
            # fast_baud_active, baud_preference, enable2m_result (A, CF, active), expected calls
            (2, 0, None, []),
            (0, 0, (2, 0, 2), ["Enable2000000"]),
            (0, 0, (0, 0, 0), ["Enable2000000", "Enable230400"]),
            (0, 0, (0, 1, 0), ["Enable2000000"]),
            (0, 1, None, ["Enable230400"]),
        )
        for active, pref, outcome, expected in cases:
            with self.subTest(active=active, pref=pref, outcome=outcome):
                cpu = Cpu(True)
                calls = []
                cpu.write("fast_baud_active", active)
                cpu.write("baud_preference", pref)

                def on_2m(c):
                    calls.append("Enable2000000")
                    a, carry, new_active = outcome
                    c.r[7] = a
                    c.f = (c.f & ~0x41) | carry | (0 if a else 0x40)
                    c.write("fast_baud_active", new_active)

                cpu.hook("Enable2000000", on_2m)
                cpu.hook("Enable230400", lambda c: calls.append("Enable230400"))
                cpu.run("RestoreSessionBaud")
                self.assertEqual(calls, expected)

    def test_next_read_byte_deadline_returns_cleanly_on_rx_error_without_proto_abort(self):
        # Z80-01: direct readByteDeadline returns CF=0 on latched RX error.
        cpu = Cpu(True)
        cpu.write("Uart._rx_errors", 0x40)
        cpu.hook("Wifi_ProtoAbort", lambda c: self.fail("readByteDeadline must not ProtoAbort"))
        cpu.run("StartAtTimeout")
        cpu.run("readByteDeadline")
        self.assertFalse(cpu.f & 1)

        # Enable2000000 hitting a framing error in .verify must fall back via Wifi_ResetInheritedEsp.
        cpu2 = Cpu(True)
        recovered = []
        cpu2.hook("Wifi_ProtoAbort", lambda c: self.fail("Enable2000000 must not ProtoAbort"))
        cpu2.hook("Wifi_FlushSilence", lambda c: setattr(c, "f", 0))
        cpu2.hook("espSendAtCmdZ", lambda c: setattr(c, "f", 0))
        cpu2.hook("Uart.formatBaud2000000")
        cpu2.hook("Uart.waitTxIdle")
        cpu2.hook("WaitTwoFrames")
        cpu2.hook("Uart.setBaud2000000", lambda c: c.write("Uart._rx_errors", 0x40))
        cpu2.hook("Wifi_ResetInheritedEsp", lambda c: (recovered.append(1), setattr(c, "f", 0)))
        cpu2.run("Enable2000000")
        self.assertEqual(recovered, [1])
        self.assertEqual(cpu2.r[7], 0)

        # ExitToNextZXOS hitting a framing error must fall back to Wifi_HardReset115200, not Wifi.recv.
        cpu3 = Cpu(True)
        hard_resets = []
        cpu3.write("Uart.initialized", 1)
        cpu3.write("fast_baud_active", 2)
        cpu3.write("Uart._rx_errors", 0x40)
        cpu3.hook("Wifi_ProtoAbort", lambda c: self.fail("ExitToNextZXOS must not ProtoAbort"))
        cpu3.hook("Uart.capDisarmSafe")
        cpu3.hook("Display.showStatus")
        cpu3.hook("Wifi_FlushSilence", lambda c: setattr(c, "f", 0))
        cpu3.hook("espSendAtCmdZ", lambda c: setattr(c, "f", 0))
        cpu3.hook("Uart.waitTxIdle")
        cpu3.hook("WaitTwoFrames")
        cpu3.hook("Uart.setBaud115200")  # leave _rx_errors set as if framing error struck during VerifyAt115200
        cpu3.hook(
            "Wifi_HardReset115200",
            lambda c: (hard_resets.append(1), c.write("Uart._rx_errors", 0), setattr(c, "f", 0)),
        )
        cpu3.hook("Wifi_EnsureCommandMode", lambda c: setattr(c, "f", 0))
        cpu3.hook("closeAllConnections")
        cpu3.hook("ExitToNextZXOS.set_exit_mode", lambda c: setattr(c, "f", 0))
        stop = "ExitToNextZXOS.release_break"
        self.assertEqual(cpu3.run("ExitToNextZXOS", (stop,)), stop)
        self.assertEqual(hard_resets, [1])

    def test_wait_key_release_timeout_clears_carry_on_both_targets(self):
        # Z80-04: holding a key past 250 frames in WaitKeyStart (WAIT_EXITS) must return CF=0.
        for next_uart in (False, True):
            with self.subTest(next_uart=next_uart):
                cpu = Cpu(next_uart)
                cpu.hook("UI.WaitKeyStart.wk_frame", lambda c: setattr(c, "f", 0))
                cpu.hook("UI.AnyKeyDown", lambda c: setattr(c, "f", 1))  # key held -> CF=1
                cpu.r[3] = 3  # WAIT_NETWORK | WAIT_EXITS
                cpu.run("UI.WaitKeyStart")
                self.assertFalse(cpu.f & 1)

    def test_wait_next_isolates_probe_ack_failure_and_foreign_legacy_credits(self):
        # Z80-05 part 1: sendProbeAck failure during WAIT_NEXT drops only the probe socket.
        for next_uart in (False, True):
            with self.subTest(part="probe_ack", next_uart=next_uart):
                cpu = Cpu(next_uart)
                cpu.write("operation_state_active", 1)
                cpu.write("queue_manifest_loaded", 0)
                cpu.hook("sendProbeAck", lambda c: setattr(c, "f", 1))
                stop = cpu.run(
                    "consumeChunk.p3_probe_ack",
                    ("DropUnrelatedSocket", "generic_abort"),
                )
                self.assertEqual(stop, "DropUnrelatedSocket")

        # Z80-05 part 2: Next q3f1k must never send flow credits while draining discard_mode == 4.
        cpu = Cpu(True)
        cpu.write("legacy_flow_mode", 1)
        cpu.write("discard_mode", 4)
        cpu.hook("MaybeLegacyFlowAck", lambda c: self.fail("must not credit foreign discard socket"))
        cpu.hook("PayloadRemaining", lambda c: setattr(c, "f", 0))  # NZ -> return
        self.assertIsNone(cpu.run("consumeChunk.skip_progress"))


if __name__ == "__main__":
    unittest.main()
