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

; Uninitialized UI work RAM follows the page-pointer cache. Each owner writes
; its slots before reading them; keep the range outside the payload image.
UI_SCRATCH_BASE = #E2C0
UI_SCRATCH_SIZE = 20
; The Layer 2 parked page follows the existing UI scratch and survives updates.
UI_EXTRA_SCRATCH = UI_SCRATCH_BASE + UI_SCRATCH_SIZE + 1
    IFDEF NEXT_UART
; Next passive receive and send share the 2 KiB data buffer.
MAX_CHUNK = #0800
LEGACY_FLOW_1K_BLOCK_BYTES = #0400
buffer = #D800
send_tx_buffer = buffer
    ELSE
MAX_CHUNK = #2000
buffer = #C000
; The -send section fills the RX buffer's first 6 KiB; its TX block the rest.
send_tx_buffer = buffer + #1800
    ENDIF
    include "modules/display.asm"
    include "boot.asm"
    include "modules/ui.asm"
    include "modules/queue_ui.asm"
    include "modules/net.asm"
    IFNDEF NEXT_UART
    include "modules/compression.asm"
    ENDIF
    include "modules/crc.asm"
    include "modules/util.asm"
    include "modules/esxdos.asm"
    IFDEF NEXT_UART
        ; Keep the UART capture state above #C000 while the SD driver pages memory.
        include "modules/next_l2.asm"
        include "drivers/next.asm"
        DEFINE EMBEDDED_SENDER
        include "sender_core.inc"
        module Wifi
; The Next sender stays resident during receive. Reuse its NUL-terminated AT tails.
msg_ate0 = @Sender.cmd_echo_off
msg_cipmode0 = @Sender.cmd_mode
msg_cipmux0 = @Sender.cmd_single
msg_at_ciprecvmode0 = @Sender.cmd_active_recv
msg_at_server_off = @Sender.cmd_server_off
msg_at_cipdinfo = @Sender.cmd_ipdinfo
        endmodule
        include "modules/send_ui.asm"
    ELSE
        include "drivers/divmmc.asm"
    ENDIF

