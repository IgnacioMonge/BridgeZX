#!/usr/bin/env bash
# Compatibility launcher. It preserves the historical macOS install action.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
for arg in "$@"; do
  if [[ "$arg" == "--install-only" ]]; then
    exec "$PYTHON" "$ROOT/scripts/build.py" "$@"
  fi
done
exec "$PYTHON" "$ROOT/scripts/build.py" --install "$@"
