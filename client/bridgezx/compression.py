"""Independent 4 KiB LZ segments; z2 groups them under one receiver credit."""

import struct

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


def compressed_blocks(data: bytes, *, grouped: bool = False, cancel=None) -> list[bytes]:
    """Use >=50% total savings; z2 groups cap at 4 KiB encoded / 32 KiB decoded."""
    if len(data) < BLOCK_SIZE:
        return []
    blocks = []
    packed_cache: dict[bytes, bytes | None] = {}
    framed_size = 0
    for pos in range(0, len(data), BLOCK_SIZE):
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        raw = data[pos:pos + BLOCK_SIZE]
        if raw in packed_cache:
            packed = packed_cache[raw]
        else:
            packed = pack_block(raw) if _has_match(raw) else None
            if packed is not None and len(packed) * 2 > len(raw):
                packed = None
            if len(packed_cache) == _PACK_CACHE_BLOCKS:
                del packed_cache[next(iter(packed_cache))]
            packed_cache[raw] = packed
        if packed is None:
            block = struct.pack('<HH', len(raw) | 0x8000, len(raw)) + raw
            blocks.append(block)
            framed_size += len(block)
        else:
            if grouped and blocks:
                encoded, decoded = struct.unpack('<HH', blocks[-1][:4])
                if encoded + len(packed) <= BLOCK_SIZE and decoded + len(raw) <= 32768:
                    blocks[-1] = (struct.pack('<HH', encoded + len(packed), decoded + len(raw))
                                  + blocks[-1][4:] + packed)
                    framed_size += len(packed)
                    if framed_size * 2 > len(data):
                        return []
                    continue
            block = struct.pack('<HH', len(packed), len(raw)) + packed
            blocks.append(block)
            framed_size += len(block)
        if framed_size * 2 > len(data):
            return []
    return blocks
