    module UI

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

LoadBatchProgress:
    ld a, (Wifi.batch_curr)
    ld b, a
    ld a, (Wifi.batch_total)
    ret

showStatusReceivingFile:
    ld a, (Wifi.batch_curr)
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    push hl                     ; global current
    ld de, (last_status_global_current)
    or a
    sbc hl, de
    jr nz, .ssrf_need
    ld hl, (Wifi.operation_state_global_files)
    ld de, (last_status_global_total)
    sbc hl, de                  ; the equal compare above left CF=0
    jr nz, .ssrf_need
    pop hl
    ret
.ssrf_need:
    pop hl
    ld (last_status_global_current), hl
    ld de, msg_status_receiving_count
    call patchWord3             ; returns HL = DE + 2
    inc hl
    ld (hl), '/'
    inc hl
    ex de, hl
    ld hl, (Wifi.operation_state_global_files)
    ld (last_status_global_total), hl
    call patchWord3

    ld a, (msg_status_receiving_count + 4)
    cp ' '                      ; a digit is above ' ': CF=0 on both paths
    jr nz, .ssrf_count_ready
    ld hl, msg_status_receiving_count + 1
    ld de, msg_status_receiving_count
    ld bc, 3
    ldir                        ; "DD/"
    inc hl                      ; skip the blank total hundreds
    ld c, 2
    ldir                        ; "DD"
    xor a                       ; "DD/DD" ends the compact message
    ld (de), a
.ssrf_count_ready:
    ld hl, msg_status_receiving_file
    call Display.RefreshStatus  ; shown already: no frame wait mid-stream
    ret z
    ld hl, msg_status_receiving_file
    ld c, ATTR_STATUS_NEUTRAL
    jp Display.showStatus
    IFDEF NEXT_UART
; A = progress 0..255: the status's rounded percentage, redrawn on change.
StatusPercent:
    ld d, a
    ld e, 100
    mul d, e
    ld a, e
    add a, 128
    ld a, d
    adc a, 0
    ld hl, status_pct
    cp (hl)
    ret z
    ld (hl), a
    ld l, a
    ld h, 0
    ld de, msg_pct_tail
    ld bc, msg_status_receiving_file
    call SetStatusSuffix
    ld hl, msg_status_receiving_file
    jp Display.RefreshStatus

; HL = 0..999, DE = ASCIIZ tail, BC = the message that owns the suffix:
; " (" + HL's digits + tail.
SetStatusSuffix:
    ld (Display.status_owner), bc
    push de
    ld de, status_digits
    call patchWord3             ; " XX" or "XXX", tens zero-padded
    ld hl, status_text
    ld (Display.status_suffix), hl
    ex de, hl
    ld a, ' '
    ld (de), a
    inc de
    ld a, '('
    ld (de), a
    inc de
    ld hl, status_digits
    ld b, 2
.lead:
    ld a, (hl)
    cp '1'                      ; a blank and leading zeros sort below
    jr nc, .digits
    inc hl
    djnz .lead
.digits:
    inc b
.copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    djnz .copy
    pop hl
.tail:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, .tail
    ret

status_pct: db #FF              ; percentage shown; #FF none yet
status_digits = UI_EXTRA_SCRATCH
status_text = status_digits + 3
    ASSERT status_text + 11 <= queue_buf
; Both buffers are written by SetStatusSuffix before Display reads them.
msg_pct_tail: db "%)", 0
msg_err_tail: db " ERR)", 0
msg_unknown_tail: db " (?)", 0
    ENDIF

last_status_global_current: dw #ffff
last_status_global_total:   dw #ffff

; HL=0..999, DE=three-byte destination. Below 100 render " XX"; from
; 100 onward render "XXX". The two lower digits remain zero-padded.
patchWord3:
    push de
    ld bc, 100
    call Wifi.Div16
    ld a, l
    or a
    jr nz, .pw3_hundreds
    ld a, ' ' - '0'
.pw3_hundreds:
    add a, '0'
    pop hl
    ld (hl), a
    inc hl
    push hl
    ex de, hl
    ld c, 10                    ; Div16 kept B = 0
    call Wifi.Div16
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
    call Wifi.QueueFindCurrentName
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
; Dark blue track, two intensities of the direction ink and a bright head.
; Direct VRAM writes only; no font decompression during transfer.
; =============================================================================
BAR_BLOCKS = 32
BAR_HEIGHT = 8
BAR_PAIR_PATTERN = #EE        ; 111.111. = two 3px bars
ATTR_BAR_PENDING = #01        ; dark blue ink on black
    IFDEF NEXT_UART
