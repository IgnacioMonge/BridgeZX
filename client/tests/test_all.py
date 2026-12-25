"""Stdlib unittest suite (no pytest required)."""

from __future__ import annotations

import errno
import io
import os
import selectors
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

# Allow running from client/ without install
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import constants as C
from bridgezx import cli
from bridgezx.cli import _build_parser, cmd_send
from bridgezx.config import (
    load_config,
    remember_browse_dir,
    remember_ip,
    remember_receive_dir,
    save_config,
)
from bridgezx.crc import crc16_ccitt_bytes, crc16_ccitt_file, crc16_ccitt_update
from bridgezx.names import (
    RequestedRemoteNames,
    adapt_remote_component,
    adapt_remote_path,
    is_brzx_autoupdate_name,
    leaf_of,
    materialize_remote_paths,
    normalize_filename,
    resolve_remote_path_collisions,
    validate_remote_path,
)
from bridgezx.protocol import (
    QUEUE_MANIFEST_SIZE_BYTES,
    QUEUE_MANIFEST_VERSION,
    build_cancel_frame,
    build_file_frame,
    build_queue_manifest_header,
    build_queue_manifest_payload,
    count_remote_directories,
    encode_brxq_name,
    lain_data_header,
    lain_handshake_packet,
    queue_manifest_payload_size,
    validate_queue_manifest_payload,
)
from bridgezx.transfer import (
    ProbeResult,
    ProbeStatus,
    ProgressSnapshot,
    TransferResult,
    _LocalFileChanged,
    _abort_socket,
    _check_peer_cancelled,
    _connect,
    _request_socket_shutdown,
    _set_sock_opts,
    _notify_operation_cancel,
    _parse_probe_identity,
    _recv_probe_reply,
    _recv_reply,
    _send_file_payload,
    _send_flow_controlled_payload,
    _validated_queue_sizes,
    build_remote_path_map,
    group_by_remote_dir,
    remote_dir_of,
    send_queue,
    send_server_update,
    _partition_queue,
    _connect_failure,
    probe,
    validate_port,
    validate_server_payload,
    validate_transfer_plan,
    wait_until_ready,
)


