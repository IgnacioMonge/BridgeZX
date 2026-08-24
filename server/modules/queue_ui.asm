    module Wifi

; =============================================================================
; QUEUE UI — 64-column file table based on the approved TAP mockup
; =============================================================================
QUEUE_FIRST_ROW = 6
QUEUE_VISIBLE_FILES = 11
QUEUE_INFO_ROW = 18
QUEUE_PROGRESS_ROW = 20
; Layout (font64 4px cols): the 3-digit index and marker use separate ULA
; cells, so changing the marker attribute can never recolour an index digit.
; NO 0-2 | gap 3 | marker 4-5 | NAME 6-29 (24) | gap 30-31
; PROGRESS 32-49 (18) | SIZE 52 | CRC 60
QUEUE_MARKER_CELL = 2
QUEUE_NAME_COL = 6
QUEUE_NAME_MAX = 24
QUEUE_MINIBAR_COL = 32
QUEUE_MINIBAR_BYTES = 9
QUEUE_MINIBAR_MAX_BLOCKS = QUEUE_MINIBAR_BYTES
QUEUE_MINIBAR_HEIGHT = 6
QUEUE_MINIBAR_PATTERN = #EE       ; two 3px bars with a 1px gap
ATTR_MINIBAR_PENDING = #01        ; dark blue ink on black
ATTR_MINIBAR_DONE = #44           ; bright green ink on black
ATTR_MINIBAR_HEAD = #46           ; bright yellow ink on black
; Align size values with header SIZE (col 52)
QUEUE_SIZE_COL = 52
QUEUE_CRC_COL = 60
QUEUE_MANIFEST_VERSION = 3
QUEUE_MANIFEST_HEADER_BYTES = 40
QUEUE_MANIFEST_ENTRY_BYTES = 8
QUEUE_MANIFEST_SIZE_BYTES = 6
QUEUE_MANIFEST_NAME_LEN_OFF = 7
INFO_COL_FILES = 4
INFO_COL_SIZE = 22
INFO_COL_VEL_LABEL = 35
INFO_COL_VEL_DIGITS = 39
INFO_COL_ETA_LABEL = 47
INFO_COL_ETA_DIGITS = 51
; Fixed completion fields: FILES 0-25 | SIZE 26-37 | TIME 38-52 | AVG 53-63.
COMPLETION_COL_FILES = 0
COMPLETION_COL_SIZE = 26
COMPLETION_COL_TIME = 38
COMPLETION_COL_AVG = 53
COMPLETION_SIZE_MAX = 7
font64_y: db 0
font64_col: db 0
font64_y_offset: db 0
font64_reduced: db 0
font64_addr: dw 0
queue_page_start: db 1
queue_page_end: db 1
; The table lists one line per file plus one per directory header, so a file's
; screen row no longer follows from its index. file_line[] is built once at
; manifest load (idle window) to keep the lookup O(1): QueueRowForIndex runs on
; every minibar refresh, and walking the manifest there would cost UART bytes.
QUEUE_MAX_FILES = 99
; Uninit RAM above the CRC table, not payload image: 100 zero bytes of table
; would not fit the Classic payload budget. dot.asm asserts it stays clear of
; the stack.
file_line = #E200
operation_state_base            = #E264
operation_state_active          = operation_state_base
operation_state_expected_close  = operation_state_active + 1
operation_state_expected_socket = operation_state_expected_close + 1
operation_state_final_manifest  = operation_state_expected_socket + 1
operation_state_op_id           = operation_state_final_manifest + 1
operation_state_global_files    = operation_state_op_id + 8
operation_state_next_offset     = operation_state_global_files + 2
operation_state_next_ordinal    = operation_state_next_offset + 2
operation_state_total_manifests = operation_state_next_ordinal + 2
operation_state_total_bytes     = operation_state_total_manifests + 2
operation_state_global_dirs     = operation_state_total_bytes + 4
operation_state_global_ascii    = operation_state_global_dirs + 2
operation_state_batch_base      = operation_state_global_ascii + 8
operation_state_processed       = operation_state_batch_base + 4
operation_state_ok              = operation_state_processed + 2
operation_state_failed          = operation_state_ok + 2
operation_state_end             = operation_state_failed + 2
; At most 99 files plus 99 directory headers and page-boundary padding occupy
; 20 visible pages. Cache one BRXQ record pointer per page so redraw never walks
; all previous variable-length entries.
QUEUE_MAX_PAGES                = 20
queue_page_ptrs                = operation_state_end
queue_page_ptrs_end            = queue_page_ptrs + QUEUE_MAX_PAGES * 2
ATTR_DIR_HEADER = #45           ; bright cyan ink on black
ATTR_MARKER_OK = #44            ; bright green
ATTR_MARKER_FAIL = #42          ; bright red
; Private font64 slot. This is a UI-only glyph ID, never a path character.
TREE_CORNER_CHAR = 127          ; DEL: rendered as lower-left box corner

queue_total_lines: db 0
queue_top_line: db 0
entry_dir_len: db 0
elide_max: db QUEUE_NAME_MAX
prev_dir_ptr: dw 0
prev_dir_len: db 0
queue_last_mini_blocks: db 255
qmb_row: db 0
queue_marker_idx: db 0
queue_manifest_loaded: db 0
queue_table_drawn: db 0
queue_lower_panel_drawn: db 0
queue_last_row_drawn: db 0
entry_failed: db 0
session_failed_files: db 0
completion_avg_kbs: dw 0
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
    cp 133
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
    add a, d
    ld d, a
    ld (font64_addr), de
    pop af

    sub 32
    ld e, a
    ld d, 0
    ld l, e
    ld h, d
    add hl, hl
    add hl, de
    ld de, font64_packed
    add hl, de
    ld a, (font64_reduced)
    or a
    jr nz, .reduced
    ld b, 3
.byteLoop:
    ld a, (hl)
    inc hl
    push hl
    push bc
    push af
    highNibbleA
    and #0F
    call draw64Nibble
    pop af
    and #0F
    call draw64Nibble
    pop bc
    pop hl
    djnz .byteLoop
    ret

; Derive a 3x5 glyph from the packed 3x6 source: keep rows 0,1,2,5 and
; OR rows 3+4. This preserves 0/8/G as distinct shapes without another font.
.reduced:
    ld b, 1
    call .byteLoop             ; rows 0 and 1; HL now points at rows 2/3
    ld a, (hl)
    inc hl
    push hl
    push af
    highNibbleA
    and #0F
    call draw64Nibble          ; row 2
    pop af
    and #0F
    call font64Lookup
    ld b, c                    ; row 3
    pop hl
    ld a, (hl)
    push af
    highNibbleA
    and #0F
    call font64Lookup          ; row 4
    ld a, b
    or c
    ld c, a
    call draw64Pattern         ; merged row 3+4
    pop af
    and #0F
    jp draw64Nibble            ; row 5

