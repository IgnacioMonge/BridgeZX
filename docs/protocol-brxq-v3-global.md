# BRXQ v3 Global Queue Protocol

**Status:** normative, paired client/server protocol
**Scope:** PC→ZX logical queues, path materialization, correlation, recovery, and UI

Reverse `-send` transfers reuse these BRXQ v3 byte layouts with a
direction-specific lifecycle (all manifests first, followed by files in one
pass or one TCP connection per manifest). This does not change the forward `q3`
lifecycle below or add a manifestless fallback to the Spectrum.

## 1. Compatibility

Normal transfers require `BRIDGEZX/2`, capability `q3`, `q3f`, or `q3f1k`, and
a matching target. `q3` streams each payload continuously. `q3f` and `q3f1k`
preserve the same BRXQ v3 framing but send manifest bodies and file payloads in
256-byte and 1024-byte blocks respectively:
after every non-final block, the client waits for `OK`; the final block receives
only the existing truthful manifest or file `OK`/`ER`. A server advertises the
transport it implements, and clients must not infer a flow mode from a version
string.
The Next server advertises `q3` after passive-mode configuration succeeds or
`q3f1k` after the firmware explicitly rejects that command. For `q3f1k`, the
server grants one `OK\r\n` credit after each manifest/file header; the client
then sends at most 1024 bytes and waits for the next credit before continuing.
The final `OK\r\n` remains the manifest/file result. Clients retain `q3f`
support for the earlier 256-byte experimental server.

A server that also advertises `b2` takes the payload of a queued file in blocks
of 2048 bytes when its LAIN marker is `FB` instead of `FN`. Credits work the
same way. Manifests and both files of an update keep `FN` and 1024 bytes. A
Next server that allocates two 8 KiB NextZXOS pages additionally advertises
`b16`, accepting queued file blocks of 16384 bytes marked `FC` on `q3f1k`
connections (or `TC`/`XC` in P2P). Neither `b2` nor `b16` applies without
`q3f1k`. A credit asks for the next block; the server may grant it before it has
written the previous one, so only the final `OK` confirms the file.

The `u32` capability raises the per-file limit to the unsigned 32-bit queue
total. For a queue containing any file over 2 MiB the client requires `u32`
at discovery and at every batch handshake, before sending a manifest.
Next uses all 32 LAIN length bits with `FN`. On Classic with `z1`, raw files
of 2 GiB or more use `FL` instead of `FN` to distinguish a full 32-bit
length from the compression flag. Classic accepts `FL` only for a queued
file with bit 31 set. Reverse transfers keep `FT`, or `FX` when a Next masks
the file, with a 32-bit length and a trailing CRC. Older desktop receivers still enforce their 2 MiB limit.

Classic may additionally advertise `z1` alongside `q3`. This optional extension
compresses ordinary file payloads as described below; manifests, updates and
clients that do not select compression retain the existing q3 transport.
Classic also ends its capability list with exactly one of `sfn` or `lfn`.
The Classic receiver selects `lfn` when it detects esxDOS 0.9.0 or later
at startup and `sfn` for older or unknown versions. With `lfn` it passes
long components to the filesystem and reports any create error. These tokens select path materialization, not a transport
or update protocol. Older Classic payloads send neither, which means `sfn`;
clients that ignore them keep sending 8.3 aliases.
Desktop and Spectrum component versions are independently releasable; the wire
capability, not version-string equality, is the compatibility boundary. BRXQ v2,
`BRXQUEUEdd`, `dir1`, `BRIDGEZX/1`, bare `OK`, and manifestless normal files are
incompatible. No mixed mode exists.

The manifestless `BRZX` autoupdate control transfer is outside this protocol and
carries only the payload. A loader update travels before it as an ordinary
queued file. The server accepts the control transfer only outside an active
BRXQ operation.

