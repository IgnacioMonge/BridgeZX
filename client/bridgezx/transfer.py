"""Transfer engine: probe, handshake, manifest, and multi-file send."""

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
import tempfile
import time
from contextlib import ExitStack, closing, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Callable, Collection, Iterator, List, Optional, Sequence, Tuple, TypeVar

from . import constants as C, versions as V
from .compression import BLOCK_SIZE, compressed_blocks, iter_packed_blocks
from .crc import crc16_ccitt_bytes, crc16_ccitt_update, file_blocks
from .names import (
    RequestedRemoteNames,
    adapt_remote_component,
    adapt_remote_path,
    format_manifest_file_size,
    format_spectrum_size,
    is_brzx_autoupdate_name,
    leaf_of,
    materialize_remote_paths,
    resolve_remote_path_collisions,
    suffix_remote_component,
    unique_requested_remote,
    validate_received_leaf,
    validate_received_path,
    validate_remote_path,
)
from .protocol import (
    COMPRESSED_SIZE_FLAG,
    LAIN_HEADER_SIZE,
    MASKING_NEXT,
    RECEIVED_SENDERS,
    compressed_file_header,
    build_file_frame,
    build_cancel_frame,
    build_queue_manifest_payload,
    build_queue_manifest_header,
    count_remote_directories,
    decode_received_name,
    is_received_ping_header,
    lain_data_header,
    lain_handshake_packet,
    parse_received_file_header,
    parse_received_envelope,
    parse_received_manifest,
    queue_manifest_payload_size,
    received_file_is_masked,
    unmask_received,
    validate_queue_manifest_payload,
)
from .transport import (
    _abort_socket,
    _connect,
    _listen,
    _request_socket_shutdown,
    _set_sock_opts,
)
from .versions import version_key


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


def _rx_rate(wire: int, ticks: int) -> float:
    return wire * 50 / (ticks * 1024) if ticks >= 5 else -1.0


def _rx_display(wire: int, ticks: int, *, average: bool) -> str:
    """Match Classic VEL (nearest) and AVG (whole units, denominator rounded up)."""
    if average and not wire:
        return "0"
    if ticks < 5:
        return "--"
    if average:
        rate = wire // ((ticks * 1024 + 49) // 50)
    elif wire * 50 < ticks * 1024:
        return "<1"
    else:
        rate = (wire * 50 + ticks * 512) // (ticks * 1024)
    return str(min(99, rate)) if rate else "<1"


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
    wire_bytes_sent: int | None = None
    loader_receipt: str | None = None
    rx_ticks: int | None = None

    @property
    def rx_display(self) -> str | None:
        if self.rx_ticks is None or self.wire_bytes_sent is None:
            return None
        return _rx_display(self.wire_bytes_sent, self.rx_ticks, average=True)

    @property
    def speed_kbs(self) -> float:
        if self.outcome_unknown or not (self.ok or self.completed_with_errors):
            return -1.0
        if self.rx_ticks is not None:
            if self.wire_bytes_sent is None:
                return -1.0
            return _rx_rate(self.wire_bytes_sent, self.rx_ticks)
        count = self.bytes_sent if self.wire_bytes_sent is None else self.wire_bytes_sent
        return count / self.elapsed_s / 1024 if self.elapsed_s > 0 else -1.0


@dataclass(frozen=True)
class ReceiveResult:
    ok: bool
    message: str
    path: Path | None = None
    stored: bool = False
    confirmed: bool = False
    file_size: int = 0

    @property
    def outcome_unknown(self) -> bool:
        return self.stored and not self.confirmed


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
    snapshots: dict[int, tuple[Path, int, bool]] = field(default_factory=dict)


@dataclass
class _TransferProgress:
    started_at: float
    bytes_prepared: int = 0
    bytes_sent: int = 0
    wire_bytes_sent: int = 0
    confirmed_wire_bytes: int = 0
    speed_kbs: float = -1.0
    rx_ticks: int | None = None
    rx_display: str | None = None

    def confirm_payload(self) -> None:
        if self.wire_bytes_sent <= self.confirmed_wire_bytes:
            return
        self.confirmed_wire_bytes = self.wire_bytes_sent
        if self.rx_ticks is not None:
            return
        elapsed = time.monotonic() - self.started_at
        self.speed_kbs = self.confirmed_wire_bytes / elapsed / 1024 if elapsed > 0 else -1.0

    def estimate_payload(self) -> None:
        """Rate inside a raw file, which has no receipt until its end.

        Bytes that may still wait in the socket buffer are left out. A Classic
        measurement always wins over this estimate.
        """
        if self.rx_ticks is not None and self.rx_display not in {None, "--"}:
            return
        left = self.wire_bytes_sent - C.SOCKET_BUFFER_SIZE - C.CHUNK_SIZE
        elapsed = time.monotonic() - self.started_at
        rate = left / elapsed / 1024 if elapsed > 0 else -1.0
        # 2 Mbaud carry 195 KiB/s: above that the peer, an emulator, is buffering.
        if left > self.confirmed_wire_bytes and 0 < rate < 196:
            self.speed_kbs = rate
            self.rx_display = None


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
    file_status: str = ""  # pending|sending|receiving|ok|error|unknown (per-file)
    bytes_prepared: int = 0
    bytes_sent: int = 0  # file bytes advanced in the current direction
    bytes_total: int = 0
    speed_kbs: float = 0.0  # wire KiB/s, estimated inside a raw file; -1 unknown
    eta_s: float = -1.0  # -1 unknown
    receive_queue: tuple[tuple[str, str], ...] = ()  # (leaf, displayed size)
    file_size: int = 0  # exact current-file bytes, separate from operation total
    sender: str = ""  # receive queue: "classic" or "next" when the manifest names it
    rx_display: str | None = None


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


def _recv_exact(
    sock: socket.socket,
    size: int,
    *,
    cancel: Optional[Callable[[], bool]] = None,
) -> bytes:
    if cancel is None:
        data = bytearray()
        while len(data) < size:
            chunk = sock.recv(min(C.CHUNK_SIZE, size - len(data)))
            if not chunk:
                raise EOFError("Connection closed before the file was complete")
            data.extend(chunk)
        return bytes(data)

    data = bytearray()
    overall_timeout = sock.gettimeout()
    if not isinstance(overall_timeout, (int, float)):
        overall_timeout = None
    deadline = (
        None if overall_timeout is None else time.monotonic() + overall_timeout
    )
    try:
        while len(data) < size:
            if cancel():
                raise InterruptedError("Receiver stopped")
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("timed out")
                sock.settimeout(min(0.2, remaining))
            else:
                sock.settimeout(0.2)
            try:
                chunk = sock.recv(min(C.CHUNK_SIZE, size - len(data)))
            except TimeoutError:
                if cancel():
                    raise InterruptedError("Receiver stopped")
                continue
            except OSError as exc:
                if cancel():
                    raise InterruptedError("Receiver stopped") from exc
                raise
            if not chunk:
                if cancel():
                    raise InterruptedError("Receiver stopped")
                raise EOFError("Connection closed before the file was complete")
            data.extend(chunk)
            if deadline is not None and overall_timeout is not None:
                deadline = time.monotonic() + overall_timeout
        return bytes(data)
    finally:
        if overall_timeout is not None:
            try:
                sock.settimeout(overall_timeout)
            except OSError:
                pass


def _send_receive_reply(
    sock: socket.socket,
    reply: bytes,
    *,
    cancel: Optional[Callable[[], bool]] = None,
) -> bool:
    sock.sendall(reply)
    # Keep the TCP peer open until the ESP has passed this reply to the ZX.
    deadline = time.monotonic() + 2.0
    while (remaining := deadline - time.monotonic()) > 0:
        if cancel and cancel():
            return False
        step = min(0.2, remaining) if cancel is not None else remaining
        try:
            sock.settimeout(step)
            if not sock.recv(4096):
                break
        except TimeoutError:
            if cancel is not None:
                continue
            break
        except OSError:
            if cancel and cancel():
                return False
            raise
    return True


def receive_file(
    sock: socket.socket,
    output_dir: str | Path,
    *,
    idle_timeout_ms: int = C.RECEIVE_IDLE_TIMEOUT_MS,
    progress: Callable[[str], None] | None = None,
    progress_info: ProgressInfoCb | None = None,
    cancel: Optional[Callable[[], bool]] = None,
) -> ReceiveResult:
    """Receive, validate, and atomically publish one LAIN v2 file."""
    return _receive_file(
        sock, output_dir, idle_timeout_ms=idle_timeout_ms,
        progress=progress, progress_info=progress_info, cancel=cancel,
    )