draw64Nibble:
    call font64Lookup

draw64Pattern:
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

font64Lookup:
    ld e, a
    ld d, 0
    ld hl, font64_lut
    add hl, de
    ld c, (hl)
    ret

font64NextScan:
    inc h
    ld a, h
    and 7
    ret nz
    ld a, l
    add a, #20
    ld l, a
    ret c
    ld a, h
    sub 8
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

; Status text lives on the left; disk usage owns the persistent right field.
; =============================================================================
; Top status band (rows 2-3)
; Row 2: status text LEFT + disk total/bar RIGHT (font64 col 44+)
; Row 3: lower 1px rule only
;
; IMPORTANT: every status update must wipe the FULL left field before paint,
; otherwise a shorter string leaves remnants of the previous one.
; =============================================================================
; Cells 0..21 = status field (font64 cols 0..43). Disk starts at col 44.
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
    ld hl, ipAddr
    call drawStr64At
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

DEST_NAME_MAX = 19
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
    or a
    sbc hl, de                    ; HL = length
    ld c, l
    ex de, hl                     ; HL = path start
    ld a, DEST_NAME_MAX
    ld (elide_max), a
    ld a, c
    call QueueDrawElidedName
QueueResetElideMax:
    ld a, QUEUE_NAME_MAX
    ld (elide_max), a
    ret

; Wipe the full left field while preserving the persistent disk field.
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

QueueEnsureTopChrome:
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
    ei
    ret

QueueDrawInitialShell:
    ; Lock top chrome before any "Initializing..." message.
    call QueueEnsureTopChrome
    call QueueResetShellState
    call QueueDrawStaticTable
    jp showStatusConnecting

QueueResetShellState:
    call OperationStateInit
    ld a, 1
    ld (queue_page_start), a
    ld (queue_page_end), a
    xor a
    ld (queue_top_line), a
    ld (queue_total_lines), a
    ld (queue_manifest_loaded), a
    ld (queue_table_drawn), a
    ld (queue_lower_panel_drawn), a
    ld (entry_failed), a
    ld (queue_marker_idx), a
    ld (session_failed_files), a
    ld (batch_curr), a
    ld (batch_total), a
    ld (update_mode), a
    ret

; Reset only the wire-local manifest after a completed non-final batch.
; Persistent operation totals/op_id remain in OperationState and are never
; touched by listener rearm or this local UI reset.
QueueResetLocalManifest:
    xor a
    ld (queue_manifest_loaded), a
    ld (entry_failed), a
    ld (queue_marker_idx), a
    ld (queue_total_lines), a
    ld (queue_top_line), a
    ld (batch_curr), a
    ld (batch_total), a
    ld (manifest_mode), a
    ld (file_opened), a
    ret

OperationStateInit:
    ld hl, operation_state_base
    ld de, operation_state_base + 1
    ld (hl), 0
    ld bc, operation_state_end - operation_state_base - 1
    ldir
    ret

; Z when every consumed file payload exactly reaches the operation-wide total.
OperationBytesComplete:
    ld hl, (session_bytes_lo)
    ld de, (operation_state_total_bytes)
    or a
    sbc hl, de
    ret nz
    ld hl, (session_bytes_hi)
    ld de, (operation_state_total_bytes + 2)
    or a
    sbc hl, de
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
    ld a, 1
    ld (queue_lower_panel_drawn), a
    ld a, 17 : call drawSeparatorRow   ; table footer — only during transfer
    call QueueDrawInfo
    jp DrawEmptyBar

QueueClearLowerPanel:
    xor a
    ld (queue_lower_panel_drawn), a
    ld de, (18 << 8) | 22
    call QueueClearRange
    jp Display.drawStatusSeparator

QueueDrawCompletionInfo:
    call QueuePrepareCompletionStats
    xor a
    ld (queue_lower_panel_drawn), a
    ; Keep both permanent separators. Remove only the completed global track;
    ; row 21 remains above the double-height terminal status.
    ld a, 20
    ld c, #47
    call QueueClearRow
    ld a, QUEUE_INFO_ROW
    ld c, #43
    call QueueClearRow
    ld a, QUEUE_INFO_ROW
    ld e, COMPLETION_COL_FILES
    ld hl, msg_completion_files
    call drawStr64At
    ld hl, (operation_state_processed)
    call DrawWord2Or3_64
    ld hl, msg_completion_dirs
    call putStr64
    ld hl, (operation_state_global_dirs)
    call DrawWord3Plus64
    ld hl, msg_completion_fail
    call putStr64
    ld hl, (operation_state_failed)
    call DrawWord2Or3_64
    ld a, QUEUE_INFO_ROW
    ld e, COMPLETION_COL_SIZE
    ld hl, msg_completion_size
    call drawStr64At
    ld hl, operation_state_global_ascii
    ld b, COMPLETION_SIZE_MAX
    call putStr64Max
    ld a, QUEUE_INFO_ROW
    ld e, COMPLETION_COL_TIME
    ld hl, msg_completion_time
    call drawStr64At
    call QueueDrawCompletionTime
    ld a, QUEUE_INFO_ROW
    ld e, COMPLETION_COL_AVG
    ld hl, msg_completion_avg
    call drawStr64At
    ld hl, (completion_avg_kbs)
    call DrawWordRight2_64
    ld hl, msg_completion_speed_unit
    jp putStr64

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
    ld a, h
    or l
    or d
    or e
    jp z, .rate_zero
    ld (calc_done_lo), hl
    ld (calc_done_hi), de

    ; Total bytes / total elapsed time. The denominator is time*1024,
    ; including the saved fractional ticks. This runs once after the batch,
    ; so a bounded 99-step subtract is smaller than a new 32/32 divider.
    ld hl, (session_elapsed_sec)
    ld de, (session_elapsed_sec_hi)
    ld a, h
    or l
    or d
    or e
    jr z, .seconds_scaled
    ld b, 10
.scale_seconds:
    add hl, hl
    rl e
    rl d
    jp c, .rate_min
    djnz .scale_seconds
.seconds_scaled:
    ld (calc_total_lo), hl
    ld (calc_total_hi), de

    ld a, (session_elapsed_ticks)
    or a
    jr z, .denominator_ready
    ld l, a
    ld h, 0
    ld b, 10
