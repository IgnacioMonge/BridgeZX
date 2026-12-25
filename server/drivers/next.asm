    module Uart
;;
;; next.asm - ZX Spectrum Next internal UART backend for the ESP (backed by UartZX)
;; Same BridgeZX ABI as divmmc.asm: init/write/uartRead/uartReady, plus Next
;; baud/reset/recovery/block-TX helpers for receiver and sender.
;;

    include "../vendor/UartZX/src/next_core.inc"
    include "../vendor/UartZX/src/next_write_block.inc"
    IFDEF NEXT_PASSIVE_RECV
    include "../vendor/UartZX/src/next_baud_230400.inc"
    include "../vendor/UartZX/src/next_baud_2000000.inc"
    include "../vendor/UartZX/src/next_baud_khz.inc"
    include "../vendor/UartZX/src/next_esp_reset.inc"
    include "../vendor/UartZX/src/next_tx_idle.inc"
    include "../vendor/UartZX/src/next_flush_budget.inc"
    include "../vendor/UartZX/src/next_read_near_full.inc"
    ENDIF
    include "../vendor/UartZX/src/next_vars.inc"

NEXTREG_CPU_SPEED  = #07
NEXTREG_CORE_VER   = #01
NEXTREG_CORE_SUB   = #0E
NEXTREG_BOARD      = #0F
NEXT_TIMING_COUNT  = 8

_rx_errors    = uart_rx_errors
latchRxError  = uart_latch_rx_error

_is_recv db 0
_rx_byte db 0
initialized db 0

    IFDEF NEXT_PASSIVE_RECV
; Keep the resident server at 28 MHz. UART timing uses the independent video
; clock, so the 115200 divisor remains valid.
enableTurbo:
    ; Caller owns the interrupt window. setup_im2 invokes this after installing
    ; the complete vector table and deliberately keeps interrupts disabled.
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_CPU_SPEED
    out (c), a
    inc b                       ; NEXTREG_DATA
    in a, (c)
    or #03
    out (c), a
    ret
    ENDIF

; =============================================================================
; INIT - Select ESP, reset UART, set 115200 for the active video timing
; =============================================================================
init:
    xor a
    ld (_is_recv), a
    ld (_rx_byte), a
    inc a
    ld (initialized), a
    IFDEF NEXT_PASSIVE_RECV
    call capReset
    ENDIF
    call uart_init              ; resets FIFOs, 8N1, 115200, clears tx_failed & rx_errors
    ei                          ; .init_wait uses HALT; uart_set_baud preserves DI

    ; Match the 48K backend startup drain, but keep it bounded.
    ld e, 10                    ; uart_read_raw preserves DE, so E counts
.init_wait:
    call uart_read_raw
    halt
    dec e
    jr nz, .init_wait

                                ; E = 0: at most 256 pending bytes
.flush:
    call uart_read_raw
    jr nc, .done
    dec e
    jr nz, .flush
.done:
    IFDEF NEXT_PASSIVE_RECV
    jp clearRxErrors
    ELSE
    ld bc, UART_TX
    in a, (c)
    xor a
    ld (uart_rx_errors), a
    ret
    ENDIF

; =============================================================================
; WRITE - A=byte; CF=0 sent, CF=1 RX error or TX timeout/fail-stop
; Preserves BC, DE and HL.
; =============================================================================
write:
    push af
    ld a, (uart_rx_errors)
    or a
    jr nz, .rx_err
    pop af
    call uart_write
    ret c
    ld a, (uart_rx_errors)
    or a
    ret z
    scf
    ret
.rx_err:
    pop af
    scf
    ret

; =============================================================================
; WRITEBLOCK - HL=data, BC=length; CF=0 all sent, CF=1 RX error or TX fail-stop
; CPU-only TX via uart_write_block_fast (never zxnDMA to 0x133B).
; =============================================================================
writeBlock:
    ld a, (uart_rx_errors)
    or a
    scf
    ret nz
    call uart_write_block_fast
    ret c
    ld a, (uart_rx_errors)
    or a
    ret z
    scf
    ret

; =============================================================================
; UARTREAD - CF=1/A=byte when available; CF=0 when empty or RX error latched
; =============================================================================
uartRead:
    ld a, (uart_rx_errors)
    or a
    ret nz                      ; no success from a damaged receive stream
    ld a, (_is_recv)
    or a
    jr z, .hardware
    xor a
    ld (_is_recv), a
    ld a, (_rx_byte)
    scf
    ret
.hardware:
    IFDEF NEXT_PASSIVE_RECV
    push hl
    call capNext
    jr z, .direct
    ld a, (hl)                  ; captured during the SD write: older than the FIFO
    inc hl
    ld (cap_rd), hl
    pop hl
    scf
    ret
.direct:
    pop hl
    ENDIF
    jp uart_read_raw

    IFDEF NEXT_PASSIVE_RECV
; =============================================================================
; RECEIVE DURING THE SD WRITE
; The next block is requested before F_WRITE. While that call runs, the UART
; "near full" interrupt (384 of 512 bytes) moves 256 bytes at a time into the
; capture pages; the tail of a reply stays in the FIFO. Captured bytes are
; always older than FIFO bytes, so readers take the capture first.
; Safe on core 3.02.04 without Early-RETI because draining 256 bytes drops the
; FIFO below 384, leaving >200 bytes hysteresis before the next rising edge.
; Never enable RX_AVAIL (NextReg 0xC6 bit 0) in this capture path.
; =============================================================================
CAP_BASE = #F300                ; seven pages: a 2048-byte reply never needs an eighth
CAP_END  = #FA00
    ASSERT (high CAP_BASE) & 1, "capArm stores high CAP_BASE in cap_on: bit 0 means still asking"

