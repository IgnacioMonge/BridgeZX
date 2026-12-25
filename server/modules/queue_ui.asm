    module UI

; =============================================================================
; QUEUE UI — 64-column file table based on the approved TAP mockup
; =============================================================================
QUEUE_FIRST_ROW = 6
    IFDEF NEXT_UART
; Layer 2 draws eight 12-pixel list lines over ULA rows 6-16 (next_l2drv.asm).
QUEUE_VISIBLE_FILES = 8
QUEUE_INFO_ROW = 17
    ELSE
; Each white rule has an attribute row of its own: 16, 18 and 21.
QUEUE_VISIBLE_FILES = 10
QUEUE_INFO_ROW = 17
    ENDIF
SCROLL_BITMAP = #4000 + ((QUEUE_INFO_ROW & 24) << 8) + ((QUEUE_INFO_ROW & 7) << 5)
    IFDEF NEXT_UART
SCROLL_SCAN = SCROLL_BITMAP + 4 * 256
    ELSE
SCROLL_SCAN = SCROLL_BITMAP + 2 * 256
    ENDIF
    IFDEF NEXT_UART
QUEUE_PROGRESS_ROW = 20
    ELSE
QUEUE_PROGRESS_ROW = 19
    ENDIF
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
    IFDEF NEXT_UART
QUEUE_FILL_BLOCKS = 254           ; Layer 2 fill end; 255 forces a repaint
QUEUE_FILL_NORM = 256
    ELSE
QUEUE_FILL_BLOCKS = QUEUE_MINIBAR_MAX_BLOCKS
QUEUE_FILL_NORM = 7282            ; 65535/9: done*9 fits in 16 bits
    ENDIF
; Align size values with header SIZE (col 52)
QUEUE_SIZE_COL = 52
QUEUE_CRC_COL = 60
    endmodule
    module Wifi
QUEUE_MANIFEST_VERSION = 3
QUEUE_MANIFEST_HEADER_BYTES = 40
QUEUE_MANIFEST_ENTRY_BYTES = 8
QUEUE_MANIFEST_SIZE_BYTES = 6
QUEUE_MANIFEST_NAME_LEN_OFF = 7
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
operation_state_wire_bytes      = operation_state_failed + 2
    IFDEF NEXT_UART
operation_state_rate_bytes      = operation_state_wire_bytes + 4
    ELSE
operation_state_rx_ticks        = operation_state_wire_bytes + 4 ; rx_ticks of the finished files
    ENDIF
operation_state_end             = operation_state_wire_bytes + 8
    endmodule
    module UI
INFO_COL_FILES = 4
INFO_COL_SIZE = 22
INFO_COL_VEL_LABEL = 35
INFO_COL_VEL_DIGITS = 39
    IFDEF NEXT_UART
SPEED_MAX = 199                 ; KB/s on screen; 2 Mbaud carries at most 195
    ELSE
SPEED_MAX = 99
    ENDIF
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
    ASSERT font64_col == font64_y + 1
font64_y_offset: db 0
font64_reduced: db 0
font64_addr = UI_SCRATCH_BASE    ; Next scratch for the ULA renderer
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
; At most 99 files plus 99 directory headers and page-boundary padding occupy
; 20 visible pages. Cache one BRXQ record pointer per page so redraw never walks
; all previous variable-length entries.
QUEUE_MAX_PAGES                = 20
queue_page_ptrs                = Wifi.operation_state_end
queue_page_ptrs_end            = queue_page_ptrs + QUEUE_MAX_PAGES * 2
ATTR_DIR_HEADER = #45           ; bright cyan ink on black
ATTR_MARKER_OK = #44            ; bright green
ATTR_MARKER_FAIL = #42          ; bright red
    IFDEF NEXT_UART
FOLDER_ICON_CHAR = 127          ; Layer 2 draws its 8x8 sprite
    ELSE
FOLDER_LEFT_CHAR  = 133         ; two font64 columns form one folder
FOLDER_RIGHT_CHAR = 134
FOLDER_DOT_CHAR   = 135
    ENDIF

queue_total_lines: db 0
queue_top_line: db 0
entry_dir_len = UI_SCRATCH_BASE + 2
elide_max: db QUEUE_NAME_MAX
prev_dir_ptr = UI_SCRATCH_BASE + 3
prev_dir_len = UI_SCRATCH_BASE + 5
queue_last_mini_blocks: db 255
qmb_row: db 0
queue_marker_idx: db 0
    endmodule
    module Wifi
queue_manifest_loaded: db 0
    endmodule
    module UI
queue_table_drawn: db 0
queue_lower_panel_drawn: db 0
entry_failed: db 0
send_unconfirmed: db 0
completion_avg_kbs = UI_SCRATCH_BASE + 6
queue_parse_remaining = UI_SCRATCH_BASE + 8
entry_idx = UI_SCRATCH_BASE + 9
entry_name_len = UI_SCRATCH_BASE + 10
entry_size_ptr = UI_SCRATCH_BASE + 11
entry_name_ptr = UI_SCRATCH_BASE + 13
    IFNDEF NEXT_UART
; Shares entry_idx..entry_size_ptr: no row is drawn while a speed is computed.
@Wifi.operation_state_rate_bytes = entry_idx
    ENDIF
entry_row = UI_SCRATCH_BASE + 15

; -----------------------------------------------------------------------------
; 64-column renderer. Two logical 4px chars share one Spectrum attribute cell.
; -----------------------------------------------------------------------------
; Fixed info-row label: inline column byte and string pointer follow CALL.
; Renderers retain ownership of pixels; BC is scratch, as at these call sites.
DrawInfoLabel:
    pop hl
    ld e, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    push hl
    ld h, b
    ld l, c
    IFDEF NEXT_UART
    xor a                       ; labels are grey, what follows is a value
    ld (info_ink), a
    ld a, QUEUE_INFO_ROW
    call drawStr64At
    jr putStr64Label.value

; HL = ASCIIZ at the font64 cursor in the grey label ink of the Layer 2
; info row; the value ink follows.
putStr64Label:
    xor a
    ld (info_ink), a
    call putStr64
.value:
    ld a, 1
    ld (info_ink), a
    ret
info_ink: db 1                  ; Layer 2 info row: 0 label, 1 value, 2 alert
    ELSE
    ld a, QUEUE_INFO_ROW
    jr drawStr64At
    ENDIF

drawStr64At:
    ld (font64_y), a
    ld a, e
putStr64AtCol:
    ld (font64_col), a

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
    IFDEF NEXT_UART
    cp 128
    ELSE
    cp FOLDER_DOT_CHAR + 1
    ENDIF
    ret nc
    IFDEF NEXT_UART
    ld hl, (font64_y)           ; L = row, H = column
    ld b, a
    ld a, (info_ink)
    ld c, a
    ld a, l
    cp QUEUE_INFO_ROW
    jr z, .l2
    sub 4
    cp QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES - 4
    jr nc, .ula
.l2:
    ld a, b
    call @L2.Far : db L2E_CHAR  ; header, list and info text are Layer 2 glyphs
    ret
    ELSE
    ld b, a
    ENDIF
.ula:
    IFDEF NEXT_UART
    ld a, b
    push af
    ld hl, (font64_y)           ; L = row, H = column
    ld a, h
    srl a
    ld e, a
    ld d, l
    call Display.findAddr
    inc d
    ld a, (font64_y_offset)
    add a, d
    ld d, a
    ld (font64_addr), de
    pop af

    ld e, a
    ld d, 0
    ld l, e
    ld h, d
    add hl, hl
    add hl, de
    ld de, font64_packed - 32 * 3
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

; The 3x5 banner skips row 4. Row 3 distinguishes BOWL's 5/6 and 8/9.
.reduced:
    ld b, 2
    call .byteLoop             ; rows 0..3
    ld a, (hl)
    and #0F                    ; row 5

draw64Nibble:
    ld c, a
    highNibbleA
    or c                       ; replicate the raw BOWL row into both nibbles
    ld c, a

; C = pattern; B = scratch (the screen nibble kept from the old byte).
draw64Pattern:
    ld hl, (font64_addr)
    ld a, (font64_col)
    rrca
    ld b, #0F                   ; even column: glyph in the high nibble
    jr nc, .merge
    ld b, #F0
