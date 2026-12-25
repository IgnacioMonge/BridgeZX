"""Reverse sessions: complete queue first, then truthful per-file receipts."""
import binascii
from contextlib import contextmanager
from pathlib import Path
import random
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridgezx.crc import crc16_ccitt_bytes
from bridgezx.protocol import (
    MASKING_NEXT, build_queue_manifest_header, build_queue_manifest_payload, lain_data_header,
)
from bridgezx.transfer import listen_for_files, send_queue


def manifest(entries, global_unique_dirs=0, **metadata):
    body = build_queue_manifest_payload(
        [name for name, data in entries], sum(len(data) for _, data in entries),
        [len(data) for _, data in entries], global_unique_dirs=global_unique_dirs,
        **metadata,
    )
    return build_queue_manifest_header(body, len(entries)) + body


def forged_manifest(name):
    """One folder entry the builder refuses, as a hostile peer could send it."""
    placeholder = "x" * len(name)
    body = build_queue_manifest_payload([placeholder], 0, [0], global_unique_dirs=1)
    body = body.replace(placeholder.encode(), name.encode())
    return build_queue_manifest_header(body, 1) + body


def data_frame(name, data, index, total, *, crc=None, one_pass=False):
    crc = crc16_ccitt_bytes(data) if crc is None else crc
    if one_pass:  # marker FT: the CRC follows the data
        header = bytearray(lain_data_header(len(data), 0, index, total, name))
        header[10:12] = b"FT"
        return bytes(header) + data + crc.to_bytes(2, "little")
    return lain_data_header(len(data), crc, index, total, name) + data


