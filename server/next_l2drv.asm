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

; Payload layout this driver version draws (ABI version 12).
QUEUE_FIRST_ROW = 6
QUEUE_VISIBLE_FILES = 8
QUEUE_INFO_ROW = 17
QUEUE_MINIBAR_COL = 32             ; PROGRESS column
QUEUE_PCT_COL = 40                 ; "NN%" centred there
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
L2_CHART_HMAX = 16              ; the top grid line, the scale's KB/s
L2_CHART_STEP = 12              ; >= 240 ms at 50 Hz (200 ms at 60 Hz), as Classic
L2_SPEED_MAX  = 199             ; matches Next display ceiling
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
L2_SHADE_ALT = #36              ; every other pixel of the active row's shade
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
    jp L2ChartSample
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
    jp DiskOpen
    jp DiskWrite
    jp DiskEnd
    jp DriveSelect
    jp L2FormatSize
    jp L2CompletionStats
    jp L2TransferStats
    jp L2CalcEta
    jp L2ConvertSeconds32
    jp L2UsedDiskQuarters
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
    ld (fail_bar_line), a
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
    ld a, c
    cp L2_SET_ACTIVE + 10
    jr nz, .next
    ld a, e                     ; a checkerboard: the palette has no blue
    and 1                       ; between its two darkest
    ld l, a
    ld b, 128
.alt:
    ld a, (hl)
    cp c
    jr nz, .keep
    ld (hl), L2_SHADE_ALT
.keep:
    inc l
    inc l
    djnz .alt
.next:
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
    swapnib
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
    swapnib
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
    push af
    push de
    call L2PaintBand
    pop de
    pop af
    ld c, a
    ld a, d
    cp L2_SET_RED
    ret nz
    ld a, c
    ld (fail_bar_line), a
    ret

; A = screen row, C = fill end (0..254): the active line's band once, then
; its PROGRESS bar around the percentage, which stays on screen until it
; changes: clearing it for every bar would make it flicker.
; Immediately after L2ResultMarker(FAIL) on the same row, keep the red error
; band and draw the restored bar in L2_SET_RED instead of repainting blue.
L2ActiveFill:
    sub QUEUE_FIRST_ROW
    ld d, L2_SET_ACTIVE
    ld hl, fail_bar_line
    cp (hl)
    jr nz, .active
    ld (hl), #FF
    ld (bar_line), a
    ld d, L2_SET_RED
    jr .reset_pct
.active:
    ld hl, bar_line
    cp (hl)
    jr z, .bar
    push af
    push bc
    push de
    call L2PaintBand
    pop de
    pop bc
    pop af
    ld (bar_line), a
.reset_pct:
    push af
    ld a, #FF
    ld (bar_percent), a
    pop af
.bar:
    push de
    push af
    push bc
    ld d, c
    ld e, 100
    mul d, e
    ld a, d                     ; percent, 0..99
    ld hl, bar_percent
    cp (hl)
    call nz, L2Percent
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
    pop de
    ld hl, bar_line
    ld e, a
    ld a, d
    cp L2_SET_RED
    ld a, e
    jr nz, .draw
    ld (hl), #FF                ; do not leave a failed row marked as active blue
.draw:
    jp L2Bar

; A = percent, HL = bar_percent: replaces the active line's figure. Only its old
; ink becomes holes, which the bar drawn next fills.
L2Percent:
    ld (hl), a
    push af
    ld a, (bar_line)
    add a, L2_MAIN
    ld (L2Glyph.colour), a
    sub L2_MAIN
    call L2ListY
    ld d, a
    ld e, L2_PCT_X
    push de
    ld b, 6
.line:
    ld a, d
    call L2SetY
    ld l, e
    ld c, 12
.px:
    ld a, (hl)
    cp L2_TEXT_MIN
    jr c, .keep
    ld (hl), 0
.keep:
    inc l
    dec c
    jr nz, .px
    inc d
    djnz .line
    pop de
    pop af
    ld c, '0' - 1
.tens:
    inc c
    sub 10
    jr nc, .tens
    add a, '0' + 10
    ld b, a
    ld a, c
    cp '0'
    jr nz, .two
    ld a, ' '
.two:
    call .char
    ld a, b
    call .char
    ld a, '%'
.char:
    push bc
    push de
    call L2GlyphPtr
    call L2Glyph
    pop de
    ld a, e
    add a, 4
    ld e, a
    pop bc
    ret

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