ATTR_BAR_HEAD = #47           ; bright white ink on black
    ELSE
ATTR_BAR_HEAD = #46           ; bright yellow ink on black
    ENDIF
BAR_INK_RECEIVE = 4           ; green
BAR_INK_SEND = 3              ; magenta
BAR_ATTR_ADDR = #5A80         ; attribute row 20

    IFNDEF NEXT_UART
; Carry selects normal ink for the first half, BRIGHT for the second half.
BarFillInk:
    ld a, BAR_INK_RECEIVE
.fill = $ - 1                  ; SendInit selects magenta for this command
    ret c
    or #40
    ret
    ENDIF

DrawEmptyBar:
    IFNDEF NEXT_UART
    xor a                       ; the track now owns the notice's top scan
    ld (Wifi.LFN_NOTICE_TICKS), a
    ENDIF
    ld de, (20 << 8) | 22       ; D=start row, E=end row (exclusive)
    call QueueClearRange
    xor a
    ld (Wifi.last_bar_blocks), a
    ld (font64_y_offset), a
    dec a                       ; A=255 — invalidate paint caches
    ld h, a
    ld l, a
    ld (last_status_global_current), hl
    ld (last_status_global_total), hl
    ld (last_painted_speed), hl     ; speed + ETA hour
    ld (last_painted_eta_min), hl   ; ETA min + sec
    IFDEF NEXT_UART
    ld a, #FF
    ld (status_pct), a
    ld hl, 0
    ld (Display.status_owner), hl
    ld a, (Wifi.fast_baud_active)
    call @L2.Far : db L2E_CHART_INIT
    ret
    ELSE
    call Display.drawStatusSeparator ; row 21: disjoint from the track below
    ENDIF

; Build the fixed full-height blue track, then place the initial left head.
    IFNDEF NEXT_UART
InitTotalBarTrack:
    ld a, QUEUE_PROGRESS_ROW
    ld c, ATTR_BAR_PENDING
    call Display.setAttr
    ld hl, #4000 | (QUEUE_PROGRESS_ROW & 24) << 8 | (QUEUE_PROGRESS_ROW & 7) << 5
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

    ENDIF

; =============================================================================
; BARRA DE PROGRESO (NORMALIZACIÓN ITERATIVA + DIBUJADO INCREMENTAL)
; =============================================================================
LoadFileProgressIntoCalc:
    ld hl, (Wifi.total_size_lo)
    ld (calc_total_lo), hl
    ld de, (Wifi.xfer_rem_lo)
    or a
    sbc hl, de
    ld (calc_done_lo), hl
    ld hl, (Wifi.total_size_hi)
    ld (calc_total_hi), hl
    ld de, (Wifi.xfer_rem_hi)
    sbc hl, de
    ld (calc_done_hi), hl
    ex de, hl
    ld hl, (calc_done_lo)
    ret

UpdateProgressBar:
    call LoadFileProgressIntoCalc
    ld a, (Wifi.queue_manifest_loaded)
    or a
    jr z, .normalize_loop
    ; The global progress denominator is the operation's u32 exact total from
    ; BRXQ v3 offset 34, copied once at first-manifest acceptance.  Do not use
    ; the local batch byte field at offsets 6..9 here.
    ; LoadFileProgressIntoCalc returned DEHL = file bytes done.
    ld bc, (Wifi.session_bytes_lo)
    add hl, bc
    ld (calc_done_lo), hl
    ld hl, (Wifi.session_bytes_hi)
    adc hl, de
    ld (calc_done_hi), hl
    ld hl, (Wifi.operation_state_total_bytes) : ld (calc_total_lo), hl
    ld hl, (Wifi.operation_state_total_bytes + 2) : ld (calc_total_hi), hl
.normalize_loop:
    ld hl, (calc_total_hi)
    ld a, h : or l : jr nz, .do_shift
    ld hl, (calc_total_lo)
    IFDEF NEXT_UART
    ld a, h : or a : jr z, .calc_now   ; keep done*256 in 16 bits
    ELSE
    ld a, h : cp 8 : jr c, .calc_now   ; keep done*32 in 16 bits
    ENDIF

