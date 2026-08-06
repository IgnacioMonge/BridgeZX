# Changelog

All notable BridgeZX changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). BridgeZX uses the
public release number shown by the client and both Spectrum servers.

The previous public 0.x changelog is preserved in
[`CHANGELOG-LEGACY.md`](CHANGELOG-LEGACY.md) for reference.

## [1.0] - 2026-08-06

BridgeZX 1.0 — Twin Spectrum replaces the Windows-only 0.5.x product with a common Qt/Python
client and separately hardened Classic ZX and Spectrum Next servers. This
section describes the public change from `v0.5.3` to `v1.0`; temporary
diagnostic builds and reverted experiments are recorded only where they
explain the accepted result.

### Highlights

- Added a dedicated experimental release server target for **Spectrum Next** alongside the Classic
  ZX/divMMC/ZX-Uno server.
- Replaced the Windows PowerShell client with one **PySide6/Qt 6** client for
  Windows, macOS and Linux plus a portable command-line interface.
- Added an optional Spectrum-side **destination directory** argument.
- Added target-aware **remote payload autoupdate**, staged boot, commit on
  readiness and `.BAK` rollback/recovery.
- Added reproducible GitHub release builds for both servers and native desktop
  packages on Windows x64, Linux x86_64, macOS arm64 and macOS x86_64.

### Compatibility and migration

- Renamed the installed Classic command/payload pair to `/BIN/BRZX` and
  `/BIN/BRZX.BIN`.
- Added `/BIN/BRZXN` and `/BIN/BRZXN.BIN` for Spectrum Next.
- Split each server into a small esxDOS DOT loader and a larger payload loaded
  at `#8000`; the old monolithic/BASIC loader path is no longer shipped.
- Gave Classic and Next distinct payload signatures (`BRX1` and `BRN1`) and
  payload ceilings. A loader refuses a payload built for the other target.
- A first 1.0 install must replace both loader and payload. Payload-only remote
  updates are supported after the matching 1.0 loader is installed.
- Removed the generated `BridgeZX_FINAL.ps1` client and its PowerShell module
  tree. The supported GUI is now the Qt application; protocol automation is
  available through the Python CLI.
- Preserved LAIN v2 framing and the 2 MiB per-file safety limit while extending
  queue and recovery semantics.

### Multiplatform desktop client

- Added a Python 3.10+ package with a shared transfer engine and thin Qt/CLI
  adapters.
- Added the PySide6 dark desktop UI on Windows, macOS and Linux.
- Added native PyInstaller scripts for Windows `.exe`, macOS `.app` and Linux
  application-directory bundles.
- Pinned PySide6 and PyInstaller build versions for reproducible packaging.
- Added stable build metadata so the About dialog reports the package build
  date and source commit instead of a source-file timestamp.
- Excluded unused Qt modules and plugins from packaged applications; the macOS
  bundle was reduced from the earlier blanket PySide collection.
- Kept the stdlib transfer/CLI path independent of Qt widgets.
- Added one canonical version in `client/bridgezx/__init__.py`; Python package
  metadata and both server payloads derive their displayed version from it.
- Added an application icon set for Windows/macOS/Linux and a compact fixed-size
  About dialog using the new transparent BridgeZX logo on light and dark
  backgrounds.

### Desktop queue and interaction

- Added multi-file queues and recursive folder expansion.
- Added file/folder drag and drop on the window and queue table.
- Added queue reordering and sortable local-name, Spectrum-name and size
  columns.
- Added deterministic Spectrum 8.3 name generation and collision handling.
- Added early validation for missing files, files over 2 MiB, queues over 99
  entries and invalid server-update payloads.
- Added automatic connection probing when content enters the queue and an
  explicit manual Probe action with visible failure feedback.
- Added remembered IP history and last-used IP with atomic configuration-file
  replacement.
- Added per-file and aggregate progress, transferred bytes, KiB/s and ETA.
- Added distinct queued, sending, accepted and rejected row states.
- Added cooperative cancellation and immediate TCP abort so the Spectrum can
  recover instead of waiting for a stalled sender.
- Kept an active transfer visible until its worker reaches a terminal state.
- Prevented late Qt worker signals from touching widgets during shutdown.
- Matched the native title-bar theme and removed redundant menu bars on Windows
  and Linux.
- Improved labels, focus behavior, status colors and accessibility descriptions.

