"""LAIN framing, BRXQ v3 manifests, handshake, and ACK detection."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence, Tuple

from . import constants as C
from .crc import (
    crc16_ccitt_bytes,
    crc16_ccitt_file,
    crc16_ccitt_file_snapshot,
    crc16_ccitt_update,
)
from .names import format_fixed_ascii, format_manifest_file_size, format_spectrum_size, validate_remote_path

QUEUE_MANIFEST_VERSION = 3
QUEUE_MANIFEST_SIZE_BYTES = 6
MAX_BRXQ_NAME_LEN = C.MAX_REL_PATH_LEN
QUEUE_MANIFEST_FIXED_BYTES = 40
QUEUE_MANIFEST_ENTRY_FIXED_BYTES = 1 + QUEUE_MANIFEST_SIZE_BYTES + 1
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_UINT16_MAX = 0xFFFF
COMPRESSED_SIZE_FLAG = 1 << 31
LAIN_HEADER = struct.Struct("<4sIH2sBBB")
LAIN_HEADER_SIZE = LAIN_HEADER.size


def compressed_file_header(header: bytes) -> bytes:
    """Set z1's size flag on a locally constructed file header; preserve CRC."""
    size = int.from_bytes(header[4:8], 'little')
    if size & COMPRESSED_SIZE_FLAG:
        raise ValueError("Compressed file size must fit in 31 bits")
    size |= COMPRESSED_SIZE_FLAG
    return header[:4] + size.to_bytes(4, 'little') + header[8:]


def lain_handshake_packet() -> bytes:
    return lain_data_header(0, 0, index=1, total=1, name="PING")


def lain_data_header(
    payload_length: int,
    payload_crc: int,
    index: int,
    total: int,
    name: str,
    *,
    classic_z1: bool = False,
) -> bytes:
    if not isinstance(payload_length, int) or not 0 <= payload_length <= _UINT32_MAX:
        raise ValueError("LAIN payload length must be a u32 value")
    name_b = _encode_lain_name(name)
    # Classic reserves FN bit 31 for compression. FL uses all 32 bits for raw data.
    marker = b"FL" if classic_z1 and payload_length & COMPRESSED_SIZE_FLAG else b"FN"
    return LAIN_HEADER.pack(
        b"LAIN", payload_length,
        payload_crc & 0xFFFF, marker, index & 0xFF, total & 0xFF, len(name_b),
    ) + name_b


def parse_received_file_header(header: bytes) -> tuple[int, int | None, int]:
    """Parse the fixed LAIN v2 prefix for a single uncompressed file."""
    size, crc, index, total, name_len = parse_received_envelope(header)
    if index != 1 or total != 1:
        raise ValueError("Receiver accepts one file per connection")
    return size, crc, name_len


def is_received_ping_header(header: bytes) -> bool:
    """Return True for a non-destructive P2P peer probe (index=0, total=1, size=0)."""
    if len(header) != LAIN_HEADER_SIZE:
        return False
    magic, size, _crc, marker, index, total, name_len = LAIN_HEADER.unpack(header)
    return (
        magic == b"LAIN"
        and size == 0
        and marker == b"FN"
        and index == 0
        and total == 1
        and name_len == 4
    )


def parse_received_envelope(header: bytes) -> tuple[int, int | None, int, int, int]:
    """Validate a reverse LAIN envelope before reading its bounded body/name.

    A file marked ``FT`` was sent in one pass: its CRC follows its data and
    is None here. So was one marked ``FX``, whose bytes are also masked.
    Manifests and older senders' files (``FN``) carry their CRC.
    """
    if len(header) != LAIN_HEADER_SIZE:
        raise ValueError("LAIN header has the wrong size")
    magic, size, crc, marker, index, total, name_len = LAIN_HEADER.unpack(header)
    if (magic != b"LAIN" or marker not in (b"FN", b"FT", b"FX")
            or (index == 0 and marker != b"FN")):
        raise ValueError("Invalid LAIN file header")
    if not 1 <= total <= C.MAX_BATCH_FILES or not 0 <= index <= total:
        raise ValueError("Invalid LAIN file index/count")
    if not 1 <= name_len <= C.MAX_REL_PATH_LEN:
        raise ValueError("LAIN name length must be 1..127 bytes")
    if index == 0 and not QUEUE_MANIFEST_FIXED_BYTES <= size <= C.QUEUE_BUF_BYTES:
        raise ValueError("Manifest exceeds its 40..4096 byte bounds")
    return size, crc if marker == b"FN" else None, index, total, name_len


