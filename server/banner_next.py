#!/usr/bin/env python3
"""Pack the Next wordmark, rainbow and disk bar into a fixed bank-5 tilemap.

Each tile has a palette chosen for all its bar states. Runtime updates copy
two short map rows, without paging, Copper or pixel rendering.
"""
from __future__ import annotations

import colorsys
import sys
from pathlib import Path

from zx0 import zx0_v2

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "banner_next.txt"
OUTPUT = ROOT / "banner_next.inc"
WIDTH, ART_ROWS = 512, 17
MAP, TILES, LIMIT = 0x6000, 0x6500, 0x7D80
MAP_COLUMNS, MAP_ROWS = 80, 8
X, Y = 64, 32
LEVELS = (0, 36, 73, 109, 146, 182, 219, 255)
BANNER = [
    None, (0, 0, 0), (73, 73, 73), (182, 182, 182), (255, 255, 255),
    (0, 73, 73), (0, 146, 182), (0, 219, 255), (109, 0, 0),
    (219, 0, 0), (146, 146, 0), (255, 255, 0), (36, 146, 0),
    (109, 255, 36), (0, 0, 146), (0, 36, 255),
]
# Match Classic BRIGHT 0 (~5/7 luminance) on the upper half of the wordmark
# while keeping black and the 4-bar rainbow badge identical across rows 0..15.
BANNER_TOP = [
    *BANNER[:2],
    (36, 36, 36), (109, 109, 109), (182, 182, 182),
    (0, 36, 36), (0, 109, 146), (0, 146, 182),
    *BANNER[8:],
]
GRADIENT = [
    (0, 255, 0), (73, 255, 0), (146, 255, 0), (219, 255, 0),
    (255, 255, 0), (255, 219, 0), (255, 182, 0), (255, 146, 0),
    (255, 109, 0), (255, 73, 0), (255, 36, 0), (255, 0, 0),
]
RULE_FIRST, RULE_HUES, RULE_SPAN = 5, 11, 280
BAR_X, BAR_SEGMENTS, BAR_MARGIN, BAR_PITCH, BAR_LIT = 208, 13, 5, 7, 5
BAR_TOP, BAR_ROWS = 19, 6
BAR_COLUMN, BAR_ROW, BAR_COLUMNS = (X + 2 * BAR_X) // 8, (Y + 16) // 8, 12
TEXT_X, TEXT_END = 128, 228


def rule_palette() -> list:
    hues = [colorsys.hsv_to_rgb(i * RULE_SPAN / 360 / (RULE_HUES - 1), 1, 1)
            for i in range(RULE_HUES)]
    return BANNER[:RULE_FIRST] + [
        tuple(min(LEVELS, key=lambda v: abs(v - c * 255)) for c in rgb)
        for rgb in hues
    ]


def rule_row() -> list[int]:
    row = []
    for x in range(WIDTH):
        t = x * RULE_HUES / WIDTH - 0.5
        step = int(t + (0.125, 0.625, 0.375, 0.875)[x & 3] + 1) - 1
        row.append(RULE_FIRST + min(RULE_HUES - 1, max(0, step)))
    return row


def art() -> list[list[int]]:
    lines = SOURCE.read_text(encoding="ascii").split()
    if len(lines) != ART_ROWS or any(
        len(line) != WIDTH or set(line) - set("0123456789ABCDEF") for line in lines
    ):
        raise SystemExit(f"{SOURCE}: expected {ART_ROWS} rows of {WIDTH} hex digits")
    rows = [[int(c, 16) for c in line] for line in lines]
    if any(0 in row for row in rows[:16]):
        raise SystemExit(f"{SOURCE}: rows 0..15 must be opaque")
    if any(v >= RULE_FIRST for v in rows[16]):
        raise SystemExit(f"{SOURCE}: row 16 may only use indices below {RULE_FIRST}")
    rows[16] = [v or hue for v, hue in zip(rows[16], rule_row())]
    return rows


def picture(lit: int | None) -> list[list]:
    pixels = [[None] * (MAP_COLUMNS * 8) for _ in range(MAP_ROWS * 8)]
    for y, row in enumerate(art()):
        palette = rule_palette() if y == 16 else (BANNER_TOP if y < 8 else BANNER)
        pixels[Y + y][X:X + WIDTH] = [palette[v] for v in row]
    # Metadata uses the existing ULA font, once, through this transparent gap.
    for y in range(16):
        pixels[Y + y][X + 2 * TEXT_X:X + 2 * TEXT_END] = [None] * (2 * (TEXT_END - TEXT_X))
    if lit is not None:
        row = [BANNER[1]] * 96
        for seg in range(BAR_SEGMENTS):
            colour = GRADIENT[min(seg, len(GRADIENT) - 1)] if seg < lit else BANNER[2]
            start = BAR_MARGIN + BAR_PITCH * seg
            row[start:start + BAR_LIT] = [colour] * BAR_LIT
        for y in range(BAR_TOP, BAR_TOP + BAR_ROWS):
            pixels[Y + y][X + 2 * BAR_X:X + 2 * BAR_X + 96] = row
    return pixels


