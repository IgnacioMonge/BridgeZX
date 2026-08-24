# Historical Next Release Readiness Ledger

Archived from routed MEX context on 2026-08-14. This file preserves the full
chronological evidence, measurements, rejected explanations, and hardware gates.
It is not current-state memory. Start with
`.mex/context/release-readiness.md` and open this ledger only when a cited gate
or historical failure needs inspection.

Initial audit baseline: `fee79cea8fa80735235f82a9843a7425bd6c175b`.
The D11 gate records the first production hardware acceptance; N12/N13 come
from the post-gate audit of `b6e79a7` and require a new hardware gate.

## Tracked release findings

| ID | Confidence | Defect | Evidence / consequence |
|----|------------|--------|------------------------|
| N1 | hardware-confirmed; D11 gate passed | A passive `CIPRECVDATA` `ERROR`, zero length, or missing response depended on a fresh one-shot `+IPD`; once an interleaved notification was consumed, the transfer timed out. | D6 adds three bounded, idempotent retries of the same socket pull before waiting for another notification or aborting. |
| N2 | hardware-confirmed; D11 gate passed | Asynchronous ESP URCs were destructively consumed while `+CIPRECVDATA` was expected. | D5 captured an interleaved `+...` boundary. D7 timed out after a client reset, while source proves the same parser discarded `<id>,CLOSED`. D8 parses both URCs without abandoning the pending response. |
| N3 | proven; D11 gate passed | `readByteShortTimeout` is 50 CPU polls, so its real duration changes roughly 8x between 3.5 and 28 MHz. | D6 uses the existing IM2 wall-clock timeout for the complete passive pull/URC headers; unrelated short AT paths remain unchanged. |
| N5 | hardware-confirmed; D11 gate passed | `sendReply4` used to retry an ambiguous `CIPSEND`, and the AT helpers could mask UART transmit failure. Requiring a textual post-send receipt is not portable across supported ESP firmware. | D9 proved invalid when its post-send parser aborted after the client had received the ACK. D10 removes that firmware-dependent gate, retains no-retry semantics, propagates UART TX failure, and completed repeated Qt batches plus network autowakeup on real hardware. |
| N6 | hardware-confirmed; D11 gate passed | Soft recovery sent `CIPMUX`/`CIPRECVMODE` before closing links and stopping `CIPSERVER`, which can force an unnecessary full reset. | D7 failed to recover `READY` within 38.13 seconds after cancellation. D8 closes links and stops the server before reconfiguration. |
| N7 | proven; D11 gate passed | AT transmit failure could be masked. `Uart.write` returns carry after its bounded wait, but `espSendAtCmdZ`/`espSendCmdZ` continued and the later segment replaced that result. | D10 stops at the first failed string segment, preserves carry through the AT prefix/body/CRLF helpers, and makes `sendReply4` reject a failed `CIPSEND` command or payload byte. |
| N8 | proven; D11 gate passed | `.waitIPD_gotByte` stored any ASCII digit from ESP chatter as `incoming_socket_id`. | Under `NEXT_UART`, the parser now writes that variable only after a complete `+IPD` socket field or a validated `<id>,CLOSED` prefix. It preserves the notified mux link rather than incorrectly forcing `active_socket_id`. Classic retains its existing parser because its payload is at the fixed ceiling and has no matching hardware failure. |
| N10 | hardware-confirmed; D11 gate passed | NextZXOS returns valid CWDs as `C:/DIR/`, while `checkProtectedDir` accepted only `/DIR`; it also failed to treat `/BIN/` as the live payload directory. | D7 accepts one validated letter-drive prefix, still fails closed on malformed/relative forms, and protects the live payload with or without one trailing slash. |
| N11 | hardware-confirmed; D11 gate passed | A sustained transfer can time out immediately after attempting a passive pull, before recognizing `+CIPRECVDATA` or `ERROR`. | D4 captured `T/S01` at both 3.5 and 28 MHz; D5 localized it to `S12/X00`. D6 owns the fix in the passive parser. |
| N12 | hardware-confirmed; post-gate passed | The IM2 tick ISR preserved `HL` but not `AF`; `INC HL` could change the flags between a foreground compare and its conditional branch, including the CRC loop. | The ISR now wraps its body with `PUSH AF`/`POP AF` and asserts that its 14 bytes remain below the vector table. Mixed-CRC gates passed on Classic and Next. |
| N13 | hardware-confirmed; post-gate passed | `Wifi_ResetESP` treated a few milliseconds of empty UART polls, or one normal gap inside `ready`, as reset failure. | Reset now uses one 251-tick IM2 deadline per attempt, keeps the 4096-byte chatter cap, and tolerates empty polls between every character. A protected live-payload transfer recovered without `ESP error`. |
| N14 | hardware-confirmed; audit-backlog gate passed | The legacy no-manifest file path ran `F_GETFREE` after accepting the file header, while a Classic peer may already be streaming into the UART. | Only the manifest idle-window pre-check remains. Legacy disk-full is reported by checked `FWRITE`, followed by the existing partial-file cleanup and listener recovery. |
| N15 | proven; host boundary model passed | `Div16` truncated the 17th remainder bit, producing wrong results for divisors at or above `#8000`. | The carry path now performs the guaranteed-success modulo subtraction. All current callers already guarantee a non-zero divisor. |
| N16 | proven; Next hardware gate passed | The generic Next receive loop re-armed the IM2 timeout for every byte, leaving only about 2% cycle margin at 115200 baud and 3.5 MHz. | After storing a byte it now polls the UART immediately and only re-arms the idle timeout when the burst ends, reducing the hot path from about 298 to 201 T-states per byte. |