The nine-byte `BRX2`/`BRN2` indexed multi-section container (`JP entry`,
`BRX2`/`BRN2`, u16 `total_size`) is followed by `BLD1`, the complete loader
length and CRC-16-CCITT (two little-endian 16-bit words), eight receipt/ticket
bytes, `section_count` (`1..8`), `container_flags`, and `N*12`-byte section
descriptors (`sec_id`, `sec_flags`, `file_off`, `disk_size`, `load_addr`,
`raw_size`, `crc16`). Sections (`CORE`, `RCV`, `SND`, Classic `INIT`/`UPD`,
Next `UART_HI`) may be ZX0 v2 forward in-place compressed (`SEC_FLAG_ZX0`)
and are CRC-checked before decompression; active sections in RECV or SEND
modes never overlap. Upgrading from `1.3.0` (`BRX1`/`BRN1`) requires copying
the matching loader and payload pair onto the SD card once manually.
The staged file is `BRZX.LDR` on Classic and `BRZXN.LDR` on Next. A zero
ticket skips promotion.

Once on `BRX2`/`BRN2`, the payload ACK confirms the BIN rename and the loader
verifies the section table before launching. The new server checks the staged
loader through EOF before replacing the live copy. Only a successful
installation echoes `pair` followed by the eight digits in the probe capability
list. Otherwise the server advertises `pairinactive`. The client checks the
receipt after restart and again five seconds later, including on reinstall.
A subsequent cold boot clears the receipt. The ticket correlates a reply
with the update on a trusted LAN.

A manifest-backed file whose LAIN leaf is `BRZX` remains ordinary queue data;
user-controlled data names never select a control path.

`BRZX` is an exact, case-sensitive control name. Its target header, length and
CRC provide compatibility and integrity, not authenticity. q3 therefore assumes
that peers able to reach the ESP listener are trusted. Authenticating an already
installed q3 server would require a separately versioned protocol plus prior
secret/key provisioning; a clear-text token is not an authentication boundary.

## 2. LAIN envelope

Every BRXQ manifest uses:

| LAIN field | Value |
|---|---|
| name | exact ASCII `BRXQUEUE` |
| index | `0` |
| total | local file count `N` |
| size | encoded BRXQ body length |
| CRC | CRC-16/CCITT of the complete body |

The following file frames use local indices `1..N` and `total=N`. `N` in the
LAIN envelope and byte 5 of the body must agree.

## 3. Fixed BRXQ v3 header

All multibyte integers are unsigned little-endian. Header size is 40 bytes.

| Offset | Size | Field | Constraint |
|---:|---:|---|---|
| 0 | 4 | magic | `BRXQ` |
| 4 | 1 | version | `3` |
| 5 | 1 | local count | `1..99`, equals LAIN `total` |
| 6 | 4 | local bytes | exact sum of entry payload sizes |
| 10 | 8 | global size text | left-aligned, `0x20` padded, display-only |
| 18 | 8 | `op_id` | nonzero u64 |
| 26 | 2 | global files | `1..999` |
| 28 | 2 | global offset | zero-based |
| 30 | 2 | ordinal | one-based |
| 32 | 2 | manifest count | positive |
| 34 | 4 | global bytes | exact operation total |
| 38 | 2 | global directories | exact unique parent-prefix count |

The u32 global byte field is authoritative. The eight-byte text is formatted by
the shared client formatter, is never parsed for decisions, and must match in all
continuations byte-for-byte.

## 4. Entries

Each entry has a fixed eight-byte prefix followed by its path:

| Size | Field |
|---:|---|
| 1 | local index |
| 6 | formatted file size |
| 1 | path length |
| 1..127 | ASCII relative path |

The six-byte size text is for display only. If the usual one-decimal MiB
value would exceed the field, round to whole MiB (for example, `4096M`).
The LAIN length and the BRXQ totals retain their exact byte counts.

Indices are exactly `1..N` in wire order. Paths use `/`, contain no empty, `.` or
`..` component, and are materialized once before partitioning:

- Classic uses deterministic, globally unique, case-insensitive DOS 8.3 aliases,
  unless it advertises `lfn`. Then it uses the Next rule, with components of at
  most 65 bytes; a longer component falls back to its 8.3 alias. esxDOS
  refuses paths over 126 bytes, so a queue with a 127-byte path uses 8.3
  aliases throughout. A batch
  materialized for `lfn` is sent only while the server still advertises it.
- Next uses accepted long ASCII components with global case-insensitive collision
  resolution. A component ending in `.` becomes `_`, because esxDOS resolves
  `NAME.` as `NAME`; servers reject such components.