### Command-line client

- Added `bridgezx probe [ip]` with remembered-IP fallback and distinct exit
  codes for ready, invalid input and connection failure.
- Added `bridgezx send [ip] <file-or-directory>...` using the same validation,
  manifest and transfer engine as the GUI.
- Added `bridgezx history` and `bridgezx gui`.
- Added global `--port` support and optional TCP Nagle/TCP_NODELAY controls for
  diagnostics.
- Added `bridgezx update --target {classic,next} [ip] [image]` with target-aware
  default payload selection.
- Reported timeout, peer close, socket error, cancellation and unknown final
  outcome separately instead of collapsing them into one ACK error.
- Reported `Ctrl-C` after the last payload byte as an unknown result rather
  than falsely claiming that the Spectrum rejected or accepted the file.

### Queue protocol and integrity

- Added a queue manifest before file data so the Spectrum knows every 8.3 name,
  size and expected CRC before reception starts.
- Preserved each file size captured for its header when constructing the
  manifest, preventing a later filesystem change from corrupting totals.
- Added whole-queue size/free-space validation during the idle window.
- Added explicit manifest ACK/rejection handling before any payload begins.
- Added recoverable per-file `OK` and `ER` results. A bad CRC rejects that file
  while valid later files continue in the same session.
- Hardened split TCP reply handling and scans for protocol control bytes across
  complete received chunks.
- Enforced one active socket and rejected unrelated mux traffic during a
  transfer.
- Reserved the `BRZX` transfer name for a standalone validated server update;
  an update cannot be mixed into a normal queue.
- Replaced the Python bitwise CRC loop with wire-equivalent
  `binascii.crc_hqx`, including incremental updates.

### Classic ZX server

- Added a compact `BRZX` loader that validates opcode, signature, entry point
  and payload length before jumping to the server.
- Reorganized the server into boot, network, display, queue UI, CRC, utility,
  esxDOS and UART-driver modules.
- Moved the large receive payload out of the DOT-command size-constrained area
  and added link-time layout assertions for payload, buffers, stack, IM2 and
  upper-memory scratch regions.
- Fused CRC-16 calculation into the Classic UART receive path and commits CRC
  state only after a complete accepted chunk.
- Retained the validated transfer-success/error beep as the quiet inter-file
  cadence.
- Kept the Classic UART protocol and accepted binary path isolated from all
  Next-specific timing and memory changes.

### Spectrum Next server

- Added a dedicated Next UART driver and the `BRZXN` loader/payload target.
- Added a larger target-specific payload ceiling and a distinct upper-memory
  layout without changing the Classic build.
- Added safe cold-start, warm-restart and ESP recovery paths for NextZXOS.
- Runs the resident Next server at 28 MHz while preserving compatible startup
  and reset behavior.
- Added a guarded runtime transition to 230400 baud only after the TCP listener
  is ready. Startup, ESP reset and autoupdate handoff remain at 115200 baud.
- Verifies the baud transition with a fresh AT/OK exchange; failure resets the
  ESP and restores a 115200 listener.
- Reduced the receive hot path by draining ready UART bytes before rearming the
  idle timeout.
- Uses IM2 wall-clock deadlines instead of CPU-poll counts for passive-pull
  headers, top-level `+IPD` parsing and reply prompts.
- Preserves `AF` as well as `HL` in the IM2 tick ISR.
- Detects the machine frame rate from NextReg `#05` and uses it consistently
  for session time, refresh cadence, speed and ETA at 50 or 60 Hz.
- Accepts valid NextZXOS drive-prefixed current directories while rejecting
  malformed or unknown path forms.

### Destination directory selection

- Added `.brzx [port] [directory]` and `.brzxn [port] [directory]` parsing.
- Accepts an existing absolute or relative directory on the current drive.
- Creates one missing leaf directory, then changes into it; the parent must
  already exist.
- Rejects drive-qualified tokens and overlong/unterminated destination strings.
- Increased the current-directory buffer to 256 bytes and placed it below the
  display glyph buffer with an exact layout boundary.
- Shows the effective current directory and configured port in the Spectrum UI.
- Fails closed if the current drive/directory cannot be queried reliably.
- Protects system/temp paths and the live `/BIN/BRZX*.BIN` payload directory
  from normal file transfers.

### Remote update and rollback

