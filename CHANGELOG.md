# Changelog

All notable BridgeZX changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Release, desktop
client, Spectrum server, and wire capability versions are explicit and may
advance independently.

## [1.4.0] - 2026-12-25

**Direct Link** (1.4.0) adds direct Wi-Fi file transfers between two ZX
Spectrums (`Classic ↔ Next`, `Classic ↔ Classic`, and `Next ↔ Next` with no
computer running), lifts the single-file and queue limit from 2 MiB to
`4,294,967,295` bytes (`4 GiB - 1 B`), adds two-SD drive switching (`D`),
gives Classic a live speed chart in both directions, and brings major Next
speedups alongside reliability and desktop fixes across the entire cycle
since `1.3.0`.

> [!IMPORTANT]
> Moving from `1.3.0` to `1.4.0` changes the Spectrum server file format and
> requires a one-time manual copy of both Spectrum files (`/BIN/BRZX` +
> `/BIN/BRZX.BIN` on Classic, or `/DOT/BRZXN` + `/DOT/BRZXN.BIN` on Next)
> onto the SD card alongside updating the desktop client. Subsequent releases
> continue paired over-the-air updates through **Check Updates** and
> `bridgezx update`.

### Added

- **Direct Link (`Spectrum ↔ Spectrum`) P2P transfers:** `.brzx -send` and
  `.brzxn -send` detect whether the destination is a computer (`[PC]`), a
  Classic (`[ZX]`), or a Spectrum Next (`[NX]`) without disturbing a listening
  desktop client, adapt long names or collision-safe 8.3 aliases across the
  entire queue, transfer files in one pass with trailing CRC-16 checks,
  support empty (`0`-byte) files between `1.4.0+` Spectrums, and stop
  immediately when BREAK is pressed. Direct sends targeting a `1.3.0`
  Spectrum receiver fail cleanly with `Update receiver to 1.4.0+`.
- **Sender origin badge (`[PC]`, `[ZX]`, `[NX]`):** Both Spectrum servers show
  who is sending right before the IP address in the top status bar.
- **Up to 4 GiB minus 1 byte:** Single files and queues of up to 999 files can
  now reach `4,294,967,295` bytes in either direction when both peers are
  updated, lifting the 2 MiB ceiling. When targeting an updated Classic,
  compressible files between 2 MiB and 2 GiB sent from the PC are compressed
  in transit while leaving the SD card copy unchanged.
- **Two SD card switching (`D` key):** With two SD cards (such as a Next KS3, a
  KS1/KS2 with a second card, or a dual-slot divMMC), pressing `D` while waiting
  switches the receiving drive (`C:>`/`D:>` on Next, `hd0`/`hd1` on Classic).
  The destination, free space, and usage bar follow the active drive, and
  leaving BridgeZX restores the original drive.
- **Live speed chart in both directions on Classic:** Classic replaces its
  old overall progress bar with a real-time dotted UART speed graph during
  both receive and `-send` operations (over 10 visible queue lines per page),
  tracking the full queue and true UART transfer speed.
- **Direct SD sector reception on Next:** Receiving files of 4 KiB or larger
  writes contiguous clusters directly to the SD card with 16 KiB banked
  receive buffers where supported, reaching **122 KiB/s** (`2.0 MiB` in
  `16.8 s`) on a physical KS2 with ESP-AT `1.2.0.0` (up from `84 KiB/s` with
  2 KiB blocks and `47 KiB/s` with 1 KiB blocks).

### Changed

- **Desktop client, Classic server, and Next server all report version `1.4.0`**
  (**Direct Link**).
- **Fast Next startup & UI parity:** Next starts much faster by running server
  loading, CRC verification, and decompression at 28 MHz (restoring caller CPU
  speed on exit), adopts the dual-brightness `bridgezx` wordmark and `N` index
  column header matching Classic, renders mid-scale chart dots clearly inside
  filled columns, and plays the completion sound once at the end of a queue
  (errors still sound immediately).
