#!/usr/bin/env python3
"""Official BridgeZX hardware transfer regression."""

from __future__ import annotations

import argparse
import secrets
import sys
import tempfile
import time
from pathlib import Path
from typing import Sequence

# Allow running from client/ without install
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import constants as C
from bridgezx.names import (
    adapt_remote_path,
    materialize_remote_paths,
    validate_remote_path,
)
from bridgezx.protocol import (
    build_queue_manifest_header,
    build_queue_manifest_payload,
    count_remote_directories,
)
from bridgezx.transfer import (
    ProbeResult,
    ProgressSnapshot,
    _abort_socket,
    _connect,
    _handshake,
    _ms_to_s,
    _partition_queue,
    _recv_reply,
    _send_all,
    _transfer_faults,
    default_progress_printer,
    finish_progress_line,
    probe,
    send_queue,
    wait_until_ready,
)

DEFAULT_IP = "192.168.0.198"
DEFAULT_DESTINATION = "brzxtest"
DEFAULT_LEASE_WAIT_S = 24.0  # Server lease is at most ~20.5s at 50Hz.
WORKDIR = Path(tempfile.gettempdir()) / "bridgezx-multitest"
OFFICIAL_SCENARIOS = (
    "batch",
    "multibatch",
    "large",
    "limit",
    "cancel",
    "terminal",
    "lease",
)

# Twelve files across parent depths 1..5. Printable ASCII punctuation stresses
# adaptation, preview, manifest, aliasing and server rendering. Intermediate
# bad CRCs prove continuation; the final bad CRC exercises terminal completion.
# Unique directory prefixes: 15; final summary: FILES 12 DIR 15 ERR 05.
SPECS = [
    ("ASCII Mix - Queue [2026]/01 - tiny !.bin", 1, False),
    ("ASCII Mix - Queue [2026]/02 space & plus+.dat", 31, True),
    (
        "ASCII Mix - Queue [2026]/Level-1_(A)/03 [brackets] @home.tap",
        257,
        False,
    ),
    (
        "ASCII Mix - Queue [2026]/Level-1_(A)/04 hash# dollar$.bin",
        1023,
        True,
    ),
    (
        "ASCII Mix - Queue [2026]/Level-1_(A)/Depth_2+plus/05 semi; comma,.dat",
        2048,
        False,
    ),
    (
        "ASCII Mix - Queue [2026]/Level-1_(A)/Depth_2+plus/Depth 3 (deep)/06 equals=caret^.tap",
        4097,
        False,
    ),
    (
        "ASCII Mix - Queue [2026]/Other branch {B}/07 apostrophe's file.bin",
        511,
        True,
    ),
    (
        "ASCII Mix - Queue [2026]/Other branch {B}/Sub_dir @2/08 percent% and amp&.dat",
        8192,
        False,
    ),
    (
        "ASCII Mix - Queue [2026]/Other branch {B}/Sub_dir @2/Deep-3/09 backtick` tilde~.tap",
        14336,
        True,
    ),
    (
        "ASCII Mix - Queue [2026]/Punct !#$%&()+,-;=@[]^_{}~/10 MIXED_case-123.bin",
        32768,
        False,
    ),
    (
        "ASCII Mix - Queue [2026]/Punct !#$%&()+,-;=@[]^_{}~/D2 [x]/D3 {y}/D4 +z/11 forty-eight K.bin",
        48 * 1024,
        False,
    ),
    (
        "ASCII Mix - Queue [2026]/Final branch/Deep/Deeper/Deepest/12 FINAL bad CRC !.bin",
        6145,
        True,
    ),
]
TERMINAL_SPECS = [("LASTBAD.BIN", 3073, True)]
LEASE_SPECS = [("LEASE.DAT", 17, False)]
LARGE_SPECS = [
    ("LARGE1.BIN", 1_100_001, False),
    ("LARGE2.DAT", 1_300_001, False),
]
LIMIT_SPECS = [("OVER2M.BIN", 2 * 1048576 + 1, False)]
CANCEL_SPECS = [("CANCEL.BIN", 1_100_001, False)]
CANCEL_AFTER_BYTES = 128 * 1024
MULTIBATCH_SIZES = (
    1,
    2,
    31,
    255,
    256,
    257,
    511,
    512,
    513,
    1023,
    1024,
    2048,
    4097,
    14336,
)
MULTIBATCH_SPECS = [
    (
        f"Multi batch q3f/Group {(index - 1) // 10:02d}/"
        f"File {index:03d} - {size} bytes.bin",
        size,
        index in {2, 73, 120},
    )
    for index in range(1, 121)
    for size in (MULTIBATCH_SIZES[(index - 1) % len(MULTIBATCH_SIZES)],)
]