.scale_ticks:
    add hl, hl
    djnz .scale_ticks
    IFDEF NEXT_UART
    ld a, (stats_tick_hz)
    ELSE
    ld a, 50
    ENDIF
    or a
    jr z, .rate_max
    ld c, a
    ld b, 0
    ld d, 0
    ld e, a
    dec de
    add hl, de                  ; ceil(ticks * 1024 / tick_hz)
    call Div16
    ld bc, (calc_total_lo)
    add hl, bc
    ld (calc_total_lo), hl
    ld hl, (calc_total_hi)
    ld bc, 0
    adc hl, bc
    ld (calc_total_hi), hl
.denominator_ready:
    ld hl, (calc_total_lo)
    ld de, (calc_total_hi)
    ld a, h
    or l
    or d
    or e
    jr z, .rate_max
    ld bc, 0
.rate_loop:
    ld hl, (calc_done_hi)
    ld de, (calc_total_hi)
    or a
    sbc hl, de
    jr c, .rate_done
    jr nz, .rate_subtract
    ld hl, (calc_done_lo)
    ld de, (calc_total_lo)
    or a
    sbc hl, de
    jr c, .rate_done
.rate_subtract:
    ld hl, (calc_done_lo)
    ld de, (calc_total_lo)
    or a
    sbc hl, de
    ld (calc_done_lo), hl
    ld hl, (calc_done_hi)
    ld de, (calc_total_hi)
    sbc hl, de
    ld (calc_done_hi), hl
    inc bc
    ld a, c
    cp 99
    jr c, .rate_loop
    jr .rate_max
.rate_done:
    ld a, b
    or c
    jr z, .rate_min
    ld h, b
    ld l, c
.store_rate:
    ld (completion_avg_kbs), hl
    ret
.rate_max:
    ld hl, 99
    jr .store_rate
.rate_min:
    ld hl, 1
    jr .store_rate
.rate_zero:
    ld hl, 0
    jr .store_rate

QueueDrawInfo:
    ld a, QUEUE_INFO_ROW
    ld c, #43                   ; BRIGHT magenta ink, black paper
    call QueueClearRow
    call QueueDrawFileRange
    jp QueueDrawInfoSize

; Draw only the FILES range. Page transitions use this without disturbing the
; global SIZE/VEL/ETA fields or the operation-wide progress bar.
QueueDrawFileRange:
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_FILES
    ld hl, msg_footer_files
    call drawStr64At
    ld a, (batch_total)
    or a
    jr nz, .has_total
    ld hl, msg_files_unknown
    call putStr64
    jr .after_range
.has_total:
    ld a, (queue_page_start)
    call DrawGlobalIndexCompact
    ld a, '-'
    call putChar64
    ; Headers take rows too, so the page holds a variable number of files:
    ; QueueDrawManifestPage has already worked out the last one.
    ld a, (queue_page_end)
    call DrawGlobalIndexCompact
    ld a, '/'
    call putChar64
    ld hl, (operation_state_global_files)
    call DrawWord2Or3_64
.after_range:
    ret

QueueDrawPageInfo:
    ld a, #43
    ld (Display.currentAttr), a
    call QueueClearFooterFilesField
    ; The right scroll indicator occupies only the final two ULA cells.
    ld a, QUEUE_INFO_ROW
    ld e, 30
    ld c, 2
    call QueueClearRect8
    call QueueDrawFileRange
    jp QueueDrawScrollIndicators

; Spaces are intentionally transparent in drawChar64, so erase the FILES area
; directly. Eleven full ULA cells cover cols 0..21; SIZE starts at col 22.
QueueClearFooterFilesField:
    ld a, QUEUE_INFO_ROW
    ld e, 0
    ld c, 11
    jp QueueClearRect8

QueueDrawInfoSize:
    ld a, QUEUE_INFO_ROW
    ld e, INFO_COL_SIZE
    ld hl, msg_footer_size
    call drawStr64At
    ld a, (queue_manifest_loaded)
    or a
    jr z, .no_total
    ld hl, operation_state_global_ascii
    ld b, 8
    call putStr64Max
    jr .speed
.no_total:
    ld hl, msg_crc_pending
    call putStr64
.speed:
    ; Fixed footer groups never shift columns as values grow.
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

    ; --- speed: DDKB/s, saturated so the field never grows ---
    ld a, INFO_COL_VEL_DIGITS
    ld (font64_col), a
    ld a, (xfer_speed_kbs)
    cp 255
    jr z, .sp_unk
    or a
    jr z, .sp_subone
    cp 100
    jr c, .sp_draw
    ld a, 99
.sp_draw:
    call DrawByte2_64
    jr .sp_unit
.sp_unk:
    ld hl, msg_speed_unknown
    ld b, 2
    call putStr64Max
    jr .sp_unit
.sp_subone:
    ld hl, msg_speed_subone
    ld b, 2
    call putStr64Max
.sp_unit:
    ld hl, msg_speed_unit
    call putStr64

.eta_paint:
    ; Operation ETA is rendered in stable HH:MM:SS form.
    ld a, INFO_COL_ETA_DIGITS
    ld (font64_col), a
    ld a, (xfer_eta_hour)
    cp 255
    jr z, .eta_unk
    call DrawByte2_64
    ld a, ':'
    call putChar64
    ld a, (xfer_eta_min)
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
    ld a, (queue_top_line)
    or a
    jr z, .down
    gotoXY 41, QUEUE_INFO_ROW
    ld a, '}'
    call Display.putC
.down:
    ld a, (queue_top_line)
    add a, QUEUE_VISIBLE_FILES
    ld b, a
    ld a, (queue_total_lines)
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
    ; Autoupdate has no manifest row; draw its reserved LAIN leaf directly.
    ld a, QUEUE_NAME_COL
    ld (font64_col), a
    ld hl, fname_buf
    ld b, QUEUE_NAME_MAX
    call putStr64Max
    call QueueDrawMiniBar
    ld hl, msg_crc_pending
    jr QueuePrintCrcAtCol

QueueMarkCurrentOk:
    ld a, (operation_state_active)
    or a
    jr z, .ok_ui
    ld hl, operation_state_processed
    call OperationIncWord
    ld hl, operation_state_ok
    call OperationIncWord
.ok_ui:
    ld c, ATTR_MARKER_OK
    ld hl, msg_crc_ok_short
    jr QueueMarkCurrentDone

QueueMarkCurrentFail:
    ld a, (operation_state_active)
    or a
    jr z, .fail_ui
    ld hl, operation_state_processed
    call OperationIncWord
    ld hl, operation_state_failed
    call OperationIncWord
.fail_ui:
    ld hl, session_failed_files
    inc (hl)
    call QueueRememberCurrentFail
    ld c, ATTR_MARKER_FAIL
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