.merge:
.scans = $ + 1
    ld e, 1                     ; 2: each row twice (Display.StatusDraw)
.line:
    ld a, (hl)
    xor c
    and b
    xor c                       ; (old AND B) OR (C AND NOT B)
    ld (hl), a
    call font64NextScan
    dec e
    jr nz, .line
    ld (font64_addr), hl
    ret

    ELSE
    ld hl, (font64_y)           ; Display.findAddr preserves B (glyph) and C (mask)
    ld d, l
    ld a, h
    srl a
    ld e, a
    ld c, #F0
    jr nc, .even
    ld c, #0F
.even:
    call Display.findAddr
    inc d
    ld a, (font64_y_offset)
    add a, d
    ld d, a
    push de

    ld e, b
    ld d, 0
    ld hl, font64_packed - 32 * 3
    add hl, de
    add hl, de
    add hl, de
    ex de, hl
    pop hl
    ld b, 3
    ld a, (font64_reduced)
    or a
    jr nz, .reduced
    ld a, (font64_y_offset)
    or a
    jr nz, .slow
    ld a, (draw64Pattern.scans)
    dec a
    jr nz, .slow

    ; Scans 1..6 share one ULA cell. Choose the nibble order once per glyph.
    bit 0, c
    jr nz, .oddPair
.evenPair:
    ld a, (de)
    xor (hl)
    and c
    xor (hl)
    ld (hl), a
    inc h
    ld a, (de)
    inc de
    highNibbleA
    xor (hl)
    and c
    xor (hl)
    ld (hl), a
    inc h
    djnz .evenPair
    ret

.oddPair:
    ld a, (de)
    highNibbleA
    xor (hl)
    and c
    xor (hl)
    ld (hl), a
    inc h
    ld a, (de)
    inc de
    xor (hl)
    and c
    xor (hl)
    ld (hl), a
    inc h
    djnz .oddPair
    ret

.pair:
    ld a, (de)
    inc de
    bit 0, c
    ret z
    highNibbleA
    ret

.slow:
    call .pair
    push af
    call draw64Pattern
    pop af
    highNibbleA
    call draw64Pattern
    djnz .slow
    ret

.reduced:
    dec b                       ; Rows 0..3, then the low nibble (row 5)
    call .slow
    call .pair
    highNibbleA

draw64Pattern:
    push af
.scans = $ + 1
    ld a, 1
    dec a
    jr z, .single
    pop af
    push af
    call .singleScan
.single:
    pop af
.singleScan:
    xor (hl)
    and c
    xor (hl)
    ld (hl), a
    ENDIF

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

    IFNDEF NEXT_UART
drawSeparatorRow:
    ld e, 4
drawSeparatorRowAt:                 ; A=row, E=scanline
    push de
    push af
    ld c, #47
    call Display.setAttr
    pop af
    pop de
    jp Display.draw_hline_only
    ENDIF

QueueClearRows:
    ld de, (QUEUE_FIRST_ROW << 8) | 18
    jp QueueClearRange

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
    call QueueDrawTopStatusBody
QueueTopStatusDone:
    xor a
    ld (font64_y_offset), a
    ei
    ret

; The result stays in the bottom band until the next key or network event.
QueueDrawReadyStatus:
    call QueueDrawAddress
    ld hl, .ready
    call putStr64
    jr QueueTopStatusDone
.ready: db "  Ready", 0

QueueDrawAddress:
    ld hl, Wifi.ipAddr
    call QueueDrawTopStatusBody
.port:
    ld a, ':'
    call putChar64
    ld hl, Wifi.server_port_text
    jp putStr64

QueueDrawListeningStatus:
    ld a, (Wifi.update_mode)
    or a
    ld hl, 'P' | ('C' << 8)
    jr nz, .draw_tag
    ld a, (Wifi.operation_state_active)
    or a
    jr z, .idle
    ld hl, Wifi.operation_state_op_id + 4
    call Wifi.ClassifySenderTag
.draw_tag:
    ld (msg_sender_tag + 1), hl
    ld hl, msg_sender_tag
    call QueueDrawTopStatusBody
    ld hl, Wifi.ipAddr
    call putStr64
    call QueueDrawAddress.port
    ld hl, msg_destination + 1
    jr .dest
.idle:
    call QueueDrawAddress
    ld hl, msg_destination
.dest:
    call putStr64
    call QueueDrawDestination
    jr QueueTopStatusDone

msg_sender_tag: db "[PC] ", 0

; Wipe the field, then draw HL at row 2 column 0 with the band's 2px offset.
QueueDrawTopStatusBody:
    push hl
    call QueuePrepareTopStatus
    pop hl
    ld a, 2
    ld (font64_y_offset), a
    ld e, 0
    jp drawStr64At

DEST_NAME_MAX = 19
QueueDrawDestination:
    ld hl, EsxDOS.dir_buffer
    ld a, (Wifi.update_mode)
    or a
    jr z, .path_ready
    ld hl, EsxDOS.path_update_final
.path_ready:
    push hl
    pop de                        ; DE = path start
.scan:
    ld a, (hl)
    inc hl
    or a                          ; CF=0 for the SBC below
    jr nz, .scan
    dec hl
    sbc hl, de                    ; HL = length
    ld a, (font64_col)
    ld c, a
    ld a, TOP_STATUS_LEFT_CELLS * 2
    sub c
    cp DEST_NAME_MAX
    jr c, .max_ready
    ld a, DEST_NAME_MAX
.max_ready:
    ld (elide_max), a
    ld a, l                       ; QueueDrawElidedName copies it to C
    ex de, hl                     ; HL = path start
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
; Row 2, scanline 0. Classic: the tail of the wordmark's "g" lies over the
; rule, with a black gap on each side, so those bytes are rewritten here.
drawTopRule:
    ld a, 2
    ld e, 0
    IFDEF NEXT_UART
    ret                         ; the tilemap owns the rainbow rule
    ELSE
    call Display.draw_hline_only
    ld hl, #4040 + LOGO_RULE_CELL
    ld (hl), LOGO_RULE_LEFT
    inc l
    inc l
    ld (hl), LOGO_RULE_RIGHT
    ret
    ENDIF

; Zero cells 0..TOP_STATUS_LEFT_CELLS-1 on ALL 8 scanlines of row 2.
; This is the only way to guarantee shorter messages leave no residue.
clearTopStatusField:
    ; font64: start = findAddr(row2)+1+offset2 → row2 sc3; 6 lines end on row3 sc0.
    ; Must clear row2 (all sc) LEFT + row3 sc0 LEFT or bottom dots remain.
    ld a, 2
    ld e, 0
    ld c, TOP_STATUS_LEFT_CELLS
    call QueueClearRect8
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
    call Display.setAttr        ; returns A = C
    ld c, a
    ld a, 3
    call Display.setAttr
    call drawTopRule
    IFDEF NEXT_UART
    ei
    ret                         ; Layer 2 draws the faint rule below the host
    ELSE
    ld a, 3
    ld e, 3                     ; Classic: 2 px below the disk bar
    call Display.draw_hline_only
    ei
    ret
    ENDIF

QueueDrawInitialShell:
    ; Lock top chrome before any "Initializing..." message.
    call QueueEnsureTopChrome
    call Wifi.QueueResetShellState
    call QueueDrawStaticTable
    jp showStatusConnecting

    endmodule
    module Wifi
QueueResetShellState:
    call OperationStateInit
    ld a, 1
    ld (UI.queue_page_start), a
    ld (UI.queue_page_end), a
    xor a
    ld (UI.queue_table_drawn), a
    ld (UI.queue_lower_panel_drawn), a
    ld (Wifi.update_mode), a
    jr QueueResetLocalManifest.clear_common

; Reset only the wire-local manifest after a completed non-final batch.
; Persistent operation totals/op_id remain in OperationState and are never
; touched by listener rearm or this local UI reset.
QueueResetLocalManifest:
    xor a
    ld (Wifi.manifest_mode), a
    ld (Wifi.file_opened), a
