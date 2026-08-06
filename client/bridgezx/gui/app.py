"""BridgeZX multiplatform desktop client — Qt (PySide6).

Modern dark UI for macOS, Windows, and Linux.
Same LAIN v2 engine as the CLI.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QObject, QMimeData, QSize, QUrl, QLocale
from PySide6.QtGui import (
    QAction,
    QColor,
    QPalette,
    QIcon,
    QPixmap,
    QPainter,
    QPaintEvent,
    QMouseEvent,
    QDragEnterEvent,
    QDropEvent,
)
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .mosaic import paint_mosaic_banner

from .. import __version__
from .. import constants as C
from ..config import load_config, remember_ip
from ..names import format_spectrum_size, normalize_filename, resolve_filename_collisions
from ..transfer import (
    ProgressSnapshot,
    ProbeResult,
    ProbeStatus,
    TransferResult,
    _abort_socket,
    collect_paths,
    probe,
    send_queue,
    validate_ip,
    wait_until_ready,
)
from ..updates import (
    Release,
    UpdateCheck,
    UpdateError,
    UpdateNetworkError,
    apply_update,
    asset_for_target,
    check_latest_release,
)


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
MONO_FONT = {"win32": "Consolas", "darwin": "Menlo"}.get(sys.platform, "monospace")


def _style_native_window(app: QApplication, window: QWidget) -> None:
    if app.platformName() != "cocoa":
        return

    import ctypes
    from ctypes.util import find_library

    objc = ctypes.CDLL(find_library("objc"))
    pointer = ctypes.c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
    objc.objc_getClass.restype = objc.sel_registerName.restype = pointer
    send = ctypes.CFUNCTYPE(pointer, pointer, pointer)(("objc_msgSend", objc))
    send_object = ctypes.CFUNCTYPE(pointer, pointer, pointer, pointer)(
        ("objc_msgSend", objc)
    )
    send_string = ctypes.CFUNCTYPE(pointer, pointer, pointer, ctypes.c_char_p)(
        ("objc_msgSend", objc)
    )
    send_color = ctypes.CFUNCTYPE(
        pointer,
        pointer,
        pointer,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_double,
    )(("objc_msgSend", objc))
    send_bool = ctypes.CFUNCTYPE(None, pointer, pointer, ctypes.c_bool)(
        ("objc_msgSend", objc)
    )

    appearance_name = send_string(
        objc.objc_getClass(b"NSString"),
        objc.sel_registerName(b"stringWithUTF8String:"),
        b"NSAppearanceNameDarkAqua",
    )
    appearance = send_object(
        objc.objc_getClass(b"NSAppearance"),
        objc.sel_registerName(b"appearanceNamed:"),
        appearance_name,
    )
    ns_app = send(
        objc.objc_getClass(b"NSApplication"),
        objc.sel_registerName(b"sharedApplication"),
    )
    if ns_app and appearance:
        send_object(ns_app, objc.sel_registerName(b"setAppearance:"), appearance)

    ns_view = pointer(int(window.winId()))
    ns_window = send(ns_view, objc.sel_registerName(b"window"))
    red, green, blue, alpha = QColor(BG).getRgbF()
    background = send_color(
        objc.objc_getClass(b"NSColor"),
        objc.sel_registerName(b"colorWithSRGBRed:green:blue:alpha:"),
        red,
        green,
        blue,
        alpha,
    )
    if ns_window:
        if appearance:
            send_object(ns_window, objc.sel_registerName(b"setAppearance:"), appearance)
        if background:
            send_object(
                ns_window,
                objc.sel_registerName(b"setBackgroundColor:"),
                background,
            )
        send_bool(
            ns_window,
            objc.sel_registerName(b"setTitlebarAppearsTransparent:"),
            True,
        )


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


def _fmt_bytes(n: int) -> str:
    locale = QLocale()
    if n < 1024:
        return f"{locale.toString(n)} B"
    if n < 1024 * 1024:
        return f"{locale.toString(n / 1024, 'f', 1)} KB"
    return f"{locale.toString(n / (1024 * 1024), 'f', 2)} MB"


def _fmt_speed(kbs: float) -> str:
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


# --------------------------------------------------------------------------- workers
class ProbeWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, ip: str, *, wait_ready: bool = False) -> None:
        super().__init__()
        self.ip = ip
        self.wait_ready = wait_ready
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            if self._cancel:
                return
            if self.wait_ready:
                result = wait_until_ready(self.ip, cancel=lambda: self._cancel)
            else:
                result = probe(self.ip, cancel=lambda: self._cancel)
            if not self._cancel:
                self.finished.emit(result)
        except Exception as exc:  # noqa: BLE001
            if not self._cancel:
                self.failed.emit(str(exc))


class TransferWorker(QObject):
    progress = Signal(str)
    progress_info = Signal(object)
    finished = Signal(object)
    uncertain = Signal(object)
    failed = Signal(str)
    cancelled = Signal(str)

    def __init__(self, ip: str, paths: list[str]) -> None:
        super().__init__()
        self.ip = ip
        self.paths = paths
        self._cancel = False
        self._active_sock: list = []  # live socket for hard cancel

    def cancel(self) -> None:
        self._cancel = True
        for sock in list(self._active_sock):
            _abort_socket(sock)

    def run(self) -> None:
        def on_progress(msg: str) -> None:
            self.progress.emit(msg)

        def on_info(snap: ProgressSnapshot) -> None:
            self.progress_info.emit(snap)

        try:
            result = send_queue(
                self.ip,
                self.paths,
                progress=on_progress,
                progress_info=on_info,
                cancel=lambda: self._cancel,
                active_sock=self._active_sock,
            )
            if result.outcome_unknown:
                self.uncertain.emit(result)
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


class UpdateWorker(QObject):
    progress = Signal(str)
    checked = Signal(object)
    finished = Signal(object)
    failed = Signal(str, str)

    def __init__(
        self,
        *,
        ip: str = "",
        release: Release | None = None,
        target: str = "",
        current_version: str | None = None,
    ) -> None:
        super().__init__()
        self.ip = ip
        self.release = release
        self.target = target
        self.current_version = current_version

    def run(self) -> None:
        try:
            if self.release is None:
                self.checked.emit(
                    check_latest_release(self.current_version, target=self.target)
                )
                return
            result = apply_update(
                self.ip,
                self.release,
                self.target,
                progress=self.progress.emit,
            )
            self.finished.emit(result)
        except UpdateNetworkError as exc:
            self.failed.emit("network", str(exc))
        except UpdateError as exc:
            self.failed.emit("unavailable", str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit("error", str(exc))


# --------------------------------------------------------------------------- UI helpers
def card(parent: QWidget) -> QFrame:
    f = QFrame(parent)
    f.setObjectName("card")
    f.setStyleSheet(
        f"#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}"
    )
    return f


def btn(text: str, primary: bool = False, danger: bool = False) -> QPushButton:
    b = QPushButton(text)
    if primary:
        bg, hover = ACCENT, ACCENT_HOVER
    elif danger:
        bg, hover = RED, RED_HOVER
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
    b.setStyleSheet(
        f"""
        QPushButton {{
            background: {bg}; color: white; border: none; border-radius: 8px;
            padding: 10px 18px; font-weight: 600;
        }}
        QPushButton:hover {{ background: {hover}; }}
        QPushButton:disabled {{ background: {BORDER}; color: {TEXT_DIM}; }}
        """
    )
    return b


def update_message(
    parent: QWidget,
    heading: str,
    detail: str = "",
    *,
    icon: QMessageBox.Icon | None = None,
    buttons: QMessageBox.StandardButton = QMessageBox.Ok,
    default: QMessageBox.StandardButton = QMessageBox.Ok,
) -> int:
    """Show a consistently readable update dialog on every desktop."""
    box = QMessageBox(parent)
    box.setWindowTitle("BridgeZX Server Update")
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
    box.setStandardButtons(buttons)
    box.setDefaultButton(default)
    box.setStyleSheet(
        "QLabel#qt_msgbox_label, QLabel#qt_msgbox_informativelabel {"
        "  min-width: 380px; qproperty-alignment: AlignLeft;"
        "}"
        "QPushButton { min-width: 110px; padding: 6px 16px; }"
    )
    return box.exec()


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


# --------------------------------------------------------------------------- Mosaic header (Windows parity)
class MosaicHeader(QWidget):
    """Full-width banner: procedural Spectrum mosaic + title (click → About)."""

    clicked = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        height: int = 70,
        title: str = "BridgeZX",
        subtitle: str | None = "Universal Multifile Downloader for ZX Spectrum",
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
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.NoFocus)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("About BridgeZX")

    def paintEvent(self, event: QPaintEvent) -> None:  # type: ignore[override]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        paint_mosaic_banner(
            p,
            self.rect(),
            title=self._title,
            subtitle=self._subtitle,
            title_pt=self._title_pt,
            subtitle_pt=self._subtitle_pt,
            title_x=18 if self.height() >= 70 else 12,
            title_y=(6 if sys.platform == "darwin" else 0) if self.height() >= 70 else 10,
            subtitle_x=22,
            subtitle_y=(44 if sys.platform == "darwin" else 50) if self.height() >= 70 else 36,
            border_color=QColor(BORDER),
        )
        p.end()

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
                'Based on LAIN by Alex Nihirash · '
                '<a href="https://github.com/nihirash/Lain" '
                'style="color:#3dd6f5;text-decoration:none;">Lain</a>',
                dim=True,
            )
        )
        fl.addWidget(
            _lab(
                '(C) 2025-2026 M. Ignacio Monge Garcia · '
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



class DropTable(QTableWidget):
    """Queue table that accepts file/folder drops."""

    paths_dropped = Signal(list)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def,override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        paths: list[str] = []
        for url in event.mimeData().urls():
            if url.isLocalFile():
                paths.append(url.toLocalFile())
        if paths:
            self.paths_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            event.ignore()


# --------------------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"BridgeZX {__version__}")
        self.resize(920, 680)
        self.setMinimumSize(800, 560)
        self.setAcceptDrops(True)

        if sys.platform == "darwin":
            help_menu = self.menuBar().addMenu("&Help")
            self.action_about = QAction("About BridgeZX", self)
            self.action_about.setMenuRole(QAction.MenuRole.AboutRole)
            self.action_about.triggered.connect(self._about)
            help_menu.addAction(self.action_about)

        self._queue: list[str] = []
        self._file_status: dict[str, str] = {}  # path -> pending|sending|ok|error|unknown
        self._thread: QThread | None = None
        self._worker: QObject | None = None
        self._xfer_worker: TransferWorker | None = None
        self._closing = False
        self._probing = False
        self._probe_manual = False
        self._recovering = False
        self._updating = False
        self._update_target: str | None = None
        self._send_locked = False
        self._busy = False
        self._send_mode = True
        self._last_scrolled_row = -1
        self._sort_column: int | None = None
        self._sort_order = Qt.SortOrder.AscendingOrder

        root = QWidget()
        self.setCentralWidget(root)
        root.setStyleSheet(f"background: {BG}; color: {TEXT};")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header banner — same procedural mosaic as Windows client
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

        lab = QLabel("Connection")
        lab.setStyleSheet(
            f"font-weight: 600; color: {TEXT}; background: transparent;"
        )
        cl.addWidget(lab)
        ip_lab = QLabel("IP")
        ip_lab.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        cl.addWidget(ip_lab)

        ip_wrap = QFrame()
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
        ip_lab.setBuddy(self.ip)
        self.ip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.ip.setStyleSheet(
            f"""
            QComboBox {{
                background: transparent; color: {TEXT}; border: none;
                padding: 8px 2px; font-family: "{MONO_FONT}";
            }}
            QComboBox::drop-down {{ border: none; width: 20px; }}
            QComboBox QAbstractItemView {{
                background: {SURFACE2}; color: {TEXT};
                selection-background-color: {ACCENT}; border: 1px solid {BORDER};
            }}
            """
        )
        ip_row.addWidget(self.ip, 1)
        port = QLabel(":6144")
        port.setStyleSheet(
            f"color: {TEXT_DIM}; background: transparent; "
            f'font-family: "{MONO_FONT}";'
        )
        ip_row.addWidget(port)
        cl.addWidget(ip_wrap, 0)
        self.btn_probe = btn("Probe")
        self.btn_probe.clicked.connect(lambda: self._probe(manual=True))
        cl.addWidget(self.btn_probe)
        cl.addStretch(1)
        self.conn_tip = QLabel("Idle")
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

        # Queue card
        qcard = card(root)
        ql = QVBoxLayout(qcard)
        ql.setContentsMargins(12, 10, 12, 10)
        qhead = QHBoxLayout()
        qt = QLabel("Transfer queue")
        qt.setStyleSheet(
            f"font-weight: 600; color: {TEXT}; background: transparent;"
        )
        qhead.addWidget(qt)
        hint = QLabel("  ·  drop files or folders here")
        hint.setStyleSheet(f"color: {TEXT_DIM}; background: transparent;")
        qhead.addWidget(hint)
        qhead.addStretch()
        self.queue_info = QLabel("0 files  ·  0 B")
        self.queue_info.setStyleSheet(f"color: {TEXT_DIM};")
        qhead.addWidget(self.queue_info)
        ql.addLayout(qhead)

        self.table = DropTable(0, 4)
        self.table.setAccessibleName("Transfer queue")
        self.table.setAccessibleDescription(
            "Files queued for transfer, including Spectrum name, size, and status"
        )
        headers = ["Local file", "On Spectrum", "Size", "Status"]
        self.table.setHorizontalHeaderLabels(headers)
        for column, text in enumerate(headers):
            self.table.horizontalHeaderItem(column).setData(
                Qt.ItemDataRole.AccessibleTextRole, text
            )
        table_header = self.table.horizontalHeader()
        table_header.setSectionResizeMode(0, QHeaderView.Stretch)
        table_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table_header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        table_header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        table_header.setSectionsClickable(True)
        table_header.setSortIndicatorShown(False)
        table_header.sectionClicked.connect(self._sort_queue_by_column)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.paths_dropped.connect(self._add_paths)
        self.table.itemSelectionChanged.connect(self._update_queue_controls)
        self.table.setStyleSheet(
            f"""
            QTableWidget {{
                background: {SURFACE2}; color: {TEXT}; border: 1px solid {BORDER};
                border-radius: 8px; gridline-color: {BORDER};
            }}
            QHeaderView::section {{
                background: {SURFACE}; color: {TEXT_DIM}; border: none;
                padding: 8px; font-weight: 600;
            }}
            QTableWidget::item:selected {{ background: {ACCENT}; color: white; }}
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
        self.btn_add_folder = btn("Add folder…")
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
        self.btn_up.setAccessibleName("Move selected file up")
        self.btn_up.setToolTip("Move selected file up")
        self.btn_up.setFixedWidth(40)
        self.btn_up.clicked.connect(lambda: self._move(-1))
        qbtns.addWidget(self.btn_up)
        self.btn_down = btn("↓")
        self.btn_down.setAccessibleName("Move selected file down")
        self.btn_down.setToolTip("Move selected file down")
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

        self.progress = QProgressBar()
        self.progress.setAccessibleName("Transfer progress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(12)
        self.progress.setStyleSheet(
            f"""
            QProgressBar {{
                background: {SURFACE2}; border: none; border-radius: 6px;
            }}
            QProgressBar::chunk {{
                background: {GREEN}; border-radius: 6px;
            }}
            """
        )
        pl.addWidget(self.progress)

        stats = QHBoxLayout()
        self.lbl_file = QLabel("")
        self.lbl_file.setAccessibleName("Current file")
        self.lbl_file.setStyleSheet(
            f"color: {TEXT}; font-weight: 600; background: transparent;"
        )
        stats.addWidget(self.lbl_file, 1)
        self.lbl_speed = QLabel(_fmt_speed(0.0))
        self.lbl_speed.setAccessibleName("Transfer speed")
        self.lbl_speed.setStyleSheet(
            f'color: {TEXT_DIM}; background: transparent; font-family: "{MONO_FONT}";'
        )
        stats.addWidget(self.lbl_speed)
        self.lbl_eta = QLabel("ETA --:--")
        self.lbl_eta.setAccessibleName("Estimated time remaining")
        self.lbl_eta.setStyleSheet(
            f'color: {TEXT_DIM}; background: transparent; font-family: "{MONO_FONT}";'
        )
        stats.addWidget(self.lbl_eta)
        self.lbl_bytes = QLabel("0 / 0 B")
        self.lbl_bytes.setAccessibleName("Bytes transferred")
        self.lbl_bytes.setStyleSheet(
            f'color: {TEXT_DIM}; background: transparent; font-family: "{MONO_FONT}";'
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
        self.status.setStyleSheet(
            f"color: {TEXT_DIM}; background: transparent; border: none; padding: 0;"
        )
        self.status.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        act.addWidget(self.status, 1)
        self.btn_send = btn("Send queue", primary=True)
        self.btn_send.setMinimumWidth(120)
        self.btn_send.clicked.connect(self._send_or_cancel)
        act.addWidget(self.btn_send, 0, Qt.AlignVCenter)
        pl.addLayout(act)
        layout.addWidget(pcard)

        self._load_history()
        self._update_send_enabled()
        self._update_queue_controls()
        self.ip.setFocus()

    # ------------------------------------------------------------------ drag on window
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._add_paths(paths)
            event.acceptProposedAction()

    # ------------------------------------------------------------------ data
    def _load_history(self) -> None:
        cfg = load_config()
        hist = [str(x) for x in (cfg.get("ip_history") or [])]
        last = str(cfg.get("last_ip") or "")
        cur = self.ip.currentText().strip()
        self.ip.blockSignals(True)
        self.ip.clear()
        self.ip.addItems(hist)
        if cur:
            self.ip.setEditText(cur)
        elif last:
            self.ip.setEditText(last)
        elif hist:
            self.ip.setEditText(hist[0])
        self.ip.blockSignals(False)

    def _ip(self) -> str:
        return self.ip.currentText().strip()

    def _set_conn(self, level: str, tip: str) -> None:
        colors = {
            "ok": ACCENT,
            "ready": ACCENT,
            "connected": GREEN,
            "err": RED,
            "warn": YELLOW,
            "busy": ACCENT,
            "idle": TEXT_DIM,
        }
        self.dot.setStyleSheet(
            f"color: {colors.get(level, TEXT_DIM)}; font-size: 14px; background: transparent;"
        )
        self.conn_tip.setText(tip)

    def _set_idle(self) -> None:
        self._set_conn("idle", "Idle")
        if not self._busy:
            self.status.setText("Idle — add files or drop them to begin")

    def _status_label(self, status: str) -> tuple[str, QColor]:
        """Human label + color for per-file transfer status."""
        st = (status or "").lower()
        if st == "sending":
            return "● Sending", QColor(ACCENT)
        if st == "ok":
            return "✓ OK", QColor(GREEN)
        if st == "error":
            return "✗ Error", QColor(RED)
        if st == "unknown":
            return "? Unknown", QColor(YELLOW)
        return "—", QColor(TEXT_DIM)

    def _apply_row_status(self, row: int, path: str) -> None:
        label, color = self._status_label(self._file_status.get(path, ""))
        item = QTableWidgetItem(label)
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        item.setForeground(color)
        item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, 3, item)
        # Tint local filename for quick scan (match Windows queue cues)
        name_item = self.table.item(row, 0)
        if name_item is not None:
            st = (self._file_status.get(path) or "").lower()
            if st == "ok":
                name_item.setForeground(QColor(GREEN))
            elif st == "error":
                name_item.setForeground(QColor(RED))
            elif st == "sending":
                name_item.setForeground(QColor(ACCENT))
            elif st == "unknown":
                name_item.setForeground(QColor(YELLOW))
            else:
                name_item.setForeground(QColor(TEXT))

    def _refresh_queue(self) -> None:
        self._apply_queue_sort()
        # Drop status entries for paths no longer in the queue
        qset = set(self._queue)
        self._file_status = {k: v for k, v in self._file_status.items() if k in qset}
        names = resolve_filename_collisions(self._queue)
        self.table.setRowCount(len(self._queue))
        total = 0
        for r, path in enumerate(self._queue):
            p = Path(path)
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            total += size
            self.table.setItem(r, 0, QTableWidgetItem(p.name))
            self.table.setItem(r, 1, QTableWidgetItem(names.get(path, normalize_filename(p))))
            self.table.setItem(r, 2, QTableWidgetItem(format_spectrum_size(size)))
            for c in range(3):
                it = self.table.item(r, c)
                if it:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self._apply_row_status(r, path)
        count = QLocale().toString(len(self._queue))
        self.queue_info.setText(f"{count} files  ·  {_fmt_bytes(total)}")
        self._update_send_enabled()
        self._update_queue_controls()
        if not self._queue and not self._busy:
            self._set_idle()

    def _apply_queue_sort(self) -> None:
        if self._updating:
            return
        column = self._sort_column
        if column is None:
            return
        names = resolve_filename_collisions(self._queue)
        if column == 0:
            key = lambda path: Path(path).name.casefold()
        elif column == 1:
            key = lambda path: names.get(path, normalize_filename(Path(path))).casefold()
        else:
            def key(path: str) -> int:
                try:
                    return Path(path).stat().st_size
                except OSError:
                    return 0
        self._queue.sort(
            key=key,
            reverse=self._sort_order == Qt.SortOrder.DescendingOrder,
        )

    def _sort_queue_by_column(self, column: int) -> None:
        if (
            column not in (0, 1, 2)
            or self._busy
            or self._recovering
            or self._updating
        ):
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
        header = self.table.horizontalHeader()
        header.setSortIndicator(column, self._sort_order)
        header.setSortIndicatorShown(True)
        self._refresh_queue()

    def _add_paths(self, paths: list[str]) -> None:
        if self._busy or self._recovering or self._updating:
            return
        try:
            expanded = collect_paths(paths)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Queue", str(exc))
            return
        added = 0
        for p in expanded:
            s = str(p.resolve())
            if s not in self._queue:
                self._queue.append(s)
                added += 1
        if len(self._queue) > C.MAX_QUEUE_FILES:
            self._queue = self._queue[: C.MAX_QUEUE_FILES]
            QMessageBox.information(
                self, "Queue", f"Queue capped at {C.MAX_QUEUE_FILES} files."
            )
        self._refresh_queue()
        if added:
            self.status.setText(f"Added {added} file(s) to queue")
            self._probe()

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files", str(Path.home()))
        if paths:
            self._add_paths(paths)

    def _add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Add folder", str(Path.home()))
        if path:
            self._add_paths([path])

    def _remove_selected(self) -> None:
        if self._busy or self._recovering or self._updating:
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self._queue):
                del self._queue[r]
        self._refresh_queue()

    def _clear_queue(self) -> None:
        if self._busy or self._recovering or self._updating:
            return
        self._queue.clear()
        self._file_status.clear()
        self._clear_progress_ui()
        self.lbl_file.clear()
        self._refresh_queue()

    def _move(self, delta: int) -> None:
        if self._busy or self._recovering or self._updating:
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if len(rows) != 1:
            return
        i = rows[0]
        j = i + delta
        if j < 0 or j >= len(self._queue):
            return
        self._sort_column = None
        self.table.horizontalHeader().setSortIndicatorShown(False)
        self._queue[i], self._queue[j] = self._queue[j], self._queue[i]
        self._refresh_queue()
        self.table.selectRow(j)

    # ------------------------------------------------------------------ actions
    def _set_send_mode(self, send_mode: bool) -> None:
        self._send_mode = send_mode
        if send_mode:
            self.btn_send.setText("Send queue")
            self.btn_send.setStyleSheet(
                f"""
                QPushButton {{
                    background: {ACCENT}; color: white; border: none; border-radius: 8px;
                    padding: 10px 18px; font-weight: 600;
                }}
                QPushButton:hover {{ background: {ACCENT_HOVER}; }}
                QPushButton:disabled {{ background: {BORDER}; color: {TEXT_DIM}; }}
                """
            )
        else:
            self.btn_send.setText("Cancel")
            self.btn_send.setStyleSheet(
                f"""
                QPushButton {{
                    background: {RED}; color: white; border: none; border-radius: 8px;
                    padding: 10px 18px; font-weight: 600;
                }}
                QPushButton:hover {{ background: {RED_HOVER}; }}
                QPushButton:disabled {{ background: {BORDER}; color: {TEXT_DIM}; }}
                """
            )

    def _send_or_cancel(self) -> None:
        if self._send_mode:
            self._send()
        else:
            self._cancel_transfer()

    def _update_send_enabled(self) -> None:
        """Send only when idle and queue non-empty; Cancel stays available while busy."""
        if self._busy:
            self.btn_send.setEnabled(True)  # Cancel
        else:
            self.btn_send.setEnabled(
                bool(self._queue)
                and not self._probing
                and not self._recovering
                and not self._updating
                and not self._send_locked
            )

    def _update_queue_controls(self) -> None:
        editable = not self._busy and not self._recovering and not self._updating
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        self.btn_add_files.setEnabled(editable)
        self.btn_add_folder.setEnabled(editable)
        self.btn_remove.setEnabled(editable and bool(rows))
        self.btn_clear.setEnabled(editable and bool(self._queue))
        self.btn_up.setEnabled(editable and len(rows) == 1 and rows[0] > 0)
        self.btn_down.setEnabled(
            editable and len(rows) == 1 and rows[0] < len(self._queue) - 1
        )
        self.table.setAcceptDrops(editable)
        self.setAcceptDrops(editable)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for w in (self.btn_probe, self.ip):
            w.setEnabled(not busy)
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
        self._thread = thread
        self._worker = worker
        thread.start()

    def _probe(self, *, manual: bool = False) -> None:
        if self._busy or self._probing or self._recovering or self._updating:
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
        self.btn_probe.setEnabled(False)
        self.ip.setEnabled(False)
        self._update_send_enabled()
        self._set_conn("busy", "Probing…")
        self.status.setText(f"Probing {ip}…")
        worker = ProbeWorker(ip)
        worker.finished.connect(self._on_probe)
        worker.failed.connect(self._on_probe_fail)
        self._start_worker(worker, worker.run)

    def _on_probe(self, result: object) -> None:
        self._cleanup_thread()
        manual = self._probe_manual
        self._probing = False
        self._probe_manual = False
        self.btn_probe.setEnabled(not self._busy)
        self.ip.setEnabled(not self._busy)
        self._update_send_enabled()
        if not self._queue and not manual:
            self._set_idle()
            return
        assert isinstance(result, ProbeResult)
        if result.status is ProbeStatus.READY:
            self._send_locked = False
            self._set_conn("ready", "Ready")
            self.status.setText(f"Ready at {result.ip}:{result.port}")
            remember_ip(result.ip)
            self._load_history()
            self._update_send_enabled()
        elif result.status is ProbeStatus.PORT_CLOSED:
            self._set_conn("warn", "Probe failed" if manual else "Port unavailable")
            self.status.setText(
                f"Probe failed — {result.message}" if manual else result.message
            )
        else:
            self._set_conn("err", "Probe failed" if manual else "Server not ready")
            self.status.setText(
                f"Probe failed — {result.message}" if manual else result.message
            )

    def _on_probe_fail(self, msg: str) -> None:
        self._cleanup_thread()
        manual = self._probe_manual
        self._probing = False
        self._probe_manual = False
        self.btn_probe.setEnabled(not self._busy)
        self.ip.setEnabled(not self._busy)
        self._update_send_enabled()
        if not self._queue and not manual:
            self._set_idle()
            return
        self._set_conn("err", "Server not ready")
        self.status.setText(msg or "Server not ready")

    def _send(self) -> None:
        if self._busy or self._updating:
            return
        ip = self._ip()
        if not validate_ip(ip):
            QMessageBox.critical(self, "IP", "Invalid IP address")
            return
        if not self._queue:
            return  # Send is disabled when empty
        self.progress.setValue(0)
        self.lbl_file.setText("Starting…")
        self.lbl_speed.setText(_fmt_speed(0.0))
        self.lbl_eta.setText("ETA --:--")
        self.lbl_bytes.setText("0 / 0 B")
        self.status.setText("Starting transfer…")
        self._last_scrolled_row = -1
        # Reset per-file indicators for this batch
        self._file_status = {path: "" for path in self._queue}
        self._refresh_queue()
        self._set_busy(True)
        self._set_conn("ready", "Sending…")
        worker = TransferWorker(ip, list(self._queue))
        worker.progress.connect(self._on_progress)
        worker.progress_info.connect(self._on_progress_info)
        worker.finished.connect(self._on_done)
        worker.uncertain.connect(self._on_unknown)
        worker.cancelled.connect(self._on_cancelled)
        worker.failed.connect(self._on_fail)
        self._start_worker(worker, worker.run)
        self._xfer_worker = worker

    def _cancel_transfer(self) -> None:
        if self._xfer_worker is not None:
            self._xfer_worker.cancel()
        self.status.setText("Cancelling…")

    def _clear_progress_ui(self) -> None:
        """Reset bar + stats after cancellation, error, or queue reset."""
        self.progress.setValue(0)
        self.lbl_speed.setText(_fmt_speed(0.0))
        self.lbl_eta.setText("ETA --:--")
        self.lbl_bytes.setText("0 / 0 B")

    def _on_progress(self, msg: str) -> None:
        self.status.setText(msg)

    def _on_progress_info(self, snap: object) -> None:
        assert isinstance(snap, ProgressSnapshot)
        if snap.phase in {"manifest", "file"}:
            self._set_conn("connected", "Connected")
        self.progress.setValue(snap.percent)
        if snap.file_name and snap.file_index:
            self.lbl_file.setText(
                f"{snap.file_index}/{snap.file_total}  {snap.file_name}"
            )
        elif snap.phase:
            self.lbl_file.setText(snap.phase.capitalize())
        self.lbl_speed.setText(_fmt_speed(snap.speed_kbs))
        self.lbl_eta.setText(f"ETA {_fmt_eta(snap.eta_s)}")
        self.lbl_bytes.setText(
            f"{_fmt_bytes(snap.bytes_sent)} / {_fmt_bytes(snap.bytes_total)}"
        )
        if snap.message:
            self.status.setText(snap.message)
        idx = snap.file_index - 1 if snap.file_index else -1
        if 0 <= idx < len(self._queue) and idx != self._last_scrolled_row:
            item = self.table.item(idx, 0)
            if item is not None:
                self.table.scrollToItem(item)
                self._last_scrolled_row = idx
        # Per-file status column (sending / ok / error)
        if snap.file_status and 0 <= idx < len(self._queue):
            path = self._queue[idx]
            prev = self._file_status.get(path, "")
            if prev != snap.file_status:
                self._file_status[path] = snap.file_status
                self._apply_row_status(idx, path)

    def _on_done(self, result: object) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        assert isinstance(result, TransferResult)
        self._set_busy(False)
        self._set_conn("ready", "Ready")
        self.status.setText(result.message)
        self.lbl_file.setText("Transfer complete")
        self.progress.setValue(100)
        self.lbl_eta.setText("ETA 00:00")
        self.lbl_bytes.setText(
            f"{_fmt_bytes(result.bytes_sent)} / {_fmt_bytes(result.bytes_sent)}"
        )
        if result.elapsed_s > 0:
            self.lbl_speed.setText(_fmt_speed(result.bytes_sent / result.elapsed_s / 1024))
        remember_ip(self._ip())
        self._load_history()

    def _on_unknown(self, result: object) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        assert isinstance(result, TransferResult)
        self._send_locked = True
        self._set_busy(False)
        self._set_conn("warn", "Outcome unknown")
        self.status.setText(result.message)
        self.lbl_file.setText("Outcome unknown")
        self._clear_progress_ui()
        for path, status in list(self._file_status.items()):
            if status == "sending":
                self._file_status[path] = "unknown"
        self._refresh_queue()

    def _on_cancelled(self, msg: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._send_locked = True
        self._recovering = True
        self._set_busy(False)
        self.btn_probe.setEnabled(False)
        self.ip.setEnabled(False)
        self._set_conn("busy", "Recovering…")
        self.status.setText("Waiting for server…")
        self.lbl_file.setText("Cancelled")
        self._clear_progress_ui()
        # Mark the file that was mid-transfer so the queue still shows the outcome
        for path, st in list(self._file_status.items()):
            if st == "sending":
                self._file_status[path] = "error"
        self._refresh_queue()
        worker = ProbeWorker(self._ip(), wait_ready=True)
        worker.finished.connect(self._on_recovered)
        worker.failed.connect(self._on_recovery_fail)
        self._start_worker(worker, worker.run)

    def _on_recovered(self, result: object) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._recovering = False
        self.btn_probe.setEnabled(True)
        self.ip.setEnabled(True)
        assert isinstance(result, ProbeResult)
        if result.status is ProbeStatus.READY:
            self._send_locked = False
            self._set_conn("ready", "Ready")
            self.status.setText(f"Ready at {result.ip}:{result.port}")
        else:
            self._set_conn("err", "Server not ready")
            self.status.setText("Server not ready — use Probe to retry")
        self._update_send_enabled()
        self._update_queue_controls()

    def _on_recovery_fail(self, msg: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._recovering = False
        self.btn_probe.setEnabled(True)
        self.ip.setEnabled(True)
        self._set_conn("err", "Server not ready")
        self.status.setText(msg or "Server not ready — use Probe to retry")
        self._update_send_enabled()
        self._update_queue_controls()

    def _on_fail(self, msg: str) -> None:
        if self._closing:
            self._cleanup_thread()
            return
        self._cleanup_thread()
        self._set_busy(False)
        if "port " in msg.lower() and "unavailable" in msg.lower():
            self._set_conn("warn", "Port unavailable")
        else:
            self._set_conn("err", "Server not ready")
        self.status.setText(msg)
        self.lbl_file.setText("Error")
        self._clear_progress_ui()
        for path, st in list(self._file_status.items()):
            if st == "sending":
                self._file_status[path] = "error"
        if self._file_status:
            self._refresh_queue()
        QMessageBox.critical(self, "BridgeZX", msg)

    def _about(self) -> None:
        AboutDialog(self).exec()

    def _set_updating(self, updating: bool) -> None:
        self._updating = updating
        self.btn_probe.setEnabled(not updating and not self._busy and not self._probing)
        self.ip.setEnabled(not updating and not self._busy and not self._probing)
        self._update_send_enabled()
        self._update_queue_controls()

    def _start_update_check(self) -> bool:
        if (
            self._updating
            or self._busy
            or self._probing
            or self._recovering
            or self._thread is not None
        ):
            return False
        self._set_updating(True)
        self.status.setText("Identifying connected BridgeZX server…")
        worker = ProbeWorker(self._ip())
        worker.finished.connect(self._on_update_probe)
        worker.failed.connect(lambda message: self._on_update_failed("network", message))
        self._start_worker(worker, worker.run)
        return True

    def _finish_update_state(self) -> None:
        self._update_target = None
        self._set_updating(False)

    def _start_release_check(self, current_version: str | None) -> None:
        self.status.setText("Checking GitHub for server updates…")
        worker = UpdateWorker(
            current_version=current_version, target=self._update_target or ""
        )
        worker.checked.connect(self._on_update_checked)
        worker.failed.connect(self._on_update_failed)
        self._start_worker(worker, worker.run)

    def _on_update_probe(self, result: object) -> None:
        self._cleanup_thread()
        assert isinstance(result, ProbeResult)
        if result.status is not ProbeStatus.READY:
            self._on_update_failed("unavailable", result.message)
            return
        if result.target is not None and result.version is not None:
            self._update_target = result.target
            self.status.setText(
                f"Connected {result.target} server {result.version}; checking updates…"
            )
            self._start_release_check(result.version)
            return

        update_message(
            self,
            "Legacy server detected",
            "This server does not report its model or version, so update availability "
            "cannot be determined.\n\nChoose the connected machine to perform a "
            "one-time bootstrap update.",
        )
        self._update_target = self._choose_update_target()
        if self._update_target is None:
            self._finish_update_state()
            self.status.setText("Legacy bootstrap cancelled before download.")
            return
        self._start_release_check(None)

    def _on_update_checked(self, result: object) -> None:
        self._cleanup_thread()
        assert isinstance(result, UpdateCheck)
        target = self._update_target
        if target is None:
            self._on_update_failed("unavailable", "Server target is unknown")
            return
        try:
            asset_for_target(result.release, target)
        except UpdateError as exc:
            if not result.available:
                self._finish_update_state()
                text = (
                    f"Server payload is up to date (latest {result.release.version})."
                )
                self.status.setText(text)
                update_message(
                    self,
                    "No newer server release was found",
                    f"Installed version: {result.current_version}\n"
                    f"Latest release: {result.release.version}\n\n"
                    "No compatible payload is available for reinstallation.",
                )
                return
            self._on_update_failed("unavailable", str(exc))
            return
        if not result.available:
            answer = update_message(
                self,
                "No newer server release was found",
                f"Installed version: {result.current_version}\n"
                f"Latest release: {result.release.version}\n\n"
                "Install it anyway?",
                buttons=QMessageBox.Yes | QMessageBox.No,
                default=QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self._finish_update_state()
                text = (
                    f"Server payload is up to date (latest {result.release.version})."
                )
                self.status.setText(text)
                return
        if not validate_ip(self._ip()):
            self._on_update_failed("unavailable", "Enter a valid server IP first")
            return
        target_label = "ZX/classic" if target == "classic" else "Next"
        answer = update_message(
            self,
            "Apply server update?",
            f"Target: {target_label}\nRelease: {result.release.version}\n\n"
            "Apply update? (Check ZX/Next connection)",
            buttons=QMessageBox.Yes | QMessageBox.No,
            default=QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            self._finish_update_state()
            self.status.setText("Update cancelled before download.")
            return
        self.status.setText("Starting server update…")
        worker = UpdateWorker(ip=self._ip(), release=result.release, target=target)
        worker.progress.connect(self.status.setText)
        worker.checked.connect(self._on_update_checked)
        worker.finished.connect(self._on_update_finished)
        worker.failed.connect(self._on_update_failed)
        self._start_worker(worker, worker.run)

    def _choose_update_target(self) -> str | None:
        prompt = QMessageBox(self)
        prompt.setWindowTitle("BridgeZX Server Update")
        app_icon = _app_icon()
        if not app_icon.isNull():
            prompt.setIconPixmap(app_icon.pixmap(QSize(48, 48)))
        prompt.setText("Choose the connected machine")
        prompt.setInformativeText(
            "The legacy server cannot identify itself. Select the machine currently "
            f"listening at {self._ip()}."
        )
        prompt.setStyleSheet(
            "QLabel#qt_msgbox_label, QLabel#qt_msgbox_informativelabel {"
            "  min-width: 380px; qproperty-alignment: AlignLeft;"
            "}"
            "QPushButton { min-width: 110px; padding: 6px 16px; }"
        )
        classic = prompt.addButton("ZX/classic", QMessageBox.AcceptRole)
        next_button = prompt.addButton("Next", QMessageBox.AcceptRole)
        prompt.addButton(QMessageBox.Cancel)
        prompt.exec()
        clicked = prompt.clickedButton()
        if clicked is classic:
            return "classic"
        if clicked is next_button:
            return "next"
        return None

    def _on_update_finished(self, result: object) -> None:
        self._cleanup_thread()
        self._finish_update_state()
        assert isinstance(result, TransferResult)
        if result.ok:
            text = "Server update applied and restart confirmed."
            self.status.setText(text)
            update_message(
                self,
                "Update completed",
                "The server accepted the payload, restarted, and reported the expected "
                "model and version.",
            )
        elif result.outcome_unknown:
            text = f"Update outcome unknown: {result.message}"
            self.status.setText(text)
            update_message(
                self,
                "Update outcome unknown",
                result.message,
                icon=QMessageBox.Warning,
            )
        else:
            text = f"Update failed: {result.message}"
            self.status.setText(text)
            update_message(
                self,
                "Update failed",
                result.message,
                icon=QMessageBox.Critical,
            )

    def _on_update_failed(self, kind: str, message: str) -> None:
        self._cleanup_thread()
        self._finish_update_state()
        if kind == "network":
            text = f"Network error while checking for updates: {message}"
        elif kind == "unavailable":
            text = f"Update unavailable: {message}"
        else:
            text = f"Update failed: {message}"
        self.status.setText(text)
        icon = (
            None
            if kind == "unavailable"
            else QMessageBox.Warning
            if kind == "network"
            else QMessageBox.Critical
        )
        update_message(
            self,
            "Server update unavailable" if kind == "unavailable" else "Update failed",
            text,
            icon=icon,
        )

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._closing = True
        cancel = getattr(self._worker, "cancel", None)
        if callable(cancel):
            cancel()
        if not self._cleanup_thread():
            self._closing = False
            event.ignore()
            return
        event.accept()


def main() -> None:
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
    _style_native_window(app, win)
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
