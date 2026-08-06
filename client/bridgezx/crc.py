"""CRC-16-CCITT (poly 0x1021, init 0xFFFF) — matches Windows client / Spectrum server."""

from __future__ import annotations

import binascii
from pathlib import Path
from typing import Union


def crc16_ccitt_update(crc: int, data: bytes) -> int:
    return binascii.crc_hqx(data, crc & 0xFFFF)


def crc16_ccitt_bytes(data: bytes) -> int:
    return crc16_ccitt_update(0xFFFF, data)


def crc16_ccitt_file(path: Union[str, Path], chunk_size: int = 65536) -> int:
    crc = 0xFFFF
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk_size)
            if not block:
                break
            crc = crc16_ccitt_update(crc, block)
    return crc
