PAYLOAD_ADDR = #8000
; Autoupdate never replaces the loaders, so raising this shared limit means
; both .brzx and .brzxn dot commands must be reinstalled manually once.
PAYLOAD_MAX = #3FC0
PAYLOAD_JP_OPCODE = #C3
PAYLOAD_ENTRY_OFF = 1
PAYLOAD_SIG_OFF    = 3
PAYLOAD_LEN_OFF    = 7
PAYLOAD_HEADER_LEN = 9
MAX_REL_PATH = 127
