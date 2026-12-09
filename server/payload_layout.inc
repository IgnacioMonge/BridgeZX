PAYLOAD_ADDR = #8000
NEXTZXOS_RETURN_ADDR = #2003
; The Next payload requires the matching tilemap loader; there is no fallback.
NEXT_BANNER_SHOW_ADDR = #2006
NEXT_BANNER_BAR_ADDR  = #2009     ; A = occupied quarters; preserves registers
NEXT_BANNER_MAGIC_ADDR = #200C
NEXT_BANNER_MAGIC = "T" + "M" * 256
NEXT_BANNER_LIMIT = #7D80         ; first existing filesystem scratch byte
; Autoupdate never replaces the loaders, so raising either limit means the
; matching dot command must be reinstalled manually once.
PAYLOAD_MAX_CLASSIC = #57C0       ; receive code stays below #BFC0; -send follows
PAYLOAD_MAX_NEXT    = #57C0
    IFDEF NEXT_UART
PAYLOAD_MAX = PAYLOAD_MAX_NEXT
    ELSE
PAYLOAD_MAX = PAYLOAD_MAX_CLASSIC
    ENDIF
PAYLOAD_JP_OPCODE = #C3
PAYLOAD_ENTRY_OFF = 1
PAYLOAD_SIG_OFF    = 3
PAYLOAD_LEN_OFF    = 7
PAYLOAD_HEADER_LEN = 9
; Classic -send: the loader jumps to this section of BRZX.BIN, where the
; receiver keeps its RX buffer. It reuses the receiver's RAM from SEND_RAM_LOW
; to SEND_RAM_END (exclusive), so the loader first checks that BASIC is clear.
SEND_SECTION_ADDR = #C000
SEND_SECTION_SIG_OFF = 3
    define SEND_MAGIC "BRS1"
SEND_RAM_LOW = #7D80
SEND_RAM_END = #FF01
; Classic autoupdate: the old payload parks its BASIC caller here (this magic
; byte, then caller_ctx) for the reloaded one. Keep both across versions.
CALLER_PARK = #F2F0
CALLER_MAGIC = #B5
MAX_REL_PATH = 127
