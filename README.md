<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme/hero-light.svg">
    <img src="assets/readme/hero-light.svg" alt="BridgeZX 1.4 Direct Link: Wi-Fi file transfers between a computer and a ZX Spectrum, and directly between two Spectrums" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/BridgeZX/releases/latest"><img src="https://img.shields.io/badge/release-1.4.0%20%C2%B7%20Direct%20Link-00b4e6?style=flat-square&labelColor=1f2328" alt="Release 1.4.0, Direct Link"></a>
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
ZX Spectrum — or directly between two Spectrums with no computer running — on
a Classic (divMMC or ZX-Uno with an ESP module) or a Spectrum Next. No cables,
no card swapping: move queues between computer and Spectrum, or transfer straight
from one Spectrum to another from BASIC or the Next file browser. The desktop
side is a Qt application for Windows, macOS and Linux, plus a Python command
line; the Spectrum side is a small dot command.

<a id="new-in-120--blazing-star"></a>
<a id="new-in-13--round-trip"></a>
<a id="new-in-14--direct-link"></a>

## What's new in 1.4 — Direct Link

**Direct Link** connects two Spectrums directly over Wi-Fi with no computer in
between. Version 1.4 also lifts the transfer limit to nearly 4 GiB, adds
two-card SD switching, gives Classic a live speed chart in both directions,
speeds up Spectrum Next reception and startup, and collects fixes from the
entire post-1.3.0 cycle.

<p align="center">
  <img src="assets/readme/p2p.webp" alt="Direct Link transfer from a Spectrum Next (.brzxn -send) to a Classic ZX Spectrum (.brzx) showing [NX]" width="100%">
