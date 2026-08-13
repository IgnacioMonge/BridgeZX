# BridgeZX

<img src="assets/branding/bridgezx-logo.png" alt="" width="360">

BridgeZX copies files over Wi-Fi from a computer onto the SD card of a
ZX Spectrum or a Spectrum Next. A small server runs on the Spectrum;
on the computer, you use either the desktop application or the
command-line client.

[Español](READMEsp.md) · [Desktop client guide](client/README.md) · [Downloads](https://github.com/IgnacioMonge/BridgeZX/releases/latest) · [Changelog](CHANGELOG.md)

This page is the user guide. The last chapters are for people who want
to build BridgeZX or change how it works.

## Contents

1. [If you already use 1.0](#1-if-you-already-use-10)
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

## 1. If you already use 1.0

The 1.1 desktop application will not talk to a 1.0 Spectrum server. Copy
the two new Spectrum files by hand, once, before you open the new
client. After that, later server updates can be sent from the
application.

Replace both files (`BRZX` and `BRZX.BIN`, or `BRZXN` and `BRZXN.BIN`).
The loader and the server itself are two different files; leaving the
old loader in place is enough to make the new client refuse the
connection.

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

Next — copy both files from the `-Next.zip` package to `/BIN`:

```text
/BIN/BRZXN
/BIN/BRZXN.BIN
```

Then:

```basic
.brzxn
```

The first installation, the move from 1.0 to 1.1, and any release whose
notes say that the loader changed require both files. Other server
updates normally replace only the `.BIN`.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic server waiting for files](assets/screenshots/release-1.1/classic/00-server-ready-waiting-for-files.jpg) | ![Next server waiting for files](assets/screenshots/release-1.1/next/00-server-ready-waiting-for-files.jpg) |

*Idle screen. The header shows the IP and port you will type on the
computer. Classic identifies itself as BridgeZX; Next as BridgeNext.*

## 4. Use the desktop client

Installation, desktop use, queue management, updates and command-line
examples are documented in the [BridgeZX client guide](client/README.md).
The application shows the exact adapted Spectrum path before sending
and reports the result of every file independently.

## 5. Names and folders

Folders are created on the SD card as they appear in the queue. Classic
shortens every piece of the path to 8.3. Next keeps the long ASCII
spelling after unsupported characters have been adapted.

The two screens below are the same queue.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic: long names stored as 8.3 aliases](assets/screenshots/release-1.1/classic/longnames-01-long-names-and-directories.jpg) | ![Next: the same queue with long names](assets/screenshots/release-1.1/next/longnames-01-long-names-and-directories.jpg) |

*`Rainbow Islands.tap` becomes `RAINBOW_.TAP` on Classic and stays
`Rainbow Islands.tap` on Next. Folder titles follow the same rule.*

Next can show a deeper tree without flattening the names:

<img src="assets/screenshots/release-1.1/next/longnames-02-deep-named-tree-in-progress.jpg" alt="Next: a deep folder tree with long names" width="512">

*Next. `Utilities and Tools / File Manager.dot`, then
`Documentation / NextZXOS Manual.txt`.*

Classic, with the same kind of tree, shows the shortened names and the
directory they sit in. Punctuation in the original names is folded into
those 8.3 aliases:

| Classic, mid-transfer | Classic, later in the same send |
|---|---|
| ![Classic receiving a deep branch](assets/screenshots/release-1.1/classic/multidir-01-deep-branch-receiving.jpg) | ![Classic receiving names with punctuation](assets/screenshots/release-1.1/classic/multidir-02-punctuation-names-progress.jpg) |

When that send finishes, both machines show one summary — file count,
directories created, errors, size, time, average speed:

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic transfer completed](assets/screenshots/release-1.1/classic/multidir-03-transfer-completed.jpg) | ![Next transfer completed](assets/screenshots/release-1.1/next/multidir-01-transfer-completed.jpg) |

*Twelve files, fifteen directories, no errors. Classic reports 8.3
names (`12_LAST.BIN`); Next reports the original (`12 last file.bin`).*

## 6. Sending many files

A send of more than 99 files is still one operation on screen. The
client splits the work behind the scenes; the Spectrum keeps a single
counter and a single progress bar. Between the two halves you may see
**Preparing next batch of files...** for a moment. That is the join,
not a second transfer.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic: file 35 of 101](assets/screenshots/release-1.1/classic/bulk-01-receiving-over-100-file-queue.jpg) | ![Next: file 35 of 101](assets/screenshots/release-1.1/next/bulk-01-receiving-over-100-file-queue.jpg) |

