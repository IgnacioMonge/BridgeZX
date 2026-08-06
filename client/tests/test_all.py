"""Stdlib unittest suite (no pytest required)."""

from __future__ import annotations

import errno
import io
import socket
import struct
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
from bridgezx.config import load_config, remember_ip, save_config
from bridgezx.crc import crc16_ccitt_bytes, crc16_ccitt_file, crc16_ccitt_update
from bridgezx.names import normalize_filename, resolve_filename_collisions
from bridgezx.protocol import (
    QUEUE_MANIFEST_SIZE_BYTES,
    QUEUE_MANIFEST_VERSION,
    build_file_frame,
    build_queue_manifest_payload,
    build_manifest_frame,
    is_lain_ack,
    is_lain_file_error,
    lain_data_header,
    lain_handshake_packet,
)
from bridgezx.transfer import (
    ProbeResult,
    ProbeStatus,
    TransferResult,
    _abort_socket,
    _connect,
    _parse_probe_reply,
    _recv_probe_reply,
    _recv_reply,
    _send_file_payload,
    collect_paths,
    send_queue,
    _connect_failure,
    probe,
    validate_port,
    validate_queue,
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

    def test_file(self):
        data = b"BridgeZX" * 100
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(data)
            path = fh.name
        try:
            self.assertEqual(crc16_ccitt_file(path), crc16_ccitt_bytes(data))
        finally:
            Path(path).unlink(missing_ok=True)


class TestNames(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_filename("/tmp/hello.tap"), "HELLO.TAP")
        self.assertEqual(normalize_filename("/tmp/verylongname.bas"), "VERYLONG.BAS")
        self.assertEqual(
            normalize_filename("/tmp/Qatar Airways - Itinerario de vuelo.pdf"),
            "QATAR_AI.PDF",
        )

    def test_collisions(self):
        paths = ["/a/GAME.TAP", "/b/GAME.TAP"]
        names = resolve_filename_collisions(paths)
        self.assertNotEqual(names[paths[0]], names[paths[1]])

    def test_99_collisions_are_unique(self):
        paths = [f"/{index:02d}/GAME.TAP" for index in range(99)]
        names = resolve_filename_collisions(paths)
        self.assertEqual(len(names), 99)
        self.assertEqual(len(set(names.values())), 99)

    def test_accents(self):
        paths = ["/tmp/FOO.É", "/tmp/FOO.È"]
        names = resolve_filename_collisions(paths)
        self.assertNotEqual(names[paths[0]], names[paths[1]])

    def test_extension_and_base_edges(self):
        self.assertEqual(normalize_filename("/tmp/   "), "FILE")
        self.assertEqual(normalize_filename("disk.t@p"), "DISK.T_P")
        self.assertEqual(normalize_filename("disk.abcdef"), "DISK.ABC")
        self.assertEqual(normalize_filename("123456789.tap", 12), "12345612.TAP")


class TestLocalInputs(unittest.TestCase):
    def test_collect_paths_expands_file_and_directory_and_rejects_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            direct = root / "direct.tap"
            direct.write_bytes(b"D")
            folder = root / "folder"
            nested = folder / "nested"
            nested.mkdir(parents=True)
            first = folder / "a.tap"
            second = nested / "b.tap"
            first.write_bytes(b"A")
            second.write_bytes(b"B")

            self.assertEqual(
                collect_paths([direct, folder]),
                [direct.resolve(), first.resolve(), second.resolve()],
            )
            with self.assertRaisesRegex(FileNotFoundError, "missing.tap"):
                collect_paths([root / "missing.tap"])

    def test_validate_queue_boundaries(self):
        with self.assertRaisesRegex(ValueError, "No files"):
            validate_queue([])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "file.bin"
            path.write_bytes(b"A")
            validate_queue([path] * C.MAX_QUEUE_FILES)
            with self.assertRaisesRegex(ValueError, "Queue limit"):
                validate_queue([path] * (C.MAX_QUEUE_FILES + 1))

            path.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "empty"):
                validate_queue([path])

            two_mib = 2 * 1024 * 1024
            self.assertEqual(C.MAX_SINGLE_FILE_BYTES, two_mib)
            with path.open("wb") as stream:
                stream.truncate(two_mib)
            validate_queue([path])
            with path.open("wb") as stream:
                stream.truncate(two_mib + 1)
            with self.assertRaisesRegex(ValueError, "2 MB limit"):
                validate_queue([path])