; Advance from one BRXQ v3 file entry to the next without copying the manifest.
QueueNextManifestEntry:
    ld de, QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, de
    ld e, (hl)
    inc hl
    ld d, 0
    add hl, de
    ret

; HL = BRXQ v3 file record. Populate its display fields.
QueueDecodeFileEntry:
    ld a, (hl)
    ld c, a
    and #7F
    ld (entry_idx), a
    ld a, c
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
    ret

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
    ld c, ATTR_MARKER_FAIL
    call QueueDrawResultMarkerAtRow
    xor a
    ld (queue_marker_idx), a
    ret

; Persist CRC failure in bit 7 of the manifest entry index (wire indices are 1..99).
QueueFindCurrentRecord:
    ld a, (queue_manifest_loaded)
    or a
    scf
    ret z
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    ld a, (queue_buf + 5)
    ld b, a
.scan:
    push hl
    ld a, (hl)
    and #7F
    ld c, a
    pop hl
    ld a, (batch_curr)
    cp c
    ret z
    call QueueNextManifestEntry
    djnz .scan
    scf
    ret

QueueRememberCurrentFail:
    call QueueFindCurrentRecord
    ret c
    ; Bit 7 of the local index byte is the in-memory content-failure marker.
    set 7, (hl)
    ret

; Locate name for batch_curr in the loaded manifest.
; Out: Cy=0 HL=name bytes, B=name_len; Cy=1 not found / no manifest.
QueueFindCurrentName:
    call QueueFindCurrentRecord
    ret c
    call QueueDecodeFileEntry
    ld hl, (entry_name_ptr)
    ld a, (entry_name_len)
    ld b, a
    or a
    ret

; HL = name bytes, B = length. Out: C = bytes up to and including the last '/',
; 0 for a root-level leaf. HL and B preserved.
QueueDirLen:
    push hl
    push bc
    ld c, 0                     ; best separator position so far
    ld d, 0                     ; bytes scanned
.qdl_scan:
    ld a, b
    or a
    jr z, .qdl_done
    ld a, (hl)
    inc hl
    dec b
    inc d
    cp '/'
    jr nz, .qdl_scan
    ld c, d
    jr .qdl_scan
.qdl_done:
    ld a, c
    pop bc
    pop hl
    ld c, a
    ret

; HL = path bytes, B = length. Out: HL/B narrowed to the last component and
; C = number of parent separators. The count drives bounded tree indentation.
QueuePathLeafDepth:
    push hl
    push bc
    ld c, 0                     ; parent separators
    ld d, 0                     ; offset just after the last separator
    ld e, 0                     ; bytes scanned
.qpld_scan:
    ld a, b
    or a
    jr z, .qpld_done
    ld a, (hl)
    inc hl
    dec b
    inc e
    cp '/'
    jr nz, .qpld_scan
    ld d, e
    inc c
    jr .qpld_scan
.qpld_done:
    pop af                      ; A = original B; keep depth in C
    pop hl
    sub d
    ld b, a                     ; leaf length
    ld e, d
    ld d, 0
    add hl, de                  ; leaf start
    ret

; HL = name bytes, C = directory length. Z=1 when it equals the previous
; entry's directory. Compares by content, never by position: the manifest
; comes off the wire and a client that interleaves directories only costs a
; repeated header, never a wrong row.
QueueSameDirAsPrev:
    push hl
    push bc
    push de
    ld a, (prev_dir_len)
    cp c
    jr nz, .qsd_diff
    or a
    jr z, .qsd_same             ; both root level
    ld de, (prev_dir_ptr)
    ld b, c
.qsd_cmp:
    ld a, (de)
    cp (hl)
    jr nz, .qsd_diff
    inc hl
    inc de
    djnz .qsd_cmp
.qsd_same:
    pop de
    pop bc
    pop hl
    xor a
    ret
.qsd_diff:
    pop de
    pop bc
    pop hl
    or 1
    ret

; Remember HL/C as the directory the next entry is compared against.
QueueRememberDir:
    ld (prev_dir_ptr), hl
    ld a, c
    ld (prev_dir_len), a
    ret

; Assign a display line to every file, counting one extra line per directory
; header. Runs once, from QueueLoadManifest, while the client waits for the ACK.
QueueBuildLineTable:
    ld hl, queue_page_ptrs
    ld de, queue_page_ptrs + 1
    ld (hl), 0
    ld bc, queue_page_ptrs_end - queue_page_ptrs - 1
    ldir
    xor a
    ld (prev_dir_len), a
    ld (queue_total_lines), a
    ld a, (queue_buf + 5)
    or a
    ret z
    ld (queue_parse_remaining), a
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    ld ix, file_line + 1
.qblt_loop:
    push hl
    call QueueDecodeFileEntry
    ld hl, (entry_name_ptr)
    ld a, (entry_name_len)
    ld b, a
    call QueueDirLen            ; C = directory length
    call QueueSameDirAsPrev
    jr z, .qblt_same_dir
    call QueueRememberDir
    ld a, c
    or a
    jr z, .qblt_same_dir        ; root-level files carry no header
    ld a, (queue_total_lines)
.qblt_page_mod:
    cp QUEUE_VISIBLE_FILES
    jr c, .qblt_page_pos
    sub QUEUE_VISIBLE_FILES
    jr .qblt_page_mod
.qblt_page_pos:
    cp QUEUE_VISIBLE_FILES - 1
    jr nz, .qblt_add_header
    ld a, (queue_total_lines)    ; keep header and first file on one page
    inc a
    ld (queue_total_lines), a
.qblt_add_header:
    ld a, (queue_total_lines)
    inc a
    ld (queue_total_lines), a
.qblt_same_dir:
    ld a, (queue_total_lines)
    ld b, a
    ld (ix+0), a
    inc ix
    inc a
    ld (queue_total_lines), a
    pop hl
    ld a, b
    call QueueCachePagePointer
    call QueueNextManifestEntry
    ld a, (queue_parse_remaining)
    dec a
    ld (queue_parse_remaining), a
    jr nz, .qblt_loop
    ret

; A=display line, HL=record pointer. Store the first record for its page.
QueueCachePagePointer:
    push bc
    push de
    push hl
    ld d, h
    ld e, l
    call QueuePageIndex
    jr nc, .done
    add a, a
    ld c, a
    ld b, 0
    ld hl, queue_page_ptrs
    add hl, bc
    ld a, (hl)
    inc hl
    or (hl)
    dec hl
    jr nz, .done
    ld (hl), e
    inc hl
    ld (hl), d
