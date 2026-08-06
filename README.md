<p align="center">
  <img src="assets/branding/bridgezx-logo.png" alt="BridgeZX" width="760">
</p>

<p align="center">
  Wireless multi-file transfer for classic ZX Spectrum and Spectrum Next.<br>
  Native Qt desktop clients for Windows, macOS and Linux.
</p>

<p align="center">
  <strong>Current release: 1.0</strong> ·
  <a href="READMEsp.md">Español</a> ·
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest">Downloads</a> ·
  <a href="CHANGELOG.md">Detailed changelog</a>
</p>

# BridgeZX 1.0 — Twin Spectrum

BridgeZX copies files over Wi-Fi from a computer directly to the SD card used
by a ZX Spectrum. A small Z80 server runs on the Spectrum, talks to an ESP AT
Wi-Fi interface and writes through esxDOS/NextZXOS. The desktop application
provides one Qt interface on Windows, macOS and Linux; the Python CLI uses the
same transfer engine.

Version 1.0 adds two independently built Spectrum servers, the multiplatform
Qt client, configurable destination directories and remote server payload
updates with staged activation and rollback. The Spectrum Next server ships as
an experimental target in its own package, separate from the default Classic
build.

## What ships in 1.0

| Component | Target | Release package |
|---|---|---|
| Classic server | ZX Spectrum with divMMC/ZX-Uno UART | `BridgeZX-1.0-ZX.zip` |
| Next server (experimental) | ZX Spectrum Next | `BridgeZX-1.0-Next.zip` |
| Qt client | Windows x64 | `BridgeZX-1.0-Windows-x64.zip` |
| Qt client | Linux x86_64 | `BridgeZX-1.0-Linux-x86_64.tar.gz` |
| Qt client | macOS Apple Silicon | `BridgeZX-1.0-macOS-arm64.zip` |
| Qt client | macOS Intel | `BridgeZX-1.0-macOS-x86_64.zip` |

The release also includes raw `brzx.bin` and `brzxn.bin` payloads for in-app
autoupdate.

The Classic and Next server files are target-specific. Do not mix `BRZX*` and
`BRZXN*` files.

## Highlights

- Dedicated **Classic ZX** and experimental **Spectrum Next** servers, each with its own
  loader, payload signature, UART driver and verified memory layout.
- One **PySide6/Qt 6 desktop client** for Windows, macOS and Linux.
- Multi-file and folder queues with drag and drop, sorting, reordering,
  per-file results, total progress, speed and ETA.
- **Destination directory argument** on the Spectrum command line. BridgeZX
  can enter an existing directory or create one missing leaf directory.
- **Remote payload autoupdate** for both targets. Updates are validated,
  staged as `.NEW`, boot-tested and committed with `.BAK` recovery.
- LAIN v2 queue manifest, Spectrum-safe 8.3 names, CRC-16/CCITT per file and
  explicit `OK`/`ER` outcomes.
- Network autowakeup after a completed transfer and bounded recovery after
  cancellation, malformed input, socket closure or ESP reset.
- A 64-column Spectrum queue display with current-file progress, CRC result
  markers and a final files/errors/size/time/speed summary.

## Screenshots

### Desktop client

| Windows | Linux | macOS |
|---|---|---|
| <img src="assets/screenshots/desktop-windows.png" alt="BridgeZX on Windows" width="320"> | <img src="assets/screenshots/desktop-linux.jpg" alt="BridgeZX on Linux" width="320"> | <img src="assets/screenshots/desktop-macos.jpg" alt="BridgeZX on macOS" width="320"> |

### Spectrum servers

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic ZX transfer](assets/screenshots/spectrum-classic-transfer.jpg) | ![Spectrum Next transfer](assets/screenshots/spectrum-next-transfer.jpg) |
| ![Classic ZX completed transfer](assets/screenshots/spectrum-classic-complete.jpg) | ![Spectrum Next completed transfer](assets/screenshots/spectrum-next-complete.jpg) |

## Requirements

### Spectrum side

- **Classic:** compatible ZX Spectrum, esxDOS storage and the supported
  divMMC/ZX-Uno UART path connected to an ESP8266/ESP AT Wi-Fi module.
- **Next (experimental):** ZX Spectrum Next with NextZXOS/esxDOS and its supported ESP UART
  path.
- The computer and Spectrum must be able to reach each other over TCP. The
  default BridgeZX port is `6144`.

### Desktop side

- Use a prebuilt release package, or Python 3.10+ to run from source.
- On Debian, Ubuntu or Linux Mint, install the X11 runtime dependency with
  `sudo apt install libxcb-cursor0`.
- The release applications are unsigned and not notarized. If blocked, use
  **More info → Run anyway** in Windows SmartScreen, or Control-click the macOS
  app and choose **Open**.

## Quick start

### 1. Install the Spectrum server

