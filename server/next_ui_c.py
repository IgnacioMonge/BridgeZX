#!/usr/bin/env python3
"""Generate the Layer 2 palette and icon data of the Next receiver UI.

Writes next_ui_c.inc. Colours use the Next 9-bit RGB333 palette. Icons are
8x8 shapes drawn 16x supersampled, blended over the band they sit on and
reduced to three colours, so each pixel is two bits. Requires Pillow.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "next_ui_c.inc"
LV = (0, 36, 73, 109, 146, 182, 219, 255)

BLACK, WHITE = (0, 0, 0), (255, 255, 255)
NAVY1, NAVY2 = (0, 0, 73), (0, 0, 109)
RED_BAND, PALE = (73, 0, 0), (255, 219, 146)
TEXT, MID, DIM, FAINT = (219, 219, 219), (146, 146, 182), (109, 109, 146), (73, 73, 109)
CYAN, GREEN, RED = (0, 219, 255), (36, 219, 109), (255, 73, 73)
AMBER_MID = (127, 73, 0)

# Band sets share one layout: +0..7 bar gradient by PROGRESS x, +8 received
# but unwritten tail, +9 head, +10 row shade, +11 track.
YELLOW, GOLD = (255, 255, 36), (255, 219, 36)
ACTIVE = [(0, g, 0) for g in LV[1:]] + [
    (36, 255, 36),
    GOLD,
    YELLOW,
    NAVY1,
    NAVY2,
]
AMBER = [
    (73, 36, 0),
    (109, 36, 0),
    (109, 73, 0),
    (146, 73, 0),
    (182, 109, 0),
    (219, 109, 0),
    (219, 146, 0),
    (255, 182, 0),
    (255, 219, 73),
    PALE,
    PALE,
    PALE,
]
CHART = [(0, 219, 146), (0, 18, 73)]
CHART_AMBER = [(255, 182, 0), (73, 18, 0)]
# Sending (Next -> PC): violet to magenta on a purple shade and track.
SEND_BAND = [
    (36, 0, 73), (36, 0, 109), (73, 0, 109), (73, 0, 146),
    (109, 0, 146), (109, 0, 182), (146, 0, 182), (182, 0, 219),
    (219, 0, 255), (255, 146, 255), (36, 0, 36), (73, 0, 73),
]
SEND_LINE = (255, 182, 255)
SEND_CHART = [(219, 0, 255), (36, 0, 73)]
# Bar head and chart halo per animation phase: tip, halo; tip, halo.
RECEIVE_INKS = [YELLOW, (146, 255, 255), GOLD, (73, 219, 255)]
SEND_INKS = [SEND_BAND[9], SEND_BAND[9], WHITE, (219, 73, 255)]
SPIN = [
    WHITE,
    (146, 255, 255),
    CYAN,
    (0, 146, 219),
    (0, 109, 182),
    (0, 73, 146),
    (0, 73, 109),
    (0, 36, 109),
]
# 6x6 circle in the 8x8 cell, centred like the icons and a little smaller
# than the tick's disc: one pixel per comet slot, clockwise from the top left.
RING = [
    [(2, 1)],
    [(3, 1)],
    [(4, 1)],
    [(5, 1)],
    [(6, 2)],
    [(6, 3)],
    [(6, 4)],
    [(6, 5)],
    [(5, 6)],
    [(4, 6)],
    [(3, 6)],
    [(2, 6)],
    [(1, 5)],
    [(1, 4)],
    [(1, 3)],
    [(1, 2)],
]
SS, N = 16, 8


def q(c):
    return tuple(min(LV, key=lambda v: abs(v - x)) for x in c)


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def nine(c):
    r, g, b = (LV.index(v) for v in q(c))
    return r << 5 | g << 2 | b >> 1, b & 1


def gradient(c0, c1):
    return [q(lerp(c0, c1, (i / 7) ** 0.8)) for i in range(8)]


def icon_masks():
    def mask():
        m = Image.new("L", (N * SS, N * SS), 0)
        return m, ImageDraw.Draw(m)

    def box(cx, cy, r):
        return [(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS]

    def stroke(d, pts, w, fill=255):
        d.line(
            [(x * SS, y * SS) for x, y in pts],
            fill=fill,
            width=round(w * SS),
            joint="curve",
        )
        for x, y in pts:
            d.ellipse(box(x, y, w / 2), fill=fill)

    icons = {}
    ring, d = mask()
    d.ellipse(box(3.5, 3.5, 3.5), fill=255)
    d.ellipse(box(3.5, 3.5, 2.5), fill=0)
    icons["pending"] = (BLACK, [(DIM, ring)])

    disc, d = mask()
    d.ellipse(box(3.5, 3.5, 3.3), fill=255)
    stroke(d, [(1.9, 3.6), (3.0, 4.8), (5.3, 2.3)], 1.15, fill=0)
    icons["ok"] = (BLACK, [(GREEN, disc)])

    cross, d = mask()
    stroke(d, [(1.2, 1.2), (5.8, 5.8)], 1.5)
    stroke(d, [(5.8, 1.2), (1.2, 5.8)], 1.5)
    icons["fail"] = (RED_BAND, [(RED, cross)])

    def cells(*rects):  # whole pixels, no anti-aliasing
        m, d = mask()
        for x0, y0, x1, y1 in rects:
            d.rectangle(
                [x0 * SS, y0 * SS, (x1 + 1) * SS - 1, (y1 + 1) * SS - 1], fill=255
            )
        return m

    # Tab and dark outline, a light top edge and the cyan front.
    outline = cells((0, 1, 2, 1), (0, 2, 7, 6))
    edge, front = cells((1, 3, 6, 3)), cells((1, 4, 6, 5))
    icons["folder"] = (
        BLACK,
        [((0, 109, 146), outline), ((146, 255, 255), edge), (CYAN, front)],
    )

    mark, d = mask()
    d.arc(box(3.5, 2.6, 1.9), start=180, end=40, fill=255, width=round(1.4 * SS))
    stroke(d, [(4.9, 3.8), (3.5, 4.6), (3.5, 5.0)], 1.4)
    d.ellipse(box(3.5, 6.6, 0.8), fill=255)
    icons["uncertain"] = (AMBER_MID, [(PALE, mark)])
    return {
        k: (bg, [(c, m.resize((N, N), Image.BOX)) for c, m in layers])
        for k, (bg, layers) in icons.items()
    }


def icon_pixels(bg, layers):
    """Blend each layer over the band colour; None where nothing is drawn."""
    rows = []
    for y in range(N):
        for x in range(N):
            c, hit = bg, False
            for colour, m in layers:
                a = m.getpixel((x, y)) / 255
                if a > 0.08:
                    hit = True
                    c = lerp(c, colour, a)
            rows.append(q(c) if hit else None)
    return rows


def reduce3(pixels):
    """Keep the three most used colours; map the rest to the nearest one."""
    counts = {}
    for p in pixels:
        if p is not None:
            counts[p] = counts.get(p, 0) + 1
    keep = sorted(counts, key=lambda c: -counts[c])[:3]
    keep.sort(key=sum)
    while len(keep) < 3:
        keep.append(keep[-1])
    near = lambda c: min(
        range(3), key=lambda i: sum((c[j] - keep[i][j]) ** 2 for j in range(3))
    )
    return keep, [0 if p is None else near(p) + 1 for p in pixels]


def pack2(values):
    out = []
    for i in range(0, len(values), 4):
        v = values[i : i + 4]
        out.append(v[0] << 6 | v[1] << 4 | v[2] << 2 | v[3])
    return out


ICON_ORDER = ("ok", "fail", "pending", "folder", "uncertain")


def build():
    static = [BLACK, BLACK] + ACTIVE + AMBER + [RED_BAND, RED_BAND]
    static += [(36, 36, 109), (182, 255, 73)] + gradient(*CHART)
    static += [PALE] + gradient(*CHART_AMBER)
    static += [
        (36, 36, 73),
        (73, 73, 109),
        (255, 36, 73),
        RED,
        WHITE,
        (146, 219, 255),
        (146, 255, 255),
    ]
    static.append((0, 0, 36))  # L2_SHADE_ALT, with NAVY1
    assert len(static) == 0x37, hex(len(static))
    static += [BLACK] * (0x40 - len(static))
    data = {}
    masks = icon_masks()
    for name in ICON_ORDER:
        colours, values = reduce3(icon_pixels(*masks[name]))
        static += colours
        data[name] = pack2(values)
    static.append(DIM)
    assert len(static) == 0x50, hex(len(static))
    return static, data


def send_palette(static):
    """Entries 0..#37 with the send band set, chart and head."""
    send = static[:0x38]
    send[0x02:0x0E] = SEND_BAND
    send[0x1D] = SEND_LINE
    send[0x1E:0x26] = gradient(*SEND_CHART)
    send[0x34] = SEND_BAND[9]
    send[0x36] = SEND_BAND[10]
    return send


