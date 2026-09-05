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
ATTR_STATUS_WARN    = #46
ATTR_STATUS_FAIL    = #42

msg_status_connecting: db "Connecting", 0
msg_status_waiting:    db "Waiting for files", 0
msg_status_ok:         db "Transfer Completed", 0
msg_status_done_errors: db "Completed with errors", 0
msg_status_fail:       db "Aborted", 0

; "Receiving " + DDD/DDD is centered by Display.showStatus at column 12;
; therefore the mutable count begins at absolute text column 22.
STATUS_COUNT_COL   = 22
STATUS_COUNT_BYTE  = (STATUS_COUNT_COL * 6) / 8
STATUS_COUNT_BYTES = 6

LoadBatchProgress:
    ld a, (batch_curr)
    ld b, a
    ld a, (batch_total)
    ret

showStatusReceivingFile:
    ld a, (batch_curr)
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    ld de, (last_status_global_current)
    or a
    sbc hl, de
    jr nz, .ssrf_need
    ld hl, (operation_state_global_files)
    ld de, (last_status_global_total)
    or a
    sbc hl, de
    ret z
.ssrf_need:
    ld a, (batch_curr)
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    ld (last_status_global_current), hl
    ld a, '/'
    ld (msg_status_receiving_count + 3), a
    ld de, msg_status_receiving_count
    call patchWord3
    ld hl, (operation_state_global_files)
    ld (last_status_global_total), hl
    ld de, msg_status_receiving_count + 4
    call patchWord3

    ; Below 100 files use the compact DD/DD form requested by the UI. Keep the
    ; seven-character mutable field so the fast partial repaint geometry does
    ; not change; its two unused characters become trailing spaces.
    ld hl, (operation_state_global_files)
    ld a, h
    or a
    jr nz, .ssrf_count_ready
    ld a, l
    cp 100
    jr nc, .ssrf_count_ready
    ld hl, msg_status_receiving_count + 1
    ld de, msg_status_receiving_count
    ld bc, 2
    ldir
    ld hl, msg_status_receiving_count + 5
    ld de, msg_status_receiving_count + 3
    ld bc, 2
    ldir
    ld a, '/'
    ld (msg_status_receiving_count + 2), a
    ld a, ' '
    ld (msg_status_receiving_count + 5), a
    ld (msg_status_receiving_count + 6), a
.ssrf_count_ready:

    ; A different message needs the normal full-band paint once.
    ld hl, (Display.last_status_ptr)
    ld de, msg_status_receiving_file
    or a
    sbc hl, de
    ld hl, msg_status_receiving_file
    ld c, ATTR_STATUS_NEUTRAL
    jp nz, Display.showStatus

    ; Same message: overwrite the fixed seven-character field in the unstretched
    ; source row, then stretch its six-byte envelope. drawC masks all 42 pixels.
    di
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

last_status_global_current: dw #ffff
last_status_global_total:   dw #ffff

; HL=0..999, DE=three-byte destination. Below 100 render " XX"; from
; 100 onward render "XXX". The two lower digits remain zero-padded.
patchWord3:
    push de
    ld bc, 100
    call Div16
    ld a, l
    or a
    jr nz, .pw3_hundreds
    ld a, ' '
    jr .pw3_store_hundreds
.pw3_hundreds:
    add a, '0'
.pw3_store_hundreds:
    pop hl
    ld (hl), a
    inc hl
    push hl
    ex de, hl
    ld bc, 10
    call Div16
    ld a, l
    add a, '0'
    pop hl
    ld (hl), a
    inc hl
    ld a, e
    add a, '0'
    ld (hl), a
    ret

showStatusConnecting:
    ld hl, msg_status_connecting
    ld c, ATTR_STATUS_NEUTRAL
    jp Display.showStatus

; Bottom status band (rows 22-23), double-height, red: "Deleting: FILENAME"
; Built from the current BRXQ manifest leaf, truncated to 12 characters.
showStatusDeleting:
    call QueueFindCurrentName
    jr c, .sd_empty
    call QueuePathLeafDepth
    ld a, b
    cp 13
    jr c, .sd_have_len
    ld b, 12
