# BridgeZX 1.4.0 client

[Español](READMEsp.md) · [Main BridgeZX guide](../README.md) · [Downloads](https://github.com/IgnacioMonge/BridgeZX/releases/latest)

The BridgeZX client transfers files over Wi-Fi between the computer and a
Classic ZX Spectrum or Spectrum Next running the matching BridgeZX server. The Qt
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

**OLD ESP FIRMWARE** next to the connection status means that the ESP of that
Next has no passive receive, as in ESP-AT 1.2.0.0. On Next `1.4.0+`, the
client automatically adapts transfer block size (16 KiB banked transfers when
supported, otherwise 2 KiB or 1 KiB for `1.3.0`) and waits for each reply.
You do not need to change anything.

After a successful probe, the banner shows a cropped studio image of the
detected Classic or Next. Changing the IP, disconnecting or a failed probe
restores the colour mosaic. The short fade does not interrupt the queue.

![Windows client with a Classic queue ready](../assets/screenshots/release-1.1.2/desktop/windows-classic-queue-ready.png)

*A prepared Classic queue before sending.*

The **On Spectrum** column shows the exact path that will be written to
the SD card. Classic uses deterministic 8.3 aliases. Next keeps the
adapted long ASCII spelling and adds a suffix only when two names would
otherwise collide; so does Classic on esxDOS 0.9.0+. Click **On Spectrum** to sort files within each folder by
the displayed name. The transfer follows the same order.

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
Spectrum initiated the cancellation. While the server is idle, BREAK asks
before leaving: a second BREAK returns to NextZXOS, or to BASIC on Classic.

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

Press **F1** or click the BridgeZX banner to open **About BridgeZX**, then choose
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

BridgeZX uploads check the target and payload integrity, but they do not
authenticate the sender. Keep the Spectrum server on a trusted LAN. Proper
authentication requires a future protocol revision and secure key
provisioning, not a shared static token.

**Check Updates** updates or reinstalls both server files when the release
manifest lists a ZIP for the connected model. Qt verifies the ZIP's SHA-256,
sends the loader as `BRZX.LDR` (Classic) or `BRZXN.LDR` (Next), then sends
the payload as `BRZX`. Both Qt and the CLI check the loader length and CRC
before sending. The Spectrum repeats the check before replacing the loader.
After restart the client checks the model and the receipt for this installation
twice, five seconds apart. Qt also checks the release version.

Run the receiver from its system drive. Use the updated client and a matching
new server pair (`1.4.0+`). When upgrading from `1.3.0` to `1.4.0`, copy both
files to the SD card once manually (because the Spectrum server file format
changed); from `1.4.0` onward, paired Wi-Fi updates handle both files
automatically. A payload-only update with a new build ignores an old `.LDR`. The previous
payload is kept as `.BAK`. For an older pair without loader verification, a
first installation, or a Classic receiver that rejects the larger payload,
copy both files to the SD card. Use `/BIN` on Classic and `/DOT` on Next.

To send a local server build from the command line:

```bash
cd client
python3 -m bridgezx update --target classic 192.168.0.200 ../server/build/brzx.bin
python3 -m bridgezx update --target next    192.168.0.124 ../server/build/next/brzxn.bin
```

Add `--loader ../server/build/next/brzxn` (or `../server/build/brzx`) to
install the loader with the payload; without an image argument the built
loader and payload are both sent. The server restarts by itself.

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

To receive from the Spectrum, select **Receive from Spectrum** in the main window
and click **Enable reception** before starting the Spectrum sender. Files go
to `BridgeZX` inside Downloads by default, or to a valid remembered destination.
When you enable reception, BridgeZX checks the remembered folder in the
background and creates the default folder if needed. **Choose folder…**
changes and remembers the destination while stopped. The same table shows
received files, progress and results. **STOPPED**, **LISTENING** and **SPECTRUM CONNECTED**
reflect the listener and actual connection; receiving needs no ZX READY probe
(the listener answers `1.4.0+` Spectrum discovery probes safely without
creating empty files). **Disable reception** stops the listener before switching back to **Send to Spectrum**,
which retains its queue and requires READY. Successful results stay green while
reception remains available; the next reception replaces them, while a failed
one stays listed above the new files. The banner shows the sending Classic
or Next; a Spectrum with an older `BRZX.BIN` or `BRZXN.BIN` leaves it unchanged. **Open folder**, or activating a received row,
reveals the destination. While listening with a single local address, the
status line names the Next command that saves this computer's address.

The CLI receiver stores files in `~/Downloads/BridgeZX` unless `--out DIR`
names another folder; either is created when missing. It prints this
computer's LAN address with ready-to-type examples:

```bash
bridgezx listen
bridgezx listen --out DIR
```

Run one receiver per port: a second desktop window or `bridgezx listen` on the
same port reports that the port is already used.

Use the computer IP and listening port shown by the desktop client or the CLI.
PORT may be omitted when it is 6144. The address below is an example; replace
it with your computer's local IPv4 address:

```text
.brzx -send 192.168.1.10 "FILE.TAP"
.brzx -send 192.168.1.10 7000 "FILE.TAP"
.brzx -send -to 192.168.1.10 7000
.brzx -send "."
.brzx -send "*.tap"
.brzxn -send 192.168.1.10 "Long file name.tap"
.brzxn -send 192.168.1.10 6144 "My directory"
.brzxn -send "Long file name.tap"
.brzxn -send -to 192.168.1.10
.brzxn -send "My directory/**/*.tap"
```

Use `-send -to HOST [PORT]` on either target to save the computer in its
existing CFG. Omitting PORT in this command selects 6144. Classic also saves
an explicit destination after a successful send in `/BIN/BRZX.CFG`. Next
saves it when specified in `/DOT/BRZXN.CFG` and also accepts the older
`.brzxn -send HOST` shortcut. To use the saved destination, quote plain names
and names with spaces. A single dot, parent directory, path with a slash or
wildcard pattern can also be unquoted. Next prompts for a missing destination
and continues the selected send. Classic shows the command syntax.

For the current directory use `"."` for the whole tree and `"*"` for its
immediate files. Use `"?.tap"` for one-character TAP names here and
`"**/*.tap"` for all TAP files here and below. A named base such as
`"GAMES/**/*.tap"` keeps `GAMES/` on the PC. A mask matches the leaf name
with ASCII case ignored and applies only to this send. A selection with no
matches finishes locally.

Both targets open the normal BridgeZX screen, announce the complete queue and
show operation-wide progress and per-file results; press a key to leave.
Classic returns to BASIC. Sending a directory on either target includes its
subfolders, up to 999 files; the folder tree is recreated inside the
destination, replacing files already in it. Empty, dot, hidden and system
folders are skipped. CRC and computer confirmation protect reception;
a file sent again replaces the computer's copy only after its CRC passes, and
its result says `Replaced`. If the final status is uncertain, sending the file
again is safe. Use a trusted local network.

The first time you enable reception, Windows Defender Firewall or the macOS
firewall may ask whether BridgeZX can accept incoming connections. Allow it on
your private network; otherwise the Spectrum reports that it cannot connect.
If another Next tool left the ESP at a different speed, `.brzxn -send` resets
the module itself before connecting; Classic still expects the ESP at 115200.

Next sends at 2 Mbaud when its ESP accepts the switch and otherwise uses
115200 baud. Boards before the KS2 whose ESP has no passive receive send at
230400 baud.

**NextZXOS 2.07 or later.** Extract the Next package at the SD root and open
`BRZXMENU.DOT` once. The installer updates the
active language's extended browser menu, preserves other actions and keeps
a backup of the menu it replaces (`.brzx-bak`, previous backup `.brzx-prev`).
The resulting menu can be up to 4096 bytes. Reopen the browser and press
**EXTEND** on the selected item. You can rerun the installer after an OS update.

- Enable reception on the computer. Choose **seNd to PC** on a
  file or a folder to send it, including subfolders. The first time, enter
  the computer's host or LAN IP. Press Enter at the port prompt to use 6144,
  or type the listener's port. Next saves the destination and continues the
  same send. Change it later with `.brzxn -send -to HOST [PORT]`.
- On a folder, **Filter...** asks for a filename pattern
  and whether to include subfolders. For example, `*.tap` includes TAP
  files irrespective of case. Accept the defaults for all files directly in
  the selected folder. Enter `R` for recursive sending or press Enter for the
  first level. BREAK cancels. From the command line use `.brzxn -select "My folder"`.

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
adapted, including a trailing dot. Classic then converts every path
component to an 8.3 alias; Next keeps the adapted long spelling, and so does
Classic on esxDOS 0.9.0+ for components of up to 65 characters
and paths of up to 126. The queue shows the final result
before the transfer starts.

- At most 999 files in one logical send.
- At most 99 files and 4096 manifest bytes in each transparent batch.
- At most 4,294,967,295 bytes (4 GiB minus one byte) per send, including a single file.
- At most 127 bytes in a remote path.
- Known per-file errors are collected without stopping later files.

For files over 2 MiB, update both the client and the Spectrum server.
The computer makes a temporary copy of each file over 2 MiB. Allow enough
disk space for their combined size. When the Classic server supports
compression (`1.3.0+`), the client also checks files over 2 MiB and below
2 GiB. It compresses them only if this saves at least half the data sent.
Large transfers can stall or abort under heavy load on the Wi-Fi, UART
or SD card.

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

- The current client version is 1.4.0. It automatically adapts to modern and
  legacy Next ESP firmware, Classic `1.4.0+` UART transfer timing, and
  Spectrum-to-PC/peer discovery probes.
- Queue manifests, checksum verification, and wire framing details are
  documented in the [protocol guide](../docs/protocol-brxq-v3-global.md).
- Desktop queuing omits empty (`0`-byte) files during folder scans; Spectrum
  `-send` supports `0`-byte files directly between `1.4.0+` Spectrum peers.
- The GUI and CLI share `bridgezx/transfer.py`; there is no separate
  protocol implementation per operating system.
- IP history is stored in `~/.config/bridgezx/config.json`.
- See the [main guide](../README.md) for Spectrum server installation,
  port and directory arguments, protocol flow and build commands.
