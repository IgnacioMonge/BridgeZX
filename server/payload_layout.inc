PAYLOAD_ADDR = #8000
; Both loaders reject a payload larger than their compiled PAYLOAD_MAX, and a
; payload autoupdate never replaces the loader: raising either value means the
; matching .brzx/.brzxn dot command has to be reinstalled by hand once.
PAYLOAD_MAX_CLASSIC = #3FC0
PAYLOAD_MAX_NEXT    = #3FC0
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
MAX_REL_PATH = 127
