# BridgeZX 1.1.1 client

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

The **On Spectrum** column shows the exact path that will be written to
the SD card. Classic uses deterministic 8.3 aliases. Next keeps the
adapted long ASCII spelling and adds a suffix only when two names would
otherwise collide.

One send can contain up to 999 files. The Spectrum treats it as a single
operation, with continuous numbering, combined totals and one final
summary.

<img src="../assets/screenshots/release-1.1/desktop/macos-queue-of-999-files-ready.png" alt="macOS: a 999-file queue ready to send" width="760">

*macOS. A 999-file queue, the limit, ready to send to a Spectrum Next.*

<img src="../assets/screenshots/release-1.1/desktop/windows-transfer-in-progress.png" alt="Windows: a transfer in progress" width="760">

*Windows. A transfer showing per-file status, speed, remaining time and
the cancellation control.*

When you add a folder, BridgeZX reports what it queued and what it left
out, including empty files, files over the size limit, hidden items and
version-control directories. You can add several folders in one dialog.
A problem with one file does not cancel the remaining queue.

<img src="../assets/screenshots/release-1.1/desktop/linux-folder-scan-summary.jpg" alt="Linux: folder scan summary" width="760">

*Linux. The summary after scanning a folder.*

## 3. Updates

Click the BridgeZX banner to open **About BridgeZX**, then choose
**Check Updates**. The dialog can update the packaged desktop client,
the connected Spectrum server or both. It only offers components that
are newer; protocol changes are offered as a paired update when both
sides must change.

<img src="../assets/screenshots/release-1.1/desktop/windows-about-and-version.png" alt="About BridgeZX, with version and Check Updates" width="760">

<img src="../assets/screenshots/release-1.1/desktop/windows-update-check-up-to-date.png" alt="Update check: client and Next server are up to date" width="760">

Downloads are verified with SHA-256. Packaged clients stage a complete
replacement, keep the old bundle until the new application starts, and
roll back after a failed startup. POSIX bundles are exchanged atomically;
Windows records a RunOnce recovery transaction before renaming. A copy
running from source is never overwritten; the dialog points to the
packaged download instead.

A Spectrum server update replaces only `BRZX.BIN` or `BRZXN.BIN`. The
server stages the new payload as `.NEW`, starts it and keeps a `.BAK`
copy for recovery. Install both the loader and the payload manually on
the first installation, when moving from 1.0 to 1.1, or whenever the
release notes say that the loader or memory layout changed.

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

- The current client version is 1.1.1 and the wire capability is `q3`.
- LAIN v2 framing carries correlated BRXQ v3 queue manifests and
  CRC-16/CCITT results.
- The GUI and CLI share `bridgezx/transfer.py`; there is no separate
  protocol implementation per operating system.
- IP history is stored in `~/.config/bridgezx/config.json`.
- See the [main guide](../README.md) for Spectrum server installation,
  port and directory arguments, protocol flow and build commands.