class TestCrc(unittest.TestCase):
    def test_vector(self):
        self.assertEqual(crc16_ccitt_bytes(b"123456789"), 0x29B1)

    def test_incremental_update_matches_one_shot(self):
        data = b"BridgeZX incremental CRC"
        crc = 0xFFFF
        for block in (data[:3], data[3:11], data[11:]):
            crc = crc16_ccitt_update(crc, block)
        self.assertEqual(crc, crc16_ccitt_bytes(data))

    def test_file_frame_can_capture_the_exact_crc_payload_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "SNAP.BIN"
            path.write_bytes(b"stable payload")
            payload_out: list[bytes] = []

            _header, size, crc = build_file_frame(
                path,
                spectrum_name="SNAP.BIN",
                index=1,
                total=1,
                expected_size=14,
                payload_out=payload_out,
            )

            self.assertEqual(size, 14)
            self.assertEqual(payload_out, [b"stable payload"])
            self.assertEqual(crc, crc16_ccitt_bytes(payload_out[0]))

    def test_file(self):
        data = b"BridgeZX" * 100
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(data)
            path = fh.name
        try:
            self.assertEqual(crc16_ccitt_file(path), crc16_ccitt_bytes(data))
        finally:
            Path(path).unlink(missing_ok=True)

    def test_expected_file_size_rejects_growth_and_shrinkage(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "data.bin"
            path.write_bytes(b"ABC")
            self.assertEqual(
                crc16_ccitt_file(path, expected_size=3),
                crc16_ccitt_bytes(b"ABC"),
            )
            with self.assertRaisesRegex(OSError, "changed while preparing"):
                crc16_ccitt_file(path, expected_size=2)
            with self.assertRaisesRegex(OSError, "changed while preparing"):
                crc16_ccitt_file(path, expected_size=4)

    def test_file_progress_reports_chunks_and_honours_cancel(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "data.bin"
            path.write_bytes(b"A" * 10)
            chunks = []
            self.assertEqual(
                crc16_ccitt_file(path, chunk_size=4, on_chunk=chunks.append),
                crc16_ccitt_bytes(path.read_bytes()),
            )
            self.assertEqual(chunks, [4, 4, 2])
            with self.assertRaisesRegex(InterruptedError, "cancelled"):
                crc16_ccitt_file(path, cancel=lambda: True)


class TestNames(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_filename("/tmp/hello.tap"), "HELLO.TAP")
        self.assertEqual(normalize_filename("/tmp/verylongname.bas"), "VERYLONG.BAS")
        self.assertEqual(
            normalize_filename("/tmp/Qatar Airways - Itinerario de vuelo.pdf"),
            "QATAR_AI.PDF",
        )

    def test_brzx_control_reservation_is_exact_case(self):
        self.assertTrue(is_brzx_autoupdate_name("BRZX"))
        self.assertFalse(is_brzx_autoupdate_name("brzx"))

    def test_nested_directory_symlinks_are_skipped_and_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "games"
            root.mkdir()
            target = Path(td) / "outside"
            target.mkdir()
            (target / "hidden.tap").write_bytes(b"x")
            link = root / "linked"
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            skipped: list[str] = []
            planned = build_remote_path_map([root], skipped=skipped)
            self.assertEqual(planned, [])
            self.assertTrue(any("symbolic link directory" in item for item in skipped))

    def test_extension_and_base_edges(self):
        self.assertEqual(normalize_filename("/tmp/   "), "FILE")
        self.assertEqual(normalize_filename("disk.t@p"), "DISK.T_P")
        self.assertEqual(normalize_filename("disk.abcdef"), "DISK.ABC")
        self.assertEqual(normalize_filename("123456789.tap", 12), "12345612.TAP")

    def test_materialize_remote_paths_is_target_aware_and_order_independent(self):
        logical = ["Foo/a.tap", "foo/b.tap", "Foo/A.TAP"]
        classic = materialize_remote_paths(logical, "classic")
        reordered = materialize_remote_paths(list(reversed(logical)), "classic")
        self.assertEqual(
            dict(zip(logical, classic)),
            dict(zip(reversed(logical), reordered)),
        )
        self.assertEqual(classic, ["FOO/A1.TAP", "FOO1/B.TAP", "FOO/A.TAP"])
        next_identity = ["Foo/a.tap", "bar/b.tap", "Foo/C.TAP"]
        self.assertEqual(materialize_remote_paths(next_identity, "next"), next_identity)
        next_collision = ["Foo/A", "foo/B", "Foo/a"]
        self.assertEqual(
            materialize_remote_paths(next_collision, "next"),
            ["Foo/A", "foo1/B", "Foo/a1"],
        )
        with self.assertRaisesRegex(ValueError, "Unknown"):
            materialize_remote_paths(logical, None)

    def test_unicode_names_are_adapted_before_target_materialization(self):
        logical = [
            "Prueba - copia/Prueba más largo/Dustín con nombre largo.tap",
            "Prueba - copia/Málaga/Narco Police.TAP",
        ]
        self.assertEqual(adapt_remote_component("más Łódź"), "mas Lodz")
        self.assertEqual(adapt_remote_path("Málaga/Dustín.tap"), "Malaga/Dustin.tap")
        self.assertEqual(
            materialize_remote_paths(logical, "next"),
            [
                "Prueba - copia/Prueba mas largo/Dustin con nombre largo.tap",
                "Prueba - copia/Malaga/Narco Police.TAP",
            ],
        )
        self.assertEqual(
            materialize_remote_paths(logical, "classic"),
            ["PRUEBA__/PRUEBA_M/DUSTIN_C.TAP", "PRUEBA__/MALAGA/NARCO_PO.TAP"],
        )

    def test_backtick_is_adapted_before_next_collision_planning(self):
        logical = ["Dir`name/File`.tap", "Dir_name/File_.tap"]
        self.assertEqual(adapt_remote_component("File`.tap"), "File_.tap")
        self.assertEqual(
            materialize_remote_paths(logical, "next"),
            ["Dir_name1/File_.tap", "Dir_name/File_.tap"],
        )

    def test_unicode_adaptation_collisions_are_stable(self):
        logical = ["Málaga/A.tap", "Malaga/B.tap"]
        forward = materialize_remote_paths(logical, "next")
        reverse = materialize_remote_paths(list(reversed(logical)), "next")
        self.assertEqual(dict(zip(logical, forward)), dict(zip(reversed(logical), reverse)))
        self.assertEqual(len({path.casefold() for path in forward}), 2)

    def test_materializer_aliases_casefold_and_dir_file_siblings(self):
        logical = ["x/item/a.tap", "x/item", "FOO/A.TAP", "foo/a.tap"]
        actual = materialize_remote_paths(logical, "classic")
        self.assertEqual(actual[0], "X/ITEM/A.TAP")
        self.assertEqual(actual[1], "X/ITEM1")
        self.assertEqual(actual[2], "FOO/A.TAP")
        self.assertEqual(actual[3], "FOO1/A.TAP")
        self.assertEqual(
            dict(zip(logical, actual)),
            dict(
                zip(
                    reversed(logical),
                    materialize_remote_paths(list(reversed(logical)), "classic"),
                )
            ),
        )


    def test_classic_materializer_matches_reference_for_large_collision_batch(self):
        logical = [f"root/samebase{index:03d}.tap" for index in range(999)]
        expected: dict[str, str] = {}
        used_fold: set[str] = set()
        for raw in sorted(
            (path.rsplit("/", 1)[-1] for path in logical),
            key=lambda value: (value.casefold(), value),
        ):
            suffix = 0
            alias = normalize_filename(raw, suffix)
            while alias.casefold() in used_fold:
                suffix += 1
                alias = normalize_filename(raw, suffix)
            used_fold.add(alias.casefold())
            expected[f"root/{raw}"] = f"ROOT/{alias}"

        with patch(
            "bridgezx.names.normalize_filename", wraps=normalize_filename
        ) as norm:
            actual = materialize_remote_paths(logical, "classic")

        self.assertEqual(actual, [expected[path] for path in logical])
        self.assertEqual(len({path.casefold() for path in actual}), 999)
        # The old restart-from-zero allocator performs ~500k normalizations;
        # the cursor should stay linear in entries plus allocated suffixes.
        self.assertLess(norm.call_count, 3_000)

    def test_classic_long_names_follow_esxdos_limits(self):
        long_leaf = "L" * 61 + ".tap"  # 65 characters
        logical = [
            "Prueba - copia/Málaga/Narco Police.TAP",
            "Prueba - copia/malaga/Other.tap",
            f"Prueba - copia/{long_leaf}",
            "Prueba - copia/Version 2.",
        ]
        self.assertEqual(
            materialize_remote_paths(logical, "classic", long_names=True),
            [
                "Prueba - copia/Malaga/Narco Police.TAP",
                "Prueba - copia/malaga1/Other.tap",
                f"Prueba - copia/{long_leaf}",
                "Prueba - copia/Version 2_",
            ],
        )
        # esxDOS cannot create a component over 65 characters: keep 8.3 there.
        self.assertEqual(
            materialize_remote_paths(
                [f"Dir/{'L' * 63}.tap", "Dir/LLLLLLLL.TAP"], "classic", long_names=True
            ),
            ["Dir/LLLLLLL1.TAP", "Dir/LLLLLLLL.TAP"],
        )
        # esxDOS refuses a path of 127 bytes: such a queue stays 8.3.
        for leaf, keeps_long in (("F" * 56 + ".tap", True), ("F" * 57 + ".tap", False)):
            queue = [f"{'D' * 65}/{leaf}", "Short dir/short.tap"]
            stored = materialize_remote_paths(queue, "classic", long_names=True)
            self.assertEqual(stored == queue, keeps_long)
            if not keeps_long:
                self.assertEqual(stored, materialize_remote_paths(queue, "classic"))
        # The flag only widens Classic; Next already keeps long names.
        self.assertEqual(
            materialize_remote_paths(["a/b.tap"], "next", long_names=True), ["a/b.tap"]
        )
        self.assertEqual(adapt_remote_component("name."), "name_")
        self.assertEqual(adapt_remote_component("name.tap"), "name.tap")
        self.assertEqual(adapt_remote_component("."), ".")
        self.assertEqual(adapt_remote_component(".."), "..")
        self.assertEqual(adapt_remote_component(".hidden."), ".hidden.")
        for invalid in (".", "..", ".hidden."):
            with self.assertRaises(ValueError):
                validate_remote_path(adapt_remote_component(invalid))

        # A classic long-name collision exceeding 127 bytes falls back to 8.3 cleanly.
        colliding_128 = [f"{'D' * 65}/{'F' * 57}.tap", f"{'D' * 65}/{'F' * 57}.TAP"]
        self.assertEqual(
            materialize_remote_paths(colliding_128, "classic", long_names=True),
            materialize_remote_paths(colliding_128, "classic"),
        )

    def test_send_queue_uses_long_names_only_while_classic_advertises_them(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "My Long Game.tap"
            path.write_bytes(b"G")
            identity = Mock(
                status=ProbeStatus.READY,
                target="classic",
                capabilities=frozenset({"q3", "z1", "z2", "lfn"}),
            )
            for handshake, ok in (
                (frozenset({"q3", "lfn"}), True),
                (frozenset({"q3", "sfn"}), False),
            ):
                with self.subTest(handshake=handshake):
                    with (
                        patch("bridgezx.transfer.probe", return_value=identity),
                        patch(
                            "bridgezx.transfer.materialize_remote_paths",
                            wraps=materialize_remote_paths,
                        ) as materialize,
                        patch("bridgezx.transfer._handshake", return_value=handshake),
                        patch("bridgezx.transfer._connect", return_value=Mock()),
                        patch("bridgezx.transfer._send_all"),
                        patch("bridgezx.transfer._send_file_payload"),
                        patch("bridgezx.transfer._recv_reply", side_effect=("ok", "ok")),
                    ):
                        result = send_queue("192.0.2.1", [path])
                    materialize.assert_called_once_with(
                        ["My Long Game.tap"], "classic", long_names=True
                    )
                    self.assertEqual(result.ok, ok)
                    if not ok:
                        self.assertIn("long names", result.message)

    def test_classic_materializer_keeps_cross_family_used_namespace(self):
        logical = ["root/AB.TAP", "root/AB.tap", "root/AB1.TAP"]
        actual = materialize_remote_paths(logical, "classic")
        self.assertEqual(actual, ["ROOT/AB.TAP", "ROOT/AB1.TAP", "ROOT/AB11.TAP"])


class TestLocalInputs(unittest.TestCase):
    def test_queue_size_capture_stats_each_entry_once(self):
        entries = [Mock(spec=Path), Mock(spec=Path)]
        for index, entry in enumerate(entries, start=1):
            entry.stat.return_value = SimpleNamespace(
                st_mode=stat.S_IFREG | 0o644,
                st_size=index,
            )

        self.assertEqual(_validated_queue_sizes(entries), [1, 2])
        for entry in entries:
            entry.stat.assert_called_once_with()
            entry.is_file.assert_not_called()

class TestHierarchicalPaths(unittest.TestCase):
    def test_gui_planning_keeps_valid_files_when_another_selection_is_missing(self):
        with tempfile.TemporaryDirectory() as td:
            keep = Path(td) / "game.tap"
            keep.write_bytes(b"G")
            missing = Path(td) / "missing.tap"
            for items in ([missing, keep], [keep, missing]):
                with self.subTest(items=items):
                    skipped: list[str] = []
                    self.assertEqual(
                        build_remote_path_map(items, skipped=skipped),
                        [(keep.resolve(), "game.tap")],
                    )
                    self.assertEqual(len(skipped), 1)
                    self.assertIn("missing.tap", skipped[0])
                    self.assertIn("Not found", skipped[0])
            for items, skipped in (([keep, missing], None), ([missing], [])):
                with self.assertRaises(FileNotFoundError):
                    build_remote_path_map(items, skipped=skipped)
            skipped = []
            self.assertEqual(
                build_remote_path_map([missing, Path(td) / "also-missing"], skipped=skipped),
                [],
            )
            self.assertEqual(len(skipped), 2)

    def test_gui_planning_reports_unreadable_directories_and_cli_rejects_them(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve() / "games"  # planning compares resolved paths
            blocked = root / "blocked"
            blocked.mkdir(parents=True)
            keep = root / "game.tap"
            keep.write_bytes(b"G")
            (blocked / "lost.tap").write_bytes(b"L")
            scandir = os.scandir

            def deny_blocked(path):
                if Path(path) == blocked:
                    raise PermissionError(errno.EACCES, "Access denied", str(path))
                return scandir(path)

            with patch("bridgezx.transfer.os.scandir", side_effect=deny_blocked):
                skipped: list[str] = []
                self.assertEqual(
                    build_remote_path_map([root], skipped=skipped),
                    [(keep.resolve(), "games/game.tap")],
                )
                self.assertEqual(len(skipped), 1)
                self.assertIn("blocked", skipped[0])
                self.assertIn("Access denied", skipped[0])
                skipped = []
                self.assertEqual(build_remote_path_map([blocked], skipped=skipped), [])
                self.assertEqual(len(skipped), 1)
                self.assertIn("Access denied", skipped[0])
                with self.assertRaises(PermissionError):
                    build_remote_path_map([root])

    def test_walk_error_does_not_swallow_import_cancellation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cancelled = False

            def cancel_during_scan(path):
                nonlocal cancelled
                cancelled = True
                raise PermissionError(errno.EACCES, "Access denied", str(path))

            with patch("bridgezx.transfer.os.scandir", side_effect=cancel_during_scan):
                with self.assertRaisesRegex(InterruptedError, "Import cancelled"):
                    build_remote_path_map([root], skipped=[], cancel=lambda: cancelled)

    def test_duplicate_local_selections_keep_the_first_remote_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "games"
            root.mkdir()
            game = root / "game.tap"
            game.write_bytes(b"G")
            for skipped in (None, []):
                self.assertEqual(
                    build_remote_path_map([game, game], skipped=skipped),
                    [(game.resolve(), "game.tap")],
                )
                self.assertEqual(
                    build_remote_path_map([game, root], skipped=skipped),
                    [(game.resolve(), "game.tap")],
                )
                self.assertEqual(
                    build_remote_path_map([root, game], skipped=skipped),
                    [(game.resolve(), "games/game.tap")],
                )

    def test_build_remote_path_map_files_and_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            top = root / "game.tap"
            top.write_bytes(b"G")
            src = root / "src"
            nested = src / "lib"
            nested.mkdir(parents=True)
            main = src / "main.bas"
            util = nested / "util.bas"
            main.write_bytes(b"M")
            util.write_bytes(b"U")

            planned = build_remote_path_map([top, src])
            by_local = {path: remote for path, remote in planned}
            self.assertEqual(by_local[top.resolve()], "game.tap")
            self.assertEqual(by_local[main.resolve()], "src/main.bas")
            self.assertEqual(by_local[util.resolve()], "src/lib/util.bas")

    def test_send_destination_prefix_is_materialized_for_both_targets(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "My Game.tap"
            path.write_bytes(b"G")

            for target, expected in (
                ("classic", "GAMES/ARCADE/MY_GAME.TAP"),
                ("next", "Games/Arcade/My Game.tap"),
            ):
                with self.subTest(target=target):
                    with (
                        patch(
                            "bridgezx.transfer.materialize_remote_paths",
                            wraps=materialize_remote_paths,
                        ) as materialize,
                        patch(
                            "bridgezx.transfer._handshake",
                            return_value=frozenset({"q3"}),
                        ),
                        patch("bridgezx.transfer._connect", return_value=Mock()),
                        patch("bridgezx.transfer._send_all"),
                        patch("bridgezx.transfer._send_file_payload"),
                        patch(
                            "bridgezx.transfer._recv_reply",
                            side_effect=("ok", "ok"),
                        ),
                    ):
                        result = send_queue(
                            "192.0.2.1",
                            [path],
                            destination="Games/Arcade",
                            target=target,
                        )

                self.assertTrue(result.ok)
                materialize.assert_called_once_with(
                    ["Games/Arcade/My Game.tap"], target, long_names=False
                )
                self.assertEqual(
                    materialize_remote_paths(
                        ["Games/Arcade/My Game.tap"], target
                    ),
                    [expected],
                )

    def test_send_destination_prefix_keeps_directory_root(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "Bundle"
            folder.mkdir()
            (folder / "game.tap").write_bytes(b"G")
            with patch(
                "bridgezx.transfer.materialize_remote_paths",
                side_effect=ValueError("stop after planning"),
            ) as materialize:
                result = send_queue(
                    "192.0.2.1",
                    [folder],
                    destination="Library",
                    target="next",
                )

            self.assertFalse(result.ok)
            materialize.assert_called_once_with(
                ["Library/Bundle/game.tap"], "next", long_names=False
            )

    def test_send_destination_rejects_absolute_or_overlong_paths(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "game.tap"
            path.write_bytes(b"G")
            for destination in ("/GAMES", "A" * (C.MAX_REL_PATH_LEN + 1)):
                with self.subTest(destination=destination), patch(
                    "bridgezx.transfer.probe"
                ) as probe:
                    result = send_queue(
                        "192.0.2.1",
                        [path],
                        destination=destination,
                    )
                    self.assertFalse(result.ok)
                    self.assertTrue(result.queue_invalid)
                    probe.assert_not_called()

    def test_destination_alias_growth_is_validated_after_target_probe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            paths = [root / "a-.tap", root / "a_.tap"]
            for path in paths:
                path.write_bytes(b"G")
            destination = "ABCDEFGH/" * 13 + "ABC"
            self.assertEqual(len(destination), 120)

            for target in ("classic", "next"):
                with (
                    self.subTest(target=target),
                    patch(
                        "bridgezx.transfer.probe",
                        return_value=ProbeResult(
                            ProbeStatus.READY,
                            "Ready",
                            target=target,
                        ),
                    ) as probe,
                    patch(
                        "bridgezx.transfer._handshake",
                        return_value=frozenset({"q3"}),
                    ),
                    patch(
                        "bridgezx.transfer._connect",
                        return_value=Mock(),
                    ) as connect,
                    patch("bridgezx.transfer._send_all"),
                    patch("bridgezx.transfer._send_file_payload"),
                    patch(
                        "bridgezx.transfer._recv_reply",
                        side_effect=("ok", "ok", "ok"),
                    ),
                ):
                    result = send_queue(
                        "192.0.2.1",
                        paths,
                        destination=destination,
                    )

                probe.assert_called_once()
                if target == "classic":
                    self.assertFalse(result.ok)
                    self.assertTrue(result.queue_invalid)
                    self.assertIn("exceeds 127 bytes", result.message)
                    connect.assert_not_called()
                else:
                    self.assertTrue(result.ok)
                    connect.assert_called_once()

    def test_every_remote_dir_is_contiguous(self):
        # The ZX opens a directory header whenever an entry's directory
        # differs from the previous entry's, so a split directory draws its
        # header twice. Mixing loose files with folders used to split them.
        def dirs(planned):
            return [remote_dir_of(remote) for _local, remote in planned]

        def contiguous(seq):
            seen, prev = set(), object()
            for d in seq:
                if d != prev:
                    if d in seen:
                        return False
                    seen.add(d)
                    prev = d
            return True

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            one = root / "one.tap"
            two = root / "two.tap"
            one.write_bytes(b"1")
            two.write_bytes(b"2")
            game = root / "MyGame"
            (game / "src").mkdir(parents=True)
            (game / "a.asm").write_bytes(b"A")
            (game / "src" / "e.asm").write_bytes(b"E")

            planned = build_remote_path_map([one, game, two])
            self.assertFalse(contiguous(["A", "B", "A"]), "guard sanity")
            self.assertTrue(contiguous(dirs(planned)), dirs(planned))

            # group_by_remote_dir also fixes a queue assembled drop by drop,
            # which is what the GUI hands to send_queue.
            drop_by_drop = [
                ("x", "ONE.TAP"),
                ("y", "MYGAME/A.ASM"),
                ("z", "TWO.TAP"),
                ("w", "MYGAME/SRC/E.ASM"),
            ]
            grouped = group_by_remote_dir(drop_by_drop)
            self.assertTrue(contiguous([remote_dir_of(r) for _l, r in grouped]))
            # Order inside a directory is preserved.
            self.assertEqual(
                [r for _l, r in grouped if remote_dir_of(r) == ""],
                ["ONE.TAP", "TWO.TAP"],
            )

    def test_remote_tree_order_is_files_first_natural_and_deterministic(self):
        scrambled = [
            ("deep10", "Game/Code 10/deep10.tap"),
            ("root10", "root10.tap"),
            ("code10", "Game/Code 10/file10.tap"),
            ("root2", "root2.tap"),
            ("code2", "Game/Code 2/file2.tap"),
            ("game10", "Game/game10.tap"),
            ("game2", "Game/game2.tap"),
            ("deep2", "Game/Code 10/deep2.tap"),
        ]
        expected = [
            "root2.tap",
            "root10.tap",
            "Game/game2.tap",
            "Game/game10.tap",
            "Game/Code 2/file2.tap",
            "Game/Code 10/deep2.tap",
            "Game/Code 10/deep10.tap",
            "Game/Code 10/file10.tap",
        ]
        self.assertEqual([r for _l, r in group_by_remote_dir(scrambled)], expected)
        self.assertEqual(
            group_by_remote_dir(list(reversed(scrambled))),
            group_by_remote_dir(scrambled),
        )

    def test_build_remote_path_map_skips_git_and_overlong(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            root.mkdir()
            keep = root / "ok.tap"
            keep.write_bytes(b"K")
            git_obj = root / ".git" / "objects" / "ab"
            git_obj.mkdir(parents=True)
            (git_obj / "deadbeef").write_bytes(b"G")
            backup = root / ".backup-a-plus-20260624-131545"
            backup.mkdir()
            for index in range(5):
                (backup / f"file{index}.md").write_bytes(b"B")
            # Long components still exceed the common path cap when deep.
            deep = root
            for i in range(16):
                deep = deep / f"lev{i:04d}"
            deep.mkdir(parents=True)
            (deep / "toolong.bas").write_bytes(b"T")
            skipped: list[str] = []
            planned = build_remote_path_map([root], skipped=skipped)
            remotes = {remote for _p, remote in planned}
            self.assertIn("proj/ok.tap", remotes)
            self.assertTrue(all(".git" not in r and "git/" not in r for r in remotes))
            self.assertTrue(any(s == "tooling" for s in skipped))
            self.assertTrue(
                any("exceeds" in s.lower() and "toolong.bas" in s for s in skipped)
            )
            backup_skips = [s for s in skipped if backup.name in s]
            self.assertEqual(len(backup_skips), 1)
            self.assertTrue(backup_skips[0].startswith("Skipped folder "))

    def test_gui_planning_skips_empty_and_hidden_files_but_strict_callers_reject(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "drop"
            root.mkdir()
            keep = root / "game.tap"
            empty = root / "PARTY VERSION - NOT FOR RELEASE!"
            hidden = root / ".DS_Store"
            keep.write_bytes(b"K")
            empty.write_bytes(b"")
            hidden.write_bytes(b"metadata")

            skipped: list[str] = []
            planned = build_remote_path_map([root], skipped=skipped)

            self.assertEqual(
                [(path.name, remote) for path, remote in planned],
                [("game.tap", "drop/game.tap")],
            )
            self.assertTrue(
                any(
                    empty.name in reason and "empty or unavailable" in reason
                    for reason in skipped
                )
            )
            self.assertTrue(any(hidden.name in reason for reason in skipped))

            with self.assertRaisesRegex(ValueError, "empty or unavailable"):
                build_remote_path_map([empty])

            only_skipped: list[str] = []
            self.assertEqual(
                build_remote_path_map([empty, hidden], skipped=only_skipped),
                [],
            )
            self.assertEqual(len(only_skipped), 2)

            empty_folder = Path(td) / "empty-folder"
            empty_folder.mkdir()
            with self.assertRaisesRegex(ValueError, "No transferable files"):
                build_remote_path_map([empty_folder], skipped=[])

    def test_send_queue_rejects_overlong_child_before_network(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            root.mkdir()
            (root / "ok.tap").write_bytes(b"K")
            deep = root
            for i in range(16):
                deep = deep / f"lev{i:04d}"
            deep.mkdir(parents=True)
            (deep / "toolong.bas").write_bytes(b"T")

            with (
                patch("bridgezx.transfer._handshake") as handshake,
                patch("bridgezx.transfer._connect") as connect,
            ):
                result = send_queue("192.0.2.1", [root], target="classic")

            self.assertFalse(result.ok)
            self.assertIn("toolong.bas", result.message)
            self.assertIn("exceeds", result.message.lower())
            handshake.assert_not_called()
            connect.assert_not_called()

    def test_same_local_dir_keeps_one_remote_dir(self):
        entries = [
            ("/a/game/main.tap", ["game", "main.tap"]),
            ("/b/demo/main.tap", ["demo", "main.tap"]),
            ("/a/game/other.tap", ["game", "other.tap"]),
        ]
        names = resolve_remote_path_collisions(entries)
        self.assertEqual(names["/a/game/main.tap"], "game/main.tap")
        self.assertEqual(names["/b/demo/main.tap"], "demo/main.tap")
        self.assertEqual(names["/a/game/other.tap"], "game/other.tap")

    def test_two_local_folders_with_same_name_do_not_merge(self):
        # Distinct projects with an exact remote collision get one suffix.
        entries = [
            ("/a/MyGame/x.tap", ["MyGame", "x.tap"]),
            ("/b/MyGame/y.tap", ["MyGame", "y.tap"]),
        ]
        names = resolve_remote_path_collisions(entries)
        self.assertEqual(names["/a/MyGame/x.tap"], "MyGame/x.tap")
        self.assertEqual(names["/b/MyGame/y.tap"], "MyGame1/y.tap")

    def test_nested_dirs_disambiguate_per_remote_parent(self):
        # DATA under two different roots keeps its name: different parents.
        entries = [
            ("/a/game/data/l.bin", ["game", "data", "l.bin"]),
            ("/b/demo/data/l.bin", ["demo", "data", "l.bin"]),
        ]
        names = resolve_remote_path_collisions(entries)
        self.assertEqual(names["/a/game/data/l.bin"], "game/data/l.bin")
        self.assertEqual(names["/b/demo/data/l.bin"], "demo/data/l.bin")

    def test_same_leaf_in_same_dir_still_suffixes_the_leaf(self):
        entries = [
            ("/a/game/source-a", ["game", "main.tap"]),
            ("/a/game/source-b", ["game", "main.tap"]),
        ]
        names = resolve_remote_path_collisions(entries)
        self.assertEqual(names["/a/game/source-a"], "game/main.tap")
        self.assertEqual(names["/a/game/source-b"], "game/main1.tap")

    def test_long_names_keep_case_spaces_and_old_83_prefixes(self):
        entries = [
            ("/a/Long Game Name.tap", ["Long Game Name.tap"]),
            ("/a/Long Game Notes.tap", ["Long Game Notes.tap"]),
        ]
        names = resolve_remote_path_collisions(entries)
        self.assertEqual(names[entries[0][0]], "Long Game Name.tap")
        self.assertEqual(names[entries[1][0]], "Long Game Notes.tap")
        self.assertNotEqual(names[entries[0][0]], names[entries[1][0]])

    def test_remote_path_validation_and_brzx_leaf(self):
        validate_remote_path("SRC/MAIN.BAS")
        with self.assertRaisesRegex(ValueError, "exceeds"):
            validate_remote_path("A" * (C.MAX_REL_PATH_LEN + 1))
        with self.assertRaisesRegex(ValueError, "Empty"):
            validate_remote_path("SRC//MAIN.BAS")
        with self.assertRaisesRegex(ValueError, "Empty"):
            validate_remote_path("SRC/   /MAIN.BAS")
        with self.assertRaisesRegex(ValueError, "Invalid"):
            validate_remote_path("SRC/.hidden")
        with self.assertRaisesRegex(ValueError, "ASCII"):
            validate_remote_path("Juegos/Málaga.tap")
        with self.assertRaisesRegex(ValueError, "Absolute or dotted"):
            validate_remote_path("/MAIN.TAP")
        self.assertTrue(is_brzx_autoupdate_name("BRZX"))
        self.assertFalse(is_brzx_autoupdate_name("SRC/BRZX"))
        self.assertFalse(is_brzx_autoupdate_name("BRZX.BIN"))
        with tempfile.TemporaryDirectory() as td:
            other = Path(td) / "a.tap"
            other.write_bytes(b"A")
            # Hierarchical BRZX must not force multi-file autoupdate rules.
            validate_transfer_plan([other], {str(other): "SRC/BRZX"})

    def test_leaf_of_remote_path(self):
        self.assertEqual(leaf_of("GAME.TAP"), "GAME.TAP")
        self.assertEqual(leaf_of("SRC/MAIN.BAS"), "MAIN.BAS")
        self.assertEqual(leaf_of("A/B/C.BIN"), "C.BIN")
        self.assertEqual(leaf_of(""), "")

    def test_brxq_manifest_always_version_3(self):
        """Flat and hierarchical queues both use the self-contained v3 body."""
        self.assertEqual(QUEUE_MANIFEST_VERSION, 3)
        flat = build_queue_manifest_payload(["GAME.TAP", "DEMO.BAS"], 10, sizes=[4, 6])
        self.assertEqual(flat[4], QUEUE_MANIFEST_VERSION)
        self.assertEqual(flat[5], 2)
        # Entry 1 name GAME.TAP at offset 40+8=48 after name_len byte at 47.
        self.assertEqual(flat[47], 8)
        self.assertEqual(flat[48:56], b"GAME.TAP")

        hier = build_queue_manifest_payload(
            ["GAME.TAP", "SRC/MAIN.BAS"], 10, sizes=[4, 6]
        )
        self.assertEqual(hier[4], QUEUE_MANIFEST_VERSION)
        # First entry still leaf
        self.assertEqual(hier[47], 8)
        self.assertEqual(hier[48:56], b"GAME.TAP")
        # Second entry: index(1)+size(6)+name_len(1)+name
        off = 40 + (1 + 6 + 1 + 8)  # header + entry1 GAME.TAP
        self.assertEqual(hier[off], 2)  # index 2
        name_len = hier[off + 7]
        self.assertEqual(name_len, len(b"SRC/MAIN.BAS"))
        self.assertEqual(hier[off + 8 : off + 8 + name_len], b"SRC/MAIN.BAS")
        # Never silent-flatten hierarchical path in encode
        self.assertEqual(encode_brxq_name("SRC/MAIN.BAS"), b"SRC/MAIN.BAS")

    def test_brxq_path_and_manifest_boundaries(self):
        path127 = "AAAAAAAA/" * 13 + "BBBBBB.TAP"
        path128 = "AAAAAAAA/" * 13 + "BBBBBBB.TAP"
        self.assertEqual(len(path127), 127)
        self.assertEqual(encode_brxq_name(path127), path127.encode("ascii"))
        with self.assertRaisesRegex(ValueError, "127"):
            encode_brxq_name(path128)

        exact = ["A" * 33] * 98 + ["B" * 30]
        self.assertEqual(
            len(build_queue_manifest_payload(exact, 99, sizes=[1] * 99)),
            C.QUEUE_BUF_BYTES,
        )
        self.assertEqual(queue_manifest_payload_size(exact), C.QUEUE_BUF_BYTES)
        exact_unique = [f"{index:02d}" + "A" * 31 for index in range(98)] + [
            "B" * 30
        ]
        self.assertEqual(
            queue_manifest_payload_size(
                materialize_remote_paths(exact_unique, "next")
            ),
            C.QUEUE_BUF_BYTES,
        )
        with self.assertRaisesRegex(ValueError, "4097"):
            build_queue_manifest_payload(
                ["A" * 33] * 98 + ["B" * 31], 99, sizes=[1] * 99
            )

    def test_queue_partition_is_greedy_minimal_and_ordered(self):
        exact = ["A" * 33] * 98 + ["B" * 30]
        self.assertEqual(_partition_queue(exact), [(0, 99)])

        over = ["A" * 33] * 98 + ["B" * 31]
        self.assertEqual(_partition_queue(over), [(0, 98), (98, 99)])

        long_names = ["A" * 127] * 61
        self.assertEqual(
            _partition_queue(long_names),
            [(0, 30), (30, 60), (60, 61)],
        )

        self.assertEqual(
            _partition_queue([f"FILE{index:03d}.TAP" for index in range(100)]),
            [(0, 99), (99, 100)],
        )
        self.assertEqual(
            _partition_queue([f"FILE{index:03d}.TAP" for index in range(198)]),
            [(0, 99), (99, 198)],
        )
        self.assertEqual(
            _partition_queue([f"FILE{index:03d}.TAP" for index in range(199)]),
            [(0, 99), (99, 198), (198, 199)],
        )

    def test_manifest_wire_limit_is_independent_from_logical_queue_limit(self):
        names = [f"FILE{index:03d}.TAP" for index in range(100)]
        with self.assertRaisesRegex(ValueError, "1..99"):
            build_queue_manifest_payload(names, 100, sizes=[1] * 100)
        with self.assertRaisesRegex(ValueError, "1..99"):
            build_queue_manifest_header(b"x", 100)
        with self.assertRaisesRegex(ValueError, "1..99"):
            queue_manifest_payload_size(names)

    def test_global_collision_materialization_crosses_wire_frontier_once(self):
        logical = [f"COLLIDE{chr(0xE000 + index)}.tap" for index in range(100)]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = []
            for index in range(100):
                path = root / f"file{index:03d}.tap"
                path.write_bytes(b"X")
                files.append(path)

            def complete_payload(
                _sock, _path, *, expected_size, on_chunk, **_kwargs
            ):
                on_chunk(expected_size)

            for target in ("classic", "next"):
                with self.subTest(target=target):
                    with (
                        patch(
                            "bridgezx.transfer.materialize_remote_paths",
                            wraps=materialize_remote_paths,
                        ) as materialize,
                        patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                        patch("bridgezx.transfer._connect", return_value=Mock()),
                        patch("bridgezx.transfer._send_all"),
                        patch(
                            "bridgezx.transfer._send_file_payload",
                            side_effect=complete_payload,
                        ),
                        patch(
                            "bridgezx.transfer._recv_reply",
                            side_effect=["ok"] * 102,
                        ),
                    ):
                        result = send_queue(
                            "192.0.2.1",
                            files,
                            remote_names=logical,
                            target=target,
                        )

                    actual = materialize_remote_paths(logical, target)
                    self.assertTrue(result.ok)
                    self.assertEqual(materialize.call_count, 1)
                    self.assertEqual(len({name.casefold() for name in actual}), 100)
                    self.assertEqual(
                        _partition_queue(actual), [(0, 99), (99, 100)]
                    )

    def test_oversize_queue_keeps_all_files_and_uses_fresh_sessions(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = []
            remotes = []
            for index in range(31):
                path = root / f"f{index:02d}.tap"
                path.write_bytes(b"X")
                files.append(path)
                remotes.append(f"{index:02d}" + "A" * 125)
            sockets = [Mock(), Mock()]
            replies = ["ok"] * 33  # two setup ACKs plus 31 file ACKs

            def complete(_sock, _path, *, expected_size, on_chunk, **_kwargs):
                on_chunk(expected_size)

            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})) as handshake,
                patch("bridgezx.transfer._connect", side_effect=sockets) as connect,
                patch("bridgezx.transfer._send_all") as send_all,
                patch("bridgezx.transfer._send_file_payload", side_effect=complete),
                patch("bridgezx.transfer._recv_reply", side_effect=replies),
            ):
                result = send_queue(
                    "192.0.2.1",
                    files,
                    remote_names=remotes,
                    target="next",
                )

            self.assertTrue(result.ok)
            self.assertEqual(result.files_sent, 31)
            self.assertEqual(result.bytes_sent, 31)
            self.assertEqual(handshake.call_count, 2)
            self.assertEqual(connect.call_count, 2)
            self.assertTrue(all(sock.close.called for sock in sockets))
            sent_frames = [item.args[1] for item in send_all.call_args_list]
            self.assertEqual((sent_frames[0][12], sent_frames[0][13]), (0, 30))
            self.assertEqual((sent_frames[1][12], sent_frames[1][13]), (1, 30))
            self.assertEqual((sent_frames[30][12], sent_frames[30][13]), (30, 30))
            self.assertEqual((sent_frames[31][12], sent_frames[31][13]), (0, 1))
            self.assertEqual((sent_frames[32][12], sent_frames[32][13]), (1, 1))

    def test_100_file_queue_repeats_op_id_and_global_offsets_across_sessions(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = []
            remotes = []
            for index in range(100):
                path = root / f"f{index:03d}.tap"
                path.write_bytes(b"X")
                files.append(path)
                remotes.append(f"FILE{index:03d}.TAP")
            sockets = [Mock(), Mock()]

            def complete(_sock, _path, *, expected_size, on_chunk, **_kwargs):
                on_chunk(expected_size)

            with (
                patch("bridgezx.transfer.secrets.randbits", side_effect=[0, 0x102030405060708]),
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})) as handshake,
                patch("bridgezx.transfer._connect", side_effect=sockets) as connect,
                patch("bridgezx.transfer._send_all") as send_all,
                patch("bridgezx.transfer._send_file_payload", side_effect=complete),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 102),
            ):
                result = send_queue(
                    "192.0.2.1", files, remote_names=remotes, target="next"
                )

            self.assertTrue(result.ok)
            self.assertEqual(result.files_sent, 100)
            self.assertEqual(handshake.call_count, 2)
            self.assertEqual(connect.call_count, 2)
            manifests = [
                call_args.args[1]
                for call_args in send_all.call_args_list
                if call_args.args[1][12] == 0
            ]
            self.assertEqual(len(manifests), 2)
            bodies = [frame[23:] for frame in manifests]
            self.assertEqual(struct.unpack_from("<Q", bodies[0], 18)[0], 0x102030405060708)
            self.assertEqual(struct.unpack_from("<Q", bodies[1], 18)[0], 0x102030405060708)
            self.assertEqual((bodies[0][5], bodies[1][5]), (99, 1))
            self.assertEqual(struct.unpack_from("<HHH", bodies[0], 26), (100, 0, 1))
            self.assertEqual(struct.unpack_from("<HHH", bodies[1], 26), (100, 99, 2))
            self.assertEqual(struct.unpack_from("<H", bodies[0], 32)[0], 2)
            self.assertEqual(struct.unpack_from("<H", bodies[1], 32)[0], 2)

    def test_interbatch_acquisition_retries_before_manifest_bytes_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = []
            remotes = []
            for index in range(100):
                path = root / f"f{index:03d}.tap"
                path.write_bytes(b"X")
                files.append(path)
                remotes.append(f"FILE{index:03d}.TAP")
            sockets = [Mock(), Mock()]
            handshake_results = [frozenset({"q3"}), TimeoutError("acquire"), frozenset({"q3"})]
            sent_manifests = 0

            def complete(_sock, _path, *, expected_size, on_chunk, **_kwargs):
                on_chunk(expected_size)

            with (
                patch("bridgezx.transfer._handshake", side_effect=handshake_results) as handshake,
                patch("bridgezx.transfer._connect", side_effect=sockets) as connect,
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload", side_effect=complete),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 102),
                patch("bridgezx.transfer.time.sleep"),
            ):
                result = send_queue(
                    "192.0.2.1", files, remote_names=remotes, target="next"
                )

            self.assertTrue(result.ok)
            self.assertEqual(handshake.call_count, 3)
            self.assertEqual(connect.call_count, 2)

    def test_interbatch_failure_after_manifest_byte_is_not_retried(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = []
            remotes = []
            for index in range(100):
                path = root / f"f{index:03d}.tap"
                path.write_bytes(b"X")
                files.append(path)
                remotes.append(f"FILE{index:03d}.TAP")
            sockets = [Mock(), Mock()]
            manifests = []

            def complete(_sock, _path, *, expected_size, on_chunk, **_kwargs):
                on_chunk(expected_size)

            def send_frame(_sock, frame, **_kwargs):
                if frame[12] == 0:
                    manifests.append(frame)
                    if len(manifests) == 2:
                        raise OSError("manifest send failed")

            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})) as handshake,
                patch("bridgezx.transfer._connect", side_effect=sockets) as connect,
                patch("bridgezx.transfer._send_all", side_effect=send_frame),
                patch("bridgezx.transfer._send_file_payload", side_effect=complete),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 100),
            ):
                result = send_queue(
                    "192.0.2.1", files, remote_names=remotes, target="next"
                )

            self.assertFalse(result.ok)
            self.assertEqual(len(manifests), 2)
            self.assertEqual(handshake.call_count, 2)
            self.assertEqual(connect.call_count, 2)

    def test_all_batch_bodies_are_validated_before_any_crc(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = []
            remotes = []
            for index in range(31):
                path = root / f"f{index:02d}.tap"
                path.write_bytes(b"X")
                files.append(path)
                remotes.append(f"{index:02d}" + "A" * 125)
            events: list[str] = []

            def body(*args, **kwargs):
                events.append("body")
                return build_queue_manifest_payload(*args, **kwargs)

            def frame(*args, **kwargs):
                events.append("crc")
                return build_file_frame(*args, **kwargs)

            with (
                patch("bridgezx.transfer.build_queue_manifest_payload", side_effect=body),
                patch("bridgezx.transfer.build_file_frame", side_effect=frame),
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", return_value=Mock()),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=lambda _sock, _path, *, expected_size, on_chunk, **_kw: on_chunk(expected_size),
                ),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 33),
            ):
                result = send_queue(
                    "192.0.2.1",
                    files,
                    remote_names=remotes,
                    target="next",
                )

            self.assertTrue(result.queue_invalid is False)
            self.assertEqual(events[:2], ["body", "body"])
            self.assertEqual(events.count("body"), 2)
            self.assertEqual(events.count("crc"), 31)

    def test_known_target_skips_probe_and_rejects_expected_mismatch_before_planning(self):
        with (
            patch("bridgezx.transfer.probe") as identity,
            patch("bridgezx.transfer._handshake") as handshake,
            patch("bridgezx.transfer._connect") as connect,
        ):
            result = send_queue(
                "192.0.2.1",
                [],
                target="classic",
                expected_target="next",
            )
        self.assertFalse(result.ok)
        self.assertIn("target mismatch", result.message.lower())
        identity.assert_not_called()
        handshake.assert_not_called()
        connect.assert_not_called()

    def test_lain_leaf_and_brxq_path_preserve_exact_long_name(self):
        """LAIN FN is the exact leaf; BRXQ carries the exact full path."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "src"
            src.mkdir()
            main = src / "main.bas"
            main.write_bytes(b"MAINDATA")
            planned = build_remote_path_map([src])
            self.assertEqual(len(planned), 1)
            local, remote = planned[0]
            self.assertEqual(remote, "src/main.bas")
            self.assertEqual(leaf_of(remote), "main.bas")

            body = build_queue_manifest_payload([remote], 8, sizes=[8])
            self.assertEqual(body[4], QUEUE_MANIFEST_VERSION)
            self.assertEqual(body[47], len(b"src/main.bas"))
            self.assertEqual(body[48 : 48 + 12], b"src/main.bas")

            fhdr, plen, _crc = build_file_frame(
                local,
                spectrum_name=leaf_of(remote),
                index=1,
                total=1,
            )
            self.assertEqual(plen, 8)
            nlen = fhdr[14]
            self.assertEqual(nlen, len(b"MAIN.BAS"))
            self.assertEqual(fhdr[15 : 15 + nlen], b"main.bas")
            self.assertNotIn(b"/", fhdr[15 : 15 + nlen])
            self.assertLessEqual(nlen, 12)


def _make_v2_payload(
    signature: bytes = b"BRX2",
    size: int = 64,
    *,
    declared: int | None = None,
    opcode: int = 0xC3,
    entry: int | None = None,
    loader: bytes | None = None,
    sec_crc_override: int | None = None,
) -> bytes:
    header_size = C.BRZX_PAYLOAD_HEADER_BYTES + C.BRZX_SECTION_ENTRY_BYTES
    core_len = max(1, size - header_size)
    core = bytes(core_len)
    if loader is not None:
        bld = b"BLD1" + struct.pack("<HH", len(loader), crc16_ccitt_bytes(loader)) + bytes(8)
    else:
        bld = bytes(16)
    entry_addr = C.BRZX_PAYLOAD_CORE_ADDRESS if entry is None else entry
    declared_len = (size if declared is None else declared) & 0xFFFF
    crc_val = crc16_ccitt_bytes(core) if sec_crc_override is None else sec_crc_override
    sec_raw = min(core_len, 0x5600)
    header = (
        bytes((opcode,))
        + entry_addr.to_bytes(2, "little")
        + signature
        + declared_len.to_bytes(2, "little")
        + bld
        + bytes((1, 0))
        + struct.pack(
            "<BBHHHHH",
            0,
            0x02,
            header_size,
            sec_raw,
            C.BRZX_PAYLOAD_CORE_ADDRESS,
            sec_raw,
            crc16_ccitt_bytes(core[:sec_raw]) if sec_crc_override is None else sec_crc_override,
        )
    )
    out = bytearray(header + core)
    return bytes(out[:size])


def _paired_payload(signature, loader):
    return _make_v2_payload(signature, size=64, loader=loader)


class TestConfigAndCli(unittest.TestCase):
    def test_loading_missing_preferences_does_not_create_directories(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": str(Path(td) / "missing")}),
        ):
            self.assertEqual(load_config()["ip_history"], [])
            self.assertFalse((Path(td) / "missing").exists())
        with patch("bridgezx.config.config_path", side_effect=RuntimeError("no home")):
            self.assertEqual(load_config()["ip_history"], [])

    def test_empty_directory_preferences_are_ignored_before_expanduser(self):
        with (
            patch("bridgezx.config.load_config") as load,
            patch("bridgezx.config.save_config") as save,
        ):
            for value in ("", "   "):
                remember_browse_dir(value)
                remember_receive_dir(value)
        load.assert_not_called()
        save.assert_not_called()

    def test_loading_unreadable_or_invalid_utf8_preferences_uses_defaults(self):
        expected = {
            "ip_history": [], "last_ip": "",
            "last_browse_dir": "", "last_receive_dir": "",
        }
        with patch("bridgezx.config.config_path", side_effect=PermissionError("denied")):
            self.assertEqual(load_config(), expected)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            path.write_bytes(b"\xff")
            with patch("bridgezx.config.config_path", return_value=path):
                self.assertEqual(load_config(), expected)
            with (
                patch("bridgezx.config.config_path", return_value=path),
                patch.object(Path, "read_text", side_effect=PermissionError("denied")),
            ):
                self.assertEqual(load_config(), expected)

    def test_loading_mistyped_preferences_keeps_unknown_keys(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": td}),
        ):
            for history in (7, "192.0.2.1", {}, None, [7, "192.0.2.1"]):
                with self.subTest(history=history):
                    save_config({
                        "ip_history": history, "last_ip": 7,
                        "last_browse_dir": [], "last_receive_dir": False,
                        "custom": {"enabled": True},
                    })
                    cfg = load_config()
                    self.assertEqual(cfg["ip_history"], [])
                    for key in ("last_ip", "last_browse_dir", "last_receive_dir"):
                        self.assertEqual(cfg[key], "")
                    self.assertEqual(cfg["custom"], {"enabled": True})

    def test_remembering_preferences_logs_write_failure_without_raising(self):
        for remember, value in (
            (remember_ip, "192.0.2.1"),
            (remember_browse_dir, "/send"),
            (remember_receive_dir, "/receive"),
        ):
            with (
                self.subTest(remember=remember.__name__),
                patch("bridgezx.config.load_config", return_value={"ip_history": []}),
                patch("bridgezx.config.save_config", side_effect=OSError("read-only")),
                self.assertLogs("bridgezx.config", level="WARNING") as logged,
            ):
                remember(value)
            self.assertIn("read-only", logged.output[0])

    def test_send_destination_parser_and_help(self):
        parser = _build_parser()
        args = parser.parse_args(
            [
                "send",
                "192.0.2.1",
                "game.tap",
                "--destination",
                "GAMES/ARCADE",
            ]
        )
        self.assertEqual(args.destination, "GAMES/ARCADE")

        with patch("sys.stdout", new_callable=io.StringIO) as output:
            with self.assertRaises(SystemExit):
                parser.parse_args(["send", "--help"])
        self.assertIn("--destination REMOTE_PATH", output.getvalue())

    def test_update_target_parser_defaults_choices_and_help(self):
        parser = _build_parser()
        self.assertEqual(parser.parse_args(["update", "192.0.2.1"]).target, "classic")
        self.assertEqual(
            parser.parse_args(["update", "192.0.2.1", "--target", "next"]).target,
            "next",
        )
        with self.assertRaises(SystemExit):
            parser.parse_args(["update", "192.0.2.1", "--target", "invalid"])

        with patch("sys.stdout", new_callable=io.StringIO) as output:
            with self.assertRaises(SystemExit):
                parser.parse_args(["update", "--help"])
        help_text = output.getvalue()
        self.assertIn("--target {classic,next}", help_text)
        self.assertIn("server/build/brzx.bin", help_text)
        self.assertIn("server/build/next/brzxn.bin", help_text)

    def test_update_selects_local_pair_and_preserves_explicit_payload_only_modes(self):
        for target, folder, stem, signature in (
            ("classic", "server/build", "brzx", b"BRX2"),
            ("next", "server/build/next", "brzxn", b"BRN2"),
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                build = root / folder
                build.mkdir(parents=True)
                loader = bytearray(32 if target == "classic" else 0x2100)
                if target == "next":
                    loader[12:14], loader[0x2000:0x2004] = b"TM", b"BRL2"
                boot = build / stem
                boot.write_bytes(loader)
                payload = _paired_payload(signature, loader)
                paired = payload[:17] + b"0123abcd" + payload[25:]
                image = build / (stem + ".bin")
                image.write_bytes(payload)
                wire_loader = ("BRZXN.LDR" if target == "next" else "BRZX.LDR", loader)
                for source, explicit_loader, only_bin, expected in (
                    (None, None, False, [wire_loader, ("BRZX", paired)]),
                    (str(image), str(boot), False, [wire_loader, ("BRZX", paired)]),
                    (str(image), None, False, [("BRZX", payload)]),
                    (None, None, True, [("BRZX", payload)]),
                ):
                    with self.subTest(source=source, payload_only=only_bin):
                        sent = []

                        def send(
                            ip, paths, *, remote_names, port, expected_target, **kw
                        ):
                            self.assertEqual(
                                (ip, port, expected_target), ("192.0.2.1", 7000, target)
                            )
                            sent.append((remote_names[0], paths[0].read_bytes()))
                            return TransferResult(True, "OK")

                        with (
                            patch.object(
                                cli, "__file__", str(root / "client/bridgezx/cli.py")
                            ),
                            patch.object(cli, "send_queue", side_effect=send),
                            patch("bridgezx.transfer.secrets.token_hex", return_value="0123abcd"),
                            patch(
                                "bridgezx.transfer.wait_until_ready",
                                return_value=ProbeResult(
                                    ProbeStatus.READY,
                                    "Ready",
                                    target=target,
                                    version="1.2.1",
                                    capabilities=frozenset({"q3", "pair0123abcd"}),
                                ),
                            ) as probe,
                            patch.object(cli, "remember_ip"),
                            patch.object(cli, "default_progress_printer"),
                            patch("builtins.print"),
                        ):
                            self.assertEqual(
                                cli.cmd_update(
                                    "192.0.2.1",
                                    source,
                                    7000,
                                    target=target,
                                    loader=explicit_loader,
                                    payload_only=only_bin,
                                ),
                                0,
                            )
                        self.assertEqual(sent, expected)
                        self.assertEqual(image.read_bytes(), payload)
                        self.assertEqual(probe.call_args.kwargs["initial_delay_ms"], C.UPDATE_SETTLE_S * 1000)

    def test_cmd_update_rejects_a_loader_for_the_other_target(self):
        with tempfile.TemporaryDirectory() as td:
            image, loader = Path(td) / "brzx.bin", Path(td) / "brzxn"
            image.write_bytes(_make_v2_payload(b"BRX2"))
            loader.write_bytes(bytes(0x2100))
            with patch.object(cli, "send_queue") as send, patch("builtins.print"):
                self.assertEqual(
                    cli.cmd_update("192.0.2.1", str(image), 7000, loader=str(loader)), 2
                )
            send.assert_not_called()

    def test_save_config_replaces_atomically_and_cleans_temporary(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": td}),
        ):
            save_config({"last_ip": "192.0.2.9", "ip_history": []})
            path = Path(td) / "bridgezx" / "config.json"
            self.assertEqual(load_config()["last_ip"], "192.0.2.9")
            self.assertFalse(
                any(item.name.endswith(".tmp") for item in path.parent.iterdir())
            )

    def test_save_config_failure_preserves_old_file_and_cleans_temporary(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": td}),
        ):
            path = Path(td) / "bridgezx" / "config.json"
            path.parent.mkdir(parents=True)
            path.write_text('{"last_ip": "old"}\n', encoding="utf-8")
            with patch("bridgezx.config.os.replace", side_effect=OSError("replace")):
                with self.assertRaisesRegex(OSError, "replace"):
                    save_config({"last_ip": "new", "ip_history": []})
            self.assertEqual(path.read_text(encoding="utf-8"), '{"last_ip": "old"}\n')
            self.assertFalse(
                any(item.name.endswith(".tmp") for item in path.parent.iterdir())
            )

    def test_remember_ip_deduplicates_caps_history_and_updates_last_ip(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": td}),
        ):
            for final_octet in range(1, 7):
                remember_ip(f"192.0.2.{final_octet}")
            remember_ip(" 192.0.2.4 ")
            cfg = load_config()

        self.assertEqual(
            cfg["ip_history"],
            ["192.0.2.4", "192.0.2.6", "192.0.2.5", "192.0.2.3", "192.0.2.2"],
        )
        self.assertEqual(cfg["last_ip"], "192.0.2.4")

    def test_config_defaults_and_remembers_last_browse_directory(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": td}),
        ):
            self.assertEqual(load_config()["last_browse_dir"], "")
            selected = Path(td) / "selected"
            remember_browse_dir(selected)
            cfg = load_config()

        self.assertEqual(cfg["last_browse_dir"], str(selected))

    def test_receive_directory_is_separate_and_preserves_unknown_config(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.dict("os.environ", {"XDG_CONFIG_HOME": td}),
        ):
            save_config({"custom": True, "last_browse_dir": "/send"})
            selected = Path(td) / "received"
            remember_receive_dir(selected)
            cfg = load_config()

        self.assertEqual(cfg["last_receive_dir"], str(selected))
        self.assertEqual(cfg["last_browse_dir"], "/send")
        self.assertTrue(cfg["custom"])

    def test_ip_from_history_prefers_last_then_first_and_rejects_empty(self):
        cases = (
            ({"last_ip": " 192.0.2.1 ", "ip_history": ["192.0.2.2"]}, "192.0.2.1"),
            ({"last_ip": "", "ip_history": [" 192.0.2.2 "]}, "192.0.2.2"),
        )
        for cfg, expected in cases:
            with (
                self.subTest(cfg=cfg),
                patch.object(cli, "load_config", return_value=cfg),
            ):
                self.assertEqual(cli._ip_from_history(), expected)
        with (
            patch.object(cli, "load_config", return_value={}),
            self.assertRaisesRegex(SystemExit, "No IP given"),
        ):
            cli._ip_from_history()

    def test_split_send_args_sources_ip_and_rejects_missing_paths(self):
        self.assertEqual(
            cli._split_send_args(["a.tap"], " 192.0.2.1 "),
            ("192.0.2.1", ["a.tap"]),
        )
        self.assertEqual(
            cli._split_send_args(["192.0.2.2", "a.tap"], None),
            ("192.0.2.2", ["a.tap"]),
        )
        with patch.object(cli, "_ip_from_history", return_value="192.0.2.3"):
            self.assertEqual(
                cli._split_send_args(["a.tap"], None),
                ("192.0.2.3", ["a.tap"]),
            )
        with self.assertRaisesRegex(SystemExit, "No files specified"):
            cli._split_send_args([], None)
        with self.assertRaisesRegex(SystemExit, "after IP"):
            cli._split_send_args(["192.0.2.1"], None)

    def test_cmd_probe_exit_branches(self):
        for status, ip, expected in (
            (ProbeStatus.READY, None, 0),
            (ProbeStatus.INVALID_IP, "192.0.2.1", 2),
            (ProbeStatus.NOT_RUNNING, "192.0.2.1", 1),
        ):
            with (
                self.subTest(status=status),
                patch.object(
                    cli, "_ip_from_history", return_value="192.0.2.1"
                ) as history,
                patch.object(
                    cli, "probe", return_value=ProbeResult(status, "result")
                ) as probe_call,
                patch.object(cli, "remember_ip") as remember,
                patch("builtins.print"),
            ):
                self.assertEqual(cli.cmd_probe(ip, 7000), expected)
            probe_call.assert_called_once_with("192.0.2.1", port=7000)
            if ip is None:
                history.assert_called_once_with()
            else:
                history.assert_not_called()
            if status is ProbeStatus.READY:
                remember.assert_called_once_with("192.0.2.1")
            else:
                remember.assert_not_called()

    def test_cmd_probe_ctrl_c_returns_130_without_traceback(self):
        with (
            patch.object(cli, "probe", side_effect=KeyboardInterrupt),
            patch("sys.stderr", new_callable=io.StringIO) as error,
        ):
            self.assertEqual(cli.cmd_probe("192.0.2.1", 7000), 130)
        self.assertIn("interrupted", error.getvalue())

    def test_cmd_gui_reports_missing_pyside_cleanly(self):
        real_import = __import__

        def missing_gui(name, *args, **kwargs):
            if name == "PySide6" or name.startswith("PySide6."):
                raise ModuleNotFoundError("PySide6 missing", name="PySide6")
            return real_import(name, *args, **kwargs)

        # The GUI test module may already have imported the Qt module during
        # unittest discovery; remove only these cache entries for this import
        # boundary test and restore them immediately afterwards.
        names = [
            name
            for name in tuple(sys.modules)
            if name == "bridgezx.gui.app" or name == "PySide6" or name.startswith("PySide6.")
        ]
        saved = {name: sys.modules.pop(name) for name in names}
        try:
            with (
                patch("builtins.__import__", side_effect=missing_gui),
                patch("sys.stderr", new_callable=io.StringIO) as error,
            ):
                self.assertEqual(cli.cmd_gui(), 2)
        finally:
            sys.modules.update(saved)
        self.assertIn("PySide6", error.getvalue())

    def test_cmd_update_rejects_wrong_explicit_target_before_send(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "next.bin"
            source.write_bytes(_make_v2_payload(b"BRN2"))
            with (
                patch.object(cli, "send_queue") as send,
                patch("sys.stderr", new_callable=io.StringIO) as error,
            ):
                self.assertEqual(
                    cli.cmd_update(
                        "192.0.2.1", str(source), 7000, target="classic"
                    ),
                    2,
                )
            send.assert_not_called()
            self.assertIn("requires BRX2", error.getvalue())

    def test_cmd_history_empty_and_marked_last(self):
        with (
            patch.object(cli, "load_config", return_value={}),
            patch("builtins.print") as output,
        ):
            self.assertEqual(cli.cmd_history(), 0)
        output.assert_called_once_with("(empty)")

        with (
            patch.object(
                cli,
                "load_config",
                return_value={
                    "ip_history": ["192.0.2.1", "192.0.2.2"],
                    "last_ip": "192.0.2.2",
                },
            ),
            patch("builtins.print") as output,
        ):
            self.assertEqual(cli.cmd_history(), 0)
        self.assertEqual(
            output.call_args_list,
            [call("192.0.2.1"), call("192.0.2.2 *")],
        )


class TestProtocol(unittest.TestCase):
    def setUp(self):
        self._handshake_patcher = patch(
            "bridgezx.transfer._handshake", return_value=frozenset({"q3"})
        )
        self._handshake_patcher.start()
        self.addCleanup(self._handshake_patcher.stop)

    def test_handshake(self):
        pkt = lain_handshake_packet()
        self.assertEqual(pkt[:4], b"LAIN")
        self.assertEqual(pkt[4:10], b"\x00" * 6)
        self.assertEqual(pkt[10:12], b"FN")
        self.assertEqual(pkt[15:], b"PING")
        self.assertEqual(len(pkt), 19)

    def test_header_endian(self):
        hdr = lain_data_header(1000, 0xABCD, 2, 5, "TEST.TAP")
        self.assertEqual(hdr, b"LAIN\xe8\x03\x00\x00\xcd\xabFN\x02\x05\x08TEST.TAP")
        for name in ("", "A" * 255):
            self.assertEqual(
                lain_data_header(0xFFFFFFFF, 0x10001, 0x102, -1, name),
                b"LAIN\xff\xff\xff\xff\x01\x00FN\x02\xff"
                + bytes([len(name)]) + name.encode("ascii"),
            )

    def test_reply_parser_prioritizes_er_and_rejects_embedded_binary_ack(self):
        class ReplySocket:
            def __init__(self, chunks):
                self.chunks = iter(chunks)

            def settimeout(self, _timeout):
                pass

            def recv(self, _size):
                return next(self.chunks, b"")

        self.assertEqual(_recv_reply(ReplySocket([b"ER\x06"]), 1.0), "eof")
        self.assertEqual(_recv_reply(ReplySocket([b"ER\r\n\x06"]), 1.0), "er")
        self.assertEqual(_recv_reply(ReplySocket([b"noise\x06noise"]), 1.0), "eof")
        self.assertEqual(_recv_reply(ReplySocket([b"foreign", b"\x06"]), 1.0), "eof")
        self.assertEqual(_recv_reply(ReplySocket([b"\xff", b"\x06"]), 1.0), "eof")
        self.assertEqual(_recv_reply(ReplySocket([b"noise\r\nOK\r\n"]), 1.0), "eof")
        self.assertEqual(_recv_reply(ReplySocket([b"ER\r\nnoise"]), 1.0), "eof")
        self.assertEqual(_recv_reply(ReplySocket([b"O", b"K\r\n"]), 1.0), "ok")
        self.assertEqual(_recv_reply(ReplySocket([b"A", b"CK\r", b"\n"]), 1.0), "ok")
        self.assertEqual(
            _recv_reply(ReplySocket([b"C", b"A\r\n"]), 1.0), "cancelled"
        )
        self.assertEqual(_recv_reply(ReplySocket([b"O", b"K"]), 1.0), "eof")
        # A KS3 can repeat the final CR in place of LF.
        for chunks, expected in (
            ([b"OK\r\r"], "ok"),
            ([b"OK\r", b"\r"], "ok"),
            ([b"ER\r\r"], "er"),
            ([b"CA\r\r"], "cancelled"),
            ([b"OKKK"], "ok"),
            ([b"ERRR"], "er"),
            ([b"CAAA"], "cancelled"),
            ([b"OKKKK"], "eof"),
            ([b"NOKKK"], "eof"),
            ([b"OK\r\r\n"], "eof"),
            ([b"OK\rX"], "eof"),
        ):
            self.assertEqual(_recv_reply(ReplySocket(chunks), 1.0), expected, chunks)
        for reply in (b"OK\r\nCA\r\r", b"OKKKCA\r\n", b"OK\r\nCAAA"):
            pending = bytearray()
            self.assertEqual(
                _recv_reply(ReplySocket([reply]), 1.0, pending_reply=pending), "ok"
            )
            self.assertEqual(pending, b"CA\r\n")

    def test_reply_parser_buffers_coalesced_cancel_and_rejects_foreign_suffix(self):
        class ReplySocket:
            def __init__(self, chunks):
                self.chunks = iter(chunks)

            def settimeout(self, _timeout):
                pass

            def recv(self, _size):
                return next(self.chunks, b"")

        for coalesced, expected in (
            (b"OK\r\nCA\r\n", "ok"),
            (b"ACK\r\nCA\r\n", "ok"),
            (b"ER\r\nCA\r\n", "er"),
        ):
            pending = bytearray()
            self.assertEqual(
                _recv_reply(ReplySocket([coalesced]), 1.0, pending_reply=pending),
                expected,
            )
            self.assertEqual(pending, bytearray(b"CA\r\n"))
            self.assertEqual(
                _recv_reply(ReplySocket([]), 1.0, pending_reply=pending),
                "cancelled",
            )
            self.assertEqual(pending, bytearray())

        pending = bytearray()
        self.assertEqual(
            _recv_reply(
                ReplySocket([b"OK\r\nC", b"A\r\n"]), 1.0, pending_reply=pending
            ),
            "ok",
        )
        with self.assertRaisesRegex(InterruptedError, "cancelled on Spectrum"):
            _check_peer_cancelled(Mock(), pending_reply=pending)
        self.assertEqual(pending, bytearray())

        for foreign in (
            [b"OK\r\nX"],
            [b"ER\r\nFOO"],
            [b"OK\r\nC", b"X"],
            [b"OK\r\nCA\r\nX"],
        ):
            pending = bytearray()
            self.assertEqual(
                _recv_reply(ReplySocket(foreign), 1.0, pending_reply=pending),
                "eof",
            )
            self.assertEqual(pending, bytearray())

    def test_coalesced_ok_or_er_cancel_confirms_first_file_before_cancelling_second(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = root / "A.TAP"
            second = root / "B.TAP"
            first.write_bytes(b"A")
            second.write_bytes(b"B")

            for coalesced, expected_sent, expected_failed in (
                (b"OK\r\nCA\r\n", 1, 0),
                (b"ER\r\nCA\r\n", 0, 1),
            ):
                with self.subTest(coalesced=coalesced):
                    sock = Mock()
                    sock.recv.side_effect = [b"OK\r\n", coalesced]
                    sock.send.side_effect = lambda data: len(data)
                    statuses = []
                    with (
                        patch("bridgezx.transfer._connect", return_value=sock),
                        patch(
                            "bridgezx.transfer.select.select",
                            return_value=([], [], []),
                        ),
                        self.assertRaisesRegex(
                            InterruptedError, "cancelled on Spectrum"
                        ),
                    ):
                        send_queue(
                            "192.0.2.1",
                            [first, second],
                            target="classic",
                            progress_info=lambda snap: (
                                statuses.append((snap.file_name, snap.file_status))
                                if snap.file_status in {"ok", "error"}
                                else None
                            ),
                        )
                    self.assertEqual(
                        statuses,
                        [
                            (
                                "A.TAP",
                                "ok" if expected_sent else "error",
                            )
                        ],
                    )
                    self.assertEqual(expected_sent + expected_failed, 1)

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "a.tap"
            p2 = Path(td) / "b.bas"
            p1.write_bytes(b"AAAA")
            p2.write_bytes(b"BBBBBB")
            total = 10
            body = build_queue_manifest_payload([p1, p2], total)
            hdr = build_queue_manifest_header(body, 2)
            self.assertEqual(body[:4], b"BRXQ")
            self.assertEqual(body[4], QUEUE_MANIFEST_VERSION)
            self.assertEqual(body[5], 2)
            self.assertEqual(body[41 : 41 + QUEUE_MANIFEST_SIZE_BYTES], b"4B    ")
            self.assertEqual(
                struct.unpack_from("<H", hdr, 8)[0], crc16_ccitt_bytes(body)
            )
            fhdr, plen, crc = build_file_frame(
                p1, spectrum_name="A.TAP", index=1, total=2
            )
            self.assertEqual(plen, 4)
            self.assertEqual(struct.unpack_from("<H", fhdr, 8)[0], crc)

    def test_brxq_v3_fixed_header_is_little_endian_and_self_contained(self):
        body = build_queue_manifest_payload(
            ["A.TAP", "DIR/B.TAP"],
            10,
            sizes=[4, 6],
            op_id=0x0102030405060708,
            global_files=100,
            global_offset=7,
            ordinal=2,
            total_manifests=3,
            global_bytes=0x01020304,
            global_unique_dirs=0x1234,
        )
        self.assertEqual(len(body), 40 + (8 + 5) + (8 + 9))
        self.assertEqual(body[:4], b"BRXQ")
        self.assertEqual(body[4:6], b"\x03\x02")
        self.assertEqual(struct.unpack_from("<I", body, 6)[0], 10)
        self.assertEqual(struct.unpack_from("<Q", body, 18)[0], 0x0102030405060708)
        self.assertEqual(
            struct.unpack_from("<HHHHIH", body, 26),
            (100, 7, 2, 3, 0x01020304, 0x1234),
        )
        self.assertEqual(body[40], 1)
        self.assertEqual(body[47], 5)
        self.assertEqual(body[48:53], b"A.TAP")
        self.assertEqual(body[53], 2)
        self.assertEqual(body[60], 9)
        validate_queue_manifest_payload(
            body,
            expected_local_bytes=10,
            expected_op_id=0x0102030405060708,
            expected_global_files=100,
            expected_global_bytes=0x01020304,
            expected_global_unique_dirs=0x1234,
            expected_offset=7,
            expected_ordinal=2,
            expected_total_manifests=3,
        )
        header = build_queue_manifest_header(body, 2)
        self.assertEqual(header[12:15], b"\x00\x02\x08")
        self.assertEqual(header[15:23], b"BRXQUEUE")

    def test_brxq_v3_rejects_zero_op_id(self):
        with self.assertRaisesRegex(ValueError, "nonzero"):
            build_queue_manifest_payload(["A.TAP"], 1, sizes=[1], op_id=0)

    def test_brx_cancel_is_correlated_and_little_endian(self):
        frame = build_cancel_frame(0x0102030405060708)
        self.assertEqual(frame[12:15], b"\x00\x01\x09")
        self.assertEqual(frame[15:24], b"BRXCANCEL")
        self.assertEqual(frame[24:28], b"BRXC")
        self.assertEqual(frame[28:36], b"\x08\x07\x06\x05\x04\x03\x02\x01")
        with self.assertRaisesRegex(ValueError, "nonzero"):
            build_cancel_frame(0)

    def test_manifest_can_report_unique_directory_count(self):
        paths = [
            "ROOT/A/ONE.TAP",
            "ROOT/A/TWO.TAP",
            "ROOT/B/THREE.TAP",
        ]
        self.assertEqual(count_remote_directories(paths), 3)
        body = build_queue_manifest_payload(paths, 3, sizes=[1, 1, 1])
        header = build_queue_manifest_header(body, 3)
        self.assertEqual(header[14], 8)
        self.assertEqual(header[15:23], b"BRXQUEUE")

    def test_manifest_directory_count_is_global_and_exact(self):
        paths = [f"D{i:03d}/FILE.TAP" for i in range(100)]
        self.assertEqual(count_remote_directories(paths), 100)

    def test_manifest_rejects_blank_filename(self):
        with self.assertRaisesRegex(ValueError, "Empty"):
            build_queue_manifest_payload([Path("   ")], 1, sizes=[1])

    def test_manifest_accepts_captured_sizes_without_statting_paths(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "missing.tap"
            body = build_queue_manifest_payload([path], 7, sizes=[7])
            self.assertEqual(body[41:47], b"7B    ")
            with self.assertRaisesRegex(ValueError, "sizes"):
                build_queue_manifest_payload([path], 7, sizes=[])

    def test_reply_statuses_distinguish_timeout_eof_and_oserror(self):
        timeout_sock = Mock()
        timeout_sock.recv.side_effect = socket.timeout
        self.assertEqual(_recv_reply(timeout_sock, 0.001), "timeout")

        eof_sock = Mock()
        eof_sock.recv.return_value = b""
        self.assertEqual(_recv_reply(eof_sock, 1.0), "eof")

        error_sock = Mock()
        error_sock.recv.side_effect = OSError("closed")
        self.assertEqual(_recv_reply(error_sock, 1.0), "oserror")

    def test_probe_identity_parser_handles_fragmented_and_legacy_replies(self):
        class ReplySocket:
            def __init__(self, chunks):
                self.chunks = iter(chunks)

            def settimeout(self, _timeout):
                pass

            def recv(self, _size):
                return next(self.chunks, b"")

        expected = (True, "classic", "1.2.3", frozenset())
        self.assertEqual(
            _recv_probe_reply(
                ReplySocket([b"OK\r\nBRI", b"DGEZX/2 classic 1.2.3\r\n"]), 1.0
            ),
            expected,
        )
        self.assertEqual(
            _parse_probe_identity(b"OK\r\n"),
            (False, None, None, None, frozenset({"manual-install"})),
        )
        self.assertEqual(
            _parse_probe_identity(b"OK\r\nBRIDGEZX/2 next 2.0.0\r\n"),
            (True, 2, "next", "2.0.0", frozenset()),
        )
        # Seen on a KS3: the last CR repeated in place of LF.
        self.assertEqual(
            _recv_probe_reply(ReplySocket([b"OK\r\nBRIDGEZX/2 next 1.3.1 q3f1k\r\r"]), 1.0),
            (True, "next", "1.3.1", frozenset({"q3f1k"})),
        )
        # Seen there too: the last letter repeated in place of CR LF.
        for receipt in (b"pairinactive", b"pair12345eee"):
            reply = b"OK\r\nBRIDGEZX/2 next 1.3.1 q3f1k,u32," + receipt
            capabilities = frozenset({"q3f1k", "u32", receipt.decode()})
            for ending in (b"\r\n", b"\r\r", b"ee"):
                self.assertEqual(
                    _recv_probe_reply(ReplySocket([reply + ending]), 1.0),
                    (True, "next", "1.3.1", capabilities),
                )
            for ending in (b"", b"e\r", b"ex", b"\r"):
                self.assertNotEqual(
                    _parse_probe_identity(reply + ending)[4], capabilities, ending
                )
        # The public Next servers 1.2.0 and 1.3.0 pad their list with commas.
        for ending in (b"\r\n", b"\r\r"):
            self.assertEqual(
                _parse_probe_identity(b"OK\r\nBRIDGEZX/2 next 1.3.0 q3,,," + ending),
                (True, 2, "next", "1.3.0", frozenset({"q3"})),
            )
        self.assertFalse(_parse_probe_identity(b"OK\r\nBRIDGEZX/2 next 1.3.0 q3,,,")[0])
        self.assertFalse(_parse_probe_identity(b"OK\r\nBRIDGEZX/2 next 2.0.000")[0])
        self.assertFalse(_parse_probe_identity(b"OK\r\nBRIDGEZX/2 next 2.0.0\r")[0])
        self.assertEqual(
            _parse_probe_identity(
                b"OK\r\nBRIDGEZX/2 classic 1.2.3 q3,queue2\r\n"
            ),
            (True, 2, "classic", "1.2.3", frozenset({"q3", "queue2"})),
        )
        self.assertEqual(
            _parse_probe_identity(b"OK\r\nBRIDGEZX/2 next 1.1.3 q3f\r\n"),
            (True, 2, "next", "1.1.3", frozenset({"q3f"})),
        )
        self.assertEqual(
            _parse_probe_identity(b"OK\r\nBRIDGEZX/1 classic 1.2.3\r\n"),
            (False, 1, "classic", "1.2.3", frozenset({"manual-install"})),
        )
        self.assertEqual(
            _parse_probe_identity(b"OK\r\nBRIDGEZX/2 classic bad\r\n"),
            (False, None, None, None, frozenset()),
        )

    def test_recv_probe_reply_stops_at_64_bytes_without_zero_length_recv(self):
        reply = b"OK\r\nBRIDGEZX/2 classic 1.2.1 " + b"a," * 16 + b"q3\r\n"
        # Build an exact 64-byte valid probe reply.
        prefix = b"OK\r\nBRIDGEZX/2 classic 1.2.1 "
        caps = ("q3," + "a" * (64 - len(prefix) - 5)).encode("ascii")
        exact64 = prefix + caps + b"\r\n"
        self.assertEqual(len(exact64), 64)
        sizes_requested = []

        class ExactSocket:
            def __init__(self):
                self.sent = False

            def settimeout(self, _timeout):
                pass

            def recv(self, size):
                sizes_requested.append(size)
                if size <= 0:
                    raise AssertionError("recv called with non-positive size")
                if not self.sent:
                    self.sent = True
                    return exact64
                return b""

        ok, target, version, capabilities = _recv_probe_reply(ExactSocket(), 1.0)
        self.assertTrue(ok)
        self.assertEqual((target, version), ("classic", "1.2.1"))
        self.assertIn("q3", capabilities)
        self.assertEqual(sizes_requested, [64])

    def test_classic_long_name_token_parses_and_is_no_update_protocol(self):
        from bridgezx.updates import UpdateError, protocol_key

        for token in ("sfn", "lfn"):
            reply = f"OK\r\nBRIDGEZX/2 classic 1.2.1 q3,z1,z2,{token}\r\n"
            self.assertEqual(
                _parse_probe_identity(reply.encode()),
                (True, 2, "classic", "1.2.1", frozenset({"q3", "z1", "z2", token})),
            )
            with self.assertRaises(UpdateError):
                protocol_key(token)
        self.assertEqual(protocol_key("q3"), 3)

    def test_q3_peer_receives_exact_manifest_name(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch(
                    "bridgezx.transfer._handshake",
                    return_value=frozenset({"q3"}),
                ) as handshake,
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all") as send_all,
                patch("bridgezx.transfer._send_file_payload"),
                patch("bridgezx.transfer._recv_reply", side_effect=("ok", "ok")),
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    remote_names=["ROOT/A.TAP"],
                    target="classic",
                    expected_version="1.2.3",
                )

            self.assertTrue(result.ok)
            manifest_frame = send_all.call_args_list[0].args[1]
            self.assertEqual(manifest_frame[14], 8)
            self.assertEqual(manifest_frame[15:23], b"BRXQUEUE")
            self.assertEqual(handshake.call_args.kwargs["expected_version"], "1.2.3")

    def test_flow_controlled_peers_select_their_block_size(self):
        for capability, extra, block_bytes, marker in (
            ("q3f", (), 256, b"FN"), ("q3f1k", (), 1024, b"FN"),
            ("q3f1k", ("b2",), 2048, b"FB"), ("q3f", ("b2",), 256, b"FN"),
            ("q3f1k", ("b2", "b16"), 16384, b"FC"), ("q3f1k", ("b16",), 16384, b"FC"),
            ("q3f", ("b2", "b16"), 256, b"FN"),
        ):
            with self.subTest(capability=capability, extra=extra), tempfile.TemporaryDirectory() as td:
                path = Path(td) / "A.TAP"
                path.write_bytes(b"A")
                with (
                    patch(
                        "bridgezx.transfer._handshake",
                        return_value=frozenset({capability, *extra}),
                    ),
                    patch("bridgezx.transfer._connect", return_value=Mock()),
                    patch("bridgezx.transfer._send_all") as send_all,
                    patch("bridgezx.transfer._send_file_payload") as regular,
                    patch("bridgezx.transfer._send_flow_controlled_payload") as paced,
                    patch("bridgezx.transfer._recv_reply", side_effect=("ok", "ok")),
                ):
                    result = send_queue(
                        "192.0.2.1",
                        [path],
                        remote_names=["A.TAP"],
                        target="next",
                    )
            self.assertTrue(result.ok)
            self.assertEqual(paced.call_count, 2)
            self.assertEqual(
                [call.kwargs["block_bytes"] for call in paced.call_args_list],
                [min(block_bytes, 1024), block_bytes],  # manifest, file
            )
            headers = [call.args[1] for call in send_all.call_args_list]
            self.assertEqual([bytes(h[10:12]) for h in headers if h[:4] == b"LAIN"], [b"FN", marker])
            self.assertEqual(
                [call.kwargs["wait_for_credit"] for call in paced.call_args_list],
                [capability == "q3f1k", capability == "q3f1k"],
            )
            regular.assert_not_called()

    def test_both_files_of_an_update_keep_small_blocks(self):
        for name in ("BRZXN.LDR", "BRZX"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as td:
                path = Path(td) / name
                path.write_bytes(_paired_payload(b"BRN2", b"loader"))
                with (
                    patch("bridgezx.transfer._handshake", return_value=frozenset({"q3f1k", "b2", "b16"})),
                    patch("bridgezx.transfer._connect", return_value=Mock()),
                    patch("bridgezx.transfer._send_all") as send_all,
                    patch("bridgezx.transfer._send_flow_controlled_payload") as paced,
                    patch("bridgezx.transfer._recv_reply", return_value="ok"),
                    patch("bridgezx.transfer.wait_until_ready", side_effect=OSError),
                ):
                    send_queue("192.0.2.1", [path], remote_names=[name], target="next")
                self.assertEqual({call.kwargs["block_bytes"] for call in paced.call_args_list}, {1024})
                headers = [bytes(call.args[1]) for call in send_all.call_args_list]
                self.assertEqual({h[10:12] for h in headers if h[:4] == b"LAIN"}, {b"FN"})

    def test_flow_controlled_caps_ack_timeout_without_slowing_manifest_setup(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A" * 16)
            for cap, extra, is_flow in (
                ("q3f1k", ("b2",), True),
                ("q3f", (), True),
                ("q3", (), False),
            ):
                with (
                    self.subTest(cap=cap, extra=extra),
                    patch("bridgezx.transfer._handshake", return_value=frozenset({cap, *extra})),
                    patch("bridgezx.transfer._connect", return_value=Mock()),
                    patch("bridgezx.transfer._send_all"),
                    patch("bridgezx.transfer._send_file_payload"),
                    patch("bridgezx.transfer._send_flow_controlled_payload") as paced,
                    patch("bridgezx.transfer._recv_reply", side_effect=("ok", "ok")) as recv_reply,
                ):
                    result = send_queue("192.0.2.1", [path], remote_names=["A.TAP"], target="next")
                self.assertTrue(result.ok)
                expected_flow = C.FLOW_ACK_TIMEOUT_MS / 1000.0
                expected_wait = C.WAIT_ACK_TIMEOUT_MS / 1000.0
                self.assertEqual(recv_reply.call_args_list[0].args[1], expected_wait)
                if is_flow:
                    self.assertEqual(
                        [c.kwargs["ack_timeout_s"] for c in paced.call_args_list],
                        [expected_flow, expected_flow],
                    )
                    self.assertEqual(recv_reply.call_args_list[1].args[1], expected_flow)
                else:
                    paced.assert_not_called()
                    self.assertEqual(recv_reply.call_args_list[1].args[1], expected_wait)

            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3f1k", "b2"})),
                patch("bridgezx.transfer._connect", return_value=Mock()),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_flow_controlled_payload") as paced,
                patch("bridgezx.transfer._recv_reply", side_effect=("ok", "ok")) as recv_reply,
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    remote_names=["A.TAP"],
                    target="next",
                    wait_ack_timeout_ms=2500,
                )
            self.assertTrue(result.ok)
            self.assertEqual([c.kwargs["ack_timeout_s"] for c in paced.call_args_list], [2.5, 2.5])
            self.assertEqual([c.args[1] for c in recv_reply.call_args_list], [2.5, 2.5])

    def test_manifest_er_is_not_reported_as_timeout(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._recv_reply", return_value="er"),
            ):
                result = send_queue("192.0.2.1", [path], target="classic")
            self.assertFalse(result.ok)
            self.assertIn("Server rejected the transfer setup", result.message)
            self.assertNotIn("BRXQ", result.message)
            self.assertNotIn("4096", result.message)

    def test_remote_break_during_manifest_setup_cancels(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            for target in ("classic", "next"):
                with self.subTest(target=target):
                    sock = Mock()
                    sock.recv.side_effect = (b"C", b"A\r", b"\n")
                    with (
                        patch("bridgezx.transfer._connect", return_value=sock),
                        patch("bridgezx.transfer._send_all"),
                        patch("bridgezx.transfer._send_file_payload") as payload,
                        patch("bridgezx.transfer._notify_operation_cancel"),
                        self.assertRaisesRegex(
                            InterruptedError, "Transfer cancelled on Spectrum"
                        ),
                    ):
                        send_queue("192.0.2.1", [path], target=target)
                    payload.assert_not_called()
                    sock.close.assert_called_once()

    def test_file_er_makes_completed_queue_fail(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "er"),
                ),
            ):
                result = send_queue("192.0.2.1", [path], target="classic")
            self.assertFalse(result.ok)
            self.assertEqual(result.files_sent, 0)
            self.assertEqual(result.files_failed, 1)

    def test_three_file_errors_do_not_abort_queue(self):
        with tempfile.TemporaryDirectory() as td:
            paths = []
            for index in range(4):
                path = Path(td) / f"FILE{index}.TAP"
                path.write_bytes(bytes([index + 1]))
                paths.append(path)
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok", "er", "er", "er"),
                ),
            ):
                result = send_queue("192.0.2.1", paths, target="classic")

            self.assertFalse(result.ok)
            self.assertEqual(result.files_failed, 3)
            self.assertEqual(result.files_sent, 1)
            self.assertEqual(result.bytes_sent, 4)

    def test_prepared_size_rejects_file_change_before_manifest_send(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            prepared = build_file_frame
            captured = {}

            def prepare(*args, **kwargs):
                frame = prepared(*args, **kwargs)
                captured["size"] = frame[1]
                path.write_bytes(b"changed")
                return frame

            def manifest(*args, **kwargs):
                captured["body"] = build_queue_manifest_payload(*args, **kwargs)
                return captured["body"]

            with (
                patch("bridgezx.transfer.build_file_frame", side_effect=prepare),
                patch(
                    "bridgezx.transfer.build_queue_manifest_payload",
                    side_effect=manifest,
                ),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all") as send_all,
                patch("bridgezx.transfer._send_file_payload") as send_payload,
                patch("bridgezx.transfer._notify_operation_cancel"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok"),
                ),
            ):
                result = send_queue("192.0.2.1", [path], target="classic")

            self.assertFalse(result.ok)
            self.assertIn("changed before transfer", result.message)
            body = captured["body"]
            self.assertEqual(body[41:47], b"1B    ")
            self.assertEqual(send_all.call_count, 1)
            send_payload.assert_not_called()

    def test_handshake_starts_before_file_headers_are_prepared(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            events = []

            def prepare(*args, **kwargs):
                events.append("prepare")
                return build_file_frame(*args, **kwargs)

            with (
                patch("bridgezx.transfer.build_file_frame", side_effect=prepare),
                patch(
                    "bridgezx.transfer._handshake",
                    side_effect=lambda *args, **kwargs: (
                        events.append("handshake") or frozenset({"q3"})
                    ),
                ),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok"),
                ),
            ):
                result = send_queue("192.0.2.1", [path], target="classic")

            self.assertTrue(result.ok)
            self.assertLess(events.index("handshake"), events.index("prepare"))

    def test_size_change_after_validation_cancels_the_accepted_manifest(self):
        for captured_size, current_bytes in ((1, b"AB"), (2, b"A")):
            with (
                self.subTest(captured_size=captured_size),
                tempfile.TemporaryDirectory() as td,
            ):
                path = Path(td) / "A.TAP"
                path.write_bytes(current_bytes)
                with (
                    patch(
                        "bridgezx.transfer._validated_queue_sizes",
                        return_value=[captured_size],
                    ),
                    patch(
                        "bridgezx.transfer._handshake",
                        return_value=frozenset({"q3"}),
                    ) as handshake,
                    patch("bridgezx.transfer._connect", return_value=Mock()),
                    patch("bridgezx.transfer._send_all"),
                    patch("bridgezx.transfer._recv_reply", return_value="ok"),
                    patch("bridgezx.transfer._notify_operation_cancel") as notify,
                ):
                    result = send_queue(
                        "192.0.2.1",
                        [path],
                        target="classic",
                    )

                self.assertFalse(result.ok)
                self.assertTrue(result.queue_invalid)
                self.assertIn("changed while preparing", result.message)
                handshake.assert_called_once()
                notify.assert_called_once()

    def test_header_preparation_remains_cancellable(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            cancelled = False

            def prepare(*args, **kwargs):
                nonlocal cancelled
                result = build_file_frame(*args, **kwargs)
                cancelled = True
                return result

            def send_frame(*_args, cancel=None, **_kwargs):
                if cancel and cancel():
                    raise InterruptedError("Transfer cancelled")

            with (
                patch("bridgezx.transfer.build_file_frame", side_effect=prepare),
                patch(
                    "bridgezx.transfer._handshake",
                    return_value=frozenset({"q3"}),
                ) as handshake,
                patch("bridgezx.transfer._connect", return_value=Mock()),
                patch("bridgezx.transfer._send_all", side_effect=send_frame),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                self.assertRaisesRegex(InterruptedError, "cancelled"),
            ):
                send_queue(
                    "192.0.2.1",
                    [path],
                    target="classic",
                    cancel=lambda: cancelled,
                )

            handshake.assert_called_once()

    @staticmethod
    def _complete_payload(_sock, _path, *, expected_size, on_chunk, **_kwargs):
        on_chunk(expected_size)

    def test_missing_file_ack_is_an_unknown_outcome(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", None),
                ),
            ):
                result = send_queue("192.0.2.1", [path], target="classic")

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)
            self.assertIn("may have been installed", result.message)

    def test_file_reply_link_failures_are_unknown_after_complete_payload(self):
        for status in ("timeout", "eof", "oserror"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as td:
                path = Path(td) / "A.TAP"
                path.write_bytes(b"A")
                sock = Mock()
                with (
                    patch("bridgezx.transfer._connect", return_value=sock),
                    patch("bridgezx.transfer._send_all"),
                    patch(
                        "bridgezx.transfer._send_file_payload",
                        side_effect=self._complete_payload,
                    ),
                    patch(
                        "bridgezx.transfer._recv_reply",
                        side_effect=("ok", status),
                    ),
                ):
                    result = send_queue("192.0.2.1", [path], target="classic")
                self.assertFalse(result.ok)
                self.assertTrue(result.outcome_unknown)

    def test_remote_break_reply_cancels_instead_of_becoming_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            with (
                patch("bridgezx.transfer._connect", return_value=Mock()),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "cancelled"),
                ),
                self.assertRaisesRegex(InterruptedError, "cancelled on Spectrum"),
            ):
                send_queue("192.0.2.1", [path], target="classic")

    def test_remote_break_is_detected_while_payload_is_still_sending(self):
        sock = Mock()
        sock.send.side_effect = lambda data: 1
        with (
            patch("bridgezx.transfer.C.CHUNK_SIZE", 1),
            patch(
                "bridgezx.transfer.select.select",
                side_effect=(([], [], []), ([sock], [], [])),
            ),
            patch("bridgezx.transfer._recv_reply", return_value="cancelled"),
            self.assertRaisesRegex(InterruptedError, "cancelled on Spectrum"),
        ):
            _send_file_payload(
                sock,
                Path("A.TAP"),
                expected_size=2,
                stall_timeout_s=1.0,
                payload=b"AB",
            )

        self.assertEqual(sock.send.call_count, 1)

    def test_keyboard_interrupt_before_payload_propagates_without_install_claim(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch(
                    "bridgezx.transfer.build_file_frame",
                    side_effect=KeyboardInterrupt,
                ),
                patch(
                    "bridgezx.transfer._handshake",
                    return_value=frozenset({"q3"}),
                ) as handshake,
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                self.assertRaises(KeyboardInterrupt),
            ):
                send_queue("192.0.2.1", [path], target="classic")
            handshake.assert_called_once()

    def test_keyboard_interrupt_during_header_aborts_socket(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch(
                    "bridgezx.transfer._send_all",
                    side_effect=(None, KeyboardInterrupt()),
                ),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                self.assertRaises(KeyboardInterrupt),
            ):
                send_queue("192.0.2.1", [path], target="classic")
            self.assertTrue(
                any(
                    call_args.args[:2] == (socket.SOL_SOCKET, socket.SO_LINGER)
                    for call_args in sock.setsockopt.call_args_list
                )
            )

    def test_keyboard_interrupt_during_partial_payload_aborts_socket(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=KeyboardInterrupt(),
                ),
                self.assertRaises(KeyboardInterrupt),
            ):
                send_queue("192.0.2.1", [path], target="classic")
            self.assertTrue(
                any(
                    call_args.args[:2] == (socket.SOL_SOCKET, socket.SO_LINGER)
                    for call_args in sock.setsockopt.call_args_list
                )
            )

    def test_keyboard_interrupt_after_payload_is_unknown_and_aborts_socket(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", KeyboardInterrupt()),
                ),
                self.assertRaisesRegex(KeyboardInterrupt, "Outcome unknown"),
            ):
                send_queue("192.0.2.1", [path], target="classic")
            self.assertTrue(
                any(
                    call_args.args[:2] == (socket.SOL_SOCKET, socket.SO_LINGER)
                    for call_args in sock.setsockopt.call_args_list
                )
            )

    def test_cancel_while_waiting_for_file_ack_is_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=(
                        "ok",
                        InterruptedError("Transfer cancelled"),
                    ),
                ),
            ):
                result = send_queue("192.0.2.1", [path], target="classic")

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)

    def test_cancel_from_final_progress_callback_is_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()
            sock.send.side_effect = lambda data: len(data)

            def cancel_after_final_send(snapshot):
                if snapshot.bytes_sent == 1:
                    raise InterruptedError("Transfer cancelled")

            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok"),
                ),
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    target="classic",
                    progress_info=cancel_after_final_send,
                )

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)

    def test_cancel_after_ack_does_not_overwrite_success(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "A.TAP"
            path.write_bytes(b"A")
            sock = Mock()

            def cancel_after_ack(snapshot):
                if snapshot.file_status == "ok":
                    raise InterruptedError("Transfer cancelled")

            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok"),
                ),
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    target="classic",
                    progress_info=cancel_after_ack,
                )

            self.assertTrue(result.ok)
            self.assertFalse(result.outcome_unknown)

    @staticmethod
    def _split_queue_fixture(root: Path) -> tuple[list[Path], list[str]]:
        files = []
        remotes = []
        for index in range(31):
            path = root / f"f{index:02d}.tap"
            path.write_bytes(b"X")
            files.append(path)
            remotes.append(f"{index:02d}" + "A" * 125)
        return files, remotes

    def test_global_progress_has_one_done_and_no_wire_terms(self):
        with tempfile.TemporaryDirectory() as td:
            files, remotes = self._split_queue_fixture(Path(td))
            snapshots: list[ProgressSnapshot] = []
            sockets = [Mock(), Mock()]

            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", side_effect=sockets),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload", side_effect=self._complete_payload),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 33),
            ):
                result = send_queue(
                    "192.0.2.1",
                    files,
                    remote_names=remotes,
                    target="next",
                    progress_info=snapshots.append,
                )

            self.assertTrue(result.ok)
            self.assertEqual(result.files_sent, 31)
            self.assertEqual(result.bytes_sent, 31)
            planning = [s for s in snapshots if s.phase == "planning"]
            self.assertEqual(len(planning), 31)
            self.assertEqual(planning[-1].bytes_prepared, 31)
            self.assertEqual(planning[0].bytes_sent, 0)
            self.assertEqual(planning[-1].bytes_sent, 30)
            self.assertEqual(planning[-1].percent, 100)
            first_handshake = next(
                index
                for index, snapshot in enumerate(snapshots)
                if snapshot.phase == "handshaking"
            )
            first_planning = next(
                index
                for index, snapshot in enumerate(snapshots)
                if snapshot.phase == "planning"
            )
            self.assertLess(first_handshake, first_planning)
            self.assertEqual(sum(s.phase == "done" for s in snapshots), 1)
            self.assertEqual(snapshots[-1].percent, 100)
            self.assertTrue(all(s.file_total == 31 for s in snapshots))
            self.assertGreaterEqual(max(s.file_index for s in snapshots), 31)
            forbidden = ("manifest", "brxq", "batch", "4096")
            self.assertTrue(
                all(not any(word in s.message.lower() for word in forbidden) for s in snapshots)
            )

    def test_second_batch_failure_aggregates_first_and_stops(self):
        with tempfile.TemporaryDirectory() as td:
            files, remotes = self._split_queue_fixture(Path(td))
            attempts = 0

            def fail_continuation(*_args, **_kwargs):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    return frozenset({"q3"})
                raise TimeoutError("second session")

            with (
                patch(
                    "bridgezx.transfer._handshake",
                    side_effect=fail_continuation,
                ) as handshake,
                patch("bridgezx.transfer._connect", return_value=Mock()) as connect,
                patch("bridgezx.transfer.C.INTERBATCH_ACQUIRE_DEADLINE_MS", 0),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload", side_effect=self._complete_payload),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 31),
            ):
                result = send_queue(
                    "192.0.2.1", files, remote_names=remotes, target="next"
                )

            self.assertFalse(result.ok)
            self.assertEqual(result.files_sent, 30)
            self.assertEqual(result.files_failed, 0)
            self.assertEqual(result.bytes_sent, 30)
            self.assertFalse(result.completed_with_errors)
            self.assertFalse(result.outcome_unknown)
            self.assertGreaterEqual(handshake.call_count, 2)
            self.assertEqual(connect.call_count, 1)

    def test_later_hard_failure_dominates_prior_file_error(self):
        with tempfile.TemporaryDirectory() as td:
            files, remotes = self._split_queue_fixture(Path(td))
            attempts = 0

            def fail_continuation(*_args, **_kwargs):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    return frozenset({"q3"})
                raise TimeoutError("second session")

            with (
                patch(
                    "bridgezx.transfer._handshake",
                    side_effect=fail_continuation,
                ) as handshake,
                patch("bridgezx.transfer._connect", return_value=Mock()) as connect,
                patch("bridgezx.transfer.C.INTERBATCH_ACQUIRE_DEADLINE_MS", 0),
                patch("bridgezx.transfer._send_all"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=self._complete_payload,
                ),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=["ok", "er"] + ["ok"] * 29,
                ),
            ):
                result = send_queue(
                    "192.0.2.1", files, remote_names=remotes, target="next"
                )

            self.assertFalse(result.ok)
            self.assertEqual(result.files_sent, 29)
            self.assertEqual(result.files_failed, 1)
            self.assertEqual(result.bytes_sent, 30)
            self.assertFalse(result.completed_with_errors)
            self.assertFalse(result.outcome_unknown)
            self.assertGreaterEqual(handshake.call_count, 2)
            self.assertEqual(connect.call_count, 1)

    def test_second_batch_unknown_aggregates_first_and_stops(self):
        with tempfile.TemporaryDirectory() as td:
            files, remotes = self._split_queue_fixture(Path(td))
            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})),
                patch("bridgezx.transfer._connect", side_effect=[Mock(), Mock()]) as connect,
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload", side_effect=self._complete_payload),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=["ok"] * 31 + ["ok", "timeout"],
                ),
            ):
                result = send_queue(
                    "192.0.2.1", files, remote_names=remotes, target="next"
                )

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)
            self.assertEqual(result.files_sent, 30)
            self.assertEqual(result.bytes_sent, 31)
            self.assertEqual(connect.call_count, 2)

    def test_file_error_completes_first_batch_and_continues_later_batch(self):
        with tempfile.TemporaryDirectory() as td:
            files, remotes = self._split_queue_fixture(Path(td))
            snapshots = []
            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})) as handshake,
                patch("bridgezx.transfer._connect", return_value=Mock()) as connect,
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload", side_effect=self._complete_payload),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=["ok", "er"] + ["ok"] * 29 + ["ok", "ok"],
                ),
            ):
                result = send_queue(
                    "192.0.2.1",
                    files,
                    remote_names=remotes,
                    target="next",
                    progress_info=snapshots.append,
                )

            self.assertFalse(result.ok)
            self.assertEqual(result.files_failed, 1)
            self.assertEqual(result.files_sent, 30)
            self.assertTrue(result.completed_with_errors)
            self.assertFalse(result.outcome_unknown)
            self.assertEqual(result.files_sent + result.files_failed, 31)
            self.assertIn("31 file(s) processed", result.message)
            self.assertEqual(handshake.call_count, 2)
            self.assertEqual(connect.call_count, 2)
            terminal = [snapshot for snapshot in snapshots if snapshot.phase == "done"]
            self.assertEqual(len(terminal), 1)
            self.assertEqual(
                (terminal[0].percent, terminal[0].file_index, terminal[0].file_total),
                (100, 31, 31),
            )

    def test_cancellation_after_first_batch_prevents_next_session(self):
        with tempfile.TemporaryDirectory() as td:
            files, remotes = self._split_queue_fixture(Path(td))
            cancelled = False
            snapshots = []

            def on_info(snapshot):
                nonlocal cancelled
                snapshots.append(snapshot)
                if snapshot.file_status == "ok" and snapshot.file_index == 30:
                    cancelled = True

            with (
                patch("bridgezx.transfer._handshake", return_value=frozenset({"q3"})) as handshake,
                patch("bridgezx.transfer._connect", return_value=Mock()) as connect,
                patch("bridgezx.transfer._send_all") as send_all,
                patch("bridgezx.transfer._send_file_payload", side_effect=self._complete_payload),
                patch("bridgezx.transfer._recv_reply", side_effect=["ok"] * 32),
                self.assertRaisesRegex(InterruptedError, "cancelled"),
            ):
                send_queue(
                    "192.0.2.1",
                    files,
                    remote_names=remotes,
                    target="next",
                    cancel=lambda: cancelled,
                    progress_info=on_info,
                )

            self.assertEqual(handshake.call_count, 1)
            self.assertEqual(connect.call_count, 2)
            cancel_frame = send_all.call_args_list[-1].args[1]
            self.assertEqual(cancel_frame[15:24], b"BRXCANCEL")
            self.assertEqual(cancel_frame[24:28], b"BRXC")


class TestUpdateActivation(unittest.TestCase):
    def setUp(self):
        self._handshake_patcher = patch(
            "bridgezx.transfer._handshake", return_value=frozenset({"q3"})
        )
        self._handshake_patcher.start()
        self.addCleanup(self._handshake_patcher.stop)

    @staticmethod
    def _write_update(path: Path) -> Path:
        path.write_bytes(_paired_payload(b"BRX2", b"loader"))
        return path

    @staticmethod
    def _complete_payload(_sock, _path, *, expected_size, on_chunk, **_kwargs):
        on_chunk(expected_size)

    def _send_update(
        self,
        readiness: ProbeResult,
        *,
        expected_target: str | None = None,
        expected_version: str | None = None,
        expected_capabilities: frozenset[str] = frozenset({"q3"}),
    ) -> tuple[TransferResult, Mock]:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = self._write_update(Path(temp.name) / "BRZX")
        sock = Mock()
        with (
            patch("bridgezx.transfer._connect", return_value=sock),
            patch("bridgezx.transfer._send_all"),
            patch(
                "bridgezx.transfer._send_file_payload",
                side_effect=self._complete_payload,
            ),
            patch(
                "bridgezx.transfer._recv_reply",
                return_value="ok",
            ),
            patch(
                "bridgezx.transfer.wait_until_ready",
                return_value=readiness,
            ) as wait,
        ):
            result = send_queue(
                "192.0.2.1",
                [path],
                port=7000,
                target="classic",
                expected_target=expected_target,
                expected_version=expected_version,
                expected_capabilities=expected_capabilities,
            )
        return result, wait

    def test_update_succeeds_only_after_server_is_ready_again(self):
        result, wait = self._send_update(
            ProbeResult(ProbeStatus.READY, "Ready", ip="192.0.2.1", port=7000)
        )
        self.assertTrue(result.ok)
        self.assertFalse(result.outcome_unknown)
        wait.assert_called_once_with(
            "192.0.2.1",
            port=7000,
            initial_delay_ms=C.UPDATE_RESTART_GRACE_MS,
            cancel=None,
            required_capabilities=frozenset({"q3"}),
        )

    def test_update_waits_for_every_expected_capability(self):
        expected = frozenset({"q3", "q4"})
        result, wait = self._send_update(
            ProbeResult(
                ProbeStatus.READY,
                "Ready",
                capabilities=expected,
            ),
            expected_capabilities=expected,
        )
        self.assertTrue(result.ok)
        self.assertEqual(
            wait.call_args.kwargs["required_capabilities"],
            expected,
        )

    def test_update_without_post_reload_probe_is_unconfirmed(self):
        result, _wait = self._send_update(
            ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.outcome_unknown)
        self.assertIn("Payload accepted", result.message)
        self.assertIn("reachability", result.message)

    def test_missing_loader_receipt_never_announces_an_installed_update(self):
        result, _wait = self._send_update(
            ProbeResult(
                ProbeStatus.NOT_RUNNING, "Missing receipt", target="classic",
                version="1.3.0", capabilities=frozenset({"q3", "pairinactive"}),
            ),
            expected_capabilities=frozenset({"q3", "pair1234abcd"}),
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.outcome_unknown)
        self.assertIn("Payload accepted", result.message)
        self.assertNotIn("Update installed", result.message)
        self.assertNotIn("reachability", result.message)

    def test_update_identity_mismatch_is_unconfirmed(self):
        result, _wait = self._send_update(
            ProbeResult(
                ProbeStatus.READY,
                "Ready",
                target="classic",
                version="1.2.2",
            ),
            expected_target="classic",
            expected_version="1.2.3",
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.outcome_unknown)
        self.assertIn("version", result.message)

    def test_update_version_confirmation_normalizes_trailing_zeroes(self):
        result, _wait = self._send_update(
            ProbeResult(
                ProbeStatus.READY,
                "Ready",
                target="classic",
                version="1.2",
            ),
            expected_target="classic",
            expected_version="1.2.0",
        )
        self.assertTrue(result.ok)
        self.assertFalse(result.outcome_unknown)

    def test_update_er_is_reported_as_failure(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = self._write_update(Path(temp.name) / "BRZX")
        sock = Mock()
        with (
            patch("bridgezx.transfer._connect", return_value=sock),
            patch("bridgezx.transfer._send_all") as send_all,
            patch(
                "bridgezx.transfer._send_file_payload",
                side_effect=self._complete_payload,
            ),
            patch(
                "bridgezx.transfer._recv_reply",
                return_value="er",
            ),
            patch("bridgezx.transfer.wait_until_ready") as wait,
        ):
            result = send_queue("192.0.2.1", [path], target="classic")
        self.assertFalse(result.ok)
        self.assertEqual(result.files_failed, 1)
        self.assertTrue(result.completed_with_errors)
        self.assertFalse(result.outcome_unknown)
        self.assertIn("payload update", result.message)
        self.assertIn("existing server is still running and available", result.message)
        self.assertNotIn("Update delivered", result.message)
        self.assertTrue(all(b"BRXQ" not in call.args[1] for call in send_all.call_args_list))
        wait.assert_not_called()

    def test_post_update_wait_interrupts_preserve_install_uncertainty(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = self._write_update(Path(temp.name) / "BRZX")
        sock = Mock()
        with (
            patch("bridgezx.transfer._connect", return_value=sock),
            patch("bridgezx.transfer._send_all"),
            patch(
                "bridgezx.transfer._send_file_payload",
                side_effect=self._complete_payload,
            ),
            patch("bridgezx.transfer._recv_reply", return_value="ok"),
            patch(
                "bridgezx.transfer.wait_until_ready",
                side_effect=InterruptedError("Probe cancelled"),
            ),
        ):
            result = send_queue("192.0.2.1", [path], target="classic")
        self.assertFalse(result.ok)
        self.assertTrue(result.outcome_unknown)
        self.assertIn("Payload accepted", result.message)

        with (
            patch("bridgezx.transfer._connect", return_value=sock),
            patch("bridgezx.transfer._send_all"),
            patch(
                "bridgezx.transfer._send_file_payload",
                side_effect=self._complete_payload,
            ),
            patch("bridgezx.transfer._recv_reply", return_value="ok"),
            patch(
                "bridgezx.transfer.wait_until_ready",
                side_effect=KeyboardInterrupt,
            ),
            self.assertRaisesRegex(
                KeyboardInterrupt, "Payload accepted. Verification interrupted"
            ),
        ):
            send_queue("192.0.2.1", [path], target="classic")

        loader = Path(temp.name) / "loader.bin"
        loader.write_bytes(b"loader")
        with (
            patch(
                "bridgezx.transfer.wait_until_ready",
                side_effect=KeyboardInterrupt,
            ),
            self.assertRaisesRegex(
                KeyboardInterrupt, "Payload accepted. Verification interrupted"
            ),
        ):
            send_server_update(
                "192.0.2.1",
                path,
                target="classic",
                loader=loader,
                sender=lambda *_a, **_k: TransferResult(True, "ok"),
            )

    def test_pair_rejects_truncated_corrupt_or_unverifiable_loaders_before_staging(self):
        with tempfile.TemporaryDirectory() as td:
            image, loader = Path(td) / "BRZX", Path(td) / "loader"
            send = Mock()
            for target, signature, length, cut in (
                ("classic", b"BRX2", 1588, 1024),
                ("next", b"BRN2", 13470, 8197),
            ):
                full = bytearray(length)
                if target == "next":
                    full[12:14], full[8192:8197] = b"TM", b"BRL2\x08"
                image.write_bytes(_paired_payload(signature, full))
                for bad in (full[:cut], full[:-1], full + b"x", full[:-1] + b"x"):
                    loader.write_bytes(bad)
                    with self.subTest(target=target, size=len(bad)), self.assertRaises(ValueError):
                        send_server_update("192.0.2.1", image, loader=loader, target=target, sender=send)
                loader.write_bytes(full)
                image.write_bytes(_make_v2_payload(signature))
                with self.assertRaisesRegex(ValueError, "cannot verify"):
                    send_server_update("192.0.2.1", image, loader=loader, target=target, sender=send)
            send.assert_not_called()

    def test_pair_requires_its_own_receipt_even_on_a_same_version_reinstall(self):
        with tempfile.TemporaryDirectory() as td:
            image = self._write_update(Path(td) / "BRZX")
            loader = Path(td) / "loader"
            loader.write_bytes(b"loader")
            sent = []

            def send(_ip, paths, **options):
                if options["remote_names"] == ["BRZX"]:
                    caps = options["expected_capabilities"]
                    validate_transfer_plan(paths, {str(paths[0]): "BRZX"}, "classic", caps)
                    with self.assertRaisesRegex(ValueError, "ticket"):
                        validate_transfer_plan(paths, {str(paths[0]): "BRZX"})
                    sent.append(paths[0].read_bytes()[17:25])
                return TransferResult(True, "ACK")

            for reported in ("pairinactive", "pairdeadbeef", "pair1234abcd"):
                ready = ProbeResult(ProbeStatus.READY, "Ready", target="classic", version="1.3.0",
                                    capabilities=frozenset({"q3", reported}))
                with (
                    self.subTest(reported=reported),
                    patch("bridgezx.transfer.secrets.token_hex", return_value="1234abcd"),
                    patch("bridgezx.transfer.wait_until_ready", return_value=ready),
                ):
                    result = send_server_update(
                        "192.0.2.1", image, loader=loader, target="classic", sender=send,
                        expected_version="1.3.0",
                    )
                    self.assertEqual(result.ok, reported == "pair1234abcd")
                    if not result.ok:
                        self.assertTrue(result.outcome_unknown)
                        self.assertEqual(result.loader_receipt, "pair1234abcd")
            self.assertEqual(sent, [b"1234abcd"] * 3)
            self.assertEqual(image.read_bytes(), _paired_payload(b"BRX2", b"loader"))

    def test_final_check_waits_while_the_server_reopens_its_port(self):
        closed = ProbeResult(ProbeStatus.PORT_CLOSED, "Port 6144 unavailable")
        silent = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")
        ready = ProbeResult(
            ProbeStatus.READY, "Ready", target="classic", version="1.3.1"
        )
        with tempfile.TemporaryDirectory() as td:
            image = self._write_update(Path(td) / "BRZX")
            for replies, ok in (
                ([ready], True),
                ([closed, silent, ready], True),
                ([closed] * C.UPDATE_SETTLE_ATTEMPTS, False),
            ):
                with (
                    self.subTest(replies=len(replies)),
                    patch("bridgezx.transfer.probe", side_effect=replies) as probe_mock,
                    patch("bridgezx.transfer.time.sleep") as sleep,
                ):
                    result = send_server_update(
                        "192.0.2.1", image, target="classic", expected_version="1.3.1",
                        sender=lambda *_a, **_k: TransferResult(True, "ok"),
                    )
                    self.assertEqual((result.ok, result.outcome_unknown), (ok, not ok))
                    self.assertEqual(probe_mock.call_count, len(replies))
                    self.assertAlmostEqual(
                        sum(call.args[0] for call in sleep.call_args_list),
                        5 + 3 * (len(replies) - 1),
                    )

    def test_send_server_update_notes_staged_loader_on_payload_failure(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = self._write_update(Path(temp.name) / "BRZX")
        loader = Path(temp.name) / "loader.bin"
        loader.write_bytes(b"loader")
        outcomes = [
            TransferResult(True, "ok"),
            TransferResult(
                False,
                "Server rejected payload",
                files_failed=1,
                completed_with_errors=True,
            ),
        ]
        result = send_server_update(
            "192.0.2.1",
            path,
            target="classic",
            loader=loader,
            sender=lambda *_a, **_k: outcomes.pop(0),
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.completed_with_errors)
        self.assertIn("BRZX.LDR remains on the SD card", result.message)


class TestServerPayloadValidation(unittest.TestCase):
    @staticmethod
    def _write_payload(
        path: Path,
        size: int = 64,
        *,
        declared: int | None = None,
        signature: bytes = b"BRX2",
        opcode: int = 0xC3,
        entry: int | None = None,
        sec_crc_override: int | None = None,
    ) -> Path:
        data = _make_v2_payload(
            signature=signature,
            size=size,
            declared=declared,
            opcode=opcode,
            entry=entry,
            sec_crc_override=sec_crc_override,
        )
        path.write_bytes(data)
        return path

    def test_accepts_valid_payload(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX")
            validate_server_payload(path)

    def test_accepts_valid_next_payload(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZXN", signature=b"BRN2")
            validate_server_payload(path)

    def test_rejects_legacy_v1_payload_clearly(self):
        with tempfile.TemporaryDirectory() as td:
            for sig in (b"BRX1", b"BRN1"):
                path = self._write_payload(Path(td) / "BRZX", signature=sig)
                with self.assertRaisesRegex(ValueError, "legacy"):
                    validate_server_payload(path)

    def test_rejects_corrupt_section_crc(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", sec_crc_override=0x1234)
            with self.assertRaisesRegex(ValueError, "CRC mismatch"):
                validate_server_payload(path)

    def test_validates_zx0_compressed_section_bounds(self):
        import struct

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ram_ceiling = C.BRZX_PAYLOAD_ADDRESS + C.BRZX_PAYLOAD_RAM_MAX_BYTES

            def write_zx0(name: str, *, disk: int, raw: int, load_addr: int) -> Path:
                blob = b"\x55" * disk
                hdr_size = C.BRZX_PAYLOAD_HEADER_BYTES + C.BRZX_SECTION_ENTRY_BYTES
                total = hdr_size + disk
                hdr = struct.pack(
                    "<BH4sH4sHH8sBB",
                    0xC3, load_addr, b"BRX2", total, b"BLD1", 0, 0, bytes(8), 1, 0,
                )
                entry = struct.pack(
                    "<BBHHHHH",
                    0, 0x03, hdr_size, disk, load_addr, raw, crc16_ccitt_bytes(blob),
                )
                p = root / name
                p.write_bytes(hdr + entry + blob)
                return p

            validate_server_payload(
                write_zx0("ok", disk=40, raw=64, load_addr=ram_ceiling - 64 - C.BRZX_ZX0_INPLACE_DELTA)
            )
            with self.assertRaisesRegex(ValueError, "invalid sizes"):
                validate_server_payload(write_zx0("zero", disk=0, raw=64, load_addr=0x8080))
            with self.assertRaisesRegex(ValueError, "invalid sizes"):
                validate_server_payload(write_zx0("eq", disk=64, raw=64, load_addr=0x8080))
            with self.assertRaisesRegex(ValueError, "RAM bounds"):
                validate_server_payload(
                    write_zx0(
                        "over_delta",
                        disk=40,
                        raw=64,
                        load_addr=ram_ceiling - 64 - C.BRZX_ZX0_INPLACE_DELTA + 1,
                    )
                )

    def test_rejects_bad_signature(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", signature=b"NOPE")
            with self.assertRaisesRegex(ValueError, "BridgeZX/BridgeNext"):
                validate_server_payload(path)

    def test_z03_rejects_bad_flags_duplicate_unknown_and_overlap(self):
        import struct

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            def build_multi(name: str, sections: list[tuple[int, int, int, int]]) -> Path:
                # sections: (sec_id, sec_flags, load_addr, size) — uncompressed
                count = len(sections)
                hdr_size = C.BRZX_PAYLOAD_HEADER_BYTES + count * C.BRZX_SECTION_ENTRY_BYTES
                blobs = []
                entries = []
                off = hdr_size
                for sec_id, sec_flags, load_addr, size in sections:
                    blob = b"\x55" * size
                    blobs.append(blob)
                    entries.append(
                        struct.pack(
                            "<BBHHHHH",
                            sec_id, sec_flags, off, size, load_addr, size, crc16_ccitt_bytes(blob),
                        )
                    )
                    off += size
                hdr = struct.pack(
                    "<BH4sH4sHH8sBB",
                    0xC3, 0x8080, b"BRX2", off, b"BLD1", 0, 0, bytes(8), count, 0,
                )
                p = root / name
                p.write_bytes(hdr + b"".join(entries) + b"".join(blobs))
                return p

            with self.assertRaisesRegex(ValueError, "invalid flags"):
                validate_server_payload(
                    build_multi("snd_0d", [(0, 0x02, 0x8080, 64), (2, 0x0C, 0x9000, 32)])
                )
            with self.assertRaisesRegex(ValueError, "duplicate section id"):
                validate_server_payload(
                    build_multi("dup", [(0, 0x02, 0x8080, 64), (1, 0x04, 0x9000, 32), (1, 0x04, 0x9100, 32)])
                )
            with self.assertRaisesRegex(ValueError, "unknown section id"):
                validate_server_payload(
                    build_multi("unk", [(0, 0x02, 0x8080, 64), (5, 0x02, 0x9000, 32)])
                )
            with self.assertRaisesRegex(ValueError, "overlaps"):
                validate_server_payload(
                    build_multi("ovl", [(0, 0x02, 0x8080, 64), (1, 0x04, 0x80A0, 32)])
                )

    def test_rejects_bad_entry_opcode(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", opcode=0)
            with self.assertRaisesRegex(ValueError, "entry point"):
                validate_server_payload(path)

    def test_rejects_entry_outside_payload(self):
        with tempfile.TemporaryDirectory() as td:
            header_size = C.BRZX_PAYLOAD_HEADER_BYTES + C.BRZX_SECTION_ENTRY_BYTES
            core_len = 64 - header_size
            for entry in (
                C.BRZX_PAYLOAD_CORE_ADDRESS - 1,
                C.BRZX_PAYLOAD_CORE_ADDRESS + core_len,
            ):
                with self.subTest(entry=entry):
                    path = self._write_payload(Path(td) / "BRZX", entry=entry)
                    with self.assertRaisesRegex(ValueError, "entry point"):
                        validate_server_payload(path)

    def test_rejects_declared_length_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", size=64, declared=63)
            with self.assertRaisesRegex(ValueError, "declares 63 bytes"):
                validate_server_payload(path)

    def test_rejects_oversize_payload(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX"
            path.write_bytes(b"\xc3\x80\x80BRX2\xff\xff" + bytes(C.BRZX_PAYLOAD_MAX_BYTES - 8))
            with self.assertRaisesRegex(ValueError, str(C.BRZX_PAYLOAD_MAX_BYTES)):
                validate_server_payload(path)

    def test_next_payload_uses_next_target_limit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            validate_server_payload(
                self._write_payload(
                    root / "BRZXN",
                    size=C.BRZXN_PAYLOAD_MAX_BYTES,
                    signature=b"BRN2",
                )
            )
            path = root / "BRZXN_OVER"
            path.write_bytes(b"\xc3\x80\x80BRN2\xff\xff" + bytes(C.BRZXN_PAYLOAD_MAX_BYTES - 8))
            with self.assertRaisesRegex(ValueError, str(C.BRZXN_PAYLOAD_MAX_BYTES)):
                validate_server_payload(path)

    def test_rejects_truncated_header(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX"
            path.write_bytes(b"12345678")
            with self.assertRaisesRegex(ValueError, "27-byte"):
                validate_server_payload(path)

    def test_send_queue_rejects_invalid_brzx_before_network(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX"
            path.write_bytes(b"not an update" * 4)
            result = send_queue("192.0.2.1", [path], target="classic")
            self.assertFalse(result.ok)
            self.assertIn("BridgeZX/BridgeNext", result.message)

    def test_send_queue_rejects_wrong_target_brzx_update_before_connecting(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", signature=b"BRN2")
            with patch("bridgezx.transfer._connect") as connect:
                result = send_queue("192.0.2.1", [path], target="classic")
            self.assertFalse(result.ok)
            self.assertTrue(result.queue_invalid)
            self.assertIn("wrong target", result.message)
            connect.assert_not_called()

    def test_brzx_update_must_be_alone(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            update = self._write_payload(root / "BRZX")
            other = root / "A.TAP"
            other.write_bytes(b"A")
            names = {str(update): "BRZX", str(other): "A.TAP"}
            with self.assertRaisesRegex(ValueError, "must be sent alone"):
                validate_transfer_plan([update, other], names)

    def test_brzx_bin_is_a_normal_filename(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX.BIN"
            path.write_bytes(b"not an update")
            validate_transfer_plan([path], {str(path): "BRZX.BIN"})


class TestProbeStatus(unittest.TestCase):
    def test_flow_modes_satisfy_default_q3_probe_requirement(self):
        for capability in ("q3f", "q3f1k"):
            with self.subTest(capability=capability):
                sock = Mock()
                with (
                    patch("bridgezx.transfer._connect", return_value=sock),
                    patch(
                        "bridgezx.transfer._recv_probe_reply",
                        return_value=(
                            True,
                            2,
                            "next",
                            "1.1.3",
                            frozenset({capability}),
                        ),
                    ),
                ):
                    result = probe("192.0.2.1")
                self.assertEqual(result.status, ProbeStatus.READY)
                self.assertEqual(result.capabilities, frozenset({capability}))

    def test_connection_refused_means_port_unavailable(self):
        result = _connect_failure(
            OSError(errno.ECONNREFUSED, "Connection refused"), "192.168.0.2", 6144
        )
        self.assertEqual(result.status, ProbeStatus.PORT_CLOSED)
        self.assertEqual(result.message, "Port 6144 unavailable")

    def test_timeout_means_server_not_ready(self):
        result = _connect_failure(TimeoutError("timed out"), "192.168.0.2", 6144)
        self.assertEqual(result.status, ProbeStatus.NOT_RUNNING)
        self.assertEqual(result.message, "Server not ready")

    def test_port_bounds_are_rejected_before_connect(self):
        self.assertTrue(validate_port(1))
        self.assertTrue(validate_port(65535))
        for port in (-1, 0, 65536):
            with self.subTest(port=port):
                self.assertFalse(validate_port(port))
                self.assertEqual(
                    probe("127.0.0.1", port=port).status, ProbeStatus.ERROR
                )
                self.assertFalse(send_queue("127.0.0.1", [], port=port).ok)

    def test_recovery_retries_until_server_is_ready(self):
        waiting = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")
        ready = ProbeResult(ProbeStatus.READY, "Ready")
        with (
            patch("bridgezx.transfer.probe", side_effect=[waiting, ready]) as retry,
            patch("bridgezx.transfer.time.sleep") as sleep,
        ):
            self.assertIs(wait_until_ready("192.0.2.1", attempts=3), ready)
        self.assertEqual(retry.call_count, 2)
        sleep.assert_called_once()

    def test_recovery_can_be_cancelled_before_retry(self):
        waiting = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")
        cancel = Mock(side_effect=[False, True])
        with (
            patch("bridgezx.transfer.probe", return_value=waiting) as retry,
            patch("bridgezx.transfer.time.sleep") as sleep,
            self.assertRaisesRegex(InterruptedError, "Probe cancelled"),
        ):
            wait_until_ready("192.0.2.1", attempts=3, cancel=cancel)
        retry.assert_called_once()
        sleep.assert_not_called()

    def test_recovery_sleep_between_attempts_raises_interrupted_on_cancel(self):
        waiting = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")
        cancel = Mock(side_effect=[False, False, True])
        with (
            patch("bridgezx.transfer.probe", return_value=waiting) as retry,
            patch("bridgezx.transfer.time.sleep") as sleep,
            self.assertRaisesRegex(InterruptedError, "Probe cancelled"),
        ):
            wait_until_ready("192.0.2.1", attempts=3, retry_ms=100, cancel=cancel)
        retry.assert_called_once()
        sleep.assert_called_once_with(0.05)

    def test_update_restart_grace_precedes_first_probe(self):
        events = []
        ready = ProbeResult(ProbeStatus.READY, "Ready")

        def mark_probe(*_args, **_kwargs):
            events.append("probe")
            return ready

        with (
            patch("bridgezx.transfer.probe", side_effect=mark_probe),
            patch(
                "bridgezx.transfer.time.sleep",
                side_effect=lambda _seconds: events.append("sleep"),
            ),
        ):
            result = wait_until_ready("192.0.2.1", attempts=1, initial_delay_ms=50)
        self.assertIs(result, ready)
        self.assertEqual(events, ["sleep", "probe"])

    def test_update_restart_grace_is_cancelable_before_probe(self):
        cancel = Mock(return_value=True)
        with (
            patch("bridgezx.transfer.probe") as retry,
            patch("bridgezx.transfer.time.sleep") as sleep,
            self.assertRaisesRegex(InterruptedError, "Probe cancelled"),
        ):
            wait_until_ready(
                "192.0.2.1",
                initial_delay_ms=C.UPDATE_RESTART_GRACE_MS,
                cancel=cancel,
            )
        retry.assert_not_called()
        sleep.assert_not_called()


class TestSocketAbort(unittest.TestCase):
    @staticmethod
    def _address_info():
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("192.0.2.1", 6144))]

    def test_pending_connect_completes_without_closing_socket(self):
        sock = Mock()
        sock.connect_ex.return_value = errno.EINPROGRESS
        sock.getsockopt.return_value = 0
        active = []
        selector = Mock()
        selector.__enter__ = Mock(return_value=selector)
        selector.__exit__ = Mock(return_value=False)
        selector.select.return_value = [(Mock(), selectors.EVENT_WRITE)]
        with (
            patch(
                "bridgezx.transport.socket.getaddrinfo",
                return_value=self._address_info(),
            ),
            patch("bridgezx.transport.socket.socket", return_value=sock),
            patch("bridgezx.transport.selectors.DefaultSelector", return_value=selector),
        ):
            result = _connect("192.0.2.1", 6144, 1.0, active_sock=active)

        self.assertIs(result, sock)
        self.assertEqual(active, [sock])
        selector.register.assert_called_once_with(sock, selectors.EVENT_WRITE)
        self.assertEqual(sock.setblocking.call_args_list, [call(False), call(True)])
        sock.close.assert_not_called()

    def test_connect_publishes_socket_and_cancels_while_pending(self):
        sock = Mock()
        active = []
        cancel = Mock(side_effect=[False, False, True])
        selector = Mock()
        selector.__enter__ = Mock(return_value=selector)
        selector.__exit__ = Mock(return_value=False)
        selector.select.return_value = []

        def start_connect(address):
            self.assertEqual(address, ("192.0.2.1", 6144))
            self.assertEqual(active, [sock])
            return errno.EINPROGRESS

        sock.connect_ex.side_effect = start_connect
        with (
            patch(
                "bridgezx.transport.socket.getaddrinfo",
                return_value=self._address_info(),
            ),
            patch("bridgezx.transport.socket.socket", return_value=sock),
            patch("bridgezx.transport.selectors.DefaultSelector", return_value=selector),
            self.assertRaisesRegex(InterruptedError, "cancelled"),
        ):
            _connect(
                "192.0.2.1",
                6144,
                30.0,
                cancel=cancel,
                active_sock=active,
            )

        self.assertEqual(active, [])
        sock.close.assert_called_once_with()

    def test_reset_close_and_graceful_fallback(self):
        sock = Mock()
        _abort_socket(sock)
        level, option, value = sock.setsockopt.call_args.args
        self.assertEqual((level, option), (socket.SOL_SOCKET, socket.SO_LINGER))
        linger_format = "HH" if sys.platform == "win32" else "ii"
        self.assertEqual(struct.unpack(linger_format, value), (1, 0))
        sock.shutdown.assert_not_called()
        sock.close.assert_called_once_with()

        fallback = Mock()
        fallback.setsockopt.side_effect = OSError
        _abort_socket(fallback)
        fallback.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        fallback.close.assert_called_once_with()

    def test_session_helpers_are_owned_by_transport(self):
        from bridgezx import transport

        self.assertIs(_connect, transport._connect)
        self.assertIs(_abort_socket, transport._abort_socket)
        self.assertIs(_request_socket_shutdown, transport._request_socket_shutdown)
        self.assertIs(_set_sock_opts, transport._set_sock_opts)


class TestGuiLayerIndependence(unittest.TestCase):
    def test_gui_imports_engine_not_names_or_protocol(self):
        import ast

        src = Path(__file__).resolve().parents[1] / "bridgezx" / "gui" / "app.py"
        tree = ast.parse(src.read_text(encoding="utf-8"))
        imported: dict[str, list[str]] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = ("." * node.level) + (node.module or "")
                imported.setdefault(module, []).extend(
                    alias.name for alias in node.names
                )
        self.assertNotIn("names", imported)
        self.assertNotIn("..names", imported)
        self.assertNotIn("protocol", imported)
        self.assertNotIn("..protocol", imported)
        self.assertNotIn(
            "_request_socket_shutdown", imported.get("..transfer", [])
        )
        self.assertIn(
            "_request_socket_shutdown", imported.get("..transport", [])
        )
        for name in (
            "format_spectrum_size",
            "materialize_remote_paths",
            "build_remote_path_map",
        ):
            self.assertIn(name, imported.get("..transfer", []))
        self.assertNotIn("suffix_remote_component", imported.get("..transfer", []))
        self.assertNotIn("validate_remote_path", imported.get("..transfer", []))


class TestUniqueRequestedRemote(unittest.TestCase):
    def test_worker_skips_only_collision_that_exceeds_path_limit(self):
        with tempfile.TemporaryDirectory() as td:
            name = "g" * 121
            roots = [Path(td) / owner / name for owner in ("a", "b", "c")]
            for root in roots:
                root.mkdir(parents=True)
            bad = roots[1] / "bad.t"
            keep = roots[2] / "y"
            bad.write_bytes(b"B")
            keep.write_bytes(b"K")
            existing = [(str(roots[0] / "x"), f"{name}/x")]
            skipped: list[str] = []
            self.assertEqual(
                build_remote_path_map(roots[1:], existing=existing, skipped=skipped),
                [(keep.resolve(), f"{name}1/y")],
            )
            self.assertEqual(len(skipped), 1)
            self.assertIn("bad.t", skipped[0])
            self.assertIn("exceeds", skipped[0])
            with self.assertRaisesRegex(ValueError, "exceeds"):
                build_remote_path_map(roots[1:], existing=existing)

    def test_requested_aliases_continue_after_999_collisions(self):
        used = ["game.tap", *(f"game{index}.tap" for index in range(1, 1000))]
        planner = RequestedRemoteNames((f"/src/{name}", name) for name in used)
        self.assertEqual(planner.add("/other/game.tap", ["game.tap"]), "game1000.tap")

    def test_worker_plans_multiple_new_roots_against_existing_names_once(self):
        with tempfile.TemporaryDirectory() as td:
            roots = [Path(td) / owner / "games" for owner in ("a", "b", "c")]
            files = []
            for index, root in enumerate(roots):
                root.mkdir(parents=True)
                source = root / f"{index}.tap"
                source.write_bytes(b"G")
                files.append(source.resolve())
            existing = [(str(files[0]), "games/0.tap")]
            planned = build_remote_path_map(roots[1:], existing=existing)
            self.assertEqual(planned, [(files[1], "games1/1.tap"), (files[2], "games2/2.tap")])
            existing.extend((str(path), remote) for path, remote in planned)
            later = roots[1] / "later.tap"
            later.write_bytes(b"L")
            replanned = dict(build_remote_path_map([roots[1]], existing=existing))
            self.assertEqual(replanned[files[1]], "games1/1.tap")
            self.assertEqual(replanned[later.resolve()], "games1/later.tap")

    def test_incremental_homonymous_folders_keep_distinct_existing_destinations(self):
        existing = [("/a/games/0.tap", "games/0.tap")]
        planner = RequestedRemoteNames(existing)
        self.assertEqual(planner.add("/b/games/1.tap", ["games", "1.tap"]), "games1/1.tap")
        self.assertEqual(planner.add("/b/games/2.tap", ["games", "2.tap"]), "games1/2.tap")
        self.assertEqual(planner.add("/a/games/3.tap", ["games", "3.tap"]), "games/3.tap")
        self.assertEqual(planner.add("/a/games/0.tap", ["games9", "0.tap"]), "games/0.tap")

        next_import = RequestedRemoteNames(existing + [("/b/games/1.tap", "games1/1.tap")])
        self.assertEqual(next_import.add("/b/games/2.tap", ["games", "2.tap"]), "games1/2.tap")
        self.assertEqual(next_import.add("/c/games/4.tap", ["games", "4.tap"]), "games2/4.tap")

    def test_incremental_folder_identity_uses_components_not_prefixes(self):
        planner = RequestedRemoteNames([
            ("/a/games/main.tap", "games/main.tap"),
            ("/b/games/sub/main.tap", "games1/sub/main.tap"),
        ])
        self.assertEqual(
            planner.add("/b/games/sub/new.tap", ["sub", "new.tap"]),
            "games1/sub/new.tap",
        )
        self.assertEqual(
            planner.add("/a/games-extra/new.tap", ["games-extra", "new.tap"]),
            "games-extra/new.tap",
        )

    def test_rejected_incremental_names_do_not_reserve_folder_or_file_aliases(self):
        planner = RequestedRemoteNames([("/a/games/0.tap", "games/0.tap")], max_len=14)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            planner.add("/b/games/long.tap", ["games", "long.tap"])
        self.assertEqual(planner.add("/c/games/1.tap", ["games", "1.tap"]), "games1/1.tap")
        self.assertEqual(planner.add("/b/games/2.tap", ["games", "2.tap"]), "games2/2.tap")

        leaf = RequestedRemoteNames([("/a/long.tap", "long.tap")], max_len=8)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            leaf.add("/b/long.tap", ["long.tap"])
        self.assertEqual(leaf.add("/b/ok.tap", ["ok.tap"]), "ok.tap")

    def test_incremental_file_collision_preserves_queued_alias(self):
        planner = RequestedRemoteNames([("/a/source", "Game1.tap")])
        self.assertEqual(planner.add("/a/source", ["Other.tap"]), "Game1.tap")
        self.assertEqual(planner.add("/b/source", ["Game1.tap"]), "Game11.tap")

    def test_single_queue_name_allocation_keeps_its_suffix_limit(self):
        from bridgezx.names import unique_requested_remote

        used = {"x.tap", *(f"x{i}.tap" for i in range(1, 1000))}
        with self.assertRaisesRegex(ValueError, "Cannot resolve remote path"):
            unique_requested_remote("x.tap", used)

    def test_suffixes_exact_duplicates_without_respelling(self):
        from bridgezx.names import unique_requested_remote

        used = {"Game.tap"}
        self.assertEqual(unique_requested_remote("Game.tap", used), "Game1.tap")
        used.add("Game1.tap")
        self.assertEqual(unique_requested_remote("Game.tap", used), "Game2.tap")
        self.assertEqual(unique_requested_remote("Other.tap", used), "Other.tap")


class TestPayloadSend(unittest.TestCase):

    class Socket:
        def __init__(self):
            self.data = bytearray()
            self.chunks = []

        def settimeout(self, _timeout):
            pass

        def send(self, data):
            self.chunks.append(len(data))
            self.data.extend(data)
            return len(data)

    def test_q3f_waits_after_each_nonfinal_256_byte_block(self):
        payload = bytes(range(256)) * 2 + b"x"
        sock = self.Socket()
        confirmed = []
        with patch("bridgezx.transfer._recv_reply", return_value="ok") as recv:
            _send_flow_controlled_payload(
                sock,
                payload,
                expected_size=len(payload),
                stall_timeout_s=1.0,
                ack_timeout_s=1.0,
                on_ack=lambda: confirmed.append(len(sock.data)),
            )
        self.assertEqual(bytes(sock.data), payload)
        self.assertEqual(sock.chunks, [256, 256, 1])
        self.assertEqual(recv.call_count, 2)
        self.assertEqual(confirmed, [256, 512])

    def test_q3f1k_waits_after_each_nonfinal_1024_byte_block(self):
        payload = bytes(range(256)) * 8 + b"x"
        sock = self.Socket()
        with patch("bridgezx.transfer._recv_reply", return_value="ok") as recv:
            _send_flow_controlled_payload(
                sock,
                payload,
                expected_size=len(payload),
                stall_timeout_s=1.0,
                ack_timeout_s=1.0,
                block_bytes=C.LEGACY_FLOW_1K_BLOCK_BYTES,
            )
        self.assertEqual(bytes(sock.data), payload)
        self.assertEqual(sock.chunks, [1024, 1024, 1])
        self.assertEqual(recv.call_count, 2)

    def test_q3f1k_waits_for_receiver_credit_before_sending(self):
        payload = bytes(range(256)) * 4
        sock = self.Socket()
        confirmed = Mock()
        with patch("bridgezx.transfer._recv_reply", return_value="ok") as recv:
            _send_flow_controlled_payload(
                sock,
                payload,
                expected_size=len(payload),
                stall_timeout_s=1.0,
                ack_timeout_s=1.0,
                block_bytes=C.LEGACY_FLOW_1K_BLOCK_BYTES,
                wait_for_credit=True,
                on_ack=confirmed,
            )
        self.assertEqual(bytes(sock.data), payload)
        self.assertEqual(sock.chunks, [1024])
        recv.assert_called_once()
        confirmed.assert_not_called()

    def test_q3f1k_missing_receiver_credit_sends_no_payload(self):
        sock = self.Socket()
        with (
            patch("bridgezx.transfer._recv_reply", return_value="eof"),
            self.assertRaisesRegex(ConnectionError, r"credit unavailable \(eof\)"),
        ):
            _send_flow_controlled_payload(
                sock,
                b"payload",
                expected_size=7,
                stall_timeout_s=1.0,
                ack_timeout_s=1.0,
                block_bytes=C.LEGACY_FLOW_1K_BLOCK_BYTES,
                wait_for_credit=True,
            )
        self.assertEqual(sock.chunks, [])

    def test_q3f1k_remote_break_is_not_a_flow_control_error(self):
        sock = self.Socket()
        with (
            patch("bridgezx.transfer._recv_reply", return_value="cancelled"),
            self.assertRaisesRegex(InterruptedError, "cancelled on Spectrum"),
        ):
            _send_flow_controlled_payload(
                sock,
                b"payload",
                expected_size=7,
                stall_timeout_s=1.0,
                ack_timeout_s=1.0,
                block_bytes=C.LEGACY_FLOW_1K_BLOCK_BYTES,
                wait_for_credit=True,
            )

    def test_sends_only_declared_size_if_file_grows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "growing.bin"
            path.write_bytes(b"abcdef")
            sock = self.Socket()
            _send_file_payload(sock, path, expected_size=3, stall_timeout_s=1.0)
            self.assertEqual(bytes(sock.data), b"abc")

    def test_queue_restats_before_file_header_and_rejects_growth(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "growing.bin"
            path.write_bytes(b"abc")
            sock = Mock()

            def connect_after_growth(*_args, **_kwargs):
                path.write_bytes(b"abcdef")
                return sock

            with (
                patch(
                    "bridgezx.transfer._handshake",
                    return_value=frozenset({"q3"}),
                ),
                patch(
                    "bridgezx.transfer._connect",
                    side_effect=connect_after_growth,
                ),
                patch("bridgezx.transfer._send_all") as send_all,
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                patch("bridgezx.transfer._send_file_payload") as send_payload,
                patch("bridgezx.transfer._notify_operation_cancel"),
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    remote_names=["GROWING.BIN"],
                    target="classic",
                )

            self.assertFalse(result.ok)
            self.assertFalse(result.outcome_unknown)
            self.assertIn("changed while preparing", result.message)
            self.assertEqual(send_all.call_count, 1)  # manifest only
            send_payload.assert_not_called()

    def test_rejects_eof_before_declared_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "short.bin"
            path.write_bytes(b"abc")
            with self.assertRaisesRegex(OSError, "changed during transfer"):
                _send_file_payload(
                    self.Socket(), path, expected_size=4, stall_timeout_s=1.0
                )

    def test_mid_payload_local_change_cancels_the_accepted_operation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shrinking.bin"
            path.write_bytes(b"abc")
            with (
                patch("bridgezx.transfer._connect", return_value=Mock()),
                patch(
                    "bridgezx.transfer._handshake",
                    return_value=frozenset({"q3"}),
                ),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=_LocalFileChanged(
                        "shrinking.bin changed during transfer"
                    ),
                ),
                patch("bridgezx.transfer._notify_operation_cancel") as notify,
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    remote_names=["SHRINK.BIN"],
                    target="classic",
                )

            self.assertFalse(result.ok)
            self.assertFalse(result.outcome_unknown)
            self.assertIn("Queue changed while sending", result.message)
            notify.assert_called_once()

    def test_cancel_notification_retries_after_an_unanswered_attempt(self):
        sockets = [Mock(), Mock()]
        with (
            patch("bridgezx.transfer._connect", side_effect=sockets) as connect,
            patch("bridgezx.transfer._send_all") as send_all,
            patch(
                "bridgezx.transfer._recv_reply", side_effect=["timeout", "ok"]
            ) as recv_reply,
            patch("bridgezx.transfer.time.sleep"),
        ):
            _notify_operation_cancel("192.0.2.1", C.LAIN_PORT, 0x10203040)

        self.assertEqual(connect.call_count, 2)
        self.assertEqual(send_all.call_count, 2)
        self.assertEqual(recv_reply.call_count, 2)
        for sock in sockets:
            sock.close.assert_called_once_with()


class TestDeveloperCommands(unittest.TestCase):
    def test_cli_forwards_destination_to_transfer_engine(self):
        with (
            patch(
                "bridgezx.cli.send_queue",
                return_value=TransferResult(True, "sent"),
            ) as send,
            patch("bridgezx.cli.remember_ip"),
            patch("builtins.print"),
        ):
            exit_code = cmd_send(
                "192.0.2.1",
                ["a.tap"],
                C.LAIN_PORT,
                quiet=True,
                destination="GAMES/ARCADE",
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(send.call_args.kwargs["destination"], "GAMES/ARCADE")

    def test_cli_keyboard_interrupt_returns_130_without_traceback(self):
        with (
            patch("bridgezx.cli.send_queue", side_effect=KeyboardInterrupt),
            patch("builtins.print") as output,
        ):
            exit_code = cmd_send("192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=True)

        self.assertEqual(exit_code, 130)
        output.assert_called_once_with(
            "interrupted: transfer cancelled", file=sys.stderr
        )

    def test_cli_interrupted_unknown_returns_130(self):
        with (
            patch(
                "bridgezx.cli.send_queue",
                side_effect=KeyboardInterrupt("Outcome unknown after interruption"),
            ),
            patch("builtins.print") as output,
        ):
            exit_code = cmd_send("192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=True)

        self.assertEqual(exit_code, 130)
        output.assert_called_once_with(
            "uncertain: Outcome unknown after interruption", file=sys.stderr
        )

    def test_cli_labels_unknown_outcome(self):
        result = TransferResult(
            False,
            "file may have been installed",
            outcome_unknown=True,
        )
        with (
            patch("bridgezx.cli.send_queue", return_value=result),
            patch("builtins.print") as output,
        ):
            exit_code = cmd_send("192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=True)

        self.assertEqual(exit_code, 1)
        output.assert_called_once_with(
            "uncertain: file may have been installed", file=sys.stderr
        )

    def test_update_is_available_in_root_help(self):
        parser = _build_parser()
        root_help = parser.format_help()
        self.assertIn("update", root_help)
        self.assertIn("Update server payload", root_help)
        self.assertEqual(
            parser.parse_args(["update", "192.0.2.1", "server.bin"]).cmd, "update"
        )

    def test_mac_bundle_is_resigned_after_version_metadata_changes(self):
        script = (ROOT / "scripts/build.py").read_text(encoding="utf-8")
        metadata = script.index("def _set_macos_bundle_version")
        resign = script.index('"codesign", "--force"')
        verify = script.index('"codesign", "--verify"')
        install = script.rindex("_install_macos_bundle(root, bundle)")

        self.assertLess(metadata, resign)
        self.assertLess(resign, verify)
        self.assertLess(verify, install)
        self.assertIn('"encodings.idna"', script)

    def test_cli_ascii_description_stream_reconfigure_and_no_pyside6(self):
        parser = _build_parser()
        self.assertNotIn("—", parser.description or "")
        self.assertIn("--", parser.description or "")

        out_stream = Mock(spec=["reconfigure", "write", "flush"])
        err_stream = Mock(spec=["reconfigure", "write", "flush"])
        with (
            patch.object(cli.sys, "stdout", out_stream),
            patch.object(cli.sys, "stderr", err_stream),
            patch.object(cli, "cmd_history", return_value=0),
        ):
            self.assertEqual(cli.main(["history"]), 0)
        out_stream.reconfigure.assert_called_once_with(errors="replace")
        err_stream.reconfigure.assert_called_once_with(errors="replace")

        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, bridgezx.cli as c; "
                "assert 'PySide6' not in sys.modules; "
                "c._build_parser().parse_args(['history'])",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_cmd_send_and_update_finish_progress_line_and_do_not_duplicate_summary(self):
        summary = "1 file(s) sent (4 bytes) in 0.1s"

        def fake_send(_ip, _paths, *, progress=None, **_kw):
            progress("[ 50%] 1/1 A.TAP  2/4 B  1.0 KB/s")
            progress("OK A.TAP")
            progress(summary)
            return TransferResult(True, summary)

        events = []

        def fake_print(msg):
            events.append(("print", msg))

        def fake_finish():
            events.append(("finish",))

        with (
            patch("bridgezx.cli.send_queue", side_effect=fake_send),
            patch("bridgezx.cli.default_progress_printer", side_effect=fake_print),
            patch("bridgezx.cli.finish_progress_line", side_effect=fake_finish),
            patch("bridgezx.cli.remember_ip"),
            patch("builtins.print") as stdout_print,
        ):
            self.assertEqual(cmd_send("192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=False), 0)
        self.assertEqual(
            events,
            [
                ("print", "[ 50%] 1/1 A.TAP  2/4 B  1.0 KB/s"),
                ("finish",),
                ("print", "OK A.TAP"),
                ("print", summary),
            ],
        )
        stdout_print.assert_not_called()

        events.clear()
        with tempfile.TemporaryDirectory() as td:
            image = Path(td) / "brzx.bin"
            image.write_bytes(_make_v2_payload(b"BRX2"))

            def fake_update(_ip, _payload, *, progress=None, **_kw):
                progress("[100%] 1/1 BRZX  32/32 B  1.0 KB/s")
                progress("Update delivered (32 bytes) in 0.1s; server reachable after restart")
                progress("Final check passed: server 1.2.1 ready")
                return TransferResult(
                    True,
                    "Update delivered (32 bytes) in 0.1s; server reachable after restart",
                )

            with (
                patch("bridgezx.cli.send_server_update", side_effect=fake_update),
                patch("bridgezx.cli.default_progress_printer", side_effect=fake_print),
                patch("bridgezx.cli.finish_progress_line", side_effect=fake_finish),
                patch("bridgezx.cli.remember_ip"),
                patch("builtins.print") as stdout_print,
            ):
                self.assertEqual(
                    cli.cmd_update("192.0.2.1", str(image), C.LAIN_PORT, payload_only=True),
                    0,
                )
            self.assertEqual(
                events,
                [
                    ("print", "[100%] 1/1 BRZX  32/32 B  1.0 KB/s"),
                    ("finish",),
                    ("print", "Update delivered (32 bytes) in 0.1s; server reachable after restart"),
                    ("print", "Final check passed: server 1.2.1 ready"),
                ],
            )
            stdout_print.assert_not_called()


if __name__ == "__main__":
    unittest.main()
