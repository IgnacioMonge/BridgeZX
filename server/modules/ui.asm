    module Wifi

; =============================================================================
; CONSTANTES Y HELPERS DE COLOR
; =============================================================================
; setInk - set INK color. A = color (0-7). inkWhite = shortcut for A=7
inkWhite:
    ld a, 7
setInk:
    ld c, a
    ld a, (Display.currentAttr)
    and #F8
    or c
    ld (Display.currentAttr), a
    ret

; =============================================================================
; HELPERS DE IMPRESIÓN
; =============================================================================
; putCR - print carriage return
putCR:
    ld a, 13
    jp Display.putC

printMsgCR:
    push hl
    call putCR
    pop hl
    call Display.putStr
    jr putCR

; =============================================================================
; STATUS BAR
; =============================================================================
ATTR_STATUS_NEUTRAL = #47
ATTR_STATUS_OK      = #44
ATTR_STATUS_FAIL    = #42

msg_status_connecting: db "Connecting", 0
msg_status_waiting:    db "Waiting for files", 0
msg_status_ok:         db "Transfer Completed", 0
msg_status_fail:       db "Aborted", 0

STATUS_COUNT_COL   = 26
STATUS_COUNT_BYTE  = (STATUS_COUNT_COL * 6) / 8
STATUS_COUNT_BYTES = 5

LoadBatchProgress:
    ld a, (batch_curr)
    ld b, a
    ld a, (batch_total)
    ret

showStatusReceivingFile:
    call LoadBatchProgress
    ld c, a
    ld a, (last_status_batch_curr)
    cp b
    jr nz, .ssrf_need
    ld a, (last_status_batch_total)
    cp c
    ret z                   ; same nn/nn already drawn
.ssrf_need:
    ld a, b
    ld (last_status_batch_curr), a
    ld a, c
    ld (last_status_batch_total), a
    ld de, msg_status_receiving_count
    ld a, b
    call patchByte2
    ld de, msg_status_receiving_count + 3
    ld a, (batch_total)
    call patchByte2
    ; A different message needs the normal full-band paint once.
    ld hl, (Display.last_status_ptr)
    ld de, msg_status_receiving_file
    or a
    sbc hl, de
    ld hl, msg_status_receiving_file
    ld c, ATTR_STATUS_NEUTRAL
    jp nz, Display.showStatus

    ; Same message: rebuild only "00/00" in the unstretched source row, then
    ; stretch its five byte columns. The rest of the status band stays untouched.
    di
    ld hl, #50C0 + STATUS_COUNT_BYTE
    xor a
    ld b, 8
.ssrf_clear_count:
    ld (hl), a : inc l
    ld (hl), a : inc l
    ld (hl), a : inc l
    ld (hl), a : inc l
    ld (hl), a
    ld l, #C0 + STATUS_COUNT_BYTE
    inc h
    djnz .ssrf_clear_count

    ld hl, (22 << 8) | STATUS_COUNT_COL
    ld (Display.coords), hl
    ld hl, msg_status_receiving_count
    call Display.putStr

    ld a, STATUS_COUNT_BYTES
    ld hl, #57C0 + STATUS_COUNT_BYTE
    ld de, #57E0 + STATUS_COUNT_BYTE
    call Display.stretchFourCols
    ld hl, #53C0 + STATUS_COUNT_BYTE
    ld de, #57C0 + STATUS_COUNT_BYTE
    jp Display.stretchFourCols

last_status_batch_curr:  db 255
last_status_batch_total: db 255

patchByte2:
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
    ld (de), a
    inc de
    pop af
    add a, '0'
    ld (de), a
    ret

showStatusConnecting:
    ld hl, msg_status_connecting
    ld c, ATTR_STATUS_NEUTRAL
    jp Display.showStatus

showStatusFail:
    ld hl, msg_status_fail
    ld c, ATTR_STATUS_FAIL
    jp Display.showStatus

; Bottom status band (rows 22-23), double-height, red: "Deleting: FILENAME"
; Built from EsxDOS.filename (ASCIIZ, max 12 chars for 8.3).
showStatusDeleting:
    ld hl, EsxDOS.filename
    ld de, msg_status_deleting + 10   ; after "Deleting: "
    ld b, 12
.sd_copy:
    ld a, (hl)
    or a
    jr z, .sd_done
    ld (de), a
    inc hl
    inc de
    djnz .sd_copy
