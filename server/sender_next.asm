    DEFINE NEXT_UART
    device ZXSPECTRUM48

    org #2000

    include "sender_core.inc"

    ASSERT Sender.sender_end <= #3C00, "BRZXNS exceeds the NextZXOS dot-command limit"
    savebin "brzxns", text, Sender.code_end - text
