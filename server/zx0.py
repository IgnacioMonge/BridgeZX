"""Standard forward ZX0 v2 encoder and exact Z80 dzx0_v2 decoder / margin checker.

Stream format matches Einar Saukas & Urusergi's 68-byte Z80 forward decoder
(`dzx0_v2` in server/next_banner.asm and server/dzx0_v2.inc).
"""

from __future__ import annotations


def _elias_bits(value: int) -> int:
    return 1 + 2 * (value.bit_length() - 1)


def zx0_v2(data: bytes) -> bytes:
    """Compress bytes into a standard forward ZX0 v2 stream (dzx0_v2)."""
    n = len(data)
    if n == 0:
        raise ValueError("ZX0 v2 stream requires at least 1 byte")
    max_off = min(n - 1, 32640)
    inf = 10**9
    best_lit: list[tuple[int, int, tuple[int, int, bool] | None]] = [(inf, 1, None)] * (n + 1)
    best_cpy: list[tuple[int, int, tuple[int, int, bool] | None]] = [(inf, 1, None)] * (n + 1)
    for length in range(1, min(n, 64) + 1):
        best_lit[length] = (_elias_bits(length) + 8 * length, 1, (0, 0, False))

    # Track the best long literal run start (cb - 8*s, s, cb, coff, pk) so
    # arbitrarily long incompressible spans (e.g. >64 unique bytes) stay reachable.
    long_lit: tuple[int, int, int, int, int] = (-1, 0, -1, 1, 0)

    pos2: dict[int, list[int]] = {}
    pos3: dict[int, list[int]] = {}
    for i in range(n):
        cb, coff, _ = best_cpy[i]
        if cb < inf:
            key = cb + 1 - 8 * i
            if key < long_lit[0]:
                long_lit = (key, i, cb, coff, 1)
            lim = min(n - i, 64)
            for length in range(1, lim + 1):
                nb = cb + 1 + _elias_bits(length) + 8 * length
                if nb < best_lit[i + length][0]:
                    best_lit[i + length] = (nb, coff, (1, i, False))

        # Extend best long literal start to i + 1 (handles >64-byte literal spans).
        j = i + 1
        _, ls, lcb, lcoff, lpk = long_lit
        llen = j - ls
        if llen > 64:
            nb = (lcb + 1 if lpk == 1 else 0) + _elias_bits(llen) + 8 * llen
            if nb < best_lit[j][0]:
                best_lit[j] = (nb, lcoff, (lpk, ls, False))

        lb, loff, _ = best_lit[i]
        if lb < inf and i >= loff:
            length = 0
            while i + length < n and data[i + length] == data[i + length - loff]:
                length += 1
                nb = lb + 1 + _elias_bits(length)
                if nb < best_cpy[i + length][0]:
                    best_cpy[i + length] = (nb, loff, (0, i, True))
        src_b, src_k = (lb, 0) if lb <= cb else (cb, 1)
        if src_b < inf and i + 2 <= n:
            seen: set[int] = set()
            if i + 3 <= n:
                k3 = (data[i] << 16) | (data[i + 1] << 8) | data[i + 2]
                c3 = pos3.get(k3)
                if c3:
                    for p in reversed(c3[-48:]):
                        off = i - p
                        if off > max_off:
                            break
                        seen.add(p)
                        length = 3
                        while i + length < n and data[i + length] == data[p + length]:
                            length += 1
                        off_bits = 1 + _elias_bits(((off - 1) >> 7) + 1) + 8
                        lens = (
                            range(2, length + 1)
                            if length <= 16
                            else (*range(2, 10), length - 1, length)
                        )
                        for mlen in lens:
                            nb = src_b + off_bits + _elias_bits(mlen - 1) - 1
                            if nb < best_cpy[i + mlen][0]:
                                best_cpy[i + mlen] = (nb, off, (src_k, i, False))
                if c3 is None:
                    pos3[k3] = [i]
                else:
                    c3.append(i)
            k2 = (data[i] << 8) | data[i + 1]
            c2 = pos2.get(k2)
            if c2:
                for p in reversed(c2[-12:]):
                    if p in seen:
                        continue
                    off = i - p
                    if off > max_off:
                        break
                    length = 2
                    while i + length < n and data[i + length] == data[p + length]:
                        length += 1
                    off_bits = 1 + _elias_bits(((off - 1) >> 7) + 1) + 8
                    for mlen in (
                        range(2, length + 1)
                        if length <= 10
                        else (2, 3, 4, length - 1, length)
                    ):
                        nb = src_b + off_bits + _elias_bits(mlen - 1) - 1
                        if nb < best_cpy[i + mlen][0]:
                            best_cpy[i + mlen] = (nb, off, (src_k, i, False))
            if c2 is None:
                pos2[k2] = [i]
            else:
                c2.append(i)

    ops: list[tuple[str, int, int]] = []
    kind_idx = 0 if best_lit[n][0] <= best_cpy[n][0] else 1
    pos = n
    while pos > 0:
        _, off, prev = (best_lit if kind_idx == 0 else best_cpy)[pos]
        assert prev is not None
        pk, ppos, is_reuse = prev
        if kind_idx == 0:
            ops.append(("lit", ppos, pos - ppos))
        else:
            ops.append(("reuse" if is_reuse else "new", off, pos - ppos))
        kind_idx, pos = pk, ppos
    ops.reverse()

    out = bytearray()
    bit_idx = -1
    bit_mask = 0

    def wbit(bit: int) -> None:
        nonlocal bit_idx, bit_mask
        if bit_mask == 0:
            bit_idx = len(out)
            out.append(0)
            bit_mask = 0x80
        if bit:
            out[bit_idx] |= bit_mask
        bit_mask >>= 1

    def welias(value: int, *, inverted: bool = False) -> None:
        bits = value.bit_length() - 1
        for shift in range(bits - 1, -1, -1):
            wbit(0)
            wbit(((value >> shift) & 1) ^ (1 if inverted else 0))
        wbit(1)

    for idx, (kind, arg, length) in enumerate(ops):
        if kind == "lit":
            if idx > 0:
                wbit(0)
            welias(length)
            out.extend(data[arg : arg + length])
        elif kind == "reuse":
            wbit(0)
            welias(length)
        else:
            wbit(1)
            msb = ((arg - 1) >> 7) + 1
            lsb = (arg - 1) & 127
            welias(msb, inverted=True)
            out.append(((127 - lsb) << 1) | (1 if length == 2 else 0))
            if length > 2:
                length_val = length - 1
                bits = length_val.bit_length() - 1
                wbit((length_val >> (bits - 1)) & 1)
                for shift in range(bits - 2, -1, -1):
                    wbit(0)
                    wbit((length_val >> shift) & 1)
                wbit(1)
    wbit(1)
    welias(256, inverted=True)
    return bytes(out)


