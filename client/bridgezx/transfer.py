"""TCP transfer engine: probe, handshake, manifest, multi-file send."""

from __future__ import annotations

import errno
import ipaddress
import os
import re
import secrets
import select
import socket
import stat
import struct
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Collection, Iterator, List, Optional, Sequence, Tuple, TypeVar

from . import constants as C
from .names import (
    adapt_remote_component,
    adapt_remote_path,
    is_brzx_autoupdate_name,
    leaf_of,
    materialize_remote_paths,
    resolve_remote_path_collisions,
    validate_remote_path,
)
from .protocol import (
    build_file_frame,
    build_cancel_frame,
    build_queue_manifest_payload,
    build_queue_manifest_header,
    count_remote_directories,
    lain_data_header,
    lain_handshake_packet,
    queue_manifest_payload_size,
    validate_queue_manifest_payload,
)


class ProbeStatus(str, Enum):
    READY = "ready"
    PORT_CLOSED = "port_closed"
    NOT_RUNNING = "not_running"
    INVALID_IP = "invalid_ip"
    ERROR = "error"


class _HandshakeMismatch(ValueError):
    """Peer identity cannot satisfy the v3 transfer contract."""


class _LocalFileChanged(OSError):
    """A queued file changed after its manifest was accepted."""


@dataclass
class ProbeResult:
    status: ProbeStatus
    message: str
    ip: str = ""
    port: int = C.LAIN_PORT
    target: str | None = None
    version: str | None = None
    capabilities: frozenset[str] = field(default_factory=frozenset)
    generation: int | None = None


def _connect_failure(exc: OSError, ip: str, port: int) -> ProbeResult:
    """Distinguish a reachable host with a closed port from an absent server."""
    if isinstance(exc, ConnectionRefusedError) or exc.errno == errno.ECONNREFUSED:
        return ProbeResult(
            ProbeStatus.PORT_CLOSED,
            f"Port {port} unavailable",
            ip=ip,
            port=port,
        )
    return ProbeResult(
        ProbeStatus.NOT_RUNNING,
        "Server not ready",
        ip=ip,
        port=port,
    )


@dataclass
class TransferResult:
    ok: bool
    message: str
    files_sent: int = 0
    files_failed: int = 0
    bytes_sent: int = 0
    elapsed_s: float = 0.0
    outcome_unknown: bool = False
    queue_invalid: bool = False
    completed_with_errors: bool = False


@dataclass
class _PreparedBatch:
    """One complete BRXQ body and its wire-local file plan."""

    start_index: int
    paths: tuple[Path, ...]
    remote_names: tuple[str, ...]
    sizes: tuple[int, ...]
    manifest_body: bytes | None
    manifest_header: bytes | None = None
    ordinal: int = 0


@dataclass
class _TransferProgress:
    started_at: float
    bytes_prepared: int = 0
    bytes_sent: int = 0


@dataclass
class _BatchOutcome:
    ok: bool
    message: str
    files_sent: int = 0
    files_failed: int = 0
    outcome_unknown: bool = False
    completed_with_errors: bool = False
    local_invalid: bool = False


@dataclass
class _TransferFaultSeam:
    """Private, opt-in seam used only by hardware fault scenarios/tests.

    A normal transfer never installs either hook.  Keeping the seam here,
    behind the production engine, lets manual CRC/recovery checks exercise
    exactly the same manifest/header/file loop as users without adding a
    public ``send_queue`` option.
    """

    header_crc_override: Callable[[Path, int, int, int], int | None] | None = None
    pacing_hook: Callable[[str, int], None] | None = None


_TRANSFER_FAULT_SEAM = _TransferFaultSeam()


@contextmanager
def _transfer_faults(
    *,
    header_crc_override: Callable[[Path, int, int, int], int | None] | None = None,
    pacing_hook: Callable[[str, int], None] | None = None,
) -> Iterator[_TransferFaultSeam]:
    """Temporarily install private transport faults for manual scenarios."""
    old_crc = _TRANSFER_FAULT_SEAM.header_crc_override
    old_pacing = _TRANSFER_FAULT_SEAM.pacing_hook
    _TRANSFER_FAULT_SEAM.header_crc_override = header_crc_override
    _TRANSFER_FAULT_SEAM.pacing_hook = pacing_hook
    try:
        yield _TRANSFER_FAULT_SEAM
    finally:
        _TRANSFER_FAULT_SEAM.header_crc_override = old_crc
        _TRANSFER_FAULT_SEAM.pacing_hook = old_pacing


def _fault_pace(stage: str, count: int) -> None:
    hook = _TRANSFER_FAULT_SEAM.pacing_hook
    if hook is not None:
        hook(stage, count)


@dataclass
class ProgressSnapshot:
    """Structured transfer progress for GUI / rich UIs."""

    phase: str = ""  # planning|handshaking|connecting|preparing|file|done|error
    message: str = ""
    percent: int = 0
    file_index: int = 0
    file_total: int = 0
    file_name: str = ""
    file_status: str = ""  # pending|sending|ok|error|unknown (per-file)
    bytes_prepared: int = 0
    bytes_sent: int = 0
    bytes_total: int = 0
    speed_kbs: float = 0.0
    eta_s: float = -1.0  # -1 unknown


ProgressCb = Callable[[str], None]
ProgressInfoCb = Callable[[ProgressSnapshot], None]


def _ms_to_s(ms: int) -> float:
    return max(0.001, ms / 1000.0)


def validate_ip(ip: str) -> bool:
    try:
        ipaddress.ip_address(ip.strip())
        return True
    except ValueError:
        return False


def validate_port(port: int) -> bool:
    return isinstance(port, int) and 1 <= port <= 65535


def _set_sock_opts(sock: socket.socket) -> None:
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, C.SOCKET_BUFFER_SIZE)
    except OSError:
        pass


def _abort_socket(sock: socket.socket) -> None:
    """Discard queued TCP data so the Spectrum sees cancellation immediately."""
    linger_format = "HH" if sys.platform == "win32" else "ii"
    try:
        sock.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_LINGER,
            struct.pack(linger_format, 1, 0),
        )
    except OSError:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    try:
        sock.close()
    except OSError:
        pass


