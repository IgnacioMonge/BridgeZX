#!/usr/bin/env python3
"""Generate the release asset consumed by BridgeZX component updaters."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from bridgezx.versions import (
    CLIENT_VERSION,
    RELEASE_VERSION,
    SERVER_VERSION,
    WIRE_PROTOCOL,
)


def manifest() -> dict[str, object]:
    return {
        "schema": 1,
        "release": RELEASE_VERSION,
        "protocol": WIRE_PROTOCOL,
        "client": {
            "version": CLIENT_VERSION,
            "assets": {
                "windows-x64": f"BridgeZX-{CLIENT_VERSION}-Windows-x64.zip",
                "linux-x86_64": f"BridgeZX-{CLIENT_VERSION}-Linux-x86_64.tar.gz",
                "macos-arm64": f"BridgeZX-{CLIENT_VERSION}-macOS-arm64.zip",
                "macos-x86_64": f"BridgeZX-{CLIENT_VERSION}-macOS-x86_64.zip",
            },
        },
        "servers": {
            "classic": {
                "version": SERVER_VERSION,
                "asset": f"brzx-{SERVER_VERSION}.bin",
                "package": f"BridgeZX-{SERVER_VERSION}-ZX.zip",
            },
            "next": {
                "version": SERVER_VERSION,
                "asset": f"brzxn-{SERVER_VERSION}.bin",
                "package": f"BridgeZX-{SERVER_VERSION}-Next.zip",
            },
        },
    }


def main() -> int:
    if len(sys.argv) not in {2, 3}:
        raise SystemExit("usage: write-update-manifest.py OUTPUT [ASSETS_DIR]")
    output = Path(sys.argv[1])
    data = manifest()
    if len(sys.argv) == 3:
        assets_dir = Path(sys.argv[2])
        client = data["client"]
        servers = data["servers"]
        assert isinstance(client, dict) and isinstance(servers, dict)
        names = list(client["assets"].values()) + [
            component[key] for component in servers.values() for key in ("asset", "package")
        ]
        missing = sorted(name for name in names if not (assets_dir / name).is_file())
        if missing:
            raise SystemExit(f"missing release assets: {', '.join(missing)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
