"""BRXQ standalone byte totals must cover the complete operation."""

import struct
import unittest

from bridgezx.names import format_fixed_ascii, format_spectrum_size
from bridgezx.protocol import (
    build_queue_manifest_payload,
    parse_received_manifest,
    validate_queue_manifest_payload,
)


class TestManifestTotals(unittest.TestCase):
    def test_single_manifest_rejects_mismatched_byte_totals(self):
        for local_bytes, global_bytes in (
            (0, 1), (1000, 1001), (0xFFFF, 0x10000),
            (0x10000, 0x10001), (0x7FFFFFFF, 0x80000000),
            (0xFFFFFFFE, 0xFFFFFFFF), (1001, 1000),
        ):
            with self.subTest(local=local_bytes, global_bytes=global_bytes):
                with self.assertRaises(ValueError):
                    build_queue_manifest_payload(
                        ["A"], local_bytes, sizes=[local_bytes], global_bytes=global_bytes,
                    )
                body = bytearray(build_queue_manifest_payload(
                    ["A"], local_bytes, sizes=[local_bytes],
                ))
                struct.pack_into("<I", body, 34, global_bytes)
                body[10:18] = format_fixed_ascii(format_spectrum_size(global_bytes), 8).encode("ascii")
                for parser in (validate_queue_manifest_payload, parse_received_manifest):
                    with self.assertRaises(ValueError):
                        parser(bytes(body))

    def test_exact_single_manifest_and_valid_multipart_totals(self):
        for local_bytes, global_bytes, count in (
            (0, 0, 1), (1000, 1000, 1), (0x10000, 0x10000, 1),
            (0xFFFFFFFF, 0xFFFFFFFF, 1), (1000, 1001, 2),
            (0, 0, 2), (0xFFFF, 0x10000, 2), (0xFFFFFFFF, 0xFFFFFFFF, 2),
        ):
            for ordinal in range(1, count + 1):
                with self.subTest(local=local_bytes, global_bytes=global_bytes,
                                  manifests=count, ordinal=ordinal):
                    body = build_queue_manifest_payload(
                        ["A"], local_bytes, sizes=[local_bytes],
                        global_files=count, global_offset=ordinal - 1,
                        ordinal=ordinal, total_manifests=count, global_bytes=global_bytes,
                    )
                    validate_queue_manifest_payload(body)
                    self.assertEqual(parse_received_manifest(body).total_manifests, count)


if __name__ == "__main__":
    unittest.main()