def _request_socket_shutdown(sock: socket.socket) -> None:
    """Wake a worker blocked in socket I/O without closing its socket here."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _connect(
    ip: str,
    port: int,
    timeout_s: float,
    *,
    cancel: Optional[Callable[[], bool]] = None,
    active_sock: Optional[list] = None,
) -> socket.socket:
    deadline = time.monotonic() + timeout_s
    pending = {
        errno.EINPROGRESS,
        errno.EINTR,
        errno.EWOULDBLOCK,
        errno.EALREADY,
        getattr(errno, "WSAEINPROGRESS", errno.EINPROGRESS),
        getattr(errno, "WSAEWOULDBLOCK", errno.EWOULDBLOCK),
        getattr(errno, "WSAEALREADY", errno.EALREADY),
    }
    last_error: OSError | None = None

    for family, socktype, proto, _canonname, address in socket.getaddrinfo(
        ip, port, type=socket.SOCK_STREAM
    ):
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        sock = socket.socket(family, socktype, proto)
        failed = True
        if active_sock is not None:
            active_sock.clear()
            active_sock.append(sock)
        try:
            sock.setblocking(False)
            result = sock.connect_ex(address)
            if result == errno.EISCONN:
                result = 0
            if result not in pending and result != 0:
                raise OSError(result, f"Connect failed ({result})")
            while result != 0:
                if cancel and cancel():
                    raise InterruptedError("Transfer cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Connection timeout")
                try:
                    _readable, writable, exceptional = select.select(
                        [], [sock], [sock], min(0.1, remaining)
                    )
                except (OSError, ValueError) as exc:
                    if cancel and cancel():
                        raise InterruptedError("Transfer cancelled") from exc
                    raise
                if writable or exceptional:
                    result = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                    if result:
                        raise OSError(result, f"Connect failed ({result})")
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            sock.setblocking(True)
            sock.settimeout(timeout_s)
            _set_sock_opts(sock)
            failed = False
            return sock
        except InterruptedError:
            raise
        except KeyboardInterrupt:
            if active_sock and active_sock[0] is sock:
                active_sock.clear()
            failed = False
            _abort_socket(sock)
            raise
        except TimeoutError:
            raise
        except OSError as exc:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled") from exc
            last_error = exc
        finally:
            if failed:
                if active_sock and active_sock[0] is sock:
                    active_sock.clear()
                try:
                    sock.close()
                except OSError:
                    pass

    if last_error is not None:
        raise last_error
    raise OSError("No usable address")


def _recv_reply(
    sock: socket.socket,
    timeout_s: float,
    *,
    cancel: Optional[Callable[[], bool]] = None,
) -> str:
    """Wait for Spectrum reply and retain the failure boundary."""
    raw = bytearray()
    contaminated = False
    text_units = (b"OK\r\n", b"ACK\r\n", b"ER\r\n", b"CA\r\n")
    deadline = time.monotonic() + timeout_s
    while True:
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout"
        remaining = min(0.5, max(0.05, remaining))
        try:
            sock.settimeout(remaining)
            data = sock.recv(64)
        except socket.timeout:
            continue
        except OSError:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            return "oserror"
        if not data:
            return "eof"
        if contaminated:
            continue
        if len(raw) + len(data) > 64:
            contaminated = True
            raw.clear()
            continue
        raw.extend(data)
        # Binary ACK is an exact initial raw reply unit.  Any prior or
        # trailing byte makes it foreign data, never an embedded ACK marker.
        if raw == b"\x06":
            return "ok"
        # If a mixed reply arrives in one TCP chunk, the explicit ER unit
        # outranks the trailing binary ACK marker.
        if raw == b"ER\r\n\x06":
            return "er"
        # Textual replies may arrive fragmented, but must start at byte zero,
        # complete their CRLF terminator, and contain no foreign suffix.
        if raw in text_units:
            if raw == b"ER\r\n":
                return "er"
            if raw == b"CA\r\n":
                return "cancelled"
            return "ok"
        if any(unit.startswith(raw) for unit in text_units):
            continue
        # A non-prefix raw reply is contaminated.  Keep reading until EOF or
        # timeout, but never reinterpret later bytes as a valid response.
        contaminated = True
        raw.clear()


_PROBE_METADATA_RE = re.compile(
    rb"\AOK\r\nBRIDGEZX/(\d+) (classic|next) (\d+(?:\.\d+)+)(?: ([a-z0-9,]+))?\r\n\Z"
)


def _parse_probe_identity(
    data: bytes,
) -> tuple[bool, int | None, str | None, str | None, frozenset[str]]:
    """Parse the bounded identity line while retaining its numeric generation."""
    if data == b"OK\r\n":
        return False, None, None, None, frozenset({"manual-install"})
    if not data.startswith(b"OK\r\n"):
        return False, None, None, None, frozenset()
    match = _PROBE_METADATA_RE.fullmatch(data)
    if not match:
        return False, None, None, None, frozenset()
    generation = int(match.group(1))
    target = match.group(2).decode("ascii")
    version = match.group(3).decode("ascii")
    capabilities = frozenset((match.group(4) or b"").decode("ascii").split(","))
    capabilities = capabilities - {""}
    if generation != 2:
        return False, generation, target, version, capabilities | {"manual-install"}
    return True, generation, target, version, capabilities


def _same_server_version(actual: str | None, expected: str) -> bool:
    """Compare numeric identities while ignoring insignificant trailing zeroes."""
    if actual is None:
        return False
    try:
        left = [int(part) for part in actual.split(".")]
        right = [int(part) for part in expected.removeprefix("v").split(".")]
    except ValueError:
        return False
    while len(left) > 1 and left[-1] == 0:
        left.pop()
    while len(right) > 1 and right[-1] == 0:
        right.pop()
    return left == right


def _recv_probe_reply(
    sock: socket.socket,
    timeout_s: float,
    *,
    cancel: Optional[Callable[[], bool]] = None,
    include_generation: bool = False,
) -> tuple[bool, str | None, str | None, frozenset[str]] | tuple[
    bool, int | None, str | None, str | None, frozenset[str]
]:
    deadline = time.monotonic() + timeout_s
    ack_deadline: float | None = None
    data = bytearray()
    while len(data) <= 64:
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        now = time.monotonic()
        if now >= deadline or (ack_deadline is not None and now >= ack_deadline):
            break
        sock.settimeout(min(0.1, max(0.01, deadline - now)))
        try:
            chunk = sock.recv(64 - len(data))
        except socket.timeout:
            continue
        if not chunk:
            break
        data.extend(chunk)
        if data.startswith(b"OK\r\n"):
            if data.endswith(b"\r\n") and len(data) > 4:
                break
            ack_deadline = min(deadline, time.monotonic() + 0.25)
    parsed = _parse_probe_identity(bytes(data))
    if include_generation:
        return parsed
    ok, _generation, target, version, capabilities = parsed
    return ok, target, version, capabilities


def _check_peer_cancelled(sock: socket.socket) -> None:
    try:
        readable, _, _ = select.select([sock], [], [], 0)
    except (OSError, TypeError, ValueError):
        return
    if not readable:
        return
    reply = _recv_reply(sock, 1.0)
    if reply == "cancelled":
        raise InterruptedError("Transfer cancelled on Spectrum")
    raise ConnectionError(f"Unexpected peer reply during send ({reply})")


def _send_all(
    sock: socket.socket,
    data: bytes,
    *,
    stall_timeout_s: float,
    on_chunk: Optional[Callable[[int], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
) -> None:
    """Send bytes fully; raise TimeoutError on stall / InterruptedError on cancel."""
    view = memoryview(data)
    offset = 0
    last_progress = time.monotonic()
    sock.settimeout(1.0)
    while offset < len(data):
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        _check_peer_cancelled(sock)
        try:
            n = sock.send(view[offset : offset + C.CHUNK_SIZE])
        except socket.timeout:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            if time.monotonic() - last_progress > stall_timeout_s:
                raise TimeoutError("Send stalled")
            continue
        if n <= 0:
            raise ConnectionError("Socket closed during send")
        offset += n
        last_progress = time.monotonic()
        if on_chunk:
            on_chunk(n)


def _send_file_payload(
    sock: socket.socket,
    path: Path,
    *,
    expected_size: int,
    stall_timeout_s: float,
    on_chunk: Optional[Callable[[int], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
    payload: bytes | None = None,
) -> None:
    if payload is not None:
        if len(payload) != expected_size:
            raise _LocalFileChanged(
                f"{path.name} changed during transfer "
                f"(expected {expected_size} bytes)"
            )
        view = memoryview(payload)
        offset = 0
        last_progress = time.monotonic()
        sock.settimeout(1.0)
        while offset < len(view):
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            _check_peer_cancelled(sock)
            try:
                n = sock.send(view[offset : offset + C.CHUNK_SIZE])
            except socket.timeout:
                if cancel and cancel():
                    raise InterruptedError("Transfer cancelled")
                if time.monotonic() - last_progress > stall_timeout_s:
                    raise TimeoutError("Send stalled")
                continue
            if n <= 0:
                raise ConnectionError("Socket closed during send")
            offset += n
            last_progress = time.monotonic()
            if on_chunk:
                on_chunk(n)
        _fault_pace("payload", len(payload))
        return

    last_progress = time.monotonic()
    sock.settimeout(1.0)
    remaining = expected_size
    with path.open("rb") as fh:
        while remaining:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            block = fh.read(min(C.CHUNK_SIZE, remaining))
            if not block:
                raise _LocalFileChanged(
                    f"{path.name} changed during transfer "
                    f"(expected {expected_size} bytes)"
                )
            view = memoryview(block)
            offset = 0
            while offset < len(block):
                if cancel and cancel():
                    raise InterruptedError("Transfer cancelled")
                _check_peer_cancelled(sock)
                try:
                    n = sock.send(view[offset:])
                except socket.timeout:
                    if cancel and cancel():
                        raise InterruptedError("Transfer cancelled")
                    if time.monotonic() - last_progress > stall_timeout_s:
                        raise TimeoutError("Send stalled")
                    continue
                if n <= 0:
                    raise ConnectionError("Socket closed during send")
                offset += n
                last_progress = time.monotonic()
                if on_chunk:
                    on_chunk(n)
            remaining -= len(block)
            _fault_pace("payload", len(block))


def _send_flow_controlled_payload(
    sock: socket.socket,
    payload: bytes,
    *,
    expected_size: int,
    stall_timeout_s: float,
    ack_timeout_s: float,
    block_bytes: int = C.LEGACY_FLOW_BLOCK_BYTES,
    wait_for_credit: bool = False,
    on_chunk: Optional[Callable[[int], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
) -> None:
    """Send q3f blocks; every non-final block must be durably acknowledged."""
    if len(payload) != expected_size:
        raise _LocalFileChanged(
            f"payload changed during transfer (expected {expected_size} bytes)"
        )
    view = memoryview(payload)
    if wait_for_credit:
        reply = _recv_reply(sock, ack_timeout_s, cancel=cancel)
        if reply == "cancelled":
            raise InterruptedError("Transfer cancelled on Spectrum")
        if reply != "ok":
            raise ConnectionError(f"Flow-control credit unavailable ({reply})")
    for offset in range(0, len(view), block_bytes):
        end = min(offset + block_bytes, len(view))
        _send_all(
            sock,
            view[offset:end],
            stall_timeout_s=stall_timeout_s,
            on_chunk=on_chunk,
            cancel=cancel,
        )
        _fault_pace("payload", end - offset)
        if end < len(view):
            reply = _recv_reply(sock, ack_timeout_s, cancel=cancel)
            if reply == "cancelled":
                raise InterruptedError("Transfer cancelled on Spectrum")
            if reply != "ok":
                raise ConnectionError(
                    f"Flow-control acknowledgement unavailable ({reply})"
                )


def probe(
    ip: str,
    *,
    port: int = C.LAIN_PORT,
    timeout_ms: int = C.PROBE_TIMEOUT_MS,
    cancel: Optional[Callable[[], bool]] = None,
    required_capabilities: Collection[str] = ("q3",),
) -> ProbeResult:
    ip = ip.strip()
    if not validate_ip(ip):
        return ProbeResult(
            ProbeStatus.INVALID_IP, "Invalid IP address", ip=ip, port=port
        )
    if not validate_port(port):
        return ProbeResult(ProbeStatus.ERROR, "Invalid TCP port", ip=ip, port=port)

    timeout_s = _ms_to_s(timeout_ms)
    try:
        sock = _connect(ip, port, timeout_s, cancel=cancel)
    except InterruptedError:
        raise
    except OSError as exc:
        return _connect_failure(exc, ip, port)

    try:
        pkt = lain_handshake_packet()
        sock.settimeout(timeout_s)
        sock.sendall(pkt)
        ok, generation, target, version, capabilities = _recv_probe_reply(
            sock, timeout_s, cancel=cancel, include_generation=True
        )
        if ok:
            compatible = capabilities | (
                {"q3"} if capabilities & C.FLOW_CONTROL_CAPABILITIES else set()
            )
            missing = frozenset(required_capabilities) - compatible
            if missing:
                required = ", ".join(sorted(missing))
                return ProbeResult(
                    ProbeStatus.NOT_RUNNING,
                    (
                        "Server requires the matching BRXQ v3 payload"
                        if missing == {"q3"}
                        else f"Server does not advertise required capability: {required}"
                    ),
                    ip=ip,
                    port=port,
                    target=target,
                    version=version,
                    capabilities=capabilities,
                    generation=generation,
                )
            return ProbeResult(
                ProbeStatus.READY,
                "Ready",
                ip=ip,
                port=port,
                target=target,
                version=version,
                capabilities=capabilities,
                generation=generation,
            )
        if "manual-install" in capabilities:
            return ProbeResult(
                ProbeStatus.NOT_RUNNING,
                "Install the paired BridgeZX 1.1 loader and payload manually",
                ip=ip,
                port=port,
                target=target,
                version=version,
                capabilities=capabilities,
                generation=generation,
            )
        return ProbeResult(
            ProbeStatus.NOT_RUNNING,
            "Server not ready",
            ip=ip,
            port=port,
        )
    except InterruptedError:
        raise
    except OSError:
        return ProbeResult(
            ProbeStatus.NOT_RUNNING, "Server not ready", ip=ip, port=port
        )
    finally:
        try:
            sock.close()
        except OSError:
            pass


def wait_until_ready(
    ip: str,
    *,
    port: int = C.LAIN_PORT,
    attempts: int = C.RECOVERY_PROBE_ATTEMPTS,
    retry_ms: int = C.RECOVERY_PROBE_RETRY_MS,
    initial_delay_ms: int = 0,
    cancel: Optional[Callable[[], bool]] = None,
    required_capabilities: Collection[str] = ("q3",),
) -> ProbeResult:
    """Retry the existing handshake while the server recovers or reloads."""
    result = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready", ip=ip, port=port)
    remaining_ms = max(0, initial_delay_ms)
    while remaining_ms:
        if cancel and cancel():
            return result
        step_ms = min(50, remaining_ms)
        time.sleep(step_ms / 1000.0)
        remaining_ms -= step_ms
    for attempt in range(max(1, attempts)):
        if cancel and cancel():
            return result
        result = probe(
            ip,
            port=port,
            cancel=cancel,
            required_capabilities=required_capabilities,
        )
        if result.status is ProbeStatus.READY:
            return result
        if result.status in {ProbeStatus.INVALID_IP, ProbeStatus.ERROR}:
            return result
        if attempt + 1 < attempts:
            if cancel and cancel():
                return result
            time.sleep(max(0, retry_ms) / 1000.0)
    return result


def _handshake(
    ip: str,
    port: int,
    timeout_ms: int,
    *,
    cancel: Optional[Callable[[], bool]] = None,
    active_sock: Optional[list] = None,
    require_queue_v3: bool = False,
    expected_target: str | None = None,
    expected_version: str | None = None,
) -> frozenset[str]:
    timeout_s = _ms_to_s(timeout_ms)
    sock = _connect(
        ip,
        port,
        timeout_s,
        cancel=cancel,
        active_sock=active_sock,
    )
    aborted = False
    try:
        sock.sendall(lain_handshake_packet())
        ok, generation, target, version, capabilities = _recv_probe_reply(
            sock, timeout_s, cancel=cancel, include_generation=True
        )
        if not ok:
            if "manual-install" in capabilities:
                raise _HandshakeMismatch(
                    "Install the paired BridgeZX 1.1 loader and payload manually"
                )
            raise TimeoutError("Handshake ACK timeout")
        if generation != 2:
            raise _HandshakeMismatch(
                "Server requires BridgeZX generation 2 for BRXQ v3 transfers"
            )
        if expected_target is not None and target != expected_target:
            raise _HandshakeMismatch(
                f"Server target mismatch: expected {expected_target}, got {target}"
            )
        if expected_version is not None and not _same_server_version(
            version, expected_version
        ):
            raise _HandshakeMismatch(
                f"Server version mismatch: expected {expected_version}, got {version}"
            )
        if require_queue_v3 and not C.QUEUE_CAPABILITIES.intersection(capabilities):
            raise _HandshakeMismatch(
                "Server does not advertise BRXQ v3; install the matching server payload"
            )
        return capabilities
    except KeyboardInterrupt:
        aborted = True
        _abort_socket(sock)
        raise
    finally:
        if active_sock and active_sock[0] is sock:
            active_sock.clear()
        if not aborted:
            try:
                sock.close()
            except OSError:
                pass


# Directory names skipped while expanding folders (case-insensitive).
# Keeps VCS/tooling trees out of Spectrum queues and under the 32-char path cap.
_SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".svn",
        ".hg",
        ".bzr",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        ".venv",
        "venv",
        ".tox",
        ".eggs",
        ".idea",
        ".vs",
        ".vscode",
    }
)


def _validate_transfer_file(path: Path) -> int:
    """Reject local entries that cannot be part of a transfer queue."""
    try:
        stat_result = path.stat()
    except OSError as exc:
        raise ValueError(f"{path.name} is empty or unavailable") from exc
    size = stat_result.st_size
    if not stat.S_ISREG(stat_result.st_mode) or size <= 0:
        raise ValueError(f"{path.name} is empty or unavailable")
    if size > C.MAX_SINGLE_FILE_BYTES:
        raise ValueError(f"{path.name} exceeds {C.MAX_SINGLE_FILE_MB:g} MB limit")
    return size


def build_remote_path_map(
    items: Sequence[str | Path],
    *,
    skipped: list[str] | None = None,
    captured_sizes: dict[str, int] | None = None,
    cancel: Optional[Callable[[], bool]] = None,
) -> List[tuple[Path, str]]:
    """Expand files+dirs; return ordered (local Path, exact remote path).

    Top-level files map to a leaf name only (e.g. GAME.TAP).
    Directory roots keep hierarchy: each file is root/relpath with every
    component's case, spaces, and spelling preserved (e.g. Src/Main.bas).
    Collisions are resolved on the full remote path (same leaf under
    different dirs is allowed).

    Skips VCS/tooling directories (``.git``, ``node_modules``, …). With no
    ``skipped`` list, an invalid, overlong, empty, unavailable, or oversized
    child raises; when provided, those children are omitted and their reasons
    are appended (GUI can summarize).
    """
    raw: list[tuple[Path, list[str]]] = []
    for item in items:
        if cancel and cancel():
            raise InterruptedError("Import cancelled")
        p = Path(item).expanduser().resolve()
        if p.is_dir():
            if Path(item).expanduser().is_symlink():
                if skipped is None:
                    raise ValueError(
                        f"{p}: symbolic link directories are not imported"
                    )
                skipped.append(f"Skipped folder {p.name}: symbolic link directory")
                continue
            if p.name.lower() in _SKIP_DIR_NAMES:
                if skipped is not None:
                    skipped.append("tooling")
                continue
            try:
                root_name = adapt_remote_component(p.name)
                validate_remote_path(root_name, max_len=C.MAX_REL_PATH_LEN)
            except ValueError as exc:
                if skipped is None:
                    raise ValueError(f"{p}: {exc}") from exc
                skipped.append(f"Skipped folder {p.name}: {exc}")
                continue
            # Prune tooling and invalid dirs before walking their descendants.
            for dirpath, dirnames, filenames in os.walk(p, topdown=True):
                if cancel and cancel():
                    raise InterruptedError("Import cancelled")
                base = Path(dirpath)
                retained: list[str] = []
                for name in sorted(dirnames):
                    if cancel and cancel():
                        raise InterruptedError("Import cancelled")
                    child_dir = base / name
                    if child_dir.is_symlink():
                        if skipped is None:
                            raise ValueError(
                                f"{child_dir}: symbolic link directories are not imported"
                            )
                        relative = child_dir.relative_to(p.parent)
                        skipped.append(f"Skipped folder {relative}: symbolic link directory")
                        continue
                    if name.lower() in _SKIP_DIR_NAMES:
                        if skipped is not None:
                            skipped.append("tooling")
                        continue
                    try:
                        component = adapt_remote_component(name)
                        validate_remote_path(component, max_len=C.MAX_REL_PATH_LEN)
                    except ValueError as exc:
                        if skipped is None:
                            raise ValueError(f"{child_dir}: {exc}") from exc
                        relative = child_dir.relative_to(p.parent)
                        skipped.append(f"Skipped folder {relative}: {exc}")
                        continue
                    retained.append(name)
                dirnames[:] = retained
                for name in sorted(filenames):
                    if cancel and cancel():
                        raise InterruptedError("Import cancelled")
                    child = base / name
                    rel = child.relative_to(p)
                    parts = [p.name, *rel.parts]
                    try:
                        parts = [adapt_remote_component(part) for part in parts]
                        preview = "/".join(parts)
                        validate_remote_path(preview, max_len=C.MAX_REL_PATH_LEN)
                        size = _validate_transfer_file(child)
                    except ValueError as exc:
                        if skipped is None:
                            raise ValueError(f"{child}: {exc}") from exc
                        relative = child.relative_to(p.parent)
                        skipped.append(f"Skipped file {relative}: {exc}")
                        continue
                    if captured_sizes is not None:
                        captured_sizes[str(child)] = size
                    raw.append((child, list(parts)))
        elif p.is_file():
            try:
                preview = adapt_remote_component(p.name)
                validate_remote_path(preview, max_len=C.MAX_REL_PATH_LEN)
                size = _validate_transfer_file(p)
            except ValueError as exc:
                if skipped is None:
                    raise ValueError(f"{p}: {exc}") from exc
                skipped.append(f"Skipped file {p.name}: {exc}")
                continue
            if captured_sizes is not None:
                captured_sizes[str(p)] = size
            raw.append((p, [preview]))
        else:
            raise FileNotFoundError(f"Not found: {item}")

    if not raw and skipped:
        return []
    if not raw:
        raise ValueError(
            "No transferable files found (empty folder, only skipped paths, "
            f"or all remote paths exceed {C.MAX_REL_PATH_LEN} characters)"
        )

    entries = [(str(path), parts) for path, parts in raw]
    name_map = resolve_remote_path_collisions(entries, max_len=C.MAX_REL_PATH_LEN)
    planned = [(path, name_map[str(path)]) for path, _parts in raw]
    return group_by_remote_dir(planned)


_Local = TypeVar("_Local")
_Entry = Tuple[_Local, str]


def remote_dir_of(remote_path: str) -> str:
    """Directory part of a remote path; empty string for a root-level leaf."""
    return remote_path.rsplit("/", 1)[0] if "/" in remote_path else ""


def natural_name_key(value: str) -> tuple[tuple[int, object], ...]:
    """Case-insensitive natural key: ``file2`` sorts before ``file10``."""
    return tuple(
        (1, int(token)) if token.isdigit() else (0, token.casefold())
        for token in re.split(r"(\d+)", value)
        if token
    )


def group_by_remote_dir(planned: Sequence[_Entry]) -> List[_Entry]:
    """Return one deterministic files-first traversal of the remote tree.

    Each item is ``(local, remote_path)``; only the remote path is read, so
    this works on both the planner's Paths and the GUI's path strings.

    Direct files are emitted in natural order, followed by child directory
    subtrees in natural order. Therefore every exact directory is one
    contiguous block, a directory header is never repeated, and ``2`` comes
    before ``10`` regardless of drop/import order.
    """
    files_by_dir: dict[str, list[_Entry]] = {}
    child_dirs: dict[str, set[str]] = {}

    for item in planned:
        remote = item[1]
        parent = remote_dir_of(remote)
        files_by_dir.setdefault(parent, []).append(item)
        parts = parent.split("/") if parent else []
        for depth in range(len(parts)):
            owner = "/".join(parts[:depth])
            child = "/".join(parts[: depth + 1])
            child_dirs.setdefault(owner, set()).add(child)

    ordered: list[_Entry] = []

    def walk(parent: str) -> None:
        direct = files_by_dir.get(parent, ())
        ordered.extend(
            sorted(
                direct,
                key=lambda item: (
                    natural_name_key(item[1].rsplit("/", 1)[-1]),
                    item[1].casefold(),
                    item[1],
                    str(item[0]),
                ),
            )
        )
        children = child_dirs.get(parent, ())
        for child in sorted(
            children,
            key=lambda path: (
                natural_name_key(path.rsplit("/", 1)[-1]),
                path.casefold(),
                path,
            ),
        ):
            walk(child)

    walk("")
    return ordered


def _partition_queue(remote_names: Sequence[str]) -> list[tuple[int, int]]:
    """Greedily split queue order into the fewest fitting body ranges.

    The returned half-open ranges are contiguous and preserve the caller's
    order.  Every individual entry is checked before it can reach CRC/frame
    preparation, which keeps a defensive overlarge path a local queue error.
    """
    if not remote_names:
        raise ValueError("No files to send")
    if len(remote_names) > C.MAX_QUEUE_FILES:
        raise ValueError(f"Queue limit is {C.MAX_QUEUE_FILES} files")

    ranges: list[tuple[int, int]] = []
    start = 0
    fixed_size = queue_manifest_payload_size([])
    body_size = fixed_size
    for index, name in enumerate(remote_names):
        entry_size = queue_manifest_payload_size([name]) - fixed_size
        if fixed_size + entry_size > C.QUEUE_BUF_BYTES:
            raise ValueError(
                f"Remote path at queue position {index + 1} cannot fit the transfer"
            )
        if index > start and (
            index - start >= C.MAX_BATCH_FILES
            or body_size + entry_size > C.QUEUE_BUF_BYTES
        ):
            ranges.append((start, index))
            start = index
            body_size = fixed_size
        body_size += entry_size
    ranges.append((start, len(remote_names)))
    return ranges


def _validated_queue_sizes(paths: Sequence[Path]) -> list[int]:
    """Validate one queue and return the captured sizes used by its manifest."""
    if not paths:
        raise ValueError("No files to send")
    if len(paths) > C.MAX_QUEUE_FILES:
        raise ValueError(f"Queue limit is {C.MAX_QUEUE_FILES} files")
    return [_validate_transfer_file(path) for path in paths]


def validate_server_payload(path: str | Path) -> None:
    """Reject files that cannot be loaded as a BridgeZX server payload."""
    payload = Path(path)
    size = payload.stat().st_size
    if size < C.BRZX_PAYLOAD_HEADER_BYTES:
        raise ValueError(
            f"{payload.name} is shorter than the {C.BRZX_PAYLOAD_HEADER_BYTES}-byte "
            "BridgeZX header"
        )
    with payload.open("rb") as stream:
        header = stream.read(C.BRZX_PAYLOAD_HEADER_BYTES)
    if len(header) != C.BRZX_PAYLOAD_HEADER_BYTES:
        raise ValueError(f"{payload.name} has a truncated BridgeZX header")
    signature = header[3:7]
    if signature not in (b"BRX1", b"BRN1"):
        raise ValueError(f"{payload.name} is not a BridgeZX/BridgeNext server payload")
    max_size = (
        C.BRZXN_PAYLOAD_MAX_BYTES
        if signature == b"BRN1"
        else C.BRZX_PAYLOAD_MAX_BYTES
    )
    if size > max_size:
        raise ValueError(
            f"{payload.name} exceeds the {max_size}-byte BridgeZX server limit"
        )
    declared_size = int.from_bytes(header[7:9], "little")
    if declared_size != size:
        raise ValueError(
            f"{payload.name} declares {declared_size} bytes but contains {size}"
        )
    entry = int.from_bytes(header[1:3], "little")
    entry_min = C.BRZX_PAYLOAD_ADDRESS + C.BRZX_PAYLOAD_HEADER_BYTES
    entry_max = C.BRZX_PAYLOAD_ADDRESS + declared_size
    if header[0] != 0xC3 or not entry_min <= entry < entry_max:
        raise ValueError(f"{payload.name} has an invalid BridgeZX entry point")


def validate_transfer_plan(paths: Sequence[Path], name_map: dict[str, str]) -> None:
    """Keep reserved BRZX autoupdate solo (exact leaf BRZX, no '/')."""
    updates = [path for path in paths if is_brzx_autoupdate_name(name_map[str(path)])]
    if not updates:
        return
    if len(paths) != 1 or len(updates) != 1:
        raise ValueError("BRZX autoupdate must be sent alone")
    validate_server_payload(updates[0])


def _manifest_rejected_message(_manifest_body: bytes) -> str:
    """Return a user-facing setup failure without exposing wire details."""
    return "Server rejected the transfer setup; update the server and retry"


def _acquire_batch_connection(
    ip: str,
    *,
    port: int,
    retry: bool,
    handshake_timeout_ms: int,
    connect_timeout_ms: int,
    cancel: Optional[Callable[[], bool]],
    active_sock: Optional[list],
    require_queue_v3: bool,
    expected_target: str | None,
    expected_version: str | None,
) -> tuple[socket.socket, frozenset[str]]:
    """Acquire one manifest session, retrying only before its first BRXQ byte."""
    deadline = time.monotonic() + (
        _ms_to_s(C.INTERBATCH_ACQUIRE_DEADLINE_MS) if retry else 0.0
    )
    last_error: BaseException | None = None
    while True:
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        if retry:
            remaining = deadline - time.monotonic()
            if remaining <= 0 and last_error is not None:
                raise last_error
            handshake_ms = max(
                1,
                min(handshake_timeout_ms, int(max(0.001, remaining) * 1000)),
            )
            connect_ms = max(
                1,
                min(connect_timeout_ms, int(max(0.001, remaining) * 1000)),
            )
        else:
            handshake_ms = handshake_timeout_ms
            connect_ms = connect_timeout_ms
        try:
            capabilities = _handshake(
                ip,
                port,
                handshake_ms,
                cancel=cancel,
                active_sock=active_sock,
                require_queue_v3=require_queue_v3,
                expected_target=expected_target,
                expected_version=expected_version,
            )
            if retry:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Inter-manifest connection deadline expired")
                connect_ms = max(
                    1,
                    min(connect_timeout_ms, int(remaining * 1000)),
                )
            sock = _connect(
                ip,
                port,
                _ms_to_s(connect_ms),
                cancel=cancel,
                active_sock=active_sock,
            )
            return sock, capabilities
        except _HandshakeMismatch:
            raise
        except InterruptedError:
            raise
        except (OSError, ConnectionError, TimeoutError) as exc:
            last_error = exc
            if not retry or time.monotonic() >= deadline:
                raise
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled") from exc
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            time.sleep(
                min(
                    _ms_to_s(C.INTERBATCH_ACQUIRE_BACKOFF_MS),
                    remaining,
                )
            )


def _notify_operation_cancel(ip: str, port: int, op_id: int) -> None:
    """Best-effort correlated cancel for the server's between-session wait."""
    deadline = time.monotonic() + _ms_to_s(C.CANCEL_NOTIFY_TIMEOUT_MS)
    frame = build_cancel_frame(op_id)
    while time.monotonic() < deadline:
        sock: socket.socket | None = None
        try:
            remaining = max(0.05, deadline - time.monotonic())
            attempt_s = min(0.5, remaining)
            sock = _connect(ip, port, attempt_s)
            _send_all(sock, frame, stall_timeout_s=attempt_s)
            reply = _recv_reply(sock, attempt_s)
            if reply in {"ok", "er"}:
                return
        except (OSError, ConnectionError, TimeoutError):
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(_ms_to_s(C.INTERBATCH_ACQUIRE_BACKOFF_MS), remaining))


