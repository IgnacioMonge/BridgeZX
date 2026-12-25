"""Pack and parse BridgeZX BRX2/BRN2 indexed multi-section server containers.

Binary container layout (file offset 0, loaded into RAM at PAYLOAD_ADDR = 0x8000):
  +0x00  3 B  JP start (0xC3, entry_lo, entry_hi)
  +0x03  4 B  signature ("BRX2" Classic or "BRN2" Next)
  +0x07  2 B  total_file_size (u16, exact file length <= 65535)
  +0x09  4 B  "BLD1"
  +0x0D  2 B  loader_size (u16)
  +0x0F  2 B  loader_crc  (u16)
  +0x11  8 B  pair_ticket (8 zero bytes when unpaired, 8 ASCII hex digits paired)
  +0x19  1 B  section_count (1..8)
  +0x1A  1 B  container_flags (0)
  +0x1B  N*12 section_table entries:
                <BBHHHHH = (sec_id, sec_flags, file_off, disk_size,
                            load_addr, raw_size, crc16)
  +hdr_end    concatenated section payloads (in table order)
"""

from __future__ import annotations

import argparse
import binascii
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from zx0 import dzx0_v2_decode, zx0_v2

PAYLOAD_ADDR = 0x8000
PAYLOAD_CORE_ADDR = 0x8080
PAYLOAD_HEADER_LEN = 27
SEC_ENTRY_STRUCT = struct.Struct("<BBHHHHH")
SEC_ENTRY_SIZE = SEC_ENTRY_STRUCT.size  # 12
HEADER_STRUCT = struct.Struct("<BH4sH4sHH8sBB")
MAX_SECTIONS = 8
CONTAINER_MAX_SIZE = 0xFFFF
ZX0_INPLACE_DELTA = 16

SEC_CORE = 0
SEC_RCV = 1
SEC_SND = 2
SEC_INIT = 3
SEC_UPD = 4
SEC_UART_HI = 5

SEC_FLAG_ZX0 = 0x01
SEC_FLAG_BOOT = 0x02
SEC_FLAG_RECV = 0x04
SEC_FLAG_SEND = 0x08
SEC_FLAG_ONDEMAND = 0x10

RAM_CEILING = {
    b"BRX2": 0x8000 + 0x57C0,  # 0xD7C0
    b"BRN2": 0x8000 + 0x56C0,  # 0xD6C0
}

SECTION_SPECS = {
    "classic": (
        ("core", SEC_CORE, SEC_FLAG_BOOT, "sec_core.bin", "PAYLOAD_CORE_ADDR", 0xBFC0),
        ("rcv", SEC_RCV, SEC_FLAG_RECV, "sec_rcv.bin", "core_end", 0xBFC0),
        ("snd", SEC_SND, SEC_FLAG_SEND, "sec_snd.bin", "core_end", 0xD7C0),
        ("init", SEC_INIT, SEC_FLAG_RECV, "sec_init.bin", "CLASSIC_INIT_ADDR", 0xD7C0),
        ("upd", SEC_UPD, SEC_FLAG_ONDEMAND, "sec_upd.bin", "CLASSIC_UPD_ADDR", 0xD7C0),
    ),
    "next": (
        ("core", SEC_CORE, SEC_FLAG_BOOT, "sec_core.bin", "PAYLOAD_CORE_ADDR", 0xD000),
        ("uart_hi", SEC_UART_HI, SEC_FLAG_BOOT, "sec_uart_hi.bin", "uart_hi_start", 0xD6C0),
        ("rcv", SEC_RCV, SEC_FLAG_RECV, "sec_rcv.bin", "core_end", 0xD000),
        ("snd", SEC_SND, SEC_FLAG_SEND, "sec_snd.bin", "core_end", 0xD000),
    ),
}


@dataclass(frozen=True)
class SectionInfo:
    sec_id: int
    sec_flags: int
    file_off: int
    disk_size: int
    load_addr: int
    raw_size: int
    crc16: int
    data: bytes