; Uninit RAM buffers (#7D80-#7F8F) — see modules (net/ui/esxdos/display)
; Main receive buffer ends at #E000; CRC and queue work RAM follow it.
; Runtime read cap and reserved buffer size must match (see Wifi.haveData).
; CRC-16 table (Wifi.crc16_table) sits at #E000, after the target RX buffer.
queue_buf = #E300
QUEUE_BUF_SIZE = #1000

; Each payload ceiling leaves 64 bytes before its target's receive buffer.
stack_top = #FBFE
CODE_RX_MIN_GAP = 64
STACK_MIN_GAP = #0400
NEXT_CAPTURE_STACK_GAP = #01FE

; Classic sender host/path/command buffers (Next uses its capture pages).
send_work = queue_buf + QUEUE_BUF_SIZE
send_work_end = stack_top - STACK_MIN_GAP

    ASSERT PAYLOAD_ADDR + PAYLOAD_MAX + CODE_RX_MIN_GAP <= send_tx_buffer, "Payload max leaves no 64-byte TX gap!"
    ASSERT $ <= PAYLOAD_ADDR + PAYLOAD_MAX, "Payload exceeds target loader limit!"
    ASSERT $ + CODE_RX_MIN_GAP <= buffer, "Code leaves no 64-byte RX gap! Current: ", $
    ASSERT buffer + MAX_CHUNK <= Wifi.crc16_table, "RX buffer overlaps CRC table!"
    ASSERT Wifi.crc16_table + Wifi.CRC16_TABLE_SIZE <= UI.file_line, "CRC table must occupy #E000-#E1FF!"
    ASSERT UI.file_line + UI.QUEUE_MAX_FILES + 1 <= queue_buf, "Queue line table overlaps queue buffer!"
    ASSERT Wifi.operation_state_end <= queue_buf, "BRXQ v3 operation state overlaps queue buffer!"
    ASSERT UI.eta_product + 4 = UI_SCRATCH_BASE + UI_SCRATCH_SIZE, "UI scratch extent changed!"
    ASSERT UI_SCRATCH_BASE + UI_SCRATCH_SIZE <= queue_buf, "UI scratch overlaps queue buffer!"
    ASSERT UI.queue_page_ptrs_end <= UI_SCRATCH_BASE, "Queue page pointer cache overlaps UI scratch!"
    ASSERT queue_buf + QUEUE_BUF_SIZE + STACK_MIN_GAP <= stack_top, "Queue end leaves no stack gap!"
    ASSERT stack_top < #FC00, "Stack overlaps IM2 area!"
    IFDEF NEXT_UART
    ASSERT NEXT_BANNER_LIMIT <= EsxDOS.path_buf, "Tilemap overlaps filesystem scratch!"
    ; The capture pages take part of the gap above the queue buffer. The stack
    ; keeps 510 bytes there instead of STACK_MIN_GAP.
    ASSERT Uart.CAP_BASE >= queue_buf + QUEUE_BUF_SIZE, "Capture pages overlap the queue buffer!"
    ASSERT low Uart.CAP_BASE = 0 && low Uart.CAP_END = 0, "Capture must be whole pages!"
    ASSERT Uart.CAP_END - Uart.CAP_BASE = 7 * 256, "A 2048-byte reply needs seven capture pages!"
    ASSERT Uart.CAP_END + NEXT_CAPTURE_STACK_GAP <= stack_top, "Capture pages leave too little stack!"
    ; The capture ISR runs inside F_WRITE. Only #C000-#FFFF is proven mapped there
    ; on hardware (the 2026-11-15 probe drained to #D800 and #E400 from its ISR).
    ASSERT Uart.uart_tx_failed >= #C000 && Uart.uart_rx_errors >= #C000 && Uart.cap_on >= #C000, "Capture ISR state must stay in #C000-#FFFF!"
    ENDIF
    ASSERT EsxDOS.path_buf + EsxDOS.PATH_MAX + 1 <= EsxDOS.dir_buffer, "path_buf overlaps dir_buffer!"
    ASSERT EsxDOS.dir_buffer + EsxDOS.DIR_BUFFER_SIZE <= Display.glyph_buf, "dir_buffer overlaps #7F00 scratch!"
    ASSERT Display.glyph_buf + 8 <= Wifi.hdr_buf, "glyph_buf overlaps hdr_buf!"
    ASSERT Wifi.hdr_buf + 10 <= Wifi.fn_buf, "hdr_buf overlaps fn_buf!"
    ASSERT Wifi.fn_buf + 2 <= Wifi.fname_buf, "fn_buf overlaps fname_buf!"
    ASSERT Wifi.fname_buf + 13 <= Wifi.ipAddr, "fname_buf overlaps ipAddr!"
    ASSERT Wifi.ipAddr + 16 <= UI.ui_scratch_start, "ipAddr overlaps UI scratch!"
    ASSERT UI.ui_scratch_end <= Wifi.recv_zero_start, "UI scratch overlaps receive state!"
    ASSERT Wifi.recv_zero_end <= EsxDOS.filename, "receive state overlaps filename!"
    ASSERT EsxDOS.filename + 13 <= Wifi.tmp_take, "filename overlaps parser scratch!"
    ASSERT Wifi.tmp_take + 1 <= Wifi.expected_crc, "parser scratch overlaps CRC state!"
    ASSERT Wifi.expected_crc + 2 <= Wifi.crc_cur, "expected_crc overlaps crc_cur!"
    ASSERT Wifi.crc_cur + 2 <= Wifi.total_size_lo, "crc_cur overlaps total_size_lo!"
    ASSERT Wifi.total_size_lo + 2 <= Wifi.total_size_hi, "total_size words overlap!"
    ASSERT Wifi.total_size_hi + 2 <= Wifi.xfer_poll_divider, "total_size_hi overlaps timeout scratch!"
    ASSERT Wifi.xfer_poll_divider + 1 <= #7F90, "scratch RAM exceeds #7F8F!"
    ASSERT $ <= buffer, "Code overlaps receive buffer! Current: ", $

    IFNDEF NEXT_UART
    ASSERT SEND_RAM_LOW <= EsxDOS.path_buf, "Send RAM check misses filesystem scratch!"
    ASSERT Sender.send_work_used <= send_work_end, "Sender work buffers exceed their RAM!"
    ASSERT SEND_RAM_END >= Wifi.IM2_TABLE + 257, "Send RAM check misses the IM2 table!"
; Classic -send section. The loader loads it with the receiver, which uses
; this RAM as its RX buffer and never calls it. The JP and signature are the
; loader's entry contract; an older BRZX.BIN is shorter than the signature.
    ds SEND_SECTION_ADDR - $
send_section:
    jp UI.ClassicSend
    db SEND_MAGIC
    ASSERT $ - send_section = SEND_SECTION_SIG_OFF + 4, "Send signature moved!"
    DEFINE EMBEDDED_SENDER
    include "sender_core.inc"
    include "modules/send_ui.asm"
    ASSERT $ + CODE_RX_MIN_GAP <= send_tx_buffer, "Send section leaves no 64-byte TX gap! Current: ", $
    ASSERT UI.ClassicSend >= buffer + LOGO_ROWS * LOGO_BYTES, "ClassicSend lies where drawLogo unpacks!"
    ASSERT $ <= PAYLOAD_ADDR + PAYLOAD_MAX, "Payload exceeds target loader limit!"
    ENDIF

payload_end:
    IFDEF NEXT_UART
        savebin "brzxn.bin", text, payload_end - text
    ELSE
        savebin "brzx.bin", text, payload_end - text
    ENDIF
