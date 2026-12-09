; Spectrum Next tilemap banner, resident in the BRZXN dot loader.
; Bank 5 is already mapped for the ULA and the payload's fixed scratch.
; Only #6000..TM_END-1 is used; no banks, MMU changes or Copper are needed.
    module NextBanner
    include "banner_next.inc"
    ASSERT TM_MAP >= #6000
    ASSERT TM_TILES = TM_MAP + 80 * 8 * 2
    ASSERT TM_END <= NEXT_BANNER_LIMIT
    ASSERT TM_PALETTE_BYTES % 32 = 0
    ASSERT TM_PALETTE_BYTES <= 256

; A = register, returns A = value. Destroys BC.
nrRead:
    ld bc, #243B
    out (c), a
    inc b
    in a, (c)
    ret

; D = register, E = value. Destroys BC.
nrWrite:
    ld bc, #243B
    out (c), d
    inc b
    out (c), e
    ret

; HL -> register/value pairs ended by #FF.
nrTable:
    ld a, (hl)
    inc hl
    cp #FF
    ret z
    ld d, a
    ld e, (hl)
    inc hl
    call nrWrite
    jr nrTable

; Preserve the registers and palette entries we change, once per dot command.
open:
    ld hl, regs_saved
.save:
    ld a, (hl)
    cp #FF
    jr z, .clip
    inc hl
    call nrRead
    ld (hl), a
    inc hl
    jr .save
.clip:
    ld a, #1C
    call nrRead
    and #C0
    rlca
    rlca
    ld (clip_index), a
    ld de, #1C08
    call nrWrite
    ld hl, clip_saved
    ld b, 4
.coordinate:
    push bc
    call clipStep
    ld (hl), a
    inc hl
    pop bc
    djnz .coordinate
    call selectPalette
    ld hl, palette_saved
    ld b, TM_PALETTE_BYTES / 2
    ld e, 0
.palette:
    push bc
    ld d, #40
    call nrWrite
    ld a, #41
    call nrRead
    ld (hl), a
    inc hl
    ld a, #44
    call nrRead
    ld (hl), a
    inc hl
    inc e
    pop bc
    djnz .palette
    jr restorePaletteControl

selectPalette:
    ld a, (saved_palette_control)
    and #0F                     ; preserve the displayed ULA/sprite palettes
    or #30                      ; first tilemap palette, auto-increment enabled
    ld d, #43
    ld e, a
    call nrWrite
    ld de, #4000
    jr nrWrite

restorePaletteControl:
    ld a, (saved_palette_index)
    ld e, a
    ld d, #40
    call nrWrite
    ld a, (saved_palette_control)
    ld e, a
    ld d, #43
    jp nrWrite

; Draw the one Next banner. Warm payload restarts reload the same fixed data.
show:
    ld de, #6B00
    call nrWrite
    ld hl, tm_art
    ld de, TM_MAP
.unpack:
    ld a, (hl)
    inc hl
    or a
    jr z, .palette
    ld b, a
    ld a, (hl)
    inc hl
.run:
    ld (de), a
    inc de
    djnz .run
    jr .unpack
.palette:
    call selectPalette
    ld hl, tm_palette
    call writePalette
    call restorePaletteControl
    ld hl, regs_on
    jp nrTable                  ; enable tilemap only after the data is ready

; HL -> TM_PALETTE_BYTES bytes (9-bit pairs).
writePalette:
    ld b, TM_PALETTE_BYTES
.byte:
    push bc
    ld d, #44
    ld e, (hl)
    inc hl
    call nrWrite
    pop bc
    djnz .byte
    ret

; A = occupied quarters (0..48). Copy two 24-byte map rows, preserve registers.
bar:
    push af
    push bc
    push de
    push hl
    ; For q = 0..48, (69*q + 136) >> 8 equals (13*q + 24) / 48 rounded down.
    ld d, a
    ld e, 69
    mul d, e
    ld a, 136
    add de, a                    ; D = number of lit segments
    ld e, 2 * TM_BAR_ROW_BYTES
    mul d, e                     ; DE = offset of the two-row state
    ld hl, tm_bar_states
    add hl, de
    ld de, TM_BAR_ADDR
    ld bc, TM_BAR_ROW_BYTES
    ldir
    ld de, TM_BAR_ADDR + 160
    ld bc, TM_BAR_ROW_BYTES
    ldir
    pop hl
    pop de
    pop bc
    pop af
    ret

close:
    ld de, #6B00
    call nrWrite
    call selectPalette
    ld hl, palette_saved
    call writePalette
    ld de, #1C08
    call nrWrite
    ld hl, clip_saved
    ld b, 4
.coordinate:
    push bc
    ld d, #1B
    ld e, (hl)
    inc hl
    call nrWrite
    pop bc
    djnz .coordinate
    ld a, (clip_index)
    or a
    jr z, .registers
    ld b, a
.index:
    push bc
    call clipStep
    pop bc
    djnz .index
.registers:
    ld hl, regs_saved
    jp nrTable

; Rewrite the current clip coordinate to advance the index. A = value; BC lost.
clipStep:
    ld a, #1B
    call nrRead
    ld d, #1B
    ld e, a
    jp nrWrite

regs_on:
    db #69, 0                    ; standard main ULA screen, Layer 2 hidden
    db #15, 0, #68, 0            ; no sprites, LoRes, stencil or layer blending
    db #6E, TM_MAP / 256 - #40
    db #6F, TM_TILES / 256 - #40
    db #4C, 0                    ; transparent by pixel index, independent of #14
    db #2F, 0, #30, 0, #31, 0
    db #1C, 8
    db #1B, 16, #1B, 143, #1B, 32, #1B, 56
    db #6B, #C1                  ; 80 columns, attributes, tilemap over ULA
    db #FF

regs_saved:
    db #69, 0, #15, 0, #68, 0
    db #6E, 0, #6F, 0, #4C, 0, #2F, 0, #30, 0, #31, 0
    db #40, 0
saved_palette_index = $ - 1
    db #43, 0
saved_palette_control = $ - 1
    db #6B, 0
    db #FF
clip_index: db 0
clip_saved: ds 4
palette_saved: ds TM_PALETTE_BYTES
    endmodule
