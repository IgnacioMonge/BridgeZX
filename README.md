<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.3 Round Trip: Wi-Fi file transfers between a computer and a ZX Spectrum, in both directions" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><img src="https://img.shields.io/badge/release-1.3.0%20%C2%B7%20Round%20Trip-00b4e6?style=flat-square&labelColor=1f2328" alt="Release 1.3.0, Round Trip"></a>
  <img src="https://img.shields.io/badge/desktop-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-2fbf45?style=flat-square&labelColor=1f2328" alt="Desktop: Windows, macOS and Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%C2%B7%20Next-e3242b?style=flat-square&labelColor=1f2328" alt="Spectrum: Classic and Next">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8b98ab?style=flat-square&labelColor=1f2328" alt="License: MIT"></a>
</p>

<p align="center">
  <b>English</b> ·
  <a href="READMEsp.md">Español</a> ·
  <a href="READMEfr.md">Français</a> ·
  <a href="READMEde.md">Deutsch</a> ·
  <a href="READMEzh.md">简体中文</a> ·
  <a href="READMEja.md">日本語</a> ·
  <a href="READMEpl.md">Polski</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><b>Download</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#spectrum-commands">Spectrum commands</a> ·
  <a href="client/README.md">Desktop client guide</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<br>

**BridgeZX** moves files over Wi-Fi between a computer and the SD card of a
ZX Spectrum — a Classic with divMMC or ZX-Uno and an ESP module, or a
Spectrum Next. No cables, no card swapping: queue files on the computer and
they appear on the Spectrum, or pick files on the Spectrum and they land on the
computer. The desktop side is a Qt application for Windows, macOS and Linux,
plus a Python command line; the Spectrum side is a small dot command.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>

## What's new in 1.3 — Round Trip

The bridge now carries traffic both ways. The Spectrum can send files and
whole folders back to the computer, with the same screen, the same checks and
the same desktop window.

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="The Qt desktop client sends a queue to a Spectrum Next, then the Next sends files back with .brzxn -send" width="100%">
</p>
<p align="center"><sub>Real capture, both directions, with the Spectrum shown large and the sender on the left: the desktop client sends to a Spectrum Next (emulated), then the Next sends files back with <code>.brzxn -send</code>.</sub></p>

- **Send from the Spectrum.** `.brzx -send` on Classic and `.brzxn -send` on
  Next open the BridgeZX screen with the file table and progress bars. Both
  remember the last computer, so later sends only need the file or folder.
- **Next browser integration.** On NextZXOS 2.07+, open `BRZXMENU.DOT` once:
  the file browser gains **seNd to PC** for files and folders and
  **Filter...** for folders (filename mask, with or without subfolders).
  The first send asks for the computer and port (default 6144).
- **Whole folders.** Up to 999 files per send, subfolders included; the
  computer recreates the tree. Empty, dot, hidden and system folders are skipped.
- **Confirmed reception.** CRC-16 and a receipt from the computer tell
  confirmed, rejected and uncertain results apart. A file sent again replaces
  the computer's copy only after its CRC passes.
- **One window, both directions.** In the Qt client choose
  **Receive from Spectrum** and **Enable reception**; files go to
  Downloads/BridgeZX or a remembered folder, and **Open folder** shows them.
- **Faster.** Next sends at 2 Mbaud when the ESP accepts it, with a 115200
  baud fallback. Classic sends large blocks with far fewer CPU cycles, and
  matching file masks is faster on both machines.
