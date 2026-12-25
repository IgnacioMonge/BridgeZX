"""Independent 4 KiB LZ segments; z2 groups them under one receiver credit."""

import struct
from collections.abc import Iterable, Iterator

BLOCK_SIZE = 4096
_PACK_CACHE_BLOCKS = 64


def _has_match(data: bytes) -> bool:
    """Return whether a three-byte prefix repeats within the codec window."""
    if len(data) < 3:
        return False
    previous: dict[int, int] = {}
    prefix = (data[0] << 16) | (data[1] << 8) | data[2]
    for pos in range(len(data) - 2):
        if pos:
            prefix = ((prefix & 0xFFFF) << 8) | data[pos + 2]
        seen = previous.get(prefix)
        if seen is not None and pos - seen <= 256:
            return True
        previous[prefix] = pos
    return False


def pack_block(data: bytes) -> bytes:
    """Literal token 0..127: n+1 bytes; match 128..255: n-125, distance-1."""
    if not 1 <= len(data) <= BLOCK_SIZE:
        raise ValueError("z1 block must contain 1..4096 bytes")
    return _pack_block(data, longest=True)


def _pack_block(data: bytes, *, longest: bool) -> bytes:
    out = bytearray()
    literals = bytearray()
    changed_match = False

    def flush() -> None:
        if literals:
            out.append(len(literals) - 1)
            out.extend(literals)
            literals.clear()

    pos = 0
    while pos < len(data):
        # ponytail: longest match in a 256-byte window; larger dictionaries
        # require a new codec capability and a new Z80 memory/time budget.
        previous = data.rfind(data[pos:pos + 3], max(0, pos - 256), pos + 2)
        nearest = previous
        length, best = 0, previous
        limit = min(130, len(data) - pos)
        while previous >= 0 and previous < pos and limit >= 3:
            matched = 3
            while matched < limit and data[previous + matched] == data[pos + matched]:
                matched += 1
            if matched > length:
                length, best = matched, previous
            if not longest or length == limit:
                break
            previous = data.rfind(data[pos:pos + 3], max(0, pos - 256), previous + 2)
        if length:
            changed_match |= best != nearest
            flush()
            out.extend((length + 125, pos - best - 1))
            pos += length
        else:
            literals.append(data[pos])
            pos += 1
            if len(literals) == 128:
                flush()
    flush()
    packed = bytes(out)
    # A longer local match can worsen later token boundaries. Keep the old
    # encoding when that happens; only repeat work if a match actually changed.
    return min(packed, _pack_block(data, longest=False), key=len) if changed_match else packed


def iter_packed_blocks(
    segments: Iterable[bytes], *, grouped: bool, cancel=None
) -> Iterator[bytes]:
    """Frame 4 KiB segments, keeping at most one unfinished z2 group."""
    packed_cache: dict[bytes, bytes | None] = {}
    group = bytearray()
    decoded = 0
    for raw in segments:
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        if raw in packed_cache:
            packed = packed_cache[raw]
        else:
            packed = pack_block(raw) if _has_match(raw) else None
            if packed is not None and len(packed) * 2 > len(raw):
                packed = None
            if len(packed_cache) == _PACK_CACHE_BLOCKS:
                del packed_cache[next(iter(packed_cache))]
            packed_cache[raw] = packed
        if group and (
            packed is None
            or len(group) + len(packed) > BLOCK_SIZE
            or decoded + len(raw) > 32768
        ):
            yield struct.pack("<HH", len(group), decoded) + group
            group.clear()
            decoded = 0
        if packed is None:
            yield struct.pack("<HH", len(raw) | 0x8000, len(raw)) + raw
        elif grouped:
            group.extend(packed)
            decoded += len(raw)
        else:
            yield struct.pack("<HH", len(packed), len(raw)) + packed
    if group:
        yield struct.pack("<HH", len(group), decoded) + group


def compressed_blocks(
    data: bytes, *, grouped: bool = False, cancel=None
) -> list[bytes]:
    """Use >=50% total savings, including the four-byte group headers."""
    if len(data) < BLOCK_SIZE:
        return []
    segments = (data[pos : pos + BLOCK_SIZE] for pos in range(0, len(data), BLOCK_SIZE))
    blocks = []
    framed_size = 0
    for block in iter_packed_blocks(segments, grouped=grouped, cancel=cancel):
        framed_size += len(block)
        if framed_size * 2 > len(data):
            return []
        blocks.append(block)
    return blocks
