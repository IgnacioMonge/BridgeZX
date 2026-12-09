    module Display

; ============================================
; BOWL text, queue scroll indicators and the NetManZX reload-error glyphs
; No ROM usage — all direct VRAM writes
; ============================================

; Color attribute constants for banner
ATTR_BANNER_TOP  = 01000111b  ; White on black, BRIGHT (top)

; Current ink attribute for character rendering
; Updated by INK control codes in putStr
currentAttr: db #47          ; Default: bright white on black

; Cursor position: low=col(0-41), high=row(0-23)
coords: dw 0

; ============================================
; setAttr - Set attribute for entire row
; Input: A = row (0-23), C = attribute byte
; Destroys: AF, BC, DE, HL
; ============================================
setAttr:
    IFDEF NEXT_UART
    push af
    push bc
    call @L2.Far : db L2E_ROW_ATTR  ; list lines take text colours from it
    pop bc
    pop af
    ENDIF
    call attrRowBase
    ld l, a
    ld de, hl
    inc de
    ld a, c : ld (hl), a
    ld bc, #1f
    ldir
    ret

; A=row (0-23) — returns H=#58|row bits and A=attribute-row base low byte.
attrRowBase:
    rrca
    rrca
    rrca
    ld l, a
    and 31
    or #58
    ld h, a
    ld a, l
    and #E0
    ret

; ============================================
; putStr - Print zero-terminated string
; Handles INK control code (16,n) for compatibility with wifi.asm messages
; Input: HL = pointer to zero-terminated string
; ============================================
putStr:
; BOWL text on 64 columns. CR starts the next row.
    ld a, (hl) : inc hl : and a : ret z
    IFNDEF NEXT_UART
    cp 16 : jr z, .ink
    ENDIF
    push hl
    ld b, a
    cp 13
    jr z, .cr
    cp 32 : jr c, .next
    cp 128 : jr c, .print
    ld b, ' '
.print:
    IFNDEF NEXT_UART
    ld hl, (coords)
    ld a, h
    srl l
    ld e, l
    call attrRowBase
    or e
    ld l, a
    ld a, (currentAttr)
    ld (hl), a
    ENDIF
    ld hl, (coords)             ; L = column, H = row
    ld a, l
    ld l, h
    ld h, a
    ld (UI.font64_y), hl
    call UI.drawChar64.ula      ; B = character
    ld hl, coords
    inc (hl)
    ld a, (hl)
    cp 64
    jr c, .next
.cr:
    call putC.cr
.next:
    pop hl
    jr putStr
    IFNDEF NEXT_UART
.ink:
    ld a, (hl) : inc hl
    and 7
    call UI.setInk
    jr putStr
    ENDIF

; ============================================
; QueueDrawScrollIndicators supplies the only two printable characters:
; down at column 0 or up at column 41. Text uses putStr. A=13 advances the row.
; ============================================
putC:
    cp 13
    jr nz, drawC
.cr:
    ld hl, coords
    xor a : ld (hl), a
    inc hl
    ld a, (hl)
    cp 23
    ret nc
    inc (hl)
    ret
drawC:
    cp '{'
    jr nz, .right
    ld a, (currentAttr)
    ld (UI.SCROLL_ATTR), a
    ld hl, UI.SCROLL_BITMAP
    ld de, scroll_down_glyph
    ld b, 8
.left_scan:
    ld a, (hl)
    and #03
    ld c, a
    ld a, (de)
    or c
    ld (hl), a
    inc h
    inc de
    djnz .left_scan
    ld hl, coords
    inc (hl)
    ret
.right:
    ld a, (currentAttr)
    ld (UI.SCROLL_ATTR + 30), a
    ld (UI.SCROLL_ATTR + 31), a
    ld hl, UI.SCROLL_BITMAP + 30
    ld de, scroll_up_shifted
    ld b, 8
.right_scan:
    ld a, (hl)
    and #FC
    ld c, a
    ld a, (de)
    or c
    ld (hl), a
    inc l
    inc de
    ld a, (hl)
    and #0F
    ld c, a
    ld a, (de)
    or c
    ld (hl), a
    dec l
    inc h
    inc de
    djnz .right_scan
    jr putC.cr