def inks(colours):
    values = [nine(c) for c in colours]
    assert all(bit for _, bit in values), "the animation writes blue bit 1"
    return "    db " + ", ".join("#%02X" % b for b, _ in values)


def groups(colours):
    lines = []
    for i in range(0, len(colours), 8):
        part = [nine(c) for c in colours[i : i + 8]]
        lsb = sum(bit << k for k, (_, bit) in enumerate(part))
        lines.append("    db #%02X, " % lsb + ", ".join("#%02X" % b for b, _ in part))
    return lines


def pairs(colours):
    return ["    db " + ", ".join("#%02X, %d" % nine(c) for c in colours)]


def main():
    static, icons = build()
    send = send_palette(static)
    out = [
        "; Generated by next_ui_c.py from the approved C mockups. Do not edit.",
        "; Layer 2 palette entries 0..#4F: groups of eight, a byte of blue",
        "; low bits (bit n = entry n) followed by eight RRRGGGBB bytes.",
        "L2_STATIC_ENTRIES = %d" % len(static),
        "l2_palette_static:",
        *groups(static),
        "; Sending: the same groups for entries 0..#37 in the send colours.",
        "L2_SEND_GROUPS = %d" % (len(send) // 8),
        "l2_palette_send:",
        *groups(send),
        "; Bar head tip and chart halo per animation phase (blue low bit 1).",
        "l2_receive_inks:",
        inks(RECEIVE_INKS),
        "l2_send_inks:",
        inks(SEND_INKS),
        "; Text colours as RRRGGGBB, low blue bit. Bright ink 2 RED, 4 GREEN,",
        "; 5 CYAN, 6 WHITE, 7 TEXT; slot 0 MID, 1 DIM, 3 FAINT, 8 PALE.",
        "l2_text_colours:",
        *pairs([MID, DIM, RED, FAINT, GREEN, CYAN, WHITE, TEXT, PALE]),
        "; Comet ramp: head first.",
        "l2_spin_ramp:",
        *pairs(SPIN),
        "; Ring pixels in clockwise order, y<<4 | x; +8 keeps the previous entry.",
        "L2_SPIN_PIXELS = %d" % sum(map(len, RING)),
        "l2_spin_ring:",
        "    db "
        + ", ".join(
            "#%02X" % (y << 4 | x | (8 if k else 0))
            for slot in RING
            for k, (x, y) in enumerate(slot)
        ),
        "; 8x8 icons, two bits per pixel, MSB first: 0 = band, n = entry base+n-1.",
    ]
    for name in ICON_ORDER:
        out.append("l2_icon_%s:" % name)
        out.append("    db " + ", ".join("#%02X" % b for b in icons[name]))
    OUTPUT.write_text("\n".join(out) + "\n", newline="\n")


if __name__ == "__main__":
    main()