## Hardware capture 2026-08-03

The D4 128 KiB single-file run failed while the client had submitted 43,008
bytes. The persistent band was:

`DT S01 N00 P0011 E0000 I0004 R00019FAC A00`

- `T/S01`: timeout after starting a `CIPRECVDATA` request; no recognized pull
  header followed that attempt.
- `N00`: the real Next was running at 3.5 MHz.
- `P0011/E0000/I0004`: 17 pull attempts, no empty/error pull, four accepted
  `+IPD` notifications.
- `R00019FAC`: 106,412 bytes remained, so the server had committed 24,660.
- `A00`: the ACK-prompt collision path did not run.

This capture does not trigger N1's empty-pull deadlock and does not support N5
as the initiating fault. It also did not time out inside the payload loop or
after `checkOkErr`. The unresolved boundary is now the pull command/response:
the request may fail to transmit (N7), its response may be destructively parsed
(N2/N3), or the ESP may stop responding under the current cadence.

The same D4 payload was then run after `RUN AT 3`. The persistent band was:

`DT S01 N33 P004C E0000 I0003 R0000163C A00`

- `N33`: NextReg `#07` confirms 28 MHz (`bits 1:0 = 3`).
- `P004C/E0000/I0003`: 76 pulls, no empty/error pull, three accepted `+IPD`s.
- `R0000163C`: only 5,692 bytes remained; 125,380 had been committed.
- The unchanged `T/S01` boundary rules out a fix based only on raising CPU speed.
  Its much later occurrence proves that timing or cadence materially affects it.

D5 then repeated the 128 KiB transfer at 28 MHz and captured:

`DT S12 N33 P0011 E0000 I0004 R00019FAC X00`

- `S12`: a `+...` line failed to match the expected pull header.
- `X00`: every UART transmit completed; N7 did not initiate this failure.
- The capture proves destructive or fragmented plus-header parsing. By itself it
  cannot distinguish an interleaved `+IPD` from a truncated `+CIPRECVDATA`.
- D6 covers both cases: it parses `+IPD` explicitly and replaces the
  CPU-poll-based header budget with the existing IM2 wall-clock timeout.

D7, including the drive-prefixed CWD fix, completed the same 128 KiB file from
`C:/BRZXTEST/`: the client received `OK` for all 131,072 bytes in 42.4 seconds.
There was no false `Protected dir`, BrokenPipe, abort, or physical reset. This is
the first hardware pass of the reproducer; the sustained/multifile gate remains.

D7 then completed two consecutive 40-file batches without user intervention:
each batch transferred 267,526 bytes, returned `OK` for 32 valid files and the
expected `ER` for eight deliberately bad CRCs, and finished in 53.2 and 55.3
seconds. The second connection confirms network autowakeup after the first
batch.

A subsequent two-file run completed all 2,400,002 bytes (1,100,001 and
1,300,001 bytes). The Next displayed both files as successful, returned to
`Waiting for files`, and an immediate post-run probe returned `ready: Ready`.
This passes the large-file gate without a physical reset.

D7 then cancelled `CANCEL.BIN` after the client submitted 131,724 of 1,100,001
bytes. Recovery did not reach `READY` within 38.13 seconds, and hardware showed:

`DT S09 N11 P003B E0004 I0039 R000F1197 A00`

`T/S09` proves the server timed out in `.waitIPD` after cancellation. Source
inspection independently proves that `<id>,CLOSED` was discarded while a
passive pull response was pending; together they make that mechanism likely,
not directly observed. D8 recognizes the complete active-socket `CLOSED` URC in
that parser and moves server-off before mux/passive-mode reconfiguration.

D8 repeated the same cancellation point and recovered `ready: Ready` in 3.87
seconds without a physical reset. The first post-update 40-file batch completed,
but the second reached 40/40 and displayed `Transfer Completed` while the client
remained in its final ACK wait. This hardware-confirmed an ACK/listener liveness
failure, but did not prove that textual `SEND OK` was required. Two subsequent
`PING` connections did not trigger autowakeup and the screen remained on
`Transfer Completed`. D9 tested the receipt hypothesis while retaining the
no-retry rule.