.done:
    pop hl
    pop de
    pop bc
    ret

; A=display line. Out: A=page index, C=page index, carry if in range.
QueuePageIndex:
    ld c, 0
.page:
    cp QUEUE_VISIBLE_FILES
    jr c, .index
    sub QUEUE_VISIBLE_FILES
    inc c
    jr .page
.index:
    ld a, c
    cp QUEUE_MAX_PAGES
    ret

; A = file index (1..99). Out: A = display line.
QueueLineForIndex:
    ld e, a
    ld a, (queue_manifest_loaded)
    or a
    ld a, e
    jr nz, .manifest
    dec a                       ; control-transfer line = file index - 1
    ret
.manifest:
    push hl
    ld l, a
    ld h, 0
    ld de, file_line
    add hl, de
    ld a, (hl)
    pop hl
    ret

; A = display line. Out: A = screen row, or Cy=1 when off the current page.
QueueRowForLineVisible:
    call QueueLineOffsetFromTop
    ret c
    cp QUEUE_VISIBLE_FILES
    jr nc, .qrlv_hidden
    add a, QUEUE_FIRST_ROW
    or a
    ret
.qrlv_hidden:
    scf
    ret

; A=display line. Out: A=line offset from current page, carry if before it.
QueueLineOffsetFromTop:
    ld b, a
    ld a, (queue_top_line)
    ld c, a
    ld a, b
    sub c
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
    ld e, QUEUE_MARKER_CELL
    ld c, 1
    call QueueClearRect8
    pop hl
    pop de
    pop bc
    ret

; A=row. Draw the filled yellow active circle. Successful completion retains
; the exact bitmap and changes only its attribute to green.
QueueDrawActiveMarkerAtRow:
    push af
    ld hl, queue_result_marker_bitmap
    pop af
    ld d, a
    ld e, QUEUE_MARKER_CELL
    call Display.findAddr
    ld b, 8
    jp QueueCopyMarkerBitmap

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
    ld e, QUEUE_MARKER_CELL
    call QueueSetAttrCellAtRow
    pop af
    ; QueueMarkCurrentDone paints OK/FAIL next and relies on this text cursor.
    ld (font64_y), a
    ld d, a
    xor a
    ld (font64_y_offset), a
    ld e, QUEUE_MARKER_CELL
    call Display.findAddr
    ld hl, queue_result_marker_bitmap
    ld b, 8
QueueCopyMarkerBitmap:
.copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc d
    djnz .copy
    ret

queue_result_marker_bitmap:
    ; One pixel left within its own ULA cell. Crossing the cell boundary would
    ; force the marker attribute onto the final index digit on classic hardware.
    db #00, #00, #60, #F0, #F0, #60, #00, #00

; A=row, C=attribute. FAIL spans both CRC cells; OK leaves the second blank.
QueueSetCrcAttrAtRow:
    push af
    ld e, QUEUE_CRC_COL / 2
    call QueueSetAttrCellAtRow
    pop af
    ld e, QUEUE_CRC_COL / 2 + 1
    jr QueueSetAttrCellAtRow

; Pages are fixed blocks of QUEUE_VISIBLE_FILES *lines*, so a directory header
; travels with the files it introduces.
QueueEnsureCurrentPage:
    ld a, (batch_curr)
    or a
    ret z
    call QueueLineForIndex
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
    ld hl, queue_top_line
    cp (hl)
    ret z
    ld (hl), a
    call QueueDrawManifestPage
    call QueueClearPagePaddingRow
    call QueueClearUnusedPageRows
    jp QueueDrawPageInfo

; Only a full page can end in the padding inserted to keep a directory header
; with its first file. Avoid clearing row 16 twice when real content occupies it.
QueueClearPagePaddingRow:
    ld a, (queue_total_lines)
    call QueueLineOffsetFromTop
    cp QUEUE_VISIBLE_FILES
    ret c
    ld a, (queue_last_row_drawn)
    or a
    ret nz
    ld a, QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES - 1
    ld c, #47
    jp QueueClearRow

; Clear table rows not covered by the current page's files (last page only).
QueueClearUnusedPageRows:
    ld a, (queue_total_lines)
    or a
    ret z
    call QueueLineOffsetFromTop ; lines left from the top of this page
    ret c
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

; Correlate the fixed BRXQ v3 header. Carry rejects malformed/mismatched state.
OperationStateAcceptManifest:
    ld hl, queue_buf + 18
    ld b, 8
    xor a
.opid_nonzero:
    or (hl)
    inc hl
    djnz .opid_nonzero
    jp z, .reject

    ld hl, (queue_buf + 26)       ; global files
    ld a, h
    or l
    jp z, .reject
    ld de, 1000
    or a
    sbc hl, de
    jp nc, .reject                ; protocol/UI global limit is 999 files
    ld hl, (queue_buf + 28)       ; offset + local N
    ld a, (queue_buf + 5)
    ld c, a
    ld b, 0
    add hl, bc
    jp c, .reject
    push hl                       ; end offset
    ld de, (queue_buf + 26)
    or a
    sbc hl, de
    jr c, .range_ok
    jr z, .range_ok
    pop hl
    jp .reject
.range_ok:
    pop hl
    push hl

    ld hl, (queue_buf + 30)       ; 1 <= ordinal <= total manifests
    ld a, h
    or l
    jp z, .reject_pop
    ld de, (queue_buf + 32)
    ld a, d
    or e
    jp z, .reject_pop
    ; A valid partition cannot contain more manifests than files, and its
    ; manifest count must have enough 99-file slots for the global total.
    ld hl, (queue_buf + 32)
    ld de, (queue_buf + 26)
    or a
    sbc hl, de
    jr c, .manifest_count_max_ok
    jr z, .manifest_count_max_ok
    jp .reject_pop
.manifest_count_max_ok:
    ld hl, (queue_buf + 26)
    ld b, 0
.manifest_count_min_loop:
    inc b
    ld de, 99
    or a
    sbc hl, de
    jr c, .manifest_count_min_ready
    jr z, .manifest_count_min_ready
    jr .manifest_count_min_loop
.manifest_count_min_ready:
    ld hl, (queue_buf + 32)
    ld a, h
    or a
    jr nz, .manifest_count_ok
    ld a, l
    cp b
    jp c, .reject_pop
.manifest_count_ok:
    ld hl, (queue_buf + 30)
    ld de, (queue_buf + 32)
    or a
    sbc hl, de
    jr c, .ordinal_ok
    jr z, .ordinal_ok
    jp .reject_pop
