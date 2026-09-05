<p align="center">
  <img src="assets/branding/bridgezx-logo.png" alt="BridgeZX" width="640">
</p>

<p align="center">
  <strong>Fast, reliable Wi-Fi file transfers to ZX Spectrum.</strong><br>
  Files and folders from Windows, macOS, and Linux · ZX Spectrum Classic and Next
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.2.0%20Blazing%20Star-0099cc" alt="Version 1.2.0 Blazing Star">
  <img src="https://img.shields.io/badge/transfer-Wi--Fi%20%7C%20TCP-00a6a6" alt="Transfer: Wi-Fi and TCP">
  <img src="https://img.shields.io/badge/desktop-Windows%20%7C%20macOS%20%7C%20Linux-41a657" alt="Desktop: Windows, macOS, and Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next-d52b1e" alt="Spectrum: Classic and Next">
  <img src="https://img.shields.io/badge/license-MIT-555" alt="License: MIT">
</p>

<p align="center">
  <a href="READMEsp.md">Español</a> ·
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest">Download</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="client/README.md">Desktop client guide</a>
</p>

---

BridgeZX copies files over Wi-Fi from a computer onto the SD card of a
ZX Spectrum or a Spectrum Next. A small server runs on the Spectrum;
on the computer, you use either the desktop application or the
command-line client.

This page is the user guide. The last chapters are for people who want
to build BridgeZX or change how it works.

### New in 1.2.0 — Blazing Star

- Spectrum Next transfers are now much faster. BridgeZX automatically selects
  the high-speed link when it passes verification, falls back safely when
  necessary and also accelerates compatibility-mode transfers. The `-fast` and
  `-safe` options remain available when a fixed mode is preferred.
- Spectrum Next now works with the stock KS2 ESP Wi-Fi firmware without a
  firmware flash. BridgeZX detects older firmware automatically and the
  desktop client identifies when compatibility mode is active.
- Pressing BREAK while Next is idle returns to NextZXOS without a reboot and
  restores the prompt and ESP state for other Wi-Fi tools. During a transfer,
  BREAK cancels it and the desktop client reports the cancellation.
- Next starts faster and recovers more reliably after a soft reset, another
  network program or a previous BridgeZX session.
- The Next command now follows the NextZXOS convention and is installed in
  `/DOT`. Upgrading from 1.1 requires copying both Next files manually once;
  later server updates are automatic again.
- The SD-space indicator now keeps the same scale when refreshed during a
  transfer.

## Contents

