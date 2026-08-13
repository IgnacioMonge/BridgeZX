#!/usr/bin/env bash
# Compatibility launcher for installing an already-built macOS app.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
exec "$PYTHON" "$ROOT/scripts/build.py" --install-only "$@"