scroll_up_shifted:
    IFDEF NEXT_UART
    db 0, 0, 0, 0, 0, 0, 0, 0, 0, 64, 0, 224, 1, 240, 0, 0
    ELSE
    db 0, 0, 0, 0, 0, 64, 0, 224, 1, 240, 0, 0, 0, 0, 0, 0
    ENDIF

; D = character row, E = byte column. Returns the first scanline in DE.
findAddr:
    ld a, d
    and 7
    rrca
    rrca
    rrca
    or e
    ld e, a
    ld a, d
    and 24
    or #40
    ld d, a
    ret

; ============================================
; Copy the requested reload-error glyph to scratch before replacing the payload.
; Input: A = character. An absent character renders as a space.
; Output: DE = glyph_buf (8 bytes)
; Destroys: AF, BC, DE, HL
; ============================================
decompressChar:
    ld c, a
    ld hl, short_chars
    ld de, short_glyphs
    ld b, short_count
.find:
    ld a, (hl)
    cp c
    jr z, .copy
    inc hl
    ld a, e
    add a, 8
    ld e, a
    jr nc, .advance
    inc d
.advance:
    djnz .find
    ld de, short_glyphs
.copy:
    ex de, hl
    ld de, glyph_buf
    ld bc, 8
    ldir
    ld de, glyph_buf
    ret
glyph_buf = #7F00
short_chars:
    db " -Radefilorst{"
short_count = $ - short_chars
short_glyphs:
    db 0, 0, 0, 0, 0, 0, 0, 0
    db 0, 0, 0, 124, 0, 0, 0, 0
    db 120, 108, 108, 120, 108, 108, 108, 0
    db 0, 0, 56, 12, 60, 108, 60, 0
    db 12, 12, 60, 108, 108, 108, 60, 0
    db 0, 0, 56, 108, 124, 96, 56, 0
    db 28, 48, 124, 48, 48, 48, 48, 0
    db 24, 0, 56, 24, 24, 24, 24, 0
    db 48, 48, 48, 48, 48, 48, 24, 0
    db 0, 0, 56, 108, 108, 108, 56, 0
    db 0, 0, 108, 112, 96, 96, 96, 0
    db 0, 0, 60, 96, 56, 12, 120, 0
    db 16, 48, 124, 48, 48, 48, 28, 0
scroll_down_glyph:
    IFDEF NEXT_UART
    db 0, 0, 0, 0, 124, 56, 16, 0
    ELSE
    db 0, 0, 124, 56, 16, 0, 0, 0
    ENDIF
    ASSERT $ - short_glyphs == short_count * 8

