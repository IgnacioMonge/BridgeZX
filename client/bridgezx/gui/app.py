"""BridgeZX multiplatform desktop client — Qt (PySide6).

Modern dark UI for macOS, Windows, and Linux.
Same LAIN v2 engine as the CLI.
"""

from __future__ import annotations

import json
import socket
import sys
import threading
from itertools import groupby
from os.path import basename
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QModelIndex,
    QPropertyAnimation,
    Property,
    Qt,
    QThread,
    Signal,
    QObject,
    QRect,
    QRectF,
    QSize,
    QLocale,
    QSignalBlocker,
    QStandardPaths,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QPalette,
    QIcon,
    QPixmap,
    QPainter,
    QPaintEvent,
    QMouseEvent,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
)
from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .mosaic import CLASSIC_STRIP_SOURCE_RIGHT, paint_mosaic_banner

from .. import __version__
from .. import constants as C
from ..client_update import (
    CompletedUpdateCleanup,
    StagedClientUpdate,
    acknowledge_client_update,
    cleanup_completed_update,
    cleanup_failed_update,
    consume_client_update_error,
    discard_staged_client,
    is_packaged_client,
    launch_client_installer,
    reconcile_client_update_artifacts,
    stage_client_update,
)
from ..config import (
    load_config,
    remember_browse_dir,
    remember_ip,
    remember_receive_dir,
)
from ..transfer import (
    ProgressSnapshot,
    ProbeResult,
    ProbeStatus,
    ReceiveResult,
    TransferResult,
    build_remote_path_map,
    format_spectrum_size,
    group_by_remote_dir,
    materialize_remote_paths,
    natural_name_key,
    listen_for_files,
    probe,
    remote_dir_of,
    send_queue,
    validate_ip,
    wait_until_ready,
)
from ..transport import _request_socket_shutdown
from ..updates import (
    Release,
    UpdateError,
    UpdateNetworkError,
    UpdatePlan,
    apply_update,
    asset_for_target,
    fetch_latest_release,
    plan_updates,
    protocol_key,
    version_key,
)
from ..versions import WIRE_PROTOCOL


# --------------------------------------------------------------------------- theme
BG = "#0b0f14"
SURFACE = "#121a24"
SURFACE2 = "#1a2433"
BORDER = "#2a3648"
TEXT = "#eef2f7"
TEXT_DIM = "#8b9cb3"
ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
GREEN = "#22c55e"
RED = "#dc2626"
RED_HOVER = "#b91c1c"
YELLOW = "#eab308"
SCROLL_THUMB = "#64748b"
SCROLL_THUMB_HOVER = "#94a3b8"
PROGRESS_HEIGHT = 12
MONO_FONT = {"win32": "Consolas", "darwin": "Menlo"}.get(sys.platform, "monospace")


class CompactBusyProgressBar(QProgressBar):
    """Progress bar with a short, predictable indeterminate segment."""

    _BUSY_CYCLE_MS = 1400
    _BUSY_MAX_CHUNK = 96
    _BUSY_MIN_CHUNK = 48

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._busy_started = 0
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(33)
        self._busy_timer.timeout.connect(self._advance_busy)

    def _is_busy_mode(self) -> bool:
        return self.minimum() == 0 and self.maximum() == 0

    def _sync_busy_timer(self) -> None:
        if self._is_busy_mode() and self.isVisible():
            if not self._busy_timer.isActive():
                self._busy_timer.start()
        elif self._busy_timer.isActive():
            self._busy_timer.stop()

    def setRange(self, minimum: int, maximum: int) -> None:  # type: ignore[override]
        entering_busy = minimum == 0 and maximum == 0 and not self._is_busy_mode()
        super().setRange(minimum, maximum)
        if entering_busy:
            self._busy_started = 0
        self._sync_busy_timer()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._sync_busy_timer()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        if self._busy_timer.isActive():
            self._busy_timer.stop()
        super().hideEvent(event)

    def _busy_chunk_width(self) -> int:
        return min(
            self._BUSY_MAX_CHUNK,
            max(self._BUSY_MIN_CHUNK, self.width() // 12),
        )

    def _advance_busy(self) -> None:
        if self.isVisible() and self.minimum() == 0 and self.maximum() == 0:
            self._busy_started = (
                self._busy_started + self._busy_timer.interval()
            ) % self._BUSY_CYCLE_MS
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        if self.minimum() != 0 or self.maximum() != 0:
            super().paintEvent(event)
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bounds = QRectF(self.rect())
        radius = bounds.height() / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SURFACE2))
        painter.drawRoundedRect(bounds, radius, radius)

        chunk_width = self._busy_chunk_width()
        travel = bounds.width() + chunk_width
        phase = self._busy_started / self._BUSY_CYCLE_MS
        chunk_left = bounds.left() - chunk_width + phase * travel
        chunk = QRectF(chunk_left, bounds.top(), chunk_width, bounds.height())
        painter.setClipRect(bounds)
        painter.setBrush(QColor(YELLOW))
        painter.drawRoundedRect(chunk, radius, radius)
        painter.end()


class SafeDirectoryDialog(QFileDialog):
    """Multi-directory chooser where double-click navigates, never accepts."""

    def __init__(self, parent: QWidget, start_directory: Path) -> None:
        super().__init__(parent, "Add folders", str(start_directory))
        self.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        self.setOption(QFileDialog.Option.DontUseCustomDirectoryIcons, True)
        self.setOption(QFileDialog.Option.ShowDirsOnly, True)
        self.setFileMode(QFileDialog.FileMode.Directory)
        self.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        self.setViewMode(QFileDialog.ViewMode.List)
        self.setLabelText(QFileDialog.DialogLabel.Accept, "Add folders")
        self._directory_views: list[QAbstractItemView] = []
        for view in self.findChildren(QAbstractItemView):
            if callable(getattr(view.model(), "filePath", None)):
                self._directory_views.append(view)
                view.setSelectionMode(
                    QAbstractItemView.SelectionMode.ExtendedSelection
                )
                view.viewport().installEventFilter(self)

    def _open_directory_index(
        self, view: QAbstractItemView, index: QModelIndex
    ) -> bool:
        model = view.model()
        file_path = getattr(model, "filePath", None)
        if not callable(file_path) or not getattr(index, "isValid", lambda: False)():
            return False
        is_dir = getattr(model, "isDir", None)
        if callable(is_dir) and not is_dir(index):
            return False
        path = file_path(index)
        if not callable(is_dir) and not Path(path).is_dir():
            return False
        self.setDirectory(path)
        return True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if event.type() == QEvent.Type.MouseButtonDblClick:
            for view in self._directory_views:
                if watched is view.viewport() and isinstance(event, QMouseEvent):
                    index = view.indexAt(event.position().toPoint())
                    if self._open_directory_index(view, index):
                        event.accept()
                        return True
        return super().eventFilter(watched, event)


# Windows 10 20H1+ / 11 DWM caption attributes (winuser/dwmapi).
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_BORDER_COLOR = 34
_DWMWA_CAPTION_COLOR = 35
_DWMWA_TEXT_COLOR = 36


def _colorref(hex_color: str) -> int:
    """Pack #RRGGBB into a Win32 COLORREF (0x00BBGGRR)."""
    digits = hex_color.removeprefix("#")
    red = int(digits[0:2], 16)
    green = int(digits[2:4], 16)
    blue = int(digits[4:6], 16)
    return red | (green << 8) | (blue << 16)


def _dwm_set_window_attribute(hwnd: int, attribute: int, value: int) -> bool:
    """Set one DWM window attribute. False if the OS rejects it."""
    try:
        import ctypes

        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.HRESULT
        data = ctypes.c_uint32(value)
        result = dwmapi.DwmSetWindowAttribute(
            hwnd,
            attribute,
            ctypes.byref(data),
            ctypes.sizeof(data),
        )
    except (AttributeError, OSError, ValueError, TypeError):
        return False
    return result == 0


def _apply_windows_dark_title_bar(hwnd: int) -> None:
    # Prefer the current immersive-dark attribute; fall back to the 19
    # value used before Windows 10 20H1. Caption/text/border colours
    # exist only on Windows 11 and are ignored elsewhere.
    if not _dwm_set_window_attribute(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, 1):
        _dwm_set_window_attribute(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, 1)
    _dwm_set_window_attribute(hwnd, _DWMWA_CAPTION_COLOR, _colorref(BG))
    _dwm_set_window_attribute(hwnd, _DWMWA_TEXT_COLOR, _colorref(TEXT))
    _dwm_set_window_attribute(hwnd, _DWMWA_BORDER_COLOR, _colorref(BG))


def _x11_set_gtk_theme_variant(xid: int) -> bool:
    """Ask GTK-aware window managers for a dark frame via X11."""
    try:
        import ctypes

        xlib = ctypes.cdll.LoadLibrary("libX11.so.6")
    except OSError:
        return False
    xlib.XOpenDisplay.restype = ctypes.c_void_p
    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XFlush.argtypes = [ctypes.c_void_p]
    xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xlib.XInternAtom.restype = ctypes.c_ulong
    xlib.XInternAtom.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    xlib.XChangeProperty.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    display = xlib.XOpenDisplay(None)
    if not display:
        return False
    try:
        variant = xlib.XInternAtom(display, b"_GTK_THEME_VARIANT", 0)
        utf8 = xlib.XInternAtom(display, b"UTF8_STRING", 0)
        xlib.XChangeProperty(
            display,
            xid,
            variant,
            utf8,
            8,
            0,
            b"dark",
            4,
        )
        xlib.XFlush(display)
    except OSError:
        return False
    finally:
        xlib.XCloseDisplay(display)
    return True


def _apply_linux_dark_title_bar(xid: int) -> None:
    app = QApplication.instance()
    if app is None or app.platformName() != "xcb":
        return
    _x11_set_gtk_theme_variant(xid)


def apply_dark_title_bar(widget: QWidget) -> None:
    """Paint native window chrome dark to match the Fusion palette.

    macOS already follows QStyleHints.colorScheme. Windows needs DWM
    immersive dark mode (and Win11 caption colours). Linux window
    managers that honour `_GTK_THEME_VARIANT` can follow; Wayland
    server-side decorations stay compositor-owned.
    """
    if widget is None or not widget.isWindow():
        return
    try:
        handle = int(widget.winId())
    except RuntimeError:
        return
    if handle == 0:
        return
    if sys.platform == "win32":
        _apply_windows_dark_title_bar(handle)
    elif sys.platform.startswith("linux"):
        _apply_linux_dark_title_bar(handle)


class _DarkTitleBarFilter(QObject):
    """Re-apply dark chrome when a top-level window gets a native handle."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if event.type() in (QEvent.Type.Show, QEvent.Type.WinIdChange):
            if isinstance(watched, QWidget) and watched.isWindow():
                apply_dark_title_bar(watched)
        return False


def _install_dark_title_bars(app: QApplication) -> None:
    if sys.platform == "darwin":
        return
    if any(isinstance(child, _DarkTitleBarFilter) for child in app.children()):
        return
    app.installEventFilter(_DarkTitleBarFilter(app))


def apply_dark_palette(app: QApplication) -> None:
    style_hints = app.styleHints()
    if hasattr(style_hints, "setColorScheme"):
        style_hints.setColorScheme(Qt.ColorScheme.Dark)
    pal = QPalette()
    bg = QColor(BG)
    surface = QColor(SURFACE)
    text = QColor(TEXT)
    dim = QColor(TEXT_DIM)
    accent = QColor(ACCENT)
    pal.setColor(QPalette.Window, bg)
    pal.setColor(QPalette.WindowText, text)
    pal.setColor(QPalette.Base, QColor(SURFACE2))
    pal.setColor(QPalette.AlternateBase, surface)
    pal.setColor(QPalette.Text, text)
    pal.setColor(QPalette.Button, surface)
    pal.setColor(QPalette.ButtonText, text)
    pal.setColor(QPalette.Highlight, accent)
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, surface)
    pal.setColor(QPalette.ToolTipText, text)
    pal.setColor(QPalette.PlaceholderText, dim)
    app.setPalette(pal)
    app.setStyle("Fusion")
    _install_dark_title_bars(app)


def _fmt_bytes(n: int) -> str:
    locale = QLocale()
    if n < 1024:
        return f"{locale.toString(n)} B"
    if n < 1024 * 1024:
        return f"{locale.toString(n / 1024, 'f', 1)} KB"
    if n < 1024 * 1024 * 1024:
        return f"{locale.toString(n / (1024 * 1024), 'f', 2)} MB"
    return f"{locale.toString(n / (1024 * 1024 * 1024), 'f', 2)} GB"


def _fmt_speed(kbs: float, rx_display: str | None = None) -> str:
    if rx_display is not None:
        return f"{rx_display} KB/s"
    if kbs < 0:
        return "-- KB/s"
    if 0.0 < kbs < 0.1:
        return "<0.1 KB/s"
    return f"{QLocale().toString(kbs, 'f', 1)} KB/s"


def _fmt_eta(seconds: float) -> str:
    if seconds < 0 or seconds > 99 * 3600:
        return "--:--"
    s = int(seconds + 0.5)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _progress_style(color: str) -> str:
    return f"""
        QProgressBar {{
            background: {SURFACE2}; border: none; border-radius: 6px;
        }}
        QProgressBar::chunk {{
            background: {color}; border-radius: 6px;
        }}
    """


def _status_style(*, active: bool = False) -> str:
    color = TEXT if active else TEXT_DIM
    weight = "font-weight: 600;" if active else ""
    return (
        f"color: {color}; {weight} background: transparent; "
        "border: none; padding: 0;"
    )


# --------------------------------------------------------------------------- workers
class ProbeWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        ip: str,
        *,
        wait_ready: bool = False,
        required_capabilities: frozenset[str] = frozenset({"q3"}),
    ) -> None:
        super().__init__()
        self.ip = ip
        self.wait_ready = wait_ready
        self.required_capabilities = required_capabilities
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            if self._cancel:
                self.cancelled.emit()
                return
            kwargs = {"cancel": lambda: self._cancel}
            if self.required_capabilities != frozenset({"q3"}):
                kwargs["required_capabilities"] = self.required_capabilities
            if self.wait_ready:
                result = wait_until_ready(self.ip, **kwargs)
            else:
                result = probe(self.ip, **kwargs)
            if not self._cancel:
                self.finished.emit(result)
            else:
                self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            if not self._cancel:
                self.failed.emit(str(exc))
            else:
                self.cancelled.emit()


class ImportWorker(QObject):
    """Plan one potentially slow folder import away from the Qt GUI thread."""

    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, paths: list[str], existing: tuple[tuple[str, str], ...]) -> None:
        super().__init__()
        self.paths = paths
        self.existing = existing
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        skipped: list[str] = []
        sizes: dict[str, int] = {}
        try:
            planned = build_remote_path_map(
                self.paths,
                skipped=skipped,
                captured_sizes=sizes,
                existing=self.existing,
                cancel=lambda: self._cancel,
            )
            if not self._cancel:
                self.finished.emit((planned, skipped, sizes))
            else:
                self.cancelled.emit()
        except InterruptedError:
            self.cancelled.emit()
            return
        except Exception as exc:  # noqa: BLE001
            if not self._cancel:
                self.failed.emit(str(exc))
            else:
                self.cancelled.emit()


class TransferWorker(QObject):
    progress_info = Signal(object)
    finished = Signal(object)
    completed_with_errors = Signal(object)
    uncertain = Signal(object)
    queue_invalid = Signal(str)
    failed = Signal(str)
    cancelled = Signal(str)

    def __init__(
        self,
        ip: str,
        paths: list[str],
        remote_names: list[str] | None = None,
        target: str | None = None,
        long_names: bool = False,
    ) -> None:
        super().__init__()
        self.ip = ip
        self.paths = paths
        self.remote_names = remote_names
        self.target = target
        self.long_names = long_names
        self._cancel = False
        self._active_sock: list = []

    def cancel(self) -> None:
        # Cancellation is requested by the GUI thread.  The worker owns the
        # socket and closes it in send_queue's worker-thread cleanup path.
        self._cancel = True
        for sock in list(self._active_sock):
            _request_socket_shutdown(sock)

    def run(self) -> None:
        try:
            result = send_queue(
                self.ip,
                self.paths,
                remote_names=self.remote_names,
                target=self.target,
                long_names=self.long_names,
                progress_info=self.progress_info.emit,
                cancel=lambda: self._cancel,
                active_sock=self._active_sock,
            )
            if result.queue_invalid:
                self.queue_invalid.emit(result.message)
            elif result.outcome_unknown:
                if self._cancel:
                    self.cancelled.emit("Transfer cancelled")
                else:
                    self.uncertain.emit(result)
            elif result.completed_with_errors:
                self.completed_with_errors.emit(result)
            elif result.ok:
                self.finished.emit(result)
            else:
                self.failed.emit(result.message)
        except InterruptedError as exc:
            self.cancelled.emit(str(exc) or "Cancelled")
        except Exception as exc:  # noqa: BLE001
            if self._cancel:
                self.cancelled.emit("Cancelled")
            else:
                self.failed.emit(str(exc))


class ReceiveWorker(QObject):
    destination_ready = Signal(object)
    destination_failed = Signal(str)
    ready = Signal(str, int)
    progress_info = Signal(object)
    received = Signal(object)
    failed = Signal(str)
    stopped = Signal(str)

    def __init__(self, output_dir: Path, port: int, *, remembered: bool = False) -> None:
        super().__init__()
        self.output_dir = output_dir
        self.remembered = remembered
        self.port = port
        self._cancel = False
        self._active_sock: list = []

    def cancel(self) -> None:
        self._cancel = True
        for sock in list(self._active_sock):
            _request_socket_shutdown(sock)
            # Windows shutdown() does not wake a recv/accept waiting on a
            # socket timeout; close() does, and the worker's close is idempotent.
            if sys.platform == "win32":
                try:
                    sock.close()
                except OSError:
                    pass

    def _prepare_destination(self) -> Path | None:
        directory = self.output_dir
        if self.remembered and not self._cancel:
            try:
                candidate = directory.expanduser()
                if candidate.is_dir():
                    return candidate
            except (OSError, RuntimeError, ValueError):
                pass  # An inaccessible saved location falls back to Downloads.
            directory = _default_receive_directory()

        if self._cancel:
            raise InterruptedError("Receiver stopped")
        if directory is None:
            self.destination_failed.emit(
                "No Downloads folder is available. Choose a destination folder."
            )
            return None
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError) as exc:
            self.destination_failed.emit(f"Cannot create destination folder {directory}: {exc}")
            return None
        return directory

    def run(self) -> None:
        try:
            directory = self._prepare_destination()
            if directory is None:
                return
            if self._cancel:
                raise InterruptedError("Receiver stopped")
            self.destination_ready.emit(directory)
            listen_for_files(
                directory,
                port=self.port,
                on_ready=self.ready.emit,
                on_result=self.received.emit,
                progress_info=self.progress_info.emit,
                cancel=lambda: self._cancel,
                active_sock=self._active_sock,
            )
        except InterruptedError as exc:
            self.stopped.emit(str(exc) or "Receiver stopped")
        except Exception as exc:  # noqa: BLE001
            if self._cancel:
                self.stopped.emit("Receiver stopped")
            else:
                self.failed.emit(str(exc))


class UpdateWorker(QObject):
    progress = Signal(str)
    download_progress = Signal(int, int)
    checked = Signal(object)
    finished = Signal(object)
    failed = Signal(str, str)
    cancelled = Signal(str)

    def __init__(
        self,
        *,
        ip: str = "",
        release: Release | None = None,
        target: str = "",
    ) -> None:
        super().__init__()
        self.ip = ip
        self.release = release
        self.target = target
        self._cancel = False
        self._active_sock: list = []

    def cancel(self) -> None:
        # Request socket shutdown from the GUI thread; only the worker thread
        # owns final socket close while apply_update is using it.
        self._cancel = True
        for sock in list(self._active_sock):
            _request_socket_shutdown(sock)

    def run(self) -> None:
        try:
            if self.release is None:
                release = fetch_latest_release()
                if self._cancel:
                    self.cancelled.emit("Update cancelled")
                else:
                    self.checked.emit(release)
                return
            result = apply_update(
                self.ip,
                self.release,
                self.target,
                progress=self.progress.emit,
                download_progress=self.download_progress.emit,
                cancel=lambda: self._cancel,
                active_sock=self._active_sock,
            )
            self.finished.emit(result)
        except InterruptedError as exc:
            self.cancelled.emit(str(exc) or "Update cancelled")
        except UpdateNetworkError as exc:
            self.failed.emit("network", str(exc))
        except UpdateError as exc:
            self.failed.emit("unavailable", str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit("error", str(exc))


class ClientUpdateWorker(QObject):
    progress = Signal(str)
    download_progress = Signal(int, int)
    finished = Signal(object)
    failed = Signal(str, str)
    cancelled = Signal(str)

    def __init__(self, release: Release) -> None:
        super().__init__()
        self.release = release
        self.staged: StagedClientUpdate | None = None
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            self.staged = stage_client_update(
                self.release,
                progress=self.progress.emit,
                download_progress=self.download_progress.emit,
                cancel=lambda: self._cancel,
            )
            if self._cancel:
                discard_staged_client(self.staged)
                self.staged = None
                self.cancelled.emit("Update cancelled")
            else:
                self.finished.emit(self.staged)
        except InterruptedError as exc:
            self.cancelled.emit(str(exc) or "Update cancelled")
        except UpdateNetworkError as exc:
            self.failed.emit("network", str(exc))
        except UpdateError as exc:
            self.failed.emit("unavailable", str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit("error", str(exc))


class ClientInstallerWorker(QObject):
    accepted = Signal()
    failed = Signal(str)

    def __init__(self, staged: StagedClientUpdate) -> None:
        super().__init__()
        self.staged = staged

    def run(self) -> None:
        try:
            launch_client_installer(self.staged)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        else:
            self.accepted.emit()


# --------------------------------------------------------------------------- UI helpers
def card(parent: QWidget) -> QFrame:
    f = QFrame(parent)
    f.setObjectName("card")
    f.setStyleSheet(
        f"#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}"
    )
    return f


def _filled_button_style(bg: str, hover: str) -> str:
    return f"""
        QPushButton {{
            background: {bg}; color: white; border: none; border-radius: 8px;
            padding: 10px 18px; font-weight: 600;
        }}
        QPushButton:hover {{ background: {hover}; }}
        QPushButton:disabled {{ background: {BORDER}; color: {TEXT_DIM}; }}
        """


def btn(text: str, primary: bool = False, danger: bool = False) -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setStyleSheet(_filled_button_style(ACCENT, ACCENT_HOVER))
    elif danger:
        b.setStyleSheet(_filled_button_style(RED, RED_HOVER))
    else:
        b.setStyleSheet(
            f"""
            QPushButton {{
                background: {SURFACE2}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 8px; padding: 8px 14px;
            }}
            QPushButton:hover {{ background: {BORDER}; }}
            QPushButton:disabled {{ color: {TEXT_DIM}; }}
            """
        )
    return b


def _direct_child_dir(remote: str, parent: str) -> str | None:
    """Return the immediate child directory of *parent* containing *remote*."""
    file_dir = remote_dir_of(remote)
    if parent:
        prefix = f"{parent}/"
        if not file_dir.startswith(prefix):
            return None
        remainder = file_dir[len(prefix) :]
    else:
        if not file_dir:
            return None
        remainder = file_dir
    child = remainder.split("/", 1)[0]
    return f"{parent}/{child}" if parent else child


def _move_queue_selection(
    queue: list[tuple[str, str]], selection: str, delta: int
) -> bool:
    """Move one leaf inside its directory or one whole directory subtree."""
    if delta not in (-1, 1):
        return False

    if not selection.startswith("dir:"):
        index = next(
            (i for i, (local, _remote) in enumerate(queue) if local == selection),
            None,
        )
        if index is None:
            return False
        target = index + delta
        if target < 0 or target >= len(queue):
            return False
        if remote_dir_of(queue[index][1]) != remote_dir_of(queue[target][1]):
            return False
        queue[index], queue[target] = queue[target], queue[index]
        return True

    directory = selection[4:]
    indices = [
        i for i, (_local, remote) in enumerate(queue) if remote.startswith(f"{directory}/")
    ]
    if not indices:
        return False
    start = indices[0]
    end = indices[-1] + 1
    if indices != list(range(start, end)):
        return False

    parent = remote_dir_of(directory)
    adjacent = start - 1 if delta < 0 else end
    if adjacent < 0 or adjacent >= len(queue):
        return False
    sibling = _direct_child_dir(queue[adjacent][1], parent)
    if sibling is None or sibling == directory:
        return False

    if delta < 0:
        sibling_start = adjacent
        while sibling_start > 0:
            previous = _direct_child_dir(queue[sibling_start - 1][1], parent)
            if previous != sibling:
                break
            sibling_start -= 1
        previous_block = queue[sibling_start:start]
        selected_block = queue[start:end]
        queue[sibling_start:end] = selected_block + previous_block
    else:
        sibling_end = adjacent + 1
        while sibling_end < len(queue):
            following = _direct_child_dir(queue[sibling_end][1], parent)
            if following != sibling:
                break
            sibling_end += 1
        selected_block = queue[start:end]
        next_block = queue[end:sibling_end]
        queue[start:sibling_end] = next_block + selected_block
    return True


def update_message(
    parent: QWidget,
    heading: str,
    detail: str = "",
    *,
    title: str = "BridgeZX Update",
    details: str = "",
    icon: QMessageBox.Icon | None = None,
    buttons: QMessageBox.StandardButton = QMessageBox.Ok,
    default: QMessageBox.StandardButton = QMessageBox.Ok,
) -> int:
    """Show a consistently readable update dialog on every desktop."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    if icon is None:
        app_icon = _app_icon()
        if app_icon.isNull():
            box.setIcon(QMessageBox.Information)
        else:
            box.setIconPixmap(app_icon.pixmap(QSize(48, 48)))
    else:
        box.setIcon(icon)
    box.setText(heading)
    if detail:
        box.setInformativeText(detail)
    if details:
        box.setDetailedText(details)
    box.setStandardButtons(buttons)
    box.setDefaultButton(default)
    box.setStyleSheet(
        "QLabel#qt_msgbox_label, QLabel#qt_msgbox_informativelabel {"
        "  min-width: 380px; qproperty-alignment: AlignLeft;"
        "}"
        "QPushButton { min-width: 110px; padding: 6px 16px; }"
    )
    return box.exec()


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return singular if count == 1 else (plural or f"{singular}s")


