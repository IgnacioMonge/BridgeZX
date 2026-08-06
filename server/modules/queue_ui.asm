    module Wifi

; =============================================================================
; QUEUE UI — 64-column file table based on the approved TAP mockup
; =============================================================================
QUEUE_FIRST_ROW = 6
QUEUE_VISIBLE_FILES = 11
QUEUE_INFO_ROW = 18
QUEUE_PROGRESS_ROW = 20
; Layout (font64 4px cols): name + long PROGRESS almost to SIZE.
; NO+marker 0-3 | FILENAME 4-25 (22) | gap 26-27 | PROGRESS 28-49 (22) | SIZE 52 | CRC 60
QUEUE_NAME_MAX = 22
QUEUE_MINIBAR_COL = 28
QUEUE_MINIBAR_BYTES = 11
QUEUE_MINIBAR_MAX_BLOCKS = QUEUE_MINIBAR_BYTES
QUEUE_MINIBAR_HEIGHT = 6
QUEUE_MINIBAR_PATTERN = #EE       ; two 3px bars with a 1px gap
ATTR_MINIBAR_PENDING = #01        ; dark blue ink on black
ATTR_MINIBAR_DONE = #44           ; bright green ink on black
ATTR_MINIBAR_HEAD = #46           ; bright yellow ink on black
; Align size values with header SIZE (col 52)
QUEUE_SIZE_COL = 52
QUEUE_CRC_COL = 60
QUEUE_MANIFEST_VERSION = 1
QUEUE_MANIFEST_HEADER_BYTES = 18
QUEUE_MANIFEST_ENTRY_BYTES = 8
QUEUE_MANIFEST_SIZE_BYTES = 6
QUEUE_MANIFEST_NAME_LEN_OFF = 7
INFO_COL_FILES = 3
INFO_COL_TOTAL = 20
INFO_COL_VEL_LABEL = 38
INFO_COL_VEL_DIGITS = 42
INFO_COL_ETA_LABEL = 51
INFO_COL_ETA_DIGITS = 55      ; tight after "ETA:" (label @51, 4 chars)
font64_y: db 0
font64_col: db 0
font64_y_offset: db 0
font64_addr: dw 0
queue_page_start: db 1
queue_last_mini_blocks: db 255
qmb_row: db 0
queue_marker_idx: db 0
queue_manifest_loaded: db 0
queue_table_drawn: db 0
entry_failed: db 0
session_failed_files: db 0
completion_avg_kbs: dw 0
completion_size_chars: db 0
completion_gap_width: db 0
completion_gap_extra: db 0
queue_parse_remaining: db 0
entry_idx: db 0
entry_name_len: db 0
entry_size_ptr: dw 0
entry_name_ptr: dw 0
entry_row: db 0

; -----------------------------------------------------------------------------
; 64-column renderer. Two logical 4px chars share one Spectrum attribute cell.
; -----------------------------------------------------------------------------
drawRow64:
    push hl
    push af
    push bc
    call Display.setAttr
    pop bc
    pop af
    ld (font64_y), a
    xor a
    ld (font64_col), a
    pop hl

putStr64:
    ld b, 255

; HL=ASCIIZ, B=max chars.
putStr64Max:
    ld a, b
    or a
    ret z
    ld a, (font64_col)
    cp 64
    ret nc
    ld a, (hl)
    and a
    ret z
    push hl
    push bc
    call drawChar64
    pop bc
    pop hl
    inc hl
    ld a, (font64_col)
    inc a
    ld (font64_col), a
    djnz putStr64Max
    ret

drawChar64:
    cp 33
    ret c
    cp 128
    ret nc
    push af
    ld a, (font64_col)
    srl a
    ld e, a
    ld a, (font64_y)
    ld d, a
    call Display.findAddr
    inc d
    ld a, (font64_y_offset)
.offsetLoop:
    or a
    jr z, .offsetDone
    inc d
    dec a
    jr .offsetLoop
.offsetDone:
    ld (font64_addr), de
    pop af

    sub 32
    ld e, a
    ld d, 0
    ld l, a
    ld h, 0
    add hl, hl
    add hl, de
    ld de, font64_packed
    add hl, de
    ld b, 3
.byteLoop:
    ld a, (hl)
    inc hl
    push hl
    push bc
    push af
    rrca
    rrca
    rrca
    rrca
    and #0F
    call draw64Nibble
    pop af
    and #0F
    call draw64Nibble
    pop bc
    pop hl
    djnz .byteLoop
    ret

draw64Nibble:
    ld e, a
    ld d, 0
    ld hl, font64_lut
    add hl, de
    ld c, (hl)
    ld hl, (font64_addr)
    ld a, (font64_col)
    bit 0, a
    jr nz, .right
    ld a, c
    and #F0
    ld c, a
    ld a, (hl)
    and #0F
    or c
    ld (hl), a
    jr .next
.right:
    ld a, c
    and #0F
    ld c, a
    ld a, (hl)
    and #F0
    or c
    ld (hl), a
.next:
    call font64NextScan
    ld (font64_addr), hl
    ret

font64NextScan:
    ld a, h
    and 7
    cp 7
    jr z, .wrapRow
    inc h
    ret
.wrapRow:
    ld a, h
    and #F8
    ld h, a
    ld a, l
    add a, #20
    ld l, a
    ret nc
    ld a, h
    add a, 8
    ld h, a
    ret

putChar64:
    push bc
    call drawChar64
    pop bc
    ld hl, font64_col
    inc (hl)
    ret

drawStr64At:
    ld (font64_y), a
    ld a, e
putStr64AtCol:
    ld (font64_col), a
    jp putStr64