- Added remote payload update for Classic and Next. CLI/local-payload calls
  require an explicit target; the GUI identifies newer servers before update.
- Added **Check Updates** to the About dialog: it probes newer servers for
  target/version, checks the latest stable GitHub release and downloads the
  matching digest-verified payload. Legacy servers request an explicit target
  for their one-time bootstrap.
- Validates payload signature, declared length, entry address and target limit
  on the client and again in the Spectrum loader.
- Writes an incoming update to `.NEW` and keeps it staged while the new payload
  boots.
- Commits the staged payload only when the first readiness probe proves that
  the replacement server is running.
- Uses `.BAK` and final-name promotion steps that restore the previous payload
  or leave a bootable backup after rename/unlink failure.
- Makes the cold loader fall back to a valid `.BAK` when the final payload is
  missing or structurally invalid.
- Preserves the configured port across warm self-reload.
- Prevents any failure path from returning a false readiness result.

### Spectrum queue display

- Replaced the simple transfer screen with a 64-column queue table.
- Shows file index, Spectrum filename, active mini progress, size and CRC result.
- Added current-file markers and separate colors for active, accepted and
  rejected entries.
- Added scroll indicators and stable redraw rules for queues longer than the
  visible table.
- Added total queue progress, current speed and ETA while receiving.
- Added explicit connection, waiting, cancellation, abort, protected-directory
  and transfer-complete states.
- Added a full-width completion row containing total files, rejected files,
  aggregate size, elapsed time and average KiB/s, with saturation for values
  wider than the display contract.

### ESP, TCP and recovery hardening

- Reworked ESP startup so stale sockets and inherited UART state cannot leave
  the server permanently unavailable.
- Bounded the UART startup drain and every long parser/read wait.
- Added recovery from `CIFSR` parse failure and malformed/missing IP data.
- Parses interleaved `+IPD` and `<id>,CLOSED` notifications while a passive
  `CIPRECVDATA` response is pending instead of discarding them.
- Added bounded, idempotent passive-pull retries for `ERROR`, empty or missing
  responses before returning to notification wait.
- Preserves the socket ID parsed from a complete notification and rejects
  digits from unrelated ESP chatter.
- Closes links and stops the TCP server before restoring mux/passive mode.
- Makes UART transmit failure authoritative through AT command prefix, body and
  CR/LF segments.
- Never retries an ambiguous `CIPSEND` after a prompt may already have reached
  the ESP, avoiding duplicate protocol replies.
- Does not require firmware-specific textual `SEND OK` after a reply whose
  bytes were already delivered.
- Added network autowakeup from the completed screen for a new client session.
- Added bounded recovery after mid-file client cancellation and peer closure.
- Tolerates normal gaps between bytes of the ESP `ready` banner while retaining
  a fixed chatter limit and wall-clock reset deadline.

### Filesystem and arithmetic hardening

- Corrected esxDOS free-space unit conversion and overflow handling.
- Performs manifest free-space checks before the sender can stream payload.
- Removed the unsafe legacy free-space query after a manifest-less header; the
  checked write path now reports disk full and deletes the partial file.
- Checks every create, write, close, unlink and rename boundary used for normal
  transfer and update promotion.
- Uses the current drive for normal manifest free-space checks and the target
  drive for Next self-update checks.
- Still unlinks known partial paths after an `FCLOSE` failure, and preserves a
  bootable `.BAK` unless the current final payload can be opened and closed.
- Deletes partial normal files after write/CRC abort where safe.
- Fixed unsigned 16-bit division when the divisor is `#8000` or greater by
  preserving the 17th remainder bit.
- Hardened session-time, average-speed, ETA and tick-wrap arithmetic.
- Bounds UART receive lengths and rejects zero/oversize pulls before memory
  writes.

### Build, test and release engineering

- Added separate `make -C server` and `make -C server next-poc` targets.
- Added generated version includes and target-specific loader/payload outputs.
- Added Python unit tests for protocol framing, CRC, names, queue validation,
  transfer outcomes, update validation, configuration and CLI behavior.
- Added Qt tests for sorting, manual-probe feedback, worker cancellation and
  safe shutdown.
- Added host models/source guards for Z80 arithmetic, timeouts, interrupts,
  recovery ordering, memory layout, update prefixes and CRC receive fusion.
- Added manual real-hardware harnesses for multi-file CRC continuation,
  cancellation, remote update, final-ACK behavior and network autowakeup.
