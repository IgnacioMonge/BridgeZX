"""Stage and atomically replace packaged BridgeZX desktop clients."""

from __future__ import annotations

import ctypes
import errno
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable, Mapping

from .updates import (
    MAX_CLIENT_ASSET_BYTES,
    REQUEST_TIMEOUT_S,
    Release,
    UpdateError,
    asset_for_client,
    current_client_platform,
    download_release_asset,
)


CLIENT_METADATA_NAME = "client-version.json"
MAX_ARCHIVE_ENTRIES = 20_000
MAX_EXTRACTED_CLIENT_BYTES = 2 * 1024 * 1024 * 1024
INSTALL_TIMEOUT_S = 30.0
STARTUP_ACK_TIMEOUT_S = 20.0
INSTALLER_READY_TIMEOUT_S = 5.0
INSTALLER_READY_POLL_S = 0.05
_DITTO_POLL_S = 0.05
_DITTO_STOP_TIMEOUT_S = 1.0
WINDOWS_REPLACE_ATTEMPTS = 12
WINDOWS_REPLACE_DELAY_S = 0.5
ORPHAN_GRACE_S = 24 * 60 * 60
_INSTALL_SWITCH = "--bridgezx-apply-update"
_RECOVER_SWITCH = "--bridgezx-recover-update"
_ACK_ENV = "BRIDGEZX_UPDATE_ACK"
_BACKUP_ENV = "BRIDGEZX_UPDATE_BACKUP"
_STAGE_ENV = "BRIDGEZX_UPDATE_STAGE"
_ERROR_ENV = "BRIDGEZX_UPDATE_ERROR"
_RUNONCE_KEY = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
_OWNER_NAME = "owner.json"
_INSTALLER_READY_NAME = "installer.ready"
_INSTALL_COMPLETE_NAME = "install.complete"
_ROLLBACK_BACKUP_NAME = "rollback-backup.txt"
_TOKEN_RE = re.compile(r"[0-9a-f]{16}\Z")
_STAGE_DIR_RE = re.compile(r"bridgezx-client-update-[A-Za-z0-9_-]+\Z")


class ClientUpdateError(UpdateError):
    """A desktop archive cannot be staged or activated safely."""


@dataclass(frozen=True)
class StagedClientUpdate:
    root: Path
    bundle: Path
    launcher: Path
    target: Path
    version: str
    protocol: str
    platform_key: str


@dataclass(frozen=True)
class CompletedUpdateCleanup:
    backup: Path
    stage: Path


@dataclass(frozen=True)
class FailedUpdateNotice:
    message: str
    stage: Path


@dataclass(frozen=True)
class ClientInstallInstruction:
    source: Path
    target: Path
    launcher_relative: PurePosixPath
    version: str
    protocol: str
    old_pid: int
    token: str
    stage: Path


def is_packaged_client() -> bool:
    return bool(getattr(sys, "frozen", False))


def packaged_client_target(
    *, executable: Path | None = None, platform_name: str | None = None
) -> Path | None:
    """Locate the replaceable one-dir bundle containing the running executable."""
    if executable is None and not is_packaged_client():
        return None
    exe = (executable or Path(sys.executable)).resolve()
    system_name = (platform_name or sys.platform).lower()
    if system_name == "darwin":
        for parent in exe.parents:
            if parent.suffix == ".app":
                return parent
        return None
    return exe.parent


def _safe_archive_path(name: str) -> PurePosixPath:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
        or any(":" in part for part in path.parts)
    ):
        raise ClientUpdateError(f"Unsafe archive path: {name!r}")
    return path


def _safe_link_target(member: PurePosixPath, target: str) -> None:
    link = PurePosixPath(target.replace("\\", "/"))
    if link.is_absolute() or any(":" in part for part in link.parts):
        raise ClientUpdateError(f"Unsafe archive link target: {target!r}")
    stack = list(member.parent.parts)
    for part in link.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            if not stack:
                raise ClientUpdateError(f"Archive link escapes staging: {target!r}")
            stack.pop()
        else:
            stack.append(part)


def _check_cancel(cancel: Callable[[], bool] | None) -> None:
    if cancel and cancel():
        raise InterruptedError("Update cancelled")