</p>
<p align="center"><sub>Real Direct Link capture (ZEsarUX emulator): a Spectrum Next sends <code>GAMES/*.TAP</code> with <code>.brzxn -send</code> straight to a Classic ZX Spectrum with no computer involved.</sub></p>

### Headline features

- **Direct Spectrum ↔ Spectrum transfers (no PC needed).** `.brzx -send`
  and `.brzxn -send` work across Classic ↔ Next, Classic ↔ Classic, and
  Next ↔ Next with `1.4` on both machines. They automatically detect whether
  the target is a computer (`[PC]`), a Classic (`[ZX]`), or a Next (`[NX]`),
  show that badge before the IP address, adapt long or collision-safe 8.3 names
  across the entire queue, support empty (`0`-byte) files between 1.4
  Spectrums, and stop immediately on BREAK.
- **Files and queues up to 4 GiB.** Single files and queues of up to 999 files
  can now reach nearly 4 GiB (`4,294,967,295` bytes) in either direction when
  both sides are updated, lifting the old 2 MiB limit. Compressible files up
  to 2 GiB sent from the PC to Classic are automatically compressed in transit.
- **Two SD cards (`D` key).** On a Next KS3, a KS1/KS2 with a second card, or
  a dual-slot divMMC, press `D` while waiting for files to switch the receiving
  drive (`C:>`/`D:>` or `hd0`/`hd1`). The destination, usage bar, and card
  capacity follow automatically, and leaving BridgeZX restores the original
  drive.
- **Live speed chart on Classic.** Replaces the old overall progress bar with
  a real-time dotted speed graph in both receive and send modes, showing
  actual UART transfer speed now shared with the desktop client, alongside
  10 lines per page and the `N` column header.

### Faster and smoother on Spectrum Next

- **Much faster transfers, especially on older ESP firmware.** Writing
  received files directly to SD sectors with larger receive buffers reached
  **122 KiB/s** (`2.0 MiB` in `16.8 s`) on a physical KS2 running stock
  ESP-AT 1.2.0.0. Sending from a KS2 or KS3 on older ESP firmware now runs at
  2 Mbaud with hardware flow control (**93 KiB/s** on 4 MiB; earlier boards
  fall back cleanly to 230400 baud).
- **Faster startup and visual polish.** Next starts much faster, introduces
  the two-brightness `bridgezx` wordmark and `N` index column matching Classic,
  rescales its speed chart smoothly up to 199 KB/s without flat starts or
  percentage flicker, and plays the completion tone once at the end of the
  queue (errors still sound immediately).
- **Reliability fixes.** Files containing long runs of `FF` bytes (such as
  flash or ROM images) no longer stall when sent from Next; 2 Mbaud reception
  recovers cleanly without getting stuck at ~10 KiB/s; reply quirks on KS3
  ESP firmware no longer cause handshake timeouts; and Wi-Fi updates work
  regardless of which SD drive is active.

### Faster Classic, safer controls and desktop fixes

- **Faster Classic transfers.** Faster UART reads and writes, aligned SD
  writes, faster CRC checks, SD read-ahead while sending, and lighter list
  redraws noticeably cut transfer times in both directions.
- **Safer controls and clearer results.** Pressing BREAK while idle now asks
  for confirmation before exiting; failed files across large multi-part queues
  all stay listed in the final summary; cancelled transfers keep their last
  progress visible while reconnecting; unknown CLI `-option` flags are
  rejected instead of treated as directory names; rejected server updates
  clear their stale list entry; and `.brzxn -fast` is retired (automatic mode
  already uses 2 Mbaud when supported; `-safe` remains).
- **Desktop client fixes (including macOS).** Fixes the startup crash on recent
  macOS versions (packaged with Qt 6.11.3 — 1.2.0/1.3.0 installs on affected
  Macs must be replaced manually); retries the post-update check while the
  Spectrum restarts; omits initial socket-buffer bursts from uncompressed live
  speed; and formats multi-gigabyte queues in `GB`.

See the [changelog](CHANGELOG.md) for the full list.

## Highlights

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⇄ PC ↔ ZX &amp; ZX ↔ ZX</h3>
      Computer ↔ Spectrum from desktop or CLI, and direct Spectrum ↔ Spectrum
      with no PC via <code>-send</code>.
    </td>
    <td width="33%" valign="top">
      <h3>▦ Up to 999 files (&lt; 4 GiB)</h3>
      One operation, one counter and one percentage, up to <code>4 GiB - 1 B</code>
      per file or queue.
    </td>
    <td width="33%" valign="top">
      <h3>✓ Verified</h3>
      Every file is checked with CRC-16. A bad file is reported and removed;
      the rest of the queue continues.
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Aa Real filenames</h3>
      Next and esxDOS 0.9.0+ keep long filenames; Classic writes 8.3 aliases
      resolved uniquely across the operation.
    </td>
    <td width="33%" valign="top">
      <h3>» Fast everywhere</h3>
      Direct SD writes and 2 Mbaud UART on Next, automatic compression on Classic,
      plus live speed charts and queue ETA on both.
    </td>
    <td width="33%" valign="top">
      <h3>↻ Updates itself</h3>
      The desktop client updates itself and the Spectrum server from 1.4 on,
      keeping the previous server as <code>.BAK</code>.
    </td>
  </tr>
</table>

## See it working

Every screen below is a real capture of the 1.4.0 build running in the
ZEsarUX emulator with an emulated ESP module and driven by the real desktop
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

<p align="center">
  <img src="assets/readme/round-trip.webp" alt="The Qt desktop client sends a queue to a Spectrum Next, then the Next sends files back with .brzxn -send" width="100%">
</p>
<p align="center"><sub>Computer ↔ Next, with the Spectrum large and the sender on the left: the desktop client sends to a Spectrum Next, then <code>.brzxn -send</code> sends files back.</sub></p>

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
- **Spectrum → Spectrum (`Direct Link`):** start `.brzx` or `.brzxn` on the
  receiving Spectrum, then run `.brzx -send <SPECTRUM_IP> "GAME.TAP"` or
  `.brzxn -send <SPECTRUM_IP> "**/*.tap"` on the sender — no PC needed.

The first time you enable reception, Windows Defender Firewall or the macOS
firewall may ask whether BridgeZX can accept incoming connections. Allow it
on your private network; otherwise the Spectrum reports that it cannot connect.

<p align="center">
  <img src="assets/readme/next-ready.png" alt="Spectrum Next idle screen showing IP, port, destination and SD usage" width="55%">
</p>
<p align="center"><sub>The idle screen shows the IP and port to type on the computer, the destination folder and the SD card usage.</sub></p>

<a id="1-if-you-already-use-11x"></a>
<a id="1-updating-to-121"></a>

## Updating to 1.4

> [!IMPORTANT]
> **One-time manual SD copy from 1.3.0:** `1.4.0` introduces a new
> compressed server file format and cannot autoupdate over the network directly
> from `1.3.0`. Install the `1.4.0` desktop client, then copy **both Spectrum
> files** once onto the SD card. From `1.4.0` onward, **Check Updates** and
> `bridgezx update` resume paired Wi-Fi updates.