Partitions are contiguous and greedy subject to `N<=99` and body `<=4096`.
With 127-byte paths, at most 30 entries fit (`40 + 30*(8+127) = 4090`); short
paths may still allow 99 entries.

## 5. Global invariants

Before opening any connection, the client verifies:

```text
ranges[0].start == 0
ranges[-1].end == global_files
ranges[i].end == ranges[i+1].start
sum(local_counts) == global_files
sum(local_bytes) == global_bytes
len(ranges) == manifest_count
offset[i] == sum(local_counts before i)
1 <= ordinal <= manifest_count
```

Every manifest and preflight size is validated before the first transfer
connection. Before opening that connection, the desktop client copies files
over 2 MiB to temporary storage in chunks to keep memory bounded and avoid
holding a receiver lease during the CRC pass. It snapshots smaller files in
memory just before sending each one. Both paths verify the preflight size
and use the same bytes for CRC and transmission. If local preparation fails
after manifest acceptance, the client sends a best-effort correlated cancel.

The first manifest has `offset=0, ordinal=1`. The final manifest closes the exact
global file range. An intermediate manifest must leave files pending.

Every continuation must match the stored `op_id`, global totals, formatted size,
and manifest count; its offset and ordinal must equal the next expected values.
An invalid continuation attributable to the active `op_id` receives ER and
aborts that operation. A foreign or unattributable manifest/file receives ER,
releases only its local socket/parser state, and cannot renew or abort the
active operation.

Before enough bytes exist to attribute a newly accepted continuation, a partial
LAIN header that times out or whose socket closes is treated as unattributable:
only that socket/parser state is released and the absolute lease keeps running.
Once a continuation is attributable to the active operation, malformed framing,
timeout, closure or storage failure aborts it normally.

## 6. Connection lifecycle

One TCP data connection transports one manifest and its files. After the last
local file response, both peers close that session. For a non-final manifest the
server records the old socket ID, resets only local manifest/socket ownership
immediately after the final ACK/ER, keeps the already-active listener, and retains
the global operation. A delayed matching `CLOSED` is consumed without resetting a
new socket, parser state, UI, or the absolute lease.

The client may reacquire a continuation connection for up to 12 seconds, retrying
only before any BRXQ byte has been sent. The server holds an absolute 1024-tick
lease: at least 17.07 seconds at 60 Hz and 20.48 seconds at 50 Hz.

There is no BRXOP, queue-wide connection, resume, or payload retry.

## 7. Cancellation

Between connections the client may send:

| LAIN field | Value |
|---|---|
| name | `BRXCANCEL` |
| index | `0` |
| total | `1` |
| payload size | `12` |

Payload:

| Offset | Size | Field |
|---:|---:|---|
| 0 | 4 | `BRXC` |
| 4 | 8 | little-endian `op_id` |

A matching cancel with the exact envelope above receives ACK and terminates the
operation. Invalid-envelope or foreign cancel receives ER and cannot mutate or
renew the active operation. During an open file/manifest session, cancellation
from BREAK sends `CA\r\n` and waits for the client to consume it and close, so
the client reports cancellation even while it is still sending. Older servers
may still produce an abortive socket close, which remains UNKNOWN after a
complete payload.

After acknowledging the cancellation, the desktop client preserves the queue,
clears its per-file and summary status, and permits a fresh send without probing.
The server keeps `Cancelled` visible until a key press or that next queue wakes it.
An orderly close of the active transfer socket is classified as desktop
cancellation; timeout, Wi-Fi, storage, and protocol failures remain `Aborted`.

## 8. Server state and UI

Only the active manifest resides in `queue_buf`; only its row map resides in
`file_line`. Persistent scalar state occupies the asserted gap beginning at
`#E264` and ending before `queue_buf=#E300`.

Local navigation remains bounded to the active `1..N` rows. Visible indices are
`global_offset + local_index`, in three columns (` 01`..` 99`, then
`100`..`999`). The receiving status uses compact `DD/DD` counts below 100 files
and `DDD/DDD` counts from 100 through 999. Bytes, progress bar, time, error counts,
footer, and completion are operation-wide. The Spectrum exposes no batch concept
and shows one terminal screen.

