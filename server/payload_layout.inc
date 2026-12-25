PAYLOAD_ADDR = #8000
; Reserve 128 bytes at PAYLOAD_ADDR for the container header + up to 8 section
; entries (27 + 8*12 = 123 B). CORE loads at PAYLOAD_CORE_ADDR so adding or
; removing sections never shifts resident CORE addresses.
PAYLOAD_CORE_ADDR = #8080
NEXTZXOS_RETURN_ADDR = #2003
; The Next payload requires the matching tilemap loader; there is no fallback.
NEXT_BANNER_SHOW_ADDR = #2006
NEXT_BANNER_BAR_ADDR  = #2009     ; A = occupied quarters; preserves registers
NEXT_BANNER_MAGIC_ADDR = #200C
NEXT_BANNER_MAGIC = "T" + "M" * 256
NEXT_BANNER_LIMIT = #7D80         ; first existing filesystem scratch byte

; BRX2/BRN2 container file size limit (16-bit container length on disk / OTA).
PAYLOAD_MAX_CLASSIC = #FFFF
PAYLOAD_MAX_NEXT    = #FFFF
; Target RAM ceiling per loaded section (exclusive, relative to PAYLOAD_ADDR).
; Classic leaves 64 B before send_tx_buffer (#D800); Next stops before failed_rows (#D6C0).
PAYLOAD_RAM_MAX_CLASSIC = #57C0   ; #8000 + #57C0 = #D7C0
PAYLOAD_RAM_MAX_NEXT    = #56C0   ; #8000 + #56C0 = #D6C0
    IFDEF NEXT_UART
PAYLOAD_MAX = PAYLOAD_MAX_NEXT
PAYLOAD_RAM_MAX = PAYLOAD_RAM_MAX_NEXT
    ELSE
PAYLOAD_MAX = PAYLOAD_MAX_CLASSIC
PAYLOAD_RAM_MAX = PAYLOAD_RAM_MAX_CLASSIC
    ENDIF

; Fixed container header layout (at file offset 0 and RAM PAYLOAD_ADDR):
;   +0x00  3 B  jp start (#C3, entry_lo, entry_hi)
;   +0x03  4 B  signature ("BRX2" Classic / "BRN2" Next)
;   +0x07  2 B  total_file_size (u16)
;   +0x09  4 B  "BLD1"
;   +0x0D  2 B  LOADER_SIZE (u16)
;   +0x0F  2 B  LOADER_CRC  (u16)
;   +0x11  8 B  pair_ticket (8 ASCII hex bytes, or 0x00*8 when unpaired)
;   +0x19  1 B  section_count (1..MAX_SECTIONS)
;   +0x1A  1 B  container_flags (0; reserved)
;   +0x1B  N*12 section_table[N]
PAYLOAD_JP_OPCODE  = #C3
PAYLOAD_ENTRY_OFF  = 1
PAYLOAD_SIG_OFF    = 3
PAYLOAD_LEN_OFF    = 7
PAYLOAD_PREFIX_LEN = 9            ; streamed BRZX update prefix checked in hdr_buf
PAIR_RECORD_OFF    = 9
PAIR_TICKET_OFF    = 17
PAIR_TICKET_LEN    = 8
SEC_COUNT_OFF      = 25
SEC_FLAGS_OFF      = 26
SEC_TABLE_OFF      = 27
PAYLOAD_HEADER_LEN = 27
SEC_ENTRY_SIZE     = 12
MAX_SECTIONS       = 8

; 12-byte section entry field offsets:
SEC_OFF_ID    = 0                 ; u8  section ID
SEC_OFF_FLAGS = 1                 ; u8  section flags
SEC_OFF_FILE  = 2                 ; u16 byte offset in container file
SEC_OFF_DISK  = 4                 ; u16 stored size on disk
SEC_OFF_ADDR  = 6                 ; u16 RAM load address
SEC_OFF_RAW   = 8                 ; u16 uncompressed size in RAM
SEC_OFF_CRC   = 10                ; u16 CRC16-CCITT (init #FFFF) over stored bytes

; Section IDs:
SEC_CORE    = 0
SEC_RCV     = 1
SEC_SND     = 2
SEC_INIT    = 3
SEC_UPD     = 4
SEC_UART_HI = 5
SEC_BIT_CORE    = 1 << SEC_CORE
SEC_BIT_RCV     = 1 << SEC_RCV
SEC_BIT_SND     = 1 << SEC_SND
SEC_BIT_INIT    = 1 << SEC_INIT
SEC_BIT_UPD     = 1 << SEC_UPD
SEC_BIT_UART_HI = 1 << SEC_UART_HI

; Section flags:
SEC_FLAG_ZX0      = #01           ; stored bytes are ZX0-compressed
SEC_FLAG_BOOT     = #02           ; always loaded at boot and warm reload
SEC_FLAG_RECV     = #04           ; loaded in receive mode and warm reload
SEC_FLAG_SEND     = #08           ; loaded in -send mode
SEC_FLAG_ONDEMAND = #10           ; loaded at runtime via Core.LoadOverlay
; Forward in-place ZX0 safety margin above load_addr + raw_size (verified <= 3 B).
ZX0_INPLACE_DELTA = 16

; Fixed overlay addresses:
NEXT_UART_HI_ADDR = #D000         ; Next drivers/next.asm + write_file_bytes (>= #C000 ISR rule)
CLASSIC_INIT_ADDR = #D000         ; Classic run-once RECV boot (promoteLoader uses #C000..#C7FF)
CLASSIC_UPD_ADDR  = #C000         ; Classic on-demand updater (reuses idle RX buffer)

; Classic -send section entry signature (at SND load_addr + SEND_SECTION_SIG_OFF).
SEND_SECTION_SIG_OFF = 3
    define SEND_MAGIC "BRS2"
SEND_RAM_LOW = #7D80
SEND_RAM_END = #FF01
; Classic autoupdate: the old payload parks its BASIC caller here (this magic
; byte, then caller_ctx) for the reloaded one. Keep both across versions.
CALLER_PARK = #F2F0
CALLER_MAGIC = #B5
MAX_REL_PATH = 127