drawSeparatorRow:
    push af
    ld c, #47
    call Display.setAttr
    pop af
    ld e, 4
    jp Display.draw_hline_only

QueueClearRows:
    ld de, (QUEUE_FIRST_ROW << 8) | 18
    jp QueueClearRange

QueueShowTopStatusInline:
    push hl
.scan:
    ld a, (hl)
    inc hl
    and a
    jr nz, .scan
    ex de, hl
    pop hl
    push de
    ld c, #47
    call QueueDrawTopStatus
    pop hl
    jp (hl)

; Status text lives on Spectrum row 2 only; credit on row 3 (right).
; Connection updates must NEVER clear/redraw row 3 — that was the copyright flicker.
; =============================================================================
; Top status band (rows 2-3)
; Row 2: status text LEFT + credit RIGHT (font64 col 45+)
; Row 3: lower 1px rule only
;
; IMPORTANT: every status update must wipe the FULL left field before paint,
; otherwise a shorter string leaves remnants of the previous one.
; =============================================================================
; Cells 0..21 = status field (font64 cols 0..43). Credit uses col 45+ (cell 22 R).
TOP_STATUS_LEFT_CELLS = 22

QueueDrawTopStatus:
    push hl
    call QueuePrepareTopStatus
    pop hl
    ld a, 2
    ld (font64_y_offset), a
    ld a, 2
    ld e, 0
    call drawStr64At
    xor a
    ld (font64_y_offset), a
    ei
    ret

QueueDrawListeningStatus:
    call QueuePrepareTopStatus
    ld a, 2
    ld (font64_y_offset), a
    ld a, 2
    ld e, 0
    ld hl, msg_listening_on
    call drawStr64At
    ld hl, ipAddr
    call putStr64
    ld a, ':'
    call putChar64
    ld hl, server_port_text
    call putStr64
    ld hl, msg_destination
    call putStr64
    call QueueDrawDestination
    xor a
    ld (font64_y_offset), a
    ei
    ret

DEST_NAME_MAX = 16
DEST_TAIL_CHARS = 15
QueueDrawDestination:
    ld hl, EsxDOS.dir_buffer
    ld a, (update_mode)
    or a
    jr z, .path_ready
    ld hl, EsxDOS.path_update_final
.path_ready:
    push hl
    pop de                        ; DE = path start
.scan:
    ld a, (hl)
    or a
    jr z, .end
    inc hl
    jr .scan
.end:
    push hl
    or a
    sbc hl, de
    ld a, l
    pop hl
    cp DEST_NAME_MAX + 1
    jr c, .short
    ld de, DEST_TAIL_CHARS
    or a
    sbc hl, de
    push hl
.tail_separator:
    ld a, (hl)
    or a
    jr z, .no_separator
    cp '/'
    jr z, .draw_tail
    inc hl
    jr .tail_separator
.no_separator:
    pop hl
    jr .tail_ready
.draw_tail:
    pop de                        ; discard original tail pointer
.tail_ready:
    push hl
    ld hl, msg_tilde
    call putStr64
    pop hl
    ld b, DEST_TAIL_CHARS
    jp putStr64Max
.short:
    ex de, hl
    ld b, a
    jp putStr64Max

; Wipe full status field, ensure chrome; credit restored only if missing.
QueuePrepareTopStatus:
    di
    call clearTopStatusField
    ; Top 1px rule may have been erased on the left — repaint full width.
    ld a, 2
    ld e, 0
    jp Display.draw_hline_only

; Zero cells 0..TOP_STATUS_LEFT_CELLS-1 on ALL 8 scanlines of row 2.
; This is the only way to guarantee shorter messages leave no residue.
clearTopStatusField:
    ; font64: start = findAddr(row2)+1+offset2 → row2 sc3; 6 lines end on row3 sc0.
    ; Must clear row2 (all sc) LEFT + row3 sc0 LEFT or bottom dots remain.
    ld hl, #4040
    ld b, 8
.ctf_sc:
    push bc
    push hl
    ld b, TOP_STATUS_LEFT_CELLS
    xor a
.ctf_cell:
    ld (hl), a
    inc l
    djnz .ctf_cell
    pop hl
    inc h
    pop bc
    djnz .ctf_sc
    ld hl, #4060                ; row 3, scanline 0 (glyph bleed)
    ld b, TOP_STATUS_LEFT_CELLS
    xor a
.ctf_r3:
    ld (hl), a
    inc l
    djnz .ctf_r3
    ret

QueueEnsureTopChromeCredit:
    di
    ld c, #47
    ld a, 2
    call Display.setAttr
    ld c, #47
    ld a, 3
    call Display.setAttr
    ld a, 2
    ld e, 0
    call Display.draw_hline_only
    ld a, 3
    ld e, 4
    call Display.draw_hline_only
    call QueueDrawCredit
    ei
    ret

; Credit on ROW 2 right. Painted once; status wipes never touch these cells.
CREDIT_COL64 = 45          ; 64 - len("(c) M.I. MONGE 2026") = 19
QueueDrawCredit:
    ld a, 2
    ld (font64_y_offset), a
    ld a, 2
    ld e, CREDIT_COL64
    ld hl, msg_credit
    call drawStr64At
    xor a
    ld (font64_y_offset), a
    ret

QueueDrawInitialShell:
    ; Lock top chrome + credit before any "Initializing..." message
    call QueueEnsureTopChromeCredit
    call QueueResetShellState
    call QueueDrawStaticTable
    jp showStatusConnecting