D9 was rejected on hardware immediately after warm reload. Its first PING ACK
reached the client, but the server then displayed:

`DP S05 N00 P0001 E0000 I0001 R00000000 X00`

`P/S05` with `R=0` and `X00` proves the transfer and UART writes had completed;
the new post-send `checkOkErr` alone caused the protocol abort. D10 therefore
does not depend on `SEND OK` text. It preserves D8's no-retry rule and makes
the existing UART carry result authoritative through every AT string segment.

D10 was installed directly on the Next SD and remained healthy after the CLI
reported `not_running`: the server had processed the PING and returned to
`Waiting for files`, but the probe's one-second client deadline expired before
the ACK. The normal Qt transfer path, which already allowed four seconds,
completed the full list, autowoke from `Transfer Completed`, and completed a
second list. A further clean-network repeat also completed normally. Long
mid-file pauses seen while another large router transfer was active disappeared
when that competing traffic stopped; treat them as TCP backpressure under
congestion unless reproduced on an otherwise idle network. The client probe now
uses the same four-second deadline as the transfer handshake.

D11 was installed by autoupdate (11,838 bytes); the client observed the ACK,
warm restart, and a reachable server after 10.6 seconds. Three consecutive
40-file mixed-CRC batches then completed in 83.1, 83.6, and 82.2 seconds:
120 outcomes total, 96 expected `OK`, 24 expected `ER`, and zero aborts. The
second connection exercised network autowakeup without user intervention.

The same build subsequently accepted two files over 1 MiB (1,100,001 and
1,300,001 bytes), returned `OK` for both 2,400,002 bytes, and was `READY` after
466.3 seconds. A final cancellation cut `CANCEL.BIN` at 131,724 of 1,100,001
bytes and recovered `READY` in 9.91 seconds without a physical reset.

The production Next payload (11,413 bytes, diagnostics disabled) was then
installed by autoupdate and reachable after 10.3 seconds. Its final 40-file
batch completed in 84.0 seconds with 32 expected `OK`, eight expected `ER`, and
no abort or listener failure.

The same production payload accepted `LIMIT2M.BIN` at the exact client limit of
2,097,152 bytes. Client data and header both used CRC `C4EC`; the server returned
`OK` after 367.8 seconds and an immediate follow-up probe returned `READY`.

## Next throughput gate 2026-08-05

The hardened `main` payload completed the standard 40-file mixed-CRC batch in
105.0 seconds on the real Next, versus 54.9 seconds on Classic. Running the
resident Next server at 28 MHz while retaining the validated passive protocol,
2 KiB pulls, and 115200 baud reduced the same Next batch to 44.8 seconds. All
32 valid files returned `OK`; all eight deliberate CRC failures returned `ER`.
Classic remained byte-identical (`af05ee03...`).

The same build then accepted 1,100,001- and 1,300,001-byte files in one session:
2,400,002 bytes, two correct CRCs and two `OK` replies in 339.1 seconds, followed
by a successful `READY` probe. This is 27.3% faster than the 466.3-second D11
large-file gate. Next payload size was 11,481 bytes, SHA-256 `09ac1ec4...`.

A separate 230400-baud build completed the 40-file batch in 39.8 seconds, but
its large-file run fell to 4.5 KB/s after 520 KiB and was stopped. It was
rejected and the 115200 build restored by autoupdate. Likewise, an earlier
8192-byte passive-pull experiment was invalid: the real ESP rejected the pull
above its supported 2048-byte limit and wedged the listener. Neither change is
part of the accepted optimization.

## Guarded 230400 acceptance gate 2026-08-06

The earlier single long-run rejection did not control the UART transition or
recovery state. The accepted candidate keeps the ESP `UART_DEF` and every
startup/reset/autoupdate handoff at 115200. Only after the TCP listener is ready
does it issue volatile `AT+UART_CUR=230400,8,1,0,0`, wait two frames, change the
Next divisor, drain the UART, and require a fresh `AT`/`OK` at 230400. A failed
transition performs a hardware ESP reset and restores the 115200 listener.

Three consecutive 10-file gates transferred 1,417,216 bytes each with the 1 MiB
file fifth: 30 `OK`, no CRC error, no 520 KiB knee, and `READY` after each pass.
Elapsed time was about 87 seconds versus a three-run 115200 median of 150.5
seconds, an improvement of about 41.8%. A controlled cancellation at 143,360
bytes recovered `READY` in 4.61 seconds; an immediate 3,073-byte bad-CRC file
returned the expected `ER` and a fresh PING answered in 0.05 seconds. Warm
autoupdate back to the accepted 11,481-byte 115200 payload succeeded twice.

