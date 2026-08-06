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
    adc hl, hl
    jr c, .div_overflow

    or a
    sbc hl, bc
    jr nc, .div_sub_ok

    add hl, bc
    ex de, hl
    jr .div_next

.div_overflow:
    ; The true remainder has a 17th bit, so subtraction always succeeds.
    ; Clear ADC's carry before the 16-bit modulo subtraction.
    or a
    sbc hl, bc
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
    ; Suma HL:DE a session_bytes (32 bits)
    ld bc, (session_bytes_lo)
    add hl, bc
    ld (session_bytes_lo), hl
    ex de, hl
    ld bc, (session_bytes_hi)
    adc hl, bc
    ld (session_bytes_hi), hl
; Add the current file's elapsed ticks to the session time in seconds.
; xfer_start_frames is per-file, so the 16-bit delta remains modular-safe
; within the bounded per-file transfer window.
    call ReadIm2Ticks
    ld de, (xfer_start_frames)
    or a
    sbc hl, de
    IFDEF NEXT_UART
    ld a, (stats_tick_hz)
    ld c, a
    ld b, 0
    ELSE
    ld bc, 50
    ENDIF
    call Div16
    push de
    ld de, (session_elapsed_sec)
    add hl, de
    ld (session_elapsed_sec), hl
    ld hl, (session_elapsed_sec_hi)
    ld de, 0
    adc hl, de
    ld (session_elapsed_sec_hi), hl
    pop de
    ld a, (session_elapsed_ticks)
    add a, e
    IFDEF NEXT_UART
    ld c, a
    ld a, (stats_tick_hz)
    ld b, a
    ld a, c
    cp b
    jr c, .store_ticks
    sub b
    ELSE
    cp 50
    jr c, .store_ticks
    sub 50
    ENDIF
    ld (session_elapsed_ticks), a
    ld hl, (session_elapsed_sec)
    inc hl
    ld (session_elapsed_sec), hl
    ld a, h : or l : ret nz
    ld hl, (session_elapsed_sec_hi)
    inc hl
    ld (session_elapsed_sec_hi), hl
    ret
.store_ticks:
    ld (session_elapsed_ticks), a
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
    ld hl, #0040 : ld de, #0010 : jr BeepTone

BeepTone:
    push bc : di
.beep_loop:
    xor a : out (#fe), a : ld b, e
.delay1:
    djnz .delay1
    ld a, #10 : out (#fe), a : ld b, e
.delay2:
    djnz .delay2
    dec hl : ld a, h : or l : jr nz, .beep_loop
    ei : pop bc : ret

    endmodule
