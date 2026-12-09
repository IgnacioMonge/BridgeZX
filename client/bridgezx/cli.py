"""Command-line interface for BridgeZX on Mac/Linux."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from . import __version__
from . import constants as C
from .config import load_config, remember_ip
from .transfer import (
    ProbeStatus,
    TransferResult,
    default_progress_printer,
    finish_progress_line,
    listen_for_files,
    probe,
    send_queue,
    send_server_update,
    validate_ip,
    validate_port,
)
from .transport import local_ipv4_addresses


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bridgezx",
        description="BridgeZX CLI -- send and receive ZX Spectrum files via WiFi/ESP.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument(
        "--port",
        type=int,
        default=C.LAIN_PORT,
        help=f"LAIN TCP port (default {C.LAIN_PORT})",
    )

    sub = p.add_subparsers(
        dest="cmd", required=True, metavar="{probe,send,listen,update,history,gui}"
    )

    sp = sub.add_parser("probe", help="Check if BridgeZX server is Ready")
    sp.add_argument("ip", nargs="?", default=None, help="Spectrum / ESP IP (default: last used)")

    ss = sub.add_parser("send", help="Send one or more files (or directories)")
    ss.add_argument(
        "targets",
        nargs="+",
        help="Optional IP as first arg, then files/dirs. Or only files if IP is in history / --ip",
    )
    ss.add_argument(
        "--ip",
        dest="ip_opt",
        default=None,
        help="Spectrum / ESP IP (overrides first positional if both given)",
    )
    ss.add_argument(
        "--destination",
        default=None,
        metavar="REMOTE_PATH",
        help=(
            "Prefix every remote path relative to the directory where "
            ".brzx/.brzxn is running"
        ),
    )
    ss.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Less progress output",
    )
    sl = sub.add_parser("listen", help="Receive files from a ZX Spectrum")
    sl.add_argument(
        "--out",
        default=None,
        metavar="DIR",
        help="Destination directory, created if missing (default: ~/Downloads/BridgeZX)",
    )
    sl.add_argument(
        "--bind",
        default="0.0.0.0",
        metavar="HOST",
        help="Listen address (default: all IPv4 interfaces)",
    )
    sl.add_argument(
        "--port",
        type=int,
        default=argparse.SUPPRESS,
        help=f"LAIN TCP port (default {C.LAIN_PORT})",
    )
    sl.add_argument("--once", action="store_true", help="Stop after one connection")
    su = sub.add_parser("update", help="Update server payload")
    su.add_argument("ip", nargs="?", default=None, help="Spectrum IP")
    su.add_argument(
        "image",
        nargs="?",
        default=None,
        help=(
            "Path to the payload image (default: server/build/brzx.bin; "
            "--target next uses server/build/next/brzxn.bin)"
        ),
    )
    su.add_argument(
        "--target",
        choices=("classic", "next"),
        default="classic",
        help=(
            "Payload target (default: classic); selects the default image "
            "path when IMAGE is omitted"
        ),
    )
    su.add_argument(
        "--loader",
        default=None,
        help=(
            "Loader to install with the payload (default with the default "
            "IMAGE: the loader built beside it)"
        ),
    )
    su.add_argument(
        "--payload-only",
        action="store_true",
        help="Do not send the loader",
    )
    sub.add_parser("history", help="Show recent IPs")
    sub.add_parser("gui", help="Open multiplatform desktop UI (macOS/Windows/Linux)")
    return p


def _ip_from_history() -> str:
    cfg = load_config()
    last = str(cfg.get("last_ip") or "").strip()
    if last:
        return last
    hist = cfg.get("ip_history") or []
    if hist:
        return str(hist[0]).strip()
    msg = (
        "No IP given and no history."
        + chr(10)
        + "  bridgezx probe <ip>"
        + chr(10)
        + "  bridgezx send <ip> file.tap"
        + chr(10)
        + "  bridgezx send --ip <ip> file.tap"
    )
    raise SystemExit(msg)


def _split_send_args(
    targets: Sequence[str], ip_opt: Optional[str]
) -> Tuple[str, List[str]]:
    if ip_opt:
        return ip_opt.strip(), list(targets)

    if not targets:
        raise SystemExit("No files specified")

    first = targets[0]
    if validate_ip(first):
        rest = list(targets[1:])
        if not rest:
            raise SystemExit("No files specified after IP")
        return first.strip(), rest

    # first token is a path — need history IP
    return _ip_from_history(), list(targets)


def cmd_probe(ip: Optional[str], port: int) -> int:
    if not ip:
        ip = _ip_from_history()
    try:
        result = probe(ip, port=port)
    except KeyboardInterrupt:
        print("interrupted: probe cancelled", file=sys.stderr)
        return 130
    print(f"{result.status.value}: {result.message}")
    if result.status is ProbeStatus.READY:
        remember_ip(ip)
        return 0
    if result.status is ProbeStatus.INVALID_IP:
        return 2
    return 1


class _ProgressPrinter:
    """Track inline TTY progress lines and suppress duplicate final summaries."""

    def __init__(self, *, quiet: bool = False) -> None:
        self.quiet = quiet
        self.active = False
        self.printed: set[str] = set()

    def end(self) -> None:
        if self.active:
            finish_progress_line()
            self.active = False

    def __call__(self, message: str) -> None:
        if self.quiet:
            return
        if not message.startswith("["):
            self.end()
            self.printed.add(message)
        default_progress_printer(message)
        self.active = message.startswith("[")


def cmd_send(
    ip: str,
    paths: List[str],
    port: int,
    quiet: bool,
    *,
    destination: str | None = None,
    target: str | None = None,
    expected_target: str | None = None,
) -> int:
    tracker = _ProgressPrinter(quiet=quiet)
    progress = None if quiet else tracker
    try:
        result = send_queue(
            ip,
            paths,
            port=port,
            progress=progress,
            destination=destination,
            target=target,
            expected_target=expected_target,
        )
    except InterruptedError as exc:
        tracker.end()
        print(str(exc) or "Transfer cancelled", file=sys.stderr)
        return 130
    except KeyboardInterrupt as exc:
        tracker.end()
        if str(exc):
            print(f"uncertain: {exc}", file=sys.stderr)
        else:
            print("interrupted: transfer cancelled", file=sys.stderr)
        return 130
    return _send_result(ip, result, quiet, progress=tracker)


def _send_result(
    ip: str,
    result: TransferResult,
    quiet: bool,
    *,
    progress: _ProgressPrinter | None = None,
) -> int:
    if not quiet:
        if progress is not None:
            progress.end()
        else:
            finish_progress_line()
    if result.ok:
        if progress is None or result.message not in progress.printed:
            print(result.message)
        remember_ip(ip)
        return 0
    if result.outcome_unknown:
        print(f"uncertain: {result.message}", file=sys.stderr)
        return 1
    print(f"error: {result.message}", file=sys.stderr)
    return 1


def cmd_listen(output_dir: str | None, bind: str, port: int, once: bool) -> int:
    if not validate_port(port):
        print("error: invalid TCP port", file=sys.stderr)
        return 2
    destination = Path(output_dir).expanduser() if output_dir else Path.home() / "Downloads" / "BridgeZX"
    try:
        destination.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot create {destination}: {exc}", file=sys.stderr)
        return 2
    output_dir = str(destination)

    tracker = _ProgressPrinter()

    def ready(host: str, actual_port: int) -> None:
        default_progress_printer(
            f"Listening on {host}:{actual_port} -> {Path(output_dir).resolve()}"
        )
        default_progress_printer("Ctrl-C stops the listener. Verified files replace existing copies.")
        addresses = (
            local_ipv4_addresses(str(load_config().get("last_ip") or ""))
            if host in {"0.0.0.0", "::", ""} else [host]
        )
        if addresses:
            default_progress_printer(
                "This computer: " + ", ".join(f"{address}:{actual_port}" for address in addresses)
            )
        else:
            default_progress_printer(
                "Could not determine this computer's LAN IP; use it on the ZX "
                "(not the ESP IP or 0.0.0.0):"
            )
        example = addresses[0] if addresses else "<HOST-IP>"
        default_progress_printer(f'  Classic: .brzx -send {example} {actual_port} "FILE.TAP"')
        default_progress_printer(f'  Next:    .brzxn -send {example} {actual_port} "File name.tap"')
        default_progress_printer(f"  Save this computer: .brzx -send -to {example} {actual_port} "
                                 f"(Next: .brzxn -send -to {example} {actual_port})")
        default_progress_printer('  With the saved host: -send "*.tap" here, -send "**/*.tap" including subfolders.')
        default_progress_printer("Waiting for ZX...")

    def report(result) -> None:
        tracker.end()
        if result.ok:
            print(result.message, flush=True)
        elif result.outcome_unknown:
            print(f"uncertain: {result.message}", file=sys.stderr)
        else:
            print(f"error: {result.message}", file=sys.stderr)
        if not once:
            default_progress_printer("Waiting for ZX...")

    try:
        result = listen_for_files(
            output_dir,
            bind=bind,
            port=port,
            once=once,
            on_result=report,
            on_ready=ready,
            progress=tracker,
        )
    except KeyboardInterrupt as exc:
        tracker.end()
        message = f"uncertain: {exc}" if str(exc) else "interrupted: listener stopped"
        print(message, file=sys.stderr)
        return 130
    except (OSError, ValueError) as exc:
        tracker.end()
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0 if result is None or result.ok else 1


def cmd_gui() -> int:
    """Launch the multiplatform desktop UI."""
    try:
        from .gui.app import main
    except ModuleNotFoundError as exc:
        if exc.name != "PySide6" and not (exc.name or "").startswith("PySide6."):
            raise
        print("error: PySide6 is required for the GUI; install the gui extra", file=sys.stderr)
        return 2
    main()
    return 0


def cmd_history() -> int:
    cfg = load_config()
    hist = cfg.get("ip_history") or []
    if not hist:
        print("(empty)")
        return 0
    last = cfg.get("last_ip") or ""
    for entry in hist:
        mark = " *" if entry == last else ""
        print(f"{entry}{mark}")
    return 0



def _snapshot_update_file(source: str, dest: Path, limit: int) -> None:
    path = Path(source).expanduser()
    if not path.is_file():
        raise ValueError(f"Update file not found: {path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{path.name} exceeds {limit} bytes")
    dest.write_bytes(data)


def cmd_update(
    ip: Optional[str],
    image: Optional[str],
    port: int,
    *,
    target: str = "classic",
    loader: Optional[str] = None,
    payload_only: bool = False,
) -> int:
    """Install the loader and payload pair; the server restarts by itself.

    The loader goes first as a staged file, then the payload as LAIN name BRZX
    (the Spectrum autoupdate). An explicit IMAGE alone updates only the payload.
    """
    if not ip:
        ip = _ip_from_history()
    default_images = {
        "classic": Path("server") / "build" / "brzx.bin",
        "next": Path("server") / "build" / "next" / "brzxn.bin",
    }
    if target not in default_images:
        print(f"error: unsupported target: {target}", file=sys.stderr)
        return 2
    if image is None:
        default = Path(__file__).resolve().parents[2] / default_images[target]
        image = str(default)
        if loader is None and not payload_only:
            loader = str(default.with_suffix(""))
    if payload_only:
        loader = None
    tracker = _ProgressPrinter()
    try:
        # Keep a snapshot of both local files throughout the two transfers.
        with tempfile.TemporaryDirectory(prefix="bridgezx-upd-") as directory:
            payload = Path(directory) / "BRZX"
            _snapshot_update_file(
                image, payload, max(C.BRZX_PAYLOAD_MAX_BYTES, C.BRZXN_PAYLOAD_MAX_BYTES)
            )
            staged = None
            if loader is not None:
                staged = Path(directory) / "loader"
                _snapshot_update_file(loader, staged, C.MAX_SINGLE_FILE_BYTES)
            result = send_server_update(
                ip,
                payload,
                loader=staged,
                target=target,
                port=port,
                progress=tracker,
                sender=send_queue,
            )
    except (InterruptedError, KeyboardInterrupt) as exc:
        tracker.end()
        print(str(exc) or "Update interrupted", file=sys.stderr)
        return 130
    except (OSError, ValueError) as exc:
        tracker.end()
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return _send_result(ip, result, quiet=False, progress=tracker)


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="replace")
            except (OSError, ValueError):
                pass
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.cmd == "history":
        return cmd_history()

    if args.cmd == "gui":
        return cmd_gui()

    if args.cmd == "update":
        return cmd_update(
            getattr(args, "ip", None),
            getattr(args, "image", None),
            args.port,
            target=args.target,
            loader=args.loader,
            payload_only=args.payload_only,
        )

    if args.cmd == "listen":
        return cmd_listen(args.out, args.bind, args.port, args.once)

    if args.cmd == "probe":
        return cmd_probe(args.ip, args.port)

    if args.cmd == "send":
        ip, paths = _split_send_args(args.targets, args.ip_opt)
        return cmd_send(
            ip,
            paths,
            args.port,
            args.quiet,
            destination=args.destination,
        )

    parser.error(f"Unknown command {args.cmd}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
