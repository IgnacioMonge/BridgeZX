"""LAIN v2 wire format: headers, handshake, queue manifest, ACK detection."""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Sequence, Tuple

from .crc import crc16_ccitt_bytes, crc16_ccitt_file
from .names import format_fixed_ascii, format_spectrum_size

_ACK_OK = re.compile(r"(?i)(?:^|[\r\n])\s*OK\s*(?:[\r\n]|$)")
_ACK_ACK = re.compile(r"(?i)(?:^|[\r\n])\s*ACK\s*(?:[\r\n]|$)")

QUEUE_MANIFEST_VERSION = 1
QUEUE_MANIFEST_SIZE_BYTES = 6


def lain_handshake_packet(probe_name: str = "PING") -> bytes:
    name_b = probe_name.encode("ascii", errors="replace")[:255]
    nlen = len(name_b)
    hdr = bytearray(15 + nlen)
    hdr[0:4] = b"LAIN"
    # Size(4) + CRC(2) left as zeros (probe / size=0)
    hdr[10:12] = b"FN"
    hdr[12] = 1
    hdr[13] = 1
    hdr[14] = nlen
    if nlen:
        hdr[15 : 15 + nlen] = name_b
    return bytes(hdr)


def lain_data_header(
    payload_length: int,
    payload_crc: int,
    index: int,
    total: int,
    name: str,
) -> bytes:
    name_b = name.encode("ascii", errors="replace")[:255]
    nlen = len(name_b)
    hdr = bytearray(15 + nlen)
    hdr[0:4] = b"LAIN"
    struct.pack_into("<I", hdr, 4, payload_length & 0xFFFFFFFF)
    struct.pack_into("<H", hdr, 8, payload_crc & 0xFFFF)
    hdr[10:12] = b"FN"
    hdr[12] = index & 0xFF
    hdr[13] = total & 0xFF
    hdr[14] = nlen
    if nlen:
        hdr[15 : 15 + nlen] = name_b
    return bytes(hdr)


def build_queue_manifest_payload(
    paths: Sequence[str | Path],
    total_payload: int,
    sizes: Sequence[int] | None = None,
) -> bytes:
    """BRXQ v1 manifest body (no LAIN header)."""
    n = len(paths)
    if sizes is not None and len(sizes) != n:
        raise ValueError("Manifest sizes must match paths length")
    out = bytearray()
    out.extend(b"BRXQ")
    out.append(QUEUE_MANIFEST_VERSION)
    out.append(n & 0xFF)
    out.extend(struct.pack("<I", total_payload & 0xFFFFFFFF))
    out.extend(format_fixed_ascii(format_spectrum_size(total_payload), 8).encode("ascii"))

    for i, path in enumerate(paths):
        p = Path(path)
        size = p.stat().st_size if sizes is None else sizes[i]
        leaf = p.name
        display = format_fixed_ascii(leaf, 32).rstrip() or "FILE"
        name_b = display.encode("ascii", errors="replace")[:32]

        out.append((i + 1) & 0xFF)
        out.extend(
            format_fixed_ascii(
                format_spectrum_size(size), QUEUE_MANIFEST_SIZE_BYTES
            ).encode("ascii")
        )
        out.append(len(name_b) & 0xFF)
        out.extend(name_b)

    return bytes(out)


def build_manifest_frame(
    paths: Sequence[str | Path],
    total_payload: int,
    sizes: Sequence[int] | None = None,
) -> Tuple[bytes, bytes]:
    """Return (header, payload) for the queue manifest transfer."""
    payload = build_queue_manifest_payload(paths, total_payload, sizes=sizes)
    crc = crc16_ccitt_bytes(payload)
    total = len(paths)
    header = lain_data_header(len(payload), crc, index=0, total=total, name="BRXQUEUE")
    return header, payload


def build_file_frame(
    path: str | Path,
    *,
    spectrum_name: str,
    index: int,
    total: int,
) -> Tuple[bytes, int, int]:
    """Return (header, payload_len, crc) for a real file transfer."""
    p = Path(path)
    plen = p.stat().st_size
    crc = crc16_ccitt_file(p)
    header = lain_data_header(plen, crc, index=index, total=total, name=spectrum_name)
    return header, plen, crc


def is_lain_ack(text: str = "", data: bytes | None = None) -> bool:
    if data and 0x06 in data:
        return True
    if not text:
        return False
    return bool(_ACK_OK.search(text) or _ACK_ACK.search(text))

_ACK_ER = re.compile('(?i)(?:^|[\\r\\n])\\s*ER\\s*(?:[\\r\\n]|$)')

def is_lain_file_error(text: str = "", data: bytes | None = None) -> bool:
    """Spectrum rejected this file (e.g. CRC) but is ready for the next one."""
    if not text and not data:
        return False
    acc = text or ""
    if data and not text:
        try:
            acc += data.decode("ascii", errors="ignore")
        except Exception:
            pass
    return bool(_ACK_ER.search(acc))