For a **Classic ZX**, copy both files from `BridgeZX-1.0-ZX.zip` to `/BIN`:

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Start it with:

```basic
.brzx
```

For an experimental **Spectrum Next**, copy both files from `BridgeZX-1.0-Next.zip`:

```text
/BIN/BRZXN
/BIN/BRZXN.BIN
```

Start it with:

```basic
.brzxn
```

For the first 1.0 install, replace both the loader and the payload. Later remote
updates normally replace only the payload.

### 2. Run the desktop client

Download the package for your operating system, extract it and run:

- Windows: `BridgeZX.exe`
- Linux: `BridgeZX`
- macOS: `BridgeZX.app`

Enter the Spectrum IP, add files or folders, wait for **Connected**, then press
**Send**. The client normalizes destination names to Spectrum-safe 8.3 names
and reports each file independently.

## Port and destination directory

Both Spectrum commands accept:

```text
.brzx  [port] [directory]
.brzxn [port] [directory]
```

Examples:

```basic
.brzx
.brzx 7000
.brzx /GAMES
.brzx 7000 /GAMES
.brzxn 6144 /DOWNLOADS
```

Rules:

- The default port is `6144`; an invalid numeric port keeps that default.
- The directory is one token without spaces and must stay on the current
  drive; drive-qualified paths containing `:` are rejected.
- Existing absolute or relative directories are accepted.
- If the directory does not exist, BridgeZX creates that one leaf directory.
  Its parent must already exist.
- With no directory argument, files are written to the current directory.
- System/temp paths and the live `/BIN/BRZX*.BIN` payload location are
  protected from normal transfers.

Use the same custom port on the client:

```bash
bridgezx --port 7000 send 192.168.0.124 game.tap
```

## Remote server update

### From the published GitHub release

Start the Spectrum server, enter its IP in the desktop client, then click the
BridgeZX banner to open **About BridgeZX** and choose **Check Updates**. On
Windows, Linux and macOS the entry point is the same banner.

The client probes the running server, identifies Classic or Next and its
version, checks the latest stable release in the `BridgeZX` GitHub repository,
downloads the matching `brzx.bin` or `brzxn.bin`, verifies its GitHub SHA-256
digest, target signature and size, then installs it and confirms the restarted
server. A legacy server that cannot identify itself asks you to choose
**ZX/classic** or **Next** for this one-time bootstrap.

This updates the server payload only. For the first 1.0 installation, or any
release that changes the loader/layout, copy both Spectrum files manually.

### With a local payload from the CLI

Install the Python client from the source tree, build or download the matching
payload, and run:

```bash
cd client
python3 -m pip install -e .
python3 -m bridgezx update --target classic 192.168.0.200 ../server/build/brzx.bin
python3 -m bridgezx update --target next 192.168.0.124 ../server/build/next/brzxn.bin
```

The updater validates the target signature and declared payload length before
sending. The Spectrum writes a staged `.NEW` file, warm-boots it, commits it
only after the first readiness probe and retains a recoverable `.BAK` path.
Autoupdate does not replace the small loader; install both files manually when
the release notes require a loader/layout change.

## Command-line client

```bash
cd client
python3 -m pip install -e .

bridgezx probe 192.168.0.200
bridgezx send 192.168.0.200 game.tap extras/
bridgezx history
bridgezx gui
```

The GUI and CLI share queue validation, name conversion, CRC, manifest and TCP
code. There are no separate protocol implementations per operating system.

## Build from source

Development happens in
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv); public releases
are published from
[`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).

Server requirements: GNU Make and `sjasmplus`.

```bash
make -C server
make -C server next-poc
```

Desktop client:

```bash
cd client
python3 -m pip install -e ".[dev]"
python3 -m bridgezx gui
```

Platform packages:

```text
Windows: pwsh -File client/scripts/build-win.ps1
Linux:   bash client/scripts/build-linux.sh
macOS:   bash client/scripts/build-mac-app.sh
```

GitHub Actions builds the four server files and native Qt packages for Windows
x64, Linux x86_64, macOS arm64 and macOS x86_64. A `v1.0` tag publishes them
with [`RELEASE_NOTES.md`](RELEASE_NOTES.md).

## Limits and safety

- Maximum queue length: 99 files.
- Maximum file size: 2 MiB per file.
- A CRC failure rejects that file but does not corrupt later queue entries.
- The client distinguishes timeout, peer closure, socket error, cancellation
  and an outcome that became unknown after all bytes were submitted.
- Hardware speed depends on UART, ESP firmware, Wi-Fi and SD-card behavior.
  Automated tests do not replace validation on real Spectrum hardware.

## Credits and license

BridgeZX is based on the LAIN transfer protocol by
[Alex Nihirash](https://github.com/nihirash/Lain).

Copyright © 2025-2026 M. Ignacio Monge García. Released under the
[MIT License](LICENSE).