; Info rules and an empty chart; its first speed sets the scale. The info
; line between the rules keeps its text.
L2ChartInit:
    xor a
    ld (head_y), a
    ld (chart_h), a
    ld (file_x), a
    ld (chart_top), a
    ld (chart_rate), a
    ld hl, chart_rates          ; chart_rates, chart_marks, chart_win_bytes, chart_win_ticks
    ld de, chart_rates + 1
    ld bc, 2 * L2_CHART_END + 8 - 1
    ld (hl), a
    ldir
    dec a
    ld (chart_x), a
    ld a, #05                   ; Peripheral 1: bit 2 selects 50/60 Hz
    call ReadReg
    and #04
    ld a, 50
    jr z, .hz_ok
    ld a, 60
.hz_ok:
    ld (chart_hz), a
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
; Two dotted grid lines, a dotted baseline and the labels of the scale.
L2ChartGrid:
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
    ld a, (chart_top)
    or a
    jr z, .zero                 ; no speed yet
    ld d, a
    ld e, 5
    mul d, e
    ld a, e
    push af
    add a, a
    ld de, ((L2_CHART_BASE - 18) << 8) | L2_LABEL_X
    call L2ScaleLabel
    pop af
    ld de, ((L2_CHART_BASE - 10) << 8) | L2_LABEL_X
    call L2ScaleLabel
.zero:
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

; A = KB/s 1..200, D = top line, E = x: "5K", "70K" or "120", flush right.
L2ScaleLabel:
    ld hl, l2_label
    ld bc, #FF                  ; B = 0 hundreds, C = tens
.tens:
    inc c
    sub 10
    jr nc, .tens
    add a, 10 + 1               ; the glyph of digit n is n + 1
    push af
    ld a, c
.hundreds:
    cp 10
    jr c, .split
    sub 10
    inc b
    jr .hundreds
.split:
    inc b
    dec b
    jr nz, .three
    or a
    jr z, .blank
    inc a
.blank:
    ld (hl), a
    inc hl
    pop af
    ld (hl), a
    inc hl
    ld (hl), L2_TINY_K
    jr .draw
.three:
    inc b
    ld (hl), b
    inc hl
    inc a
    ld (hl), a
    inc hl
    pop af
    ld (hl), a
.draw:
    ld hl, l2_label
    jp L2Tiny

; A = KB/s, at most 10 x chart_top. Sets chart_h and the column's gradient.
L2RateHeight:
    or a
    jr z, .set
    ld d, a
    ld e, 16
    mul d, e
    ex de, hl
    ld a, (chart_top)
    ld d, a
    ld e, 5
    mul d, e
    add hl, de                  ; round to nearest
    ex de, hl
    add hl, hl
    ex de, hl                   ; DE = KB/s at the top, carry clear
    ld a, -1
.divide:
    inc a
    sbc hl, de
    jr nc, .divide
.set:
    ld (chart_h), a
    ld hl, chart_steps
    add hl, a
    ld a, (hl)
    ld (L2Column.k), a
    ret

; The scale grew: every column and failure tick again on the new one.
L2ChartRedraw:
    ld a, L2_PANEL_Y
    ld e, 0
    ld bc, ((L2_STATUS_RULE - L2_PANEL_Y) << 8) | 0
    call L2ClearRect
    call L2ChartGrid
    ld a, L2_FAIL_CAP
    ld (L2ChartMark.cap), a
    ld e, 0
.column:
    push de
    ld hl, chart_rates
    ld a, e
    add hl, a
    ld a, (hl)
    call L2RateHeight
    pop de
    ld a, (chart_x)
    cp e
    call nc, L2Column
    ld hl, chart_marks
    ld a, e
    add hl, a
    ld a, (hl)
    or a
    ld c, L2_FAIL_MARK
    call nz, L2ChartMark.at
    inc e
    ld a, e
    cp L2_CHART_END
    jr c, .column
    ld a, (chart_rate)
    jr L2RateHeight

; A = global progress 0..255, C = manifest flag, HL = &Wifi.session_bytes_lo.
; Samples active elapsed speed across >= L2_CHART_STEP ticks (even across many
; tiny files) using the same clock as TIME and AVG, then advances L2ChartTo.
L2ChartSample:
    ld (sample_prog), a
    ld a, c
    ld (sample_manifest), a
    ld (sample_sess), hl
    ld hl, L2_FILE_SIZE
    ld de, sample_bytes
    call Copy32
    ld hl, sample_bytes
    ld de, L2_XFER_REM
    call Sub32Clamp
    ld a, (sample_manifest)
    or a
    jr z, .sample_clock
    ld hl, sample_bytes
    ld de, (sample_sess)
    call Add32