class TestConfigAndCli(unittest.TestCase):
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

    def test_cmd_update_explicit_image_preserves_bytes_and_legacy_call(self):
        payload = b"explicit payload"
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "custom.bin"
            source.write_bytes(payload)
            sent = {}

            def capture_send(ip, paths, port, *, quiet):
                sent.update(ip=ip, path=Path(paths[0]), port=port, quiet=quiet)
                sent["bytes"] = sent["path"].read_bytes()
                return 0

            with (
                patch.object(cli, "validate_server_payload") as validate,
                patch.object(cli, "cmd_send", side_effect=capture_send) as send,
                patch("builtins.print"),
            ):
                self.assertEqual(cli.cmd_update("192.0.2.1", str(source), 7000), 0)

            validate.assert_called_once_with(source.resolve())
            send.assert_called_once_with(
                "192.0.2.1", [str(sent["path"])], 7000, quiet=False
            )
            self.assertEqual(sent["path"].name, "BRZX")
            self.assertEqual(sent["bytes"], payload)

    def test_cmd_update_default_paths_select_target(self):
        payload = b"default payload"
        repo_root = Path(cli.__file__).resolve().parents[2]
        for target, relative in (
            ("classic", Path("server/build/brzx.bin")),
            ("next", Path("server/build/next/brzxn.bin")),
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as td:
                sent = {}
                expected = repo_root / relative

                def copy_payload(source, destination):
                    sent["source"] = Path(source)
                    Path(destination).write_bytes(payload)

                def capture_send(_ip, paths, _port, *, quiet):
                    sent["path"] = Path(paths[0])
                    sent["bytes"] = sent["path"].read_bytes()
                    self.assertFalse(quiet)
                    return 0

                with (
                    patch("pathlib.Path.is_file", return_value=True),
                    patch(
                        "pathlib.Path.stat",
                        return_value=SimpleNamespace(st_size=len(payload)),
                    ),
                    patch("shutil.copy2", side_effect=copy_payload),
                    patch.object(cli, "validate_server_payload"),
                    patch.object(cli, "cmd_send", side_effect=capture_send),
                    patch("builtins.print"),
                ):
                    self.assertEqual(
                        cli.cmd_update("192.0.2.1", None, 7000, target=target), 0
                    )

                self.assertEqual(sent["source"], expected)
                self.assertEqual(sent["path"].name, "BRZX")
                self.assertEqual(sent["bytes"], payload)

    def test_save_config_replaces_atomically_and_cleans_temporary(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(
            "os.environ", {"XDG_CONFIG_HOME": td}
        ):
            save_config({"last_ip": "192.0.2.9", "ip_history": []})
            path = Path(td) / "bridgezx" / "config.json"
            self.assertEqual(load_config()["last_ip"], "192.0.2.9")
            self.assertFalse(any(item.name.endswith(".tmp") for item in path.parent.iterdir()))

    def test_save_config_failure_preserves_old_file_and_cleans_temporary(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(
            "os.environ", {"XDG_CONFIG_HOME": td}
        ):
            path = Path(td) / "bridgezx" / "config.json"
            path.parent.mkdir(parents=True)
            path.write_text('{"last_ip": "old"}\n', encoding="utf-8")
            with patch("bridgezx.config.os.replace", side_effect=OSError("replace")):
                with self.assertRaisesRegex(OSError, "replace"):
                    save_config({"last_ip": "new", "ip_history": []})
            self.assertEqual(path.read_text(encoding="utf-8"), '{"last_ip": "old"}\n')
            self.assertFalse(any(item.name.endswith(".tmp") for item in path.parent.iterdir()))

    def test_remember_ip_deduplicates_caps_history_and_updates_last_ip(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(
            "os.environ", {"XDG_CONFIG_HOME": td}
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

    def test_ip_from_history_prefers_last_then_first_and_rejects_empty(self):
        cases = (
            ({"last_ip": " 192.0.2.1 ", "ip_history": ["192.0.2.2"]}, "192.0.2.1"),
            ({"last_ip": "", "ip_history": [" 192.0.2.2 "]}, "192.0.2.2"),
        )
        for cfg, expected in cases:
            with self.subTest(cfg=cfg), patch.object(cli, "load_config", return_value=cfg):
                self.assertEqual(cli._ip_from_history(), expected)
        with patch.object(cli, "load_config", return_value={}), self.assertRaisesRegex(
            SystemExit, "No IP given"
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
    def test_handshake(self):
        pkt = lain_handshake_packet("PING")
        self.assertEqual(pkt[:4], b"LAIN")
        self.assertEqual(pkt[4:10], b"\x00" * 6)
        self.assertEqual(pkt[10:12], b"FN")
        self.assertEqual(pkt[15:], b"PING")
        self.assertEqual(len(pkt), 19)

    def test_header_endian(self):
        hdr = lain_data_header(1000, 0xABCD, 2, 5, "TEST.TAP")
        self.assertEqual(struct.unpack_from("<I", hdr, 4)[0], 1000)
        self.assertEqual(struct.unpack_from("<H", hdr, 8)[0], 0xABCD)

    def test_ack(self):
        self.assertTrue(is_lain_ack(text="OK\r\n"))
        self.assertTrue(is_lain_ack(data=bytes([6])))
        self.assertFalse(is_lain_ack(text="BOOK"))
        self.assertFalse(is_lain_ack(text="OKAY"))

    def test_file_error(self):
        self.assertTrue(is_lain_file_error(text="ER\r\n"))
        self.assertTrue(is_lain_file_error(text="ER"))
        self.assertTrue(is_lain_file_error(text="ER", data=b"ER"))
        self.assertFalse(is_lain_file_error(text="OK\r\n"))
        self.assertFalse(is_lain_file_error(text="ERROR"))

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "a.tap"
            p2 = Path(td) / "b.bas"
            p1.write_bytes(b"AAAA")
            p2.write_bytes(b"BBBBBB")
            total = 10
            hdr, body = build_manifest_frame([p1, p2], total)
            self.assertEqual(body[:4], b"BRXQ")
            self.assertEqual(body[4], QUEUE_MANIFEST_VERSION)
            self.assertEqual(body[5], 2)
            self.assertEqual(body[19 : 19 + QUEUE_MANIFEST_SIZE_BYTES], b"4B    ")
            self.assertEqual(struct.unpack_from("<H", hdr, 8)[0], crc16_ccitt_bytes(body))
            fhdr, plen, crc = build_file_frame(p1, spectrum_name="A.TAP", index=1, total=2)
            self.assertEqual(plen, 4)
            self.assertEqual(struct.unpack_from("<H", fhdr, 8)[0], crc)

    def test_manifest_blank_filename_uses_fallback(self):
        body = build_queue_manifest_payload([Path("   ")], 1, sizes=[1])
        self.assertEqual(body[25], 4)
        self.assertEqual(body[26:30], b"FILE")

    def test_manifest_accepts_captured_sizes_without_statting_paths(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "missing.tap"
            body = build_queue_manifest_payload([path], 7, sizes=[7])
            self.assertEqual(body[19:25], b"7B    ")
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

        expected = (True, "classic", "1.2.3")
        self.assertEqual(
            _recv_probe_reply(
                ReplySocket([b"OK\r\nBRI", b"DGEZX/1 classic 1.2.3\r\n"]), 1.0
            ),
            expected,
        )
        self.assertEqual(_parse_probe_reply(b"OK\r\n"), (True, None, None))
        self.assertEqual(
            _parse_probe_reply(b"OK\r\nBRIDGEZX/1 next 2.0.0\r\n"),
            (True, "next", "2.0.0"),
        )
        self.assertEqual(
            _parse_probe_reply(b"OK\r\nBRIDGEZX/1 classic bad\r\n"),
            (False, None, None),
        )

    def test_manifest_er_is_not_reported_as_timeout(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._recv_reply", side_effect=("ok", "er")),
            ):
                result = send_queue("192.0.2.1", [path])
            self.assertFalse(result.ok)
            self.assertEqual(result.message, "Manifest rejected by Spectrum")

    def test_file_er_makes_completed_queue_fail(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok", "er"),
                ),
            ):
                result = send_queue("192.0.2.1", [path])
            self.assertFalse(result.ok)
            self.assertEqual(result.files_sent, 0)
            self.assertEqual(result.files_failed, 1)

    def test_three_file_errors_do_not_abort_queue(self):
        with tempfile.TemporaryDirectory() as td:
            paths = []
            for index in range(4):
                path = Path(td) / f"file{index}.tap"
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
                    side_effect=("ok", "ok", "er", "er", "er", "ok"),
                ),
            ):
                result = send_queue("192.0.2.1", paths)

            self.assertFalse(result.ok)
            self.assertEqual(result.files_failed, 3)
            self.assertEqual(result.files_sent, 1)
            self.assertEqual(result.bytes_sent, 4)

    def test_prepared_size_is_used_when_file_changes_before_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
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
                captured["frame"] = build_manifest_frame(*args, **kwargs)
                return captured["frame"]

            with (
                patch("bridgezx.transfer.build_file_frame", side_effect=prepare),
                patch("bridgezx.transfer.build_manifest_frame", side_effect=manifest),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok", "ok"),
                ),
            ):
                result = send_queue("192.0.2.1", [path])

            self.assertTrue(result.ok)
            _header, body = captured["frame"]
            self.assertEqual(body[19:25], b"1B    ")

    def test_file_headers_are_prepared_before_handshake(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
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
                    side_effect=lambda *args, **kwargs: events.append("handshake"),
                ),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._send_file_payload"),
                patch(
                    "bridgezx.transfer._recv_reply",
                    side_effect=("ok", "ok"),
                ),
            ):
                result = send_queue("192.0.2.1", [path])

            self.assertTrue(result.ok)
            self.assertLess(events.index("prepare"), events.index("handshake"))

    def test_header_preparation_remains_cancellable(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            cancelled = False

            def prepare(*args, **kwargs):
                nonlocal cancelled
                result = build_file_frame(*args, **kwargs)
                cancelled = True
                return result

            with (
                patch("bridgezx.transfer.build_file_frame", side_effect=prepare),
                patch("bridgezx.transfer._handshake") as handshake,
                self.assertRaisesRegex(InterruptedError, "cancelled"),
            ):
                send_queue(
                    "192.0.2.1",
                    [path],
                    cancel=lambda: cancelled,
                )

            handshake.assert_not_called()

    @staticmethod
    def _complete_payload(_sock, _path, *, expected_size, on_chunk, **_kwargs):
        on_chunk(expected_size)

    def test_missing_file_ack_is_an_unknown_outcome(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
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
                    side_effect=("ok", "ok", None),
                ),
            ):
                result = send_queue("192.0.2.1", [path])

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)
            self.assertIn("may have been installed", result.message)

    def test_file_reply_link_failures_are_unknown_after_complete_payload(self):
        for status in ("timeout", "eof", "oserror"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as td:
                path = Path(td) / "a.tap"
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
                        side_effect=("ok", "ok", status),
                    ),
                ):
                    result = send_queue("192.0.2.1", [path])
                self.assertFalse(result.ok)
                self.assertTrue(result.outcome_unknown)

    def test_keyboard_interrupt_before_payload_propagates_without_install_claim(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            with (
                patch(
                    "bridgezx.transfer.build_file_frame",
                    side_effect=KeyboardInterrupt,
                ),
                patch("bridgezx.transfer._handshake") as handshake,
                self.assertRaises(KeyboardInterrupt),
            ):
                send_queue("192.0.2.1", [path])
            handshake.assert_not_called()

    def test_keyboard_interrupt_during_header_aborts_socket(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._handshake"),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch(
                    "bridgezx.transfer._send_all",
                    side_effect=(None, KeyboardInterrupt()),
                ),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                self.assertRaises(KeyboardInterrupt),
            ):
                send_queue("192.0.2.1", [path])
            self.assertTrue(
                any(call_args.args[:2] == (socket.SOL_SOCKET, socket.SO_LINGER)
                    for call_args in sock.setsockopt.call_args_list)
            )

    def test_keyboard_interrupt_during_partial_payload_aborts_socket(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._handshake"),
                patch("bridgezx.transfer._connect", return_value=sock),
                patch("bridgezx.transfer._send_all"),
                patch("bridgezx.transfer._recv_reply", return_value="ok"),
                patch(
                    "bridgezx.transfer._send_file_payload",
                    side_effect=KeyboardInterrupt(),
                ),
                self.assertRaises(KeyboardInterrupt),
            ):
                send_queue("192.0.2.1", [path])
            self.assertTrue(
                any(call_args.args[:2] == (socket.SOL_SOCKET, socket.SO_LINGER)
                    for call_args in sock.setsockopt.call_args_list)
            )

    def test_keyboard_interrupt_after_payload_is_unknown_and_aborts_socket(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
            path.write_bytes(b"A")
            sock = Mock()
            with (
                patch("bridgezx.transfer._handshake"),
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
                send_queue("192.0.2.1", [path])
            self.assertTrue(
                any(call_args.args[:2] == (socket.SOL_SOCKET, socket.SO_LINGER)
                    for call_args in sock.setsockopt.call_args_list)
            )

    def test_cancel_while_waiting_for_file_ack_is_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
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
                        "ok",
                        InterruptedError("Transfer cancelled"),
                    ),
                ),
            ):
                result = send_queue("192.0.2.1", [path])

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)

    def test_cancel_from_final_progress_callback_is_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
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
                    progress_info=cancel_after_final_send,
                )

            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)

    def test_cancel_after_ack_does_not_overwrite_success(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.tap"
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
                    side_effect=("ok", "ok", "ok"),
                ),
            ):
                result = send_queue(
                    "192.0.2.1",
                    [path],
                    progress_info=cancel_after_ack,
                )

            self.assertTrue(result.ok)
            self.assertFalse(result.outcome_unknown)


