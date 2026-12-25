    device ZXSPECTRUM48

    include "payload_layout.inc"
    include "loader_info.inc"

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

; Container header occupies PAYLOAD_ADDR..PAYLOAD_CORE_ADDR-1 in RAM (loaded by
; .brzx / .brzxn and the self-reloader). pack_container.py writes the actual
; BRX2/BRN2 header, BLD1 record, and 12-byte section table; these labels expose
; the live header fields to resident code at fixed addresses.
text = PAYLOAD_ADDR
pair_ticket = PAYLOAD_ADDR + PAIR_TICKET_OFF
sec_count   = PAYLOAD_ADDR + SEC_COUNT_OFF
sec_table   = PAYLOAD_ADDR + SEC_TABLE_OFF
    ASSERT LOADER_SIZE > 0 && LOADER_SIZE <= #FFFF
    ASSERT PAYLOAD_HEADER_LEN + MAX_SECTIONS * SEC_ENTRY_SIZE <= PAYLOAD_CORE_ADDR - PAYLOAD_ADDR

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
; The Classic TX block (and drawLogo scratch) uses the top 2 KiB of the RX buffer.
send_tx_buffer = buffer + #1800
    ENDIF

; Sender workspace follows the manifest. On Next these are the capture
; pages, available to the sender only while capture is disabled.
queue_buf = #E300
QUEUE_BUF_SIZE = #1000
send_work = queue_buf + QUEUE_BUF_SIZE

; Each payload ceiling leaves 64 bytes before its target's receive buffer.
stack_top = #FBFE
CODE_RX_MIN_GAP = 64
STACK_MIN_GAP = #0400
NEXT_CAPTURE_STACK_GAP = #01FE
send_work_end = stack_top - STACK_MIN_GAP