- **UART driver.** Both Spectrum models now drive the ESP through
  [UartZX](https://github.com/IgnacioMonge/UartZX), our shared Z80 UART
  driver for divMMC/ZX-Uno and Next. The Next requests the next 2 KiB block
  while it writes the current one to the SD card, catches the reply with the
  UART interrupt and latches framing and overflow errors: only the affected
  file fails, and a damaged stream is recovered by resetting the ESP. A Next
  sending to the computer reached about 96 KiB/s on real hardware.
- **Long names on Classic.** With esxDOS 0.9.0 or later and long names
  enabled (`LFN=1`), the Classic keeps long names in both directions and shows
  `LFN SUPPORTED` at startup. Names with accented Latin-1 letters are sent as
  plain ASCII (`Ñandú.txt` becomes `Nandu.txt`). Older esxDOS versions keep
  8.3 aliases.
- **Matched updates.** Qt and the CLI install the loader and the payload
  together over the network when the installed receiver accepts it.

The full list is in the [changelog](CHANGELOG.md).

## Highlights

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ Both directions</h3>
      Computer → Spectrum from the desktop queue, Spectrum → computer with
      <code>-send</code> or the Next browser.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Up to 999 files</h3>
      One operation, one counter, one progress bar, however many manifests
      the client needs behind the scenes.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Verified</h3>
      Every file is checked with CRC-16. A bad file is reported and removed;
      the rest of the queue continues.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Real names</h3>
      Next keeps long names. Classic writes 8.3 aliases, or long names with
      esxDOS 0.9.0 and later.
    </td>
    <td width="33%" valign="top">
      <h3>» Fast where it counts</h3>
      2 Mbaud UART on Next, automatic compression for Classic sends, live
      speed and an ETA for the whole queue.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Self-updating</h3>
      The desktop client updates itself and the Spectrum server, keeping the
      previous server as <code>.BAK</code>.
    </td>
  </tr>
</table>

## See it working

Every screen below is a real capture of the 1.3.0 build running in the
ZEsarUX emulator with an emulated ESP module, driven by the real desktop
client. Speeds in an emulator are not hardware figures.

<p align="center">
  <img src="assets/readme/classic-round-trip.webp" alt="The Qt desktop client sends a queue of folders to a Classic ZX Spectrum, then the Classic sends them back with .brzx -send" width="100%">
</p>
<p align="center"><sub>Computer ↔ Classic, with the Spectrum shown large and the sender on the left: the desktop queue goes to the Classic, then <code>.brzx -send</code> sends the folder tree back.</sub></p>

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/classic-receive.webp" alt="Classic ZX Spectrum receiving a queue of 13 files in folders" width="100%"><br>
      <sub><b>Classic</b> receiving 13 files in 7 folders (8.3 names)</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/next-receive.webp" alt="Spectrum Next receiving a queue with long names and a speed chart" width="100%"><br>
      <sub><b>Next</b> receiving with long names and the live speed chart</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/readme/next-send.webp" alt="Spectrum Next sending eight TAP files to the computer" width="100%"><br>
      <sub><b>Next → computer</b>: <code>.brzxn -send</code> with a <code>*.TAP</code> mask</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/readme/desktop-receive.png" alt="Qt desktop client after receiving files from the Spectrum" width="100%"><br>
      <sub><b>Desktop</b> in <i>Receive from Spectrum</i> mode</sub>
    </td>
  </tr>
</table>

<a id="2-what-you-need"></a>

## What you need

| | Requirement |
|---|---|
| **Classic** | ZX Spectrum with divMMC or ZX-Uno and an ESP Wi-Fi module |
| **Next** | Spectrum Next; NextZXOS 2.07+ for the browser actions |
| **Computer** | Windows, macOS or Linux desktop package, or Python 3.10+ to run from source |
| **Network** | Computer and Spectrum on the same trusted network; TCP port `6144` by default |

Installation details for each desktop platform are in the
[desktop client guide](client/README.md).

<a id="3-install"></a>
<a id="quick-start"></a>

## Quick start

**1 · Download** the packages for your machines from the
[latest release](https://github.com/IgnacioMonge/BridgeZX/releases/latest).
The Classic and Next servers are separate packages; do not mix their files.

| What | For | File |
|---|---|---|
| Classic server | ZX with divMMC / ZX-Uno | `BridgeZX-<version>-ZX.zip` |
| Next server | Spectrum Next | `BridgeZX-<version>-Next.zip` |
| Desktop client | Windows, macOS, Linux | see the [client guide](client/README.md) |

**2 · Install on the Spectrum.**

<details open>
<summary><b>Classic</b> — copy both files to <code>/BIN</code></summary>

```text
/BIN/BRZX
/BIN/BRZX.BIN
```

Start the receiver from BASIC:

```basic
.brzx
```

</details>

<details open>
<summary><b>Spectrum Next</b> — extract the ZIP at the SD root</summary>

```text
/DOT/BRZXN
/DOT/BRZXN.BIN
/BRZXMENU.DOT
```

On NextZXOS 2.07 or later, open `BRZXMENU.DOT` once from the browser to add
the send actions. Start the receiver with:

```basic
.brzxn
```

</details>

**3 · Transfer.**

- **Computer → Spectrum:** in the desktop client choose **Send to Spectrum**,
  type the IP shown on the Spectrum screen, add files or folders and press
  **Send queue**.
- **Spectrum → computer:** choose **Receive from Spectrum** and press
  **Enable reception**, then on the Spectrum run
  `.brzx -send 192.168.1.10 "GAME.TAP"` (Classic) or
  `.brzxn -send 192.168.1.10 "GAME.TAP"` (Next), using your computer's
  address. On the Next you can also choose **seNd to PC** in the browser.

The first time you enable reception, Windows Defender Firewall or the macOS
firewall may ask whether BridgeZX can accept incoming connections. Allow it
on your private network; otherwise the Spectrum reports that it cannot connect.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Spectrum Next idle screen showing IP, port, destination and SD usage" width="55%">
</p>
<p align="center"><sub>The idle screen shows the IP and port to type on the computer, the destination folder and the SD card usage.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Updating to 1.3

Install the 1.3.0 desktop client and replace **both Spectrum files** — the
loader and the payload — on each machine, including when upgrading from 1.2.x:

- **Classic:** `/BIN/BRZX` and `/BIN/BRZX.BIN` from the Classic package.
- **Spectrum Next:** `/DOT/BRZXN` and `/DOT/BRZXN.BIN` from the Next package.
  If an older installation lives in `/BIN`, remove its `BRZXN`, `BRZXN.BIN`,
  `BRZXN.BAK` and `BRZXN.NEW` after installing the pair in `/DOT`.

**Check Updates** in Qt installs a published pair over the network; the CLI
does the same with `bridgezx update --target classic IP` or
`bridgezx update --target next IP` when the matching build is on the
computer. For a first installation, or when an older Classic receiver rejects
the larger payload, copy the pair to the SD card. The Next mask selector
needs the loader from the same build even if the BIN is already current.

## Using BridgeZX

<a id="4-use-the-desktop-client"></a>

### The desktop client

Installation, the queue, updates and the command line are documented in the
[desktop client guide](client/README.md). For computer-to-Spectrum sends the
**On Spectrum** column shows the exact adapted path of every file before
anything is sent, and each row reports its own result. To receive, select
**Receive from Spectrum** and **Enable reception** before sending from the
Spectrum; the same window lists received files and results.

<a id="5-names-and-folders"></a>

### Names and folders

Folders are created on the SD card as they appear in the queue, and folders
sent from the Spectrum keep their subfolders on the computer.

- **Next** keeps the long ASCII spelling after unsupported characters are
  adapted, including deep long-name trees.
- **Classic** shortens every part of the path to a deterministic 8.3 alias,
  unless it detects esxDOS 0.9.0 or later; then it behaves like Next. A name
  over 65 characters still gets its 8.3 alias, and a queue with a path longer
  than 126 characters is sent entirely with 8.3 aliases.

For example, `Rainbow Islands.tap` becomes `RAINBOW_.TAP` on Classic and stays
`Rainbow Islands.tap` on Next. If esxDOS refuses a name, the receiver reports
that file's error.

<a id="6-sending-many-files"></a>

### Sending many files

A computer-to-Spectrum send of more than 99 files is still one operation on
screen. The client splits the work behind the scenes; the Spectrum keeps one
counter, one total and one progress bar. Between the parts you may briefly see
**Preparing next batch of files...** — that is the join, not a second transfer.

<a id="7-speed-and-remaining-time"></a>

### Speed and remaining time

`VEL` is the current speed. `ETA` is the time left for **everything still in
the queue**, not just the current file. On Classic, matching server and
desktop builds compress suitable files during the transfer; the file on the SD
card is unchanged, and files that do not compress enough travel as they are.
The numbers depend on the UART, the ESP firmware, the Wi-Fi and the SD card:
they are a live reading, not a promise.

<a id="8-when-a-file-fails"></a>

### When a file fails

Each file is checked after it is written. A bad file is marked `FAIL` and
removed from the SD card, the rest of the queue continues, and the final
summary counts the errors. If you cancel from the computer or the network
drops, the client says so; it never reports a half-finished send as a success.

- **Next:** BREAK cancels an active transfer. BREAK while idle returns to the
  NextZXOS menu and leaves the ESP at 115200 baud, so other Wi-Fi dot commands
  work immediately.
- **Classic:** BREAK while idle stops the ESP server and returns to BASIC with
  your program intact. If a large program or a low `CLEAR` reaches RAM
  32128–65280, BREAK is ignored there; reset the Spectrum instead.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum commands

```text
.brzx  [-unsafe] [port] [directory]
.brzxn [-fast|-safe] [-unsafe] [port] [directory]
.brzx  -send [HOST [PORT]] "PATH|MASK"
.brzxn -send [HOST [PORT]] "PATH|MASK"
.brzx  -send -to HOST [PORT]
.brzxn -send -to HOST [PORT]
.brzxn -select "DIRECTORY"
.brzxn -send HOST
```

```basic
.brzx
.brzx 7000 /GAMES
.brzx -unsafe /SYS
.brzxn -safe 6144 /DOWNLOADS
.brzx -send 192.168.1.10 "GAME.TAP"
.brzxn -send "**/*.tap"
```

### Sending from the Spectrum

| Source after `-send` | Files copied to the computer |
| --- | --- |
| `"."` | Contents of the current directory and its subdirectories |
| `"*"` | Current directory's files, including names with no extension |
| `"*.tap"` | TAP files in the current directory |
| `"**/*.tap"` | TAP files here and in subdirectories, with relative paths |
| `"GAMES/disk?.trd"` | Matching files directly in GAMES, under GAMES on the PC |
| `"GAMES/**/README"` | Files named README anywhere under GAMES |

<details>
<summary><b>All the rules for <code>-send</code></b></summary>

- The default port is 6144. For a transfer, an explicit port (1–65535) goes
  between HOST and the source. In `-send pc 1942`, the last token is the
  filename. In `-send -to pc 1942`, it is the port to save.
- `-send -to HOST [PORT]` saves the listener address without a transfer.
  Classic uses `/BIN/BRZX.CFG`, Next uses `/DOT/BRZXN.CFG`. Next also accepts
  the save-only `.brzxn -send HOST`. An explicit destination in a send still
  updates the CFG on Next, and after success on Classic.
- With a saved destination, quote a plain name such as `"GAME.TAP"` or
  `"GAMES"`. A single `.`, `..`, a path with a slash or a wildcard pattern can
  be unquoted. Quote spaces and drive-qualified paths.
- ASCII letters match regardless of case, `*` matches zero or more characters
  and `?` matches one character within a filename. Patterns apply to the last
  component; a single `**/` immediately before it includes subdirectories.
- A named directory such as `"GAMES"` copies the whole tree under `GAMES/`.
  Use one source per command. An empty selection reports `No files to send`
  and finishes before connecting.
- Classic `-send` runs from `BRZX.BIN` and returns to BASIC after a key press,
  with the program, variables and UDGs intact. It borrows memory 32128–65280;
  if a program, `CLEAR` or the stack uses it, it shows
  `-send needs RAM 32128-65280 free` and changes nothing. With an older
  `BRZX.BIN` it shows `Update BRZX.BIN for -send`.

</details>

### Receiving on the Spectrum

<details>
<summary><b>Port, destination folder and modes</b></summary>

- The destination folder is a single word on the current drive. Paths with a
  drive letter and a colon are rejected. To chain a BASIC statement after a
  single-letter folder, put a space before the colon (`D :PRINT 1`).
- An existing folder, absolute or relative, is used as is. A missing folder
  is created (the last name only; the parent must exist). With no folder,
  files go to the current directory.
- If BridgeZX cannot select or read the destination, it shows `DIR ERR` and
  stops before receiving. Reset Classic or press a key on Next to exit.
- `-unsafe` allows transfers into `/SYS` and `/TMP` for this session; the
  standard image protects both. The live server file (`/BIN/BRZX.BIN` or
  `/DOT/BRZXN.BIN`) always goes through the updater.
- On Next, the default automatic mode uses 2 Mbaud when the UART/ESP link
  verifies it and otherwise falls back to the safe rate (`SAFE MODE` appears
  on screen). `-fast` and `-safe` force either mode.

</details>

The client's `--destination` option places a whole send under a relative
path; see the [command-line guide](client/README.md#4-command-line).

<a id="9-updates"></a>

## Updates and security

The desktop client can update itself, the connected Spectrum server, or both
([details](client/README.md#3-updates)). Qt updates or reinstalls the loader
and `.BIN` from the ZIP for the connected machine; older manifests provide a
payload-only update. The Spectrum keeps the previous `.BIN` as `.BAK`.

> [!IMPORTANT]
> BRXQ v3 checks the update target and payload integrity, but it does not
> authenticate the sender. Run the Spectrum server only on a trusted LAN.

<a id="12-limits"></a>

## Limits

- At most 999 files per send and 2 MiB per file.
- A failed file does not stop the files after it; the final result lists
  every failure.
- The client tells apart a timeout, a closed connection, a socket error, a
  cancellation and a send whose result became unknown after every byte had
  already gone out.

<a id="11-command-line"></a>
<a id="13-how-it-works"></a>

## How it works

```mermaid
flowchart LR
  subgraph PC["Computer"]
    direction TB
    GUI["Qt desktop app"]
    CLI["bridgezx CLI"]
    ENG["Shared transfer engine"]
    GUI --> ENG
    CLI --> ENG
  end
  ENG <-->|"TCP · port 6144"| ESP["ESP Wi-Fi module<br/>(stock AT firmware)"]
  ESP <-->|"UART"| ZX["Spectrum server<br/>BRZX · BRZXN"]
  ZX <--> SD[("SD card<br/>esxDOS · NextZXOS")]
```

- **Desktop client** — the Qt window and the Python command line call the
  same engine (`client/bridgezx/transfer.py`); the window is only an adapter.
- **Spectrum server** — a loader (`BRZX` / `BRZXN`) that loads a payload at
  `#8000` (`BRZX.BIN` / `BRZXN.BIN`). The payload also holds the `-send`
  sender. Classic and Next are separate builds with their own UART driver,
  name rules and signature.
- **ESP module** — a TCP-to-UART bridge using whatever AT firmware it already
  has. Nothing of BridgeZX runs on it.
- **esxDOS / NextZXOS** — loads the server and writes the SD card.

There is no account, no cloud, and nothing left running on the computer
after you close the window.

<details>
<summary><b>A transfer, step by step</b></summary>

1. The client builds the queue, checks sizes and names, and derives the
   Spectrum path for every entry.
2. It opens one TCP connection to port `6144` (or your port) and sends a
   manifest of up to 99 files.
3. The Spectrum creates folders, accepts each file, writes it, checks a
   CRC-16/CCITT and answers `OK` or `ER`.
4. If more files remain, the client sends the next manifest on a new
   connection. The Spectrum treats all manifests as one operation: numbers,
   totals and the final summary do not reset.
5. A cancel from the client is correlated: the Spectrum stops that same
   operation, not whatever happens to be on the socket.

For a paired update the client sends the loader as an ordinary `BRZX.LDR` or
`BRZXN.LDR` file, then the payload. The Spectrum validates the `.NEW` file,
keeps the old `.BIN` as `.BAK`, installs the new one, acknowledges and
restarts; the client probes the restarted server to confirm its version.

The framing descends from [LAIN](https://github.com/nihirash/Lain) by Alex
Nihirash. The queue, the names, the updates and the Classic/Next split are
BridgeZX.

</details>

<a id="14-build-from-source"></a>

## Build from source

Development happens in
[`BridgeZXadv`](https://github.com/IgnacioMonge/BridgeZXadv); public packages
are published from [`BridgeZX`](https://github.com/IgnacioMonge/BridgeZX).
The server needs GNU Make and `sjasmplus`:

```bash
git submodule update --init vendor/UartZX
make -C server brzx next-poc senders
python3 -m pip install z80==1.2.0
python3 -m unittest discover -s server/tests -v
```

The suite combines source checks with execution of the built binaries;
missing payloads skip those tests and stale ones fail with
`Stale server binaries`. It does not emulate hardware timing, interrupts or
SD cards — automated tests do not replace a run on a real Spectrum. Client
development, tests and native packaging are in the
[client guide](client/README.md).

| Path | What it is |
|---|---|
| `client/bridgezx/` | Transfer engine, protocol, names, CRC, updates |
| `client/bridgezx/gui/` | Qt window |
| `server/` | Z80 loader and payload (Classic by default) |
| `server/build/next/` | Next build produced by `make -C server next-poc` |
| `client/tests/`, `server/tests/` | Unit tests and source guards |

<a id="15-credits"></a>

## Credits

BridgeZX uses the LAIN transfer protocol by
[Alex Nihirash](https://github.com/nihirash/Lain). The Next build's 64-column
font comes from Bow Commander by Shrek / MB Maniax.

<p align="center">
  <img src="assets/readme/divider.svg" alt="" width="114"><br><br>
  Copyright © 2025–2026 M. Ignacio Monge García · <a href="LICENSE">MIT License</a><br>
  <a href="#top">Back to top ↑</a>
</p>
