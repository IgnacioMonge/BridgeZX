"""Qt worker shutdown regression test."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QApplication
except ImportError:
    QT_AVAILABLE = False
else:
    QT_AVAILABLE = True
    from bridgezx.gui import app as gui
    from bridgezx.transfer import (
        ProbeResult,
        ProbeStatus,
        ProgressSnapshot,
        TransferResult,
    )


@unittest.skipUnless(QT_AVAILABLE, "PySide6 is not installed")
class TestGuiShutdown(unittest.TestCase):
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
        self.assertEqual(window.banner.focusPolicy(), Qt.NoFocus)
        self.assertEqual(window.ip.accessibleName(), "Server IP address")
        self.assertEqual(window.table.accessibleName(), "Transfer queue")
        self.assertEqual(
            window.table.horizontalHeaderItem(0).data(
                Qt.ItemDataRole.AccessibleTextRole
            ),
            "Local file",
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

        window._queue = [f"/tmp/{index:02}.tap" for index in range(20)]
        window._refresh_queue()
        window.table.selectRow(0)
        window._update_queue_controls()
        self.assertTrue(window.btn_remove.isEnabled())
        self.assertTrue(window.btn_clear.isEnabled())
        self.assertFalse(window.btn_up.isEnabled())
        self.assertTrue(window.btn_down.isEnabled())

        with patch.object(window.table, "scrollToItem") as scroll_to_item:
            active = ProgressSnapshot(file_index=12, file_total=20, file_status="sending")
            window._on_progress_info(active)
            window._on_progress_info(active)
            scroll_to_item.assert_called_once_with(window.table.item(11, 0))

            window._on_progress_info(
                ProgressSnapshot(file_index=13, file_total=20, file_status="sending")
            )
            self.assertEqual(scroll_to_item.call_count, 2)
            scroll_to_item.assert_called_with(window.table.item(12, 0))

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

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_queue_headers_sort_the_transfer_order(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / "zeta.tap", root / "alpha.bin", root / "middle.bas"]
            for path, size in zip(files, (3, 10, 1), strict=True):
                path.write_bytes(b"x" * size)
            window._queue = [str(path) for path in files]
            window._refresh_queue()

            window._sort_queue_by_column(0)
            self.assertEqual(
                [Path(path).name for path in window._queue],
                ["alpha.bin", "middle.bas", "zeta.tap"],
            )
            window._sort_queue_by_column(0)
            self.assertEqual(
                [Path(path).name for path in window._queue],
                ["zeta.tap", "middle.bas", "alpha.bin"],
            )

            window._sort_queue_by_column(1)
            spectrum_names = [window.table.item(row, 1).text() for row in range(3)]
            self.assertEqual(spectrum_names, sorted(spectrum_names, key=str.casefold))

            window._sort_queue_by_column(2)
            self.assertEqual(
                [Path(path).stat().st_size for path in window._queue], [1, 3, 10]
            )
            window._sort_queue_by_column(2)
            self.assertEqual(
                [Path(path).stat().st_size for path in window._queue], [10, 3, 1]
            )

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_manual_probe_failure_has_visible_feedback(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        window._probe_manual = True

        window._on_probe(
            ProbeResult(
                ProbeStatus.PORT_CLOSED,
                "Port 6144 unavailable",
                ip="192.0.2.1",
            )
        )

        self.assertEqual(window.conn_tip.text(), "Probe failed")
        self.assertEqual(window.status.text(), "Probe failed — Port 6144 unavailable")
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_success_keeps_final_progress_visible(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        result = TransferResult(
            True,
            "Sent",
            files_sent=1,
            bytes_sent=2048,
            elapsed_s=2.0,
        )

        with (
            patch.object(gui, "remember_ip"),
            patch.object(gui, "load_config", return_value={}),
        ):
            window._on_done(result)

        self.assertEqual(window.progress.value(), 100)
        self.assertEqual(window.lbl_speed.text(), gui._fmt_speed(1.0))
        self.assertEqual(window.lbl_eta.text(), "ETA 00:00")
        self.assertEqual(
            window.lbl_bytes.text(),
            f"{gui._fmt_bytes(2048)} / {gui._fmt_bytes(2048)}",
        )

        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_transfer_worker_preserves_unknown_result_after_cancel(self) -> None:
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
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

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
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_closing_late_recovery_and_failure_signals_only_cleanup(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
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
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_about_can_close_while_main_window_owns_update_check(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        started = threading.Event()
        release_check = threading.Event()
        result = gui.UpdateCheck(False, gui.__version__, gui.Release("1.0", {}))

        def blocked_check(_version: str, **_kwargs):
            started.set()
            self.assertTrue(release_check.wait(2))
            return result

        dialog = gui.AboutDialog(window)
        dialog.show()
        with (
            patch.object(
                gui,
                "probe",
                return_value=ProbeResult(
                    ProbeStatus.READY,
                    "Ready",
                    target="classic",
                    version="1.0",
                ),
            ),
            patch.object(gui, "check_latest_release", side_effect=blocked_check),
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
        self.assertIn("up to date", window.status.text())
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_missing_target_asset_never_reaches_apply_confirmation(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        window._set_updating(True)
        window._update_target = "classic"
        result = gui.UpdateCheck(True, "1.0", gui.Release("1.1", {}))

        with patch.object(gui, "update_message") as message:
            window._on_update_checked(result)

        self.assertEqual(message.call_count, 1)
        self.assertEqual(message.call_args.args[1], "Server update unavailable")
        self.assertFalse(window._updating)
        self.assertIn("unavailable", window.status.text().lower())
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_known_target_uses_exact_apply_confirmation(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        window.ip.setCurrentText("192.0.2.1")
        window._set_updating(True)
        window._update_target = "classic"
        release = gui.Release(
            "1.1.0",
            {"brzx.bin": object()},
        )
        def question(_parent, heading, detail="", **_kwargs):
            self.assertEqual(heading, "Apply server update?")
            self.assertIn("Apply update? (Check ZX/Next connection)", detail)
            return gui.QMessageBox.No

        with patch.object(gui, "update_message", side_effect=question) as confirm:
            window._on_update_checked(gui.UpdateCheck(True, "1.0", release))

        confirm.assert_called_once()
        self.assertFalse(window._updating)
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_up_to_date_server_can_install_latest_anyway(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        window.ip.setCurrentText("192.0.2.1")
        window._set_updating(True)
        window._update_target = "next"
        release = gui.Release("1.1.0", {"brzxn.bin": object()})

        with patch.object(
            gui,
            "update_message",
            side_effect=(gui.QMessageBox.Yes, gui.QMessageBox.No),
        ) as message:
            window._on_update_checked(gui.UpdateCheck(False, "1.1.0", release))

        self.assertEqual(message.call_count, 2)
        self.assertIn("Install it anyway?", message.call_args_list[0].args[2])
        self.assertIn(
            "Apply update? (Check ZX/Next connection)",
            message.call_args_list[1].args[2],
        )
        self.assertFalse(window._updating)
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_update_probe_uses_identity_or_explicit_legacy_bootstrap(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        window._set_updating(True)
        with (
            patch.object(window, "_start_release_check") as start_check,
            patch.object(window, "_choose_update_target") as choose,
        ):
            window._on_update_probe(
                ProbeResult(
                    ProbeStatus.READY,
                    "Ready",
                    target="next",
                    version="1.2.0",
                )
            )
        self.assertEqual(window._update_target, "next")
        start_check.assert_called_once_with("1.2.0")
        choose.assert_not_called()

        window._update_target = None
        with (
            patch.object(window, "_start_release_check") as start_check,
            patch.object(window, "_choose_update_target", return_value="classic"),
            patch.object(gui, "update_message") as info,
        ):
            window._on_update_probe(ProbeResult(ProbeStatus.READY, "Ready"))
        self.assertEqual(window._update_target, "classic")
        start_check.assert_called_once_with(None)
        self.assertEqual(info.call_args.args[1], "Legacy server detected")
        self.assertIn("cannot be determined", info.call_args.args[2])

        window._finish_update_state()
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_queue_mutation_handlers_are_inert_while_updating(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / "z.tap", root / "a.tap", root / "new.tap"]
            for path in paths:
                path.write_bytes(b"x")
            window._queue = [str(paths[0]), str(paths[1])]
            window._refresh_queue()
            window.table.selectRow(0)
            original = list(window._queue)
            window._set_updating(True)

            window.table.horizontalHeader().sectionClicked.emit(0)
            self.assertEqual(window._queue, original)
            self.assertIsNone(window._sort_column)

            window._add_paths([str(paths[2])])
            window._remove_selected()
            window._clear_queue()
            window._move(1)
            self.assertEqual(window._queue, original)

        window._set_updating(False)
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def test_close_is_deferred_without_cancelling_owned_update_worker(self) -> None:
        app = QApplication.instance() or QApplication([])
        window = gui.MainWindow()
        window.show()
        started = threading.Event()
        release_check = threading.Event()
        result = gui.UpdateCheck(False, gui.__version__, gui.Release("1.0", {}))

        def blocked_check(_version: str, **_kwargs):
            started.set()
            self.assertTrue(release_check.wait(2))
            return result

        with (
            patch.object(gui, "check_latest_release", side_effect=blocked_check),
            patch.object(gui, "update_message", return_value=gui.QMessageBox.No),
        ):
            window._set_updating(True)
            window._update_target = "classic"
            window._start_release_check("1.0")
            self.assertTrue(started.wait(1))
            thread = window._thread
            worker = window._worker
            self.assertIsInstance(worker, gui.UpdateWorker)
            self.assertFalse(hasattr(worker, "cancel"))

            with patch.object(window, "_cleanup_thread", return_value=False) as cleanup:
                self.assertFalse(window.close())
                cleanup.assert_called_once()

            self.assertFalse(window._closing)
            self.assertIs(window._thread, thread)
            self.assertIs(window._worker, worker)
            self.assertTrue(thread.isRunning())

            release_check.set()
            deadline = time.monotonic() + 2
            while window._updating and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)

        self.assertFalse(window._updating)
        self.assertIsNone(window._thread)
        self.assertIsNone(window._worker)
        self.assertIn("up to date", window.status.text())
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
