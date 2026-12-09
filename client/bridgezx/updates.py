"""Fetch and apply digest-verified BridgeZX server releases."""

from __future__ import annotations

import hashlib
import http.client
import json
import platform
import re
import ssl
import stat
import sys
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    Request,
    build_opener,
    urlopen,
)

import certifi

from . import constants as C
from .transfer import TransferResult, send_queue, send_server_update
from .versions import WIRE_PROTOCOL, version_key as _version_key


RELEASE_URL = "https://api.github.com/repos/IgnacioMonge/BridgeZX/releases/latest"
REQUEST_TIMEOUT_S = 10.0
MAX_RELEASE_JSON_BYTES = 256 * 1024
UPDATE_MANIFEST_NAME = "bridgezx-update.json"
MAX_UPDATE_MANIFEST_BYTES = 64 * 1024
MAX_SERVER_PACKAGE_BYTES = 2 * C.MAX_SINGLE_FILE_BYTES
MAX_CLIENT_ASSET_BYTES = 512 * 1024 * 1024
_VERSION_RE = re.compile(r"v?(\d+(?:\.\d+)+)\Z")
_DIGEST_RE = re.compile(r"sha256:([0-9a-fA-F]{64})\Z")
_PROTOCOL_RE = re.compile(r"q([1-9]\d*)\Z")
_SERVER_ASSET_RE = re.compile(r"(brzx|brzxn)-(\d+(?:\.\d+)+)\.bin\Z")
_TARGETS = {
    "classic": ("brzx.bin", C.BRZX_PAYLOAD_MAX_BYTES),
    "next": ("brzxn.bin", C.BRZXN_PAYLOAD_MAX_BYTES),
}
_CLIENT_ASSET_SUFFIXES = {
    "windows-x64": "Windows-x64.zip",
    "linux-x86_64": "Linux-x86_64.tar.gz",
    "macos-arm64": "macOS-arm64.zip",
    "macos-x86_64": "macOS-x86_64.zip",
}


class UpdateError(ValueError):
    """Release metadata or payload is not safe to apply."""


class UpdateNetworkError(UpdateError):
    """GitHub could not be reached within the bounded request."""


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Release:
    version: str
    assets: Mapping[str, ReleaseAsset]
    client: "ClientRelease | None" = None
    servers: Mapping[str, "ServerRelease"] = field(default_factory=dict)
    protocol: str = WIRE_PROTOCOL


@dataclass(frozen=True)
class ClientRelease:
    version: str
    assets: Mapping[str, str]


@dataclass(frozen=True)
class ServerRelease:
    version: str
    asset: str
    package: str | None = None


@dataclass(frozen=True)
class UpdatePlan:
    """Independent client/server actions selected from one release manifest."""

    release: Release
    client_current: str
    client_platform: str | None
    client_available: bool = False
    client_asset: ReleaseAsset | None = None
    client_note: str = ""
    server_target: str | None = None
    server_current: str | None = None
    server_available: bool = False
    server_asset: ReleaseAsset | None = None
    paired: bool = False
    blocked_reason: str = ""

    @property
    def available(self) -> bool:
        return self.client_available or self.server_available

    @property
    def blocked(self) -> bool:
        return bool(self.blocked_reason)


def version_key(version: str) -> tuple[int, ...]:
    """Parse a stable numeric version and normalize insignificant trailing zeroes."""
    try:
        return _version_key(version)
    except ValueError as exc:
        raise UpdateError(str(exc)) from exc


def protocol_key(protocol: str) -> int:
    """Return the monotonic BRXQ capability number."""
    match = _PROTOCOL_RE.fullmatch(protocol.strip())
    if not match:
        raise UpdateError(f"Unsupported protocol capability: {protocol!r}")
    return int(match.group(1))


def _read_bounded(response, limit: int) -> bytes:
    try:
        body = response.read(limit + 1)
    except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        raise UpdateNetworkError(f"GitHub response failed: {exc}") from exc
    if len(body) > limit:
        raise UpdateError(f"Response exceeds the {limit}-byte limit")
    return body


def _open(opener, request: Request, timeout: float):
    try:
        return opener(request, timeout=timeout)
    except HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("No published BridgeZX release is available") from exc
        raise UpdateNetworkError(f"GitHub request failed: {exc}") from exc
    except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        raise UpdateNetworkError(f"GitHub request failed: {exc}") from exc


_DEFAULT_URLOPEN = urlopen