QueueResetShellState:
    ld a, 1
    ld (queue_page_start), a
    xor a
    ld (queue_manifest_loaded), a
    ld (queue_table_drawn), a
    ld (entry_failed), a
    ld (queue_marker_idx), a
    ld (session_failed_files), a
    ld (batch_curr), a
    ld (batch_total), a
    ld (update_mode), a
    ret

QueueDrawShell:
    call QueueDrawListeningStatus
    call QueueResetShellState
    call QueueDrawStaticTable
    xor a
    ld (queue_last_mini_blocks), a
    ret

QueueDrawStaticTable:
    ld a, (queue_table_drawn)
    or a
    ret nz
    ld a, 1
    ld (queue_table_drawn), a
    ld a, 4 : ld c, #45 : ld hl, msg_queue_header : call drawRow64
    ld a, 5 : call drawSeparatorRow
    call QueueClearRows
    ; Idle: no row-17 footer, no Files/Vel/ETA, no progress track.
    ; Only the status separator above "Waiting for files" (ClearLowerPanel).
    ; Row 17 + lower panel appear when transfer starts (QueueDrawLowerPanel).
    call QueueClearLowerPanel
    xor a
    ld (queue_last_mini_blocks), a
    ret

QueueDrawLowerPanel:
    ld a, 17 : call drawSeparatorRow   ; table footer — only during transfer
    call QueueDrawInfo
    jp DrawEmptyBar

QueueClearLowerPanel:
    ld de, (18 << 8) | 22
    call QueueClearRange
    jp Display.drawStatusSeparator

QueueDrawCompletionInfo:
    call QueuePrepareCompletionStats
    call QueuePrepareCompletionLayout
    ld a, QUEUE_INFO_ROW
    ld c, #43
    call QueueClearRow
    ld a, QUEUE_INFO_ROW
    ld e, 0
    ld hl, msg_completion_files
    call drawStr64At
    ld a, (batch_total)
    call DrawByte2_64
    ld hl, msg_completion_fail
    call putStr64
    ld a, (session_failed_files)
    call DrawByte2_64
    call QueueDrawCompletionGap
    ld hl, msg_completion_size
    call putStr64
    ld hl, queue_buf + 10
    ld a, (completion_size_chars)
    ld b, a
    call putStr64Max
    call QueueDrawCompletionGap
    ld hl, msg_completion_time
    call putStr64
    call QueueDrawCompletionTime
    call QueueDrawCompletionGap
    ld hl, msg_completion_avg
    call putStr64
    ld hl, (completion_avg_kbs)
    call DrawWordCompact64
    ld hl, msg_completion_speed_unit
    call putStr64
    ld a, 19
    jp drawSeparatorRow

; Draw saturated HH:MM:SS from the 32-bit session second counter.
QueueDrawCompletionTime:
    ld hl, (session_elapsed_sec)
    ld de, (session_elapsed_sec_hi)
    ld b, 0
.hour_loop:
    ld a, d
    or e
    jr nz, .subtract_hour
    ld a, h
    cp high 3600
    jr c, .draw_time
    jr nz, .subtract_hour
    ld a, l
    cp low 3600
    jr c, .draw_time
.subtract_hour:
    ld a, l
    sub low 3600
    ld l, a
    ld a, h
    sbc a, high 3600
    ld h, a
    jr nc, .count_hour
    dec de
.count_hour:
    inc b
    ld a, b
    cp 100
    jr nz, .hour_loop
.time_max:
    ld hl, msg_completion_time_max
    jp putStr64
.draw_time:
    push hl
    ld a, b
    call DrawByte2_64
    ld a, ':'
    call putChar64
    pop hl
    ld bc, 60
    call Div16
    push de
    ld a, l
    call DrawByte2_64
    ld a, ':'
    call putChar64
    pop hl
    ld a, l
    jp DrawByte2_64

QueuePrepareCompletionStats:
    ld hl, (session_bytes_lo)
    ld de, (session_bytes_hi)
    ld b, 10
    call ShiftRightN_32
    ld a, d
    or e
    jr nz, .rate_max
    ld bc, (session_elapsed_sec_hi)
    ld a, b
    or c
    jr nz, .rate_zero
    ld bc, (session_elapsed_sec)
    ld a, b
    or c
    jr z, .rate_max
    call Div16
    ld de, 1000
    or a
    sbc hl, de
    jr nc, .rate_max
    add hl, de
.store_rate:
    ld (completion_avg_kbs), hl
    ret
.rate_max:
    ld hl, 999
    jr .store_rate
.rate_zero:
    ld hl, 0
    jr .store_rate

; Compact groups consume 42 fixed chars plus the variable size and average.
; Divide the remaining row width across the three gaps, left to right.
QueuePrepareCompletionLayout:
    ld hl, queue_buf + 10
    ld b, 0
.size_len:
    ld a, (hl)
    or a
    jr z, .size_done
    cp ' '
    jr z, .size_done
    inc hl
    inc b
    ld a, b
    cp 8
    jr c, .size_len
.size_done:
    ld a, b
    ld (completion_size_chars), a
    ld c, 1
    ld hl, (completion_avg_kbs)
    ld a, h
    or a
    jr nz, .avg_three
    ld a, l
    cp 100
    jr nc, .avg_three
    cp 10
    jr c, .have_digits
    inc c
    jr .have_digits
.avg_three:
    ld c, 3
.have_digits:
    ld a, 22
    sub b
    sub c
    ld b, 0
.gap_divide:
    cp 3
    jr c, .gap_done
    sub 3
    inc b
    jr .gap_divide
.gap_done:
    ld (completion_gap_extra), a
    ld a, b
    ld (completion_gap_width), a
    ret