def _run_prepared_batch(
    ip: str,
    batch: _PreparedBatch,
    *,
    port: int,
    is_update: bool,
    total_files: int,
    total_payload: int,
    progress_state: _TransferProgress,
    report: Callable[..., None],
    report_outcome: Callable[..., None],
    cancel: Optional[Callable[[], bool]],
    active_sock: Optional[list],
    handshake_timeout_ms: int,
    connect_timeout_ms: int,
    wait_ack_timeout_ms: int,
    stall_timeout_ms: int,
    expected_target: str | None,
    expected_version: str | None,
    expected_capabilities: Collection[str],
    handshake_target: str | None = None,
) -> _BatchOutcome:
    """Run one complete handshake/connection/manifest/files lifecycle."""
    batch_file_total = len(batch.paths)
    first_global_index = batch.start_index + 1
    files_ok = 0
    files_failed = 0
    keyboard_abort = False
    connection_stage = True
    sock: socket.socket | None = None

    def _cancelled() -> bool:
        return bool(cancel and cancel())

    def unknown_result(name: str, message: str | None = None) -> _BatchOutcome:
        return _BatchOutcome(
            False,
            message
            or (
                f"Outcome unknown for {name}: payload sent but confirmation "
                "was not received; the file may have been installed"
            ),
            files_sent=files_ok,
            files_failed=files_failed,
            outcome_unknown=True,
        )

    try:
        if _cancelled():
            raise InterruptedError("Transfer cancelled")
        report(
            f"Handshaking {ip}:{port}...",
            phase="handshaking",
            file_index=first_global_index,
            file_name=batch.remote_names[0],
            file_status="pending",
            percent=int(progress_state.bytes_sent * 100 / total_payload)
            if total_payload
            else 0,
        )
        manifest_header = batch.manifest_header
        report(
            "Connecting...",
            phase="connecting",
            file_index=first_global_index,
            file_name=batch.remote_names[0],
            file_status="pending",
            percent=int(progress_state.bytes_sent * 100 / total_payload)
            if total_payload
            else 0,
        )
        sock, capabilities = _acquire_batch_connection(
            ip,
            port=port,
            retry=batch.ordinal > 1,
            handshake_timeout_ms=handshake_timeout_ms,
            connect_timeout_ms=connect_timeout_ms,
            cancel=cancel,
            active_sock=active_sock,
            require_queue_v3=not is_update,
            expected_target=handshake_target,
            # An update intentionally starts on the old version; exact version
            # confirmation belongs to the post-restart readiness probe below.
            expected_version=None if is_update else expected_version,
        )
        connection_stage = False

        stall_s = _ms_to_s(stall_timeout_ms)
        ack_s = _ms_to_s(wait_ack_timeout_ms)
        flow_block_bytes = (
            C.LEGACY_FLOW_1K_BLOCK_BYTES
            if "q3f1k" in (capabilities or ())
            else C.LEGACY_FLOW_BLOCK_BYTES
        )
        if _cancelled():
            raise InterruptedError("Transfer cancelled")

        if not is_update and not C.QUEUE_CAPABILITIES.intersection(capabilities or ()):
            raise _HandshakeMismatch(
                "Server does not advertise BRXQ v3; install the matching server payload"
            )

        setup_reply = "ok"
        # BRZX is the sole control transfer that skips the queue setup frame.
        if not is_update:
            assert manifest_header is not None and batch.manifest_body is not None
            report(
                "Preparing transfer...",
                phase="preparing",
                file_index=first_global_index,
                file_name=batch.remote_names[0],
                file_status="pending",
                percent=int(progress_state.bytes_sent * 100 / total_payload)
                if total_payload
                else 0,
            )
            if C.FLOW_CONTROL_CAPABILITIES.intersection(capabilities or ()):
                _send_all(
                    sock,
                    manifest_header,
                    stall_timeout_s=stall_s,
                    cancel=cancel,
                )
                _send_flow_controlled_payload(
                    sock,
                    batch.manifest_body,
                    expected_size=len(batch.manifest_body),
                    stall_timeout_s=stall_s,
                    ack_timeout_s=ack_s,
                    block_bytes=flow_block_bytes,
                    wait_for_credit="q3f1k" in (capabilities or ()),
                    cancel=cancel,
                )
            else:
                _send_all(
                    sock,
                    manifest_header + batch.manifest_body,
                    stall_timeout_s=stall_s,
                    cancel=cancel,
                )
            setup_reply = _recv_reply(sock, ack_s, cancel=cancel)
        if setup_reply == "er":
            return _BatchOutcome(
                False,
                _manifest_rejected_message(batch.manifest_body or b""),
            )
        if setup_reply != "ok":
            if _cancelled():
                raise InterruptedError("Transfer cancelled")
            message = {
                "timeout": "Transfer setup acknowledgement timed out",
                "eof": "Transfer setup connection closed",
                "oserror": "Transfer setup receive error",
            }.get(setup_reply, f"Transfer setup reply unavailable ({setup_reply})")
            return _BatchOutcome(
                False,
                message,
            )

        for local_index, (path, spectrum_name, expected_size) in enumerate(
            zip(batch.paths, batch.remote_names, batch.sizes, strict=True),
            start=1,
        ):
            if _cancelled():
                raise InterruptedError("Transfer cancelled")
            global_index = batch.start_index + local_index
            file_prepared = 0

            def on_prepare(count: int) -> None:
                nonlocal file_prepared
                file_prepared += count
                progress_state.bytes_prepared += count
                report(
                    f"Preparing {global_index}/{total_files}: {spectrum_name}",
                    phase="planning",
                    file_index=global_index,
                    file_name=spectrum_name,
                    file_status="pending",
                    percent=int(file_prepared * 100 / expected_size),
                    bytes_prepared=progress_state.bytes_prepared,
                )

            payload_snapshot: list[bytes] = []
            try:
                header, plen, crc = build_file_frame(
                    path,
                    spectrum_name=leaf_of(spectrum_name),
                    index=local_index,
                    total=batch_file_total,
                    expected_size=expected_size,
                    on_chunk=on_prepare,
                    cancel=cancel,
                    payload_out=payload_snapshot,
                )
            except OSError as exc:
                return _BatchOutcome(
                    False,
                    f"Queue changed while preparing {path.name}: {exc}",
                    files_sent=files_ok,
                    files_failed=files_failed,
                    local_invalid=True,
                )
            try:
                current_size = path.stat().st_size
            except OSError:
                return _BatchOutcome(
                    False,
                    f"{path.name} changed before transfer (expected {plen} bytes)",
                    files_sent=files_ok,
                    files_failed=files_failed,
                    local_invalid=True,
                )
            if current_size != plen:
                return _BatchOutcome(
                    False,
                    f"{path.name} changed before transfer "
                    f"(expected {plen} bytes, found {current_size})",
                    files_sent=files_ok,
                    files_failed=files_failed,
                    local_invalid=True,
                )
            crc_override = _TRANSFER_FAULT_SEAM.header_crc_override
            if crc_override is not None:
                override = crc_override(path, local_index, batch_file_total, crc)
                if override is not None:
                    header = lain_data_header(
                        plen,
                        int(override) & 0xFFFF,
                        index=local_index,
                        total=batch_file_total,
                        name=leaf_of(spectrum_name),
                    )
            report(
                f"File {global_index}/{total_files}: {spectrum_name} ({plen} bytes)",
                phase="file",
                file_index=global_index,
                file_name=spectrum_name,
                file_status="sending",
                percent=int(progress_state.bytes_sent * 100 / total_payload)
                if total_payload
                else 0,
            )
            _send_all(sock, header, stall_timeout_s=stall_s, cancel=cancel)
            _fault_pace("header", len(header))
            file_payload_start = progress_state.bytes_sent
            awaiting_reply = False

            def on_payload(
                count: int,
                _name=spectrum_name,
                _idx=global_index,
                _plen=plen,
            ) -> None:
                nonlocal awaiting_reply
                progress_state.bytes_sent += count
                if progress_state.bytes_sent - file_payload_start >= _plen:
                    awaiting_reply = True
                elapsed = max(0.001, time.monotonic() - progress_state.started_at)
                speed = progress_state.bytes_sent / elapsed
                percent = (
                    int(progress_state.bytes_sent * 100 / total_payload)
                    if total_payload
                    else 100
                )
                remain = max(0, total_payload - progress_state.bytes_sent)
                eta = remain / speed if speed > 0 else -1.0
                speed_text = (
                    "<0.1"
                    if 0.0 < speed / 1024.0 < 0.1
                    else f"{speed / 1024:.1f}"
                )
                report(
                    f"[{percent:3d}%] {_idx}/{total_files} {_name}  "
                    f"{progress_state.bytes_sent}/{total_payload} B  "
                    f"{speed_text} KB/s",
                    phase="file",
                    percent=percent,
                    file_index=_idx,
                    file_name=_name,
                    file_status="sending",
                    speed_kbs=speed / 1024.0,
                    eta_s=eta,
                )

            try:
                if C.FLOW_CONTROL_CAPABILITIES.intersection(capabilities or ()):
                    _send_flow_controlled_payload(
                        sock,
                        payload_snapshot[0],
                        expected_size=plen,
                        stall_timeout_s=stall_s,
                        ack_timeout_s=ack_s,
                        block_bytes=flow_block_bytes,
                        wait_for_credit="q3f1k" in (capabilities or ()),
                        on_chunk=on_payload,
                        cancel=cancel,
                    )
                else:
                    _send_file_payload(
                        sock,
                        path,
                        expected_size=plen,
                        stall_timeout_s=stall_s,
                        on_chunk=on_payload,
                        cancel=cancel,
                        payload=payload_snapshot[0] if payload_snapshot else None,
                    )
                awaiting_reply = True
                reply = _recv_reply(sock, ack_s, cancel=cancel)
            except KeyboardInterrupt:
                if awaiting_reply:
                    raise KeyboardInterrupt(
                        "Outcome unknown after interruption: payload sent but "
                        "confirmation was not received; the file may have been installed"
                    )
                raise
            except InterruptedError:
                if awaiting_reply:
                    return unknown_result(spectrum_name)
                raise
            except _LocalFileChanged as exc:
                return _BatchOutcome(
                    False,
                    f"Queue changed while sending {path.name}: {exc}",
                    files_sent=files_ok,
                    files_failed=files_failed,
                    local_invalid=True,
                )
            except (OSError, ConnectionError, TimeoutError):
                if awaiting_reply:
                    return unknown_result(spectrum_name)
                raise

            if reply == "ok":
                awaiting_reply = False
                if is_update:
                    files_ok += 1
                    try:
                        report(
                            "Update installed; waiting for server restart...",
                            phase="handshaking",
                            file_index=global_index,
                            file_name=spectrum_name,
                            file_status="sending",
                            percent=100,
                        )
                    except InterruptedError:
                        return unknown_result(
                            spectrum_name,
                            "Update installed; server reachability after delivery "
                            "unconfirmed (the new server could not be verified)",
                        )
                    if active_sock is not None:
                        active_sock.clear()
                    try:
                        sock.close()
                    except OSError:
                        pass
                    sock = None
                    ready = wait_until_ready(
                        ip,
                        port=port,
                        initial_delay_ms=C.UPDATE_RESTART_GRACE_MS,
                        cancel=cancel,
                        required_capabilities=expected_capabilities,
                    )
                    if ready.status is not ProbeStatus.READY:
                        return unknown_result(
                            spectrum_name,
                            "Update installed; server reachability after delivery "
                            "unconfirmed (the new server could not be verified)",
                        )
                    if expected_target is not None and ready.target != expected_target:
                        return unknown_result(
                            spectrum_name,
                            "Update installed; server target after restart is unconfirmed",
                        )
                    if expected_version is not None and not _same_server_version(
                        ready.version, expected_version
                    ):
                        return unknown_result(
                            spectrum_name,
                            "Update installed; server version after restart is unconfirmed",
                        )
                else:
                    files_ok += 1
                report_outcome(
                    (
                        f"OK {spectrum_name}; server reachable after delivery"
                        if is_update
                        else f"OK {spectrum_name}"
                    ),
                    phase="file",
                    file_index=global_index,
                    file_name=spectrum_name,
                    file_status="ok",
                    percent=int(progress_state.bytes_sent * 100 / total_payload)
                    if total_payload
                    else 0,
                )
                continue

            if reply == "er":
                awaiting_reply = False
                files_failed += 1
                report_outcome(
                    f"Spectrum rejected {spectrum_name} "
                    "(path/CRC/IO or protected dir); continuing...",
                    phase="file",
                    file_index=global_index,
                    file_name=spectrum_name,
                    file_status="error",
                    percent=int(progress_state.bytes_sent * 100 / total_payload)
                    if total_payload
                    else 0,
                )
                continue

            if reply == "cancelled":
                raise InterruptedError("Transfer cancelled on Spectrum")

            report_outcome(
                f"Confirmation lost for {spectrum_name}",
                phase="error",
                file_index=global_index,
                file_name=spectrum_name,
                file_status="unknown",
                percent=int(progress_state.bytes_sent * 100 / total_payload)
                if total_payload
                else 0,
            )
            return unknown_result(spectrum_name)

        return _BatchOutcome(
            not files_failed,
            "",
            files_sent=files_ok,
            files_failed=files_failed,
            completed_with_errors=bool(files_failed),
        )
    except InterruptedError:
        raise
    except KeyboardInterrupt:
        keyboard_abort = True
        raise
    except _HandshakeMismatch as exc:
        return _BatchOutcome(
            False,
            str(exc),
            files_sent=files_ok,
            files_failed=files_failed,
        )
    except TimeoutError as exc:
        return _BatchOutcome(
            False,
            str(exc) or "Transfer timed out",
            files_sent=files_ok,
            files_failed=files_failed,
        )
    except (OSError, ConnectionError) as exc:
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled") from exc
        if connection_stage:
            message = _connect_failure(exc, ip, port).message
        else:
            message = f"Transfer error: {exc}"
        return _BatchOutcome(
            False,
            message,
            files_sent=files_ok,
            files_failed=files_failed,
        )
    finally:
        if active_sock is not None:
            active_sock.clear()
        if sock is not None:
            if keyboard_abort:
                _abort_socket(sock)
            else:
                try:
                    sock.close()
                except OSError:
                    pass



