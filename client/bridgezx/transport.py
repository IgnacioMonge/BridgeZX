"""TCP session helpers: connect, abort, shutdown, and socket options."""

from __future__ import annotations

import errno
import ipaddress
import selectors
import socket
import struct
import sys
import time
from typing import Callable, Optional

from . import constants as C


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


def local_ipv4_addresses(peer_ip: str | None = None) -> list[str]:
    """Usable IPv4 addresses of this computer, preferring the route to the ZX.

    A UDP connect only performs the routing lookup; no datagram is sent. When
    no route is known, fall back to the host's own non-loopback addresses.
    """
    targets: list[str] = []
    if peer_ip:
        candidate = peer_ip.strip()
        try:
            normalized = str(ipaddress.IPv4Address(candidate))
        except ValueError:
            normalized = ""
        if _usable_ipv4(normalized):
            targets.append(normalized)
    if "192.0.2.1" not in targets:
        targets.append("192.0.2.1")  # TEST-NET-1: resolves the default route only

    addresses: list[str] = []
    for target in targets:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect((target, C.LAIN_PORT))
                address = route.getsockname()[0]
            if _usable_ipv4(address) and address not in addresses:
                addresses.append(address)
                break
        except OSError:
            pass
    try:
        entries = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return addresses
    for address in sorted({entry[4][0] for entry in entries if _usable_ipv4(entry[4][0])}):
        if address not in addresses:
            addresses.append(address)
    return addresses


def _usable_ipv4(address: str) -> bool:
    return bool(address) and address != "0.0.0.0" and not address.startswith("127.")


def _listen(bind: str, port: int) -> socket.socket:
    """Open one blocking TCP listener for the PC receive path."""
    last_error: OSError | None = None
    candidates = list(
        socket.getaddrinfo(
            bind or None,
            port,
            type=socket.SOCK_STREAM,
            flags=socket.AI_PASSIVE,
        )
    )
    if bind == "" and not any(entry[0] == socket.AF_INET for entry in candidates):
        try:
            ipv4_entries = [
                entry
                for entry in socket.getaddrinfo(
                    "0.0.0.0",
                    port,
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    0,
                    socket.AI_PASSIVE,
                )
                if entry[0] == socket.AF_INET
            ]
        except OSError:
            ipv4_entries = []
        if not ipv4_entries:
            ipv4_entries = [
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("0.0.0.0", port))
            ]
        candidates.extend(ipv4_entries)
    for family, socktype, proto, _canonname, address in candidates:
        listener: socket.socket | None = None
        bound = False
        try:
            listener = socket.socket(family, socktype, proto)
            # Windows SO_REUSEADDR lets a second receiver share the port and
            # take the ZX connections silently; like socket.create_server,
            # set it only where it just permits a restart.
            if sys.platform != "win32":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            else:
                try:
                    listener.setsockopt(
                        socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1
                    )
                except (AttributeError, OSError):
                    pass
            if family == socket.AF_INET6 and bind in {"", "::"}:
                try:
                    listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                except (AttributeError, OSError) as exc:
                    if bind == "":
                        last_error = (
                            exc if isinstance(exc, OSError) else OSError(str(exc))
                        )
                        continue
            listener.bind(address)
            listener.listen()
            bound = True
            return listener
        except OSError as exc:
            last_error = exc
            if exc.errno in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", None)):
                last_error = OSError(
                    exc.errno,
                    f"Port {port} is already used by another BridgeZX receiver",
                )
        finally:
            if not bound and listener is not None:
                try:
                    listener.close()
                except OSError:
                    pass
    if last_error is not None:
        raise last_error
    raise OSError("No usable listen address")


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
            with selectors.DefaultSelector() as selector:
                selector.register(sock, selectors.EVENT_WRITE)
                while result != 0:
                    if cancel and cancel():
                        raise InterruptedError("Transfer cancelled")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Connection timeout")
                    try:
                        events = selector.select(min(0.1, remaining))
                    except (OSError, ValueError) as exc:
                        if cancel and cancel():
                            raise InterruptedError("Transfer cancelled") from exc
                        raise
                    if events:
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