.clear_common:
    ld (queue_manifest_loaded), a
    ld (UI.entry_failed), a
    ld (UI.send_unconfirmed), a
    ld (UI.queue_marker_idx), a
    ld (UI.queue_total_lines), a
    ld (UI.queue_top_line), a
    ld (Wifi.batch_curr), a
    ld (Wifi.batch_total), a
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
    ld hl, (Wifi.session_bytes_lo)
    ld de, (operation_state_total_bytes)
    or a
    sbc hl, de
    ret nz
    ld hl, (Wifi.session_bytes_hi)
    ld de, (operation_state_total_bytes + 2)
    sbc hl, de                  ; the equal low words left CF=0
    ret

    endmodule
    module UI
QueueDrawShell:
    call Wifi.QueueResetShellState
    call QueueDrawListeningStatus
    ; Falls into QueueDrawStaticTable.

QueueDrawStaticTable:
    ld a, (queue_table_drawn)
    or a
    ret nz
    ld a, 1
    ld (queue_table_drawn), a
    IFNDEF NEXT_UART
    ld a, -1 : ld (font64_y_offset), a
    ENDIF
    ld a, 4
    ld c, #45
    call Display.setAttr
    ld a, 4
    ld (font64_y), a
    ld hl, msg_queue_header
.title:
    ld a, (hl)
    inc hl
    call putStr64AtCol          ; HL returns on the terminator before col 64
    inc hl
    ld a, (hl)
    cp 255
    jr nz, .title
    IFNDEF NEXT_UART
    xor a : ld (font64_y_offset), a
    ld a, 5 : ld e, 0 : call drawSeparatorRowAt   ; Classic: top of the white row
    ENDIF
    call QueueClearRows
    ; Idle: no table footer, no Files/Vel/ETA, no progress track.
    ; Only the status separator above "Waiting for files" (ClearLowerPanel).
    ; Row 17 + lower panel appear when transfer starts (QueueDrawLowerPanel).
    call QueueClearLowerPanel
    xor a
    ld (queue_last_mini_blocks), a
    ret

QueueDrawLowerPanel:
    ld a, 1
    ld (queue_lower_panel_drawn), a
    IFDEF NEXT_UART
    dec a                        ; the panel replaces the notice
    ld (@safe_mode_notice_pending), a
    ELSE
    ld a, QUEUE_INFO_ROW - 1 : call drawSeparatorRow ; table footer — only during transfer
    ENDIF
    call QueueDrawInfo
    jp DrawEmptyBar

QueueClearLowerPanel:
    xor a
    ld (queue_lower_panel_drawn), a
    ld de, (QUEUE_INFO_ROW << 8) | 22
    call QueueClearIdleRange
    IFDEF NEXT_UART
    call @L2.Far : db L2E_PANEL_CLEAR
    ret
    ELSE
    jp Display.drawStatusSeparator
    ENDIF

QueueDrawCompletionInfo:
    call QueuePrepareCompletionStats
    IFDEF NEXT_UART
    call @L2.Far : db L2E_DONE  ; chart head off
    ld a, (send_unconfirmed)
    or a
    jr nz, .no_errors
    ld hl, (Wifi.operation_state_failed)
    ld a, h
    or l
    ld de, msg_err_tail
    ld bc, msg_status_done_errors
    call nz, SetStatusSuffix    ; "Completed with errors (N ERR)"
.no_errors:
    ENDIF
    xor a
    ld (queue_lower_panel_drawn), a
    IFDEF NEXT_UART
    ld a, 20
    ld c, #47
    call QueueClearRow
    ENDIF
    ld a, QUEUE_INFO_ROW
    ld c, #43
    call QueueClearRow
    call DrawInfoLabel
    db COMPLETION_COL_FILES
    dw msg_completion_files
    ld hl, (Wifi.operation_state_processed)
    call DrawWord2Or3_64
    ld hl, msg_completion_dirs
    IFDEF NEXT_UART
    call putStr64Label
    ELSE
    call putStr64
    ENDIF
    ld hl, (Wifi.operation_state_global_dirs)
    call DrawWord3Plus64
    ld hl, msg_completion_fail
    ld a, (send_unconfirmed)
    or a
    jr z, .result_label
    ld hl, msg_completion_check
.result_label:
    IFDEF NEXT_UART
    call putStr64Label
    ld hl, (Wifi.operation_state_failed)
    ld a, (send_unconfirmed)
    or a
    ld a, 1
    jr nz, .err_ink
    ld a, h
    or l
    ld a, 1
    jr z, .err_ink
    inc a                       ; failed files: alert ink
.err_ink:
    ld (info_ink), a
    call DrawWord2Or3_64
    call putStr64Label.value
    ELSE
    call putStr64
    ld hl, (Wifi.operation_state_failed)
    call DrawWord2Or3_64
    ENDIF
    call DrawInfoLabel
    db COMPLETION_COL_SIZE
    dw msg_completion_size
    ld hl, Wifi.operation_state_global_ascii
    ld b, COMPLETION_SIZE_MAX
    call putStr64Max
    call DrawInfoLabel
    db COMPLETION_COL_TIME
    dw msg_completion_time
    call QueueDrawCompletionTime
    call DrawInfoLabel
    db COMPLETION_COL_AVG
    dw msg_completion_avg
    ld hl, (completion_avg_kbs)
    ld a, h : or a
    jr nz, .average_text
    IFDEF NEXT_UART
    ld a, l
    cp 100
    jr c, .average_short
    call DrawWord3_64
    ld hl, msg_speed_unit       ; the third digit takes the blank's column
    jp putStr64
.average_short:
    ENDIF
    call DrawWordRight2_64
    jr .average_unit
.average_text:
    ld a, l : or a
    ld hl, msg_speed_unknown    ; #FF00 = no elapsed tick
    jr z, .average_print
    ld hl, msg_speed_subone     ; #FFFF = positive rate below 1 KiB/s
.average_print:
    call putStr64
.average_unit:
    ld hl, msg_completion_speed_unit
    jp putStr64

; Draw saturated HH:MM:SS from the 32-bit session second counter.
QueueDrawCompletionTime:
    ld hl, (Wifi.session_elapsed_sec)
    ld de, (Wifi.session_elapsed_sec_hi)
    call ConvertSeconds32
    ; Falls into DrawHms64.

; A=hours, L=minutes, E=seconds. Render at the current font64 cursor.
; Save both remaining fields across the character renderer's scratch registers.
DrawHms64:
    push hl
    push de
    call DrawByte2_64
    ld a, ':'
    call putChar64
    pop hl
    ex (sp), hl                  ; HL=minutes; stack retains seconds
    ld a, l
    call DrawByte2_64
    ld a, ':'
    jp DrawWord3_64.put_low

QueuePrepareCompletionStats:
    IFDEF NEXT_UART
    ld hl, Wifi.session_bytes_lo
    ld a, (Wifi.stats_tick_hz)
    ld b, a
    ld a, (send_unconfirmed)
    ld c, a
    call @L2.Far : db L2E_COMPLETION_STATS
    ld (completion_avg_kbs), hl
    ret
    ELSE
    ld hl, (Wifi.operation_state_wire_bytes)
    ld de, (Wifi.operation_state_wire_bytes + 2)
    ld a, h
    or l
    or d
    or e
    jp z, .rate_zero
    ld (calc_done_lo), hl
    ld (calc_done_hi), de

    ; Total bytes / total time. The denominator is time*1024,
    ; including the saved fractional ticks. This runs once after the batch,
    ; so a bounded 99-step subtract is smaller than a new 32/32 divider.
    ld hl, (Wifi.operation_state_rx_ticks) ; TIME shows the whole operation
    ld de, (Wifi.operation_state_rx_ticks + 2)
    call Wifi.TooFewTicks
    jp c, .rate_unknown
    ld c, 50
    call Div32By8
    ld (remainder_high), a
    ld b, 10
.scale_seconds:
    add hl, hl
    rl e
    rl d
    jr c, .rate_min
    djnz .scale_seconds
    ld (calc_total_lo), hl
    ld (calc_total_hi), de

    ld a, (remainder_high)
    or a
    jr z, .denominator_ready
    ld l, a
    ld h, 0
    ld b, 10