# A long run of 0xFF on the ESP's UART at 2 Mbaud stopped sends from a real
# Next. It masks its files with the low bytes of its CRC-16 table, by offset.
_FILE_MASK = bytes(crc16_ccitt_update(0, bytes([index])) & 0xFF for index in range(256))


def received_file_is_masked(header: bytes) -> bool:
    return header[10:12] == b"FX"


def unmask_received(data: bytes, offset: int) -> bytes:
    """Undo the mask of file bytes that start at this offset in the file."""
    start = offset % 256
    mask = (_FILE_MASK * ((start + len(data)) // 256 + 1))[start:start + len(data)]
    return (int.from_bytes(data, "little") ^ int.from_bytes(mask, "little")).to_bytes(
        len(data), "little"
    )


def decode_received_name(data: bytes, expected_len: int) -> str:
    """Decode an exact printable-ASCII LAIN name."""
    if len(data) != expected_len:
        raise ValueError("LAIN name is truncated")
    if any(byte < 0x20 or byte > 0x7E for byte in data):
        raise ValueError("LAIN name must be printable ASCII")
    return data.decode("ascii")


# A ZX->PC manifest names its sender in op_id; 1 (older builds) names none, and
# another computer sends a random one. A Next that can mask its files sends
# MASKING_NEXT, and does so once the reply to its manifest is "OX".
MASKING_NEXT = 0x103
RECEIVED_SENDERS = {2: "classic", 3: "next", MASKING_NEXT: "next"}


@dataclass(frozen=True)
class ReceivedManifest:
    op_id: int
    global_files: int
    offset: int
    ordinal: int
    total_manifests: int
    global_bytes: int
    global_dirs: int
    local_bytes: int
    entries: tuple[tuple[str, str], ...]


def parse_received_manifest(body: bytes) -> ReceivedManifest:
    """Decode validated BRXQ v3 fields; size strings remain display-only."""
    validate_queue_manifest_payload(body)
    metadata = struct.unpack_from("<QHHHHIH", body, 18)
    entries = []
    cursor = QUEUE_MANIFEST_FIXED_BYTES
    for _ in range(body[5]):
        size_text = body[cursor + 1:cursor + 7].decode("ascii").strip()
        length = body[cursor + 7]
        cursor += QUEUE_MANIFEST_ENTRY_FIXED_BYTES
        leaf = body[cursor:cursor + length].decode("ascii")
        cursor += length
        entries.append((leaf, size_text))
    return ReceivedManifest(*metadata, int.from_bytes(body[6:10], "little"), tuple(entries))


def build_cancel_frame(op_id: int) -> bytes:
    """Build the correlated BRXCANCEL control frame (all integers LE)."""
    if not isinstance(op_id, int) or not 1 <= op_id <= _UINT64_MAX:
        raise ValueError("Cancel op_id must be a nonzero u64")
    payload = b"BRXC" + struct.pack("<Q", op_id)
    return lain_data_header(
        len(payload),
        crc16_ccitt_bytes(payload),
        index=0,
        total=1,
        name="BRXCANCEL",
    ) + payload


def _encode_lain_name(name: str) -> bytes:
    """Encode an FN name exactly; the one-byte field permits up to 255 bytes."""
    if not isinstance(name, str):
        raise ValueError("LAIN name must be text")
    try:
        name_b = name.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("LAIN name must be ASCII") from exc
    if len(name_b) > 255:
        raise ValueError("LAIN name exceeds 255 bytes")
    return name_b


def _spectrum_entry_name(item: str | Path) -> str:
    """Spectrum remote path or leaf for a BRXQ entry.

    Plain strings are used as-is (may contain '/'). Path objects are local
    filesystem paths and contribute only their leaf name.
    """
    if isinstance(item, Path):
        return item.name
    return str(item)


def count_remote_directories(paths: Sequence[str | Path]) -> int:
    """Count every unique parent prefix in the complete logical queue."""
    directories: set[str] = set()
    for item in paths:
        parts = _spectrum_entry_name(item).split("/")
        for depth in range(1, len(parts)):
            directories.add("/".join(parts[:depth]))
    count = len(directories)
    if count > _UINT16_MAX:
        raise ValueError("Manifest directory count exceeds 65535")
    return count


def build_queue_manifest_header(
    payload: bytes,
    total_files: int,
) -> bytes:
    """Build the exact LAIN envelope for one BRXQ v3 manifest."""
    if not 1 <= total_files <= C.MAX_BATCH_FILES:
        raise ValueError(f"Manifest requires 1..{C.MAX_BATCH_FILES} files")
    if (
        len(payload) < QUEUE_MANIFEST_FIXED_BYTES
        or payload[:4] != b"BRXQ"
        or payload[4] != QUEUE_MANIFEST_VERSION
        or payload[5] != total_files
    ):
        raise ValueError("Manifest body count/version does not match its LAIN header")
    return lain_data_header(
        len(payload),
        crc16_ccitt_bytes(payload),
        index=0,
        total=total_files,
        name="BRXQUEUE",
    )


def encode_brxq_name(name: str, *, max_len: int = MAX_BRXQ_NAME_LEN) -> bytes:
    """Encode a BRXQ entry path exactly, after strict remote validation."""
    if not isinstance(name, str):
        raise ValueError("BRXQ path must be text")
    validate_remote_path(name, max_len=max_len)
    return name.encode("ascii")


def queue_manifest_payload_size(paths: Sequence[str | Path]) -> int:
    """Return the exact BRXQ v3 body size without reading file contents."""
    # ``[]`` is retained for the transfer partitioner's fixed-size baseline;
    # every real manifest body is still constrained to the wire batch count.
    if len(paths) > C.MAX_BATCH_FILES:
        raise ValueError(f"Manifest requires 1..{C.MAX_BATCH_FILES} files")
    encoded_names = [encode_brxq_name(_spectrum_entry_name(path)) for path in paths]
    return QUEUE_MANIFEST_FIXED_BYTES + sum(
        QUEUE_MANIFEST_ENTRY_FIXED_BYTES + len(name) for name in encoded_names
    )


def build_queue_manifest_payload(
    paths: Sequence[str | Path],
    total_payload: int,
    sizes: Sequence[int] | None = None,
    *,
    op_id: int = 1,
    global_files: int | None = None,
    global_offset: int = 0,
    ordinal: int = 1,
    total_manifests: int = 1,
    global_bytes: int | None = None,
    global_unique_dirs: int | None = None,
) -> bytes:
    """Build a self-contained BRXQ v3 manifest body (no LAIN header).

    ``paths`` are Spectrum remote names (leaf or DIR/LEAF). Path objects use
    their leaf ``.name``.

    The optional metadata defaults describe one standalone manifest. Production
    queue planning supplies the complete logical-queue values for every body.
    """
    n = len(paths)
    if not 1 <= n <= C.MAX_BATCH_FILES:
        raise ValueError(f"Manifest requires 1..{C.MAX_BATCH_FILES} files")
    if sizes is not None and len(sizes) != n:
        raise ValueError("Manifest sizes must match paths length")
    if not isinstance(op_id, int) or not 1 <= op_id <= _UINT64_MAX:
        raise ValueError("Manifest op_id must be a nonzero u64")
    entry_names = [_spectrum_entry_name(p) for p in paths]
    encoded_names = [encode_brxq_name(name) for name in entry_names]
    if sizes is None:
        entry_sizes = tuple(Path(paths[i]).stat().st_size for i in range(n))
    else:
        entry_sizes = tuple(sizes)
    if any(not isinstance(size, int) or not 0 <= size <= _UINT32_MAX for size in entry_sizes):
        raise ValueError("Manifest file sizes must be u32 values")
    if sum(entry_sizes) != total_payload:
        raise ValueError("Manifest payload total does not match entry sizes")
    if not isinstance(total_payload, int) or not 0 <= total_payload <= _UINT32_MAX:
        raise ValueError("Manifest payload total must be a u32 value")
    if global_bytes is None:
        global_bytes = total_payload
    if global_files is None:
        global_files = n
    if not isinstance(global_files, int) or not 1 <= global_files <= C.MAX_QUEUE_FILES:
        raise ValueError(f"Manifest global file count requires 1..{C.MAX_QUEUE_FILES} files")
    if not isinstance(global_bytes, int) or not 0 <= global_bytes <= _UINT32_MAX:
        raise ValueError("Manifest global payload total must be a u32 value")
    if not isinstance(global_offset, int) or not 0 <= global_offset <= _UINT16_MAX:
        raise ValueError("Manifest global offset must be a u16 value")
    if global_offset + n > global_files:
        raise ValueError("Manifest global offset and local count exceed global files")
    if not isinstance(ordinal, int) or not 1 <= ordinal <= _UINT16_MAX:
        raise ValueError("Manifest ordinal must be a positive u16")
    if not isinstance(total_manifests, int) or not 1 <= total_manifests <= _UINT16_MAX:
        raise ValueError("Manifest total count must be a positive u16")
    if ordinal > total_manifests:
        raise ValueError("Manifest ordinal exceeds total manifests")
    min_manifests = (global_files + C.MAX_BATCH_FILES - 1) // C.MAX_BATCH_FILES
    if not min_manifests <= total_manifests <= global_files:
        raise ValueError("Manifest total count is inconsistent with global files")
    if total_payload > global_bytes:
        raise ValueError("Manifest local payload exceeds global payload")
    if total_manifests == 1 and total_payload != global_bytes:
        raise ValueError("Single manifest local payload differs from global payload")
    if ordinal == 1 and global_offset != 0:
        raise ValueError("First manifest must start at global offset zero")
    manifest_end = global_offset + n
    if ordinal == total_manifests:
        if manifest_end != global_files:
            raise ValueError("Final manifest does not close the global file range")
    elif manifest_end >= global_files:
        raise ValueError("Intermediate manifest leaves no global files pending")
    if global_unique_dirs is None:
        global_unique_dirs = count_remote_directories(entry_names)
    if not isinstance(global_unique_dirs, int) or not 0 <= global_unique_dirs <= _UINT16_MAX:
        raise ValueError("Manifest global directory count must be a u16 value")
    manifest_size = QUEUE_MANIFEST_FIXED_BYTES + sum(
        QUEUE_MANIFEST_ENTRY_FIXED_BYTES + len(name) for name in encoded_names
    )
    if manifest_size > C.QUEUE_BUF_BYTES:
        raise ValueError(
            f"Manifest is {manifest_size} bytes; maximum is {C.QUEUE_BUF_BYTES}"
        )
    out = bytearray()
    out.extend(b"BRXQ")
    out.append(QUEUE_MANIFEST_VERSION & 0xFF)
    out.append(n & 0xFF)
    out.extend(struct.pack("<I", total_payload & 0xFFFFFFFF))
    out.extend(format_fixed_ascii(format_spectrum_size(global_bytes), 8).encode("ascii"))
    out.extend(struct.pack("<Q", op_id))
    out.extend(struct.pack("<H", global_files))
    out.extend(struct.pack("<H", global_offset))
    out.extend(struct.pack("<H", ordinal))
    out.extend(struct.pack("<H", total_manifests))
    out.extend(struct.pack("<I", global_bytes))
    out.extend(struct.pack("<H", global_unique_dirs))

    for i, name_b in enumerate(encoded_names):
        size = entry_sizes[i]

        out.append((i + 1) & 0xFF)
        out.extend(
            format_fixed_ascii(
                format_manifest_file_size(size), QUEUE_MANIFEST_SIZE_BYTES
            ).encode("ascii")
        )
        out.append(len(name_b) & 0xFF)
        out.extend(name_b)

    assert len(out) == manifest_size
    return bytes(out)


def validate_queue_manifest_payload(
    payload: bytes,
    *,
    expected_local_bytes: int | None = None,
    expected_op_id: int | None = None,
    expected_global_files: int | None = None,
    expected_global_bytes: int | None = None,
    expected_global_unique_dirs: int | None = None,
    expected_offset: int | None = None,
    expected_ordinal: int | None = None,
    expected_total_manifests: int | None = None,
) -> None:
    """Validate a complete BRXQ v3 body before CRC or network activity."""
    if not isinstance(payload, bytes) or len(payload) < QUEUE_MANIFEST_FIXED_BYTES:
        raise ValueError("Manifest body is shorter than its 40-byte header")
    if len(payload) > C.QUEUE_BUF_BYTES:
        raise ValueError("Manifest exceeds its 4096 byte bound")
    if payload[:4] != b"BRXQ" or payload[4] != QUEUE_MANIFEST_VERSION:
        raise ValueError("Manifest body is not BRXQ v3")
    local_files = payload[5]
    if not 1 <= local_files <= C.MAX_BATCH_FILES:
        raise ValueError("Manifest requires 1..99 files")
    local_bytes = struct.unpack_from("<I", payload, 6)[0]
    display = payload[10:18]
    op_id = struct.unpack_from("<Q", payload, 18)[0]
    global_files = struct.unpack_from("<H", payload, 26)[0]
    offset = struct.unpack_from("<H", payload, 28)[0]
    ordinal = struct.unpack_from("<H", payload, 30)[0]
    total_manifests = struct.unpack_from("<H", payload, 32)[0]
    global_bytes = struct.unpack_from("<I", payload, 34)[0]
    global_dirs = struct.unpack_from("<H", payload, 38)[0]
    if not op_id:
        raise ValueError("Manifest op_id must be nonzero")
    if not 1 <= global_files <= C.MAX_QUEUE_FILES:
        raise ValueError("Manifest global file count is invalid")
    if not 1 <= ordinal <= total_manifests:
        raise ValueError("Manifest ordinal is invalid")
    min_manifests = (global_files + C.MAX_BATCH_FILES - 1) // C.MAX_BATCH_FILES
    if not min_manifests <= total_manifests <= global_files:
        raise ValueError("Manifest total count is inconsistent with global files")
    if offset + local_files > global_files:
        raise ValueError("Manifest global offset is invalid")
    if local_bytes > global_bytes:
        raise ValueError("Manifest local payload exceeds global payload")
    if total_manifests == 1 and local_bytes != global_bytes:
        raise ValueError("Single manifest local payload differs from global payload")
    if ordinal == 1 and offset != 0:
        raise ValueError("First manifest must start at global offset zero")
    manifest_end = offset + local_files
    if ordinal == total_manifests:
        if manifest_end != global_files:
            raise ValueError("Final manifest does not close the global file range")
    elif manifest_end >= global_files:
        raise ValueError("Intermediate manifest leaves no global files pending")
    if display != format_fixed_ascii(format_spectrum_size(global_bytes), 8).encode("ascii"):
        raise ValueError("Manifest global size display is invalid")
    cursor = QUEUE_MANIFEST_FIXED_BYTES
    for expected_index in range(1, local_files + 1):
        if cursor + QUEUE_MANIFEST_ENTRY_FIXED_BYTES > len(payload):
            raise ValueError("Manifest entry is truncated")
        index = payload[cursor]
        size_text = payload[cursor + 1 : cursor + 1 + QUEUE_MANIFEST_SIZE_BYTES]
        name_len = payload[cursor + 1 + QUEUE_MANIFEST_SIZE_BYTES]
        cursor += QUEUE_MANIFEST_ENTRY_FIXED_BYTES
        if index != expected_index:
            raise ValueError("Manifest entry indices are not contiguous")
        if not 1 <= name_len <= MAX_BRXQ_NAME_LEN:
            raise ValueError("Manifest entry name length is invalid")
        if cursor + name_len > len(payload):
            raise ValueError("Manifest entry name is truncated")
        name_b = payload[cursor : cursor + name_len]
        cursor += name_len
        try:
            name = name_b.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ValueError("Manifest entry name is not ASCII") from exc
        encode_brxq_name(name)
        # The field is display-only; ensure it remains printable fixed ASCII.
        if any(byte < 0x20 or byte > 0x7E for byte in size_text):
            raise ValueError("Manifest entry size display is invalid")
        if not size_text.decode("ascii").strip():
            raise ValueError("Manifest entry size display is empty")
    expected_len = cursor
    if len(payload) != expected_len:
        raise ValueError("Manifest body has trailing bytes")
    if expected_local_bytes is not None and local_bytes != expected_local_bytes:
        raise ValueError("Manifest local payload total is inconsistent")
    if expected_op_id is not None and op_id != expected_op_id:
        raise ValueError("Manifest op_id differs across bodies")
    checks = (
        (expected_global_files, global_files, "global file count"),
        (expected_global_bytes, global_bytes, "global payload total"),
        (expected_global_unique_dirs, global_dirs, "global directory count"),
        (expected_offset, offset, "global offset"),
        (expected_ordinal, ordinal, "manifest ordinal"),
        (expected_total_manifests, total_manifests, "total manifests"),
    )
    for expected, actual, label in checks:
        if expected is not None and actual != expected:
            raise ValueError(f"Manifest {label} is inconsistent")


def build_file_frame(
    path: str | Path,
    *,
    spectrum_name: str,
    index: int,
    total: int,
    expected_size: int | None = None,
    on_chunk: Callable[[int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    payload_out: list[bytes] | None = None,
) -> Tuple[bytes, int, int]:
    """Return (header, payload_len, crc) for a real file transfer."""
    p = Path(path)
    plen = p.stat().st_size if expected_size is None else expected_size
    if not isinstance(plen, int) or not 0 <= plen <= _UINT32_MAX:
        raise ValueError("File size must be a u32 value")
    if payload_out is None:
        crc = crc16_ccitt_file(
            p,
            expected_size=expected_size,
            on_chunk=on_chunk,
            cancel=cancel,
        )
    else:
        payload, crc = crc16_ccitt_file_snapshot(
            p,
            expected_size=expected_size,
            on_chunk=on_chunk,
            cancel=cancel,
        )
        payload_out.append(payload)
    header = lain_data_header(plen, crc, index=index, total=total, name=spectrum_name)
    return header, plen, crc