QueueDrawCompletionGap:
    ld a, (completion_gap_extra)
    or a
    jr z, .base_gap
    dec a
    ld (completion_gap_extra), a
    ld a, ' '
    call putChar64
.base_gap:
    ld a, (completion_gap_width)
    or a
    ret z
    ld b, a
.gap_loop:
    ld a, ' '
    call putChar64
    djnz .gap_loop
    ret

QueueDrawInfo:
    ld a, QUEUE_INFO_ROW
    ld c, #43                   ; BRIGHT magenta ink, black paper
    call QueueClearRow
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_FILES
    ld hl, msg_files
    call drawStr64At
    ld a, (batch_total)
    or a
    jr nz, .has_total
    ld hl, msg_files_unknown
    call putStr64
    jr .after_range
.has_total:
    ld a, (queue_page_start)
    call DrawByte2_64
    ld a, '-'
    call putChar64
    ld a, (queue_page_start)
    add a, QUEUE_VISIBLE_FILES - 1
    ld b, a
    ld a, (batch_total)
    or a
    jr z, .range_ok
    cp b
    jr nc, .range_ok
    ld b, a
.range_ok:
    ld a, b
    call DrawByte2_64
    ld a, '/'
    call putChar64
    ld a, (batch_total)
    call DrawByte2_64
.after_range:
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_TOTAL
    ld a, (queue_manifest_loaded)
    or a
    jr z, .no_total
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_TOTAL
    ld hl, msg_total_size
    call drawStr64At
    ld hl, queue_buf + 10
    ld b, 8
    call putStr64Max
    jr .speed
.no_total:
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_TOTAL
    ld hl, msg_total_size
    call drawStr64At
    ld hl, msg_crc_pending
    call putStr64
.speed:
    ; "Vel:" only; digits + "KB/s" painted tight in QueuePaintSpeedEta (no gap)
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_VEL_LABEL
    ld hl, msg_speed_label
    call drawStr64At
.eta:
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_ETA_LABEL
    ld hl, msg_eta_label
    call drawStr64At
    call QueuePaintSpeedEta
    call QueueDrawScrollIndicators
    ld a, 19
    ld c, #47
    call Display.setAttr
    ld a, 19
    ld e, 2
    jp Display.draw_hline_only

; Paint Vel/ETA digit fields from last computed stats (ui.asm vars).
QueuePaintSpeedEta:
    ld a, #43
    ld (Display.currentAttr), a
    ld a, QUEUE_INFO_ROW
    ld (font64_y), a
    xor a
    ld (font64_y_offset), a

    ; --- speed: nnKB/s ---
    ld a, INFO_COL_VEL_DIGITS
    ld (font64_col), a
    ld a, (xfer_speed_kbs)
    cp 255
    jr z, .sp_unk
    call DrawByte2_64
    jr .sp_unit
.sp_unk:
    ld hl, msg_eta_unknown
    ld b, 2
    call putStr64Max
.sp_unit:
    ld hl, msg_speed_unit
    call putStr64

.eta_paint:
    ; "ETA:MM:SS" with no gap after label colon
    ld a, INFO_COL_ETA_DIGITS
    ld (font64_col), a
    ld a, (xfer_eta_min)
    cp 255
    jr z, .eta_unk
    call DrawByte2_64
    ld a, ':'
    call putChar64
    ld a, (xfer_eta_sec)
    jp DrawByte2_64
.eta_unk:
    ld hl, msg_eta_unknown
    jp putStr64

QueueDrawScrollIndicators:
    ld a, (batch_total)
    or a
    ret z
    ld a, #43
    ld (Display.currentAttr), a
    ld a, (queue_page_start)
    cp 2
    jr c, .down
    gotoXY 41, QUEUE_INFO_ROW
    ld a, '}'
    call Display.putC
.down:
    ld a, (queue_page_start)
    add a, QUEUE_VISIBLE_FILES - 1
    ld b, a
    ld a, (batch_total)
    cp b
    ret z
    ret c
    gotoXY 0, QUEUE_INFO_ROW
    ld a, '{'
    jp Display.putC

QueueDrawCurrentFile:
    call QueueDrawStaticTable
    ld a, (queue_manifest_loaded)
    or a
    call z, QueueDrawLowerPanel
    call QueueEnsureCurrentPage
    ld a, (queue_manifest_loaded)
    or a
    jr z, .fallback
    ; Build the blue track once for each newly active file. Progress updates
    ; repaint only its 12 attribute cells; bitmap geometry remains unchanged.
    call QueueSoftHighlightCurrent
    ld a, 255
    ld (queue_last_mini_blocks), a
    jp QueueDrawMiniBar
.fallback:
    ld a, 255
    ld (queue_last_mini_blocks), a   ; full minibar rebuild on non-manifest row
    ld a, (batch_curr)
    call QueueRowForIndex
    ld (.row), a
    ld c, #46
    call QueueClearRow
    ld a, 0
.row = $ - 1
    ld (font64_y), a
    xor a
    ld (font64_col), a
    ld a, (batch_curr)
    call DrawByte2_64
    ld a, (font64_y)
    call QueueDrawActiveMarkerAtRow
    ld a, (batch_curr)
    ld (queue_marker_idx), a
    ld a, 4
    ld (font64_col), a
    ld hl, fname_buf
    ld b, QUEUE_NAME_MAX
    call putStr64Max
    call QueueDrawMiniBar
    ld hl, msg_crc_pending
    jr QueuePrintCrcAtCol

QueueMarkCurrentOk:
    ld c, #44
    ld hl, msg_crc_ok_short
    jr QueueMarkCurrentDone

