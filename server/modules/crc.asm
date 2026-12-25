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
    ; (BC - 1) / 2 gives the last pair index. The shifted-out bit is
    ; clear for odd lengths, which enter the second half of a pair.
    dec bc
    ld a, c
    srl b
    rra
    ld c, b
    inc c                       ; number of 512-byte groups
    ld b, a
    inc b                       ; first group, 0 means 256 pairs
    exx
    ld de, (crc_cur)
    ld a, d                     ; A carries the high CRC across EXX
    ld h, high (crc16_table + 256)
    jr nc, .odd
    dec h
    exx
.pair:
    xor (hl)
    inc hl
    exx
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
.odd:
    exx
    xor (hl)
    inc hl
    exx
    ld l, a
    ld a, e
    xor (hl)                    ; reverse the lookups to finish on the low page
    dec h
    ld e, (hl)
    exx
    djnz .pair
    dec c
    jp nz, .pair
    exx
    ld d, a
    ld (crc_cur), de
    exx
    pop bc
    pop hl
    ret

    IFDEF NEXT_UART
; Update shadow CRC (DE' with H' = high crc16_table) over A bytes at HL (0 = 256).
; Preserves BC and HL; updates DE' and leaves H' = high crc16_table; AF, DE clobbered.
CrcUpdateBurst:
    push bc
    ld c, a
    ld b, 0
    or a
    jr nz, .count_ok
    inc b                       ; A = 0 -> BC = 256
.count_ok:
    ld de, (crc_cur)            ; save untouched (crc_cur); CrcUpdateBuf preserves DE
    exx
    ld (crc_cur), de            ; seed CrcUpdateBuf from live shadow DE'
    exx
    call CrcUpdateBuf           ; leaves DE' updated and H' = high crc16_table, preserves HL, DE
    ld (crc_cur), de            ; restore untouched (crc_cur)
    pop bc
    ret
    ENDIF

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