.scale_ticks:
    add hl, hl
    djnz .scale_ticks
    ld a, 50
    ld c, a
    ld b, 0
    ld d, b
    ld e, a
    dec de
    add hl, de                  ; ceil(ticks * 1024 / tick_hz)
    call Wifi.Div16
    ld bc, (calc_total_lo)
    add hl, bc
    ld (calc_total_lo), hl
    ld hl, (calc_total_hi)
    jr nc, .total_hi_ready
    inc hl
.total_hi_ready:
    ld (calc_total_hi), hl
.denominator_ready:
    ld bc, 0
.rate_loop:
    ld hl, (calc_done_lo)
    ld de, (calc_total_lo)
    or a
    sbc hl, de
    push hl                     ; tentative low word
    ld hl, (calc_done_hi)
    ld de, (calc_total_hi)
    sbc hl, de
    pop de
    jr c, .rate_done            ; done < denominator
    ld (calc_done_hi), hl
    ld (calc_done_lo), de
    inc bc
    ld a, c
    cp SPEED_MAX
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
    ld hl, SPEED_MAX
    jr .store_rate
.rate_min:
    ld hl, #FFFF                ; <1; zero bytes still use the distinct 0 state
    jr .store_rate
.rate_unknown:
    ld hl, #FF00
    jr .store_rate
.rate_zero:
    ; HL is already zero. No confirmed bytes after a lost receipt means no sample.
    ld a, (send_unconfirmed)
    or a
    jr nz, .rate_unknown
    jr .store_rate
    ENDIF

QueueDrawInfo:
    ld a, QUEUE_INFO_ROW
    ld c, #43                   ; BRIGHT magenta ink, black paper
    call QueueClearRow
    call QueueDrawFileRange
    jr QueueDrawInfoSize

; Draw only the FILES range. Page transitions use this without disturbing the
; global SIZE/VEL/ETA fields or the speed chart.
QueueDrawFileRange:
    call DrawInfoLabel
    db INFO_COL_FILES
    dw msg_footer_files
    ld a, (Wifi.queue_manifest_loaded)
    or a
    jr nz, .has_total
    ld hl, msg_files_unknown
    jp putStr64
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
    ld hl, (Wifi.operation_state_global_files)
    jp DrawWord2Or3_64

QueueDrawPageInfo:
    call QueueClearFooterFilesField
    ; The right scroll indicator occupies only the final two ULA cells.
    ld a, QUEUE_INFO_ROW
    IFDEF NEXT_UART
    ld e, 30
    ld c, 2
    call QueueClearRect8
    ELSE
    call QueueClearCrcAtRow       ; same two cells
    ENDIF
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
    call DrawInfoLabel
    db INFO_COL_SIZE
    dw msg_footer_size
    ld a, (Wifi.queue_manifest_loaded)
    or a
    jr z, .no_total
    ld hl, Wifi.operation_state_global_ascii
    ld b, 8
    call putStr64Max
    jr .speed
.no_total:
    ld hl, msg_crc_pending
    call putStr64
.speed:
    ; Fixed footer groups never shift columns as values grow.
    call DrawInfoLabel
    db INFO_COL_VEL_LABEL
    dw msg_speed_label
.eta:
    call DrawInfoLabel
    db INFO_COL_ETA_LABEL
    dw msg_eta_label
    call QueuePaintSpeedEta
    IFDEF NEXT_UART
    jr QueueDrawScrollIndicators     ; the speed chart replaces the rule
    ELSE
    call QueueDrawScrollIndicators
    ld a, QUEUE_INFO_ROW + 1
    ld c, #47
    call Display.setAttr
    ld a, QUEUE_INFO_ROW + 1
    ld e, 2
    jp Display.draw_hline_only
    ENDIF

; Paint Vel/ETA digit fields from last computed stats (ui.asm vars).
QueuePaintSpeedEta:
    ld a, QUEUE_INFO_ROW
    ld (font64_y), a
    xor a
    ld (font64_y_offset), a

    ; --- speed: DDKB/s, saturated so the field never grows; Next: DDDKB/s ---
    IFDEF NEXT_UART
    ld a, QUEUE_INFO_ROW        ; blanks do not erase the third digit
    ld de, INFO_COL_VEL_DIGITS / 2
    ld c, 1
    call QueueClearRect8
    ld a, INFO_COL_VEL_DIGITS + 1
    ELSE
    ld a, INFO_COL_VEL_DIGITS
    ENDIF
    ld (font64_col), a
    ld a, (xfer_speed_kbs)
    cp 255
    jr z, .sp_unk
    or a
    jr z, .sp_subone
    cp 100
    jr c, .sp_draw
    IFDEF NEXT_UART
    ld hl, font64_col
    dec (hl)
    ld l, a
    ld h, 0
    call DrawWord3_64
    jr .sp_unit
    ELSE
    ld a, 99
    ENDIF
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
    ld hl, (xfer_eta_min)
    ld e, h                     ; adjacent minute/second fields
    jp DrawHms64
.eta_unk:
    ld hl, msg_eta_unknown
    IFDEF NEXT_UART
    jp putStr64Label            ; unknown: grey, as the labels
    ELSE
    jp putStr64
    ENDIF

QueueDrawScrollIndicators:
    ld a, (Wifi.batch_total)
    or a
    ret z
    ld a, (queue_top_line)
    or a
    jr z, .down
    ; Both callers clear the arrow cells before painting the footer.
    ; The right marker straddles the last two ULA columns.
    ld hl, SCROLL_SCAN + 31
    ld (hl), 64
    inc h
    ld (hl), 224
    inc h
    ld (hl), 240
    dec l
    ld (hl), 1
.down:
    ld a, (queue_top_line)
    add a, QUEUE_VISIBLE_FILES
    ld b, a
    ld a, (queue_total_lines)
    cp b
    ret z
    ret c
    ld hl, SCROLL_SCAN
    ld (hl), 124
    inc h
    ld (hl), 56
    inc h
    ld (hl), 16
    ret

QueueDrawCurrentFile:
    call QueueDrawStaticTable
    ld a, (Wifi.queue_manifest_loaded)
    or a
    call z, QueueDrawLowerPanel
    IFDEF NEXT_UART
    call @L2.Far : db L2E_FILE_START
    ENDIF
    call QueueEnsureCurrentPage
    ld a, (Wifi.queue_manifest_loaded)
    or a
    jr z, .fallback
    ; Build the blue track once for each newly active file. Progress updates
    ; repaint only its 9 attribute cells; bitmap geometry remains unchanged.
    call QueueSoftHighlightCurrent
    ld a, 255
    ld (queue_last_mini_blocks), a
    jp QueueDrawMiniBar
.fallback:
    ld a, 255
    ld (queue_last_mini_blocks), a   ; full minibar rebuild on non-manifest row
    ld a, (Wifi.batch_curr)
    call QueueRowForIndex
    ld (.row), a
    ld c, #46
    call QueueClearRow
    ld a, 0
.row = $ - 1
    ld (font64_y), a
    xor a
    ld (font64_col), a
    ld a, (Wifi.batch_curr)
    call DrawByte2_64
    ld a, (font64_y)
    call QueueDrawActiveMarkerAtRow
    ld a, (Wifi.batch_curr)
    ld (queue_marker_idx), a
    ; Autoupdate has no manifest row; draw its reserved LAIN leaf directly.
    ld a, QUEUE_NAME_COL
    ld (font64_col), a
    ld hl, Wifi.fname_buf
    ld b, QUEUE_NAME_MAX
    call putStr64Max
    call QueueDrawMiniBar
    jp QueueDrawManifestEntry.print_pending

    endmodule
    module Wifi
QueueCountResult:
    ld a, (operation_state_active)
    or a
    ret z
    ld hl, operation_state_processed
    call UI.OperationIncWord
    ex de, hl
    jp UI.OperationIncWord

QueueMarkCurrentOk:
    ld de, operation_state_ok
    call QueueCountResult
    ld c, UI.ATTR_MARKER_OK
    ld hl, UI.msg_crc_ok_short
    jr UI.QueueMarkCurrentDone

QueueMarkReceiveFail:
    call QueueRememberCurrentFail
    call nc, QueueSaveFailure    ; HL still points at this manifest record
    jr QueueCountFailure
QueueMarkCurrentFail:            ; -send owns the same workspace on Classic
    call QueueRememberCurrentFail