def palette_bytes(palette: list) -> bytes:
    out = bytearray()
    for colour in palette + [None] * (16 - len(palette)):
        r, g, b = (LEVELS.index(v) for v in (colour or (0, 0, 0)))
        out += bytes((r << 5 | g << 2 | b >> 1, b & 1))
    return bytes(out)


def pack() -> tuple[bytes, bytes, bytes, bytes]:
    frames = [picture(None)] + [picture(n) for n in range(BAR_SEGMENTS + 1)]
    # Seed BANNER and BANNER_TOP with identical slot indices so upper and lower
    # wordmark tiles share nibbles and stay within TM_END <= 0x7D80.
    palettes = [list(BANNER), list(BANNER_TOP)]
    top_wordmark_colours = set(BANNER_TOP[2:8])
    offsets = []
    for y in range(0, MAP_ROWS * 8, 8):
        for x in range(0, MAP_COLUMNS * 8, 8):
            colours = []
            for frame in frames:
                for row in frame[y:y + 8]:
                    for colour in row[x:x + 8]:
                        if colour not in colours:
                            colours.append(colour)
            if y == Y and any(c in top_wordmark_colours for c in colours):
                offsets.append(1)
                continue
            for index, palette in enumerate(palettes):
                extra = [c for c in colours if c not in palette]
                if len(palette) + len(extra) <= 16:
                    palette.extend(extra)
                    break
            else:
                index = len(palettes)
                palettes.append([None] + [c for c in colours if c is not None])
            offsets.append(index)
    assert len(palettes) <= 16
    assert all(len(p) <= 16 and p[0] is None for p in palettes)
    tiles = []
    maps = []
    for frame in frames:
        tilemap = bytearray()
        for index, palette_index in enumerate(offsets):
            y, x = divmod(index, MAP_COLUMNS)
            values = [palettes[palette_index].index(c)
                      for row in frame[y * 8:y * 8 + 8] for c in row[x * 8:x * 8 + 8]]
            tile = bytes(values[i] << 4 | values[i + 1] for i in range(0, 64, 2))
            if tile not in tiles:
                tiles.append(tile)
            tilemap += bytes((tiles.index(tile), palette_index << 4))
        maps.append(bytes(tilemap))
    definitions = b"".join(tiles)
    assert MAP + len(maps[0]) == TILES
    assert TILES + len(definitions) <= LIMIT, "tile definitions overlap server scratch"
    states = b"".join(
        tilemap[(BAR_ROW + row) * 160 + BAR_COLUMN * 2:
                (BAR_ROW + row) * 160 + (BAR_COLUMN + BAR_COLUMNS) * 2]
        for tilemap in maps[1:] for row in range(2)
    )
    return maps[0], definitions, b"".join(map(palette_bytes, palettes)), states


def db(label: str, data: bytes) -> str:
    return f"{label}:                     ; {len(data)} bytes\n" + "".join(
        "    db " + ",".join(f"#{v:02X}" for v in data[i:i + 16]) + "\n"
        for i in range(0, len(data), 16)
    )


def render() -> str:
    tilemap, tiles, palettes, states = pack()
    palette_addr = TILES + len(tiles)
    bar_states_addr = palette_addr + len(palettes)
    end_addr = bar_states_addr + len(states)
    assert end_addr <= LIMIT, "unpacked banner data overlaps server scratch"
    return (
        "; Generated by banner_next.py from banner_next.txt. Do not edit.\n"
        f"TM_MAP = #{MAP:04X}\nTM_TILES = #{TILES:04X}\n"
        f"TM_PALETTE = #{palette_addr:04X}\nTM_BAR_STATES = #{bar_states_addr:04X}\n"
        f"TM_END = #{end_addr:04X}\nTM_PALETTE_BYTES = {len(palettes)}\n"
        f"TM_BAR_ADDR = #{MAP + BAR_ROW * 160 + BAR_COLUMN * 2:04X}\n"
        f"TM_BAR_ROW_BYTES = {BAR_COLUMNS * 2}\n"
        + db("tm_art", zx0_v2(tilemap + tiles + palettes + states))
    )


def main() -> None:
    text = render()
    if sys.argv[1:] == ["--check"]:
        if OUTPUT.read_text(encoding="ascii") != text:
            raise SystemExit(f"{OUTPUT} is stale: run banner_next.py")
        return
    OUTPUT.write_text(text, encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
