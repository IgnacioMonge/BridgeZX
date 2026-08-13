#!/usr/bin/env bash
# Compatibility launcher. The cross-platform implementation lives in build.py.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
exec "$PYTHON" "$ROOT/scripts/build.py" "$@"