QueueCountFailure:
    ld de, operation_state_failed
    call QueueCountResult
    IFDEF NEXT_UART
    call @L2.Far : db L2E_CHART_FAIL
    ENDIF
    ld c, UI.ATTR_MARKER_FAIL
    ld hl, UI.msg_crc_fail_short

    endmodule
    module UI
QueueMarkCurrentDone:
    push hl
    push bc
    ld a, (Wifi.batch_curr)
    call QueueRowForIndex
    ld c, #47
    push af
    call Display.setAttr
    pop af
    IFNDEF NEXT_UART
    push af
    call QueueClearMiniBarAtRow
    pop af
    ENDIF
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

    endmodule
    module Wifi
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
    ld (UI.entry_idx), a
    ld a, c
    and #80
    ld (UI.entry_failed), a
    inc hl
    ld (UI.entry_size_ptr), hl
    ld de, QUEUE_MANIFEST_SIZE_BYTES
    add hl, de
    ld a, (hl)
    ld (UI.entry_name_len), a
    inc hl
    ld (UI.entry_name_ptr), hl
    ret

    endmodule
    module UI
; Cancellation or abort freezes the last progress, even between files.
QueueMarkCurrentError:
    ld a, (queue_lower_panel_drawn)
    or a
    ret z
    call DrawInfoLabel
    db INFO_COL_ETA_DIGITS
    dw msg_eta_unknown
    ld a, (queue_marker_idx)
    or a
    ret z                       ; keep the previous file's CRC result
    call QueueRowForIndex
    ld c, #47
    push af
    IFDEF NEXT_UART
    call Display.setAttr
    ELSE
    call QueueSetTextAttrAtRow  ; leave the progress cells untouched
    ENDIF
    pop af
    ld c, ATTR_MARKER_FAIL
    call QueueDrawResultMarkerAtRow
    IFDEF NEXT_UART
    ; L2E_RESULT clears the bar. Restore the last displayed fill and percentage.
    ld a, (queue_last_mini_blocks)
    call QueueDrawMiniBarCached.paint
    ENDIF
    xor a
    ld (queue_marker_idx), a
    ret

    endmodule
    module Wifi
; RX only. The next manifest replaces queue_buf, so keep one screen of
; self-contained rows: global number, six size bytes and the displayed path.
QueueSaveFailure:
    ex de, hl
    ld hl, (operation_state_failed)
    ld a, h
    or a
    ret nz
    ld a, l
    cp UI.QUEUE_VISIBLE_FILES
    ret nc
    DUP 5
    add hl, hl
    EDUP
    ld bc, UI.failed_rows
    add hl, bc
    inc de
    ld bc, (operation_state_processed)
    inc bc                      ; count advances after saving this row
    ld (hl), c
    inc hl
    ld (hl), b
    inc hl
    ex de, hl
    ld bc, QUEUE_MANIFEST_SIZE_BYTES
    ldir
    ld a, (hl)
    inc hl
    cp UI.QUEUE_NAME_MAX + 1
    jr nc, .elide
    ld c, a                     ; validated nonempty name, B=0 after LDIR
    ldir
    cp UI.QUEUE_NAME_MAX
    ret z
    xor a
    ld (de), a
    ret
.elide:
    ; Same 11 + "..." + 10 split as QueueDrawMiddleName at full width.
    ld c, 11
    ldir
    sub 21
    ld c, a
    add hl, bc
    ld a, '.'
    DUP 3
    ld (de), a
    inc de
    EDUP
    ld c, 10
    ldir
    ret

; Persist CRC failure in bit 7 of the manifest entry index (wire indices are 1..99).
QueueFindCurrentRecord:
    ld a, (queue_manifest_loaded)
    or a
    scf
    ret z
    ld hl, queue_buf + Wifi.QUEUE_MANIFEST_HEADER_BYTES
    ld a, (queue_buf + 5)
    ld b, a
.scan:
    ld a, (hl)
    and #7F
    ld c, a
    ld a, (Wifi.batch_curr)
    cp c
    ret z
    call Wifi.QueueNextManifestEntry
    djnz .scan
    scf
    ret

QueueRememberCurrentFail:
    call QueueFindCurrentRecord
    ret c
    ; Bit 7 of the local index byte is the in-memory content-failure marker.
    set 7, (hl)
    ret

; Locate name for Wifi.batch_curr in the loaded manifest.
; Out: Cy=0 HL=name bytes, B=Wifi.name_len; Cy=1 not found / no manifest.
QueueFindCurrentName:
    call QueueFindCurrentRecord
    ret c
    call Wifi.QueueDecodeFileEntry
    ld hl, (UI.entry_name_ptr)
    ld a, (UI.entry_name_len)
    ld b, a
    or a
    ret

    endmodule
    module UI
; HL = name bytes, B = length. Out: C = bytes up to and including the last '/',
; 0 for a root-level leaf. HL and B preserved.
QueueDirLen:
    call QueueScanPath
    ld c, e
    ret

; HL/B = leaf, C = separator count.
QueuePathLeafDepth:
    call QueueScanPath
    ld a, b
    sub e
    ld b, a
    add hl, de
    ret

; Preserve HL/B. Return DE = directory length, C = separator count.
QueueScanPath:
    ld de, 0
    ld c, d
    ld a, b
    or a
    ret z
    push hl
    ld d, b
    ld e, b
    inc e                       ; no separator means B + 1 - E = 0
    ld a, '/'
.scan:
    cp (hl)
    inc hl
    jr nz, .next
    ld e, b                     ; bytes remaining, including this separator
    inc c
.next:
    djnz .scan
    pop hl
    ld b, d
    ld d, 0
    ld a, b
    sub e
    inc a
    ld e, a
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
; header. Runs once, from Wifi.QueueLoadManifest, while the client waits for the ACK.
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
    ld hl, queue_buf + Wifi.QUEUE_MANIFEST_HEADER_BYTES
    ld ix, file_line + 1
.qblt_loop:
    push hl
    call Wifi.QueueDecodeFileEntry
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
    sub QUEUE_VISIBLE_FILES
    jr nc, .qblt_page_mod
    inc a                       ; -1: last line of a page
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
    call Wifi.QueueNextManifestEntry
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
    IFDEF NEXT_UART
    ld hl, queue_page_ptrs
    add hl, a
    ELSE
    ld c, a
    ld b, 0
    ld hl, queue_page_ptrs
    add hl, bc
    ENDIF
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
    ld a, (Wifi.queue_manifest_loaded)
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
    ld a, (Wifi.batch_curr)
    cp b
    jr z, .draw
    ld a, b
    call QueueVisibleRowForIndex
    jr c, .draw
    call QueueClearMarkerAtRow
.draw:
    ld a, (Wifi.batch_curr)
    or a
    ret z
    ld (queue_marker_idx), a
    call QueueRowForIndex
    push af
    ld c, #46
    call QueueSetTextAttrAtRow
    xor a
    ld (font64_y_offset), a
    pop af
    ld (font64_y), a
    jr QueueDrawActiveMarkerAtRow

; A=row, C=attr — set only cells before minibar (preserve the progress track).
QueueSetTextAttrAtRow:
    IFDEF NEXT_UART
    push de
    call @L2.Far : db L2E_ROW_TEXT
    pop de
    ret
    ENDIF
    IFNDEF NEXT_UART
    call Display.attrRowBase
    ld l, a
    ld b, QUEUE_MINIBAR_COL / 2
.loop:
    ld (hl), c
    inc hl
    djnz .loop
    ret

    ENDIF

; A=row, E=byte column, C=width. Clear an 8-scanline bitmap rectangle.
QueueClearRect8:
    IFDEF NEXT_UART
    cp QUEUE_INFO_ROW           ; the info text is Layer 2
    jr nz, .ula
    push af
    push bc
    push de
    call @L2.Far : db L2E_INFO_RECT
    pop de
    pop bc
    pop af
.ula:
    ENDIF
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
    IFDEF NEXT_UART
    call @L2.Far : db L2E_CLEAR_MARKER
    ELSE
    ld e, QUEUE_MARKER_CELL
    ld c, 1
    call QueueClearRect8
    ENDIF
    pop hl
    pop de
    pop bc
    ret