; =============================================================================
; SECTION 0: CORE (SEC_FLAG_BOOT) — always resident at PAYLOAD_CORE_ADDR (#8080)
; =============================================================================
    org PAYLOAD_CORE_ADDR
    DEFINE BUILD_SEC_CORE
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
    include "modules/next_l2.asm"
    ELSE
    include "modules/classic_logo.asm"
    include "drivers/divmmc.asm"
    ENDIF
core_end:
    UNDEFINE BUILD_SEC_CORE

    IFDEF NEXT_UART
; The Next UART owns send_work throughout RX. Keep failed rows below the RX gap.
UI.failed_rows = buffer - CODE_RX_MIN_GAP - UI.FAILED_ROWS_BYTES
    ASSERT core_end <= NEXT_UART_HI_ADDR, "Next CORE overlaps UART_HI!"
    ELSE
; Classic RX and -send are mutually exclusive.
UI.failed_rows = send_work
    ASSERT UI.failed_rows + UI.FAILED_ROWS_BYTES <= send_work_end, "Failed rows overlap stack!"
    ASSERT core_end + CODE_RX_MIN_GAP <= buffer, "Classic CORE exceeds RX buffer ceiling!"
    ENDIF

    savebin "sec_core.bin", PAYLOAD_CORE_ADDR, core_end - PAYLOAD_CORE_ADDR

; =============================================================================
; NEXT SECTION: UART_HI (SEC_FLAG_BOOT) — resident at #D200 (>= #C000 ISR rule)
; =============================================================================
    IFDEF NEXT_UART
    org NEXT_UART_HI_ADDR
uart_hi_start:
    include "drivers/next.asm"
    module Sender
crc_table = Wifi.crc16_table
crc_work = Wifi.crc_cur
    include "next_write_file_bytes.inc"
    endmodule
uart_hi_end:
    ASSERT uart_hi_end <= UI.failed_rows, "Next UART_HI overlaps failed rows!"
    ASSERT uart_hi_end <= PAYLOAD_ADDR + PAYLOAD_RAM_MAX_NEXT, "Next UART_HI exceeds RAM ceiling!"
    ; The capture ISR runs inside F_WRITE. Only #C000-#FFFF is proven mapped there
    ; on hardware (the 2026-11-15 probe drained to #D800 and #E400 from its ISR).
    ASSERT Uart.cap_wr_h >= #C000, "Capture page index must stay visible inside F_WRITE!"
    ASSERT Uart.uart_tx_failed >= #C000 && Uart.uart_rx_errors >= #C000 && Uart.cap_on >= #C000, "Capture ISR state must stay in #C000-#FFFF!"
    savebin "sec_uart_hi.bin", NEXT_UART_HI_ADDR, uart_hi_end - NEXT_UART_HI_ADDR
    ENDIF

; =============================================================================
; SECTION 1: RCV (SEC_FLAG_RECV) — receive mode overlay at core_end
; =============================================================================
    org core_end
    DEFINE BUILD_SEC_RCV
    include "modules/net.asm"
rcv_end:
    UNDEFINE BUILD_SEC_RCV
    IFDEF NEXT_UART
    ASSERT rcv_end <= NEXT_UART_HI_ADDR, "Next RCV overlaps UART_HI! Current: ", $
    ELSE
    ASSERT rcv_end + CODE_RX_MIN_GAP <= buffer, "Classic RCV leaves no 64-byte RX gap! Current: ", $
    ENDIF
    savebin "sec_rcv.bin", core_end, rcv_end - core_end

; =============================================================================
; SECTION 2: SND (SEC_FLAG_SEND) — send mode overlay at core_end
; =============================================================================
    org core_end
    DEFINE BUILD_SEC_SND
    IFNDEF NEXT_UART
send_section:
    jp UI.ClassicSend
    db SEND_MAGIC
    ASSERT $ - send_section = SEND_SECTION_SIG_OFF + 4, "Send signature moved!"
    ENDIF
    DEFINE EMBEDDED_SENDER
    include "sender_core.inc"
    include "modules/send_ui.asm"
snd_end:
    UNDEFINE BUILD_SEC_SND
    IFDEF NEXT_UART
    ASSERT snd_end <= NEXT_UART_HI_ADDR, "Next SND overlaps UART_HI! Current: ", $
    ELSE
    ASSERT snd_end + CODE_RX_MIN_GAP <= send_tx_buffer, "Classic SND leaves no 64-byte TX gap! Current: ", $
    ASSERT snd_end <= PAYLOAD_ADDR + PAYLOAD_RAM_MAX_CLASSIC, "Classic SND exceeds RAM ceiling!"
    ENDIF
    savebin "sec_snd.bin", core_end, snd_end - core_end

; =============================================================================
; CLASSIC SECTION 3: INIT (SEC_FLAG_RECV) — run-once startup overlay at #D000
; =============================================================================
    IFNDEF NEXT_UART
    org CLASSIC_INIT_ADDR
    DEFINE BUILD_SEC_INIT
    include "boot.asm"
    include "modules/esxdos.asm"
init_end:
    UNDEFINE BUILD_SEC_INIT
    ASSERT init_end <= PAYLOAD_ADDR + PAYLOAD_RAM_MAX_CLASSIC, "Classic INIT exceeds RAM ceiling! Current: ", $
    savebin "sec_init.bin", CLASSIC_INIT_ADDR, init_end - CLASSIC_INIT_ADDR

; =============================================================================
; CLASSIC SECTION 4: UPD (SEC_FLAG_ONDEMAND) — autoupdate overlay at #C000
; =============================================================================
    org CLASSIC_UPD_ADDR
    DEFINE BUILD_SEC_UPD
    include "modules/esxdos.asm"
    include "modules/net.asm"
upd_end:
    UNDEFINE BUILD_SEC_UPD
    ASSERT upd_end <= PAYLOAD_ADDR + PAYLOAD_RAM_MAX_CLASSIC, "Classic UPD exceeds RAM ceiling! Current: ", $
    savebin "sec_upd.bin", CLASSIC_UPD_ADDR, upd_end - CLASSIC_UPD_ADDR
    ENDIF

; =============================================================================
; GLOBAL RAM & INVARIANT ASSERTS
; =============================================================================
    ASSERT PAYLOAD_ADDR + PAYLOAD_RAM_MAX + CODE_RX_MIN_GAP <= send_tx_buffer, "Payload RAM max leaves no 64-byte TX gap!"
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
    ENDIF
    ASSERT EsxDOS.path_buf + EsxDOS.PATH_MAX + 1 <= EsxDOS.dir_buffer, "path_buf overlaps dir_buffer!"
    ASSERT EsxDOS.dir_buffer + EsxDOS.DIR_BUFFER_SIZE <= Wifi.hdr_buf, "dir_buffer overlaps header!"
    ASSERT Wifi.hdr_buf + 10 <= Wifi.fn_buf, "hdr_buf overlaps fn_buf!"
    ASSERT Wifi.fn_buf + 2 <= Wifi.fname_buf, "fn_buf overlaps fname_buf!"
    ASSERT Wifi.fname_buf + 13 <= Wifi.ipAddr, "fname_buf overlaps ipAddr!"
    ASSERT Wifi.ipAddr + 16 <= UI.ui_scratch_start, "ipAddr overlaps UI scratch!"
    ASSERT UI.ui_scratch_end <= Wifi.recv_zero_start, "UI scratch overlaps receive state!"
    ASSERT Wifi.recv_zero_end <= EsxDOS.filename, "receive state overlaps filename!"
    ASSERT EsxDOS.filename + 13 <= Wifi.tmp_take, "filename overlaps parser scratch!"
    ASSERT Wifi.tmp_take + 1 <= Wifi.expected_crc, "parser scratch overlaps CRC state!"
    IFNDEF NEXT_UART
    ASSERT EsxDOS.filename + 13 <= Wifi.rx_burst && Wifi.rx_burst + 2 <= Wifi.tmp_take, "Speed clock overlaps filename!"
    ASSERT Wifi.tmp_take + 1 <= Wifi.rx_ticks && Wifi.rx_ticks + 4 <= Wifi.expected_crc, "Speed clock overlaps CRC state!"
    ASSERT SEND_RAM_LOW <= EsxDOS.path_buf, "Send RAM check misses filesystem scratch!"
    ASSERT Sender.send_work_used <= send_work_end, "Sender work buffers exceed their RAM!"
    ASSERT SEND_RAM_END >= Wifi.IM2_TABLE + 257, "Send RAM check misses the IM2 table!"
    ENDIF
    ASSERT Wifi.expected_crc + 2 <= Wifi.crc_cur, "expected_crc overlaps crc_cur!"
    ASSERT Wifi.crc_cur + 2 <= Wifi.total_size_lo, "crc_cur overlaps total_size_lo!"
    ASSERT Wifi.total_size_lo + 2 <= Wifi.total_size_hi, "total_size words overlap!"
    ASSERT Wifi.total_size_hi + 2 <= Wifi.xfer_poll_divider, "total_size_hi overlaps timeout scratch!"
    ASSERT Wifi.xfer_poll_divider + 1 <= #7F90, "scratch RAM exceeds #7F8F!"
