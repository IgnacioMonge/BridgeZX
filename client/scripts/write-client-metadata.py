#!/usr/bin/env python3
"""Write the marker used to validate a staged packaged client."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from bridgezx.versions import CLIENT_VERSION, WIRE_PROTOCOL


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: write-client-metadata.py OUTPUT")
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {"schema": 1, "version": CLIENT_VERSION, "protocol": WIRE_PROTOCOL},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