class ReceiveQueueTests(unittest.TestCase):
    @contextmanager
    def receiver(self, directory, **options):
        ready = threading.Event()
        address, results, snapshots, failures = [], [], [], []
        options.setdefault("idle_timeout_ms", 1000)

        def run():
            try:
                listen_for_files(
                    directory, bind="127.0.0.1", port=0, once=True,
                    on_result=results.append,
                    progress_info=snapshots.append,
                    on_ready=lambda host, port: (address.append((host, port)), ready.set()),
                    **options,
                )
            except BaseException as exc:
                failures.append(exc)
                ready.set()

        thread = threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(ready.wait(2))
            if failures:
                raise failures[0]
            with socket.create_connection(address[0], timeout=2) as sender:
                yield sender, results, snapshots
        finally:
            thread.join(3)
            self.assertFalse(thread.is_alive())
            if failures:
                raise failures[0]

    def test_full_queue_precedes_data_and_progress_is_operation_wide(self):
        entries = [("FIRST.BIN", b"ab"), ("SECOND.BIN", b"xyz"), ("EMPTY", b"")]
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td) as (sender, results, snapshots):
                sender.sendall(manifest(entries))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                queued = [s for s in snapshots if s.phase == "queue"]
                self.assertEqual(queued[0].receive_queue, (
                    ("FIRST.BIN", "2B"), ("SECOND.BIN", "3B"), ("EMPTY", "0B"),
                ))
                self.assertEqual(list(Path(td).iterdir()), [])
                for i, (name, payload) in enumerate(entries, 1):
                    sender.sendall(data_frame(name, payload, i, len(entries)))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.shutdown(socket.SHUT_WR)
            self.assertTrue(all(r.ok for r in results))
            self.assertEqual(len(results), 3)
            first = [s for s in snapshots if s.phase == "file" and s.file_index == 1][-1]
            self.assertEqual((first.percent, first.bytes_sent, first.bytes_total), (40, 2, 5))
            self.assertEqual(snapshots[-1].phase, "done")
            self.assertEqual(snapshots[-1].percent, 100)
            for name, payload in entries:
                self.assertEqual((Path(td) / name).read_bytes(), payload)

    def test_large_queue_round_trip_over_tcp(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "BIG.BIN"
            # The desktop listener only receives RAW. Exercise z2 fallback
            # with incompressible segments and a one-byte final fragment.
            source.write_bytes(random.Random(256).randbytes(4096) * 512 + b"!")
            output = Path(td) / "out"
            output.mkdir()
            with self.receiver(output) as (sock, results, snapshots):
                with patch("bridgezx.transfer._acquire_batch_connection",
                           return_value=(sock, {"q3", "u32", "z1", "z2"})):
                    result = send_queue("127.0.0.1", [source], target="classic")
            self.assertTrue(result.ok, result.message)
            self.assertTrue(results[0].confirmed)
            self.assertEqual(snapshots[-1].percent, 100)
            self.assertEqual((output / source.name).read_bytes(), source.read_bytes())

    def test_announced_file_header_may_follow_a_long_spectrum_prepass(self):
        # The Next reads and CRCs each announced file before its header while
        # the computer only waits; that wait is longer than the payload idle gap.
        entries = [("SLOW.BIN", b"abc")]
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td, idle_timeout_ms=300, queue_header_timeout_ms=3000) as (
                sender, results, snapshots,
            ):
                sender.sendall(manifest(entries))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                time.sleep(0.7)
                sender.sendall(data_frame("SLOW.BIN", b"abc", 1, 1))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.shutdown(socket.SHUT_WR)
            self.assertTrue(results[-1].ok)
            self.assertEqual((Path(td) / "SLOW.BIN").read_bytes(), b"abc")
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td, idle_timeout_ms=300, queue_header_timeout_ms=3000) as (
                sender, results, snapshots,
            ):
                sender.sendall(manifest(entries))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.sendall(data_frame("SLOW.BIN", b"abc", 1, 1)[:-1])
                # Payload bytes still obey the ordinary idle timeout.
                self.assertEqual(sender.recv(4), b"ER\r\n")
            self.assertFalse(results[-1].ok)
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_all_manifests_arrive_before_any_of_100_files(self):
        entries = [(f"F{i:03}.BIN", b"") for i in range(100)]
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td) as (sender, results, snapshots):
                for ordinal, group in enumerate((entries[:99], entries[99:]), 1):
                    sender.sendall(manifest(
                        group, global_files=100, global_bytes=0,
                        global_offset=0 if ordinal == 1 else 99,
                        ordinal=ordinal, total_manifests=2,
                    ))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                    self.assertEqual(bool([s for s in snapshots if s.phase == "queue"]), ordinal == 2)
                self.assertEqual(len(next(s for s in snapshots if s.phase == "queue").receive_queue), 100)
                for group in (entries[:99], entries[99:]):
                    for i, (name, payload) in enumerate(group, 1):
                        sender.sendall(data_frame(name, payload, i, len(group)))
                        self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.shutdown(socket.SHUT_WR)
            self.assertEqual(len(results), 100)
            self.assertTrue(all(r.ok for r in results))
            self.assertEqual(snapshots[-1].percent, 100)

    def test_manifest_rejection_precedes_payload_and_preserves_existing_files(self):
        cases = {
            "duplicate": manifest([("Same", b""), ("SAME", b"")]),
            "folder": manifest([("SUB", b"")]),
            "undeclared folder": manifest([("DIR/FILE", b"")]),
            "folder count": manifest([("A/x", b""), ("B/y", b"")], global_unique_dirs=1),
            "nested folder count": manifest([("A/B/x", b"")], global_unique_dirs=1),
            "file then folder": manifest([("A", b""), ("A/x", b"")], global_unique_dirs=1),
            "folder then file": manifest([("A/x", b""), ("a", b"")], global_unique_dirs=1),
            "nested file as folder": manifest([("EXISTING/y/x", b"")], global_unique_dirs=2),
            "parent": forged_manifest("../x"),
            "absolute": forged_manifest("/x"),
            "dot folder": forged_manifest(".git/x"),
            "reserved folder": manifest([("CON/x", b"")], global_unique_dirs=1),
            "file as folder": manifest([("EXISTING/x", b"")], global_unique_dirs=1),
            "crc": manifest([("GOOD", b"")])[:-1] + b"!",
        }
        for label, frame in cases.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                existing = Path(td) / "EXISTING"
                existing.write_bytes(b"keep")
                (Path(td) / "SUB").mkdir()
                with self.receiver(td) as (sender, results, snapshots):
                    sender.sendall(frame)
                    self.assertEqual(sender.recv(4), b"ER\r\n")
                self.assertFalse(results[-1].ok)
                self.assertFalse(any(s.phase == "queue" for s in snapshots))
                self.assertEqual(sorted(Path(td).iterdir()), [existing, Path(td) / "SUB"])
                self.assertEqual(existing.read_bytes(), b"keep")

    def test_nested_link_cannot_publish_outside_the_receive_folder(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "in"
            outside = Path(td) / "outside"
            (root / "games").mkdir(parents=True)
            outside.mkdir()
            link = root / "games" / "link"
            if sys.platform == "win32":
                from _winapi import CreateJunction
                CreateJunction(str(outside), str(link))
            else:
                link.symlink_to(outside, target_is_directory=True)
            with self.receiver(root) as (sender, results, _):
                sender.sendall(manifest([("games/link/TEST.TAP", b"x")], global_unique_dirs=2))
                self.assertEqual(sender.recv(4), b"ER\r\n")
            self.assertFalse(results[-1].ok)
            self.assertEqual(list(outside.iterdir()), [])

    def test_queue_replaces_existing_files_after_their_crc(self):
        entries = [("EXISTING", b"new"), ("OTHER", b"x")]
        with tempfile.TemporaryDirectory() as td:
            existing = Path(td) / "EXISTING"
            existing.write_bytes(b"old")
            with self.receiver(td) as (sender, results, snapshots):
                sender.sendall(manifest(entries))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                for i, (name, payload) in enumerate(entries, 1):
                    sender.sendall(data_frame(name, payload, i, len(entries)))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.shutdown(socket.SHUT_WR)
            self.assertTrue(all(r.ok for r in results))
            self.assertRegex(results[0].message, "^Replaced .*EXISTING")
            self.assertEqual(existing.read_bytes(), b"new")
            self.assertEqual((Path(td) / "OTHER").read_bytes(), b"x")

    def test_one_folder_queue_rebuilds_the_folder_and_replaces_inside_it(self):
        entries = [("Zosya/A.TAP", b"new"), ("Zosya/B.TAP", b"b")]
        for existing in (False, True):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as td:
                folder = Path(td) / "Zosya"
                if existing:
                    folder.mkdir()
                    (folder / "A.TAP").write_bytes(b"old")
                with self.receiver(td) as (sender, results, snapshots):
                    sender.sendall(manifest(entries, global_unique_dirs=1))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                    for i, (name, payload) in enumerate(entries, 1):
                        sender.sendall(data_frame(name, payload, i, len(entries)))
                        self.assertEqual(sender.recv(4), b"OK\r\n")
                    sender.shutdown(socket.SHUT_WR)
                self.assertTrue(all(r.ok for r in results))
                self.assertRegex(results[0].message, "^Replaced " if existing else "^Stored ")
                self.assertEqual([p.name for p in Path(td).iterdir()], ["Zosya"])
                self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()},
                                 {"A.TAP": b"new", "B.TAP": b"b"})

    def test_nested_folders_are_rebuilt(self):
        entries = [("Top/A.TAP", b"a"), ("Top/Sub/B.TAP", b"b"),
                   ("Top/Sub/Deep/C.TAP", b"c"), ("Top/Other/D.TAP", b"d")]
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td) as (sender, results, snapshots):
                sender.sendall(manifest(entries, global_unique_dirs=4))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                for i, (name, payload) in enumerate(entries, 1):
                    sender.sendall(data_frame(name, payload, i, len(entries)))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.shutdown(socket.SHUT_WR)
            self.assertTrue(all(r.ok for r in results))
            for name, payload in entries:
                self.assertEqual((Path(td) / name).read_bytes(), payload)

    def test_rejects_foreign_continuation_and_premature_data(self):
        first = manifest([("A", b"a")], global_files=2, global_bytes=2, total_manifests=2)
        continuation = manifest(
            [("B", b"b")], op_id=2, global_files=2, global_bytes=2,
            global_offset=1, ordinal=2, total_manifests=2,
        )
        for second in (continuation, data_frame("A", b"a", 1, 1)):
            with tempfile.TemporaryDirectory() as td:
                with self.receiver(td) as (sender, results, snapshots):
                    sender.sendall(first)
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                    sender.sendall(second)
                    self.assertEqual(sender.recv(4), b"ER\r\n")
                self.assertFalse(any(s.phase == "queue" for s in snapshots))
                self.assertEqual(list(Path(td).iterdir()), [])

    def test_wrong_file_order_size_or_crc_aborts_and_keeps_confirmed_file(self):
        entries = [("FIRST", b"ok"), ("SECOND", b"xx")]
        for bad in (
            data_frame("SECOND", b"xx", 1, 2),
            data_frame("WRONG", b"xx", 2, 2),
            data_frame("SECOND", b"x", 2, 2),
            data_frame("SECOND", b"xx", 2, 2, crc=0),
        ):
            with tempfile.TemporaryDirectory() as td:
                with self.receiver(td) as (sender, results, snapshots):
                    sender.sendall(manifest(entries))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                    sender.sendall(data_frame("FIRST", b"ok", 1, 2))
                    self.assertEqual(sender.recv(4), b"OK\r\n")
                    sender.sendall(bad)
                    self.assertEqual(sender.recv(4), b"ER\r\n")
                self.assertEqual([r.ok for r in results], [True, False])
                self.assertEqual(snapshots[-1].phase, "error")
                self.assertEqual((Path(td) / "FIRST").read_bytes(), b"ok")
                self.assertEqual([p.name for p in Path(td).iterdir()], ["FIRST"])

    def test_queue_files_may_carry_their_crc_after_the_data_but_a_manifest_may_not(self):
        entries = [("FIRST", b"ok"), ("SECOND", b"xx")]
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td) as (sender, results, snapshots):
                sender.sendall(manifest(entries))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.sendall(data_frame("FIRST", b"ok", 1, 2, one_pass=True))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.sendall(data_frame("SECOND", b"xx", 2, 2, crc=0, one_pass=True))
                self.assertEqual(sender.recv(4), b"ER\r\n")
            self.assertEqual([r.ok for r in results], [True, False])
            self.assertEqual([p.name for p in Path(td).iterdir()], ["FIRST"])
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td) as (sender, results, snapshots):
                marked = bytearray(manifest(entries))
                marked[10:12] = b"FT"
                sender.sendall(marked)
                self.assertEqual(sender.recv(4), b"ER\r\n")
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_masked_files_are_undone_and_checked_as_sent(self):
        table = [binascii.crc_hqx(bytes([index]), 0) & 0xFF for index in range(256)]
        first = b"\xff" * 70_001 + bytes(range(256)) * 3
        wire = bytes(byte ^ table[index % 256] for index, byte in enumerate(first))
        entries = [("FIRST", first), ("SECOND", b"xx")]
        with tempfile.TemporaryDirectory() as td:
            with self.receiver(td) as (sender, results, snapshots):
                sender.sendall(manifest(entries, op_id=MASKING_NEXT))
                self.assertEqual(sender.recv(4), b"OX\r\n")
                self.assertIn("next", [snapshot.sender for snapshot in snapshots])
                frame = bytearray(data_frame("FIRST", wire, 1, 2, one_pass=True))
                frame[10:12] = b"FX"
                for start in range(0, len(frame), 1461):  # never in step with the mask
                    sender.sendall(frame[start : start + 1461])
                self.assertEqual(sender.recv(4), b"OK\r\n")
                bad = bytearray(data_frame("SECOND", b"xx", 2, 2, crc=0, one_pass=True))
                bad[10:12] = b"FX"
                sender.sendall(bad)
                self.assertEqual(sender.recv(4), b"ER\r\n")
            self.assertEqual([r.ok for r in results], [True, False])
            self.assertEqual((Path(td) / "FIRST").read_bytes(), first)

    def test_cancel_during_receive_queue_never_emits_error_snapshot(self):
        entries = [("WAIT.BIN", b"abc")]
        with tempfile.TemporaryDirectory() as td:
            cancelled = threading.Event()
            ready = threading.Event()
            address, results, snapshots, failures = [], [], [], []

            def run():
                try:
                    listen_for_files(
                        td,
                        bind="127.0.0.1",
                        port=0,
                        once=True,
                        idle_timeout_ms=5000,
                        queue_header_timeout_ms=5000,
                        on_result=results.append,
                        progress_info=snapshots.append,
                        cancel=cancelled.is_set,
                        on_ready=lambda host, port: (address.append((host, port)), ready.set()),
                    )
                except BaseException as exc:
                    failures.append(exc)

            thread = threading.Thread(target=run)
            thread.start()
            self.assertTrue(ready.wait(2))
            with socket.create_connection(address[0], timeout=2) as sender:
                sender.sendall(manifest(entries))
                self.assertEqual(sender.recv(4), b"OK\r\n")
                sender.sendall(lain_data_header(3, 0, 1, 1, "WAIT.BIN"))
                cancelled.set()
                thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(failures), 1)
            self.assertIsInstance(failures[0], InterruptedError)
            self.assertFalse(any(snap.phase == "error" for snap in snapshots))
            self.assertEqual(results, [])
            self.assertEqual(list(Path(td).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