.sample_clock:
    ld de, (L2_IM2_TICKS + 2)
    ld hl, (L2_IM2_TICKS)
    ld bc, (L2_IM2_TICKS + 2)
    ld a, d
    cp b
    jr nz, .sample_clock
    ld a, e
    cp c
    jr nz, .sample_clock
    ld (sample_ticks), hl
    ld (sample_ticks + 2), de
    ld hl, sample_ticks
    ld de, L2_XFER_START
    call Sub32
    ld a, (sample_manifest)
    or a
    jr z, .sample_deltas
    ld hl, (sample_sess)
    ld bc, 8
    add hl, bc                  ; &session_elapsed_ticks
    ld c, (hl)
    ld de, -4
    add hl, de                  ; &session_elapsed_sec
    ld de, tmp32
    call Mul32Hz
    ld hl, sample_ticks
    ld de, tmp32
    call Add32
.sample_deltas:
    ld hl, sample_bytes
    ld de, delta_bytes
    call Copy32
    ld hl, delta_bytes
    ld de, chart_win_bytes
    call Sub32Clamp
    ld hl, sample_ticks
    ld de, delta_ticks
    call Copy32
    ld hl, delta_ticks
    ld de, chart_win_ticks
    call Sub32Clamp
    ld hl, delta_ticks + 1
    ld a, (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    jr nz, .compute_rate
    ld a, (delta_ticks)
    cp L2_CHART_STEP
    jr nc, .compute_rate
    ld a, (sample_prog)
    inc a
    ret nz
    ld a, (chart_x)
    inc a
    jr z, .short_op
    ld a, 255
    ld c, a
    jp L2ChartTo
.short_op:
    ld a, (delta_ticks)
    or a
    jr nz, .compute_rate
    inc a
    ld (delta_ticks), a
.compute_rate:
.shift_check:
    ld a, (delta_bytes + 3)
    ld b, a
    ld a, (delta_bytes + 2)
    and #FE
    or b
    jr nz, .shift_both
    ld a, (delta_ticks + 3)
    ld b, a
    ld a, (delta_ticks + 2)
    and #E0
    or b
    jr z, .shift_done
.shift_both:
    ld hl, delta_bytes + 3
    call .shr32
    ld hl, delta_ticks + 3
    call .shr32
    jr .shift_check
.shr32:
    ld b, 4
    or a
.shr_loop:
    rr (hl)
    dec hl
    djnz .shr_loop
    ret
.shift_done:
    ld hl, delta_ticks
    ld a, (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    jr nz, .ticks_nz
    inc a
    ld (delta_ticks), a
.ticks_nz:
    ld hl, delta_bytes
    ld de, rate_num
    ld c, 0
    call Mul32Hz
    xor a
    ld (half_den), a
    ld hl, (delta_ticks)
    ld (half_den + 1), hl
    ld a, (delta_ticks + 2)
    ld (half_den + 3), a
    ld hl, half_den
    call .shl32
    ld hl, half_den
    ld de, rate_den
    call Copy32
    ld hl, rate_den
    call .shl32
    ld hl, rate_num
    ld de, tmp32
    call Copy32
    ld hl, tmp32
    ld de, rate_den
    call Sub32
    ld a, 0
    jr c, .have_rate
    ld hl, rate_num
    ld de, half_den
    call Add32
    ld e, 0
.div_loop:
    push de
    ld hl, rate_num
    ld de, rate_den
    call Sub32
    pop de
    jr c, .div_done
    inc e
    ld a, e
    cp L2_SPEED_MAX
    jr c, .div_loop
.div_done:
    ld a, e
.have_rate:
    ld c, a
    ld a, (chart_x)
    inc a
    ld a, c
    jr z, .commit_sample
    ld hl, chart_rate
    add a, (hl)
    rra
.commit_sample:
    push af
    ld hl, sample_bytes
    ld de, chart_win_bytes
    call Copy32
    ld hl, sample_ticks
    ld de, chart_win_ticks
    call Copy32
    pop bc
    ld c, b
    ld a, (sample_prog)
    jp L2ChartTo
.shl32:
    ld b, 4
    or a
.shl_loop:
    rl (hl)
    inc hl
    djnz .shl_loop
    ret

Copy32:
    ld bc, 4
    ldir
    ret

Add32:
    ld b, 4
    or a
.loop:
    ld a, (de)
    adc a, (hl)
    ld (hl), a
    inc de
    inc hl
    djnz .loop
    ret

Sub32:
    ld b, 4
    or a
.loop:
    ld a, (de)
    ld c, a
    ld a, (hl)
    sbc a, c
    ld (hl), a
    inc de
    inc hl
    djnz .loop
    ret

Sub32Clamp:
    call Sub32
    ret nc
    ld b, 4
    xor a
.zero:
    dec hl
    ld (hl), a
    djnz .zero
    ret

Mul32Hz:
    ld a, (chart_hz)
    ld b, 4
.byte:
    push af
    push de
    ld e, a
    ld d, (hl)
    inc hl
    ex (sp), hl
    push hl
    mul d, e
    ld l, c
    ld h, 0
    add hl, de
    ld c, h
    ld a, l
    pop de
    ld (de), a
    inc de
    pop hl
    pop af
    djnz .byte
    ret

; A = global progress 0..255, C = KB/s (255 = unknown, keeps the height).
; The top of the scale is the next multiple of 10 KB/s above every column.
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
    inc a
    jr z, .store                ; unknown: as the last columns
    ld a, c
    ld (chart_rate), a
.store:
    ld a, (chart_rate)
    ld c, a
    pop de                      ; D = first x
    ld e, d
    pop af
    ld b, a                     ; columns
    ld hl, chart_rates
    ld a, e
    add hl, a
    push bc
.rate:
    ld (hl), c
    inc hl
    djnz .rate
    ld a, c
    add a, 9
.top:
    inc b
    sub 10
    jr nc, .top
    dec b                       ; B = KB/s / 10, rounded up
    ld hl, chart_top
    ld a, (hl)
    cp b
    jr nc, .same_scale
    ld (hl), b
    pop bc
    call L2ChartRedraw
    jr .head
.same_scale:
    ld a, c
    push de
    call L2RateHeight
    pop de
    pop bc
.column:
    push bc
    call L2Column
    inc e
    pop bc
    djnz .column
.head:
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

; E = x. A column of chart_h lines: line entry on top, gradient below,
; with a black middle scale dot at (x % 3 == 0, y == L2_CHART_BASE - 8) inside the fill.
L2Column:
    ld a, e
.mod3:
    sub 3
    jr nc, .mod3
    add a, 3
    ld a, 0
    jr nz, .no_mid
    ld a, L2_CHART_BASE - 8
.no_mid:
    ld (.mid_y), a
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
    ld a, d
    add a, b
.mid_y = $ + 1
    cp 0
    ld a, 0                     ; black middle scale dot inside the fill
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
.at:                            ; E = x, C = line entry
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
    call L2ChartMark
    ld hl, chart_marks          ; for a redraw
    ld a, e
    add hl, a
    ld (hl), 1
    ret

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
fail_bar_line: db #FF          ; list line painted red, pending one fail-bar restore
bar_percent: db #FF            ; the figure shown on it
anim_tick: db 0
anim_phase: db 0
chart_x: db #FF                 ; last column drawn; #FF none
chart_h: db 0
chart_top: db 0                 ; tens of KB/s at the top; 0 before the first speed
chart_rate: db 0                ; KB/s of the last columns
chart_hz: db 50                 ; 50 or 60 Hz sampled at L2ChartInit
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
; 3x5 scale glyphs as font64 rows: space, 0 to 9, K.
L2_TINY_K = 11
l2_tiny:
    db #00, #00, #00, #4A, #AA, #40, #4C, #44, #E0, #C2, #48, #E0
    db #C2, #42, #C0, #AA, #E2, #20, #E8, #C2, #C0, #68, #CA, #40
    db #E2, #44, #40, #4A, #4A, #40, #4A, #62, #C0, #AA, #CA, #A0
l2_label: db 0, 0, 0, #FF
l2_scale_zero: db 0, 0, 1, #FF     ; "  0" on the baseline
    include "next_ui_c.inc"
    include "send_selection.inc"
    include "next_direct.inc"
    include "next_drives.inc"

; -----------------------------------------------------------------------------
; L2FormatSize — Next-only Sender.format_size in the Layer 2 driver page.
; A = 0: DEHL = bytes, BC = ASCIIZ dest (outside #4000-#5FFF) -> DE = NUL.
; A = 1: C = file_size+2 -> round saved whole MiB (bit 3 of C) + "M" at saved dest.
; -----------------------------------------------------------------------------
L2FormatSize:
    or a
    jr z, .full
    ld hl, (l2_size_whole)
    bit 3, c
    jr z, .rounded_whole
    inc hl
.rounded_whole:
    ld a, 'M'
    jr .integer
.full:
    ld (l2_size_dest), bc
    ld a, d
    or a
    jr nz, .mega
    ld a, e
    cp 16
    jr nc, .mega
    or a
    jr nz, .kilo
    ld a, h
    cp 4
    jr nc, .kilo
    ld a, 'B'
    jr .integer
.kilo:
    ld bc, 1023
    add hl, bc
    jr nc, .shift
    inc de
.shift:
    ld b, 10
.shr:
    srl d
    rr e
    rr h
    rr l
    djnz .shr
    ld a, 'K'
.integer:
    push af
    ld de, (l2_size_dest)
    call .append_number
    pop af
    jr .suffix
.mega:
    ld a, e
    and 15
    ld c, a
    ld b, 4
.whole:
    srl d
    rr e
    djnz .whole
    ld (l2_size_whole), de
    ld e, c
    ld d, 0
    ; Fraction is at most 20 bits; fraction*10 + 0.5 MiB fits 24 bits.
    add hl, hl : rl e : rl d
    push de
    push hl
    add hl, hl : rl e : rl d
    add hl, hl : rl e : rl d
    pop bc
    add hl, bc
    ex de, hl
    pop bc
    adc hl, bc
    ex de, hl
    ; Match ties-to-even at exact .25/.75 MiB boundaries.
    ld a, h
    or l
    jr nz, .round
    ld a, e
    and 31
    cp 8
    ld a, e
    jr z, .rounded
.round:
    ld a, e
    add a, 8
.rounded:
    swapnib
    and 15
    ld hl, (l2_size_whole)
    cp 10
    jr c, .fraction
    inc hl
    xor a
.fraction:
    push af
    ld de, (l2_size_dest)
    call .append_number
    ld a, '.'
    ld (de), a
    inc de
    pop af
    add a, '0'
    ld (de), a
    inc de
    ld a, 'M'
.suffix:
    ld (de), a
    inc de
    xor a
    ld (de), a
    ret

.append_number:
    xor a
    ld (l2_num_started), a
    ld bc, -1000
    call .digit
    ld bc, -100
    call .digit
    ld c, -10
    call .digit
    ld a, l
    add a, '0'
    ld (de), a
    inc de
    xor a
    ld (de), a
    ret
.digit:
    ld a, '0' - 1
.subtract:
    inc a
    add hl, bc
    jr c, .subtract
    sbc hl, bc
    ld (de), a
    cp '0'
    jr nz, .keep
    ld a, (l2_num_started)
    or a
    ret z
.keep:
    ld (l2_num_started), a
    inc de
    ret

; -----------------------------------------------------------------------------
; Shared 16-bit unsigned divider: HL / BC -> HL quotient, DE remainder. BC != 0.
; -----------------------------------------------------------------------------
L2Div16:
    ld de, 0
    ld a, 16
.loop:
    add hl, hl
    ex de, hl
    adc hl, hl
    sbc hl, bc
    jr nc, .ok
    add hl, bc
    ex de, hl
    jr .next
.ok:
    ex de, hl
    inc l
.next:
    dec a
    jr nz, .loop
    ret

; -----------------------------------------------------------------------------
; L2CompletionStats — Next QueuePrepareCompletionStats.
; In: HL = &Wifi.session_bytes_lo (bytes:4, sec:4, ticks:1), B = Hz, C = unconf.
; Out: HL = completion_avg_kbs (0, #FF00 unknown, #FFFF <1, or 1..L2_SPEED_MAX).
; -----------------------------------------------------------------------------
L2CompletionStats:
    ld a, b
    ld (l2_hz), a
    ld a, c
    ld (l2_unconf), a
    ld de, l2_done_lo
    ld bc, 4
    ldir                        ; HL now points to session_elapsed_sec
    ld a, (l2_done_lo)
    ld de, (l2_done_lo + 1)
    or d
    or e
    ld d, a
    ld a, (l2_done_hi + 1)
    or d
    jp z, .rate_zero

    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    push de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld a, (hl)                  ; session_elapsed_ticks
    ld (l2_ticks), a
    pop hl                      ; DEHL = session_elapsed_sec
    or h : or l : or d : or e
    jr z, .rate_unknown

    ld b, 10
.scale_sec:
    add hl, hl
    rl e
    rl d
    jr c, .rate_min
    djnz .scale_sec
    ld (l2_tot_lo), hl
    ld (l2_tot_hi), de

    ld a, (l2_ticks)
    or a
    jr z, .den_ready
    add a, a
    add a, a
    ld h, a
    ld l, 0                     ; (ticks & 63) * 1024
    ld a, (l2_hz)
    or a
    jr z, .rate_unknown
    ld c, a
    ld b, 0
    ld d, b
    ld e, a
    dec de
    add hl, de                  ; ceil(ticks * 1024 / tick_hz)
    call L2Div16
    ld bc, (l2_tot_lo)
    add hl, bc
    ld (l2_tot_lo), hl
    ld hl, (l2_tot_hi)
    jr nc, .hi_ready
    inc hl
.hi_ready:
    ld (l2_tot_hi), hl
.den_ready:
    ld bc, 0
.rate_loop:
    ld hl, (l2_done_lo)
    ld de, (l2_tot_lo)
    or a
    sbc hl, de
    push hl
    ld hl, (l2_done_hi)
    ld de, (l2_tot_hi)
    sbc hl, de
    pop de
    jr c, .rate_done
    ld (l2_done_hi), hl
    ld (l2_done_lo), de
    inc bc
    ld a, c
    cp L2_SPEED_MAX
    jr c, .rate_loop
    ld hl, L2_SPEED_MAX
    ret
.rate_done:
    ld a, b
    or c
    jr z, .rate_min
    ld h, b
    ld l, c
    ret
.rate_min:
    ld hl, #FFFF
    ret
.rate_zero:
    ld hl, 0
    ld a, (l2_unconf)
    or a
    ret z
.rate_unknown:
    ld hl, #FF00
    ret

; -----------------------------------------------------------------------------
; L2TransferStats — Next UpdateTransferInfoAtTicks computation.
; In: (L2_ETA_PRODUCT) = nonzero 32-bit ticks, B = Hz, C = manifest_loaded,
;     HL = &Wifi.session_bytes_lo, DE = &UI.xfer_speed_kbs (4 bytes).
; Out: Z=1 if done==0 (skip paint); Z=0 if speed and HH:MM:SS written at (DE).
; -----------------------------------------------------------------------------
L2TransferStats:
    ld (l2_sess_ptr), hl
    ld (l2_dest_ptr), de
    ld a, b
    ld (l2_hz), a
    ld a, c
    ld (l2_man), a

    ld hl, (L2_FILE_SIZE)
    ld de, (L2_XFER_REM)
    or a
    sbc hl, de
    ld (l2_done_lo), hl
    ex de, hl                   ; DE = done_lo; CF preserved
    ld hl, (L2_FILE_SIZE + 2)
    ld bc, (L2_XFER_REM + 2)
    sbc hl, bc
    ld (l2_done_hi), hl
    ld a, d
    or e
    or h
    or l
    ret z                       ; done == 0 -> Z=1

    ld b, 25
    ld a, (l2_hz)
    cp 60
    jr nz, .mul_rate
    ld b, 30
.mul_rate:
    xor a
    ld h, a : ld l, a : ld d, a : ld e, a
.rate_mul:
    push bc
    ld bc, (l2_done_lo) : add hl, bc : ex de, hl
    ld bc, (l2_done_hi) : adc hl, bc : ex de, hl
    adc a, 0
    pop bc
    djnz .rate_mul
    ld (l2_rate_high), a
    ld (L2_RATE_BYTES), hl
    ld (L2_RATE_BYTES + 2), de

    ld hl, (L2_ETA_PRODUCT)
    ld de, (L2_ETA_PRODUCT + 2)
    xor a
    ld b, 9
.den_shift:
    add hl, hl : rl e : rl d : rla
    djnz .den_shift
    jr c, .speed_subone
    ld (l2_den_high), a
    ld (l2_tot_lo), hl
    ld (l2_tot_hi), de

    ld hl, (L2_RATE_BYTES)
    ld de, (L2_RATE_BYTES + 2)
    ld bc, (l2_tot_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (l2_tot_hi)
    sbc hl, bc
    ld a, (l2_den_high) : ld c, a
    ld a, (l2_rate_high) : sbc a, c
    jr c, .speed_subone

    ld hl, (L2_RATE_BYTES)
    ld de, (L2_RATE_BYTES + 2)
    ld c, 0
    ld a, (L2_ETA_PRODUCT)
    ld b, a
    add hl, bc
    ex de, hl
    ld bc, (L2_ETA_PRODUCT + 1)
    adc hl, bc
    ex de, hl
    ld a, (L2_ETA_PRODUCT + 3) : ld c, a
    ld a, (l2_rate_high) : adc a, c
    ld (l2_rem_high), a
    ld bc, 0
.speed_div_loop:
    push bc
    ld bc, (l2_tot_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (l2_tot_hi)
    sbc hl, bc
    ex de, hl
    ld a, (l2_den_high) : ld c, a
    ld a, (l2_rem_high) : sbc a, c
    ld (l2_rem_high), a
    pop bc
    jr c, .speed_div_done
    inc c
    ld a, c : cp L2_SPEED_MAX : jr c, .speed_div_loop
.speed_div_done:
    ld a, c
    jr .speed_ready
.speed_subone:
    xor a
.speed_ready:
    ld hl, (l2_dest_ptr)
    ld (hl), a

    ld a, (l2_man)
    or a
    jr z, .eta_file_rem
    ld hl, (l2_sess_ptr)
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    push hl
    ld hl, (L2_OP_TOTAL)
    or a : sbc hl, de
    ld (l2_tot_lo), hl
    pop hl
    ld e, (hl) : inc hl : ld d, (hl)
    ld hl, (L2_OP_TOTAL + 2)
    sbc hl, de
    jr c, .eta_zero
    ex de, hl
    ld hl, (l2_tot_lo)
    jr .eta_rem
.eta_file_rem:
    ld hl, (L2_FILE_SIZE)
    ld de, (L2_FILE_SIZE + 2)
.eta_rem:
    ld bc, (l2_done_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (l2_done_hi)
    sbc hl, bc
    ex de, hl
    jr c, .eta_zero
    call L2CalcEta.with_rate
    call L2ConvertSeconds32
    ld d, a
    ld a, l
    ld hl, (l2_dest_ptr)
    inc hl
    ld (hl), d
    inc hl
    ld (hl), a
    inc hl
    ld (hl), e
    or 1                        ; Z=0 (updated)
    ret
.eta_zero:
    ld hl, (l2_dest_ptr)
    inc hl
    xor a
    ld (hl), a : inc hl : ld (hl), a : inc hl : ld (hl), a
    inc a                       ; Z=0 (updated)
    ret

; -----------------------------------------------------------------------------
; L2CalcEta — Exact 64/40 ETA seconds.
; In: DEHL = remaining, A = rate_high, (L2_ETA_PRODUCT) = ticks,
;     (L2_RATE_BYTES) = low 32 bits of done * (Hz/2).
; Out: DEHL = ETA seconds (saturated to #FFFFFFFF on overflow).
; -----------------------------------------------------------------------------
L2CalcEta:
    ld (l2_rate_high), a
.with_rate:
    ld (l2_tot_lo), hl : ld (l2_tot_hi), de
    xor a
    ld h, a : ld l, a : ld d, a : ld e, a
    ld b, 32
.multiply:
    push bc
    ld a, (L2_ETA_PRODUCT)
    rrca
    jr nc, .shift_product
    ld bc, (l2_tot_lo)
    add hl, bc
    ex de, hl
    ld bc, (l2_tot_hi)
    adc hl, bc
    ex de, hl
.shift_product:
    rr d : rr e : rr h : rr l
    push hl
    ld hl, L2_ETA_PRODUCT + 3
    rr (hl) : dec hl
    rr (hl) : dec hl
    rr (hl) : dec hl
    rr (hl)
    pop hl
    pop bc
    djnz .multiply

    xor a
    ld (l2_rem_high), a
    call .subtract
    jr nc, .saturated
    ld b, 32
.divide:
    push bc
    or a
    push hl
    ld hl, L2_ETA_PRODUCT
    rl (hl) : inc hl
    rl (hl) : inc hl
    rl (hl) : inc hl
    rl (hl)
    pop hl
    rl l : rl h : rl e : rl d
    ld a, (l2_rem_high) : rla : ld (l2_rem_high), a
    call .subtract
    jr c, .next
    ld a, (L2_ETA_PRODUCT)
    inc a
    ld (L2_ETA_PRODUCT), a
.next:
    pop bc
    djnz .divide
    ld hl, (L2_ETA_PRODUCT) : ld de, (L2_ETA_PRODUCT + 2)
    srl d : rr e : rr h : rr l
    ret
.subtract:
    push hl : push de
    ld bc, (L2_RATE_BYTES)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (L2_RATE_BYTES + 2)
    sbc hl, bc
    ex de, hl
    ld a, (l2_rate_high) : ld c, a
    ld a, (l2_rem_high) : sbc a, c
    jr c, .restore
    ld (l2_rem_high), a
    pop bc : pop bc
    ret
.restore:
    pop de : pop hl
    ret
.saturated:
    ld hl, #FFFF : ld d, h : ld e, l
    ret

; -----------------------------------------------------------------------------
; L2ConvertSeconds32 — Saturated HH:MM:SS conversion.
; In: DEHL = unsigned seconds. Out: A = hours (0..99), L = min, E = sec (0..59).
; -----------------------------------------------------------------------------
L2ConvertSeconds32:
    ld a, d
    or a
    jr nz, .max
    ld a, e
    cp 6
    jr nc, .max
    ld d, 100
    ld bc, -3600
.hour_loop:
    add hl, bc
    jr c, .hour_next
    ld a, e
    or a
    jr z, .hour_done
    dec e
.hour_next:
    dec d
    jr nz, .hour_loop
.max:
    ld a, 99
    ld l, 59
    ld e, l
    ret
.hour_done:
    sbc hl, bc
    ld a, d
    ld (l2_ticks), a
    ld bc, 60
    call L2Div16
    ld a, (l2_ticks)
    ld b, a
    ld a, 100
    sub b
    ret

; -----------------------------------------------------------------------------
; L2UsedDiskQuarters — Occupied quarter-segments on Next.
; In: A = available quarters (<= 52), HL = &EsxDOS.disk_have_free.
; Out: A = occupied quarters, CF = 1 when unknown.
; -----------------------------------------------------------------------------
L2UsedDiskQuarters:
    push af
    ld a, (hl)
    or a
    jr z, .unknown
    ld de, l2_done_lo           ; 8 bytes: disk_free (4) then disk_total (4)
    inc hl
    inc hl
    inc hl
    ld bc, 8
    ldir
    ld a, (l2_tot_hi + 1)
    or a
    jr z, .middle
    ld bc, (l2_tot_hi)
    ld hl, (l2_done_hi)
    jr .normalize
.middle:
    ld a, (l2_tot_hi)
    or a
    jr z, .low
    ld bc, (l2_tot_lo + 1)
    ld hl, (l2_done_lo + 1)
    jr .normalize
.low:
    ld bc, (l2_tot_lo)
    ld hl, (l2_done_lo)
.normalize:
    ld a, b
    and #FC
    jr nz, .shift
    ld a, b
    or c
    jr z, .zero
    or a
    sbc hl, bc
    jr nc, .zero
    add hl, bc
    pop af
    push af
    push bc
    ld c, a
    ld d, h
    ld e, c
    mul d, e
    ld h, e
    ld d, l
    ld e, c
    mul d, e
    ld l, 0
    add hl, de
    pop bc
    call L2Div16
    pop af
    sub l
    ret
.shift:
    srl b
    rr c
    srl h
    rr l
    jr .normalize
.zero:
    pop af
    xor a
    ret
.unknown:
    pop af
    scf
    ret
drv_end:
; Work RAM of the chart and the direct SD write, not part of the file.
chart_rates     = drv_end               ; KB/s of each column
chart_marks     = chart_rates + L2_CHART_END ; 1: a failed file's tick
chart_win_bytes = chart_marks + L2_CHART_END ; 4 bytes: accumulated bytes at last sample
chart_win_ticks = chart_win_bytes + 4   ; 4 bytes: accumulated active ticks at last sample
sample_bytes    = chart_win_ticks + 4   ; 4 bytes
sample_ticks    = sample_bytes + 4      ; 4 bytes
delta_bytes     = sample_ticks + 4      ; 4 bytes
delta_ticks     = delta_bytes + 4       ; 4 bytes
rate_num        = delta_ticks + 4       ; 4 bytes
rate_den        = rate_num + 4          ; 4 bytes
half_den        = rate_den + 4          ; 4 bytes
tmp32           = half_den + 4          ; 4 bytes
sample_prog     = tmp32 + 4             ; 1 byte
sample_manifest = sample_prog + 1       ; 1 byte
sample_sess     = sample_manifest + 1   ; 2 bytes
l2_size_dest    = sample_sess + 2       ; 2 bytes
l2_size_whole   = l2_size_dest + 2      ; 2 bytes
l2_num_started  = l2_size_whole + 2     ; 1 byte
l2_done_lo      = l2_num_started + 1    ; 2 bytes
l2_done_hi      = l2_done_lo + 2        ; 2 bytes
l2_tot_lo       = l2_done_hi + 2        ; 2 bytes
l2_tot_hi       = l2_tot_lo + 2         ; 2 bytes
l2_sess_ptr     = l2_tot_hi + 2         ; 2 bytes
l2_dest_ptr     = l2_sess_ptr + 2       ; 2 bytes
l2_hz           = l2_dest_ptr + 2       ; 1 byte
l2_man          = l2_hz + 1             ; 1 byte
l2_unconf       = l2_man + 1            ; 1 byte
l2_ticks        = l2_unconf + 1         ; 1 byte
l2_rate_high    = l2_ticks + 1          ; 1 byte
l2_den_high     = l2_rate_high + 1      ; 1 byte
l2_rem_high     = l2_den_high + 1       ; 1 byte
L2_DRV_RAM_END  = l2_rem_high + 1
d_partial = L2_DRV_ADDR + #2000 - 512
d_first = d_partial - 512
    ASSERT L2_DRV_RAM_END <= d_first && low d_first = 0, "Driver exceeds its page!"
    savebin "next_l2drv.bin", drv_start, drv_end - drv_start