The final soak ran five differently named eight-file queues. Each round carried
about 2.84 MB, including approximately 1.2 MB and 1.4 MB files; the large-file
CRC failure alternated between them and every rejection was followed by more
files. Across 14,208,310 bytes, all 30 valid files returned `OK`, all 10
intentional CRC failures returned `ER`, every round returned `READY`, and
transfer times stayed between 171.5 and 176.5 seconds (about 16.03 KiB/s
overall) without a degrading trend. The final Next payload is 11,718 bytes;
Classic rebuilt byte-identical to the accepted 10,938-byte artifact. Server
assembly completed with zero errors/warnings and all 84 tests passed.

## Confirmed resolved findings

- The Next CWD buffer is 256 bytes at `#7E00`; Classic retains 128 bytes at
  `#7E80`. The fixed layout assertions prevent overlap.
- Unknown CWD forms now fail closed and drive-query failures are propagated by
  unlink/rename helpers. N10 verifies that the hardening did not make valid Next
  paths unusable.
- The Next loader/payload use the target-specific `BRN1` signature, larger
  payload ceiling, and `/BIN/BRZXN*` paths.

## Residual hardening, not release blockers

- The Next UART driver intentionally consumes only the documented data-ready
  bit needed by its ABI. Other status bits remain uninstrumented. No hardware
  capture implicated overflow, and adding per-poll diagnostics would change the
  timing being measured; revisit only with an authoritative bit contract and a
  failing capture.
- Classic retains the permissive top-level digit parser because its payload is
  at the fixed loader ceiling. The validated `<id>,CLOSED` parser is Next-only,
  matching the audited and hardware-tested failure scope.

## Independent-audit backlog — reviewed

- Confirmed: the legacy no-manifest path called `F_GETFREE` after the file
  header, when an old client may already be streaming. The manifest path keeps
  its whole-batch pre-check in the idle window; legacy now relies on checked
  `FWRITE`, whose existing abort path deletes a partial file. A manifest-less
  transfer passed on both Classic and Next hardware.
- Confirmed: `Div16` discarded the 17th remainder bit for divisors at or above
  `#8000`. The overflow branch now performs the guaranteed-success subtraction;
  a host model covers the unsigned boundary cases. Current callers use non-zero
  divisors and normally stay below the old ceiling, so this was latent UI
  arithmetic rather than the transport failure.
- Confirmed optimization: Python's `binascii.crc_hqx` is wire-equivalent to the
  removed bit loop, including incremental updates. On a deterministic 2 MiB
  buffer it reduced CRC time from 0.956443 s to 0.003653 s (261.8x).
- Retained unknown: Classic has 1,246 bytes between the queue buffer and stack
  top, including unmeasured divMMC/esxDOS internal stack use. Static paths are
  balanced and the build asserts 1,024 bytes; measure on hardware if stack
  instrumentation is added, but no speculative layout change is justified.
- Not changed: Next FIFO-full polling, a TX-side RX cache, and a larger fixed AT
  reply budget lack a failing capture after the D11/N12/N13 hardware gates.
  Likewise, grouping `FWRITE` beyond the validated 2 KiB cadence would trade
  larger retry/loss windows for unmeasured throughput. Revisit only with a
  clean-network failure or an isolated benchmark.

### Kimi follow-up disposition

- F1/F5 (passive liveness and CPU-dependent header gaps) are N1/N2/N3/N11;
  bounded pull retries, explicit interleaved URC parsing, and IM2 deadlines are
  already hardware-gated.
- F2 (ambiguous ACK retry) is N5/N7; `CIPSEND` is never retried after an
  ambiguous prompt and UART transmit carry is authoritative.
- F3 (recovery order) is N6/N13; links/server are stopped before mux/passive
  reconfiguration and reset matching tolerates real UART gaps.
- F4's digit-chatter corruption is N8. Replacing `incoming_socket_id` with the
  active ID remains rejected because the notified mux link is authoritative.
- F7 (`CLOSED` during a passive pull) is covered by N2's complete URC parser.
- F6/F8 do not justify changing the validated 2 KiB pull cadence: passive
  payload does not stream during SD/UI pauses, and no clean-network capture
  implicated a full FIFO or ESP firmware lockup.
- The remaining measurable timing weakness came from the independent
  Claude/Grok review and is now N16; no firmware-specific behavior was added.

## Rejected explanations

- The Next RX FIFO is not 16 bytes and is not absent; it is 512 bytes on the
  supported core. A 2048-byte passive pull is not by itself proof of overflow.
- Passive payload does not stream during SD writes, CRC, or beeps; the ESP only
  emits it after `CIPRECVDATA`. Those pauses may lose a one-shot URC, which is N1.
- Replacing the normal pull's `incoming_socket_id` with the active socket is not
  a valid general fix under `CIPMUX=1`.
- Invalid-manifest `recv_keep_ui` is deliberate, not leaked transfer state. The
  zeroed receive block clears manifest/header state, while preserving the socket
  ID lets the server consume the client's immediate `CLOSED`; `send_queue`
  always closes that socket after the manifest `ER`.
