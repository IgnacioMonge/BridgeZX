"""TCP transfer engine: probe, handshake, manifest, multi-file send."""

from __future__ import annotations

import errno
import ipaddress
import re
import select
import socket
import struct
import sys
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from . import constants as C
from .names import resolve_filename_collisions
from .protocol import (
    build_file_frame,
    build_manifest_frame,
    is_lain_ack,
    is_lain_file_error,
    lain_handshake_packet,
)


class ProbeStatus(str, Enum):
    READY = "ready"
    PORT_CLOSED = "port_closed"
    NOT_RUNNING = "not_running"
    INVALID_IP = "invalid_ip"
    ERROR = "error"


@dataclass
class ProbeResult:
    status: ProbeStatus
    message: str
    ip: str = ""
    port: int = C.LAIN_PORT
    target: str | None = None
    version: str | None = None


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


@dataclass
class ProgressSnapshot:
    """Structured transfer progress for GUI / rich UIs."""
    phase: str = ""  # handshaking|connecting|manifest|file|done|error
    message: str = ""
    percent: int = 0
    file_index: int = 0
    file_total: int = 0
    file_name: str = ""
    file_status: str = ""  # pending|sending|ok|error|unknown (per-file)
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


def _set_sock_opts(sock: socket.socket, *, tcp_nodelay: bool = C.TCP_NODELAY) -> None:
    # tcp_nodelay True  → TCP_NODELAY=1 (current default)
    # tcp_nodelay False → Nagle on (coalesce segments → fewer ESP +IPD headers)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1 if tcp_nodelay else 0)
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


def _connect(
    ip: str,
    port: int,
    timeout_s: float,
    *,
    tcp_nodelay: bool = C.TCP_NODELAY,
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
            _set_sock_opts(sock, tcp_nodelay=tcp_nodelay)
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
    acc = ""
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
        acc += data.decode("ascii", errors="ignore")
        if len(acc) > 64:
            acc = acc[-64:]
        if is_lain_ack(text=acc, data=data):
            return "ok"
        if is_lain_file_error(text=acc, data=data):
            return "er"


_PROBE_METADATA_RE = re.compile(
    rb"\AOK\r\nBRIDGEZX/1 (classic|next) (\d+(?:\.\d+)+)\r\n\Z"
)


def _parse_probe_reply(data: bytes) -> tuple[bool, str | None, str | None]:
    """Accept legacy OK and strict bounded BridgeZX identity metadata."""
    if data == b"OK\r\n":
        return True, None, None
    if not data.startswith(b"OK\r\n"):
        return False, None, None
    match = _PROBE_METADATA_RE.fullmatch(data)
    if match:
        return True, match.group(1).decode("ascii"), match.group(2).decode("ascii")
    return False, None, None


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
) -> tuple[bool, str | None, str | None]:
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
    return _parse_probe_reply(bytes(data))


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
) -> None:
    last_progress = time.monotonic()
    sock.settimeout(1.0)
    remaining = expected_size
    with path.open("rb") as fh:
        while remaining:
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            block = fh.read(min(C.CHUNK_SIZE, remaining))
            if not block:
                raise OSError(
                    f"{path.name} changed during transfer "
                    f"(expected {expected_size} bytes)"
                )
            view = memoryview(block)
            offset = 0
            while offset < len(block):
                if cancel and cancel():
                    raise InterruptedError("Transfer cancelled")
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


def probe(
    ip: str,
    *,
    port: int = C.LAIN_PORT,
    timeout_ms: int = C.PROBE_TIMEOUT_MS,
    cancel: Optional[Callable[[], bool]] = None,
) -> ProbeResult:
    ip = ip.strip()
    if not validate_ip(ip):
        return ProbeResult(ProbeStatus.INVALID_IP, "Invalid IP address", ip=ip, port=port)
    if not validate_port(port):
        return ProbeResult(ProbeStatus.ERROR, "Invalid TCP port", ip=ip, port=port)

    timeout_s = _ms_to_s(timeout_ms)
    try:
        sock = _connect(ip, port, timeout_s, cancel=cancel)
    except InterruptedError:
        return ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready", ip=ip, port=port)
    except OSError as exc:
        return _connect_failure(exc, ip, port)

    try:
        pkt = lain_handshake_packet("PING")
        sock.settimeout(timeout_s)
        sock.sendall(pkt)
        ok, target, version = _recv_probe_reply(sock, timeout_s, cancel=cancel)
        if ok:
            return ProbeResult(
                ProbeStatus.READY,
                "Ready",
                ip=ip,
                port=port,
                target=target,
                version=version,
            )
        return ProbeResult(
            ProbeStatus.NOT_RUNNING,
            "Server not ready",
            ip=ip,
            port=port,
        )
    except (InterruptedError, OSError):
        return ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready", ip=ip, port=port)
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
) -> ProbeResult:
    """Retry the existing handshake while the server recovers or reloads."""
    result = ProbeResult(
        ProbeStatus.NOT_RUNNING, "Server not ready", ip=ip, port=port
    )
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
        result = probe(ip, port=port, cancel=cancel)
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
    tcp_nodelay: bool = C.TCP_NODELAY,
    cancel: Optional[Callable[[], bool]] = None,
    active_sock: Optional[list] = None,
) -> None:
    timeout_s = _ms_to_s(timeout_ms)
    sock = _connect(
        ip,
        port,
        timeout_s,
        tcp_nodelay=tcp_nodelay,
        cancel=cancel,
        active_sock=active_sock,
    )
    aborted = False
    try:
        sock.sendall(lain_handshake_packet("PING"))
        if _recv_reply(sock, timeout_s, cancel=cancel) != "ok":
            raise TimeoutError("Handshake ACK timeout")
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