class _HttpsOnlyRedirectHandler(HTTPRedirectHandler):
    """Reject HTTP/non-HTTPS redirects before opening the target URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme.lower() != "https":
            if fp is not None:
                try:
                    fp.close()
                except OSError:
                    pass
            raise UpdateError("Release download redirected to a non-HTTPS URL")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _https_urlopen(request: Request, *, timeout: float):
    """Open HTTPS with the CA bundle shipped inside the packaged client."""
    url = getattr(request, "full_url", None)
    if isinstance(url, str) and urlparse(url).scheme.lower() != "https":
        raise UpdateError("Release URL must use HTTPS")
    context = ssl.create_default_context(cafile=certifi.where())
    if urlopen is not _DEFAULT_URLOPEN:
        return urlopen(request, timeout=timeout, context=context)
    return build_opener(
        HTTPSHandler(context=context),
        _HttpsOnlyRedirectHandler(),
    ).open(request, timeout=timeout)


def current_client_platform(
    *, system: str | None = None, machine: str | None = None
) -> str | None:
    """Return the release-manifest key for the running packaged client."""
    system_name = (system or sys.platform).lower()
    machine_name = (machine or platform.machine()).lower()
    if not machine_name and system_name.startswith("win") and sys.maxsize > 2**32:
        # Some frozen/minimal Windows runtimes expose no uname machine. A
        # 64-bit BridgeZX package is currently always the x64 release target.
        machine_name = "amd64"
    if machine_name in {"amd64", "x86_64"}:
        arch = "x64"
    elif machine_name in {"arm64", "aarch64"}:
        arch = "arm64"
    else:
        return None
    if system_name.startswith("win"):
        # Windows ARM64 runs the published x64 bundle under emulation. If this
        # process is 64-bit, that package is installable regardless of the
        # native machine name reported by platform.machine().
        return "windows-x64" if sys.maxsize > 2**32 else None
    if system_name == "darwin":
        return "macos-arm64" if arch == "arm64" else "macos-x86_64"
    if system_name.startswith("linux") and arch == "x64":
        return "linux-x86_64"
    return None


def _asset_limit(name: str) -> int | None:
    if name == UPDATE_MANIFEST_NAME:
        return MAX_UPDATE_MANIFEST_BYTES
    for asset_name, max_size in _TARGETS.values():
        if name == asset_name:
            return max_size
    match = _SERVER_ASSET_RE.fullmatch(name)
    if match:
        target = "classic" if match.group(1) == "brzx" else "next"
        return _TARGETS[target][1]
    if name.startswith("BridgeZX-") and name.endswith(("-ZX.zip", "-Next.zip")):
        return MAX_SERVER_PACKAGE_BYTES
    if name.startswith("BridgeZX-"):
        return MAX_CLIENT_ASSET_BYTES
    return None


def _parse_release_index(body: bytes) -> tuple[str, dict[str, ReleaseAsset]]:
    """Validate relevant asset metadata from GitHub's latest-release response."""
    if len(body) > MAX_RELEASE_JSON_BYTES:
        raise UpdateError("Release metadata is too large")
    try:
        data = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("GitHub returned invalid release metadata") from exc
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise UpdateError("GitHub latest release is not a stable published release")
    tag = data.get("tag_name")
    if not isinstance(tag, str):
        raise UpdateError("GitHub release has no numeric version")
    version_key(tag)
    raw_assets = data.get("assets")
    if not isinstance(raw_assets, list):
        raise UpdateError("GitHub release has no asset list")

    assets: dict[str, ReleaseAsset] = {}
    for raw in raw_assets:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
            continue
        name = raw["name"]
        limit = _asset_limit(name)
        if limit is None:
            continue
        if name in assets:
            raise UpdateError(f"GitHub release contains duplicate {name} assets")
        url = raw.get("browser_download_url")
        size = raw.get("size")
        digest = raw.get("digest")
        if not isinstance(url, str) or urlparse(url).scheme.lower() != "https":
            raise UpdateError(f"{name} has no HTTPS download URL")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= limit:
            raise UpdateError(f"{name} has an invalid size")
        if not isinstance(digest, str) or not (match := _DIGEST_RE.fullmatch(digest)):
            raise UpdateError(f"{name} has no valid SHA-256 digest")
        assets[name] = ReleaseAsset(name, url, size, match.group(1).lower())
    return tag.removeprefix("v"), assets


def _legacy_release(version: str, assets: Mapping[str, ReleaseAsset]) -> Release:
    servers = {
        target: ServerRelease(version, settings[0])
        for target, settings in _TARGETS.items()
        if settings[0] in assets
    }
    return Release(version, assets, servers=servers)


