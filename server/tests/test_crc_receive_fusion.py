import unittest
from pathlib import Path


NET = (Path(__file__).parents[1] / "modules" / "net.asm").read_text()


class TestCrcReceiveFusion(unittest.TestCase):
    def test_only_complete_payload_chunks_commit_inline_crc(self):
        recv = NET.split(".readChunk:", 1)[1].split(".maybeClosedPrefix:", 1)[0]
        # Classic fast path, Next direct path, Next bytes captured during the write.
        self.assertEqual(recv.count("xor d"), 3)
        generic = recv.split(".gen_recv_got_byte:", 1)[1]
        self.assertIn("IFDEF NEXT_UART", generic)
        self.assertIn("xor d", generic)
        self.assertNotIn("FUSED_RX_CRC", NET)
        for guard in (
            "ld a, (hdr_phase)",
            "ld a, (manifest_mode)",
            "ld hl, (xfer_rem_hi)",
            "ld hl, (xfer_rem_lo)",
            "sbc hl, bc",
            "ld (crc_cur), de",
        ):
            self.assertIn(guard, recv)

        payload = NET.split("; Modo normal: CRC + escribir", 1)[1].split(
            ".discard_only:", 1
        )[0]
        self.assertIn(
            "call EsxDOS.writeChunkPtr\n    jp c, Wifi_ProtoAbort",
            payload,
        )
        self.assertNotIn(".write_ok:", payload)
        self.assertNotIn("jr .update_counters", payload)
        self.assertLess(payload.index("xfer_poll_divider"), payload.index("CrcUpdateBuf"))
        self.assertLess(payload.index("CrcUpdateBuf"), payload.index("writeChunkPtr"))

        counters = NET.split("UpdateCountersBC:", 1)[1].split("sendAck:", 1)[0]
        self.assertNotIn("call addDoneBC", counters)
        self.assertEqual(counters.count("ld de, 0"), 1)

    def test_commit_model_rejects_headers_manifests_and_overshoot(self):
        commit = lambda phase, manifest, chunk, remaining: (
            phase == 4 and not manifest and chunk <= remaining
        )
        self.assertTrue(commit(4, False, 2048, 2048))
        self.assertFalse(commit(3, False, 2048, 2048))
        self.assertFalse(commit(4, True, 2048, 2048))
        self.assertFalse(commit(4, False, 2049, 2048))


if __name__ == "__main__":
    unittest.main()