def _reap_process(
    process: subprocess.Popen, *, terminate: bool = False
) -> tuple[bytes, bytes]:
    """Stop/reap a child, using kill only if bounded termination stalls."""
    if terminate and process.poll() is None:
        process.terminate()
    try:
        return process.communicate(timeout=_DITTO_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        return process.communicate()


def _extract_macos_ditto(
    archive: Path,
    destination: Path,
    *,
    cancel: Callable[[], bool] | None = None,
) -> None:
    """Run ditto with cancellation polling and guaranteed child reaping."""
    process: subprocess.Popen | None = None
    try:
        process = subprocess.Popen(
            ["/usr/bin/ditto", "-x", "-k", str(archive), str(destination)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        while True:
            _check_cancel(cancel)
            try:
                stdout, stderr = process.communicate(timeout=_DITTO_POLL_S)
                break
            except subprocess.TimeoutExpired:
                continue
        del stdout
        if process.returncode:
            detail = stderr.decode("utf-8", errors="replace").strip()
            suffix = f": {detail}" if detail else ""
            raise ClientUpdateError(
                f"Could not extract macOS client (ditto exit {process.returncode}){suffix}"
            )
    except InterruptedError:
        if process is not None:
            _reap_process(process, terminate=True)
        raise
    except ClientUpdateError:
        if process is not None and process.poll() is None:
            _reap_process(process, terminate=True)
        raise
    except Exception as exc:
        if process is not None and process.poll() is None:
            _reap_process(process, terminate=True)
        raise ClientUpdateError(f"Could not extract macOS client: {exc}") from exc


def _validate_zip(
    archive: Path, *, cancel: Callable[[], bool] | None = None
) -> list[zipfile.ZipInfo]:
    total = 0
    try:
        with zipfile.ZipFile(archive) as zipped:
            infos = zipped.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                raise ClientUpdateError("Client archive contains too many entries")
            for info in infos:
                _check_cancel(cancel)
                member = _safe_archive_path(info.filename.rstrip("/"))
                total += info.file_size
                if total > MAX_EXTRACTED_CLIENT_BYTES:
                    raise ClientUpdateError("Expanded client archive is too large")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    try:
                        with zipped.open(info, "r") as link_stream:
                            raw_target = link_stream.read(4097)
                        if len(raw_target) > 4096:
                            raise ClientUpdateError(
                                f"Invalid archive link: {info.filename}"
                            )
                        target = raw_target.decode("utf-8")
                    except (
                        UnicodeDecodeError,
                        OSError,
                        zipfile.BadZipFile,
                        zlib.error,
                        EOFError,
                        RuntimeError,
                        NotImplementedError,
                    ) as exc:
                        raise ClientUpdateError(
                            f"Invalid archive link: {info.filename}"
                        ) from exc
                    _safe_link_target(member, target)
            return infos
    except InterruptedError:
        raise
    except ClientUpdateError:
        raise
    except (OSError, zipfile.BadZipFile) as exc:
        raise ClientUpdateError(f"Invalid client ZIP archive: {exc}") from exc


def _extract_zip(
    archive: Path,
    destination: Path,
    platform_key: str,
    *,
    cancel: Callable[[], bool] | None = None,
) -> None:
    infos = _validate_zip(archive, cancel=cancel)
    if platform_key.startswith("macos-"):
        if sys.platform != "darwin":
            raise ClientUpdateError("macOS client archives must be staged on macOS")
        _check_cancel(cancel)
        _extract_macos_ditto(archive, destination, cancel=cancel)
        _validate_extracted_tree(destination, cancel=cancel)
        _check_cancel(cancel)
        return
    extracted_bytes = 0
    try:
        with zipfile.ZipFile(archive) as zipped:
            for info in infos:
                _check_cancel(cancel)
                member = _safe_archive_path(info.filename.rstrip("/"))
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ClientUpdateError("Windows client archive contains a link")
                target = destination.joinpath(*member.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                if info.is_dir() or info.filename.endswith(("/", "\\")):
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                with zipped.open(info, "r") as source, target.open("wb") as output:
                    while True:
                        _check_cancel(cancel)
                        block = source.read(1024 * 1024)
                        if not block:
                            break
                        extracted_bytes += len(block)
                        if extracted_bytes > MAX_EXTRACTED_CLIENT_BYTES:
                            raise ClientUpdateError("Extracted client is too large")
                        output.write(block)
        _validate_extracted_tree(destination, cancel=cancel)
        _check_cancel(cancel)
    except InterruptedError:
        raise
    except ClientUpdateError:
        raise
    except (
        OSError,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        RuntimeError,
        NotImplementedError,
    ) as exc:
        raise ClientUpdateError(f"Could not extract client ZIP: {exc}") from exc


def _validate_extracted_tree(
    root: Path, *, cancel: Callable[[], bool] | None = None
) -> None:
    """Bind post-extraction files to the validated staging root and size caps."""
    resolved_root = root.resolve()
    pending = [resolved_root]
    entries = 0
    total = 0
    try:
        while pending:
            _check_cancel(cancel)
            directory = pending.pop()
            with os.scandir(directory) as iterator:
                children = list(iterator)
            for child in children:
                _check_cancel(cancel)
                entries += 1
                if entries > MAX_ARCHIVE_ENTRIES:
                    raise ClientUpdateError("Extracted client contains too many entries")
                path = Path(child.path)
                relative = _safe_archive_path(
                    path.relative_to(resolved_root).as_posix()
                )
                mode = child.stat(follow_symlinks=False).st_mode
                if stat.S_ISLNK(mode):
                    target = os.readlink(path)
                    _safe_link_target(relative, target)
                    try:
                        path.resolve(strict=False).relative_to(resolved_root)
                    except (OSError, RuntimeError, ValueError) as exc:
                        raise ClientUpdateError(
                            f"Extracted client link escapes staging: {relative}"
                        ) from exc
                elif stat.S_ISDIR(mode):
                    path.resolve().relative_to(resolved_root)
                    pending.append(path)
                elif stat.S_ISREG(mode):
                    path.resolve().relative_to(resolved_root)
                    total += child.stat(follow_symlinks=False).st_size
                    if total > MAX_EXTRACTED_CLIENT_BYTES:
                        raise ClientUpdateError("Extracted client is too large")
                else:
                    raise ClientUpdateError(
                        f"Unsupported extracted client entry: {relative}"
                    )
    except ClientUpdateError:
        raise
    except InterruptedError:
        raise
    except (OSError, ValueError) as exc:
        raise ClientUpdateError(f"Could not validate extracted client: {exc}") from exc


def _validate_tar(
    archive: Path, *, cancel: Callable[[], bool] | None = None
) -> list[tarfile.TarInfo]:
    total = 0
    kinds: dict[PurePosixPath, str] = {}
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            if len(members) > MAX_ARCHIVE_ENTRIES:
                raise ClientUpdateError("Client archive contains too many entries")
            for member in members:
                _check_cancel(cancel)
                path = _safe_archive_path(member.name.rstrip("/"))
                if member.isfile():
                    kinds[path] = "file"
                    total += member.size
                    if total > MAX_EXTRACTED_CLIENT_BYTES:
                        raise ClientUpdateError("Expanded client archive is too large")
                elif member.issym():
                    kinds[path] = "link"
                    _safe_link_target(path, member.linkname)
                elif member.islnk():
                    target = _safe_archive_path(member.linkname)
                    if target == path or kinds.get(target) != "file":
                        raise ClientUpdateError(
                            f"Unsafe archive hard-link target: {member.linkname!r}"
                        )
                    kinds[path] = "file"
                elif not member.isdir():
                    raise ClientUpdateError(
                        f"Unsupported archive entry: {member.name}"
                    )
                else:
                    kinds[path] = "directory"
            return members
    except InterruptedError:
        raise
    except (OSError, tarfile.TarError) as exc:
        raise ClientUpdateError(f"Invalid client tar archive: {exc}") from exc


def _extract_tar(
    archive: Path,
    destination: Path,
    *,
    cancel: Callable[[], bool] | None = None,
) -> None:
    members = _validate_tar(archive, cancel=cancel)
    resolved_root = destination.resolve()
    extracted_bytes = 0
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in members:
                _check_cancel(cancel)
                relative = _safe_archive_path(member.name.rstrip("/"))
                target = destination.joinpath(*relative.parts)
                try:
                    target.parent.resolve(strict=False).relative_to(resolved_root)
                except (OSError, RuntimeError, ValueError) as exc:
                    raise ClientUpdateError(
                        f"Archive member parent escapes staging: {member.name}"
                    ) from exc
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    target.parent.resolve().relative_to(resolved_root)
                except (OSError, RuntimeError, ValueError) as exc:
                    raise ClientUpdateError(
                        f"Archive member parent escapes staging: {member.name}"
                    ) from exc
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.issym():
                    target.symlink_to(member.linkname)
                elif member.islnk():
                    link_target = destination.joinpath(
                        *_safe_archive_path(member.linkname).parts
                    )
                    if not link_target.exists():
                        raise ClientUpdateError(
                            f"Unsafe archive hard-link target: {member.linkname!r}"
                        )
                    os.link(link_target, target)
                elif member.isfile():
                    if target.is_symlink():
                        raise ClientUpdateError(
                            f"Archive member overwrites symbolic link: {member.name}"
                        )
                    source = tar.extractfile(member)
                    if source is None:
                        raise ClientUpdateError(
                            f"Could not read archive member: {member.name}"
                        )
                    with source, target.open("wb") as output:
                        while True:
                            _check_cancel(cancel)
                            block = source.read(1024 * 1024)
                            if not block:
                                break
                            extracted_bytes += len(block)
                            if extracted_bytes > MAX_EXTRACTED_CLIENT_BYTES:
                                raise ClientUpdateError("Extracted client is too large")
                            output.write(block)
                    if os.name != "nt":
                        target.chmod(member.mode & 0o0777)
        _validate_extracted_tree(destination, cancel=cancel)
        _check_cancel(cancel)
    except InterruptedError:
        raise
    except ClientUpdateError:
        raise
    except (OSError, tarfile.TarError) as exc:
        raise ClientUpdateError(f"Could not extract Linux client: {exc}") from exc


def _bundle_layout(root: Path, platform_key: str) -> tuple[Path, Path, Path]:
    if platform_key == "windows-x64":
        bundle = root / "BridgeZX"
        return bundle, bundle / "BridgeZX.exe", bundle / CLIENT_METADATA_NAME
    if platform_key == "linux-x86_64":
        bundle = root / "BridgeZX"
        return bundle, bundle / "BridgeZX", bundle / CLIENT_METADATA_NAME
    if platform_key.startswith("macos-"):
        bundle = root / "BridgeZX.app"
        return (
            bundle,
            bundle / "Contents" / "MacOS" / "BridgeZX",
            bundle / "Contents" / "Resources" / CLIENT_METADATA_NAME,
        )
    raise ClientUpdateError(f"Unsupported client platform: {platform_key}")


def _validate_client_metadata(path: Path, version: str, protocol: str) -> None:
    try:
        data = json.loads(path.read_bytes())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ClientUpdateError("Packaged client has no valid version marker") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ClientUpdateError("Packaged client version marker is unsupported")
    if data.get("version") != version or data.get("protocol") != protocol:
        raise ClientUpdateError("Packaged client does not match release metadata")


def _client_metadata_path(bundle: Path) -> Path:
    if bundle.suffix == ".app":
        return bundle / "Contents" / "Resources" / CLIENT_METADATA_NAME
    return bundle / CLIENT_METADATA_NAME


def _expected_bundle_name(platform_key: str) -> str:
    return _bundle_layout(Path(), platform_key)[0].name


def _preflight_install_target(
    target: Path, expected_bundle_name: str | None = None
) -> None:
    """Prove bundle name and parent create/rename rights before downloading."""
    if not target.is_dir():
        raise ClientUpdateError(f"Current client installation is missing: {target}")
    if expected_bundle_name is not None and target.name != expected_bundle_name:
        raise ClientUpdateError(
            f"Current client installation must be named {expected_bundle_name}: {target}"
        )
    token = secrets.token_hex(8)
    probe = target.parent / f".{target.name}.update-write-{token}"
    renamed = probe.with_name(f"{probe.name}.renamed")
    try:
        probe.mkdir(mode=0o700)
        os.replace(probe, renamed)
        renamed.rmdir()
    except OSError as exc:
        for candidate in (probe, renamed):
            try:
                candidate.rmdir()
            except OSError:
                pass
        raise ClientUpdateError(
            "The client cannot update this installation because its parent "
            f"directory cannot create and rename entries: {target.parent} ({exc})"
        ) from exc


def _write_stage_owner(root: Path) -> None:
    owner = root / _OWNER_NAME
    owner.write_text(
        json.dumps({"schema": 1, "pid": os.getpid()}) + "\n",
        encoding="ascii",
    )


def _write_install_complete(stage: Path, token: str) -> None:
    marker = stage / _INSTALL_COMPLETE_NAME
    marker.write_text(f"{token}\n", encoding="ascii")
    try:
        _sync_file(marker)
    except OSError:
        pass


def stage_client_update(
    release: Release,
    *,
    platform_key: str | None = None,
    target: Path | None = None,
    opener=None,
    timeout: float = REQUEST_TIMEOUT_S,
    progress: Callable[[str], None] | None = None,
    download_progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> StagedClientUpdate:
    """Download, verify, extract, and preflight one desktop replacement."""
    if release.client is None:
        raise ClientUpdateError("Release has no self-updating desktop client")
    selected = platform_key or current_client_platform()
    if selected is None:
        raise ClientUpdateError("This packaged client platform is not supported")
    install_target = target or packaged_client_target()
    if install_target is None:
        raise ClientUpdateError(
            "Automatic client replacement is available only in a packaged application"
        )
    install_target = install_target.resolve()
    _preflight_install_target(install_target, _expected_bundle_name(selected))

    asset = asset_for_client(release, selected)
    report = progress or (lambda _message: None)
    root = Path(tempfile.mkdtemp(prefix="bridgezx-client-update-"))
    archive = root / asset.name
    extracted = root / "extracted"
    try:
        _write_stage_owner(root)
        extracted.mkdir()
        _check_cancel(cancel)
        report(f"Downloading BridgeZX client {release.client.version}…")
        kwargs = {}
        if opener is not None:
            kwargs["opener"] = opener
        download_release_asset(
            asset,
            archive,
            max_size=MAX_CLIENT_ASSET_BYTES,
            timeout=timeout,
            download_progress=download_progress,
            cancel=cancel,
            **kwargs,
        )
        _check_cancel(cancel)
        report("Client archive verified; preparing replacement…")
        if selected == "linux-x86_64":
            _extract_tar(archive, extracted, cancel=cancel)
        else:
            _extract_zip(archive, extracted, selected, cancel=cancel)
        _check_cancel(cancel)
        bundle, launcher, marker = _bundle_layout(extracted, selected)
        if not bundle.is_dir() or not launcher.is_file():
            raise ClientUpdateError("Client archive has an unexpected layout")
        _validate_client_metadata(
            marker, release.client.version, release.protocol
        )
        if os.name != "nt" and not os.access(launcher, os.X_OK):
            raise ClientUpdateError("Packaged client launcher is not executable")
        return StagedClientUpdate(
            root,
            bundle,
            launcher,
            install_target,
            release.client.version,
            release.protocol,
            selected,
        )
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise


def discard_staged_client(staged: StagedClientUpdate | None) -> None:
    if staged is not None:
        shutil.rmtree(staged.root, ignore_errors=True)


def _launcher_relative(bundle: Path, launcher: Path) -> str:
    try:
        return launcher.relative_to(bundle).as_posix()
    except ValueError as exc:
        raise ClientUpdateError("Client launcher is outside its bundle") from exc


def _sync_file(path: Path) -> None:
    """Flush one file; the Windows CRT requires a writable descriptor."""
    mode = "r+b" if os.name == "nt" else "rb"
    with path.open(mode) as stream:
        os.fsync(stream.fileno())


def _subprocess_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Restore LD_LIBRARY_PATH when a frozen Linux app launches another binary."""
    env = dict(os.environ if base is None else base)
    if sys.platform.startswith("linux") and is_packaged_client():
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig is not None:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env


def launch_client_installer(staged: StagedClientUpdate) -> None:
    """Launch the replacement helper and wait until it validates its inputs."""
    token = secrets.token_hex(8)
    instruction = staged.root / "install.json"
    ready = staged.root / _INSTALLER_READY_NAME
    try:
        ready.unlink(missing_ok=True)
    except OSError as exc:
        raise ClientUpdateError(
            f"Could not reset the client installer handshake: {exc}"
        ) from exc
    try:
        instruction.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "source": str(staged.bundle.resolve()),
                    "target": str(staged.target.resolve()),
                    "launcher": _launcher_relative(staged.bundle, staged.launcher),
                    "version": staged.version,
                    "protocol": staged.protocol,
                    "old_pid": os.getpid(),
                    "token": token,
                    "stage": str(staged.root.resolve()),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ClientUpdateError(f"Could not prepare the client installer: {exc}") from exc
    try:
        _sync_file(instruction)
    except OSError:
        pass
    kwargs: dict[str, object] = {
        "cwd": str(staged.bundle),
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        )
    else:
        kwargs["start_new_session"] = True
    if sys.platform.startswith("linux") and is_packaged_client():
        kwargs["env"] = _subprocess_env()
    try:
        process = subprocess.Popen(
            [str(staged.launcher), _INSTALL_SWITCH, str(instruction)],
            **kwargs,
        )
    except OSError as exc:
        raise ClientUpdateError(f"Could not start the client installer: {exc}") from exc
    deadline = time.monotonic() + INSTALLER_READY_TIMEOUT_S
    return_code: int | None = None
    while time.monotonic() < deadline:
        try:
            if ready.read_text(encoding="ascii") == f"{token}\n":
                return
        except (OSError, UnicodeError):
            pass
        return_code = process.poll()
        if return_code is not None:
            break
        time.sleep(INSTALLER_READY_POLL_S)
    if return_code is None:
        return_code = process.poll()
    if return_code is None:
        try:
            process.terminate()
        except OSError:
            pass
        try:
            process.wait(1.0)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass
        raise ClientUpdateError(
            "Client installer did not confirm readiness before restart"
        )
    detail = ""
    error_path = staged.root / "update-error.txt"
    try:
        if error_path.is_file() and error_path.stat().st_size <= 4096:
            detail = error_path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        pass
    suffix = f": {detail}" if detail else ""
    raise ClientUpdateError(
        "Client installer exited before the old client closed "
        f"(code {return_code}){suffix}"
    )


def _wait_for_pid(pid: int, timeout: float) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    if os.name == "nt":
        from ctypes import wintypes

        synchronize = 0x00100000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        ctypes.set_last_error(0)
        handle = kernel32.OpenProcess(synchronize, False, pid)
        if not handle:
            # ERROR_INVALID_PARAMETER means there is no such process. Access
            # denial is not proof that the old executable released its files.
            return ctypes.get_last_error() == 87
        try:
            result = kernel32.WaitForSingleObject(handle, max(1, int(timeout * 1000)))
            return result == 0
        finally:
            kernel32.CloseHandle(handle)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.1, remaining))
    return False


def _copy_bundle(source: Path, destination: Path) -> None:
    if sys.platform == "darwin":
        try:
            subprocess.run(
                ["/usr/bin/ditto", str(source), str(destination)],
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ClientUpdateError(f"Could not copy the macOS application: {exc}") from exc
    else:
        shutil.copytree(source, destination, symlinks=True)


def _sync_bundle(root: Path) -> None:
    """Best-effort flush of copied files and POSIX directory entries."""
    directories = [root]
    for entry in root.rglob("*"):
        if entry.is_symlink():
            continue
        if entry.is_dir():
            directories.append(entry)
            continue
        try:
            _sync_file(entry)
        except OSError:
            pass
    if os.name != "nt":
        for directory in reversed(directories):
            try:
                descriptor = os.open(directory, os.O_RDONLY)
            except OSError:
                continue
            try:
                os.fsync(descriptor)
            except OSError:
                pass
            finally:
                os.close(descriptor)


def _replace_windows_path(source: Path, destination: Path) -> None:
    """Retry only transient Windows sharing/access failures during bundle swaps."""
    retryable_errno = {errno.EACCES, errno.EBUSY, errno.EPERM}
    retryable_winerror = {5, 32, 33}
    for attempt in range(WINDOWS_REPLACE_ATTEMPTS):
        try:
            os.replace(source, destination)
            return
        except OSError as exc:
            transient = (
                exc.errno in retryable_errno
                or getattr(exc, "winerror", None) in retryable_winerror
            )
            if not transient or attempt + 1 == WINDOWS_REPLACE_ATTEMPTS:
                raise
            time.sleep(WINDOWS_REPLACE_DELAY_S)


def _atomic_exchange(first: Path, second: Path) -> None:
    """Atomically swap two existing bundles on Linux or macOS."""
    libc = ctypes.CDLL(None, use_errno=True)
    first_raw = os.fsencode(first)
    second_raw = os.fsencode(second)
    if sys.platform.startswith("linux"):
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise ClientUpdateError("This Linux runtime has no atomic bundle swap")
        rename.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        rename.restype = ctypes.c_int
        result = rename(-100, first_raw, -100, second_raw, 2)
    elif sys.platform == "darwin":
        rename = getattr(libc, "renamex_np", None)
        if rename is None:
            raise ClientUpdateError("This macOS volume has no atomic bundle swap")
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(first_raw, second_raw, 2)
    else:
        raise ClientUpdateError("Atomic bundle swap is unsupported on this platform")
    if result:
        code = ctypes.get_errno()
        unsupported = code in {
            errno.ENOSYS,
            errno.EINVAL,
            errno.ENOTSUP,
            getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
        }
        if unsupported:
            raise ClientUpdateError(
                "The installation filesystem does not support atomic bundle swaps"
            )
        raise ClientUpdateError(f"Atomic client swap failed: {os.strerror(code)}")


def _runonce_name(token: str) -> str:
    return f"!BridgeZXUpdate-{token}"


def _register_windows_recovery(
    instruction: Path, launcher: Path, token: str
) -> None:
    if os.name != "nt":
        return
    import winreg

    command = subprocess.list2cmdline(
        [str(launcher), _RECOVER_SWITCH, str(instruction)]
    )
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER,
        _RUNONCE_KEY,
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        winreg.SetValueEx(
            key,
            _runonce_name(token),
            0,
            winreg.REG_SZ,
            command,
        )
        winreg.FlushKey(key)


def _unregister_windows_recovery(token: str) -> None:
    if os.name != "nt":
        return
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _RUNONCE_KEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, _runonce_name(token))
            winreg.FlushKey(key)
    except OSError:
        pass


def _start_installed_client(
    launcher: Path,
    *,
    ack: Path | None = None,
    backup: Path | None = None,
    stage: Path | None = None,
    error: str = "",
) -> subprocess.Popen:
    env = _subprocess_env()
    if ack is not None and backup is not None and stage is not None:
        env[_ACK_ENV] = str(ack)
        env[_BACKUP_ENV] = str(backup)
    if stage is not None:
        env[_STAGE_ENV] = str(stage)
    if error:
        env[_ERROR_ENV] = error[:2000]
    kwargs: dict[str, object] = {"cwd": str(launcher.parent), "env": env}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([str(launcher)], **kwargs)


def _read_instruction(path: Path) -> dict[str, object]:
    try:
        if path.stat().st_size > 16 * 1024:
            raise ClientUpdateError("Client install instruction is too large")
        data = json.loads(path.read_bytes())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ClientUpdateError("Invalid client install instruction") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ClientUpdateError("Unsupported client install instruction")
    return data


def _validated_instruction(
    path: Path, *, target_may_be_missing: bool = False
) -> ClientInstallInstruction:
    data = _read_instruction(path.resolve())
    try:
        source = Path(str(data["source"])).resolve()
        target = Path(str(data["target"])).resolve()
        launcher_relative = _safe_archive_path(str(data["launcher"]))
        version = str(data["version"])
        protocol = str(data["protocol"])
        old_pid = int(data["old_pid"])
        token = str(data["token"])
        stage = Path(str(data["stage"])).resolve()
    except (KeyError, TypeError, ValueError) as exc:
        raise ClientUpdateError("Incomplete client install instruction") from exc
    if not _TOKEN_RE.fullmatch(token):
        raise ClientUpdateError("Invalid client install token")
    if source.parent.parent != stage and source.parent != stage:
        raise ClientUpdateError("Staged client is outside its update directory")
    try:
        Path(sys.executable).resolve().relative_to(source)
    except ValueError as exc:
        raise ClientUpdateError("Installer is not running from the staged client") from exc
    marker = _client_metadata_path(source)
    _validate_client_metadata(marker, version, protocol)
    if source == target or source.name != target.name:
        raise ClientUpdateError("Client install target does not match the staged bundle")
    if not target_may_be_missing and not target.is_dir():
        raise ClientUpdateError("Client install target does not exist")
    return ClientInstallInstruction(
        source,
        target,
        launcher_relative,
        version,
        protocol,
        old_pid,
        token,
        stage,
    )


def apply_client_update_instruction(path: Path) -> None:
    """Run in the staged new executable after the old GUI requests shutdown."""
    instruction = _validated_instruction(path)
    source = instruction.source
    target = instruction.target
    launcher_relative = instruction.launcher_relative
    token = instruction.token
    stage = instruction.stage
    _write_stage_owner(stage)
    ready = stage / _INSTALLER_READY_NAME
    ready.write_text(f"{token}\n", encoding="ascii")
    try:
        _sync_file(ready)
    except OSError:
        pass
    if not _wait_for_pid(instruction.old_pid, INSTALL_TIMEOUT_S):
        raise ClientUpdateError("Timed out waiting for the old client to close")

    backup = target.with_name(f"{target.name}.previous-{token}")
    incoming = target.with_name(f"{target.name}.incoming-{token}")
    failed = target.with_name(f"{target.name}.failed-{token}")
    ack = stage / "startup.ok"
    new_process: subprocess.Popen | None = None
    target_moved = False
    backup_path = backup
    preserve_incoming_backup = False
    for generated in (backup, incoming, failed):
        if generated.exists():
            raise ClientUpdateError(
                f"Client install path already exists: {generated}"
            )
    try:
        _copy_bundle(source, incoming)
        _sync_bundle(incoming)
        if os.name == "nt":
            _register_windows_recovery(path.resolve(), Path(sys.executable), token)
            _replace_windows_path(target, backup)
            target_moved = True
            _replace_windows_path(incoming, target)
        else:
            # Record recovery before the exchange, while failure can still
            # leave the original installation untouched.
            recovery = stage / _ROLLBACK_BACKUP_NAME
            recovery.write_text(f"{token}\n", encoding="ascii")
            _sync_file(recovery)
            _atomic_exchange(target, incoming)
            preserve_incoming_backup = True
            target_moved = True
            backup_path = incoming
        launcher = target.joinpath(*launcher_relative.parts)
        if not launcher.is_file():
            raise ClientUpdateError("Installed client launcher is missing")
        new_process = _start_installed_client(
            launcher, ack=ack, backup=backup_path, stage=stage
        )
        deadline = time.monotonic() + STARTUP_ACK_TIMEOUT_S
        while time.monotonic() < deadline:
            if ack.is_file():
                _unregister_windows_recovery(token)
                preserve_incoming_backup = backup_path == incoming
                _write_install_complete(stage, token)
                return
            if new_process.poll() is not None:
                break
            time.sleep(0.1)
        raise ClientUpdateError("Updated client did not complete startup")
    except Exception as exc:
        if new_process is not None and new_process.poll() is None:
            new_process.terminate()
            try:
                new_process.wait(5)
            except subprocess.TimeoutExpired:
                new_process.kill()
                new_process.wait(5)
        if target_moved:
            if os.name == "nt" and backup.is_dir():
                try:
                    if target.exists():
                        _replace_windows_path(target, failed)
                    _replace_windows_path(backup, target)
                except OSError as rollback_exc:
                    raise ClientUpdateError(
                        f"{exc}; Windows rollback failed: {rollback_exc}. "
                        f"Previous client preserved at: {backup} "
                        f"(close any running BridgeZX process and restore "
                        f"{backup.name} to {target.name})"
                    ) from rollback_exc
            elif os.name != "nt" and target.exists() and incoming.exists():
                try:
                    _atomic_exchange(target, incoming)
                except (OSError, ClientUpdateError) as rollback_exc:
                    raise ClientUpdateError(
                        f"{exc}; rollback failed: {rollback_exc}. "
                        f"Previous client preserved at: {incoming}"
                    ) from rollback_exc
                preserve_incoming_backup = False
        _unregister_windows_recovery(token)
        old_launcher = target.joinpath(*launcher_relative.parts)
        if old_launcher.is_file():
            try:
                _start_installed_client(
                    old_launcher,
                    stage=stage,
                    error=f"The client update was rolled back: {exc}",
                )
            except OSError as restart_exc:
                raise ClientUpdateError(
                    f"{exc}; the previous client was restored but could not restart: "
                    f"{restart_exc}"
                ) from restart_exc
        raise
    finally:
        if incoming.exists() and not preserve_incoming_backup:
            shutil.rmtree(incoming, ignore_errors=True)
        if failed.exists():
            shutil.rmtree(failed, ignore_errors=True)


def recover_client_update_instruction(path: Path) -> None:
    """Restore a live Windows bundle after an interrupted two-rename swap."""
    if os.name != "nt":
        raise ClientUpdateError("Crash recovery mode is only used on Windows")
    instruction = _validated_instruction(path, target_may_be_missing=True)
    _recover_windows_install(instruction)


def _recover_windows_install(instruction: ClientInstallInstruction) -> None:
    """Resolve every durable state of the Windows two-rename transaction."""
    target = instruction.target
    token = instruction.token
    backup = target.with_name(f"{target.name}.previous-{token}")
    incoming = target.with_name(f"{target.name}.incoming-{token}")
    failed = target.with_name(f"{target.name}.failed-{token}")
    acknowledged = (instruction.stage / "startup.ok").is_file()
    recovery_error = ""

    if acknowledged and target.is_dir():
        # Keep the rollback bundle until the replacement later exits cleanly.
        # A visible window alone is not sufficient health proof.
        pass
    elif backup.is_dir():
        if target.exists():
            shutil.rmtree(failed, ignore_errors=True)
            _replace_windows_path(target, failed)
        _replace_windows_path(backup, target)
        recovery_error = (
            "The previous client was restored after an interrupted update."
        )
    elif target.is_dir():
        recovery_error = (
            "The client update was interrupted before activation; "
            "the existing client was kept."
        )
    elif not target.is_dir():
        raise ClientUpdateError("Interrupted update has no recoverable client bundle")

    shutil.rmtree(incoming, ignore_errors=True)
    shutil.rmtree(failed, ignore_errors=True)
    launcher = target.joinpath(*instruction.launcher_relative.parts)
    if not launcher.is_file():
        raise ClientUpdateError("Recovered client launcher is missing")
    if recovery_error:
        _start_installed_client(
            launcher,
            stage=instruction.stage,
            error=recovery_error,
        )
    else:
        _start_installed_client(
            launcher,
            ack=instruction.stage / "startup.ok",
            backup=backup,
            stage=instruction.stage,
        )
        _write_install_complete(instruction.stage, token)


def bootstrap_command(argv: list[str]) -> int | None:
    """Handle the private updater mode before importing Qt."""
    if not argv or argv[0] not in {_INSTALL_SWITCH, _RECOVER_SWITCH}:
        return None
    if len(argv) != 2:
        return 2
    instruction = Path(argv[1])
    try:
        if argv[0] == _INSTALL_SWITCH:
            apply_client_update_instruction(instruction)
        else:
            recover_client_update_instruction(instruction)
    except Exception as exc:  # noqa: BLE001 - helper must leave durable evidence
        try:
            instruction.with_name("update-error.txt").write_text(
                f"{type(exc).__name__}: {exc}\n", encoding="utf-8"
            )
        except OSError:
            pass
        return 1
    return 0


def acknowledge_client_update() -> CompletedUpdateCleanup | None:
    """Acknowledge that the replacement GUI reached its visible main window."""
    ack_raw = os.environ.get(_ACK_ENV, "")
    backup_raw = os.environ.get(_BACKUP_ENV, "")
    stage_raw = os.environ.get(_STAGE_ENV, "")
    if not (ack_raw and backup_raw and stage_raw):
        return None
    target = packaged_client_target()
    if target is None:
        return None
    ack = Path(ack_raw).resolve()
    backup = Path(backup_raw).resolve()
    stage = Path(stage_raw).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    backup_prefixes = (
        f"{target.name}.previous-",
        f"{target.name}.incoming-",
    )
    if (
        backup.parent != target.parent
        or not backup.name.startswith(backup_prefixes)
        or stage.parent != temp_root
        or not stage.name.startswith("bridgezx-client-update-")
        or ack.parent != stage
    ):
        return None
    try:
        ack.write_text("ready\n", encoding="ascii")
    except OSError:
        return None
    os.environ.pop(_ACK_ENV, None)
    os.environ.pop(_BACKUP_ENV, None)
    os.environ.pop(_STAGE_ENV, None)
    _unregister_windows_recovery(backup.name.rsplit("-", 1)[-1])
    return CompletedUpdateCleanup(backup, stage)


def consume_client_update_error() -> FailedUpdateNotice | None:
    """Read a rollback notice passed to the restored packaged client."""
    message = os.environ.pop(_ERROR_ENV, "")
    stage_raw = os.environ.pop(_STAGE_ENV, "")
    if not message or not stage_raw:
        return None
    stage = Path(stage_raw).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if (
        stage.parent != temp_root
        or not stage.name.startswith("bridgezx-client-update-")
    ):
        return None
    return FailedUpdateNotice(message, stage)


def _completed_cleanup_from_stage(
    stage: Path, target: Path
) -> CompletedUpdateCleanup | None:
    """Recover deferred cleanup evidence left by an acknowledged replacement."""
    try:
        if (stage / "startup.ok").read_text(encoding="ascii") != "ready\n":
            return None
        data = _read_instruction(stage / "install.json")
        instruction_stage = Path(str(data["stage"])).resolve()
        instruction_target = Path(str(data["target"])).resolve()
        token = str(data["token"])
        version = str(data["version"])
        protocol = str(data["protocol"])
        if (
            instruction_stage != stage
            or instruction_target != target
            or not _TOKEN_RE.fullmatch(token)
        ):
            return None
        backup_kind = "previous" if os.name == "nt" else "incoming"
        backup = target.with_name(f"{target.name}.{backup_kind}-{token}")
        if not target.is_dir() or not backup.is_dir() or backup.is_symlink():
            return None
        _validate_client_metadata(_client_metadata_path(target), version, protocol)
        return CompletedUpdateCleanup(backup, stage)
    except (
        ClientUpdateError,
        KeyError,
        OSError,
        TypeError,
        UnicodeError,
        ValueError,
    ):
        return None


def _artifact_is_stale(path: Path, now: float) -> bool:
    try:
        return now - path.lstat().st_mtime >= ORPHAN_GRACE_S
    except OSError:
        return False


def _stage_owner_is_running(stage: Path) -> bool:
    owner = stage / _OWNER_NAME
    try:
        if owner.stat().st_size > 1024:
            return False
        data = json.loads(owner.read_bytes())
        if not isinstance(data, dict) or data.get("schema") != 1:
            return False
        pid = int(data["pid"])
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    return not _wait_for_pid(pid, 0.001)


def _remove_update_artifact(path: Path) -> None:
    try:
        if path.is_symlink() or not path.is_dir():
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def _remove_update_artifacts(paths: tuple[Path, ...]) -> None:
    for path in paths:
        _remove_update_artifact(path)


def _stage_artifacts(stage: Path, target: Path) -> tuple[Path, ...]:
    try:
        data = _read_instruction(stage / "install.json")
        if Path(str(data["target"])).resolve() != target:
            return ()
        token = str(data["token"])
        if not _TOKEN_RE.fullmatch(token):
            return ()
    except (ClientUpdateError, KeyError, OSError, TypeError, ValueError):
        return ()
    return tuple(
        target.with_name(f"{target.name}.{kind}-{token}")
        for kind in ("previous", "incoming", "failed")
    )


def reconcile_client_update_artifacts(
    *,
    target: Path | None = None,
    temp_root: Path | None = None,
    protected: tuple[CompletedUpdateCleanup, ...] = (),
    now: float | None = None,
    background_cleanup: bool = False,
) -> tuple[CompletedUpdateCleanup, ...]:
    """Find deferred rollbacks and remove only old, unreferenced artifacts."""
    install_target = target or packaged_client_target()
    if install_target is None:
        return protected
    install_target = install_target.resolve()
    staging_root = (temp_root or Path(tempfile.gettempdir())).resolve()
    current_time = time.time() if now is None else now
    cleanups: dict[tuple[Path, Path], CompletedUpdateCleanup] = {
        (item.backup.resolve(), item.stage.resolve()): item for item in protected
    }
    stages: list[Path] = []
    live_stages: set[Path] = set()
    live_generated: set[Path] = set()
    try:
        candidates = list(staging_root.iterdir())
    except OSError:
        candidates = []
    for candidate in candidates:
        if (
            not _STAGE_DIR_RE.fullmatch(candidate.name)
            or candidate.is_symlink()
            or not candidate.is_dir()
        ):
            continue
        try:
            stage = candidate.resolve()
        except (OSError, RuntimeError):
            continue
        stages.append(stage)
        artifacts = _stage_artifacts(stage, install_target)
        if _stage_owner_is_running(stage):
            live_stages.add(stage)
            live_generated.update(
                path.absolute()
                for path in artifacts
            )
        if artifacts:
            backup = artifacts[1]
            try:
                recovery_path = stage / _ROLLBACK_BACKUP_NAME
                recovery = (
                    recovery_path.read_text(encoding="ascii")
                    if recovery_path.stat().st_size <= 18
                    else ""
                )
            except (OSError, UnicodeError):
                recovery = ""
            token = backup.name.rsplit("-", 1)[-1]
            if recovery == f"{token}\n" and backup.is_dir() and not backup.is_symlink():
                live_stages.add(stage)
                live_generated.add(backup.absolute())
        cleanup = _completed_cleanup_from_stage(stage, install_target)
        if cleanup is not None:
            cleanups[(cleanup.backup.resolve(), cleanup.stage.resolve())] = cleanup

    protected_stages = {key[1] for key in cleanups}
    protected_backups = {key[0] for key in cleanups}
    orphaned: list[Path] = []
    for stage in stages:
        if (
            stage not in protected_stages
            and stage not in live_stages
            and _artifact_is_stale(stage, current_time)
        ):
            orphaned.append(stage)

    generated_name = re.compile(
        rf"{re.escape(install_target.name)}\.(?:previous|incoming|failed)-"
        rf"[0-9a-f]{{16}}\Z"
    )
    try:
        siblings = list(install_target.parent.iterdir())
    except OSError:
        siblings = []
    for sibling in siblings:
        if not generated_name.fullmatch(sibling.name):
            continue
        try:
            resolved = sibling.resolve()
        except (OSError, RuntimeError):
            resolved = sibling.absolute()
        if resolved in protected_backups or sibling.absolute() in live_generated:
            continue
        if _artifact_is_stale(sibling, current_time):
            orphaned.append(sibling)
    if orphaned and background_cleanup:
        threading.Thread(
            target=_remove_update_artifacts,
            args=(tuple(orphaned),),
            name="BridgeZX orphan cleanup",
            daemon=True,
        ).start()
    else:
        _remove_update_artifacts(tuple(orphaned))
    return tuple(cleanups.values())


def cleanup_completed_update(cleanup: CompletedUpdateCleanup) -> None:
    """Remove rollback/staging only after the replacement exits cleanly."""
    token = cleanup.backup.name.rsplit("-", 1)[-1]
    try:
        complete = (cleanup.stage / _INSTALL_COMPLETE_NAME).read_text(
            encoding="ascii"
        )
    except (OSError, UnicodeError):
        complete = ""
    if not _TOKEN_RE.fullmatch(token):
        return
    if complete != f"{token}\n" and _stage_owner_is_running(cleanup.stage):
        return
    shutil.rmtree(cleanup.backup, ignore_errors=True)
    shutil.rmtree(cleanup.stage, ignore_errors=True)


def cleanup_failed_update(notice: FailedUpdateNotice) -> None:
    """Remove staging after the restored GUI has displayed the rollback."""
    shutil.rmtree(notice.stage, ignore_errors=True)