def _download_asset_bytes(
    asset: ReleaseAsset,
    *,
    opener,
    timeout: float,
    limit: int,
) -> bytes:
    if asset.size > limit:
        raise UpdateError(f"{asset.name} exceeds the {limit}-byte limit")
    response = _open(
        opener,
        Request(asset.url, headers={"User-Agent": "BridgeZX"}),
        timeout,
    )
    try:
        body = _read_bounded(response, asset.size)
    finally:
        response.close()
    if len(body) != asset.size:
        raise UpdateError(
            f"Downloaded {len(body)} bytes but GitHub declared {asset.size}"
        )
    if hashlib.sha256(body).hexdigest() != asset.sha256.lower():
        raise UpdateError(f"{asset.name} SHA-256 digest does not match GitHub")
    return body


def parse_update_manifest(
    body: bytes,
    *,
    release_version: str,
    assets: Mapping[str, ReleaseAsset],
) -> Release:
    """Validate the component/version map carried by a release asset."""
    if len(body) > MAX_UPDATE_MANIFEST_BYTES:
        raise UpdateError("Update manifest is too large")
    try:
        data = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("GitHub returned an invalid update manifest") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise UpdateError("Unsupported update manifest schema")
    manifest_release = data.get("release")
    if not isinstance(manifest_release, str) or version_key(
        manifest_release
    ) != version_key(release_version):
        raise UpdateError("Update manifest does not match the GitHub release tag")
    protocol = data.get("protocol")
    if not isinstance(protocol, str) or not _PROTOCOL_RE.fullmatch(protocol):
        raise UpdateError("Update manifest has an invalid protocol capability")

    raw_client = data.get("client")
    if not isinstance(raw_client, dict):
        raise UpdateError("Update manifest has no client component")
    client_version = raw_client.get("version")
    raw_client_assets = raw_client.get("assets")
    if not isinstance(client_version, str):
        raise UpdateError("Update manifest has no client version")
    version_key(client_version)
    if not isinstance(raw_client_assets, dict):
        raise UpdateError("Update manifest has no client asset map")
    client_assets: dict[str, str] = {}
    for platform_key, suffix in _CLIENT_ASSET_SUFFIXES.items():
        name = raw_client_assets.get(platform_key)
        expected_name = f"BridgeZX-{client_version}-{suffix}"
        if name != expected_name:
            raise UpdateError(
                f"Update manifest has no exact {platform_key} client asset"
            )
        if name not in assets:
            raise UpdateError(f"GitHub release is missing {name}")
        client_assets[platform_key] = name

    raw_servers = data.get("servers")
    if not isinstance(raw_servers, dict):
        raise UpdateError("Update manifest has no server map")
    servers: dict[str, ServerRelease] = {}
    for target, settings in _TARGETS.items():
        raw_server = raw_servers.get(target)
        if not isinstance(raw_server, dict):
            raise UpdateError(f"Update manifest has no {target} server component")
        server_version = raw_server.get("version")
        asset_name = raw_server.get("asset")
        if not isinstance(server_version, str):
            raise UpdateError(f"Update manifest has no {target} server version")
        version_key(server_version)
        expected_asset = f"{Path(settings[0]).stem}-{server_version}.bin"
        if asset_name != expected_asset or asset_name not in assets:
            raise UpdateError(f"GitHub release is missing exact {target} payload")
        package = raw_server.get("package")
        if "package" in raw_server:
            suffix = "ZX" if target == "classic" else "Next"
            if package != f"BridgeZX-{server_version}-{suffix}.zip" or package not in assets:
                raise UpdateError(f"GitHub release is missing exact {target} server package")
        servers[target] = ServerRelease(server_version, asset_name, package)

    return Release(
        release_version,
        assets,
        client=ClientRelease(client_version, client_assets),
        servers=servers,
        protocol=protocol,
    )


def fetch_latest_release(
    *, opener=_https_urlopen, timeout: float = REQUEST_TIMEOUT_S
) -> Release:
    """Fetch one release and expand its optional component manifest."""
    request = Request(
        RELEASE_URL,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "BridgeZX"},
    )
    response = _open(opener, request, timeout)
    try:
        version, assets = _parse_release_index(
            _read_bounded(response, MAX_RELEASE_JSON_BYTES)
        )
    finally:
        response.close()
    manifest_asset = assets.get(UPDATE_MANIFEST_NAME)
    if manifest_asset is None:
        legacy_assets = {
            settings[0]: assets[settings[0]]
            for settings in _TARGETS.values()
            if settings[0] in assets
        }
        return _legacy_release(version, legacy_assets)
    manifest_body = _download_asset_bytes(
        manifest_asset,
        opener=opener,
        timeout=timeout,
        limit=MAX_UPDATE_MANIFEST_BYTES,
    )
    return parse_update_manifest(
        manifest_body,
        release_version=version,
        assets=assets,
    )