- Added a GitHub Actions release workflow that validates the client/server,
  builds target packages and publishes tag assets using the concise release
  notes.
- Accepts stable two-component release tags such as `v1.0`; the release
  workflow still requires the tag to match the canonical client/server version.
- Publishes six install archives plus raw `brzx.bin` and `brzxn.bin` assets for
  in-app payload autoupdate.
- Added English and Spanish root documentation, platform screenshots, Spectrum
  screenshots and a theme-independent transparent logo.

### Hardware acceptance

- Classic and Next both passed remote-update, readiness, mixed valid/bad CRC,
  continuation-after-error, repeated-session/autowakeup and cancellation
  recovery gates on real hardware.
- Both targets accepted the exact 2 MiB client limit and returned to `READY`.
- Next passed repeated large-file and multi-round soak tests after the guarded
  230400 transition, including alternating deliberate CRC failures.
- Classic passed repeated multi-megabyte rounds after inline CRC fusion.
- The transactional update path was installed twice on each target so the
  second pass exercised staged boot and first-probe commit.
- A physical Next warm-reset test recovered from inherited ESP baud state,
  restored a listener and returned to the faster guarded UART mode.

### Known limits

- Maximum queue length remains 99 files.
- Maximum size remains 2 MiB per file.
- Destination directory arguments are a single token, cannot contain `:`, and
  create only one missing leaf level.
- Desktop release artifacts are currently unsigned and not notarized.
- UART/Wi-Fi/SD behavior still requires real-hardware validation; automated
  tests cannot reproduce every ESP firmware or storage timing condition.

## [0.5.3] - 2026-06-25

### Server

- Reduced the DOT command from 6,939 to 6,380 bytes by switching CRC-16 to a
  compact bitwise updater, removing unused glyph exceptions and trimming
  redundant transfer-info refresh work.
- Preserved the existing transfer protocol, ACK/CRC order and progress display.

### Client

- Bumped the Windows PowerShell client to 0.5.3 and regenerated release assets.

## [0.5.2] - 2026-06-20

### Server and protocol

- Replaced the original AY/bit-bang server with the modular Z80 server used by
  the active project: boot, network, display, UI, CRC, esxDOS and divMMC driver
  modules.
- Added robust multi-file batches over one connection, per-file CRC-16 and a
  required server ACK before advancing.
- Added a real Makefile and the `brgzx` server artifacts.
- Hardened malformed `+IPD`, IP parsing, UART startup drain, CIPSEND and failure
  cleanup paths.

### Windows client

- Added the PowerShell multi-file/folder queue, drag and drop, reordering, 8.3
  collision handling, auto-probe, monitoring pause, weighted progress, ETA,
  taskbar state, completion sound and persistent settings.
- Fixed split ACK reads, queue-size validation, probe/transfer contention,
  final-grace cancellation and older configuration loading.

## [0.5.1] - 2026-04-15

### Performance and reliability

- Removed the artificial client send cap, increased transfer chunks and
  reduced repaint overhead.
- Corrected the optimized CRC path and unified cleanup after CRC failure.
- Ignored traffic for non-active sockets during a transfer.
- Applied safe server size reductions under the DOT-command limit.

## [0.5.0] - 2026-03-30

### Added

- Overall queue progress, ETA, Windows taskbar/title progress, monitoring
  pause, folder drop, drag reordering and completion sound.
- Owner-drawn queue states and a larger list font.
- GDI leak fixes, reduced flicker and taskbar cleanup on exit.

## [0.4.0] - 2026-03-28

### Added

- Dark Windows client, LAIN v2, multi-file batches, connection auto-probe,
  keyboard shortcuts, queue management, saved window state and 2 MiB limit.

## [0.1.0] - 2025-12-23

### Added

- Initial public BridgeZX release with an esxDOS server, Windows client,
  CRC-16 verification, direct SD writes and visual transfer feedback.

[1.0]: https://github.com/IgnacioMonge/BridgeZX/compare/v0.5.3...v1.0
[0.5.3]: https://github.com/IgnacioMonge/BridgeZX/releases/tag/v0.5.3
[0.5.2]: https://github.com/IgnacioMonge/BridgeZX/releases/tag/v0.5.2
[0.1.0]: https://github.com/IgnacioMonge/BridgeZX/releases/tag/0.1.0