def _port(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _nonnegative_float(value: str) -> float:
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return number


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run BridgeZX hardware transfer checks for names, sizes, CRC errors, "
            "multibatch queues, limits, cancellation, and recovery."
        )
    )
    parser.add_argument("ip", nargs="?", default=DEFAULT_IP, help="Spectrum server IP")
    parser.add_argument(
        "header_pause_s",
        nargs="?",
        type=_nonnegative_float,
        default=0.0,
        help="optional pause after each LAIN header (legacy positional)",
    )
    parser.add_argument(
        "payload_block",
        nargs="?",
        type=_positive_int,
        default=C.CHUNK_SIZE,
        help="payload send block size (legacy positional)",
    )
    parser.add_argument(
        "payload_pause_s",
        nargs="?",
        type=_nonnegative_float,
        default=0.0,
        help="optional pause after each payload block (legacy positional)",
    )
    parser.add_argument(
        "--scenario",
        choices=(*OFFICIAL_SCENARIOS, "all"),
        default="batch",
        help="check to run; all is the official full regression (default: batch)",
    )
    parser.add_argument("--port", type=_port, default=C.LAIN_PORT)
    parser.add_argument(
        "--destination",
        default=DEFAULT_DESTINATION,
        help=f"remote directory prefix (default: {DEFAULT_DESTINATION})",
    )
    parser.add_argument("--quiet", action="store_true", help="hide live progress")
    parser.add_argument(
        "--lease-wait",
        type=_nonnegative_float,
        default=DEFAULT_LEASE_WAIT_S,
        metavar="SECONDS",
        help=(
            "idle time after manifest ACK before the lease probe "
            f"(default: {DEFAULT_LEASE_WAIT_S:g})"
        ),
    )
    return parser.parse_args(argv)


def _with_destination(names: Sequence[str], destination: str | None) -> list[str]:
    if destination is None:
        return list(names)
    prefix = adapt_remote_path(destination)
    validate_remote_path(prefix)
    paths = [f"{prefix}/{name}" for name in names]
    for path in paths:
        validate_remote_path(adapt_remote_path(path))
    return paths


def _prepare_files(specs: Sequence[tuple[str, int, bool]]) -> list[Path]:
    WORKDIR.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for index, (remote, size, bad) in enumerate(specs, 1):
        path = WORKDIR / f"{index:02d}-{remote.rsplit('/', 1)[-1]}"
        path.write_bytes(bytes((i * 17 + size) % 256 for i in range(size)))
        files.append(path)
        print(f"  prepared {remote}  {size} B  bad_crc={bad}")
    return files


def _ready(ip: str, port: int) -> ProbeResult | None:
    result = probe(ip, port=port, timeout_ms=C.SEND_HANDSHAKE_TIMEOUT_MS)
    caps = ",".join(sorted(result.capabilities)) or "legacy"
    print(
        f"probe: {result.status.value}: {result.message} "
        f"target={result.target or '?'} version={result.version or '?'} "
        f"capabilities={caps}"
    )
    return result if result.status.value == "ready" else None


