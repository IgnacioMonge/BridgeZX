"""Qt worker shutdown regression test."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QAbstractAnimation, QCoreApplication, QEvent, Qt
    from PySide6.QtGui import QAction, QColor, QImage, QPixmap
    from PySide6.QtWidgets import QApplication
except ImportError:
    QT_AVAILABLE = False
else:
    QT_AVAILABLE = True
    from bridgezx.gui import app as gui
    from bridgezx.gui.mosaic import CLASSIC_STRIP_SOURCE_RIGHT, faded_hardware_strip
    from bridgezx.transfer import (
        ProbeResult,
        ProbeStatus,
        ProgressSnapshot,
        TransferResult,
    )
    from bridgezx.updates import ClientRelease, ReleaseAsset, ServerRelease


@unittest.skipUnless(QT_AVAILABLE, "PySide6 is not installed")
class TestGuiShutdown(unittest.TestCase):
    @staticmethod
    def _cleanup_window(app: QApplication, window: gui.MainWindow) -> None:
        try:
            window.close()
            window.deleteLater()
        except RuntimeError:
            pass
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def make_window(self) -> tuple[QApplication, gui.MainWindow]:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        self.addCleanup(self._cleanup_window, app, window)
        return app, window

    def _wait_until(
        self, app: QApplication, condition: Callable[[], bool], timeout: float = 2
    ) -> None:
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition(), "Qt operation did not finish before timeout")

    @staticmethod
    def _deliver_probe(window: gui.MainWindow, result: ProbeResult) -> None:
        source = gui.ProbeWorker(result.ip or "192.0.2.1")
        window._worker = source
        window._on_probe(result, source)

    @staticmethod
    def _deliver_probe_failure(window: gui.MainWindow, message: str) -> None:
        source = gui.ProbeWorker("192.0.2.1")
        window._worker = source
        window._on_probe_fail(message, source)

    def test_update_feedback_is_bright_and_tracks_download_bytes(self) -> None:
        app, window = self.make_window()

        window._set_updating(True)
        window._begin_update_progress("Desktop client package")
        self.assertIn(gui.TEXT, window.status.styleSheet())
        self.assertEqual(window.progress.maximum(), 0)
        self.assertIn(gui.YELLOW, window.progress.styleSheet())

        window._on_update_download_progress(1, 4)
        self.assertEqual(window.progress.maximum(), 1000)
        self.assertEqual(window.progress.value(), 250)
        self.assertIn(gui.GREEN, window.progress.styleSheet())
        self.assertEqual(window.lbl_bytes.text(), "1 B / 4 B")

        window._on_update_message("Client archive verified; preparing replacement…")
        self.assertEqual(window.progress.maximum(), 0)
        self.assertIn(gui.YELLOW, window.progress.styleSheet())
        self.assertEqual(window.lbl_bytes.text(), "")

        window._finish_update_state()
        self.assertIn(gui.TEXT_DIM, window.status.styleSheet())
        self.assertEqual(window.progress.accessibleName(), "Transfer progress")
        self.assertEqual(window.progress.maximum(), 100)
        self.assertEqual(window.progress.value(), 0)

    def test_completed_client_rollback_is_kept_until_clean_window_close(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            backup = Path(tmp) / "BridgeZX.previous-0123456789abcdef"
            stage = Path(tmp) / "bridgezx-client-update-complete"
            backup.mkdir()
            stage.mkdir()
            (stage / "install.complete").write_text(
                "0123456789abcdef\n", encoding="ascii"
            )
            cleanup = gui.CompletedUpdateCleanup(backup, stage)
            window._defer_completed_update_cleanup((cleanup, cleanup))

            self.assertEqual(window._completed_update_cleanups, [cleanup])
            self.assertTrue(backup.exists())
            self.assertTrue(stage.exists())
            window.close()
            self.assertFalse(backup.exists())
            self.assertFalse(stage.exists())
            self.assertEqual(window._completed_update_cleanups, [])

    def test_confirmed_server_keeps_client_stage_when_restart_cannot_launch(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bridgezx-client-update-test"
            bundle = root / "BridgeZX"
            bundle.mkdir(parents=True)
            launcher = bundle / "BridgeZX.exe"
            launcher.write_bytes(b"client")
            window._staged_client = gui.StagedClientUpdate(
                root,
                bundle,
                launcher,
                Path(tmp) / "installed" / "BridgeZX",
                "1.2",
                "q3",
                "windows-x64",
            )
            window._set_updating(True)
            with (
                patch.object(
                    gui,
                    "launch_client_installer",
                    side_effect=gui.UpdateError("launch failed"),
                ),
                patch.object(gui, "update_message"),
            ):
                window._on_update_finished(gui.TransferResult(True, "confirmed"))
                self._wait_until(
                    app, lambda: not window._updating and window._thread is None
                )

            self.assertTrue(root.exists())
            self.assertIsNotNone(window._staged_client)
            self.assertEqual(window._pending_update_action, "activate-client")
            self.assertFalse(window._updating)
            self.assertIn("already updated", window.status.text())

            window.close()
            self.assertFalse(root.exists())

    def test_late_close_cannot_discard_client_after_server_confirmation(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bridgezx-client-update-test"
            bundle = root / "BridgeZX"
            bundle.mkdir(parents=True)
            launcher = bundle / "BridgeZX.exe"
            launcher.write_bytes(b"client")
            window._staged_client = gui.StagedClientUpdate(
                root,
                bundle,
                launcher,
                Path(tmp) / "installed" / "BridgeZX",
                "1.2",
                "q4",
                "windows-x64",
            )
            window._close_after_update = True
            window._set_updating(True)
            with (
                patch.object(gui, "launch_client_installer") as launch,
                patch.object(gui, "update_message"),
                patch.object(app, "quit") as quit_application,
            ):
                window._on_update_finished(gui.TransferResult(True, "confirmed"))
                self._wait_until(
                    app, lambda: quit_application.called and window._thread is None
                )

            launch.assert_called_once()
            quit_application.assert_called_once()
            self.assertTrue(root.exists())
            self.assertIsNone(window._staged_client)

    def test_client_installer_handshake_keeps_qt_responsive_and_stage_until_accepted(self) -> None:
        app, window = self.make_window()
        window.show()
        entered = threading.Event()
        accepted = threading.Event()
        launch_threads: list[int] = []
        heartbeat: list[bool] = []
        timer = gui.QTimer(window)
        timer.setInterval(1)
        timer.timeout.connect(lambda: heartbeat.append(True))

        def launch(_staged: gui.StagedClientUpdate) -> None:
            launch_threads.append(threading.get_ident())
            entered.set()
            if not accepted.wait(2):
                raise gui.UpdateError("Installer acceptance timed out")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir()
            staged = gui.StagedClientUpdate(
                root, root / "BridgeZX", root / "launcher", Path(tmp) / "live",
                "1.2", "q3", "windows-x64",
            )
            window._staged_client = staged
            window._set_updating(True)
            with (
                patch.object(gui, "launch_client_installer", side_effect=launch) as installer,
                patch.object(gui, "update_message"),
                patch.object(app, "quit") as quit_application,
            ):
                timer.start()
                try:
                    before = time.monotonic()
                    window._activate_staged_client()
                    self.assertLess(time.monotonic() - before, 0.5)
                    self._wait_until(app, lambda: entered.is_set() and len(heartbeat) >= 3)
                    installer.assert_called_once_with(staged)
                    self.assertEqual(len(launch_threads), 1)
                    self.assertNotEqual(launch_threads[0], threading.get_ident())
                    self.assertTrue(window._updating)
                    self.assertIs(window._staged_client, staged)
                    self.assertTrue(root.exists())
                    quit_application.assert_not_called()

                    before = time.monotonic()
                    self.assertFalse(window.close())
                    self.assertLess(time.monotonic() - before, 0.5)
                    self.assertTrue(window.isVisible())
                    self.assertIs(window._staged_client, staged)
                    self.assertTrue(root.exists())
                    quit_application.assert_not_called()

                    accepted.set()
                    self._wait_until(
                        app, lambda: quit_application.called and window._thread is None
                    )
                    quit_application.assert_called_once_with()
                    self.assertIsNone(window._staged_client)
                    self.assertFalse(window._updating)
                    self.assertTrue(root.exists())
                    window.close()
                    self.assertTrue(root.exists())
                finally:
                    accepted.set()
                    timer.stop()
                    self._wait_until(app, lambda: window._thread is None)

    def test_client_installer_failure_after_close_keeps_stage_for_normal_retry(self) -> None:
        app, window = self.make_window()
        window.show()
        entered = threading.Event()
        finish_handshake = threading.Event()
        attempts: list[gui.StagedClientUpdate] = []

        def launch_installer(staged: gui.StagedClientUpdate) -> None:
            attempts.append(staged)
            if len(attempts) == 1:
                entered.set()
                finish_handshake.wait(2)
                raise gui.UpdateError("launch failed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir()
            staged = gui.StagedClientUpdate(
                root, root / "BridgeZX", root / "launcher", Path(tmp) / "live",
                "1.2", "q3", "windows-x64",
            )
            window._staged_client = staged
            window._set_updating(True)
            with (
                patch.object(
                    gui, "launch_client_installer",
                    side_effect=launch_installer,
                ) as launch,
                patch.object(gui, "update_message"),
                patch.object(app, "quit") as quit_application,
                patch.object(window, "_start_release_check") as check,
                patch.object(window, "_start_client_stage") as download,
            ):
                try:
                    window._activate_staged_client()
                    self._wait_until(app, entered.is_set)
                    self.assertFalse(window.close())
                    self.assertIs(window._staged_client, staged)
                    self.assertTrue(root.exists())
                    quit_application.assert_not_called()
                finally:
                    finish_handshake.set()
                    self._wait_until(app, lambda: window._thread is None)
                self._wait_until(
                    app, lambda: not window._updating and window._thread is None
                )
                self.assertIs(window._staged_client, staged)
                self.assertEqual(window._pending_update_action, "activate-client")
                self.assertTrue(root.exists())
                self.assertTrue(window.isVisible())
                self.assertFalse(window._close_after_update)
                quit_application.assert_not_called()

                self.assertTrue(window._start_update_check())
                self._wait_until(
                    app, lambda: quit_application.called and window._thread is None
                )
                self.assertEqual(launch.call_count, 2)
                self.assertTrue(all(call.args == (staged,) for call in launch.call_args_list))
                check.assert_not_called()
                download.assert_not_called()
                quit_application.assert_called_once_with()
                self.assertIsNone(window._staged_client)
                self.assertEqual(window._pending_update_action, "")
                self.assertTrue(root.exists())

    def test_queued_update_completion_honors_close_before_the_next_stage(self) -> None:
        _, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir()
            staged = gui.StagedClientUpdate(
                root, root / "BridgeZX", root / "launcher", Path(tmp) / "live",
                "1.2", "q4", "windows-x64",
            )
            for completion in ("metadata", "stage"):
                with (
                    self.subTest(completion=completion),
                    patch.object(window, "_start_server_update") as server,
                    patch.object(window, "_activate_staged_client") as activate,
                    patch.object(window, "_start_update_probe") as probe,
                    patch.object(window, "_offer_update_plan") as offer,
                    patch.object(gui.QTimer, "singleShot") as schedule,
                ):
                    window._set_updating(True)
                    window._close_after_update = True
                    if completion == "metadata":
                        window._on_update_checked(gui.Release("1.2", {}, protocol="q4"))
                    else:
                        window._on_client_staged(staged)
                    server.assert_not_called()
                    activate.assert_not_called()
                    offer.assert_not_called()
                    probe.assert_not_called()
                    schedule.assert_called_once_with(0, window.close)
                    self.assertFalse(window._updating)
            self.assertFalse(root.exists())

    def test_server_retry_requires_a_new_plan_after_switching_ip(self) -> None:
        _, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "stage"
            root.mkdir()
            window.ip.setEditText("192.0.2.1")
            window._staged_client = gui.StagedClientUpdate(
                root, root / "BridgeZX", root / "launcher", Path(tmp) / "live",
                "1.2", "q4", "windows-x64",
            )
            window._retain_staged_update("retry-server", "Retry pending")
            window.ip.setEditText("192.0.2.2")
            window._ip_probe_timer.stop()
            with patch.object(window, "_start_release_check") as check:
                self.assertTrue(window._start_update_check())
            check.assert_called_once()
            self.assertFalse(root.exists())
            self.assertIsNone(window._staged_client)
            self.assertEqual(window._pending_update_action, "")
            window._finish_update_state()

    def test_unknown_server_keeps_stage_and_update_check_resumes_verification(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bridgezx-client-update-test"
            bundle = root / "BridgeZX"
            bundle.mkdir(parents=True)
            launcher = bundle / "BridgeZX.exe"
            launcher.write_bytes(b"client")
            window._staged_client = gui.StagedClientUpdate(
                root,
                bundle,
                launcher,
                Path(tmp) / "installed" / "BridgeZX",
                "1.2",
                "q4",
                "windows-x64",
            )
            window._set_updating(True)
            with patch.object(gui, "update_message"):
                window._on_update_finished(
                    gui.TransferResult(
                        False,
                        "Server restart unconfirmed",
                        outcome_unknown=True,
                    )
                )
            self.assertTrue(root.exists())
            self.assertEqual(window._pending_update_action, "verify-server")
            self.assertFalse(window._updating)

            with patch.object(window, "_start_staged_server_verification") as verify:
                self.assertTrue(window._start_update_check())
                app.processEvents()
                verify.assert_called_once_with()
            self.assertTrue(root.exists())
            window._set_updating(False)
            window.close()
            self.assertFalse(root.exists())

    def test_independent_server_failure_keeps_client_ready_for_activation(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bridgezx-client-update-test"
            bundle = root / "BridgeZX"
            bundle.mkdir(parents=True)
            launcher = bundle / "BridgeZX.exe"
            launcher.write_bytes(b"client")
            window._staged_client = gui.StagedClientUpdate(
                root,
                bundle,
                launcher,
                Path(tmp) / "installed" / "BridgeZX",
                "1.2",
                "q3",
                "windows-x64",
            )
            window._update_plan = Mock(server_available=True, paired=False)
            window._set_updating(True)
            with patch.object(gui, "update_message"):
                window._on_update_failed("network", "server unavailable")

            self.assertTrue(root.exists())
            self.assertEqual(window._pending_update_action, "activate-client")
            window.close()
            self.assertFalse(root.exists())

    def test_old_server_after_unknown_outcome_becomes_retryable(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bridgezx-client-update-test"
            bundle = root / "BridgeZX"
            bundle.mkdir(parents=True)
            launcher = bundle / "BridgeZX.exe"
            launcher.write_bytes(b"client")
            window._staged_client = gui.StagedClientUpdate(
                root,
                bundle,
                launcher,
                Path(tmp) / "installed" / "BridgeZX",
                "1.2",
                "q4",
                "windows-x64",
            )
            server = ServerRelease("1.2", "classic.bin")
            window._update_release = gui.Release(
                "1.2",
                {},
                client=None,
                servers={"classic": server},
                protocol="q4",
            )
            window._update_target = "classic"
            window._set_updating(True)
            old_server = ProbeResult(
                ProbeStatus.NOT_RUNNING,
                "Server does not advertise required capability: q4",
                target="classic",
                version="1.1",
                capabilities=frozenset({"q3"}),
                generation=2,
            )
            with patch.object(gui, "update_message"):
                window._on_staged_server_verified(old_server)

            self.assertTrue(root.exists())
            self.assertEqual(window._pending_update_action, "retry-server")
            self.assertEqual(window._update_server_state, "failed")
            window.close()
            self.assertFalse(root.exists())

    def test_retry_cannot_confirm_a_previous_loader_receipt(self) -> None:
        _app, window = self.make_window()
        window._update_target = "classic"
        window._update_release = gui.Release(
            "1.3", {}, servers={"classic": ServerRelease("1.3", "classic.bin", "zx.zip")}
        )
        with (
            patch.object(gui, "update_message"),
            patch.object(window, "_activate_staged_client") as activate,
            patch.object(window, "_retain_staged_update") as retain,
        ):
            window._staged_client = Mock()
            window._on_update_finished(gui.TransferResult(
                False, "Unconfirmed", outcome_unknown=True, loader_receipt="pair1234abcd"
            ))
            self.assertIn("pair1234abcd", window._expected_update_capabilities())
            ready = ProbeResult(ProbeStatus.READY, "Ready", target="classic", version="1.3",
                                capabilities=frozenset({"q3", "pairdeadbeef"}))
            window._on_staged_server_verified(ready)
            activate.assert_not_called()
            self.assertEqual(retain.call_args.args[0], "retry-server")
            ready.capabilities = frozenset({"q3", "pair1234abcd"})
            window._on_staged_server_verified(ready)
            activate.assert_called_once_with()
            window._staged_client = None
        window.close()

    def test_invalid_server_capability_cannot_leave_update_ui_locked(self) -> None:
        app, window = self.make_window()
        window._set_updating(True)
        window._update_release = gui.Release("1.1", {}, protocol="q3")
        result = ProbeResult(
            ProbeStatus.NOT_RUNNING,
            "Malformed capability",
            target="classic",
            version="1.0",
            capabilities=frozenset({"q0"}),
            generation=2,
        )
        with patch.object(gui, "update_message"):
            window._offer_update_plan(result)
        self.assertFalse(window._updating)
        self.assertIn("unavailable", window.status.text().lower())

    def test_transfer_status_labels_distinguish_cancelled_and_unconfirmed(self) -> None:
        app, window = self.make_window()
        local = "C:/games/test.tap"

        cases = (
            ("", "—", gui.TEXT, gui.TEXT_DIM, gui.TEXT_DIM),
            ("pending", "… Pending", gui.TEXT, gui.TEXT_DIM, gui.TEXT_DIM),
            ("sending", "● Sending", gui.ACCENT, gui.ACCENT, gui.ACCENT),
            ("SeNdInG", "● Sending", gui.ACCENT, gui.ACCENT, gui.ACCENT),
            ("receiving", "● Receiving", gui.ACCENT, gui.ACCENT, gui.ACCENT),
            ("ok", "✓ OK", gui.GREEN, gui.GREEN, gui.GREEN),
            ("error", "✗ Error", gui.RED, gui.RED, gui.RED),
            ("cancelled", "! Cancelled", gui.RED, gui.RED, gui.RED),
            ("unknown", "! Unconfirmed", gui.YELLOW, gui.YELLOW, gui.YELLOW),
            ("not_sent", "— Not sent", gui.TEXT, gui.TEXT_DIM, gui.TEXT_DIM),
            ("unsupported", "—", gui.TEXT, gui.TEXT_DIM, gui.TEXT_DIM),
        )
        for status, label, filename_color, destination_color, status_color in cases:
            item = gui.QTreeWidgetItem([local, "remote.tap", "1 B", ""])
            window._apply_item_status(item, status)
            self.assertEqual(item.text(3), label, status)
            for column, expected in (
                (0, filename_color),
                (1, destination_color),
                (3, status_color),
            ):
                self.assertEqual(
                    item.foreground(column).color().name(),
                    gui.QColor(expected).name(),
                    f"{status!r} column {column}",
                )

        cancelled_label, cancelled_color = window._status_label("cancelled")
        self.assertEqual(cancelled_label, "! Cancelled")
        self.assertEqual(cancelled_color.name(), gui.QColor(gui.RED).name())
        self.assertEqual(window._status_label("unknown")[0], "! Unconfirmed")
        window._file_status = {local: "cancelled"}
        window._apply_row_status(item, local)
        self.assertEqual(item.text(3), "! Cancelled")
        self.assertEqual(item.foreground(0).color().name(), gui.QColor(gui.RED).name())
        self.assertIn("cancelled", item.toolTip(3).lower())
        window._file_status[local] = "unknown"
        window._apply_row_status(item, local)
        self.assertEqual(item.text(3), "! Unconfirmed")
        self.assertIn("may exist", item.toolTip(3).lower())

    def test_queue_columns_are_user_resizable(self) -> None:
        app, window = self.make_window()
        window.table.resize(800, 300)
        window._set_default_queue_column_widths()
        header = window.table.header()

        for column in range(window.table.columnCount()):
            self.assertEqual(
                header.sectionResizeMode(column),
                gui.QHeaderView.ResizeMode.Interactive,
            )
            self.assertGreaterEqual(window.table.columnWidth(column), 60)
        widths = [window.table.columnWidth(column) for column in range(4)]
        self.assertLessEqual(sum(widths), window.table.viewport().width())
        self.assertGreater(widths[0], widths[2])
        self.assertGreater(widths[1], widths[2])
        self.assertGreaterEqual(widths[3], 120)

        window.close()

    def test_add_files_uses_and_remembers_last_browse_directory(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as td:
            start = Path(td)
            chosen = start / "game.tap"
            with (
                patch.object(
                    gui, "load_config", return_value={"last_browse_dir": str(start)}
                ),
                patch.object(
                    gui.QFileDialog,
                    "getOpenFileNames",
                    return_value=([str(chosen)], ""),
                ) as chooser,
                patch.object(gui, "remember_browse_dir") as remember,
                patch.object(window, "_add_paths") as add_paths,
            ):
                window._add_files()

        self.assertEqual(chooser.call_args.args[2], str(start))
        remember.assert_called_once_with(start)
        add_paths.assert_called_once_with([str(chosen)])
        window.close()

    def test_safe_folder_dialog_double_click_navigates_without_accepting(self) -> None:
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            start = Path(td).resolve()  # Qt reports long, resolved paths
            child = start / "Dropbox"
            child.mkdir()
            dialog = gui.SafeDirectoryDialog(None, start)
            accepted = []
            dialog.accepted.connect(lambda: accepted.append(True))
            view = next(
                view
                for view in dialog._directory_views
                if view.model().index(str(child)).isValid()
            )
            index = view.model().index(str(child))

            with patch.object(
                gui.Path,
                "is_dir",
                side_effect=AssertionError("synchronous directory stat"),
            ):
                self.assertTrue(dialog._open_directory_index(view, index))
            self.assertEqual(Path(dialog.directory().absolutePath()), child)
            self.assertEqual(accepted, [])
            self.assertTrue(
                dialog.testOption(gui.QFileDialog.Option.DontUseNativeDialog)
            )
            self.assertTrue(
                dialog.testOption(
                    gui.QFileDialog.Option.DontUseCustomDirectoryIcons
                )
            )
            self.assertEqual(
                dialog.viewMode(),
                gui.QFileDialog.ViewMode.List,
            )
            for directory_view in dialog._directory_views:
                self.assertEqual(
                    directory_view.selectionMode(),
                    gui.QAbstractItemView.SelectionMode.ExtendedSelection,
                )
            dialog.close()

    def test_indeterminate_progress_uses_a_short_horizontal_segment(self) -> None:
        app = QApplication.instance() or QApplication([])
        progress = gui.CompactBusyProgressBar()
        progress.setFixedHeight(gui.PROGRESS_HEIGHT)
        progress.resize(800, gui.PROGRESS_HEIGHT)
        progress.setRange(0, 0)
        progress._busy_started = progress._BUSY_CYCLE_MS // 2
        progress.show()
        app.processEvents()

        image = progress.grab().toImage()
        yellow_columns = {
            x
            for y in range(image.height())
            for x in range(image.width())
            if (
                image.pixelColor(x, y).red() > 220
                and 150 < image.pixelColor(x, y).green() < 210
                and image.pixelColor(x, y).blue() < 40
            )
        }

        self.assertEqual(progress.height(), gui.PROGRESS_HEIGHT)
        self.assertGreaterEqual(
            len(yellow_columns),
            gui.CompactBusyProgressBar._BUSY_MIN_CHUNK - 2,
        )
        self.assertLessEqual(
            len(yellow_columns),
            gui.CompactBusyProgressBar._BUSY_MAX_CHUNK,
        )
        self.assertLess(len(yellow_columns), progress.width() // 4)
        progress.close()

    def test_add_folder_queues_every_selected_directory(self) -> None:
        app, window = self.make_window()
        selected = ["C:/Games/Arcade", "C:/Games/Adventures"]

        with (
            patch.object(gui, "SafeDirectoryDialog") as chooser,
            patch.object(window, "_add_paths") as add_paths,
            patch.object(gui, "remember_browse_dir") as remember,
        ):
            dialog = chooser.return_value
            dialog.exec.return_value = gui.QDialog.DialogCode.Accepted
            dialog.selectedFiles.return_value = selected
            window._add_folder()

        remember.assert_called_once_with(selected[0])
        add_paths.assert_called_once_with(selected)
        window.close()

    def test_editing_valid_ip_starts_debounced_probe(self) -> None:
        app, window = self.make_window()
        window._ip_probe_timer.setInterval(0)

        with patch.object(window, "_probe") as automatic_probe:
            window.ip.setEditText("192.0.2.44")
            deadline = time.monotonic() + 0.2
            while not automatic_probe.called and time.monotonic() < deadline:
                app.processEvents()

        automatic_probe.assert_called_once_with()
        window.close()

    def test_selecting_history_ip_probes_immediately_without_duplicate(self) -> None:
        app, window = self.make_window()
        window.ip.clear()
        window.ip.addItems(["192.0.2.10", "192.0.2.11"])
        window.ip.setCurrentIndex(0)
        window._ip_probe_timer.stop()

        with patch.object(window, "_probe") as automatic_probe:
            window.ip.setCurrentIndex(1)
            window.ip.activated.emit(1)
            app.processEvents()

        automatic_probe.assert_called_once_with()
        window.close()

    def test_startup_probes_last_remembered_valid_ip(self) -> None:
        app = QApplication.instance() or QApplication([])
        config = {
            "ip_history": ["192.0.2.46"],
            "last_ip": "192.0.2.46",
        }
        with patch.object(gui, "load_config", return_value=config):
            window = gui.MainWindow()

        with patch.object(window, "_probe") as automatic_probe:
            window._probe_initial_ip()

        self.assertEqual(window.ip.currentText(), "192.0.2.46")
        automatic_probe.assert_called_once_with()
        window.close()

    def test_automatic_probe_keeps_ready_state_without_a_queue(self) -> None:
        app, window = self.make_window()
        window.ip.setEditText("192.0.2.45")
        window._ip_probe_timer.stop()
        result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            ip="192.0.2.45",
            target="next",
        )
        config = {"ip_history": ["192.0.2.45"], "last_ip": "192.0.2.45"}

        with (
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value=config),
        ):
            self._deliver_probe(window, result)

        self.assertEqual(window._server_target, "next")
        self.assertFalse(window._send_locked)
        self.assertEqual(window.conn_tip.text(), "NEXT READY")
        self.assertIn(gui.GREEN, window.dot.styleSheet())
        self.assertIn(gui.TEXT, window.conn_tip.styleSheet())
        self.assertIn("Ready at 192.0.2.45", window.status.text())
        window.close()

    def test_legacy_probe_keeps_compatibility_mode_visible(self) -> None:
        app, window = self.make_window()
        result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            ip="192.0.2.45",
            target="next",
            capabilities=frozenset({"q3f1k"}),
        )

        with (
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value={}),
        ):
            self._deliver_probe(window, result)

        self.assertEqual(window.conn_tip.text(), "NEXT READY · OLD ESP FIRMWARE")
        self.assertIn("old ESP firmware", window.status.text())
        self.assertIn("a small block at a time", window.conn_tip.toolTip())
        window._set_transfer_connection("file")
        self.assertEqual(window.conn_tip.text(), "NEXT CONNECTED · OLD ESP FIRMWARE")
        window._set_conn("warn", "Server status unknown")
        self.assertEqual(window.conn_tip.toolTip(), "")
        window.close()

    def test_successful_probe_keeps_target_during_history_refresh(self) -> None:
        app, window = self.make_window()
        window.ip.setEditText("192.168.0.200")
        window._queue = [("C:/missing/test.tap", "test.tap")]
        window._probe_manual = True
        result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            ip="192.168.0.200",
            target="classic",
        )
        config = {
            "ip_history": ["192.168.0.200"],
            "last_ip": "192.168.0.200",
        }

        with (
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value=config),
        ):
            self._deliver_probe(window, result)

        self.assertEqual(window._server_target, "classic")
        self.assertFalse(window._send_locked)
        self.assertTrue(window.btn_send.isEnabled())
        window.close()

    def test_banner_follows_probe_target_and_fades_hardware_strip(self) -> None:
        app, window = self.make_window()
        classic = gui._resource("banner_classic.png")
        next_photo = gui._resource("banner_next.png")
        self.assertIsNotNone(classic)
        self.assertIsNotNone(next_photo)
        self.assertIn("classic", window.banner._hardware)
        self.assertIn("next", window.banner._hardware)
        self.assertIsNone(window.banner.target())
        self.assertEqual(window.banner.accessibleName(), "BridgeZX")

        src = QPixmap(240, 80)
        src.fill(QColor(200, 40, 40))
        strip = faded_hardware_strip(src, 120, 40, 48, 1.0)
        self.assertEqual(strip.size().width(), 120)
        self.assertEqual(strip.size().height(), 40)
        image = strip.toImage().convertToFormat(QImage.Format_ARGB32)
        left = image.pixelColor(0, 20)
        right = image.pixelColor(image.width() - 1, 20)
        self.assertLessEqual(left.alpha(), 2)
        self.assertGreater(right.alpha(), 240)

        marker = QImage(200, 40, QImage.Format_ARGB32)
        marker.fill(QColor(12, 12, 16))
        for x in range(178, 184):
            for y in range(40):
                marker.setPixelColor(x, y, QColor(40, 220, 80))
        for x in range(184, 200):
            for y in range(40):
                marker.setPixelColor(x, y, QColor(240, 220, 0))
        pix = QPixmap.fromImage(marker)
        full = faded_hardware_strip(pix, 100, 20, 8, 1.0, 1.0)
        cropped = faded_hardware_strip(
            pix, 100, 20, 8, 1.0, CLASSIC_STRIP_SOURCE_RIGHT
        )
        full_right = full.toImage().pixelColor(99, 10)
        crop_right = cropped.toImage().pixelColor(99, 10)
        self.assertGreater(full_right.red() + full_right.green(), 300)
        self.assertGreater(crop_right.green(), crop_right.red() + 40)

        result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            ip="192.0.2.45",
            target="classic",
        )
        with (
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value={"ip_history": [], "last_ip": ""}),
        ):
            self._deliver_probe(window, result)
        self.assertEqual(window.banner.target(), "classic")
        self.assertEqual(window.banner.accessibleName(), "BridgeZX — ZX Spectrum")
        self.assertLess(window.banner._hardware_opacity, 1.0)
        self.assertEqual(
            window.banner._fade.state(), QAbstractAnimation.State.Running
        )

        window._on_ip_changed("192.0.2.8")
        self.assertIsNone(window.banner.target())
        self.assertEqual(window.banner.accessibleName(), "BridgeZX")

        next_result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            ip="192.0.2.8",
            target="next",
        )
        with (
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value={"ip_history": [], "last_ip": ""}),
        ):
            self._deliver_probe(window, next_result)
        self.assertEqual(window.banner.target(), "next")
        self.assertEqual(
            window.banner.accessibleName(), "BridgeZX — ZX Spectrum Next"
        )

        self._deliver_probe_failure(window, "timeout")
        self.assertIsNone(window.banner.target())
        self.assertEqual(window.banner.accessibleName(), "BridgeZX")

    def test_accessibility_and_queue_control_states(self) -> None:
        app = QApplication.instance() or QApplication([])
        gui.apply_dark_palette(app)
        window = gui.MainWindow()

        self.assertEqual(app.palette().color(gui.QPalette.Window), gui.QColor(gui.BG))
        self.assertEqual(
            app.palette().color(gui.QPalette.WindowText), gui.QColor(gui.TEXT)
        )
        if hasattr(Qt, "ExpandedClientAreaHint"):
            self.assertFalse(window.windowFlags() & Qt.ExpandedClientAreaHint)
            self.assertFalse(window.windowFlags() & Qt.NoTitleBarBackgroundHint)
        self.assertEqual(
            window.windowTitle(), f"BridgeZX {gui.__version__}"
        )
        if sys.platform == "darwin":
            self.assertEqual(window.action_about.menuRole(), QAction.MenuRole.AboutRole)
            self.assertIsNotNone(window.menuWidget())
        else:
            self.assertIsNone(window.menuWidget())
        self.assertIn(window.action_about, window.actions())
        self.assertEqual(window.action_about.shortcut().toString(), "F1")
        self.assertEqual(window.banner.focusPolicy(), Qt.NoFocus)
        self.assertIsInstance(window.banner, gui.MosaicHeader)
        self.assertEqual(window.banner.accessibleName(), "BridgeZX")
        self.assertIsNone(window.banner._subtitle)
        banner_logo = gui._resource("banner_logo.png")
        about_logo = gui._resource("logo.png")
        self.assertIsNotNone(banner_logo)
        self.assertIsNotNone(about_logo)
        self.assertNotEqual(banner_logo, about_logo)
        self.assertFalse(window.banner._logo.isNull())
        self.assertEqual(
            window.banner._logo.size(), gui.QPixmap(str(banner_logo)).size()
        )
        about = gui.AboutDialog(window)
        try:
            self.assertFalse(about._bg.isNull())
            self.assertEqual(about._bg.size(), gui.QPixmap(str(about_logo)).size())
        finally:
            about.close()
            about.deleteLater()
        self.assertEqual(window.ip.accessibleName(), "Server IP address")
        self.assertEqual(window.table.accessibleName(), "Transfer queue")
        # QTree headerItem instead of horizontalHeaderItem(0)
        self.assertEqual(
            window.table.headerItem().data(
                0, Qt.ItemDataRole.AccessibleTextRole
            ),
            "Name",
        )
        self.assertEqual(window.progress.accessibleName(), "Transfer progress")
        self.assertFalse(window.btn_remove.isEnabled())
        self.assertFalse(window.btn_clear.isEnabled())
        self.assertFalse(window.btn_up.isEnabled())
        self.assertFalse(window.btn_down.isEnabled())
        self.assertIn("QScrollBar::handle:vertical", window.table.styleSheet())

        window.show()
        QApplication.processEvents()
        self.assertTrue(window.ip.hasFocus() or window.ip.lineEdit().hasFocus())

        window._queue = [("/tmp/long-name.tap", "Long Name.tap")]
        window._server_target = None
        window._refresh_queue()
        unknown_item = window._find_tree_item("/tmp/long-name.tap")
        self.assertIsNotNone(unknown_item)
        assert unknown_item is not None
        self.assertEqual(unknown_item.text(1), "—")
        window._server_target = "classic"
        window._send_locked = False
        window._refresh_queue()
        self.assertEqual(window._find_tree_item("/tmp/long-name.tap").text(1), "LONG_NAM.TAP")
        window._on_ip_changed("192.0.2.2")
        self.assertIsNone(window._server_target)
        self.assertTrue(window._send_locked)
        self.assertEqual(window._find_tree_item("/tmp/long-name.tap").text(1), "—")

        window._queue = [
            (f"/tmp/{index:02}.tap", f"{index:02}.TAP") for index in range(20)
        ]
        window._refresh_queue()
        first_local = window._queue[0][0]
        first_item = window._find_tree_item(first_local)
        self.assertIsNotNone(first_item)
        assert first_item is not None
        first_item.setSelected(True)
        QApplication.processEvents()
        self.assertTrue(window.btn_remove.isEnabled())
        self.assertTrue(window.btn_clear.isEnabled())
        self.assertFalse(window.btn_up.isEnabled())
        self.assertTrue(window.btn_down.isEnabled())

        with patch.object(window.table, "scrollToItem") as scroll_to_item:
            active = ProgressSnapshot(file_index=12, file_total=20, file_status="sending")
            window._on_progress_info(active)
            window._on_progress_info(active)
            # QTree scroll uses item by UserRole lookup, not table.item
            self.assertEqual(scroll_to_item.call_count, 1)
            called_item = scroll_to_item.call_args.args[0]
            self.assertIsInstance(called_item, gui.QTreeWidgetItem)
            self.assertEqual(called_item.data(0, gui.Qt.ItemDataRole.UserRole), window._queue[11][0])

            window._on_progress_info(
                ProgressSnapshot(file_index=13, file_total=20, file_status="sending")
            )
            self.assertEqual(scroll_to_item.call_count, 2)
            called_item2 = scroll_to_item.call_args.args[0]
            self.assertEqual(called_item2.data(0, gui.Qt.ItemDataRole.UserRole), window._queue[12][0])

        window._set_busy(True)
        for button in (
            window.btn_add_files,
            window.btn_add_folder,
            window.btn_remove,
            window.btn_clear,
            window.btn_up,
            window.btn_down,
        ):
            self.assertFalse(button.isEnabled())

    def test_remove_button_deletes_a_selected_directory_subtree(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / "Folder With Long Name"
            nested.mkdir()
            first = nested / "Long mixed Case filename one.tap"
            second = nested / "Long mixed Case filename two.tap"
            loose = root / "Keep this file.tap"
            for path in (first, second, loose):
                path.write_bytes(path.name.encode("ascii"))
            window._queue = [
                (str(first), f"{nested.name}/{first.name}"),
                (str(second), f"{nested.name}/{second.name}"),
                (str(loose), loose.name),
            ]
            window._refresh_queue()

            directory = next(
                window.table.topLevelItem(index)
                for index in range(window.table.topLevelItemCount())
                if window.table.topLevelItem(index).data(
                    0, Qt.ItemDataRole.UserRole
                )
                == f"dir:{nested.name}"
            )
            directory.setSelected(True)
            QApplication.processEvents()
            self.assertTrue(window.btn_remove.isEnabled())
            window.btn_remove.click()
            self.assertEqual(window._queue, [(str(loose), loose.name)])

    def test_queue_headers_sort_the_transfer_order(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / "zeta.tap", root / "alpha.bin", root / "middle.bas"]
            for path, size in zip(files, (3, 10, 1), strict=True):
                path.write_bytes(b"x" * size)
            planned = gui.build_remote_path_map([str(path) for path in files])
            with patch.object(window, "_probe"):
                window._apply_planned_paths(planned, [])

            window._sort_queue_by_column(0)
            self.assertEqual(
                [Path(local).name for local, _remote in window._queue],
                ["alpha.bin", "middle.bas", "zeta.tap"],
            )
            window._sort_queue_by_column(0)
            self.assertEqual(
                [Path(local).name for local, _remote in window._queue],
                ["zeta.tap", "middle.bas", "alpha.bin"],
            )

            window._sort_queue_by_column(1)
            # Remote column now BRXQ names in tree (second column of tree items)
            # Verify queue remotes sorted casefold (tree reflects queue order inside dirs)
            remotes_sorted = sorted([r for _l, r in window._queue], key=str.casefold)
            self.assertEqual([r for _l, r in window._queue], remotes_sorted)

            window._sort_queue_by_column(2)
            self.assertEqual(
                [Path(local).stat().st_size for local, _r in window._queue],
                [1, 3, 10],
            )
            window._sort_queue_by_column(2)
            self.assertEqual(
                [Path(local).stat().st_size for local, _r in window._queue],
                [10, 3, 1],
            )

    def test_queue_sort_preserves_separate_directory_blocks(self) -> None:
        app, window = self.make_window()
        remotes = ["A/10.tap", "A/2.tap", "A/sub/1.tap", "A/4.tap", "A/3.tap"]
        window._queue = [(remote, remote) for remote in remotes]
        window._sort_column = 1
        for order, expected in (
            (Qt.SortOrder.AscendingOrder, [1, 0, 2, 4, 3]),
            (Qt.SortOrder.DescendingOrder, [0, 1, 2, 3, 4]),
        ):
            window._sort_order = order
            window._apply_queue_sort()
            self.assertEqual([r for _, r in window._queue], [remotes[i] for i in expected])

    def test_spectrum_column_sort_uses_materialized_names_and_tracks_probe_target(self) -> None:
        _, window = self.make_window()
        window.ip.setEditText("192.0.2.1")
        window._ip_probe_timer.stop()
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / "alpha.tap", Path(tmp) / "~beta.tap"]
            for path in paths:
                path.write_bytes(b"x")
            entries = [(str(path), path.name) for path in paths]
            window._queue = list(entries)
            window._refresh_queue()
            window.table.header().sectionClicked.emit(1)

            for target, toggle, indices, aliases in (
                ("classic", False, [1, 0], ["_BETA.TAP", "ALPHA.TAP"]),
                ("classic", True, [0, 1], ["ALPHA.TAP", "_BETA.TAP"]),
                ("next", False, [1, 0], ["~beta.tap", "alpha.tap"]),
                ("next", True, [0, 1], ["alpha.tap", "~beta.tap"]),
                ("classic", False, [1, 0], ["_BETA.TAP", "ALPHA.TAP"]),
            ):
                with self.subTest(target=target, toggle=toggle):
                    selected_path = str(paths[0])
                    window._tree_items[selected_path].setSelected(True)
                    with (
                        patch.object(gui, "remember_ip"),
                        patch.object(window, "_load_history"),
                    ):
                        self._deliver_probe(
                            window,
                            ProbeResult(
                                ProbeStatus.READY, "Ready", ip="192.0.2.1",
                                target=target, version="1.2", generation=2,
                            ),
                        )
                    self.assertTrue(window._tree_items[selected_path].isSelected())
                    if toggle:
                        window.table.header().sectionClicked.emit(1)
                    expected = [entries[index] for index in indices]
                    self.assertEqual(window._queue, expected)
                    self.assertEqual(
                        [
                            window.table.topLevelItem(index).data(
                                0, Qt.ItemDataRole.UserRole
                            )
                            for index in range(window.table.topLevelItemCount())
                        ],
                        [local for local, _remote in expected],
                    )
                    self.assertEqual(
                        [
                            window.table.topLevelItem(index).text(1)
                            for index in range(window.table.topLevelItemCount())
                        ],
                        aliases,
                    )
                    with patch.object(window, "_start_worker") as start_worker:
                        window._send()
                    start_worker.assert_called_once()
                    worker = start_worker.call_args.args[0]
                    self.assertIsInstance(worker, gui.TransferWorker)
                    self.assertEqual(worker.paths, [local for local, _remote in expected])
                    self.assertEqual(worker.remote_names, [remote for _local, remote in expected])
                    self.assertEqual(worker.target, target)
                    window._xfer_worker = None
                    window._set_busy(False)

    def test_move_controls_keep_files_and_directory_subtrees_in_blocks(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = {
                name: root / f"{name}.tap"
                for name in ("root", "a2", "a10", "asub", "b", "bsub")
            }
            for path in paths.values():
                path.write_bytes(b"x")
            window._queue = gui.group_by_remote_dir(
                [
                    (str(paths["bsub"]), "B/Sub/bsub.tap"),
                    (str(paths["a10"]), "A/a10.tap"),
                    (str(paths["root"]), "root.tap"),
                    (str(paths["asub"]), "A/Sub/asub.tap"),
                    (str(paths["a2"]), "A/a2.tap"),
                    (str(paths["b"]), "B/b.tap"),
                ]
            )
            window._refresh_queue()
            self.assertEqual(
                [remote for _local, remote in window._queue],
                [
                    "root.tap",
                    "A/a2.tap",
                    "A/a10.tap",
                    "A/Sub/asub.tap",
                    "B/b.tap",
                    "B/Sub/bsub.tap",
                ],
            )

            # A file can move inside A's direct-file block, never across Sub.
            file_item = window._find_tree_item(str(paths["a10"]))
            assert file_item is not None
            file_item.setSelected(True)
            QApplication.processEvents()
            self.assertTrue(window.btn_up.isEnabled())
            window.btn_up.click()
            self.assertEqual(
                [remote for _local, remote in window._queue][1:4],
                ["A/a10.tap", "A/a2.tap", "A/Sub/asub.tap"],
            )

            # Selecting B moves B and every descendant as one sibling block.
            window.table.clearSelection()
            directory = window._find_tree_item("dir:B")
            assert directory is not None
            directory.setSelected(True)
            QApplication.processEvents()
            self.assertTrue(window.btn_up.isEnabled())
            window.btn_up.click()
            self.assertEqual(
                [remote for _local, remote in window._queue],
                [
                    "root.tap",
                    "B/b.tap",
                    "B/Sub/bsub.tap",
                    "A/a10.tap",
                    "A/a2.tap",
                    "A/Sub/asub.tap",
                ],
            )

    def test_manual_probe_failure_has_visible_feedback(self) -> None:
        app, window = self.make_window()
        window._probe_manual = True
        self._deliver_probe_failure(window, "Port 6144 unavailable")

        self.assertEqual(window.conn_tip.text(), "Probe failed")
        self.assertEqual(window.status.text(), "Probe failed — Port 6144 unavailable")

    def test_transfer_failure_resets_progress_after_error_is_acknowledged(self) -> None:
        app, window = self.make_window()
        window._queue = [("C:/missing/test.tap", "test.tap")]
        window.progress.setStyleSheet(gui._progress_style(gui.YELLOW))
        window.progress.setRange(0, 0)

        def acknowledge_error(parent, title, message):
            self.assertIs(parent, window)
            self.assertEqual(title, "BridgeZX")
            self.assertEqual(message, "Transfer metadata failed")
            self.assertEqual(window.lbl_file.text(), "Error")
            self.assertEqual(window.status.text(), "Transfer metadata failed")
            self.assertEqual(window.progress.maximum(), 0)

        with patch.object(
            gui.QMessageBox, "critical", side_effect=acknowledge_error
        ) as critical:
            window._on_fail("Transfer metadata failed")

        self.assertEqual(window.conn_tip.text(), "Server status unknown")
        self.assertEqual(window.status.text(), "Probe the server before sending")
        self.assertEqual(window.lbl_file.text(), "")
        self.assertEqual(window.progress.minimum(), 0)
        self.assertEqual(window.progress.maximum(), 100)
        self.assertEqual(window.progress.value(), 0)
        self.assertIn(gui.GREEN, window.progress.styleSheet())
        critical.assert_called_once()

    def test_transfer_worker_routes_local_queue_errors_separately(self) -> None:
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"], target="next")
        queue_errors: list[str] = []
        transfer_errors: list[str] = []
        worker.queue_invalid.connect(queue_errors.append)
        worker.failed.connect(transfer_errors.append)

        with patch.object(
            gui,
            "send_queue",
            return_value=TransferResult(
                False,
                "Queue could not be prepared for transfer",
                queue_invalid=True,
            ),
        ):
            worker.run()

        self.assertEqual(
            queue_errors, ["Queue could not be prepared for transfer"]
        )
        self.assertEqual(transfer_errors, [])

    def test_cancel_requests_socket_shutdown_without_closing_from_gui_thread(self) -> None:
        for worker in (
            gui.TransferWorker("192.0.2.1", ["a.tap"], target="next"),
            gui.UpdateWorker(ip="192.0.2.1", target="next"),
        ):
            sock = Mock()
            worker._active_sock.append(sock)
            worker.cancel()
            sock.shutdown.assert_called_once()
            sock.close.assert_not_called()

    def test_transfer_worker_routes_completed_errors_without_failure_signals(self) -> None:
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"], target="next")
        completed: list[TransferResult] = []
        failed: list[str] = []
        uncertain: list[TransferResult] = []
        cancelled: list[str] = []
        worker.completed_with_errors.connect(completed.append)
        worker.failed.connect(failed.append)
        worker.uncertain.connect(uncertain.append)
        worker.cancelled.connect(cancelled.append)
        result = TransferResult(
            False,
            "1 file(s) processed (1 failed, 0 ok)",
            files_failed=1,
            completed_with_errors=True,
        )

        with patch.object(gui, "send_queue", return_value=result):
            worker.run()

        self.assertEqual(completed, [result])
        self.assertEqual(failed, [])
        self.assertEqual(uncertain, [])
        self.assertEqual(cancelled, [])

    def test_queue_error_preserves_confirmed_probe(self) -> None:
        app, window = self.make_window()
        window._queue = [("C:/missing/test.tap", "test.tap")]
        window._server_target = "next"
        window._send_locked = False
        window._set_conn("ready", "Ready")
        window._set_busy(True)

        with patch.object(gui.QMessageBox, "warning") as warning:
            window._on_queue_invalid("Queue could not be prepared for transfer")

        self.assertEqual(window._server_target, "next")
        self.assertFalse(window._send_locked)
        self.assertFalse(window._busy)
        self.assertEqual(window.conn_tip.text(), "NEXT READY")
        self.assertEqual(window.lbl_file.text(), "Queue needs attention")
        self.assertIn("Queue not sent", window.status.text())
        self.assertIn("No new probe is required", warning.call_args.args[2])

    def test_remote_cancel_dialog_restores_clean_retry_state(self) -> None:
        app, window = self.make_window()
        done_local = "C:/games/first.tap"
        active_local = "C:/games/second.tap"
        pending_local = "C:/games/third.tap"
        window.ip.setCurrentText("192.0.2.1")
        window._queue = [
            (done_local, "first.tap"),
            (active_local, "second.tap"),
            (pending_local, "third.tap"),
        ]
        window._file_sizes = {done_local: 1, active_local: 1, pending_local: 1}
        window._refresh_queue()
        # Confirmed files stay ok; active/unknown entries become cancelled; unstarted stay blank.
        window._file_status = {
            done_local: "ok",
            active_local: "unknown",
            pending_local: "",
        }
        window._server_target = "next"
        window._busy = True
        window.progress.show()
        window.lbl_speed.setText("15.2 KB/s")
        window.lbl_eta.setText("ETA 01:25")
        window.lbl_bytes.setText("1.50 MB / 2.77 MB")

        modal_states: list[tuple[bool, bool, dict[str, str]]] = []

        def inspect_during_modal(parent, title, message):
            modal_states.append(
                (window._busy, window._send_locked, dict(window._file_status))
            )
            self.assertIs(parent, window)
            self.assertEqual(title, "BridgeZX")
            self.assertEqual(message, "Transfer cancelled")

        with (
            patch.object(window, "_cleanup_thread"),
            patch.object(
                gui.QMessageBox, "information", side_effect=inspect_during_modal
            ) as information,
            patch.object(window, "_begin_server_check") as server_check,
        ):
            window._on_cancelled("Outcome unknown; payload may have been installed")

        information.assert_called_once_with(window, "BridgeZX", "Transfer cancelled")
        self.assertEqual(
            modal_states,
            [
                (
                    False,
                    True,
                    {
                        done_local: "ok",
                        active_local: "cancelled",
                        pending_local: "",
                    },
                )
            ],
        )
        server_check.assert_called_once_with("Transfer cancelled")
        self.assertFalse(window.progress.isHidden())
        self.assertEqual(window.progress.value(), 0)
        self.assertEqual(window.lbl_file.text(), "")
        self.assertIn(gui.TEXT, window.lbl_file.styleSheet())
        self.assertEqual(window.lbl_speed.text(), gui._fmt_speed(0.0))
        self.assertEqual(window.lbl_eta.text(), "ETA --:--")
        self.assertEqual(window.lbl_bytes.text(), "0 / 0 B")
        self.assertTrue(window._send_locked)
        self.assertEqual(window._file_status[done_local], "ok")
        self.assertEqual(window._file_status[active_local], "cancelled")
        self.assertEqual(window._file_status[pending_local], "")
        self.assertEqual(window._find_tree_item(done_local).text(3), "✓ OK")
        self.assertEqual(window._find_tree_item(active_local).text(3), "! Cancelled")
        self.assertEqual(window._find_tree_item(pending_local).text(3), "—")

        with patch.object(window, "_cleanup_thread", return_value=True):
            window._on_recovered(
                ProbeResult(
                    ProbeStatus.READY,
                    "Ready",
                    ip="192.0.2.1",
                    target="next",
                )
            )
        self.assertFalse(window._send_locked)
        self.assertEqual(window.conn_tip.text(), "NEXT READY")
        self.assertTrue(window._send_mode)
        self.assertEqual(window.btn_send.text(), "Send queue")
        self.assertTrue(window.btn_send.isEnabled())

        with patch.object(window, "_start_worker"):
            window._send()

        self.assertFalse(window.progress.isHidden())
        self.assertIn(gui.TEXT, window.lbl_file.styleSheet())
        window._busy = False
        window._xfer_worker = None

    def test_automatic_ready_probe_clears_stale_cancel_mode(self) -> None:
        app, window = self.make_window()
        window._queue = [("C:/games/test.tap", "test.tap")]
        window._set_send_mode(False)
        window._probing = True

        with (
            patch.object(window, "_cleanup_thread"),
            patch.object(gui, "remember_ip"),
            patch.object(window, "_load_history"),
        ):
            self._deliver_probe(
                window,
                ProbeResult(
                    ProbeStatus.READY,
                    "Ready",
                    ip="192.0.2.2",
                    target="classic",
                )
            )

        self.assertFalse(window._probing)
        self.assertEqual(window.conn_tip.text(), "ZX READY")
        self.assertTrue(window._send_mode)
        self.assertEqual(window.btn_send.text(), "Send queue")
        self.assertTrue(window.btn_send.isEnabled())

    def test_recovery_check_can_be_cancelled_without_closing_the_gui(self) -> None:
        app, window = self.make_window()
        window._queue = [("C:/games/test.tap", "test.tap")]
        window._recovery_outcome = "File unconfirmed"
        window._recovering = True
        window._send_locked = True
        worker = gui.ProbeWorker("192.0.2.1", wait_ready=True)
        window._worker = worker
        window._set_send_mode(False)
        window.btn_send.setEnabled(True)

        window._cancel_transfer()

        self.assertTrue(worker._cancel)
        self.assertFalse(window.btn_send.isEnabled())
        self.assertEqual(window.status.text(), "Stopping server check…")
        with patch.object(window, "_cleanup_thread", return_value=True):
            window._on_recovery_cancelled()

        self.assertFalse(window._recovering)
        self.assertTrue(window._send_locked)
        self.assertEqual(window.btn_send.text(), "Send queue")
        self.assertIn("server check stopped", window.status.text())

    def test_folder_import_starts_worker_without_scanning_on_main_thread(self) -> None:
        app, window = self.make_window()
        window.progress.hide()

        with (
            patch.object(gui, "build_remote_path_map") as planner,
            patch.object(window, "_start_worker") as start_worker,
        ):
            window._add_paths(["/tmp/large-folder"])

        planner.assert_not_called()
        worker = start_worker.call_args.args[0]
        self.assertIsInstance(worker, gui.ImportWorker)
        self.assertTrue(window._importing)
        self.assertFalse(window.btn_add_folder.isEnabled())
        self.assertFalse(window.progress.isHidden())
        self.assertEqual(window.progress.maximum(), 100)
        self.assertTrue(window._import_progress_timer.isActive())
        initial = window.progress.value()
        window._advance_import_progress()
        self.assertGreater(window.progress.value(), initial)
        self.assertIn(gui.YELLOW, window.progress.styleSheet())
        window._importing = False
        window._import_progress_timer.stop()

    def test_import_worker_completes_and_cleans_owned_thread(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "games"
            root.mkdir()
            for index in range(3):
                (root / f"file{index}.tap").write_bytes(b"x")

            with patch.object(window, "_probe"):
                window._add_paths([str(root)])
                deadline = time.monotonic() + 2
                while window._importing and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.005)

            self.assertFalse(window._importing)
            self.assertFalse(window._import_progress_timer.isActive())
            self.assertIsNone(window._thread)
            self.assertIsNone(window._worker)
            self.assertEqual(len(window._queue), 3)
            self.assertEqual(sorted(window._file_sizes.values()), [1, 1, 1])

    def test_import_failure_clears_state_even_if_thread_cleanup_times_out(self) -> None:
        app, window = self.make_window()
        window._importing = True
        with (
            patch.object(window, "_cleanup_thread", return_value=False),
            patch.object(gui.QMessageBox, "warning") as warning,
        ):
            window._on_paths_failed("scan failed")
        self.assertFalse(window._importing)
        self.assertFalse(window._import_progress_timer.isActive())
        warning.assert_not_called()

    def test_real_import_failure_restores_idle_controls(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            gui.QMessageBox, "warning"
        ) as warning:
            window._add_paths([str(Path(tmp) / "missing")])
            deadline = time.monotonic() + 2
            while window._thread is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)

        self.assertIsNone(window._thread)
        self.assertFalse(window._importing)
        self.assertTrue(window.direction.isEnabled())
        self.assertTrue(window.ip.isEnabled())
        self.assertTrue(window.btn_probe.isEnabled())
        self.assertTrue(window.btn_add_files.isEnabled())
        warning.assert_called_once()

    def test_late_import_thread_exit_restores_idle_controls(self) -> None:
        app, window = self.make_window()
        release = threading.Event()
        self.addCleanup(release.set)

        class DelayedImportWorker(gui.ImportWorker):
            def run(self) -> None:
                self.failed.emit("scan failed")
                release.wait(5)

        with (
            patch.object(gui, "ImportWorker", DelayedImportWorker),
            patch.object(gui.QMessageBox, "warning") as warning,
        ):
            window._add_paths(["unused"])
            thread = window._thread
            self.assertIsNotNone(thread)
            assert thread is not None
            with patch.object(thread, "wait", return_value=False):
                deadline = time.monotonic() + 2
                while window._importing and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.005)
            self.assertFalse(window._importing)
            self.assertIs(window._thread, thread)
            self.assertTrue(thread.isRunning())
            self.assertFalse(window.direction.isEnabled())
            release.set()
            deadline = time.monotonic() + 2
            while window._thread is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)

        self.assertIsNone(window._thread)
        self.assertIsNone(window._worker)
        self.assertTrue(window.direction.isEnabled())
        self.assertTrue(window.ip.isEnabled())
        self.assertTrue(window.btn_probe.isEnabled())
        self.assertTrue(window.btn_add_files.isEnabled())
        self.assertEqual(window.status.text(), "Folder not added — scan failed")
        warning.assert_not_called()

    def test_cached_import_sizes_keep_refresh_and_send_off_filesystem(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game.tap"
            path.write_bytes(b"x")
            local = str(path)
            window._queue = [(local, path.name)]
            window._file_sizes = {local: 1}
            window.ip.setEditText("192.0.2.1")
            window._ip_probe_timer.stop()
            window._server_target = "next"
            window._send_locked = False

            with (
                patch.object(
                    gui.Path,
                    "stat",
                    side_effect=AssertionError("main-thread stat"),
                ),
                patch.object(window, "_start_worker") as start_worker,
            ):
                window._refresh_queue()
                with patch.object(window, "_refresh_queue") as refresh_queue:
                    window._send()

            start_worker.assert_called_once()
            refresh_queue.assert_not_called()
            self.assertTrue(window._busy)
            self.assertEqual(window.progress.maximum(), 0)
            self.assertIn(gui.YELLOW, window.progress.styleSheet())

    def test_duplicate_drop_preserves_manual_queue_order_and_selection(self) -> None:
        _, window = self.make_window()
        paths = [Path(name).absolute() for name in ("b.tap", "a.tap")]
        window._queue = [(str(path), path.name) for path in paths]
        window._file_sizes = {str(path): 1 for path in paths}
        window._refresh_queue()
        selected = window._tree_items[str(paths[0])]
        selected.setSelected(True)

        window._apply_planned_paths([(paths[0], paths[0].name)], [])

        self.assertEqual([remote for _, remote in window._queue], ["b.tap", "a.tap"])
        self.assertEqual(window.table.selectedItems(), [selected])

    def test_separate_folder_drops_keep_distinct_remote_directories(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp, patch.object(window, "_probe"):
            dirs = [Path(tmp) / owner / "games" for owner in ("a", "b", "c")]
            for index, directory in enumerate(dirs):
                directory.mkdir(parents=True)
                (directory / f"{index}.tap").write_bytes(b"x")
            for batch in (dirs[:1], dirs[1:]):
                window._add_paths([str(directory) for directory in batch])
                deadline = time.monotonic() + 3
                while window._importing and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.005)
                self.assertFalse(window._importing)
            self.assertEqual(
                [remote for _, remote in window._queue],
                ["games/0.tap", "games1/1.tap", "games2/2.tap"],
            )

    def test_import_summary_reports_only_files_retained_by_queue_cap(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            planned = []
            for index in range(1001):
                path = root / f"file{index:03d}.tap"
                path.write_bytes(b"x")
                planned.append((path, path.name))

            with (
                patch.object(gui, "update_message") as information,
                patch.object(window, "_probe"),
            ):
                window._apply_planned_paths(
                    planned,
                    [
                        "Skipped file games/large.pdf: large.pdf exceeds the 4,294,967,295-byte protocol limit",
                        "Skipped file games/very-long.tap: Remote path exceeds 127 bytes",
                    ],
                )

            self.assertEqual(len(window._queue), 999)
            self.assertEqual(window.status.text(), "Added 999 files to queue")
            heading, summary = information.call_args.args[1:]
            details = information.call_args.kwargs["details"]
            self.assertEqual(heading, "Added 999 files to the queue.")
            self.assertEqual(information.call_args.kwargs["title"], "Queue")
            self.assertIn("1 empty, unavailable, or oversized file", summary)
            self.assertIn("1 other skipped item", summary)
            self.assertIn("2 files omitted by the 999-file queue limit", summary)
            self.assertNotIn("games/large.pdf", summary)
            self.assertIn("games/large.pdf", details)
            self.assertIn("games/very-long.tap", details)

    def test_import_keeps_valid_files_when_queue_needs_multiple_sessions(self) -> None:
        app, window = self.make_window()
        window._server_target = "next"
        window._send_locked = False
        window._queue = [
            (f"/tmp/existing-{index:02d}", f"{index:02d}" + "A" * 31)
            for index in range(97)
        ]
        window._file_sizes = {local: 1 for local, _remote in window._queue}
        long_name = Path("/tmp/long-name")
        short = Path("/tmp/short")

        with (
            patch.object(gui, "update_message") as information,
            patch.object(window, "_probe") as probe,
        ):
            window._apply_planned_paths(
                [(long_name, "B" * 53), (short, "C")],
                [],
                {str(long_name): 1, str(short): 1},
            )

        self.assertEqual(len(window._queue), 99)
        self.assertIn(str(long_name), {local for local, _ in window._queue})
        self.assertIn(str(short), {local for local, _ in window._queue})
        self.assertTrue(window.btn_send.isEnabled())
        self.assertEqual(window.queue_info.text(), "99 files  ·  99 B")
        information.assert_not_called()
        probe.assert_not_called()
        self.assertFalse(hasattr(window, "_manifest_size"))
        self.assertFalse(hasattr(window, "_manifest_fits"))
        self.assertNotIn("manifest", window.queue_info.text().lower())

    def test_local_queue_error_is_checked_in_worker_and_preserves_probe(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "PARTY VERSION - NOT FOR RELEASE!"
            empty.write_bytes(b"")
            window.ip.setEditText("192.168.0.198")
            window._queue = [(str(empty), empty.name)]
            window._server_target = "classic"
            window._send_locked = False
            window._set_conn("ready", "Ready")
            window._refresh_queue()

            with (
                patch.object(gui.QMessageBox, "warning") as warning,
                patch.object(window, "_start_worker") as start_worker,
                patch("bridgezx.transfer._handshake") as handshake,
            ):
                window._send()
                worker = start_worker.call_args.args[0]
                worker.run()

            self.assertIsInstance(worker, gui.TransferWorker)
            handshake.assert_not_called()
            warning.assert_called_once()
            self.assertIn("empty or unavailable", warning.call_args.args[2])
            self.assertIn("No new probe is required", warning.call_args.args[2])
            self.assertEqual(window._server_target, "classic")
            self.assertFalse(window._send_locked)
            self.assertFalse(window._busy)
            self.assertEqual(window.conn_tip.text(), "ZX READY")
            self.assertTrue(window.btn_send.isEnabled())

    def test_success_keeps_final_progress_visible(self) -> None:
        app, window = self.make_window()
        result = TransferResult(
            True,
            "Sent",
            files_sent=1,
            bytes_sent=2048,
            wire_bytes_sent=512,
            elapsed_s=2.0,
        )

        with (
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value={}),
        ):
            window._on_done(result)

        self.assertEqual(window.progress.value(), 100)
        self.assertEqual(window.lbl_speed.text(), gui._fmt_speed(0.25))
        self.assertEqual(window.lbl_eta.text(), "ETA 00:00")
        self.assertEqual(
            window.lbl_bytes.text(),
            f"{gui._fmt_bytes(2048)} / {gui._fmt_bytes(2048)}",
        )

    def test_classic_rx1_uses_vel_then_avg(self) -> None:
        app, window = self.make_window()
        window._on_progress_info(ProgressSnapshot(
            phase="file", file_name="test.bin", file_index=1, file_total=1,
            bytes_sent=4096, bytes_total=4096, speed_kbs=9.52, rx_display="10",
        ))
        self.assertEqual(window.lbl_speed.text(), "10 KB/s")
        # Include the 64 KiB RAW and z2 transfers recorded on divTIESUS.
        for size, wire, ticks, avg in ((4096, 4096, 21, "9"), (65536, 65536, 318, "10"),
                                       (65536, 18708, 91, "10")):
            result = TransferResult(True, "Sent", bytes_sent=size, wire_bytes_sent=wire,
                                    elapsed_s=2.0, rx_ticks=ticks)
            with patch.object(gui, "remember_ip"), patch.object(gui, "load_config", return_value={}):
                window._on_done(result)
            self.assertEqual(window.lbl_speed.text(), f"{avg} KB/s")

    def test_final_speed_preserves_raw_result_compatibility(self) -> None:
        app, window = self.make_window()
        for handler in (window._on_done, window._on_completed_with_errors):
            for wire_bytes, elapsed, expected in ((None, 2.0, 1.0), (0, 2.0, 0.0),
                                                   (2048, 2.0, 1.0), (2048, 0.0, -1.0)):
                with self.subTest(handler=handler.__name__, wire_bytes=wire_bytes):
                    result = TransferResult(
                        True, "Sent", bytes_sent=2048,
                        wire_bytes_sent=wire_bytes, elapsed_s=elapsed,
                    )
                    with (
                        patch.object(gui, "remember_ip"),
                        patch.object(gui, "load_config", return_value={}),
                        patch.object(gui.QMessageBox, "warning"),
                    ):
                        window.lbl_speed.setText("999.9 KB/s")
                        handler(result)
                    self.assertEqual(window.lbl_speed.text(), gui._fmt_speed(expected))

    def test_qt_hides_continuation_sessions_and_preserves_partial_progress(self) -> None:
        app, window = self.make_window()
        window._server_target = "next"

        window._on_progress_info(
            ProgressSnapshot(
                phase="planning",
                message="Preparing 1/100: F000.BIN",
                percent=25,
                file_index=1,
                file_total=100,
                file_name="F000.BIN",
                bytes_prepared=100,
                bytes_total=400,
            )
        )
        self.assertEqual(window.lbl_file.text(), "Preparing 1/100  F000.BIN")
        self.assertEqual(window.lbl_speed.text(), "Checking")
        self.assertEqual(window.progress.maximum(), 100)
        self.assertEqual(window.progress.value(), 25)
        self.assertEqual(window.progress.height(), gui.PROGRESS_HEIGHT)
        self.assertIn(gui.YELLOW, window.progress.styleSheet())
        self.assertEqual(window.conn_tip.text(), "NEXT CONNECTED")

        window._on_progress_info(
            ProgressSnapshot(
                phase="handshaking",
                message="Handshaking 192.0.2.1:6144...",
                file_index=1,
                file_total=100,
                file_name="F000.BIN",
                bytes_total=400,
            )
        )
        self.assertEqual(window.status.text(), "Preparing transfer…")
        self.assertEqual(window.lbl_file.text(), "Preparing 1/100  F000.BIN")
        self.assertNotIn("Handshaking", window.status.text())
        self.assertEqual(window.conn_tip.text(), "Connecting…")

        window._on_progress_info(
            ProgressSnapshot(
                phase="preparing",
                message="Preparing transfer...",
                file_index=1,
                file_total=100,
                file_name="F000.BIN",
                bytes_total=400,
            )
        )
        self.assertEqual(window.status.text(), "Preparing transfer…")
        self.assertEqual(window.lbl_file.text(), "Preparing 1/100  F000.BIN")
        self.assertEqual(window.conn_tip.text(), "NEXT CONNECTED")

        window._on_progress_info(
            ProgressSnapshot(
                phase="file",
                message="OK F098.BIN",
                percent=99,
                file_index=99,
                file_total=100,
                file_name="F098.BIN",
                file_status="ok",
                bytes_sent=396,
                bytes_total=400,
                speed_kbs=1.0,
                eta_s=1.0,
            )
        )
        self.assertEqual(window.progress.maximum(), 100)
        self.assertEqual(window.progress.height(), gui.PROGRESS_HEIGHT)
        self.assertIn(gui.GREEN, window.progress.styleSheet())
        self.assertEqual(window.conn_tip.text(), "NEXT CONNECTED")
        bytes_text = window.lbl_bytes.text()
        speed_text = window.lbl_speed.text()

        window._on_progress_info(
            ProgressSnapshot(
                phase="handshaking",
                message="Handshaking 192.0.2.1:6144...",
                percent=99,
                file_index=100,
                file_total=100,
                file_name="F099.BIN",
                bytes_sent=396,
                bytes_total=400,
            )
        )
        self.assertEqual(window.status.text(), "Continuing transfer…")
        self.assertEqual(window.progress.value(), 99)
        self.assertEqual(window.lbl_bytes.text(), bytes_text)
        self.assertEqual(window.lbl_speed.text(), speed_text)
        self.assertNotIn("Handshaking", window.status.text())
        self.assertEqual(window.conn_tip.text(), "Connecting…")

        window._on_progress_info(
            ProgressSnapshot(
                phase="preparing",
                message="Preparing transfer...",
                percent=99,
                file_index=100,
                file_total=100,
                file_name="F099.BIN",
                bytes_sent=396,
                bytes_total=400,
            )
        )
        self.assertEqual(window.status.text(), "Continuing transfer…")
        self.assertEqual(window.conn_tip.text(), "NEXT CONNECTED")

        with patch.object(gui.QMessageBox, "critical"):
            window._on_fail("Link lost")
        self.assertEqual(window.progress.value(), 99)
        self.assertEqual(window.lbl_bytes.text(), bytes_text)
        self.assertEqual(window.conn_tip.text(), "Server status unknown")

    def test_completed_with_errors_warns_but_keeps_ready_and_progress(self) -> None:
        app, window = self.make_window()
        local = "/tmp/partial.tap"
        window._queue = [(local, "PARTIAL.TAP")]
        window._file_sizes = {local: 4096}  # Size when originally imported
        window._file_status = {local: "error"}
        window._server_target = "next"
        window._send_locked = False
        window._refresh_queue()
        result = TransferResult(
            False,
            "1 file(s) processed (1 failed, 0 ok) (2048 bytes)",
            files_failed=1,
            bytes_sent=2048,
            wire_bytes_sent=512,
            elapsed_s=2.0,
            completed_with_errors=True,
        )

        with (
            patch.object(gui.QMessageBox, "warning") as warning,
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value={}),
        ):
            window._on_progress_info(ProgressSnapshot(phase="done", bytes_sent=2048, bytes_total=2048))
            window._on_completed_with_errors(result)

        self.assertEqual(window.conn_tip.text(), "NEXT READY")
        self.assertEqual(window._server_target, "next")
        self.assertFalse(window._send_locked)
        self.assertTrue(window.btn_send.isEnabled())
        self.assertEqual(window.progress.value(), 100)
        self.assertEqual(
            window.lbl_bytes.text(),
            f"{gui._fmt_bytes(2048)} / {gui._fmt_bytes(2048)}",
        )
        self.assertEqual(window.lbl_speed.text(), gui._fmt_speed(0.25))
        self.assertEqual(window._find_tree_item(local).text(3), "✗ Error")
        warning.assert_called_once()

    def test_progress_uses_cached_tree_maps_and_icons(self) -> None:
        app, window = self.make_window()
        local = "/tmp/tree-map.tap"
        window._queue = [(local, "DIR/TREE-MAP.TAP")]
        window._file_sizes = {local: 1}
        with patch.object(
            window.style(), "standardIcon", wraps=window.style().standardIcon
        ) as standard_icon:
            window._refresh_queue()
            standard_icon.assert_not_called()

        item = window._find_tree_item(local)
        self.assertIs(item, window._tree_items[local])
        self.assertIsNotNone(window._find_tree_item("dir:DIR"))

    def test_positive_subdecimal_speed_is_not_shown_as_zero(self) -> None:
        self.assertEqual(gui._fmt_speed(0.05), "<0.1 KB/s")
        self.assertEqual(gui._fmt_speed(-1.0), "-- KB/s")

    def test_transfer_worker_routes_unknown_after_user_cancel_as_cancelled(self) -> None:
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"])
        worker._cancel = True
        uncertain = []
        cancelled = []
        worker.uncertain.connect(uncertain.append)
        worker.cancelled.connect(cancelled.append)

        result = TransferResult(
            False,
            "Outcome unknown; file may have been installed",
            outcome_unknown=True,
        )
        with patch.object(gui, "send_queue", return_value=result):
            worker.run()

        self.assertEqual(uncertain, [])
        self.assertEqual(cancelled, ["Transfer cancelled"])

    def test_transfer_worker_preserves_genuine_unknown_without_cancel(self) -> None:
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"])
        uncertain = []
        cancelled = []
        worker.uncertain.connect(uncertain.append)
        worker.cancelled.connect(cancelled.append)

        result = TransferResult(
            False,
            "Outcome unknown; file may have been installed",
            outcome_unknown=True,
        )
        with patch.object(gui, "send_queue", return_value=result):
            worker.run()

        self.assertEqual(uncertain, [result])
        self.assertEqual(cancelled, [])

    def test_transfer_worker_preserves_failure_after_cancel(self) -> None:
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"])
        worker._cancel = True
        failed = []
        cancelled = []
        worker.failed.connect(failed.append)
        worker.cancelled.connect(cancelled.append)

        with patch.object(
            gui,
            "send_queue",
            return_value=TransferResult(False, "CRC rejected"),
        ):
            worker.run()

        self.assertEqual(failed, ["CRC rejected"])
        self.assertEqual(cancelled, [])

    def test_probe_worker_passes_cancel_and_suppresses_late_finished(self) -> None:
        worker = gui.ProbeWorker("192.0.2.1")
        finished = []
        worker.finished.connect(finished.append)
        result = ProbeResult(ProbeStatus.READY, "Ready", ip="192.0.2.1")

        def probe_during_cancel(_ip: str, *, cancel=None) -> ProbeResult:
            self.assertIsNotNone(cancel)
            self.assertFalse(cancel())
            worker.cancel()
            self.assertTrue(cancel())
            return result

        with patch.object(gui, "probe", side_effect=probe_during_cancel) as probe:
            worker.run()

        probe.assert_called_once()
        self.assertEqual(probe.call_args.args, ("192.0.2.1",))
        self.assertIn("cancel", probe.call_args.kwargs)
        self.assertEqual(finished, [])

    def test_cancel_does_not_hide_confirmed_progress(self) -> None:
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"])
        snapshots = []
        finished = []
        cancelled = []
        worker.progress_info.connect(snapshots.append)
        worker.finished.connect(finished.append)
        worker.cancelled.connect(cancelled.append)
        confirmed = ProgressSnapshot(file_status="ok", file_index=1)
        result = TransferResult(True, "Sent", files_sent=1)

        def send_with_confirmed_progress(*_args, progress_info=None, **_kwargs):
            worker._cancel = True
            progress_info(confirmed)
            return result

        with patch.object(gui, "send_queue", side_effect=send_with_confirmed_progress):
            worker.run()

        self.assertEqual(snapshots, [confirmed])
        self.assertEqual(finished, [result])
        self.assertEqual(cancelled, [])

    def test_close_active_transfer_can_keep_window_open(self) -> None:
        _app, window = self.make_window()
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"], target="classic")
        thread = Mock()
        thread.isRunning.return_value = True
        window._worker = worker
        window._thread = thread
        event = Mock()

        with (
            patch.object(
                gui, "update_message", return_value=gui.QMessageBox.No
            ) as confirm,
            patch.object(worker, "cancel") as cancel,
        ):
            window.closeEvent(event)

        confirm.assert_called_once()
        self.assertEqual(confirm.call_args.args[1], "Cancel transfer and quit?")
        self.assertEqual(confirm.call_args.kwargs["default"], gui.QMessageBox.No)
        cancel.assert_not_called()
        event.ignore.assert_called_once()
        event.accept.assert_not_called()
        self.assertFalse(window._closing)
        window._worker = None
        window._thread = None

    def test_close_active_transfer_can_cancel_and_quit(self) -> None:
        _app, window = self.make_window()
        worker = gui.TransferWorker("192.0.2.1", ["a.tap"], target="next")
        thread = Mock()
        thread.isRunning.return_value = True
        window._worker = worker
        window._thread = thread
        event = Mock()

        with (
            patch.object(gui, "update_message", return_value=gui.QMessageBox.Yes),
            patch.object(worker, "cancel") as cancel,
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(window, "_cleanup_completed_client_updates"),
        ):
            window.closeEvent(event)

        cancel.assert_called_once()
        event.accept.assert_called_once()
        event.ignore.assert_not_called()
        self.assertTrue(window._closing)
        window._worker = None
        window._thread = None

    def test_close_cancels_recovery_worker(self) -> None:
        app = QApplication.instance() or QApplication([])
        started = threading.Event()
        waiting = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")

        def wait_until_cancelled(_ip: str, *, cancel=None) -> ProbeResult:
            started.set()
            while not (cancel and cancel()):
                time.sleep(0.005)
            return waiting

        window = gui.MainWindow()
        with patch.object(gui, "wait_until_ready", side_effect=wait_until_cancelled):
            worker = gui.ProbeWorker("192.0.2.1", wait_ready=True)
            window._start_worker(worker, worker.run)
            self.assertTrue(started.wait(1))
            started_at = time.monotonic()
            self.assertTrue(window.close())

        self.assertIsNone(window._thread)
        self.assertLess(time.monotonic() - started_at, 1)

    def test_close_cancels_ordinary_probe_worker(self) -> None:
        app = QApplication.instance() or QApplication([])
        started = threading.Event()

        def probe_until_cancelled(_ip: str, *, cancel=None) -> ProbeResult:
            started.set()
            while not (cancel and cancel()):
                time.sleep(0.005)
            return ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready")

        window = gui.MainWindow()
        window.ip.setCurrentText("192.0.2.1")
        with patch.object(gui, "probe", side_effect=probe_until_cancelled):
            window._probe()
            self.assertTrue(started.wait(1))
            started_at = time.monotonic()
            self.assertTrue(window.close())

        self.assertIsNone(window._thread)
        self.assertLess(time.monotonic() - started_at, 1)

    def test_closing_late_recovery_and_failure_signals_only_cleanup(self) -> None:
        app, window = self.make_window()
        window._closing = True
        window._busy = True
        window._probing = True
        window._recovering = True
        status = window.status.text()
        conn_tip = window.conn_tip.text()
        file_label = window.lbl_file.text()

        with (
            patch.object(window, "_cleanup_thread") as cleanup,
            patch.object(gui.QMessageBox, "critical") as critical,
        ):
            window._on_recovered(
                ProbeResult(ProbeStatus.READY, "Ready", ip="192.0.2.1")
            )
            window._on_recovery_fail("recovery failed")
            window._on_fail("transfer failed")

        self.assertEqual(cleanup.call_count, 3)
        critical.assert_not_called()
        self.assertTrue(window._closing)
        self.assertTrue(window._busy)
        self.assertTrue(window._probing)
        self.assertTrue(window._recovering)
        self.assertEqual(window.status.text(), status)
        self.assertEqual(window.conn_tip.text(), conn_tip)
        self.assertEqual(window.lbl_file.text(), file_label)

    def test_about_can_close_while_main_window_owns_update_check(self) -> None:
        app, window = self.make_window()
        window.ip.setCurrentText("")
        started = threading.Event()
        release_check = threading.Event()
        result = gui.Release("1.0", {})

        def blocked_check():
            started.set()
            self.assertTrue(release_check.wait(2))
            return result

        dialog = gui.AboutDialog(window)
        dialog.show()
        with (
            patch.object(gui, "fetch_latest_release", side_effect=blocked_check),
            patch.object(gui, "update_message", return_value=gui.QMessageBox.No),
        ):
            dialog.btn_check_updates.click()
            deadline = time.monotonic() + 1
            while not started.is_set() and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
            self.assertTrue(started.is_set())
            self.assertFalse(dialog.isVisible())
            self.assertTrue(window._updating)
            self.assertIsNotNone(window._thread)
            self.assertIs(window._thread.parent(), window)

            dialog.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()
            self.assertTrue(window._thread.isRunning())

            release_check.set()
            deadline = time.monotonic() + 2
            while window._updating and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)

        self.assertFalse(window._updating)
        self.assertIsNone(window._thread)
        self.assertIn("No client update", window.status.text())

    def test_missing_target_asset_never_reaches_apply_confirmation(self) -> None:
        app, window = self.make_window()
        window._set_updating(True)
        window._update_release = gui.Release("1.1", {})
        result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            target="classic",
            version="1.0",
            capabilities=frozenset({"q3"}),
            generation=2,
        )

        with patch.object(gui, "update_message") as message:
            window._offer_update_plan(result)

        self.assertEqual(message.call_count, 1)
        self.assertEqual(message.call_args.args[1], "Update unavailable")
        self.assertFalse(window._updating)
        self.assertIn("unavailable", window.status.text().lower())

    def test_known_target_uses_exact_apply_confirmation(self) -> None:
        app, window = self.make_window()
        window.ip.setCurrentText("192.0.2.1")
        window._set_updating(True)
        release = gui.Release(
            "1.1.0",
            {"BridgeZX-1.1.0-ZX.zip": object()},
            servers={
                "classic": ServerRelease("1.1.0", "brzx.bin", "BridgeZX-1.1.0-ZX.zip")
            },
        )
        window._update_release = release
        result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            target="classic",
            version="1.0",
            capabilities=frozenset({"q3"}),
            generation=2,
        )

        def question(_parent, heading, detail="", **_kwargs):
            self.assertEqual(heading, "Apply BridgeZX update?")
            self.assertIn("ZX/classic server: 1.0 → 1.1.0 (loader and payload)", detail)
            return gui.QMessageBox.No

        with patch.object(gui, "update_message", side_effect=question) as confirm:
            window._offer_update_plan(result)

        confirm.assert_called_once()
        self.assertFalse(window._updating)

    def test_server_update_and_reinstall_start_the_matching_package_worker(
        self,
    ) -> None:
        app, window = self.make_window()
        window.ip.setCurrentText("192.0.2.1")
        for target, label, suffix in (
            ("classic", "ZX/classic", "ZX"),
            ("next", "Next", "Next"),
        ):
            name = f"BridgeZX-1.1.0-{suffix}.zip"
            release = gui.Release(
                "1.1.0",
                {name: object()},
                servers={target: ServerRelease("1.1.0", "unused.bin", name)},
            )
            for version in ("1.0", "1.1.0"):
                with self.subTest(target=target, version=version):
                    window._set_updating(True)
                    window._update_release = release
                    result = ProbeResult(
                        ProbeStatus.READY,
                        "Ready",
                        target=target,
                        version=version,
                        capabilities=frozenset({"q3"}),
                        generation=2,
                    )
                    with (
                        patch.object(
                            gui, "update_message", return_value=gui.QMessageBox.Yes
                        ) as confirm,
                        patch.object(window, "_start_worker") as start,
                    ):
                        window._offer_update_plan(result)
                    messages = [call.args[2] for call in confirm.call_args_list]
                    if version == "1.1.0":
                        self.assertIn(
                            "Reinstall the current server loader and payload?",
                            messages[0],
                        )
                    self.assertIn(
                        f"{label} server: {version} → 1.1.0 (loader and payload)",
                        messages[-1],
                    )
                    self.assertIn("system drive", messages[-1])
                    start.assert_called_once()
                    worker, run = start.call_args.args
                    self.assertIsInstance(worker, gui.UpdateWorker)
                    self.assertEqual(
                        (worker.ip, worker.target, worker.release, run),
                        ("192.0.2.1", target, release, worker.run),
                    )
                    window._finish_update_state()

    def test_client_only_update_does_not_require_a_server_probe(self) -> None:
        app, window = self.make_window()
        window._set_updating(True)
        name = "BridgeZX-9.9-Windows-x64.zip"
        item = ReleaseAsset(name, f"https://example/{name}", 1, "0" * 64)
        window._update_release = gui.Release(
            "9.9",
            {name: item},
            client=ClientRelease(
                "9.9",
                {
                    "windows-x64": name,
                    "linux-x86_64": name,
                    "macos-arm64": name,
                    "macos-x86_64": name,
                },
            ),
            protocol="q3",
        )

        with (
            patch.object(gui, "is_packaged_client", return_value=True),
            patch.object(gui, "update_message", return_value=gui.QMessageBox.Yes),
            patch.object(window, "_start_client_stage") as start_client,
        ):
            window._offer_update_plan(None, server_note="No server configured")

        start_client.assert_called_once_with()
        self.assertTrue(window._update_plan.client_available)
        self.assertFalse(window._update_plan.server_available)
        window._finish_update_state()

    def test_source_client_reports_manual_update_without_overwriting_itself(self) -> None:
        app, window = self.make_window()
        window._set_updating(True)
        name = "BridgeZX-9.9-Windows-x64.zip"
        item = ReleaseAsset(name, f"https://example/{name}", 1, "0" * 64)
        window._update_release = gui.Release(
            "9.9",
            {name: item},
            client=ClientRelease(
                "9.9",
                {
                    "windows-x64": name,
                    "linux-x86_64": name,
                    "macos-arm64": name,
                    "macos-x86_64": name,
                },
            ),
            protocol="q3",
        )

        with (
            patch.object(gui, "is_packaged_client", return_value=False),
            patch.object(gui, "update_message", return_value=gui.QMessageBox.Ok) as message,
            patch.object(window, "_start_client_stage") as start_client,
        ):
            window._offer_update_plan(None)

        start_client.assert_not_called()
        self.assertFalse(window._updating)
        self.assertIn("releases/latest", message.call_args.args[2])

    def test_source_client_cannot_partially_apply_a_paired_protocol_update(self) -> None:
        app, window = self.make_window()
        window._set_updating(True)
        client_name = "BridgeZX-9.9-Windows-x64.zip"
        server_name = "brzx-9.9.bin"
        client_assets = {
            platform_key: client_name
            for platform_key in (
                "windows-x64",
                "linux-x86_64",
                "macos-arm64",
                "macos-x86_64",
            )
        }
        window._update_release = gui.Release(
            "9.9",
            {
                client_name: ReleaseAsset(
                    client_name, f"https://example/{client_name}", 1, "0" * 64
                ),
                server_name: ReleaseAsset(
                    server_name, f"https://example/{server_name}", 1, "0" * 64
                ),
            },
            client=ClientRelease("9.9", client_assets),
            servers={"classic": ServerRelease("9.9", server_name)},
            protocol="q4",
        )
        probe_result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            target="classic",
            version="1.1",
            capabilities=frozenset({"q3"}),
            generation=2,
        )

        with (
            patch.object(gui, "is_packaged_client", return_value=False),
            patch.object(gui, "update_message") as message,
            patch.object(window, "_start_server_update") as start_server,
        ):
            window._offer_update_plan(probe_result)

        start_server.assert_not_called()
        self.assertEqual(message.call_args.args[1], "Update unavailable")
        self.assertIn("paired protocol", message.call_args.args[2])
        self.assertFalse(window._updating)

    def test_combined_update_stages_client_before_server(self) -> None:
        app, window = self.make_window()
        window.ip.setCurrentText("192.0.2.1")
        window._set_updating(True)
        client_name = "BridgeZX-9.9-Windows-x64.zip"
        server_name = "brzx-9.9.bin"
        window._update_release = gui.Release(
            "9.9",
            {
                client_name: ReleaseAsset(
                    client_name, f"https://example/{client_name}", 1, "0" * 64
                ),
                server_name: ReleaseAsset(
                    server_name, f"https://example/{server_name}", 1, "0" * 64
                ),
            },
            client=ClientRelease(
                "9.9",
                {
                    "windows-x64": client_name,
                    "linux-x86_64": client_name,
                    "macos-arm64": client_name,
                    "macos-x86_64": client_name,
                },
            ),
            servers={"classic": ServerRelease("9.9", server_name)},
            protocol="q3",
        )
        probe_result = ProbeResult(
            ProbeStatus.READY,
            "Ready",
            target="classic",
            version="1.1",
            capabilities=frozenset({"q3"}),
            generation=2,
        )

        with (
            patch.object(gui, "is_packaged_client", return_value=True),
            patch.object(gui, "update_message", return_value=gui.QMessageBox.Yes),
            patch.object(window, "_start_client_stage") as start_client,
        ):
            window._offer_update_plan(probe_result)
        start_client.assert_called_once_with()

        staged = gui.StagedClientUpdate(
            Path("stage"),
            Path("stage/BridgeZX"),
            Path("stage/BridgeZX/BridgeZX.exe"),
            Path("installed/BridgeZX"),
            "9.9",
            "q3",
            "windows-x64",
        )
        with patch.object(window, "_start_server_update") as start_server:
            window._on_client_staged(staged)
        start_server.assert_called_once_with()
        window._staged_client = None
        window._finish_update_state()

    def test_update_probe_requires_identified_generation_two_server(self) -> None:
        app, window = self.make_window()
        window._set_updating(True)
        with patch.object(window, "_offer_update_plan") as offer:
            window._on_update_probe(
                ProbeResult(
                    ProbeStatus.READY,
                    "Ready",
                    target="next",
                    version="1.2.0",
                )
            )
        self.assertEqual(window._update_target, "next")
        offer.assert_called_once()
        self.assertEqual(offer.call_args.args[0].target, "next")

        window._update_target = None
        with patch.object(window, "_offer_update_plan") as offer:
            window._on_update_probe(ProbeResult(ProbeStatus.READY, "Ready"))
        self.assertIsNone(window._update_target)
        offer.assert_called_once_with(None, server_note="Ready")

        window._finish_update_state()

    def test_queue_mutation_handlers_are_inert_while_updating(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / "z.tap", root / "a.tap", root / "new.tap"]
            for path in paths:
                path.write_bytes(b"x")
            window._queue = [
                (str(paths[0]), "Z.TAP"),
                (str(paths[1]), "A.TAP"),
            ]
            window._refresh_queue()
            # Select first leaf item via tree API
            first_local = window._queue[0][0]
            it = window._find_tree_item(first_local)
            self.assertIsNotNone(it)
            assert it is not None
            it.setSelected(True)
            original = list(window._queue)
            window._set_updating(True)

            window.table.header().sectionClicked.emit(0)
            self.assertEqual(window._queue, original)
            self.assertIsNone(window._sort_column)

            window._add_paths([str(paths[2])])
            window._remove_selected()
            window._clear_queue()
            window._move(1)
            self.assertEqual(window._queue, original)

        window._set_updating(False)

    def test_close_cancels_update_worker_without_blocking_the_ui(self) -> None:
        app, window = self.make_window()
        window.ip.setCurrentText("")
        window.show()
        started = threading.Event()
        release_check = threading.Event()
        result = gui.Release("1.0", {})

        def blocked_check():
            started.set()
            self.assertTrue(release_check.wait(2))
            return result

        with (
            patch.object(gui, "fetch_latest_release", side_effect=blocked_check),
            patch.object(gui, "update_message", return_value=gui.QMessageBox.No),
        ):
            window._set_updating(True)
            window._start_release_check()
            self.assertTrue(started.wait(1))
            thread = window._thread
            worker = window._worker
            self.assertIsInstance(worker, gui.UpdateWorker)
            self.assertTrue(hasattr(worker, "cancel"))

            before = time.monotonic()
            self.assertFalse(window.close())
            self.assertLess(time.monotonic() - before, 0.5)
            self.assertFalse(window._closing)
            self.assertTrue(worker._cancel)
            self.assertTrue(window._close_after_update)
            self.assertIs(window._thread, thread)
            self.assertIs(window._worker, worker)
            self.assertTrue(thread.isRunning())

            release_check.set()
            deadline = time.monotonic() + 2
            while (window._thread is not None or window.isVisible()) and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)

        self.assertFalse(window._updating)
        self.assertIsNone(window._thread)
        self.assertIsNone(window._worker)
        self.assertFalse(window.isVisible())

    def test_close_discards_a_prepared_client_not_handed_to_installer(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            stage.mkdir()
            staged = gui.StagedClientUpdate(
                stage,
                stage / "BridgeZX",
                stage / "BridgeZX" / "BridgeZX.exe",
                Path(tmp) / "installed" / "BridgeZX",
                "1.2",
                "q3",
                "windows-x64",
            )
            window._staged_client = staged
            self.assertTrue(window.close())
            self.assertFalse(stage.exists())

    def test_close_confirmation_re_reads_worker_and_suppresses_secondary_modals(self) -> None:
        _app, window = self.make_window()
        transfer = gui.TransferWorker("192.0.2.1", ["a.tap"], target="next")
        transfer_thread = Mock()
        transfer_thread.isRunning.return_value = True
        window._worker = transfer
        window._thread = transfer_thread
        probe_worker = gui.ProbeWorker("192.0.2.1", wait_ready=True)
        probe_thread = Mock()
        probe_thread.isRunning.return_value = True

        reentrant_event = Mock()

        def confirm_while_transitioning(*_args, **_kwargs):
            self.assertTrue(window._confirming_close)
            window.closeEvent(reentrant_event)
            reentrant_event.ignore.assert_called_once()
            # Simulate transfer error firing while modal is open: no stacked modal.
            window._on_fail("Link dropped")
            # Simulate transitioning to recovery probe before user confirms Yes.
            window._worker = probe_worker
            window._thread = probe_thread
            return gui.QMessageBox.Yes

        event = Mock()
        with (
            patch.object(
                gui, "update_message", side_effect=confirm_while_transitioning
            ) as confirm,
            patch.object(gui.QMessageBox, "critical") as critical,
            patch.object(transfer, "cancel") as cancel_transfer,
            patch.object(probe_worker, "cancel") as cancel_probe,
            patch.object(window, "_cleanup_thread", return_value=True),
            patch.object(window, "_cleanup_completed_client_updates"),
        ):
            window.closeEvent(event)

        confirm.assert_called_once()
        critical.assert_not_called()
        cancel_transfer.assert_not_called()
        cancel_probe.assert_called_once()
        event.accept.assert_called_once()
        self.assertFalse(window._confirming_close)
        window._worker = None
        window._thread = None

    def test_import_and_update_probe_cancel_signals_and_slow_thread_exit_unlock_controls(
        self,
    ) -> None:
        app, window = self.make_window()

        import_worker = gui.ImportWorker(["/tmp/dir"], ())
        import_cancelled: list[bool] = []
        import_worker.cancelled.connect(lambda: import_cancelled.append(True))
        with patch.object(gui, "build_remote_path_map", side_effect=InterruptedError("stop")):
            import_worker.run()
        self.assertEqual(import_cancelled, [True])

        # Slow >3s close timeout on ImportWorker unlocks controls via _on_thread_finished.
        window._importing = True
        window._import_progress_timer.start()
        fake_thread = gui.QThread(window)
        window._thread = fake_thread
        window._worker = import_worker
        window._update_send_enabled()
        window._update_queue_controls()
        self.assertFalse(window.direction.isEnabled())
        self.assertFalse(window.btn_add_files.isEnabled())
        window._on_thread_finished(fake_thread)
        self.assertFalse(window._importing)
        self.assertFalse(window._import_progress_timer.isActive())
        self.assertTrue(window.direction.isEnabled())
        self.assertTrue(window.btn_add_files.isEnabled())

        # Slow >3s close timeout on ProbeWorker unlocks controls via _on_thread_finished.
        probe_worker = gui.ProbeWorker("192.0.2.1")
        window._probing = True
        window._probe_manual = True
        probe_thread = gui.QThread(window)
        window._thread = probe_thread
        window._worker = probe_worker
        window._update_send_enabled()
        window._update_queue_controls()
        self.assertFalse(window.direction.isEnabled())
        window._on_thread_finished(probe_thread)
        self.assertFalse(window._probing)
        self.assertFalse(window._probe_manual)
        self.assertTrue(window.direction.isEnabled())

        # _start_update_probe and _start_staged_server_verification connect cancelled
        # and guard slots when _closing is True.
        window.ip.setCurrentText("192.0.2.1")
        window._ip_probe_timer.stop()
        with patch.object(window, "_start_worker") as start_worker:
            window._start_update_probe()
        update_probe = start_worker.call_args.args[0]
        self.assertIsInstance(update_probe, gui.ProbeWorker)
        with (
            patch.object(window, "_finish_update_state") as finish_update,
        ):
            update_probe.cancelled.emit()
        finish_update.assert_called_once()

        window._staged_client = Mock()
        window._update_release = gui.Release("1.3", {}, protocol="q4")
        window._update_target = "next"
        with patch.object(window, "_start_worker") as start_worker:
            window._start_staged_server_verification()
        verify_probe = start_worker.call_args.args[0]
        self.assertEqual(verify_probe.required_capabilities, frozenset({"q4"}))
        with patch.object(window, "_retain_staged_update") as retain:
            verify_probe.cancelled.emit()
        retain.assert_called_once()
        window._staged_client = None
        window._update_release = None
        window._update_target = None

        window._closing = True
        with (
            patch.object(window, "_cleanup_thread") as cleanup,
            patch.object(window, "_offer_update_plan") as offer,
            patch.object(gui, "update_message") as message,
        ):
            window._on_update_probe(ProbeResult(ProbeStatus.READY, "Ready"))
            window._on_update_probe_failed("failed")
            window._on_staged_server_verified(ProbeResult(ProbeStatus.READY, "Ready"))
            window._on_staged_server_verification_failed("failed")
        self.assertEqual(cleanup.call_count, 4)
        offer.assert_not_called()
        message.assert_not_called()
        window._closing = False

    def test_server_only_update_finish_probes_and_failure_locks_send(self) -> None:
        app, window = self.make_window()
        window.ip.setCurrentText("192.0.2.1")
        window._queue = [("C:/games/a.tap", "a.tap")]

        for package, expected_phrase in (
            ("BridgeZX-1.3-Next.zip", "loader and payload"),
            ("", "payload, restarted"),
        ):
            with self.subTest(package=package):
                window._set_updating(True)
                window._update_target = "next"
                window._update_release = gui.Release(
                    "1.3",
                    {},
                    servers={"next": ServerRelease("1.3", "brzxn.bin", package)},
                    protocol="q4",
                )
                with (
                    patch.object(gui, "update_message") as message,
                    patch.object(window, "_probe") as probe,
                ):
                    window._on_update_finished(TransferResult(True, "ok"))
                self.assertIn(expected_phrase, message.call_args.args[2])
                self.assertTrue(window._send_locked)
                self.assertIsNone(window._server_target)
                probe.assert_called_once_with()

        for outcome_unknown, expected_color in ((True, gui.YELLOW), (False, gui.TEXT_DIM)):
            with self.subTest(outcome_unknown=outcome_unknown):
                window._server_target = "next"
                window._send_locked = False
                window._set_updating(True)
                with patch.object(gui, "update_message"):
                    window._on_update_finished(
                        TransferResult(
                            False,
                            "Update issue",
                            outcome_unknown=outcome_unknown,
                        )
                    )
                self.assertTrue(window._send_locked)
                self.assertIsNone(window._server_target)
                self.assertFalse(window.btn_send.isEnabled())
                self.assertIn(expected_color, window.dot.styleSheet())

    def test_browse_dialogs_stop_probe_timer_and_queue_paths_during_probe(self) -> None:
        app, window = self.make_window()
        with tempfile.TemporaryDirectory() as td:
            file_path = Path(td) / "game.tap"
            file_path.write_bytes(b"x")
            window.ip.setEditText("192.0.2.1")
            window._ip_probe_timer.start()
            self.assertTrue(window._ip_probe_timer.isActive())

            def pick_files(*_args):
                self.assertFalse(window._ip_probe_timer.isActive())
                return ([str(file_path)], "")

            with (
                patch.object(gui.QFileDialog, "getOpenFileNames", side_effect=pick_files),
                patch.object(gui, "remember_browse_dir"),
                patch.object(window, "_add_paths") as add_paths,
            ):
                window._add_files()
            add_paths.assert_called_once_with([str(file_path)])

            window._ip_probe_timer.start()
            with patch.object(gui, "SafeDirectoryDialog") as chooser:
                dialog = chooser.return_value

                def cancel_dialog():
                    self.assertFalse(window._ip_probe_timer.isActive())
                    return gui.QDialog.DialogCode.Rejected

                dialog.exec.side_effect = cancel_dialog
                window._add_folder()

            # Paths arriving during an active automatic probe are queued and flushed.
            probe_worker = gui.ProbeWorker("192.0.2.1")
            window._worker = probe_worker
            window._probing = True
            window._probe_manual = False
            with patch.object(probe_worker, "cancel") as cancel_probe:
                window._add_paths([str(file_path)])
            cancel_probe.assert_called_once()
            self.assertEqual(window._pending_import_paths, [str(file_path)])

            with (
                patch.object(window, "_cleanup_thread"),
                patch.object(window, "_add_paths") as flush_add,
            ):
                window._on_probe_cancelled(probe_worker)
            flush_add.assert_called_once_with([str(file_path)])
            self.assertEqual(window._pending_import_paths, [])

    def test_queue_mutations_blocked_while_probing_or_importing(self) -> None:
        _app, window = self.make_window()
        window._queue = [("C:/games/b.tap", "b.tap"), ("C:/games/a.tap", "a.tap")]
        window._file_sizes = {"C:/games/b.tap": 1, "C:/games/a.tap": 2}
        window._refresh_queue()
        window._find_tree_item("C:/games/b.tap").setSelected(True)
        original = list(window._queue)

        for flag in ("_probing", "_importing"):
            with self.subTest(flag=flag):
                setattr(window, flag, True)
                window._sort_queue_by_column(0)
                window._remove_selected()
                window._move(1)
                self.assertEqual(window._queue, original)
                self.assertIsNone(window._sort_column)
                setattr(window, flag, False)

    def test_compact_busy_progress_bar_timer_lifecycle(self) -> None:
        app = QApplication.instance() or QApplication([])
        progress = gui.CompactBusyProgressBar()
        self.addCleanup(progress.close)
        self.assertFalse(progress._busy_timer.isActive())

        progress.setRange(0, 0)
        self.assertFalse(progress._busy_timer.isActive())

        progress.show()
        app.processEvents()
        self.assertTrue(progress._busy_timer.isActive())

        progress.setRange(0, 100)
        self.assertFalse(progress._busy_timer.isActive())

        progress.setRange(0, 0)
        self.assertTrue(progress._busy_timer.isActive())
        progress.hide()
        app.processEvents()
        self.assertFalse(progress._busy_timer.isActive())

    def test_faded_hardware_strip_cache_tracks_pixmap_content(self) -> None:
        _app = QApplication.instance() or QApplication([])
        red = QPixmap(40, 20)
        red.fill(QColor(220, 20, 20))
        blue = QPixmap(40, 20)
        blue.fill(QColor(20, 20, 220))
        strip_red = faded_hardware_strip(red, 20, 10, 4, 1.0)
        strip_blue = faded_hardware_strip(blue, 20, 10, 4, 1.0)
        self.assertGreater(strip_red.toImage().pixelColor(19, 5).red(), 180)
        self.assertGreater(strip_blue.toImage().pixelColor(19, 5).blue(), 180)

    def test_main_defers_client_update_reconciliation_and_runs_failed_cleanup_async(
        self,
    ) -> None:
        scheduled: list[tuple[int, object]] = []
        fake_app = Mock()
        fake_app.exec.return_value = 0
        fake_win = Mock()
        fake_win._closing = False
        notice = Mock(message="Rolled back")

        def record_single_shot(delay: int, callback) -> None:
            scheduled.append((delay, callback))

        cleanup_threads: list[int] = []
        cleanup_done = threading.Event()

        def track_cleanup(arg) -> None:
            self.assertIs(arg, notice)
            cleanup_threads.append(threading.get_ident())
            cleanup_done.set()

        with (
            patch.object(gui, "QApplication", return_value=fake_app) as qapp_cls,
            patch.object(gui, "MainWindow", return_value=fake_win),
            patch.object(gui, "apply_dark_palette"),
            patch.object(gui, "apply_dark_title_bar"),
            patch.object(gui, "_app_icon", return_value=gui.QIcon()),
            patch.object(
                gui, "acknowledge_client_update", return_value="completed"
            ) as ack,
            patch.object(
                gui, "reconcile_client_update_artifacts", return_value=("c1",)
            ) as reconcile,
            patch.object(gui, "consume_client_update_error", return_value=notice),
            patch.object(gui, "cleanup_failed_update", side_effect=track_cleanup),
            patch.object(gui.QTimer, "singleShot", side_effect=record_single_shot),
            patch.object(gui.sys, "exit") as sys_exit,
        ):
            qapp_cls.setHighDpiScaleFactorRoundingPolicy = Mock()
            gui.main()

            sys_exit.assert_called_once_with(0)
            ack.assert_not_called()
            reconcile.assert_not_called()

            zero_callbacks = [cb for delay, cb in scheduled if delay == 0]
            delayed_callbacks = [cb for delay, cb in scheduled if delay == 3000]
            self.assertGreaterEqual(len(zero_callbacks), 2)
            self.assertEqual(len(delayed_callbacks), 1)

            zero_callbacks[0]()  # type: ignore[operator]
            ack.assert_called_once_with()
            reconcile.assert_called_once_with(
                protected=("completed",), background_cleanup=True
            )
            fake_win._defer_completed_update_cleanup.assert_called_once_with(("c1",))

            delayed_callbacks[0]()  # type: ignore[operator]
            self.assertTrue(cleanup_done.wait(2))
            self.assertEqual(len(cleanup_threads), 1)
            self.assertNotEqual(cleanup_threads[0], threading.get_ident())


@unittest.skipUnless(QT_AVAILABLE, "PySide6 is not installed")
class TestDarkTitleBar(unittest.TestCase):
    def test_colorref_packs_rrggbb_as_win32_bbggrr(self) -> None:
        self.assertEqual(gui._colorref("#0b0f14"), 0x00140F0B)
        self.assertEqual(gui._colorref("eef2f7"), 0x00F7F2EE)

    def test_apply_dark_title_bar_is_safe_on_offscreen_windows(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        self.addCleanup(window.close)
        gui.apply_dark_title_bar(window)

    def test_apply_dark_palette_installs_native_title_bar_filter(self) -> None:
        app = QApplication.instance() or QApplication([])
        gui.apply_dark_palette(app)
        installed = any(
            isinstance(child, gui._DarkTitleBarFilter) for child in app.children()
        )
        if sys.platform == "darwin":
            self.assertFalse(installed)
        else:
            self.assertTrue(installed)
        gui.apply_dark_palette(app)
        self.assertEqual(
            sum(
                isinstance(child, gui._DarkTitleBarFilter) for child in app.children()
            ),
            0 if sys.platform == "darwin" else 1,
        )

    @unittest.skipUnless(sys.platform == "win32", "Windows DWM title bar")
    def test_windows_title_bar_requests_dark_caption(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        self.addCleanup(window.close)
        seen: list[tuple[int, int]] = []

        def fake(_hwnd: int, attribute: int, value: int) -> bool:
            seen.append((attribute, value))
            return True

        with patch.object(gui, "_dwm_set_window_attribute", side_effect=fake):
            gui.apply_dark_title_bar(window)

        attributes = [attribute for attribute, _value in seen]
        self.assertIn(gui._DWMWA_USE_IMMERSIVE_DARK_MODE, attributes)
        self.assertNotIn(gui._DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, attributes)
        self.assertIn(gui._DWMWA_CAPTION_COLOR, attributes)
        self.assertIn(gui._DWMWA_TEXT_COLOR, attributes)
        self.assertIn(gui._DWMWA_BORDER_COLOR, attributes)
        by_attr = dict(seen)
        self.assertEqual(by_attr[gui._DWMWA_USE_IMMERSIVE_DARK_MODE], 1)
        self.assertEqual(by_attr[gui._DWMWA_CAPTION_COLOR], gui._colorref(gui.BG))
        self.assertEqual(by_attr[gui._DWMWA_TEXT_COLOR], gui._colorref(gui.TEXT))
        self.assertEqual(by_attr[gui._DWMWA_BORDER_COLOR], gui._colorref(gui.BG))

    @unittest.skipIf(sys.platform == "darwin", "macOS uses the application color scheme")
    def test_shown_dialog_receives_dark_title_bar(self) -> None:
        app = QApplication.instance() or QApplication([])
        gui.apply_dark_palette(app)
        with patch.object(gui, "apply_dark_title_bar") as apply:
            dialog = gui.QDialog()
            self.addCleanup(dialog.close)
            dialog.setWindowTitle("About BridgeZX")
            dialog.show()
            app.processEvents()
            self.assertTrue(
                any(call.args and call.args[0] is dialog for call in apply.call_args_list)
            )

    def test_x11_passes_full_display_pointer_to_flush_and_close(self) -> None:
        import ctypes

        xlib = Mock()
        xlib.XOpenDisplay.return_value = 0x1234567887654321
        with patch.object(ctypes.cdll, "LoadLibrary", return_value=xlib):
            self.assertTrue(gui._x11_set_gtk_theme_variant(42))
        for func in (xlib.XFlush, xlib.XCloseDisplay):
            self.assertEqual(func.argtypes, [ctypes.c_void_p])
            func.assert_called_once_with(xlib.XOpenDisplay.return_value)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux X11 title bar")
    def test_linux_title_bar_sets_gtk_dark_variant(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        self.addCleanup(window.close)
        with (
            patch.object(app, "platformName", return_value="xcb"),
            patch.object(gui, "_x11_set_gtk_theme_variant", return_value=True) as x11,
        ):
            gui.apply_dark_title_bar(window)
        x11.assert_called_once()
        self.assertGreater(x11.call_args.args[0], 0)