; A=row. Draw the filled yellow active circle. Successful completion retains
; the exact bitmap and changes only its attribute to green.
QueueDrawActiveMarkerAtRow:
    IFDEF NEXT_UART
    call @L2.Far : db L2E_SPINNER
    ret
    ENDIF
    IFNDEF NEXT_UART
    ld hl, queue_result_marker_bitmap
    ld d, a
    ld e, QUEUE_MARKER_CELL
    call Display.findAddr
    ld b, 8
    jr QueueCopyMarkerBitmap

; A=row, E=ULA attribute column, C=attribute.
QueueSetAttrCellAtRow:
    call Display.attrRowBase
    or e
    ld l, a
    ld (hl), c
    ret

    ENDIF

; A=row, C=attribute. Draw a small filled circle left of the filename.
QueueDrawResultMarkerAtRow:
    IFDEF NEXT_UART
    ld (font64_y), a            ; QueueMarkCurrentDone's text cursor
    ld b, a
    xor a
    ld (font64_y_offset), a
    ld a, b
    call @L2.Far : db L2E_RESULT
    ret
    ENDIF
    IFNDEF NEXT_UART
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

    ENDIF

; A=row, C=attribute. FAIL spans both CRC cells; OK leaves the second blank.
QueueSetCrcAttrAtRow:
    IFDEF NEXT_UART
    call @L2.Far : db L2E_ROW_CRC
    ret
    ENDIF
    IFNDEF NEXT_UART
    push af
    ld e, QUEUE_CRC_COL / 2
    call QueueSetAttrCellAtRow
    pop af
    ld e, QUEUE_CRC_COL / 2 + 1
    jr QueueSetAttrCellAtRow

    ENDIF

; Pages are fixed blocks of QUEUE_VISIBLE_FILES *lines*, so a directory header
; travels with the files it introduces.
QueueEnsureCurrentPage:
    ld a, (Wifi.batch_curr)
QueueEnsurePage:                ; A = file index in this manifest
    or a
    ret z
    call QueueLineForIndex
    ld b, a
.mod:
    sub QUEUE_VISIBLE_FILES
    jr nc, .mod
    add a, QUEUE_VISIBLE_FILES  ; line within its page
    ld c, a
    ld a, b
    sub c                       ; first line of the page
    ld hl, queue_top_line
    cp (hl)
    ret z
    ld (hl), a
    call QueueDrawManifestPage
    call QueueClearUnusedPageRows
    jp QueueDrawPageInfo

; Each visible directory heading is followed by its file. The last file
; therefore bounds both a short final page and a padded directory break.
QueueClearUnusedPageRows:
    ld a, (entry_row)
    or a
    ret z
    inc a
    ld d, a
    ld e, QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES
    jp QueueClearRange

    endmodule
    module Wifi
; Correlate the fixed BRXQ v3 header. Carry rejects malformed/mismatched state.
; BRXQ v3 header fields at queue_buf.
brxq_local_files     = queue_buf + 5
brxq_local_bytes     = queue_buf + 6
brxq_global_ascii    = queue_buf + 10
brxq_op_id           = queue_buf + 18
brxq_global_files    = queue_buf + 26
brxq_offset          = queue_buf + 28
brxq_ordinal         = queue_buf + 30
brxq_total_manifests = queue_buf + 32
brxq_global_bytes    = queue_buf + 34
BRXQ_IDENTITY_BYTES  = queue_buf + 40 - brxq_op_id   ; mirrored from operation_state_op_id on
    ASSERT high brxq_global_ascii == high (brxq_op_id + BRXQ_IDENTITY_BYTES)
    ASSERT operation_state_global_ascii == operation_state_op_id + BRXQ_IDENTITY_BYTES
    ASSERT operation_state_batch_base == operation_state_global_ascii + 8
    ASSERT operation_state_wire_bytes == operation_state_batch_base + 10

; Validate the header at queue_buf and adopt it. CF=0 accepted, CF=1 rejected.
; Nothing is written before .accepted, so every check may simply RET with CF=1.
OperationStateAcceptManifest:
    ld hl, brxq_op_id
    ld b, 8
    call OrBytes                ; leaves B=0, HL=brxq_global_files, both used below
    scf
    ret z
    call .check_counts          ; A=0 iff this manifest holds the last file
    ret c
    cp l                        ; the last file needs HL, the manifests to come,
    ret c                       ; to be 0; with files left, A=#FF never borrows
    cp h
    ret c

    ld a, (operation_state_active)
    or a
    jr nz, .continuation
    ld hl, (brxq_offset)        ; a new operation starts at offset 0, ordinal 1
    adc hl, de                  ; DE = ordinal - 1; ADC, unlike ADD, sets Z
    scf
    ret nz
    ; HL = DE = 0 bytes received: session_bytes may still hold the old operation.

; DEHL = bytes received before this manifest.
.totals:
    ld bc, (brxq_local_bytes)
    add hl, bc
    ld b, h
    ld c, l
    ld hl, (brxq_local_bytes + 2)
    adc hl, de
    ret c
    ex de, hl                   ; DEBC = bytes received after it
    ld hl, (brxq_global_bytes + 2)
    sbc hl, de
    jr nz, .bytes_differ
    ld hl, (brxq_global_bytes)
    sbc hl, bc
    jr z, .accepted
.bytes_differ:
    ret c                       ; more than announced
    call .manifests_left        ; bytes still missing: not on the last manifest
    jr z, .reject

.accepted:
    ; A continuation rewrites the metadata with the same values.
    ld hl, brxq_op_id
    ld de, operation_state_op_id
    ld bc, BRXQ_IDENTITY_BYTES
    ldir
    ld l, low brxq_global_ascii
    ld c, 8
    ldir                        ; DE = operation_state_batch_base
    ld a, (operation_state_active)
    or a
    jr nz, .copy_base
    ; First manifest: clear session_bytes and batch_base..failed explicitly.
    ld hl, session_bytes_lo
    ld b, 4
.zero_sess:
    ld (hl), a                  ; A = 0
    inc hl
    djnz .zero_sess
    ex de, hl                   ; HL = operation_state_batch_base
    ld b, operation_state_wire_bytes - operation_state_batch_base
.zero_state:
    ld (hl), a
    inc hl
    djnz .zero_state
    inc a
    ld (operation_state_active), a
    call UI.ResetTransferStats
    jr .store_cursor
.copy_base:
    ld hl, session_bytes_lo
    ld c, 4
    ldir
.store_cursor:
    ld b, 0
    call .check_range           ; cannot fail now: CF=0 is also the result
    ld (operation_state_next_offset), bc
    inc de
    inc de
    ld (operation_state_next_ordinal), de
    inc a
    ld (operation_state_final_manifest), a
    ret

.continuation:
    ld hl, brxq_op_id
    ld de, operation_state_op_id
    ld b, BRXQ_IDENTITY_BYTES
    call CompareDeHl
    jr nz, .reject
    ld l, low brxq_global_ascii
    ld b, 8
    call CompareDeHl
    jr nz, .reject
    ld hl, (session_bytes_lo)
    ld de, (session_bytes_hi)
    jp .totals

.reject:
    scf
    ret

; In: HL = brxq_global_files, B = 0. CF=1 rejects; other results as .check_range.
; global_files < 1000 and total <= global_files <= 99 * total.
.check_counts:
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld hl, -1000
    add hl, de
    ret c
    ld hl, (brxq_total_manifests)
    ex de, hl
    sbc hl, de
    ret c
    ; One file per manifest is gone: take up to 98 more from each. The initial
    ; carry makes an exact multiple of 98 end the loop.
    ld c, 98
    scf
.fill_manifest:
    dec de
    sbc hl, bc
    jr nc, .fill_manifest
    inc d                       ; D = #FF: ran out of manifests, or total = 0;
    ret z                       ; the loop left CF=1

; In: B = 0. CF=1 when the file range or the ordinal is out of bounds, or files
; are left after the last manifest. Otherwise BC = offset + local files,
; DE = ordinal - 1, A = 0 when no file is left, else #FF.
.check_range:
    ld a, (brxq_local_files)
    ld c, a
    ld hl, (brxq_offset)
    add hl, bc
    ret c
    ld b, h
    ld c, l
    ld hl, (brxq_global_files)
    sbc hl, bc
    ret c
    jr z, .no_file_left
    scf                         ; files left need one more manifest