QueueMarkCurrentFail:
    ld hl, session_failed_files
    inc (hl)
    call QueueRememberCurrentFail
    ld c, #42
    ld hl, msg_crc_fail_short

QueueMarkCurrentDone:
    push hl
    push bc
    ld a, (batch_curr)
    call QueueRowForIndex
    ld c, #47
    push af
    call Display.setAttr
    pop af
    push af
    call QueueClearMiniBarAtRow
    pop af
    push af
    call QueueClearCrcAtRow
    pop af
    pop bc
    push af
    call QueueSetCrcAttrAtRow
    pop af
    call QueueDrawResultMarkerAtRow
    xor a
    ld (queue_marker_idx), a
    pop hl
QueuePrintCrcAtCol:
    ld a, QUEUE_CRC_COL
    ld (font64_col), a
    jp putStr64

; Fatal/cancelled current file: neutral row, clear minibar, red marker.
; The active-marker guard prevents overwriting an already completed CRC result.
QueueMarkCurrentError:
    ld a, (queue_marker_idx)
    or a
    ret z
    call QueueRowForIndex
    ld c, #47
    push af
    call Display.setAttr
    pop af
    push af
    call QueueClearMiniBarAtRow
    pop af
    ld c, #42
    call QueueDrawResultMarkerAtRow
    xor a
    ld (queue_marker_idx), a
    ret

; Persist CRC failure in bit 7 of the manifest entry index (wire indices are 1..99).
QueueRememberCurrentFail:
    ld a, (queue_manifest_loaded)
    or a
    ret z
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    ld a, (queue_buf + 5)
    ld b, a
.scan:
    ld a, (hl)
    and #7F
    ld c, a
    ld a, (batch_curr)
    cp c
    jr z, .found
    push bc
    ld bc, QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, bc
    ld c, (hl)
    ld b, 0
    inc hl
    add hl, bc
    pop bc
    djnz .scan
    ret
.found:
    set 7, (hl)
    ret

; Soft-update current file: text attrs only (keep minibar cells), move marker glyph.
QueueSoftHighlightCurrent:
    ld a, (queue_marker_idx)
    or a
    jr z, .draw
    ld b, a
    ld a, (batch_curr)
    cp b
    jr z, .draw
    ld a, b
    call QueueVisibleRowForIndex
    jr c, .draw
    call QueueClearMarkerAtRow
.draw:
    ld a, (batch_curr)
    or a
    ret z
    ld (queue_marker_idx), a
    call QueueRowForIndex
    ld (.row), a
    ld c, #46
    call QueueSetTextAttrAtRow
    ld a, 0
.row = $ - 1
    ld (font64_y), a
    xor a
    ld (font64_y_offset), a
    ld a, (font64_y)
    jr QueueDrawActiveMarkerAtRow

; A=row, C=attr — set only cells before minibar (do not clobber green track).
QueueSetTextAttrAtRow:
    call Display.attrRowBase
    ld l, a
    ld b, QUEUE_MINIBAR_COL / 2
.loop:
    ld (hl), c
    inc hl
    djnz .loop
    ret

; A=row, E=byte column, C=width. Clear an 8-scanline bitmap rectangle.
QueueClearRect8:
    ld d, a
    call Display.findAddr
    ex de, hl
    ld b, 8
.scan:
    push bc
    push hl
    ld b, c
    xor a
.byte:
    ld (hl), a
    inc l
    djnz .byte
    pop hl
    inc h
    pop bc
    djnz .scan
    ret

; A=row — clear the complete 8x8 marker cell immediately left of the filename.
QueueClearMarkerAtRow:
    push bc
    push de
    push hl
    ld e, 1
    ld c, 1
    call QueueClearRect8
    pop hl
    pop de
    pop bc
    ret

; A=row. Draw the active '>' one pixel left of the 64-column font slot.
QueueDrawActiveMarkerAtRow:
    ld d, a
    ld e, 1
    call Display.findAddr
    ld hl, queue_active_marker_bitmap
    ld b, 8
.copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc d
    djnz .copy
    ret

queue_active_marker_bitmap:
    db #00, #00, #10, #08, #04, #08, #10, #00

; A=row, E=ULA attribute column, C=attribute.
QueueSetAttrCellAtRow:
    call Display.attrRowBase
    or e
    ld l, a
    ld (hl), c
    ret

; A=row, C=attribute. Draw a small filled circle left of the filename.
QueueDrawResultMarkerAtRow:
    push af
    ld e, 1
    call QueueSetAttrCellAtRow
    pop af
    ; QueueMarkCurrentDone paints OK/FAIL next and relies on this text cursor.
    ld (font64_y), a
    ld d, a
    xor a
    ld (font64_y_offset), a
    ld e, 1
    call Display.findAddr
    ld hl, queue_result_marker_bitmap
    ld b, 8
.copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc d
    djnz .copy
    ret

queue_result_marker_bitmap:
    db #00, #00, #30, #78, #78, #30, #00, #00

; A=row, C=attribute. FAIL spans both CRC cells; OK leaves the second blank.
QueueSetCrcAttrAtRow:
    push af
    ld e, QUEUE_CRC_COL / 2
    call QueueSetAttrCellAtRow
    pop af
    ld e, QUEUE_CRC_COL / 2 + 1
    jr QueueSetAttrCellAtRow

QueueEnsureCurrentPage:
    ld a, (batch_curr)
    or a
    ret z
    dec a
    ld b, 0
.page_loop:
    cp QUEUE_VISIBLE_FILES
    jr c, .got
    sub QUEUE_VISIBLE_FILES
    ld c, a
    ld a, b
    add a, QUEUE_VISIBLE_FILES
    ld b, a
    ld a, c
    jr .page_loop