.sd_have_len:
    ld de, msg_status_deleting + 10   ; after "Deleting: "
.sd_copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    djnz .sd_copy
    jr .sd_done
.sd_empty:
    ld de, msg_status_deleting + 10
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
    ld h, a
    ld l, a
    ld (last_status_global_current), hl
    ld (last_status_global_total), hl
    ld (last_painted_speed), a
    ld (last_painted_eta_hour), a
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
    jp PaintTotalBarAttr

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
    ; The global progress denominator is the operation's u32 exact total from
    ; BRXQ v3 offset 34, copied once at first-manifest acceptance.  Do not use
    ; the local batch byte field at offsets 6..9 here.
    ld hl, (operation_state_total_bytes) : ld (calc_total_lo), hl
    ld hl, (operation_state_total_bytes + 2) : ld (calc_total_hi), hl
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
    call PaintTotalBarAttr
    pop af
    inc a                       ; next head cell
    cp BAR_BLOCKS
    ret nc                      ; step 32: no head remains
    ld b, ATTR_BAR_HEAD
    jr PaintTotalBarAttr

; A=cell 0..31, B=attribute. Bitmap geometry was initialized once above.
PaintTotalBarAttr:
    push de
    push hl
    ld e, a
    ld d, 0
    ld hl, BAR_ATTR_ADDR
    add hl, de
    ld (hl), b
    pop hl
    pop de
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
    call QueueDrawMiniBarCached
    ld hl, (bar_step)
    ld (bar_countdown), hl
    ret

; =============================================================================
; TRANSFER INFO (Done% / KB/s / ETA)
; =============================================================================
INFOLINE_ROW = 18
INFO_TICK_STEP = 50           ; Classic refresh; Next uses stats_tick_hz
INFO_FIRST_TICKS_50 = 5       ; first payload sample after ~100 ms
INFO_FIRST_TICKS_60 = 6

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

; Live transfer stats (255 = unknown / "--", 0 = "<1" with ETA divisor 1)
xfer_speed_kbs: db 255
xfer_eta_hour:  db 255
xfer_eta_min:   db 255
xfer_eta_sec:   db 255

; UpdateTransferInfo - recompute KB/s + ETA and paint digits only
UpdateTransferInfo:
    call ReadXferElapsedTicks24
UpdateTransferInfoAtTicks:
    ld (.saved_tick_hi), a
    or h : or l : ret z              ; keep the previous sample at zero ticks
    push hl                          ; [stack: ticks]
    ; Per-current-file stats (timer restarts each file via InitProgressGate)
    call LoadFileProgressIntoCalc
    ld hl, (calc_done_lo) : ld de, (calc_done_hi)
    ld a, d : or e : or h : or l : jp z, .drop_ticks

    ; Exact-byte rate, rounded to nearest integer:
    ; bytes * Hz / (ticks * 1024) = bytes * (Hz/2) / (ticks * 512).
    ; The numerator fits 32 bits; an oversized time denominator is handled below.
    add hl, hl : rl e : rl d
    add hl, hl : rl e : rl d        ; bytes * 4
    ld bc, (calc_done_lo) : add hl, bc
    ex de, hl
    ld bc, (calc_done_hi) : adc hl, bc
    ex de, hl                       ; bytes * 5
    ld (calc_total_lo), hl : ld (calc_total_hi), de
    add hl, hl : rl e : rl d
    add hl, hl : rl e : rl d        ; bytes * 20
    ld bc, (calc_total_lo) : add hl, bc
    ex de, hl
    ld bc, (calc_total_hi) : adc hl, bc
    ex de, hl                       ; bytes * 25
    IFDEF NEXT_UART
    ld a, (stats_tick_hz)
    cp 60
    jr nz, .speed_scaled
    ld bc, (calc_total_lo) : add hl, bc
    ex de, hl
    ld bc, (calc_total_hi) : adc hl, bc
    ex de, hl                       ; bytes * 30 at 60 Hz
.speed_scaled:
    ENDIF
    ld (calc_done_lo), hl : ld (calc_done_hi), de

    ; denominator = elapsed ticks * 512.  Overflow means a definite <1 KiB/s
    ; sample because the numerator is bounded by the 2 MiB file contract.
    pop hl                            ; low elapsed ticks
    ld a, 0
