"""Loopback coverage for the foreground LAIN receiver."""

from __future__ import annotations

import errno
import inspect
import io
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import cli, constants as C, transfer, transport
from bridgezx.crc import crc16_ccitt_bytes
from bridgezx.protocol import lain_data_header
from bridgezx.transfer import ReceiveResult, listen_for_files, receive_file


def file_frame(name: str, payload: bytes, *, crc: int | None = None) -> bytes:
    return lain_data_header(
        len(payload),
        crc16_ccitt_bytes(payload) if crc is None else crc,
        index=1,
        total=1,
        name=name,
    ) + payload


def one_pass_frame(name: str, payload: bytes, *, crc: int | None = None) -> bytes:
    """A file sent in one pass: marker FT, its CRC after the data."""
    header = bytearray(lain_data_header(len(payload), 0, index=1, total=1, name=name))
    header[10:12] = b"FT"
    crc = crc16_ccitt_bytes(payload) if crc is None else crc
    return bytes(header) + payload + crc.to_bytes(2, "little")


class ReceiveLoopbackTests(unittest.TestCase):
    def exchange(
        self,
        output: Path,
        data: bytes,
        *,
        fragments: tuple[int, ...] = (),
        shutdown_write: bool = False,
        idle_timeout_ms: int = 1000,
        progress=None,
        progress_info=None,
    ) -> tuple[ReceiveResult, bytes]:
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        address = listener.getsockname()
        results: list[ReceiveResult] = []
        failures: list[BaseException] = []

        def run() -> None:
            try:
                connection, _peer = listener.accept()
                with connection:
                    results.append(
                        receive_file(
                            connection, output, idle_timeout_ms=idle_timeout_ms,
                            progress=progress,
                            progress_info=progress_info,
                        )
                    )
            except BaseException as exc:
                failures.append(exc)
            finally:
                listener.close()

        thread = threading.Thread(target=run)
        thread.start()
        reply = bytearray()
        with socket.create_connection(address, timeout=2) as client:
            cursor = 0
            for count in fragments:
                client.sendall(data[cursor : cursor + count])
                cursor += count
            if cursor < len(data):
                client.sendall(data[cursor:])
            if shutdown_write:
                client.shutdown(socket.SHUT_WR)
            while True:
                chunk = client.recv(16)
                if not chunk:
                    break
                reply.extend(chunk)
                if reply.endswith(b"\r\n"):
                    break
        thread.join(2)
        self.assertFalse(thread.is_alive())
        if failures:
            raise failures[0]
        return results[0], bytes(reply)

    def test_fragmented_and_empty_files_are_published_then_confirmed(self):
        cases = (("FRAG.BIN", b"A\x00B", (1,) * 21), ("EMPTY", b"", ()))
        for name, payload, fragments in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as td:
                output = Path(td)
                result, reply = self.exchange(
                    output, file_frame(name, payload), fragments=fragments
                )
                self.assertTrue(result.ok)
                self.assertTrue(result.stored)
                self.assertTrue(result.confirmed)
                self.assertEqual(reply, b"OK\r\n")
                self.assertEqual((output / name).read_bytes(), payload)

    def test_a_crc_after_the_data_publishes_and_a_wrong_or_missing_one_does_not(self):
        for name, payload in (("ONEPASS.BIN", b"A\x00B" * 700), ("EMPTY", b"")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as td:
                output = Path(td)
                result, reply = self.exchange(
                    output, one_pass_frame(name, payload), fragments=(1,) * 21
                )
                self.assertTrue(result.ok and result.stored and result.confirmed)
                self.assertEqual(reply, b"OK\r\n")
                self.assertEqual((output / name).read_bytes(), payload)
        for frame, shutdown in (
            (one_pass_frame("BAD.BIN", b"data", crc=0), False),
            (one_pass_frame("CUT.BIN", b"data")[:-2], True),  # the CRC never arrives
        ):
            with self.subTest(shutdown=shutdown), tempfile.TemporaryDirectory() as td:
                result, reply = self.exchange(Path(td), frame, shutdown_write=shutdown)
                self.assertFalse(result.ok or result.stored)
                self.assertEqual(reply, b"ER\r\n")
                self.assertEqual(list(Path(td).iterdir()), [])

    def test_receiver_keeps_socket_open_until_sender_closes_after_ack(self):
        with tempfile.TemporaryDirectory() as td:
            client, server = socket.socketpair()
            results = []
            worker = threading.Thread(target=lambda: results.append(receive_file(server, td)))
            try:
                worker.start()
                client.sendall(file_frame("ACK.BIN", b"data"))
                self.assertEqual(client.recv(4), b"OK\r\n")
                worker.join(0.1)
                self.assertTrue(worker.is_alive())
            finally:
                client.close()
                worker.join(3)
                server.close()
            self.assertTrue(results[0].ok)
            self.assertEqual((Path(td) / "ACK.BIN").read_bytes(), b"data")

    def test_rejected_inputs_return_error_without_partial_files(self):
        bad_header = struct.pack(
            "<4sIH2sBBB", b"NOPE", 0, 0xFFFF, b"FN", 1, 1, 1
        ) + b"X"
        cases = {
            "bad-crc": file_frame("BAD.BIN", b"payload", crc=0),
            "bad-header": bad_header,
            "path": file_frame("../BAD", b""),
            "separator": file_frame("DIR/BAD", b""),
            "windows-alias": file_frame("con.txt", b""),
            "windows-alias-space": file_frame("COM1 .tap", b""),
            "windows-suffix": file_frame("BAD. ", b""),
        }
        for label, frame in cases.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                output = Path(td)
                result, reply = self.exchange(output, frame)
                self.assertFalse(result.ok)
                self.assertFalse(result.stored)
                self.assertEqual(reply, b"ER\r\n")
                self.assertEqual(list(output.iterdir()), [])

    def test_truncation_timeout_and_collision_clean_temporary_file(self):
        cases = (
            ("truncated", file_frame("SHORT", b"abc")[:-1], True, 1000),
            (
                "timeout",
                lain_data_header(1, 0, index=1, total=1, name="WAIT"),
                False,
                30,
            ),
        )
        for label, frame, shutdown, timeout in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                output = Path(td)
                result, reply = self.exchange(
                    output,
                    frame,
                    shutdown_write=shutdown,
                    idle_timeout_ms=timeout,
                )
                self.assertFalse(result.ok)
                self.assertEqual(reply, b"ER\r\n")
                self.assertEqual(list(output.iterdir()), [])

        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            existing = output / "SAME"
            existing.write_bytes(b"old")
            result, reply = self.exchange(output, file_frame("SAME", b"new"))
            self.assertTrue(result.ok)
            self.assertEqual(reply, b"OK\r\n")
            self.assertRegex(result.message, "^Replaced .*SAME")
            self.assertEqual(existing.read_bytes(), b"new")
            self.assertEqual(list(output.iterdir()), [existing])

            # A folder is never replaced by a file; rejected before payload arrives.
            (output / "SUB").mkdir()
            result, reply = self.exchange(
                output, lain_data_header(4, 0, index=1, total=1, name="SUB")
            )
            self.assertFalse(result.ok)
            self.assertIn("existing folder", result.message)
            self.assertEqual(reply, b"ER\r\n")
            self.assertTrue((output / "SUB").is_dir())
            self.assertEqual(sorted(output.iterdir()), [existing, output / "SUB"])

    def test_replace_permission_error_reports_existing_file_without_clearing_readonly(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            existing = output / "LOCKED.BIN"
            existing.write_bytes(b"old")
            if os.name == "nt":
                os.chmod(existing, 0o444)
            with patch(
                "bridgezx.transfer.os.replace",
                side_effect=PermissionError(errno.EACCES, "denied"),
            ):
                result, reply = self.exchange(output, file_frame("LOCKED.BIN", b"new"))
            self.assertFalse(result.ok)
            self.assertIn("Cannot replace existing file", result.message)
            self.assertIn("read-only or in use", result.message)
            self.assertEqual(reply, b"ER\r\n")
            self.assertEqual(existing.read_bytes(), b"old")
            if os.name == "nt":
                import stat as stat_mod

                self.assertFalse(existing.stat().st_mode & stat_mod.S_IWRITE)
                os.chmod(existing, 0o666)

            with (
                patch("os.path.isdir", side_effect=[False, True]),
                patch(
                    "bridgezx.transfer.os.replace",
                    side_effect=PermissionError(errno.EACCES, "is dir"),
                ),
            ):
                result, _reply = self.exchange(output, file_frame("DIRRACE", b"new"))
            self.assertFalse(result.ok)
            self.assertIn("Cannot overwrite existing folder", result.message)

            with patch(
                "bridgezx.transfer.tempfile.NamedTemporaryFile",
                side_effect=PermissionError(errno.EACCES, "dir denied"),
            ):
                result, _reply = self.exchange(output, file_frame("DIRACL", b"new"))
            self.assertFalse(result.ok)
            self.assertIn("check directory permissions", result.message)

    def test_receive_cancel_polls_without_closing_socket_and_preserves_unconfirmed_store(self):
        with tempfile.TemporaryDirectory() as td:
            client, server = socket.socketpair()
            cancelled = threading.Event()
            results = []
            failures = []

            def run():
                try:
                    results.append(
                        transfer.receive_file(
                            server,
                            td,
                            idle_timeout_ms=5000,
                            cancel=cancelled.is_set,
                        )
                    )
                except BaseException as exc:
                    failures.append(exc)

            worker = threading.Thread(target=run)
            worker.start()
            try:
                client.sendall(lain_data_header(100, 0, index=1, total=1, name="WAIT.BIN"))
                cancelled.set()
                worker.join(2)
            finally:
                client.close()
                server.close()
            self.assertFalse(worker.is_alive())
            self.assertEqual(results, [])
            self.assertEqual(len(failures), 1)
            self.assertIsInstance(failures[0], InterruptedError)

        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            sock = unittest.mock.Mock()
            frame = file_frame("SAVED.BIN", b"safe")
            hdr, name, body = frame[:15], frame[15:24], frame[24:]
            cancelled_flag = False

            def recv_data(_n):
                nonlocal cancelled_flag
                if calls := getattr(recv_data, "calls", 0):
                    if calls == 1:
                        recv_data.calls = 2
                        return name
                    if calls == 2:
                        recv_data.calls = 3
                        return body
                    cancelled_flag = True
                    raise OSError("socket closed on cancel")
                recv_data.calls = 1
                return hdr

            sock.gettimeout.return_value = 1.0
            sock.recv.side_effect = recv_data
            result = transfer.receive_file(
                sock, output, idle_timeout_ms=1000, cancel=lambda: cancelled_flag
            )
            self.assertFalse(result.ok)
            self.assertTrue(result.stored)
            self.assertFalse(result.confirmed)
            self.assertTrue(result.outcome_unknown)
            self.assertEqual((output / "SAVED.BIN").read_bytes(), b"safe")

    def test_file_above_old_two_mib_limit_is_accepted(self):
        payload = b"Z" * (2 * 1048576 + 17)
        for frame in (file_frame, one_pass_frame):
            with self.subTest(frame=frame.__name__), tempfile.TemporaryDirectory() as td:
                output = Path(td)
                result, reply = self.exchange(output, frame("MAX.BIN", payload))
                self.assertTrue(result.ok)
                self.assertEqual(reply, b"OK\r\n")
                self.assertEqual((output / "MAX.BIN").stat().st_size, len(payload))

    def test_ack_failure_keeps_published_file_and_reports_uncertainty(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            with patch(
                "bridgezx.transfer._send_receive_reply",
                side_effect=OSError("connection lost"),
            ):
                result, reply = self.exchange(
                    output, file_frame("SAVED.BIN", b"safe")
                )
            self.assertFalse(result.ok)
            self.assertTrue(result.outcome_unknown)
            self.assertEqual(reply, b"")
            self.assertEqual((output / "SAVED.BIN").read_bytes(), b"safe")

    def test_progress_is_bounded_and_empty_file_has_a_completion_phase(self):
        for payload in (b"", b"x" * (C.CHUNK_SIZE * 4)):
            with self.subTest(size=len(payload)), tempfile.TemporaryDirectory() as td:
                progress = []
                snapshots = []
                with patch("bridgezx.transfer.time.monotonic", return_value=1):
                    result, reply = self.exchange(
                        Path(td), file_frame("PROGRESS", payload), progress=progress.append,
                        progress_info=snapshots.append,
                    )
                self.assertTrue(result.ok)
                self.assertEqual(reply, b"OK\r\n")
                self.assertEqual(progress[0], f"Receiving PROGRESS ({len(payload)} bytes)")
                self.assertEqual(progress[-2], f"[{len(payload)}/{len(payload)} bytes] PROGRESS")
                self.assertEqual(progress[-1], "Checking CRC and saving...")
                self.assertLessEqual(len(progress), 4)
                self.assertEqual(snapshots[0].phase, "connecting")
                self.assertEqual(snapshots[-1].file_name, "PROGRESS")
                self.assertEqual(snapshots[-1].bytes_sent, len(payload))
                self.assertEqual(snapshots[-1].bytes_total, len(payload))
                self.assertEqual(snapshots[-1].percent, 100)
                self.assertEqual(snapshots[-1].file_status, "receiving")
                self.assertEqual(
                    [snap.bytes_sent for snap in snapshots],
                    sorted(snap.bytes_sent for snap in snapshots),
                )
                self.assertLessEqual(len(snapshots), 4)

    def test_interrupt_after_publication_retains_file_and_reports_uncertainty(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            with patch("bridgezx.transfer._send_receive_reply", side_effect=KeyboardInterrupt):
                with self.assertRaisesRegex(KeyboardInterrupt, "Stored .*SAVED.*uncertain"):
                    self.exchange(output, file_frame("SAVED", b"safe"))
            self.assertEqual((output / "SAVED").read_bytes(), b"safe")
            self.assertEqual(list(output.iterdir()), [output / "SAVED"])

    def test_interrupt_before_publication_assignment_reports_uncertainty(self):
        source, first_line = inspect.getsourcelines(transfer._receive_file)
        publication_line = first_line + next(
            index for index, line in enumerate(source)
            if line.strip() == "published = destination"
        )
        interrupted = False

        def interrupt(frame, event, arg):
            nonlocal interrupted
            if (
                event == "line" and frame.f_code is transfer._receive_file.__code__
                and frame.f_lineno == publication_line
            ):
                interrupted = True
                raise KeyboardInterrupt
            return interrupt

        with tempfile.TemporaryDirectory() as td:
            client, server = socket.socketpair()
            with client, server:
                client.sendall(file_frame("SAVED", b"safe"))
                previous_trace = sys.gettrace()
                try:
                    sys.settrace(interrupt)
                    with self.assertRaisesRegex(KeyboardInterrupt, "Stored .*SAVED.*uncertain"):
                        receive_file(server, td)
                finally:
                    sys.settrace(previous_trace)
            self.assertTrue(interrupted)
            self.assertEqual((Path(td) / "SAVED").read_bytes(), b"safe")
            self.assertEqual(list(Path(td).iterdir()), [Path(td) / "SAVED"])

    def test_interrupt_around_replace_only_attributes_own_publication(self):
        real_replace = os.replace
        for replaced in (False, True):
            with self.subTest(replaced=replaced), tempfile.TemporaryDirectory() as td:
                output = Path(td)
                destination = output / "SAVED"
                destination.write_bytes(b"old")

                def interrupt_replace(source, target):
                    try:
                        if replaced:
                            real_replace(source, target)
                    finally:
                        raise KeyboardInterrupt

                client, server = socket.socketpair()
                with client, server, patch("bridgezx.transfer.os.replace", side_effect=interrupt_replace):
                    client.sendall(file_frame("SAVED", b"safe"))
                    with self.assertRaises(KeyboardInterrupt) as caught:
                        receive_file(server, output)
                if replaced:
                    self.assertRegex(str(caught.exception), "Stored .*SAVED.*uncertain")
                else:
                    self.assertEqual(str(caught.exception), "")
                self.assertEqual(destination.read_bytes(), b"safe" if replaced else b"old")
                self.assertEqual(list(output.iterdir()), [destination])

    def test_second_receiver_on_a_port_fails_instead_of_sharing_it(self):
        # A shared Windows port hands the ZX connection to either listener.
        from bridgezx.transport import _listen

        with _listen("127.0.0.1", 0) as first:
            port = first.getsockname()[1]
            with self.assertRaisesRegex(OSError, f"Port {port} is already used"):
                _listen("127.0.0.1", port).close()

    def test_receiver_restarts_on_its_port_after_a_finished_connection(self):
        # Disable/Enable reception rebinds at once, even with TIME_WAIT left.
        from bridgezx.transport import _listen

        for server_closes_first in (True, False):
            with self.subTest(server_closes_first=server_closes_first):
                listener = _listen("127.0.0.1", 0)
                port = listener.getsockname()[1]
                client = socket.create_connection(("127.0.0.1", port), timeout=2)
                server, _peer = listener.accept()
                server.sendall(b"OK\r\n")
                self.assertEqual(client.recv(4), b"OK\r\n")
                first, second = (server, client) if server_closes_first else (client, server)
                first.close()
                second.close()
                listener.close()
                _listen("127.0.0.1", port).close()

    def test_listener_once_accepts_one_connection_on_ephemeral_loopback(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            address = listener.getsockname()
            ready = []
            results: list[ReceiveResult | None] = []

            with patch("bridgezx.transfer._listen", return_value=listener):
                thread = threading.Thread(
                    target=lambda: results.append(
                        listen_for_files(
                            output, bind="127.0.0.1", port=0, once=True,
                            on_ready=lambda host, port: ready.append((host, port)),
                        )
                    )
                )
                thread.start()
                with socket.create_connection(address, timeout=2) as client:
                    client.sendall(file_frame("ONCE", b"one"))
                    self.assertEqual(client.recv(16), b"OK\r\n")
                thread.join(2)

            self.assertFalse(thread.is_alive())
            self.assertEqual(ready, [address])
            self.assertTrue(results[0].ok)
            self.assertEqual((output / "ONCE").read_bytes(), b"one")

    def test_listener_once_answers_p2p_ping_and_keeps_waiting_for_real_transfer(self):
        from bridgezx import versions as V

        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen(2)
            address = listener.getsockname()
            seen_results: list[ReceiveResult] = []
            final: list[ReceiveResult | None] = []

            with patch("bridgezx.transfer._listen", return_value=listener):
                thread = threading.Thread(
                    target=lambda: final.append(
                        listen_for_files(
                            output, bind="127.0.0.1", port=0, once=True,
                            on_result=seen_results.append,
                        )
                    )
                )
                thread.start()
                # Connection 1: non-destructive P2P PING (index=0, total=1, size=0, "PING")
                ping = lain_data_header(0, 0xFFFF, index=0, total=1, name="PING")
                with socket.create_connection(address, timeout=2) as probe_sock:
                    probe_sock.sendall(ping)
                    reply = probe_sock.recv(128)
                self.assertEqual(
                    reply,
                    f"OK\r\nBRIDGEZX/2 pc {V.CLIENT_VERSION} q3,lfn,u32\r\n".encode("ascii"),
                )
                self.assertEqual(list(output.iterdir()), [])
                self.assertEqual(seen_results, [])
                # Connection 2: actual file transfer still handled under once=True!
                with socket.create_connection(address, timeout=2) as client:
                    client.sendall(file_frame("REAL.BIN", b"payload"))
                    self.assertEqual(client.recv(16), b"OK\r\n")
                thread.join(2)

            self.assertFalse(thread.is_alive())
            self.assertEqual(len(seen_results), 1)
            self.assertTrue(final[0].ok)
            self.assertEqual((output / "REAL.BIN").read_bytes(), b"payload")

    def test_cancel_race_after_accept_never_waits_on_the_new_connection(self):
        class CancelOnConnection(list):
            def append(self, sock) -> None:
                super().append(sock)
                if len(self) == 2:
                    cancelled.set()

        with tempfile.TemporaryDirectory() as td:
            cancelled = threading.Event()
            ready = threading.Event()
            address = []
            active = CancelOnConnection()
            failures = []

            def run() -> None:
                try:
                    listen_for_files(
                        td,
                        bind="127.0.0.1",
                        port=0,
                        cancel=cancelled.is_set,
                        active_sock=active,
                        on_ready=lambda host, port: (address.append((host, port)), ready.set()),
                    )
                except BaseException as exc:
                    failures.append(exc)

            thread = threading.Thread(target=run)
            thread.start()
            self.assertTrue(ready.wait(2))
            with socket.create_connection(address[0], timeout=2):
                thread.join(2)

            self.assertFalse(thread.is_alive())
            self.assertEqual(len(failures), 1)
            self.assertIsInstance(failures[0], InterruptedError)
            self.assertEqual(active, [])


class ReceiveCliTests(unittest.TestCase):
    def test_listener_announces_address_examples_and_progress_before_result(self):
        def run_listener(*_args, **kwargs):
            kwargs["on_ready"]("0.0.0.0", 7000)
            kwargs["progress"]("Receiving FILE.TAP (4 bytes)")
            kwargs["progress"]("[4/4 bytes] FILE.TAP")
            kwargs["progress"]("Checking CRC and saving...")
            result = ReceiveResult(True, "Stored FILE.TAP (4 bytes)")
            kwargs["on_result"](result)
            return result

        for addresses, host in (([ "192.168.0.75"], "192.168.0.75"), ([], "<HOST-IP>")):
            with (
                self.subTest(addresses=addresses),
                patch.object(cli, "listen_for_files", side_effect=run_listener),
                patch.object(cli, "local_ipv4_addresses", return_value=addresses),
                patch("sys.stderr", new_callable=io.StringIO) as error,
                patch("sys.stdout", new_callable=io.StringIO) as output,
            ):
                self.assertEqual(cli.cmd_listen("/tmp", "0.0.0.0", 7000, True), 0)
                text = error.getvalue()
                self.assertIn("Listening on 0.0.0.0:7000", text)
                if addresses:
                    self.assertIn("This computer: 192.168.0.75:7000", text)
                else:
                    self.assertIn("LAN IP", text)
                self.assertIn(f'.brzx -send {host} 7000 "FILE.TAP"', text)
                self.assertIn(f'.brzxn -send {host} 7000 "File name.tap"', text)
                self.assertIn(f".brzxn -send -to {host} 7000", text)
                self.assertIn(f".brzx -send -to {host} 7000", text)
                self.assertIn("Ctrl-C", text)
                self.assertLess(text.index("Waiting for ZX"), text.index("Receiving FILE.TAP"))
                self.assertIn("[4/4 bytes] FILE.TAP", text)
                self.assertEqual(output.getvalue(), "Stored FILE.TAP (4 bytes)\n")

    def test_listen_dual_stack_ipv4_fallback_and_windows_exclusive_option(self):
        from bridgezx.transport import _listen

        ipv6_entry = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::", 0, 0, 0))
        ipv4_entry = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("0.0.0.0", 0))
        sock_v6 = unittest.mock.Mock()
        sock_v4 = unittest.mock.Mock()

        def fail_v6only(level, opt, val):
            if (level, opt, val) == (socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0):
                raise OSError("dual-stack disabled")

        sock_v6.setsockopt.side_effect = fail_v6only
        with (
            patch("bridgezx.transport.socket.getaddrinfo", side_effect=[[ipv6_entry], [ipv4_entry]]),
            patch("bridgezx.transport.socket.socket", side_effect=[sock_v6, sock_v4]),
        ):
            listener = _listen("", 6144)
        self.assertIs(listener, sock_v4)
        sock_v6.bind.assert_not_called()
        sock_v6.close.assert_called_once()
        sock_v4.bind.assert_called_once_with(("0.0.0.0", 0))

        # Explicit "::" still attempts IPV6_V6ONLY=0 but keeps "::" if unsupported.
        sock_v6_only = unittest.mock.Mock()
        sock_v6_only.setsockopt.side_effect = fail_v6only
        with (
            patch("bridgezx.transport.socket.getaddrinfo", return_value=[ipv6_entry]),
            patch("bridgezx.transport.socket.socket", return_value=sock_v6_only),
        ):
            listener = _listen("::", 6144)
        self.assertIs(listener, sock_v6_only)
        sock_v6_only.bind.assert_called_once_with(("::", 0, 0, 0))

        # On win32, SO_EXCLUSIVEADDRUSE=1 is applied.
        win_sock = unittest.mock.Mock()
        with (
            patch("bridgezx.transport.sys.platform", "win32"),
            patch("bridgezx.transport.socket.SO_EXCLUSIVEADDRUSE", -5, create=True),
            patch("bridgezx.transport.socket.getaddrinfo", return_value=[ipv4_entry]),
            patch("bridgezx.transport.socket.socket", return_value=win_sock),
        ):
            _listen("0.0.0.0", 6144)
        win_sock.setsockopt.assert_any_call(socket.SOL_SOCKET, -5, 1)

    def test_local_ipv4_addresses_prefer_the_route_then_host_addresses(self):
        host_entries = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", 0)),
            (socket.AF_INET, socket.SOCK_DGRAM, 17, "", ("10.0.0.2", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.0.75", 0)),
        ]
        with patch.object(transport.socket, "socket") as route:
            route.return_value.__enter__.return_value.getsockname.return_value = ("192.168.0.75", 1)
            with patch.object(transport.socket, "getaddrinfo", return_value=host_entries):
                self.assertEqual(
                    transport.local_ipv4_addresses("192.168.0.122"),
                    ["192.168.0.75", "10.0.0.2"],
                )
            with patch.object(transport.socket, "getaddrinfo", side_effect=OSError("no host")):
                self.assertEqual(transport.local_ipv4_addresses(None), ["192.168.0.75"])
            # 127.0.0.1 peer_ip must not suppress probing 192.0.2.1.
            seen_targets = []

            def connect_route(addr):
                seen_targets.append(addr[0])

            route.return_value.__enter__.return_value.connect.side_effect = connect_route
            with patch.object(transport.socket, "getaddrinfo", return_value=[]):
                self.assertEqual(
                    transport.local_ipv4_addresses("127.0.0.1"),
                    ["192.168.0.75"],
                )
            self.assertEqual(seen_targets, ["192.0.2.1"])
            route.return_value.__enter__.return_value.connect.side_effect = None
            route.side_effect = OSError("No route")
            with patch.object(transport.socket, "getaddrinfo", return_value=host_entries):
                self.assertEqual(
                    transport.local_ipv4_addresses("bad ip"),
                    ["10.0.0.2", "192.168.0.75"],
                )
            with patch.object(transport.socket, "getaddrinfo", side_effect=OSError("no host")):
                self.assertEqual(transport.local_ipv4_addresses(None), [])

    def test_listen_default_output_folder_is_created_under_downloads(self):
        self.assertIsNone(cli._build_parser().parse_args(["listen"]).out)
        with tempfile.TemporaryDirectory() as td:
            seen = []

            def run_listener(output_dir, **kwargs):
                seen.append(Path(output_dir))
                return None

            with (
                patch.object(Path, "home", return_value=Path(td)),
                patch.object(cli, "listen_for_files", side_effect=run_listener),
                patch.object(cli, "local_ipv4_addresses", return_value=[]),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                self.assertEqual(cli.cmd_listen(None, "0.0.0.0", 7000, True), 0)
                explicit = Path(td) / "new" / "folder"
                self.assertEqual(cli.cmd_listen(str(explicit), "0.0.0.0", 7000, True), 0)
            self.assertEqual(seen, [Path(td) / "Downloads" / "BridgeZX", explicit])
            self.assertTrue(all(path.is_dir() for path in seen))

    def test_failed_bind_never_announces_ready_and_interrupt_retains_uncertainty(self):
        for failure, status, message in (
            (OSError("Address already in use"), 1, "Address already in use"),
            (KeyboardInterrupt("Stored FILE; confirmation uncertain"), 130, "uncertain: Stored FILE"),
        ):
            with (
                patch.object(cli, "listen_for_files", side_effect=failure),
                patch("sys.stderr", new_callable=io.StringIO) as error,
            ):
                self.assertEqual(cli.cmd_listen("/tmp", "0.0.0.0", 7000, True), status)
            self.assertNotIn("Listening on", error.getvalue())
            self.assertIn(message, error.getvalue())

    def test_listen_parser_accepts_required_options_and_port_positions(self):
        after = cli._build_parser().parse_args([
            "listen", "--out", "/tmp", "--bind", "127.0.0.1",
            "--port", "7000", "--once",
        ])
        before = cli._build_parser().parse_args(
            ["--port", "7001", "listen", "--out", "/tmp"]
        )
        self.assertEqual(
            (after.port, after.bind, after.once), (7000, "127.0.0.1", True)
        )
        self.assertEqual(before.port, 7001)

    def test_once_returns_nonzero_for_stored_but_unconfirmed(self):
        result = ReceiveResult(
            False,
            "Stored SAVED, but confirmation failed",
            path=Path("SAVED"),
            stored=True,
        )

        def run_listener(*_args, **kwargs):
            kwargs["on_result"](result)
            return result

        with (
            patch.object(cli, "listen_for_files", side_effect=run_listener) as listen,
            patch("sys.stderr", new_callable=io.StringIO) as error,
        ):
            self.assertEqual(cli.cmd_listen("/tmp", "127.0.0.1", 7000, True), 1)
        listen.assert_called_once()
        self.assertIn("uncertain:", error.getvalue())


if __name__ == "__main__":
    unittest.main()