def dzx0_v2_decode(compressed: bytes, raw_len: int | None = None) -> tuple[bytes, int]:
    """Decode a forward ZX0 v2 stream and return (decoded, min_forward_inplace_delta).

    Matches the exact byte-by-byte read/write order of the 68-byte Z80 dzx0_v2
    decoder. When unpacking in-place from `src = dst + raw_len - len(compressed) + delta`
    into `dst`, no unread input byte is ever overwritten iff `delta >= min_delta`.
    """
    c_len = len(compressed)
    base_gap = (raw_len - c_len) if raw_len is not None else 0
    max_delta = 0
    src = 0
    out = bytearray()
    a = 0x80

    def fetch() -> int:
        nonlocal src, max_delta
        if raw_len is not None:
            d = len(out) - src - base_gap
            if d > max_delta:
                max_delta = d
        b = compressed[src]
        src += 1
        return b

    def next_bit() -> int:
        nonlocal a
        a = (a << 1) & 0x1FF
        c = a >> 8
        a &= 0xFF
        if a == 0:
            b = fetch()
            a = ((b << 1) | 1) & 0x1FF
            c = a >> 8
            a &= 0xFF
        return c

    def elias(bc: int, backtrack: bool = False) -> int:
        if backtrack:
            bc = ((bc << 1) | next_bit()) & 0xFFFF
        while not next_bit():
            bc = ((bc << 1) | next_bit()) & 0xFFFF
        return bc

    def copy(offset: int, length: int) -> None:
        for _ in range(length):
            out.append(out[-offset])

    last_offset = 1
    while True:
        length = elias(1)
        for _ in range(length):
            out.append(fetch())
        if not next_bit():
            length = elias(1)
            copy(last_offset, length)
            if not next_bit():
                continue
        while True:
            hi = (elias(0xFE) + 1) & 0xFF
            if hi == 0:
                if raw_len is not None:
                    d = len(out) - src - base_gap
                    if d > max_delta:
                        max_delta = d
                if src != c_len:
                    raise ValueError(f"Trailing bytes after ZX0 EOF ({src}/{c_len})")
                return bytes(out), max_delta
            lo = fetch()
            bc = 0x8000 | ((hi << 7) & 0x7F80) | (lo >> 1)
            last_offset = 0x10000 - bc
            length = (1 if (lo & 1) else elias(1, backtrack=True)) + 1
            copy(last_offset, length)
            if not next_bit():
                break
