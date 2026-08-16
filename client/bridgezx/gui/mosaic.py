"""Spectrum-coloured procedural mosaic used by the desktop banner."""

from __future__ import annotations

import random
import sys
from functools import lru_cache

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap


_MOSAIC_COLORS = (
    QColor(216, 0, 0),
    QColor(255, 216, 0),
    QColor(0, 200, 0),
    QColor(0, 180, 220),
)

_REF_W = 620
_REF_H = 70


@lru_cache(maxsize=1)
def _build_pixels(seed: int = 42) -> tuple[tuple[int, int, int, QColor], ...]:
    """Build a stable right-hand cluster plus sparse mid-field particles."""
    rng = random.Random(seed)
    pixels: list[tuple[int, int, int, QColor]] = []
    for _ in range(380):
        cx = 570 + rng.randrange(-280, 70)
        cy = rng.randrange(-8, 78)
        dist = abs(cx - 570)
        if rng.random() * 280 < dist:
            continue
        roll = rng.random()
        if roll < 0.2:
            size = rng.randrange(1, 4)
        elif roll < 0.5:
            size = rng.randrange(4, 8)
        elif roll < 0.8:
            size = rng.randrange(8, 14)
        else:
            size = rng.randrange(14, 20)
        alpha = int(max(45, 255 - dist * 1.15))
        base = _MOSAIC_COLORS[rng.randrange(0, 4)]
        color = QColor(base.red(), base.green(), base.blue(), alpha)
        pixels.append((cx, cy, size, color))
    for _ in range(90):
        cx = rng.randrange(220, 480)
        cy = rng.randrange(-4, 74)
        if rng.random() < 0.35:
            continue
        size = rng.randrange(1, 7)
        alpha = rng.randint(40, 110)
        base = _MOSAIC_COLORS[rng.randrange(0, 4)]
        color = QColor(base.red(), base.green(), base.blue(), alpha)
        pixels.append((cx, cy, size, color))
    return tuple(pixels)


@lru_cache(maxsize=4)
def mosaic_pixmap(width: int = _REF_W, height: int = _REF_H) -> QPixmap:
    """Pre-render the mosaic, scaling particle positions from 620 by 70."""
    width = max(1, int(width))
    height = max(1, int(height))
    scale_x = width / _REF_W
    scale_y = height / _REF_H

    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)

    gradient = QLinearGradient(0, 0, width, 0)
    gradient.setColorAt(0.0, QColor(22, 22, 30))
    gradient.setColorAt(1.0, QColor(32, 32, 42))
    painter.fillRect(0, 0, width, height, gradient)

    for cx, cy, size, color in _build_pixels():
        x = int(cx * scale_x)
        y = int(cy * scale_y)
        scaled_size = max(1, int(size * min(scale_x, scale_y)))
        painter.fillRect(x, y, scaled_size, scaled_size, color)

    painter.end()
    return QPixmap.fromImage(image)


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
    """Draw the scaled mosaic and its title and subtitle."""
    width, height = rect.width(), rect.height()
    if width <= 0 or height <= 0:
        return
    pixmap = mosaic_pixmap(max(_REF_W, width), _REF_H)
    painter.drawPixmap(rect, pixmap, pixmap.rect())

    if border_color is None:
        border_color = QColor(42, 42, 54)
    painter.setPen(border_color)
    painter.drawLine(rect.left(), rect.bottom() - 1, rect.right(), rect.bottom() - 1)

    painter.setPen(QColor(255, 255, 255))
    font = painter.font()
    if sys.platform == "win32":
        font.setFamilies(
            ["Segoe UI Variable Display", "Segoe UI", "Helvetica Neue", "Arial"]
        )
    else:
        font.setFamily("Segoe UI, Helvetica Neue, Arial, sans-serif")
    font.setBold(True)
    font.setPointSize(title_pt)
    painter.setFont(font)
    title_left = rect.left() + title_x
    title_top = rect.top() + title_y
    painter.drawText(
        title_left,
        title_top + painter.fontMetrics().ascent(),
        title,
    )

    if subtitle:
        if sys.platform == "win32":
            font.setFamilies(
                ["Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Arial"]
            )
        font.setBold(False)
        font.setPointSize(subtitle_pt)
        painter.setFont(font)
        painter.setPen(QColor(0, 180, 220))
        subtitle_left = rect.left() + subtitle_x
        subtitle_top = rect.top() + subtitle_y
        painter.drawText(
            subtitle_left,
            subtitle_top + painter.fontMetrics().ascent(),
            subtitle,
        )
