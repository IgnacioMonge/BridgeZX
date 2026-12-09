import binascii
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bridgezx.compression import _has_match, compressed_blocks, pack_block
from bridgezx.protocol import COMPRESSED_SIZE_FLAG
from bridgezx.transfer import send_queue


class TestCompression(unittest.TestCase):
    def test_longer_match_and_old_tokenization_fallback(self):
        data = b'abcdefghijklmnopqrstuvwx!abc?abcdefghijklmnopqrstuvwx!'
        self.assertEqual(len(pack_block(data)), 32)  # Nearest-only used 34.
        text = (b'BridgeZX block compression keeps this text and its CRC intact.\r\n' * 100)[:4096]
        self.assertEqual(len(pack_block(text)), 129)  # Longest-only would use 130.

    def test_block_selection_and_raw_fallback(self):
        raw = random.Random(99).randbytes(4096)
        self.assertEqual(compressed_blocks(raw), [])
        self.assertEqual(compressed_blocks(b'a' * 4095), [])
        blocks = compressed_blocks(b'a' * 8192 + raw)
        self.assertEqual(len(blocks), 3)
        self.assertEqual(blocks[-1], b'\x00\x90\x00\x10' + raw)
        for invalid in (b'', b'a' * 4097):
            with self.assertRaises(ValueError):
                pack_block(invalid)
        with self.assertRaises(InterruptedError):
            compressed_blocks(b'a' * 4096, cancel=lambda: True)

    def test_match_proof_cache_and_impossible_file_cutoff(self):
        outside_window = (bytes(range(256)) + b'\x00') * 16
        self.assertFalse(_has_match(outside_window[:4096]))
        self.assertTrue(_has_match((bytes(range(256)) * 16)))
        with patch('bridgezx.compression.pack_block', wraps=pack_block) as encoder:
            self.assertEqual(compressed_blocks(outside_window[:4096]), [])
            encoder.assert_not_called()

        repeated = b'a' * 4096
        with patch('bridgezx.compression.pack_block', wraps=pack_block) as encoder:
            self.assertTrue(compressed_blocks(repeated * 3, grouped=True))
            self.assertEqual(encoder.call_count, 1)

        distinct = b''.join(bytes((value,)) * 4096 for value in range(4))
        with patch('bridgezx.compression.pack_block', return_value=b'x' * 4096) as encoder:
            self.assertEqual(compressed_blocks(distinct), [])
            self.assertEqual(encoder.call_count, 2)

    def test_negotiated_transport_preserves_crc_progress_and_outcomes(self):
        data = b'BridgeZX ' * 1024
        for caps, terminal in (({'q3', 'z1'}, 'ok'), ({'q3', 'z1'}, 'timeout'),
                               ({'q3', 'z1', 'z2'}, 'ok'),
                               ({'q3', 'z1', 'z2'}, 'timeout'),
                               ({'q3'}, 'ok')):
            blocks = compressed_blocks(data, grouped='z2' in caps)
            snapshots = []
            with tempfile.TemporaryDirectory() as td:
                path = Path(td) / 'test.bin'
                path.write_bytes(data)
                replies = ['ok'] * (1 + (len(blocks) if 'z1' in caps else 0)) + [terminal]
                def plain(*args, **kwargs):
                    self.assertEqual(kwargs['payload'], data)
                    kwargs['on_chunk'](len(data))
                with (patch('bridgezx.transfer._connect', return_value=Mock()),
                      patch('bridgezx.transfer._handshake', return_value=frozenset(caps)),
                      patch('bridgezx.transfer._send_all') as sends,
                      patch('bridgezx.transfer._recv_reply', side_effect=replies) as receives,
                      patch('bridgezx.transfer._send_file_payload', side_effect=plain) as raw,
                      patch('bridgezx.transfer.time.monotonic',
                            side_effect=[0.0] + [2.0] * 50)):
                    result = send_queue('192.0.2.1', [path], target='classic',
                                        progress_info=snapshots.append)
                self.assertEqual(result.ok, terminal == 'ok')
                self.assertEqual(result.outcome_unknown, terminal == 'timeout')
                self.assertEqual(result.bytes_sent, len(data))
                wire_bytes = sum(map(len, blocks)) if 'z1' in caps else len(data)
                self.assertEqual(result.wire_bytes_sent, wire_bytes)
                if terminal == 'ok':
                    self.assertEqual(snapshots[-1].phase, 'done')
                    self.assertEqual(snapshots[-1].speed_kbs,
                                     len(data) / 2.0 / 1024.0)
                payload_snapshots = [s for s in snapshots
                                     if s.phase == 'file' and s.bytes_sent > 0]
                self.assertTrue(payload_snapshots)
                for snapshot in payload_snapshots:
                    self.assertEqual(snapshot.speed_kbs, snapshot.bytes_sent / 2.0 / 1024.0)
                    expected_eta = (len(data) - snapshot.bytes_sent) * 2.0 / snapshot.bytes_sent
                    self.assertEqual(snapshot.eta_s, expected_eta)
                headers = [c.args[1] for c in sends.call_args_list
                           if c.args[1].startswith(b'LAIN') and c.args[1][12] == 1]
                self.assertEqual(len(headers), 1)
                header = headers[0]
                self.assertEqual(int.from_bytes(header[4:8], 'little'),
                                 len(data) | (COMPRESSED_SIZE_FLAG if 'z1' in caps else 0))
                self.assertEqual(int.from_bytes(header[8:10], 'little'),
                                 binascii.crc_hqx(data, 0xFFFF))
                self.assertEqual(receives.call_count, len(replies))
                if 'z1' in caps:
                    raw.assert_not_called()
                    self.assertEqual([c.args[1] for c in sends.call_args_list[-len(blocks):]], blocks)
                else:
                    raw.assert_called_once()

    def test_groups_bound_wire_and_output_and_preserve_token_streams(self):
        raw = random.Random(42).randbytes(4096)
        data = b'a' * 65536 + raw + b'end' * 1500
        old = compressed_blocks(data)
        groups = compressed_blocks(data, grouped=True)
        self.assertEqual(len(groups), 4)
        self.assertEqual(b''.join(b[4:] for b in groups), b''.join(b[4:] for b in old))
        self.assertEqual(sum(int.from_bytes(b[2:4], 'little') for b in groups), len(data))
        for group in groups:
            self.assertLessEqual(len(group), 4100)
            self.assertLessEqual(int.from_bytes(group[2:4], 'little'), 32768)
        self.assertEqual(groups[2][4:], raw)
        rng = random.Random(70)
        medium = b''.join(rng.randbytes(32) * 4 for _ in range(256))
        groups = compressed_blocks(medium, grouped=True)
        self.assertGreater(len(groups), 1)  # Encoded budget, before the 32 KiB cap.
        self.assertLess(len(groups), 8)
        self.assertTrue(all(len(group) <= 4100 for group in groups))


if __name__ == '__main__':
    unittest.main()