.ordinal_ok:
    ld hl, (queue_buf + 30)
    or a
    sbc hl, de
    pop hl                        ; end offset
    jr nz, .not_final_shape
    ld de, (queue_buf + 26)
    or a
    sbc hl, de
    jp nz, .reject
    jr .shape_ok
.not_final_shape:
    ld de, (queue_buf + 26)
    or a
    sbc hl, de
    jp nc, .reject
.shape_ok:
    ; local bytes (u32 @6) <= global bytes (u32 @34).
    ld hl, (queue_buf + 8)
    ld de, (queue_buf + 36)
    or a
    sbc hl, de
    jr c, .bytes_ok
    jp nz, .reject
    ld hl, (queue_buf + 6)
    ld de, (queue_buf + 34)
    or a
    sbc hl, de
    jr c, .bytes_ok
    jr z, .bytes_ok
    jp .reject
.bytes_ok:
    ld a, (operation_state_active)
    or a
    jr nz, .continuation
    ld hl, (queue_buf + 28)
    ld a, h
    or l
    jp nz, .reject
    ld hl, (queue_buf + 30)
    dec hl
    ld a, h
    or l
    jp nz, .reject
    ; A newly accepted operation must start unknown. Continuations and files
    ; within the same operation deliberately retain the last valid rate.
    call ResetTransferStats
    ld hl, queue_buf + 18
    ld de, operation_state_op_id
    ld bc, 8
    ldir
    ld hl, (queue_buf + 26) : ld (operation_state_global_files), hl
    ld hl, (queue_buf + 32) : ld (operation_state_total_manifests), hl
    ld hl, (queue_buf + 34) : ld (operation_state_total_bytes), hl
    ld hl, (queue_buf + 36) : ld (operation_state_total_bytes + 2), hl
    ld hl, (queue_buf + 38) : ld (operation_state_global_dirs), hl
    ld hl, queue_buf + 10
    ld de, operation_state_global_ascii
    ld bc, 8
    ldir
    xor a
    ld (session_failed_files), a
    ld hl, 0
    ld (session_bytes_lo), hl
    ld (session_bytes_hi), hl
    ld (operation_state_processed), hl
    ld (operation_state_ok), hl
    ld (operation_state_failed), hl
    inc a
    ld (operation_state_active), a
    jr .accepted
.continuation:
    ld hl, queue_buf + 18
    ld de, operation_state_op_id
    ld b, 8
.cmp_opid:
    ld a, (de)
    cp (hl)
    jp nz, .reject
    inc hl
    inc de
    djnz .cmp_opid
    ld hl, (queue_buf + 26) : ld de, (operation_state_global_files) : or a : sbc hl, de : jp nz, .reject
    ld hl, (queue_buf + 28) : ld de, (operation_state_next_offset) : or a : sbc hl, de : jp nz, .reject
    ld hl, (queue_buf + 30) : ld de, (operation_state_next_ordinal) : or a : sbc hl, de : jp nz, .reject
    ld hl, (queue_buf + 32) : ld de, (operation_state_total_manifests) : or a : sbc hl, de : jp nz, .reject
    ld hl, (queue_buf + 34) : ld de, (operation_state_total_bytes) : or a : sbc hl, de : jp nz, .reject
    ld hl, (queue_buf + 36) : ld de, (operation_state_total_bytes + 2) : or a : sbc hl, de : jp nz, .reject
    ld hl, (queue_buf + 38) : ld de, (operation_state_global_dirs) : or a : sbc hl, de : jp nz, .reject
    ld hl, queue_buf + 10
    ld de, operation_state_global_ascii
    ld b, 8
.cmp_global_ascii:
    ld a, (de)
    cp (hl)
    jp nz, .reject
    inc hl
    inc de
    djnz .cmp_global_ascii
.accepted:
    ld hl, (queue_buf + 28)
    ld a, (queue_buf + 5)
    ld c, a
    ld b, 0
    add hl, bc
    ld (operation_state_next_offset), hl
    ld hl, (queue_buf + 30)
    inc hl
    ld (operation_state_next_ordinal), hl
    dec hl
    ld de, (queue_buf + 32)
    or a
    sbc hl, de
    ld a, 0
    jr nz, .store_final
    inc a
.store_final:
    ld (operation_state_final_manifest), a
    ld hl, (session_bytes_lo) : ld (operation_state_batch_base), hl
    ld hl, (session_bytes_hi) : ld (operation_state_batch_base + 2), hl
    or a
    ret
.reject_pop:
    pop hl
.reject:
    scf
    ret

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
    ld a, (hl)
    cp QUEUE_MANIFEST_VERSION
    jp nz, .bad
    inc hl
    ld a, (hl)
    or a
    jp z, .bad
    cp 100
    jp nc, .bad
    ld b, a
    ld a, (batch_total)
    cp b
    jp nz, .bad

    ld a, b
    ld (queue_parse_remaining), a
    call EsxDOS.getCurrentDir
    jp c, .bad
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
    cp MAX_REL_PATH + 1
    jr nc, .bad
    ld c, a
    inc hl
    push hl
    ld b, 0
    add hl, bc
    ld de, (manifest_ptr)
    or a
    sbc hl, de
    pop hl
    jr c, .name_bounded
    jr nz, .bad
.name_bounded:
    push hl                         ; validated name start
    push bc                         ; C = name length
    ld b, c
    call EsxDOS.buildPathBuf
    ld hl, @EsxDOS.path_buf
    ld (@EsxDOS.open_path), hl
    call nc, EsxDOS.checkProtectedPath
    pop bc
    pop hl
    jr c, .bad
    ld b, 0
    add hl, bc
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

    ; BRXQ v3 operation metadata is accepted only after the complete body and
    ; CRC have been bounded; mismatched continuation metadata leaves the
    ; persistent operation untouched and reports failure to the caller.
    call OperationStateAcceptManifest
    jr c, .bad

    jr QueueManifestReady
.bad:
    scf
    ret

QueueManifestReady:
    xor a
    ld (entry_failed), a
    ld (queue_marker_idx), a
    ld (queue_top_line), a
    ld a, 1
    ld (queue_manifest_loaded), a
    ld (queue_page_start), a
    ld (queue_page_end), a
    call QueueBuildLineTable
    or a
    ret

; Publish a fully validated/prepared manifest in one local repaint. Static
; chrome and the global progress track survive correlated continuations.
QueueCommitManifestView:
    call QueueDrawStaticTable
    call QueueDrawManifestPage
    call QueueClearPagePaddingRow
    call QueueClearUnusedPageRows
    ld a, (queue_lower_panel_drawn)
    or a
    jp z, QueueDrawLowerPanel
    jp QueueDrawInfo