def asset_for_target(release: Release, target: str) -> ReleaseAsset:
    try:
        default_name = _TARGETS[target][0]
    except KeyError as exc:
        raise UpdateError(f"Unknown update target: {target}") from exc
    server = release.servers.get(target, ServerRelease(release.version, default_name))
    name = server.package or server.asset
    try:
        return release.assets[name]
    except KeyError as exc:
        raise UpdateError(
            f"Release has no compatible {target} server payload ({name})"
        ) from exc


def asset_for_client(release: Release, platform_key: str) -> ReleaseAsset:
    if release.client is None:
        raise UpdateError("Release has no self-updating desktop client")
    try:
        name = release.client.assets[platform_key]
        return release.assets[name]
    except KeyError as exc:
        raise UpdateError(f"Release has no compatible {platform_key} client") from exc


def plan_updates(
    release: Release,
    current_client_version: str,
    *,
    current_protocol: str = WIRE_PROTOCOL,
    platform_key: str | None = None,
    server_target: str | None = None,
    server_version: str | None = None,
    server_protocol: str | None = None,
) -> UpdatePlan:
    """Select independent actions and enforce paired wire migrations."""
    selected_platform = platform_key or current_client_platform()
    client_newer = bool(
        release.client
        and version_key(release.client.version) > version_key(current_client_version)
    )
    client_available = False
    client_asset = None
    client_note = ""
    blocked_reason = ""
    if client_newer:
        if selected_platform is None:
            client_note = "This packaged client platform is not supported"
        else:
            try:
                client_asset = asset_for_client(release, selected_platform)
            except UpdateError as exc:
                client_note = str(exc)
            else:
                client_available = True

    server_asset = None
    server_available = False
    server_spec = release.servers.get(server_target or "")
    if server_spec is not None and server_version is not None:
        server_available = version_key(server_spec.version) > version_key(server_version)
        if server_available:
            try:
                server_asset = asset_for_target(release, server_target or "")
            except UpdateError as exc:
                blocked_reason = blocked_reason or str(exc)

    client_protocol_change = release.protocol != current_protocol
    if protocol_key(release.protocol) < protocol_key(current_protocol):
        blocked_reason = blocked_reason or "Protocol downgrades are not supported"
    if server_protocol and protocol_key(release.protocol) < protocol_key(
        server_protocol
    ):
        blocked_reason = blocked_reason or "Protocol downgrades are not supported"
    if client_protocol_change and server_target is None:
        blocked_reason = (
            blocked_reason
            or "Connect the Spectrum server to verify the paired protocol update"
        )
    if client_protocol_change and server_target and server_protocol is None:
        blocked_reason = (
            blocked_reason
            or "The connected server protocol capability could not be verified"
        )
    server_protocol_change = bool(
        server_target and server_protocol and release.protocol != server_protocol
    )
    paired = client_protocol_change and server_protocol_change
    if client_protocol_change and not client_available:
        blocked_reason = blocked_reason or client_note or (
            "Release protocol changed without a new client"
        )
    if server_protocol_change and not server_available:
        blocked_reason = blocked_reason or "Release protocol changed without a new server"
    if paired and (client_asset is None or server_asset is None):
        blocked_reason = blocked_reason or "Paired protocol update is incomplete"

    return UpdatePlan(
        release=release,
        client_current=current_client_version,
        client_platform=selected_platform,
        client_available=client_available,
        client_asset=client_asset,
        client_note=client_note,
        server_target=server_target,
        server_current=server_version,
        server_available=server_available,
        server_asset=server_asset,
        paired=paired,
        blocked_reason=blocked_reason,
    )


