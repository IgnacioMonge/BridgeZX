#!/usr/bin/env python3
"""Build a labelled contact sheet from a folder of captured frames."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

COLUMNS = 4
THUMB = (256, 192)
LABEL = 16


def build(folder: Path, destination: Path, columns: int = COLUMNS) -> Path:
    frames = sorted(folder.glob("*.png"))
    if not frames:
        raise SystemExit(f"no frames in {folder}")
    rows = (len(frames) + columns - 1) // columns
    sheet = Image.new(
        "RGB", (columns * THUMB[0], rows * (THUMB[1] + LABEL)), (24, 24, 24)
    )
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(frames):
        column, row = index % columns, index // columns
        x, y = column * THUMB[0], row * (THUMB[1] + LABEL)
        with Image.open(frame) as image:
            sheet.paste(image.resize(THUMB, Image.Resampling.LANCZOS), (x, y + LABEL))
        draw.text((x + 4, y + 3), frame.stem, fill=(255, 220, 120))
    sheet.save(destination)
    print(f"{destination}  ({len(frames)} frames, {sheet.size[0]}x{sheet.size[1]})")
    return destination


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