cap_on:   db 0                  ; near-full interrupt armed
cap_wr_h: db high CAP_BASE      ; interrupt side: next page to fill
cap_rd:   dw CAP_BASE           ; foreground side: next captured byte
cap_off:  db 0                  ; a UART error ended early requests for this session

; Z=0: HL -> next captured byte. Z=1: nothing captured and the interrupt is off,
; so the UART may be read directly. The last test runs with interrupts masked:
; a drain must not slip in between it and the first direct read.
capNext:
    ld hl, (cap_rd)
    ld a, (cap_wr_h)
    cp h
    ret nz
    ld a, (cap_on)
    or a
    ret z
    di
    ld a, (cap_wr_h)
    cp h
    call z, capDisarm
    ei
    ret

; Back to the frame-only pulse interrupt (caller owns DI/EI). Returns Z=1.
capDisarm:
    nextreg #C6, 0
    nextreg #C0, 0
    xor a
    ld (cap_on), a
    ret

; Safe outside DI: preserves caller IFF2 around disarming hardware IM2.
capDisarmSafe:
    ld a, i                     ; P/V = IFF2
    di
    push af
    call capDisarm
    jr cap_restore_irq

; Stop and forget anything captured (abort paths).
capReset:
    ld a, i
    di
    push af
    call capDisarm
    call capClear
    jr cap_restore_irq

capClear:
    ld hl, CAP_BASE
    ld (cap_rd), hl
    ld a, h
    ld (cap_wr_h), a
    ret

; Hardware IM2 mode with the UART0 "Rx near full" source (caller runs under EI).
capArm:
    di
    call capClear               ; A = high CAP_BASE (bit 0 set)
    ld (cap_on), a
    nextreg #CA, #FF            ; drop a stale UART request
    nextreg #C0, 1
    nextreg #C6, 2
    ei
    ret
cap_restore_irq:
    pop af
    ret po
    ei
    ret
    ENDIF

; =============================================================================
; UARTREADY - CF=1/A=byte when available, without consuming it
; =============================================================================
uartReady:
    ld a, (uart_rx_errors)
    or a
    ret nz
    ld a, (_is_recv)
    or a
    jr nz, .yes
    call uartRead
    ret nc
    ld (_rx_byte), a
    ld a, 1
    ld (_is_recv), a
.yes:
    ld a, (_rx_byte)
    scf
    ret

    IFDEF NEXT_PASSIVE_RECV
; =============================================================================
; ESPRESETPULSE - Reset the ESP via UartZX and clear stale error bits.
; =============================================================================
espResetPulse:
    call uart_esp_reset
    jr clearRxErrors

; Select baud table for the active video timing, then clear old-baud errors.
setBaud115200:
    ld bc, UART_FRAME
    ld a, UART_FRAME_8N1
    out (c), a                  ; -send may have turned on flow control
    ld hl, uart_baud_115200
    jr setBaudFromTable

setBaud230400:
    ld hl, uart_baud_230400
    jr setBaudFromTable

setBaud2000000:
    ld hl, uart_baud_2000000

setBaudFromTable:
    call uart_set_baud
clearRxErrors:
    ; Errors from the old baud do not describe the new AT probe. Sample the
    ; clear-on-read bits once, then begin a fresh software error epoch.
    ld bc, UART_TX
    in a, (c)
    xor a
    ld (uart_rx_errors), a
    ret

; =============================================================================
; FLUSHBUDGET - DE = sample budget (>= 2048). CF=0 quiet & clean; CF=1 busy/err.
; =============================================================================
flushBudget:
    ld a, i
    di
    push af
    xor a
    ld (_is_recv), a
    call capDisarm
    call capClear
    pop af
    jp po, uart_flush_budget
    ei
    jp uart_flush_budget

; =============================================================================
; WAITTXIDLE - Wait for UART FIFO + serializer idle on Next core >= 3.01.10.
; =============================================================================
readNextReg:
    ld c, a
    ld a, i                     ; P/V = IFF2
    di
    push af
    ld a, c
    ld bc, NEXTREG_SELECT
    out (c), a
    inc b                       ; NEXTREG_DATA
    in a, (c)
    pop bc                      ; C = saved flags (bit 2 = IFF2)
    bit 2, c
    ret z
    ei
    ret

waitTxIdle:
    ld a, NEXTREG_CORE_VER
    call readNextReg
    cp #31
    ret c
    jr nz, .poll
    ld a, NEXTREG_CORE_SUB
    call readNextReg
    cp 10
    ret c
.poll:
    ld de, 16384
.loop:
    call uart_tx_idle
    ret c
    dec de
    ld a, d
    or e
    jr nz, .loop
    ret

; =============================================================================
; FORMATBAUD2000000 - Use the same timing as uart_set_baud for the ESP command.
; =============================================================================
formatBaud2000000:
    push de
    ld a, (uart_timing_cache)
    and 7
    add a, a
    ld e, a
    ld d, 0
    ld hl, uart_baud_khz_2000000
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    pop de
    ld bc, -1000
    call .digit
    ld bc, -100
    call .digit
    ld c, -10
    call .digit
    ld a, l
    add a, '0'
    ld (de), a
    ret
.digit:
    ld a, '0' - 1
.sub:
    inc a
    add hl, bc
    jr c, .sub
    sbc hl, bc
    ld (de), a
    inc de
    ret
    ENDIF

    endmodule