Speed counts file payload bytes per elapsed second (1024 bytes per displayed
KB). Count each `z1` block or `z2` group as its four-byte header plus the
encoded body, including raw groups. Exclude LAIN headers, manifests, credits
and replies. Size, progress, ETA and CRC use the original file bytes.
The Spectrum samples the current file. On Classic receive, VEL, AVG and the
speed chart divide by the time spent reading file data from the UART, without
disk writes, decoding, user interface work or waits. They need five 50 Hz
ticks. Classic completion TIME runs from the first manifest body through the
final reply and includes all of those.
The PC times the whole `send_queue` call, including preparation and any probe
inside that call. This elapsed clock still drives ETA and, without `rx1`,
the speed measured on receiver credits and file results. A raw file has no
receipt until its end, so meanwhile the PC shows an estimate that leaves out
the data its socket may still hold. With `rx1` it does so only until the first
measurement, which it then keeps until the next one.

### 8.1. Classic receive timing (`rx1`)

When Classic advertises `rx1`, the PC can request timing per queued file by
replacing LAIN `FN` with `RN` or `FL` with `RL`. Length and compression flags
keep their meaning. For these files only, each compression credit and final
`OK\r\n` or recoverable `ER\r\n` appends a little-endian u32 `rx_ticks`.
Read exactly eight bytes even when the counter contains zeroes or CR/LF.
`CA\r\n`, manifests, updates and legacy markers keep four-byte replies.
Raw transfers have only a final reply. No extra round trip is required.

The counter starts at zero for each file. On each credit use the confirmed
wire bytes and cumulative ticks of that file. Sum only final file counters
for the operation. For at least five ticks, VEL rounds `bytes * 50 / (ticks *
1024)` to nearest, while AVG divides total bytes by `ceil(ticks * 1024 / 50)`
and takes the integer part. Both cap at 99 and show `<1` for positive subunit
rates. Below five ticks VEL retains the last reading (initially `--`) and AVG
shows `--` for nonempty payloads. An empty queue payload has AVG 0.

## 9. Outcomes

| Event | Server/client action |
|---|---|
| File `OK` | count processed+OK+declared bytes; continue |
| Known CRC `ER` | delete bad file; count processed+failed+declared bytes; continue |
| File leaf/path rejection after an accepted manifest | drain declared payload without opening/deleting a file; count processed+failed+declared bytes; reply ER and continue |
| Setup ER in same-`op_id` continuation | reply ER, then abort global operation |
| Foreign/unattributable manifest or file | reply ER if possible; preserve operation and lease |
| Pre-attribution partial header timeout/close | release local socket/parser; preserve operation and lease |
| Foreign/invalid cancel | reply ER, preserve operation |
| Link/timeout/storage fatal | abort; no later manifest |
| Lost reply after payload | client reports UNKNOWN; never retry |
| BREAK during an active transfer | server sends `CA`; client reports Cancelled |
| Lease expiry/BREAK/matching cancel | partial Cancelled/Aborted result |

Confirmed files remain installed after an abort. Re-sending starts a new `op_id`
and may overwrite them; skip-existing and resume are explicitly unsupported.

## 10. Limits

| Limit | Value |
|---|---:|
| logical queue | 999 files |
| manifest entries | 99 files |
| manifest body | 4096 bytes |
| remote path | 127 bytes |
| file payload | 4,294,967,295 bytes with `u32`, otherwise 2 MiB |
| aggregate payload | 4,294,967,295 bytes across all manifests |

## 11. Optional Classic block compression (`z1`)

For a Classic server advertising `z1`, bit 31 of a queued `FN` length signals
compression. The lower 31 bits give the **original** file size. LAIN CRC,
manifest totals, limits, progress and filesystem contents all describe those
original bytes. Flagged manifestless frames are invalid. Unrelated flagged
headers during an inter-manifest lease release only the local attempt.

