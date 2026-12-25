; ZX0 v2 standard forward decoder by Einar Saukas and Urusergi (68 bytes).
; Copyright (c) 2021, Einar Saukas (BSD-3-Clause).
; Include directly beneath a caller-defined label (e.g. `dzx0_v2:`).
; In:  HL = stream, DE = destination
; Out: HL = end of stream, DE = end of decoded output; AF, BC clobbered;
;      4 stack bytes beyond return address.
    ld bc, #FFFF                ; initial offset = -1
    push bc
    inc bc
    ld a, #80
.dzx0_lit:
    call .dzx0_elias
    ldir
    add a, a
    jr c, .dzx0_off
    call .dzx0_elias            ; reuse last offset
.dzx0_copy:
    ex (sp), hl
    push hl
    add hl, de
    ldir
    pop hl
    ex (sp), hl
    add a, a
    jr nc, .dzx0_lit
.dzx0_off:
    pop bc
    ld c, #FE                   ; inverted high part, including leading bit
    call .dzx0_loop
    inc c
    ret z                       ; 256 marks the end
    ld b, c
    ld c, (hl)
    inc hl
    rr b
    rr c                        ; bit 0 starts the length
    push bc
    ld bc, 1
    call nc, .dzx0_bt
    inc bc
    jr .dzx0_copy
.dzx0_elias:
    inc c
.dzx0_loop:
    add a, a
    jr nz, .dzx0_skip
    ld a, (hl)
    inc hl
    rla
.dzx0_skip:
    ret c
.dzx0_bt:
    add a, a
    rl c
    rl b
    jr .dzx0_loop