- Qt, CLI, and the manual harness share the transfer engine; both reproduced the
  failure. Emulator success does not validate ESP timing or FIFO behavior.
- Static layout, stack balancing, IM2 deadline arithmetic, CRC bounds, and
  manifest bounds have no current evidence of causing the hardware stall.

## N12/N13 hardware gate — passed

The branch also moves 45/46 bytes of zero-initialized payload data into
the asserted `#7F38..#7F65/#7F66` scratch range. Fresh payloads are 10,902 bytes
Classic and 11,374 bytes Next, leaving 58 and 850 bytes below their ceilings.

- Next autoupdated to 11,374 bytes, completed two 40-file mixed-CRC batches
  (64 `OK`, 16 expected `ER`) with network autowakeup, then rejected a normal
  `BRZXN.BIN` transfer in `/BIN`, showed `Protected dir`, returned to
  `Waiting for files` after a key, and answered a final `READY` probe.
- Classic autoupdated to 10,902 bytes, completed the same two mixed-CRC batches
  with autowakeup, and answered a final `READY` probe.
- Fresh automated verification passed 74 server tests and 55 client tests.

## Independent-audit backlog gate — passed

Fresh production payloads are 10,875 bytes Classic and 11,347 bytes Next.
Both targets installed them by autoupdate and were reachable after warm restart.
Each then accepted the same 3,038-byte legacy file without a `BRXQUEUE`
manifest, returned `OK` for CRC `824B`, and answered a final `READY` probe.
Fresh automated verification passed 76 server tests and 56 client tests.

## N16 hardware gate — passed

The Next autoupdated to the 11,356-byte payload and was reachable after warm
restart. Two consecutive six-file mixed-CRC batches each transferred 70,161
bytes, returned five expected `OK` results and one expected `ER`, and exercised
network autowakeup between runs. A final probe returned `READY`. Classic is
byte-identical to the preceding 10,875-byte gated build.

## Client transfer-integrity gate — passed

The client now treats every `ER` as a recoverable per-file result, preserves
the sizes captured with each file header when building the manifest, separates
reply timeout/peer-close/socket-error diagnostics, reports `Ctrl-C` after the
last payload byte as an unknown outcome, and publishes configuration updates
with an atomic sibling-file replacement.

On real hardware, both the Next and Classic accepted the same four-file batch
with three consecutive bad
CRCs followed by one valid file: `ER`, `ER`, `ER`, `OK`. Both answered a final
`READY` probe. Fresh automated verification passed 79 server tests and 78
client tests; the independent verifier found no wire-format change.

## Desktop release robustness gate — passed

The CLI exposes `update --target {classic,next}` without target autodetection:
Classic keeps the compatible default, while Next selects
`server/build/next/brzxn.bin`. Late Qt worker signals now return immediately
during shutdown, and ordinary probes receive the existing cooperative cancel
callback.

Fresh payloads retained the audited hashes and signatures: Classic `BRX1`,
10,875 bytes; Next `BRN1`, 11,356 bytes. The new CLI autoupdated the real
Classic in 9.3 seconds and the real Next in 10.9 seconds; both answered a final
`READY` probe. Automated verification passed 79 server and 84 client tests.

An isolated macOS package build completed without touching `/Applications`.
Removing the blanket PySide6 collection reduced the app from 626 MB to 96 MB
and excluded the Python `PySide6.QtNetwork` module; the native QtNetwork
framework remains as a Qt plugin dependency. PowerShell syntax was parsed, but
the Windows bundle still requires its release build on Windows hardware.

## Z80 timeout and CWD hardening gate — passed

The Next top-level `+IPD` parser and the four-byte reply prompt now use one
IM2 wall-clock deadline instead of CPU-speed-dependent polling. A lost passive
notification gets exactly one additional bounded pull round after the normal
retries; only accepted payload data rearms that recovery. The reply path still
sends `AT+CIPSEND` and its payload at most once.

Both targets now reserve a 256-byte CWD buffer at `#7E00..#7EFF`, ending exactly
at `Display.glyph_buf=#7F00`. The duplicated 32-bit shift routine was removed.
Fresh artifacts are Classic `BRX1`, 10,869 bytes, SHA-256
`4ab9dba6c53a91a77f1996f05d74431a780fb52f8f450a85e2564b40f8ceeb64`, and
Next `BRN1`, 11,418 bytes, SHA-256
`59f83473d1bc352fd9a21cee6653a221e033184043fea7ca0303dce0e1c1b5fc`.
Automated verification passed 79 server and 84 client tests.

Both real machines accepted autoupdate and returned `READY`. The Next completed
a 40-file mixed-CRC batch, a second network-autowoken batch, two files totalling
2,400,002 bytes in 387.5 seconds, and a mid-file cancellation with `READY` in
9.87 seconds. The Classic completed 40 files (32 `OK`, 8 expected `ER`, 267,526
bytes) and returned `READY`. No emulator was used. A separate 28 MHz run and a
Classic CWD longer than 127 characters were not available in this gate.