1. [If you already use 1.1.x](#1-if-you-already-use-11x)
2. [What you need](#2-what-you-need)
3. [Install](#3-install)
4. [Use the desktop client](#4-use-the-desktop-client)
5. [Names and folders](#5-names-and-folders)
6. [Sending many files](#6-sending-many-files)
7. [Speed and remaining time](#7-speed-and-remaining-time)
8. [When a file fails](#8-when-a-file-fails)
9. [Updates](#9-updates)
10. [Port and destination folder](#10-port-and-destination-folder)
11. [Command line](#11-command-line)
12. [Limits](#12-limits)
13. [How it works](#13-how-it-works)
14. [Build from source](#14-build-from-source)
15. [Credits](#15-credits)

## 1. If you already use 1.1.x

The public version before 1.2.0 is 1.1.2. The upgrade differs by machine:

- **Spectrum Next:** copy both `BRZXN` and `BRZXN.BIN` to `/DOT` manually, then
  remove the old `BRZXN`, `BRZXN.BIN`, `BRZXN.BAK` and `BRZXN.NEW` from
  `/BIN`. Version 1.2 includes support for both modern and older ESP firmware,
  so `BRZXN.BIN` is larger than the 1.1 loader accepts. The automatic updater
  replaces only `BRZXN.BIN`: it cannot replace the `BRZXN` loader or move the
  command from `/BIN` to `/DOT`. This is therefore a one-time manual upgrade;
  later Next server updates are automatic again.
- **Classic:** the loader and `/BIN` location have not changed. Update the
  server from the desktop application, or replace `BRZX.BIN` manually.
- **Desktop client:** install version 1.2.0 as well. It is required when a Next
  uses the new compatibility mode for older ESP firmware.

If you are upgrading directly from 1.0, replace both matching Spectrum files
manually, as in a first installation.

## 2. What you need

**On the Spectrum**

- A classic ZX (divMMC / ZX-Uno and its ESP Wi-Fi module), or a
  Spectrum Next.
- The computer and the Spectrum on the same network. The default port
  is `6144`.

**On the computer**

- The desktop package for your system, or Python 3.10+ to run from
  source. See the [desktop client guide](client/README.md) for
  installation, platform requirements and command-line use.

## 3. Install

Each release publishes separate Spectrum server packages for Classic
and Next. Do not mix their files. Desktop packages are listed in the
[client guide](client/README.md).

| What | For | File |
|---|---|---|
| Classic server | ZX with divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Next server | Spectrum Next | `BridgeZX-<version>-Next.zip` |

### Spectrum

Classic — copy both files from the `-ZX.zip` package to `/BIN`:

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Then:

```basic
.brzx
```

Next — extract the `DOT` folder from the `-Next.zip` package at the SD root,
or copy both files to `/DOT`:

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
```

Then:

```basic
.brzxn
```

When migrating an existing Next installation, remove the old
`/BIN/BRZXN`, `/BIN/BRZXN.BIN`, `/BIN/BRZXN.BAK` and `/BIN/BRZXN.NEW`
after installing the pair in `/DOT`. This one move requires manual SD access;
later updates again replace only `BRZXN.BIN` automatically.

The first installation, the move from 1.0 to 1.1, the Next move to 1.2.0, and
any release whose notes say that the loader changed require both files. Other
server updates normally replace only the `.BIN`.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic server waiting for files](assets/screenshots/release-1.1.2/classic/server-ready-sd-banner.png) | ![Next server waiting for files](assets/screenshots/release-1.1.2/next/server-ready-sd-banner.png) |

*Idle screen. The header shows the IP and port you will type on the computer.
The information band identifies Classic or Next, its DOS version, and the SD
capacity and current usage.*

## 4. Use the desktop client

Installation, desktop use, queue management, updates and command-line
examples are documented in the [BridgeZX client guide](client/README.md).
The application shows the exact adapted Spectrum path before sending
and reports the result of every file independently.

<p align="center">
  <img src="assets/screenshots/release-1.1.2/desktop/windows-next-transfer-in-progress.png" alt="BridgeZX Qt desktop client transferring files to a Spectrum Next" width="840">
</p>

<p align="center"><em>The Qt desktop client during a Spectrum Next transfer.</em></p>

## 5. Names and folders

Folders are created on the SD card as they appear in the queue. Classic
shortens every piece of the path to 8.3. Next keeps the long ASCII
spelling after unsupported characters have been adapted.

For example, `Rainbow Islands.tap` becomes `RAINBOW_.TAP` on Classic and
stays `Rainbow Islands.tap` on Next. Folder titles follow the same rule.
Next can retain a deep long-name tree; Classic shows deterministic shortened
names and folds punctuation into the corresponding 8.3 aliases.

## 6. Sending many files

A send of more than 99 files is still one operation on screen. The
client splits the work behind the scenes; the Spectrum keeps a single
counter and a single progress bar. Between the two halves you may see
**Preparing next batch of files...** for a moment. That is the join,
not a second transfer.

| Classic receiving | Next receiving | Classic completed |
|---|---|---|
| ![Classic receiving a multi-batch queue](assets/screenshots/release-1.1.2/classic/server-transfer-in-progress.png) | ![Next receiving a multi-batch queue](assets/screenshots/release-1.1.2/next/server-transfer-in-progress.png) | ![Classic transfer completed](assets/screenshots/release-1.1.2/classic/server-transfer-completed.png) |

*Both servers keep one operation-wide counter, total and ETA across manifest
batches. The completed view retains the combined file, directory, error, size,
time and average-speed summary.*

## 7. Speed and remaining time

`VEL` is the current speed. `ETA` is the time left for **everything
still in the queue**, not for the file under the cursor. The bar at the
bottom is the current file.

The numbers you see depend on the UART, the ESP firmware, the Wi-Fi
and the SD card. They are a live reading, not a promise.

## 8. When a file fails

Each file is checked after it is written. A bad file is marked `FAIL`
and removed from the SD card. The rest of the queue continues. The
final summary includes the error count.

If you cancel from the computer, or the network drops, the client
reports that. It does not treat a half-finished send as a success.

On Next, BREAK cancels an active transfer. Pressing BREAK while the server is
idle returns to NextZXOS, restores the caller's prompt appearance and resets
the ESP link to 115200 baud so other Wi-Fi dot commands can run immediately.

## 9. Updates

The desktop client can update itself, the connected Spectrum server, or
both. See [Updates in the client guide](client/README.md#3-updates) for
the interface and recovery behaviour.

A server update from the application replaces the `.BIN` only. The Spectrum
writes the new file aside, starts it, and keeps a backup so it can go back if
the new one does not come up. Copy both files manually on the first
installation, when moving from 1.0 to 1.1, when moving Next to 1.2.0, and
whenever the release notes say that the loader changed.

BRXQ v3 checks the update target and payload integrity, but it does not
authenticate the sender. Run the Spectrum server only on a trusted LAN.
Real sender authentication requires a future protocol revision and secure
key provisioning; a shared static token would not provide a useful security
boundary.

## 10. Port and destination folder

Both Spectrum commands take an optional port and an optional folder:

```text
.brzx  [port] [directory]
.brzxn [-fast|-safe] [port] [directory]
```

```basic
.brzx
.brzx 7000
.brzx /GAMES
.brzx 7000 /GAMES
.brzxn 6144 /DOWNLOADS
.brzxn -safe 6144 /DOWNLOADS
```

- Default port: `6144`. A number that is not a valid port is ignored
  and the default is kept.
- On Next, the default automatic mode uses 2 Mbaud when the UART/ESP link
  verifies it and otherwise falls back to the safe rate. `SAFE MODE` is shown
  once above the initial status line when that rate is active; `-fast` and
  `-safe` force either mode.
- The folder is a single word, no spaces, on the current drive. Paths
  with a drive letter and a colon are rejected.
- An existing folder, absolute or relative, is used as-is.
- If the folder does not exist, BridgeZX creates that last name only.
  The parent must already be there.
- With no folder argument, files go to the current directory.
- System folders, temporary folders, and the live server file
  (`/BIN/BRZX.BIN` or `/DOT/BRZXN.BIN`) cannot be used as a normal
  destination.

Configure the same port in the client. The command-line syntax is shown
in the [client guide](client/README.md#4-command-line).

The client also provides `--destination` to place a complete send under
a relative path. Its rules and examples are in the
[command-line guide](client/README.md#4-command-line).

## 11. Command line

The Python CLI shares the desktop application's transfer engine. See
the [client command-line guide](client/README.md#4-command-line) for
installation, commands and destination-path rules.

## 12. Limits

- At most 999 files in one send.
- At most 2 MiB per file.
- A failed file does not stop the files after it. The final result
  lists every failure.
- The client distinguishes a timeout, a closed connection, a socket
  error, a cancel, and a send whose result became unknown after every
  byte had already gone out.

## 13. How it works

This chapter is for people who want to change BridgeZX or understand
the wire. You do not need it to send files.

Work happens in
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv).
Public packages are published from
[`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).

### Pieces

- **Desktop client** — a Qt application on Windows, macOS and Linux,
  plus a Python command line. Both call the same engine
  (`client/bridgezx/transfer.py`). The window is an adapter; it does
  not implement a second protocol.
- **Spectrum server** — a loader (`BRZX` / `BRZXN`) that loads
  a payload at `#8000` (`BRZX.BIN` / `BRZXN.BIN`). Classic and Next
  are separate builds: different UART driver, different name rules,
  different signature.
- **ESP module** — a TCP-to-UART bridge. BridgeZX does not run on the
  ESP. It speaks to the Spectrum through whatever AT firmware that
  module already has.
- **esxDOS / NextZXOS** — loads the server and writes the SD card.

There is no account, no cloud, and no process that has to stay running
on the computer after you close the window.

### A transfer

1. The client builds the full queue, checks sizes and names, and
   derives the Spectrum path for every entry.
2. It opens one TCP connection to port `6144` (or the port you chose)
   and sends a manifest of up to 99 files.
3. The Spectrum creates folders, accepts each file, writes it, checks
   a CRC-16/CCITT, and answers `OK` or `ER`.
4. If more than 99 files remain, the client sends the next manifest
   on a new connection. The Spectrum treats those manifests as one
   operation: the file numbers, the totals and the final summary do
   not reset.
5. Cancel from the client is correlated: the Spectrum stops the same
   operation, not “whatever happens to be on the socket”.

Client 1.2.0 and the Next server automatically agree on the normal or legacy
ESP transfer mode. An older client refuses the compatibility mode instead of
attempting an unsafe transfer. The old 1.0 protocol paths are gone, so current
clients and 1.0 servers also refuse each other cleanly.

The framing is descended from [LAIN](https://github.com/nihirash/Lain)
by Alex Nihirash. The queue, the names, the updates and the Classic /
Next split are BridgeZX.

### Names

Classic writes a deterministic 8.3 alias for every file and every
folder. Next writes the accepted ASCII name. The client decides those
names before it opens the socket, which is why the **On Spectrum**
column can be shown up front.

### Server updates

An over-the-air update is a one-file transfer of the payload. The
Spectrum stages it as `.NEW`, warm-boots it, and promotes it only after
the first successful readiness probe. A `.BAK` copy remains so a bad
image can be undone. The loader is not replaced this way.

### Layout of this tree

| Path | What it is |
|---|---|
| `client/bridgezx/` | Transfer engine, protocol, names, CRC, updates |
| `client/bridgezx/gui/` | Qt window |
| `server/` | Z80 loader and payload (Classic by default) |
| `server/build/next/` | Next payload produced by `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Unit tests and source guards |

Automated tests do not replace a run on real Spectrum hardware.

## 14. Build from source

Server, GNU Make and `sjasmplus`:

```bash
make -C server
make -C server next-poc
```

Client development, tests and native packaging are documented in the
[client guide](client/README.md).

GitHub Actions builds the four Spectrum files and the four desktop
packages. A version tag publishes them using
[`RELEASE_NOTES.md`](RELEASE_NOTES.md).

## 15. Credits

BridgeZX uses the LAIN transfer protocol by
[Alex Nihirash](https://github.com/nihirash/Lain).

Copyright © 2025–2026 M. Ignacio Monge García. [MIT License](LICENSE).