- **Classic:** `/BIN/BRZX` and `/BIN/BRZX.BIN` from the Classic `1.4.0` package.
- **Spectrum Next:** `/DOT/BRZXN` and `/DOT/BRZXN.BIN` from the Next `1.4.0`
  package. If an older installation lives in `/BIN`, remove `BRZXN`,
  `BRZXN.BIN`, `BRZXN.BAK` and `BRZXN.NEW` there after installing the pair in
  `/DOT`. On NextZXOS 2.07+, open `BRZXMENU.DOT` once after extracting the ZIP.

Once on `1.4.0`, **Check Updates** in Qt and `bridgezx update --target classic|next IP`
install future published pairs over the network.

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
counter, one total and one percentage. Between the parts you may briefly see
**Preparing next batch of files...** — that is the join, not a second transfer.

<a id="7-speed-and-remaining-time"></a>

### Speed and remaining time

`VEL` is the current speed. `ETA` is the time left for **everything still in
the queue**, not just the current file. On Classic, matching server and
desktop builds compress suitable files during the transfer; the file on the SD
card is unchanged, and files that do not compress enough travel as they are.
The numbers depend on the UART, the ESP firmware, the Wi-Fi and the SD card:
they are a live reading, not a promise.

While receiving on Classic, `VEL` and the final `AVG` show how fast data arrives
over the UART, usually 9 to 10 KB/s. Pauses to decompress and write to the SD
card are left out of them, but count in `ETA` and in the final `TIME`.
With Classic 1.4 or later, the desktop uses the same UART counter. It updates after
each compressed block or group and at the end of each file. For a raw file
the first reading arrives at file completion. Older receivers use the desktop
timer, which includes pauses.

On Classic, the chart below these figures draws a vertical bar each half-second
for the UART transfer speed in both receive and send modes: its width tracks
the whole queue, filling left to right with overall progress. The dotted lines mark zero, half and the top of
the scale, which follows the highest speed so far and is shown at the right. The
percentage beside the file counter also covers the whole queue.

<a id="8-when-a-file-fails"></a>

### When a file fails

Each file is checked after it is written. A bad file is marked `FAIL` and
removed from the SD card, the rest of the queue continues, and the final
summary counts the errors. If you cancel from the computer or the network
drops, the client says so; it never reports a half-finished send as a success.

- **Two SD cards** (a Next KS3, a KS1/KS2 with a second card, or a divMMC with
  two slots): press D while idle to receive on the other card. The destination
  and the usage bar change with it. The bar shows the drive: `C:>` or `D:>` on
  Next, `hd0` or `hd1` on Classic. Server updates always go to the card
  BridgeZX started from or, on Next, to C:. Leaving BridgeZX restores the drive
  you started from.
- **Next:** BREAK cancels an active transfer. BREAK twice while idle returns to
  the NextZXOS menu and leaves the ESP at 115200 baud, so other Wi-Fi dot commands
  work immediately.
- **Classic:** BREAK twice while idle stops the ESP server and returns to BASIC with
  your program intact. If a large program or a low `CLEAR` reaches RAM
  32128–65280, BREAK is ignored there; reset the Spectrum instead.

<a id="10-port-and-destination-folder"></a>
<a id="spectrum-commands"></a>

## Spectrum commands

```text
.brzx  [-unsafe] [port] [directory]
.brzxn [-safe] [-unsafe] [port] [directory]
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
  on screen). If files keep failing at 2 Mbaud, `-safe` forces the safe rate;
  it affects receiving only.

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
> BridgeZX checks the update target and payload integrity, but it does not
> authenticate the sender. Run the Spectrum server only on a trusted LAN.

<a id="12-limits"></a>

## Limits

- Up to 999 files and under 4 GiB (`4,294,967,295` bytes) per file and total
  queue (requiring 1.4 or later on both sides). Two `1.4.0` Spectrums
  also transfer empty (`0`-byte) files directly; desktop queuing omits empty
  files.
- Direct sends targeting an older `1.3.0` Spectrum receiver fail with
  `Update receiver to 1.4.0+`. Unknown CLI `-option` tokens are rejected
  instead of treated as paths.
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
  ESP <-.->|"Direct Link · TCP 6144<br/>Spectrum ↔ Spectrum"| PEER["Peer Spectrum<br/>ESP + BRZX / BRZXN"]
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
make -C server test
```

(`python3 -m unittest discover -s server/tests -v` stays compatible for focused
runs; `make -C server test` builds and runs the full suite in parallel via
`server/run_tests.py`.)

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
