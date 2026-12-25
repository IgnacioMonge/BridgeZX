"""Shared limits and timeouts (aligned with Windows client v0.5.1)."""

LAIN_PORT = 6144
CHUNK_SIZE = 14336
SOCKET_BUFFER_SIZE = 16384
# q3f/q3f1k software flow control. Only one block is outstanding while the
# Next drains it to the 2 KiB RX buffer and finishes the SD write.
LEGACY_FLOW_BLOCK_BYTES = 256
LEGACY_FLOW_1K_BLOCK_BYTES = 1024
FLOW_CONTROL_CAPABILITIES = frozenset({"q3f", "q3f1k"})
# With q3f1k, a queued file marked FB comes in blocks of one whole RX buffer;
# FC uses two banked 8 KiB pages (16 KiB) on NextZXOS.
FLOW_2K_CAPABILITY = "b2"
FLOW_2K_BLOCK_BYTES = 2048
FLOW_16K_CAPABILITY = "b16"
FLOW_16K_BLOCK_BYTES = 16384
QUEUE_CAPABILITIES = FLOW_CONTROL_CAPABILITIES | {"q3"}
# Classic advertises "lfn" when it detects esxDOS 0.9.0 or later.
# esxDOS accepts components up to 65 characters.
LONG_NAMES_CAPABILITY = "lfn"
ESXDOS_LFN_MAX = 65
# esxDOS 0.9.0 refuses any path string over 126 bytes (error 21).
ESXDOS_PATH_MAX = 126

MAX_SINGLE_FILE_BYTES = 0xFFFFFFFF  # LAIN and BRXQ totals are unsigned 32-bit.
# Keep the in-memory snapshot/compression path for pre-u32 file sizes.
LEGACY_MAX_FILE_BYTES = 2 * 1048576
MAX_LOADER_BYTES = 2 * 1048576
# The client queue is a logical collection; each BRXQ v3 manifest still uses the
# one-byte local count and is partitioned into at most 99 contiguous entries.
MAX_QUEUE_FILES = 999
MAX_BATCH_FILES = 99
# Max byte-preserving printable-ASCII relative path length.
MAX_REL_PATH_LEN = 127
BRZX_PAYLOAD_ADDRESS = 0x8000
BRZX_PAYLOAD_CORE_ADDRESS = 0x8080
BRZX_PAYLOAD_PREFIX_BYTES = 9
BRZX_PAYLOAD_HEADER_BYTES = 27
BRZX_PAYLOAD_MAX_BYTES = 0xFFFF
BRZXN_PAYLOAD_MAX_BYTES = 0xFFFF
BRZX_PAYLOAD_RAM_MAX_BYTES = 0x57C0
BRZXN_PAYLOAD_RAM_MAX_BYTES = 0x56C0
BRZX_SECTION_ENTRY_BYTES = 12
BRZX_MAX_SECTIONS = 8
BRZX_ZX0_INPLACE_DELTA = 16
QUEUE_BUF_BYTES = 0x1000

# Timeouts (ms)
CONNECT_TIMEOUT_MS = 30000
SEND_HANDSHAKE_TIMEOUT_MS = 4000
# Between logical manifests, acquisition may retry only before any BRXQ byte
# has been sent; the complete acquisition window is intentionally short.
INTERBATCH_ACQUIRE_DEADLINE_MS = 12000
INTERBATCH_ACQUIRE_BACKOFF_MS = 250
CANCEL_NOTIFY_TIMEOUT_MS = 1500
PROBE_TIMEOUT_MS = SEND_HANDSHAKE_TIMEOUT_MS
RECOVERY_PROBE_ATTEMPTS = 30
RECOVERY_PROBE_RETRY_MS = 250
UPDATE_RESTART_GRACE_MS = 5000
# A server that answers once after an update can still lose its listener.
UPDATE_SETTLE_S = 5.0
# It also closes and reopens the port by itself, for example when Wi-Fi returns.
# The retries outlast an ESP reset; a port that stays closed still fails.
UPDATE_SETTLE_ATTEMPTS = 5
UPDATE_SETTLE_RETRY_MS = 3000
# Next emulator buffers TCP before its 8-9 KiB/s SD writer; 2 MiB needs ~4 min.
WAIT_ACK_TIMEOUT_MS = 300000
# Flow-controlled peers acknowledge each <= 2 KiB block; cap credit/final wait.
FLOW_ACK_TIMEOUT_MS = 15000
SEND_STALL_TIMEOUT_MS = 30000  # was 10s; larger files need headroom for SD write pauses
RECEIVE_IDLE_TIMEOUT_MS = 30000
# A Next reads and CRCs each announced file before sending its header; a slow
# SD card can take well over the idle gap for a 2 MiB file.
RECEIVE_QUEUE_HEADER_TIMEOUT_MS = 120000