@dataclass(frozen=True)
class ContainerInfo:
    entry: int
    signature: bytes
    total_size: int
    loader_size: int
    loader_crc: int
    pair_ticket: bytes
    container_flags: int
    header_size: int
    sections: tuple[SectionInfo, ...]


def crc16_ccitt(data: bytes) -> int:
    return binascii.crc_hqx(data, 0xFFFF)


def parse_symbols(sym_path: Path) -> dict[str, int]:
    return {
        name: int(value, 16)
        for name, value in re.findall(
            r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
            sym_path.read_text(encoding="utf-8"),
            re.M,
        )
    }


def parse_container(data: bytes) -> ContainerInfo:
    if len(data) < PAYLOAD_HEADER_LEN:
        raise ValueError(f"Container shorter than {PAYLOAD_HEADER_LEN}-byte header")
    (
        opcode,
        entry,
        signature,
        total_size,
        bld_magic,
        loader_size,
        loader_crc,
        pair_ticket,
        sec_count,
        container_flags,
    ) = HEADER_STRUCT.unpack_from(data, 0)
    if opcode != 0xC3:
        raise ValueError(f"Invalid entry opcode 0x{opcode:02X}")
    if signature not in RAM_CEILING:
        raise ValueError(f"Unknown container signature {signature!r}")
    if total_size != len(data):
        raise ValueError(f"Declared size {total_size} != actual {len(data)}")
    if bld_magic != b"BLD1":
        raise ValueError(f"Missing BLD1 loader record ({bld_magic!r})")
    if not 1 <= sec_count <= MAX_SECTIONS:
        raise ValueError(f"Invalid section count {sec_count}")
    header_size = PAYLOAD_HEADER_LEN + sec_count * SEC_ENTRY_SIZE
    if header_size > len(data) or header_size > PAYLOAD_CORE_ADDR - PAYLOAD_ADDR:
        raise ValueError(f"Invalid header size {header_size}")

    ceiling = RAM_CEILING[signature]
    sections: list[SectionInfo] = []
    core_bounds = None
    for i in range(sec_count):
        off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
        sec_id, sec_flags, file_off, disk_size, load_addr, raw_size, expected_crc = (
            SEC_ENTRY_STRUCT.unpack_from(data, off)
        )
        if file_off < header_size or file_off + disk_size > total_size:
            raise ValueError(f"Section {sec_id} out of file bounds")
        if sec_flags & SEC_FLAG_ZX0:
            if disk_size == 0 or disk_size >= raw_size:
                raise ValueError(
                    f"Compressed section {sec_id} invalid sizes: disk={disk_size}, raw={raw_size}"
                )
            ram_end = load_addr + raw_size + ZX0_INPLACE_DELTA
        else:
            if disk_size != raw_size:
                raise ValueError(f"Uncompressed section {sec_id} has disk_size != raw_size")
            ram_end = load_addr + raw_size
        if load_addr < PAYLOAD_CORE_ADDR or ram_end > ceiling:
            raise ValueError(
                f"Section {sec_id} RAM range 0x{load_addr:04X}..0x{ram_end:04X} "
                f"exceeds 0x{ceiling:04X}"
            )
        blob = data[file_off : file_off + disk_size]
        actual_crc = crc16_ccitt(blob)
        if actual_crc != expected_crc:
            raise ValueError(
                f"Section {sec_id} CRC mismatch: expected 0x{expected_crc:04X}, got 0x{actual_crc:04X}"
            )
        if sec_id == SEC_CORE:
            core_bounds = (load_addr, load_addr + raw_size)
        sections.append(
            SectionInfo(sec_id, sec_flags, file_off, disk_size, load_addr, raw_size, expected_crc, blob)
        )
    if core_bounds is None or not (core_bounds[0] <= entry < core_bounds[1]):
        raise ValueError(f"Entry 0x{entry:04X} outside CORE {core_bounds}")
    # Verify table order never lets a later active section's RAM/ZX0-staging span
    # clobber an earlier active section in either RECV or SEND mode.
    for mode_mask in (SEC_FLAG_BOOT | SEC_FLAG_RECV, SEC_FLAG_BOOT | SEC_FLAG_SEND):
        loaded_spans: list[tuple[int, int, int]] = []
        for s in sections:
            if not (s.sec_flags & mode_mask):
                continue
            s_end = s.load_addr + s.raw_size + (ZX0_INPLACE_DELTA if (s.sec_flags & SEC_FLAG_ZX0) else 0)
            for prev_id, p_start, p_end in loaded_spans:
                if s.load_addr < p_end and p_start < s_end:
                    raise ValueError(
                        f"Section {s.sec_id} [0x{s.load_addr:04X}..0x{s_end:04X}) overlaps "
                        f"earlier active section {prev_id} [0x{p_start:04X}..0x{p_end:04X})"
                    )
            loaded_spans.append((s.sec_id, s.load_addr, s.load_addr + s.raw_size))
    return ContainerInfo(
        entry=entry,
        signature=signature,
        total_size=total_size,
        loader_size=loader_size,
        loader_crc=loader_crc,
        pair_ticket=pair_ticket,
        container_flags=container_flags,
        header_size=header_size,
        sections=tuple(sections),
    )


