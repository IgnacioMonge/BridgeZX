#!/usr/bin/env python3
"""Build and package the native BridgeZX Qt client.

This is the single build entry point for Windows, Linux, and macOS. It only
uses the Python standard library for orchestration; PySide6 and PyInstaller
are installed into the selected build virtual environment from the pinned
constraints file.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Sequence


class BuildError(RuntimeError):
    """A build prerequisite or platform contract is not satisfied."""


@dataclass(frozen=True)
class BuildTarget:
    """Native release target and its PyInstaller output layout."""

    key: str
    archive_suffix: str
    archive_extension: str
    macos: bool = False


WINDOWS = BuildTarget("windows-x64", "Windows-x64", ".zip")
LINUX = BuildTarget("linux-x86_64", "Linux-x86_64", ".tar.gz")
MACOS_ARM64 = BuildTarget("macos-arm64", "macOS-arm64", ".zip", macos=True)
MACOS_X86_64 = BuildTarget("macos-x86_64", "macOS-x86_64", ".zip", macos=True)

_MACHINES_X64 = {"amd64", "x86_64", "x64"}
_MACHINES_ARM64 = {"arm64", "aarch64"}

# PySide6 ships plugins/modules which are not used by this application. The
# list is deliberately scoped to the generated Windows bundle; it is the
# existing size reduction and must not become a general filesystem cleanup.
_UNUSED_WINDOWS_QT = (
    "_internal/PySide6/QtNetwork.pyd",
    "_internal/PySide6/Qt6Network.dll",
    "_internal/PySide6/Qt6OpenGL.dll",
    "_internal/PySide6/Qt6Pdf.dll",
    "_internal/PySide6/Qt6Qml.dll",
    "_internal/PySide6/Qt6QmlMeta.dll",
    "_internal/PySide6/Qt6QmlModels.dll",
    "_internal/PySide6/Qt6QmlWorkerScript.dll",
    "_internal/PySide6/Qt6Quick.dll",
    "_internal/PySide6/Qt6Svg.dll",
    "_internal/PySide6/Qt6VirtualKeyboard.dll",
    "_internal/PySide6/plugins/generic",
    "_internal/PySide6/plugins/iconengines",
    "_internal/PySide6/plugins/imageformats/qgif.dll",
    "_internal/PySide6/plugins/imageformats/qicns.dll",
    "_internal/PySide6/plugins/imageformats/qjpeg.dll",
    "_internal/PySide6/plugins/imageformats/qpdf.dll",
    "_internal/PySide6/plugins/imageformats/qsvg.dll",
    "_internal/PySide6/plugins/imageformats/qtga.dll",
    "_internal/PySide6/plugins/imageformats/qtiff.dll",
    "_internal/PySide6/plugins/imageformats/qwbmp.dll",
    "_internal/PySide6/plugins/imageformats/qwebp.dll",
    "_internal/PySide6/plugins/networkinformation",
    "_internal/PySide6/plugins/platforms/qdirect2d.dll",
    "_internal/PySide6/plugins/platforms/qminimal.dll",
    "_internal/PySide6/plugins/platforms/qoffscreen.dll",
    "_internal/PySide6/plugins/tls",
    "_internal/PySide6/translations",
)


def detect_target(
    *,
    system: str | None = None,
    machine: str | None = None,
    pointer_bits: int | None = None,
) -> BuildTarget:
    """Select the release target for the current native build host."""

    system_name = (system or sys.platform).lower()
    machine_name = (machine or platform.machine()).lower()
    bits = pointer_bits or (64 if sys.maxsize > 2**32 else 32)

    if system_name.startswith("win"):
        if bits != 64:
            raise BuildError("BridgeZX Windows packaging requires a 64-bit Python")
        return WINDOWS
    if system_name == "darwin":
        if machine_name in _MACHINES_ARM64:
            return MACOS_ARM64
        if machine_name in _MACHINES_X64:
            return MACOS_X86_64
        raise BuildError(
            f"Unsupported macOS architecture {machine_name or '<unknown>'!r}; "
            "use arm64 or x86_64 Python"
        )
    if system_name.startswith("linux"):
        if machine_name in _MACHINES_X64:
            return LINUX
        raise BuildError(
            f"Unsupported Linux architecture {machine_name or '<unknown>'!r}; "
            "the published client targets x86_64"
        )
    raise BuildError(
        f"Unsupported build platform {system_name!r}; "
        "BridgeZX publishes Windows x64, Linux x86_64, and macOS arm64/x86_64"
    )


def archive_name(version: str, target: BuildTarget) -> str:
    """Return the release asset name for a target."""

    return f"BridgeZX-{version}-{target.archive_suffix}{target.archive_extension}"


def _run(
    command: Sequence[str], *, cwd: Path, capture_output: bool = False
) -> subprocess.CompletedProcess[str]:
    printable = " ".join(str(part) for part in command)
    print(f"==> {printable}")
    return subprocess.run(
        list(command),
        cwd=str(cwd),
        check=True,
        text=True,
        capture_output=capture_output,
    )


def _resolve_command(value: str) -> str:
    candidate = Path(value).expanduser()
    if candidate.is_file():
        return str(candidate.resolve())
    resolved = shutil.which(value)
    if resolved:
        return resolved
    raise BuildError(f"Python executable not found: {value}")


def _venv_python(venv: Path) -> Path:
    relative = (
        Path("Scripts") / "python.exe" if os.name == "nt" else Path("bin") / "python"
    )
    return venv / relative


def _build_python(root: Path, args: argparse.Namespace) -> Path:
    """Return the Python used for the build, creating the venv if requested."""

    explicit_venv = args.venv or os.environ.get("BRIDGEZX_VENV")
    if explicit_venv:
        venv = Path(explicit_venv).expanduser()
    elif sys.prefix != sys.base_prefix:
        # Running from an activated venv is already an explicit enough choice.
        return Path(sys.executable)
    else:
        venv = root / ".venv"

    selected = _venv_python(venv)
    if selected.is_file():
        return selected
    if args.no_install:
        return Path(sys.executable)

    bootstrap_value = args.python or os.environ.get("PYTHON") or sys.executable
    bootstrap = _resolve_command(bootstrap_value)
    venv.parent.mkdir(parents=True, exist_ok=True)
    _run([bootstrap, "-m", "venv", str(venv)], cwd=root)
    if not selected.is_file():
        raise BuildError(f"The virtual environment has no Python executable: {selected}")
    return selected


def _install_build_dependencies(root: Path, python: Path) -> None:
    constraints = root / "build-constraints.txt"
    if not constraints.is_file():
        raise BuildError(f"Build constraints file not found: {constraints}")
    _run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-q",
            "-c",
            str(constraints),
            "-e",
            ".[build]",
        ],
        cwd=root,
    )


def _make_macos_icon(root: Path, build_dir: Path) -> Path:
    resources = root / "bridgezx" / "gui" / "resources"
    iconset = build_dir / "BridgeZX.iconset"
    icns = build_dir / "BridgeZX.icns"
    iconset.mkdir(parents=True, exist_ok=True)

    def copy_icon(size: int, output: str) -> None:
        source = resources / f"icon_{size}.png"
        destination = iconset / output
        if source.is_file():
            shutil.copy2(source, destination)
            return
        _run(
            [
                "sips",
                "-z",
                str(size),
                str(size),
                str(resources / "app_icon.png"),
                "--out",
                str(destination),
            ],
            cwd=root,
            capture_output=True,
        )

    for size, output in (
        (16, "icon_16x16.png"),
        (32, "icon_32x32.png"),
        (32, "icon_16x16@2x.png"),
        (64, "icon_32x32@2x.png"),
        (128, "icon_128x128.png"),
        (256, "icon_128x128@2x.png"),
        (256, "icon_256x256.png"),
        (512, "icon_256x256@2x.png"),
        (512, "icon_512x512.png"),
    ):
        copy_icon(size, output)

    source = resources / "icon_512.png"
    if not source.is_file():
        source = resources / "app_icon.png"
    _run(
        [
            "sips",
            "-z",
            "1024",
            "1024",
            str(source),
            "--out",
            str(iconset / "icon_512x512@2x.png"),
        ],
        cwd=root,
        capture_output=True,
    )
    if icns.exists():
        icns.unlink()
    try:
        _run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns)], cwd=root)
    except (BuildError, subprocess.CalledProcessError):
        # macOS 27 can reject a complete iconset that older iconutil versions
        # accept. PyInstaller has Pillow available and performs the same PNG to
        # ICNS conversion when given the source image directly.
        return resources / "app_icon.png"
    return icns


def _pyinstaller_command(
    root: Path,
    python: Path,
    target: BuildTarget,
    build_dir: Path,
    dist_dir: Path,
    build_info: Path,
    icon: Path,
) -> list[str]:
    resources = root / "bridgezx" / "gui" / "resources"
    data_separator = os.pathsep
    command = [
        str(python),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "BridgeZX",
        "--icon",
        str(icon),
        "--paths",
        str(root),
        "--specpath",
        str(build_dir),
        "--workpath",
        str(build_dir / "work"),
        "--distpath",
        str(dist_dir),
        "--exclude-module",
        "PySide6.QtNetwork",
        "--hidden-import",
        "encodings.idna",
        "--hidden-import",
        "bridgezx",
        "--hidden-import",
        "bridgezx.gui",
        "--hidden-import",
        "bridgezx.gui.app",
        "--collect-data",
        "certifi",
        "--add-data",
        f"{resources}{data_separator}bridgezx/gui/resources",
        "--add-data",
        f"{build_info}{data_separator}bridgezx/gui/resources",
    ]
    if target.macos:
        command.extend(["--osx-bundle-identifier", "com.bridgezx.client"])
    command.append(str(root / "run_gui.py"))
    return command


def _set_macos_bundle_version(root: Path, app: Path, version: str) -> None:
    plist = app / "Contents" / "Info.plist"
    _run(
        [
            "plutil",
            "-replace",
            "CFBundleShortVersionString",
            "-string",
            version,
            str(plist),
        ],
        cwd=root,
    )
    replace = subprocess.run(
        [
            "plutil",
            "-replace",
            "CFBundleVersion",
            "-string",
            version,
            str(plist),
        ],
        cwd=str(root),
        text=True,
        capture_output=True,
    )
    if replace.returncode:
        _run(
            [
                "plutil",
                "-insert",
                "CFBundleVersion",
                "-string",
                version,
                str(plist),
            ],
            cwd=root,
        )
    check = subprocess.run(
        ["plutil", "-extract", "CFBundleShortVersionString", "raw", str(plist)],
        cwd=str(root),
        check=True,
        text=True,
        capture_output=True,
    )
    if check.stdout.strip() != version:
        raise BuildError("The macOS bundle version was not written correctly")


def _remove_generated_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _prune_windows_bundle(bundle: Path) -> None:
    for relative in _UNUSED_WINDOWS_QT:
        target = bundle / Path(relative)
        if target.exists() or target.is_symlink():
            _remove_generated_path(target)


def _bundle_paths(dist_dir: Path, target: BuildTarget) -> tuple[Path, Path, Path]:
    if target.macos:
        bundle = dist_dir / "BridgeZX.app"
        launcher = bundle / "Contents" / "MacOS" / "BridgeZX"
        marker = bundle / "Contents" / "Resources" / "client-version.json"
    else:
        bundle = dist_dir / "BridgeZX"
        launcher = bundle / ("BridgeZX.exe" if target is WINDOWS else "BridgeZX")
        marker = bundle / "client-version.json"
    return bundle, launcher, marker


def _validate_bundle(bundle: Path, launcher: Path, marker: Path) -> None:
    if not bundle.is_dir():
        raise BuildError(f"PyInstaller did not produce the expected bundle: {bundle}")
    if not launcher.is_file():
        raise BuildError(f"Packaged launcher not found: {launcher}")
    if not marker.is_file():
        raise BuildError(f"Client metadata not found: {marker}")
    if os.name != "nt" and not os.access(launcher, os.X_OK):
        raise BuildError(f"Packaged launcher is not executable: {launcher}")


def _write_json(path: Path, data: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _write_build_info(root: Path, output: Path) -> None:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    _write_json(
        output,
        {
            "built_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z"),
            "commit": commit,
        },
    )


def _write_client_metadata(
    output: Path, *, version: str, protocol: str
) -> None:
    _write_json(output, {"schema": 1, "version": version, "protocol": protocol})


def _archive_bundle(root: Path, target: BuildTarget, bundle: Path, version: str) -> Path:
    artifacts = root / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    archive = artifacts / archive_name(version, target)
    if archive.exists():
        archive.unlink()
    if target is WINDOWS:
        shutil.make_archive(
            str(archive)[: -len(".zip")],
            "zip",
            root_dir=bundle.parent,
            base_dir=bundle.name,
        )
    elif target is LINUX:
        shutil.make_archive(
            str(archive)[: -len(".tar.gz")],
            "gztar",
            root_dir=bundle.parent,
            base_dir=bundle.name,
        )
    else:
        _run(
            [
                "ditto",
                "-c",
                "-k",
                "--sequesterRsrc",
                "--keepParent",
                str(bundle),
                str(archive),
            ],
            cwd=root,
        )
    if not archive.is_file() or archive.stat().st_size == 0:
        raise BuildError(f"Release archive was not produced: {archive}")
    return archive


def _install_macos_bundle(root: Path, bundle: Path) -> Path:
    install_dir = Path(
        os.environ.get("BRIDGEZX_INSTALL_DIR", "/Applications")
    ).expanduser()
    destination = install_dir / "BridgeZX.app"
    install_dir.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink() or destination.is_file():
        destination.unlink()
    elif destination.is_dir():
        shutil.rmtree(destination)
    _run(["ditto", str(bundle), str(destination)], cwd=root)
    subprocess.run(
        ["xattr", "-dr", "com.apple.quarantine", str(destination)],
        cwd=str(root),
        check=False,
        capture_output=True,
    )
    lsregister = Path(
        "/System/Library/Frameworks/CoreServices.framework/Frameworks/"
        "LaunchServices.framework/Support/lsregister"
    )
    if lsregister.is_file():
        subprocess.run(
            [str(lsregister), "-f", str(destination)],
            cwd=str(root),
            check=False,
            capture_output=True,
        )
    subprocess.run(
        ["mdimport", str(destination)],
        cwd=str(root),
        check=False,
        capture_output=True,
    )
    return destination


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the native BridgeZX Qt client for this platform."
    )
    parser.add_argument(
        "--archive",
        action="store_true",
        help="also create the release archive under client/artifacts/",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="on macOS, copy the verified app to BRIDGEZX_INSTALL_DIR or /Applications",
    )
    parser.add_argument(
        "--install-only",
        action="store_true",
        help="on macOS, install an already-built dist.noindex/BridgeZX.app",
    )
    parser.add_argument(
        "--no-install",
        dest="no_install",
        action="store_true",
        help="use the current Python without creating or updating a build venv",
    )
    parser.add_argument(
        "--python",
        help="bootstrap Python used to create the build venv (or PYTHON)",
    )
    parser.add_argument(
        "--venv",
        help="build venv path (or BRIDGEZX_VENV; default: client/.venv)",
    )
    parser.add_argument(
        "--output-dir",
        help=(
            "PyInstaller output directory; use this to build beside a running "
            "bundle (default: dist or dist.noindex)"
        ),
    )
    return parser


def build(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    target = detect_target()
    if (args.install or args.install_only) and not target.macos:
        raise BuildError("--install and --install-only are supported only for macOS bundles")
    if args.install_only and (args.install or args.archive or args.no_install):
        raise BuildError("--install-only cannot be combined with build options")

    if args.output_dir:
        dist_dir = Path(args.output_dir).expanduser()
        if not dist_dir.is_absolute():
            dist_dir = root / dist_dir
    else:
        dist_dir = root / ("dist.noindex" if target.macos else "dist")

    if args.install_only:
        bundle, launcher, marker = _bundle_paths(dist_dir, target)
        _validate_bundle(bundle, launcher, marker)
        installed = _install_macos_bundle(root, bundle)
        print("==> OK")
        print(f"    installed: {installed}")
        return 0

    sys.path.insert(0, str(root))
    from bridgezx.versions import CLIENT_VERSION, WIRE_PROTOCOL

    python = _build_python(root, args)
    if not args.no_install:
        print(f"==> Installing pinned Qt build dependencies into {python.parent.parent}")
        _install_build_dependencies(root, python)

    build_dir = root / "build" / target.key
    build_dir.mkdir(parents=True, exist_ok=True)
    build_info = build_dir / "generated" / "build_info.json"
    _write_build_info(root, build_info)

    icon = root / "bridgezx" / "gui" / "resources" / (
        "app_icon.ico" if target is WINDOWS else "app_icon.png"
    )
    if target.macos:
        icon = _make_macos_icon(root, build_dir)

    _run(
        _pyinstaller_command(
            root, python, target, build_dir, dist_dir, build_info, icon
        ),
        cwd=root,
    )

    bundle, launcher, marker = _bundle_paths(dist_dir, target)
    if target is WINDOWS:
        _prune_windows_bundle(bundle)
    _write_client_metadata(
        marker,
        version=CLIENT_VERSION,
        protocol=WIRE_PROTOCOL,
    )
    if target.macos:
        _set_macos_bundle_version(root, bundle, CLIENT_VERSION)
        # PyInstaller signs before the plist and client marker are finalized.
        _run(["codesign", "--force", "--deep", "--sign", "-", str(bundle)], cwd=root)
        _run(["codesign", "--verify", "--deep", "--strict", str(bundle)], cwd=root)
    _validate_bundle(bundle, launcher, marker)

    archive = _archive_bundle(root, target, bundle, CLIENT_VERSION) if args.archive else None
    installed = _install_macos_bundle(root, bundle) if args.install else None

    print("==> OK")
    print(f"    target: {target.key}")
    print(f"    bundle: {bundle}")
    if archive is not None:
        print(f"    archive: {archive}")
    if installed is not None:
        print(f"    installed: {installed}")
    return 0


def main() -> int:
    try:
        return build()
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        command = " ".join(str(part) for part in exc.cmd)
        print(f"error: command failed ({exc.returncode}): {command}", file=sys.stderr)
        return exc.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
