    device ZXSPECTRUM48

    include "payload_layout.inc"

    org PAYLOAD_ADDR   ; 32768 (FAST RAM), loaded by .brzx

    IFNDEF NEXT_UART
        DEFINE FAST_UART
    ENDIF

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

; Uninit RAM buffers (#7E00-#7F8F) — see modules (net/ui/esxdos/display)
; Main receive buffer lives above the stack and below IM2 work RAM.
; Runtime read cap and reserved buffer size must match (see Wifi.haveData).
; CRC-16 table (Wifi.crc16_table) sits at #E000, after the 8K RX buffer.
MAX_CHUNK = 8192       ; #2000 bytes per UART chunk into buffer
buffer = #C000

; Both targets keep the stack above RX/CRC work RAM and the manifest at #B000.
; The 6.6 KB between the CRC table and the IM2 area was free on Classic too; it
; only kept the older layout to protect installed loaders.
stack_top = #FBFE
queue_buf = #B000
QUEUE_BUF_SIZE = #1000
; Keep headroom so modest feature growth cannot silently hit the manifest.
CODE_QUEUE_MIN_MARGIN = 64
STACK_MIN_GAP = #0400

    ASSERT PAYLOAD_ADDR + PAYLOAD_MAX <= queue_buf, "Loader payload limit overlaps queue manifest buffer!"
    ASSERT $ <= PAYLOAD_ADDR + PAYLOAD_MAX, "Payload exceeds target loader limit!"
    ASSERT $ <= queue_buf, "Code overlaps queue manifest buffer! Current: ", $
    ASSERT queue_buf - $ >= CODE_QUEUE_MIN_MARGIN, "Code-queue margin too small! Current gap: ", queue_buf - $
    ASSERT queue_buf + QUEUE_BUF_SIZE <= buffer, "Queue manifest buffer overlaps receive buffer!"
    ASSERT buffer + MAX_CHUNK <= #FC00, "Receive buffer overlaps IM2 area!"
    ASSERT buffer + MAX_CHUNK <= Wifi.crc16_table, "Receive buffer overlaps CRC table!"
    ASSERT Wifi.crc16_table + Wifi.CRC16_TABLE_SIZE <= #FC00, "CRC table overlaps IM2 area!"
    ASSERT Wifi.crc16_table + Wifi.CRC16_TABLE_SIZE + STACK_MIN_GAP <= stack_top, "Stack gap too small!"
    ASSERT stack_top < #FC00, "Stack overlaps IM2 area!"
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