def load_container_into_mem(
    mem: bytearray,
    data: bytes,
    *,
    mode: str = "recv",
    extra_ids: tuple[int, ...] = (),
) -> ContainerInfo:
    """Populate a 64 KiB Z80 memory image from a BRX2/BRN2 container."""
    info = parse_container(data)
    mem[PAYLOAD_ADDR : PAYLOAD_ADDR + info.header_size] = data[: info.header_size]
    if mode == "recv":
        mask = SEC_FLAG_BOOT | SEC_FLAG_RECV
    elif mode == "send":
        mask = SEC_FLAG_BOOT | SEC_FLAG_SEND
    elif mode == "core":
        mask = SEC_FLAG_BOOT
    else:
        raise ValueError(f"Unknown container load mode: {mode!r}")
    for sec in info.sections:
        if (sec.sec_flags & mask) or (sec.sec_id in extra_ids):
            if sec.sec_flags & SEC_FLAG_ZX0:
                decoded, min_delta = dzx0_v2_decode(sec.data, sec.raw_size)
                if len(decoded) != sec.raw_size:
                    raise ValueError(
                        f"Section {sec.sec_id} ZX0 decoded {len(decoded)} B != {sec.raw_size} B"
                    )
                if min_delta > ZX0_INPLACE_DELTA:
                    raise ValueError(
                        f"Section {sec.sec_id} ZX0 in-place delta {min_delta} > {ZX0_INPLACE_DELTA}"
                    )
                mem[sec.load_addr : sec.load_addr + sec.raw_size] = decoded
            else:
                mem[sec.load_addr : sec.load_addr + sec.raw_size] = sec.data
    return info


def materialize_ram_image(
    data: bytes,
    *,
    mode: str = "recv",
    extra_ids: tuple[int, ...] = (),
) -> bytes:
    """Return a flat RAM slice starting at PAYLOAD_ADDR (0x8000) for emulators/tests."""
    mem = bytearray(65536)
    info = load_container_into_mem(mem, data, mode=mode, extra_ids=extra_ids)
    mask = (
        SEC_FLAG_BOOT | SEC_FLAG_RECV
        if mode == "recv"
        else SEC_FLAG_BOOT | SEC_FLAG_SEND
        if mode == "send"
        else SEC_FLAG_BOOT
    )
    end = PAYLOAD_ADDR + info.header_size
    for sec in info.sections:
        if (sec.sec_flags & mask) or (sec.sec_id in extra_ids):
            end = max(end, sec.load_addr + sec.raw_size)
    return bytes(mem[PAYLOAD_ADDR:end])


