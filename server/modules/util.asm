    module Wifi

; =============================================================================
; ARITMÉTICA 16/32 BITS
; =============================================================================
; División 16 bits: HL / BC -> HL (Cociente en HL, Resto en DE). BC != 0.
Div16:
    ld de, 0
    ld a, 16
.div_loop:
    add hl, hl
    ex de, hl
    ; At most 15 dividend bits precede this step, so the shifted remainder fits.
    adc hl, hl
    sbc hl, bc
    jr nc, .div_sub_ok

    add hl, bc
    ex de, hl
    jr .div_next

.div_sub_ok:
    ex de, hl
    inc l

.div_next:
    dec a
    jr nz, .div_loop
    ret

; Shift right 32 bits (DEHL) B veces
ShiftRightN_32:
.srn_loop:
    ld a, b
    or a
    ret z
    srl d
    rr  e
    rr  h
    rr  l
    dec b
    jr .srn_loop

; Shift right 32 bits 1 vez. HL apunta al byte más alto+1.
ShiftRightOnce32:
    srl (hl) : dec hl       ; Byte 3
    rr (hl)  : dec hl       ; Byte 2
    rr (hl)  : dec hl       ; Byte 1
    rr (hl)                 ; Byte 0
    ret

; =============================================================================
; ACUMULADOR DE BYTES DE SESIÓN (32 bits)
; =============================================================================
AddSessionBytes:
    ; Add the logical file size to session progress.
    ld de, total_size_lo
    ld hl, session_bytes_lo
    call .add_u32
    IFNDEF NEXT_UART
    ; done is physical payload bytes on Classic: raw size or z1/z2 frames.
    ld de, done_lo
    ld hl, operation_state_wire_bytes
    call .add_u32
    ASSERT operation_state_rx_ticks = operation_state_wire_bytes + 4
    ld de, rx_ticks             ; HL: operation_state_rx_ticks
    call .add_u32
    ENDIF
; Add the current file's elapsed ticks to the session time in seconds.
; UI.Div32By8 returns the 32-bit quotient in DEHL and the tick remainder in A.
    call ReadXferElapsedTicks32
    IFDEF NEXT_UART
    ld a, (stats_tick_hz)
    ld c, a
    ELSE
    ld c, 50
    ENDIF
    call UI.Div32By8
    push af
    ld bc, (session_elapsed_sec)
    add hl, bc
    ld (session_elapsed_sec), hl
    ex de, hl
    ld bc, (session_elapsed_sec_hi)
    adc hl, bc
    ld (session_elapsed_sec_hi), hl
    pop af
    ld e, a
    ld a, (session_elapsed_ticks)
    add a, e
    IFDEF NEXT_UART
    ld hl, stats_tick_hz        ; HL/BC are not results: both exits reload or scratch them
    cp (hl)
    jr c, .ticks_ready
    sub (hl)
    ELSE
    cp 50
    jr c, .ticks_ready
    sub 50
    ENDIF
.ticks_ready:
    ld (session_elapsed_ticks), a
    ret c
    ld hl, session_elapsed_sec
    ld b, 4
.inc_second:
    inc (hl)
    ret nz
    inc hl
    djnz .inc_second
    ret
.add_u32:
    ld b, 4
    or a
.add_byte:
    ld a, (de)
    adc a, (hl)
    ld (hl), a
    inc de
    inc hl
    djnz .add_byte
    ret

session_bytes_lo: dw 0
session_bytes_hi: dw 0
session_elapsed_sec: dw 0
session_elapsed_sec_hi: dw 0
session_elapsed_ticks: db 0

; =============================================================================
; BEEPS
; =============================================================================
BeepError:
    ld hl, #0060 : ld de, #0040 : jr BeepTone

BeepSuccess:
    ld hl, #0040 : ld de, #0020 : call BeepTone
    ld hl, #0020
.pause1:
    dec hl : ld a, h : or l : jr nz, .pause1
    ld hl, #0040 : ld de, #0010

BeepTone:
    push bc
    IFDEF NEXT_UART
    di
    ENDIF
.beep_loop:
    xor a : out (#fe), a : ld b, e
.delay1:
    djnz .delay1
    ld a, #10 : out (#fe), a : ld b, e
.delay2:
    djnz .delay2
    dec hl : ld a, h : or l : jr nz, .beep_loop
    IFDEF NEXT_UART
    ei
    ENDIF
    pop bc : ret

    endmodule
