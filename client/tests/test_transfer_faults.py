"""Transfer framing policy and private fault-seam tests."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import constants as C
from bridgezx.transfer import (
    _TRANSFER_FAULT_SEAM,
    _transfer_faults,
    crc16_ccitt_bytes,
    send_queue,
    validate_transfer_plan,
)


class TransferFaultTests(unittest.TestCase):
    @staticmethod
    def _payload(_sock, _path, *, expected_size, on_chunk, **_kwargs):
        on_chunk(expected_size)

    def _send(self, target: str, name: str) -> tuple[object, list[bytes]]:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / name
            path.write_bytes(b"A")
            sent: list[bytes] = []
            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", return_value=Mock()),
                patch(
                    "bridgezx.transfer._send_all",
                    side_effect=lambda _sock, data, **_kwargs: sent.append(data),
                ),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._payload,
                ),
                patch("bridgezx.transfer._recv_reply", side_effect=("ok", "ok")),
            ):
                result = send_queue("192.0.2.1", [path], target=target)
        return result, sent

    def test_classic_long_names_use_target_83_aliases(self):
        result, sent = self._send("classic", "Long File.tap")

        self.assertTrue(result.ok)
        manifest_payload = sent[0][15 + sent[0][14] :]
        self.assertEqual(manifest_payload[4], 3)
        self.assertIn(b"LONG_FIL.TAP", manifest_payload)
        self.assertEqual(sent[1][15 : 15 + sent[1][14]], b"LONG_FIL.TAP")

    def test_next_long_names_preserve_long_names(self):
        result, sent = self._send("next", "Long File.tap")

        self.assertTrue(result.ok)
        manifest_payload = sent[0][15 + sent[0][14] :]
        self.assertEqual(manifest_payload[4], 3)
        self.assertIn(b"Long File.tap", manifest_payload)
        self.assertEqual(sent[1][15 : 15 + sent[1][14]], b"Long File.tap")

    def test_names_are_materialized_once_for_the_detected_target(self):
        import bridgezx.transfer as transfer

        with patch.object(
            transfer,
            "materialize_remote_paths",
            wraps=transfer.materialize_remote_paths,
        ) as materialize:
            result, _sent = self._send("classic", "Long File.tap")

        self.assertTrue(result.ok)
        materialize.assert_called_once()
        self.assertEqual(materialize.call_args.args[1], "classic")

    def test_default_fault_seam_is_inert_and_private(self):
        import bridgezx.transfer as transfer

        self.assertIsNone(_TRANSFER_FAULT_SEAM.header_crc_override)
        self.assertIsNone(_TRANSFER_FAULT_SEAM.pacing_hook)
        self.assertFalse(hasattr(transfer, "_FAULT_SEAM"))
        result, sent = self._send("classic", "A.TAP")

        self.assertTrue(result.ok)
        self.assertEqual(struct.unpack_from("<H", sent[1], 8)[0], 0xB915)

    def test_private_fault_seam_overrides_only_header_crc(self):
        with _transfer_faults(
            header_crc_override=lambda _path, _index, _total, _crc: 0x1234
        ):
            result, sent = self._send("classic", "A.TAP")

        self.assertTrue(result.ok)
        self.assertEqual(struct.unpack_from("<H", sent[1], 8)[0], 0x1234)
        self.assertIsNone(_TRANSFER_FAULT_SEAM.header_crc_override)

    def test_validate_transfer_plan_enforces_optional_target(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX"
            core = bytes(16)
            header_size = C.BRZX_PAYLOAD_HEADER_BYTES + C.BRZX_SECTION_ENTRY_BYTES
            total = header_size + len(core)
            data = (
                b"\xc3"
                + C.BRZX_PAYLOAD_CORE_ADDRESS.to_bytes(2, "little")
                + b"BRN2"
                + total.to_bytes(2, "little")
                + bytes(16)
                + bytes((1, 0))
                + struct.pack(
                    "<BBHHHHH",
                    0,
                    0x02,
                    header_size,
                    len(core),
                    C.BRZX_PAYLOAD_CORE_ADDRESS,
                    len(core),
                    crc16_ccitt_bytes(core),
                )
                + core
            )
            path.write_bytes(data)

            validate_transfer_plan([path], {str(path): "BRZX"})
            validate_transfer_plan([path], {str(path): "BRZX"}, target="next")
            with self.assertRaisesRegex(ValueError, "wrong target"):
                validate_transfer_plan([path], {str(path): "BRZX"}, target="classic")


if __name__ == "__main__":
    unittest.main()
