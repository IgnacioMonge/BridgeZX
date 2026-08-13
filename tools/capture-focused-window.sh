#!/bin/zsh
# Capture the frontmost macOS window directly into the release asset folder.
# Intended to be run by the "BridgeZX: capture focused window" Shortcut.
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
destination="${script_dir:h}/assets/screenshots/release-1.1"
mkdir -p "$destination"
output="$destination/window-$(date '+%Y%m%d-%H%M%S').png"

helper="${TMPDIR:-/tmp}/bridgezx-capture-focused-window-id"
source="$script_dir/capture-focused-window-id.swift"

if [[ ! -x "$helper" || "$source" -nt "$helper" ]]; then
  /usr/bin/swiftc "$source" -o "$helper"
fi

window_id="$($helper)"
/usr/sbin/screencapture -x -l "$window_id" "$output"
printf '%s\n' "$output"