.do_shift:
    ld hl, calc_total_hi + 1 : call Wifi.ShiftRightOnce32
    ld hl, calc_done_hi + 1  : call Wifi.ShiftRightOnce32
    jr .normalize_loop

.calc_now:
    ld bc, (calc_total_lo)
    ld hl, (calc_done_lo)
    ld a, b : or c : ret z

    IFDEF NEXT_UART
    ; Chart x follows (done * 256) / total.
    ld h, l
    ld l, 0
    call Wifi.Div16
    ld a, h
    or a
    ld a, l
    jr z, .chart
    ld a, 255
.chart:
    push af
    call StatusPercent
    pop af
    ld hl, xfer_speed_kbs
    ld c, (hl)
    call @L2.Far : db L2E_CHART_TO
    ret
    ELSE
    ; (Done * 32) / Total  — 32 full-cell segments wide
    add hl, hl : add hl, hl : add hl, hl : add hl, hl : add hl, hl

    call Wifi.Div16
    ld a, l : cp BAR_BLOCKS + 1 : jr c, .limit_ok
    ld a, BAR_BLOCKS
.limit_ok:

    ; Incremental: only draw new blocks (delta). Never full redraw mid-xfer.
    ld hl, Wifi.last_bar_blocks
    ld c, (hl)
    cp c
    ret z
    ld (hl), a
    ret c                       ; new < old (session reset) — store only
    sub c
    ld b, a

    ld a, c : inc a

.draw_delta:
    push af : push bc
    call DrawTotalBarBlock
    pop bc : pop af
    inc a
    djnz .draw_delta
    ret
    ENDIF

    IFNDEF NEXT_UART
; Complete cell A (1..32) and advance the head, removing it at step 32.
DrawTotalBarBlock:
    dec a
    ld c, a
    cp BAR_BLOCKS / 2
    call BarFillInk
    ld b, a
    ld a, c
    call PaintTotalBarAttr
    ld a, c
    inc a                       ; next head cell
    cp BAR_BLOCKS
    ret nc                      ; step 32: no head remains
    ld b, ATTR_BAR_HEAD
    jr PaintTotalBarAttr

; A=cell 0..31, B=attribute. Bitmap geometry was initialized once above.
; Destroys AF: both callers restore or no longer need A.
PaintTotalBarAttr:
    push hl
    ld h, high BAR_ATTR_ADDR
    add a, low BAR_ATTR_ADDR
    ld l, a
    ld (hl), b
    pop hl
    ret
    ASSERT low BAR_ATTR_ADDR + BAR_BLOCKS <= 256

    ENDIF

InitProgressGate:
    ; Do NOT clear Wifi.last_bar_blocks here — multi-file session bar must keep fill.
    ld hl, (Wifi.total_size_lo)
    ld de, (Wifi.total_size_hi)
    ld bc, BAR_BLOCKS - 1
    add hl, bc
    jr nc, .ipg_shift
    inc de
.ipg_shift:
    ld b, 5
    call Wifi.ShiftRightN_32
    ld a, d : or e : jr z, .ipg_fit
    ld hl, #ffff
.ipg_fit:
    ld a, h : or l : jr nz, .ipg_store
    inc hl
.ipg_store:
    ld (Wifi.bar_step), hl
    ld (Wifi.bar_countdown), hl
    ret

MaybeUpdateProgressBar:
    ; Gate both progress bars by transferred bytes.
    ld hl, (Wifi.bar_countdown)
    or a
    sbc hl, bc
    ld (Wifi.bar_countdown), hl
    jr c, .reached
    ret nz
.reached:
    ; step - (overshoot % step), bounded even for a one-byte step.
    ex de, hl
    ld hl, 0
    or a : sbc hl, de
    ld bc, (Wifi.bar_step)
    ld d, h : ld e, l            ; remainder already equals a sub-step overshoot
    or a : sbc hl, bc
    jr c, .remainder_ready
    ex de, hl                   ; larger overshoot still needs the exact modulo
    call Wifi.Div16
.remainder_ready:
    ld h, b : ld l, c
    or a : sbc hl, de
    ld (Wifi.bar_countdown), hl
    call UpdateProgressBar
    jp QueueDrawMiniBarCached

; =============================================================================
; TRANSFER INFO (Done% / KB/s / ETA)
; =============================================================================
INFOLINE_ROW = 18
INFO_TICK_STEP = 50           ; Classic refresh; Next uses Wifi.stats_tick_hz
INFO_FIRST_TICKS_50 = 5       ; first payload sample after ~100 ms
INFO_FIRST_TICKS_60 = 6