def _run_batch(
    args: argparse.Namespace,
    specs: Sequence[tuple[str, int, bool]],
    *,
    terminal_reprobe: bool = False,
) -> int:
    files = _prepare_files(specs)
    identity = _ready(args.ip, args.port)
    if identity is None:
        return 1
    if identity.target not in {"classic", "next"}:
        print("Server target identity is required", file=sys.stderr)
        return 1

    requested_names = [row[0] for row in specs]
    stored_names = materialize_remote_paths(
        _with_destination(requested_names, args.destination), identity.target
    )
    manifest_count = len(_partition_queue(stored_names))
    directory_count = count_remote_directories(stored_names)
    total_payload = sum(path.stat().st_size for path in files)
    # The engine resolves queued paths; macOS temp (/var -> /private/var) and
    # Windows 8.3 temp names only compare equal once both sides are resolved.
    bad_crc_paths = {
        path.resolve() for path, row in zip(files, specs, strict=True) if row[2]
    }
    old_chunk_size = C.CHUNK_SIZE
    C.CHUNK_SIZE = args.payload_block
    terminal_probe_ok = not terminal_reprobe
    outcomes: dict[int, str] = {}

    def on_info(snapshot: ProgressSnapshot) -> None:
        if snapshot.file_index and snapshot.file_status in {"ok", "error", "unknown"}:
            outcomes[snapshot.file_index] = snapshot.file_status

    def crc_override(path: Path, _index: int, _total: int, real_crc: int) -> int:
        bad = Path(path).resolve() in bad_crc_paths
        return (real_crc ^ 0xFFFF) & 0xFFFF if bad else real_crc

    def pace(stage: str, _count: int) -> None:
        if stage == "header":
            time.sleep(args.header_pause_s)
        elif stage == "payload":
            time.sleep(args.payload_pause_s)

    try:
        with _transfer_faults(
            header_crc_override=crc_override,
            pacing_hook=pace,
        ):
            result = send_queue(
                args.ip,
                files,
                remote_names=requested_names,
                port=args.port,
                target=identity.target,
                destination=args.destination,
                progress=None if args.quiet else default_progress_printer,
                progress_info=on_info,
            )
    finally:
        C.CHUNK_SIZE = old_chunk_size
        if not args.quiet:
            finish_progress_line()

    print("\n=== RESULT SUMMARY ===")
    for index, (requested, stored, _size, bad) in enumerate(
        zip(
            requested_names,
            stored_names,
            (path.stat().st_size for path in files),
            (row[2] for row in specs),
            strict=True,
        ),
        1,
    ):
        expected = "error" if bad else "ok"
        got = outcomes.get(index, "missing")
        verdict = "PASS" if got == expected else "FAIL"
        print(
            f"  {index:02d} {requested}\n"
            f"    stored={stored} expected={expected} got={got} {verdict}"
        )

    expected_failed = sum(row[2] for row in specs)
    print(
        f"engine: ok={result.files_sent} failed={result.files_failed} "
        f"total={len(files)} manifests={manifest_count} "
        f"dirs={directory_count} original_bytes={total_payload} "
        f"payload_bytes={result.wire_bytes_sent}"
    )
    if result.speed_kbs >= 0:
        print(f"payload average: {result.speed_kbs:.3g} KiB/s")
    print(f"engine message: {result.message}")
    print(
        f"EXPECTED SPECTRUM SUMMARY: FILES {len(files):02d} "
        f"DIR {directory_count:02d} ERR {expected_failed:02d}"
    )
    if result.outcome_unknown:
        print(f"transfer outcome unknown: {result.message}", file=sys.stderr)
        return 3
    if (
        len(outcomes) != len(files)
        or any(outcomes.get(i) != ("error" if row[2] else "ok")
               for i, row in enumerate(specs, 1))
        or result.files_failed != expected_failed
    ):
        return 3

    if terminal_reprobe:
        ping_started = time.monotonic()
        ping = wait_until_ready(args.ip, port=args.port)
        ping_elapsed = time.monotonic() - ping_started
        terminal_probe_ok = ping.status.value == "ready"
        print(
            "  -> fresh PING recovery after terminal ER: "
            f"{ping.status.value} ({ping_elapsed:.2f}s)"
        )
    if not terminal_probe_ok:
        return 4
    if terminal_reprobe:
        print("PASS: terminal CRC reject returns to READY")
    elif expected_failed:
        print("PASS: multi-file batch continues after an intentional CRC reject")
    else:
        print("PASS: all expected file outcomes received")
    return 0