; ============================================
; clrscr - Clear entire screen + set attributes + border
; ============================================
clrscr:
    xor a
    out (#fe), a
    ld (23624), a           ; BORDCR = 0
    ld (23659), a           ; DF_SZ = full screen

    ; Clear pixels
    ld hl, #4000
    ld de, #4001
    ld bc, #17ff
    ld (hl), a
    ldir                    ; DE = #5800

    ; Set all attributes to bright white on black
    ld a, #47
    ld (23693), a           ; ATTR_P
    ld (23695), a           ; ATTR_T
    ld h, d
    ld l, e
    inc de
    ld bc, 768-1
    ld (hl), a
    ldir

    ; Reset cursor (LDIR left BC = 0)
    ld (coords), bc
    ret

    IFNDEF NEXT_UART
; ============================================
; draw_hline_only - 1px line, pixels only, no attribute change
; Input: A = row (0-23), E = scanline (0-7)
; ============================================
draw_hline_only:
    ld c, a
    and #18
    ld h, a
    ld a, c
    and #07
    rrca
    rrca
    rrca
    ld l, a
    ld a, h
    or #40
    add a, e
    ld h, a
    ld a, #FF
    ld b, 32
.fill:
    ld (hl), a
    inc l
    djnz .fill
    ret
    ENDIF

; ============================================
; showStatus - Display double-height status on rows 22-23, centred; on
; both targets in BOWL glyphs. Next appends the suffix its message owns.
; Input: HL = pointer to null-terminated string
;        C = attribute byte for both rows
; Contract: strings are at most 42 characters; enables interrupts and returns
; with them enabled. EI/HALT supplies the frame synchronization even to DI callers.
; Destroys: AF, BC, DE, HL
; ============================================
last_status_ptr: dw 0

showStatus:
    ld (last_status_ptr), hl
    ld a, c
    ld (last_status_attr), a
    ei
    halt                        ; a full status change syncs to a frame
    call StatusMeasure
    call StatusWipe
    call StatusDraw
    ld a, (last_status_attr)
    or #40
    ld c, a
    ld a, 22 : call setAttr     ; returns A = C
    IFNDEF NEXT_UART
    and #BF                     ; Classic shades the lower half of the status
    ENDIF
    ld c, a
    ld a, 23 : jp setAttr

    IFDEF NEXT_UART
; Next status suffix: " (NN%)", " (N ERR)" or " (?)" in the status ink after
; the one message that owns it (status_owner). Messages keep the 42-character
; contract and suffixes take at most 10 (status_text), so the BOWL status
; always fits its 64 columns.
status_owner: dw 0
status_suffix: dw status_none
status_none: db 0

; Returns HL = the suffix of the last status message, "" unless it owns one.
StatusSuffix:
    ld hl, (last_status_ptr)
    ld de, (status_owner)
    or a
    sbc hl, de
    ld hl, (status_suffix)
    ret z
    ld hl, status_none
    ret

    ENDIF
last_status_attr: db 0
last_status_len: db 0

; HL = ASCIIZ: adds its length to B.
StatusLength:
    ld a, (hl)
    or a
    ret z
    inc hl
    inc b
    jr StatusLength

; Returns HL = the shown message past its leading blanks ("  Sending ").
StatusText:
    ld hl, (last_status_ptr)
.blank:
    ld a, (hl)
    cp ' '
    ret nz
    inc hl
    jr .blank

; Returns B = the shown status's length, text and suffix.
StatusMeasure:
    call StatusText
    ld b, 0
    IFDEF NEXT_UART
    call StatusLength
    call StatusSuffix
    ENDIF
    jr StatusLength

; B = status length: keeps it and wipes the status rows.
StatusWipe:
    ld a, b
    ld (last_status_len), a
    ld hl, #50C0
    call clearRow
    ld hl, #50E0
    jp clearRow

; The shown status and its suffix in BOWL glyphs, centred on 64 columns,
; each glyph row drawn twice (lines 177..188, clear of the bottom). Spaces
; are drawn too, so an equal length redraws in place. Returns Z.
StatusDraw:
    ld a, (last_status_len)
    neg
    add a, 64
    srl a
    ld h, a
    ld l, 22
    ld (UI.font64_y), hl        ; L = row, H = column
    ld a, 2
    ld (UI.draw64Pattern.scans), a
    call StatusText
    call .put
    IFDEF NEXT_UART
    call StatusSuffix
    call .put
    ENDIF
    ld a, 1
    ld (UI.draw64Pattern.scans), a
    xor a
    ret
.put:
    ld a, (hl)
    or a
    ret z
    push hl
    ld b, a
    call UI.drawChar64.ula      ; B = character
    ld hl, UI.font64_col
    inc (hl)
    pop hl
    inc hl
    jr .put

; HL = a status message. If it is the one shown, redraws it and its suffix
; in place with no frame wait (rows are wiped only when its length changes)
; and returns Z; otherwise returns NZ with nothing drawn. Interrupts stay
; enabled throughout, for the UART capture.
RefreshStatus:
    ld de, (last_status_ptr)
    or a
    sbc hl, de
    ret nz
    call StatusMeasure
    ld a, (last_status_len)
    cp b
    call nz, StatusWipe
    jr StatusDraw

clearRow:
    ld b, 8
.crScan:
    push hl
    push bc
    ld d, h
    ld e, l
    inc e
    ld (hl), 0
    ld bc, 31
    ldir
    pop bc
    pop hl
    inc h
    djnz .crScan
    ret

    IFNDEF NEXT_UART
; ============================================
; drawStatusSeparator - 1px white line between progress bar and status (row 21)
; ============================================
drawStatusSeparator:
    ld a, 21 : ld e, 5
    jp draw_hline_only
    ENDIF

    endmodule

; ============================================
; Macros (outside module, available to all files)
; ============================================
    macro printMsg ptr
    ld hl, ptr : call Display.putStr
    endm

    macro gotoXY x, y
    ld hl, x | (y << 8)
    ld (Display.coords), hl
    endm

    macro setLineColor line, color
    ld a, line : ld c, color
    call Display.setAttr
    endm
