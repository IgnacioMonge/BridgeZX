"""Executable model for the streamed BRZX prefix contract."""

from __future__ import annotations

import unittest
from pathlib import Path

HEADER_BYTES = 9
PAYLOAD_ADDR = 0x8000
PAYLOAD_CORE_ADDR = 0x8080
RAM_CEILING = {b"BRX2": 0x8000 + 0x57C0, b"BRN2": 0x8000 + 0x56C0}
SIGNATURES = (b"BRX2", b"BRN2")
NET_SOURCE = (
    Path(__file__).resolve().parents[1] / "modules" / "net.asm"
).read_text(encoding="utf-8")


def validate_prefix(
    chunks: list[bytes], total_size: int, signature: bytes
) -> bool | None:
    prefix = bytearray()
    for chunk in chunks:
        take = min(len(chunk), HEADER_BYTES - len(prefix))
        prefix.extend(chunk[:take])
        if len(prefix) == HEADER_BYTES:
            entry = int.from_bytes(prefix[1:3], "little")
            return (
                prefix[0] == 0xC3
                and prefix[3:7] == signature
                and int.from_bytes(prefix[7:9], "little") == total_size
                and PAYLOAD_CORE_ADDR <= entry < RAM_CEILING[signature]
            )
    return None


def payload(signature: bytes, size: int = 64) -> bytes:
    data = bytearray(size)
    data[0] = 0xC3
    data[1:3] = PAYLOAD_CORE_ADDR.to_bytes(2, "little")
    data[3:7] = signature
    data[7:9] = size.to_bytes(2, "little")
    return bytes(data)


class TestUpdatePrefix(unittest.TestCase):
    def test_prefix_signature_selects_target(self):
        restart = NET_SOURCE.split("restart_blob_src:", 1)[1].split(
            "restart_blob_end:", 1
        )[0]
        signature = restart.split(".signature:", 1)[1].split(".handle:", 1)[0]
        markers = (
            "IFDEF NEXT_UART",
            'db "BRN2"',
            "ELSE",
            'db "BRX2"',
            "ENDIF",
        )
        for marker in markers:
            self.assertIn(marker, signature)
        self.assertEqual(markers, tuple(sorted(markers, key=signature.index)))

        prefix = NET_SOURCE.split("ValidateUpdatePrefix:", 1)[1].split(
            "validateHeader:", 1
        )[0]
        markers = (
            "IFDEF NEXT_UART",
            "ld de, 'N' | ('2' << 8)",
            "ELSE",
            "ld de, 'X' | ('2' << 8)",
            "ENDIF",
        )
        for marker in markers:
            self.assertIn(marker, prefix)
        self.assertEqual(markers, tuple(sorted(markers, key=prefix.index)))

    def test_accepts_prefix_split_across_chunks(self):
        for signature in SIGNATURES:
            data = payload(signature)
            for chunks in (
                [data[:1], data[1:]],
                [data[:3], data[3:6], data[6:]],
                [bytes([byte]) for byte in data],
            ):
                with self.subTest(
                    signature=signature, parts=[len(chunk) for chunk in chunks]
                ):
                    self.assertTrue(validate_prefix(chunks, len(data), signature))

    def test_waits_for_all_nine_bytes(self):
        for signature in SIGNATURES:
            data = payload(signature)
            with self.subTest(signature=signature):
                self.assertIsNone(validate_prefix([data[:8]], len(data), signature))

    def test_rejects_bad_signature(self):
        for signature in SIGNATURES:
            data = bytearray(payload(signature))
            data[3:7] = b"NOPE"
            with self.subTest(signature=signature):
                self.assertFalse(validate_prefix([bytes(data)], len(data), signature))

    def test_rejects_bad_entry_opcode(self):
        for signature in SIGNATURES:
            data = bytearray(payload(signature))
            data[0] = 0
            with self.subTest(signature=signature):
                self.assertFalse(validate_prefix([bytes(data)], len(data), signature))

    def test_rejects_entry_outside_payload(self):
        for signature in SIGNATURES:
            data = bytearray(payload(signature))
            for entry in (PAYLOAD_CORE_ADDR - 1, RAM_CEILING[signature]):
                with self.subTest(signature=signature, entry=entry):
                    data[1:3] = entry.to_bytes(2, "little")
                    self.assertFalse(
                        validate_prefix([bytes(data)], len(data), signature)
                    )

    def test_rejects_declared_length_mismatch(self):
        for signature in SIGNATURES:
            data = payload(signature)
            with self.subTest(signature=signature):
                self.assertFalse(validate_prefix([data], len(data) + 1, signature))


if __name__ == "__main__":
    unittest.main()