.sd_done:
    xor a
    ld (de), a
    ld hl, msg_status_deleting
    ld c, ATTR_STATUS_FAIL            ; bright red ink
    jp Display.showStatus

msg_status_deleting:
    db "Deleting: "
    ds 13                             ; name + NUL (patched at runtime)

; =============================================================================
; GLOBAL PROGRESS — 32 full-cell steps on one full-height 8px ULA row.
; Pending cells are dark blue, completed cells bright green, and one full
; two-bar bright-yellow cell marks the current position.
; Direct VRAM writes only; no font decompression during transfer.
; =============================================================================
BAR_BLOCKS = 32
BAR_HEIGHT = 8
BAR_PAIR_PATTERN = #EE        ; 111.111. = two 3px bars
ATTR_BAR_PENDING = #01        ; dark blue ink on black
ATTR_BAR_DONE = #44           ; bright green ink on black
ATTR_BAR_HEAD = #46           ; bright yellow ink on black
BAR_ATTR_ADDR = #5A80         ; attribute row 20

DrawEmptyBar:
    call ClearProgressBar
    xor a
    ld (last_bar_blocks), a
    ld (font64_y_offset), a
    dec a                       ; A=255 — invalidate paint caches
    ld (last_status_batch_curr), a
    ld (last_status_batch_total), a
    ld (last_painted_speed), a
    ld (last_painted_eta_min), a
    ld (last_painted_eta_sec), a
    call InitTotalBarTrack
    jp Display.drawStatusSeparator

ClearProgressBar:
    ld de, (20 << 8) | 22       ; D=start row, E=end row (exclusive)
    jp QueueClearRange

; Build the fixed full-height blue track, then place the initial left head.
InitTotalBarTrack:
    ld a, QUEUE_PROGRESS_ROW
    ld c, ATTR_BAR_PENDING
    call Display.setAttr
    ld d, QUEUE_PROGRESS_ROW
    ld e, 0
    call Display.findAddr
    ld h, d
    ld l, e
    ld c, BAR_HEIGHT
.scan:
    push hl
    ld b, 32
    ld a, BAR_PAIR_PATTERN
.fill:
    ld (hl), a
    inc l
    djnz .fill
    pop hl
    inc h
    dec c
    jr nz, .scan
    xor a                       ; cell 0
    ld b, ATTR_BAR_HEAD
    ld c, BAR_PAIR_PATTERN
    jp PaintTotalBarCell

; =============================================================================
; BARRA DE PROGRESO (NORMALIZACIÓN ITERATIVA + DIBUJADO INCREMENTAL)
; =============================================================================
LoadFileProgressIntoCalc:
    ld hl, (total_size_lo)
    ld (calc_total_lo), hl
    ld hl, (total_size_hi)
    ld (calc_total_hi), hl
    ld hl, (done_lo)
    ld (calc_done_lo), hl
    ld hl, (done_hi)
    ld (calc_done_hi), hl
    ret

UpdateProgressBar:
    ld a, (queue_manifest_loaded)
    or a
    jr z, .current_file_values
    ld hl, (queue_buf + 6) : ld (calc_total_lo), hl
    ld hl, (queue_buf + 8) : ld (calc_total_hi), hl
    ld hl, (session_bytes_lo)
    ld de, (done_lo)
    add hl, de
    ld (calc_done_lo), hl
    ld hl, (session_bytes_hi)
    ld de, (done_hi)
    adc hl, de
    ld (calc_done_hi), hl
    jr .normalize_loop

.current_file_values:
    call LoadFileProgressIntoCalc

.normalize_loop:
    ld hl, (calc_total_hi)
    ld a, h : or l : jr nz, .do_shift
    ld hl, (calc_total_lo)
    ld a, h : cp 8 : jr c, .calc_now   ; keep done*32 in 16 bits

.do_shift:
    ld hl, calc_total_hi + 1 : call ShiftRightOnce32
    ld hl, calc_done_hi + 1  : call ShiftRightOnce32
    jr .normalize_loop

.calc_now:
    ld bc, (calc_total_lo)
    ld hl, (calc_done_lo)
    ld a, b : or c : ret z

    ; (Done * 32) / Total  — 32 full-cell segments wide
    add hl, hl : add hl, hl : add hl, hl : add hl, hl : add hl, hl

    call Div16
    ld a, l : cp BAR_BLOCKS + 1 : jr c, .limit_ok
    ld a, BAR_BLOCKS
