"""Real TCP coverage for the Qt ZX-to-PC receiver."""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QCoreApplication, QEvent, QThread, QTimer, Qt, QUrl
    from PySide6.QtNetwork import QHostAddress, QNetworkAddressEntry, QNetworkInterface
    from PySide6.QtWidgets import QApplication
except ImportError:
    QT_AVAILABLE = False
else:
    QT_AVAILABLE = True
    from bridgezx.crc import crc16_ccitt_bytes
    from bridgezx.gui import app as gui
    from bridgezx.protocol import (
        MASKING_NEXT,
        build_queue_manifest_header,
        build_queue_manifest_payload,
        lain_data_header,
    )


def file_frame(name: str, payload: bytes) -> bytes:
    return lain_data_header(
        len(payload),
        crc16_ccitt_bytes(payload),
        index=1,
        total=1,
        name=name,
    ) + payload


@unittest.skipUnless(QT_AVAILABLE, "PySide6 is not installed")
class TestGuiReceive(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self.windows: list[gui.MainWindow] = []
        self.default_root = tempfile.TemporaryDirectory()
        self.default_downloads = Path(self.default_root.name) / "Downloads"
        self.default_receive_dir = self.default_downloads / "BridgeZX"
        self.default_directory_patcher = patch.object(
            gui.QStandardPaths,
            "writableLocation",
            return_value=str(self.default_downloads),
        )
        self.load_config_patcher = patch.object(
            gui,
            "load_config",
            return_value={
                "ip_history": [],
                "last_ip": "",
                "last_browse_dir": "",
                "last_receive_dir": "",
            },
        )
        self.remember_receive_dir_patcher = patch.object(gui, "remember_receive_dir")
        self.load_config = self.load_config_patcher.start()
        self.remember_receive_dir = self.remember_receive_dir_patcher.start()
        self.default_directory_patcher.start()

    def tearDown(self) -> None:
        for window in self.windows:
            window.close()
            window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        self.remember_receive_dir_patcher.stop()
        self.load_config_patcher.stop()
        self.default_directory_patcher.stop()
        self.default_root.cleanup()

    def wait_for(self, predicate, timeout: float = 3.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.01)
        self.fail("Timed out waiting for Qt receiver state")

    def make_window(self, output: Path, *, port: int = 0) -> gui.MainWindow:
        window = gui.MainWindow(receive_port=port)
        self.windows.append(window)
        window.direction.setCurrentIndex(1)
        with (
            patch.object(gui.QFileDialog, "getExistingDirectory", return_value=str(output)),
        ):
            window._choose_receive_folder()
        return window

    def make_remembered_window(self, output: Path) -> gui.MainWindow:
        self.load_config.return_value["last_receive_dir"] = str(output)
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window.direction.setCurrentIndex(1)
        return window

    @contextmanager
    def blocked_directory_check(self, output: Path):
        resolving = threading.Event()
        release = threading.Event()
        checked_threads = []
        original_is_dir = Path.is_dir

        def is_dir(path):
            if path == output:
                checked_threads.append(threading.get_ident())
                resolving.set()
                release.wait(5)
            return original_is_dir(path)

        with patch.object(Path, "is_dir", new=is_dir):
            try:
                yield resolving, release, checked_threads
            finally:
                release.set()

    @staticmethod
    def exchange(port: int, frame: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
            client.sendall(frame)
            return client.recv(16)

    def start(self, window: gui.MainWindow) -> int:
        window._send_or_cancel()
        self.wait_for(lambda: window._bound_port is not None)
        self.assertEqual(window.conn_tip.text(), "LISTENING")
        self.assertEqual(window.btn_send.text(), "Disable reception")
        self.assertNotIn(gui.RED, window.btn_send.styleSheet())
        self.assertFalse(window.direction.isEnabled())
        self.assertFalse(window.btn_folder.isEnabled())
        assert window._bound_port is not None
        return window._bound_port

    def stop(self, window: gui.MainWindow) -> None:
        window._send_or_cancel()
        self.wait_for(lambda: window._thread is None)
        self.assertEqual(window.conn_tip.text(), "STOPPED")
        self.assertEqual(window.btn_send.text(), "Enable reception")
        self.assertTrue(window.direction.isEnabled())
        self.assertTrue(window.btn_folder.isEnabled())

    def test_first_receive_action_creates_default_and_starts_without_chooser(self) -> None:
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window.direction.setCurrentIndex(1)
        self.assertEqual(window.direction.itemText(0), "Send to Spectrum")
        self.assertEqual(window.direction.itemText(1), "Receive from Spectrum")
        self.assertEqual(window.queue_title.text(), "Transfer queue")
        self.assertIsNone(window.banner._subtitle)
        self.assertEqual(window._output_dir, self.default_receive_dir)
        self.assertFalse(self.default_receive_dir.exists())
        gui.QStandardPaths.writableLocation.assert_called_with(
            gui.QStandardPaths.StandardLocation.DownloadLocation
        )

        with patch.object(
            gui.QFileDialog,
            "getExistingDirectory",
            side_effect=AssertionError("default reception must not open a picker"),
        ):
            window.btn_send.click()

        self.wait_for(lambda: window._bound_port is not None)
        self.assertTrue(self.default_receive_dir.is_dir())
        self.assertEqual(window.destination.text(), str(self.default_receive_dir))
        self.remember_receive_dir.assert_not_called()
        assert window._bound_port is not None
        self.assertEqual(
            self.exchange(window._bound_port, file_frame("DEFAULT.BIN", b"ok")),
            b"OK\r\n",
        )
        self.wait_for(
            lambda: window.status.text()
            == "Received DEFAULT.BIN (2 B). Ready for more files."
        )
        self.assertEqual((self.default_receive_dir / "DEFAULT.BIN").read_bytes(), b"ok")
        self.assertEqual(window.conn_tip.text(), "LISTENING")
        self.assertEqual(window.btn_send.text(), "Disable reception")
        self.assertNotIn(gui.RED, window.btn_send.styleSheet())
        self.assertIn(gui.GREEN, window.progress.styleSheet())
        self.assertEqual(
            window.status.text(),
            "Received DEFAULT.BIN (2 B). Ready for more files.",
        )
        self.stop(window)

    def test_ready_status_names_the_save_command_only_for_one_address(self) -> None:
        for port, save in ((7000, ".brzxn -send -to 192.168.0.75 7000"),
                           (6144, ".brzxn -send -to 192.168.0.75 6144")):
            window = gui.MainWindow(receive_port=port)
            self.windows.append(window)
            window.direction.setCurrentIndex(1)
            with patch.object(gui, "_receive_addresses", return_value=["192.168.0.75"]):
                window._on_receive_ready("0.0.0.0", port)
            self.assertIn(f"{save} saves this computer", window.status.text())
            with patch.object(gui, "_receive_addresses", return_value=["10.0.0.2", "192.168.0.75"]):
                window._on_receive_ready("0.0.0.0", port)
            self.assertEqual(window.status.text(), "Ready to receive — send from the Spectrum.")

    def test_open_folder_button_and_row_activation_reveal_the_destination(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            self.assertTrue(window.btn_open_folder.isVisibleTo(window))
            with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as opened:
                window.btn_open_folder.click()
                opened.assert_called_once_with(QUrl.fromLocalFile(str(output)))
            port = self.start(window)
            self.assertEqual(self.exchange(port, file_frame("SHOWN.BIN", b"ok")), b"OK\r\n")
            self.wait_for(lambda: window.table.topLevelItemCount() == 1)
            with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as opened:
                window.table.itemActivated.emit(window.table.topLevelItem(0), 0)
                opened.assert_called_once_with(QUrl.fromLocalFile(str(output)))
            self.stop(window)
            window.direction.setCurrentIndex(0)
            self.assertFalse(window.btn_open_folder.isVisibleTo(window))
            with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as opened:
                window.table.itemActivated.emit(window.table.topLevelItem(0) or gui.QTreeWidgetItem(["x"]), 0)
                opened.assert_not_called()

    def test_row_status_key_is_kept_in_item_data(self) -> None:
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        item = gui.QTreeWidgetItem(["a", "b", "c", ""])
        for key, label in (("ok", "✓ OK"), ("unknown", "! Unconfirmed"), ("pending", "… Pending")):
            window._apply_item_status(item, key)
            self.assertEqual(item.text(3), label)
            self.assertEqual(window._item_status(item), key)
        window._apply_item_status(item, "")
        self.assertEqual(window._item_status(item), "")

    def test_action_button_styles_reuse_the_shared_helper(self) -> None:
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window._set_send_mode(True)
        self.assertEqual(window.btn_send.styleSheet(), gui.btn("x", primary=True).styleSheet())
        window._set_send_mode(False)
        self.assertEqual(window.btn_send.styleSheet(), gui.btn("x", danger=True).styleSheet())
        window.direction.setCurrentIndex(1)
        window._set_send_mode(False)
        self.assertEqual(window.btn_send.text(), "Disable reception")
        self.assertIn(gui.SURFACE2, window.btn_send.styleSheet())
        self.assertNotIn(gui.RED, window.btn_send.styleSheet())

    def test_send_cancel_remains_red(self) -> None:
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)

        window._set_send_mode(False)

        self.assertEqual(window.btn_send.text(), "Cancel")
        self.assertIn(gui.RED, window.btn_send.styleSheet())

    def test_receive_after_unconfirmed_send_restores_visible_progress(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = gui.MainWindow(receive_port=0)
            self.windows.append(window)
            window.show()
            window.ip.setEditText("192.0.2.1")
            window._ip_probe_timer.stop()
            window._set_busy(True)
            ready = gui.ProbeResult(
                gui.ProbeStatus.READY, "Ready", ip="192.0.2.1", target="next"
            )
            with patch.object(gui, "wait_until_ready", return_value=ready):
                window._on_unknown(
                    gui.TransferResult(False, "Confirmation lost", outcome_unknown=True)
                )
                self.wait_for(lambda: not window._recovering)
            self.assertTrue(window.progress.isHidden())
            window.direction.setCurrentIndex(1)
            window._output_dir = output

            port = self.start(window)
            self.assertEqual(self.exchange(port, file_frame("VISIBLE.BIN", b"ok")), b"OK\r\n")
            self.wait_for(lambda: window.table.topLevelItem(0).text(3) == "✓ OK")

            self.assertTrue(window.progress.isVisible())
            self.assertEqual(window.progress.value(), 100)
            self.assertIn(gui.TEXT, window.lbl_file.styleSheet())
            self.assertNotIn(gui.YELLOW, window.lbl_file.styleSheet())
            self.assertEqual((output / "VISIBLE.BIN").read_bytes(), b"ok")
            self.stop(window)

    def test_explicit_folder_choice_persists_without_starting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = gui.MainWindow(receive_port=0)
            self.windows.append(window)
            window.direction.setCurrentIndex(1)

            with patch.object(
                gui.QFileDialog, "getExistingDirectory", return_value=str(output)
            ) as chooser:
                window.btn_folder.click()

            chooser.assert_called_once()
            self.assertEqual(window._output_dir, output)
            self.assertEqual(window.destination.text(), str(output))
            self.assertIsNone(window._thread)
            self.remember_receive_dir.assert_called_once_with(output)

    def test_default_destination_creation_error_does_not_start_listener(self) -> None:
        self.default_downloads.mkdir()
        self.default_receive_dir.write_text("not a directory", encoding="utf-8")
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window.direction.setCurrentIndex(1)

        with patch.object(
            gui.QFileDialog,
            "getExistingDirectory",
            side_effect=AssertionError("destination errors must not open a picker"),
        ):
            window.btn_send.click()

        self.wait_for(
            lambda: window._thread is None
            and window.conn_tip.text() == "DESTINATION ERROR"
        )
        self.assertEqual(window.conn_tip.text(), "DESTINATION ERROR")
        self.assertIn("Cannot create destination folder", window.status.text())
        self.assertIn(gui.RED, window.progress.styleSheet())
        self.assertEqual(window.btn_send.text(), "Enable reception")

    def test_cancelled_explicit_folder_chooser_keeps_default_and_does_not_listen(self) -> None:
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window.direction.setCurrentIndex(1)

        with patch.object(gui.QFileDialog, "getExistingDirectory", return_value=""):
            window.btn_folder.click()

        self.app.processEvents()
        self.assertIsNone(window._thread)
        self.assertEqual(window._output_dir, self.default_receive_dir)
        self.assertEqual(window.conn_tip.text(), "STOPPED")
        self.remember_receive_dir.assert_not_called()

    def test_valid_remembered_receive_folder_is_restored(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_remembered_window(output)

            self.assertEqual(window._output_dir, output)
            self.assertEqual(window.destination.text(), str(output))
            with patch.object(
                gui.QFileDialog,
                "getExistingDirectory",
                side_effect=AssertionError("remembered folder should be reused"),
            ):
                port = self.start(window)
            self.assertGreater(port, 0)
            self.stop(window)

    def test_remembered_folder_is_not_queried_at_startup_or_history_reload(self) -> None:
        output = Path(self.default_root.name) / "unavailable-share"
        original_stat = Path.stat
        queried = []

        def stat(path, *args, **kwargs):
            if path == output:
                queried.append(path)
                raise OSError("network share is unavailable")
            return original_stat(path, *args, **kwargs)

        with patch.object(Path, "stat", new=stat):
            window = self.make_remembered_window(output)
            window._load_history()
            window.direction.setCurrentIndex(0)
            window._load_history()
            self.app.processEvents()

        self.assertEqual(queried, [])
        self.assertIsNone(window._thread)
        self.assertFalse(self.default_receive_dir.exists())

    def test_remembered_folder_resolution_keeps_gui_responsive(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_remembered_window(output)
            heartbeat = threading.Event()
            gui_thread = threading.get_ident()

            with self.blocked_directory_check(output) as (resolving, release, threads):
                window.btn_send.click()
                self.wait_for(resolving.is_set)
                self.assertNotIn(gui_thread, threads)
                QTimer.singleShot(0, heartbeat.set)
                self.wait_for(heartbeat.is_set)
                self.assertFalse(release.is_set())
                self.assertIsNone(window._bound_port)
                self.assertFalse(window.direction.isEnabled())
                self.assertFalse(window.btn_folder.isEnabled())
                release.set()
                self.wait_for(lambda: window._bound_port is not None)

            self.assertEqual(window._output_dir, output)
            self.assertEqual(window.destination.text(), str(output))
            self.remember_receive_dir.assert_not_called()
            self.stop(window)

    def test_explicit_folder_chooser_does_not_query_unverified_remembered_path(self) -> None:
        remembered = Path(self.default_root.name) / "unavailable-share"
        output = Path(self.default_root.name)
        window = self.make_remembered_window(remembered)
        original_stat = Path.stat
        queried = []

        def stat(path, *args, **kwargs):
            if path == remembered:
                queried.append(path)
                raise OSError("network share is unavailable")
            return original_stat(path, *args, **kwargs)

        with (
            patch.object(Path, "stat", new=stat),
            patch.object(
                gui.QFileDialog, "getExistingDirectory", return_value=str(output)
            ) as chooser,
        ):
            window.btn_folder.click()

        self.assertEqual(queried, [])
        chooser.assert_called_once()
        self.assertNotEqual(chooser.call_args.args[2], str(remembered))
        self.assertEqual(window._output_dir, output)
        self.assertEqual(window.destination.text(), str(output))
        self.assertIsNone(window._thread)
        self.remember_receive_dir.assert_called_once_with(output)

    def test_missing_remembered_folder_falls_back_only_when_reception_starts(self) -> None:
        output = Path(self.default_root.name) / "missing-share"
        window = self.make_remembered_window(output)
        self.assertFalse(output.exists())
        self.assertFalse(self.default_receive_dir.exists())

        with patch.object(
            gui.QFileDialog,
            "getExistingDirectory",
            side_effect=AssertionError("fallback must not open a picker"),
        ):
            port = self.start(window)

        self.assertFalse(output.exists())
        self.assertTrue(self.default_receive_dir.is_dir())
        self.assertEqual(window._output_dir, self.default_receive_dir)
        self.assertEqual(window.destination.text(), str(self.default_receive_dir))
        self.remember_receive_dir.assert_not_called()
        self.assertEqual(self.exchange(port, file_frame("FALLBACK.BIN", b"ok")), b"OK\r\n")
        self.wait_for(lambda: (self.default_receive_dir / "FALLBACK.BIN").exists())
        self.stop(window)

    def test_cancel_during_folder_resolution_does_not_start_listener(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_remembered_window(output)

            with (
                self.blocked_directory_check(output) as (resolving, release, _threads),
                patch.object(gui, "listen_for_files") as listen,
            ):
                window.btn_send.click()
                self.wait_for(resolving.is_set)
                window.btn_send.click()
                self.assertIsNone(window._bound_port)
                release.set()
                self.wait_for(lambda: window._thread is None)

            listen.assert_not_called()
            self.assertEqual(window.conn_tip.text(), "STOPPED")
            self.assertEqual(window.btn_send.text(), "Enable reception")
            self.assertTrue(window.direction.isEnabled())
            self.assertTrue(window.btn_folder.isEnabled())

    def test_close_during_folder_resolution_keeps_gui_responsive_until_stopped(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_remembered_window(output)
            window.show()
            self.app.processEvents()
            heartbeat = threading.Event()

            with (
                self.blocked_directory_check(output) as (resolving, release, _threads),
                patch.object(gui, "listen_for_files") as listen,
            ):
                window.btn_send.click()
                self.wait_for(resolving.is_set)
                started = time.monotonic()
                window.close()
                self.assertLess(time.monotonic() - started, 1.0)
                QTimer.singleShot(0, heartbeat.set)
                self.wait_for(heartbeat.is_set)
                self.assertTrue(window.isVisible())
                self.assertIsNotNone(window._thread)
                self.assertIsNone(window._bound_port)
                listen.assert_not_called()
                release.set()
                self.wait_for(
                    lambda: window._thread is None and not window.isVisible()
                )

            listen.assert_not_called()

    def test_remembered_folder_removed_between_activations_uses_default(self) -> None:
        output = Path(self.default_root.name) / "remembered"
        output.mkdir()
        window = self.make_remembered_window(output)
        self.start(window)
        self.assertEqual(window._output_dir, output)
        self.stop(window)
        output.rmdir()

        self.start(window)

        self.assertFalse(output.exists())
        self.assertTrue(self.default_receive_dir.is_dir())
        self.assertEqual(window._output_dir, self.default_receive_dir)
        self.assertEqual(window.destination.text(), str(self.default_receive_dir))
        self.remember_receive_dir.assert_not_called()
        self.stop(window)

    def test_receive_selection_cancels_only_automatic_probe(self) -> None:
        started = threading.Event()
        release = threading.Event()
        self.addCleanup(release.set)

        def probe_until_cancelled(_ip: str, *, cancel=None):
            started.set()
            release.wait(5)
            self.assertTrue(cancel())
            return gui.ProbeResult(gui.ProbeStatus.NOT_RUNNING, "Server not ready")

        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window.ip.setEditText("192.0.2.1")
        window._ip_probe_timer.stop()
        with patch.object(gui, "probe", side_effect=probe_until_cancelled):
            window._probe()
            self.assertTrue(started.wait(1))
            self.assertTrue(window.direction.isEnabled())
            self.assertFalse(window.btn_add_files.isEnabled())
            self.assertFalse(window.table.acceptDrops())
            try:
                started_at = time.monotonic()
                window.direction.setCurrentIndex(1)
                self.assertLess(time.monotonic() - started_at, 1)
                self.assertTrue(window._receive_mode)
                self.assertFalse(window._probing)
                self.assertFalse(window.btn_send.isEnabled())
                # A result emitted just before the switch can still be queued
                # on Qt's main thread. Only finished should retire this probe.
                old_probe = window._worker
                with patch.object(window, "_cleanup_thread") as cleanup:
                    window._on_probe(gui.ProbeResult(gui.ProbeStatus.READY, "Ready"), old_probe)
                    window._on_probe_fail("late failure", old_probe)
                cleanup.assert_not_called()
            finally:
                release.set()
            self.wait_for(lambda: window._thread is None)
        self.assertTrue(window.btn_send.isEnabled())
        self.assertEqual(window.conn_tip.text(), "STOPPED")
        self.assertEqual(window.btn_send.text(), "Enable reception")
        window._on_probe(
            gui.ProbeResult(
                gui.ProbeStatus.READY,
                "Ready",
                ip="192.0.2.1",
                target="next",
            )
        )
        self.assertEqual(window.conn_tip.text(), "STOPPED")

    def test_receive_selection_stays_locked_during_manual_probe(self) -> None:
        window = gui.MainWindow(receive_port=0)
        self.windows.append(window)
        window.ip.setEditText("192.0.2.1")
        window._ip_probe_timer.stop()
        with patch.object(window, "_start_worker"):
            window._probe(manual=True)

        self.assertTrue(window._probing)
        self.assertFalse(window.direction.isEnabled())

    def test_late_probe_signal_cannot_cleanup_receiver_or_new_probe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            self.load_config.return_value = {
                "ip_history": [],
                "last_ip": "",
                "last_browse_dir": "",
                "last_receive_dir": str(output),
            }
            window = gui.MainWindow(receive_port=0)
            self.windows.append(window)
            window.ip.setEditText("192.0.2.1")
            window._ip_probe_timer.stop()
            started = threading.Event()

            def probe_until_cancelled(_ip: str, *, cancel=None):
                started.set()
                while not (cancel and cancel()):
                    time.sleep(0.005)
                return gui.ProbeResult(
                    gui.ProbeStatus.NOT_RUNNING, "Server not ready"
                )

            with patch.object(gui, "probe", side_effect=probe_until_cancelled):
                window._probe()
                self.assertTrue(started.wait(1))
                old_probe = window._worker
                assert isinstance(old_probe, gui.ProbeWorker)
                window.direction.setCurrentIndex(1)
                self.wait_for(lambda: window._thread is None)

            port = self.start(window)
            receiver = window._worker
            receiver_thread = window._thread
            late = gui.ProbeResult(
                gui.ProbeStatus.READY,
                "Ready",
                ip="192.0.2.1",
                target="next",
            )
            window._on_probe(late, old_probe)
            window._on_probe_fail("late failure", old_probe)
            self.assertIs(window._worker, receiver)
            self.assertIs(window._thread, receiver_thread)
            self.assertEqual(window.conn_tip.text(), "LISTENING")
            self.assertGreater(port, 0)
            self.stop(window)

            window.direction.setCurrentIndex(0)
            started.clear()
            with patch.object(gui, "probe", side_effect=probe_until_cancelled):
                window._probe()
                self.assertTrue(started.wait(1))
                new_probe = window._worker
                new_thread = window._thread
                window._on_probe(late, old_probe)
                window._on_probe_fail("late failure", old_probe)
                self.assertIs(window._worker, new_probe)
                self.assertIs(window._thread, new_thread)
                window.direction.setCurrentIndex(1)
                self.wait_for(lambda: window._thread is None)

            self.assertFalse(window._probing)
            self.assertIsNone(window._thread)

    def test_probe_signals_return_to_gui_thread_before_cleanup(self) -> None:
        class RecordingWindow(gui.MainWindow):
            def __init__(self):
                self.finished_threads = []
                self.failed_threads = []
                super().__init__(receive_port=0)

            def _on_probe(self, result, source=None):
                self.finished_threads.append(QThread.currentThread())
                super()._on_probe(result, source)

            def _on_probe_fail(self, message, source=None):
                self.failed_threads.append(QThread.currentThread())
                super()._on_probe_fail(message, source)

        window = RecordingWindow()
        self.windows.append(window)
        window.ip.setEditText("192.0.2.1")
        window._ip_probe_timer.stop()
        result = gui.ProbeResult(
            gui.ProbeStatus.NOT_RUNNING,
            "Server not ready",
            ip="192.0.2.1",
        )

        with patch.object(gui, "probe", return_value=result):
            window._probe()
            self.wait_for(lambda: not window._probing)

        self.assertEqual(window.finished_threads, [self.app.thread()])
        self.assertIsNone(window._thread)

        with patch.object(gui, "probe", side_effect=RuntimeError("probe failed")):
            window._probe()
            self.wait_for(lambda: not window._probing)

        self.assertEqual(window.failed_threads, [self.app.thread()])
        self.assertIsNone(window._thread)

    def test_destroyed_probe_drops_queued_signals_before_new_worker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            window = gui.MainWindow(receive_port=0)
            self.windows.append(window)
            receiver = gui.ReceiveWorker(Path(td), 0)
            window._worker = receiver
            window._receive_mode = True
            result = gui.ProbeResult(
                gui.ProbeStatus.READY,
                "Ready",
                ip="192.0.2.1",
                target="next",
            )

            with patch.object(window, "_cleanup_thread") as cleanup:
                old_finished = gui.ProbeWorker("192.0.2.1")
                old_finished.finished.connect(
                    window._on_probe,
                    Qt.ConnectionType.QueuedConnection,
                )
                old_finished.finished.emit(result)
                old_finished.deleteLater()
                QCoreApplication.sendPostedEvents(
                    old_finished, QEvent.DeferredDelete
                )
                self.app.processEvents()

                self.assertIs(window._worker, receiver)
                cleanup.assert_not_called()

                new_probe = gui.ProbeWorker("192.0.2.2")
                window._worker = new_probe
                window._receive_mode = False
                old_failed = gui.ProbeWorker("192.0.2.1")
                old_failed.failed.connect(
                    window._on_probe_fail,
                    Qt.ConnectionType.QueuedConnection,
                )
                old_failed.failed.emit("late failure")
                old_failed.deleteLater()
                QCoreApplication.sendPostedEvents(
                    old_failed, QEvent.DeferredDelete
                )
                self.app.processEvents()

                self.assertIs(window._worker, new_probe)
                cleanup.assert_not_called()

    def test_receive_address_uses_zx_route_or_active_ipv4_interfaces(self) -> None:
        up = QNetworkInterface.InterfaceFlag.IsUp
        running = QNetworkInterface.InterfaceFlag.IsRunning

        def interface(flags, *addresses):
            entries = []
            for address in addresses:
                entry = QNetworkAddressEntry()
                entry.setIp(QHostAddress(address))
                entries.append(entry)
            return Mock(flags=Mock(return_value=flags), addressEntries=Mock(return_value=entries))

        interfaces = [
            interface(up | running, "192.168.0.75", "fe80::1"),
            interface(up | running, "10.0.0.2", "127.0.0.1", "0.0.0.0"),
            interface(up, "192.168.1.4"),
        ]
        with (
            patch.object(gui.QNetworkInterface, "allInterfaces", return_value=interfaces) as all_interfaces,
            patch.object(gui.socket, "socket") as route,
        ):
            route.return_value.__enter__.return_value.getsockname.return_value = ("192.168.0.75", 50000)
            self.assertEqual(gui._receive_addresses("192.168.0.122"), ["192.168.0.75"])
            route.side_effect = OSError("No route")
            self.assertEqual(gui._receive_addresses("192.168.0.122"), ["10.0.0.2", "192.168.0.75"])
            all_interfaces.return_value = []
            self.assertEqual(gui._receive_addresses(""), [])

        window = gui.MainWindow()
        self.windows.append(window)
        window.direction.setCurrentIndex(1)
        with patch.object(gui, "_receive_addresses", return_value=[]):
            window._on_receive_ready("0.0.0.0", 6144)
        self.assertIn("No local IPv4 address", window.receive_address.text())
        self.assertNotIn("0.0.0.0", window.receive_address.text())

    def test_sequential_empty_duplicate_and_unsafe_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            existing = output / "SAME"
            existing.write_bytes(b"old")
            window = self.make_window(output)
            with patch.object(gui, "_receive_addresses", return_value=["192.168.0.75"]):
                port = self.start(window)
            address_text = f"192.168.0.75:{port}"
            self.assertEqual(window.receive_address.text(), address_text)

            def rows():
                return [window.table.topLevelItem(i).text(0)
                        for i in range(window.table.topLevelItemCount())]

            # A transfer after a successful one replaces the list; a failure stays.
            self.assertEqual(self.exchange(port, file_frame("FIRST.BIN", b"abc")), b"OK\r\n")
            self.wait_for(lambda: "OK" in window.table.topLevelItem(0).text(3))
            self.assertEqual(self.exchange(port, file_frame("EMPTY", b"")), b"OK\r\n")
            self.wait_for(lambda: rows() == ["EMPTY"])
            self.assertEqual(window.table.topLevelItem(0).text(2), "0B")
            self.assertEqual(self.exchange(port, file_frame("SAME", b"new")), b"OK\r\n")
            self.assertEqual(self.exchange(port, file_frame("../BAD", b"bad")), b"ER\r\n")
            self.wait_for(lambda: window.table.topLevelItemCount() == 2)
            self.assertEqual(rows()[0], "SAME")
            self.assertIn("Replaced", window.table.topLevelItem(0).toolTip(3))
            self.assertIn("Error", window.table.topLevelItem(1).text(3))
            self.assertEqual(window.queue_info.text(), "1 file  ·  3 B received")
            self.assertEqual(self.exchange(port, file_frame("AFTER", b"z")), b"OK\r\n")
            self.wait_for(lambda: window.table.topLevelItemCount() == 3)
            self.assertEqual(self.exchange(port, file_frame("LAST", b"")), b"OK\r\n")
            self.wait_for(lambda: rows() == ["LAST"])

            self.assertEqual((output / "FIRST.BIN").read_bytes(), b"abc")
            self.assertEqual((output / "EMPTY").read_bytes(), b"")
            self.assertEqual(existing.read_bytes(), b"new")
            self.assertEqual(window.receive_address.text(), address_text)
            self.assertFalse(window.receive_address.isHidden())
            self.assertEqual(
                sorted(path.name for path in output.iterdir()),
                ["AFTER", "EMPTY", "FIRST.BIN", "LAST", "SAME"],
            )
            self.stop(window)
            self.assertFalse(window.receive_address.isHidden())

            restarted_port = self.start(window)
            self.assertGreater(restarted_port, 0)
            self.stop(window)

    def test_batch_is_prelisted_and_tracks_global_progress_on_one_connection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            names = ["FIRST.BIN", "SECOND.BIN"]
            payloads = [b"abc", b"defgh"]
            manifest = build_queue_manifest_payload(
                names,
                sum(map(len, payloads)),
                sizes=[len(payload) for payload in payloads],
            )

            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(build_queue_manifest_header(manifest, 2) + manifest)
                self.assertEqual(sender.recv(16), b"OK\r\n")
                self.wait_for(lambda: window.table.topLevelItemCount() == 2)
                self.assertEqual(window.table.topLevelItem(0).text(0), names[0])
                self.assertEqual(
                    window.table.topLevelItem(0).text(1), str(output / names[0])
                )
                self.assertEqual(window.table.topLevelItem(0).text(2), "3B")
                self.assertEqual(window.table.topLevelItem(0).text(3), "… Pending")
                self.assertEqual(window.table.topLevelItem(1).text(3), "… Pending")
                self.assertEqual(window.queue_info.text(), "2 files  ·  8 B to receive")

                sender.sendall(
                    lain_data_header(
                        len(payloads[0]),
                        crc16_ccitt_bytes(payloads[0]),
                        index=1,
                        total=2,
                        name=names[0],
                    )
                    + payloads[0]
                )
                self.assertEqual(sender.recv(16), b"OK\r\n")
                self.wait_for(lambda: window.table.topLevelItem(0).text(3) == "✓ OK")
                self.assertEqual(window.conn_tip.text(), "SPECTRUM CONNECTED")
                self.assertEqual(window.table.topLevelItem(1).text(3), "… Pending")

                sender.sendall(
                    lain_data_header(
                        len(payloads[1]),
                        crc16_ccitt_bytes(payloads[1]),
                        index=2,
                        total=2,
                        name=names[1],
                    )
                    + payloads[1]
                )
                self.assertEqual(sender.recv(16), b"OK\r\n")

            self.wait_for(lambda: window.table.topLevelItem(1).text(3) == "✓ OK")
            self.wait_for(lambda: window.conn_tip.text() == "LISTENING")
            self.assertEqual(window.progress.value(), 100)
            self.assertEqual(window.lbl_file.text(), f"2/2  {names[1]}")
            self.assertEqual(window.lbl_bytes.text(), "8 B / 8 B")
            self.assertEqual((output / names[0]).read_bytes(), payloads[0])
            self.assertEqual((output / names[1]).read_bytes(), payloads[1])
            self.stop(window)

    def test_classic_folder_batch_rows_and_files_land_in_that_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            names = ["Zosya/A.TAP", "Zosya/B.TAP"]
            payloads = [b"abc", b"defgh"]
            manifest = build_queue_manifest_payload(
                names, 8, sizes=[3, 5], global_unique_dirs=1
            )
            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(build_queue_manifest_header(manifest, 2) + manifest)
                self.assertEqual(sender.recv(16), b"OK\r\n")
                self.wait_for(lambda: window.table.topLevelItemCount() == 2)
                self.assertEqual(window.table.topLevelItem(0).text(0), names[0])
                for index, (name, payload) in enumerate(zip(names, payloads), 1):
                    sender.sendall(
                        lain_data_header(
                            len(payload), crc16_ccitt_bytes(payload),
                            index=index, total=2, name=name,
                        )
                        + payload
                    )
                    self.assertEqual(sender.recv(16), b"OK\r\n")
            self.wait_for(lambda: window.table.topLevelItem(1).text(3) == "✓ OK")
            self.assertEqual(window.table.topLevelItem(0).text(3), "✓ OK")
            self.assertEqual([p.name for p in output.iterdir()], ["Zosya"])
            self.assertEqual((output / names[0]).read_bytes(), payloads[0])
            self.assertEqual((output / names[1]).read_bytes(), payloads[1])
            self.stop(window)

    def test_banner_shows_the_sending_machine_named_by_the_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            window = self.make_window(Path(td))
            port = self.start(window)
            # 2 Classic, 3 Next; 1 (older Spectrum builds) leaves the banner alone.
            for op_id, name, target in ((2, "C.BIN", "classic"), (3, "N.BIN", "next"),
                                        (1, "OLD.BIN", "next"), (2, "C2.BIN", "classic"),
                                        (MASKING_NEXT, "M.BIN", "next")):
                manifest = build_queue_manifest_payload([name], 1, sizes=[1], op_id=op_id)
                with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                    sender.sendall(build_queue_manifest_header(manifest, 1) + manifest)
                    accepted = b"OX\r\n" if op_id == MASKING_NEXT else b"OK\r\n"
                    self.assertEqual(sender.recv(16), accepted)
                    sender.sendall(
                        lain_data_header(1, crc16_ccitt_bytes(b"x"), index=1, total=1, name=name)
                        + b"x"
                    )
                    self.assertEqual(sender.recv(16), b"OK\r\n")
                self.wait_for(
                    lambda: window.table.topLevelItemCount() == 1
                    and window.table.topLevelItem(0).text(0) == name
                    and "OK" in window.table.topLevelItem(0).text(3)
                )
                self.assertEqual(window.banner.target(), target)
            self.stop(window)

    def test_batch_failure_marks_remaining_file_not_sent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            names = ["BAD.BIN", "LATER.BIN"]
            payloads = [b"bad", b"later"]
            manifest = build_queue_manifest_payload(
                names,
                sum(map(len, payloads)),
                sizes=[len(payload) for payload in payloads],
            )

            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(build_queue_manifest_header(manifest, 2) + manifest)
                self.assertEqual(sender.recv(16), b"OK\r\n")
                self.wait_for(lambda: window.table.topLevelItemCount() == 2)
                sender.sendall(
                    lain_data_header(
                        len(payloads[0]),
                        0,
                        index=1,
                        total=2,
                        name=names[0],
                    )
                    + payloads[0]
                )
                self.assertEqual(sender.recv(16), b"ER\r\n")

            self.wait_for(lambda: "Error" in window.table.topLevelItem(0).text(3))
            self.wait_for(
                lambda: window.table.topLevelItem(1).text(3) == "— Not sent"
            )
            self.assertEqual(window.conn_tip.text(), "LISTENING")
            self.assertEqual(window.queue_info.text(), "0 files  ·  0 B received")
            self.assertEqual(list(output.iterdir()), [])
            self.stop(window)

    def test_clear_history_after_a_sender_closes_mid_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            names = ["CUT.BIN", "LATER.BIN"]
            manifest = build_queue_manifest_payload(names, 20, sizes=[10, 10])

            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(build_queue_manifest_header(manifest, 2) + manifest)
                self.assertEqual(sender.recv(16), b"OK\r\n")
                self.wait_for(lambda: window.table.topLevelItemCount() == 2)
                self.assertFalse(window.btn_clear.isEnabled())  # a transfer is under way
                sender.sendall(
                    lain_data_header(10, 0, index=1, total=2, name=names[0]) + b"cut"
                )

            self.wait_for(lambda: "Error" in window.table.topLevelItem(0).text(3))
            self.wait_for(window.btn_clear.isEnabled)
            self.assertEqual(window.conn_tip.text(), "LISTENING")
            window.btn_clear.click()
            self.assertEqual(window.table.topLevelItemCount(), 0)
            self.assertEqual(window.progress.value(), 0)
            self.assertTrue(window.status.text().startswith("Ready to receive"))
            self.assertEqual(window.conn_tip.text(), "LISTENING")
            self.assertFalse(window.btn_clear.isEnabled())

            self.assertEqual(self.exchange(port, file_frame("NEXT.BIN", b"ok")), b"OK\r\n")
            self.wait_for(lambda: "OK" in window.table.topLevelItem(0).text(3))
            self.assertEqual((output / "NEXT.BIN").read_bytes(), b"ok")
            self.wait_for(window.btn_clear.isEnabled)

            # Connected but before any header: nothing to clear under the sender.
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                self.wait_for(lambda: window.conn_tip.text() == "SPECTRUM CONNECTED")
                self.assertFalse(window.btn_clear.isEnabled())
            self.wait_for(lambda: window.conn_tip.text() == "LISTENING")
            self.wait_for(window.btn_clear.isEnabled)
            self.stop(window)

    def test_stored_unconfirmed_file_counts_as_received(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            with patch(
                "bridgezx.transfer._send_receive_reply",
                side_effect=OSError("connection lost"),
            ):
                self.assertEqual(self.exchange(port, file_frame("SAVED.BIN", b"safe")), b"")
                self.wait_for(
                    lambda: window.table.topLevelItem(0).text(3) == "! Unconfirmed"
                )

            self.assertEqual((output / "SAVED.BIN").read_bytes(), b"safe")
            self.assertEqual(window.queue_info.text(), "1 file  ·  4 B received")
            self.stop(window)

    def test_stopping_batch_marks_active_and_pending_files_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            names = ["PARTIAL.BIN", "LATER.BIN"]
            sizes = [100, 5]
            manifest = build_queue_manifest_payload(
                names,
                sum(sizes),
                sizes=sizes,
            )

            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(build_queue_manifest_header(manifest, 2) + manifest)
                self.assertEqual(sender.recv(16), b"OK\r\n")
                sender.sendall(
                    lain_data_header(
                        sizes[0],
                        0,
                        index=1,
                        total=2,
                        name=names[0],
                    )
                    + b"short"
                )
                self.wait_for(
                    lambda: "Receiving" in window.table.topLevelItem(0).text(3)
                )
                window.btn_send.click()
                self.wait_for(lambda: window._thread is None)

            self.assertIn("Cancelled", window.table.topLevelItem(0).text(3))
            self.assertIn("Cancelled", window.table.topLevelItem(1).text(3))
            self.assertEqual(window.conn_tip.text(), "STOPPED")
            self.assertEqual(list(output.iterdir()), [])

    def test_done_snapshot_finishes_an_all_empty_batch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            window = self.make_window(Path(td))
            window._on_receive_progress(
                gui.ProgressSnapshot(
                    phase="queue",
                    message="Receiving queue: 2 files",
                    file_total=2,
                    bytes_total=0,
                    receive_queue=(("A", "0B"), ("B", "0B")),
                )
            )
            window._on_receive_progress(
                gui.ProgressSnapshot(
                    phase="done",
                    message="Received 2 files (0 bytes)",
                    percent=100,
                    file_index=2,
                    file_total=2,
                    bytes_total=0,
                    bytes_sent=0,
                    eta_s=0,
                )
            )

            self.assertEqual(window.progress.value(), 100)
            self.assertEqual(window.lbl_bytes.text(), "0 B / 0 B")
            self.assertEqual(window.conn_tip.text(), "LISTENING")

    def test_stop_cancels_active_receive_and_close_stops_idle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            window.show()
            self.app.processEvents()
            port = self.start(window)
            sender_done = threading.Event()

            def send_partial() -> None:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
                        client.sendall(
                            lain_data_header(
                                100,
                                0,
                                index=1,
                                total=1,
                                name="PARTIAL.BIN",
                            )
                            + b"short"
                        )
                        try:
                            client.recv(16)
                        except OSError:
                            pass
                finally:
                    sender_done.set()

            sender = threading.Thread(target=send_partial)
            sender.start()
            self.wait_for(lambda: "Receiving PARTIAL.BIN" in window.status.text())
            self.assertEqual(window.conn_tip.text(), "SPECTRUM CONNECTED")
            self.assertIn("PARTIAL.BIN", window.lbl_file.text())
            self.assertEqual(window.progress.maximum(), 100)
            self.assertIn("Receiving", window.table.topLevelItem(0).text(3))
            window.direction.setCurrentIndex(0)
            self.assertTrue(window._receive_mode)
            window.btn_send.click()
            self.wait_for(lambda: window._thread is None)
            sender.join(2)
            self.assertTrue(sender_done.is_set())
            self.assertEqual(list(output.iterdir()), [])
            self.assertIn("Cancelled", window.table.topLevelItem(0).text(3))
            self.assertTrue(window.isVisible())

            close_window = self.make_window(output)
            self.start(close_window)
            close_window.close()
            self.assertIsNone(close_window._thread)

    def test_close_stops_idle_listener(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            window = self.make_window(Path(td))
            window.show()
            self.app.processEvents()
            self.start(window)
            window.close()
            self.wait_for(lambda: window._thread is None)
            self.assertFalse(window.isVisible())

    def test_progress_and_send_queue_survive_direction_changes_without_zx_probe(self) -> None:
        with tempfile.TemporaryDirectory() as td, patch.object(gui, "probe") as probe_zx:
            output = Path(td)
            queued = output / "LOCAL.BIN"
            queued.write_bytes(b"queued")
            window = gui.MainWindow(receive_port=0)
            self.windows.append(window)
            window.resize(800, 560)
            window.show()
            window.ip.setEditText("")
            window._queue = [(str(queued), "LOCAL.BIN")]
            window._file_status[str(queued)] = "ok"
            window._refresh_queue()
            window._server_target = "next"
            window.direction.setCurrentIndex(1)
            with (
                patch.object(gui.QFileDialog, "getExistingDirectory", return_value=str(output)),
            ):
                window._choose_receive_folder()
            window._probe(manual=True)
            window._probe_initial_ip()
            self.assertFalse(window._probing)
            self.assertEqual(window.conn_tip.text(), "STOPPED")
            self.assertFalse(window.table.acceptDrops())
            self.assertEqual(window.table.headerItem().text(1), "Destination")
            port = self.start(window)
            remote_name = "X" * 100 + ".BIN"
            payload = b"x" * (gui.C.CHUNK_SIZE * 3)
            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(file_frame(remote_name, payload)[:-len(payload)])
                sender.sendall(payload[:gui.C.CHUNK_SIZE])
                self.wait_for(lambda: window.progress.value() == 33)
                self.assertEqual(window.conn_tip.text(), "SPECTRUM CONNECTED")
                self.assertEqual(window.width(), 800)
                self.assertEqual(window.lbl_file.text(), remote_name)
                self.assertEqual(
                    window.lbl_bytes.text(),
                    f"{gui._fmt_bytes(gui.C.CHUNK_SIZE)} / {gui._fmt_bytes(len(payload))}",
                )
                self.assertNotEqual(window.lbl_speed.text(), gui._fmt_speed(0.0))
                sender.sendall(payload[gui.C.CHUNK_SIZE:])
                self.assertEqual(sender.recv(16), b"OK\r\n")
            self.wait_for(lambda: window.table.topLevelItem(0).text(3) == "✓ OK")
            self.assertEqual(window.progress.value(), 100)
            self.assertEqual((output / remote_name).read_bytes(), payload)
            self.stop(window)
            window.direction.setCurrentIndex(0)
            self.assertEqual(window._queue, [(str(queued), "LOCAL.BIN")])
            self.assertEqual(window.table.topLevelItem(0).text(0), "LOCAL.BIN")
            self.assertEqual(window.table.topLevelItem(0).text(3), "✓ OK")
            self.assertEqual(window.conn_tip.text(), "Spectrum status unknown")
            self.assertFalse(window.btn_send.isEnabled())
            self.assertTrue(window.ip.isEnabled())
            self.assertTrue(window.btn_probe.isEnabled())
            window.direction.setCurrentIndex(1)
            self.assertEqual(window.table.topLevelItem(0).text(0), remote_name)
            window._clear_queue()
            self.assertEqual(window.table.topLevelItemCount(), 0)
            self.assertEqual(window._queue, [(str(queued), "LOCAL.BIN")])
            self.assertTrue((output / remote_name).exists())
            probe_zx.assert_not_called()

    def test_close_during_partial_file_stops_socket_and_discards_incomplete_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            with socket.create_connection(("127.0.0.1", port), timeout=2) as sender:
                sender.sendall(file_frame("PARTIAL.BIN", b"x" * 100)[:-100] + b"short")
                self.wait_for(lambda: "Receiving PARTIAL.BIN" in window.status.text())
                window.close()
                self.assertIsNone(window._thread)
                self.assertEqual(list(output.iterdir()), [])
                self.assertEqual(sender.recv(16), b"")

    def test_update_waits_for_listener_stop_and_returns_to_zx_connection_controls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            window = self.make_window(Path(td))
            self.start(window)
            self.assertFalse(window._start_update_check())
            self.assertTrue(window._receive_mode)
            self.stop(window)
            with patch.object(window, "_start_release_check") as check:
                self.assertTrue(window._start_update_check())
            check.assert_called_once()
            self.assertFalse(window._receive_mode)
            self.assertEqual(window.direction.currentIndex(), 0)
            self.assertFalse(window._probing)
            self.assertFalse(window._ip_probe_timer.isActive())
            self.assertFalse(window.direction.isEnabled())
            window._finish_update_state()

    def test_stop_during_reply_wait_keeps_published_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            output = Path(td)
            window = self.make_window(output)
            port = self.start(window)
            acknowledged = threading.Event()
            release = threading.Event()

            def send_and_hold() -> None:
                with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
                    client.sendall(file_frame("KEPT.BIN", b"safe"))
                    if client.recv(16) == b"OK\r\n":
                        acknowledged.set()
                    release.wait(3)

            sender = threading.Thread(target=send_and_hold)
            sender.start()
            self.assertTrue(acknowledged.wait(2))
            self.wait_for(lambda: (output / "KEPT.BIN").exists())
            self.stop(window)
            release.set()
            sender.join(2)

            self.assertEqual((output / "KEPT.BIN").read_bytes(), b"safe")
            self.wait_for(lambda: window.table.topLevelItemCount() == 1)

    def test_bind_failure_can_restart_and_rapid_cancel_does_not_hang(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            blocker = socket.socket()
            blocker.bind(("0.0.0.0", 0))
            blocker.listen(1)
            port = blocker.getsockname()[1]
            window = self.make_window(Path(td), port=port)

            window._send_or_cancel()
            self.wait_for(lambda: window._thread is None)
            self.assertIn("Receiver error", window.status.text())
            self.assertEqual(window.conn_tip.text(), "LISTEN FAILED")
            blocker.close()

            self.assertEqual(self.start(window), port)
            self.stop(window)
            window._send_or_cancel()
            worker = window._worker
            self.assertIsNotNone(worker)
            assert worker is not None
            worker.cancel()
            self.wait_for(lambda: window._thread is None)

    def test_open_receive_folder_and_row_activation_handle_missing_folders(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            output = root / "BridgeZX"
            window = gui.MainWindow(receive_port=0)
            self.windows.append(window)
            window.direction.setCurrentIndex(1)
            window._set_receive_destination(output)
            self.assertFalse(output.exists())

            with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as opened:
                window.btn_open_folder.click()
                opened.assert_called_once_with(QUrl.fromLocalFile(str(output)))
            self.assertTrue(output.is_dir())

            missing_sub = output / "DeletedSub"
            item = gui.QTreeWidgetItem(["FILE.BIN", str(missing_sub / "FILE.BIN"), "1B", "✓ OK"])
            window.table.addTopLevelItem(item)
            with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as opened:
                window.table.itemActivated.emit(item, 0)
                opened.assert_called_once_with(QUrl.fromLocalFile(str(output)))

            blocked = root / "not-a-dir"
            blocked.write_text("file", encoding="utf-8")
            window._set_receive_destination(blocked)
            with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as opened:
                window.btn_open_folder.click()
                opened.assert_not_called()
            self.assertIn("unavailable", window.status.text().lower())

    def test_receive_worker_cancel_ignores_socket_close_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            worker = gui.ReceiveWorker(Path(td), 0)
            sock = Mock()
            sock.close.side_effect = OSError("already closed")
            worker._active_sock.append(sock)
            with patch.object(gui.sys, "platform", "win32"):
                worker.cancel()
            sock.shutdown.assert_called_once()
            sock.close.assert_called_once()

    def test_sizes_reach_gigabytes(self) -> None:
        number = gui.QLocale().toString
        self.assertEqual(gui._fmt_bytes(1024**3 - 1024**2), f"{number(1023.0, 'f', 2)} MB")
        self.assertEqual(gui._fmt_bytes(3 * 1024**3), f"{number(3.0, 'f', 2)} GB")

    def test_received_status_formats_large_file_size_with_fmt_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            window = self.make_window(Path(td))
            window._receive_item = gui.QTreeWidgetItem(["BIG.BIN", str(Path(td) / "BIG.BIN"), "2K", ""])
            window.table.addTopLevelItem(window._receive_item)
            window._on_received(
                gui.ReceiveResult(
                    True,
                    "Received BIG.BIN",
                    path=Path(td) / "BIG.BIN",
                    file_size=2048,
                    stored=True,
                    confirmed=True,
                )
            )
            self.assertEqual(
                window.status.text(),
                f"Received BIG.BIN ({gui._fmt_bytes(2048)}). Ready for more files.",
            )


if __name__ == "__main__":
    unittest.main()
