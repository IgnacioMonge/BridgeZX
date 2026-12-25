    module Uart
;;
;; divmmc.asm - UART driver for divMMC / divTIesus (backed by UartZX)
;; ZX-Uno compatible UART @ 115200 — no DI/EI needed.
;; Preserves BridgeZX's 1-byte RX soft-cache and per-call TX busy retry ABI.
;;

    include "../vendor/UartZX/src/divmmc_core_try.inc"
    include "../vendor/UartZX/src/divmmc_tx_fail.inc"      ; Sender latches its own timeout
    include "../vendor/UartZX/src/divmmc_try_write_fast.inc"
    include "../vendor/UartZX/examples/divmmc_duplex_shared.inc"
    include "../vendor/UartZX/src/divmmc_vars.inc"

; HL/B = TX suffix, DE/C = RX room. Keep both cursors even on busy.
; The cached byte precedes anything still held by CTS in the UART.
duplexSend:
    ld a, c
    or a
    jp z, divmmc_duplex_send
    ld a, (_is_recv)
    or a
    jp z, divmmc_duplex_send
    call uartRead
    ld (de), a
    inc de
    dec c
    jp divmmc_duplex_send

; Soft RX cache: if _is_recv != 0, _rx_byte holds a pending byte
_is_recv     db 0
_rx_byte     db 0
initialized  db 0


; =============================================================================
; INIT - Initialize UART, flush buffers
; =============================================================================
init:
    xor a
    ld (_is_recv), a
    ld (_rx_byte), a
    inc a
    ld (initialized), a
    call uart_init              ; clears uart_tx_failed and reads stale byte (RTS)

    ; Wait + drain (10 frames). uartRead preserves DE, so E counts.
    ld e, 10
.init_wait:
    call uartRead
    halt
    dec e
    jr nz, .init_wait

    ; Flush remaining bytes until silence, capped for absent/floating UART
    ; E = 0 from the wait: 256 bytes maximum
.flush:
    call uartRead
    ret nc
    dec e
    jr nz, .flush
    or a                        ; CF=0, same return contract as silence
    ret


; =============================================================================
; WRITE - Send byte in A
; Out: CF=0 sent OK; CF=1 TX busy timeout (byte NOT sent)
; Preserves BC, DE and HL. AF is scratch.
; =============================================================================
write:
    push bc
    push hl
    ld l, a                     ; UartZX takes the outgoing byte in L
    ld h, 0                     ; 256 TX attempts, including the first
.retry:
    call uartReady              ; peek into the existing cache if empty
    call uart_try_write_fast
    jr nc, .done
    jr z, .done                 ; FIFO not ready -> abort fast without busy-looping
    dec h                       ; DEC preserves the busy carry, even on timeout
    jr nz, .retry
.done:
    pop hl
    pop bc
    ret


; =============================================================================
; UARTREAD - Read byte if available
; Returns: CF=1, A=byte if data available; CF=0 if no data
; =============================================================================
uartRead:
    ld a, (_is_recv)
    or a
    jp z, uart_read
    ; Return soft-cached value
    xor a
    jr uartReady.store


; =============================================================================
; UARTREADY - Non-destructive poll
; Returns: CF=1/A=byte if available (cached or HW), CF=0 otherwise
; Does not consume the byte (will soft-cache HW RX on first ready).
; =============================================================================
uartReady:
    ld a, (_is_recv)
    or a
    jr nz, .yes
    call uart_read
    ret nc
    ld (_rx_byte), a
    ld a, 1
.store:
    ld (_is_recv), a
.yes:
    ld a, (_rx_byte)
    scf
    ret

    endmodule
