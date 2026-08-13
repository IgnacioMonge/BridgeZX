# BridgeZX 1.1 screenshots

- `classic/` — ZX-Uno server, `BRZX` payload, deterministic 8.3 aliases.
- `next/` — TBBlue server, `BRZXN` payload, native long names.
- `desktop/` — Qt client on Windows, macOS and Linux.

## Desktop client

Captured on real hardware against a Spectrum on the LAN, so these are ordinary
window screenshots at each platform's native size. The macOS image keeps its
alpha channel for the rounded window corners; the rest are opaque.

| Capture | Shows |
|---|---|
| `macos-queue-of-999-files-ready` | The 999-file ceiling loaded as one operation, with the `On Spectrum` name column |
| `windows-transfer-in-progress` | Live transfer: per-file status, 16.3 KB/s, ETA and cancel |
| `linux-folder-scan-summary` | Folder scan reporting what was queued and what was skipped |
| `windows-about-and-version` | About dialog with version, build and credits |
| `windows-update-check-up-to-date` | Component update check for client and connected server |

## Spectrum servers

Captured on 2026-08-13 with ZEsarUX 13.0 driven by the ZXESPEmu launchers
`BridgeZX Classic v1.1.1` and `BridgeZX Next v1.1.1`. Each launcher rebuilds
the server from `server/` and stages the fresh payload, so every screen shows
the current tree.

- ESP transport: ZXESPEmu simulated loopback at `127.0.0.1:6144`.
- Every image is the emulator's own framebuffer cropped to the native
  512×384 Spectrum display area. No filtering or fractional scaling was
  applied; the Classic frame is a 2× nearest-neighbour upscale of its
  256×192 paper area, and the Next frame is already 512×384.

### How they were produced

`tools/capture.py` runs the real client transfer engine against the emulated
server and pulls each frame through the ZEsarUX remote protocol
(`save-screen`), so no window screenshot or manual crop is involved:

```sh
open -a "$HOME/Applications/ZXESPEmu/BridgeZX Classic v1.1.1.app"
client/.venv/bin/python tools/capture.py classic idle multidir longnames \
    crc bulk eta update
```

Two emulator behaviours had to be corrected for the readouts to be truthful:

- **CPU clock.** ZEsarUX boots ZX-Uno at 14 MHz and TBBlue at 28 MHz. The host
  cannot sustain the UART poll loop at those speeds, so the emulated 50 Hz
  clock drifts to 12 Hz and 10 Hz and every on-screen speed and ETA inflates by
  the same factor. Both machines are put at 3.5 MHz, where they hold a true
  50 Hz and the server still clears 18 KB/s.
- **Transfer rate.** The loopback transport is far faster than real hardware.
  The payload is paced to measured hardware throughput — 6 KB/s on Classic,
  19 KB/s on Next — against the emulated 50 Hz clock the server itself uses,
  so `VEL`, `ETA` and the final `AVG` match what a user really sees.

Queue sizes are scaled per target. These captures were taken from the server
build at `aea4305`, where `VEL` and `ETA` only refreshed once the *current* file
had run for a whole emulated second and moved at least 1 KiB, so a queue of
sub-second files froze both readouts. `5831648` since replaced that gate with a
first sample at about 100 ms, so a re-capture no longer needs the larger files.

### What each capture shows

Twelve captures per target, selected from a larger run for a populated queue
view and live `VEL`/`ETA` readouts. Captures with truncated names, near-empty
screens or duplicate end states were discarded.

| Capture | Shows |
|---|---|
| `00-server-ready-waiting-for-files` | Server started, listening on `6144` |
| `multidir-*` | 12 files across 15 remote directories, punctuation-heavy names |
| `longnames-*` | The same queue on both targets: 8.3 aliases vs native long names |
| `bulk-01…04` | 101 files over 12 directories, split into contiguous 99-file batches |
| `eta-*` | Multi-megabyte queue with the operation-wide ETA and speed |
| `crc-01-rejected-file-queue-continues` | One rejected file; the queue carries on |
| `update-01-receiving-new-server-payload` | Remote payload autoupdate in progress |

`bulk-03-preparing-next-batch` is the transition between the two BRXQ v3
manifests of a single logical 101-file operation.

The two targets differ where their strengths do. Classic keeps two extra
`multidir-` progress views, because at 64 columns its 8.3 aliases always fit;
Next keeps two extra `longnames-` views instead, since the same queue would
show mid-name ellipses on its longest entries.

`longnames-01-long-names-and-directories` exists for both targets from the
same source queue and is the direct 8.3-versus-long-name comparison.
