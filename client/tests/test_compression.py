import binascii
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bridgezx import constants as C
from bridgezx.compression import _has_match, compressed_blocks, pack_block
from bridgezx.protocol import COMPRESSED_SIZE_FLAG
from bridgezx.transfer import _TransferProgress, _recv_reply, _rx_display, send_queue


class TestCompression(unittest.TestCase):
    def test_rx1_fragmented_ticks_cancel_and_truncation(self):
        for chunks, expected, samples, tail in (
            ([b'O', b'K\r\nCA', b'\r\nCA\r', b'\n'], 'ok', [0x0a0d4143], b'CA\r\n'),
            ([b'ER\r\n\x01\x00\x02\x00'], 'er', [131073], b''),
            ([b'CA\r\n'], 'cancelled', [], b''),
            ([b'OK\r\n\x01', b''], 'eof', [], b''),
            ([b'OK\r\n1234junk', b''], 'eof', [], b''),
        ):
            sock = Mock()
            sock.recv.side_effect = chunks
            pending, seen = bytearray(), []
            reply = _recv_reply(sock, 1, pending_reply=pending, on_ticks=seen.append)
            self.assertEqual((reply, seen, pending), (expected, samples, tail))

    def test_rx1_mixed_queue_counts_only_final_file_ticks(self):
        data = (b'x' * 32768 + random.Random(7).randbytes(4096))
        blocks = compressed_blocks(data, grouped=True)
        self.assertEqual(len(blocks), 2)
        sock = Mock()
        sock.recv.side_effect = [
            b'OK\r\n', b'OK\r\n' + (10).to_bytes(4, 'little'),
            b'OK\r\n' + bytes(4), b'OK\r\n' + (5).to_bytes(4, 'little'),
            b'ER\r\n' + (25).to_bytes(4, 'little'),
        ]
        snapshots = []
        with tempfile.TemporaryDirectory() as td:
            paths = [Path(td) / name for name in ('a_raw.bin', 'b_packed.bin')]
            paths[0].write_bytes(data[-2048:])
            paths[1].write_bytes(data)
            with (patch('bridgezx.transfer._connect', return_value=sock),
                  patch('bridgezx.transfer._handshake', return_value={'q3', 'rx1', 'z1', 'z2'}),
                  patch('bridgezx.transfer._send_all') as sends,
                  patch('bridgezx.transfer._send_file_payload',
                        side_effect=lambda *a, **kw: kw['on_chunk'](2048))):
                result = send_queue('192.0.2.1', paths, target='classic',
                                    progress_info=snapshots.append)
        headers = [c.args[1] for c in sends.call_args_list if c.args[1].startswith(b'LAIN')]
        self.assertEqual([h[10:12] for h in headers], [b'FN', b'RN', b'RN'])
        wire = 2048 + sum(map(len, blocks))
        self.assertTrue(result.completed_with_errors)
        self.assertEqual(result.rx_ticks, 35)
        self.assertEqual(result.speed_kbs, wire * 50 / (35 * 1024))
        self.assertEqual(result.rx_display, str(wire // 717))
        self.assertEqual(snapshots[-1].rx_display, result.rx_display)
        self.assertIn('10', [s.rx_display for s in snapshots])
        self.assertIn('AVG ' + result.rx_display, result.message)

    def test_rx1_matches_classic_display_boundaries(self):
        for wire, ticks, vel, avg in ((4096, 4, '--', '--'), (4096, 21, '10', '9'),
                                      (4096, 5000, '<1', '<1'), (999999, 5, '99', '99'),
                                      (1024, 5, '10', '9'), (0, 0, '--', '0')):
            self.assertEqual(_rx_display(wire, ticks, average=False), vel)
            self.assertEqual(_rx_display(wire, ticks, average=True), avg)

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
        data = b'a' * 8192 + random.Random(99).randbytes(4096) + b'a' * 8192
        for caps, terminal in (({'q3', 'z1'}, 'ok'), ({'q3', 'z1'}, 'timeout'),
                               ({'q3', 'z1'}, 'er'),
                               ({'q3', 'z1', 'z2'}, 'ok'),
                               ({'q3', 'z1', 'z2'}, 'timeout'),
                               ({'q3', 'z1', 'z2'}, 'er'),
                               ({'q3'}, 'ok'), ({'q3'}, 'timeout'), ({'q3'}, 'er')):
            blocks = compressed_blocks(data, grouped='z2' in caps)
            snapshots = []
            with tempfile.TemporaryDirectory() as td:
                path = Path(td) / 'test.bin'
                path.write_bytes(data)
                replies = ['ok'] * (1 + (len(blocks) if 'z1' in caps else 0)) + [terminal]
                now = [0.0]
                def sizes(paths):
                    now[0] = 2.0  # Preparation alone must count towards elapsed time.
                    return [p.stat().st_size for p in paths]
                def plain(*args, **kwargs):
                    self.assertEqual(kwargs['payload'], data)
                    kwargs['on_chunk'](len(data))
                with (patch('bridgezx.transfer._connect', return_value=Mock()),
                      patch('bridgezx.transfer._handshake', return_value=frozenset(caps)),
                      patch('bridgezx.transfer._send_all') as sends,
                      patch('bridgezx.transfer._recv_reply', side_effect=replies) as receives,
                      patch('bridgezx.transfer._send_file_payload', side_effect=plain) as raw,
                      patch('bridgezx.transfer._validated_queue_sizes', side_effect=sizes),
                      patch('bridgezx.transfer.time.monotonic', side_effect=lambda: now[0])):
                    result = send_queue('192.0.2.1', [path], target='classic',
                                        progress_info=snapshots.append)
                self.assertEqual(result.ok, terminal == 'ok')
                self.assertEqual(result.outcome_unknown, terminal == 'timeout')
                self.assertEqual(result.bytes_sent, len(data))
                wire_bytes = sum(map(len, blocks)) if 'z1' in caps else len(data)
                self.assertEqual(result.wire_bytes_sent, wire_bytes)
                self.assertEqual(result.speed_kbs,
                                 -1.0 if terminal == "timeout" else wire_bytes / 2.0 / 1024.0)
                self.assertEqual(result.completed_with_errors, terminal == "er")
                quantity = (f"{wire_bytes} payload bytes submitted in 2.0s" if terminal == "timeout"
                            else f"({wire_bytes} bytes) in 2.0s")
                self.assertIn(quantity, result.message)
                wire_progress = {0: 0}
                logical = encoded = 0
                if 'z1' in caps:
                    for block in blocks:
                        logical += int.from_bytes(block[2:4], 'little')
                        encoded += len(block)
                        wire_progress[logical] = encoded
                else:
                    wire_progress[len(data)] = len(data)
                progress = [s for s in snapshots if s.message.startswith("[")]
                confirmed = list(wire_progress.values())[:-1]
                expected_rates = [-1.0 if n == 0 else n / 2.0 / 1024.0 for n in confirmed]
                if terminal in {"ok", "er"}:
                    expected_rates.append(wire_bytes / 2.0 / 1024.0)
                self.assertEqual([s.speed_kbs for s in progress], expected_rates)
                self.assertIn("-- KB/s", progress[0].message)
                if terminal == 'ok':
                    self.assertEqual(snapshots[-1].phase, 'done')
                    self.assertEqual(snapshots[-1].speed_kbs,
                                     wire_bytes / 2.0 / 1024.0)
                payload_snapshots = [s for s in snapshots
                                     if s.phase == 'file' and s.bytes_sent > 0]
                self.assertTrue(payload_snapshots)
                for snapshot in payload_snapshots:
                    if snapshot.message.startswith('['):
                        speed_text = ('--' if snapshot.speed_kbs < 0 else
                                      '<0.1' if snapshot.speed_kbs < 0.1 else f'{snapshot.speed_kbs:.1f}')
                        self.assertIn(f'{speed_text} KB/s', snapshot.message)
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

    def test_speed_samples_wait_for_confirmation_and_positive_elapsed(self):
        state = _TransferProgress(0.0)
        with patch('bridgezx.transfer.time.monotonic', return_value=0.0):
            state.confirm_payload()  # Initial credit confirms no payload.
            self.assertEqual(state.speed_kbs, -1.0)
            state.wire_bytes_sent = 1024
            state.confirm_payload()
            self.assertEqual(state.speed_kbs, -1.0)
        with patch('bridgezx.transfer.time.monotonic', return_value=2.0):
            state.wire_bytes_sent = 2048
            state.confirm_payload()
            self.assertEqual(state.speed_kbs, 1.0)
        with patch('bridgezx.transfer.time.monotonic', return_value=3.0):
            state.confirm_payload()  # A repeated credit is not a new sample.
            self.assertEqual(state.speed_kbs, 1.0)

    def test_raw_file_speed_leaves_out_the_socket_buffer(self):
        held = C.SOCKET_BUFFER_SIZE + C.CHUNK_SIZE
        with patch('bridgezx.transfer.time.monotonic', return_value=2.0):
            for ticks, display in ((None, None), (0, "--")):
                state = _TransferProgress(0.0, rx_ticks=ticks, rx_display=display)
                state.wire_bytes_sent = held
                state.estimate_payload()
                self.assertEqual((state.speed_kbs, state.rx_display), (-1.0, display))
                state.wire_bytes_sent += 20480
                state.estimate_payload()
                self.assertEqual((state.speed_kbs, state.rx_display), (10.0, None))
            state = _TransferProgress(0.0, rx_ticks=50, rx_display="9.8", speed_kbs=9.8)
            state.wire_bytes_sent = held + 20480
            state.estimate_payload()  # A measured Classic rate is kept.
            self.assertEqual((state.speed_kbs, state.rx_display), (9.8, "9.8"))
            state = _TransferProgress(0.0)
            state.wire_bytes_sent = 40960
            state.confirm_payload()
            state.wire_bytes_sent += held  # The next file is still in the buffer.
            state.estimate_payload()
            self.assertEqual(state.speed_kbs, 20.0)
            state = _TransferProgress(0.0, rx_ticks=0, rx_display="--")
            state.wire_bytes_sent = 40960
            state.confirm_payload()
            state.wire_bytes_sent += held  # Confirmed Classic files count whole.
            state.estimate_payload()
            self.assertEqual((state.speed_kbs, state.rx_display), (-1.0, "--"))
            state = _TransferProgress(0.0)
            state.wire_bytes_sent = 1024 * 1024  # An emulator took it all at once.
            state.estimate_payload()
            self.assertEqual(state.speed_kbs, -1.0)

    def test_raw_file_shows_a_speed_before_its_receipt(self):
        now = [0.0]
        snapshots = []

        def raw(*args, **kwargs):
            for _ in range(5):
                now[0] += 1.0
                kwargs['on_chunk'](C.CHUNK_SIZE)

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'a.bin'
            path.write_bytes(bytes(5 * C.CHUNK_SIZE))
            with (patch('bridgezx.transfer._connect', return_value=Mock()),
                  patch('bridgezx.transfer._handshake', return_value=frozenset({'q3'})),
                  patch('bridgezx.transfer._send_all'),
                  patch('bridgezx.transfer._send_file_payload', side_effect=raw),
                  patch('bridgezx.transfer._recv_reply', return_value='ok'),
                  patch('bridgezx.transfer.time.monotonic', side_effect=lambda: now[0])):
                send_queue('192.0.2.1', [path], target='classic', progress_info=snapshots.append)
        rates = [round(s.speed_kbs, 2) for s in snapshots if s.message.startswith('[')]
        self.assertEqual(rates, [-1.0, -1.0, 4.0, 6.5, 8.0, 14.0])

    def test_raw_speed_holds_last_receipt_across_buffered_chunks(self):
        for terminal, ack_time in (('ok', 4.0), ('timeout', 4.0), ('ok', 0.0)):
            with self.subTest(terminal=terminal, ack_time=ack_time), tempfile.TemporaryDirectory() as td:
                paths = [Path(td) / name for name in ('a.bin', 'b.bin')]
                for path in paths:
                    path.write_bytes(b'a' * 2048)
                now = [0.0]
                sent = []
                snapshots = []
                messages = []
                replies = iter(('ok', 'ok', terminal))
                def reply(*args, **kwargs):
                    value = next(replies)
                    now[0] = len(sent) * ack_time
                    return value
                def raw(*args, **kwargs):
                    for part in (0.1, 0.2):
                        now[0] = (len(sent) + part) * ack_time
                        kwargs['on_chunk'](1024)
                    sent.append(True)
                with (patch('bridgezx.transfer._connect', return_value=Mock()),
                      patch('bridgezx.transfer._handshake', return_value=frozenset({'q3'})),
                      patch('bridgezx.transfer._send_all'),
                      patch('bridgezx.transfer._send_file_payload', side_effect=raw),
                      patch('bridgezx.transfer._recv_reply', side_effect=reply),
                      patch('bridgezx.transfer.time.monotonic', side_effect=lambda: now[0])):
                    result = send_queue('192.0.2.1', paths, target='classic',
                                        progress=messages.append, progress_info=snapshots.append)
                sample = 2.0 / ack_time if ack_time else -1.0
                progress = [s for s in snapshots if s.message.startswith('[')]
                expected = [-1.0, -1.0, sample, sample, sample]
                if terminal == 'ok':
                    expected.append(sample)
                self.assertEqual([s.speed_kbs for s in progress], expected)
                self.assertEqual(result.wire_bytes_sent, 4096)
                self.assertEqual(result.speed_kbs, sample if terminal == 'ok' else -1.0)
                self.assertIn('-- KB/s', messages[messages.index(progress[0].message)])
                if terminal == 'ok' and ack_time:
                    self.assertIn('0.5 KB/s', progress[-1].message)
                self.assertTrue(all(s.bytes_sent <= 4096 for s in snapshots))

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