- **2 Mbaud sending on older Next ESP firmware:** KS2 and KS3 boards whose ESP
  firmware has no passive receive (such as ESP-AT `1.2.0.0`) now send at
  2 Mbaud with hardware RTS/CTS flow control, transferring 4 MiB intact at
  **93 KiB/s** on a physical KS2; earlier Next boards without hardware flow
  control fall back cleanly to `230400` baud.
- **Faster Classic transfers in both directions:** Faster UART reading and
  transmission, aligned SD writes, faster CRC checks, SD read-ahead while
  sending, and lighter queue redraws shorten real transfer times in both
  directions (~`10.0 KiB/s` steady UART rate at 115200 baud when receiving on
  a divTIESUS; `128 KiB` test send down from `18.27 s` to `16.60 s`).
- **UART-based speed matching & chart scaling:** On `1.4.0+` Classic, desktop
  `VEL`/`AVG` match the Spectrum's UART-active counter (reporting between
  compressed blocks or at file completion, while decompression and SD writes
  still count in `TIME` and `ETA`). Next charts rescale dynamically up to
  `199 KB/s` in `10 KB/s` steps with retroactive redraw and darker active-row
  highlighting; uncompressed desktop receives omit initial socket-buffer bursts
  (`-- KB/s` for the first ~30 KiB).
- **Safer exit confirmation & error reporting:** Pressing BREAK while idle asks
  for confirmation before exiting; failed files across all batches of a large
  queue remain listed in the final summary (up to 10 on Classic, 8 on Next);
  cancelled transfers clear stale ETA and hold the last file progress and
  chart while reconnecting; multi-gigabyte queue totals format in `GB`; and
  legacy ESP Next boards show `OLD ESP FIRMWARE` in the desktop client.
- **Desktop staging for large files:** Outgoing computer files over 2 MiB are
  staged temporarily on disk (ensure free temporary storage equal to their
  combined size).
- **For maintainers:** Server binaries use a compressed indexed multi-section
  container and updated Next driver interface documented in
  [the protocol guide](docs/protocol-brxq-v3-global.md); `make -C server test`
  builds and runs the Z80/source suite in parallel via `server/run_tests.py`.

### Removed

- `.brzxn -fast` option on Next (automatic mode already uses 2 Mbaud when
  supported and falls back otherwise; `-fast` remains accepted as a no-op,
  while `-safe` stays for forced safe receive speed).

### Fixed