def send_queue(
    ip: str,
    paths: Sequence[str | Path],
    *,
    remote_names: Sequence[str] | None = None,
    port: int = C.LAIN_PORT,
    progress: Optional[ProgressCb] = None,
    progress_info: Optional[ProgressInfoCb] = None,
    cancel: Optional[Callable[[], bool]] = None,
    active_sock: Optional[list] = None,
    handshake_timeout_ms: int = C.SEND_HANDSHAKE_TIMEOUT_MS,
    connect_timeout_ms: int = C.CONNECT_TIMEOUT_MS,
    wait_ack_timeout_ms: int = C.WAIT_ACK_TIMEOUT_MS,
    stall_timeout_ms: int = C.SEND_STALL_TIMEOUT_MS,
    destination: str | None = None,
    target: str | None = None,
    expected_target: str | None = None,
    expected_version: str | None = None,
    expected_capabilities: Collection[str] = ("q3",),
) -> TransferResult:
    """Send one logical queue through transparent contiguous wire sessions."""
    ip = ip.strip()
    if not validate_ip(ip):
        return TransferResult(False, "Invalid IP address")
    if not validate_port(port):
        return TransferResult(False, "Invalid TCP port")
    if target not in {None, "classic", "next"}:
        return TransferResult(False, f"Unknown server target: {target}")
    if target is not None and expected_target is not None and target != expected_target:
        return TransferResult(
            False,
            f"Server target mismatch: expected {expected_target}, got {target}",
        )

    try:
        # Validate target-independent structure and length before probing.
        # Classic collision aliases can lengthen a component, so their final
        # limit check must wait until the server target is known.
        destination_path: str | None = None
        if destination is not None:
            destination_path = adapt_remote_path(str(destination))
            validate_remote_path(destination_path, max_len=C.MAX_REL_PATH_LEN)
        if remote_names is not None:
            if len(remote_names) != len(paths):
                raise ValueError(
                    f"remote_names length {len(remote_names)} "
                    f"!= paths length {len(paths)}"
                )
            file_paths = [Path(path).expanduser().resolve() for path in paths]
            requested_names: list[str] = []
            used: set[str] = set()
            for _path, remote in zip(file_paths, remote_names):
                remote_s = str(remote)
                if remote_s in used:
                    raise ValueError(f"Duplicate remote path: {remote_s}")
                used.add(remote_s)
                requested_names.append(remote_s)
        else:
            planned = build_remote_path_map(paths)
            file_paths = [path for path, _remote in planned]
            requested_names = [remote for _path, remote in planned]
        if destination_path is not None:
            requested_names = [
                f"{destination_path}/{remote}" for remote in requested_names
            ]
            for remote in requested_names:
                validate_remote_path(
                    adapt_remote_path(remote),
                    max_len=C.MAX_REL_PATH_LEN,
                )
        sizes = _validated_queue_sizes(file_paths)
    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        return TransferResult(
            False,
            str(exc),
            queue_invalid=True,
        )

    if target is None:
        identity = probe(ip, port=port, cancel=cancel)
        if identity.status is not ProbeStatus.READY:
            return TransferResult(False, identity.message)
        if identity.target not in {"classic", "next"}:
            return TransferResult(False, "Server target is unknown")
        target = identity.target
    if expected_target is not None and target != expected_target:
        return TransferResult(
            False,
            f"Server target mismatch: expected {expected_target}, got {target}",
        )

    try:
        # Materialize and validate target-specific paths exactly once. All
        # batches reference these immutable names, preserving logical queue
        # order and collisions.
        manifest_names = materialize_remote_paths(requested_names, target)
        # Autoupdate reservation is based on the user-requested spelling.  A
        # Classic materialization may uppercase a normal ``brzx`` data leaf;
        # that must not turn ordinary queue data into control traffic.
        logical_name_map = {
            str(path): remote
            for path, remote in zip(file_paths, requested_names)
        }
        validate_transfer_plan(file_paths, logical_name_map)
        total_files = len(file_paths)
        total_payload = sum(sizes)
        is_update = total_files == 1 and is_brzx_autoupdate_name(requested_names[0])

        batches: list[_PreparedBatch] = []
        op_id = 0
        if is_update:
            batches.append(
                _PreparedBatch(
                    start_index=0,
                    paths=(file_paths[0],),
                    remote_names=(manifest_names[0],),
                    sizes=(sizes[0],),
                    manifest_body=None,
                    ordinal=1,
                )
            )
        else:
            if len(manifest_names) != len(sizes):
                raise ValueError("Queue names and sizes must have the same length")
            ranges = _partition_queue(manifest_names)
            global_unique_dirs = count_remote_directories(manifest_names)
            while not op_id:
                op_id = secrets.randbits(64)
            total_manifests = len(ranges)
            # Build every body before any file CRC/header work.  This is also
            # where a defensive single-entry overflow becomes queue_invalid.
            for ordinal, (start, end) in enumerate(ranges, start=1):
                if cancel and cancel():
                    raise InterruptedError("Transfer cancelled")
                names = tuple(manifest_names[start:end])
                batch_sizes = tuple(sizes[start:end])
                body = build_queue_manifest_payload(
                    names,
                    sum(batch_sizes),
                    sizes=batch_sizes,
                    op_id=op_id,
                    global_files=total_files,
                    global_offset=start,
                    ordinal=ordinal,
                    total_manifests=total_manifests,
                    global_bytes=total_payload,
                    global_unique_dirs=global_unique_dirs,
                )
                batches.append(
                    _PreparedBatch(
                        start_index=start,
                        paths=tuple(file_paths[start:end]),
                        remote_names=names,
                        sizes=batch_sizes,
                        manifest_body=body,
                        ordinal=ordinal,
                    )
                )

            # Re-validate every complete body as one logical set before any
            # file CRC/header preparation or transfer connection.
            for batch in batches:
                assert batch.manifest_body is not None
                validate_queue_manifest_payload(
                    batch.manifest_body,
                    expected_local_bytes=sum(batch.sizes),
                    expected_op_id=op_id,
                    expected_global_files=total_files,
                    expected_global_bytes=total_payload,
                    expected_global_unique_dirs=global_unique_dirs,
                    expected_offset=batch.start_index,
                    expected_ordinal=batch.ordinal,
                    expected_total_manifests=total_manifests,
                )
            for batch in batches:
                assert batch.manifest_body is not None
                batch.manifest_header = build_queue_manifest_header(
                    batch.manifest_body,
                    len(batch.paths),
                )

    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        return TransferResult(False, str(exc), queue_invalid=True)

    log = progress or (lambda _m: None)
    info = progress_info
    state = _TransferProgress(time.monotonic())

    def emit(
        msg: str,
        *,
        phase: str = "",
        percent: int = 0,
        file_index: int = 0,
        file_name: str = "",
        file_status: str = "",
        bytes_prepared: int | None = None,
        speed_kbs: float | None = None,
        eta_s: float | None = None,
    ) -> None:
        elapsed = max(0.001, time.monotonic() - state.started_at)
        if speed_kbs is None:
            speed_kbs = state.bytes_sent / elapsed / 1024.0 if state.bytes_sent else 0.0
        if eta_s is None:
            remaining = max(0, total_payload - state.bytes_sent)
            rate = speed_kbs * 1024.0
            eta_s = remaining / rate if rate > 0 else -1.0
        log(msg)
        if info is not None:
            info(
                ProgressSnapshot(
                    phase=phase,
                    message=msg,
                    percent=max(0, min(100, percent)),
                    file_index=file_index,
                    file_total=total_files,
                    file_name=file_name,
                    file_status=file_status,
                    bytes_prepared=(
                        state.bytes_prepared
                        if bytes_prepared is None
                        else bytes_prepared
                    ),
                    bytes_sent=state.bytes_sent,
                    bytes_total=total_payload,
                    speed_kbs=speed_kbs,
                    eta_s=eta_s,
                )
            )

    def report(msg: str, **kw) -> None:
        emit(msg, **kw)

    def report_outcome(msg: str, **kw) -> None:
        """Do not let a simultaneous cancel overwrite a classified outcome."""
        try:
            report(msg, **kw)
        except InterruptedError:
            pass

    files_sent = 0
    files_failed = 0
    for batch in batches:
        try:
            outcome = _run_prepared_batch(
                ip,
                batch,
                port=port,
                is_update=is_update,
                total_files=total_files,
                total_payload=total_payload,
                progress_state=state,
                report=report,
                report_outcome=report_outcome,
                cancel=cancel,
                active_sock=active_sock,
                handshake_timeout_ms=handshake_timeout_ms,
                connect_timeout_ms=connect_timeout_ms,
                wait_ack_timeout_ms=wait_ack_timeout_ms,
                stall_timeout_ms=stall_timeout_ms,
                expected_target=expected_target,
                expected_version=expected_version,
                expected_capabilities=expected_capabilities,
                handshake_target=target,
            )
        except InterruptedError:
            if not is_update and batch.ordinal > 1 and op_id:
                _notify_operation_cancel(ip, port, op_id)
            raise
        if outcome.local_invalid and not is_update and op_id:
            _notify_operation_cancel(ip, port, op_id)
        files_sent += outcome.files_sent
        files_failed += outcome.files_failed
        elapsed = time.monotonic() - state.started_at
        if outcome.outcome_unknown:
            message = outcome.message
            if files_sent or files_failed or state.bytes_sent:
                message += (
                    f" ({files_sent} file(s) acknowledged, {files_failed} failed; "
                    f"{state.bytes_sent} bytes sent in {elapsed:.1f}s)"
                )
            return TransferResult(
                False,
                message,
                files_sent=files_sent,
                files_failed=files_failed,
                bytes_sent=state.bytes_sent,
                elapsed_s=elapsed,
                outcome_unknown=True,
            )
        if not outcome.ok and not outcome.completed_with_errors:
            message = outcome.message
            if files_sent or files_failed or state.bytes_sent:
                message += (
                    f" ({files_sent} file(s) acknowledged, {files_failed} failed; "
                    f"{state.bytes_sent} bytes sent in {elapsed:.1f}s)"
                )
            report_outcome(
                message,
                phase="error",
                file_index=batch.start_index + 1,
                file_name=batch.remote_names[0],
                percent=int(state.bytes_sent * 100 / total_payload)
                if total_payload
                else 0,
            )
            return TransferResult(
                False,
                message,
                files_sent=files_sent,
                files_failed=files_failed,
                bytes_sent=state.bytes_sent,
                elapsed_s=elapsed,
                queue_invalid=outcome.local_invalid and files_sent == 0,
            )

    elapsed = time.monotonic() - state.started_at
    if files_failed:
        if is_update:
            message = (
                "Server rejected the payload update; the existing server is "
                "still running and available "
                f"({files_failed} failed, {files_sent} ok) "
                f"({state.bytes_sent} bytes) in {elapsed:.1f}s"
            )
        else:
            message = (
                f"{total_files} file(s) processed "
                f"({files_failed} failed, {files_sent} ok) "
                f"({state.bytes_sent} bytes) in {elapsed:.1f}s"
            )
        report_outcome(
            message,
            phase="done",
            file_index=total_files,
            percent=100,
        )
        return TransferResult(
            False,
            message,
            files_sent=files_sent,
            files_failed=files_failed,
            bytes_sent=state.bytes_sent,
            elapsed_s=elapsed,
            completed_with_errors=True,
        )
    if is_update:
        message = (
            f"Update delivered ({total_payload} bytes) in {elapsed:.1f}s; "
            "server reachable after restart"
        )
    else:
        message = (
            f"{total_files} file(s) sent ({total_payload} bytes) in {elapsed:.1f}s"
        )
    report_outcome(
        message,
        phase="done",
        percent=int(state.bytes_sent * 100 / total_payload)
        if total_payload
        else 100,
    )
    return TransferResult(
        True,
        message,
        files_sent=files_sent,
        files_failed=files_failed,
        bytes_sent=state.bytes_sent,
        elapsed_s=elapsed,
    )


def default_progress_printer(msg: str) -> None:
    """Print progress on one TTY line when possible."""
    stream = sys.stderr
    if stream.isatty() and msg.startswith("["):
        stream.write("\r" + msg[:120].ljust(120))
        stream.flush()
    else:
        stream.write(msg + "\n")
        stream.flush()


def finish_progress_line() -> None:
    if sys.stderr.isatty():
        sys.stderr.write("\n")
        sys.stderr.flush()
