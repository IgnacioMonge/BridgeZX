"""Independently releasable BridgeZX component versions."""

# The GitHub release train. A tag must match this value.
RELEASE_VERSION = "1.3.0"

# Desktop package/PyInstaller bundle version.
CLIENT_VERSION = "1.3.0"

# Version of the loader/payload pair advertised by each Spectrum server.
SERVER_VERSION = "1.3.0"

# Compatibility capability shared by client and server release artifacts.
WIRE_PROTOCOL = "q3"

import re

_VERSION_RE = re.compile(r"v?(\d+(?:\.\d+)+)\Z")


def version_key(version: str) -> tuple[int, ...]:
    """Parse a stable numeric version and normalize insignificant trailing zeroes."""
    match = _VERSION_RE.fullmatch(version.strip())
    if not match:
        raise ValueError(f"Unsupported release version: {version!r}")
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)
