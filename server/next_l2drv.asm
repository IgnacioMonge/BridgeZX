; =============================================================================
; BRZXN LAYER 2 DRIVER (receiver UI direction C, 2026-12 mockups)
; =============================================================================
; Self-contained: it runs from its own page at #4000 and never calls the
; payload, so a payload update keeps working while next_l2abi.inc holds.
;
; Layer 2 lies under the ULA (SUL order). The ULA second palette turns black
; paper transparent, so ULA text still shows over Layer 2 artwork, and the
; Layer 2 second palette holds this UI's colours. NextBanner.close restores
; #15, #43 and #69 on exit, so NextZXOS keeps its own palettes and layers.
;
; Drawing maps one 8K Layer 2 page into slot 3 (#6000-#7FFF) for a short
; window and puts bank 5's upper page back. The payload's IM2 and capture
; ISRs use only #C000-#FFFF, so interrupts stay enabled.
;
; List text uses one palette entry per line and column zone, so attribute
; writes on list rows become palette writes. Band painting keeps entries from
; #40 (text, icons, spinner); entry 0 is a hole the next band paint fills.
    device ZXSPECTRUM48
    include "next_l2abi.inc"

; Payload layout this driver version draws (ABI version 3).
QUEUE_FIRST_ROW = 6
QUEUE_VISIBLE_FILES = 8
QUEUE_INFO_ROW = 17
QUEUE_MINIBAR_COL = 32             ; PROGRESS column
QUEUE_PCT_COL = 40                 ; the payload's "NN%" there
QUEUE_SIZE_COL = 52
QUEUE_CRC_COL = 60
ATTR_MARKER_FAIL = #42

; Faint rules frame the column header and the info line, two blank lines
; above and below their six-line text.
L2_TOP_RULE = 27
L2_HEADER_Y = 30
L2_HEADER_RULE = 38
L2_LIST_Y = 46                  ; text top of list line 0; lines are 11 apart
L2_INFO_RULE = 136              ; rules at 136 and 147 frame the info line
L2_INFO_TOP = 137               ; cleared area between the rules
L2_INFO_LINES = 10
L2_INFO_Y = 139
L2_PANEL_Y = 148                ; first line drawn with it
L2_ICON_X = 14
L2_CRC_X = QUEUE_CRC_COL * 4
L2_BAR_X = QUEUE_MINIBAR_COL * 4  ; per-file bar, PROGRESS to before SIZE
L2_BAR_W = QUEUE_SIZE_COL * 4 - 4 - L2_BAR_X
L2_PCT_X = QUEUE_PCT_COL * 4
L2_CHART_X = 0                  ; chart_x #FF: no column yet
L2_LABEL_X = 244                ; scale labels in the last three columns
L2_CHART_END = L2_LABEL_X - 3
L2_CHART_BASE = 169
L2_CHART_HMAX = 17              ; the fail cap (top - 4) stays below the rule
L2_STATUS_RULE = 174            ; faint rule over the status line
L2_MMU3 = 11                    ; slot 3 holds bank 5's upper page
L2_PAL_RW = %01010110           ; write L2 second; L2 and ULA second active

; Band sets: +0..7 bar gradient, +8 received tail, +9 head, +10 row shade,
; +11 track.
L2_SET_BLACK = -10 & #FF        ; dark entries 0 and 1
L2_SET_ACTIVE = #02
L2_SET_AMBER = #0E
L2_SET_RED = #10
L2_GRID = #1C
L2_CHART_LINE = #1D
L2_CHART_GRAD = #1E
L2_CHART_AMBER = 9              ; chart line/gradient entry + 9 = amber twin
L2_BASE_B = #30
L2_FAINT = L2_BASE_B            ; rules and the folder leader, (73,73,109)
L2_FAIL_MARK = #31
L2_RED = #32
L2_FAIL_CAP = L2_RED
L2_WHITE = #33
L2_HEAD = #34                   ; chart head column below its white tip
L2_HALO = #35                   ; blinks beside the tip
L2_PALE_MARK = #26
L2_TEXT_MIN = #40
L2_ICON_OK = #40
L2_ICON_FAIL = #43
L2_ICON_PENDING = #46
L2_ICON_FOLDER = #49
L2_ICON_UNCERTAIN = #4C
L2_DIM = #4F
L2_MAIN = #50
L2_IDX = #58
L2_CRC = #60
L2_SPIN = #68
L2C_MID = 0                     ; l2_text_colours slots
L2C_DIM = 1
L2C_FAINT = 3
L2C_WHITE = 6
L2C_PALE = 8

    org L2_DRV_ADDR
drv_start:
    db "BRL2", L2_DRV_VERSION
    jp L2Init
    jp L2RowAttr
    jp L2RowTextAttr
    jp L2RowCrc
    jp L2ClearRow
    jp L2ClearCrc
    jp L2ClearMarker
    jp L2Spinner
    jp L2ResultMarker
    jp L2Pending
    jp L2ActiveFill
    jp L2Char64
    jp L2ChartInit
    jp L2ChartTo
    jp L2ChartFail
    jp L2FileStart
    jp L2Uncertain
    jp L2Animate
    jp L2PanelClear
    jp L2InfoRect
    jp L2HeadErase              ; done: the chart loses its head
    jp L2Send
    jp split_selection
    jp match_selection
    ASSERT $ - drv_start = L2E_END, "Driver entry table and ABI differ!"
    include "font64_bowl.inc"

; A = register. Returns A = value; keeps DE, HL.
ReadReg:
    ld bc, #243B
    out (c), a
    inc b
    in a, (c)
    ret

; Palettes, layer order and the cleared screen with its panel background.
L2Init:
    ld a, #12
    call ReadReg
    add a, a
    ld (l2_base), a
    ld e, 0
.ula:
    nextreg #43, %00000000
    ld a, e
    nextreg #40, a
    ld a, #41
    call ReadReg
    ld d, a
    ld a, #44
    call ReadReg
    ld l, a
    nextreg #43, %01000000
    ld a, e
    nextreg #40, a
    ld a, d
    nextreg #44, a
    ld a, l
    nextreg #44, a
    inc e
    bit 5, e
    jr z, .ula
    ld a, #14
    call ReadReg
    nextreg #40, 16             ; black paper, normal and bright
    nextreg #41, a
    nextreg #40, 24
    nextreg #41, a
    nextreg #40, 14             ; bright yellow ink: the status amber
    nextreg #41, %11110100      ; (255,182,0)
    ld hl, l2_palette_static
    ld b, L2_STATIC_ENTRIES / 8
    call L2Palette
    nextreg #70, 0              ; 256x192, no palette offset
    nextreg #16, 0
    nextreg #17, 0
    nextreg #1C, 1
    nextreg #18, 0
    nextreg #18, 255
    nextreg #18, 0
    nextreg #18, 191
    xor a
.clear:
    push af
    call L2SetY
    ld l, 0
    ld (hl), l
    ld d, h
    ld e, 1
    ld bc, #1FFF
    ldir
    pop af
    add a, 32
    cp 192
    jr nz, .clear
    ld a, L2_TOP_RULE
    call L2Rule
    ld a, L2_HEADER_RULE
    call L2Rule
    ld a, L2_STATUS_RULE
    call L2Rule
    call L2Unmap
    nextreg #15, %00001000      ; sprites, ULA, Layer 2
    nextreg #69, #80
    ld a, 4                     ; first animation step sets the cycled entries
    jp L2Animate

; HL = palette groups from entry 0 (see next_ui_c.inc), B = groups.
L2Palette:
    nextreg #43, L2_PAL_RW
    nextreg #40, 0
.group:
    ld c, (hl)
    inc hl
    ld e, 8
.entry:
    ld a, (hl)
    inc hl
    nextreg #44, a
    xor a
    rr c
    rla
    nextreg #44, a
    dec e
    jr nz, .entry
    djnz .group
    ret

; Sending (Next -> PC) for the rest of this run: the active band set, the
; chart and the head blink take the send colours.
L2Send:
    ld hl, l2_send_inks
    ld (L2Animate.inks), hl
    ld hl, l2_palette_send
    ld b, L2_SEND_GROUPS
    jr L2Palette

; A = Layer 2 line. Maps its 8K page into slot 3 and returns H = #60 | line.
L2SetY:
    ld h, a
    rlca
    rlca
    rlca
    and 7
l2_base = $ + 1
    add a, 18
    nextreg #53, a
    ld a, h
    and 31
    or #60
    ld h, a
    ret

L2Unmap:
    nextreg #53, L2_MMU3
    ret

; A = list line (0..7). Returns A = its text top line; keeps BC, DE, HL.
L2ListY:
    push bc
    ld b, a
    add a, a
    add a, a
    add a, b
    add a, a
    add a, b
    add a, L2_LIST_Y
    pop bc
    ret

; A = line: a full-width faint rule. The caller unmaps.
L2Rule:
    call L2SetY
    ld l, 0
    ld (hl), L2_FAINT
    ld d, h
    ld e, 1
    ld bc, 255
    ldir
    ret

; Idle panel: no info line or chart, only the status rule.
L2PanelClear:
    ld a, L2_INFO_RULE
    ld e, 0
    ld bc, ((192 - L2_INFO_RULE) << 8) | 0
    call L2ClearRect
    ld a, L2_STATUS_RULE
    call L2Rule
    jp L2Unmap

; HL = line address, B = pixels (0 = 256), C = entry. Keeps entries from #40
; unless l2_fill_mode is patched to 0 (forced).
L2Fill:
    ld a, (hl)
    cp L2_TEXT_MIN
l2_fill_mode = $ + 1
    jr nc, .keep
    ld (hl), c
.keep:
    inc l
    djnz L2Fill
    ret

; A = list line, D = band set: its 10-line band in the set's dark entry.
; The active line's bar then needs a fresh band.
L2PaintBand:
    ld e, a
    ld a, #FF
    ld (bar_line), a
    ld a, e
    call L2ListY
    sub 2
    ld e, a
    ld a, d
    add a, 10
    ld c, a
    ld d, 10
.line:
    ld a, e
    call L2SetY
    ld l, 0
    ld b, l                     ; 256 pixels
    call L2Fill
    inc e
    dec d
    jr nz, .line
    jp L2Unmap

; A = list line, D = band set, B = written end, C = fill end (B <= C <
; L2_BAR_W). Lines 1..8 of the PROGRESS zone: written pixels shade from
; dark to bright across the zone, top line one level lighter and bottom one
; darker, dithered; the received tail to C, the head at C, then the track.
L2Bar:
    push af
    ld a, d
    ld (.band), a
    ld a, b
    ld (.written), a
    ld a, c
    sub b
    ld (.lit), a
    ld a, L2_BAR_W - 1
    sub c
    ld (.track), a
    pop af
    call L2ListY
    dec a
    ld (.top), a
    ld e, 0                     ; bar line 0..7
.line:
    push de
.top = $ + 1
    ld a, 0
    call L2SetY                 ; returns A = H
    and 3
    add a, a
    add a, a
    or low l2_dither
    ld (.drow), a
    ld a, e                     ; C = 16 x (level + 1), +1.5 per pixel; the
    ld c, 32                    ; top line starts a level up, the bottom down
    or a
    jr z, .bevel
    ld c, 16
    cp 7
    jr nz, .bevel
    ld c, 0
.bevel:
    ld d, high l2_dither
    ld l, L2_BAR_X
.written = $ + 1
    ld a, 0
    or a
    jr z, .tail
    ld b, a
.grad:
    ld a, (hl)
    cp L2_TEXT_MIN
    jr nc, .next
    ld a, l
    and 3
.drow = $ + 1
    or 0
    ld e, a
    ld a, (de)
    add a, c
    sub 16
    jr nc, .lo
    xor a
.lo:
    cp 8 << 4
    jr c, .hi
    ld a, 7 << 4
.hi:
    rrca
    rrca
    rrca
    rrca
    and 7
.band = $ + 1
    add a, 0
    ld (hl), a
.next:
    bit 0, l
    jr z, .even
    inc c
.even:
    inc c
    inc l
    djnz .grad
.tail:
    pop de
    push de
.lit = $ + 1
    ld a, 0
    ld c, 8
    call .run
    ld a, 1
    ld c, 9
    call .run
.track = $ + 1
    ld a, 0
    ld c, 11
    call .run
    ld hl, .top
    inc (hl)
    pop de
    inc e
    ld a, e
    cp 8
    jr c, .line
    jp L2Unmap
; A = pixels (0 = none), C = entry within the set.
.run:
    or a
    ret z
    ld b, a
    ld a, c
    add a, d
    ld c, a
    jp L2Fill

; A = screen row: holes over its PROGRESS zone, bar and figure.
L2BarClear:
    sub QUEUE_FIRST_ROW
    call L2ListY
    dec a
    ld e, L2_BAR_X
    ld bc, (8 << 8) | L2_BAR_W
    jp L2ClearRect

; A = top line, E = x, B = lines, C = width. Writes holes (entry 0).
L2ClearRect:
    push af
    push bc
    call L2SetY
    ld l, e
    ld b, c
    xor a
.px:
    ld (hl), a
    inc l
    djnz .px
    pop bc
    pop af
    inc a
    djnz L2ClearRect
    jp L2Unmap

; A = top line, E = x, HL = 8x8 two-bit icon, C = first entry - 1.
; Pixel value 0 writes a hole for the band painted next.
L2Icon:
    push af
    ld a, e
    ld (.x), a
    pop af
    ex de, hl
    ld b, 8
.line:
    push af
    call L2SetY
.x = $ + 1
    ld l, 0
    call .byte
    call .byte
    pop af
    inc a
    djnz .line
    jp L2Unmap
.byte:
    ld a, (de)
    inc de
    push bc
    ld b, 4
.px:
    rlca
    rlca
    push af
    and 3
    jr z, .hole
    add a, c
.hole:
    ld (hl), a
    inc l
    pop af
    djnz .px
    pop bc
    ret

; A = screen row. Returns A = top line of its 8x8 icon cell.
L2IconY:
    sub QUEUE_FIRST_ROW
    call L2ListY
    dec a
    ret

; A = screen row, HL = icon, C = first entry - 1. Replaces the spinner.
L2RowIcon:
    push af
    push bc
    push hl
    call L2ClearMarker
    pop hl
    pop bc
    pop af
    call L2IconY
    ld e, L2_ICON_X
    jr L2Icon

; A = screen row: the pending ring.
L2Pending:
    ld hl, l2_icon_pending
    ld c, L2_ICON_PENDING - 1
    jr L2RowIcon

; A = screen row: holes over the icon cell, spinner included.
L2ClearMarker:
    call L2IconY
    ld e, L2_ICON_X - 1
    ld bc, #0809
    jr L2ClearRect

; A = screen row. The comet ring of the active line; L2Animate turns it.
L2Spinner:
    push af
    call L2ClearMarker
    pop af
    call L2IconY
    ld hl, l2_spin_ring
    ld c, L2_SPIN - 1
    ld b, L2_SPIN_PIXELS
.px:
    bit 3, (hl)
    jr nz, .same
    inc c
.same:
    push bc
    push af
    ld b, a
    ld a, (hl)
    inc hl
    ld e, a
    rrca
    rrca
    rrca
    rrca
    and 7
    add a, b
    push hl
    call L2SetY
    ld a, e
    and 7
    add a, L2_ICON_X
    ld l, a
    ld (hl), c
    pop hl
    pop af
    pop bc
    djnz .px
    jp L2Unmap

; A = palette entry, B = l2_text_colours slot. Keeps C, DE.
L2SetEntry:
    nextreg #43, L2_PAL_RW
    nextreg #40, a
    ld a, b
    add a, a
    ld hl, l2_text_colours
    add hl, a
    ld a, (hl)
    nextreg #44, a
    inc hl
    ld a, (hl)
    nextreg #44, a
    ret

; A = screen row, C = attribute. List rows mirror it in their palette
; entries, as ULA attribute cells would colour the text; other rows return.
L2RowAttr:
    sub QUEUE_FIRST_ROW
    cp QUEUE_VISIBLE_FILES
    ret nc
    ld e, a
    ld a, c
    cp #46
    ld b, L2C_WHITE
    jr z, .crc
    ld b, L2C_FAINT
.crc:
    ld a, L2_CRC
    add a, e
    call L2SetEntry
    jr L2RowText

; A = screen row, C = attribute: index and name/size entries only.
L2RowTextAttr:
    sub QUEUE_FIRST_ROW
    ld e, a
; E = list line, C = attribute.
L2RowText:
    ld a, c
    cp #46
    ld b, L2C_WHITE
    jr z, .idx
    ld b, L2C_DIM
.idx:
    ld a, L2_IDX
    add a, e
    call L2SetEntry
    ld b, L2C_MID
    bit 6, c
    jr z, .main
    ld a, c
    and 7
    ld b, a
.main:
    ld a, L2_MAIN
    add a, e
    jr L2SetEntry

; A = screen row, C = bright attribute: the CRC zone's text colour.
L2RowCrc:
    sub QUEUE_FIRST_ROW
    ld e, a
    ld a, c
    and 7
    ld b, a
    ld a, L2_CRC
    add a, e
    jr L2SetEntry

; E = first ULA cell, C = cells (0 = 32): clears that part of the info line.
L2InfoRect:
    ld a, e
    add a, a
    add a, a
    add a, a
    ld e, a
    ld a, c
    add a, a
    add a, a
    add a, a
    ld c, a
; E = x, C = width (0 = 256).
L2InfoClear:
    ld a, L2_INFO_TOP
    ld b, L2_INFO_LINES
    jp L2ClearRect

; A = screen row. List rows lose text, icons and band: forced black band.
; The info row loses its text between the rules.
L2ClearRow:
    sub QUEUE_FIRST_ROW
    cp QUEUE_VISIBLE_FILES
    jr c, .list
    cp QUEUE_INFO_ROW - QUEUE_FIRST_ROW
    ret nz
    ld e, 0
    ld c, e
    jr L2InfoClear
.list:
    ld hl, leader_line
    cp (hl)
    jr nz, .band
    ld (hl), #FF
.band:
    ld hl, l2_fill_mode
    ld (hl), 0
    ld d, L2_SET_BLACK
    call L2PaintBand
    ld a, 1
    ld (l2_fill_mode), a
    ret

; A = screen row. Holes over the CRC zone's text lines.
L2ClearCrc:
    sub QUEUE_FIRST_ROW
    call L2ListY
    ld e, L2_CRC_X
    ld bc, #0610
    jp L2ClearRect

; A = screen row, C = #44 (OK) or #42 (FAIL): no bar or figure, result
; icon, then its band.
L2ResultMarker:
    push bc
    push af
    call L2BarClear
    pop af
    pop bc
    push af
    ld hl, l2_icon_ok
    ld d, L2_SET_BLACK
    ld a, c
    cp ATTR_MARKER_FAIL
    ld c, L2_ICON_OK - 1
    jr nz, .icon
    ld hl, l2_icon_fail
    ld d, L2_SET_RED
    ld c, L2_ICON_FAIL - 1
.icon:
    pop af
    push af
    push de
    call L2RowIcon
    pop de
    pop af
    sub QUEUE_FIRST_ROW
    jp L2PaintBand

; A = screen row, C = fill end (0..254): the active line's band once, then
; its PROGRESS bar under a cleared field for the payload's percentage.
L2ActiveFill:
    sub QUEUE_FIRST_ROW
    ld hl, bar_line
    cp (hl)
    jr z, .bar
    push af
    push bc
    ld d, L2_SET_ACTIVE
    call L2PaintBand
    pop bc
    pop af
    ld (bar_line), a
.bar:
    push af
    push bc
    call L2ListY
    ld e, L2_PCT_X
    ld bc, #060C                ; "NN%"
    call L2ClearRect
    pop bc
    ld a, c
    sub 15                      ; the last 6% is received, not yet written
    jr nc, .written
    xor a
.written:
    ld d, a
    ld e, L2_BAR_W
    mul d, e
    ld b, d
    ld d, c
    ld e, L2_BAR_W
    mul d, e
    ld c, d
    pop af
    ld d, L2_SET_ACTIVE
    jp L2Bar

; A = character 33..127, L = screen row 4..13 or 17, H = column, C = info
; ink (0 label, 1 value, 2 alert). List text uses the row and zone colour
; entry; character 127 draws the folder icon. Info glyphs replace their cell.
L2Char64:
    ld e, a
    ld a, h
    add a, a
    add a, a
    ld d, a                     ; x
    ld a, l
    sub QUEUE_FIRST_ROW
    jr c, .header
    cp QUEUE_VISIBLE_FILES
    jr nc, .info
    ld c, a
    call L2ListY
    ld b, a                     ; top line
    ld a, e
    cp 127
    jr nz, .text
    ld a, c
    ld (leader_line), a
    ld a, b                     ; a faint dot every other pixel to x 250,
    add a, 3                    ; its name's glyphs take theirs back
    call L2SetY
    ld a, d
    add a, 4
    ld l, a
.dot:
    ld (hl), L2_FAINT
    inc l
    inc l
    ld a, l
    cp 252
    jr c, .dot
    ld e, L2_ICON_X             ; in the icon column at every depth
    ld a, b
    dec a
    ld hl, l2_icon_folder
    ld c, L2_ICON_FOLDER - 1
    jp L2Icon
.text:
    ld a, h
    cp 3
    ld a, L2_IDX
    jr c, .colour
    ld a, h
    cp QUEUE_CRC_COL
    ld a, L2_CRC
    jr nc, .colour
    ld a, L2_MAIN
.colour:
    add a, c
    push af
    ld a, (leader_line)
    cp c
    call z, L2Undot
    pop af
    jr .draw
.info:
    push de
    push bc
    ld a, L2_INFO_Y
    ld e, d
    ld bc, #0604
    call L2ClearRect
    pop bc
    pop de
    ld a, c
    ld hl, l2_info_inks
    add hl, a
    ld a, (hl)
    ld b, L2_INFO_Y
    jr .draw
.header:
    ld b, L2_HEADER_Y
    ld a, L2_DIM
.draw:
    ld (L2Glyph.colour), a
    ld a, e
    ld e, d
    ld d, b
    call L2GlyphPtr

; HL = packed 3x6 glyph, D = top line, E = x. Draws set pixels only.
L2Glyph:
    ld b, 3
.byte:
    ld a, (hl)
    inc hl
    push hl
    push af
    swapnib
    call .line
    pop af
    call .line
    pop hl
    djnz .byte
    jp L2Unmap
.line:
    push bc
    swapnib                     ; the four shifts below consume only the high nibble
    ld c, a
    ld a, d
    call L2SetY
    ld l, e
    ld b, 4
.px:
    sla c
    jr nc, .skip
.colour = $ + 1
    ld (hl), 0
.skip:
    inc l
    djnz .px
    inc d
    pop bc
    ret

; B = top line, D = x of a glyph on the folder line: clears the leader dots
; from x to x + 5, so they resume two pixels after the name. Keeps BC, DE.
L2Undot:
    ld a, b
    add a, 3
    call L2SetY
    ld l, d
.px:
    ld a, (hl)
    cp L2_FAINT
    jr nz, .keep
    ld (hl), 0
.keep:
    inc l
    ld a, l
    sub d
    cp 6
    jr c, .px
    ret

; A = character. Returns HL = its packed glyph; keeps BC, DE.
L2GlyphPtr:
    push de
    ld l, a
    ld h, 0
    ld e, l
    ld d, h
    add hl, hl
    add hl, de
    ld de, font64_packed - 32 * 3
    add hl, de
    pop de
    ret

; HL = l2_tiny indices ending with #FF (returned past it), D = top line,
; E = x, colour in L2Glyph.colour.
L2Tiny:
    ld a, (hl)
    inc hl
    inc a
    ret z
    dec a
    push hl
    push de
    ld l, a
    add a, a
    add a, l
    ld hl, l2_tiny
    add hl, a
    call L2Glyph
    pop de
    pop hl
    ld a, e
    add a, 4
    ld e, a
    jr L2Tiny

; A = baud level (0 115200, 1 230400, 2 2 Mbaud). Info rules, cleared
; chart area, two dotted grid lines, dotted baseline and three scale labels.
; The info line between the rules keeps its text.
L2ChartInit:
    cp 3
    jr c, .level
    ld a, 2
.level:
    ld (chart_fast), a
    xor a
    ld (head_y), a
    ld (chart_h), a
    ld (file_x), a
    dec a
    ld (chart_x), a
    ld a, L2_PANEL_Y
    ld e, 0
    ld bc, ((192 - L2_PANEL_Y) << 8) | 0
    call L2ClearRect
    ld a, L2_INFO_RULE
    call L2Rule
    ld a, L2_PANEL_Y - 1
    call L2Rule
    ld a, L2_STATUS_RULE
    call L2Rule
    ld a, L2_CHART_BASE - 16
    call .grid
    ld a, L2_CHART_BASE - 8
    call .grid
    ld a, L2_CHART_BASE
    call L2SetY
    ld l, L2_CHART_X
.base:
    ld a, l
    and 1
    neg
    add a, L2_BASE_B
    ld (hl), a
    inc l
    ld a, l
    cp L2_CHART_END
    jr c, .base
    ld a, L2_DIM
    ld (L2Glyph.colour), a
    ld a, (chart_fast)
    add a, a
    add a, a
    add a, a
    ld hl, l2_scales
    add hl, a
    ld de, ((L2_CHART_BASE - 18) << 8) | L2_LABEL_X
    call L2Tiny
    ld de, ((L2_CHART_BASE - 10) << 8) | L2_LABEL_X
    call L2Tiny
    ld hl, l2_scale_zero
    ld de, ((L2_CHART_BASE - 2) << 8) | L2_LABEL_X
    call L2Tiny
    jp L2Unmap
.grid:
    call L2SetY
    ld l, L2_CHART_X
.dot:
    ld (hl), L2_GRID
    ld a, l
    add a, 3
    ld l, a
    cp L2_CHART_END
    jr c, .dot
    ret

; A = global progress 0..255, C = KB/s (255 = unknown, keeps the height).
; Adds columns up to its x; the head marks the last column until the chart
; is full.
L2ChartTo:
    ld d, a
    ld e, L2_CHART_END - L2_CHART_X
    mul d, e
    ld a, d                     ; new last column
    ASSERT L2_CHART_X == 0
    ld hl, chart_x
    ld b, (hl)
    inc b                       ; #FF + 1: column 0 is the first
    cp b
    ret c
    push af
    push bc
    call L2HeadErase
    pop bc
    pop af
    ld hl, chart_x
    ld b, (hl)
    ld (hl), a
    sub b
    push af                     ; columns
    inc b
    push bc                     ; B = first x
    ld a, c
    cp 255
    jr z, .height_ready
    ld d, a
    ld e, 13
    mul d, e                    ; 26 lines = 16, 32 or 128 KB/s; drawn up to 21
    ld a, (chart_fast)
    add a, 3
    cp 5                        ; 2 Mbaud skips 64: ~63 KB/s filled the chart
    ccf
    adc a, 0
    ld b, a
.scale:
    srl d
    rr e
    djnz .scale
    ld a, d
    or a
    jr nz, .cap
    ld a, e
    cp L2_CHART_HMAX + 1
    jr c, .height
.cap:
    ld a, L2_CHART_HMAX
.height:
    ld (chart_h), a
    ld hl, chart_steps
    add hl, a
    ld a, (hl)
    ld (L2Column.k), a
.height_ready:
    pop de                      ; D = first x
    ld e, d
    pop bc                      ; B = columns
.column:
    push bc
    call L2Column
    inc e
    pop bc
    djnz .column
    ld a, (chart_x)
    dec a
    cp L2_CHART_END - 2         ; no head on column 0 (its halo would wrap)
    jp nc, L2Unmap              ; or on the last, reached only at progress 255

; The head over the last column: white tip two lines above it, pale column
; and a blinking halo beside the tip. Saves the four pixels above the column.
L2HeadDraw:
    ld a, (chart_x)
    ld e, a
    ld a, (chart_h)
    neg
    add a, L2_CHART_BASE - 2
    ld d, a
    ld (head_x), de             ; and head_y
    call L2SetY
    ld l, e
    dec l
    ld de, head_save
    ld c, L2_HALO
    call .swap
    ld c, L2_WHITE
    call .swap
    ld c, L2_HALO
    call .swap
    ld a, (head_y)
    inc a
    push af
    call L2SetY
    ld a, (head_x)
    ld l, a
    ld c, L2_HEAD
    call .swap
    pop af
.line:                          ; the column itself: L2Column restores it
    inc a
    push af
    call L2SetY
    ld a, (head_x)
    ld l, a
    ld (hl), c
    pop af
    cp L2_CHART_BASE
    jr c, .line
    jp L2Unmap
; Saves (HL) at DE, writes C, next x.
.swap:
    ld a, (hl)
    ld (de), a
    inc de
    ld (hl), c
    inc l
    ret

; Puts back what the head covered: saved pixels and its chart column.
L2HeadErase:
    ld hl, head_y
    ld a, (hl)
    or a
    ret z
    ld (hl), 0
    push af
    call L2SetY
    ld a, (head_x)
    ld l, a
    dec l
    ld de, head_save
    ld b, 3
.row:
    ld a, (de)
    ld (hl), a
    inc de
    inc l
    djnz .row
    pop af
    inc a
    call L2SetY
    ld a, (head_x)
    ld l, a
    ld e, a
    ld a, (head_save + 3)
    ld (hl), a
    call L2Column
    jp L2Unmap

; E = x. A column of chart_h lines: line entry on top, gradient below.
L2Column:
    ld a, (chart_h)
    neg
    add a, L2_CHART_BASE
    ld d, a
    ld b, 0
    call L2SetY
    ld l, e
.px:
    ld a, b
    or a
    ld a, L2_CHART_LINE
    jr z, .put
    push de
    ld d, b
.k = $ + 1
    ld e, 0
    mul d, e                    ; level = DE >> 6, fraction = DE >> 2 & 15
    ld a, e
    rrca
    rrca
    and #0F
    ld c, a
    ld a, e
    rlca
    rlca
    and 3
    ld e, a
    ld a, d
    add a, a
    add a, a
    add a, e
    push af                     ; level
    ld a, h                     ; ordered dither towards the next level
    and 3
    add a, a
    add a, a
    ld e, a
    ld a, l
    and 3
    add a, e
    ld de, l2_dither
    add de, a
    ld a, (de)
    add a, c
    cp 16
    ccf
    pop de                      ; D = level
    ld a, d
    adc a, 0
    cp 8
    jr c, .grad
    ld a, 7
.grad:
    add a, L2_CHART_GRAD
    pop de
.put:
    ld (hl), a
    inc b
    ld a, d
    add a, b
    cp L2_CHART_BASE + 1
    ret nc
    inc h
    bit 7, h                    ; #8000 crosses the end of the mapped 8 KiB page
    jr z, .px
    call L2SetY
    jr .px

; A = cap entry, C = line entry. A tick at the chart's last column.
L2ChartMark:
    push af
    push bc
    call L2HeadErase
    pop bc
    pop af
    ld (.cap), a
    ld a, (chart_x)
    inc a                       ; #FF (no column yet) -> 0
    cp 2
    jr nc, .x
    ld a, 2                     ; x 1 at least: the cap needs x - 1
.x:
    dec a
    ld e, a
    ld a, (chart_h)
    neg
    add a, L2_CHART_BASE - 4
    push af
    call L2SetY
    ld l, e
    dec l
.cap = $ + 1
    ld a, 0
    ld (hl), a
    inc l
    ld (hl), a
    inc l
    ld (hl), a
    pop af
.line:
    inc a
    push af
    call L2SetY
    ld l, e
    ld (hl), c
    pop af
    cp L2_CHART_BASE
    jr c, .line
    jp L2Unmap

; A failed file: red tick on the chart.
L2ChartFail:
    ld a, L2_FAIL_CAP
    ld c, L2_FAIL_MARK
    jr L2ChartMark

; The current file starts at the next chart column.
L2FileStart:
    ld a, (chart_x)
    inc a
    ld (file_x), a
    ret

; A = screen row. Sent in full, receipt lost: full amber bar, "?" icon and pale
; text; the file's chart columns turn amber up to a pale tick.
L2Uncertain:
    push af
    sub QUEUE_FIRST_ROW
    ld e, a
    ld b, L2C_PALE
    ld a, L2_IDX
    add a, e
    call L2SetEntry
    ld a, L2_CRC
    add a, e
    call L2SetEntry
    ld b, L2C_WHITE
    ld a, L2_MAIN
    add a, e
    call L2SetEntry
    pop af
    push af
    call L2ClearCrc
    pop af
    push af
    call L2BarClear
    pop af
    push af
    ld hl, l2_icon_uncertain
    ld c, L2_ICON_UNCERTAIN - 1
    call L2RowIcon
    pop af
    sub QUEUE_FIRST_ROW
    push af
    ld d, L2_SET_BLACK
    call L2PaintBand
    pop af
    ld bc, ((L2_BAR_W - 1) << 8) | (L2_BAR_W - 1)
    ld d, L2_SET_AMBER
    call L2Bar
    call L2HeadErase
    ld a, (chart_x)
    inc a
    jr z, .mark                 ; no column yet
    ld a, (file_x)
    ld e, a
.column:
    ld d, L2_CHART_BASE - L2_CHART_HMAX
.px:
    ld a, d
    call L2SetY
    ld l, e
    ld a, (hl)
    sub L2_CHART_LINE
    cp 9
    jr nc, .next
    add a, L2_CHART_LINE + L2_CHART_AMBER
    ld (hl), a
.next:
    inc d
    ld a, d
    cp L2_CHART_BASE + 1
    jr c, .px
    ld a, (chart_x)
    cp e
    inc e
    jr nc, .column
.mark:
    ld a, L2_PALE_MARK
    ld c, a
    call L2ChartMark
    ld a, (chart_x)
    inc a
    cp L2_CHART_END - 11
    jr c, .right
    sub 12                      ; chart_x - 11 keeps '?' clear of the scale
    jr .icon
.right:
    add a, 3                    ; chart_x + 4 (and 3 when chart_x == #FF)
.icon:
    ld e, a
    ld a, L2_CHART_BASE - 11
    ld hl, l2_icon_uncertain
    ld c, L2_ICON_UNCERTAIN - 1
    jp L2Icon

; A = frame tick. About 12 steps a second: the bar head blinks and the
; spinner comet turns.
L2Animate:
    ld hl, anim_tick
    ld b, a
    sub (hl)
    cp 4
    ret c
    ld (hl), b
    inc hl                      ; anim_phase
    inc (hl)
    ld c, (hl)
    nextreg #43, L2_PAL_RW
    ld a, c
    and 4
    rrca                        ; phase 0 or 2: bar head tip, then chart halo
.inks = $ + 1
    ld hl, l2_receive_inks      ; L2Send: l2_send_inks
    add hl, a
    nextreg #40, L2_SET_ACTIVE + 9
    ld a, (hl)
    nextreg #44, a
    nextreg #44, 1
    inc hl
    nextreg #40, L2_HALO
    ld a, (hl)
    nextreg #44, a
    nextreg #44, 1
    nextreg #40, L2_SPIN
    ld b, 16
.spin:
    ld a, c
    sub b
    and #0E                     ; two ring pixels per ramp colour
    ld hl, l2_spin_ramp
    add hl, a
    ld a, (hl)
    nextreg #44, a
    inc hl
    ld a, (hl)
    nextreg #44, a
    djnz .spin
    ret

bar_line: db #FF               ; list line whose active band is painted
anim_tick: db 0
anim_phase: db 0
chart_x: db #FF                 ; last column drawn; #FF none
chart_h: db 0
chart_fast: db 0
file_x: db L2_CHART_X
leader_line: db #FF             ; list line of the last folder drawn
head_x: db 0
head_y: db 0                    ; tip line; 0 = no head drawn
head_save: ds 4                 ; tip row x-1..x+1, then x one line lower
l2_info_inks: db L2_DIM, L2_WHITE, L2_RED
chart_steps:                    ; min(255, 448 / height), with 255 for height 0
    db 255, 255
    DUP L2_CHART_HMAX - 1
        db 448 / ($ - chart_steps)
    EDUP
    ALIGN 16                    ; L2Bar indexes rows by the low byte
l2_dither:                      ; 15 - Bayer 4x4
    db 15, 7, 13, 5, 3, 11, 1, 9, 12, 4, 14, 6, 0, 8, 2, 10
; 3x5 scale glyphs as font64 rows: space, 0, 1, 2, 4, 5, 8, K.
l2_tiny:
    db #00, #00, #00, #4A, #AA, #40, #4C, #44, #E0, #C2, #48, #E0
    db #AA, #E2, #20, #E8, #C2, #C0, #4A, #4A, #40, #AA, #CA, #A0
l2_scales:                      ; top and middle labels per baud level
    db 2, 1, 7, #FF, 0, 5, 7, #FF   ; 10K,  5K
    db 3, 1, 7, #FF, 2, 1, 7, #FF   ; 20K, 10K
    db 6, 1, 7, #FF, 4, 1, 7, #FF   ; 80K, 40K
l2_scale_zero: db 0, 0, 1, #FF     ; "  0" on the baseline
    include "next_ui_c.inc"
    include "send_selection.inc"
drv_end:
    ASSERT drv_end <= L2_DRV_ADDR + #2000, "Driver exceeds its page!"
    savebin "next_l2drv.bin", drv_start, drv_end - drv_start