## Global-audit residual gate — passed

The final residual pass removed the unreferenced Next-only
`seq_ciprecvdata` string (12 bytes) and two zero-byte assembler constants.
Next transfer/session statistics now cache the nominal 50/60 Hz frame rate
from NextReg `#05` bit 2 during `setup_im2`, so cold start and warm autoupdate
use the same divisor. Session time, refresh cadence, live KB/s, and ETA share
that value; Classic retains its exact pre-change binary.

Fresh artifacts are Classic `BRX1`, 10,869 bytes, SHA-256
`4ab9dba6c53a91a77f1996f05d74431a780fb52f8f450a85e2564b40f8ceeb64`, and
Next `BRN1`, 11,459 bytes, SHA-256
`54a8342b451bf7e7fbe4e38b8b50052c053b02658cba314392ca7514648d801b`.
Automated verification passed 80 server and 84 client tests. The real Next
installed the 11,459-byte payload by autoupdate in 11.2 seconds, accepted a
three-file batch (11,179 bytes), and answered a final `READY` probe. No
emulator was used. The 60 Hz arithmetic is model-checked but was not exercised
on hardware; changing F3 while the server is already running requires a server
restart to refresh the cached rate.

The remaining global-audit items are closed without speculative code:

- `Display.showStatus` receives at most 22 characters from every current
  caller, below its 42-column contract, so no unreachable overflow guard was
  added.
- The live ZXESPEmu controller validates schema 2, owns the
  `--program bridgezx --target classic|next` arguments, reports both v1.1.1
  launchers current, and finds no duplicate bundle IDs. The audit's G19
  concern was based on treating controller arguments as BridgeZX CLI options;
  no descriptor edit or launcher synchronization is required.
- NextReg `#11` selects video timing, not 50/60 Hz. Statistics use the
  documented NextReg `#05` selector. Fine variation among VGA timing modes
  remains intentionally approximate in the two-digit UI.

## Previous D11 release gate — passed

D11 passed the complete real-hardware gate: autoupdate, three consecutive
mixed-CRC 40-file batches, network autowakeup, two files over 1 MiB, and
mid-file cancellation recovery. The production build additionally passed an
exact 2 MiB file. No run produced `Aborted`, `ESP error`, an unknown file
outcome, false `Protected dir`, or a dead listener.

After the gate passed, the isolated diagnostic target and all instrumentation
were deleted. Rebuilt Classic and Next production payload hashes were unchanged.

## Classic inline-CRC throughput gate — passed

Classic now calculates CRC-16 while draining the UART and commits the result
only after a complete accepted chunk. The established success/error beep after
each file remains unchanged and supplies the quiet inter-file gap before the
client sends the next header. The accepted upper-memory layout raises the
Classic payload ceiling without changing the Next layout or transport.

The real Classic completed three consecutive two-file rounds of 1,200,003 and
1,400,009 bytes in 373.2, 372.0, and 371.1 seconds, with six `OK`, no retry,
no abort, and a final `READY`. It then completed the 40-file mixed-name and
mixed-size CRC gate with 32 `OK`, the expected 8 `ER`, and zero aborts. This is
about 18.7% less elapsed time than the 457-second pre-fusion measurements under
the same large-file conditions.

Fresh artifacts are Classic `BRX1`, 10,938 bytes, SHA-256
`af05ee03cf720ee10acc265cd1727a91853866c3e7fa8c937a9cfe23aa6cd34e`, and
Next `BRN1`, 11,459 bytes, SHA-256
`54a8342b451bf7e7fbe4e38b8b50052c053b02658cba314392ca7514648d801b`.
The Next binary is byte-identical to the previous release. Automated
verification passed 83 server tests and 85 client tests. No emulator was used.

## Completion summary and transactional update gate — passed

The completion row now uses the full 64-column font-64 width with four static
groups: files/directories/errors at column 0, size at 26, time at 38, and AVG at
53. AVG reserves two right-aligned digits, saturates at 99 KB/s, and ends at
column 63. Host arithmetic models cover short and maximum-width values, exact
64-character layout, and saturation.

Server updates now remain in `.NEW` while the staged payload boots. The first
readiness probe commits `.BAK`/final atomically enough for the available esxDOS
rename primitives; failure restores the old final or leaves a bootable backup,
and no failure path can return a false `READY`. The cold loader validates and
loads `.BAK` when the final payload is absent or structurally invalid.

Fresh builds completed with zero assembler errors or warnings: Classic loader
687 bytes and payload 11,219 bytes; Next loader 693 bytes and payload 11,999
bytes. All 87 server tests passed. The three targeted client update tests
passed; the full client suite passed 84/85, with the sole failure being the
pre-existing Windows inability to create a filename consisting only of spaces.

