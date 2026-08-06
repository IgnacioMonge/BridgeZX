    module Uart
;;
;; divmmc.asm - UART driver for divMMC / divTIesus (unified)
;; ZX-Uno compatible UART @ 115200 — no DI/EI needed.
;;
;; Hardened after NetChessZX/Spectalk divmmc_uart.asm:
;;   - 1-byte RX soft-cache stores the VALUE (not just a flag)
;;   - TX wait has a finite timeout (never hangs forever)
;;   - RX-ready via ADD A,A (bit7 → CF), same as NetChess
;;

; ZX-Uno compatible register interface
UART_DATA_REG      = #C6
UART_STAT_REG      = #C7
UART_BYTE_RECEIVED = #80
UART_BYTE_SENDING  = #40
ZXUNO_ADDR         = #FC3B
ZXUNO_REG          = #FD3B

; Soft RX cache: if _is_recv≠0, _rx_byte holds a pending byte
_is_recv     db 0
_rx_byte     db 0


; =============================================================================
; INIT - Initialize UART, flush buffers
; =============================================================================
init:
    xor a
    ld (_is_recv), a
    ld (_rx_byte), a

    ; Prime status register read
    ld bc, ZXUNO_ADDR
    ld a, UART_STAT_REG
    out (c), a
    inc b                       ; FC3B -> FD3B
    in a, (c)

    ; Prime data register read
    dec b
    ld a, UART_DATA_REG
    out (c), a
    inc b
    in a, (c)

    ; Wait + drain (10 frames)
    ld b, 10
.init_wait:
    push bc
    call uartRead
    pop bc
    halt
    djnz .init_wait

    ; Flush remaining bytes until silence, capped for absent/floating UART
    ld b, 0                      ; 256 bytes maximum
.flush:
    push bc
    call uartRead
    pop bc
    ret nc
    djnz .flush
    or a                        ; CF=0, same return contract as silence
    ret


; =============================================================================
; WRITE - Send byte in A
; Out: CF=0 sent OK; CF=1 TX busy timeout (byte NOT sent)
; Destroys: F; preserves A on success path? A not preserved (use of E).
; =============================================================================
write:
    push bc
    push de
    ld e, a                     ; E = byte to send

    ; Select STAT
    ld bc, ZXUNO_ADDR
    ld a, UART_STAT_REG
    out (c), a
    inc b                       ; BC = ZXUNO_REG (data port for selected reg)

    ; If soft-cache empty and HW has RX, stash the byte so TX wait cannot
    ; leave a pending RX with only a stale flag (NetChess ready/read model).
    ld a, (_is_recv)
    or a
    jr nz, .tx_arm
    in a, (c)
    add a, a                    ; bit7 UART_BYTE_RECEIVED → CF
    jr nc, .tx_arm
    dec b
    ld a, UART_DATA_REG
    out (c), a
    inc b
    in a, (c)
    ld (_rx_byte), a
    ld a, 1
    ld (_is_recv), a
    ; re-select STAT for the TX poll
    dec b
    ld a, UART_STAT_REG
    out (c), a
    inc b

.tx_arm:
    ld d, 0                     ; 256 busy-polls (NetChess-style)
.tx_wait:
    in a, (c)
    and UART_BYTE_SENDING
    jr z, .tx_ready
    dec d
    jr nz, .tx_wait
    ; Timed out — do not hang the machine (cancel/restore/AT paths)
    pop de
    pop bc
    scf
    ret

.tx_ready:
    dec b
    ld a, UART_DATA_REG
    out (c), a
    inc b
    out (c), e
    pop de
    pop bc
    or a                        ; CF=0 success
    ret


; =============================================================================
; UARTREAD - Read byte if available
; Returns: CF=1, A=byte if data available; CF=0 if no data
; =============================================================================
uartRead:
    ld a, (_is_recv)
    or a
    jr z, .hw
    ; Return soft-cached value
    xor a
    ld (_is_recv), a
    ld a, (_rx_byte)
    scf
    ret

.hw:
    ld bc, ZXUNO_ADDR
    ld a, UART_STAT_REG
    out (c), a
    inc b
    in a, (c)
    add a, a                    ; bit7 → CF; NC = empty
    ret nc
    ; CF still set: IN/LD/OUT/DEC/INC do not touch CF
    dec b
    ld a, UART_DATA_REG
    out (c), a
    inc b
    in a, (c)
    ret                         ; CF=1, A=byte


; =============================================================================
; UARTREADY - Non-destructive poll (optional helper)
; Returns: CF=1/A=byte if available (cached or HW), CF=0 otherwise
; Does not consume the byte (will soft-cache HW RX on first ready).
; =============================================================================
uartReady:
    ld a, (_is_recv)
    or a
    jr nz, .yes
    ld bc, ZXUNO_ADDR
    ld a, UART_STAT_REG
    out (c), a
    inc b
    in a, (c)
    add a, a
    ret nc
    ; Peek: pull HW byte into soft-cache
    dec b
    ld a, UART_DATA_REG
    out (c), a
    inc b
    in a, (c)
    ld (_rx_byte), a
    ld a, 1
    ld (_is_recv), a
.yes:
    ld a, (_rx_byte)
    scf
    ret

    endmodule
