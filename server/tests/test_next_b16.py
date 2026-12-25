"""Next b16 (FC) banked 16 KiB active-RX tests on the real brzxn.bin binary.

Models two 8 KiB NextZXOS pages paged through NEXTREG #52 into #4000-#5FFF,
plus the Next UART status/data ports (#133B/#143B) for uart_read_near_full.
"""

import binascii
import unittest
from collections import deque

from z80_control import Cpu


BANK0, BANK1 = 50, 51


class Bank16Cpu(Cpu):
    """Real brzxn.bin with banked MMU2 paging and scripted Next UART RX."""

    def __init__(self):
        super().__init__(True, mount_l2=False)
        self.slot2 = 10
        self.pages = {10: bytearray(0x2000), BANK0: bytearray(0x2000), BANK1: bytearray(0x2000)}
        self.mapped_history = []
        self.rx_queue = deque()
        self.rx_error_at = None  # byte index at which to raise framing error (0x40)
        self.rx_read_count = 0
        self.break_at = None
        self.interrupts = True
        self.near_full_threshold = 384
        self.input = self._in
        self.output = lambda port, val: None
        self.free_pages = [BANK1, BANK0]  # pop() returns BANK0 then BANK1
        self.bank_calls = []

    def nextreg(self, reg, value):
        if reg == 0x52:
            self.mapped_history.append(value)
            if self.slot2 != value:
                self.pages[self.slot2] = bytearray(self.mem[0x4000:0x6000])
                if value not in self.pages:
                    self.pages[value] = bytearray(0x2000)
                self.mem[0x4000:0x6000] = self.pages[value]
                self.slot2 = value

    def install_fake_bank(self):
        def fake_bank(c):
            reason = c.alt[4] << 8 | c.alt[5]
            page = c.alt[3]
            c.bank_calls.append((reason, page))
            if reason == 1:  # allocate
                if c.free_pages:
                    c.r[3] = c.free_pages.pop()
                    c.f = 1
                else:
                    c.f = 0
            elif reason == 3:  # free
                c.free_pages.append(page)
                c.f = 1
            else:
                raise AssertionError(f"unexpected IDE_BANK reason {reason}")

        self.hook("L2.Bank", fake_bank)

    def _in(self, port):
        if port == 0x133B:  # UART_TX / STATUS
            if self.rx_error_at is not None and self.rx_read_count >= self.rx_error_at:
                return 0x40  # UART_RX_FRAMING
            n = len(self.rx_queue)
            if n == 0:
                return 0x00
            status = 0x01  # UART_RX_READY
            if n >= self.near_full_threshold:
                status |= 0x08  # UART_RX_NEAR_FULL
            return status
        if port == 0x143B:  # UART_RX
            self.rx_read_count += 1
            return self.rx_queue.popleft()
        if (port & 0xFF) == 0xFE:
            if self.break_at is not None and self.rx_read_count >= self.break_at:
                return 0xFE  # SPACE + CAPS both low
            return 0xFF
        return 0