.got:
    ld a, b
    inc a
    ld hl, queue_page_start
    cp (hl)
    ret z
    ld (hl), a
    ; No full-table pre-clear: each visible entry clears its own row.
    call QueueDrawManifestPage
    call QueueClearUnusedPageRows
    jp QueueDrawInfo

; Clear table rows not covered by the current page's files (last page only).
QueueClearUnusedPageRows:
    ld a, (batch_total)
    or a
    ret z
    ld b, a
    ld a, (queue_page_start)
    ld c, a
    ld a, b
    sub c
    inc a                      ; files from page_start..total inclusive
    cp QUEUE_VISIBLE_FILES
    ret nc                     ; page full
    add a, QUEUE_FIRST_ROW     ; first unused row
    ld d, a
.loop:
    ld a, d
    cp 17
    ret nc
    push de
    ld c, #47
    call QueueClearRow
    pop de
    inc d
    jr .loop

QueueLoadManifest:
    ld hl, (manifest_ptr)
    ld de, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    or a
    sbc hl, de
    jp c, .bad

    ld hl, queue_buf
    ld a, (hl) : cp 'B' : jp nz, .bad
    inc hl
    ld a, (hl) : cp 'R' : jp nz, .bad
    inc hl
    ld a, (hl) : cp 'X' : jp nz, .bad
    inc hl
    ld a, (hl) : cp 'Q' : jp nz, .bad
    inc hl
    ld a, (hl) : cp QUEUE_MANIFEST_VERSION : jp nz, .bad
    inc hl
    ld a, (hl)
    or a
    jp z, .bad
    cp 100
    jr nc, .bad
    ld b, a
    ld a, (batch_total)
    cp b
    jr nz, .bad

    ld a, b
    ld (queue_parse_remaining), a
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
.validate_loop:
    ld a, (queue_parse_remaining)
    or a
    jr z, .validate_done

    push hl
    ld bc, QUEUE_MANIFEST_ENTRY_BYTES
    add hl, bc
    ld de, (manifest_ptr)
    or a
    sbc hl, de
    pop hl
    jr c, .header_ok
    jr nz, .bad
.header_ok:
    ld a, (queue_parse_remaining)
    ld c, a
    ld a, (queue_buf + 5)
    sub c
    inc a
    cp (hl)
    jr nz, .bad

    ld de, QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, de
    ld a, (hl)
    cp 1
    jr c, .bad
    cp 33
    jr nc, .bad
    inc hl
    ld e, a
    ld d, 0
    add hl, de

    push hl
    ld de, (manifest_ptr)
    or a
    sbc hl, de
    pop hl
    jr c, .entry_ok
    jr nz, .bad
.entry_ok:
    ld a, (queue_parse_remaining)
    dec a
    ld (queue_parse_remaining), a
    jr .validate_loop

.validate_done:
    ld de, (manifest_ptr)
    or a
    sbc hl, de
    jr nz, .bad

    xor a
    ld (entry_failed), a
    ld (queue_marker_idx), a
    ld a, 1
    ld (queue_manifest_loaded), a
    ld (queue_page_start), a
    call QueueDrawStaticTable
    call QueueDrawLowerPanel
    call QueueDrawManifestPage
    or a
    ret
.bad:
    scf
    ret

QueueDrawManifestPage:
    ld a, (queue_manifest_loaded)
    or a
    ret z
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    ld a, (queue_buf + 5)
    ld (queue_parse_remaining), a
.loop:
    ld a, (queue_parse_remaining)
    or a
    ret z
    dec a
    ld (queue_parse_remaining), a

    ld a, (hl)
    ld b, a
    and #7F
    ld (entry_idx), a
    ld a, b
    and #80
    ld (entry_failed), a
    inc hl
    ld (entry_size_ptr), hl
    ld de, QUEUE_MANIFEST_SIZE_BYTES
    add hl, de
    ld a, (hl)
    ld (entry_name_len), a
    inc hl
    ld (entry_name_ptr), hl

    push hl
    ld a, (entry_idx)
    call QueueVisibleRowForIndex
    jr c, .skip_draw
    ld (entry_row), a
    call QueueDrawManifestEntry
.skip_draw:
    pop hl
    ld a, (entry_name_len)
    ld e, a
    ld d, 0
    add hl, de
    jr .loop

QueueVisibleRowForIndex:
    ld b, a
    ld a, (queue_page_start)
    ld c, a
    ld a, b
    sub c
    ret c
    cp QUEUE_VISIBLE_FILES
    jr nc, .not_visible
    add a, QUEUE_FIRST_ROW
    or a
    ret
.not_visible:
    scf
    ret

QueueDrawManifestEntry:
    call QueueAttrForEntry
    ld c, a
    ld a, (entry_row)
    call QueueClearRow
    ld a, (entry_row)
    ld (font64_y), a
    xor a
    ld (font64_col), a
    ld a, (entry_idx)
    call DrawByte2_64
    ; Active marker/minibar are painted by QueueDrawCurrentFile after a page redraw.
    ld a, 4
    ld (font64_col), a
    ld hl, (entry_name_ptr)
    ld a, (entry_name_len)
    cp QUEUE_NAME_MAX + 1
    jr c, .name_len_ok
    ld a, QUEUE_NAME_MAX
.name_len_ok:
    ld b, a
    call putStr64Max
    ld a, QUEUE_SIZE_COL
    ld (font64_col), a
    ld hl, (entry_size_ptr)
    ld b, QUEUE_MANIFEST_SIZE_BYTES
    call putStr64Max
    ld a, (entry_idx)
    ld b, a
    ld a, (entry_failed)
    or a
    jr nz, .fail
    ld a, (batch_curr)
    cp b
    jr z, .pending
    jr c, .pending
    ld c, #44
    ld hl, msg_crc_ok_short
    jr .result
