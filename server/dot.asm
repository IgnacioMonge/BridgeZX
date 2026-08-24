    device ZXSPECTRUM48

    include "payload_layout.inc"

    org PAYLOAD_ADDR   ; 32768 (FAST RAM), loaded by .brzx

    IFNDEF NEXT_UART
        DEFINE FAST_UART
    ENDIF

    macro highNibbleA
        IFDEF NEXT_UART
            swapnib
        ELSE
            rrca
            rrca
            rrca
            rrca
        ENDIF
    endm

text
    jp start
    IFDEF NEXT_UART
        db "BRN1"
    ELSE
        db "BRX1"
    ENDIF
    dw payload_end - text

    include "modules/display.asm"
    include "boot.asm"
    include "modules/ui.asm"
    include "modules/queue_ui.asm"
    include "modules/net.asm"
    include "modules/crc.asm"
    include "modules/util.asm"
    include "modules/esxdos.asm"
    IFDEF NEXT_UART
        include "drivers/next.asm"
    ELSE
        include "drivers/divmmc.asm"
    ENDIF

; Uninit RAM buffers (#7D80-#7F8F) — see modules (net/ui/esxdos/display)
; Main receive buffer occupies #C000-#DFFF; CRC and queue work RAM follow it.
; Runtime read cap and reserved buffer size must match (see Wifi.haveData).
; CRC-16 table (Wifi.crc16_table) sits at #E000, after the 8K RX buffer.
MAX_CHUNK = 8192       ; #2000 bytes per UART chunk into buffer
buffer = #C000
queue_buf = #E300
QUEUE_BUF_SIZE = #1000

; Both targets share the same high-memory map. The payload ceiling ends at
; #BFC0, leaving 64 bytes before the receive buffer at #C000.
stack_top = #FBFE
CODE_RX_MIN_GAP = 64
STACK_MIN_GAP = #0400

    ASSERT PAYLOAD_ADDR + PAYLOAD_MAX + CODE_RX_MIN_GAP <= buffer, "Payload max must end at #BFC0 with a 64-byte RX gap!"
    ASSERT $ <= PAYLOAD_ADDR + PAYLOAD_MAX, "Payload exceeds common loader limit!"
    ASSERT $ + CODE_RX_MIN_GAP <= buffer, "Code leaves no 64-byte RX gap! Current: ", $
    ASSERT buffer + MAX_CHUNK <= Wifi.crc16_table, "RX buffer must occupy #C000-#DFFF!"
    ASSERT Wifi.crc16_table + Wifi.CRC16_TABLE_SIZE <= Wifi.file_line, "CRC table must occupy #E000-#E1FF!"
    ASSERT Wifi.file_line + Wifi.QUEUE_MAX_FILES + 1 <= queue_buf, "Queue line table overlaps queue buffer!"
    ASSERT Wifi.operation_state_end <= queue_buf, "BRXQ v3 operation state overlaps queue buffer!"
    ASSERT Wifi.queue_page_ptrs_end <= queue_buf, "Queue page pointer cache overlaps queue buffer!"
    ASSERT queue_buf + QUEUE_BUF_SIZE + STACK_MIN_GAP <= stack_top, "Queue end leaves no stack gap!"
    ASSERT stack_top < #FC00, "Stack overlaps IM2 area!"
    ASSERT EsxDOS.path_buf + EsxDOS.PATH_MAX + 1 <= EsxDOS.dir_buffer, "path_buf overlaps dir_buffer!"
    ASSERT EsxDOS.dir_buffer + EsxDOS.DIR_BUFFER_SIZE <= Display.glyph_buf, "dir_buffer overlaps #7F00 scratch!"
    ASSERT Display.glyph_buf + 8 <= Wifi.hdr_buf, "glyph_buf overlaps hdr_buf!"
    ASSERT Wifi.hdr_buf + 10 <= Wifi.fn_buf, "hdr_buf overlaps fn_buf!"
    ASSERT Wifi.fn_buf + 2 <= Wifi.fname_buf, "fn_buf overlaps fname_buf!"
    ASSERT Wifi.fname_buf + 13 <= Wifi.ipAddr, "fname_buf overlaps ipAddr!"
    ASSERT Wifi.ipAddr + 16 <= Wifi.restart_port_args, "ipAddr overlaps restart port args!"
    ASSERT Wifi.restart_port_args + 7 <= Wifi.ui_scratch_start, "restart port args overlap UI scratch!"
    ASSERT Wifi.ui_scratch_end <= Wifi.recv_zero_start, "UI scratch overlaps receive state!"
    ASSERT Wifi.recv_zero_end <= EsxDOS.filename, "receive state overlaps filename!"
    ASSERT EsxDOS.filename + 13 <= Wifi.tmp_take, "filename overlaps parser scratch!"
    ASSERT Wifi.tmp_take + 1 <= Wifi.expected_crc, "parser scratch overlaps CRC state!"
    ASSERT Wifi.expected_crc + 2 <= Wifi.crc_cur, "expected_crc overlaps crc_cur!"
    ASSERT Wifi.crc_cur + 2 <= Wifi.total_size_lo, "crc_cur overlaps total_size_lo!"
    ASSERT Wifi.total_size_lo + 2 <= Wifi.total_size_hi, "total_size words overlap!"
    ASSERT Wifi.total_size_hi + 2 <= Wifi.xfer_poll_divider, "total_size_hi overlaps timeout scratch!"
    ASSERT Wifi.xfer_poll_divider + 1 <= #7F90, "scratch RAM exceeds #7F8F!"
    ASSERT $ <= buffer, "Code overlaps receive buffer! Current: ", $

payload_end:
    IFDEF NEXT_UART
        savebin "brzxn.bin", text, payload_end - text
    ELSE
        savebin "brzx.bin", text, payload_end - text
    ENDIF