The real Next and Classic both accepted two consecutive installations; each
second pass exercised the new staged boot and first-probe commit. The final
11,999-byte Next and 11,219-byte Classic payloads then completed the same
six-file 70,161-byte mixed-CRC batch with five expected `OK`, one expected `ER`,
and continuation after the rejection. The completion row was accepted on both
physical displays.

A physical warm-reset gate also passed on Next. Pressing the red RESET button
left the powered ESP at its inherited baud while NextZXOS restarted. Relaunching
`.BRZXN` spent longer in `INITIALIZING WIFI`, then recovered the listener and
reached `Waiting for files`; a PC probe returned `READY`. The following mixed
batch completed normally and reached 12.1 KiB/s during its final payload,
above the 115200-8N1 line ceiling, confirming that the reset-to-115200 fallback
and guarded return to 230400 both ran successfully.

## Update recovery hardening gate — passed

Update installation now preserves a bootable `.BAK` unless the current final
payload can be opened and closed, cleanup still unlinks known partial paths
after an `FCLOSE` error, and manifest free-space checks use the actual target
drive (`$` only for Next self-update, `*` otherwise).

Fresh builds completed with zero assembler errors or warnings: Classic payload
11,351 bytes and Next payload 12,157 bytes. All 88 server tests passed. The Qt
Windows package built successfully and `BridgeZX 1.0` opened with a responsive
main window. The client suite passed 103/104 tests; the remaining test is the
known Windows harness limitation for creating an all-space filename.

Both physical targets installed their new payload by autoupdate (Classic 7.5 s,
Next 6.7 s). Each then passed two consecutive 40-file mixed-CRC batches: 32
expected `OK`, 8 expected `ER`, 267,526 bytes per batch, with the second batch
confirming network autowakeup. Final probes returned `READY` on Classic and Next.

## BridgeZX 1.0 release gate — published

The stable repository commit `5342d8c` is tagged `v1.0` and published as
**BridgeZX 1.0 — Twin Spectrum**. Control run `31128608158` and tagged release
run `31151797624` completed the Spectrum, Windows x64, Linux x86_64, macOS
arm64 and macOS x86_64 jobs successfully; the tagged run also completed the
release-publish job.

All eight public assets were downloaded from the release and passed archive
integrity checks. The Linux gzip and nested tar both passed. The two macOS
bundles contain `CFBundleShortVersionString=1.0` and `CFBundleVersion=1.0`.
The packaged `BRZX.BIN` and `BRZXN.BIN` payloads are byte-identical to the
public autoupdate files: Classic SHA-256 `d10b20e2...`, 11,351 bytes; Next
SHA-256 `03eefacc...`, 12,157 bytes. GitHub reports the release as latest,
non-draft and non-prerelease, with the reduced bilingual release notes linking
to the full changelog.

## Operation-wide ETA hardware gate — passed

BRXQ transfers now derive the Spectrum ETA from total operation bytes minus
the bytes completed across the session. The display keeps `HH:MM:SS`, reports
unknown before a usable rate exists, and saturates at `99:59:59`; legacy
manifestless transfers retain their per-file estimate.

Fresh builds completed with zero assembler errors or warnings: Classic loader
687 bytes and payload 14,296 bytes; Next loader 693 bytes and payload 14,993
bytes. All 133 server tests passed; all 235 runnable client tests passed and two
were skipped. Classic SHA-256 was
`B0D406FDDDAF0CD693F5AC9C27297A839126B01E5ACE1A6BDBA4E554C78EADD3`
and Next SHA-256 was
`53870F888FCCADEEAA194598511BAC3AD6C3A3053DD3EE3FE73B40249376219C`.

The real Next (`192.168.0.122`) and Classic (`192.168.0.198`) installed the
payloads and identified themselves as version 1.1 with BRXQ v3. Each processed
the same three-file, 393,216-byte intentional bad-CRC queue through 1/3, 2/3,
and 3/3, continued after every expected rejection, and answered a final
`READY` probe. Elapsed time was 22.7 seconds on Next and 58.0 seconds on
Classic. The operation-wide ETA remained continuous across file boundaries and
was accepted on both physical displays.

## 24-bit transfer-statistics wrap gate — hardware data path passed

Transfer statistics now use a 24-bit IM2 tick counter at `#FC00-#FC02`, so a
single file can cross the former 16-bit 18.2/21.8-minute boundary without
aliasing elapsed time. Protocol timeouts and the inter-manifest lease retain
their established modular 16-bit low-word arithmetic. The stable reader checks
both low-word samples and the epoch byte; the 19-byte ISR remains inside the
reserved `#FCFC-#FDFF` region and its normal no-carry path is five T-states
faster than the previous word increment.

