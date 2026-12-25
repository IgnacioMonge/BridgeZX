"""Large LAIN transfers keep u32 sizes and bounded payload memory."""

import binascii
import random
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bridgezx import compression, constants as C, protocol, transfer
from bridgezx.names import format_manifest_file_size, format_spectrum_size


class LargeTransferTests(unittest.TestCase):
    def test_wire_sizes_accept_full_u32_and_reject_overflow_before_crc(self):
        for size in (2 * 1048576 + 1, (1 << 31) - 1, 1 << 31, 0xFFFFFFFF):
            header = protocol.lain_data_header(size, 0x1234, 1, 1, "BIG.BIN")
            for marker in (b"FN", b"FT"):
                with self.subTest(size=size, marker=marker):
                    fixed = header[:10] + marker + header[12:15]
                    self.assertEqual(protocol.parse_received_envelope(fixed)[0], size)
            with self.assertRaises(ValueError):
                protocol.parse_received_envelope(header[:10] + b"FL" + header[12:15])
        for size in (-1, 1 << 32):
            with self.subTest(size=size), patch("bridgezx.protocol.crc16_ccitt_file") as crc:
                with self.assertRaisesRegex(ValueError, "u32"):
                    protocol.lain_data_header(size, 0, 1, 1, "BIG.BIN")
                with self.assertRaisesRegex(ValueError, "u32"):
                    protocol.build_file_frame("missing", spectrum_name="BIG.BIN", index=1,
                                              total=1, expected_size=size)
                crc.assert_not_called()

    def test_global_size_display_unchanged_and_six_byte_labels_fit(self):
        for size, label in ((999 * 1048576, "999.0M"),
                            (999 * 1048576 + 1048575, "1000M"),
                            (1024 * 1048576 + 524288, "1025M"),
                            (0xFFFFFFFF, "4096M")):
            with self.subTest(size=size):
                self.assertEqual(format_manifest_file_size(size), label)
                body = protocol.build_queue_manifest_payload(["BIG.BIN"], size, [size])
                self.assertEqual(body[10:18].decode().strip(), format_spectrum_size(size))
                self.assertEqual(protocol.parse_received_manifest(body).entries,
                                 (("BIG.BIN", label),))
                self.assertLessEqual(len(label), 6)

    def test_per_file_and_aggregate_overflow_rejected_without_connecting(self):
        entries = [Mock(spec=Path), Mock(spec=Path)]
        for entry in entries:
            entry.name = "BIG.BIN"
            entry.stat.return_value = SimpleNamespace(st_mode=stat.S_IFREG, st_size=1 << 31)
        with self.assertRaisesRegex(ValueError, "Queue exceeds"):
            transfer._validated_queue_sizes(entries)
        entries[0].stat.return_value.st_size = 1 << 32
        with self.assertRaisesRegex(ValueError, "protocol limit"):
            transfer._validated_queue_sizes(entries[:1])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "small.bin"
            path.write_bytes(b"x")
            with (patch("bridgezx.transfer._validate_transfer_file", return_value=1 << 31),
                  patch("bridgezx.transfer.probe") as probe,
                  patch("bridgezx.transfer._connect") as connect):
                result = transfer.send_queue("192.0.2.1", [path, path], remote_names=["A", "B"])
            self.assertTrue(result.queue_invalid)
            probe.assert_not_called()
            connect.assert_not_called()
        for sizes, total in (([0xFFFFFFFF, 1], 1 << 32), ([1 << 32], 1 << 32)):
            with self.assertRaisesRegex(ValueError, "u32"):
                protocol.build_queue_manifest_payload(["A", "B"][:len(sizes)], total, sizes)

    def test_raw_high_bit_marker_only_for_classic_z1(self):
        for size in ((1 << 31) - 1, 1 << 31, 0xFFFFFFFF):
            with self.subTest(size=size):
                raw = protocol.lain_data_header(size, 0x1234, 1, 1, "BIG.BIN")
                classic = protocol.lain_data_header(size, 0x1234, 1, 1, "BIG.BIN", classic_z1=True)
                self.assertEqual(raw[10:12], b"FN")
                self.assertEqual(classic[10:12], b"FL" if size >= 1 << 31 else b"FN")
                self.assertEqual(classic[:10], raw[:10])
                if size >= 1 << 31:
                    with self.assertRaisesRegex(ValueError, "31 bits"):
                        protocol.compressed_file_header(raw)

    def test_large_send_streams_stable_snapshot_before_connect_and_cleans_up(self):
        original = b"BridgeZX" * (262144 + 1)
        for target, caps in (("classic", {"q3", "z1", "u32"}), ("next", {"q3f1k", "u32"})):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as td:
                path = Path(td) / "BIG.BIN"
                path.write_bytes(original)
                wire = bytearray()
                sock = Mock()

                def send(data):
                    self.assertLessEqual(len(data), 1024 if target == "next" else C.CHUNK_SIZE)
                    wire.extend(data)
                    return len(data)

                def connect(*args, **kwargs):
                    path.write_bytes(b"x" * len(original))
                    return sock, caps

                sock.send = send
                with (patch("bridgezx.transfer._acquire_batch_connection", side_effect=connect),
                      patch("bridgezx.transfer._recv_reply", return_value="ok"),
                      patch("bridgezx.transfer._check_peer_cancelled"),
                      patch("bridgezx.transfer.tempfile.tempdir", td),
                      patch("bridgezx.transfer.compressed_blocks") as compressed,
                      patch("bridgezx.transfer.build_file_frame") as frame):
                    result = transfer.send_queue("192.0.2.1", [path], target=target)
                self.assertTrue(result.ok, result.message)
                self.assertEqual(result.bytes_sent, len(original))
                header = protocol.lain_data_header(len(original), binascii.crc_hqx(original, 0xFFFF),
                                                   1, 1, "BIG.BIN")
                self.assertTrue(wire.endswith(header + original))
                frame.assert_not_called()
                compressed.assert_not_called()
                self.assertEqual(list(Path(td).iterdir()), [path])

    def test_large_z2_uses_snapshot_and_one_credit_per_group(self):
        data = (b"BridgeZX block compression keeps this text and its CRC intact.\r\n"
                * 40000)[:C.LEGACY_MAX_FILE_BYTES + 1]
        groups = compression.compressed_blocks(data, grouped=True)
        self.assertEqual((len(groups), sum(map(len, groups))), (65, 66309))
        self.assertEqual(groups[-1], b"\x01\x80\x01\x00" + data[-1:])
        header = protocol.compressed_file_header(protocol.lain_data_header(
            len(data), binascii.crc_hqx(data, 0xFFFF), 1, 1, "BIG.BIN",
        ))
        for terminal in ("ok", "timeout"):
            with self.subTest(terminal=terminal), tempfile.TemporaryDirectory() as td:
                path = Path(td) / "BIG.BIN"
                path.write_bytes(data)
                sock = Mock()

                def connect(*args, **kwargs):
                    path.write_bytes(b"x" * len(data))
                    return sock, {"q3", "u32", "z1", "z2"}

                replies = ["ok"] * (len(groups) + 1) + [terminal]
                with (patch("bridgezx.transfer._acquire_batch_connection", side_effect=connect),
                      patch("bridgezx.transfer._recv_reply", side_effect=replies) as receive,
                      patch("bridgezx.transfer._send_all") as send,
                      patch("bridgezx.transfer._send_file_payload") as raw,
                      patch("bridgezx.transfer.compressed_blocks") as in_memory,
                      patch("bridgezx.transfer.tempfile.tempdir", td)):
                    result = transfer.send_queue("192.0.2.1", [path], target="classic")
                self.assertEqual(result.ok, terminal == "ok", result.message)
                self.assertEqual(result.outcome_unknown, terminal == "timeout")
                self.assertEqual(result.bytes_sent, len(data))
                self.assertEqual(result.wire_bytes_sent, 66309)
                sent = [call.args[1] for call in send.call_args_list]
                self.assertEqual(sent[-len(groups)-1:], [header, *groups])
                self.assertEqual(receive.call_count, len(replies))
                raw.assert_not_called()
                in_memory.assert_not_called()
                self.assertEqual(list(Path(td).iterdir()), [path])

    def test_large_z2_raw_fallback_includes_headers_in_budget(self):
        # Only the group headers push this stream over the 50% budget.
        raw = random.Random(256).randbytes(compression.BLOCK_SIZE)
        data = raw * 252 + b"x" * (260 * 4096 + 2048)
        segments = (data[i:i + 4096] for i in range(0, len(data), 4096))
        groups = list(compression.iter_packed_blocks(segments, grouped=True))
        self.assertLess(sum(len(g) - 4 for g in groups), len(data) // 2)
        self.assertGreater(sum(map(len, groups)), len(data) // 2)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BIG.BIN"
            path.write_bytes(data)
            caps = {"q3", "z1", "z2", "u32"}
            with (patch("bridgezx.transfer._acquire_batch_connection", return_value=(Mock(), caps)),
                  patch("bridgezx.transfer._recv_reply", return_value="ok") as receive,
                  patch("bridgezx.transfer._send_all") as send,
                  patch("bridgezx.transfer._send_file_payload") as plain):
                result = transfer.send_queue("192.0.2.1", [path], target="classic")
            self.assertTrue(result.ok, result.message)
            plain.assert_called_once()
            self.assertEqual(receive.call_count, 2)
            self.assertEqual(int.from_bytes(send.call_args.args[1][4:8], "little"), len(data))

    def test_cancel_during_z2_size_check_precedes_connection(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BIG.BIN"
            path.write_bytes(b"a" * (C.LEGACY_MAX_FILE_BYTES + 1))
            with (patch("bridgezx.compression.pack_block", wraps=compression.pack_block) as pack,
                  patch("bridgezx.transfer._acquire_batch_connection") as connect,
                  patch("bridgezx.transfer.tempfile.tempdir", td),
                  self.assertRaises(InterruptedError)):
                transfer.send_queue("192.0.2.1", [path], target="classic",
                                    cancel=lambda: pack.called)
            connect.assert_not_called()
            self.assertEqual(list(Path(td).iterdir()), [path])

    def test_large_z2_cancel_at_credit_releases_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BIG.BIN"
            path.write_bytes(b"a" * (C.LEGACY_MAX_FILE_BYTES + 1))
            caps = {"q3", "z1", "z2", "u32"}
            with (patch("bridgezx.transfer._acquire_batch_connection", return_value=(Mock(), caps)),
                  patch("bridgezx.transfer._recv_reply", side_effect=["ok", "ok", "cancelled"]),
                  patch("bridgezx.transfer._send_all"),
                  patch("bridgezx.transfer.tempfile.tempdir", td),
                  self.assertRaises(InterruptedError)):
                transfer.send_queue("192.0.2.1", [path], target="classic")
            self.assertEqual(list(Path(td).iterdir()), [path])

    def test_old_peer_refuses_the_whole_queue_before_any_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            small = Path(td) / "SMALL.BIN"
            small.write_bytes(b"ok")
            large = Path(td) / "BIG.BIN"
            with large.open("wb") as stream:
                stream.truncate(C.LEGACY_MAX_FILE_BYTES + 1)
            with (patch("bridgezx.transfer._handshake", return_value={"q3", "z1"}),
                  patch("bridgezx.transfer._connect", return_value=Mock()),
                  patch("bridgezx.transfer._send_all") as send):
                result = transfer.send_queue("192.0.2.1", [small, large], target="classic")
            self.assertFalse(result.ok)
            self.assertIn("Update the Spectrum server", result.message)
            send.assert_not_called()

    def test_cancel_during_large_snapshot_never_connects(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BIG.BIN"
            with path.open("wb") as stream:
                stream.truncate(2 * 1048576 + 1)
            cancelled = False
            def on_progress(snapshot):
                nonlocal cancelled
                if snapshot.bytes_prepared:
                    cancelled = True
            with (patch("bridgezx.transfer._connect") as connect,
                  self.assertRaises(InterruptedError)):
                transfer.send_queue("192.0.2.1", [path], target="classic",
                                    cancel=lambda: cancelled, progress_info=on_progress)
            connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