*101 files, one counter. The current window is files 31–35 of 101.*

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic: file 98 of 101](assets/screenshots/release-1.1/classic/bulk-02-first-batch-of-99-almost-done.jpg) | ![Next: file 98 of 101](assets/screenshots/release-1.1/next/bulk-02-first-batch-of-99-almost-done.jpg) |

*Almost at the join: 98 of 101.*

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic preparing the next batch](assets/screenshots/release-1.1/classic/bulk-03-preparing-next-batch.jpg) | ![Next preparing the next batch](assets/screenshots/release-1.1/next/bulk-03-preparing-next-batch.jpg) |

*The first 99 files are in. The server is opening the rest.*

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic: 101 files completed](assets/screenshots/release-1.1/classic/bulk-04-over-100-files-transfer-completed.jpg) | ![Next: 101 files completed](assets/screenshots/release-1.1/next/bulk-04-over-100-files-transfer-completed.jpg) |

*Done. File 101 is part of the same summary as file 1.*

## 7. Speed and remaining time

`VEL` is the current speed. `ETA` is the time left for **everything
still in the queue**, not for the file under the cursor. The bar at the
bottom is the current file.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic: progress bar, speed and ETA](assets/screenshots/release-1.1/classic/eta-01-file-progress-bar-and-speed.jpg) | ![Next: progress bar, speed and ETA](assets/screenshots/release-1.1/next/eta-01-file-progress-bar-and-speed.jpg) |

*Three large files. Classic at about 6 KB/s, Next at about 19 KB/s.
The ETA is for the three of them.*

<img src="assets/screenshots/release-1.1/next/eta-02-operation-wide-eta.jpg" alt="Next: ETA for the whole send" width="512">

*Next, later in the same kind of send. File 2 of 3 is arriving; `ETA`
is the remainder of the whole queue.*

The numbers you see depend on the UART, the ESP firmware, the Wi-Fi
and the SD card. They are a live reading, not a promise.

## 8. When a file fails

Each file is checked after it is written. A bad file is marked `FAIL`
and removed from the SD card. The rest of the queue continues. The
final summary includes the error count.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic: one file failed, queue continues](assets/screenshots/release-1.1/classic/crc-01-rejected-file-queue-continues.jpg) | ![Next: one file failed, queue continues](assets/screenshots/release-1.1/next/crc-01-rejected-file-queue-continues.jpg) |

*`LOADING.SCR` / `loading.scr` failed. The next file is already being
received.*

If you cancel from the computer, or the network drops, the client
reports that. It does not treat a half-finished send as a success.

## 9. Updates

The desktop client can update itself, the connected Spectrum server, or
both. See [Updates in the client guide](client/README.md#3-updates) for
the interface and recovery behaviour.

A server update from the application replaces the `.BIN` only. The
Spectrum writes the new file aside, starts it, and keeps a backup so it
can go back if the new one does not come up. Copy both files manually
on the first installation, when moving from 1.0 to 1.1, and whenever
the release notes say that the loader changed.

| Classic ZX | Spectrum Next |
|---|---|
| ![Classic receiving a new server](assets/screenshots/release-1.1/classic/update-01-receiving-new-server-payload.jpg) | ![Next receiving a new server](assets/screenshots/release-1.1/next/update-01-receiving-new-server-payload.jpg) |

*`UPDATING SERVER...` — the new `.BIN` is arriving over the same
Wi-Fi link used for ordinary files.*

## 10. Port and destination folder

Both Spectrum commands take an optional port and an optional folder:

```text
.brzx  [port] [directory]
.brzxn [port] [directory]
```

```basic
.brzx
.brzx 7000
.brzx /GAMES
.brzx 7000 /GAMES
.brzxn 6144 /DOWNLOADS
```

- Default port: `6144`. A number that is not a valid port is ignored
  and the default is kept.
- The folder is a single word, no spaces, on the current drive. Paths
  with a drive letter and a colon are rejected.
- An existing folder, absolute or relative, is used as-is.
- If the folder does not exist, BridgeZX creates that last name only.
  The parent must already be there.
- With no folder argument, files go to the current directory.
- System folders, temporary folders, and the live server file
  (`/BIN/BRZX.BIN` or `/BIN/BRZXN.BIN`) cannot be used as a normal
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

The current wire greeting is `BRIDGEZX/2` with capability `q3`. Older
1.0 paths (BRXQ v2, `dir1`, and transfers without a manifest) are gone,
which is why a 1.1 client and a 1.0 server refuse each other.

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
| `tools/` | Capture helpers used to take the screenshots above |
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