def _app_icon() -> QIcon:
    base = Path(__file__).resolve().parent / "resources"
    for name in ("app_icon.ico", "app_icon.png", "logo.png"):
        p = base / name
        if p.is_file():
            return QIcon(str(p))
    return QIcon()


def _resource(name: str) -> Path | None:
    p = Path(__file__).resolve().parent / "resources" / name
    return p if p.is_file() else None


def _build_date() -> str:
    info = _resource("build_info.json")
    if info is None:
        return ""
    try:
        data = json.loads(info.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    built_at = str(data.get("built_at") or "").strip()
    commit = str(data.get("commit") or "").strip()
    return " · ".join(part for part in (built_at, commit) if part)


class MosaicHeader(QWidget):
    """Full-width Spectrum mosaic banner that opens the About dialog."""

    clicked = Signal()
    _HARDWARE_ASSETS = {
        "classic": "banner_classic.png",
        "next": "banner_next.png",
    }
    _TARGET_NAMES = {
        "classic": "BridgeZX — ZX Spectrum",
        "next": "BridgeZX — ZX Spectrum Next",
    }

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        height: int = 70,
        title: str = "BridgeZX",
        subtitle: str | None = None,
        title_pt: int = 30 if sys.platform == "darwin" else 28,
        subtitle_pt: int = 12 if sys.platform == "darwin" else 9,
        clickable: bool = True,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._subtitle = subtitle
        self._title_pt = title_pt
        self._subtitle_pt = subtitle_pt
        self._clickable = clickable
        self._target: str | None = None
        self._visible_target: str | None = None
        self._pending_target: str | None = None
        self._hardware_opacity = 0.0
        self._logo = QPixmap()
        logo_path = _resource("banner_logo.png")
        if logo_path is not None:
            self._logo = QPixmap(str(logo_path))
        self._hardware: dict[str, QPixmap] = {}
        for key, name in self._HARDWARE_ASSETS.items():
            path = _resource(name)
            if path is None:
                continue
            pix = QPixmap(str(path))
            if not pix.isNull():
                self._hardware[key] = pix
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName(title)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("About BridgeZX (F1)")
        self._fade = QPropertyAnimation(self, b"hardwareOpacity", self)
        self._fade.setDuration(280)
        self._fade.finished.connect(self._on_hardware_fade_finished)

    def target(self) -> str | None:
        return self._target

    def _get_hardware_opacity(self) -> float:
        return self._hardware_opacity

    def _set_hardware_opacity(self, value: float) -> None:
        self._hardware_opacity = max(0.0, min(1.0, float(value)))
        self.update()

    hardwareOpacity = Property(float, _get_hardware_opacity, _set_hardware_opacity)

    def set_target(self, target: str | None) -> None:
        wanted = target if target in self._hardware else None
        if wanted == self._target:
            return
        self._target = wanted
        self._pending_target = wanted
        self.setAccessibleName(self._TARGET_NAMES.get(wanted, self._title))
        self._run_hardware_fade()

    def _run_hardware_fade(self) -> None:
        dest = self._pending_target
        showing = self._visible_target
        opacity = self._hardware_opacity
        self._fade.stop()
        if dest == showing:
            end = 1.0 if dest is not None else 0.0
            if abs(opacity - end) < 0.02:
                self._hardware_opacity = end
                self.update()
                return
            self._fade.setEasingCurve(
                QEasingCurve.Type.OutCubic if end > opacity else QEasingCurve.Type.InCubic
            )
            self._fade.setStartValue(opacity)
            self._fade.setEndValue(end)
            self._fade.start()
            return
        if showing is not None and opacity > 0.02:
            self._fade.setEasingCurve(QEasingCurve.Type.InCubic)
            self._fade.setStartValue(opacity)
            self._fade.setEndValue(0.0)
            self._fade.start()
            return
        self._visible_target = dest
        self._hardware_opacity = 0.0
        if dest is None:
            self.update()
            return
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

    def _on_hardware_fade_finished(self) -> None:
        if self._pending_target == self._visible_target:
            return
        if self._hardware_opacity > 0.02:
            return
        self._visible_target = self._pending_target
        self._hardware_opacity = 0.0
        if self._pending_target is None:
            self.update()
            return
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        del event
        tall = self.height() >= 70
        darwin = sys.platform == "darwin"
        if tall:
            title_x, title_y = 18, (6 if darwin else 0)
            subtitle_x, subtitle_y = 22, (44 if darwin else 50)
        else:
            title_x, title_y = 12, 10
            subtitle_x, subtitle_y = 22, 36
        use_logo = not self._logo.isNull()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        hardware = (
            self._hardware.get(self._visible_target)
            if self._visible_target
            else None
        )
        paint_mosaic_banner(
            painter,
            self.rect(),
            title="" if use_logo else self._title,
            subtitle=(
                None
                if use_logo
                else (
                    " ".join(self._subtitle.splitlines())
                    if self._subtitle
                    else None
                )
            ),
            title_pt=self._title_pt,
            subtitle_pt=self._subtitle_pt,
            title_x=title_x,
            title_y=title_y,
            subtitle_x=subtitle_x,
            subtitle_y=subtitle_y,
            border_color=QColor(BORDER),
            hardware=hardware,
            device_pixel_ratio=self.devicePixelRatioF(),
            hardware_opacity=self._hardware_opacity,
            hardware_source_right=(
                CLASSIC_STRIP_SOURCE_RIGHT
                if self._visible_target == "classic"
                else 1.0
            ),
        )
        if use_logo:
            pad_x, pad_y = (16, 4) if tall else (10, 3)
            logo_h = max(20, self.height() - pad_y * 2)
            logo_w = max(
                1, int(self._logo.width() * logo_h / max(1, self._logo.height()))
            )
            logo_y = (self.height() - logo_h) // 2
            painter.drawPixmap(QRect(pad_x, logo_y, logo_w, logo_h), self._logo)
            lines = (
                [line for line in self._subtitle.splitlines() if line]
                if self._subtitle
                else []
            )
            if lines:
                font = painter.font()
                if sys.platform == "win32":
                    font.setFamilies(
                        [
                            "Segoe UI Variable Text",
                            "Segoe UI",
                            "Helvetica Neue",
                            "Arial",
                        ]
                    )
                else:
                    font.setFamilies(
                        ["Segoe UI", "Helvetica Neue", "Arial", "sans-serif"]
                    )
                font.setBold(False)
                font.setPointSize(9 if tall else 8)
                painter.setFont(font)
                painter.setPen(QColor(80, 228, 255))
                metrics = painter.fontMetrics()
                line_step = max(metrics.ascent() - 1, 10)
                block_h = (
                    metrics.ascent()
                    + metrics.descent()
                    + line_step * (len(lines) - 1)
                )
                text_x = pad_x + logo_w + 14
                text_y = (self.height() - block_h) // 2 + metrics.ascent()
                for index, line in enumerate(lines):
                    painter.drawText(text_x, text_y + index * line_step, line)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._clickable:
            self.clicked.emit()
        super().mousePressEvent(event)


# --------------------------------------------------------------------------- About
class AboutDialog(QDialog):
    """About dialog with the current BridgeZX logo."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About BridgeZX")
        self.setModal(True)
        self.setFixedSize(320, 350)
        icon = _app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)

        self._bg = QPixmap()
        bg_path = _resource("logo.png")
        if bg_path:
            self._bg = QPixmap(str(bg_path))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Logo fills the remaining space above the footer.
        self._art = QWidget()
        self._art.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(self._art, 1)

        footer = QFrame()
        footer.setObjectName("aboutFooter")
        footer.setStyleSheet(
            """
            #aboutFooter {
                background: #0a0c12;
                border-top: 1px solid #1e3a4a;
            }
            """
        )
        fl = QVBoxLayout(footer)
        fl.setContentsMargins(20, 14, 20, 14)
        fl.setSpacing(4)

        def _lab(html: str, *, dim: bool = False, bold: bool = False) -> QLabel:
            lab = QLabel(html)
            lab.setAlignment(Qt.AlignHCenter)
            lab.setWordWrap(True)
            lab.setOpenExternalLinks(True)
            lab.setTextFormat(Qt.RichText)
            color = "#eef2f7" if not dim else "#8b9cb3"
            weight = "600" if bold else "400"
            lab.setStyleSheet(
                f"color: {color}; background: transparent; font-weight: {weight};"
            )
            return lab

        fl.addWidget(_lab(f"Version {__version__}", bold=True))
        build_date = _build_date()
        if build_date:
            fl.addWidget(_lab(f"Build {build_date}", dim=True))
        fl.addWidget(
            _lab(
                "Based on LAIN by Alex Nihirash · "
                '<a href="https://github.com/nihirash/Lain" '
                'style="color:#3dd6f5;text-decoration:none;">Lain</a>',
                dim=True,
            )
        )
        fl.addWidget(
            _lab(
                "(C) 2025-2026 M. Ignacio Monge Garcia · "
                '<a href="https://github.com/IgnacioMonge/BridgeZX" '
                'style="color:#3dd6f5;text-decoration:none;">GitHub</a>',
                dim=True,
            )
        )

        fl.addSpacing(10)
        box = QDialogButtonBox(QDialogButtonBox.Ok)
        box.setCenterButtons(True)
        box.setStyleSheet(
            f"""
            QPushButton {{
                background: {ACCENT}; color: white; border: none;
                border-radius: 8px; padding: 8px 28px; min-width: 88px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {ACCENT_HOVER}; }}
            """
        )
        box.accepted.connect(self.accept)
        self.btn_check_updates = btn("Check Updates")
        self.btn_check_updates.setEnabled(
            isinstance(parent, MainWindow)
            and not (
                parent._updating
                or parent._busy
                or parent._probing
                or parent._recovering
                or parent._thread is not None
            )
        )
        self.btn_check_updates.clicked.connect(self._trigger_update)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.btn_check_updates)
        buttons.addWidget(box)
        buttons.addStretch(1)
        fl.addLayout(buttons)

        root.addWidget(footer)

    def _trigger_update(self) -> None:
        parent = self.parentWidget()
        if isinstance(parent, MainWindow) and parent._start_update_check():
            self.accept()

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), QColor("#0a0c12"))
        if not self._bg.isNull() and hasattr(self, "_art"):
            ar = self._art.geometry()
            scaled = self._bg.scaled(
                ar.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            x = ar.x() + (ar.width() - scaled.width()) // 2
            y = ar.y() + (ar.height() - scaled.height()) // 2
            p.setClipRect(ar)
            p.drawPixmap(x, y, scaled)
            p.setClipping(False)
        p.end()
        super().paintEvent(event)


class DropTable(QTreeWidget):
    """Queue tree that accepts file/folder drops and shows hierarchy."""

    paths_dropped = Signal(list)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # External OS file drops only — not internal item reordering.
        self.setDragEnabled(False)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setRootIsDecorated(True)
        self.setExpandsOnDoubleClick(True)
        self.setAnimated(True)

    def _urls_ok(self, event: QDragEnterEvent | QDropEvent) -> bool:
        md = event.mimeData()
        return bool(md and md.hasUrls())

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if self._urls_ok(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # type: ignore[override]
        if self._urls_ok(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        paths: list[str] = []
        md = event.mimeData()
        if md is not None:
            for url in md.urls():
                if url.isLocalFile():
                    local = url.toLocalFile()
                    if local:
                        paths.append(local)
        if paths:
            self.paths_dropped.emit(paths)
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()


def _receive_addresses(peer_ip: str) -> list[str]:
    """Prefer the local IPv4 route to the ZX, otherwise list active addresses."""
    active = QNetworkInterface.InterfaceFlag.IsUp | QNetworkInterface.InterfaceFlag.IsRunning
    addresses = {
        entry.ip().toString()
        for interface in QNetworkInterface.allInterfaces()
        if interface.flags() & active == active
        for entry in interface.addressEntries()
        if entry.ip().protocol() == QAbstractSocket.NetworkLayerProtocol.IPv4Protocol
        and not entry.ip().isLoopback()
        and entry.ip().toIPv4Address() != 0
    }
    if validate_ip(peer_ip):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect((peer_ip, C.LAIN_PORT))  # routing lookup; no data sent
                address = route.getsockname()[0]
            if address in addresses:
                return [address]
        except OSError:
            pass
    return sorted(addresses)


def _default_receive_directory() -> Path | None:
    """Return the platform Downloads folder used for first-time reception."""
    downloads = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DownloadLocation
    ).strip()
    return Path(downloads) / "BridgeZX" if downloads else None


# --------------------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, *, receive_port: int = C.LAIN_PORT) -> None:
        super().__init__()
        self.setWindowTitle(f"BridgeZX {__version__}")
        self.resize(920, 680)
        self.setMinimumSize(800, 560)
        self.action_about = QAction("About BridgeZX", self)
        self.action_about.setShortcut("F1")
        self.action_about.triggered.connect(self._about)
        self.addAction(self.action_about)
        if sys.platform == "darwin":
            help_menu = self.menuBar().addMenu("&Help")
            self.action_about.setMenuRole(QAction.MenuRole.AboutRole)
            help_menu.addAction(self.action_about)

        # (local absolute path, precomputed byte-preserving remote path)
        self._queue: list[tuple[str, str]] = []
        self._tree_items: dict[str, QTreeWidgetItem] = {}
        self._tree_dirs: dict[str, QTreeWidgetItem] = {}
        self._file_sizes: dict[str, int] = {}
        self._file_status: dict[
            str, str
        ] = {}  # local path -> pending|sending|ok|error|cancelled|unknown
        self._thread: QThread | None = None
        self._worker: QObject | None = None
        self._xfer_worker: TransferWorker | None = None
        self._closing = False
        self._confirming_close = False
        self._importing = False
        self._pending_import_paths: list[str] = []
        self._probing = False
        self._probe_manual = False
        self._recovering = False
        self._recovery_outcome = ""
        self._updating = False
        self._update_target: str | None = None
        self._update_release: Release | None = None
        self._update_plan: UpdatePlan | None = None
        self._staged_client: StagedClientUpdate | None = None
        self._update_client_manual = False
        self._update_force_server = False
        self._update_progress_active = False
        self._pending_update_action = ""
        self._pending_update_ip = ""
        self._loader_receipt: str | None = None
        self._update_server_state = "none"
        self._close_after_update = False
        self._completed_update_cleanups: list[CompletedUpdateCleanup] = []
        self._server_target_value: str | None = None
        self._legacy_flow = False
        self._server_long_names = False
        self._send_locked = True
        self._busy = False
        self._send_mode = True
        self._receive_mode = False
        self._receive_port = receive_port
        self._receive_address_list: list[str] = []
        self._bound_port: int | None = None
        self._output_dir: Path | None = None
        self._remembered_receive_dir = False
        self._close_after_receive = False
        self._receive_stopping = False
        self._received_files: list[QTreeWidgetItem] = []
        self._receive_item: QTreeWidgetItem | None = None
        self._receive_batch_items: list[QTreeWidgetItem] = []
        self._receive_batch_active = False
        self._receive_batch_bytes_total = 0
        self._receive_batch_bytes_received = 0
        self._receive_batch_confirmed = 0
        self._receive_last_ok = False  # the next transfer replaces a successful list
        self._received_count = 0
        self._received_bytes = 0
        self._last_scrolled_row = -1
        self._transfer_has_file_activity = False
        self._sort_column: int | None = None
        self._sort_order = Qt.SortOrder.AscendingOrder
        style = self.style()
        self._file_item_icon = style.standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self._dir_item_icon = style.standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        self._dim_item_color = QColor(TEXT_DIM)

        root = QWidget()
        self.setCentralWidget(root)
        root.setStyleSheet(f"background: {BG}; color: {TEXT};")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.banner = MosaicHeader(root)
        self.banner.clicked.connect(self._about)
        layout.addWidget(self.banner)

        # Body content (padded)
        body = QWidget()
        body.setStyleSheet(f"background: {BG}; color: {TEXT};")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(12, 10, 12, 12)
        body_lay.setSpacing(8)
        layout.addWidget(body, 1)
        layout = body_lay  # remaining UI attaches to body

        # Connection card
        conn = card(root)
        cl = QHBoxLayout(conn)
        cl.setContentsMargins(12, 7, 12, 7)
        cl.setSpacing(8)

        lab = QLabel("Transfer")
        lab.setStyleSheet(f"font-weight: 600; color: {TEXT}; background: transparent;")
        cl.addWidget(lab)
        self.direction = QComboBox()
        self.direction.addItems(["Send to Spectrum", "Receive from Spectrum"])
        self.direction.setAccessibleName("Transfer direction")
        self.direction.setStyleSheet(
            f"QComboBox {{ background: {SURFACE2}; color: {TEXT}; "
            f"border: 1px solid {BORDER}; border-radius: 8px; padding: 6px; }}"
            f"QComboBox QAbstractItemView {{ background: {SURFACE2}; color: {TEXT}; "
            f"selection-background-color: {ACCENT}; }}"
        )
        self.direction.currentIndexChanged.connect(self._on_direction_changed)
        cl.addWidget(self.direction)
        self.ip_label = QLabel("Spectrum IP")
        self.ip_label.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        cl.addWidget(self.ip_label)

        ip_wrap = QFrame()
        self.ip_wrap = ip_wrap
        ip_wrap.setObjectName("ipWrap")
        ip_wrap.setMinimumWidth(210)
        ip_wrap.setStyleSheet(
            f"""
            #ipWrap {{
                background: {SURFACE2};
                border: 1px solid {BORDER};
                border-radius: 10px;
            }}
            """
        )
        ip_row = QHBoxLayout(ip_wrap)
        ip_row.setContentsMargins(10, 2, 8, 2)
        ip_row.setSpacing(4)
        self.ip = QComboBox()
        self.ip.setEditable(True)
        self.ip.setAccessibleName("Server IP address")
        self.ip.setAccessibleDescription("IP address of the BridgeZX server")
        self.ip_label.setBuddy(self.ip)
        self.ip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._ip_probe_timer = QTimer(self)
        self._ip_probe_timer.setSingleShot(True)
        self._ip_probe_timer.setInterval(350)
        self._ip_probe_timer.timeout.connect(self._probe_changed_ip)
        self.ip.lineEdit().textChanged.connect(self._on_ip_changed)
        self.ip.activated.connect(self._on_ip_selected)
        self.ip.setStyleSheet(
            f"""
            QComboBox {{
                background: transparent; color: {TEXT}; border: none;
                padding: 8px 2px; font-family: "{MONO_FONT}";
            }}
            QComboBox QAbstractItemView {{
                background: {SURFACE2}; color: {TEXT};
                selection-background-color: {ACCENT}; border: 1px solid {BORDER};
            }}
            """
        )
        ip_row.addWidget(self.ip, 1)
        port = QLabel(":6144")
        port.setStyleSheet(
            f'color: {TEXT_DIM}; background: transparent; font-family: "{MONO_FONT}";'
        )
        ip_row.addWidget(port)
        cl.addWidget(ip_wrap, 0)
        self.btn_probe = btn("Probe")
        self.btn_probe.clicked.connect(lambda: self._probe(manual=True))
        cl.addWidget(self.btn_probe)
        self.receive_address = QLabel()
        self.receive_address.setObjectName("receiveAddress")
        self.receive_address.setAccessibleName("Receive address")
        self.receive_address.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.receive_address.setMinimumWidth(210)
        # Same framed pill as the ZX IP field, so the row keeps its height across modes.
        self.receive_address.setMinimumHeight(ip_wrap.sizeHint().height())
        self.receive_address.setStyleSheet(
            f"""
            #receiveAddress {{
                background: {SURFACE2}; color: {TEXT};
                border: 1px solid {BORDER}; border-radius: 10px;
                padding: 4px 12px; font-family: "{MONO_FONT}";
            }}
            """
        )
        self.receive_address.hide()
        cl.addWidget(self.receive_address)
        cl.addStretch(1)
        self.conn_tip = QLabel("Spectrum status unknown")
        self.conn_tip.setAccessibleName("Connection status")
        self.conn_tip.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        cl.addWidget(self.conn_tip)
        self.dot = QLabel("●")
        self.dot.setFixedWidth(14)
        self.dot.setAlignment(Qt.AlignCenter)
        self.dot.setStyleSheet(
            f"color: {TEXT_DIM}; font-size: 14px; background: transparent;"
        )
        cl.addWidget(self.dot)
        layout.addWidget(conn)

        self.receive_settings = card(root)
        folder_row = QHBoxLayout(self.receive_settings)
        folder_row.setContentsMargins(12, 7, 12, 7)
        folder_label = QLabel("Destination")
        folder_label.setStyleSheet(
            f"font-weight: 600; color: {TEXT}; background: transparent;"
        )
        folder_row.addWidget(folder_label)
        self.destination = QLabel("Choose a folder for received files")
        self.destination.setAccessibleName("Receive destination folder")
        self.destination.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.destination.setWordWrap(True)
        self.destination.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.destination.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        folder_row.addWidget(self.destination, 1)
        self.btn_folder = btn("Choose folder…")
        self.btn_folder.clicked.connect(self._choose_receive_folder)
        folder_row.addWidget(self.btn_folder)
        self.btn_open_folder = btn("Open folder")
        self.btn_open_folder.setAccessibleName("Open receive destination folder")
        self.btn_open_folder.clicked.connect(self._open_receive_folder)
        folder_row.addWidget(self.btn_open_folder)
        self.receive_settings.hide()
        layout.addWidget(self.receive_settings)

        # Queue card
        qcard = card(root)
        ql = QVBoxLayout(qcard)
        ql.setContentsMargins(12, 10, 12, 10)
        qhead = QHBoxLayout()
        qt = self.queue_title = QLabel("Transfer queue")
        qt.setStyleSheet(f"font-weight: 600; color: {TEXT}; background: transparent;")
        qhead.addWidget(qt)
        hint = self.queue_hint = QLabel("  ·  drop files or folders here")
        hint.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        qhead.addWidget(hint)
        qhead.addStretch()
        self.queue_info = QLabel("0 files  ·  0 B")
        self.queue_info.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        qhead.addWidget(self.queue_info)
        ql.addLayout(qhead)

        self.table = DropTable()
        self.table.setColumnCount(4)
        self.table.setHeaderLabels(["Name", "On Spectrum", "Size", "Status"])
        self.table.setAccessibleName("Transfer queue")
        self.table.setAccessibleDescription(
            "Hierarchical queue of files for transfer, with Spectrum path, size, and status"
        )
        for column, text in enumerate(["Name", "On Spectrum", "Size", "Status"]):
            self.table.headerItem().setData(
                column, Qt.ItemDataRole.AccessibleTextRole, text
            )
        table_header = self.table.header()
        table_header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table_header.setMinimumSectionSize(60)
        table_header.setStretchLastSection(False)
        for column, width in enumerate((300, 260, 90, 130)):
            self.table.setColumnWidth(column, width)
        self._queue_column_timer = QTimer(self)
        self._queue_column_timer.setSingleShot(True)
        self._queue_column_timer.timeout.connect(self._set_default_queue_column_widths)
        self._queue_column_timer.start(0)
        table_header.setSectionsClickable(True)
        table_header.setSortIndicatorShown(False)
        table_header.sectionClicked.connect(self._sort_queue_by_column)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setExpandsOnDoubleClick(True)
        self.table.setAnimated(True)
        self.table.setRootIsDecorated(True)
        self.table.setUniformRowHeights(True)
        self.table.setIndentation(14)
        self.table.paths_dropped.connect(self._add_paths)
        self.table.itemSelectionChanged.connect(self._update_queue_controls)
        self.table.itemActivated.connect(self._on_table_item_activated)
        self.table.setStyleSheet(
            f"""
            QTreeWidget {{
                background: {SURFACE2}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 8px; gridline-color: {BORDER};
            }}
            QHeaderView::section {{
                background: {SURFACE}; color: {TEXT_DIM}; border: none;
                padding: 8px; font-weight: 600;
            }}
            QTreeWidget::item:selected {{ background: {ACCENT}; color: white; }}
            QScrollBar:vertical {{
                background: {SURFACE}; width: 12px; margin: 2px;
                border: none; border-radius: 6px;
            }}
            QScrollBar::handle:vertical {{
                background: {SCROLL_THUMB}; min-height: 32px; border-radius: 4px;
            }}
            QScrollBar::handle:vertical:hover {{ background: {SCROLL_THUMB_HOVER}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QScrollBar:horizontal {{
                background: {SURFACE}; height: 12px; margin: 2px;
                border: none; border-radius: 6px;
            }}
            QScrollBar::handle:horizontal {{
                background: {SCROLL_THUMB}; min-width: 32px; border-radius: 4px;
            }}
            QScrollBar::handle:horizontal:hover {{ background: {SCROLL_THUMB_HOVER}; }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
                background: transparent;
            }}
            """
        )
        ql.addWidget(self.table, 1)

        qbtns = QHBoxLayout()
        self.btn_add_files = btn("Add files…")
        self.btn_add_files.clicked.connect(self._add_files)
        qbtns.addWidget(self.btn_add_files)
        self.btn_add_folder = btn("Add folders…")
        self.btn_add_folder.clicked.connect(self._add_folder)
        qbtns.addWidget(self.btn_add_folder)
        self.btn_remove = btn("Remove")
        self.btn_remove.clicked.connect(self._remove_selected)
        qbtns.addWidget(self.btn_remove)
        self.btn_clear = btn("Clear")
        self.btn_clear.clicked.connect(self._clear_queue)
        qbtns.addWidget(self.btn_clear)
        qbtns.addStretch(1)  # push ↑↓ to the right
        self.btn_up = btn("↑")
        self.btn_up.setAccessibleName("Move selected item up")
        self.btn_up.setToolTip(
            "Move file within its folder or move the selected folder block"
        )
        self.btn_up.setFixedWidth(40)
        self.btn_up.clicked.connect(lambda: self._move(-1))
        qbtns.addWidget(self.btn_up)
        self.btn_down = btn("↓")
        self.btn_down.setAccessibleName("Move selected item down")
        self.btn_down.setToolTip(
            "Move file within its folder or move the selected folder block"
        )
        self.btn_down.setFixedWidth(40)
        self.btn_down.clicked.connect(lambda: self._move(1))
        qbtns.addWidget(self.btn_down)
        ql.addLayout(qbtns)
        layout.addWidget(qcard, 1)

        # Progress card
        pcard = card(root)
        pl = QVBoxLayout(pcard)
        pl.setContentsMargins(12, 10, 12, 10)
        pl.setSpacing(6)

        self.progress = CompactBusyProgressBar()
        self.progress.setAccessibleName("Transfer progress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(PROGRESS_HEIGHT)
        self.progress.setStyleSheet(_progress_style(GREEN))
        pl.addWidget(self.progress)
        self._import_progress_timer = QTimer(self)
        self._import_progress_timer.setInterval(35)
        self._import_progress_timer.timeout.connect(self._advance_import_progress)

        stats = QHBoxLayout()
        self.lbl_file = QLabel("")
        self.lbl_file.setAccessibleName("Current file")
        self.lbl_file.setWordWrap(True)
        self.lbl_file.setStyleSheet(
            f"color: {TEXT}; font-weight: 600; background: transparent;"
        )
        stats.addWidget(self.lbl_file, 1)
        self.lbl_speed = QLabel(_fmt_speed(0.0))
        self.lbl_speed.setAccessibleName("Transfer speed")
        self.lbl_speed.setStyleSheet(
            f'color: {TEXT}; background: transparent; font-family: "{MONO_FONT}";'
        )
        stats.addWidget(self.lbl_speed)
        self.lbl_eta = QLabel("ETA --:--")
        self.lbl_eta.setAccessibleName("Estimated time remaining")
        self.lbl_eta.setStyleSheet(
            f'color: {TEXT}; background: transparent; font-family: "{MONO_FONT}";'
        )
        stats.addWidget(self.lbl_eta)
        self.lbl_bytes = QLabel("0 / 0 B")
        self.lbl_bytes.setAccessibleName("Bytes transferred")
        self.lbl_bytes.setStyleSheet(
            f'color: {TEXT}; background: transparent; font-family: "{MONO_FONT}";'
        )
        stats.addWidget(self.lbl_bytes)
        pl.addLayout(stats)

        # Status message + Send on one row (saves vertical space; same card bg)
        act = QHBoxLayout()
        act.setSpacing(12)
        self.status = QLabel("Idle — add files or drop them to begin")
        self.status.setAccessibleName("Transfer status")
        self.status.setWordWrap(True)
        self.status.setAutoFillBackground(False)
        self.status.setStyleSheet(_status_style())
        self.status.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        act.addWidget(self.status, 1)
        self.btn_send = btn("Send queue", primary=True)
        self.btn_send.setMinimumWidth(120)
        self.btn_send.clicked.connect(self._send_or_cancel)
        act.addWidget(self.btn_send, 0, Qt.AlignVCenter)
        pl.addLayout(act)
        layout.addWidget(pcard)

        self._load_history(restore_destination=True)
        self._update_send_enabled()
        self._update_queue_controls()
        self.ip.setFocus()

    @property
    def _server_target(self) -> str | None:
        return getattr(self, "_server_target_value", None)

    @_server_target.setter
    def _server_target(self, value: str | None) -> None:
        self._server_target_value = value
        self._legacy_flow = False
        self._server_long_names = False
        banner = getattr(self, "banner", None)
        if banner is not None:
            banner.set_target(value)

    # ------------------------------------------------------------------ data
    def _load_history(self, *, restore_destination: bool = False) -> None:
        cfg = load_config()
        hist = [str(x) for x in (cfg.get("ip_history") or [])]
        last = str(cfg.get("last_ip") or "")
        cur = self.ip.currentText().strip()
        with QSignalBlocker(self.ip), QSignalBlocker(self.ip.lineEdit()):
            self.ip.clear()
            self.ip.addItems(hist)
            if cur:
                self.ip.setEditText(cur)
            elif last:
                self.ip.setEditText(last)
            elif hist:
                self.ip.setEditText(hist[0])
        if restore_destination:
            raw = str(cfg.get("last_receive_dir") or "").strip()
            self._remembered_receive_dir = bool(raw)
            directory = Path(raw) if raw else _default_receive_directory()
            if directory is not None:
                self._set_receive_destination(directory)

    def _set_receive_destination(self, directory: Path) -> None:
        self._output_dir = directory
        self.destination.setText(str(directory))
        self.destination.setStyleSheet(f"color: {TEXT}; background: transparent;")
        self.destination.setToolTip(str(directory))

    def _ip(self) -> str:
        return self.ip.currentText().strip()

    def _on_ip_changed(self, text: str) -> None:
        self._ip_probe_timer.stop()
        if self._receive_mode:
            return
        self._server_target = None
        self._send_locked = True
        self._refresh_target_rows()
        self._update_send_enabled()
        if (
            self._busy
            or self._importing
            or self._probing
            or self._recovering
            or self._updating
        ):
            return
        ip = text.strip()
        if not validate_ip(ip):
            self._set_conn("idle", "IP changed")
            self.status.setText("Enter a valid IP address")
            return
        self._set_conn("idle", "Probe pending")
        self.status.setText(f"IP changed — probing {ip}…")
        self._ip_probe_timer.start()

    def _on_ip_selected(self, _index: int) -> None:
        """Probe a history selection immediately instead of waiting for debounce."""
        self._ip_probe_timer.stop()
        self._probe_changed_ip()

    def _probe_changed_ip(self) -> None:
        if (
            self._receive_mode
            or self._thread is not None
            or self._busy
            or self._importing
            or self._probing
            or self._recovering
            or self._updating
            or not validate_ip(self._ip())
        ):
            return
        self._probe()

    def _probe_initial_ip(self) -> None:
        """Probe the remembered IP once the application window is interactive."""
        self._probe_changed_ip()

    def _set_conn(self, level: str, tip: str) -> None:
        self._conn_level = level
        colors = {
            "ok": ACCENT,
            "ready": GREEN,
            "connected": GREEN,
            "err": RED,
            "warn": YELLOW,
            "busy": ACCENT,
            "idle": TEXT_DIM,
        }
        if level in {"ready", "connected"} and not self._receive_mode:
            suffix = "READY" if level == "ready" else "CONNECTED"
            tip = {"classic": f"ZX {suffix}", "next": f"NEXT {suffix}"}.get(
                self._server_target, tip
            )
            if self._legacy_flow:
                tip += " · OLD ESP FIRMWARE"
        self.dot.setStyleSheet(
            f"color: {colors.get(level, TEXT_DIM)}; font-size: 14px; background: transparent;"
        )
        self.conn_tip.setStyleSheet(  # the selector keeps it off the tooltip
            f"QLabel {{ color: {TEXT if level in {'ready', 'connected'} else TEXT_DIM}; "
            f"font-weight: {600 if level in {'ready', 'connected'} else 400}; "
            "background: transparent; }"
        )
        self.conn_tip.setText(tip)
        self.conn_tip.setToolTip(
            "This ESP firmware cannot hold received data until the Next asks for it. "
            "BridgeZX sends a small block at a time and waits for each reply. "
            "Nothing needs to be changed."
            if tip.endswith("OLD ESP FIRMWARE")
            else ""
        )

    def _set_transfer_connection(self, phase: str) -> None:
        """Render only transport connectivity in the connection indicator."""
        if phase in {"handshaking", "connecting"}:
            self._set_conn("busy", "Connecting…")
        elif phase in {"preparing", "planning", "file"}:
            self._set_conn("connected", "Connected")

    def _set_idle(self) -> None:
        self._set_conn("idle", "Spectrum status unknown")
        if not self._busy:
            self.status.setText("Idle — add files or drop them to begin")

    def _set_default_queue_column_widths(self) -> None:
        """Fit a balanced initial layout while leaving every column interactive."""
        available = max(340, self.table.viewport().width())
        size_width = 90
        status_width = 120
        flexible = available - size_width - status_width
        name_width = round(flexible * 0.54)
        widths = (name_width, flexible - name_width, size_width, status_width)
        for column, width in enumerate(widths):
            self.table.setColumnWidth(column, width)

    def _advance_import_progress(self) -> None:
        """Animate styled progress bars explicitly; Qt's busy chunk can be static."""
        value = self.progress.value() + 2
        self.progress.setValue(0 if value > self.progress.maximum() else value)

    def _status_label(self, status: str) -> tuple[str, QColor]:
        """Human label + color for per-file transfer status."""
        st = (status or "").lower()
        if st == "sending":
            return "● Sending", QColor(ACCENT)
        if st == "receiving":
            return "● Receiving", QColor(ACCENT)
        if st == "pending":
            return "… Pending", QColor(TEXT_DIM)
        if st == "ok":
            return "✓ OK", QColor(GREEN)
        if st == "error":
            return "✗ Error", QColor(RED)
        if st == "cancelled":
            return "! Cancelled", QColor(RED)
        if st == "unknown":
            return "! Unconfirmed", QColor(YELLOW)
        if st == "not_sent":
            return "— Not sent", QColor(TEXT_DIM)
        return "—", QColor(TEXT_DIM)

    def _apply_row_status(self, item: QTreeWidgetItem, local: str) -> None:
        self._apply_item_status(item, self._file_status.get(local, ""))

    @staticmethod
    def _item_status(item: QTreeWidgetItem) -> str:
        """Status key stored by ``_apply_item_status``; display text may change."""
        return item.data(3, Qt.ItemDataRole.UserRole) or ""

    def _apply_item_status(self, item: QTreeWidgetItem, status: str) -> None:
        st = (status or "").lower()
        label, color = self._status_label(st)
        item.setText(3, label)
        item.setData(3, Qt.ItemDataRole.UserRole, st)
        item.setForeground(3, color)
        item.setTextAlignment(3, Qt.AlignCenter)
        if st == "unknown":
            item.setToolTip(
                3,
                "All bytes were sent, but the Spectrum confirmation was not "
                "received. The file may exist on the destination.",
            )
        elif st == "cancelled":
            item.setToolTip(3, "Transfer cancelled by the user.")
        elif st == "not_sent":
            item.setToolTip(3, "The batch stopped before this file was sent.")
        else:
            item.setToolTip(3, "")
        # Tint local filename for quick scan (match Windows queue cues)
        if st in {"ok", "error", "sending", "receiving", "cancelled", "unknown"}:
            item.setForeground(0, color)
        else:
            item.setForeground(0, QColor(TEXT))
        item.setForeground(1, QColor(TEXT_DIM) if st == "" else color)

    def _refresh_status_rows(self) -> None:
        """Update transfer status without rebuilding the queue tree."""
        for local, _remote in self._queue:
            item = self._tree_items.get(local)
            if item is not None:
                self._apply_row_status(item, local)

    def _materialized_queue_paths(self) -> dict[str, str]:
        if self._server_target is None:
            return {}
        requested = [remote for _local, remote in self._queue]
        try:
            stored = materialize_remote_paths(
                requested, self._server_target, long_names=self._server_long_names
            )
        except ValueError as exc:
            self._server_target = None
            self._send_locked = True
            self.status.setText(f"Cannot materialize queue: {exc}")
            return {}
        return dict(zip(requested, stored, strict=True))

    def _refresh_target_rows(self) -> None:
        if self._receive_mode:
            return
        stored = self._materialized_queue_paths()
        if self._sort_column == 1 and stored and self._apply_queue_sort(stored):
            # A different target can change the relative order of visible aliases.
            selected = [item.data(0, Qt.UserRole) for item in self.table.selectedItems()]
            collapsed = [path for path, item in self._tree_dirs.items() if not item.isExpanded()]
            with QSignalBlocker(self.table):
                self._rebuild_queue(stored)
                for path in collapsed:
                    self._tree_dirs[path].setExpanded(False)
                for key in selected:
                    item = self._find_tree_item(key)
                    if item is not None:
                        item.setSelected(True)
            self._update_queue_controls()
            return

        directory_names: dict[str, str] = {}
        for local, remote in self._queue:
            materialized = stored.get(remote, "—")
            item = self._tree_items.get(local)
            if item is not None:
                item.setText(1, materialized)
                item.setToolTip(1, materialized if materialized != "—" else remote)
            remote_parts = remote.split("/")[:-1]
            stored_parts = (
                materialized.split("/")[:-1] if materialized != "—" else []
            )
            for index in range(len(remote_parts)):
                source_dir = "/".join(remote_parts[: index + 1])
                directory_names[source_dir] = (
                    "/".join(stored_parts[: index + 1]) if stored_parts else "—"
                )
        for source_dir, materialized in directory_names.items():
            item = self._tree_dirs.get(source_dir)
            if item is not None:
                item.setText(1, materialized)

        self._update_send_enabled()

    @staticmethod
    def _local_display(local: str, remote: str) -> str:
        """Readable local path: import-root-relative when hierarchical."""
        depth = remote.count("/") + 1
        parts = Path(local).parts
        if depth <= 1 or depth > len(parts):
            return Path(local).name
        return str(Path(*parts[-depth:]))

    def _make_tree_item(
        self, local: str, requested: str, stored: str, size: int
    ) -> QTreeWidgetItem:
        display = basename(local)
        # Hierarchy via QTree nesting (column 0 = leaf/dir name only).
        item = QTreeWidgetItem([display, stored, format_spectrum_size(size), "—"])
        item.setIcon(0, self._file_item_icon)
        item.setData(0, Qt.ItemDataRole.UserRole, local)
        item.setToolTip(0, local)
        item.setToolTip(1, stored if stored != "—" else requested)
        item.setFlags(item.flags() | Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        item.setForeground(1, self._dim_item_color)
        item.setForeground(3, self._dim_item_color)
        item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
        item.setTextAlignment(3, Qt.AlignCenter)
        return item

    def _refresh_queue(self) -> None:
        if self._receive_mode:
            return
        stored = self._materialized_queue_paths()
        self._apply_queue_sort(stored)
        self._rebuild_queue(stored)

    def _rebuild_queue(self, stored_names: dict[str, str]) -> None:
        # Drop status entries for paths no longer in the queue
        qset = {local for local, _remote in self._queue}
        self._file_sizes = {
            local: size for local, size in self._file_sizes.items() if local in qset
        }
        self._file_status = {k: v for k, v in self._file_status.items() if k in qset}
        total = 0
        self.table.setUpdatesEnabled(False)
        try:
            with QSignalBlocker(self.table):
                self.table.clear()
                self._tree_items.clear()
                self._tree_dirs.clear()
                # The tree, manifest and payload must expose one identical order.
                # _queue already consists of contiguous directory blocks.
                for local, remote in self._queue:
                    stored = stored_names.get(remote, "—")
                    size = self._file_sizes.get(local)
                    if size is None:
                        try:
                            size = Path(local).stat().st_size
                        except OSError:
                            size = 0
                        self._file_sizes[local] = size
                    total += size
                    item = self._make_tree_item(local, remote, stored, size)
                    if "/" in remote:
                        parent_path = remote.rsplit("/", 1)[0]
                        parent = self._tree_dirs.get(parent_path)
                        if parent is None:
                            cur = ""
                            parent_item: QTreeWidgetItem | None = None
                            stored_parts = (
                                stored.split("/")[:-1] if stored != "—" else []
                            )
                            for dir_index, comp in enumerate(parent_path.split("/")):
                                cur = f"{cur}/{comp}" if cur else comp
                                stored_cur = (
                                    "/".join(stored_parts[: dir_index + 1])
                                    if stored_parts
                                    else "—"
                                )
                                node = self._tree_dirs.get(cur)
                                if node is None:
                                    node = QTreeWidgetItem([comp, stored_cur, "", ""])
                                    node.setIcon(0, self._dir_item_icon)
                                    node.setFlags(
                                        (
                                            node.flags()
                                            | Qt.ItemIsSelectable
                                            | Qt.ItemIsEnabled
                                        )
                                        & ~Qt.ItemIsDragEnabled
                                    )
                                    for column in range(4):
                                        node.setForeground(column, self._dim_item_color)
                                    font = node.font(0)
                                    font.setBold(True)
                                    node.setFont(0, font)
                                    node.setData(
                                        0, Qt.ItemDataRole.UserRole, f"dir:{cur}"
                                    )
                                    if parent_item is None:
                                        self.table.addTopLevelItem(node)
                                    else:
                                        parent_item.addChild(node)
                                    self._tree_dirs[cur] = node
                                parent_item = node
                            parent = self._tree_dirs[parent_path]
                        parent.addChild(item)
                    else:
                        self.table.addTopLevelItem(item)
                    self._tree_items[local] = item
                    if self._file_status.get(local):
                        self._apply_row_status(item, local)
                self.table.expandAll()
        finally:
            self.table.setUpdatesEnabled(True)
        # Keep leaf order for remove/move/progress mapping.
        # Store expanded order for scrolling; selection still by local path.
        count = QLocale().toString(len(self._queue))
        self.queue_info.setText(f"{count} files  ·  {_fmt_bytes(total)}")
        self._update_send_enabled()
        self._update_queue_controls()
        if (
            not self._queue
            and not self._busy
            and self._server_target not in {"classic", "next"}
        ):
            self._set_idle()

    def _apply_queue_sort(self, stored: dict[str, str] | None = None) -> bool:
        column = self._sort_column
        if self._updating or self._busy or column is None:
            return False
        if column == 0:

            def key(entry: tuple[str, str]):
                local, remote = entry
                return natural_name_key(self._local_display(local, remote))

        elif column == 1:
            if stored is None:
                stored = self._materialized_queue_paths()

            def key(entry: tuple[str, str]):
                remote = entry[1]
                return natural_name_key(stored.get(remote, remote).rsplit("/", 1)[-1])

        else:

            def key(entry: tuple[str, str]) -> int:
                return self._file_sizes.get(entry[0], 0)

        # Sort files only inside their exact directory block. Directory and
        # subtree blocks retain their relative positions and can never split.
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        ordered = [
            entry
            for _, group in groupby(self._queue, key=lambda item: remote_dir_of(item[1]))
            for entry in sorted(group, key=key, reverse=reverse)
        ]
        if ordered == self._queue:
            return False
        self._queue = ordered
        return True

    def _sort_queue_by_column(self, column: int) -> None:
        if not self._is_idle() or self._receive_mode or column not in (0, 1, 2):
            return
        if self._sort_column == column:
            self._sort_order = (
                Qt.SortOrder.DescendingOrder
                if self._sort_order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            self._sort_column = column
            self._sort_order = Qt.SortOrder.AscendingOrder
        header = self.table.header()
        header.setSortIndicator(column, self._sort_order)
        header.setSortIndicatorShown(True)
        self._refresh_queue()

    def _add_paths(self, paths: list[str]) -> None:
        if not paths:
            return
        if (
            self._receive_mode
            or self._busy
            or self._importing
            or self._recovering
            or self._updating
            or self._closing
        ):
            return
        if self._probing or self._thread is not None:
            self._pending_import_paths.extend(paths)
            if (
                self._probing
                and not self._probe_manual
                and isinstance(self._worker, ProbeWorker)
            ):
                self._worker.cancel()
            self.status.setText("Waiting for server probe to queue files…")
            return
        self._importing = True
        self.progress.show()
        self.progress.setStyleSheet(_progress_style(YELLOW))
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self._import_progress_timer.start()
        self.status.setText("Scanning files…")
        self._update_send_enabled()
        self._update_queue_controls()
        worker = ImportWorker(paths, tuple(self._queue))
        worker.finished.connect(self._on_paths_planned)
        worker.failed.connect(self._on_paths_failed)
        worker.cancelled.connect(self._on_paths_cancelled)
        self._start_worker(worker, worker.run)

    def _flush_pending_import(self) -> None:
        if (
            not self._pending_import_paths
            or self._closing
            or self._receive_mode
            or not self._is_idle()
        ):
            return
        paths = self._pending_import_paths
        self._pending_import_paths = []
        self._add_paths(paths)

    def _on_paths_cancelled(self) -> None:
        self._import_progress_timer.stop()
        self._importing = False
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.status.setText("Folder import cancelled")
        self._update_send_enabled()
        self._update_queue_controls()

    def _on_paths_planned(self, payload: object) -> None:
        self._import_progress_timer.stop()
        self._importing = False
        if self._closing:
            self._cleanup_thread()
            return
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setStyleSheet(_progress_style(GREEN))
        if not self._cleanup_thread():
            self._update_send_enabled()
            self._update_queue_controls()
            return
        planned, skipped, sizes = payload  # type: ignore[misc]
        self._apply_planned_paths(planned, skipped, sizes)

    def _on_paths_failed(self, message: str) -> None:
        self._import_progress_timer.stop()
        self._importing = False
        if self._closing:
            self._cleanup_thread()
            return
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.status.setText(f"Folder not added — {message}")
        cleaned_up = self._cleanup_thread()
        self._update_send_enabled()
        self._update_queue_controls()
        if not cleaned_up or self._confirming_close:
            return
        QMessageBox.warning(self, "Queue", message)

    def _apply_planned_paths(
        self,
        planned: list[tuple[Path, str]],
        skipped: list[str],
        sizes: dict[str, int] | None = None,
    ) -> None:
        """Merge one completed import and report only entries actually retained."""
        existing = {local for local, _remote in self._queue}
        added = 0
        capped = 0
        for path, remote in planned:
            # ImportWorker already returns absolute, resolved paths. Avoid
            # touching the filesystem again from the Qt main thread here.
            s = str(path)
            if s in existing:
                continue
            existing.add(s)
            if len(self._queue) >= C.MAX_QUEUE_FILES:
                capped += 1
                continue
            self._queue.append((s, remote))
            if sizes is not None:
                captured = sizes.get(s)
                if captured is not None:
                    self._file_sizes[s] = captured
            added += 1
        if added:
            self._queue = group_by_remote_dir(self._queue)
            self._refresh_queue()
        if skipped or capped:
            tooling = 0
            local_limits: list[str] = []
            other: list[str] = []
            for reason in skipped:
                if reason == "tooling":
                    tooling += 1
                elif "empty or unavailable" in reason or "byte protocol limit" in reason:
                    local_limits.append(reason)
                else:
                    other.append(reason)
            bits: list[str] = []
            if tooling:
                bits.append(
                    f"{tooling} tooling/VCS {_plural(tooling, 'folder')} "
                    "(.git, node_modules, …)"
                )
            if local_limits:
                count = len(local_limits)
                bits.append(
                    f"{count} empty, unavailable, or oversized "
                    f"{_plural(count, 'file')}"
                )
            if other:
                count = len(other)
                bits.append(
                    f"{count} other skipped {_plural(count, 'item')} (see details)"
                )
            if capped:
                bits.append(
                    f"{capped} {_plural(capped, 'file')} omitted by the "
                    f"{C.MAX_QUEUE_FILES}-file queue limit"
                )
            heading = (
                f"Added {added} {_plural(added, 'file')} to the queue."
                if added
                else "No files were added to the queue."
            )
            summary = "Not queued:\n" + "\n".join(f"• {bit}" for bit in bits)
            details = "\n\n".join([*local_limits, *other])
            if not self._confirming_close and not self._closing:
                update_message(self, heading, summary, title="Queue", details=details)
        if added:
            self.status.setText(f"Added {added} {_plural(added, 'file')} to queue")
            if self._server_target not in {"classic", "next"} or self._send_locked:
                self._probe()
            else:
                self._update_send_enabled()
                self._update_queue_controls()
        else:
            self.status.setText("No new files added to queue")
            self._update_send_enabled()
            self._update_queue_controls()

    def _add_files(self) -> None:
        timer_was_active = self._ip_probe_timer.isActive()
        self._ip_probe_timer.stop()
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add files", str(self._browse_start_directory())
        )
        if paths:
            remember_browse_dir(Path(paths[0]).parent)
            self._add_paths(paths)
        elif (
            timer_was_active
            and self._is_idle()
            and not self._receive_mode
            and validate_ip(self._ip())
        ):
            self._ip_probe_timer.start()

    def _add_folder(self) -> None:
        timer_was_active = self._ip_probe_timer.isActive()
        self._ip_probe_timer.stop()
        dialog = SafeDirectoryDialog(self, self._browse_start_directory())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            if (
                timer_was_active
                and self._is_idle()
                and not self._receive_mode
                and validate_ip(self._ip())
            ):
                self._ip_probe_timer.start()
            return
        selected = dialog.selectedFiles()
        if selected:
            remember_browse_dir(selected[0])
            self._add_paths(selected)
        elif (
            timer_was_active
            and self._is_idle()
            and not self._receive_mode
            and validate_ip(self._ip())
        ):
            self._ip_probe_timer.start()

    def _browse_start_directory(self) -> Path:
        raw = str(load_config().get("last_browse_dir") or "").strip()
        if raw:
            path = Path(raw).expanduser()
            if path.is_dir():
                return path
        return Path.home()

    def _remove_selected(self) -> None:
        if not self._is_idle() or self._receive_mode:
            return
        # Collect local paths from selected tree items (leaf items only)
        selected: set[str] = set()
        for item in self.table.selectedItems():
            local = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(local, str) and not local.startswith("dir:"):
                selected.add(local)
            # Also include parent selection expansion: if parent dir selected, collect children
            if item.childCount():
                stack = [item.child(i) for i in range(item.childCount())]
                while stack:
                    ch = stack.pop()
                    loc = ch.data(0, Qt.ItemDataRole.UserRole)
                    if isinstance(loc, str) and not loc.startswith("dir:"):
                        selected.add(loc)
                    stack.extend(ch.child(j) for j in range(ch.childCount()))
        if not selected:
            return
        self._queue = [
            (local, remote)
            for local, remote in self._queue
            if local not in selected
        ]
        self._refresh_queue()

    def _clear_received_rows(self) -> None:
        self._received_files.clear()
        self._received_count = 0
        self._received_bytes = 0
        self.table.clear()

    def _can_clear(self) -> bool:
        """Idle, or listening with no transfer in progress."""
        if self._is_idle():
            return True
        return (
            self._receive_mode and self._busy and self._conn_level == "ready"
            and not self._receive_stopping
            and not self._recovering and not self._updating
            and not self._receive_batch_active and self._receive_item is None
        )

    def _clear_queue(self) -> None:
        if not self._can_clear():
            return
        if self._receive_mode:
            self._clear_received_rows()
            self._clear_progress_ui()
            self.lbl_file.clear()
            self._update_receive_summary()
            self._update_queue_controls()
            if self._busy:  # still listening: drop the last transfer's message
                self._show_receive_ready()
            return
        self._queue.clear()
        self._file_status.clear()
        self._clear_progress_ui()
        self.lbl_file.clear()
        self._refresh_queue()

    def _move(self, delta: int) -> None:
        if not self._is_idle() or self._receive_mode:
            return
        selected = self.table.selectedItems()
        if len(selected) != 1:
            return
        selection = selected[0].data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(selection, str):
            return
        if not _move_queue_selection(self._queue, selection, delta):
            return
        self._sort_column = None
        self.table.header().setSortIndicatorShown(False)
        self._refresh_queue()
        # Reselect moved item (file or directory node) by UserRole.
        it = self._find_tree_item(selection)
        if it is not None:
            it.setSelected(True)
            self.table.scrollToItem(it)

    def _find_tree_item(self, local: str) -> QTreeWidgetItem | None:
        return (
            self._tree_dirs.get(local[4:])
            if local.startswith("dir:")
            else self._tree_items.get(local)
        )

    # ------------------------------------------------------------------ actions
    def _set_send_mode(self, send_mode: bool) -> None:
        self._send_mode = send_mode
        if send_mode:
            self.btn_send.setText(
                "Enable reception" if self._receive_mode else "Send queue"
            )
            self.btn_send.setStyleSheet(_filled_button_style(ACCENT, ACCENT_HOVER))
        elif self._receive_mode:
            self.btn_send.setText("Disable reception")
            self.btn_send.setStyleSheet(
                f"""
                QPushButton {{
                    background: {SURFACE2}; color: {TEXT};
                    border: 1px solid {BORDER}; border-radius: 8px;
                    padding: 10px 18px; font-weight: 600;
                }}
                QPushButton:hover {{ background: {BORDER}; }}
                QPushButton:disabled {{ color: {TEXT_DIM}; }}
                """
            )
        else:
            self.btn_send.setText("Cancel")
            self.btn_send.setStyleSheet(_filled_button_style(RED, RED_HOVER))

    def _send_or_cancel(self) -> None:
        if self._receive_mode:
            if self._busy:
                self._stop_receiving()
            else:
                self._start_receiving()
        elif self._send_mode:
            self._send()
        else:
            self._cancel_transfer()

    def _on_direction_changed(self, index: int) -> None:
        receiving = index == 1
        if receiving == self._receive_mode:
            return
        if (
            receiving
            and self._probing
            and not self._probe_manual
            and not self._busy
            and not self._importing
            and not self._recovering
            and not self._updating
            and isinstance(self._worker, ProbeWorker)
        ):
            self._worker.cancel()
            if self._thread is not None:
                self._thread.quit()
            self._probing = False
            self._probe_manual = False
        elif (
            self._thread is not None or self._busy or self._importing
            or self._probing or self._recovering or self._updating
        ):
            with QSignalBlocker(self.direction):
                self.direction.setCurrentIndex(int(self._receive_mode))
            return
        self._ip_probe_timer.stop()
        if receiving:
            self._pending_import_paths.clear()
        with QSignalBlocker(self.table):
            if self._receive_mode:
                while self.table.topLevelItemCount():
                    self.table.takeTopLevelItem(0)
            else:
                self.table.clear()
                self._tree_items.clear()
                self._tree_dirs.clear()
        self._receive_mode = receiving
        # A previous READY response is stale after the ZX changes direction.
        self._server_target = None
        self._send_locked = True
        self.ip_label.setText("This computer" if receiving else "Spectrum IP")
        self.ip_wrap.setVisible(not receiving)
        self.btn_probe.setVisible(not receiving)
        self.ip.setEnabled(not receiving)
        self.btn_probe.setEnabled(not receiving)
        self.receive_address.setVisible(receiving)
        self.receive_settings.setVisible(receiving)
        for widget in (
            self.btn_add_files, self.btn_add_folder, self.btn_remove,
            self.btn_up, self.btn_down,
        ):
            widget.setVisible(not receiving)
        self.btn_clear.setText("Clear history" if receiving else "Clear")
        self.queue_title.setText("Transfer queue")
        self.queue_hint.setText(
            "  ·  files sent from the Spectrum" if receiving else
            "  ·  drop files or folders here"
        )
        headers = ["Name", "Destination" if receiving else "On Spectrum", "Size", "Status"]
        self.table.setHeaderLabels(headers)
        for column, text in enumerate(headers):
            self.table.headerItem().setData(column, Qt.AccessibleTextRole, text)
        self.table.setAccessibleName("Transfer queue")
        self.table.setAccessibleDescription(
            "Files received on this computer, with destination path, size, and result"
            if receiving else
            "Hierarchical queue of files for transfer, with Spectrum path, size, and status"
        )
        self.table.header().setSortIndicatorShown(
            not receiving and self._sort_column is not None
        )
        # Received rows share one folder; keep the distinguishing file name visible.
        self.table.setTextElideMode(Qt.ElideMiddle if receiving else Qt.ElideRight)
        self._clear_progress_ui()
        self.lbl_file.clear()
        self._set_send_mode(True)
        if receiving:
            self.table.addTopLevelItems(self._received_files)
            self._update_receive_summary()
            self._update_receive_address()
            self._set_conn("idle", "STOPPED")
            self.status.setText(
                "Enable reception to receive files from the Spectrum. "
                "A file sent again replaces its copy in the destination."
                if self._output_dir is not None else
                "No Downloads folder is available. Choose a destination folder."
            )
        else:
            self._refresh_queue()
            self._set_conn("idle", "Spectrum status unknown")
            self.status.setText("The Spectrum must be in READY before sending.")
            if validate_ip(self._ip()):
                self._ip_probe_timer.start()
        self._update_send_enabled()
        self._update_queue_controls()

    def _choose_receive_folder(self) -> None:
        if self._thread is not None:
            return
        # A saved share can go offline and stall the native picker before it opens.
        start_directory = None if self._remembered_receive_dir else self._output_dir
        selected = QFileDialog.getExistingDirectory(
            self, "Choose receive folder", str(start_directory or Path.home()),
        )
        if selected:
            directory = Path(selected)
            self._remembered_receive_dir = False
            self._set_receive_destination(directory)
            remember_receive_dir(directory)
            self.status.setText(
                "Enable reception, then send from the Spectrum. "
                "A file sent again replaces its copy in the destination."
            )
            self._update_send_enabled()

    def _update_receive_address(self, host: str = "0.0.0.0") -> None:
        port = self._bound_port if self._bound_port is not None else self._receive_port
        addresses = _receive_addresses(self._ip()) if host in {"0.0.0.0", "::"} else [host]
        self._receive_address_list = addresses
        # One address per line: with several adapters the LAN one may not sort first.
        self.receive_address.setText(
            "\n".join(f"{address}:{port}" for address in addresses)
            if addresses else "No local IPv4 address"
        )
        self.receive_address.setToolTip("" if addresses else "Check your network connection.")

    def _save_host_command(self) -> str | None:
        """The Next command that saves this computer for the seNd browser action."""
        # Several adapters: the LAN address is not known, so suggest none.
        if len(self._receive_address_list) != 1:
            return None
        port = self._bound_port if self._bound_port is not None else self._receive_port
        address = self._receive_address_list[0]
        return f".brzxn -send -to {address} {port}"

    def _open_directory(
        self, folder: Path | None, *, fallback: Path | None = None
    ) -> None:
        target = folder if folder is not None else fallback
        if target is None:
            self.status.setText("No destination folder is selected.")
            return
        try:
            if not target.is_dir():
                if fallback is not None and fallback != target:
                    target = fallback
                if target is self._output_dir and not target.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
            if not target.is_dir():
                self.status.setText(f"Destination folder unavailable: {target}")
                return
        except (OSError, ValueError) as exc:
            self.status.setText(f"Destination folder unavailable: {exc}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):
            self.status.setText(f"Could not open destination folder: {target}")

    def _open_receive_folder(self) -> None:
        self._open_directory(self._output_dir)

    def _on_table_item_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        if not self._receive_mode:
            return
        destination = Path(item.text(1))
        folder = destination.parent if destination.is_absolute() else self._output_dir
        self._open_directory(folder, fallback=self._output_dir)

    def _update_receive_summary(self) -> None:
        stored = self._received_count
        self.queue_info.setText(
            f"{stored} {_plural(stored, 'file')}  ·  {_fmt_bytes(self._received_bytes)} received"
        )

    def _start_receiving(self) -> None:
        if (
            not self._receive_mode or self._thread is not None or self._busy
            or self._importing or self._probing or self._recovering or self._updating
        ):
            return
        if self._output_dir is None:
            self._set_conn("err", "DESTINATION ERROR")
            self.progress.setStyleSheet(_progress_style(RED))
            self.status.setText(
                "No Downloads folder is available. Choose a destination folder."
            )
            return
        self._ip_probe_timer.stop()
        self._receive_stopping = False
        self._receive_item = None
        self._receive_batch_items = []
        self._receive_batch_active = False
        self._clear_progress_ui()
        self.lbl_file.clear()
        worker = ReceiveWorker(
            self._output_dir, self._receive_port, remembered=self._remembered_receive_dir
        )
        worker.destination_ready.connect(self._on_receive_destination)
        worker.destination_failed.connect(self._on_receive_destination_failed)
        worker.ready.connect(self._on_receive_ready)
        worker.progress_info.connect(self._on_receive_progress)
        worker.received.connect(self._on_received)
        worker.failed.connect(self._on_receive_failed)
        worker.stopped.connect(self._on_receive_stopped)
        self._set_busy(True)
        self._set_conn("busy", "Starting listener…")
        self.status.setText("Starting receiver…")
        self._start_worker(worker, worker.run)

    def _stop_receiving(self) -> None:
        if isinstance(self._worker, ReceiveWorker) and not self._receive_stopping:
            self._receive_stopping = True
            self.btn_send.setEnabled(False)
            self._set_conn("busy", "Stopping…")
            self.status.setText("Stopping receiver…")
            self._worker.cancel()

    def _on_receive_destination(self, directory: Path) -> None:
        if not self._closing and not self._receive_stopping:
            self._set_receive_destination(directory)

    def _on_receive_destination_failed(self, message: str) -> None:
        if self._receive_stopping:
            self._on_receive_stopped("Receiver stopped")
            return
        self._set_conn("err", "DESTINATION ERROR")
        self.progress.setStyleSheet(_progress_style(RED))
        self.status.setText(message)
        self._finish_receiving()

    def _on_receive_ready(self, host: str, port: int) -> None:
        if self._closing or self._receive_stopping:
            return
        self._bound_port = port
        self._update_receive_address(host)
        self._show_receive_ready()
        self._update_queue_controls()

    def _show_receive_ready(self) -> None:
        self._set_conn("ready", "LISTENING")
        save = self._save_host_command()
        self.status.setText(
            "Ready to receive — send from the Spectrum."
            + (f" On a Next, {save} saves this computer for seNd." if save else "")
        )

    def _on_receive_progress(self, snapshot: object) -> None:
        if self._closing:
            return
        assert isinstance(snapshot, ProgressSnapshot)
        if snapshot.phase == "listening":
            if not self._receive_stopping and not self._receive_batch_active:
                self._clear_progress_ui()
                self._show_receive_ready()
            self._update_queue_controls()
            return
        if snapshot.phase == "queue":
            assert self._output_dir is not None
            if self._receive_last_ok:  # a new transfer replaces a completed list
                self._clear_received_rows()
            self._receive_batch_items = []
            self._receive_batch_confirmed = 0
            for name, size in snapshot.receive_queue:
                item = QTreeWidgetItem(
                    [name, str(self._output_dir / name), size, ""]
                )
                item.setIcon(0, self._file_item_icon)
                item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
                self._apply_item_status(item, "pending")
                self._receive_batch_items.append(item)
            self._received_files.extend(self._receive_batch_items)
            self.table.addTopLevelItems(self._receive_batch_items)
            if snapshot.sender:  # the sending machine, as a READY probe shows it
                self.banner.set_target(snapshot.sender)
            self._receive_batch_active = True
            self._receive_batch_bytes_total = snapshot.bytes_total
            self._receive_batch_bytes_received = 0
            self._receive_item = None
            self.queue_info.setText(
                f"{snapshot.file_total} files  ·  "
                f"{_fmt_bytes(snapshot.bytes_total)} to receive"
            )
            self.progress.setRange(0, 100)
            self.progress.setStyleSheet(_progress_style(GREEN))
            self.progress.setValue(0)
            self.lbl_file.setText(
                f"0/{snapshot.file_total} files" if snapshot.file_total else "Transfer queue"
            )
            self.lbl_speed.setText(_fmt_speed(0.0))
            self.lbl_eta.setText("ETA --:--")
            self.lbl_bytes.setText(f"0 B / {_fmt_bytes(snapshot.bytes_total)}")
            self.status.setText(snapshot.message)
            self._set_conn("connected", "SPECTRUM CONNECTED")
            self._update_queue_controls()
            return
        if snapshot.phase in {"done", "error"}:
            if snapshot.phase == "error":
                for item in self._receive_batch_items:
                    if self._receive_stopping and (
                        item is self._receive_item or self._item_status(item) == "pending"
                    ):
                        self._apply_item_status(item, "cancelled")
                    elif self._item_status(item) == "pending":
                        self._apply_item_status(item, "not_sent")
            self._receive_batch_active = False
            self._receive_batch_items = []
            self._receive_item = None
            self.status.setText(
                f"{snapshot.message}. Ready for more files."
                if snapshot.phase == "done" else snapshot.message
            )
            self.progress.setRange(0, 100)
            self.progress.setValue(snapshot.percent)
            self.lbl_speed.setText(_fmt_speed(snapshot.speed_kbs))
            self.lbl_eta.setText(f"ETA {_fmt_eta(snapshot.eta_s)}")
            self.lbl_bytes.setText(
                f"{_fmt_bytes(snapshot.bytes_sent)} / "
                f"{_fmt_bytes(snapshot.bytes_total)}"
            )
            self._update_receive_summary()
            if not self._receive_stopping:
                self._set_conn("ready", "LISTENING")
            self._update_queue_controls()
            return
        if not self._receive_stopping:
            self._set_conn("connected", "SPECTRUM CONNECTED")
            self.status.setText(snapshot.message)
        if not snapshot.file_name:
            self._clear_progress_ui()
            self.progress.setRange(0, 0)
            self.lbl_file.setText("Waiting for file header…")
            self._update_queue_controls()
            return
        if snapshot.file_index and snapshot.file_index <= len(self._receive_batch_items):
            self._receive_item = self._receive_batch_items[snapshot.file_index - 1]
        elif self._receive_item is None:
            assert self._output_dir is not None
            if self._receive_last_ok:
                self._clear_received_rows()
            self._receive_item = QTreeWidgetItem(
                [snapshot.file_name, str(self._output_dir / snapshot.file_name),
                 format_spectrum_size(snapshot.file_size or snapshot.bytes_total), ""]
            )
            self._receive_item.setIcon(0, self._file_item_icon)
            self._receive_item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
            self._received_files.append(self._receive_item)
            self.table.addTopLevelItem(self._receive_item)
            self.table.scrollToItem(self._receive_item)
            self._update_receive_summary()
            self._update_queue_controls()
        if snapshot.phase == "preparing":
            self.lbl_file.setText(
                f"{snapshot.file_index}/{snapshot.file_total}  {snapshot.file_name}"
            )
            self.status.setText(snapshot.message)
            return
        self._apply_item_status(self._receive_item, "receiving")
        self.progress.setRange(0, 100)
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.progress.setValue(snapshot.percent)
        self.lbl_file.setText(
            f"{snapshot.file_index}/{snapshot.file_total}  {snapshot.file_name}"
            if self._receive_batch_active and snapshot.file_index
            else snapshot.file_name
        )
        self.lbl_speed.setText(_fmt_speed(snapshot.speed_kbs))
        self.lbl_eta.setText(f"ETA {_fmt_eta(snapshot.eta_s)}")
        self.lbl_bytes.setText(
            f"{_fmt_bytes(snapshot.bytes_sent)} / {_fmt_bytes(snapshot.bytes_total)}"
        )

    def _on_received(self, result: object) -> None:
        if self._closing:
            return
        assert isinstance(result, ReceiveResult)
        self._receive_last_ok = result.ok
        item = self._receive_item
        # The receiver delivers one result at a time in manifest order and
        # ends the batch on its first unconfirmed or failed file.
        index = self._receive_batch_confirmed
        if item is None:
            if self._receive_batch_active and index < len(self._receive_batch_items):
                item = self._receive_batch_items[index]
            else:
                item = QTreeWidgetItem(["Rejected file", "—", "—", ""])
                self._received_files.append(item)
                self.table.addTopLevelItem(item)
        if result.ok:
            outcome, progress_color = "ok", GREEN
        elif result.stored:
            outcome, progress_color = "unknown", YELLOW
        else:
            outcome, progress_color = "error", RED
        self._apply_item_status(item, outcome)
        for column in range(4):
            item.setToolTip(column, result.message)
        item.setData(3, Qt.AccessibleDescriptionRole, result.message)
        if result.stored:
            self._received_count += 1
            self._received_bytes += result.file_size
            self._receive_batch_bytes_received += result.file_size
        self._receive_item = None
        if self._receive_batch_active:
            if result.ok:
                self._receive_batch_confirmed += 1
            self.queue_info.setText(
                f"{self._receive_batch_confirmed}/{len(self._receive_batch_items)} files  ·  "
                f"{_fmt_bytes(self._receive_batch_bytes_received)} / "
                f"{_fmt_bytes(self._receive_batch_bytes_total)}"
            )
        else:
            self._update_receive_summary()
        self.progress.setRange(0, 100)
        self.progress.setStyleSheet(_progress_style(progress_color))
        self.lbl_file.setText(
            f"{index + 1}/{len(self._receive_batch_items)}  {item.text(0)}"
            if self._receive_batch_active
            else item.text(0)
        )
        self.lbl_eta.setText(
            "ETA 00:00"
            if result.ok and not self._receive_batch_active
            else "ETA --:--"
        )
        self.status.setText(
            f"Received {item.text(0)} ({_fmt_bytes(result.file_size)}). "
            "Ready for more files."
            if result.ok and not self._receive_batch_active else result.message
        )
        if not self._receive_stopping and not self._receive_batch_active:
            self._set_conn("ready", "LISTENING")
        self._update_queue_controls()

    def _finish_receiving(self) -> None:
        self._bound_port = None
        if not self._cleanup_thread():
            self._receive_stopping = True
            self.btn_send.setEnabled(False)
            return
        self._receive_stopping = False
        self._set_busy(False)
        self.progress.setRange(0, 100)
        self._update_receive_address()
        if self._close_after_receive:
            self._close_after_receive = False
            QTimer.singleShot(0, self.close)

    def _on_receive_stopped(self, message: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        if self._receive_item is not None:
            self._apply_item_status(self._receive_item, "cancelled")
            self.progress.setStyleSheet(_progress_style(YELLOW))
            self.lbl_eta.setText("ETA --:--")
            self._receive_item = None
        for item in self._receive_batch_items:
            if self._item_status(item) == "pending":
                self._apply_item_status(item, "cancelled")
        self._receive_batch_items = []
        self._receive_batch_active = False
        self._set_conn("idle", "STOPPED")
        self.status.setText(message)
        self._finish_receiving()

    def _on_receive_failed(self, message: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._set_conn("err", "LISTEN FAILED")
        self.status.setText(f"Receiver error: {message}")
        self._finish_receiving()

    def _is_idle(self) -> bool:
        return (
            not self._busy
            and not self._importing
            and not self._probing
            and not self._recovering
            and not self._updating
            and self._thread is None
        )

    def _update_send_enabled(self) -> None:
        """Send only when idle and queue non-empty; Cancel stays available while busy."""
        idle = self._is_idle()
        automatic_probe = (
            self._probing
            and not self._probe_manual
            and not self._busy
            and not self._importing
            and not self._recovering
            and not self._updating
        )
        self.direction.setEnabled(idle or automatic_probe)
        self.btn_folder.setEnabled(idle)
        self.btn_probe.setEnabled(idle and not self._receive_mode)
        self.ip.setEnabled(idle and not self._receive_mode)
        if self._busy:
            self.btn_send.setEnabled(not self._receive_stopping)
        elif self._receive_mode:
            self.btn_send.setEnabled(idle)
        else:
            self.btn_send.setEnabled(
                idle and bool(self._queue) and not self._send_locked
            )

    def _update_queue_controls(self) -> None:
        editable = self._is_idle()
        send_editable = editable and not self._receive_mode
        selected_items = self.table.selectedItems()
        has_sel = bool(selected_items)
        single = len(selected_items) == 1
        selection = (
            selected_items[0].data(0, Qt.ItemDataRole.UserRole) if single else None
        )
        # A leaf moves only inside its exact directory; a directory moves as
        # one complete subtree among siblings.
        can_up = can_down = False
        if send_editable and isinstance(selection, str):
            can_up = _move_queue_selection(list(self._queue), selection, -1)
            can_down = _move_queue_selection(list(self._queue), selection, 1)
        self.btn_add_files.setEnabled(send_editable)
        self.btn_add_folder.setEnabled(send_editable)
        self.btn_remove.setEnabled(send_editable and has_sel)
        self.btn_clear.setEnabled(
            self._can_clear()
            and bool(self._received_files if self._receive_mode else self._queue)
        )
        self.btn_up.setEnabled(send_editable and can_up)
        self.btn_down.setEnabled(send_editable and can_down)
        self.table.setAcceptDrops(send_editable)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._set_send_mode(not busy)
        self._update_send_enabled()
        self._update_queue_controls()

    def _cleanup_thread(self) -> bool:
        thr = self._thread
        if thr is None:
            return True
        if thr.isRunning():
            thr.quit()
            if not thr.wait(3000):
                return False
        self._thread = None
        self._worker = None
        self._xfer_worker = None
        thr.deleteLater()
        return True

    def _start_worker(self, worker: QObject, run_slot) -> None:
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(run_slot)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(lambda thr=thread: self._on_thread_finished(thr))
        self._thread = thread
        self._worker = worker
        thread.start()

    def _on_thread_finished(self, thread: QThread) -> None:
        """Retire references after a worker really exits, including late exits."""
        if self._thread is not thread:
            return
        receiving = isinstance(self._worker, ReceiveWorker)
        self._thread = None
        self._worker = None
        self._xfer_worker = None
        thread.deleteLater()
        if receiving and not self._closing:
            self._finish_receiving()
            return
        if not self._closing:
            if self._importing:
                self._import_progress_timer.stop()
                self._importing = False
                self.progress.setRange(0, 100)
                self.progress.setValue(0)
                self.progress.setStyleSheet(_progress_style(GREEN))
            if self._probing:
                self._probing = False
                self._probe_manual = False
            if self._recovering:
                self._recovering = False
                self._set_send_mode(True)
            if self._updating:
                if self._staged_client is None and not self._pending_update_action:
                    self._finish_update_state()
                else:
                    self._set_updating(False)
            if self._busy:
                self._set_busy(False)
            self._update_send_enabled()
            self._update_queue_controls()
            self._flush_pending_import()

    def _probe(self, *, manual: bool = False) -> None:
        self._ip_probe_timer.stop()
        if (
            self._receive_mode
            or self._thread is not None
            or self._busy
            or self._importing
            or self._probing
            or self._recovering
            or self._updating
        ):
            return
        ip = self._ip()
        if not validate_ip(ip):
            self._set_conn("err", "Server not ready")
            self.status.setText("Enter a valid IP address")
            if manual:
                QMessageBox.critical(self, "IP", "Invalid IP address")
            return
        self._probing = True
        self._probe_manual = manual
        self._update_send_enabled()
        self._update_queue_controls()
        self._set_conn("busy", "Probing…")
        self.status.setText(f"Probing {ip}…")
        worker = ProbeWorker(ip)
        worker.finished.connect(self._on_probe)
        worker.failed.connect(self._on_probe_fail)
        worker.cancelled.connect(self._on_probe_cancelled)
        self._start_worker(worker, worker.run)

    def _on_probe(
        self, result: object, source: ProbeWorker | None = None
    ) -> None:
        if source is None:
            sender = self.sender()
            if not isinstance(sender, ProbeWorker):
                return
            source = sender
        if self._worker is not source or self._receive_mode:
            return
        self._cleanup_thread()
        manual = self._probe_manual
        self._probing = False
        self._probe_manual = False
        self._set_send_mode(True)
        self._update_send_enabled()
        self._update_queue_controls()
        assert isinstance(result, ProbeResult)
        if result.status is ProbeStatus.READY and result.target in {"classic", "next"}:
            self._server_target = result.target
            self._legacy_flow = bool(
                result.capabilities & C.FLOW_CONTROL_CAPABILITIES
            )
            self._server_long_names = C.LONG_NAMES_CAPABILITY in result.capabilities
            self._send_locked = False
            self._set_conn("ready", "Ready")
            mode = (
                " — old ESP firmware: sending in small blocks"
                if self._legacy_flow
                else ""
            )
            self.status.setText(
                f"Ready at {result.ip}:{result.port} ({result.target}){mode}"
            )
            remember_ip(result.ip)
            self._load_history()
            self._refresh_target_rows()
            self._update_send_enabled()
        elif result.status is ProbeStatus.READY:
            self._server_target = None
            self._send_locked = True
            self._set_conn("warn", "Target unknown")
            self.status.setText("Ready server has unknown target; send is locked")
            self._refresh_target_rows()
        elif result.status is ProbeStatus.PORT_CLOSED:
            self._server_target = None
            self._send_locked = True
            self._set_conn("warn", "Probe failed" if manual else "Port unavailable")
            self.status.setText(
                f"Probe failed — {result.message}" if manual else result.message
            )
            self._refresh_target_rows()
        else:
            self._server_target = None
            self._send_locked = True
            self._set_conn("err", "Probe failed" if manual else "Server not ready")
            self.status.setText(
                f"Probe failed — {result.message}" if manual else result.message
            )
            self._refresh_target_rows()
        self._flush_pending_import()

    def _on_probe_fail(
        self, msg: str, source: ProbeWorker | None = None
    ) -> None:
        if source is None:
            sender = self.sender()
            if not isinstance(sender, ProbeWorker):
                return
            source = sender
        if self._worker is not source or self._receive_mode:
            return
        self._cleanup_thread()
        manual = self._probe_manual
        self._probing = False
        self._probe_manual = False
        self._set_send_mode(True)
        self._update_send_enabled()
        self._update_queue_controls()
        self._server_target = None
        self._send_locked = True
        self._refresh_target_rows()
        self._set_conn("err", "Probe failed" if manual else "Server not ready")
        self.status.setText(
            f"Probe failed — {msg}" if manual and msg else (msg or "Server not ready")
        )
        self._flush_pending_import()

    def _on_probe_cancelled(self, source: ProbeWorker | None = None) -> None:
        if source is None:
            sender = self.sender()
            if not isinstance(sender, ProbeWorker):
                return
            source = sender
        if self._worker is not source:
            return
        if self._closing:
            self._cleanup_thread()
            return
        if self._receive_mode:
            return
        self._cleanup_thread()
        self._probing = False
        self._probe_manual = False
        self._set_send_mode(True)
        self._update_send_enabled()
        self._update_queue_controls()
        self._flush_pending_import()

    def _send(self) -> None:
        if (
            self._receive_mode or self._thread is not None or self._busy
            or self._importing or self._probing or self._recovering or self._updating
        ):
            return
        ip = self._ip()
        if not validate_ip(ip):
            QMessageBox.critical(self, "IP", "Invalid IP address")
            return
        if not self._queue:
            return  # Send is disabled when empty
        if self._server_target not in {"classic", "next"}:
            self._send_locked = True
            self.status.setText("Probe the server before sending")
            self._update_send_enabled()
            return
        locals_ = [local for local, _remote in self._queue]
        self._set_busy(True)
        self.progress.show()
        self.progress.setStyleSheet(_progress_style(YELLOW))
        self.progress.setRange(0, 0)
        self.lbl_file.setStyleSheet(
            f"color: {TEXT}; font-weight: 600; background: transparent;"
        )
        self.lbl_file.setText(
            f"Preparing {len(locals_)} {_plural(len(locals_), 'file')}…"
        )
        self.lbl_speed.setText(_fmt_speed(0.0))
        self.lbl_eta.setText("ETA --:--")
        self.lbl_bytes.setText("0 / 0 B")
        self.status.setText("Preparing transfer…")
        self._last_scrolled_row = -1
        self._transfer_has_file_activity = False
        # _queue is already the exact order rendered in the tree. Never
        # silently regroup here: manifest indices and payload order must match
        # what the user sees.
        # Reset per-file indicators for this batch
        remotes = [remote for _local, remote in self._queue]
        self._file_status = {path: "" for path in locals_}
        self._refresh_status_rows()
        worker = TransferWorker(
            ip,
            locals_,
            remote_names=remotes,
            target=self._server_target,
            long_names=self._server_long_names,
        )
        worker.progress_info.connect(self._on_progress_info)
        worker.finished.connect(self._on_done)
        worker.completed_with_errors.connect(self._on_completed_with_errors)
        worker.uncertain.connect(self._on_unknown)
        worker.queue_invalid.connect(self._on_queue_invalid)
        worker.cancelled.connect(self._on_cancelled)
        worker.failed.connect(self._on_fail)
        self._start_worker(worker, worker.run)
        self._xfer_worker = worker

    def _cancel_transfer(self) -> None:
        if self._recovering and isinstance(self._worker, ProbeWorker):
            self._worker.cancel()
            self.btn_send.setEnabled(False)
            self.status.setText("Stopping server check…")
            return
        if self._xfer_worker is not None:
            self._xfer_worker.cancel()
        self.status.setText("Cancelling…")

    def _clear_progress_ui(self) -> None:
        """Reset bar and stats for a new queue or a local planning failure."""
        self.progress.show()
        self.progress.setFixedHeight(PROGRESS_HEIGHT)
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.lbl_file.setStyleSheet(
            f"color: {TEXT}; font-weight: 600; background: transparent;"
        )
        self.lbl_speed.setText(_fmt_speed(0.0))
        self.lbl_eta.setText("ETA --:--")
        self.lbl_bytes.setText("0 / 0 B")

    def _on_progress_info(self, snap: object) -> None:
        assert isinstance(snap, ProgressSnapshot)
        self._set_transfer_connection(snap.phase)
        if self._transfer_has_file_activity and snap.phase == "planning":
            return
        if (
            self._transfer_has_file_activity
            and snap.phase in {"handshaking", "connecting", "preparing"}
        ):
            # A correlated continuation is transport detail, not a new user
            # operation. Preserve the last confirmed global counters while
            # the next manifest connection is acquired.
            self.status.setText("Continuing transfer…")
            return
        if snap.phase == "planning":
            self.progress.setStyleSheet(_progress_style(YELLOW))
            self.progress.setRange(0, 100)
            self.progress.setValue(snap.percent)
        elif snap.phase in {"handshaking", "connecting", "preparing"}:
            self.progress.setStyleSheet(_progress_style(YELLOW))
            self.progress.setRange(0, 0)
        if snap.phase == "file":
            self._transfer_has_file_activity = True
            self.progress.setFixedHeight(PROGRESS_HEIGHT)
            self.progress.setStyleSheet(_progress_style(GREEN))
            self.progress.setRange(0, 100)
            self.progress.setValue(snap.percent)
        if snap.phase == "planning" and snap.file_name and snap.file_index:
            self.lbl_file.setText(
                f"Preparing {snap.file_index}/{snap.file_total}  {snap.file_name}"
            )
        elif snap.phase in {"handshaking", "connecting", "preparing"}:
            if not self.lbl_file.text().startswith("Preparing"):
                self.lbl_file.setText("Preparing transfer…")
        elif snap.file_name and snap.file_index:
            self.lbl_file.setText(
                f"{snap.file_index}/{snap.file_total}  {snap.file_name}"
            )
        elif snap.phase:
            self.lbl_file.setText(snap.phase.capitalize())
        if snap.phase == "planning":
            self.lbl_speed.setText("Checking")
            self.lbl_eta.setText("ETA --:--")
        else:
            self.lbl_speed.setText(_fmt_speed(snap.speed_kbs, snap.rx_display))
            self.lbl_eta.setText(f"ETA {_fmt_eta(snap.eta_s)}")
        visible_bytes = (
            snap.bytes_prepared if snap.phase == "planning" else snap.bytes_sent
        )
        self.lbl_bytes.setText(
            f"{_fmt_bytes(visible_bytes)} / {_fmt_bytes(snap.bytes_total)}"
        )
        if snap.phase in {"handshaking", "connecting", "preparing"}:
            self.status.setText("Preparing transfer…")
        elif snap.message:
            self.status.setText(snap.message)
        idx = snap.file_index - 1 if snap.file_index else -1
        if 0 <= idx < len(self._queue):
            local = self._queue[idx][0]
            item = self._find_tree_item(local)
            if item is not None and idx != self._last_scrolled_row:
                self.table.scrollToItem(item)
                self._last_scrolled_row = idx
        # Per-file status column (sending / ok / error)
        if snap.file_status and 0 <= idx < len(self._queue):
            path = self._queue[idx][0]
            prev = self._file_status.get(path, "")
            if prev != snap.file_status:
                self._file_status[path] = snap.file_status
                item = self._find_tree_item(path)
                if item is not None:
                    self._apply_row_status(item, path)

    def _on_done(self, result: object) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        assert isinstance(result, TransferResult)
        self._set_busy(False)
        self._set_conn("ready", "Ready")
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.status.setText(result.message)
        self.lbl_file.setText("Transfer complete")
        self.progress.setValue(100)
        self.lbl_eta.setText("ETA 00:00")
        self.lbl_bytes.setText(
            f"{_fmt_bytes(result.bytes_sent)} / {_fmt_bytes(result.bytes_sent)}"
        )
        self.lbl_speed.setText(_fmt_speed(result.speed_kbs, result.rx_display))
        remember_ip(self._ip())
        self._load_history()

    def _on_completed_with_errors(self, result: object) -> None:
        """Finish a fully processed queue while keeping the confirmed server ready."""
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        assert isinstance(result, TransferResult)
        self._set_busy(False)
        if self._server_target in {"classic", "next"}:
            self._send_locked = False
            self._set_conn("ready", "Ready")
        else:
            self._set_conn("idle", "Server status unknown")
        self.status.setText(result.message)
        self.lbl_file.setText("Completed with errors")
        self.progress.setValue(100)
        self.lbl_eta.setText("ETA 00:00")
        # The final progress snapshot already shows the send-time byte totals.
        self.lbl_speed.setText(_fmt_speed(result.speed_kbs, result.rx_display))
        self._update_send_enabled()
        remember_ip(self._ip())
        self._load_history()
        if not self._confirming_close:
            QMessageBox.warning(self, "BridgeZX", result.message)

    def _on_unknown(self, result: object) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        assert isinstance(result, TransferResult)
        self.progress.hide()
        self.lbl_file.setStyleSheet(
            f"color: {YELLOW}; font-weight: 600; background: transparent;"
        )
        self.lbl_file.setText("File unconfirmed")
        self.lbl_speed.clear()
        self.lbl_eta.clear()
        self.lbl_bytes.clear()
        self.status.setText("File confirmation not received — checking server…")
        for path, status in list(self._file_status.items()):
            if status == "sending":
                self._file_status[path] = "unknown"
        self._refresh_status_rows()
        self._begin_server_check("File unconfirmed")

    def _begin_server_check(self, outcome: str) -> None:
        """Check connectivity after an interrupted terminal transfer outcome."""
        self._recovery_outcome = outcome
        self._send_locked = True
        self._recovering = True
        self._set_busy(False)
        self.btn_probe.setEnabled(False)
        self.ip.setEnabled(False)
        self._set_conn("busy", "Checking server…")
        worker = ProbeWorker(self._ip(), wait_ready=True)
        worker.finished.connect(self._on_recovered)
        worker.failed.connect(self._on_recovery_fail)
        worker.cancelled.connect(self._on_recovery_cancelled)
        self._start_worker(worker, worker.run)
        self._set_send_mode(False)
        self.btn_send.setEnabled(True)

    def _on_recovery_cancelled(self) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._recovering = False
        self.btn_probe.setEnabled(True)
        self.ip.setEnabled(True)
        self._server_target = None
        self._send_locked = True
        outcome = self._recovery_outcome
        self._recovery_outcome = ""
        self._set_conn("idle", "Server status unknown")
        self.status.setText(
            f"{outcome} — server check stopped; use Probe to retry"
            if outcome
            else "Server check stopped — use Probe to retry"
        )
        self._set_send_mode(True)
        self._update_send_enabled()
        self._update_queue_controls()

    def _on_cancelled(self, _msg: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._send_locked = True
        self._set_busy(False)
        self._set_conn("busy", "Checking server…")
        self.progress.show()
        self._clear_progress_ui()
        self.lbl_file.setStyleSheet(
            f"color: {TEXT}; font-weight: 600; background: transparent;"
        )
        self.lbl_file.clear()
        self.status.setText("Transfer cancelled — checking server…")
        for path, _remote in self._queue:
            status = self._file_status.get(path, "")
            if status == "ok":
                continue
            if status in {"sending", "unknown", "pending"}:
                self._file_status[path] = "cancelled"
            else:
                self._file_status[path] = ""
        self._refresh_status_rows()
        if not self._confirming_close:
            QMessageBox.information(self, "BridgeZX", "Transfer cancelled")
        if self._closing:
            return
        self._begin_server_check("Transfer cancelled")

    def _on_recovered(self, result: object) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._recovering = False
        self._set_send_mode(True)
        self.btn_probe.setEnabled(True)
        self.ip.setEnabled(True)
        assert isinstance(result, ProbeResult)
        outcome = self._recovery_outcome
        if result.status is ProbeStatus.READY and result.target in {"classic", "next"}:
            self._server_target = result.target
            self._legacy_flow = bool(
                result.capabilities & C.FLOW_CONTROL_CAPABILITIES
            )
            self._server_long_names = C.LONG_NAMES_CAPABILITY in result.capabilities
            self._send_locked = False
            self._set_conn("ready", "Ready")
            self.status.setText(
                f"{outcome} — server ready"
                if outcome
                else f"Ready at {result.ip}:{result.port}"
            )
            self._refresh_target_rows()
        else:
            self._server_target = None
            self._send_locked = True
            self._set_conn("err", "Server not ready")
            self.status.setText(
                f"{outcome} — server not ready; use Probe to retry"
                if outcome
                else "Server not ready — use Probe to retry"
            )
            self._refresh_target_rows()
        self._recovery_outcome = ""
        self._update_send_enabled()
        self._update_queue_controls()

    def _on_recovery_fail(self, msg: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._recovering = False
        self._set_send_mode(True)
        self.btn_probe.setEnabled(True)
        self.ip.setEnabled(True)
        self._set_conn("err", "Server not ready")
        self._server_target = None
        self._send_locked = True
        outcome = self._recovery_outcome
        self.status.setText(
            f"{outcome} — server not ready; use Probe to retry"
            if outcome
            else (msg or "Server not ready — use Probe to retry")
        )
        self._recovery_outcome = ""
        self._refresh_target_rows()
        self._update_send_enabled()
        self._update_queue_controls()

    def _on_queue_invalid(self, msg: str) -> None:
        """Report a local planning failure without invalidating a confirmed Probe."""
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._set_busy(False)
        if self._server_target in {"classic", "next"}:
            self._set_conn("ready", "Ready")
        else:
            self._set_conn("idle", "Idle")
        self.status.setText(f"Queue not sent — {msg}")
        self.lbl_file.setText("Queue needs attention")
        self._clear_progress_ui()
        for path, status in list(self._file_status.items()):
            if status == "sending":
                self._file_status[path] = ""
        self._refresh_status_rows()
        action = "Review the affected file and try again."
        if not self._confirming_close:
            QMessageBox.warning(
                self,
                "Queue",
                f"{msg}\n\n{action} No new probe is required.",
            )

    def _on_fail(self, msg: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._set_busy(False)
        self._server_target = None
        self._send_locked = True
        if "port " in msg.lower() and "unavailable" in msg.lower():
            self._set_conn("warn", "Port unavailable")
        else:
            self._set_conn("idle", "Server status unknown")
        self.status.setText(msg)
        self.lbl_file.setText("Error")
        for path, st in list(self._file_status.items()):
            if st == "sending":
                self._file_status[path] = "error"
        self._refresh_target_rows()
        self._refresh_status_rows()
        if not self._confirming_close:
            QMessageBox.critical(self, "BridgeZX", msg)
        if not self._transfer_has_file_activity:
            self._clear_progress_ui()
            self.lbl_file.clear()
            self.status.setText("Probe the server before sending")

    def _about(self) -> None:
        AboutDialog(self).exec()

    def _set_updating(self, updating: bool) -> None:
        self._updating = updating
        self.status.setStyleSheet(_status_style(active=updating))
        if not updating:
            self._reset_update_progress()
        can_probe = not self._receive_mode and not updating and not self._busy and not self._probing
        self.btn_probe.setEnabled(can_probe)
        self.ip.setEnabled(can_probe)
        self._update_send_enabled()
        self._update_queue_controls()

    def _begin_update_progress(self, label: str) -> None:
        self._update_progress_active = True
        self.progress.show()
        self.progress.setAccessibleName("Update progress")
        self.progress.setStyleSheet(_progress_style(YELLOW))
        self.progress.setRange(0, 0)
        self.lbl_file.setStyleSheet(
            f"color: {TEXT}; font-weight: 600; background: transparent;"
        )
        self.lbl_file.setText(label)
        self.lbl_speed.setText("")
        self.lbl_eta.setText("")
        self.lbl_bytes.setText("")

    def _on_update_message(self, message: str) -> None:
        self.status.setText(message)
        if self._update_progress_active:
            self.progress.setStyleSheet(_progress_style(YELLOW))
            self.progress.setRange(0, 0)
            self.lbl_bytes.setText("")

    def _on_update_download_progress(self, written: int, total: int) -> None:
        if not self._update_progress_active or total <= 0:
            return
        written = max(0, min(written, total))
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.progress.setRange(0, 1000)
        self.progress.setValue((written * 1000) // total)
        self.lbl_bytes.setText(f"{_fmt_bytes(written)} / {_fmt_bytes(total)}")

    def _reset_update_progress(self) -> None:
        if not self._update_progress_active:
            return
        self._update_progress_active = False
        self.progress.setAccessibleName("Transfer progress")
        self.progress.setStyleSheet(_progress_style(GREEN))
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.lbl_file.setText("")
        self.lbl_speed.setText(_fmt_speed(0.0))
        self.lbl_eta.setText("ETA --:--")
        self.lbl_bytes.setText("0 / 0 B")

    def _start_update_check(self) -> bool:
        if (
            self._updating
            or self._busy
            or self._importing
            or self._probing
            or self._recovering
            or self._thread is not None
        ):
            return False
        if self._receive_mode:
            # The update flow also probes the ZX; use its connection controls.
            with QSignalBlocker(self.direction):
                self.direction.setCurrentIndex(0)
            self._on_direction_changed(0)
            self._ip_probe_timer.stop()
        self._pending_import_paths.clear()
        if (
            self._pending_update_action
            and self._staged_client is not None
            and (
                self._pending_update_action == "activate-client"
                or self._pending_update_ip == self._ip()
            )
        ):
            self._set_updating(True)
            QTimer.singleShot(0, self._resume_pending_update)
            return True
        discard_staged_client(self._staged_client)
        self._update_release = None
        self._update_plan = None
        self._staged_client = None
        self._update_client_manual = False
        self._update_force_server = False
        self._pending_update_action = ""
        self._loader_receipt = None
        self._update_server_state = "none"
        self._set_updating(True)
        self._start_release_check()
        return True

    def _finish_update_state(self, *, keep_staged: bool = False) -> None:
        if not keep_staged:
            discard_staged_client(self._staged_client)
        self._update_target = None
        self._update_release = None
        self._update_plan = None
        self._staged_client = None
        self._update_client_manual = False
        self._update_force_server = False
        self._pending_update_action = ""
        self._loader_receipt = None
        self._update_server_state = "none"
        self._set_updating(False)

    def _retain_staged_update(self, action: str, message: str) -> None:
        """Unlock the UI while retaining a verified client package for retry."""
        self._pending_update_action = action
        self._pending_update_ip = self._ip()
        self._close_after_update = False
        self._set_updating(False)
        self.status.setText(message)

    def _close_if_requested(self) -> None:
        if self._close_after_update and self._staged_client is None:
            self._close_after_update = False
            QTimer.singleShot(0, self.close)

    def _finish_requested_close(self) -> bool:
        """Honor an explicit close after update work reaches a safe boundary."""
        if not self._close_after_update or self._staged_client is not None:
            return False
        self._finish_update_state()
        self._close_if_requested()
        return True

    def _defer_completed_update_cleanup(
        self, cleanups: tuple[CompletedUpdateCleanup, ...]
    ) -> None:
        known = {(item.backup, item.stage) for item in self._completed_update_cleanups}
        for cleanup in cleanups:
            key = (cleanup.backup, cleanup.stage)
            if key not in known:
                self._completed_update_cleanups.append(cleanup)
                known.add(key)

    def _cleanup_completed_client_updates(self) -> None:
        cleanups = self._completed_update_cleanups
        self._completed_update_cleanups = []
        for cleanup in cleanups:
            cleanup_completed_update(cleanup)

    def _resume_pending_update(self) -> None:
        action = self._pending_update_action
        self._pending_update_action = ""
        if action == "activate-client":
            self._activate_staged_client()
        elif action == "verify-server":
            self._start_staged_server_verification()
        elif action == "retry-server":
            self._start_server_update()
        else:
            self._on_update_failed("error", "Pending update state was lost")

    def _start_release_check(self) -> None:
        self.status.setText("Checking GitHub for BridgeZX updates…")
        worker = UpdateWorker()
        worker.checked.connect(self._on_update_checked)
        worker.failed.connect(self._on_update_failed)
        worker.cancelled.connect(self._on_update_cancelled)
        self._start_worker(worker, worker.run)

    @staticmethod
    def _probe_protocol(result: ProbeResult, release: Release) -> str | None:
        if release.protocol in result.capabilities:
            return release.protocol
        protocols = []
        for capability in result.capabilities:
            try:
                key = protocol_key(capability)
            except UpdateError:
                continue
            protocols.append((key, capability))
        return max(protocols, default=(0, None))[1]

    def _start_update_probe(self) -> None:
        self.status.setText("Checking the connected Spectrum server…")
        worker = ProbeWorker(self._ip())
        worker.finished.connect(self._on_update_probe)
        worker.failed.connect(self._on_update_probe_failed)
        worker.cancelled.connect(self._on_update_probe_cancelled)
        self._start_worker(worker, worker.run)

    def _on_update_probe_failed(self, message: str) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        self._offer_update_plan(None, server_note=message)

    def _on_update_probe(self, result: object) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        assert isinstance(result, ProbeResult)
        identified = bool(
            result.target in {"classic", "next"}
            and result.version
            and (result.status is ProbeStatus.READY or result.generation == 2)
        )
        if identified:
            self._update_target = result.target
            self._offer_update_plan(result)
        else:
            self._offer_update_plan(None, server_note=result.message)

    def _on_update_probe_cancelled(self) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        if self._finish_requested_close():
            return
        self._finish_update_state()
        self.status.setText("Update cancelled")

    def _on_update_checked(self, result: object) -> None:
        self._cleanup_thread()
        if self._finish_requested_close():
            return
        assert isinstance(result, Release)
        self._update_release = result
        if validate_ip(self._ip()):
            self._start_update_probe()
        else:
            self._offer_update_plan(
                None,
                server_note="Enter a valid server IP to include its update",
            )

    def _offer_update_plan(
        self,
        probe_result: ProbeResult | None,
        *,
        server_note: str = "",
    ) -> None:
        release = self._update_release
        if release is None:
            self._on_update_failed("error", "Release metadata was lost")
            return
        target = probe_result.target if probe_result is not None else None
        version = probe_result.version if probe_result is not None else None
        protocol = (
            self._probe_protocol(probe_result, release)
            if probe_result is not None
            else None
        )
        try:
            plan = plan_updates(
                release,
                __version__,
                current_protocol=WIRE_PROTOCOL,
                server_target=target,
                server_version=version,
                server_protocol=protocol,
            )
        except UpdateError as exc:
            self._on_update_failed("unavailable", str(exc))
            return
        self._update_plan = plan
        self._update_target = target
        if plan.blocked:
            self._on_update_failed("unavailable", plan.blocked_reason)
            return

        if target is not None and target not in release.servers:
            self._on_update_failed(
                "unavailable",
                f"Latest release has no compatible {self._target_label(target)} payload",
            )
            return

        if self._closing or self._confirming_close:
            self._finish_update_state()
            return
        if not plan.available:
            server_spec = release.servers.get(target or "")
            can_reinstall = bool(
                server_spec
                and version
                and version_key(server_spec.version) == version_key(version)
            )
            if can_reinstall:
                try:
                    asset_for_target(release, target or "")
                except UpdateError:
                    can_reinstall = False
            if can_reinstall:
                contents = "loader and payload" if server_spec.package else "payload"
                answer = update_message(
                    self,
                    "No newer update was found",
                    f"Client: {__version__}\n"
                    f"{self._target_label(target)} server: {version}\n\n"
                    f"Reinstall the current server {contents}?",
                    buttons=QMessageBox.Yes | QMessageBox.No,
                    default=QMessageBox.No,
                )
                if answer == QMessageBox.Yes:
                    self._update_force_server = True
                    self._confirm_update_plan(server_note=server_note)
                    return
            self._finish_update_state()
            if target is not None:
                detail = (
                    f"Desktop client: {__version__}\n"
                    f"{self._target_label(target)} server: {version}"
                )
                if plan.client_note:
                    detail += f"\n\nClient update not included: {plan.client_note}"
                    heading = "No applicable update was found"
                    self.status.setText(
                        "Server is up to date; client update is unavailable here."
                    )
                else:
                    heading = "BridgeZX is up to date"
                    self.status.setText(
                        "BridgeZX client and connected server are up to date."
                    )
            else:
                detail = f"Desktop client: {__version__}"
                if plan.client_note:
                    detail += f"\n\nClient update not included: {plan.client_note}"
                if server_note:
                    detail += f"\n\nServer not checked: {server_note}"
                heading = (
                    "Client update unavailable"
                    if plan.client_note
                    else "No client update was found"
                )
                self.status.setText(
                    "Client update is unavailable on this platform."
                    if plan.client_note
                    else "No client update found; server was not checked."
                )
            update_message(self, heading, detail)
            return

        self._update_client_manual = bool(
            plan.client_available and not is_packaged_client()
        )
        if plan.paired and self._update_client_manual:
            self._on_update_failed(
                "unavailable",
                "A paired protocol update requires the packaged desktop client; "
                "install that client before updating the Spectrum server",
            )
            return
        self._confirm_update_plan(server_note=server_note)

    @staticmethod
    def _target_label(target: str | None) -> str:
        return {"classic": "ZX/classic", "next": "Next"}.get(target, "Spectrum")

    def _server_update_selected(self) -> bool:
        return bool(
            self._update_plan
            and (self._update_plan.server_available or self._update_force_server)
        )

    def _confirm_update_plan(self, *, server_note: str = "") -> None:
        plan = self._update_plan
        if plan is None:
            self._on_update_failed("error", "Update plan was lost")
            return
        actions: list[str] = []
        if plan.client_available:
            assert plan.release.client is not None
            mode = "manual install" if self._update_client_manual else "automatic restart"
            actions.append(
                f"Desktop client: {plan.client_current} → "
                f"{plan.release.client.version} ({mode})"
            )
        elif plan.client_note:
            actions.append(f"Desktop client not included: {plan.client_note}")
        if self._server_update_selected():
            server = plan.release.servers.get(plan.server_target or "")
            if server is None:
                self._on_update_failed("unavailable", "Server release is incomplete")
                return
            actions.append(
                f"{self._target_label(plan.server_target)} server: "
                f"{plan.server_current} → {server.version} "
                f"({'loader and payload' if server.package else 'payload only'})"
            )
            if server.package:
                actions.append("Run the receiver from its system drive to install the loader.")
        if server_note and plan.server_target is None:
            actions.append(f"Server not included: {server_note}")

        automatic = (plan.client_available and not self._update_client_manual) or (
            self._server_update_selected()
        )
        if not automatic:
            self._finish_update_state()
            self.status.setText(
                f"BridgeZX client {plan.release.client.version} is available."
            )
            update_message(
                self,
                "Client update available",
                "\n".join(actions)
                + "\n\nDownload the packaged application from:\n"
                "https://github.com/IgnacioMonge/BridgeZX/releases/latest",
            )
            return

        if self._closing or self._confirming_close:
            self._finish_update_state()
            return
        detail = "\n".join(actions)
        if plan.client_available and not self._update_client_manual:
            detail += "\n\nBridgeZX will verify the package and restart automatically."
        answer = update_message(
            self,
            "Apply BridgeZX update?",
            detail,
            buttons=QMessageBox.Yes | QMessageBox.No,
            default=QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            self._finish_update_state()
            self.status.setText("Update cancelled before download.")
            return
        if plan.client_available and not self._update_client_manual:
            self._start_client_stage()
        else:
            self._start_server_update()

    def _start_client_stage(self) -> None:
        release = self._update_release
        if release is None:
            self._on_update_failed("error", "Release metadata was lost")
            return
        self._begin_update_progress("Desktop client package")
        self.status.setText("Preparing the desktop client update…")
        worker = ClientUpdateWorker(release)
        worker.progress.connect(self._on_update_message)
        worker.download_progress.connect(self._on_update_download_progress)
        worker.finished.connect(self._on_client_staged)
        worker.failed.connect(self._on_update_failed)
        worker.cancelled.connect(self._on_update_cancelled)
        self._start_worker(worker, worker.run)

    def _on_client_staged(self, result: object) -> None:
        self._cleanup_thread()
        assert isinstance(result, StagedClientUpdate)
        if self._closing:
            discard_staged_client(result)
            return
        if self._close_after_update:
            discard_staged_client(result)
            self._finish_requested_close()
            return
        self._staged_client = result
        if self._server_update_selected():
            self._start_server_update()
        else:
            self._activate_staged_client()

    def _expected_update_capabilities(self) -> frozenset[str]:
        release = self._update_release
        required = {release.protocol if release else WIRE_PROTOCOL}
        if self._loader_receipt:
            required.add(self._loader_receipt)
        return frozenset(required)

    def _start_staged_server_verification(self) -> None:
        if (
            self._staged_client is None
            or self._update_release is None
            or self._update_target not in {"classic", "next"}
            or not validate_ip(self._ip())
        ):
            self._on_update_failed("error", "Pending server verification state was lost")
            return
        self._begin_update_progress("Spectrum server verification")
        self.status.setText("Checking the updated Spectrum server again…")
        worker = ProbeWorker(
            self._ip(),
            wait_ready=True,
            required_capabilities=self._expected_update_capabilities(),
        )
        worker.finished.connect(self._on_staged_server_verified)
        worker.failed.connect(self._on_staged_server_verification_failed)
        worker.cancelled.connect(self._on_staged_server_verification_cancelled)
        self._start_worker(worker, worker.run)

    def _on_staged_server_verified(self, result: object) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        assert isinstance(result, ProbeResult)
        release = self._update_release
        target = self._update_target
        server = release.servers.get(target or "") if release is not None else None
        version_matches = False
        if server is not None and result.version:
            try:
                version_matches = version_key(result.version) == version_key(
                    server.version
                )
            except UpdateError:
                version_matches = False
        loader_matches = not self._loader_receipt or self._loader_receipt in result.capabilities
        if (
            result.status is ProbeStatus.READY
            and result.target == target
            and version_matches
            and loader_matches
        ):
            self._update_server_state = "confirmed"
            self.status.setText("Server update confirmed; restarting the desktop client…")
            self._activate_staged_client()
            return
        if result.target == target and result.version and not (version_matches and loader_matches):
            self._update_server_state = "failed"
            reason = (
                "The Spectrum did not confirm the loader installation."
                if version_matches else "The Spectrum still reports its previous server version."
            )
            message = (
                f"{reason} The verified client package was kept. Check for updates "
                "again to retry the server without downloading the client."
            )
            self._retain_staged_update("retry-server", message)
            if not self._confirming_close:
                update_message(
                    self,
                    "Server update not applied",
                    f"{result.message}\n\n{message}",
                    icon=QMessageBox.Warning,
                )
            return
        self._update_server_state = "unknown"
        message = (
            "Server state is still unconfirmed; the verified client package was kept. "
            "Check for updates again to retry verification without downloading it."
        )
        self._retain_staged_update("verify-server", message)
        if not self._confirming_close:
            update_message(
                self,
                "Server update still unconfirmed",
                f"{result.message}\n\n{message}",
                icon=QMessageBox.Warning,
            )

    def _on_staged_server_verification_failed(self, message: str) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        self._update_server_state = "unknown"
        status = (
            "Server verification failed; the verified client package was kept. "
            "Check for updates again to retry."
        )
        self._retain_staged_update("verify-server", status)
        if not self._confirming_close:
            update_message(
                self,
                "Server verification failed",
                f"{message}\n\n{status}",
                icon=QMessageBox.Warning,
            )

    def _on_staged_server_verification_cancelled(self) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        if self._finish_requested_close():
            return
        if self._staged_client is not None:
            status = (
                "Server verification cancelled; the verified client package was kept. "
                "Check for updates again to retry."
            )
            self._retain_staged_update("verify-server", status)
            return
        self._finish_update_state()
        self.status.setText("Server verification cancelled")

    def _start_server_update(self) -> None:
        plan = self._update_plan
        release = self._update_release
        target = self._update_target
        if plan is None or release is None or target not in {"classic", "next"}:
            self._on_update_failed("unavailable", "No compatible server was identified")
            return
        if not validate_ip(self._ip()):
            self._on_update_failed("unavailable", "Enter a valid server IP first")
            return
        self._update_server_state = "pending"
        self._begin_update_progress("Spectrum server package")
        self.status.setText("Starting Spectrum server update…")
        worker = UpdateWorker(ip=self._ip(), release=release, target=target)
        worker.progress.connect(self._on_update_message)
        worker.download_progress.connect(self._on_update_download_progress)
        worker.finished.connect(self._on_update_finished)
        worker.failed.connect(self._on_update_failed)
        worker.cancelled.connect(self._on_update_cancelled)
        self._start_worker(worker, worker.run)

    def _activate_staged_client(self) -> None:
        staged = self._staged_client
        if staged is None:
            self._on_update_failed("error", "Prepared client update was lost")
            return
        if not self._closing and not self._confirming_close:
            update_message(
                self,
                "Restarting BridgeZX",
                f"Client {staged.version} was downloaded and verified. "
                "BridgeZX will now restart to complete the update.",
            )
        if self._staged_client is not staged or self._closing:
            return
        self.status.setText("Waiting for the desktop installer…")
        worker = ClientInstallerWorker(staged)
        worker.accepted.connect(self._on_installer_accepted)
        worker.failed.connect(self._on_installer_failed)
        self._start_worker(worker, worker.run)

    def _on_installer_failed(self, message: str) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        context = "The Spectrum server is already updated. " if self._update_server_state == "confirmed" else ""
        status = (
            f"{context}The desktop client could not restart. The verified package "
            "was kept. Check for updates again to retry."
        )
        self._retain_staged_update("activate-client", status)
        if not self._confirming_close:
            update_message(
                self,
                "Client restart pending",
                f"{message}\n\n{status}",
                icon=QMessageBox.Warning,
            )

    def _on_installer_accepted(self) -> None:
        self._cleanup_thread()
        self._finish_update_state(keep_staged=True)
        application = QApplication.instance()
        if application is not None:
            application.quit()

    def _on_update_finished(self, result: object) -> None:
        self._cleanup_thread()
        if self._closing:
            return
        assert isinstance(result, TransferResult)
        if self._finish_requested_close():
            return
        if result.ok:
            self._update_server_state = "confirmed"
            if self._staged_client is not None:
                self.status.setText("Server updated; restarting the desktop client…")
                self._activate_staged_client()
                return
            manual_client = self._update_client_manual
            client_version = (
                self._update_release.client.version
                if self._update_release and self._update_release.client
                else ""
            )
            server_spec = (
                self._update_release.servers.get(self._update_target or "")
                if self._update_release is not None
                else None
            )
            package_installed = bool(server_spec and server_spec.package)
            self._finish_update_state()
            self._server_target = None
            self._send_locked = True
            self._refresh_target_rows()
            self.status.setText("Server update applied and restart confirmed.")
            if package_installed:
                detail = (
                    "The server accepted the loader and payload, restarted, and "
                    "reported the expected model and version."
                )
            else:
                detail = (
                    "The server accepted the payload, restarted, and reported the expected "
                    "model and version."
                )
            if manual_client:
                detail += (
                    f"\n\nClient {client_version} is also available, but this source "
                    "installation must be updated manually."
                )
            if not self._confirming_close:
                update_message(self, "Update completed", detail)
            closing_pending = self._close_after_update or self._closing
            self._close_if_requested()
            if not closing_pending:
                self._probe()
        elif result.outcome_unknown:
            self._loader_receipt = result.loader_receipt
            self._update_server_state = "unknown"
            self._send_locked = True
            self._server_target = None
            self._set_conn("warn", "Server status unknown")
            self._refresh_target_rows()
            if self._staged_client is not None:
                message = (
                    "Server outcome is unknown; the desktop client was not activated "
                    "and its verified package was kept. Check for updates again to "
                    "retry server verification without downloading it."
                )
                self._retain_staged_update("verify-server", message)
                if not self._confirming_close:
                    update_message(
                        self,
                        "Server update outcome unknown",
                        f"{result.message}\n\n{message}",
                        icon=QMessageBox.Warning,
                    )
                return
            self._finish_update_state()
            text = f"Update outcome unknown: {result.message}"
            self.status.setText(text)
            if not self._confirming_close:
                update_message(
                    self,
                    "Update outcome unknown",
                    result.message,
                    icon=QMessageBox.Warning,
                )
            self._close_if_requested()
        else:
            self._update_server_state = "failed"
            self._send_locked = True
            self._server_target = None
            self._set_conn("idle", "Server status unknown")
            self._refresh_target_rows()
            if self._staged_client is not None:
                paired = bool(self._update_plan and self._update_plan.paired)
                action = "retry-server" if paired else "activate-client"
                message = (
                    "Server update failed; the paired desktop package was kept. "
                    "Check for updates again to retry the server."
                    if paired
                    else "Server update failed; the independent desktop package was "
                    "kept. Check for updates again to install it without downloading."
                )
                self._retain_staged_update(action, message)
                if not self._confirming_close:
                    update_message(
                        self,
                        "Partial update",
                        f"{result.message}\n\n{message}",
                        icon=QMessageBox.Warning,
                    )
                return
            self._finish_update_state()
            text = f"Update failed: {result.message}"
            self.status.setText(text)
            if not self._confirming_close:
                update_message(
                    self,
                    "Update failed",
                    result.message,
                    icon=QMessageBox.Critical,
                )
            self._close_if_requested()

    def _on_update_failed(self, kind: str, message: str) -> None:
        self._cleanup_thread()
        if self._closing or self._finish_requested_close():
            return
        if kind == "network":
            text = f"Network error while checking for updates: {message}"
        elif kind == "unavailable":
            text = f"Update unavailable: {message}"
        else:
            text = f"Update failed: {message}"
        if self._staged_client is not None and self._server_update_selected():
            self._update_server_state = "failed"
            paired = bool(self._update_plan and self._update_plan.paired)
            action = "retry-server" if paired else "activate-client"
            next_step = (
                "retry the server"
                if paired
                else "install the independent desktop client"
            )
            status = (
                f"{text} The verified desktop package was kept; check for updates "
                f"again to {next_step}."
            )
            self._retain_staged_update(action, status)
            if not self._confirming_close:
                update_message(
                    self,
                    "Server update pending",
                    status,
                    icon=QMessageBox.Warning,
                )
            return
        self._finish_update_state()
        self.status.setText(text)
        icon = (
            None
            if kind == "unavailable"
            else QMessageBox.Warning
            if kind == "network"
            else QMessageBox.Critical
        )
        if not self._confirming_close:
            update_message(
                self,
                "Update unavailable" if kind == "unavailable" else "Update failed",
                text,
                icon=icon,
            )
        self._close_if_requested()

    def _on_update_cancelled(self, message: str) -> None:
        self._cleanup_thread()
        if self._closing or self._finish_requested_close():
            return
        if self._staged_client is not None:
            status = (
                "Update cancelled; the verified desktop package was kept. "
                "Check for updates again to retry the server."
            )
            self._retain_staged_update("retry-server", status)
            if not self._confirming_close:
                update_message(
                    self,
                    "Update cancelled",
                    status,
                    icon=QMessageBox.Warning,
                )
            return
        self._finish_update_state()
        self.status.setText(message or "Update cancelled")
        self._close_if_requested()

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if self._confirming_close:
            event.ignore()
            return
        active_worker = self._worker
        worker_running = self._thread is not None and self._thread.isRunning()
        if isinstance(active_worker, ClientInstallerWorker):
            # Keep ownership of the stage until the helper accepts or fails.
            self._close_after_update = True
            event.ignore()
            return
        if (
            isinstance(active_worker, ReceiveWorker)
            and self._thread is not None and self._bound_port is None
        ):
            # A filesystem call can outlive a close request on an offline share.
            self._close_after_receive = True
            self._stop_receiving()
            event.ignore()
            return
        if isinstance(active_worker, TransferWorker) and worker_running:
            self._confirming_close = True
            try:
                answer = update_message(
                    self,
                    "Cancel transfer and quit?",
                    "The current transfer has not finished. Closing BridgeZX will "
                    "cancel it. Files already confirmed remain on the SD card.",
                    title="BridgeZX",
                    icon=QMessageBox.Warning,
                    buttons=QMessageBox.Yes | QMessageBox.No,
                    default=QMessageBox.No,
                )
            finally:
                self._confirming_close = False
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            active_worker = self._worker
            worker_running = self._thread is not None and self._thread.isRunning()
            if isinstance(active_worker, ClientInstallerWorker):
                self._close_after_update = True
                event.ignore()
                return
            if (
                isinstance(active_worker, ReceiveWorker)
                and self._thread is not None and self._bound_port is None
            ):
                self._close_after_receive = True
                self._stop_receiving()
                event.ignore()
                return
        self._closing = True
        self._pending_import_paths.clear()
        self._import_progress_timer.stop()
        cancel = getattr(active_worker, "cancel", None)
        if isinstance(active_worker, (UpdateWorker, ClientUpdateWorker)) and (
            worker_running
        ):
            self._close_after_update = True
            if callable(cancel):
                cancel()
            self.status.setText("Cancelling update safely…")
            self._closing = False
            event.ignore()
            return
        if isinstance(active_worker, ReceiveWorker) and worker_running:
            self._stop_receiving()
        elif callable(cancel):
            cancel()
        if not self._cleanup_thread():
            self._closing = False
            event.ignore()
            return
        if isinstance(active_worker, ReceiveWorker):
            self._bound_port = None
        if isinstance(active_worker, ClientUpdateWorker):
            discard_staged_client(active_worker.staged)
        discard_staged_client(self._staged_client)
        self._staged_client = None
        self._cleanup_completed_client_updates()
        event.accept()


def _cleanup_failed_update_async(notice) -> None:  # type: ignore[no-untyped-def]
    threading.Thread(
        target=cleanup_failed_update,
        args=(notice,),
        daemon=True,
        name="bridgezx-failed-update-cleanup",
    ).start()


def main() -> None:
    if sys.platform.startswith("linux"):
        import os

        # Hint GTK-themed decorations and native GTK dialogs before QPA starts.
        os.environ.setdefault("GTK_THEME", "Adwaita:dark")
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("BridgeZX")
    app.setOrganizationName("BridgeZX")
    app.setApplicationVersion(__version__)
    icon = _app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    apply_dark_palette(app)
    win = MainWindow()
    if not icon.isNull():
        win.setWindowIcon(icon)
    apply_dark_title_bar(win)
    win.show()
    app.aboutToQuit.connect(win._cleanup_completed_client_updates)

    def _reconcile_startup_updates() -> None:
        completed_update = acknowledge_client_update()
        protected = (completed_update,) if completed_update is not None else ()
        win._defer_completed_update_cleanup(
            reconcile_client_update_artifacts(
                protected=protected,
                background_cleanup=True,
            )
        )
        if win._closing:
            win._cleanup_completed_client_updates()

    QTimer.singleShot(0, _reconcile_startup_updates)
    failed_update = consume_client_update_error()
    if failed_update is not None:
        QTimer.singleShot(
            0,
            lambda notice=failed_update: update_message(
                win,
                "Client update rolled back",
                notice.message,
                icon=QMessageBox.Warning,
            ),
        )
        QTimer.singleShot(
            3000,
            lambda notice=failed_update: _cleanup_failed_update_async(notice),
        )
    QTimer.singleShot(0, win._probe_initial_ip)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
