    module Display

; ULA display and Next startup warning
; BOWL text, queue scroll indicators and the NetManZX reload-error glyphs
; No ROM usage — all direct VRAM writes
; ============================================

; Color attribute constants for banner
ATTR_BANNER_TOP  = 01000111b  ; White on black, BRIGHT (top)

    IFDEF NEXT_UART
coords: dw 0                   ; missing-banner warning only
    ENDIF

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

    IFDEF NEXT_UART
; Print the missing-banner warning before Layer 2 is available.
putStr:
; BOWL text on 64 columns. CR starts the next row.
    ld a, (hl) : inc hl : and a : ret z
    push hl
    ld b, a
    cp 13
    jr z, .cr
    cp 32 : jr c, .next
    cp 128 : jr c, .print
    ld b, ' '
.print:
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
    call .crLine
.next:
    pop hl
    jr putStr
.crLine:
    ld hl, coords
    xor a : ld (hl), a
    inc hl
    ld a, (hl)
    cp 23
    ret nc
    inc (hl)
    ret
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

    IFDEF NEXT_UART
    ld (coords), bc
    ENDIF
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

showStatusFail:
    ld c, UI.ATTR_STATUS_FAIL
    jr showStatus
showStatusNeutral:
    ld c, UI.ATTR_STATUS_NEUTRAL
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
    IFNDEF NEXT_UART
    ld hl, status_shown
    ld b, STATUS_MAX
.forget:
    ld (hl), 0
    inc l
    djnz .forget
    ENDIF
    ld hl, #50C0
    call clearRow
    ld hl, #50E0
    jr clearRow

    IFNDEF NEXT_UART
; 1px white line between the speed chart and the status: y=173, below the
; startup notice.
drawStatusSeparator:
    ld a, 21 : ld e, 5
    jp draw_hline_only
    ENDIF

; The shown status and its suffix in BOWL glyphs, centred on 64 columns,
; each glyph row drawn twice (Next lines 177..188, Classic 178..189: half in
; each row and clear of the separator). Spaces are drawn too, so an equal
; length redraws in place. Returns Z.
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
    IFNDEF NEXT_UART
    dec a
    ld (UI.font64_y_offset), a
    ENDIF
    call StatusText
    call .put
    IFDEF NEXT_UART
    call StatusSuffix
    call .put
    ENDIF
    ld a, 1
    ld (UI.draw64Pattern.scans), a
    xor a
    IFNDEF NEXT_UART
    ld (UI.font64_y_offset), a
    ENDIF
    ret
.put:
    ld a, (hl)
    or a
    ret z
    push hl
    ld b, a
    IFNDEF NEXT_UART
    ; A redraw in place skips the glyphs already shown.
    ld a, (UI.font64_col)
    add a, low status_shown - (64 - STATUS_MAX) / 2
    ld l, a
    ld h, high status_shown
    ld a, b
    cp (hl)
    ld (hl), a
    jr z, .next
    ENDIF
    call UI.drawChar64.ula      ; B = character
.next:
    ld hl, UI.font64_col
    inc (hl)
    pop hl
    inc hl
    jr .put

    IFNDEF NEXT_UART
; The status characters on screen, in uninitialized RAM: StatusWipe clears it.
STATUS_MAX = 42
status_shown = UI_EXTRA_SCRATCH
    ASSERT status_shown + STATUS_MAX <= queue_buf, "Status copy overlaps queue buffer!"
    ENDIF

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
    IFDEF NEXT_UART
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
    ELSE
    ; A ULA row starts on a 32-byte boundary. INC L may wrap after byte 32.
    ld d, 0
    ld b, 8
.crScan:
    push hl
    ld e, 4
.group:
    DUP 8
    ld (hl), d
    inc l
    EDUP
    dec e
    jr nz, .group
    ENDIF
    pop hl
    inc h
    djnz .crScan
    ret

    endmodule

; ============================================
; Macros (outside module, available to all files)
; ============================================
    macro setLineColor line, color
    ld a, line : ld c, color
    call Display.setAttr
    endm