.pending:
    ld hl, msg_crc_pending
    jp QueuePrintCrcAtCol
.fail:
    ld c, #42
    ld hl, msg_crc_fail_short
.result:
    push hl
    ld a, (entry_row)
    push af
    call QueueSetCrcAttrAtRow
    pop af
    call QueueDrawResultMarkerAtRow
    pop hl
    jp QueuePrintCrcAtCol

QueueAttrForEntry:
    ld a, (entry_idx)
    ld b, a
    ld a, (batch_curr)
    or a
    jr z, .white
    cp b
    jr z, .current
    jr .white
.current:
    ld a, #46
    ret
.white:
    ld a, #47
    ret

QueueRowForIndex:
    ld b, a
    ld a, (queue_page_start)
    ld c, a
    ld a, b
    sub c
    jr c, .clamp_lo
    cp QUEUE_VISIBLE_FILES
    jr nc, .clamp_hi
    add a, QUEUE_FIRST_ROW
    ret
.clamp_lo:
    ld a, QUEUE_FIRST_ROW
    ret
.clamp_hi:
    ld a, QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES - 1
    ret

QueueClearRow:
    push af
    push bc
    call Display.setAttr
    pop bc
    pop af
    ld d, a
    ld e, 0
    call Display.findAddr
    ex de, hl
    jp Display.clearRow

; D=start row, E=end row (exclusive).
QueueClearRange:
.loop:
    ld a, d
    cp e
    ret nc
    push de
    ld c, #47
    call QueueClearRow
    pop de
    inc d
    jr .loop

; Per-file PROGRESS minibar: 11 ULA cells, two 3x6 bars per cell.
; Pending cells are dark blue, completed cells bright green, and the next
; cell is a two-bar bright-yellow head. Pixels never mix colors in one cell.
QueueDrawMiniBar:
    ld a, (batch_curr)
    or a
    ret z
    call QueueRowForIndex
    ld (qmb_row), a
    call QueueCalcMiniBlocks
    ld hl, queue_last_mini_blocks
    ld c, (hl)
    cp c
    ret z

    ld b, a                      ; completed cells, 0..11
    ld (hl), a
    ld a, c
    cp 255
    jr z, .rebuild
    cp b
    jr c, .paint_attrs
.rebuild:
    push bc
    ld a, (qmb_row)
    call QueueDrawMiniBarPatternAtRow
    pop bc
.paint_attrs:
    ld a, (qmb_row)
    jr QueuePaintMiniBarAttrs

; A=row. Draw the fixed 6px-high pair pattern and keep scanlines 0/7 blank.
QueueDrawMiniBarPatternAtRow:
    push bc
    push de
    push hl
    ld d, a
    ld e, QUEUE_MINIBAR_COL / 2
    call Display.findAddr
    ld h, d
    ld l, e
    xor a
    call .fill_scan
    ld a, QUEUE_MINIBAR_PATTERN
    ld c, QUEUE_MINIBAR_HEIGHT
.middle:
    call .fill_scan
    dec c
    jr nz, .middle
    xor a
    call .fill_scan
    pop hl
    pop de
    pop bc
    ret
.fill_scan:
    push hl
    ld b, QUEUE_MINIBAR_BYTES
.byte:
    ld (hl), a
    inc l
    djnz .byte
    pop hl
    inc h
    ret

; A=row, B=completed cells (0..11). One pass avoids transient recoloring.
QueuePaintMiniBarAttrs:
    push bc
    push de
    push hl
    ld e, b                      ; completed count
    call Display.attrRowBase
    or QUEUE_MINIBAR_COL / 2
    ld l, a
    ld d, 0                      ; cell index
    ld b, QUEUE_MINIBAR_BYTES
.loop:
    ld a, d
    cp e
    jr c, .done
    jr z, .head
    ld a, ATTR_MINIBAR_PENDING
    jr .store
.done:
    ld a, ATTR_MINIBAR_DONE
    jr .store
.head:
    ld a, ATTR_MINIBAR_HEAD
.store:
    ld (hl), a
    inc hl
    inc d
    djnz .loop
    pop hl
    pop de
    pop bc
    ret

QueueCalcMiniBlocks:
    call LoadFileProgressIntoCalc
    ; If done >= total, remove the head and leave all 11 cells green.
    ld hl, (calc_done_hi)
    ld de, (calc_total_hi)
    or a
    sbc hl, de
    jr c, .norm
    jr nz, .full
    ld hl, (calc_done_lo)
    ld de, (calc_total_lo)
    or a
    sbc hl, de
    jr c, .norm
.full:
    ld a, QUEUE_MINIBAR_MAX_BLOCKS
    ret
.norm:
    ; 65535/11 = 5957: shift until done*11 fits in 16 bits.
    ld hl, (calc_total_hi)
    ld a, h
    or l
    jr nz, .shift
    ld hl, (calc_total_lo)
    ld de, 5958
    or a
    sbc hl, de
    jr c, .calc
.shift:
    ld hl, calc_total_hi + 1
    call ShiftRightOnce32
    ld hl, calc_done_hi + 1
    call ShiftRightOnce32
    jr .norm