def download_release_asset(
    asset: ReleaseAsset,
    destination: Path,
    *,
    max_size: int,
    opener=_https_urlopen,
    timeout: float = REQUEST_TIMEOUT_S,
    download_progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> None:
    """Stream one digest-verified release asset to a local staging path."""
    if urlparse(asset.url).scheme.lower() != "https":
        raise UpdateError("Release asset URL must use HTTPS")
    if not 0 < asset.size <= max_size or not _DIGEST_RE.fullmatch(
        f"sha256:{asset.sha256}"
    ):
        raise UpdateError("Release asset metadata is invalid")
    response = _open(
        opener,
        Request(asset.url, headers={"User-Agent": "BridgeZX"}),
        timeout,
    )
    digest = hashlib.sha256()
    written = 0
    report_download = download_progress or (lambda _written, _total: None)
    try:
        if cancel and cancel():
            raise InterruptedError("Update cancelled")
        report_download(0, asset.size)
        with destination.open("wb") as stream:
            while written <= asset.size:
                if cancel and cancel():
                    raise InterruptedError("Update cancelled")
                try:
                    chunk = response.read(min(1024 * 1024, asset.size - written + 1))
                except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                    raise UpdateNetworkError(f"GitHub response failed: {exc}") from exc
                if not chunk:
                    break
                next_written = written + len(chunk)
                if next_written > asset.size:
                    raise UpdateError(
                        f"Downloaded {asset.name} exceeds GitHub's declared size"
                    )
                digest.update(chunk)
                stream.write(chunk)
                written = next_written
                report_download(written, asset.size)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        response.close()
    if written != asset.size:
        destination.unlink(missing_ok=True)
        raise UpdateError(
            f"Downloaded {written} bytes but GitHub declared {asset.size}"
        )
    if digest.hexdigest() != asset.sha256.lower():
        destination.unlink(missing_ok=True)
        raise UpdateError(f"{asset.name} SHA-256 digest does not match GitHub")


def _unpack_server_pair(archive: Path, target: str) -> tuple[Path, Path]:
    """Read only the two exact release members into caller-owned paths."""
    stem = "BRZX" if target == "classic" else "DOT/BRZXN"
    loader = archive.parent / "loader"
    payload = archive.parent / "BRZX"
    try:
        with zipfile.ZipFile(archive) as package:
            for name, path, limit in (
                (
                    stem,
                    loader,
                    0x2000 if target == "classic" else C.MAX_SINGLE_FILE_BYTES,
                ),
                (stem + ".BIN", payload, _TARGETS[target][1]),
            ):
                members = [
                    entry for entry in package.infolist() if entry.filename == name
                ]
                if len(members) != 1:
                    raise UpdateError(f"Server package must contain exactly one {name}")
                entry = members[0]
                if (
                    not 0 < entry.file_size <= limit
                    or entry.flag_bits & 1
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                    or entry.compress_type
                    not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                ):
                    raise UpdateError(f"Invalid server package member: {name}")
                with package.open(entry, "r") as src:
                    data = src.read(limit + 1)
                if len(data) != entry.file_size or len(data) > limit:
                    raise UpdateError(f"Invalid server package member size: {name}")
                path.write_bytes(data)
    except (
        zipfile.BadZipFile,
        EOFError,
        zlib.error,
        RuntimeError,
        NotImplementedError,
    ) as exc:
        raise UpdateError(f"Invalid server ZIP: {exc}") from exc
    return loader, payload


def apply_update(
    ip: str,
    release: Release,
    target: str,
    *,
    opener=_https_urlopen,
    timeout: float = REQUEST_TIMEOUT_S,
    progress: Callable[[str], None] | None = None,
    download_progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    active_sock: list | None = None,
    sender=send_queue,
) -> TransferResult:
    """Install the verified release pair, or the payload of a legacy release."""
    asset = asset_for_target(release, target)
    server = release.servers.get(target, ServerRelease(release.version, asset.name))
    report = progress or (lambda _message: None)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ("server.zip" if server.package else "BRZX")
        report(f"Downloading BridgeZX {server.version} for {target}…")
        download_release_asset(
            asset,
            path,
            opener=opener,
            timeout=timeout,
            cancel=cancel,
            max_size=MAX_SERVER_PACKAGE_BYTES
            if server.package
            else _TARGETS[target][1],
            download_progress=download_progress,
        )
        loader, payload = (
            _unpack_server_pair(path, target) if server.package else (None, path)
        )
        report("Server package verified" if server.package else "Payload verified")
        try:
            return send_server_update(
                ip,
                payload,
                loader=loader,
                target=target,
                progress=report,
                cancel=cancel,
                active_sock=active_sock,
                expected_version=server.version,
                expected_capabilities=frozenset({release.protocol}),
                sender=sender,
            )
        except ValueError as exc:
            raise UpdateError(str(exc)) from exc