.no_file_left:
    sbc a, a
; HL = total - ordinal - CF, with its Z and CF; DE = ordinal - 1.
.manifests_left:
    ld hl, (brxq_total_manifests)
    ld de, (brxq_ordinal)
    dec hl
    dec de                      ; ordinal 0 wraps above any total
    sbc hl, de
    ret

QueueLoadManifest:
    call CheckBrxqHeader
    jr c, OperationStateAcceptManifest.reject
    ld a, (hl)
    or a
    jr z, OperationStateAcceptManifest.reject
    cp 100
    jr nc, OperationStateAcceptManifest.reject
    ld b, a
    ld a, (Wifi.batch_total)
    cp b
    jr nz, OperationStateAcceptManifest.reject

    ld a, b
    ld (UI.queue_parse_remaining), a
    ; The new loader of an update must land on the drive with the system.
    ; Only an idle standalone 1/1 manifest with the exact staged loader name
    ; (bounded inside manifest_ptr) may switch drives.
    ld a, (operation_state_active)
    dec b
    or b
    jr nz, .keep_drive
    ld hl, (queue_buf + 32)
    dec hl
    ld a, h
    or l
    jr nz, .keep_drive
    ld hl, (Wifi.manifest_ptr)
    ld de, queue_buf + QUEUE_MANIFEST_HEADER_BYTES + QUEUE_MANIFEST_ENTRY_BYTES + EsxDOS.STAGED_NAME_LEN
    sbc hl, de
    jr nz, .keep_drive
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES + QUEUE_MANIFEST_NAME_LEN_OFF
    ld a, (hl)
    cp EsxDOS.STAGED_NAME_LEN
    jr nz, .keep_drive
    inc hl
    ld de, EsxDOS.name_loader_staged
    ld b, EsxDOS.STAGED_NAME_LEN
    call CompareDeHl
    call z, UI.GoHome
.keep_drive:
    call EsxDOS.getCurrentDir
    jr c, .bad
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
.validate_loop:
    ld a, (UI.queue_parse_remaining)
    or a
    jr z, .validate_done

    push hl
    ld bc, QUEUE_MANIFEST_ENTRY_BYTES
    add hl, bc
    ld de, (Wifi.manifest_ptr)
    or a
    sbc hl, de
    pop hl
    jr c, .header_ok
    jr nz, .bad
.header_ok:
    ld a, (UI.queue_parse_remaining)
    ld c, a
    ld a, (queue_buf + 5)
    sub c
    inc a
    cp (hl)
    jr nz, .bad

    ; Reject embedded NUL in the 6-byte display size field (keeps QueueDrawFailures aligned).
    ld b, QUEUE_MANIFEST_NAME_LEN_OFF - 1
.size_nz:
    inc hl
    ld a, (hl)
    or a
    jr z, .bad
    djnz .size_nz
    inc hl
    ld a, (hl)
    cp 1
    jr c, .bad
    cp MAX_REL_PATH + 1
    jr nc, .bad
    ld c, a
    inc hl
    push hl
    IFDEF NEXT_UART
    add hl, a
    ELSE
    ld b, 0
    add hl, bc
    ENDIF
    ld de, (Wifi.manifest_ptr)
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
    ld a, (UI.queue_parse_remaining)
    dec a
    ld (UI.queue_parse_remaining), a
    jr .validate_loop

.validate_done:
    ld de, (Wifi.manifest_ptr)
    or a
    sbc hl, de
    jr nz, .bad

    ; BRXQ v3 operation metadata is accepted only after the complete body and
    ; CRC have been bounded; mismatched continuation metadata leaves the
    ; persistent operation untouched and reports failure to the caller.
    call OperationStateAcceptManifest
    ret c

    jr QueueManifestReady
.bad:
    scf
    ret

QueueManifestReady:
    xor a
    ld (UI.entry_failed), a
    ld (UI.queue_marker_idx), a
    ld (UI.queue_top_line), a
    ld a, 1
    ld (queue_manifest_loaded), a
    ld (UI.queue_page_start), a
    ld (UI.queue_page_end), a
    call UI.QueueBuildLineTable
    or a
    ret

    endmodule
    module UI
; Publish a fully validated/prepared manifest in one local repaint. Static
; chrome and the speed chart survive correlated continuations.
QueueCommitManifestView:
    call QueueDrawStaticTable
    call QueueDrawManifestPage
    call QueueClearUnusedPageRows
    ld a, (queue_lower_panel_drawn)
    or a
    jp z, QueueDrawLowerPanel
    jp QueueDrawInfo

QueueDrawManifestPage:
    xor a
    ld (entry_row), a           ; no visible file yet
    ld a, (Wifi.queue_manifest_loaded)
    or a
    ret z
    xor a
    ld (prev_dir_len), a        ; header state restarts with the walk
    ld (queue_page_start), a    ; 0 until the first visible entry is drawn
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
    call Wifi.QueueDecodeFileEntry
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
    call Wifi.QueueNextManifestEntry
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
    IFDEF NEXT_UART
    ld hl, queue_page_ptrs
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, queue_page_ptrs
    add hl, de
    ENDIF
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld a, d
    or e
    jr z, .fallback
    ex de, hl
    ret
.fallback:
    ld hl, queue_buf + Wifi.QUEUE_MANIFEST_HEADER_BYTES
    ret

QueueVisibleRowForIndex:
    call QueueLineForIndex
    jp QueueRowForLineVisible

; Draw the selected file name from its BRXQ v3 path.
QueueDrawEntryName:
    ld hl, (entry_name_ptr)
    ld a, (entry_name_len)
    ld b, a

; HL = full path bytes, B = length. Indent the leaf by its parent depth.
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
.draw:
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
    IFDEF NEXT_UART
    push hl
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    push hl
    add hl, de
    ENDIF
    ex (sp), hl                 ; HL=start; stack=tail pointer
    ld a, b
    sub c                       ; ceil half = prefix length
    ld b, a
    call putStr64Max
    ld hl, msg_ellipsis
    call putStr64
    pop hl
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
    jr nc, QueueDrawMiddleName.qdmn_whole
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
    dec b                       ; a final '/' cannot identify a component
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
    inc b                       ; include the final byte skipped by the scan
.qden_tail:
    push hl
    ld a, '~'
    call putChar64              ; unlike putStr64, preserves the exact B bound
    pop hl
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
    IFDEF NEXT_UART
    push af
    ld c, a
    add a, QUEUE_NAME_COL - 1
    ld (font64_col), a
    push hl                     ; putChar64 uses HL for font64_col
    ld a, FOLDER_ICON_CHAR
    call putChar64
    pop hl
    pop af
    ld c, a
    ELSE
    ld c, a
    add a, QUEUE_NAME_COL - 4
    ld (font64_col), a
    push hl
    ld a, c
    or a
    jr z, .qmdh_prefix          ; zero advances an empty column at the root
    ld a, FOLDER_DOT_CHAR
.qmdh_prefix:
    call putChar64
    ld a, FOLDER_LEFT_CHAR
    call putChar64
    ld a, FOLDER_RIGHT_CHAR
    call putChar64
    pop hl
    ENDIF
    jp QueueDrawLeafAtDepth.draw

FAILED_ROWS_BYTES = 32 * QUEUE_VISIBLE_FILES
    ASSERT 2 + Wifi.QUEUE_MANIFEST_SIZE_BYTES + QUEUE_NAME_MAX == 32

; HL = nonzero global failure count. Return the final status in HL.
QueueDrawFailures:
    ld b, QUEUE_VISIBLE_FILES
    ld de, .more
    ld a, h
    or a
    jr nz, .draw
    ld a, l
    cp QUEUE_VISIBLE_FILES + 1
    jr nc, .draw
    ld b, a
    ld de, msg_status_done_errors
.draw:
    push de
    ld c, QUEUE_FIRST_ROW
    push bc
    ld de, (QUEUE_FIRST_ROW << 8) | (QUEUE_FIRST_ROW + QUEUE_VISIBLE_FILES)
    call QueueClearRange
    pop bc
    ld hl, failed_rows