QueueDrawManifestPage:
    ld a, (queue_manifest_loaded)
    or a
    ret z
    xor a
    ld (prev_dir_len), a        ; header state restarts with the walk
    ld (queue_page_start), a    ; 0 until the first visible entry is drawn
    ld (queue_last_row_drawn), a
    call QueueLoadPagePointer
    ld a, (hl)
    and #7F
    ld c, a
    ld a, (queue_buf + 5)
    sub c
    inc a
    ld (queue_parse_remaining), a
.loop:
    ld a, (queue_parse_remaining)
    or a
    jr z, .page_done
    dec a
    ld (queue_parse_remaining), a

    ; Cached pages are contiguous. Once the next file line lies below the
    ; visible page, every later entry is also invisible and parsing can stop.
    ld a, (hl)
    and #7F
    call QueueLineForIndex
    ld b, a
    ld a, (queue_top_line)
    add a, QUEUE_VISIBLE_FILES
    cp b
    jr z, .page_done
    jr c, .page_done

    push hl
    call QueueDecodeFileEntry
    call QueueMaybeDrawDirHeader
    ld a, (entry_idx)
    call QueueVisibleRowForIndex
    jr c, .skip_draw
    ld (entry_row), a
    call QueueDrawManifestEntry
    ; The page holds a variable number of files, so the "FILES nn-nn/nn"
    ; readout and the scroll arrows take their range from what was drawn.
    ld a, (queue_page_start)
    or a
    jr nz, .page_end
    ld a, (entry_idx)
    ld (queue_page_start), a
.page_end:
    ld a, (entry_idx)
    ld (queue_page_end), a
.skip_draw:
    pop hl
    call QueueNextManifestEntry
.next_entry:
    jr .loop

.page_done:
    ld a, (queue_page_start)
    or a
    ret nz
    ld a, 1                     ; nothing visible: keep the readout sane
    ld (queue_page_start), a
    ld (queue_page_end), a
    ret

; Return the first variable-length BRXQ record for queue_top_line's page.
QueueLoadPagePointer:
    ld a, (queue_top_line)
    call QueuePageIndex
    jr nc, .fallback
    add a, a
    ld e, a
    ld d, 0
    ld hl, queue_page_ptrs
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld a, d
    or e
    jr z, .fallback
    ex de, hl
    ret
.fallback:
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    ret

QueueVisibleRowForIndex:
    call QueueLineForIndex
    jp QueueRowForLineVisible

; Draw the selected file name from its BRXQ v3 path.
QueueDrawEntryName:
    ld hl, (entry_name_ptr)
    ld a, (entry_name_len)
    ld b, a
    jp QueueDrawLeafIndented

; HL = full path bytes, B = length. Draw the leaf aligned with the first
; character of its directory header. The box connector and file-state circle
; already distinguish their types, so no extra child column is needed.
QueueDrawLeafIndented:
    call QueuePathLeafDepth
QueueDrawLeafAtDepth:
    ld a, c
    cp 4
    jr c, .qdli_depth_ok
    ld a, 3
.qdli_depth_ok:
    or a
    jr z, .qdli_parent_depth
    dec a                       ; separators -> parent header depth
.qdli_parent_depth:
    ld c, a                     ; bounded indentation
    add a, QUEUE_NAME_COL
    ld (font64_col), a
    ld a, QUEUE_NAME_MAX
    sub c
    ld (elide_max), a
    ld a, b
    call QueueDrawMiddleName
    jp QueueResetElideMax

; HL = bytes, A = length. Draw at most (elide_max) chars. Long names keep a
; balanced prefix and suffix around "...", so both identity and extension
; remain visible (for example "Dustin con...largo.tap").
QueueDrawMiddleName:
    ld c, a                     ; C = full length
    ld a, (elide_max)
    cp c
    jr nc, .qdmn_whole
    sub 3                       ; visible name bytes around "..."
    ld b, a
    srl a                       ; floor half = tail length
    ld e, a
    ld a, c
    sub e                       ; offset of the tail from the name start
    ld c, e                     ; preserve tail length across both draws
    ld e, a
    ld d, 0
    push hl
    add hl, de
    ex (sp), hl                 ; HL=start; stack=tail pointer
    ld a, b
    sub c                       ; ceil half = prefix length
    ld b, a
    call putStr64Max
    ld hl, msg_ellipsis
    call putStr64
    pop hl
    ld b, c
    jp putStr64Max
.qdmn_whole:
    ld b, c
    jp putStr64Max

; HL = bytes, A = length. Draw at most (elide_max) chars, keeping the tail: a
; long path shows '~' plus its last whole components, so the part that
; identifies it is never the part that gets cut. Used by the destination line.
QueueDrawElidedName:
    ld c, a                     ; C = length
    ld a, (elide_max)
    cp c
    jr nc, .qden_whole
    dec a
    ld b, a                     ; B = chars kept after the '~'
    ld a, c
    sub b                       ; bytes to drop from the head
    IFDEF NEXT_UART
        add hl, a
    ELSE
        ld e, a
        ld d, 0
        add hl, de
    ENDIF
    push hl
.qden_sep:
    ld a, (hl)
    cp '/'
    jr z, .qden_snapped
    inc hl
    djnz .qden_sep
    pop hl                      ; no separator in the tail: draw it raw
    ld a, (elide_max)
    dec a
    ld b, a
    jr .qden_tail
.qden_snapped:
    pop de                      ; discard the un-snapped tail; B is bytes left
.qden_tail:
    push hl
    ld a, '~'
    call putChar64              ; unlike putStr64, preserves the exact B bound
    pop hl
    jp putStr64Max
.qden_whole:
    ld b, c
    jp putStr64Max

; Draw the directory header for the current entry when its directory differs
; from the previous one. Reads entry_name_ptr / entry_name_len / entry_idx.
QueueMaybeDrawDirHeader:
    ld hl, (entry_name_ptr)
    ld a, (entry_name_len)
    ld b, a
    call QueueDirLen
    call QueueSameDirAsPrev
    ret z
    call QueueRememberDir
    ld a, c
    ld (entry_dir_len), a
    or a
    ret z                       ; root-level files carry no header
    ld a, (entry_idx)
    call QueueLineForIndex
    dec a                       ; the header owns the line above the file
    call QueueRowForLineVisible
    ret c
    cp QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES - 1
    jr nz, .qmdh_row_ready
    push af
    ld a, 1
    ld (queue_last_row_drawn), a
    pop af
