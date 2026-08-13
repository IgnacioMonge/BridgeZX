"""Spectrum-coloured mosaic banner (parity with Windows BridgeZX.UI.ps1).

Windows generates the header background procedurally: 350 semi-transparent
squares in the four ZX Spectrum primary colours, clustered on the right,
over a dark horizontal gradient. Seed 42 for a stable layout.
"""

from __future__ import annotations

import random
import sys
from functools import lru_cache

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPixmap,
)

# Same palette as Windows client (mColors)
_MOSAIC_COLORS = (
    QColor(216, 0, 0),
    QColor(255, 216, 0),
    QColor(0, 200, 0),
    QColor(0, 180, 220),
)

# Reference size used when baking pixels (matches WinForms 620x70)
_REF_W = 620
_REF_H = 70


@lru_cache(maxsize=1)
def _build_pixels(seed: int = 42) -> tuple[tuple[int, int, int, QColor], ...]:
    """Spectrum mosaic particles — denser than Windows right-cluster so wide Mac
    windows don't show a dead dark band between title and squares.
    """
    rng = random.Random(seed)
    pixels: list[tuple[int, int, int, QColor]] = []
    # Main right cluster (classic TRON/Windows look)
    for _ in range(380):
        cx = 570 + rng.randrange(-280, 70)
        cy = rng.randrange(-8, 78)
        dist = abs(cx - 570)
        if rng.random() * 280 < dist:
            continue
        roll = rng.random()
        if roll < 0.2:
            sz = rng.randrange(1, 4)
        elif roll < 0.5:
            sz = rng.randrange(4, 8)
        elif roll < 0.8:
            sz = rng.randrange(8, 14)
        else:
            sz = rng.randrange(14, 20)
        alpha = int(max(45, 255 - dist * 1.15))
        base = _MOSAIC_COLORS[rng.randrange(0, 4)]
        color = QColor(base.red(), base.green(), base.blue(), alpha)
        pixels.append((cx, cy, sz, color))
    # Sparse mid-field scatter so the banner doesn't go empty at ~center
    for _ in range(90):
        cx = rng.randrange(220, 480)
        cy = rng.randrange(-4, 74)
        if rng.random() < 0.35:
            continue
        sz = rng.randrange(1, 7)
        alpha = rng.randint(40, 110)
        base = _MOSAIC_COLORS[rng.randrange(0, 4)]
        color = QColor(base.red(), base.green(), base.blue(), alpha)
        pixels.append((cx, cy, sz, color))
    return tuple(pixels)


@lru_cache(maxsize=4)
def mosaic_pixmap(width: int = _REF_W, height: int = _REF_H) -> QPixmap:
    """Pre-render mosaic at *width*×*height* (scales particle positions from 620×70)."""
    width = max(1, int(width))
    height = max(1, int(height))
    sx = width / _REF_W
    sy = height / _REF_H

    img = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)

    grad = QLinearGradient(0, 0, width, 0)
    grad.setColorAt(0.0, QColor(22, 22, 30))
    grad.setColorAt(1.0, QColor(32, 32, 42))
    p.fillRect(0, 0, width, height, grad)

    for cx, cy, sz, color in _build_pixels():
        x = int(cx * sx)
        y = int(cy * sy)
        s = max(1, int(sz * min(sx, sy)))
        p.fillRect(x, y, s, s, color)

    p.end()
    return QPixmap.fromImage(img)


def paint_mosaic_banner(
    painter: QPainter,
    rect: QRect,
    *,
    title: str = "BridgeZX",
    subtitle: str | None = "Universal Multi-Loader",
    title_pt: int = 30,
    subtitle_pt: int = 12,
    title_x: int = 18,
    title_y: int = 6,
    subtitle_x: int = 22,
    subtitle_y: int = 44,
    border_color: QColor | None = None,
) -> None:
    """Draw scaled mosaic + title/subtitle like the Windows header Paint handler."""
    w, h = rect.width(), rect.height()
    if w <= 0 or h <= 0:
        return
    pm = mosaic_pixmap(max(_REF_W, w), _REF_H)
    # Stretch to panel (Windows DrawImage(bmp, 0, 0, wPanel, hPanel))
    painter.drawPixmap(rect, pm, pm.rect())

    if border_color is None:
        border_color = QColor(42, 42, 54)
    painter.setPen(border_color)
    painter.drawLine(rect.left(), rect.bottom() - 1, rect.right(), rect.bottom() - 1)

    # .NET DrawString(x,y) places the top-left of the text box at (x,y).
    painter.setPen(QColor(255, 255, 255))
    font = painter.font()
    if sys.platform == "win32":
        font.setFamilies(["Segoe UI Variable Display", "Segoe UI", "Helvetica Neue", "Arial"])
    else:
        font.setFamily("Segoe UI, Helvetica Neue, Arial, sans-serif")
    font.setBold(True)
    font.setPointSize(title_pt)
    painter.setFont(font)
    tx = rect.left() + title_x
    ty = rect.top() + title_y
    painter.drawText(tx, ty + painter.fontMetrics().ascent(), title)

    if subtitle:
        if sys.platform == "win32":
            font.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Arial"])
        font.setBold(False)
        font.setPointSize(subtitle_pt)
        painter.setFont(font)
        painter.setPen(QColor(0, 180, 220))  # ThemeAccent (Windows)
        sx = rect.left() + subtitle_x
        sy = rect.top() + subtitle_y
        painter.drawText(sx, sy + painter.fontMetrics().ascent(), subtitle)
