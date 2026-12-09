    module Wifi

; =============================================================================
; CRC-16-CCITT (poly #1021, init #FFFF)
; Split byte tables: low bytes at #E000, high bytes at #E100.
; Built once at boot by CrcInitTable; total remains 512 B.
; Same wire result as the old bit-wise path / client crc16_ccitt_*.
; =============================================================================

; RX ends at #DFFF on both targets: Classic uses #C000/#2000 and Next
; #D800/#0800. The CRC table follows it and remains below IM2 work (#FC00).
crc16_table = #E000
CRC16_TABLE_SIZE = 512

; -----------------------------------------------------------------------------
; CrcInitTable — generate 256×16-bit residuals into two page-aligned tables.
; Safe to call once at boot; clobbers AF,BC,DE,HL.
; -----------------------------------------------------------------------------
CrcInitTable:
    ld hl, crc16_table          ; page-aligned: L = index 0..255
.gen_idx:
    ld d, l                     ; seed = index << 8
    ld e, 0
    ld b, 8
.gen_bits:
    sla e
    rl d
    jr nc, .gen_nopoly
    ld a, d
    xor #10
    ld d, a
    ld a, e
    xor #21
    ld e, a
.gen_nopoly:
    djnz .gen_bits
    ld (hl), e                  ; low[index] at #E000
    inc h
    ld (hl), d                  ; high[index] at #E100
    dec h
    inc l
    jr nz, .gen_idx
    ret
    ASSERT low crc16_table == 0, "CrcInitTable indexes with L"

; -----------------------------------------------------------------------------
; CrcUpdateBuf — table-driven update
; In:  HL = buffer, BC = byte count
; Out: (crc_cur) updated; AF clobbered; BC,DE,HL preserved
; -----------------------------------------------------------------------------
CrcUpdateBuf:
    ld a, b
    or c
    ret z
    push hl
    push bc
    exx
    ld de, (crc_cur)            ; D=high, E=low
    ld h, high crc16_table
    exx
    ; B counts the first partial page; C counts pages (0 means 256).
    ; The zero-length guard above keeps DJNZ's 0=256 convention internal.
    ld a, c
    dec bc
    inc b
    ld c, b
    ld b, a
.byte_loop:
    ld a, (hl)
    inc hl
    exx
    xor d                       ; A = (crc>>8) ^ data = table index
    ld l, a
    ld a, e                     ; A = old low
    ld e, (hl)                  ; new low = table low
    inc h                       ; HL -> high[index] at #E100
    xor (hl)                    ; new high = old low ^ table high
    ld d, a
    dec h
    exx
    djnz .byte_loop
    dec c
    jp nz, .byte_loop
    exx
    ld (crc_cur), de
    exx
    pop bc
    pop hl
    ret

; Verifica si el CRC calculado coincide con el esperado
; Salida: Carry Set (C=1) si ERROR. Carry Clear (C=0) si OK.
CrcVerify:
    ld hl, (crc_cur)
    ld de, (expected_crc)
    or a
    sbc hl, de
    ret z           ; Si Z=1 (son iguales), retorna con C=0 (OK)

    scf             ; Si no son iguales, fuerza Carry=1
    ret             ; Retorna con C=1 (Error)

; Variables en RAM no inicializada
expected_crc = #7F86   ; 2 bytes
crc_cur      = #7F88   ; 2 bytes

    endmodule
