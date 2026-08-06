#!/usr/bin/env bash
# Install existing dist.noindex/BridgeZX.app into /Applications (Spotlight).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/dist.noindex/BridgeZX.app"
INSTALL_DIR="${BRIDGEZX_INSTALL_DIR:-/Applications}"
INSTALL_APP="$INSTALL_DIR/BridgeZX.app"

if [[ ! -d "$APP" ]]; then
  echo "error: $APP not found — run scripts/build-mac-app.sh first" >&2
  exit 1
fi

mkdir -p "$INSTALL_DIR"
rm -rf "$INSTALL_APP"
ditto "$APP" "$INSTALL_APP"
xattr -dr com.apple.quarantine "$INSTALL_APP" 2>/dev/null || true
touch "$INSTALL_APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$INSTALL_APP" 2>/dev/null || true
mdimport "$INSTALL_APP" 2>/dev/null || true
echo "Installed: $INSTALL_APP"
echo "Open: open \"$INSTALL_APP\""