- **Mac client startup crash ([issue 4](https://github.com/IgnacioMonge/BridgeZX/issues/4)):**
  Desktop packages now bundle Qt 6.11.3, resolving crashes at launch on recent
  macOS versions (1.2.0 and 1.3.0 installs on affected Macs must be replaced
  manually).
- **Next sends containing long runs of `FF` bytes:** Files such as flash or
  ROM images no longer stall mid-transfer when sent from Next; Next scrambles
  payload bytes transparently for `1.4.0+` desktop clients (sending a 4 MiB
  image intact at **93 KiB/s** on physical hardware) and paces `FF`-heavy
  blocks cleanly in bursts (`36 KiB/s` on KS3) for older clients.
- **Next 2 Mbaud receive reliability:** Fixed mid-queue aborts and stalls at
  ~10 KiB/s by draining UART FIFO bursts cleanly, serializing active credits
  after SD writes, restoring the high baud rate after any ESP reset back to
  115200, and tightening desktop wait timeouts to 15 s so aborts surface
  promptly.
- **KS3 2 Mbaud handshake timeouts & SD reliability:** Accepted trailing
  doubled-byte glitches on short KS3 ESP replies at 2 Mbaud; waited cleanly for
  SD readiness during direct writes; fixed Next Wi-Fi updates, saved PC host
  saves, and browser menu installation failing when started outside `C:`;
  guarded +3DOS queries with interrupts disabled; and kept the `SAFE MODE`
  banner intact across incoming probes.
- **Chart, capacity bar & progress glitches:** Fixed Next charts starting flat
  at `0 KB/s`, drawing 1-pixel slits on tiny files, retaining rejected update
  charts, or flickering percentages; updated the disk bar to track the card
  selected for receiving; restored the destination header after failed
  updates; excluded failed Classic updates from subsequent speed averages; and
  kept large Next file progress near 100% until completion.
- **Classic BREAK, listener recovery & CLI validation:** Prevented buffered
  data during Classic BREAK from sending `AT` instead of cancellation to the
  PC; waited up to 25 frames before showing `Waiting for PC` (`AVG -- KB/s` if
  delivery remained unconfirmed); rejected unknown CLI `-option` flags (such as
  `.brzxn -sned`) instead of creating bogus directories; cleared failed `.BIN`
  entries on return to idle; and guarded `!`-prefixed directory names from
  triggering internal server relaunches.
- **Update & container verification hardening:** Retried the post-update check
  while the Spectrum reopens its socket; validated loader signatures, backup
  presence, stack bounds (`CLEAR` safety), cross-section reply matching in
  `-send`, full-operation 8.3 collision uniqueness across batches, trailing
  empty files in P2P queues, and single-batch byte budgets.

## [1.3.0] - 2026-12-09

**Round Trip** (1.3.0) lets a Classic ZX Spectrum and a Spectrum Next send
files and whole folders back to the computer, with the same BridgeZX screen
on the Spectrum and the same desktop window on the computer. Replace both
Spectrum files when you update (see **Changed**). The base wire capability
remains `q3`.

### Added

- **Send from the Spectrum.** `.brzx -send [HOST [PORT]] "PATH|MASK"` on
  Classic and `.brzxn -send [HOST [PORT]] "PATH|MASK"` on Next send a file, a
  folder with its subfolders, or the files that match a mask (`*`, `?` and
  `**/`, ignoring ASCII case), up to 999 files at once. PORT defaults to
  6144. The Spectrum announces the whole selection first, then shows the file
  table, per-file and overall progress and a final summary. Empty, hidden,
  system and dot folders are skipped. If the computer is not listening yet,
  the Spectrum keeps trying for about a minute, then offers another round.
- **Remembered computer address.** Each send saves its HOST [PORT]
  (`/BIN/BRZX.CFG` on Classic, `/DOT/BRZXN.CFG` on Next), so later sends need
  only the file or folder. `-send -to HOST [PORT]` saves the address without
  sending. On a first send, Next asks for the computer and port.
- **NextZXOS browser actions.** On NextZXOS 2.07 or later, open
  `BRZXMENU.DOT` once: the browser gains **seNd to PC** for files and folders
  and **Filter...** for a filename mask, with or without subfolders. Other
  browser entries are kept and the original menu is backed up.
- **Reception on the computer.** In the Qt window choose **Receive from
  Spectrum**, then **Enable reception**; the indicator shows **STOPPED**,
  **LISTENING** or **SPECTRUM CONNECTED**. Files go to Downloads/BridgeZX or a
  remembered folder, **Open folder** shows them, and the window shows the
  Spectrum command that saves this computer's address. The outgoing queue is
  kept when you switch direction. `bridgezx listen` does the same from the
  command line, writes to Downloads/BridgeZX by default and prints this
  computer's addresses.
- **Confirmed reception.** A CRC-16 check and a receipt from the computer
  tell confirmed, rejected and uncertain files apart. The computer recreates
  subfolders, refuses hidden, reserved or escaping paths, and replaces an
  existing copy only after the new file's CRC passes (`Replaced`), so sending
  again after a lost confirmation is safe. The per-file limit stays at 2 MiB.
- **Long names on Classic.** With esxDOS 0.9.0 or later and long names
  enabled (`LFN=1`), Classic keeps long names in both directions and shows
  `LFN SUPPORTED` at startup. Names keep up to 65 characters per folder or
  file and 126 per path; longer ones, and older esxDOS versions, use 8.3
  aliases.
- **Compressed transfers to Classic.** A file that compresses to half its
  size or less travels compressed and is expanded on the Spectrum. The file
  on the SD card, its name and its CRC are unchanged; other files are sent as
  before.
- BREAK returns Classic to BASIC while the server waits for files or a key,
  as Next returns to NextZXOS. The BASIC program, variables, UDGs and colours
  stay intact.
- `-unsafe` lets `.brzx` and `.brzxn` write inside `/SYS` and `/TMP` for one
  run.
- **F1** opens **About BridgeZX** and its update controls.
- README translations in French, German, Simplified Chinese, Japanese and
  Polish; the Spanish README is rewritten to match.

### Changed

- **Update both Spectrum files.** The release ZIPs carry matching pairs:
  `/BIN/BRZX` with `/BIN/BRZX.BIN` for Classic, and `/DOT/BRZXN` with
  `/DOT/BRZXN.BIN` for Next. When upgrading from 1.2.x, copy both files to
  the SD card: an older Classic receiver rejects the larger payload, and the
  Next payload needs the loader from the same build. From then on, Qt
  **Check Updates** and `bridgezx update` install the loader and the payload
  together over the network, with no SD card access and no manual reset, and
  check that the Spectrum is ready again. The previous loader is kept until
  its replacement is in place.
- **Classic `-send` runs inside `BRZX.BIN`** and borrows memory 32128-65280.
  If a BASIC program, `CLEAR` or the stack uses that range, it stops with
  `-send needs RAM 32128-65280 free` and changes nothing; an older payload
  shows `Update BRZX.BIN for -send`. Classic returns to BASIC after a key
  press, with the program intact.
- **Shared UART driver.** Both models drive the ESP through
  [UartZX](https://github.com/IgnacioMonge/UartZX) 1.0.0. Next requests the
  next 2 KiB block while it writes the current one to the SD card and catches
  the reply with the UART interrupt; a UART error fails only that file, and a
  damaged stream is recovered by resetting the ESP. On a real Next a 2 MiB
  file arrives in 33.5 s instead of 36.4 s.
- **Faster sending from the Spectrum.** Next sends at 2 Mbaud; if the ESP
  refuses the switch, it is reset once and that send stays at 115200 baud.
  Both models send each file in a single pass, computing the CRC as the data
  goes out. A real Next sent a 2 MiB file to the computer at about 96 KiB/s.
  Classic sends with far fewer CPU cycles per block (not yet measured on
  hardware).
- **New Spectrum screens.** Classic shows the bridgezx wordmark, the BOWL
  typeface and green progress bars while receiving (magenta while sending).
  Next draws its banner with a tilemap and its transfer list in Layer 2, with
  a shaded active row, a progress bar with its percentage, status icons and a
  speed chart, in violet and magenta while sending. Classic indents nested
  folders.
- Speed and remaining time are calculated from the original file bytes, so
  compressed transfers show real progress. Averages below 1 KiB/s show as
  `<1`.
- Faster CRC, decompression, mask matching and progress drawing on both
  Spectrum models, and less compression work on the computer, with the same
  wire protocol.
- The README is redesigned, with animated captures of both directions.
- For maintainers: server builds need the UartZX submodule
  (`git submodule update --init vendor/UartZX`), and
  `make -C server dev-payloads` builds payloads that allow `/SYS` and `/TMP`.
  Release CI runs the client tests on Windows, macOS and Linux and the
  binary tests on both Spectrum targets, and publishes only from
  `IgnacioMonge/BridgeZX`.

### Removed

- The standalone Classic sender; sending is built into `BRZX.BIN`.
- The "File transfers for Spectrum ZX / Next" tagline in the Qt window
  header.

### Fixed

- Next no longer waits 3.6 seconds on every empty ESP pull with firmware
  that answers it with a bare `OK`: a 410,112-byte file sent from macOS over
  Wi-Fi fell from 300-365 s to under 8 s.
- Next FAST reception is reliable again, and startup recovers from UART
  errors after a soft reset.
- Both models read ESP replies line by line and stop cleanly on malformed or
  truncated data, instead of failing a good transfer or stalling.
- BridgeZX receives files after NetChessZX DIRECT leaves the ESP in passive
  mode.
- Classic `-send` restarts the ESP once when it cannot configure it, for
  example after a Spectrum reset while receiving (not yet confirmed on
  hardware). Next `-send` resets a silent ESP before giving up.
- BREAK: cancelling a Classic send just before its file header no longer
  leaves an empty file on the computer; a cancelled `-send` closes the
  connection at once; and BREAK also works when CAPS SHIFT goes down a moment
  before SPACE.
- The receive destination is checked before listening (`DIR ERR`), a
  drive-qualified destination such as `D:/GAMES` is refused, folder names
  starting with digits are kept, and a long Next path keeps its folder name
  visible.
- A rejected update image returns to the listening screen and shows as a
  failed row; an image for the other Spectrum model is refused before
  connecting, and Next keeps its `-fast` or `-safe` mode across an update.
- A failed Classic `.brzx -send` returns an esxDOS error to BASIC. Both
  models check the host and port before saving them.
- Folder names with non-ASCII characters no longer stop a send. On Classic
  with `LFN=1`, accented Latin-1 letters are sent as plain ASCII (`Ñandú.txt`
  becomes `Nandu.txt`) and other characters as `_`. Two names that differ
  only outside Latin-1, with the same length and extension, arrive under the
  same name: the computer refuses the second and the folder send stops.
- A second receiver on the same computer port is refused on Windows instead
  of silently taking the transfer. Stopping or closing reception takes effect
  at once, even while a file is arriving.
- The packaged Windows client starts even when another program on `PATH`
  provides its own ICU DLLs.
- Automatic client updates are safer: they check the install folder first,
  retry a locked Windows bundle longer, report where the previous client was
  kept, refuse non-HTTPS redirects and check archive contents.
- The desktop client recovers from unreadable preferences, no longer waits for
  a slow network drive at startup, keeps the order shown in **On Spectrum**
  when sending, queues files added during a probe and marks unfinished files
  `Cancelled` after a cancelled send.
- The `bridgezx` command line works on consoles that cannot show every
  character.

## [1.2.0] - 2026-09-05

**Blazing Star** makes Spectrum Next transfers much faster, adds stock KS2
Wi-Fi compatibility and provides a clean return to NextZXOS.

### Spectrum Next

- Added automatic 2 Mbaud operation with a verified fallback to 230400 baud.
  The `.brzxn -fast` and `.brzxn -safe` options force either mode when needed.
- Increased compatibility-mode throughput without sacrificing transfer
  reliability.
- Added automatic support for the stock KS2 ESP Wi-Fi firmware without a
  firmware flash or a separate server. The desktop and command-line clients
  select the matching transfer mode, and the desktop labels compatibility mode
  as **LEGACY**.
- Added a clean exit: BREAK while idle returns to NextZXOS, restores the prompt
  appearance and machine state, and leaves the ESP at 115200 baud so tools such
  as NextSync work without a reset. BREAK during a transfer cancels it instead.
- Made startup faster and more reliable after soft resets, other Wi-Fi programs
  and previous BridgeZX sessions.
- Strengthened Wi-Fi address and listener checks while retaining support for
  older firmware with fewer status commands.

### Desktop client and Spectrum display

- Reports a transfer cancelled with BREAK on the Spectrum as a cancellation,
  instead of an unknown result.
- Corrected the SD-space indicator so refreshing it during a transfer keeps the
  same scale.

### Installation and updates

- Moved `BRZXN` and `BRZXN.BIN` from `/BIN` to the standard NextZXOS `/DOT`
  directory.
- The Next server requires its new loader, while automatic updates replace only
  `BRZXN.BIN`. Existing 1.1 Next installations must copy both files manually
  once; later server updates are automatic again.
- Classic remains in `/BIN`; its loader and transfer behaviour are unchanged.

## [1.1.2] - 2026-08-24

BridgeZX 1.1.2 is a reliability release. It hardens result parsing,
multi-manifest isolation, cancellation, self-update and Next ESP recovery;
reduces server work and payload size; and adds truthful SD status. The wire
protocol and the 1.1 loader contract remain unchanged.

### Reliability and protocol hardening

- Made file replies unambiguous: `ER` outranks ACK and a binary ACK is accepted
  only as the exact one-byte reply, preventing one spurious UART byte from
  shifting every later queue result.
- Kept active global operations isolated from nonzero-index manifests, partial
  foreign headers, malformed cancel envelopes and unrelated socket closures.
- Clarified that independently versioned components interoperate by wire
  compatibility, and documented server autoupdate's trusted-LAN security
  boundary.

### Desktop client

- When Probe reports a Classic or Next server, the right-hand banner mosaic
  becomes a cropped studio image of that machine (48K rubber-key Spectrum or
  Spectrum Next). The photo fades in and out over 280 ms instead of swapping
  instantly; its left edge still dissolves into the wordmark and tagline.
  Disconnect, a failed probe, or an IP change restores the colour squares.
  The Classic rainbow badge sits almost on the window's right edge.
- Replace the painted BridgeZX title in the desktop banner with the wordmark
  graphic, sized to the banner height, and the two-line tagline
  "Universal Multifile Downloader" / "for Spectrum ZX / Next" beside it. The
  About dialog still uses the existing logo.
- Force a dark native title bar on Windows (DWM immersive dark mode, plus
  Windows 11 caption colours that match the Fusion background). On Linux,
  request a dark frame through `_GTK_THEME_VARIANT` where the window manager
  honours it. macOS already follows the application colour scheme.
- Made GUI cancellation and worker cleanup ownership-safe, including recovery
  when a Qt thread does not stop within the bounded wait.
- Added target-specific CLI update validation, bounded extraction cancellation,
  explicit reporting for skipped directory symlinks and clean CLI interruption
  or missing-GUI-dependency errors.
- Ask for confirmation before closing the desktop while a transfer is active;
  declining keeps the transfer and window untouched.

### Classic and Next servers

- After a Next soft reset, cold start now GPIO-resets the ESP before opening
  `:6144`. A leftover `CIPSERVER`/`CIPMODE` session from NetChessZX or
  MirrorShift could answer AT and show **Waiting for files** while the desktop
  probe saw the port closed. Soft restore now also sends `CIPMODE=0` before
  mux/server changes.
- Redesigned the Spectrum banner with a compact `.2` version suffix,
  a unified BridgeZX name on Classic and Next, platform and esxDOS/NEXTOS
  version identification, uppercase copyright text, and a fixed 12-character
  SD meter. Each character has empty, quarter, half,
  three-quarter and full states, giving 48 usage steps without moving the
  surrounding text. Classic reads the real esxDOS medium, Next reads
  NextZXOS/+3DOS, and ZEsarUX explicitly reports its virtual medium.
- Refresh SD capacity and usage after completed transfers and between
  manifests of long operations, only inside the idle reply window and never
  while receiving a payload.
- Moved the 128-byte BRXQ `path_buf` out of the payload image into uninit RAM
  at `#7D80`, directly below `dir_buffer`. It was a `ds` reservation shipping
  128 zero bytes inside every payload. `buildPathBuf` still rewrites and
  NUL-terminates it before every read, `PrecreateManifestDirs` initializes it,
  and a layout ASSERT guards its extent against `dir_buffer`.
- Applied safe structural reductions to finish at 15,501 bytes for Classic and
  16,187 bytes for Next. The loaders remain 684 and 690 bytes respectively.

## [1.1.1] - 2026-08-16

BridgeZX 1.1.1 is a maintenance release for the 1.1 client and Spectrum
servers. It keeps the existing wire protocol and remains compatible with the
1.1 loaders.

### Desktop client

- Reset the preparation progress bar and transient error text after a startup
  or handshake error has been acknowledged, leaving the application ready for
  another send.
- Fixed cancellation recovery so the server check can itself be cancelled and
  a later automatic probe, including one after changing between Classic and
  Next IP addresses, always restores **Send queue** mode.
- Made the folder chooser more responsive on macOS by using a lightweight list
  view, avoiding custom directory-icon lookup and relying on the file model for
  directory navigation.
- Replaced the oversized native indeterminate progress animation with a short,
  predictable yellow segment while a transfer is being prepared.
- Read each queued file once into a bounded snapshot so its CRC and transmitted
  payload always describe the same bytes. A file changed during preparation or
  sending now cancels the accepted operation cleanly instead of leaving an
  ambiguous queue state.
- Bundled a portable CA store and use it explicitly for GitHub update checks,
  avoiding certificate failures caused by non-portable build-machine OpenSSL
  paths in packaged clients.
- Standardized transfers on `TCP_NODELAY` and removed the experimental Nagle
  command-line switches.

### Classic and Next servers

- Replaced short poll-count gaps with IM2 wall-clock deadlines while parsing
  `+IPD` on Classic, and gave `AT+CIPSEND` replies enough time on both targets
  to avoid false failures after a file has already been committed.
- Prevented Next passive-receive reply handling from consuming the next
  asynchronous `+IPD` notification, eliminating avoidable multi-second stalls
  and payload timeouts.
- Preserved an active multi-manifest operation and its lease across Wi-Fi
  disconnect/recovery chatter while the server is waiting for the next
  manifest.
- Painted the first **Receiving 1/N** status before acknowledging the manifest,
  so Classic no longer performs a long status redraw while UART payload bytes
  may already be arriving.
- Hardened CRC-error and filesystem-close recovery: stale socket-close state is
  no longer carried into a later session, failed error replies restore the TCP
  listener, and temporary files are cleaned without repeating an ambiguous
  close.
- Kept the Next IM2 interrupt window under the caller's control while switching
  the resident server to turbo speed.

## [1.1] - 2026-08-13

BridgeZX 1.1 — Beyond 99 makes up to 999 files one correlated operation,
adds target-aware directory trees and introduces independently recoverable
desktop and Spectrum component updates.

### Global queues

- Replaced independent BRXQ v2 sessions with correlated BRXQ v3 operations for
  1–999 files.
- Added one TCP connection per manifest, nonzero operation ids, strict
  ordinal/offset validation, an inter-manifest lease, and correlated
  `BRXCANCEL`.
- Kept only the active manifest in Spectrum RAM while preserving global file,
  byte, time, directory, and error totals.
- Added global three-digit row/status/footer numbering and one 64-column final
  summary without visible batch transitions.
- Changed the Spectrum live ETA from the active file to the complete correlated
  operation, using exact global remaining bytes, the current transfer speed and
  a saturated `HH:MM:SS` display. Manifestless updates retain per-file ETA.
- Made the current server greeting, matching target, and exact product version
  mandatory. Removed the legacy bootstrap and all normal BRXQ v2,
  `dir1`, and manifestless compatibility paths.
- Kept autoupdate as an exclusive one-file payload flow; the loader still
  requires paired manual installation for the first 1.1 deployment.

### Command-line client

- Added `send --destination REMOTE_PATH` to prefix files and directory trees
  relative to the active Spectrum server directory, with target-independent
  validation before probing and final Classic 8.3/Next path validation after
  target discovery.

### Component updates

- Added a digest-verified release manifest with independent client and server
  versions, exact platform/target assets, and a paired wire-capability gate.
- Added packaged Qt client self-update on Windows, Linux and macOS with bounded
  extraction, POSIX atomic exchange, durable Windows recovery, startup
  acknowledgement and rollback.
- Added high-contrast update status messages and byte-accurate package download
  progress in the shared Qt progress bar.
- Hardened combined updates: retain verified client stages after uncertain or
  partial server outcomes, retry Windows bundle swaps, preserve startup recovery
  state until its ACK is durable, and allow independent server updates when no
  desktop package exists for the host.
- Made update downloads cancellable without blocking Qt shutdown and verified
  all required wire capabilities after a server restart.
- Retained the previous desktop bundle until the replacement exits cleanly,
  recovered deferred cleanup on later launches, and removed only update
  artifacts left unreferenced for at least 24 hours.
- Required an explicit readiness acknowledgement from the detached installer
  before closing the old GUI, replaced the Windows `os.access` guess with a
  real parent-directory rename preflight, and
  revalidated every extracted path after `ditto`, ZIP, or filtered TAR extraction.
- Switched Linux release archives to native `tar`, preserving and verifying the
  packaged launcher's executable mode.
- Kept source/virtual-environment clients read-only and preserved legacy
  manifestless releases as server-only updates.
- Versioned raw server payload assets; legacy unversioned aliases are published
  only when the server version matches the release tag.

### Desktop client

- Unified the Qt build and packaging behind `client/scripts/build.py`, which now
  owns the virtual environment, pinned PySide6/PyInstaller dependencies,
  platform metadata and the release archive. The per-platform scripts remain as
  thin compatibility launchers.
- Added selection of several folders in one dialog, and reported scan progress
  and results without blocking the interface.
- Showed the connected Spectrum target next to the readiness indicator, and
  probed the remembered server on startup.
- Reworked queue feedback: clearer preparation and cancellation states, animated
  transfer progress, brighter transfer statistics and a corrected column layout.
- Optimized queue rendering and transfer responsiveness for long queues, and
  moved large-queue preflight off the Qt thread.

### Spectrum display

- Optimized the 64-column renderer and removed a redundant final redraw and an
  extra summary separator.
- Switched the completion screen to a static layout with aligned, tightened
  counters.
- Clarified the preparation statuses shown between batches and optimized
  inter-batch directory preparation.
- Shrank both server payloads by 109 bytes.

### Fixed

- Sampled live transfer speed from about 100 ms instead of waiting a full second
  and a whole KiB on the current file, which previously froze `VEL` and `ETA` at
  their last values for queues of small or fast files. The rate is now computed
  from exact bytes and rounded to the nearest integer, with `<1` for sub-KB/s.
- Read the per-file elapsed time as 24-bit ticks so transfers longer than the
  16-bit tick window no longer wrap and corrupt time, speed and ETA.
- Fixed carry propagation in the 24-bit shift of the speed divisor.
- Fixed the filename reported by the CRC delete status.
- Fixed Qt cancellation recovery and the presentation of cancelled files.
- Corrected the Next UART interrupt guard range covered by the server tests.

### Documentation

- Replaced the release screenshots with a curated set: twelve Spectrum captures
  per target plus the Qt client on Windows, macOS and Linux, under
  `assets/screenshots/release-1.1`.
- Added the capture tooling under `tools/`, which drives the real transfer
  engine against an emulated server and pulls native 512×384 frames through the
  ZEsarUX remote protocol.
- Reworked the English and Spanish root READMEs as the product and Spectrum
  server guide, and added dedicated bilingual client guides under `client/`.

## [1.0] - 2026-08-06

BridgeZX 1.0 — Twin Spectrum replaces the Windows-only 0.5.x product with a common Qt/Python
client and separately hardened Classic ZX and Spectrum Next servers. This
section describes the public change from `v0.5.3` to `v1.0`; temporary
diagnostic builds and reverted experiments are recorded only where they
explain the accepted result.

### Highlights

- Added a dedicated release server target for **Spectrum Next** alongside the Classic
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

[1.4.0]: https://github.com/IgnacioMonge/BridgeZX/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/IgnacioMonge/BridgeZX/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/IgnacioMonge/BridgeZX/compare/v1.1.2...v1.2.0
[1.1.2]: https://github.com/IgnacioMonge/BridgeZX/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/IgnacioMonge/BridgeZX/compare/v1.1...v1.1.1
[1.1]: https://github.com/IgnacioMonge/BridgeZX/compare/v1.0...v1.1
[1.0]: https://github.com/IgnacioMonge/BridgeZX/compare/v0.5.3...v1.0
[0.5.3]: https://github.com/IgnacioMonge/BridgeZX/releases/tag/v0.5.3
[0.5.2]: https://github.com/IgnacioMonge/BridgeZX/releases/tag/v0.5.2
[0.1.0]: https://github.com/IgnacioMonge/BridgeZX/releases/tag/0.1.0
