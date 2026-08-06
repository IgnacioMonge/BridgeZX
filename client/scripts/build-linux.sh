#!/usr/bin/env bash
# Build the BridgeZX desktop client for Linux with PyInstaller.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3}"
VENV="${BRIDGEZX_VENV:-$ROOT/.venv}"
VENV_PYTHON="$VENV/bin/python"

if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "==> Creating virtual environment: $VENV"
  if ! "$PYTHON" -m venv "$VENV"; then
    echo "error: Python venv support is unavailable." >&2
    echo "Install python3-venv (Debian/Ubuntu) and run this script again." >&2
    exit 1
  fi
fi

if ! "$VENV_PYTHON" -m pip --version >/dev/null 2>&1; then
  echo "error: pip is unavailable in $VENV." >&2
  echo "Recreate the environment after installing python3-venv." >&2
  exit 1
fi

echo "==> Installing build dependencies"
"$VENV_PYTHON" -m pip install -q -c "$ROOT/build-constraints.txt" -e ".[dev]"

RES="$ROOT/bridgezx/gui/resources"
mkdir -p "$ROOT/build"
BUILD_INFO="$ROOT/build/generated/build_info.json"
"$VENV_PYTHON" "$ROOT/scripts/write-build-info.py" "$BUILD_INFO"

echo "==> Building Linux application"
"$VENV_PYTHON" -m PyInstaller \
  --noconfirm --clean --windowed \
  --name BridgeZX \
  --icon "$RES/app_icon.png" \
  --paths "$ROOT" \
  --specpath "$ROOT/build" \
  --exclude-module PySide6.QtNetwork \
  --add-data "$RES:bridgezx/gui/resources" \
  --add-data "$BUILD_INFO:bridgezx/gui/resources" \
  --hidden-import bridgezx.gui.app \
  "$ROOT/run_gui.py"

APP="$ROOT/dist/BridgeZX/BridgeZX"
if [[ ! -x "$APP" ]]; then
  echo "error: executable not found: $APP" >&2
  exit 1
fi

echo "==> OK"
echo "    executable: $APP"
echo "    run: $APP"
