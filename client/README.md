# BridgeZX 1.2.0 client — Blazing Star

[Español](READMEsp.md) · [Main BridgeZX guide](../README.md) · [Downloads](https://github.com/IgnacioMonge/BridgeZX/releases/latest)

The BridgeZX client sends files and folders over Wi-Fi to a Classic ZX
Spectrum or Spectrum Next running the matching BridgeZX server. The Qt
desktop application and the Python command line use the same transfer
engine on Windows, macOS and Linux.

## Contents

1. [Install](#1-install)
2. [Desktop application](#2-desktop-application)
3. [Updates](#3-updates)
4. [Command line](#4-command-line)
5. [Names and limits](#5-names-and-limits)
6. [Build a native package](#6-build-a-native-package)
7. [Tests](#7-tests)
8. [Technical notes](#8-technical-notes)

## 1. Install

Download and extract the package for your system:

| System | Release file | Run |
|---|---|---|
| Windows x64 | `BridgeZX-<version>-Windows-x64.zip` | `BridgeZX.exe` |
| Linux x86_64 | `BridgeZX-<version>-Linux-x86_64.tar.gz` | `BridgeZX` |
| macOS Apple Silicon | `BridgeZX-<version>-macOS-arm64.zip` | `BridgeZX.app` |
| macOS Intel | `BridgeZX-<version>-macOS-x86_64.zip` | `BridgeZX.app` |

The published applications are not signed. Windows SmartScreen may ask
for **More info → Run anyway**. On macOS, Control-click the application
and choose **Open**.

On Debian, Ubuntu or Linux Mint, install the Qt X11 runtime library
before the first launch:

```bash
sudo apt install libxcb-cursor0
```

To run the client from source, use Python 3.10 or newer:

```bash
cd client
python3 -m pip install -e ".[gui]"
python3 -m bridgezx gui
```

The `gui` extra installs PySide6. The base package keeps the command-line
client on the Python standard library.

## 2. Desktop application

Start the matching BridgeZX server on the Spectrum. Type its IP address
in the client, add files or folders (or drop them on the queue), wait
until the status says the Spectrum is ready, then press **Send queue**.

If a Next uses legacy ESP firmware, the client reports **legacy ESP firmware
compatibility mode** and automatically uses its matching paced transfer path.

After a successful probe, the banner shows a cropped studio image of the
detected Classic or Next. Changing the IP, disconnecting or a failed probe
restores the colour mosaic. The short fade does not interrupt the queue.

![Windows client with a Classic queue ready](../assets/screenshots/release-1.1.2/desktop/windows-classic-queue-ready.png)

*A prepared Classic queue before sending.*

The **On Spectrum** column shows the exact path that will be written to
the SD card. Classic uses deterministic 8.3 aliases. Next keeps the
adapted long ASCII spelling and adds a suffix only when two names would
otherwise collide.

One send can contain up to 999 files. The Spectrum treats it as a single
operation, with continuous numbering, combined totals and one final summary.

| Windows to Classic ZX | Windows to Spectrum Next |
|---|---|
| ![Windows client downloading to a Classic ZX](../assets/screenshots/release-1.1.2/desktop/windows-classic-transfer-in-progress.png) | ![Windows client downloading to a Spectrum Next](../assets/screenshots/release-1.1.2/desktop/windows-next-transfer-in-progress.png) |

*The detected machine appears in the banner while the queue shows each file,
its adapted Spectrum path and result.*

| Linux transfer | Linux after cancellation |
|---|---|
| ![Linux client during a transfer](../assets/screenshots/release-1.1.2/desktop/linux-transfer-in-progress.png) | ![Linux client after cancelling a transfer](../assets/screenshots/release-1.1.2/desktop/linux-transfer-cancelled.png) |

*Cancellation leaves the server ready and the queue available for another
send.*

On Next, BREAK cancels an active transfer and the client reports that the
Spectrum initiated the cancellation. BREAK while the server is idle returns
to NextZXOS instead.

Closing the application during an active transfer asks for confirmation.
Choosing **No** leaves the window and transfer running; choosing **Yes**
cancels safely and exits.

When you add a folder, BridgeZX reports what it queued and what it left
out, including empty files, files over the size limit, hidden items and
version-control directories. You can add several folders in one dialog.
A problem with one file does not cancel the remaining queue.

| macOS folder scan | macOS transfer | About during transfer |
|---|---|---|
| ![macOS folder scan summary](../assets/screenshots/release-1.1.2/desktop/macos-folder-scan-summary.png) | ![macOS client during a transfer](../assets/screenshots/release-1.1.2/desktop/macos-transfer-in-progress.png) | ![BridgeZX About dialog during a macOS transfer](../assets/screenshots/release-1.1.2/desktop/macos-about-during-transfer.png) |

*Folder analysis reports every omission before sending. About can be opened
without stopping the active transfer.*

## 3. Updates

Click the BridgeZX banner to open **About BridgeZX**, then choose
**Check Updates**. The dialog can update the packaged desktop client,
the connected Spectrum server or both. It only offers components that
are newer; protocol changes are offered as a paired update when both
sides must change.

Downloads are verified with SHA-256. Packaged clients stage a complete
replacement, keep the old bundle until the new application starts, and
roll back after a failed startup. POSIX bundles are exchanged atomically;
Windows records a RunOnce recovery transaction before renaming. A copy
running from source is never overwritten; the dialog points to the
packaged download instead.

BRXQ v3 uploads check the target and payload integrity, but they do not
authenticate the sender. Keep the Spectrum server on a trusted LAN. Proper
authentication requires a future protocol revision and secure key
provisioning, not a shared static token.

A Spectrum server update replaces only `BRZX.BIN` or `BRZXN.BIN`. The server
stages the new payload as `.NEW`, starts it and keeps a `.BAK` copy for
recovery. Install both the loader and the payload manually on the first
installation, when moving from 1.0 to 1.1, when moving Next to 1.2.0, or
whenever the release notes say that the loader or memory layout changed.

To send a local server build from the command line:

```bash
cd client
python3 -m bridgezx update --target classic 192.168.0.200 ../server/build/brzx.bin
python3 -m bridgezx update --target next    192.168.0.124 ../server/build/next/brzxn.bin
```

## 4. Command line

Install the base package if you only need the CLI:

```bash
cd client
python3 -m pip install -e .
```

Examples:

```bash
bridgezx probe 192.168.0.200
bridgezx send 192.168.0.200 game.tap extras/
bridgezx send --destination GAMES/ARCADE 192.168.0.200 game.tap extras/
bridgezx history
```

If you installed the `gui` extra, you can also open the application with
`bridgezx gui`.

Use the same custom port that was passed to `.brzx` or `.brzxn`:

```bash
bridgezx --port 7000 send 192.168.0.124 game.tap
```

`--destination` prefixes every remote path relative to the directory
where the Spectrum server is running. A source folder keeps its top
component, so `extras/` becomes `GAMES/ARCADE/extras/...`. The combined
path must be relative, contain no dot-prefixed components and fit the
127-byte remote-path limit.

## 5. Names and limits

BridgeZX first adapts local names to deterministic ASCII. Accents are
removed where possible, characters without an ASCII representation
become `_`, and characters that esxDOS cannot handle safely are also
adapted. Classic then converts every path component to an 8.3 alias;
Next keeps the adapted long spelling. The queue shows the final result
before the transfer starts.

- At most 999 files in one logical send.
- At most 99 files and 4096 manifest bytes in each transparent batch.
- At most 2 MiB per file.
- At most 127 bytes in a remote path.
- Known per-file errors are collected without stopping later files.

Real Wi-Fi/UART/SD hardware is most reliable with small games and
assets. Multi-megabyte transfers can stall or abort under load; the
2 MiB hard limit is not a throughput guarantee.

## 6. Build a native package

Use the same command on every supported operating system. It creates or
reuses `client/.venv`, installs the pinned dependencies from
`build-constraints.txt`, builds the Qt bundle, writes update metadata
and validates the launcher:

```bash
python3 scripts/build.py
```

Use `python` on Windows. Add `--archive` to create the release asset in
`artifacts/`:

```bash
python scripts/build.py --archive
```

The output is `dist/BridgeZX` on Windows and Linux, and
`dist.noindex/BridgeZX.app` on macOS. Building does not install the
application. macOS builds are signed ad hoc after their version metadata
is finalized. Use `--install` when installation is intended, or
`scripts/install-mac-app.sh` after a macOS build. The variables
`BRIDGEZX_VENV` and `PYTHON` select another environment or interpreter;
`--no-install` reuses an already prepared environment. Debian, Ubuntu
and Linux Mint need `python3-venv` to create the environment.

The older `build-linux.sh`, `build-mac-app.sh` and `build-win.ps1`
commands remain compatibility wrappers around the same implementation.

## 7. Tests

From `client/`:

```bash
python3 -m unittest discover -s tests -v
```

## 8. Technical notes

- The current client version is 1.2.0. It supports both modern and older Next
  ESP firmware automatically.
- LAIN v2 framing carries correlated BRXQ v3 queue manifests and
  CRC-16/CCITT results.
- The GUI and CLI share `bridgezx/transfer.py`; there is no separate
  protocol implementation per operating system.
- IP history is stored in `~/.config/bridgezx/config.json`.
- See the [main guide](../README.md) for Spectrum server installation,
  port and directory arguments, protocol flow and build commands.
