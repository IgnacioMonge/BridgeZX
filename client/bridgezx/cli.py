"""Command-line interface for BridgeZX on Mac/Linux."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional, Sequence, Tuple

from . import __version__
from . import constants as C
from .config import load_config, remember_ip
from .transfer import (
    ProbeStatus,
    default_progress_printer,
    finish_progress_line,
    probe,
    send_queue,
    validate_ip,
    validate_server_payload,
)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bridgezx",
        description="BridgeZX CLI — send files to ZX Spectrum via LAIN v2 (WiFi/ESP).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument(
        "--port",
        type=int,
        default=C.LAIN_PORT,
        help=f"LAIN TCP port (default {C.LAIN_PORT})",
    )

    sub = p.add_subparsers(
        dest="cmd", required=True, metavar="{probe,send,update,history,gui}"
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
    progress = None if quiet else default_progress_printer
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
        if not quiet:
            finish_progress_line()
        print(str(exc) or "Transfer cancelled", file=sys.stderr)
        return 130
    except KeyboardInterrupt as exc:
        if not quiet:
            finish_progress_line()
        if str(exc):
            print(f"uncertain: {exc}", file=sys.stderr)
        else:
            print("interrupted: transfer cancelled", file=sys.stderr)
        return 130
    if not quiet:
        finish_progress_line()
    if result.ok:
        print(result.message)
        remember_ip(ip)
        return 0
    if result.outcome_unknown:
        print(f"uncertain: {result.message}", file=sys.stderr)
        return 1
    print(f"error: {result.message}", file=sys.stderr)
    return 1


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



def cmd_update(
    ip: Optional[str], image: Optional[str], port: int, *, target: str = "classic"
) -> int:
    """Send server payload as LAIN name BRZX (triggers Spectrum autoupdate)."""
    from pathlib import Path
    import tempfile
    import shutil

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
        image = str(Path(__file__).resolve().parents[2] / default_images[target])
    src = Path(image).expanduser().resolve()
    if not src.is_file():
        print(f"error: image not found: {src}", file=sys.stderr)
        return 2
    try:
        validate_server_payload(src)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    expected_signature = {"classic": b"BRX1", "next": b"BRN1"}[target]
    try:
        with src.open("rb") as stream:
            signature = stream.read(7)[3:7]
    except OSError as exc:
        print(f"error: cannot read image: {exc}", file=sys.stderr)
        return 2
    # ``validate_server_payload`` owns general image validation.  Only a
    # recognized BridgeZX signature needs the target-specific mismatch check;
    # this keeps callers that provide a custom validator compatible.
    if signature in {b"BRX1", b"BRN1"} and signature != expected_signature:
        print(
            f"error: {src.name} is a {signature.decode('ascii', 'replace')} image; "
            f"--target {target} requires {expected_signature.decode('ascii')}",
            file=sys.stderr,
        )
        return 2
    # Copy to temp named BRZX so the reserved server autoupdate name matches.
    tmpdir = Path(tempfile.mkdtemp(prefix="bridgezx-upd-"))
    dest = tmpdir / "BRZX"
    try:
        shutil.copy2(src, dest)
        print(f"Autoupdate: {src.name} ({src.stat().st_size} bytes) -> {ip} as BRZX")
        return cmd_send(
            ip,
            [str(dest)],
            port,
            quiet=False,
            target=target,
            expected_target=target,
        )
    finally:
        try:
            dest.unlink(missing_ok=True)
            tmpdir.rmdir()
        except OSError:
            pass


def main(argv: Optional[List[str]] = None) -> int:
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
        )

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