After the file header, the sender waits for one `OK\r\n` credit before sending
the first block. It then sends exactly one block and waits. Each non-final
block receives its next credit only after reconstruction, CRC accumulation and
checked SD writing (or the existing bounded discard path). The last block gets
only the normal truthful file `OK`/`ER`, after whole-file CRC and close. `CA`,
UNKNOWN, cancellation and per-file CRC failure retain their existing meanings.
No compressed frame is pipelined over decompression or disk work.

Every independent block starts with two little-endian u16 fields:

| Field | Meaning |
|---|---|
| encoded size | Low 15 bits: 1..4096 following bytes. Bit 15: raw block. |
| decoded size | 1..4096 bytes, no greater than the original file remainder. |

A raw block copies its bytes unchanged and must have equal encoded/decoded
sizes. Otherwise its token stream uses a fixed 256-byte LZ window:

- `0..127`: copy the next `token + 1` literal bytes.
- `128..255`: read one distance byte; copy `token - 125` bytes from
  `distance + 1` bytes before the current output pointer. Overlapping matches
  are allowed. References before the beginning of this block are invalid.

There is no end token or cross-block dictionary. All encoded bytes must be
consumed, and output length must equal the declared decoded size. Truncated
tokens, invalid backreferences, output beyond 4096 bytes, excess block data or
invalid sizes abort the operation and remove the partial file through normal
recovery. CRC covers reconstructed bytes, never the encoded representation.

Classic stages encoded bytes in `#D000..#DFFF` and reconstructs in
`#C000..#CFFF`, reusing its existing 8 KiB receive allocation. Flagged transfers
cap each UART drain at 4096 bytes to protect staging across fragmented `+IPD`
responses. Ordinary Classic q3 fills the existing 8192-byte receive buffer
across `+IPD` boundaries. The next read is limited by the free space. A full
buffer and the exact final tail are written without padding. A short write
is fatal. A successful file reply requires CRC and close success as before.
The loader ceiling is unchanged.

For files from 4096 bytes through 2 MiB, the client can use either `z1`
or grouped `z2`. Larger files below 2 GiB require a Classic advertising
`u32`, `z1` and `z2` for compression. Files of 2 GiB or more always use raw
data because their size needs bit 31. These rules exclude server updates.

The client selects compression only if the entire framed stream saves at
least 50%, counting every four-byte header. Individual segments that save
less than 50% use raw encoding. If the file misses the threshold it uses
ordinary q3 without block headers or credits. This threshold is client
policy. The codec is BridgeZX's bounded byte LZ format.

### 11.1. Grouped credits (`z2`)

Classic also advertises `z2` alongside `z1`. A sender may use the extended
decoded-size range only when `z2` is present; existing `z1` senders retain
their original framing and credit sequence.

A compressed group uses the same four-byte header, with 1..4096 encoded bytes
and 1..32768 decoded bytes. Its payload concatenates independently encoded
segments of exactly 4096 decoded bytes, except that the group's final segment
may be shorter. The 256-byte dictionary resets at each segment boundary;
tokens must not cross that boundary. Raw groups retain the `z1` size limits
and equal encoded/decoded lengths.

The receiver stages the entire encoded group at `#D000..#DFFF` before decoding
each segment into `#C000..#CFFF` and passing it through the normal checked
CRC/SD path. No next group is permitted during this work. The client waits
for one credit per group instead of per segment; the final group receives
only the truthful file result after CRC and close. BREAK is checked after
each decoded segment. Invalid groups abort and remove the partial file; an
earlier segment may already have been written, but no group credit is issued.

For eligible files over 2 MiB the client measures the grouped size from the
temporary snapshot before the first transfer connection. Counting stops as
soon as the stream exceeds half the original size. The client checks the
capabilities of the actual session before setting the compression flag.
It then encodes one group at a time from the same snapshot used for CRC,
or sends that snapshot raw if the peer lacks grouped compression. Neither
path stores a second file-sized copy.

The client groups only compressed segments, subject to both limits, and keeps
raw segments in separate groups. Original-byte progress, automatic raw-file
fallback, cancellation, UNKNOWN and the loader/RAM layout remain unchanged.
Next does not advertise `z1` or `z2`.

### 11.2. Direct Spectrum-to-Spectrum P2P (`Direct Link`)

