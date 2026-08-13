#!/usr/bin/env python3
"""Promote a reviewed capture frame to a named release screenshot."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

SHOTS = Path(__file__).resolve().parents[1] / "assets/screenshots/release-1.1"


def promote(frame: Path, name: str) -> Path:
    """``name`` is ``<target>/<screenshot>``, e.g. ``next/update-02-reboot``."""
    destination = SHOTS / f"{name}.jpg"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(frame) as image:
        image.convert("RGB").save(destination, quality=92, subsampling=0)
    print(f"{frame} -> {destination.name}")
    return destination


if __name__ == "__main__":
    for pair in sys.argv[1:]:
        source, name = pair.split("=", 1)
        promote(Path(source), name)
