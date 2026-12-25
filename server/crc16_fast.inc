; CRC16-CCITT (poly #1021, init #FFFF), zero-table algebraic Z80 loop (46 bytes).
; Include directly beneath a caller-defined label (e.g. `crc16_buf:`).
; In:  HL = buffer, BC = byte count (0 returns #FFFF)
; Out: DE = CRC16-CCITT, HL = HL + BC, BC = 0; AF clobbered; 2 stack bytes.
    ld de, #FFFF
.crc16_loop:
    ld a, b
    or c
    ret z
    push bc
    ld a, (hl)
    inc hl
    xor d                       ; A = d ^ byte
    ld b, a
    rrca
    rrca
    rrca
    rrca
    and #0F                     ; A = (d ^ byte) >> 4
    xor b                       ; A = x = t ^ (t >> 4)
    ld b, a                     ; B = x
    rrca
    rrca
    rrca                        ; A = ((x << 5) & #E0) | (x >> 3)
    ld c, a
    and #E0                     ; A = (x << 5) & #FF
    xor b                       ; A = x ^ ((x << 5) & #FF) = new_E
    ld b, a
    ld a, c
    and #1F                     ; A = x >> 3
    xor e                       ; A = E ^ (x >> 3)
    ld d, a
    ld a, c
    rrca                        ; A = ((x << 4) & #F0) | (x >> 4)
    and #F0                     ; A = (x << 4) & #FF
    xor d                       ; A = E ^ (x >> 3) ^ ((x << 4) & #FF) = new_D
    ld d, a
    ld e, b
    pop bc
    dec bc
    jr .crc16_loop