def listing_z80n_addresses(lst_text: str, *, mode: str = "recv") -> set[int]:
    """Extract Z80N extended opcode PCs (ED 23/31/91/92) from the active sections only."""
    skip_marker = "DEFINE BUILD_SEC_SND" if mode == "recv" else "DEFINE BUILD_SEC_RCV"
    end_marker = "UNDEFINE BUILD_SEC_SND" if mode == "recv" else "UNDEFINE BUILD_SEC_RCV"
    skip = False
    addrs: set[int] = set()
    pattern = re.compile(r"^\s*\d+[+ ]*([0-9A-Fa-f]{4}) ED (?:23|31|91|92)\b")
    for line in lst_text.splitlines():
        if "~" not in line[:20]:
            if skip_marker in line:
                skip = True
                continue
            if end_marker in line:
                skip = False
                continue
        if skip:
            continue
        m = pattern.match(line)
        if m:
            addrs.add(int(m.group(1), 16))
    return addrs


def pack_container(
    target: str,
    build_dir: Path,
    sym_path: Path,
    out_path: Path,
    *,
    compress: bool = True,
) -> ContainerInfo:
    if target not in SECTION_SPECS:
        raise ValueError(f"Unknown target: {target}")
    sig = b"BRN2" if target == "next" else b"BRX2"
    syms = parse_symbols(sym_path)
    entry = syms["start"]
    loader_size = syms["LOADER_SIZE"]
    loader_crc = syms["LOADER_CRC"]
    specs = SECTION_SPECS[target]
    header_size = PAYLOAD_HEADER_LEN + len(specs) * SEC_ENTRY_SIZE
    assert header_size <= PAYLOAD_CORE_ADDR - PAYLOAD_ADDR

    entries: list[bytes] = []
    blobs: list[bytes] = []
    file_off = header_size
    for name, sec_id, sec_flags, filename, addr_sym, ceiling in specs:
        raw = (build_dir / filename).read_bytes()
        load_addr = syms[addr_sym]
        if load_addr < PAYLOAD_CORE_ADDR or load_addr + len(raw) > ceiling:
            raise ValueError(
                f"{target}/{name}: 0x{load_addr:04X}..0x{load_addr + len(raw):04X} "
                f"exceeds ceiling 0x{ceiling:04X}"
            )
        stored = raw
        flags = sec_flags
        if compress and len(raw) > 0 and load_addr + len(raw) + ZX0_INPLACE_DELTA <= ceiling:
            packed = zx0_v2(raw)
            decoded, min_delta = dzx0_v2_decode(packed, len(raw))
            if decoded != raw:
                raise ValueError(f"{target}/{name}: ZX0 round-trip verification failed")
            if len(packed) < len(raw) and min_delta <= ZX0_INPLACE_DELTA:
                stored = packed
                flags |= SEC_FLAG_ZX0
        sec_crc = crc16_ccitt(stored)
        entries.append(
            SEC_ENTRY_STRUCT.pack(
                sec_id,
                flags,
                file_off,
                len(stored),
                load_addr,
                len(raw),
                sec_crc,
            )
        )
        blobs.append(stored)
        file_off += len(stored)

    if file_off > CONTAINER_MAX_SIZE:
        raise ValueError(f"{target} container exceeds {CONTAINER_MAX_SIZE} bytes: {file_off}")

    header = HEADER_STRUCT.pack(
        0xC3,
        entry,
        sig,
        file_off,
        b"BLD1",
        loader_size,
        loader_crc,
        bytes(8),
        len(specs),
        0,
    )
    container = header + b"".join(entries) + b"".join(blobs)
    info = parse_container(container)
    out_path.write_bytes(container)
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description="Pack BRX2/BRN2 server container")
    parser.add_argument("--target", choices=("classic", "next"), required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--sym", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--no-zx0", action="store_true", help="Disable per-section ZX0 compression")
    args = parser.parse_args()
    info = pack_container(
        args.target, args.build_dir, args.sym, args.out, compress=not args.no_zx0
    )
    summary = ", ".join(
        f"id={s.sec_id}@{s.load_addr:04X}:{s.disk_size}/{s.raw_size}B"
        + ("(zx0)" if s.sec_flags & SEC_FLAG_ZX0 else "")
        for s in info.sections
    )
    print(f"Packed {args.out.name} ({info.signature.decode()}): {info.total_size} B [{summary}]")


if __name__ == "__main__":
    main()