def collect_paths(items: Sequence[str | Path]) -> List[Path]:
    """Expand files and directories into a flat list of files."""
    out: List[Path] = []
    for item in items:
        p = Path(item).expanduser().resolve()
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file():
                    out.append(child)
        elif p.is_file():
            out.append(p)
        else:
            raise FileNotFoundError(f"Not found: {item}")
    return out


def validate_queue(paths: Sequence[Path]) -> None:
    if not paths:
        raise ValueError("No files to send")
    if len(paths) > C.MAX_QUEUE_FILES:
        raise ValueError(f"Queue limit is {C.MAX_QUEUE_FILES} files")
    for p in paths:
        size = p.stat().st_size
        if size <= 0:
            raise ValueError(f"{p.name} is empty or unavailable")
        if size > C.MAX_SINGLE_FILE_BYTES:
            raise ValueError(
                f"{p.name} exceeds {C.MAX_SINGLE_FILE_MB:g} MB limit"
            )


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
    if header[3:7] not in (b"BRX1", b"BRN1"):
        raise ValueError(
            f"{payload.name} is not a BridgeZX/BridgeNext server payload"
        )
    max_size = (
        C.BRZXN_PAYLOAD_MAX_BYTES
        if header[3:7] == b"BRN1"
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
    """Keep the reserved BRZX autoupdate outside normal multi-file queues."""
    updates = [path for path in paths if name_map[str(path)].upper() == "BRZX"]
    if not updates:
        return
    if len(paths) != 1 or len(updates) != 1:
        raise ValueError("BRZX autoupdate must be sent alone")
    validate_server_payload(updates[0])


def send_queue(
    ip: str,
    paths: Sequence[str | Path],
    *,
    port: int = C.LAIN_PORT,
    progress: Optional[ProgressCb] = None,
    progress_info: Optional[ProgressInfoCb] = None,
    cancel: Optional[Callable[[], bool]] = None,
    active_sock: Optional[list] = None,
    handshake_timeout_ms: int = C.SEND_HANDSHAKE_TIMEOUT_MS,
    connect_timeout_ms: int = C.CONNECT_TIMEOUT_MS,
    wait_ack_timeout_ms: int = C.WAIT_ACK_TIMEOUT_MS,
    stall_timeout_ms: int = C.SEND_STALL_TIMEOUT_MS,
    tcp_nodelay: bool = C.TCP_NODELAY,
    expected_target: str | None = None,
    expected_version: str | None = None,
) -> TransferResult:
    """Full multi-file transfer: handshake → connect → manifest → files.

    cancel: polled during send/recv; raise InterruptedError when True.
    active_sock: optional 1-element list; holds the live socket so UI can
    abort it immediately during user cancellation.
    """
    ip = ip.strip()
    if not validate_ip(ip):
        return TransferResult(False, "Invalid IP address")
    if not validate_port(port):
        return TransferResult(False, "Invalid TCP port")

    try:
        file_paths = collect_paths(paths)
        name_map = resolve_filename_collisions([str(p) for p in file_paths])
        validate_transfer_plan(file_paths, name_map)
        validate_queue(file_paths)
        total_files = len(file_paths)
        prepared_files = []
        for index, path in enumerate(file_paths, start=1):
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
            spectrum_name = name_map[str(path)]
            header, payload_length, _crc = build_file_frame(
                path,
                spectrum_name=spectrum_name,
                index=index,
                total=total_files,
            )
            prepared_files.append(
                (path, spectrum_name, header, payload_length)
            )
            if cancel and cancel():
                raise InterruptedError("Transfer cancelled")
        total_payload = sum(item[3] for item in prepared_files)
        manifest_header, manifest_body = build_manifest_frame(
            file_paths,
            total_payload,
            sizes=[item[3] for item in prepared_files],
        )
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        return TransferResult(False, str(exc))
    is_update = (
        total_files == 1 and prepared_files[0][1].upper() == "BRZX"
    )
    log = progress or (lambda _m: None)
    info = progress_info

    t0 = time.monotonic()
    payload_sent = 0

    def emit(
        msg: str,
        *,
        phase: str = "",
        percent: int = 0,
        file_index: int = 0,
        file_name: str = "",
        file_status: str = "",
        speed_kbs: float = 0.0,
        eta_s: float = -1.0,
    ) -> None:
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
                    bytes_sent=payload_sent,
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

    try:
        mode = "TCP_NODELAY" if tcp_nodelay else "Nagle(data)"
        report(
            f"Handshaking {ip}:{port} [NODELAY] / transfer [{mode}]...",
            phase="handshaking",
        )
        # Handshake is a tiny PING — always NODELAY or Nagle delays it forever.
        _handshake(
            ip,
            port,
            handshake_timeout_ms,
            tcp_nodelay=True,
            cancel=cancel,
            active_sock=active_sock,
        )

        report("Connecting...", phase="connecting")
        sock = _connect(
            ip,
            port,
            _ms_to_s(connect_timeout_ms),
            tcp_nodelay=tcp_nodelay,
            cancel=cancel,
            active_sock=active_sock,
        )
    except InterruptedError:
        raise
    except KeyboardInterrupt:
        if active_sock:
            _abort_socket(active_sock[0])
            active_sock.clear()
        raise
    except TimeoutError as exc:
        return TransferResult(False, str(exc) or "Connection timeout")
    except OSError as exc:
        return TransferResult(False, _connect_failure(exc, ip, port).message)

    stall_s = _ms_to_s(stall_timeout_ms)
    ack_s = _ms_to_s(wait_ack_timeout_ms)

    def _cancelled() -> bool:
        return bool(cancel and cancel())

    files_ok = 0
    files_failed = 0
    keyboard_abort = False

    def unknown_result(name: str, message: str | None = None) -> TransferResult:
        return TransferResult(
            False,
            message
            or (
                f"Outcome unknown for {name}: payload sent but confirmation "
                "was not received; the file may have been installed"
            ),
            files_sent=files_ok,
            files_failed=files_failed,
            bytes_sent=payload_sent,
            elapsed_s=time.monotonic() - t0,
            outcome_unknown=True,
        )

    try:
        if _cancelled():
            raise InterruptedError("Transfer cancelled")
        # --- Manifest ---
        report(
            f"Sending queue manifest ({len(manifest_body)} bytes)...",
            phase="manifest",
            percent=0,
        )
        _send_all(
            sock,
            manifest_header + manifest_body,
            stall_timeout_s=stall_s,
            cancel=cancel,
        )
        manifest_reply = _recv_reply(sock, ack_s, cancel=cancel)
        if manifest_reply == "er":
            return TransferResult(False, "Manifest rejected by Spectrum")
        if manifest_reply != "ok":
            if _cancelled():
                raise InterruptedError("Transfer cancelled")
            message = {
                "timeout": "Manifest ACK timeout",
                "eof": "Manifest connection closed",
                "oserror": "Manifest receive error",
            }.get(manifest_reply, f"Manifest reply unavailable ({manifest_reply})")
            return TransferResult(False, message)

        # --- Files ---
        for index, (path, spectrum_name, header, plen) in enumerate(
            prepared_files, start=1
        ):
            if _cancelled():
                raise InterruptedError("Transfer cancelled")
            report(
                f"File {index}/{total_files}: {spectrum_name} ({plen} bytes)",
                phase="file",
                file_index=index,
                file_name=spectrum_name,
                file_status="sending",
                percent=int(payload_sent * 100 / total_payload) if total_payload else 0,
            )
            _send_all(sock, header, stall_timeout_s=stall_s, cancel=cancel)
            file_payload_start = payload_sent
            awaiting_reply = False

            def on_payload(n: int, _name=spectrum_name, _idx=index, _plen=plen) -> None:
                nonlocal payload_sent, awaiting_reply
                payload_sent += n
                if payload_sent - file_payload_start >= _plen:
                    awaiting_reply = True
                elapsed = max(0.001, time.monotonic() - t0)
                speed = payload_sent / elapsed
                pct = int(payload_sent * 100 / total_payload) if total_payload else 100
                remain = max(0, total_payload - payload_sent)
                eta = (remain / speed) if speed > 0 else -1.0
                report(
                    f"[{pct:3d}%] {_idx}/{total_files} {_name}  "
                    f"{payload_sent}/{total_payload} B  {speed/1024:.1f} KB/s",
                    phase="file",
                    percent=pct,
                    file_index=_idx,
                    file_name=_name,
                    file_status="sending",
                    speed_kbs=speed / 1024.0,
                    eta_s=eta,
                )

            try:
                _send_file_payload(
                    sock,
                    path,
                    expected_size=plen,
                    stall_timeout_s=stall_s,
                    on_chunk=on_payload,
                    cancel=cancel,
                )
                awaiting_reply = True
                reply = _recv_reply(sock, ack_s, cancel=cancel)
            except KeyboardInterrupt:
                keyboard_abort = True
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
            if reply == "ok":
                awaiting_reply = False
                if is_update:
                    files_ok += 1
                    try:
                        report(
                            "Update installed; waiting for server restart...",
                            phase="handshaking",
                            file_index=index,
                            file_name=spectrum_name,
                            file_status="sending",
                            percent=100,
                        )
                    except InterruptedError:
                        return unknown_result(
                            spectrum_name,
                            "Update installed; server reachability after "
                            "delivery unconfirmed (LAIN v2 cannot attest "
                            "which payload is active)",
                        )
                    if active_sock is not None:
                        active_sock.clear()
                    try:
                        sock.close()
                    except OSError:
                        pass
                    ready = wait_until_ready(
                        ip,
                        port=port,
                        initial_delay_ms=C.UPDATE_RESTART_GRACE_MS,
                        cancel=cancel,
                    )
                    if ready.status is not ProbeStatus.READY:
                        return unknown_result(
                            spectrum_name,
                            "Update installed; server reachability after "
                            "delivery unconfirmed (LAIN v2 cannot attest "
                            "which payload is active)",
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
                    file_index=index,
                    file_name=spectrum_name,
                    file_status="ok",
                    percent=int(payload_sent * 100 / total_payload) if total_payload else 0,
                )
                continue

            if reply == "er":
                awaiting_reply = False
                files_failed += 1
                report_outcome(
                    f"CRC/verify fail on {spectrum_name}; continuing batch...",
                    phase="file",
                    file_index=index,
                    file_name=spectrum_name,
                    file_status="error",
                    percent=int(payload_sent * 100 / total_payload) if total_payload else 0,
                )
                continue

            # The payload is already complete. Without a correlated receipt,
            # timeout/link loss cannot distinguish failure from a committed file.
            report_outcome(
                f"Confirmation lost for {spectrum_name}",
                phase="error",
                file_index=index,
                file_name=spectrum_name,
                file_status="unknown",
                percent=int(payload_sent * 100 / total_payload) if total_payload else 0,
            )
            return unknown_result(spectrum_name)

        elapsed = time.monotonic() - t0
        if files_failed:
            msg = (
                f"{total_files} file(s) done ({files_failed} failed, {files_ok} ok) "
                f"({total_payload} bytes) in {elapsed:.1f}s"
            )
        elif is_update:
            msg = (
                f"Update delivered ({total_payload} bytes) in {elapsed:.1f}s; "
                "server reachable after restart"
            )
        else:
            msg = f"{total_files} file(s) sent ({total_payload} bytes) in {elapsed:.1f}s"
        report_outcome(msg, phase="done", percent=100)
        return TransferResult(
            not files_failed,
            msg,
            files_sent=files_ok,
            files_failed=files_failed,
            bytes_sent=total_payload,
            elapsed_s=elapsed,
        )
    except InterruptedError:
        raise
    except KeyboardInterrupt:
        keyboard_abort = True
        raise
    except TimeoutError as exc:
        return TransferResult(
            False,
            str(exc) or "Timeout",
            files_sent=files_ok,
            files_failed=files_failed,
            bytes_sent=payload_sent,
            elapsed_s=time.monotonic() - t0,
        )
    except (OSError, ConnectionError) as exc:
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled") from exc
        return TransferResult(
            False,
            f"Transfer error: {exc}",
            files_sent=files_ok,
            files_failed=files_failed,
            bytes_sent=payload_sent,
            elapsed_s=time.monotonic() - t0,
        )
    finally:
        if active_sock is not None:
            active_sock.clear()
        if keyboard_abort:
            _abort_socket(sock)
        else:
            try:
                sock.close()
            except OSError:
                pass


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
