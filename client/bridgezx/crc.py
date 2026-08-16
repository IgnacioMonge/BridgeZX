"""CRC-16-CCITT (poly 0x1021, init 0xFFFF) — matches Windows client / Spectrum server."""

from __future__ import annotations

import binascii
from pathlib import Path
from typing import Callable, Union


def crc16_ccitt_update(crc: int, data: bytes) -> int:
    return binascii.crc_hqx(data, crc & 0xFFFF)


def crc16_ccitt_bytes(data: bytes) -> int:
    return crc16_ccitt_update(0xFFFF, data)


def crc16_ccitt_file(
    path: Union[str, Path],
    chunk_size: int = 65536,
    *,
    expected_size: int | None = None,
    on_chunk: Callable[[int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> int:
    crc = 0xFFFF
    with open(path, "rb") as fh:
        remaining = expected_size
        while remaining is None or remaining:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            read_size = (
                chunk_size if remaining is None else min(chunk_size, remaining)
            )
            block = fh.read(read_size)
            if not block:
                if remaining is None:
                    break
                raise OSError(
                    f"{Path(path).name} changed while preparing the transfer "
                    f"(expected {expected_size} bytes)"
                )
            crc = crc16_ccitt_update(crc, block)
            if on_chunk is not None:
                on_chunk(len(block))
            if remaining is not None:
                remaining -= len(block)
        if expected_size is not None and fh.read(1):
            raise OSError(
                f"{Path(path).name} changed while preparing the transfer "
                f"(expected {expected_size} bytes)"
            )
    return crc


def crc16_ccitt_file_snapshot(
    path: Union[str, Path],
    chunk_size: int = 65536,
    *,
    expected_size: int | None = None,
    on_chunk: Callable[[int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> tuple[bytes, int]:
    """Read one stable payload snapshot and return it with its CRC."""
    payload = bytearray()
    crc = 0xFFFF
    with open(path, "rb") as fh:
        remaining = expected_size
        while remaining is None or remaining:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            read_size = (
                chunk_size if remaining is None else min(chunk_size, remaining)
            )
            block = fh.read(read_size)
            if not block:
                if remaining is None:
                    break
                raise OSError(
                    f"{Path(path).name} changed while preparing the transfer "
                    f"(expected {expected_size} bytes)"
                )
            payload.extend(block)
            crc = crc16_ccitt_update(crc, block)
            if on_chunk is not None:
                on_chunk(len(block))
            if remaining is not None:
                remaining -= len(block)
        if expected_size is not None and fh.read(1):
            raise OSError(
                f"{Path(path).name} changed while preparing the transfer "
                f"(expected {expected_size} bytes)"
            )
    return bytes(payload), crc