.limit_ok:

    ; Incremental: only draw new blocks (delta). Never full redraw mid-xfer.
    ld hl, last_bar_blocks
    ld c, (hl)
    cp c
    ret z
    jr c, .bar_went_back       ; new < old (session reset) — store only

    ld (hl), a
    sub c
    ret z
    ld b, a

    ld a, c : inc a

.draw_delta:
    push af : push bc
    call DrawTotalBarBlock
    pop bc : pop af
    inc a
    djnz .draw_delta
    ret

.bar_went_back:
    ld (hl), a
    ret

; Complete cell A (1..32) and move the full yellow head to the next cell.
; Step 32 leaves the whole bar green with no head.
DrawTotalBarBlock:
    dec a
    push af
    ld b, ATTR_BAR_DONE
    ld c, BAR_PAIR_PATTERN
    call PaintTotalBarCell
    pop af
    inc a                       ; next head cell
    cp BAR_BLOCKS
    ret nc                      ; step 32: no head remains
    ld b, ATTR_BAR_HEAD
    ld c, BAR_PAIR_PATTERN
    jr PaintTotalBarCell

; A=cell 0..31, B=attribute, C=8px bitmap pattern.
PaintTotalBarCell:
    push bc
    push de
    push hl
    ld e, a
    ld d, 0
    ld hl, BAR_ATTR_ADDR
    add hl, de
    ld (hl), b
    ld d, QUEUE_PROGRESS_ROW
    call Display.findAddr
    ld h, d
    ld l, e
    ld a, c
    ld b, BAR_HEIGHT
.scan:
    ld (hl), a
    inc h
    djnz .scan
    pop hl
    pop de
    pop bc
    ret

InitProgressGate:
    ; Do NOT clear last_bar_blocks here — multi-file session bar must keep fill.
    ld hl, (total_size_lo)
    ld de, (total_size_hi)
    ld bc, BAR_BLOCKS - 1
    add hl, bc
    jr nc, .ipg_shift
    inc de
.ipg_shift:
    ld b, 5
    call ShiftRightN_32
    ld a, d : or e : jr nz, .ipg_max
    ld a, h : or l : jr nz, .ipg_keep
    inc hl
.ipg_keep:
    jr .ipg_store
.ipg_max:
    ld hl, #ffff
.ipg_store:
    ld (bar_step), hl
    ld (bar_countdown), hl
    ret

MaybeUpdateProgressBar:
    ; Gate both progress bars by transferred bytes.
    ld hl, (bar_countdown)
    or a
    sbc hl, bc
    ld (bar_countdown), hl
    ret nc
    call UpdateProgressBar
    call QueueDrawMiniBar
    ld hl, (bar_step)
    ld (bar_countdown), hl
    ret

; =============================================================================
; TRANSFER INFO (Done% / KB/s / ETA)
; =============================================================================
INFOLINE_ROW = 18
INFO_TICK_STEP = 50           ; Classic refresh; Next uses stats_tick_hz

MaybeUpdateTransferInfo:
    call ReadIm2Ticks
    ld de, (last_info_ticks)
    push hl
    or a
    sbc hl, de
    ld a, h
    or a
    jr nz, .muti_update
    ld a, l
    IFDEF NEXT_UART
    ld c, a
    ld a, (stats_tick_hz)
    ld b, a
    ld a, c
    cp b
    ELSE
    cp INFO_TICK_STEP
    ENDIF
    jr c, .muti_skip
.muti_update:
    pop hl
    ld (last_info_ticks), hl
    ; U1: bar/minibar already advanced by MaybeUpdateProgressBar (byte gate).
    ; Only recompute/paint speed+ETA digits here — no second full bar redraw.
    jr UpdateTransferInfo
.muti_skip:
    pop hl
    ret

; Live transfer stats (255 = unknown / "--")
xfer_speed_kbs: db 255
xfer_eta_min:   db 255
xfer_eta_sec:   db 255