.calc:
    ld bc, (calc_total_lo)
    ld a, b
    or c
    ret z
    ; blocks = done * 11 / total.
    ld hl, (calc_done_lo)
    push bc
    ld d, h
    ld e, l
    add hl, hl                  ; *2
    add hl, hl                  ; *4
    add hl, hl                  ; *8
    add hl, de                  ; *9
    add hl, de                  ; *10
    add hl, de                  ; *11
    pop bc
    call Div16
    ld a, l
    or a
    jr nz, .limit
    ld hl, (calc_done_lo)
    ld de, (calc_done_hi)
    ld a, h
    or l
    or d
    or e
    ret z
    ld a, 1
.limit:
    cp QUEUE_MINIBAR_MAX_BLOCKS
    ret c
    ld a, QUEUE_MINIBAR_MAX_BLOCKS
    ret

QueueClearMiniBarAtRow:
    push bc
    ld e, QUEUE_MINIBAR_COL / 2
    ld c, QUEUE_MINIBAR_BYTES
    call QueueClearRect8
    pop bc
    ret

QueueClearCrcAtRow:
    push bc
    ld e, 30
    ld c, 2
    call QueueClearRect8
    pop bc
    ret


DrawByte_64:
    cp 10
    jr nc, DrawByte2_64
    add a, '0'
    jp putChar64

DrawWord3_64:
    ld bc, 100
    call Div16
    ld a, h
    or l
    jr z, .under100
    ld a, l
    add a, '0'
    call putChar64
    ex de, hl
    ld a, l
    jr DrawByte2_64
.under100:
    push de
    ld a, ' '
    call putChar64
    pop de
    ex de, hl
    ld a, l
    cp 10
    jr nc, DrawByte2_64
    push af
    ld a, ' '
    call putChar64
    pop af
    jr DrawByte_64

DrawWordCompact64:
    ld bc, 100
    call Div16
    ld a, h
    or l
    jr z, .under100
    ld a, l
    add a, '0'
    call putChar64
    ex de, hl
    ld a, l
    jp DrawByte2_64
.under100:
    ex de, hl
    ld a, l
    jp DrawByte_64

DrawByte2_64:
    ld b, 0
.tens:
    cp 10
    jr c, .ones
    sub 10
    inc b
    jr .tens
.ones:
    push af
    ld a, b
    add a, '0'
    call putChar64
    pop af
    add a, '0'
    jp putChar64

font64_lut:
    db #00,#22,#44,#55,#66,#88,#AA,#CC,#EE,#FF
font64_packed:
    db #00,#00,#00,#55,#55,#05,#06,#60,#00,#06,#86,#86,#28,#58,#18,#61
    db #47,#56,#26,#26,#74,#25,#00,#00,#25,#55,#52,#52,#22,#25,#06,#28
    db #26,#02,#28,#22,#00,#02,#25,#00,#08,#00,#00,#00,#77,#11,#22,#55
    db #26,#68,#62,#27,#22,#28,#26,#12,#58,#81,#21,#62,#56,#68,#11,#85
    db #71,#17,#45,#76,#62,#81,#12,#22,#26,#26,#62,#26,#64,#17,#00,#50
    db #05,#02,#02,#25,#01,#25,#21,#00,#80,#80,#05,#21,#25,#26,#12,#02
    db #26,#88,#52,#26,#68,#66,#76,#76,#67,#45,#55,#54,#76,#66,#67,#85
    db #75,#58,#85,#75,#55,#26,#58,#62,#66,#86,#66,#82,#22,#28,#41,#11
    db #62,#66,#87,#66,#55,#55,#58,#68,#88,#66,#86,#66,#66,#26,#66,#62
    db #76,#67,#55,#26,#66,#74,#76,#67,#66,#45,#21,#62,#82,#22,#22,#66
    db #66,#68,#66,#66,#62,#66,#88,#82,#66,#26,#66,#66,#62,#22,#81,#22
    db #58,#75,#55,#57,#55,#22,#11,#72,#22,#27,#26,#00,#00,#00,#00,#09
    db #55,#20,#00,#07,#14,#64,#55,#76,#67,#04,#55,#54,#11,#46,#64,#02
    db #68,#54,#26,#57,#55,#46,#64,#17,#55,#76,#66,#20,#72,#28,#10,#41
    db #62,#55,#67,#66,#55,#55,#62,#06,#88,#66,#07,#66,#66,#02,#66,#62
    db #07,#67,#55,#04,#64,#11,#04,#55,#55,#04,#52,#17,#28,#22,#21,#06
    db #66,#68,#06,#66,#62,#06,#88,#82,#06,#26,#66,#06,#64,#17,#08,#12
    db #58,#42,#52,#24,#22,#22,#22,#00,#66,#00,#36,#00,#00,#88,#88,#88

msg_listening_on: db "IP:", 0
msg_destination: db "  > ", 0
msg_tilde: db "~", 0
msg_credit: db "(c) M.I. MONGE 2026", 0
msg_queue_header:
    db "NO  FILENAME                PROGRESS                SIZE    CRC", 0
msg_files: db "FILES ", 0
msg_files_unknown: db "--/--", 0
msg_completion_files = msg_files
msg_completion_fail: db " ERR ", 0
msg_completion_size: db "SIZE ", 0
msg_completion_time: db "TIME ", 0
msg_completion_time_max: db "99:59:59", 0
msg_completion_avg: db "AVG ", 0
msg_completion_speed_unit: db " KB/s", 0
msg_total_size: db "TOTAL SIZE: ", 0
msg_speed_label: db "Vel:", 0
msg_speed_unit: db "KB/s", 0
msg_eta_unknown: db "--:--", 0
msg_eta_label: db "ETA:", 0
msg_crc_pending = msg_files_unknown + 3
msg_crc_ok_short: db "OK", 0
msg_crc_fail_short: db "FAIL", 0

    endmodule