MaybeUpdateTransferInfo:
    IFDEF NEXT_UART
    ld a, (Wifi.IM2_TICKS)
    call @L2.Far : db L2E_ANIMATE
    ENDIF
    call Wifi.ReadIm2Ticks
    ld de, (Wifi.last_info_ticks)
    push hl
    or a
    sbc hl, de
    ld a, h
    or a
    jr nz, .muti_update
    IFDEF NEXT_UART
    ld a, (Wifi.stats_tick_hz)
    ld b, a
    ld a, l
    cp b
    ELSE
    ld a, l
    cp INFO_TICK_STEP
    ENDIF
    jr c, .muti_skip
.muti_update:
    pop hl
    ld (Wifi.last_info_ticks), hl
    ; U1: bar/minibar already advanced by MaybeUpdateProgressBar (byte gate).
    ; Only recompute/paint speed+ETA digits here — no second full bar redraw.
    jr UpdateTransferInfo
.muti_skip:
    pop hl
    ret

; Live transfer stats (255 = unknown / "--", 0 = "<1" on screen only)
xfer_speed_kbs: db 255
xfer_eta_hour:  db 255
xfer_eta_min:   db 255
xfer_eta_sec:   db 255
; Last Vel/ETA digits painted to VRAM (255 = never).
last_painted_speed:   db 255
last_painted_eta_hour: db 255
last_painted_eta_min: db 255
last_painted_eta_sec: db 255
    ASSERT last_painted_speed == xfer_speed_kbs + 4
    ASSERT last_painted_eta_sec == xfer_speed_kbs + 7

; UpdateTransferInfo - recompute KB/s + ETA and paint digits only
UpdateTransferInfo:
    call Wifi.ReadXferElapsedTicks24
UpdateTransferInfoAtTicks:
    ld (eta_product), hl
    ld (eta_product + 2), a
    or h : or l : ret z              ; keep the previous sample at zero ticks
    xor a
    ld (eta_product + 3), a
    ; Per-current-file stats (timer restarts each file via InitProgressGate)
    ; Speed and ETA both measure original file bytes reconstructed so far.
    call LoadFileProgressIntoCalc
    ld a, d : or e : or h : or l : ret z

    ; Scale the byte numerator by Hz/2. Classic is fixed at 50 Hz; Next may
    ; report 50 or 60 Hz.
    IFNDEF NEXT_UART
    call .scale_rate_bytes
    ELSE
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
    ld a, (Wifi.stats_tick_hz)
    cp 60
    jr nz, .speed_scaled
    ld bc, (calc_total_lo) : add hl, bc
    ex de, hl
    ld bc, (calc_total_hi) : adc hl, bc
    ex de, hl                       ; bytes * 30 at 60 Hz
.speed_scaled:
    ld (Wifi.operation_state_rate_bytes), hl
    ld (Wifi.operation_state_rate_bytes + 2), de
    ENDIF
.rate_bytes_scaled:

    ; denominator = elapsed ticks * 512.  Overflow means a definite <1 KiB/s
    ; sample because the numerator is bounded by the 2 MiB file contract.
    ld hl, (eta_product)              ; low elapsed ticks
    ld a, (eta_product + 2)
    ld e, a : ld d, 0
    ld b, 9