.saved_tick_hi = $ - 1
    ld e, a : ld d, 0
    ld b, 9
.den_shift:
    add hl, hl : rl e : rl d
    jr c, .speed_subone
    djnz .den_shift
    ld (calc_total_lo), hl : ld (calc_total_hi), de

    ; Compare exact operands before rounding so a true sub-1 rate is never
    ; promoted to 1 on screen.  ETA maps this display sentinel to divisor 1.
    ld hl, (calc_done_lo) : ld de, (calc_done_hi)
    ld bc, (calc_total_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    sbc hl, bc
    jr c, .speed_subone

.speed_at_least_one:
    ; Round to nearest integer, then use a bounded subtract: the display caps
    ; at 99 and this path runs only at the ~1 Hz UI cadence.
    ld hl, (calc_total_lo) : ld de, (calc_total_hi)
    srl d : rr e : rr h : rr l      ; denominator / 2
    ld bc, (calc_done_lo) : add hl, bc
    ex de, hl
    ld bc, (calc_done_hi) : adc hl, bc
    ex de, hl
    ld bc, 0                         ; quotient
.speed_div_loop:
    push bc : push hl : push de
    ld bc, (calc_total_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    sbc hl, bc
    pop de : pop hl : pop bc
    jr c, .speed_div_done
    push bc
    ld bc, (calc_total_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    sbc hl, bc
    ex de, hl
    pop bc
    inc c
    ld a, c : cp 99 : jr c, .speed_div_loop
.speed_div_done:
    ld a, c
    jr .speed_ready

.speed_subone:
    xor a
.speed_ready:
    ld (xfer_speed_kbs), a

    ld a, (queue_manifest_loaded)
    or a : jr z, .eta_file_remaining

    ; BRXQ ETA is operation-wide: exact global bytes minus completed files and
    ; the active file's bytes.  Keep the live speed from the active file so the
    ; estimate reacts to current hardware conditions without another expensive
    ; session-wide divider in the receive path.
    ld hl, (session_bytes_lo)
    ld bc, (done_lo)
    add hl, bc
    ld (calc_done_lo), hl
    ld hl, (session_bytes_hi)
    ld bc, (done_hi)
    adc hl, bc
    ld (calc_done_hi), hl

    ld hl, (operation_state_total_bytes)
    ld de, (calc_done_lo)
    or a : sbc hl, de
    ld (calc_total_lo), hl
    ld hl, (operation_state_total_bytes + 2)
    ld de, (calc_done_hi)
    sbc hl, de
    jr c, .eta_zero
    ld d, h : ld e, l
    ld hl, (calc_total_lo)
    ld b, 10 : call ShiftRightN_32   ; DEHL = remaining whole KiB
    ld a, d : or e : or h : or l : jr z, .eta_zero
    ld a, (xfer_speed_kbs)
    or a : jr nz, .eta_global_speed_ready
    inc a
.eta_global_speed_ready:
    ld c, a
    call Div32By8                    ; DEHL = remaining seconds
    call StoreEtaSeconds32
    jr .paint

.eta_file_remaining:
    ; Manifestless control transfers retain their original per-file ETA.
    call LoadFileProgressIntoCalc
    ld hl, (calc_total_lo) : ld de, (calc_total_hi)
    ld b, 10 : call ShiftRightN_32   ; total KB
    push hl
    ld hl, (calc_done_lo) : ld de, (calc_done_hi)
    ld b, 10 : call ShiftRightN_32   ; done KB
    ld d, h : ld e, l
    pop hl
    or a : sbc hl, de                ; remaining KB
    ld a, h : or l : jr z, .eta_zero
    ld a, (xfer_speed_kbs)
    or a : jr nz, .eta_file_speed_ready
    inc a
.eta_file_speed_ready:
    ld c, a : ld b, 0
    call Div16                       ; HL = eta_seconds
    ld de, 0
    call StoreEtaSeconds32
    jr .paint
.eta_zero:
    xor a
    ld (xfer_eta_hour), a
    ld (xfer_eta_min), a
    ld (xfer_eta_sec), a
.paint:
    ; Skip VRAM if Vel/ETA digits unchanged (stops continuous bottom flicker)
    ld a, (xfer_speed_kbs)
    ld hl, last_painted_speed
    cp (hl)
    jr nz, .do_paint
    ld a, (xfer_eta_hour)
    ld hl, last_painted_eta_hour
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
    ld a, (xfer_eta_hour) : ld (last_painted_eta_hour), a
    ld a, (xfer_eta_min) : ld (last_painted_eta_min), a
    ld a, (xfer_eta_sec) : ld (last_painted_eta_sec), a
    jp QueuePaintSpeedEta

.drop_ticks:
    pop hl
    ret

; Divide unsigned DEHL by C (1..99), returning the 32-bit quotient in DEHL.
; The remainder stays below 99, so the 8-bit restoring accumulator cannot
; overflow while it consumes one dividend bit per round.
Div32By8:
    xor a
    ld b, 32
.d328_loop:
    sla l
    rl h
    rl e
    rl d
    rla
    cp c
    jr c, .d328_next
    sub c
    inc l
.d328_next:
    djnz .d328_loop
    ret

; Convert unsigned ETA seconds in DEHL to the fixed HH:MM:SS fields.  Values
; beyond the display contract saturate at 99:59:59.
StoreEtaSeconds32:
    ld a, d
    or a : jr nz, .eta_time_max
    ld a, e
    cp #05
    jr c, .eta_hour_init
    jr nz, .eta_time_max
    ld a, h
    cp #7E
    jr c, .eta_hour_init
    jr nz, .eta_time_max
    ld a, l
    cp #40
    jr nc, .eta_time_max
.eta_hour_init:
    xor a
    ld (xfer_eta_hour), a
.eta_hour_loop:
    ld a, d
    or e
    jr nz, .eta_subtract_hour
    ld a, h
    cp high 3600
    jr c, .eta_hour_done
    jr nz, .eta_subtract_hour
    ld a, l
    cp low 3600
    jr c, .eta_hour_done
.eta_subtract_hour:
    ld a, l
    sub low 3600
    ld l, a
    ld a, h
    sbc a, high 3600
    ld h, a
    jr nc, .eta_hour_no_borrow
    dec de
.eta_hour_no_borrow:
    ld a, (xfer_eta_hour)
    inc a
    ld (xfer_eta_hour), a
    jr .eta_hour_loop
.eta_hour_done:
    ld bc, 60
    call Div16
    ld a, l
    ld (xfer_eta_min), a
    ld a, e
    ld (xfer_eta_sec), a
    ret
.eta_time_max:
    ld a, 99
    ld (xfer_eta_hour), a
    ld a, 59
    ld (xfer_eta_min), a
    ld (xfer_eta_sec), a
    ret

; Reset stats when a new transfer phase starts
ResetTransferStats:
    ld a, 255
    ld (xfer_speed_kbs), a
    ld (xfer_eta_hour), a
    ld (xfer_eta_min), a
    ld (xfer_eta_sec), a
    ld (last_painted_speed), a
    ld (last_painted_eta_hour), a
    ld (last_painted_eta_min), a
    ld (last_painted_eta_sec), a
    ret

; Last Vel/ETA digits painted to VRAM (255 = never)
last_painted_speed:   db 255
last_painted_eta_hour: db 255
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
    IFDEF NEXT_UART
    call CheckBreak
    jp z, ExitToNextZXOS
    ENDIF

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
    ; Waiting is the idle view: remove every file row before exposing it.
    ; Keep completion/error screens intact until this transition is requested.
    call QueueClearRows
    IFDEF NEXT_UART
    call @drawSafeModeIfPending
    ENDIF
    ld hl, msg_status_waiting : ld c, ATTR_STATUS_NEUTRAL : jp Display.showStatus

msg_status_receiving_file: db "Receiving "
msg_status_receiving_count: db " 00/ 00", 0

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
xfer_start_frames_hi = xfer_start_frames + 2
ui_scratch_end    = xfer_start_frames_hi + 1
    endmodule