; UpdateTransferInfo - recompute KB/s + ETA and paint digits only
UpdateTransferInfo:
    call ReadIm2Ticks
    ld de, (xfer_start_frames)
    or a : sbc hl, de
    ld a, h : or a : jr nz, .ti_have_time
    ld a, l
    IFDEF NEXT_UART
    ld c, a
    ld a, (stats_tick_hz)
    ld b, a
    ld a, c
    cp b
    ELSE
    cp 50
    ENDIF
    ret c
.ti_have_time:
    push hl                          ; [stack: ticks]
    ; Per-current-file stats (timer restarts each file via InitProgressGate)
    call LoadFileProgressIntoCalc
    ld hl, (calc_done_lo) : ld de, (calc_done_hi)
    ld b, 10 : call ShiftRightN_32   ; HL = KB done
    ld a, h : or l : jp z, .drop_ticks
    ld (.saved_kb), hl
    IFDEF NEXT_UART
    ld d, h : ld e, l
    add hl, hl : add hl, hl : add hl, de ; KB * 5
    ld d, h : ld e, l
    add hl, hl : add hl, hl : add hl, de ; KB * 25
    ld a, (stats_tick_hz)
    cp 60
    jr nz, .speed_scaled
    add hl, de                         ; KB * 30 at 60 Hz
.speed_scaled:
    ELSE
    push hl
    add hl, hl : add hl, hl : add hl, hl
    push hl : add hl, hl
    pop de : add hl, de
    pop de : add hl, de              ; KB * 25
    ENDIF
    pop bc : push bc                 ; peek ticks
    srl b : rr c                     ; half-frame denominator; numerator is Hz/2
    call Div16                       ; HL = KB/s approx
    ld a, h
    or a
    jr nz, .speed_clamp
    ld a, l
    cp 100
    jr c, .speed_ready
.speed_clamp:
    ld a, 99
.speed_ready:
    ld (xfer_speed_kbs), a

    pop hl                           ; discard ticks (speed already averaged them)
    ld hl, (calc_total_lo) : ld de, (calc_total_hi)
    ld b, 10 : call ShiftRightN_32   ; total KB
    ld de, 0
.saved_kb = $ - 2
    or a : sbc hl, de                ; remaining KB
    ld a, h : or l : jr z, .eta_zero
    ld a, (xfer_speed_kbs)
    or a : jr z, .paint
    ld c, a : ld b, 0
    call Div16                       ; HL = eta_seconds
    ld bc, 60 : call Div16
    ld a, h
    or a
    jr nz, .eta_min_clamp
    ld a, l
    cp 100
    jr c, .eta_min_ready
.eta_min_clamp:
    ld a, 99
    ld e, 59
.eta_min_ready:
    ld (xfer_eta_min), a
    ld a, e
    cp 60
    jr c, .eta_sec_ready
    ld a, 59
.eta_sec_ready:
    ld (xfer_eta_sec), a
    jr .paint
.eta_zero:
    xor a
    ld (xfer_eta_min), a
    ld (xfer_eta_sec), a
.paint:
    ; Skip VRAM if Vel/ETA digits unchanged (stops continuous bottom flicker)
    ld a, (xfer_speed_kbs)
    ld hl, last_painted_speed
    cp (hl)
    jr nz, .do_paint
    ld a, (xfer_eta_min)
    ld hl, last_painted_eta_min
    cp (hl)
    jr nz, .do_paint
    ld a, (xfer_eta_sec)
    ld hl, last_painted_eta_sec
    cp (hl)
    ret z
.do_paint:
    ld a, (xfer_speed_kbs) : ld (last_painted_speed), a
    ld a, (xfer_eta_min) : ld (last_painted_eta_min), a
    ld a, (xfer_eta_sec) : ld (last_painted_eta_sec), a
    jp QueuePaintSpeedEta

.drop_ticks:
    pop hl
    ret

; Reset stats when a new transfer phase starts
ResetTransferStats:
    ld a, 255
    ld (xfer_speed_kbs), a
    ld (xfer_eta_min), a
    ld (xfer_eta_sec), a
    ld (last_painted_speed), a
    ld (last_painted_eta_min), a
    ld (last_painted_eta_sec), a
    ret

; Last Vel/ETA digits painted to VRAM (255 = never)
last_painted_speed:   db 255
last_painted_eta_min: db 255
last_painted_eta_sec: db 255