.den_shift:
    add hl, hl : rl e : rl d
    jr c, .speed_subone
    djnz .den_shift
    ld (calc_total_lo), hl : ld (calc_total_hi), de

    ; Compare exact operands before rounding so a true sub-1 rate is never
    ; promoted to 1 on screen. ETA retains its exact logical numerator.
    ld hl, (Wifi.operation_state_rate_bytes)
    ld de, (Wifi.operation_state_rate_bytes + 2)
    ld bc, (calc_total_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    sbc hl, bc
    jr c, .speed_subone

.speed_at_least_one:
    ; Round to nearest integer, then use a bounded subtract: the display caps
    ; at 99 and this path runs only at the ~1 Hz UI cadence.
    ; denominator/2 is elapsed_ticks*256, available directly from eta_product.
    ld hl, (Wifi.operation_state_rate_bytes)
    ld de, (Wifi.operation_state_rate_bytes + 2)
    ld c, 0
    ld a, (eta_product)
    ld b, a
    add hl, bc
    ex de, hl
    ld bc, (eta_product + 1)
    adc hl, bc
    ex de, hl
    ld bc, 0                         ; quotient
.speed_div_loop:
    push bc
    ld bc, (calc_total_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    sbc hl, bc
    ex de, hl
    ; Keep each subtraction. The final underflow remainder is unused.
    pop bc
    jr c, .speed_div_done
    inc c
    ld a, c : cp 99 : jr c, .speed_div_loop
.speed_div_done:
    ld a, c
    jr .speed_ready

.speed_subone:
    xor a
.speed_ready:
    ld (xfer_speed_kbs), a
    ld a, (Wifi.queue_manifest_loaded)
    or a : jr z, .eta_file_remaining

    ; Remaining bytes across the operation, retaining the exact live rate.
    ld hl, (Wifi.operation_state_total_bytes)
    ld de, (Wifi.session_bytes_lo)
    or a : sbc hl, de
    ld (calc_total_lo), hl
    ld hl, (Wifi.operation_state_total_bytes + 2)
    ld de, (Wifi.session_bytes_hi)
    sbc hl, de
    jr c, .eta_zero
    ld d, h : ld e, l
    ld hl, (calc_total_lo)
    jr .eta_remaining

.eta_file_remaining:
    ; Manifestless control transfers retain their original per-file ETA.
    ld hl, (Wifi.total_size_lo) : ld de, (Wifi.total_size_hi)
.eta_remaining:
    ld bc, (calc_done_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_done_hi)
    sbc hl, bc
    ex de, hl
    jr c, .eta_zero
    call CalculateEtaSeconds
    call StoreEtaSeconds32
    jr .paint
.eta_zero:
    xor a
    ld (xfer_eta_hour), a
    ld h, a
    ld l, a
    ld (xfer_eta_min), hl       ; minutes + seconds
.paint:
    ; Four contiguous live/cache bytes: skip VRAM when speed and ETA match.
    ; BC/DE are scratch throughout UpdateTransferInfoAtTicks.
    ld hl, xfer_speed_kbs
    ld de, last_painted_speed
    ld b, 4
.compare_painted:
    ld a, (de)
    cp (hl)
    jr nz, .do_paint
    inc hl
    inc de
    djnz .compare_painted
    ret
.do_paint:
    ld c, b                     ; copy from the first changed byte onward
    ld b, 0
    ldir
    jp QueuePaintSpeedEta

    IFNDEF NEXT_UART
.scale_rate_bytes:
    ; Preserve each multiplicand on the stack instead of mirroring it through
    ; calc_total: ((bytes * 4) + bytes) * 4 + (bytes * 5) = bytes * 25.
    push de : push hl
    add hl, hl : rl e : rl d
    add hl, hl : rl e : rl d
    pop bc : add hl, bc : ex de, hl
    pop bc : adc hl, bc : ex de, hl
    push de : push hl
    add hl, hl : rl e : rl d
    add hl, hl : rl e : rl d
    pop bc : add hl, bc : ex de, hl
    pop bc : adc hl, bc : ex de, hl
    ld (Wifi.operation_state_rate_bytes), hl
    ld (Wifi.operation_state_rate_bytes + 2), de
    ret
    ENDIF

; Exact ETA = remaining bytes * elapsed ticks / (done bytes * tick Hz).
; Input DEHL=remaining, eta_product=24-bit ticks, rate_bytes=done*(Hz/2), nonzero.
; The 32x24 product takes 24 rounds and restoring division 32, independent
; of speed. A quotient overflow is already far beyond the 99:59:59 display.
CalculateEtaSeconds:
    ld (calc_total_lo), hl : ld (calc_total_hi), de
    ld hl, 0 : ld de, 0
    ld b, 24
.multiply:
    push bc
    ld a, (eta_product)
    rrca
    jr nc, .shift_product
    ld bc, (calc_total_lo)
    add hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    adc hl, bc
    ex de, hl
.shift_product:
    rr d : rr e : rr h : rr l
    push hl
    ld hl, eta_product + 3
    rr (hl) : dec hl
    rr (hl) : dec hl
    rr (hl) : dec hl
    rr (hl)
    pop hl
    pop bc
    djnz .multiply

    ; Eight unused high tick bits are zero. Finish their shifts by moving
    ; bytes once: DEHL:eta_product currently holds the exact product * 256.
    ld bc, (eta_product + 1) : ld (eta_product), bc
    ld a, (eta_product + 3) : ld c, a : ld b, l : ld (eta_product + 2), bc
    ld l, h : ld h, e : ld e, d : ld d, 0

    ; DEHL is the high product word. It must be below the divisor for the
    ; quotient to fit 32 bits; the divisor is <= 2 MiB * 30 (< 2^26).
    call .subtract
    jr nc, .saturated
    ld b, 32
.divide:
    push bc
    or a
    push hl
    ld hl, eta_product
    rl (hl) : inc hl
    rl (hl) : inc hl
    rl (hl) : inc hl
    rl (hl)
    pop hl
    rl l : rl h : rl e : rl d
    call .subtract
    jr c, .next
    ld a, (eta_product)
    inc a
    ld (eta_product), a
.next:
    pop bc
    djnz .divide
    ld hl, (eta_product) : ld de, (eta_product + 2)
    ; The stored rate numerator used Hz/2, so halve the quotient last.
    srl d : rr e : rr h : rr l
    ret
.subtract:
    push hl : push de
    ld bc, (Wifi.operation_state_rate_bytes)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (Wifi.operation_state_rate_bytes + 2)
    sbc hl, bc
    ex de, hl
    jr c, .restore
    pop bc : pop bc
    ret
.restore:
    pop de : pop hl
    ret
.saturated:
    ld hl, #FFFF : ld d, h : ld e, l
    ret
eta_product = UI_SCRATCH_BASE + 16  ; four bytes initialized from elapsed ticks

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
    call ConvertSeconds32
    ld (xfer_eta_hour), a
    ld a, l
    ld (xfer_eta_min), a
    ld a, e
    ld (xfer_eta_sec), a
    ret

; Pure saturated HH:MM:SS conversion. Input DEHL=unsigned seconds.
; Output A=hours (0..99), L=minutes, E=seconds (0..59).
; Destroys AF, BC, DE, HL; no persistent state changes.
ConvertSeconds32:
    ld a, d
    or a
    jr nz, .eta_time_max
    ld a, e
    cp 6
    jr nc, .eta_time_max
    ld d, 100
    ld bc, -3600
.eta_hour_loop:
    add hl, bc
    jr c, .eta_hour_next
    ld a, e
    or a
    jr z, .eta_hour_done
    dec e
.eta_hour_next:
    dec d
    jr nz, .eta_hour_loop
.eta_time_max:
    ld a, 99
    ld l, 59
    ld e, l
    ret
.eta_hour_done:
    sbc hl, bc                  ; or a on E above cleared CF
    push de
    ld bc, 60
    call Wifi.Div16
    pop bc
    ld a, 100
    sub b
    ret

; Reset stats when a new transfer phase starts. Destroys A, B, HL.
ResetTransferStats:
    ld hl, xfer_speed_kbs
    ld b, 8
    ld a, 255
.clear:
    ld (hl), a
    inc hl
    djnz .clear
    ret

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
    ld bc, #00FE            ; A8-A15 low: read all eight half-rows at once
    in a, (c)
    or #E0                  ; CF=0
    inc a                   ; Z: no key bit is low
    ret z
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
    call CheckBreak
    IFDEF NEXT_UART
    jp z, Wifi.ExitToNextZXOS
    ELSE
    jp z, Wifi.ExitToBasic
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
    ; BREAK whose CAPS SHIFT was seen before SPACE.
    call CheckBreak
    IFDEF NEXT_UART
    jp z, Wifi.ExitToNextZXOS
    ELSE
    jp z, Wifi.ExitToBasic
    ENDIF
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
    jp QueueClearIdleRange

Wifi_UiResetToWaiting:
    call Wifi_UiClearTransferArea
    ; Waiting is the idle view: remove every file row before exposing it.
    ; Keep completion/error screens intact until this transition is requested.
    call QueueClearRows
    IFDEF NEXT_UART
    call @L2.Far : db L2E_PANEL_CLEAR ; no rules, chart or figure while idle
    call @drawSafeModeIfPending
    ENDIF
    ld hl, msg_status_waiting : ld c, ATTR_STATUS_NEUTRAL : jp Display.showStatus

msg_status_receiving_file: db "Receiving "
msg_status_receiving_count: db " 00/ 00", 0

; =============================================================================
; Temporales de UI en scratch no inicializado. Cada cálculo los escribe antes
; de leerlos; xfer_start_frames se arma al entrar en Wifi.recv_keep_ui.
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
