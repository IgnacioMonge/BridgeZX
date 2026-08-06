#!/usr/bin/env bash
# Build BridgeZX.app for macOS (PyInstaller + .icns) and install for Spotlight.
# Always installs to /Applications/BridgeZX.app after a successful build.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3}"
VENV="${BRIDGEZX_VENV:-$ROOT/.venv}"
VENV_PYTHON="$VENV/bin/python"

INSTALL_DIR="${BRIDGEZX_INSTALL_DIR:-/Applications}"
INSTALL_APP="$INSTALL_DIR/BridgeZX.app"
DIST_DIR="$ROOT/dist.noindex"

if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "==> Creating virtual environment: $VENV"
  "$PYTHON" -m venv "$VENV"
fi
echo "==> Installing build dependencies"
"$VENV_PYTHON" -m pip install -q -c "$ROOT/build-constraints.txt" -e ".[dev]"

RES="$ROOT/bridgezx/gui/resources"
ICONSET="$ROOT/build/BridgeZX.iconset"
ICNS="$ROOT/build/BridgeZX.icns"
mkdir -p "$ROOT/build" "$ICONSET"
BUILD_INFO="$ROOT/build/generated/build_info.json"
"$VENV_PYTHON" "$ROOT/scripts/write-build-info.py" "$BUILD_INFO"
VERSION="$("$VENV_PYTHON" -c 'from bridgezx import __version__; print(__version__)')"

copy_icon() {
  local size="$1" out="$2"
  local src="$RES/icon_${size}.png"
  if [[ -f "$src" ]]; then
    cp "$src" "$ICONSET/$out"
  else
    sips -z "$size" "$size" "$RES/app_icon.png" --out "$ICONSET/$out" >/dev/null
  fi
}

echo "==> Building .icns"
copy_icon 16 icon_16x16.png
copy_icon 32 icon_32x32.png
copy_icon 32 icon_16x16@2x.png
copy_icon 64 icon_32x32@2x.png
copy_icon 128 icon_128x128.png
copy_icon 256 icon_128x128@2x.png
copy_icon 256 icon_256x256.png
copy_icon 512 icon_256x256@2x.png
copy_icon 512 icon_512x512.png
sips -z 1024 1024 "$RES/icon_512.png" --out "$ICONSET/icon_512x512@2x.png" >/dev/null 2>&1 || \
  sips -z 1024 1024 "$RES/app_icon.png" --out "$ICONSET/icon_512x512@2x.png" >/dev/null
iconutil -c icns "$ICONSET" -o "$ICNS"
echo "    $ICNS"

echo "==> PyInstaller"
"$VENV_PYTHON" -m PyInstaller \
  --noconfirm --clean --windowed \
  --specpath "$ROOT/build" \
  --distpath "$DIST_DIR" \
  --name BridgeZX \
  --icon "$ICNS" \
  --paths "$ROOT" \
  --exclude-module PySide6.QtNetwork \
  --add-data "$RES:bridgezx/gui/resources" \
  --add-data "$BUILD_INFO:bridgezx/gui/resources" \
  --hidden-import bridgezx \
  --hidden-import bridgezx.gui \
  --hidden-import bridgezx.gui.app \
  --osx-bundle-identifier com.bridgezx.client \
  "$ROOT/run_gui.py"

APP="$DIST_DIR/BridgeZX.app"
if [[ ! -d "$APP" ]]; then
  echo "error: BridgeZX.app not produced in dist.noindex/" >&2
  ls -la "$DIST_DIR" || true
  exit 1
fi
plutil -replace CFBundleShortVersionString -string "$VERSION" "$APP/Contents/Info.plist"
plutil -insert CFBundleVersion -string "$VERSION" "$APP/Contents/Info.plist"
[[ "$(plutil -extract CFBundleShortVersionString raw "$APP/Contents/Info.plist")" == "$VERSION" ]]

echo "==> Installing for Spotlight: $INSTALL_APP"
mkdir -p "$INSTALL_DIR"
rm -rf "$INSTALL_APP"
# ditto preserves resource forks / code signatures better than cp -R
ditto "$APP" "$INSTALL_APP"
# Clear quarantine so first launch is less painful (unsigned local build)
xattr -dr com.apple.quarantine "$INSTALL_APP" 2>/dev/null || true
# Nudge Launch Services / Spotlight
touch "$INSTALL_APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$INSTALL_APP" 2>/dev/null || true
mdimport "$INSTALL_APP" 2>/dev/null || true

echo "==> OK"
echo "    build:  $APP"
echo "    install: $INSTALL_APP"
echo "    Spotlight: type “BridgeZX” (may take a few seconds to index)"
echo "    open: open \"$INSTALL_APP\""