Both targets build with zero errors or warnings and all 135 server tests pass.
Classic payload is 14,354 bytes (58-byte increase), SHA-256
`DD464620D13B5D0ED34A0A90107151E9460E82942C24F912473DF0E172ADA1AD`, with
2,030 bytes before `buffer`; Next payload is 15,050 bytes (57-byte increase),
SHA-256 `0F59522416F5F8F5C73DC99F1453C3B978151E88FD21BCD7F90799BF0F2C1E13`,
with 1,334 bytes before `buffer`. Loader sizes remain 687 and 693 bytes.

The first hardware smoke run exposed a flag-order regression in the new
24-bit speed denominator: `JR NZ` followed `RR C`, so ordinary non-zero elapsed
times selected zero speed and suppressed ETA. The corrected sequence tests the
shifted high byte immediately after `SRL A`, then propagates its carry through
`RR B`/`RR C`; a source regression guard fixes this exact ordering.

Both corrected payloads installed by autoupdate and returned `READY`. A parallel
12-file smoke batch passed on each target with seven `OK`, five intentional CRC
`ER`, 118,561 bytes, and continuation after every rejection. The decisive
parallel gate then sent one exact 2 MiB file per target at about 1.5 KiB/s:
Next completed in 1,388.0 seconds and Classic in 1,385.8 seconds. Both crossed
their former 16-bit tick boundary, returned `OK`, and answered the final `READY`
probe. Both physical displays retained `01 KB/s` and a continuously decreasing
ETA after crossing the old boundary, completing the human-screen checkpoint.

## Exact-byte live-speed gate — hardware data path passed

The per-file live meter now computes from exact bytes and 24-bit elapsed ticks
at the active 50/60 Hz rate. A true rate below 1 KiB/s stores a zero display
sentinel rendered as `<1KB/s`; ETA division maps only that sentinel to 1 KiB/s.
Zero-tick/zero-byte samples leave the previous valid value untouched, and file
completion accepts any non-zero tick count. Each file gets one non-blocking
first sample after about 100 ms (5 ticks at 50 Hz, 6 at 60 Hz), then returns to
the established 1 Hz cadence. A new operation resets the field to `--`, while
files and manifests inside that operation retain the last valid rate. VEL and
ETA retain their existing columns.

Both targets assembled with zero errors or warnings and all 139 server tests
passed. Classic loader/payload sizes are 687/14,531 bytes (payload SHA-256
`3E954B4E584C3E6A4F5C327D75F7398F17C0DDDE04E6E3AE3326E0ABF67B8FA6`);
Next sizes are 693/15,244 bytes (payload SHA-256
`7D6FDA774BF5187EF39FD22A2B12F96FABABE50520562AAE2AA162DA01232143`).
Payload ends remain below `#C000`: Classic `#B8C3`, Next `#BB8C`.

Both payloads installed by autoupdate and restarted successfully. A shaped
14,531-byte transfer held the sender at about 0.6 KiB/s, completed with CRC/ACK
on both machines, and exercised the sub-1 state for most of the transfer:
23.2 seconds on Classic and 26.3 seconds on Next. A following new operation at
about 4-5 KiB/s completed in 3.9/5.3 seconds and proved that `<1` was not carried
into the new operation. Both physical displays passed the `--` → measured rate,
`<1KB/s`, finite ETA, and slow-to-fast transition checkpoints. Classic also
recovered from one transient post-transfer handshake timeout through the
existing bounded `READY` retry.

## BridgeZX 1.1 release gate — published

The stable repository commit `d3b61fd` is tagged `v1.1` and published as
**BridgeZX 1.1 — Beyond 99**. Control run `31716156935` and tagged release run
`31716577885` completed the Spectrum, Windows x64, Linux x86_64, macOS arm64
and macOS x86_64 jobs successfully. The tagged run also generated the component
manifest, created the release as a draft, verified all 11 assets, and only then
published it as latest.

All 11 public files were downloaded from the release. Their local SHA-256
digests match GitHub's published digests; every ZIP, the Linux gzip and nested
TAR passed integrity checks. The Linux launcher remains executable. All four
desktop packages embed client version 1.1 and protocol `q3`; both macOS bundles
report `CFBundleShortVersionString=1.1`. The component manifest reports release,
client and both server versions as 1.1 with protocol `q3`.

The packaged `BRZX.BIN` and `BRZXN.BIN` files are byte-identical to both their
versioned update payloads and compatibility aliases. Classic is 14,531 bytes,
SHA-256 `3E954B4E584C3E6A4F5C327D75F7398F17C0DDDE04E6E3AE3326E0ABF67B8FA6`;
Next is 15,244 bytes,
SHA-256 `7D6FDA774BF5187EF39FD22A2B12F96FABABE50520562AAE2AA162DA01232143`.
GitHub reports the release as latest, non-draft and non-prerelease, with the
bilingual release notes and the exact title taken from `RELEASE_NOTES.md`.