def _receive_folder(directory: Path, name: str) -> Path:
    folder = (directory / name).parent
    try:
        inside = folder.resolve().is_relative_to(directory.resolve())
    except RuntimeError as exc:  # Python 3.10–3.12 report symlink loops this way
        raise ValueError(f"Cannot resolve destination folder: {folder}") from exc
    if not inside:
        raise ValueError(f"Destination folder is outside {directory}: {name}")
    return folder


def _receive_file(
    sock: socket.socket,
    output_dir: str | Path,
    *,
    idle_timeout_ms: int,
    progress: ProgressCb | None,
    progress_info: ProgressInfoCb | None,
    first_header: bytes | None = None,
    expected: tuple[str, str, int, int, int] | None = None,
    close_reply: bool = True,
    header_timeout_ms: int | None = None,
    cancel: Optional[Callable[[], bool]] = None,
) -> ReceiveResult:
    """Common publication/receipt owner for standalone files and queue entries.

    ``header_timeout_ms`` bounds only the wait for the file header; an older
    Spectrum sender computes the CRC of an announced file before sending it.
    """
    directory = Path(output_dir)
    temporary: Path | None = None
    destination: Path | None = None
    published: Path | None = None
    stream = None
    size = 0
    try:
        if cancel and cancel():
            raise InterruptedError("Receiver stopped")
        if not directory.is_dir():
            raise ValueError(f"Output directory does not exist: {directory}")
        if idle_timeout_ms <= 0:
            raise ValueError("Receive timeout must be positive")
        sock.settimeout(_ms_to_s(idle_timeout_ms))
        if progress_info is not None and first_header is None and expected is None:
            progress_info(
                ProgressSnapshot(
                    phase="connecting",
                    message="Spectrum connected — waiting for file header…",
                )
            )
        if first_header is not None:
            header = first_header
        else:
            if header_timeout_ms:
                sock.settimeout(_ms_to_s(header_timeout_ms))
            header = _recv_exact(sock, LAIN_HEADER_SIZE, cancel=cancel)
            sock.settimeout(_ms_to_s(idle_timeout_ms))
        if expected is None:
            size, expected_crc, name_len = parse_received_file_header(header)
        else:
            size, expected_crc, index, total, name_len = parse_received_envelope(header)
            if (index, total) != expected[2:4]:
                raise ValueError("File order does not match the announced queue")
        name = decode_received_name(
            _recv_exact(sock, name_len, cancel=cancel), name_len
        )
        # Only a queued file may sit in the folder its manifest announced.
        (validate_received_leaf if expected is None else validate_received_path)(name)
        if expected is not None:
            if name != expected[0] or format_manifest_file_size(size) != expected[1]:
                raise ValueError("File name/size does not match the announced queue")
            if size > expected[4] or (index == total and size != expected[4]):
                raise ValueError("File size does not match the announced batch total")
        folder = _receive_folder(directory, name)
        if os.path.isdir(os.path.join(directory, name)):
            raise ValueError(
                f"Cannot overwrite existing folder {directory / name}"
            )
        if progress is not None:
            progress(f"Receiving {name} ({size} bytes)")
        started = time.monotonic()

        def report_received(count: int, message: str) -> None:
            if progress_info is None:
                return
            speed = count / max(0.001, time.monotonic() - started)
            progress_info(
                ProgressSnapshot(
                    phase="file", message=message,
                    percent=(count * 100 // size) if size else 100,
                    file_index=1, file_total=1, file_name=name,
                    file_status="receiving", bytes_sent=count, bytes_total=size,
                    file_size=size,
                    speed_kbs=speed / 1024,
                    eta_s=(size - count) / speed if speed else -1.0,
                )
            )

        report_received(0, f"Receiving {name} ({size} bytes)")

        folder.mkdir(parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(
            mode="wb", prefix=".bridgezx-", dir=folder, delete=False
        )
        temporary = Path(stream.name)
        crc = 0xFFFF
        masked = received_file_is_masked(header)
        remaining = size
        next_progress = time.monotonic()
        idle_s = _ms_to_s(idle_timeout_ms)
        idle_deadline = time.monotonic() + idle_s
        while remaining:
            if cancel and cancel():
                raise InterruptedError("Receiver stopped")
            if cancel is not None:
                rem_timeout = idle_deadline - time.monotonic()
                if rem_timeout <= 0:
                    raise TimeoutError("timed out")
                sock.settimeout(min(0.2, rem_timeout))
            try:
                block = sock.recv(min(C.CHUNK_SIZE, remaining))
            except TimeoutError:
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped")
                if cancel is not None:
                    continue
                raise
            except OSError as exc:
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped") from exc
                raise
            if not block:
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped")
                raise EOFError("Connection closed before the file was complete")
            idle_deadline = time.monotonic() + idle_s
            crc = crc16_ccitt_update(crc, block)  # a masked file's covers its bytes as sent
            if masked:
                block = unmask_received(block, size - remaining)
            stream.write(block)
            remaining -= len(block)
            now = time.monotonic()
            if remaining and now >= next_progress:
                if progress is not None:
                    progress(f"[{size - remaining}/{size} bytes] {name}")
                report_received(size - remaining, f"Receiving {name}…")
                next_progress = now + 0.25
        if cancel is not None:
            sock.settimeout(idle_s)
        if expected_crc is None:  # sent in one pass: the CRC follows the data
            expected_crc = int.from_bytes(
                _recv_exact(sock, 2, cancel=cancel), "little"
            )
        if progress is not None:
            progress(f"[{size}/{size} bytes] {name}")
            progress("Checking CRC and saving...")
        report_received(size, "Checking CRC and saving…")
        if crc != expected_crc:
            raise ValueError("Received file CRC does not match")

        stream.flush()
        os.fsync(stream.fileno())
        stream.close()
        stream = None
        destination = directory / name
        # Sending a file again replaces the earlier copy, only after its CRC passed.
        verb = "Replaced" if os.path.lexists(destination) else "Stored"
        os.replace(temporary, destination)
        published = destination
        temporary = None
        confirmed = True
        if close_reply:
            confirmed = _send_receive_reply(sock, b"OK\r\n", cancel=cancel) is not False
        else:
            sock.sendall(b"OK\r\n")
        if not confirmed:
            return ReceiveResult(
                False,
                f"Stored {published.name}, but confirmation was interrupted",
                path=published,
                stored=True,
                confirmed=False,
                file_size=size,
            )
        return ReceiveResult(
            True,
            f"{verb} {destination} ({size} bytes)",
            path=destination,
            stored=True,
            confirmed=True,
            file_size=size,
        )
    except KeyboardInterrupt:
        # A signal can arrive after replace succeeds but before published is assigned.
        if published is None and temporary is not None and destination is not None:
            if not os.path.lexists(temporary):
                published = destination
        if published is not None:
            raise KeyboardInterrupt(
                f"Stored {published}; confirmation uncertain. Check the file before sending again"
            ) from None
        raise
    except (EOFError, OSError, ValueError) as exc:
        if published is not None:
            return ReceiveResult(
                False,
                f"Stored {published.name}, but confirmation failed: {exc}",
                path=published,
                stored=True,
                file_size=size,
            )
        if cancel and cancel():
            raise InterruptedError("Receiver stopped") from exc
        try:
            _send_receive_reply(sock, b"ER\r\n", cancel=cancel)
        except OSError:
            pass
        message = str(exc) or "Receive failed"
        if isinstance(exc, TimeoutError):
            message = "Timed out waiting for Spectrum data; check the sender and connection"
        elif isinstance(exc, IsADirectoryError) or (
            isinstance(exc, PermissionError)
            and destination is not None
            and os.path.isdir(destination)
        ):
            message = f"Cannot overwrite existing folder {destination}"
        elif (
            isinstance(exc, PermissionError)
            and destination is not None
            and os.path.lexists(destination)
        ):
            message = f"Cannot replace existing file {destination} (read-only or in use)"
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            message = f"No space left in {directory}; free space before sending again"
        elif isinstance(exc, PermissionError):
            message = f"Cannot write to {directory}; check directory permissions"
        return ReceiveResult(False, message)
    finally:
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def listen_for_files(
    output_dir: str | Path,
    *,
    bind: str = "0.0.0.0",
    port: int = C.LAIN_PORT,
    once: bool = False,
    idle_timeout_ms: int = C.RECEIVE_IDLE_TIMEOUT_MS,
    on_result: Callable[[ReceiveResult], None] | None = None,
    on_ready: Callable[[str, int], None] | None = None,
    progress: Callable[[str], None] | None = None,
    progress_info: ProgressInfoCb | None = None,
    cancel: Callable[[], bool] | None = None,
    active_sock: list | None = None,
    queue_header_timeout_ms: int = C.RECEIVE_QUEUE_HEADER_TIMEOUT_MS,
) -> ReceiveResult | None:
    """Run the sequential foreground receiver until interrupted or ``once``."""
    directory = Path(output_dir).resolve()
    if not directory.is_dir():
        raise ValueError(f"Output directory does not exist: {directory}")
    if not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("Invalid TCP port")
    with _listen(bind, port) as listener:
        if active_sock is not None:
            active_sock.append(listener)
        try:
            if cancel is not None:
                listener.settimeout(0.2)
            if cancel and cancel():
                raise InterruptedError("Receiver stopped")
            if on_ready is not None:
                address = listener.getsockname()
                on_ready(address[0], address[1])
            while True:
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped")
                try:
                    connection, _peer = listener.accept()
                except TimeoutError:
                    if cancel and cancel():
                        raise InterruptedError("Receiver stopped")
                    continue
                except OSError as exc:
                    if cancel and cancel():
                        raise InterruptedError("Receiver stopped") from exc
                    raise
                if active_sock is not None:
                    active_sock.append(connection)
                try:
                    with connection:
                        if cancel and cancel():
                            raise InterruptedError("Receiver stopped")
                        result = _receive_connection(
                            connection, directory, idle_timeout_ms=idle_timeout_ms,
                            progress=progress,
                            progress_info=progress_info,
                            on_result=on_result, cancel=cancel,
                            queue_header_timeout_ms=queue_header_timeout_ms,
                        )
                finally:
                    if active_sock is not None and connection in active_sock:
                        active_sock.remove(connection)
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped")
                if once and result is not None:
                    return result
        finally:
            if active_sock is not None and listener in active_sock:
                active_sock.remove(listener)


def _receive_connection(
    sock: socket.socket, directory: Path, *, idle_timeout_ms: int,
    progress: ProgressCb | None, progress_info: ProgressInfoCb | None,
    on_result: Callable[[ReceiveResult], None] | None,
    cancel: Callable[[], bool] | None,
    queue_header_timeout_ms: int = C.RECEIVE_QUEUE_HEADER_TIMEOUT_MS,
) -> ReceiveResult | None:
    """A legacy file, a non-destructive P2P PING probe, or a reverse queue."""
    file_index = 0
    files = global_bytes = advanced_bytes = 0

    def emit(snapshot: ProgressSnapshot) -> None:
        if progress_info is not None:
            progress_info(snapshot)

    def report(result: ReceiveResult) -> None:
        if on_result is not None and (not cancel or not cancel() or result.stored):
            on_result(result)

    try:
        if cancel and cancel():
            raise InterruptedError("Receiver stopped")
        if idle_timeout_ms <= 0:
            raise ValueError("Receive timeout must be positive")
        sock.settimeout(_ms_to_s(idle_timeout_ms))
        emit(ProgressSnapshot(phase="connecting", message="Spectrum connected — reading transfer…"))
        header = _recv_exact(sock, LAIN_HEADER_SIZE, cancel=cancel)
        if is_received_ping_header(header):
            name = decode_received_name(_recv_exact(sock, 4, cancel=cancel), 4)
            if name != "PING":
                raise ValueError("Expected PING or queue manifest")
            reply = f"OK\r\nBRIDGEZX/2 pc {V.CLIENT_VERSION} q3,lfn,u32\r\n".encode("ascii")
            _send_receive_reply(sock, reply, cancel=cancel)
            emit(ProgressSnapshot(phase="listening", message="Listening for files…"))
            return None
        if parse_received_envelope(header)[2] != 0:
            result = _receive_file(
                sock, directory, idle_timeout_ms=idle_timeout_ms, progress=progress,
                progress_info=progress_info, first_header=header, cancel=cancel,
            )
            report(result)
            if not result.ok and cancel and cancel():
                raise InterruptedError("Receiver stopped")
            return result

        manifests: list[tuple[tuple[tuple[str, str], ...], int]] = []
        queue: list[tuple[str, str]] = []
        names: set[str] = set()
        folders: set[str] = set()
        identity: tuple[int, ...] | None = None
        total_bytes = 0
        while True:
            if cancel and cancel():
                raise InterruptedError("Receiver stopped")
            size, crc, index, count, name_len = parse_received_envelope(header)
            name = decode_received_name(
                _recv_exact(sock, name_len, cancel=cancel), name_len
            )
            if index != 0 or name != "BRXQUEUE":
                raise ValueError("Expected the next queue manifest before any file data")
            body = _recv_exact(sock, size, cancel=cancel)
            if crc16_ccitt_update(0xFFFF, body) != crc:
                raise ValueError("Queue manifest CRC does not match")
            manifest = parse_received_manifest(body)
            files, global_bytes = manifest.global_files, manifest.global_bytes
            current_identity = (
                manifest.op_id, files, manifest.total_manifests, global_bytes,
                manifest.global_dirs,
            )
            if identity is None:
                identity = current_identity
            if (
                current_identity != identity
                or len(manifest.entries) != count or manifest.offset != len(queue)
                or manifest.ordinal != len(manifests) + 1
            ):
                raise ValueError("Queue manifest continuity/totals do not match")
            local_bytes = manifest.local_bytes
            for leaf, _size_text in manifest.entries:
                validate_received_path(leaf)
                _receive_folder(directory, leaf)
                if leaf.casefold() in names:
                    raise ValueError(f"Duplicate destination in queue: {leaf}")
                if leaf.casefold() in folders:
                    raise ValueError(f"A file and a folder share the name {leaf} in the queue")
                if os.path.isdir(directory / leaf):
                    raise ValueError(
                        f"A folder named {leaf} is in {directory}; rename it before sending again"
                    )
                parts = leaf.split("/")
                for depth in range(1, len(parts)):  # every folder above the file
                    folder = "/".join(parts[:depth])
                    if folder.casefold() in names:
                        raise ValueError(
                            f"A file and a folder share the name {folder} in the queue"
                        )
                    if os.path.lexists(directory / folder) and not os.path.isdir(directory / folder):
                        raise ValueError(
                            f"A file named {folder} is in {directory}; rename it before sending again"
                        )
                    folders.add(folder.casefold())
                names.add(leaf.casefold())
            accepted = b"OX\r\n" if manifest.op_id == MASKING_NEXT else b"OK\r\n"
            manifests.append((manifest.entries, local_bytes))
            queue.extend(manifest.entries)
            total_bytes += local_bytes
            if total_bytes > global_bytes:
                raise ValueError("Queue byte totals do not match")
            if manifest.ordinal == manifest.total_manifests:
                if (len(queue) != files or total_bytes != global_bytes
                        or len(folders) != manifest.global_dirs):
                    raise ValueError("Queue totals do not match")
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped")
                emit(ProgressSnapshot(
                    phase="queue", message=f"Receiving queue: {files} files",
                    file_total=files, bytes_total=global_bytes, receive_queue=tuple(queue),
                    sender=RECEIVED_SENDERS.get(manifest.op_id, ""),
                ))
                if progress:
                    progress(f"Queue: {files} files ({global_bytes} bytes)")
                sock.sendall(accepted)
                break
            if cancel and cancel():
                raise InterruptedError("Receiver stopped")
            sock.sendall(accepted)
            header = _recv_exact(sock, LAIN_HEADER_SIZE, cancel=cancel)

        started = time.monotonic()
        completed_bytes = 0
        for entries, local_bytes in manifests:
            remaining_bytes = local_bytes
            for local_index, (leaf, size_text) in enumerate(entries, 1):
                if cancel and cancel():
                    raise InterruptedError("Receiver stopped")
                file_index += 1
                emit(ProgressSnapshot(
                    phase="preparing", message=f"Waiting for {leaf}…", file_name=leaf,
                    file_status="pending", file_index=file_index, file_total=files,
                    bytes_sent=completed_bytes, bytes_total=global_bytes,
                    percent=completed_bytes * 100 // global_bytes if global_bytes else 0,
                ))

                def file_progress(snapshot: ProgressSnapshot) -> None:
                    nonlocal advanced_bytes
                    count = completed_bytes + snapshot.bytes_sent
                    advanced_bytes = count
                    speed = count / max(0.001, time.monotonic() - started)
                    snapshot.file_index = file_index
                    snapshot.file_total = files
                    snapshot.bytes_total = global_bytes
                    snapshot.bytes_sent = count
                    snapshot.percent = count * 100 // global_bytes if global_bytes else 0
                    snapshot.speed_kbs = speed / 1024
                    snapshot.eta_s = (global_bytes - count) / speed if speed else -1
                    emit(snapshot)

                result = _receive_file(
                    sock, directory, idle_timeout_ms=idle_timeout_ms, progress=progress,
                    progress_info=file_progress,
                    expected=(leaf, size_text, local_index, len(entries), remaining_bytes),
                    close_reply=file_index == files,
                    header_timeout_ms=queue_header_timeout_ms,
                    cancel=cancel,
                )
                report(result)
                if not result.ok:
                    if cancel and cancel():
                        raise InterruptedError("Receiver stopped")
                    emit(ProgressSnapshot(
                        phase="error", message=result.message, file_index=file_index,
                        file_total=files, bytes_total=global_bytes, bytes_sent=advanced_bytes,
                        percent=advanced_bytes * 100 // global_bytes if global_bytes else 0,
                    ))
                    return result
                completed_bytes += result.file_size
                remaining_bytes -= result.file_size
        emit(ProgressSnapshot(
            phase="done", message=f"Received {files} files ({global_bytes} bytes)",
            percent=100, file_index=files, file_total=files,
            bytes_sent=global_bytes, bytes_total=global_bytes, eta_s=0,
            speed_kbs=global_bytes / max(0.001, time.monotonic() - started) / 1024,
        ))
        return result
    except (EOFError, OSError, ValueError) as exc:
        if cancel and cancel():
            raise InterruptedError("Receiver stopped") from exc
        try:
            _send_receive_reply(sock, b"ER\r\n")
        except OSError:
            pass
        result = ReceiveResult(False, str(exc) or "Receive failed")
        report(result)
        if not (cancel and cancel()):
            emit(ProgressSnapshot(
                phase="error", message=result.message, file_index=file_index,
                file_total=files, bytes_total=global_bytes, bytes_sent=advanced_bytes,
                percent=advanced_bytes * 100 // global_bytes if global_bytes else 0,
            ))
        return result


def _recv_reply(
    sock: socket.socket,
    timeout_s: float,
    *,
    cancel: Optional[Callable[[], bool]] = None,
    pending_reply: bytearray | None = None,
    on_ticks: Callable[[int], None] | None = None,
) -> str:
    """Wait for Spectrum reply and retain the failure boundary."""
    if cancel and cancel():
        raise InterruptedError("Transfer cancelled")
    if pending_reply:
        if bytes(pending_reply[:4]) == b"CA\r\n":
            del pending_reply[:4]
            return "cancelled"
    raw = bytearray()
    contaminated = False
    text_units = (b"OK\r\n", b"ACK\r\n", b"ER\r\n", b"CA\r\n")
    reply_outcomes = {
        b"OK\r\n": "ok",
        b"ACK\r\n": "ok",
        b"ER\r\n": "er",
        b"CA\r\n": "cancelled",
    }
    coalesced_prefixes = (b"OK\r\n", b"ACK\r\n", b"ER\r\n")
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
        if on_ticks is not None:
            # rx1 file OK/ER carry four opaque bytes, even if they look like CA.
            if raw == b"CA\r\n":
                return "cancelled"
            if len(raw) < 8:
                continue
            unit, tail = bytes(raw[:4]), bytes(raw[8:])
            if unit not in (b"OK\r\n", b"ER\r\n") or not b"CA\r\n".startswith(tail):
                contaminated = True
                continue
            if tail and len(tail) < 4:
                continue
            if pending_reply is not None:
                pending_reply.extend(tail)
            on_ticks(int.from_bytes(raw[4:8], "little"))
            return reply_outcomes[unit]
        # The same damaged ends as _PROBE_METADATA_RE. Text replies only: rx1
        # above carries binary bytes.
        raw = raw.replace(b"\r\r", b"\r\n")
        for unit in (b"OK", b"ER", b"CA"):
            raw = raw.replace(unit + unit[1:] * 2, unit + b"\r\n")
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
        outcome = reply_outcomes.get(bytes(raw))
        if outcome is not None:
            return outcome
        if any(unit.startswith(raw) for unit in text_units):
            continue
        matched_coalesced = False
        for prefix in coalesced_prefixes:
            if raw.startswith(prefix):
                tail = bytes(raw[len(prefix) :])
                if tail == b"CA\r\n":
                    if pending_reply is not None:
                        pending_reply.extend(tail)
                    return reply_outcomes[prefix]
                if b"CA\r\n".startswith(tail):
                    matched_coalesced = True
                    break
        if matched_coalesced:
            continue
        # A non-prefix raw reply is contaminated.  Keep reading until EOF or
        # timeout, but never reinterpret later bytes as a valid response.
        contaminated = True
        raw.clear()


# A KS3 with ESP-AT 1.2.0.0 at 2 Mbaud repeats a byte over the last one or two:
# CR CR 48 times and "inactiveee" 12 times in 150 replies, 2026-12-22.
_PROBE_METADATA_RE = re.compile(
    rb"\AOK\r\nBRIDGEZX/(\d+) (classic|next) (\d+(?:\.\d+)+)"
    rb"(?:(?: ([a-z0-9,]+))?\r[\r\n]| ([a-z0-9,]*([a-z0-9]))\6\6)\Z"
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
    listed = match.group(4) or match.group(5) or b""
    capabilities = frozenset(listed.decode("ascii").split(","))
    capabilities = capabilities - {""}
    if generation != 2:
        return False, generation, target, version, capabilities | {"manual-install"}
    return True, generation, target, version, capabilities


def _same_server_version(actual: str | None, expected: str) -> bool:
    """Compare numeric identities while ignoring insignificant trailing zeroes."""
    if not actual:
        return False
    try:
        return version_key(actual) == version_key(expected)
    except ValueError:
        return False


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
    while len(data) < 64:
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


def _check_peer_cancelled(
    sock: socket.socket,
    *,
    pending_reply: bytearray | None = None,
) -> None:
    if pending_reply:
        reply = _recv_reply(sock, 1.0, pending_reply=pending_reply)
        if reply == "cancelled":
            raise InterruptedError("Transfer cancelled on Spectrum")
        raise ConnectionError(f"Unexpected peer reply during send ({reply})")
    try:
        readable, _, _ = select.select([sock], [], [], 0)
    except (OSError, TypeError, ValueError):
        return
    if not readable:
        return
    reply = (
        _recv_reply(sock, 1.0)
        if pending_reply is None
        else _recv_reply(sock, 1.0, pending_reply=pending_reply)
    )
    if reply == "cancelled":
        raise InterruptedError("Transfer cancelled on Spectrum")
    raise ConnectionError(f"Unexpected peer reply during send ({reply})")


def _send_span(
    sock: socket.socket,
    view: memoryview,
    *,
    stall_timeout_s: float,
    last_progress: float,
    on_chunk: Optional[Callable[[int], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
    pending_reply: bytearray | None = None,
) -> float:
    """Send one memoryview in CHUNK_SIZE pieces; return updated progress time."""
    offset = 0
    while offset < len(view):
        if cancel and cancel():
            raise InterruptedError("Transfer cancelled")
        _check_peer_cancelled(sock, pending_reply=pending_reply)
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
    return last_progress


def _send_all(
    sock: socket.socket,
    data: bytes | memoryview,
    *,
    stall_timeout_s: float,
    on_chunk: Optional[Callable[[int], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
    pending_reply: bytearray | None = None,
) -> None:
    """Send bytes fully; raise TimeoutError on stall / InterruptedError on cancel."""
    sock.settimeout(1.0)
    _send_span(
        sock,
        memoryview(data),
        stall_timeout_s=stall_timeout_s,
        last_progress=time.monotonic(),
        on_chunk=on_chunk,
        cancel=cancel,
        pending_reply=pending_reply,
    )


@contextmanager
def _snapshot_groups(
    path: Path, size: int, cancel: Callable[[], bool] | None,
) -> Iterator[Iterator[bytes]]:
    with closing(file_blocks(path, BLOCK_SIZE, size, cancel)) as segments:
        yield iter_packed_blocks(segments, grouped=True)


def _z2_saves_half(path: Path, size: int, cancel: Callable[[], bool] | None) -> bool:
    # Decide before connecting. Re-encode one group at a time from the same
    # snapshot during send, keeping RAW available without a second temp file.
    remaining = size // 2
    with _snapshot_groups(path, size, cancel) as groups:
        for group in groups:
            remaining -= len(group)
            if remaining < 0:
                return False
    return True


def _send_file_payload(
    sock: socket.socket,
    path: Path,
    *,
    expected_size: int,
    stall_timeout_s: float,
    on_chunk: Optional[Callable[[int], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
    payload: bytes | None = None,
    pending_reply: bytearray | None = None,
) -> None:
    if payload is not None:
        if len(payload) != expected_size:
            raise _LocalFileChanged(
                f"{path.name} changed during transfer "
                f"(expected {expected_size} bytes)"
            )
        sock.settimeout(1.0)
        _send_span(
            sock,
            memoryview(payload),
            stall_timeout_s=stall_timeout_s,
            last_progress=time.monotonic(),
            on_chunk=on_chunk,
            cancel=cancel,
            pending_reply=pending_reply,
        )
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
            last_progress = _send_span(
                sock,
                memoryview(block),
                stall_timeout_s=stall_timeout_s,
                last_progress=last_progress,
                on_chunk=on_chunk,
                cancel=cancel,
                pending_reply=pending_reply,
            )
            remaining -= len(block)
            _fault_pace("payload", len(block))


def _send_flow_controlled_payload(
    sock: socket.socket,
    payload: bytes | Path,
    *,
    expected_size: int,
    stall_timeout_s: float,
    ack_timeout_s: float,
    block_bytes: int = C.LEGACY_FLOW_BLOCK_BYTES,
    wait_for_credit: bool = False,
    on_chunk: Optional[Callable[[int], None]] = None,
    on_ack: Optional[Callable[[], None]] = None,
    cancel: Optional[Callable[[], bool]] = None,
    pending_reply: bytearray | None = None,
) -> None:
    """Send q3f blocks; each one waits for a credit, which may precede the SD write."""
    if (payload.stat().st_size if isinstance(payload, Path) else len(payload)) != expected_size:
        raise _LocalFileChanged(
            f"payload changed during transfer (expected {expected_size} bytes)"
        )
    blocks = (
        file_blocks(payload, block_bytes, expected_size, cancel)
        if isinstance(payload, Path) else
        (memoryview(payload)[offset:offset + block_bytes]
         for offset in range(0, expected_size, block_bytes))
    )
    if wait_for_credit:
        reply = _recv_reply(
            sock, ack_timeout_s, cancel=cancel, pending_reply=pending_reply
        )
        if reply == "cancelled":
            raise InterruptedError("Transfer cancelled on Spectrum")
        if reply != "ok":
            raise ConnectionError(f"Flow-control credit unavailable ({reply})")
    sent = 0
    with closing(blocks):
        for block in blocks:
            sent += len(block)
            _send_all(
                sock,
                block,
                stall_timeout_s=stall_timeout_s,
                on_chunk=on_chunk,
                cancel=cancel,
                pending_reply=pending_reply,
            )
            _fault_pace("payload", len(block))
            if sent < expected_size:
                reply = _recv_reply(
                    sock, ack_timeout_s, cancel=cancel, pending_reply=pending_reply
                )
                if reply == "cancelled":
                    raise InterruptedError("Transfer cancelled on Spectrum")
                if reply != "ok":
                    raise ConnectionError(
                        f"Flow-control acknowledgement unavailable ({reply})"
                    )
                if on_ack is not None:
                    on_ack()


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
    def sleep_cancellable(delay_ms: int) -> None:
        remaining_ms = max(0, delay_ms)
        while remaining_ms:
            if cancel and cancel():
                raise InterruptedError("Probe cancelled")
            step_ms = min(50, remaining_ms) if cancel is not None else remaining_ms
            time.sleep(step_ms / 1000.0)
            remaining_ms -= step_ms

    result = ProbeResult(ProbeStatus.NOT_RUNNING, "Server not ready", ip=ip, port=port)
    sleep_cancellable(initial_delay_ms)
    for attempt in range(max(1, attempts)):
        if cancel and cancel():
            raise InterruptedError("Probe cancelled")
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
            sleep_cancellable(retry_ms)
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
        raise ValueError(f"{path.name} exceeds the {C.MAX_SINGLE_FILE_BYTES:,}-byte protocol limit")
    return size


def build_remote_path_map(
    items: Sequence[str | Path],
    *,
    existing: Sequence[tuple[str, str]] = (),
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
    child raises; when provided, those children and missing selections in a
    multi-selection are omitted with reasons (GUI can summarize). Repeated
    local paths keep their first requested remote path. ``existing`` preserves
    queued files and the remote directories already assigned to their roots.
    """

    def walk_error(exc: OSError) -> None:
        if cancel and cancel():
            raise InterruptedError("Import cancelled")
        if skipped is None:
            raise exc
        skipped.append(f"Skipped folder {exc.filename}: {exc.strerror or exc}")

    raw: dict[Path, list[str]] = {}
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
            for dirpath, dirnames, filenames in os.walk(p, topdown=True, onerror=walk_error):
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
                    raw.setdefault(child, parts)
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
            raw.setdefault(p, [preview])
        else:
            if skipped is None or len(items) == 1:
                raise FileNotFoundError(f"Not found: {item}")
            skipped.append(f"Skipped path {item}: Not found")

    if not raw and skipped:
        return []
    if not raw:
        raise ValueError(
            "No transferable files found (empty folder, only skipped paths, "
            f"or all remote paths exceed {C.MAX_REL_PATH_LEN} characters)"
        )

    planner = RequestedRemoteNames(existing)
    planned: list[tuple[Path, str]] = []
    for path, parts in raw.items():
        if cancel and cancel():
            raise InterruptedError("Import cancelled")
        try:
            remote = planner.add(str(path), parts)
        except ValueError as exc:
            if skipped is None:
                raise
            skipped.append(f"Skipped file {path}: {exc}")
            continue
        planned.append((path, remote))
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
    sizes = [_validate_transfer_file(path) for path in paths]
    if sum(sizes) > C.MAX_SINGLE_FILE_BYTES:
        raise ValueError(f"Queue exceeds the {C.MAX_SINGLE_FILE_BYTES:,}-byte protocol limit")
    return sizes


_PAIR_RECORD = struct.Struct("<4sHH8s")  # magic, loader size, CRC16, update ticket
_SECTION_ENTRY = struct.Struct("<BBHHHHH")  # id, flags, file_off, disk, addr, raw, crc16
_TICKET_OFFSET = C.BRZX_PAYLOAD_PREFIX_BYTES + _PAIR_RECORD.size - 8


def validate_server_payload(
    path: str | Path,
    *,
    target: str | None = None,
    expected_capabilities: Collection[str] = (),
) -> tuple[int, int] | None:
    """Validate a BRX2/BRN2 container and return its companion loader's (size, CRC)."""
    payload = Path(path)
    size = payload.stat().st_size
    if size < C.BRZX_PAYLOAD_HEADER_BYTES:
        raise ValueError(
            f"{payload.name} is shorter than the {C.BRZX_PAYLOAD_HEADER_BYTES}-byte "
            "BridgeZX container header"
        )
    max_cap = max(C.BRZX_PAYLOAD_MAX_BYTES, C.BRZXN_PAYLOAD_MAX_BYTES)
    if size > max_cap:
        raise ValueError(
            f"{payload.name} exceeds the {max_cap}-byte BridgeZX server limit"
        )
    data = payload.read_bytes()
    if len(data) != size:
        raise ValueError(f"{payload.name} changed size while being validated")
    header = data[: C.BRZX_PAYLOAD_PREFIX_BYTES]
    record = data[
        C.BRZX_PAYLOAD_PREFIX_BYTES : C.BRZX_PAYLOAD_PREFIX_BYTES + _PAIR_RECORD.size
    ]
    signature = header[3:7]
    if signature in (b"BRX1", b"BRN1"):
        raise ValueError(
            f"{payload.name} uses the legacy {signature.decode()} format; "
            "install a matching BRX2/BRN2 build on the SD card first"
        )
    if signature not in (b"BRX2", b"BRN2"):
        raise ValueError(f"{payload.name} is not a BridgeZX/BridgeNext server payload")
    if target is not None:
        expected = {"classic": b"BRX2", "next": b"BRN2"}[target]
        if signature != expected:
            raise ValueError(
                f"{payload.name} is for the wrong target: {target} requires {expected.decode()}"
            )
    max_size = (
        C.BRZXN_PAYLOAD_MAX_BYTES
        if signature == b"BRN2"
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
    if header[0] != 0xC3:
        raise ValueError(f"{payload.name} has an invalid BridgeZX entry point")
    companion = None
    if record.startswith(b"BLD1"):
        if len(record) != _PAIR_RECORD.size:
            raise ValueError(f"{payload.name} has an incomplete loader record")
        _, length, crc, ticket = _PAIR_RECORD.unpack(record)
        # Never replay a paired image copied back from the Spectrum via a bare send.
        if (
            ticket != bytes(8)
            and "pair" + ticket.decode("ascii") not in expected_capabilities
        ):
            raise ValueError(
                "This image already carries an update ticket. Use the original build."
            )
        companion = length, crc

    sec_count = data[C.BRZX_PAYLOAD_HEADER_BYTES - 2]
    if not 1 <= sec_count <= C.BRZX_MAX_SECTIONS:
        raise ValueError(f"{payload.name} has an invalid section count ({sec_count})")
    header_size = C.BRZX_PAYLOAD_HEADER_BYTES + sec_count * C.BRZX_SECTION_ENTRY_BYTES
    if (
        header_size > size
        or header_size > C.BRZX_PAYLOAD_CORE_ADDRESS - C.BRZX_PAYLOAD_ADDRESS
    ):
        raise ValueError(f"{payload.name} has a truncated section table")

    ram_ceiling = C.BRZX_PAYLOAD_ADDRESS + (
        C.BRZXN_PAYLOAD_RAM_MAX_BYTES
        if signature == b"BRN2"
        else C.BRZX_PAYLOAD_RAM_MAX_BYTES
    )
    expected_flags = (
        {0: 0x02, 1: 0x04, 2: 0x08, 5: 0x02}
        if signature == b"BRN2"
        else {0: 0x02, 1: 0x04, 2: 0x08, 3: 0x04, 4: 0x10}
    )
    entry = int.from_bytes(header[1:3], "little")
    core_bounds: tuple[int, int] | None = None
    seen_ids: set[int] = set()
    parsed_sections: list[tuple[int, int, int, int, int]] = []
    for idx in range(sec_count):
        off = C.BRZX_PAYLOAD_HEADER_BYTES + idx * C.BRZX_SECTION_ENTRY_BYTES
        sec_id, sec_flags, file_off, disk_size, load_addr, raw_size, sec_crc = (
            _SECTION_ENTRY.unpack_from(data, off)
        )
        if sec_id not in expected_flags:
            raise ValueError(f"{payload.name} has unknown section id {sec_id}")
        if sec_id in seen_ids:
            raise ValueError(f"{payload.name} has duplicate section id {sec_id}")
        if (sec_flags & ~0x01) != expected_flags[sec_id]:
            raise ValueError(
                f"{payload.name} section {sec_id} has invalid flags 0x{sec_flags:02X}"
            )
        seen_ids.add(sec_id)
        if file_off < header_size or file_off + disk_size > size:
            raise ValueError(f"{payload.name} section {sec_id} exceeds file bounds")
        if sec_flags & 0x01:
            if disk_size == 0 or disk_size >= raw_size:
                raise ValueError(
                    f"{payload.name} compressed section {sec_id} has invalid sizes"
                )
            ram_end = load_addr + raw_size + C.BRZX_ZX0_INPLACE_DELTA
        else:
            if disk_size != raw_size:
                raise ValueError(
                    f"{payload.name} uncompressed section {sec_id} length mismatch"
                )
            ram_end = load_addr + raw_size
        if load_addr < C.BRZX_PAYLOAD_CORE_ADDRESS or ram_end > ram_ceiling:
            raise ValueError(f"{payload.name} section {sec_id} exceeds RAM bounds")
        actual_crc = crc16_ccitt_bytes(data[file_off : file_off + disk_size])
        if actual_crc != sec_crc:
            raise ValueError(f"{payload.name} section {sec_id} CRC mismatch")
        if sec_id == 0:
            core_bounds = (load_addr, load_addr + raw_size)
        parsed_sections.append((sec_id, sec_flags, load_addr, load_addr + raw_size, ram_end))
    for mode_mask in (0x02 | 0x04, 0x02 | 0x08):
        loaded: list[tuple[int, int, int]] = []
        for sec_id, sec_flags, load_addr, raw_end, ram_end in parsed_sections:
            if not (sec_flags & mode_mask):
                continue
            for prev_id, prev_start, prev_raw_end in loaded:
                if not (ram_end <= prev_start or prev_raw_end <= load_addr):
                    raise ValueError(
                        f"{payload.name} section {sec_id} overlaps section {prev_id}"
                    )
            loaded.append((sec_id, load_addr, raw_end))
    if core_bounds is None or not core_bounds[0] <= entry < core_bounds[1]:
        raise ValueError(f"{payload.name} has an invalid BridgeZX entry point")
    return companion


def validate_transfer_plan(
    paths: Sequence[Path],
    name_map: dict[str, str],
    target: str | None = None,
    expected_capabilities: Collection[str] = (),
) -> None:
    """Keep reserved BRZX autoupdate solo (exact leaf BRZX, no '/')."""
    updates = [path for path in paths if is_brzx_autoupdate_name(name_map[str(path)])]
    if not updates:
        return
    if len(paths) != 1 or len(updates) != 1:
        raise ValueError("BRZX autoupdate must be sent alone")
    validate_server_payload(
        updates[0], target=target, expected_capabilities=expected_capabilities
    )


_LARGE_FILE_MESSAGE = "Update the Spectrum server to transfer files larger than 2 MiB"
_MANIFEST_REJECTED_MESSAGE = "Server rejected the transfer setup; update the server and retry"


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
    require_long_names: bool = False,
    require_large_files: bool = False,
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
        flow_controlled = bool(C.FLOW_CONTROL_CAPABILITIES.intersection(capabilities or ()))
        flow_ack_s = _ms_to_s(min(wait_ack_timeout_ms, C.FLOW_ACK_TIMEOUT_MS))
        flow_block_bytes = (
            C.LEGACY_FLOW_1K_BLOCK_BYTES
            if "q3f1k" in (capabilities or ())
            else C.LEGACY_FLOW_BLOCK_BYTES
        )
        # Both files of an update keep the small blocks: they must always get through.
        allow_large_blocks = (
            "q3f1k" in (capabilities or ())
            and not is_update
            and batch.remote_names[0] not in STAGED_LOADER.values()
        )
        if allow_large_blocks and C.FLOW_16K_CAPABILITY in capabilities:
            file_block_bytes, file_block_marker = C.FLOW_16K_BLOCK_BYTES, b"FC"
        elif allow_large_blocks and C.FLOW_2K_CAPABILITY in capabilities:
            file_block_bytes, file_block_marker = C.FLOW_2K_BLOCK_BYTES, b"FB"
        else:
            file_block_bytes, file_block_marker = flow_block_bytes, None
        if _cancelled():
            raise InterruptedError("Transfer cancelled")

        if not is_update and not C.QUEUE_CAPABILITIES.intersection(capabilities or ()):
            raise _HandshakeMismatch(
                "Server does not advertise BRXQ v3; install the matching server payload"
            )
        if require_large_files and "u32" not in capabilities:
            raise _HandshakeMismatch(_LARGE_FILE_MESSAGE)
        classic_z1 = handshake_target == "classic" and "z1" in (capabilities or ())
        if require_long_names and C.LONG_NAMES_CAPABILITY not in (capabilities or ()):
            # The connected receiver must still accept the planned long names.
            raise _HandshakeMismatch("Server no longer stores long names; probe it again")

        timed = not is_update and handshake_target == "classic" and "rx1" in capabilities
        if timed and batch.ordinal == 1:
            progress_state.rx_ticks = 0
            progress_state.rx_display = "--"
        elif not timed:
            progress_state.rx_ticks = progress_state.rx_display = None
        setup_reply = "ok"
        pending_reply = bytearray()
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
            if flow_controlled:
                _send_all(
                    sock,
                    manifest_header,
                    stall_timeout_s=stall_s,
                    cancel=cancel,
                    pending_reply=pending_reply,
                )
                _send_flow_controlled_payload(
                    sock,
                    batch.manifest_body,
                    expected_size=len(batch.manifest_body),
                    stall_timeout_s=stall_s,
                    ack_timeout_s=flow_ack_s,
                    block_bytes=flow_block_bytes,
                    wait_for_credit="q3f1k" in (capabilities or ()),
                    cancel=cancel,
                    pending_reply=pending_reply,
                )
            else:
                _send_all(
                    sock,
                    manifest_header + batch.manifest_body,
                    stall_timeout_s=stall_s,
                    cancel=cancel,
                    pending_reply=pending_reply,
                )
            setup_reply = _recv_reply(
                sock, ack_s, cancel=cancel, pending_reply=pending_reply
            )
        if setup_reply == "cancelled":
            raise InterruptedError("Transfer cancelled on Spectrum")
        if setup_reply == "er":
            return _BatchOutcome(
                False,
                _MANIFEST_REJECTED_MESSAGE,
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
            packed_source = None
            try:
                snapshot = batch.snapshots.get(local_index)
                if snapshot is not None:
                    snapshot_path, crc, saves_half = snapshot
                    if saves_half and classic_z1 and "z2" in capabilities:
                        packed_source = _snapshot_groups(snapshot_path, expected_size, cancel)
                    plen = expected_size
                    header = lain_data_header(
                        plen, crc, index=local_index, total=batch_file_total,
                        name=leaf_of(spectrum_name), classic_z1=classic_z1,
                    )
                else:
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
                        name=leaf_of(spectrum_name), classic_z1=classic_z1,
                    )
            if payload_snapshot and not is_update and "z1" in (capabilities or ()):
                blocks = compressed_blocks(payload_snapshot[0], grouped="z2" in capabilities, cancel=cancel)
                if blocks:
                    packed_source = nullcontext(blocks)
            if packed_source is not None:
                header = compressed_file_header(header)
            if timed:
                header = header[:10] + b"R" + header[11:]  # FN/FL -> RN/RL
            if file_block_marker is not None:
                header = header[:10] + file_block_marker + header[12:]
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
            _send_all(
                sock,
                header,
                stall_timeout_s=stall_s,
                cancel=cancel,
                pending_reply=pending_reply,
            )
            _fault_pace("header", len(header))
            file_payload_start = progress_state.bytes_sent
            file_wire_start = progress_state.wire_bytes_sent
            prior_ticks = progress_state.rx_ticks

            def record_ticks(ticks: int) -> None:
                if prior_ticks is None:
                    return
                # Credits are cumulative within this file, never deltas.
                progress_state.rx_ticks = prior_ticks + ticks
                wire = progress_state.wire_bytes_sent - file_wire_start
                if ticks >= 5 and wire:
                    progress_state.speed_kbs = _rx_rate(wire, ticks)
                    progress_state.rx_display = _rx_display(wire, ticks, average=False)

            awaiting_reply = False

            def report_payload(
                notify=report,
                _name=spectrum_name,
                _idx=global_index,
            ) -> None:
                elapsed = max(0.001, time.monotonic() - progress_state.started_at)
                speed = progress_state.speed_kbs
                percent = (
                    int(progress_state.bytes_sent * 100 / total_payload)
                    if total_payload
                    else 100
                )
                remain = max(0, total_payload - progress_state.bytes_sent)
                rate = progress_state.bytes_sent / elapsed
                eta = remain / rate if rate > 0 else -1.0
                speed_text = progress_state.rx_display or (
                    "--" if speed < 0 else
                    "<0.1" if 0.0 < speed < 0.1 else f"{speed:.1f}"
                )
                notify(
                    f"[{percent:3d}%] {_idx}/{total_files} {_name}  "
                    f"{progress_state.bytes_sent}/{total_payload} B  "
                    f"{speed_text} KB/s",
                    phase="file",
                    percent=percent,
                    file_index=_idx,
                    file_name=_name,
                    file_status="sending",
                    speed_kbs=speed,
                    eta_s=eta,
                )

            def on_payload(count: int, wire_count: int | None = None) -> None:
                nonlocal awaiting_reply
                progress_state.bytes_sent += count
                progress_state.wire_bytes_sent += count if wire_count is None else wire_count
                if progress_state.bytes_sent - file_payload_start >= plen:
                    awaiting_reply = True
                progress_state.estimate_payload()
                report_payload()

            try:
                if packed_source is not None:
                    with packed_source as groups:
                        for block in groups:
                            credit = _recv_reply(
                                sock, ack_s, cancel=cancel, pending_reply=pending_reply,
                                on_ticks=record_ticks if timed else None,
                            )
                            if credit == "cancelled":
                                raise InterruptedError("Transfer cancelled on Spectrum")
                            if credit != "ok":
                                raise ConnectionError(f"Compression credit unavailable ({credit})")
                            progress_state.confirm_payload()
                            _send_all(
                                sock,
                                block,
                                stall_timeout_s=stall_s,
                                cancel=cancel,
                                pending_reply=pending_reply,
                            )
                            on_payload(int.from_bytes(block[2:4], 'little'), len(block))
                            _fault_pace("payload", len(block))
                elif flow_controlled:
                    _send_flow_controlled_payload(
                        sock,
                        snapshot_path if snapshot is not None else payload_snapshot[0],
                        expected_size=plen,
                        stall_timeout_s=stall_s,
                        ack_timeout_s=flow_ack_s,
                        block_bytes=file_block_bytes,
                        wait_for_credit="q3f1k" in (capabilities or ()),
                        on_chunk=on_payload,
                        on_ack=progress_state.confirm_payload,
                        cancel=cancel,
                        pending_reply=pending_reply,
                    )
                else:
                    _send_file_payload(
                        sock,
                        snapshot_path if snapshot is not None else path,
                        expected_size=plen,
                        stall_timeout_s=stall_s,
                        on_chunk=on_payload,
                        cancel=cancel,
                        payload=payload_snapshot[0] if payload_snapshot else None,
                        pending_reply=pending_reply,
                    )
                awaiting_reply = True
                reply = _recv_reply(
                    sock, flow_ack_s if flow_controlled else ack_s,
                    cancel=cancel, pending_reply=pending_reply,
                    on_ticks=record_ticks if timed else None,
                )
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

            if reply in {"ok", "er"}:
                progress_state.confirm_payload()
                report_payload(report_outcome)

            if reply == "ok":
                awaiting_reply = False
                if is_update:
                    files_ok += 1
                    try:
                        report(
                            "Payload accepted. Waiting for server restart...",
                            phase="handshaking",
                            file_index=global_index,
                            file_name=spectrum_name,
                            file_status="sending",
                            percent=100,
                        )
                    except InterruptedError:
                        return unknown_result(
                            spectrum_name,
                            "Payload accepted. Server reachability after delivery "
                            "unconfirmed (the new server could not be verified)",
                        )
                    if active_sock is not None:
                        active_sock.clear()
                    try:
                        sock.close()
                    except OSError:
                        pass
                    sock = None
                    try:
                        ready = wait_until_ready(
                            ip,
                            port=port,
                            initial_delay_ms=C.UPDATE_RESTART_GRACE_MS,
                            cancel=cancel,
                            required_capabilities=expected_capabilities,
                        )
                    except InterruptedError:
                        return unknown_result(
                            spectrum_name,
                            "Payload accepted. Server reachability after delivery "
                            "unconfirmed (verification cancelled)",
                        )
                    except KeyboardInterrupt:
                        raise KeyboardInterrupt(
                            "Payload accepted. Verification interrupted"
                        ) from None
                    if ready.status is not ProbeStatus.READY:
                        if ready.target:
                            return unknown_result(
                                spectrum_name,
                                "Payload accepted. The server replied without the required capabilities.",
                            )
                        return unknown_result(
                            spectrum_name,
                            "Payload accepted. Server reachability after delivery "
                            "unconfirmed (the new server could not be verified)",
                        )
                    if expected_target is not None and ready.target != expected_target:
                        return unknown_result(
                            spectrum_name,
                            "Payload accepted. Server target after restart is unconfirmed",
                        )
                    if expected_version is not None and not _same_server_version(
                        ready.version, expected_version
                    ):
                        return unknown_result(
                            spectrum_name,
                            "Payload accepted. Server version after restart is unconfirmed",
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
    long_names: bool = False,
) -> TransferResult:
    """Send one logical queue through transparent contiguous wire sessions.

    ``long_names`` reports the caller's probe; without ``target`` the probe
    made here decides whether Classic stores long names.
    """
    # One clock includes planning, any in-engine probe and every file reply.
    state = _TransferProgress(time.monotonic())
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
        large_files = any(size > C.LEGACY_MAX_FILE_BYTES for size in sizes)
    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        return TransferResult(
            False,
            str(exc),
            queue_invalid=True,
        )

    can_try_z2 = True
    if target is None:
        identity = probe(ip, port=port, cancel=cancel)
        if identity.status is not ProbeStatus.READY:
            return TransferResult(False, identity.message)
        if identity.target not in {"classic", "next"}:
            return TransferResult(False, "Server target is unknown")
        if large_files and "u32" not in identity.capabilities:
            return TransferResult(False, _LARGE_FILE_MESSAGE)
        target = identity.target
        can_try_z2 = {"z1", "z2"} <= identity.capabilities
        long_names = C.LONG_NAMES_CAPABILITY in identity.capabilities
    if expected_target is not None and target != expected_target:
        return TransferResult(
            False,
            f"Server target mismatch: expected {expected_target}, got {target}",
        )

    try:
        # Materialize and validate target-specific paths exactly once. All
        # batches reference these immutable names, preserving logical queue
        # order and collisions.
        long_names = long_names and target == "classic"
        manifest_names = materialize_remote_paths(
            requested_names, target, long_names=long_names
        )
        # Autoupdate reservation is based on the user-requested spelling.  A
        # Classic materialization may uppercase a normal ``brzx`` data leaf;
        # that must not turn ordinary queue data into control traffic.
        logical_name_map = {
            str(path): remote
            for path, remote in zip(file_paths, requested_names)
        }
        validate_transfer_plan(
            file_paths, logical_name_map, target, expected_capabilities
        )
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
            speed_kbs = state.speed_kbs
        if eta_s is None:
            remaining = max(0, total_payload - state.bytes_sent)
            rate = state.bytes_sent / elapsed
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
                    rx_display=state.rx_display,
                    eta_s=eta_s,
                )
            )

    def report_outcome(msg: str, **kw) -> None:
        """Do not let a simultaneous cancel overwrite a classified outcome."""
        try:
            emit(msg, **kw)
        except InterruptedError:
            pass

    files_sent = 0
    files_failed = 0
    # Snapshot all large files before opening any transfer session: CRC scans
    # must not leave the receiver or an inter-manifest lease waiting on disk.
    with ExitStack() as snapshots_context:
        try:
            temporary = (
                snapshots_context.enter_context(tempfile.TemporaryDirectory(prefix="bridgezx-send-"))
                if large_files else None
            )
            for batch in batches:
                for local_index, (path, size) in enumerate(zip(batch.paths, batch.sizes), 1):
                    if size <= C.LEGACY_MAX_FILE_BYTES:
                        continue
                    snapshot_path = Path(temporary) / str(batch.start_index + local_index)
                    crc = 0xFFFF
                    prepared = 0
                    with snapshot_path.open("wb") as stream:
                        for block in file_blocks(path, 65536, size, cancel):
                            stream.write(block)
                            crc = crc16_ccitt_update(crc, block)
                            prepared += len(block)
                            state.bytes_prepared += len(block)
                            emit(
                                f"Preparing {path.name}", phase="planning",
                                file_index=batch.start_index + local_index,
                                file_name=batch.remote_names[local_index - 1],
                                file_status="pending", percent=prepared * 100 // size,
                            )
                    saves_half = (
                        can_try_z2 and target == "classic" and not is_update
                        and size < COMPRESSED_SIZE_FLAG
                        and _z2_saves_half(snapshot_path, size, cancel)
                    )
                    batch.snapshots[local_index] = snapshot_path, crc, saves_half
        except InterruptedError:
            raise
        except OSError as exc:
            return TransferResult(False, f"Cannot prepare transfer snapshot: {exc}", queue_invalid=True)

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
                    report=emit,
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
                    require_long_names=long_names and not is_update,
                    require_large_files=large_files,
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
                        f"{state.wire_bytes_sent} payload bytes submitted in {elapsed:.1f}s)"
                    )
                return TransferResult(
                    False,
                    message,
                    files_sent=files_sent,
                    files_failed=files_failed,
                    bytes_sent=state.bytes_sent,
                    elapsed_s=elapsed,
                    outcome_unknown=True,
                    wire_bytes_sent=state.wire_bytes_sent,
                )
            if not outcome.ok and not outcome.completed_with_errors:
                message = outcome.message
                if files_sent or files_failed or state.bytes_sent:
                    message += (
                        f" ({files_sent} file(s) acknowledged, {files_failed} failed; "
                        f"{state.wire_bytes_sent} payload bytes submitted in {elapsed:.1f}s)"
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
                    wire_bytes_sent=state.wire_bytes_sent,
                )

    elapsed = time.monotonic() - state.started_at
    summary = ""
    if state.rx_ticks is not None:
        state.speed_kbs = _rx_rate(state.wire_bytes_sent, state.rx_ticks)
        state.rx_display = _rx_display(state.wire_bytes_sent, state.rx_ticks, average=True)
        summary = f" | AVG {state.rx_display} KB/s ({state.rx_ticks} rx_ticks)"
    else:
        state.speed_kbs = state.wire_bytes_sent / elapsed / 1024 if elapsed > 0 else -1.0
    if files_failed:
        if is_update:
            message = (
                "Server rejected the payload update; the existing server is "
                "still running and available "
                f"({files_failed} failed, {files_sent} ok) "
                f"({state.wire_bytes_sent} bytes) in {elapsed:.1f}s"
            )
        else:
            message = (
                f"{total_files} file(s) processed "
                f"({files_failed} failed, {files_sent} ok) "
                f"({state.wire_bytes_sent} bytes) in {elapsed:.1f}s{summary}"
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
            wire_bytes_sent=state.wire_bytes_sent,
            rx_ticks=state.rx_ticks,
        )
    if is_update:
        message = (
            f"Update delivered ({state.wire_bytes_sent} bytes) in {elapsed:.1f}s; "
            "server reachable after restart"
        )
    else:
        message = (
            f"{total_files} file(s) sent ({state.wire_bytes_sent} bytes) in {elapsed:.1f}s{summary}"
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
        wire_bytes_sent=state.wire_bytes_sent,
        rx_ticks=state.rx_ticks,
    )


# The loader is an ordinary queue file; only the second transfer requests a restart.
STAGED_LOADER = {"classic": "BRZX.LDR", "next": "BRZXN.LDR"}


def send_server_update(
    ip: str,
    payload: Path,
    *,
    target: str,
    loader: Path | None = None,
    port: int = C.LAIN_PORT,
    progress: ProgressCb | None = None,
    cancel: Callable[[], bool] | None = None,
    active_sock: list | None = None,
    expected_version: str | None = None,
    expected_capabilities: Collection[str] = ("q3",),
    sender=send_queue,
) -> TransferResult:
    """Install validated local files, then check the restarted server again after settling."""
    if target not in STAGED_LOADER:
        raise ValueError(f"Unknown server target: {target}")
    companion = validate_server_payload(payload, target=target)
    receipt = None
    if loader is not None:
        size = loader.stat().st_size
        if companion is None:
            raise ValueError(
                "This payload cannot verify a loader. Use a matching new build or install both files on the SD card."
            )
        if not 0 < size <= (0x2000 if target == "classic" else 0xFFFF):
            raise ValueError(f"Invalid {target} loader size")
        boot = loader.read_bytes()
        if target == "next" and (
            len(boot) <= 0x2005
            or boot[12:14] != b"TM"
            or boot[0x2000:0x2004] != b"BRL2"
        ):
            raise ValueError(f"{loader.name} is not a Next loader")
        if (len(boot), crc16_ccitt_bytes(boot)) != companion:
            raise ValueError(
                f"{loader.name} does not match the payload's loader length and CRC"
            )
        receipt = "pair" + secrets.token_hex(4)
        expected_capabilities = frozenset(expected_capabilities) | {receipt}

    options = dict(
        port=port,
        progress=progress,
        cancel=cancel,
        active_sock=active_sock,
        target=target,
        expected_target=target,
    )
    staged_loader_name = STAGED_LOADER[target] if loader is not None else None
    if loader is not None:
        if progress:
            progress(f"Sending loader as {staged_loader_name}...")
        stage = sender(ip, [loader], remote_names=[staged_loader_name], **options)
        if not stage.ok:
            # Even an uncertain .LDR receipt cannot have activated the payload.
            return TransferResult(
                False, f"Loader staging unconfirmed; payload not sent: {stage.message}"
            )
    if cancel and cancel():
        raise InterruptedError("Update cancelled before sending the payload")
    if progress:
        progress("Sending server payload as BRZX...")
    with ExitStack() as stack:
        if receipt:
            # Stamp only the transfer copy. The published file stays reproducible.
            image = bytearray(payload.read_bytes())
            image[_TICKET_OFFSET : _TICKET_OFFSET + 8] = receipt[4:].encode("ascii")
            payload = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "BRZX"
            payload.write_bytes(image)
        result = sender(
            ip,
            [payload],
            remote_names=["BRZX"],
            expected_version=expected_version,
            expected_capabilities=expected_capabilities,
            **options,
        )
    if not result.ok:
        if staged_loader_name is not None:
            note = (
                "loader installation unconfirmed"
                if result.outcome_unknown
                else f"staged loader {staged_loader_name} remains on the SD card"
            )
            return replace(
                result, message=f"{result.message} ({note})", loader_receipt=receipt
            )
        return result
    try:
        settled = wait_until_ready(
            ip,
            port=port,
            attempts=C.UPDATE_SETTLE_ATTEMPTS,
            retry_ms=C.UPDATE_SETTLE_RETRY_MS,
            initial_delay_ms=int(C.UPDATE_SETTLE_S * 1000),
            cancel=cancel,
            required_capabilities=expected_capabilities,
        )
    except InterruptedError:
        return TransferResult(
            False,
            "Update delivered; final verification cancelled",
            outcome_unknown=True,
            loader_receipt=receipt,
        )
    except KeyboardInterrupt:
        raise KeyboardInterrupt("Payload accepted. Verification interrupted") from None
    if receipt and settled.target == target and receipt not in settled.capabilities:
        return TransferResult(
            False,
            "Server responded without confirming this loader installation. Retry the pair.",
            outcome_unknown=True,
            loader_receipt=receipt,
        )
    if (
        settled.status is not ProbeStatus.READY
        or settled.target != target
        or (
            expected_version is not None
            and not _same_server_version(settled.version, expected_version)
        )
    ):
        return TransferResult(
            False,
            f"Update delivered; stable restart of the expected server unconfirmed ({settled.message})",
            outcome_unknown=True,
            loader_receipt=receipt,
        )
    if progress:
        progress(f"Final check passed: server {settled.version} ready")
    return result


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