def _run_manifest_lease(args: argparse.Namespace) -> int:
    files = _prepare_files(LEASE_SPECS)
    identity = _ready(args.ip, args.port)
    if identity is None or identity.target not in {"classic", "next"}:
        return 1

    requested_names = [row[0] for row in LEASE_SPECS]
    stored_names = materialize_remote_paths(
        _with_destination(requested_names, args.destination), identity.target
    )
    sizes = [path.stat().st_size for path in files]
    total_payload = sum(path.stat().st_size for path in files)
    op_id = 0
    while not op_id:
        op_id = secrets.randbits(64)
    _handshake(args.ip, args.port, C.SEND_HANDSHAKE_TIMEOUT_MS)
    sock = _connect(args.ip, args.port, _ms_to_s(C.CONNECT_TIMEOUT_MS))
    try:
        body = build_queue_manifest_payload(
            stored_names,
            total_payload,
            sizes=sizes,
            op_id=op_id,
        )
        header = build_queue_manifest_header(body, len(stored_names))
        _send_all(
            sock,
            header + body,
            stall_timeout_s=_ms_to_s(C.SEND_STALL_TIMEOUT_MS),
        )
        reply = _recv_reply(sock, _ms_to_s(C.WAIT_ACK_TIMEOUT_MS))
        if reply != "ok":
            print(f"Manifest reply was {reply}; expected ok", file=sys.stderr)
            return 5

        print(
            f"Manifest ACK received; abandoning its connection for "
            f"{args.lease_wait:g}s...",
            flush=True,
        )
        time.sleep(args.lease_wait)
        print(
            "Lease elapsed; waiting for READY with the shared recovery helper "
            f"(up to {C.RECOVERY_PROBE_ATTEMPTS} attempts, "
            f"{C.PROBE_TIMEOUT_MS / 1000:g}s timeout each, "
            f"{C.RECOVERY_PROBE_RETRY_MS}ms between; the first PING may only "
            "wake server rearm)...",
            flush=True,
        )
        ready_started = time.monotonic()
        ready = wait_until_ready(args.ip, port=args.port)
        ready_elapsed = time.monotonic() - ready_started
        print(
            f"recovery result: {ready.status.value}: {ready.message} "
            f"({ready_elapsed:.2f}s elapsed; configured maximum "
            f"{C.RECOVERY_PROBE_ATTEMPTS} attempts)"
        )
        if ready.status.value != "ready":
            return 6
        print("PASS: abandoned manifest expires and reaches READY within recovery window")
        return 0
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _run_cancel(args: argparse.Namespace) -> int:
    files = _prepare_files(CANCEL_SPECS)
    if not _ready(args.ip, args.port):
        return 1

    active_sock: list = []
    cancelled = False

    def cancel() -> bool:
        return cancelled

    def on_progress(snapshot: ProgressSnapshot) -> None:
        nonlocal cancelled
        if cancelled or snapshot.phase != "file":
            return
        if snapshot.bytes_sent < CANCEL_AFTER_BYTES:
            return
        cancelled = True
        print(f"cancelling at {snapshot.bytes_sent} bytes...", flush=True)
        for sock in list(active_sock):
            _abort_socket(sock)

    try:
        send_queue(
            args.ip,
            files,
            port=args.port,
            progress=None if args.quiet else default_progress_printer,
            progress_info=on_progress,
            cancel=cancel,
            active_sock=active_sock,
            destination=args.destination,
        )
    except InterruptedError:
        pass
    else:
        print("Transfer did not report cancellation", file=sys.stderr)
        return 7
    finally:
        if not args.quiet:
            finish_progress_line()

    ready_started = time.monotonic()
    ready = wait_until_ready(args.ip, port=args.port)
    ready_elapsed = time.monotonic() - ready_started
    print(
        f"recovery result: {ready.status.value}: {ready.message} "
        f"({ready_elapsed:.2f}s elapsed)"
    )
    if ready.status.value != "ready":
        return 8
    print("PASS: mid-file cancellation reaches READY without a physical reset")
    return 0


def _run_limit(args: argparse.Namespace) -> int:
    result = _run_batch(args, LIMIT_SPECS)
    if result:
        return result
    ready = wait_until_ready(args.ip, port=args.port)
    print(f"post-limit result: {ready.status.value}: {ready.message}")
    if ready.status.value != "ready":
        return 9
    print("PASS: file above 2 MiB receives ACK and the server returns READY")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    scenarios = OFFICIAL_SCENARIOS if args.scenario == "all" else (args.scenario,)
    for scenario in scenarios:
        print(f"\n=== SCENARIO: {scenario.upper()} ===", flush=True)
        if scenario == "batch":
            result = _run_batch(args, SPECS)
        elif scenario == "large":
            result = _run_batch(args, LARGE_SPECS)
        elif scenario == "limit":
            result = _run_limit(args)
        elif scenario == "multibatch":
            result = _run_batch(args, MULTIBATCH_SPECS, terminal_reprobe=True)
        elif scenario == "cancel":
            result = _run_cancel(args)
        elif scenario == "terminal":
            result = _run_batch(args, TERMINAL_SPECS, terminal_reprobe=True)
        else:
            result = _run_manifest_lease(args)
        if result:
            return result
    if args.scenario == "all":
        print("\n=== FINAL SERVER PROBE ===", flush=True)
        if _ready(args.ip, args.port) is None:
            return 10
        print("PASS: official hardware transfer regression completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