Embedded senders (`.brzx -send` and `.brzxn -send`) support direct transfers
between two Spectrums (`Classic ↔ Next`, `Classic ↔ Classic`, `Next ↔ Next`)
as well as PC listeners:

- **Non-destructive peer probe (`PING`):** Before starting, the sender opens
  TCP connection #1 and sends a 19-byte LAIN `PING` (`FN`, index `0`, total
  `1`, size `0`, name `"PING"`). `PC 1.4.0+` listeners reply `OK\r\nBRIDGEZX/2 pc <ver> q3,lfn,u32\r\n`
  without writing a file; `1.3.x` PC listeners reply `ER\r\n`; Spectrum receivers
  reply their normal `BRIDGEZX/2 <classic|next> ...` probe line. The sender
  closes connection #1 synchronously and preserves its UART speed on reconnect.
- **Sender origin identification & `OT`/`OX`:** P2P manifests stamp `"P2PT"`
  (Classic) or `"P2PX"` (Next) into bytes `22..25` of `op_id` (`queue_buf+22`),
  displaying `[ZX]` or `[NX]` before the receiver IP (`[PC]` otherwise).
  `1.4.0+` receivers answer manifests with `OT\r\n` (Classic, or Next from
  Classic) or `OX\r\n` (Next from Next), enabling 1-pass trailing-CRC framing
  over one TCP connection per manifest (`TN`/`TB`/`TC` or Next-only XOR-masked
  `XN`/`XB`/`XC`; `FT`/`FX` aliases are normalized).
- **Empty files, Classic 8.3 & cancellation:** `1.4.0+` receivers accept 0-byte
  queued files without entering probe mode. Targeting a non-LFN Classic (or LFN
  paths above `126` B / components above `65` B) triggers full-operation
  collision-safe 8.3 SFN mapping and manifest recounting. Mid-file `CA\r\n` from
  the receiver stops the sender immediately without sending remaining blocks.
  `1.3.0` Spectrum receivers answering `OK\r\n` are rejected (`Update receiver to 1.4.0+`).

## Change log

| Date | Change |
|---|---|
| 2026-12-25 | Release 1.4.0 (`Direct Link`): Spectrum↔Spectrum P2P (`PING`, `OT`/`OX`, `TN`/`TB`/`TC`/`XN`/`XB`/`XC`, 0-byte files, `[PC]`/`[ZX]`/`[NX]`), `b16` (`FC`) banked 16 KiB Next RX, and `BRX2`/`BRN2` indexed multi-section container. |
| 2026-12-23 | Add optional `b2`: 2048-byte `q3f1k` file blocks, marked `FB`. |
| 2026-12-20 | Add optional Classic `rx1` file timing for desktop VEL and AVG. |
| 2026-12-20 | Extend automatic Classic `z2` selection to files over 2 MiB and below 2 GiB. |
| 2026-12-13 | Measure Classic VEL, AVG and chart over the UART time of the file data; TIME and ETA keep elapsed time. |
| 2026-12-12 | Define transfer speed using transmitted payload bytes and receiver confirmations. |
| 2026-12-12 | Bind paired updates to the assembled loader and confirm each installation by probe. Enforce equal byte totals on standalone manifests before ACK. |
| 2026-12-12 | Advertise `u32` for files over 2 MiB and use `FL` for raw Classic sizes with bit 31 set. |
| 2026-12-06 | Add Classic `sfn`/`lfn` path-materialization tokens and reject components ending in `.`. |
| 2026-09-11 | Add optional Classic `z2` grouping: up to eight decoded segments per receiver credit, with unchanged receive memory. |
| 2026-09-11 | Add backward-compatible `z1` Classic file compression with original-byte CRC and receiver credits. |
| 2026-08-30 | Add the explicit `q3f` 256-byte software-flow variant for stock Next ESP-AT firmware without passive receive. |
| 2026-09-03 | Add the versioned `q3f1k` 1024-byte paced variant; retain `q3f` client compatibility. |
| 2026-08-17 | Make capability compatibility and trusted-LAN autoupdate explicit; isolate pre-attribution partial continuations and require the exact cancel envelope. |
| 2026-08-11 | Replace independent BRXQ v2 sessions with correlated BRXQ v3 global operations and `BRXCANCEL`. |
