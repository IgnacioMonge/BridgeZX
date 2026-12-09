"""Desktop banner mosaic and the Classic/Next hardware photo strips."""

from __future__ import annotations

import random
import sys
from functools import lru_cache

from PySide6.QtCore import Qt, QRect, QRectF
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap


_MOSAIC_COLORS = (
    QColor(216, 0, 0),
    QColor(255, 216, 0),
    QColor(0, 200, 0),
    QColor(0, 180, 220),
)

_REF_W = 620
_REF_H = 70
# Classic still has dark studio padding past the rainbow badge; keep
# that stripe almost on the window's right edge.
CLASSIC_STRIP_SOURCE_RIGHT = 0.922
_STRIP_CACHE: tuple[tuple[int, int, int, int, float, float], QPixmap] | None = None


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


def hardware_strip_width(banner_w: int, banner_h: int) -> int:
    """Right-hand photo width: about half the banner, at least a 6:1 strip."""
    banner_w = max(1, int(banner_w))
    banner_h = max(1, int(banner_h))
    return min(banner_w, max(int(banner_w * 0.55), banner_h * 6))


def faded_hardware_strip(
    source: QPixmap,
    width: int,
    height: int,
    fade_px: int,
    dpr: float = 1.0,
    source_right: float = 1.0,
) -> QPixmap:
    """Cover-fit ``source`` into a strip whose left edge fades into the mosaic."""
    global _STRIP_CACHE
    width = max(1, int(width))
    height = max(1, int(height))
    dpr = max(1.0, float(dpr))
    fade_px = max(1, int(fade_px))
    source_right = max(0.5, min(1.0, float(source_right)))
    key = (
        int(source.cacheKey()),
        width,
        height,
        fade_px,
        round(dpr, 3),
        round(source_right, 4),
    )
    cached = _STRIP_CACHE
    if cached is not None and cached[0] == key:
        return cached[1]
    phys_w = max(1, int(round(width * dpr)))
    phys_h = max(1, int(round(height * dpr)))
    fade_phys = max(1, min(phys_w, int(round(fade_px * dpr))))
    if source.isNull() or source.width() <= 0 or source.height() <= 0:
        empty = QPixmap(phys_w, phys_h)
        empty.fill(Qt.transparent)
        empty.setDevicePixelRatio(dpr)
        return empty

    src_h = source.height()
    used_w = max(1, int(round(source.width() * source_right)))
    src_rect = QRectF(0, 0, used_w, src_h)
    image = QImage(phys_w, phys_h, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    scale = max(phys_w / used_w, phys_h / src_h)
    dw = used_w * scale
    dh = src_h * scale
    dx = phys_w - dw
    dy = (phys_h - dh) / 2.0
    painter = QPainter(image)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.drawPixmap(QRectF(dx, dy, dw, dh), source, src_rect)
    painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    fade = QLinearGradient(0, 0, fade_phys, 0)
    fade.setColorAt(0.00, QColor(0, 0, 0, 0))
    fade.setColorAt(0.22, QColor(0, 0, 0, 40))
    fade.setColorAt(0.55, QColor(0, 0, 0, 160))
    fade.setColorAt(0.82, QColor(0, 0, 0, 235))
    fade.setColorAt(1.00, QColor(0, 0, 0, 255))
    painter.fillRect(0, 0, fade_phys, phys_h, fade)
    if fade_phys < phys_w:
        painter.fillRect(
            fade_phys, 0, phys_w - fade_phys, phys_h, QColor(0, 0, 0, 255)
        )
    painter.end()

    pix = QPixmap.fromImage(image)
    pix.setDevicePixelRatio(dpr)
    _STRIP_CACHE = (key, pix)
    return pix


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
    hardware: QPixmap | None = None,
    device_pixel_ratio: float = 1.0,
    hardware_opacity: float = 1.0,
    hardware_source_right: float = 1.0,
) -> None:
    """Draw the scaled mosaic, optional hardware strip, and title."""
    width, height = rect.width(), rect.height()
    if width <= 0 or height <= 0:
        return
    pixmap = mosaic_pixmap(max(_REF_W, width), _REF_H)
    painter.drawPixmap(rect, pixmap, pixmap.rect())
    if (
        hardware is not None
        and not hardware.isNull()
        and hardware_opacity > 0.01
    ):
        strip_w = hardware_strip_width(width, height)
        fade_px = max(40, int(strip_w * 0.28))
        strip = faded_hardware_strip(
            hardware,
            strip_w,
            height,
            fade_px,
            device_pixel_ratio,
            hardware_source_right,
        )
        painter.setOpacity(max(0.0, min(1.0, hardware_opacity)))
        painter.drawPixmap(rect.right() - strip_w + 1, rect.top(), strip)
        painter.setOpacity(1.0)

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
        font.setFamilies(["Segoe UI", "Helvetica Neue", "Arial", "sans-serif"])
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
