# BRXQ v3 Global Queue Protocol

**Status:** normative, paired client/server protocol
**Scope:** PC→ZX logical queues, path materialization, correlation, recovery, and UI

The experimental reverse listener is specified in
[the bidirectional transfer plan](plans/bidirectional-transfer.md#sesión-inversa-con-cola-completa-2026-09-30).
It reuses these BRXQ v3 byte layouts with a direction-specific lifecycle: all
manifests first, then all files on one connection. This does not change the
forward q3 lifecycle below or add a manifestless fallback to the Spectrum.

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
carries only the payload; a loader update travels before it as an ordinary
queued file. It is accepted only while no BRXQ operation is active.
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
connection. Each file is then read once into a bounded snapshot immediately
before it is sent; its CRC/header and payload use those exact same bytes. The
snapshot pass verifies the exact preflight size, so a changed file never gets a
stale header. If local preparation fails after manifest acceptance, the client
sends a best-effort correlated operation cancel.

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
| file payload | 2 MiB |
| aggregate payload | u32, additionally bounded by the file/count limits |

## 11. Optional Classic block compression (`z1`)

The sender may set bit 31 of a queued file's LAIN size only after receiving
the `z1` capability. The lower 31 bits are the **original** file size; LAIN CRC,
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
responses. Ordinary q3 retains its 8192-byte cap. The loader ceiling is unchanged.

The current client selects compression automatically only for files >=4096
bytes whose entire encoded stream, including block headers, saves at least
50%. Individual blocks also require 50% savings or use raw encoding. Otherwise
the file uses ordinary q3 with no new credits or block headers. This selection
threshold is client policy, not an additional decoder restriction. The codec
is BridgeZX's bounded byte LZ format, not LZSA, ZIP or zlib.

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

The client groups only compressed segments, subject to both limits, and keeps
raw segments in separate groups. Original-byte accounting, automatic raw-file
fallback, cancellation, UNKNOWN and the loader/RAM layout remain unchanged.
Next does not advertise `z1` or `z2`.

## Change log

| Date | Change |
|---|---|
| 2026-12-06 | Add Classic `sfn`/`lfn` path-materialization tokens and reject components ending in `.`. |
| 2026-09-11 | Add optional Classic `z2` grouping: up to eight decoded segments per receiver credit, with unchanged receive memory. |
| 2026-09-11 | Add backward-compatible `z1` Classic file compression with original-byte CRC and receiver credits. |
| 2026-08-30 | Add the explicit `q3f` 256-byte software-flow variant for stock Next ESP-AT firmware without passive receive. |
| 2026-09-03 | Add the versioned `q3f1k` 1024-byte paced variant; retain `q3f` client compatibility. |
| 2026-08-17 | Make capability compatibility and trusted-LAN autoupdate explicit; isolate pre-attribution partial continuations and require the exact cancel envelope. |
| 2026-08-11 | Replace independent BRXQ v2 sessions with correlated BRXQ v3 global operations and `BRXCANCEL`. |