.row:
    push bc
    ld a, c
    ld (entry_row), a
    ld (font64_y), a
    xor a
    ld (font64_col), a
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    ex de, hl
    call DrawWord3_64
    ld a, QUEUE_SIZE_COL
    ld (font64_col), a
    pop hl
    ld b, Wifi.QUEUE_MANIFEST_SIZE_BYTES
    call putStr64Max
    ld a, QUEUE_NAME_COL
    ld (font64_col), a
    push hl
    ld b, QUEUE_NAME_MAX
    call putStr64Max
    call QueueDrawManifestEntry.fail
    pop hl
    ld de, QUEUE_NAME_MAX
    add hl, de
    pop bc
    inc c
    djnz .row
    pop hl
    ret
.more:
    IFDEF NEXT_UART
    db "First 8 errors - see PC", 0
    ELSE
    db "First 10 errors - see PC", 0
    ENDIF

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
    call DrawGlobalIndex3
    ; Active marker/minibar are painted by QueueDrawCurrentFile after a page redraw.
    call QueueDrawEntryName
    ld a, QUEUE_SIZE_COL
    ld (font64_col), a
    ld hl, (entry_size_ptr)
    ld b, Wifi.QUEUE_MANIFEST_SIZE_BYTES
    call putStr64Max
    ld a, (entry_idx)
    ld b, a
    ld a, (entry_failed)
    or a
    jr nz, .fail
    ld a, (Wifi.batch_curr)
    cp b
    jr z, .pending
    jr c, .pending
    ld c, #44
    ld hl, msg_crc_ok_short
    jr .result
.pending:
    IFDEF NEXT_UART
    ld a, (entry_row)
    call @L2.Far : db L2E_PENDING
    ENDIF
.print_pending:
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
    ld a, (Wifi.batch_curr)
    or a
    jr z, .white
    cp b
    IFDEF NEXT_UART
    jr c, .pending
    ENDIF
    jr nz, .white
.current:
    ld a, #46
    ret
    IFDEF NEXT_UART
.pending:
    ld a, #07                   ; plain: Layer 2 draws its text dimmer
    ret
    ENDIF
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
    IFDEF NEXT_UART
    push af
    call @L2.Far : db L2E_CLEAR_ROW
    pop af
    ENDIF
    ld d, a
    ld e, 0
    call Display.findAddr
    ex de, hl
    jp Display.clearRow

; While the startup notice owns the chart rows, idle repaints stop above it.
QueueClearIdleRange:
    IFNDEF NEXT_UART
    ld a, (Wifi.LFN_NOTICE_TICKS)
    or a
    jr z, QueueClearRange
    ld e, QUEUE_PROGRESS_ROW
    ENDIF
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
; Receive cells fill bright green up to the yellow head; SendInit selects magenta.
QueueDrawMiniBar:
    ld a, (Wifi.batch_curr)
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
    IFDEF NEXT_UART
    ld (hl), a
.paint:
    ld c, a
    ld a, (qmb_row)
    call @L2.Far : db L2E_FILL   ; the bar and its percentage
    ret
    ELSE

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
    ENDIF

    IFNDEF NEXT_UART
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
    ld a, ATTR_BAR_HEAD
    jr z, .store
    ld a, ATTR_BAR_PENDING
    jr .store
.done:
    ld a, d
    cp QUEUE_MINIBAR_BYTES / 2
.fill = $ + 1
    ld a, #44                    ; bright green on receive, magenta on send
    jr c, .store
    or #40
.store:
    ld (hl), a
    inc hl
    inc d
    djnz .loop
    pop hl
    pop de
    pop bc
    ret

    ENDIF

QueueCalcMiniBlocks:
    call LoadFileProgressIntoCalc
    ; If done >= total, remove the head and leave all 9 cells filled.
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
    ld a, QUEUE_FILL_BLOCKS
    ret
.norm:
    ; Shift until done * blocks fits in 16 bits.
    ld hl, (calc_total_hi)
    ld a, h
    or l
    jr nz, .shift
    ld hl, (calc_total_lo)
    ld de, QUEUE_FILL_NORM
    or a
    sbc hl, de
    jr c, .calc
.shift:
    ld hl, calc_total_hi + 1
    call Wifi.ShiftRightOnce32
    ld hl, calc_done_hi + 1
    call Wifi.ShiftRightOnce32
    jr .norm
.calc:
    ld bc, (calc_total_lo)
    ld a, b
    or c
    ret z
    ; blocks = done * 9 / total (Next: done * 256 / total).
    ld hl, (calc_done_lo)
    IFDEF NEXT_UART
    ld h, l
    ld l, 0
    ELSE
    ld d, h
    ld e, l
    add hl, hl                  ; *2
    add hl, hl                  ; *4
    add hl, hl                  ; *8
    add hl, de                  ; *9
    ENDIF
    call Wifi.Div16
    IFDEF NEXT_UART
    ld a, h
    or a
    jr nz, .full                ; normalization can round a partial fill to 256
    ENDIF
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
    IFDEF NEXT_UART
    ld a, 2                     ; the driver's smallest visible fill
    ELSE
    ld a, 1
    ENDIF
.limit:
    cp QUEUE_FILL_BLOCKS
    ret c
    ld a, QUEUE_FILL_BLOCKS
    ret

    IFNDEF NEXT_UART
QueueClearMiniBarAtRow:
    push bc
    ld e, QUEUE_MINIBAR_COL / 2
    ld c, QUEUE_MINIBAR_BYTES
    jr QueueClearCrcAtRow.clear
    ENDIF

QueueClearCrcAtRow:
    push bc
    IFDEF NEXT_UART
    call @L2.Far : db L2E_CLEAR_CRC
    ELSE
    ld e, 30
    ld c, 2
.clear:
    call QueueClearRect8
    ENDIF
    pop bc
    ret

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
    IFDEF NEXT_UART
    ld hl, (queue_buf + 28)
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    ENDIF
    jr DrawWord3_64

; Footer-only compact global index. Rows keep their fixed three-column form,
; while ranges below 100 remain the original XX-XX/XX presentation.
DrawGlobalIndexCompact:
    IFDEF NEXT_UART
    ld hl, (queue_buf + 28)
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    ENDIF

DrawWord2Or3_64:
    ld a, h
    or a
    jr nz, DrawWord3_64
    ld a, l
    cp 100
    jr nc, DrawWord3_64
    jr DrawByte2_64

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
.put_low:
    call putChar64
    pop hl
    ld a, l
    jr DrawByte2_64

; HL=directory count. Values <1000 stay compact; larger values use the sentinel.
DrawWord3Plus64:
    ld de, 1000
    or a
    sbc hl, de
    jr nc, .saturated
    add hl, de
    jr DrawWord2Or3_64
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

DrawByte_64:
    cp 10
    jr c, putDigit64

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
    call putDigit64
    pop af
; A=0..9.
putDigit64:
    add a, '0'
    jp putChar64

    include "font64_bowl.inc"
    IFNDEF NEXT_UART
    ; Disk usage boxes: full, 3/4, 1/2, 1/4, empty; filled bottom-up.
    db #EE,#EE,#EE,#EA,#EE,#EE,#EA,#AE,#EE,#EA,#AA,#EE,#EA,#AA,#AE
    ; Folder, left and right halves: tab, lip, hollow body and base.
    db #E9,#F8,#8F, #0E,#E2,#2E
    db #00,#66,#00              ; centred dot before a nested folder
    ENDIF
msg_destination: db "  > ", 0
; Intentional adjacency: the continuation status renders "CRC fail - next...".
msg_status_crc_cont: db "CRC fail - next"
msg_ellipsis: db "...", 0
msg_queue_header:
    db 1,"N",0, 6,"NAME",0, 32,"PROGRESS",0, 52,"SIZE",0, 60,"CRC",0, 255
msg_footer_files: db "FILES ", 0
msg_files_unknown: db "--/--", 0
msg_completion_files = msg_footer_files
msg_completion_dirs: db " DIR ", 0
msg_completion_fail: db " ERR ", 0
msg_completion_size: db "SIZE ", 0
msg_completion_time: db "TIME ", 0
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
