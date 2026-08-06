"""Fetch and apply digest-verified BridgeZX server release payloads."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from . import constants as C
from .transfer import TransferResult, send_queue, validate_server_payload


RELEASE_URL = "https://api.github.com/repos/IgnacioMonge/BridgeZX/releases/latest"
REQUEST_TIMEOUT_S = 10.0
MAX_RELEASE_JSON_BYTES = 256 * 1024
_VERSION_RE = re.compile(r"v?(\d+(?:\.\d+)+)\Z")
_DIGEST_RE = re.compile(r"sha256:([0-9a-fA-F]{64})\Z")
_TARGETS = {
    "classic": ("brzx.bin", b"BRX1", C.BRZX_PAYLOAD_MAX_BYTES),
    "next": ("brzxn.bin", b"BRN1", C.BRZXN_PAYLOAD_MAX_BYTES),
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


@dataclass(frozen=True)
class UpdateCheck:
    available: bool
    current_version: str
    release: Release


def version_key(version: str) -> tuple[int, ...]:
    """Parse a stable numeric version and normalize insignificant trailing zeroes."""
    match = _VERSION_RE.fullmatch(version.strip())
    if not match:
        raise UpdateError(f"Unsupported release version: {version!r}")
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _read_bounded(response, limit: int) -> bytes:
    try:
        body = response.read(limit + 1)
    except (URLError, TimeoutError, OSError) as exc:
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
    except (URLError, TimeoutError, OSError) as exc:
        raise UpdateNetworkError(f"GitHub request failed: {exc}") from exc


def parse_release(
    body: bytes,
    *,
    require_assets: bool = True,
    target: str | None = None,
) -> Release:
    """Validate the subset of GitHub release JSON needed for server updates."""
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
    expected = {
        settings[0]: asset_target
        for asset_target, settings in _TARGETS.items()
        if target is None or target == asset_target
    }
    for raw in raw_assets:
        if not isinstance(raw, dict) or raw.get("name") not in expected:
            continue
        name = raw["name"]
        if name in assets:
            raise UpdateError(f"GitHub release contains duplicate {name} assets")
        target = expected[name]
        _asset_name, _signature, max_size = _TARGETS[target]
        url = raw.get("browser_download_url")
        size = raw.get("size")
        digest = raw.get("digest")
        if not isinstance(url, str) or urlparse(url).scheme.lower() != "https":
            raise UpdateError(f"{name} has no HTTPS download URL")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= max_size:
            raise UpdateError(f"{name} has an invalid size")
        if not isinstance(digest, str) or not (match := _DIGEST_RE.fullmatch(digest)):
            raise UpdateError(f"{name} has no valid SHA-256 digest")
        assets[name] = ReleaseAsset(name, url, size, match.group(1).lower())

    missing = sorted(set(expected) - set(assets))
    if missing and require_assets:
        raise UpdateError(f"GitHub release has no compatible asset: {', '.join(missing)}")
    return Release(tag.removeprefix("v"), assets)


def check_latest_release(
    current_version: str | None,
    *,
    target: str | None = None,
    opener=urlopen,
    timeout: float = REQUEST_TIMEOUT_S,
) -> UpdateCheck:
    request = Request(
        RELEASE_URL,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "BridgeZX"},
    )
    response = _open(opener, request, timeout)
    try:
        release = parse_release(
            _read_bounded(response, MAX_RELEASE_JSON_BYTES),
            require_assets=False,
            target=target,
        )
    finally:
        response.close()
    available = current_version is None or (
        version_key(release.version) > version_key(current_version)
    )
    if available:
        expected = (
            {_TARGETS[target][0]}
            if target in _TARGETS
            else {settings[0] for settings in _TARGETS.values()}
        )
        missing = sorted(expected - release.assets.keys())
        if missing:
            raise UpdateError(
                f"GitHub release has no compatible asset: {', '.join(missing)}"
            )
    return UpdateCheck(available, current_version or "unknown", release)


def asset_for_target(release: Release, target: str) -> ReleaseAsset:
    try:
        name = _TARGETS[target][0]
    except KeyError as exc:
        raise UpdateError(f"Unknown update target: {target}") from exc
    try:
        return release.assets[name]
    except KeyError as exc:
        raise UpdateError(f"Release has no compatible {target} server payload") from exc


def _download_payload(
    asset: ReleaseAsset,
    target: str,
    destination: Path,
    *,
    opener,
    timeout: float,
) -> None:
    expected_name, signature, max_size = _TARGETS[target]
    if asset.name != expected_name:
        raise UpdateError(f"{asset.name} is not the {target} server payload")
    if urlparse(asset.url).scheme.lower() != "https":
        raise UpdateError("Server payload URL must use HTTPS")
    if not 0 < asset.size <= max_size or not _DIGEST_RE.fullmatch(
        f"sha256:{asset.sha256}"
    ):
        raise UpdateError("Server payload metadata is invalid")

    response = _open(
        opener,
        Request(asset.url, headers={"User-Agent": "BridgeZX"}),
        timeout,
    )
    try:
        payload = _read_bounded(response, asset.size)
    finally:
        response.close()
    if len(payload) != asset.size:
        raise UpdateError(
            f"Downloaded {len(payload)} bytes but GitHub declared {asset.size}"
        )
    if hashlib.sha256(payload).hexdigest() != asset.sha256.lower():
        raise UpdateError("Server payload SHA-256 digest does not match GitHub")
    destination.write_bytes(payload)
    validate_server_payload(destination)
    if payload[3:7] != signature:
        raise UpdateError(f"Downloaded payload is for the wrong target ({target})")


def apply_update(
    ip: str,
    release: Release,
    target: str,
    *,
    opener=urlopen,
    timeout: float = REQUEST_TIMEOUT_S,
    progress: Callable[[str], None] | None = None,
    sender=send_queue,
) -> TransferResult:
    """Download, validate, stage as BRZX, send once, then always remove the stage."""
    asset = asset_for_target(release, target)
    report = progress or (lambda _message: None)
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / "BRZX"
        report(f"Downloading BridgeZX {release.version} for {target}…")
        _download_payload(asset, target, staged, opener=opener, timeout=timeout)
        report("Payload verified; applying update…")
        return sender(
            ip,
            [staged],
            progress=report,
            expected_target=target,
            expected_version=release.version,
        )