class TestNextB16(unittest.TestCase):
    def test_rx_bank_alloc_and_free_lifecycle_and_partial_rollback(self):
        # Full success: 2 pages allocated, ",b16" patched, second call idempotent.
        cpu = Bank16Cpu()
        cpu.install_fake_bank()
        self.assertIsNone(cpu.run("Wifi.RxBankAlloc"))
        self.assertEqual((cpu.read("Wifi.rx_bank_pages"), cpu.read("Wifi.rx_bank_pages") + 0), (BANK0, BANK0))
        p0 = cpu.mem[cpu.addr("Wifi.rx_bank_pages")]
        p1 = cpu.mem[cpu.addr("Wifi.rx_bank_pages") + 1]
        self.assertEqual((p0, p1), (BANK0, BANK1))
        reply = bytes(cpu.mem[cpu.addr("Wifi.probe_payload"):cpu.addr("Wifi.probe_payload_end")])
        self.assertIn(b",b16,", reply)
        self.assertLessEqual(len(reply), 64)

        calls_before = len(cpu.bank_calls)
        self.assertIsNone(cpu.run("Wifi.RxBankAlloc"))
        self.assertEqual(len(cpu.bank_calls), calls_before)

        self.assertIsNone(cpu.run("Wifi.RxBankFree"))
        self.assertEqual(bytes(cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2]), b"\x00\x00")
        self.assertEqual(sorted(cpu.free_pages), [BANK0, BANK1])
        # Idempotent free
        calls_before = len(cpu.bank_calls)
        self.assertIsNone(cpu.run("Wifi.RxBankFree"))
        self.assertEqual(len(cpu.bank_calls), calls_before)

        # Partial allocation (only 1 free page): must roll back first page and keep b16 hidden.
        cpu = Bank16Cpu()
        cpu.free_pages = [BANK0]
        cpu.install_fake_bank()
        self.assertIsNone(cpu.run("Wifi.RxBankAlloc"))
        self.assertEqual(bytes(cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2]), b"\x00\x00")
        self.assertEqual(cpu.free_pages, [BANK0])
        reply = bytes(cpu.mem[cpu.addr("Wifi.probe_payload"):cpu.addr("Wifi.probe_payload_end")])
        self.assertNotIn(b"b16", reply)

        # Zero free pages: clean fallback to b2.
        cpu = Bank16Cpu()
        cpu.free_pages = []
        cpu.install_fake_bank()
        self.assertIsNone(cpu.run("Wifi.RxBankAlloc"))
        self.assertEqual(bytes(cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2]), b"\x00\x00")
        reply = bytes(cpu.mem[cpu.addr("Wifi.probe_payload"):cpu.addr("Wifi.probe_payload_end")])
        self.assertNotIn(b"b16", reply)

    def test_fc_header_gate_requires_legacy_banks_and_manifest(self):
        for legacy, has_banks, manifest, accepted in (
            (0, True, 1, False),
            (1, False, 1, False),
            (1, True, 0, False),
            (1, True, 1, True),
        ):
            with self.subTest(legacy=legacy, has_banks=has_banks, manifest=manifest):
                cpu = Bank16Cpu()
                cpu.write("Wifi.legacy_flow_mode", legacy)
                if has_banks:
                    cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2] = bytes((BANK0, BANK1))
                cpu.write("Wifi.queue_manifest_loaded", manifest)
                cpu.write("Wifi.hdr_phase", 1)
                cpu.write("Wifi.fn_pos", 0)
                buf = cpu.addr("buffer")
                cpu.mem[buf:buf + 2] = b"FC"
                cpu.pair(0, 2)
                stop = cpu.run("Wifi.consumeChunk", ("Wifi_EnvelopeAbort",))
                if accepted:
                    self.assertIsNone(stop)
                    self.assertEqual(cpu.read("Wifi.hdr_phase"), 2)
                else:
                    self.assertEqual(stop, "Wifi_EnvelopeAbort")

    def test_fc_banked_receive_and_flush_edge_sizes_with_bc_poison(self):
        # Exercises .haveData -> .readChunk (with uart_read_near_full + CrcUpdateBurst)
        # -> .block_end -> consumeChunk -> WriteBankedPayload -> UpdateCountersBC
        # -> UI (poisoning BC) -> MaybeLegacyFlowAck across awkward 1460-byte TCP slices.
        for size in (1, 2048, 8191, 8192, 8193, 16383, 16384, 16385, 32768, 32769):
            with self.subTest(size=size):
                cpu = Bank16Cpu()
                cpu.run("Wifi.CrcInitTable")
                cpu.write("Wifi.legacy_flow_mode", 1)
                cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2] = bytes((BANK0, BANK1))
                cpu.write("Wifi.queue_manifest_loaded", 1)
                cpu.write("Wifi.hdr_phase", 4)
                cpu.mem[cpu.addr("Wifi.fn_buf"):cpu.addr("Wifi.fn_buf") + 2] = b"FC"
                cpu.write("Wifi.total_size_lo", size, 4)
                cpu.write("Wifi.xfer_rem_lo", size, 4)
                cpu.write("Wifi.crc_cur", 0xFFFF, 2)
                cpu.write("Wifi.done_lo", 0, 4)
                cpu.write("Wifi.block_part", 0, 2)
                cpu.write("Wifi.xfer_done", 0)
                cpu.write("Wifi.discard_mode", 0)
                cpu.write("Wifi.manifest_mode", 0)
                cpu.write("Wifi.update_mode", 0)
                cpu.write("Wifi.ignore_chunk", 0)

                payload = bytes(((i * 73 + (i >> 8) * 19 + 5) & 0xFF) for i in range(size))
                written = bytearray()
                credits = []
                mmu2_violations = []

                def write_chunk(c):
                    if c.slot2 != 10:
                        mmu2_violations.append(("writeChunkPtr", c.slot2))
                    ptr, n = c.pair(2), c.pair(0)
                    written.extend(c.mem[ptr:ptr + n])
                    c.pair(0, 0xBEEF)  # also clobber BC as real firmware may
                    c.f = 0

                def ui_poison(c):
                    if c.slot2 != 10:
                        mmu2_violations.append(("ui", c.slot2))
                    c.pair(0, 0xDEAD)  # trap #1: UI destroys BC

                def credit_hook(c):
                    if c.slot2 != 10:
                        mmu2_violations.append(("credit", c.slot2))
                    credits.append(c.read("Wifi.done_lo", 4))
                    c.f = 0

                cpu.hook("EsxDOS.writeChunkPtr", write_chunk)
                cpu.hook("UI.MaybeUpdateProgressBar", ui_poison)
                cpu.hook("UI.MaybeUpdateTransferInfo", ui_poison)
                cpu.hook("UI.UpdateTransferInfo", ui_poison)
                cpu.hook("UI.UpdateProgressBar", ui_poison)
                cpu.hook("UI.QueueDrawMiniBarCached", ui_poison)
                cpu.hook("Wifi.SendLegacyFlowCredit", credit_hook)
                cpu.hook("Wifi.CheckUserCancel", lambda c: None)

                # Feed payload in 1460-byte TCP segments (crosses 8 KiB & 16 KiB boundaries).
                pos = 0
                while pos < size:
                    seg = payload[pos:pos + 1460]
                    pos += len(seg)
                    cpu.rx_queue.extend(seg)
                    cpu.write("Wifi.data_avail", len(seg), 2)
                    while cpu.read("Wifi.data_avail", 2) > 0:
                        cpu.pair(2, cpu.read("Wifi.data_avail", 2))
                        stop = cpu.run(
                            "Wifi.recv_no_ui.haveData",
                            ("Wifi.recv_no_ui.chunkLoop", "Wifi_ProtoAbort",
                             "Wifi_EnvelopeAbort", "Wifi_PayloadTimeoutAbort", "Wifi_UserCancel"),
                            limit=5_000_000,
                        )
                        self.assertEqual(stop, "Wifi.recv_no_ui.chunkLoop", f"aborted at pos={pos}: {stop}")
                        self.assertEqual(cpu.slot2, 10, "MMU2 left mapped after chunkLoop")

                self.assertEqual(mmu2_violations, [])
                self.assertEqual(cpu.read("Wifi.xfer_done"), 1)
                self.assertEqual(cpu.read("Wifi.xfer_rem_lo", 4), 0)
                self.assertEqual(cpu.read("Wifi.done_lo", 4), size)
                self.assertEqual(bytes(written), payload)
                self.assertEqual(cpu.read("Wifi.crc_cur", 2), binascii.crc_hqx(payload, 0xFFFF))
                expected_credits = list(range(16384, size, 16384))
                self.assertEqual(credits, expected_credits)
                # Confirm bank pages were actually used (and BANK1 only when size > 8192).
                self.assertIn(BANK0, cpu.mapped_history)
                self.assertEqual(BANK1 in cpu.mapped_history, size > 8192)

    def test_fc_restores_mmu2_on_timeout_cancel_and_uart_error_in_both_banks(self):
        for bank_offset, expected_page in ((100, BANK0), (8192 + 100, BANK1)):
            for fault, expected_stop in (
                ("timeout", "Wifi_PayloadTimeoutAbort"),
                ("cancel", "Wifi_UserCancel"),
                ("uart_err", "UI.QueueMarkCurrentError"),
            ):
                with self.subTest(bank_offset=bank_offset, fault=fault):
                    cpu = Bank16Cpu()
                    cpu.run("Wifi.CrcInitTable")
                    cpu.write("Wifi.legacy_flow_mode", 1)
                    cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2] = bytes((BANK0, BANK1))
                    cpu.write("Wifi.hdr_phase", 4)
                    cpu.mem[cpu.addr("Wifi.fn_buf"):cpu.addr("Wifi.fn_buf") + 2] = b"FC"
                    cpu.write("Wifi.block_part", bank_offset, 2)
                    cpu.write("Wifi.total_size_lo", 32768, 4)
                    cpu.write("Wifi.xfer_rem_lo", 32768, 4)
                    cpu.write("Wifi.xfer_poll_divider", 1)
                    cpu.rx_queue.extend(b"AB")
                    if fault == "timeout":
                        cpu.hook("Wifi.XferTimeoutPending", lambda c: setattr(c, "f", 0))
                    elif fault == "cancel":
                        cpu.break_at = 2
                    elif fault == "uart_err":
                        cpu.rx_error_at = 2
                    cpu.pair(2, 16)
                    stop = cpu.run(
                        "Wifi.recv_no_ui.readChunk",
                        ("Wifi_PayloadTimeoutAbort", "Wifi_UserCancel", "UI.QueueMarkCurrentError"),
                        limit=500_000,
                    )
                    self.assertEqual(stop, expected_stop)
                    self.assertIn(expected_page, cpu.mapped_history)
                    self.assertEqual(cpu.slot2, 10, f"MMU2 leaked {cpu.slot2} on {fault}")

    def test_fc_check_discard_lease_rx_error_restores_mmu2_without_l2_driver(self):
        # Regression test: CheckDiscardLease jumps straight to Wifi_ProtoAbort
        # while MMU2 holds rx_bank_pages[0/1]. With L2.page == 0, L2.Far takes
        # .off without touching NEXTREG #52, so generic_abort_status itself must
        # restore page 10 before UI or esxDOS runs.
        for bank_offset, expected_page in ((100, BANK0), (8192 + 100, BANK1)):
            with self.subTest(bank_offset=bank_offset):
                cpu = Bank16Cpu()
                cpu.run("Wifi.CrcInitTable")
                self.assertEqual(cpu.read("L2.page"), 0)
                cpu.write("Wifi.legacy_flow_mode", 1)
                cpu.mem[cpu.addr("Wifi.rx_bank_pages"):cpu.addr("Wifi.rx_bank_pages") + 2] = bytes((BANK0, BANK1))
                cpu.write("Wifi.hdr_phase", 4)
                cpu.mem[cpu.addr("Wifi.fn_buf"):cpu.addr("Wifi.fn_buf") + 2] = b"FC"
                cpu.write("Wifi.block_part", bank_offset, 2)
                cpu.write("Wifi.total_size_lo", 32768, 4)
                cpu.write("Wifi.xfer_rem_lo", 32768, 4)
                cpu.write("Wifi.xfer_poll_divider", 1)
                # Enter .readChunk clean so BANK0/BANK1 maps into MMU2; latch the
                # RX error inside .gen_recv_poll right before CheckDiscardLease runs.
                seen_slot2 = []

                def latch_during_poll(c):
                    seen_slot2.append(c.slot2)
                    c.write("Uart._rx_errors", 0x40)
                    c.f = 0  # NZ: BREAK not pressed

                cpu.hook("UI.CheckBreak", latch_during_poll)
                cpu.pair(2, 16)
                stop = cpu.run(
                    "Wifi.recv_no_ui.readChunk",
                    ("UI.QueueMarkCurrentError", "Wifi_PayloadTimeoutAbort", "Wifi_UserCancel"),
                    limit=500_000,
                )
                self.assertEqual(stop, "UI.QueueMarkCurrentError")
                self.assertEqual(seen_slot2, [expected_page])
                self.assertIn(expected_page, cpu.mapped_history)
                self.assertEqual(cpu.slot2, 10, f"MMU2 leaked {cpu.slot2} via CheckDiscardLease")


if __name__ == "__main__":
    unittest.main()