class TestUpdateActivation(unittest.TestCase):
    @staticmethod
    def _write_update(path: Path) -> Path:
        size = 32
        data = bytearray(size)
        data[0] = 0xC3
        data[1:3] = (
            C.BRZX_PAYLOAD_ADDRESS + C.BRZX_PAYLOAD_HEADER_BYTES
        ).to_bytes(2, "little")
        data[3:7] = b"BRX1"
        data[7:9] = size.to_bytes(2, "little")
        path.write_bytes(data)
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
                side_effect=("ok", "ok", "ok"),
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
                expected_target=expected_target,
                expected_version=expected_version,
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
        )

    def test_update_without_post_reload_probe_is_unconfirmed(self):
        result, _wait = self._send_update(
            ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.outcome_unknown)
        self.assertIn("installed", result.message)
        self.assertIn("reachability", result.message)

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
            patch("bridgezx.transfer._send_all"),
            patch(
                "bridgezx.transfer._send_file_payload",
                side_effect=self._complete_payload,
            ),
            patch(
                "bridgezx.transfer._recv_reply",
                side_effect=("ok", "ok", "er"),
            ),
            patch("bridgezx.transfer.wait_until_ready") as wait,
        ):
            result = send_queue("192.0.2.1", [path])
        self.assertFalse(result.ok)
        self.assertEqual(result.files_failed, 1)
        self.assertNotIn("Update delivered", result.message)
        wait.assert_not_called()


