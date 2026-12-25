"""Phase 4 Commit 1 tests: P2P receiver support (0-byte queued, FT/FX/TN/TB/TC/XN/XB/XC, OT/OX)."""

from __future__ import annotations

import binascii
import struct
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
CLIENT = SERVER.parent / "client"
for p in (str(SERVER), str(CLIENT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from bridgezx.protocol import _FILE_MASK, build_queue_manifest_payload  # noqa: E402
from test_next_b16 import BANK0, BANK1, Bank16Cpu  # noqa: E402
from z80_control import Cpu  # noqa: E402


def _mask_bytes(data: bytes) -> bytes:
    return bytes(b ^ _FILE_MASK[i & 0xFF] for i, b in enumerate(data))


def _lain_header(
    size: int,
    crc: int,
    marker: bytes,
    index: int,
    total: int,
    name: bytes,
) -> bytes:
    return struct.pack("<4sIH2sBBB", b"LAIN", size, crc & 0xFFFF, marker, index, total, len(name)) + name


class NextP2pCpu(Bank16Cpu):
    """Bank16Cpu with DD 21 (LD IX, nn) for Next L2E_DISK_OPEN call sites."""

    def step(self):
        if self.mem[self.pc] == 0xDD and self.mem[(self.pc + 1) & 0xFFFF] == 0x21:
            self.ix = int.from_bytes(self.mem[self.pc + 2 : self.pc + 4], "little")
            self.pc = (self.pc + 4) & 0xFFFF
            self.steps += 1
            return
        super().step()


class TestP2pReceiver(unittest.TestCase):
    def _setup_queued_cpu(self, next_uart: bool, *, name: str = "A.BIN", size: int = 0, legacy_flow: bool = False):
        cpu = NextP2pCpu() if next_uart else Cpu(False)
        cpu.run("Wifi.CrcInitTable")
        manifest = build_queue_manifest_payload([name], size, sizes=[size], op_id=0x5450325000000002)
        qbuf = cpu.addr("queue_buf")
        cpu.mem[qbuf : qbuf + len(manifest)] = manifest
        cpu.write("Wifi.queue_manifest_loaded", 1)
        cpu.write("Wifi.operation_state_active", 1)
        cpu.write("Wifi.batch_curr", 0)
        cpu.write("Wifi.batch_total", 1)
        cpu.mem[cpu.addr("Wifi.operation_state_batch_base") : cpu.addr("Wifi.operation_state_batch_base") + 4] = bytes(4)
        cpu.write("Wifi.session_bytes_lo", 0, 2)
        cpu.write("Wifi.session_bytes_hi", 0, 2)
        if next_uart:
            cpu.write("Wifi.legacy_flow_mode", 1 if legacy_flow else 0)
            if legacy_flow:
                cpu.mem[cpu.addr("Wifi.rx_bank_pages") : cpu.addr("Wifi.rx_bank_pages") + 2] = bytes((BANK0, BANK1))

        written = bytearray()
        credits = []

        def fake_open(c):
            c.f &= ~1

        def fake_write(c):
            ptr = c.pair(2)
            cnt = c.pair(0)
            written.extend(c.mem[ptr : ptr + cnt])
            c.f &= ~1

        cpu.hook("Wifi.OpenHierarchicalFile", fake_open)
        cpu.hook("EsxDOS.writeChunkPtr", fake_write)
        cpu.hook("UI.QueueDrawCurrentFile")
        cpu.hook("UI.showStatusReceivingFile")
        cpu.hook("UI.InitProgressGate")
        cpu.hook("UI.MaybeUpdateProgressBar")
        cpu.hook("UI.MaybeUpdateTransferInfo")
        cpu.hook("UI.QueueDrawMiniBarCached")
        if next_uart:
            def fake_l2_far(c):
                # Skip the 1-byte inline entry index following CALL L2.Far.
                ret = int.from_bytes(c.mem[c.sp : c.sp + 2], "little")
                c.mem[c.sp : c.sp + 2] = ((ret + 1) & 0xFFFF).to_bytes(2, "little")
                c.f &= ~1

            cpu.hook("L2.Far", fake_l2_far)
            cpu.hook("Wifi.PullAhead")
            cpu.hook("UI.UpdateTransferInfo")
            cpu.hook("UI.UpdateProgressBar")
            cpu.hook("Wifi.SendLegacyFlowCredit", lambda c: (credits.append("credit"), setattr(c, "f", c.f & ~1)))
        else:
            cpu.hook("Wifi.DrawFileEnd")
            cpu.hook("Wifi.ReadXferElapsedTicks32")
        return cpu, written, credits

    def _feed_chunks(self, cpu: Cpu, chunks: list[bytes]):
        buf_addr = cpu.addr("buffer")
        for chunk in chunks:
            # Classic .readChunk appends raw fragments behind raw_pending in buffer.
            offset = cpu.read("Wifi.raw_pending", 2) if "Wifi.raw_pending" in cpu.symbols else 0
            dst = buf_addr + offset
            cpu.mem[dst : dst + len(chunk)] = chunk
            cpu.write("Wifi.buf_ptr", dst, 2)
            cpu.write("Wifi.xfer_poll_divider", 0)
            cpu.pair(0, len(chunk))
            stop = cpu.run("Wifi.consumeChunk", ("Wifi.Wifi_EnvelopeAbort", "Wifi.Wifi_ProtoAbort"))
            if stop is not None:
                return stop
            if cpu.read("Wifi.xfer_done"):
                break
        return None

    def test_send_manifest_ack_negotiates_ot_ox_only_for_p2p_magic(self):
        for next_uart in (False, True):
            for op_hi, expected in (
                (b"\x12\x34\x56\x78", b"OK\r\n"),  # PC random op_id -> always OK
                (b"P2PT", b"OT\r\n"),              # Classic/Next P2P trailing CRC
                (b"P2PX", b"OX\r\n" if next_uart else b"OT\r\n"),  # Next masked -> OX on Next, OT on Classic
                (b"P2PZ", b"OK\r\n"),              # Unknown variant -> safe OK
            ):
                with self.subTest(next_uart=next_uart, op_hi=op_hi):
                    cpu = Cpu(next_uart)
                    qbuf = cpu.addr("queue_buf")
                    cpu.mem[qbuf + 22 : qbuf + 26] = op_hi
                    sent = []
                    cpu.hook("Wifi.sendReply4", lambda c: sent.append(bytes(c.mem[c.pair(2) : c.pair(2) + 4])))
                    self.assertIsNone(cpu.run("Wifi.sendManifestAck"))
                    self.assertEqual(sent, [expected])

    def test_zero_byte_queued_files_accept_fn_and_trailing_crc_without_probe_abort(self):
        cases = [
            (False, b"FN", False),
            (False, b"FT", True),
            (False, b"TN", True),
            (True, b"FN", False),
            (True, b"FT", True),
            (True, b"FX", True),
            (True, b"TB", True),
            (True, b"XB", True),
        ]
        for next_uart, marker, trailing in cases:
            for split_crc in ((False, True) if trailing else (False,)):
                with self.subTest(next_uart=next_uart, marker=marker, split_crc=split_crc):
                    cpu, written, credits = self._setup_queued_cpu(
                        next_uart, name="EMPTY.BIN", size=0, legacy_flow=next_uart
                    )
                    hdr = _lain_header(0, 0xFFFF if not trailing else 0, marker, 1, 1, b"EMPTY.BIN")
                    if trailing:
                        crc_bytes = (0xFFFF).to_bytes(2, "little")
                        chunks = [hdr, crc_bytes[:1], crc_bytes[1:]] if split_crc else [hdr + crc_bytes]
                    else:
                        chunks = [hdr]
                    self.assertIsNone(self._feed_chunks(cpu, chunks))
                    self.assertEqual(cpu.read("Wifi.xfer_done"), 1)
                    self.assertEqual(cpu.read("Wifi.probe_mode"), 0)
                    self.assertEqual(bytes(written), b"")
                    self.assertEqual(credits, [])  # no q3f1k block credit for 0-byte file
                    self.assertIsNone(cpu.run("Wifi.CrcVerify"))
                    self.assertEqual(cpu.f & 1, 0)

    def test_trailing_crc_streaming_and_corrupt_crc_rejection(self):
        payload = bytes((i * 37 + 11) & 0xFF for i in range(530))
        crc = binascii.crc_hqx(payload, 0xFFFF)
        crc_le = crc.to_bytes(2, "little")
        for next_uart, marker in ((False, b"FT"), (False, b"TN"), (True, b"FT"), (True, b"TN"), (True, b"TB")):
            hdr = _lain_header(len(payload), 0, marker, 1, 1, b"DATA.BIN")
            splits = (
                ("same_chunk", [hdr + payload + crc_le]),
                ("split_1_1", [hdr + payload[:200], payload[200:] + crc_le[:1], crc_le[1:]]),
                ("separate_crc", [hdr, payload[:100], payload[100:], crc_le]),
            )
            for label, chunks in splits:
                with self.subTest(next_uart=next_uart, marker=marker, split=label):
                    cpu, written, _ = self._setup_queued_cpu(next_uart, name="DATA.BIN", size=len(payload))
                    self.assertIsNone(self._feed_chunks(cpu, chunks))
                    self.assertEqual(cpu.read("Wifi.xfer_done"), 1)
                    self.assertEqual(bytes(written), payload)
                    self.assertIsNone(cpu.run("Wifi.CrcVerify"))
                    self.assertEqual(cpu.f & 1, 0)

            # Corrupt 1 bit in trailing CRC -> CrcVerify must fail (CF=1).
            with self.subTest(next_uart=next_uart, marker=marker, bad_crc=True):
                cpu, written, _ = self._setup_queued_cpu(next_uart, name="DATA.BIN", size=len(payload))
                bad_crc = (crc ^ 0x0001).to_bytes(2, "little")
                self.assertIsNone(self._feed_chunks(cpu, [hdr + payload + bad_crc]))
                self.assertEqual(cpu.read("Wifi.xfer_done"), 1)
                self.assertIsNone(cpu.run("Wifi.CrcVerify"))
                self.assertEqual(cpu.f & 1, 1)

    def test_next_masked_trailing_crc_unmasks_arbitrary_chunks_and_b16(self):
        # Include long 0xFF runs (the exact reason FX masking exists!).
        raw = b"\xFF" * 300 + bytes(range(256)) + b"\x00\x55\xAA\xFF" * 60
        masked = _mask_bytes(raw)
        wire_crc = binascii.crc_hqx(masked, 0xFFFF).to_bytes(2, "little")

        for marker in (b"FX", b"XN", b"XB"):
            with self.subTest(marker=marker):
                cpu, written, _ = self._setup_queued_cpu(True, name="MASK.BIN", size=len(raw))
                hdr = _lain_header(len(raw), 0, marker, 1, 1, b"MASK.BIN")
                chunks = [hdr + masked[:13], masked[13:513], masked[513:] + wire_crc[:1], wire_crc[1:]]
                self.assertIsNone(self._feed_chunks(cpu, chunks))
                self.assertEqual(cpu.read("Wifi.xfer_done"), 1)
                self.assertEqual(bytes(written), raw)
                self.assertIsNone(cpu.run("Wifi.CrcVerify"))
                self.assertEqual(cpu.f & 1, 0)

        # Banked 16 KiB XC: stage masked bytes in BANK0/BANK1, flush via WriteBankedPayload.
        raw_b16 = b"\xFF" * 4096 + bytes((i * 13) & 0xFF for i in range(6000))
        masked_b16 = _mask_bytes(raw_b16)
        wire_crc_b16 = binascii.crc_hqx(masked_b16, 0xFFFF).to_bytes(2, "little")
        cpu, written, _ = self._setup_queued_cpu(True, name="BIG.BIN", size=len(raw_b16), legacy_flow=True)
        hdr = _lain_header(len(raw_b16), 0, b"XC", 1, 1, b"BIG.BIN")
        self.assertIsNone(self._feed_chunks(cpu, [hdr]))
        self.assertEqual(cpu.read("Wifi.hdr_phase"), 4)
        # Stage masked_b16 into BANK0 (8192 B) + BANK1 (remainder) as .readChunk does.
        cpu.pages[BANK0][:8192] = masked_b16[:8192]
        cpu.pages[BANK1][: len(masked_b16) - 8192] = masked_b16[8192:]
        cpu.write("Wifi.xfer_poll_divider", 0)
        cpu.pair(0, len(masked_b16))
        self.assertIsNone(cpu.run("Wifi.consumeChunk", ("Wifi.Wifi_EnvelopeAbort", "Wifi.Wifi_ProtoAbort")))
        self.assertEqual(cpu.read("Wifi.hdr_phase"), 5)
        self.assertEqual(cpu.read("Wifi.xfer_done"), 0)
        self.assertIsNone(self._feed_chunks(cpu, [wire_crc_b16]))
        self.assertEqual(cpu.read("Wifi.xfer_done"), 1)
        self.assertEqual(bytes(written), raw_b16)
        self.assertIsNone(cpu.run("Wifi.CrcVerify"))
        self.assertEqual(cpu.f & 1, 0)

    def test_classic_rejects_masked_markers_and_both_reject_unqueued_trailing_crc(self):
        # Classic rejects FX and XN even inside a manifest.
        for bad_marker in (b"FX", b"XN", b"TL"):
            with self.subTest(classic_bad=bad_marker):
                cpu, _, _ = self._setup_queued_cpu(False, name="A.BIN", size=4)
                hdr = _lain_header(4, 0, bad_marker, 1, 1, b"A.BIN")
                self.assertEqual(self._feed_chunks(cpu, [hdr]), "Wifi.Wifi_EnvelopeAbort")

        # Both targets reject FT/TN (and FX/XN) outside a manifest (queue_manifest_loaded == 0).
        for next_uart, bad_marker in ((False, b"FT"), (False, b"TN"), (True, b"FT"), (True, b"FX"), (True, b"XN")):
            with self.subTest(next_uart=next_uart, unqueued=bad_marker):
                cpu = Cpu(next_uart)
                cpu.write("Wifi.queue_manifest_loaded", 0)
                hdr = _lain_header(4, 0, bad_marker, 1, 1, b"A.BIN")
                self.assertEqual(self._feed_chunks(cpu, [hdr]), "Wifi.Wifi_EnvelopeAbort")


if __name__ == "__main__":
    unittest.main()
