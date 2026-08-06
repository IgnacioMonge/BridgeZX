"""DOS 8.3 filename normalization and collision resolution (Windows client parity)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path


_NON_BASE = re.compile(r"[^A-Z0-9_]")
_NON_EXT = re.compile(r"[^A-Z0-9.]")
_SAFE_DISPLAY = re.compile(r"[^A-Z0-9._ -]")


def normalize_filename(path: str | Path, suffix: int = 0) -> str:
    p = Path(path)
    base = p.stem
    ext = p.suffix.upper()
    ext = _NON_EXT.sub("_", ext)

    if not base or not str(base).strip():
        base = "FILE"

    base = _NON_BASE.sub("_", base.upper())

    if len(ext) > 4:
        ext = ext[:4]

    if suffix > 0:
        suffix_str = str(suffix)
        max_base = 8 - len(suffix_str)
        if len(base) > max_base:
            base = base[:max_base]
        base = f"{base}{suffix_str}"
    else:
        if len(base) > 8:
            base = base[:8]

    return f"{base}{ext}"


def resolve_filename_collisions(paths: Iterable[str | Path]) -> dict[str, str]:
    """Return map original_path_str -> spectrum 8.3 name."""
    result: dict[str, str] = {}
    used: dict[str, int] = {}

    for path in paths:
        key = str(path)
        base_name = normalize_filename(key, 0)

        if base_name in used:
            suffix = used[base_name] + 1
            new_name = normalize_filename(key, suffix)
            while new_name in used and suffix < 99:
                suffix += 1
                new_name = normalize_filename(key, suffix)
            used[base_name] = suffix
            used[new_name] = 0
            result[key] = new_name
        else:
            used[base_name] = 0
            result[key] = base_name

    return result


def format_spectrum_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes}B"
    if num_bytes < 1048576:
        return f"{(num_bytes + 1023) // 1024}K"
    return f"{num_bytes / 1048576.0:0.1f}M"


def format_fixed_ascii(text: str | None, width: int) -> str:
    clean = "" if text is None else text
    clean = _SAFE_DISPLAY.sub("_", clean.upper())
    if len(clean) > width:
        clean = clean[:width]
    return clean.ljust(width, " ")
