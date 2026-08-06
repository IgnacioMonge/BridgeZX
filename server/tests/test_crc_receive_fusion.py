import unittest
from pathlib import Path


NET = (Path(__file__).parents[1] / "modules" / "net.asm").read_text()


class TestCrcReceiveFusion(unittest.TestCase):
    def test_only_complete_payload_chunks_commit_inline_crc(self):
        recv = NET.split(".readChunk:", 1)[1].split(".maybeClosedPrefix:", 1)[0]
        self.assertEqual(recv.count("xor d"), 1)
        generic = recv.split(".gen_recv_got_byte:", 1)[1]
        self.assertNotIn("xor d", generic)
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
            ".write_ok:", 1
        )[0]
        self.assertLess(payload.index("xfer_poll_divider"), payload.index("CrcUpdateBuf"))
        self.assertLess(payload.index("CrcUpdateBuf"), payload.index("writeChunkPtr"))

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
