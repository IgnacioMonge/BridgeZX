    module Uart
;;
;; next.asm - ZX Spectrum Next internal UART backend for the ESP
;; Same BridgeZX ABI as divmmc.asm: init/write/uartRead/uartReady.
;;

UART_TX            = #133B
UART_RX            = #143B
UART_SELECT        = #153B
UART_TX_BUSY       = #02
UART_SELECT_ESP    = #20
UART_FRAME_RESET   = #98
UART_FRAME_8N1     = #18
NEXTREG_SELECT     = #243B
NEXTREG_DATA       = #253B
NEXTREG_VIDEO_MODE = #11
NEXTREG_RESET      = #02
NEXTREG_CPU_SPEED  = #07
NEXT_TIMING_COUNT  = 8

_is_recv db 0
_rx_byte db 0

; Keep the resident server at 28 MHz. UART timing uses the independent video
; clock, so the existing 115200 divisor remains valid.
enableTurbo:
    ; Caller owns the interrupt window. setup_im2 invokes this after installing
    ; the complete vector table and deliberately keeps interrupts disabled.
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_CPU_SPEED
    out (c), a
    ld bc, NEXTREG_DATA
    in a, (c)
    or #03
    out (c), a
    ret

; =============================================================================
; INIT - Select ESP, reset UART, set 115200 for the active video timing
; =============================================================================
init:
    xor a
    ld (_is_recv), a
    ld (_rx_byte), a

    ld bc, UART_SELECT
    ld a, UART_SELECT_ESP | #10 ; latch baud prescaler high bits = 0
    out (c), a

    inc b                       ; #153B -> #163B
    ld a, UART_FRAME_RESET
    out (c), a
    ld a, UART_FRAME_8N1
    out (c), a

    call setBaud115200

    ; Match the 48K backend startup drain, but keep it bounded.
    ld b, 10
.init_wait:
    push bc
    call uartRead
    pop bc
    halt
    djnz .init_wait

    ld b, 0                     ; at most 256 pending bytes
.flush:
    push bc
    call uartRead
    pop bc
    ret nc
    djnz .flush
    or a
    ret

; =============================================================================
; WRITE - A=byte; CF=0 sent, CF=1 timeout
; =============================================================================
write:
    push bc
    push de
    ld e, a
    ld bc, UART_TX
    ld d, 0                     ; 256 busy polls
.wait:
    in a, (c)
    and UART_TX_BUSY
    jr z, .ready
    dec d
    jr nz, .wait
    pop de
    pop bc
    scf
    ret
.ready:
    out (c), e
    pop de
    pop bc
    or a
    ret

; =============================================================================
; UARTREAD - CF=1/A=byte when available; CF=0 when empty
; =============================================================================
uartRead:
    ld a, (_is_recv)
    or a
    jr z, .hardware
    xor a
    ld (_is_recv), a
    ld a, (_rx_byte)
    scf
    ret
.hardware:
    ld bc, UART_TX              ; status read
    in a, (c)
    rrca                        ; status bit 0 -> CF
    ret nc
    ld bc, UART_RX
    in a, (c)
    scf
    ret

; =============================================================================
; UARTREADY - CF=1/A=byte when available, without consuming it
; =============================================================================
uartReady:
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

; =============================================================================
; ESPRESETPULSE - Reset the ESP independent of firmware/session state.
; Requires working frame interrupts; returns with interrupts enabled after
; releasing reset. The caller owns any post-reset startup wait.
; =============================================================================
espResetPulse:
    di
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_RESET
    out (c), a
    ld bc, NEXTREG_DATA
    ld a, #80                    ; NextReg #02 bit 7 = ESP reset
    out (c), a
    ei
    ld b, 25                     ; hold reset ~0.5 s
.hold:
    halt
    djnz .hold

    di
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_RESET
    out (c), a
    ld bc, NEXTREG_DATA
    xor a                        ; release ESP reset
    out (c), a
    ei
    ret

; Read NextReg #11 and select the matching 115200 divisor.
; Uart.init immediately waits with HALT, so this returns with frame IRQs enabled.
setBaud115200:
    ld hl, baud_table_115200
    jr setBaudFromTable

setBaud230400:
    ld hl, baud_table_230400
    jr setBaudFromTable

setBaud2000000:
    ld hl, baud_table_2000000

setBaudFromTable:
    push hl
    di
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_VIDEO_MODE
    out (c), a
    ld bc, NEXTREG_DATA
    in a, (c)
    ld e, a
    ei
    ld a, e
    cp NEXT_TIMING_COUNT
    jr c, .valid
    xor a                       ; 48K timing fallback
.valid:
    add a, a
    ld e, a
    ld d, 0
    pop hl
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl

    ld bc, UART_RX              ; baud divisor write
    ld a, l
    and #7F
    out (c), a
    ld a, h
    rl l
    rla
    or #80
    out (c), a
    ret

baud_table_115200:
    dw 243, 248, 256, 260, 269, 278, 286, 234

baud_table_230400:
    dw 122, 124, 128, 130, 135, 139, 143, 117

baud_table_2000000:
    dw 14, 14, 15, 15, 16, 16, 17, 14

    endmodule