; =============================================================================
; TECLADO
; =============================================================================
; BREAK = CAPS SHIFT + SPACE. Z=1 if held, NZ if not.
CheckBreak:
    ld a, #7F              ; keyboard row with SPACE (A7)
    in a, (#FE)
    and 1
    ret nz                 ; SPACE up
    ld a, #FE              ; keyboard row with CAPS SHIFT (A0)
    in a, (#FE)
    and 1                  ; Z if CAPS also down
    ret

; AnyKeyDown — CF=1 if any Spectrum key is down (scans all 8 half-rows).
AnyKeyDown:
    ld bc, #FEFE
    ld d, 8
.akd_loop:
    in a, (c)
    or #E0
    cp #FF
    jr nz, .akd_yes
    rlc b
    dec d
    jr nz, .akd_loop
    or a                    ; CF=0
    ret
.akd_yes:
    scf
    ret

; WaitKeyOrNetwork — CF=1 when UART data wakes the pause, CF=0 on key.
; uartReady soft-caches the first byte so Wifi.recv can parse it normally.
WaitKeyOrNetwork:
    ld e, 1
    jr WaitKeyStart

WaitKey:
    ld e, 0
WaitKeyStart:
    ei
    ; Release with timeout — BREAK (CAPS+SPACE) or sticky CAPS must not hang forever
    ld hl, 250              ; ~5s max wait for release @50Hz
.wk_wait_release:
    halt
    call .wk_network_ready
    ret c
    call AnyKeyDown
    jr nc, .wk_wait_press   ; all clear
    dec hl
    ld a, h
    or l
    jr nz, .wk_wait_release
    ; timed out still held — fall through and accept next edge

.wk_wait_press:
    halt
    call .wk_network_ready
    ret c
    call AnyKeyDown
    jr nc, .wk_wait_press

    ; Debounce
    ld b, 8
.wk_debounce:
    halt
    call .wk_network_ready
    ret c
    djnz .wk_debounce
    ; Prefer release so the same BREAK doesn't re-trigger cancel immediately
    ld hl, 100              ; ~2s max
.wk_post_rel:
    halt
    call .wk_network_ready
    ret c
    call AnyKeyDown
    jr nc, .wk_done
    dec hl
    ld a, h
    or l
    jr nz, .wk_post_rel
.wk_done:
    or a
    ret

.wk_network_ready:
    ld a, e
    or a
    ret z
    push bc
    push de
    ld d, 16
.wk_network_poll:
    call @Uart.uartReady
    jr nc, .wk_network_done
    cp '+'
    jr z, .wk_network_yes
    cp 'W'
    jr z, .wk_network_yes
    cp 'r'
    jr z, .wk_network_yes
    ; Recv/SEND OK/CLOSED chatter is not a new request. Drain it here so
    ; the completion screen keeps accepting a key without losing a real +IPD.
    call @Uart.uartRead
    dec d
    jr nz, .wk_network_poll
    or a                    ; CF=0: let the caller scan the keyboard
    jr .wk_network_done
.wk_network_yes:
    scf
.wk_network_done:
    pop de
    pop bc
    ret

; Keep the prompt in the top band so the bottom error reason remains visible.
showPressKey:
    ld hl, msg_press_key
    jp QueueDrawTopStatus

msg_press_key: db "Press any key", 0

; =============================================================================
; UI RESET + TEXTOS COMUNES
; =============================================================================
Wifi_UiClearTransferArea:
    ld d, QUEUE_INFO_ROW
    call inkWhite

    ; Clear pixels + attributes from info row to row 20
    ld e, 21
    jp QueueClearRange

Wifi_UiResetToWaiting:
    call Wifi_UiClearTransferArea
    ld hl, msg_status_waiting : ld c, ATTR_STATUS_NEUTRAL : jp Display.showStatus

msg_status_receiving_file: db "Receiving file "
msg_status_receiving_count: db "00/00", 0

; =============================================================================
; Temporales de UI en scratch no inicializado. Cada cálculo los escribe antes
; de leerlos; xfer_start_frames se arma al entrar en recv_keep_ui.
; =============================================================================
ui_scratch_start  = #7F38
calc_total_lo     = ui_scratch_start
calc_total_hi     = calc_total_lo + 2
calc_done_lo      = calc_total_hi + 2
calc_done_hi      = calc_done_lo + 2
xfer_start_frames = calc_done_hi + 2
ui_scratch_end    = xfer_start_frames + 2
    endmodule