class TestServerPayloadValidation(unittest.TestCase):
    @staticmethod
    def _write_payload(
        path: Path,
        size: int = 32,
        *,
        declared: int | None = None,
        signature: bytes = b"BRX1",
        opcode: int = 0xC3,
        entry: int | None = None,
    ) -> Path:
        data = bytearray(size)
        data[0] = opcode
        data[1:3] = (
            C.BRZX_PAYLOAD_ADDRESS + C.BRZX_PAYLOAD_HEADER_BYTES
            if entry is None
            else entry
        ).to_bytes(2, "little")
        data[3:7] = signature
        data[7:9] = (size if declared is None else declared).to_bytes(2, "little")
        path.write_bytes(data)
        return path

    def test_accepts_valid_payload(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX")
            validate_server_payload(path)

    def test_accepts_valid_next_payload(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZXN", signature=b"BRN1")
            validate_server_payload(path)

    def test_rejects_bad_signature(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", signature=b"NOPE")
            with self.assertRaisesRegex(ValueError, "BridgeZX/BridgeNext"):
                validate_server_payload(path)

    def test_rejects_bad_entry_opcode(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", opcode=0)
            with self.assertRaisesRegex(ValueError, "entry point"):
                validate_server_payload(path)

    def test_rejects_entry_outside_payload(self):
        with tempfile.TemporaryDirectory() as td:
            for entry in (
                C.BRZX_PAYLOAD_ADDRESS + C.BRZX_PAYLOAD_HEADER_BYTES - 1,
                C.BRZX_PAYLOAD_ADDRESS + 32,
            ):
                with self.subTest(entry=entry):
                    path = self._write_payload(Path(td) / "BRZX", entry=entry)
                    with self.assertRaisesRegex(ValueError, "entry point"):
                        validate_server_payload(path)

    def test_rejects_declared_length_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(Path(td) / "BRZX", size=32, declared=31)
            with self.assertRaisesRegex(ValueError, "declares 31 bytes"):
                validate_server_payload(path)

    def test_rejects_oversize_payload(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._write_payload(
                Path(td) / "BRZX", size=C.BRZX_PAYLOAD_MAX_BYTES + 1
            )
            with self.assertRaisesRegex(ValueError, str(C.BRZX_PAYLOAD_MAX_BYTES)):
                validate_server_payload(path)

    def test_next_payload_uses_larger_target_limit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            validate_server_payload(
                self._write_payload(
                    root / "BRZXN",
                    size=C.BRZXN_PAYLOAD_MAX_BYTES,
                    signature=b"BRN1",
                )
            )
            path = self._write_payload(
                root / "BRZXN",
                size=C.BRZXN_PAYLOAD_MAX_BYTES + 1,
                signature=b"BRN1",
            )
            with self.assertRaisesRegex(ValueError, str(C.BRZXN_PAYLOAD_MAX_BYTES)):
                validate_server_payload(path)

    def test_rejects_truncated_header(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX"
            path.write_bytes(b"12345678")
            with self.assertRaisesRegex(ValueError, "9-byte"):
                validate_server_payload(path)

    def test_send_queue_rejects_invalid_brzx_before_network(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "BRZX"
            path.write_bytes(b"not an update")
            result = send_queue("192.0.2.1", [path])
            self.assertFalse(result.ok)
            self.assertIn("BridgeZX/BridgeNext", result.message)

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
                self.assertEqual(probe("127.0.0.1", port=port).status, ProbeStatus.ERROR)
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
        ):
            result = wait_until_ready("192.0.2.1", attempts=3, cancel=cancel)
        self.assertIs(result, waiting)
        retry.assert_called_once()
        sleep.assert_not_called()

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
            result = wait_until_ready(
                "192.0.2.1", attempts=1, initial_delay_ms=50
            )
        self.assertIs(result, ready)
        self.assertEqual(events, ["sleep", "probe"])

    def test_update_restart_grace_is_cancelable_before_probe(self):
        cancel = Mock(return_value=True)
        with (
            patch("bridgezx.transfer.probe") as retry,
            patch("bridgezx.transfer.time.sleep") as sleep,
        ):
            result = wait_until_ready(
                "192.0.2.1",
                initial_delay_ms=C.UPDATE_RESTART_GRACE_MS,
                cancel=cancel,
            )
        self.assertEqual(result.status, ProbeStatus.NOT_RUNNING)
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
        with (
            patch("bridgezx.transfer.socket.getaddrinfo", return_value=self._address_info()),
            patch("bridgezx.transfer.socket.socket", return_value=sock),
            patch("bridgezx.transfer.select.select", return_value=([], [sock], [])),
        ):
            result = _connect("192.0.2.1", 6144, 1.0, active_sock=active)

        self.assertIs(result, sock)
        self.assertEqual(active, [sock])
        self.assertEqual(sock.setblocking.call_args_list, [call(False), call(True)])
        sock.close.assert_not_called()

    def test_connect_publishes_socket_and_cancels_while_pending(self):
        sock = Mock()
        active = []
        cancel = Mock(side_effect=[False, False, True])

        def start_connect(address):
            self.assertEqual(address, ("192.0.2.1", 6144))
            self.assertEqual(active, [sock])
            return errno.EINPROGRESS

        sock.connect_ex.side_effect = start_connect
        with (
            patch(
                "bridgezx.transfer.socket.getaddrinfo",
                return_value=self._address_info(),
            ),
            patch("bridgezx.transfer.socket.socket", return_value=sock),
            patch("bridgezx.transfer.select.select", return_value=([], [], [])),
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

class TestPayloadSend(unittest.TestCase):
    class Socket:
        def __init__(self):
            self.data = bytearray()

        def settimeout(self, _timeout):
            pass

        def send(self, data):
            self.data.extend(data)
            return len(data)

    def test_sends_only_declared_size_if_file_grows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "growing.bin"
            path.write_bytes(b"abcdef")
            sock = self.Socket()
            _send_file_payload(sock, path, expected_size=3, stall_timeout_s=1.0)
            self.assertEqual(bytes(sock.data), b"abc")

    def test_rejects_eof_before_declared_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "short.bin"
            path.write_bytes(b"abc")
            with self.assertRaisesRegex(OSError, "changed during transfer"):
                _send_file_payload(
                    self.Socket(), path, expected_size=4, stall_timeout_s=1.0
                )


class TestDeveloperCommands(unittest.TestCase):
    def test_cli_keyboard_interrupt_returns_130_without_traceback(self):
        with (
            patch("bridgezx.cli.send_queue", side_effect=KeyboardInterrupt),
            patch("builtins.print") as output,
        ):
            exit_code = cmd_send(
                "192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=True
            )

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
            exit_code = cmd_send(
                "192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=True
            )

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
            exit_code = cmd_send(
                "192.0.2.1", ["a.tap"], C.LAIN_PORT, quiet=True
            )

        self.assertEqual(exit_code, 1)
        output.assert_called_once_with(
            "uncertain: file may have been installed", file=sys.stderr
        )

    def test_update_is_available_in_root_help(self):
        parser = _build_parser()
        root_help = parser.format_help()
        self.assertIn("update", root_help)
        self.assertIn("Update server payload", root_help)
        self.assertEqual(parser.parse_args(["update", "192.0.2.1", "server.bin"]).cmd, "update")


if __name__ == "__main__":
    unittest.main()