.qmdh_row_ready:
    push af
    ld c, ATTR_DIR_HEADER
    call QueueClearRow
    pop af
    ld (font64_y), a
    ld hl, (entry_name_ptr)
    ld a, (entry_dir_len)
    dec a                       ; drop the trailing '/'
    ld b, a
    call QueuePathLeafDepth
    ld a, c
    cp 3
    jr c, .qmdh_depth_ok
    ld a, 2                     ; cap visible indentation at three levels
.qmdh_depth_ok:
    push af                      ; preserve bounded depth while drawing the corner
    ld c, a
    add a, QUEUE_NAME_COL - 1   ; name begins at QUEUE_NAME_COL after corner
    ld (font64_col), a
    push hl                     ; putChar64 uses HL for font64_col
    ld a, TREE_CORNER_CHAR
    call putChar64
    pop hl
    pop af
    ld c, a
    ld a, QUEUE_NAME_MAX
    sub c
    ld (elide_max), a
    ld a, b
    call QueueDrawMiddleName
    jp QueueResetElideMax

QueueDrawManifestEntry:
    call QueueAttrForEntry
    ld c, a
    ld a, (entry_row)
    cp QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES - 1
    jr nz, .entry_row_ready
    push af
    ld a, 1
    ld (queue_last_row_drawn), a
    pop af
.entry_row_ready:
    call QueueClearRow
    ld a, (entry_row)
    ld (font64_y), a
    xor a
    ld (font64_col), a
    ld a, (entry_idx)
    call DrawGlobalIndex3
    ; Active marker/minibar are painted by QueueDrawCurrentFile after a page redraw.
    call QueueDrawEntryName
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
    jr nz, .white
.current:
    ld a, #46
    ret
.white:
    ld a, #47
    ret

QueueRowForIndex:
    call QueueLineForIndex
    call QueueLineOffsetFromTop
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

; Per-file PROGRESS minibar: 9 ULA cells, two 3x6 bars per cell.
; Pending cells are dark blue, completed cells bright green, and the next
; cell is a two-bar bright-yellow head. Pixels never mix colors in one cell.
QueueDrawMiniBar:
    ld a, (batch_curr)
    or a
    ret z
    call QueueRowForIndex
    ld (qmb_row), a
QueueDrawMiniBarCached:
    call QueueCalcMiniBlocks
    ld hl, queue_last_mini_blocks
    ld c, (hl)
    cp c
    ret z

    ld b, a                      ; completed cells, 0..9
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

; A=row, B=completed cells (0..9). One pass avoids transient recoloring.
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
    ; If done >= total, remove the head and leave all 9 cells green.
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
    ; 65535/9 = 7281: shift until done*9 fits in 16 bits.
    ld hl, (calc_total_hi)
    ld a, h
    or l
    jr nz, .shift
    ld hl, (calc_total_lo)
    ld de, 7282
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
    ; blocks = done * 9 / total.
    ld hl, (calc_done_lo)
    push bc
    ld d, h
    ld e, l
    add hl, hl                  ; *2
    add hl, hl                  ; *4
    add hl, hl                  ; *8
    add hl, de                  ; *9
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
    jp nc, DrawByte2_64
    add a, '0'
    jp putChar64

; Increment a persistent little-endian u16 counter at HL.
OperationIncWord:
    inc (hl)
    ret nz
    inc hl
    inc (hl)
    ret

; A=wire-local 1-based file index. Draw operation-global DDD without changing
; any local queue navigation or manifest lookup state.
DrawGlobalIndex3:
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    jp DrawWord3_64

; Footer-only compact global index. Rows keep their fixed three-column form,
; while ranges below 100 remain the original XX-XX/XX presentation.
DrawGlobalIndexCompact:
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de

DrawWord2Or3_64:
    ld a, h
    or a
    jr nz, DrawWord3_64
    ld a, l
    cp 100
    jr nc, DrawWord3_64
    jp DrawByte2_64

; HL=0..999. Keep three columns: " 00".." 99", then "100".."999".
DrawWord3_64:
    ld b, 0
    ld de, 100
.hundreds_loop:
    or a
    sbc hl, de
    jr c, .hundreds_done
    inc b
    jr .hundreds_loop
.hundreds_done:
    add hl, de
    ld a, b
    or a
    jr nz, .hundreds
    ld a, ' '
    jr .draw_hundreds
.hundreds:
    add a, '0'
.draw_hundreds:
    push hl
    call putChar64
    pop hl
    ld a, l
    jp DrawByte2_64

; HL=directory count. Values <1000 stay compact; larger values use the sentinel.
DrawWord3Plus64:
    ld de, 1000
    or a
    sbc hl, de
    jr nc, .saturated
    add hl, de
    jp DrawWord2Or3_64
.saturated:
    ld hl, msg_999_plus
    jp putStr64

; HL=0..99. Right-align compact decimal text in one static two-column field.
DrawWordRight2_64:
    ld a, l
    cp 10
    jr nc, DrawByte2_64
    push af
    ld a, ' '
    call putChar64
    pop af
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
    ; Private UI glyph: code 127 = lower-left corner.
    db #58,#42,#52,#24,#78,#99,#90,#00,#66,#00,#36,#00,#00,#55,#58,#00
    ; Disk usage boxes: full, 3/4, 1/2, 1/4, empty; filled bottom-up.
    db #88,#88,#88,#86,#88,#88,#86,#68,#88,#86,#66,#88,#86,#66,#68
msg_destination: db "  > ", 0
; Intentional adjacency: the continuation status renders "CRC fail - next...".
msg_status_crc_cont: db "CRC fail - next"
msg_ellipsis: db "...", 0
msg_queue_header:
    db "No.   NAME                      PROGRESS            SIZE    CRC", 0
msg_footer_files: db "FILES ", 0
msg_files_unknown: db "--/--", 0
msg_completion_files = msg_footer_files
msg_completion_dirs: db " DIR ", 0
msg_completion_fail: db " ERR ", 0
msg_completion_size: db "SIZE ", 0
msg_completion_time: db "TIME ", 0
msg_completion_time_max: db "99:59:59", 0
msg_completion_avg: db "AVG ", 0
msg_completion_speed_unit: db " KB/s", 0
msg_999_plus: db "999+", 0
msg_footer_size = msg_completion_size
msg_speed_label: db "VEL ", 0
msg_speed_unit = msg_completion_speed_unit + 1
msg_speed_unknown = msg_files_unknown + 3
msg_speed_subone: db "<1", 0
msg_eta_unknown: db "--:--:--", 0
msg_eta_label: db "ETA ", 0
msg_crc_pending = msg_files_unknown + 3
msg_crc_ok_short: db "OK", 0
msg_crc_fail_short: db "FAIL", 0

    endmodule
