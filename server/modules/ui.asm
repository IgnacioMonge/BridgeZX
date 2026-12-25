    module UI

; =============================================================================
; STATUS BAR
; =============================================================================
ATTR_STATUS_NEUTRAL = #47
ATTR_STATUS_OK      = #44
ATTR_STATUS_WARN    = #46
ATTR_STATUS_FAIL    = #42

msg_status_connecting: db "Connecting", 0
msg_status_waiting:    db "Waiting for files", 0
msg_status_ask_exit:   db "BREAK again to exit", 0
msg_wait_receipt:      db "Waiting for PC", 0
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
    IFDEF NEXT_UART
    ld hl, (queue_buf + 28)
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, (queue_buf + 28)
    add hl, de
    ENDIF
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
    IFNDEF NEXT_UART
    inc hl
    ex de, hl                   ; DE = end of the count
    ENDIF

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
    IFDEF NEXT_UART
    xor a                       ; "DD/DD" ends the compact message
    ld (de), a
    ENDIF
.ssrf_count_ready:
    IFDEF NEXT_UART
    ld hl, msg_status_receiving_file
    call Display.RefreshStatus  ; shown already: no frame wait mid-stream
    ELSE
    ld (StatusPercent.tail), de
    call StatusPercent.refresh  ; shown already: no frame wait mid-stream
    ENDIF
    ret z
    ld hl, msg_status_receiving_file
    jp showStatusConnecting.neutral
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
    ELSE
; A = percentage 0..99: redraw the count's " (NN%)" when it changes.
StatusPercent:
    ld hl, Wifi.last_progress
    cp (hl)
    ret z
    ld (hl), a
    call .digits
; The message is the count and a copy of the percentage.
.refresh:
    ld de, msg_status_receiving_count + 7
.tail = $ - 2
    ld hl, msg_status_percent
    ld bc, msg_status_percent_end - msg_status_percent
    ldir
    ld hl, msg_status_receiving_file
    jp Display.RefreshStatus
.digits:
    ld l, a
    ld h, 0
    ld de, msg_status_percent + 1
    call patchWord3             ; " NN"
    ld a, '('
    ld (msg_status_percent + 1), a
    ret
msg_status_percent: db " (00%)", 0
msg_status_percent_end:
    ENDIF

last_status_global_current: dw #ffff
last_status_global_total:   dw #ffff

; HL=0..999, DE=three-byte destination. Below 100 render " XX"; from
; 100 onward render "XXX". The two lower digits remain zero-padded.
patchWord3:
    ; Only 0..999: both quotient digits need at most nine subtractions.
    ld bc, -100
    call .digit
    cp '0'
    jr nz, .hundreds
    ld a, ' '
.hundreds:
    ld (de), a
    inc de
    ld c, -10
    call .digit
    ld (de), a
    inc de
    ld a, l
    add a, '0'
    ex de, hl
    ld (hl), a
    ret
.digit:
    ld a, '0' - 1
.more:
    inc a
    add hl, bc
    jr c, .more
    sbc hl, bc                  ; restore remainder, carry clear on loop exit
    ret

showStatusConnecting:
    ld hl, msg_status_connecting
.neutral:
    jp Display.showStatusNeutral

showReconnecting:
    call @showInitMsg
    db "Reconnecting...", 0
    ret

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
    jp Display.showStatusFail

msg_status_deleting:
    db "Deleting: "
    ds 13                             ; name + NUL (patched at runtime)

; =============================================================================
; GLOBAL PROGRESS: a speed chart on both targets; the status has the percentage.
; =============================================================================
BAR_BLOCKS = 32               ; progress updates per file
ATTR_BAR_PENDING = #01        ; dark blue ink on black
    IFDEF NEXT_UART
ATTR_BAR_HEAD = #47           ; bright white ink on black
    ELSE
ATTR_BAR_HEAD = #46           ; bright yellow ink on black
    ENDIF
BAR_INK_SEND = 3              ; file bar: magenta, its track is blue
CHART_INK_RECEIVE = 4         ; green
CHART_INK_SEND = 3            ; magenta

DrawEmptyBar:
    IFNDEF NEXT_UART
    xor a                       ; the chart and its rule replace the notice
    ld (Wifi.LFN_NOTICE_TICKS), a
    ENDIF
    ld de, (QUEUE_PROGRESS_ROW << 8) | 22 ; D=start row, E=end row (exclusive)
    call QueueClearRange
    IFNDEF NEXT_UART
    call Display.drawStatusSeparator
    ENDIF
    xor a
    ld (Wifi.last_progress), a
    ld (font64_y_offset), a
    dec a                       ; A=255 — invalidate paint caches
    ld h, a
    ld l, a
    ld (last_status_global_current), hl
    ld (last_status_global_total), hl
    ld (last_painted_speed), hl     ; speed + ETA hour
    ld (last_painted_eta_min), hl   ; ETA min + sec
    IFDEF NEXT_UART
    ld (status_pct), a
    inc hl                      ; HL was #FFFF
    ld (Display.status_owner), hl
    call @L2.Far : db L2E_CHART_INIT
    ret
    ELSE
    ld (chart_x), a
    inc a
    ld (chart_scale), a
    ld (chart_rate), a
    call StatusPercent.digits   ; "(00%)"
    ld a, CHART_ROW             ; one ink: bright above, normal below
    ld c, CHART_INK_RECEIVE | #40
.ink = $ - 1                    ; SendInit selects magenta for this command
    call Display.setAttr
    ld a, (.ink)
    and 7
    ld c, a
    ld a, CHART_ROW + 1
    call Display.setAttr
    ld hl, #4747                ; white scale
    ld (#5A60 + CHART_WIDTH / 8), hl
    ld (#5A80 + CHART_WIDTH / 8), hl
; The chart with no columns: dots at the top, the middle and 0.
ChartGrid:
    ld hl, #5060
    call Display.clearRow
    ld hl, #5080
    call Display.clearRow
    ld hl, #5060                ; y=152
    call .dots
    ld hl, #5760                ; y=159
    call .dots
    ld hl, #5680                ; y=166
.dots:
    ld b, CHART_WIDTH / 8
.dot:
    ld (hl), CHART_DOTS
    inc l
    djnz .dot
    ret

; Speed chart, as on Next: 240 columns of 1 to 15 pixels across the whole
; operation. The columns that its progress has reached since the last sample
; take the speed measured meanwhile.
CHART_ROW equ QUEUE_PROGRESS_ROW ; and the next: no rule shares their attributes
CHART_WIDTH = 240               ; the scale takes the last two cells
CHART_HEIGHT = 15               ; from the dots at 0 to the dots at the top
CHART_DOTS = #88
CHART_STEP = 12                 ; ticks of Wifi.rx_ticks, as every other speed
; Uninitialized RAM between the tick counter and the IM2 routine.
chart_rates equ Wifi.LFN_NOTICE_TICKS + 1 ; 1/CHART_HEIGHT KB/s, one byte per column
chart_x     equ chart_rates + CHART_WIDTH ; columns in use; #FF before the first file
chart_scale equ chart_x + 1               ; KB/s at the top; 0 before the first column
chart_bytes equ chart_scale + 1           ; payload byte count at the last sample
chart_ticks equ chart_bytes + 2           ; and its Wifi.rx_ticks
chart_rate  equ chart_ticks + 2           ; speed for the next columns; 0 = none yet
    ASSERT chart_rate + 1 <= Wifi.IM2_ISR, "Speed chart overlaps the IM2 routine!"
    ASSERT high chart_rates = high chart_rate, "The chart state must share a page!"
    ASSERT CHART_ROW = 19, "The chart addresses are rows 19 and 20!"

; Payload bytes over their ticks: compressed files count as transmitted.
ChartSample:
    call .window
    cp CHART_STEP
    ret c
.sample:                        ; A = ticks, HL = now
    ld (chart_ticks), hl
    push af
    ld hl, (Wifi.operation_state_wire_bytes)
    ld bc, (Wifi.done_lo)
    add hl, bc
    ld bc, (chart_bytes)
    ld (chart_bytes), hl
    or a
    sbc hl, bc
    ; bytes * 50 * 15 / (ticks * 1024) = (bytes / 64) * 47 / ticks
    ld b, 6
.shift:
    srl h
    rr l
    djnz .shift
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl                  ; * 48 fits: carry clear
    sbc hl, de
    pop af
    ld c, a                     ; B = 0 after DJNZ
    call Wifi.Div16
    ld a, h
    or a
    ld a, l
    jr z, .rate
    ld a, 255
.rate:
    ; Average with the previous speed: a column can last many samples.
    ld hl, chart_rate
    inc (hl)
    dec (hl)
    jr z, .first
    add a, (hl)
    rra
.first:
    ld (hl), a
    call Progress256
.fill:                          ; A = progress, 0..255
    ld c, a
    rrca
    rrca
    rrca
    rrca
    and 15
    ld b, a
    ld a, c
    sub b                       ; 0..240
    ld hl, chart_x
    ld e, (hl)                  ; E = first new column
    cp e
    ret z
    ret c
    ld (hl), a
    ld d, a                     ; D = columns in use
    sub e
    ld b, a
    ld a, (chart_rate)
    ld c, a
    ld a, e
    add a, low chart_rates
    ld l, a
.store:
    ld (hl), c
    inc l
    djnz .store
; The top of the chart is the next whole KB/s above its highest column. Only
; the new columns are drawn unless the scale grows.
    ld a, c
.scale:                         ; B = 0 after DJNZ
    inc b
    sub CHART_HEIGHT
    jr nc, .scale
    ld l, low chart_scale
    ld a, (hl)
    cp b
    jr nc, .draw
    ld (hl), b
    push de
    push bc
    call ChartGrid
    ld a, -1                    ; level with the top dots
    ld (font64_y_offset), a
    ld hl, CHART_ROW | 61 << 8
    ld (font64_y), hl           ; L = row, H = column
    pop hl
    ld l, h
    call DrawWordRight2_64
    ld a, 'K'
    call putChar64
    ld hl, CHART_ROW + 1 | 63 << 8
    ld (font64_y), hl
    xor a                       ; level with the dots at 0
    ld (font64_y_offset), a
    call putDigit64
    pop de
    ld e, 0
; Columns E..D-1: lines of rate / scale + 1 pixels, 1..15, from y=166.
; Equal columns of one cell are drawn together.
.draw:
    ld a, e
    add a, low chart_rates
    ld l, a
    ld h, high chart_rates
    ld a, e
    and 7
    ld b, a
    inc b
    ld a, 1
.bit:
    rrca
    djnz .bit
.same:
    ld c, a                     ; C = pixel mask
    inc e
    ld a, e
    cp d
    jr nc, .run
    and 7
    jr z, .run
    ld a, (hl)
    inc l
    cp (hl)
    jr nz, .rate_ready          ; A still holds the rate of the completed run
    ld a, c
    rrca                        ; bit 0 is clear until the cell boundary
    or c
    jr .same
.run:
    ld a, (hl)
.rate_ready:
    ld l, low chart_scale
.height:
    inc b
    sub (hl)
    jr nc, .height
    ld a, e
    dec a
    rrca
    rrca
    and #3F
    scf
    rra                         ; #80 | ((E - 1) >> 3)
    ld l, a
    ld h, #56
.line:
    ld a, (hl)
    or c
    ld (hl), a
    dec h
    bit 3, h
    jr z, .next
    ld h, #57                   ; from row 20 up to row 19
    ld a, l
    xor #80 ^ #60
    ld l, a
    dec b
    jr z, .done                 ; the column stops just below the middle
    ; Each pixel is visited once per grid. Invert only the covered dots at y=159.
    ld a, (hl)
    xor c
    ld (hl), a
    dec h
.next:
    djnz .line
.done:
    ld a, e
    cp d
    jr c, .draw
    ret

; HL = now, A = ticks since the last sample, at most 255.
.window:
    ld hl, (Wifi.rx_ticks)
    ld bc, (chart_ticks)
    push hl
    or a
    sbc hl, bc
    ld a, h
    or a
    ld a, l
    pop hl
    ret z
    ld a, 255
    ret
    ENDIF

; =============================================================================
; OVERALL PROGRESS: the operation's percentage (and the Next chart position)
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

    IFDEF NEXT_UART
UpdateProgressBar:
    ELSE
; A = progress of the operation, 0..255.
Progress256:
    ENDIF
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
    IFDEF NEXT_UART
    ld hl, (calc_total_hi)
    ld a, h : or l : jr nz, .do_shift
    ld hl, (calc_total_lo)
    ld a, h : or a : jr z, .calc_now   ; keep done*256 in 16 bits

.do_shift:
    ld hl, calc_total_hi + 1 : call Wifi.ShiftRightOnce32
    ld hl, calc_done_hi + 1  : call Wifi.ShiftRightOnce32
    jr .normalize_loop

.calc_now:
    ld bc, (calc_total_lo)
    ld hl, (calc_done_lo)
    ld a, b : or c : ret z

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
    ld a, (Wifi.queue_manifest_loaded)
    ld c, a
    ld hl, Wifi.session_bytes_lo
    pop af
    call @L2.Far : db L2E_CHART_TO
    ret
    ELSE
    ; The first two bytes of the total that are not zero give 8 exact bits.
    ld hl, calc_total_hi + 1
    ld b, 2
.lead:
    ld a, (hl)
    or a
    jr nz, .found
    dec hl
    djnz .lead
.found:
    ld b, (hl)
    dec hl
    ld c, (hl)                  ; BC = total
    ld de, calc_done_lo + 1 - calc_total_lo
    add hl, de
    ld d, (hl)
    dec hl
    ld e, (hl)
    ex de, hl                   ; HL = the same bytes done
    bit 7, b
    jr z, .divide
    srl b
    rr c
    srl h
    rr l
.divide:
    ld d, 8
.bit:
    add hl, hl
    sbc hl, bc
    jr nc, .one
    add hl, bc                  ; carry: this bit is 0
.one:
    rla
    dec d
    jr nz, .bit
    xor 255
    ret

; Redraw the percentage. At the end of the operation also complete the chart.
UpdateProgressBar:
    call Progress256
    push af
    ld h, 0
    ld l, a
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    add hl, hl
    add hl, hl                  ; * 100: H = 0..99
    ld a, h
    call StatusPercent
    pop af
    inc a
    ret nz
    ld a, (chart_x)
    cp CHART_WIDTH
    ret nc                      ; complete, or not started
    or a
    ld a, 255
    jp nz, ChartSample.fill
    call ChartSample.window     ; all done before the first sample
    or a
    jr nz, .last
    inc a
.last:
    jp ChartSample.sample
    ENDIF

InitProgressGate:
    ld hl, (Wifi.total_size_lo)
    ld de, (Wifi.total_size_hi)
    ld bc, BAR_BLOCKS - 1
    add hl, bc
    jr nc, .ipg_shift
    inc de
    ld a, d : or e : jr z, .ipg_clamp ; ceil must not wrap at the u32 limit
.ipg_shift:
    ld b, 5
    call Wifi.ShiftRightN_32
    ld a, d : or e : jr z, .ipg_fit
.ipg_clamp:
    ld hl, #ffff
.ipg_fit:
    ld a, h : or l : jr nz, .ipg_store
    inc hl
.ipg_store:
    ld (Wifi.bar_step), hl
    ld (Wifi.bar_countdown), hl
    ret

MaybeUpdateProgressBar:
    ; Gate the percentage and the file bar by transferred bytes.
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
INFO_TICK_STEP = 50           ; Classic refresh; Next uses Wifi.stats_tick_hz
INFO_FIRST_TICKS_50 = 5       ; first payload sample after ~100 ms
INFO_FIRST_TICKS_60 = 6

MaybeUpdateTransferInfo:
    IFDEF NEXT_UART
    ld a, (Wifi.IM2_TICKS)
    call @L2.Far : db L2E_ANIMATE
    ELSE
    call ChartSample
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
    ; U1: percentage/minibar already advanced by MaybeUpdateProgressBar (byte gate).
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

    IFDEF NEXT_UART
RATE_TICKS equ eta_product      ; whole time of the file, as ETA
    ELSE
RATE_TICKS equ Wifi.rx_ticks
    ENDIF

; UpdateTransferInfo - recompute KB/s + ETA and paint digits only
UpdateTransferInfo:
    call Wifi.ReadXferElapsedTicks32
UpdateTransferInfoAtTicks:
    IFDEF NEXT_UART
    call NextTransferStats
    ret z
    jr .paint
    ELSE
    ld (eta_product), hl
    ld (eta_product + 2), de
    ld a, d : or e : or h : or l : ret z  ; keep the previous sample at zero ticks
    ; Per-current-file stats (timer restarts each file via InitProgressGate)
    ; Classic counts raw payload or complete z1/z2 frames, including headers.
    ld hl, (Wifi.done_lo) : ld (calc_done_lo), hl
    ld de, (Wifi.done_hi) : ld (calc_done_hi), de
    ld a, d : or e : or h : or l : ret z

    call .scale_rate_bytes

    ; If ticks * 512 exceeds 40 bits the 37-bit numerator is smaller.
    ld hl, (RATE_TICKS)
    ld de, (RATE_TICKS + 2)
    call Wifi.TooFewTicks
    jp c, .speed_kept           ; small files keep the previous speed
    xor a
    ld b, 9
.den_shift:
    add hl, hl : rl e : rl d : rla
    djnz .den_shift
    jr c, .speed_subone
    ld (denominator_high), a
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
    ld a, (denominator_high) : ld c, a
    ld a, (rate_high) : sbc a, c
    jr c, .speed_subone

.speed_at_least_one:
    ; Round to nearest integer, then use a bounded subtract: the display caps
    ; at SPEED_MAX and this path runs only at the ~1 Hz UI cadence.
    ; denominator/2 is ticks*256, available directly from its bytes.
    ld hl, (Wifi.operation_state_rate_bytes)
    ld de, (Wifi.operation_state_rate_bytes + 2)
    ld c, 0
    ld a, (RATE_TICKS)
    ld b, a
    add hl, bc
    ex de, hl
    ld bc, (RATE_TICKS + 1)
    adc hl, bc
    ex de, hl
    ld a, (RATE_TICKS + 3) : ld c, a
    ld a, (rate_high) : adc a, c
    ld (remainder_high), a
    ld bc, 0                         ; quotient
.speed_div_loop:
    push bc
    ld bc, (calc_total_lo)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (calc_total_hi)
    sbc hl, bc
    ex de, hl
    ld a, (denominator_high) : ld c, a
    ld a, (remainder_high) : sbc a, c
    ld (remainder_high), a
    ; Keep each subtraction. The final underflow remainder is unused.
    pop bc
    jr c, .speed_div_done
    inc c
    ld a, c : cp SPEED_MAX : jr c, .speed_div_loop
.speed_div_done:
    ld a, c
    jr .speed_ready

.speed_subone:
    xor a
.speed_ready:
    ld (xfer_speed_kbs), a
.speed_kept:
    ; ETA divides remaining original bytes by the rate of decoded progress.
    call LoadFileProgressIntoCalc
    ld a, d : or e : or h : or l : ret z
    call .scale_rate_bytes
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
    ENDIF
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

    IFDEF NEXT_UART
NextTransferStats:
    ld (eta_product), hl
    ld (eta_product + 2), de
    ld a, d : or e : or h : or l : ret z
    ld a, (Wifi.stats_tick_hz)
    ld b, a
    ld a, (Wifi.queue_manifest_loaded)
    ld c, a
    ld hl, Wifi.session_bytes_lo
    ld de, xfer_speed_kbs
    call @L2.Far : db L2E_TRANSFER_STATS
    ret
    ELSE
.scale_rate_bytes:
    ; Scale the byte numerator by Hz/2. Classic is fixed at 50 Hz; Next may
    ; report 50 or 60 Hz.
    ; Exact-byte rate, rounded to nearest integer:
    ; bytes * Hz / (ticks * 1024) = bytes * (Hz/2) / (ticks * 512).
    ; A:DEHL keeps all 37 numerator bits, even for a full u32 file.
    ld b, 25
    xor a
    ld h, a : ld l, a : ld d, a : ld e, a
.rate_multiply:
    push bc
    ld bc, (calc_done_lo) : add hl, bc : ex de, hl
    ld bc, (calc_done_hi) : adc hl, bc : ex de, hl
    adc a, 0
    pop bc
    djnz .rate_multiply
    ld (rate_high), a
    ld (Wifi.operation_state_rate_bytes), hl
    ld (Wifi.operation_state_rate_bytes + 2), de
    ret
    ENDIF

    IFNDEF NEXT_UART
; Exact ETA = remaining bytes * elapsed ticks / (done bytes * tick Hz).
; Input DEHL=remaining, eta_product=32-bit ticks,
; rate_high:rate_bytes=done*(Hz/2), nonzero (40 bits).
; Both multiplication and restoring division take 32 rounds. A quotient
; overflow is already far beyond the 99:59:59 display.
CalculateEtaSeconds:
    ld (calc_total_lo), hl : ld (calc_total_hi), de
    xor a
    ld h, a : ld l, a : ld d, a : ld e, a
    ld b, 32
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

    ; DEHL is the high product word. It must be below the divisor for the
    ; quotient to fit 32 bits. A 40-bit remainder also covers the full divisor.
    xor a
    ld (remainder_high), a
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
    ld a, (remainder_high) : rla : ld (remainder_high), a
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
    ld a, (rate_high) : ld c, a
    ld a, (remainder_high) : sbc a, c
    jr c, .restore
    ld (remainder_high), a
    pop bc : pop bc
    ret
.restore:
    pop de : pop hl
    ret
.saturated:
    ld hl, #FFFF : ld d, h : ld e, l
    ret
rate_high: db 0                    ; fifth byte of the exact byte-rate numerator
denominator_high: db 0             ; fifth byte of ticks * 512
remainder_high: db 0               ; fifth byte of the restoring remainder
    ENDIF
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

    IFNDEF NEXT_UART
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
    ENDIF

; Pure saturated HH:MM:SS conversion. Input DEHL=unsigned seconds.
; Output A=hours (0..99), L=minutes, E=seconds (0..59).
; Destroys AF, BC, DE, HL; no persistent state changes.
ConvertSeconds32:
    IFDEF NEXT_UART
    call @L2.Far : db L2E_CONVERT_SEC
    ret
    ELSE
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
    ENDIF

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
    xor a                   ; A8-A15 low: read all eight half-rows at once
    in a, (#FE)
    or #E0
    cp #FF                  ; CF=0: no key bit is low
    ret

; BREAK while idle: exit only on a second BREAK. Any other key (CF=0) or
; network data (CF=1) keeps BridgeZX running.
AskExit:
    IFNDEF NEXT_UART
    ld a, (caller_sp + 1)        ; a kept caller's SP is at least #FF01
    or a
    ret z                        ; BASIC overlaps this payload: keep listening
    ENDIF
    ld hl, msg_status_ask_exit
    ld c, ATTR_STATUS_WARN
    call Display.showStatus
    ld e, WAIT_NETWORK | WAIT_EXITS
    jr WaitKeyStart

; The last key before leaving: BREAK needs no question.
WaitLastKey:
    ld e, WAIT_EXITS
    jr WaitKeyStart

WAIT_NETWORK = 1                ; E flags: UART data ends the wait
WAIT_EXITS = 2                  ; BREAK leaves without asking

; WaitKeyOrNetwork — CF=1 when UART data wakes the pause, CF=0 on key.
; uartReady soft-caches the first byte so Wifi.recv can parse it normally.
WaitKeyOrNetwork:
    ld e, WAIT_NETWORK
    jr WaitKeyStart

WaitKey:
    ld e, 0
WaitKeyStart:
    ei
    ; Release with timeout — BREAK (CAPS+SPACE) or sticky CAPS must not hang forever
    ld l, 250               ; ~5s max wait for release @50Hz
.wk_wait_release:
    call .wk_frame
    ret c
    call AnyKeyDown
    jr nc, .wk_wait_press   ; all clear
    dec l
    jr nz, .wk_wait_release
    ; Timed out still held: a held BREAK is not the second one, so that wait
    ; ends and the idle loop asks again. Others accept the next edge.
    or a                    ; clear CF left set by AnyKeyDown
    bit 1, e
    ret nz

.wk_wait_press:
    call .wk_frame
    ret c
    call AnyKeyDown
    jr nc, .wk_wait_press
    ; Prefer release so the same BREAK doesn't re-trigger cancel immediately
    ; (for what is left of L, or 256 frames).
.wk_post_rel:
    ; BREAK, also when CAPS SHIFT was seen before SPACE.
    call CheckBreak
    jr z, .wk_break
    call .wk_frame
    ret c
    call AnyKeyDown
    ret nc
    dec l
    jr nz, .wk_post_rel
    or a
    ret

.wk_break:
    bit 1, e
    jr z, AskExit
    IFDEF NEXT_UART
    jp Wifi.ExitToNextZXOS
    ELSE
    jp Wifi.ExitToBasic
    ENDIF

.wk_frame:
    halt
    ld a, e
    and WAIT_NETWORK
    ret z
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
    ret

; Keep the prompt in the top band so the bottom error reason remains visible.
showPressKey:
    call @showInitMsg
    db "Press any key", 0
    ret

; =============================================================================
; UI RESET + TEXTOS COMUNES
; =============================================================================
Wifi_UiClearTransferArea:
    ld d, QUEUE_INFO_ROW

    ; Clear pixels + attributes from the info row down: Next's notice reaches
    ; row 21, where Classic keeps its separator.
    IFDEF NEXT_UART
    ld e, 22
    ELSE
    ld e, 21
    ENDIF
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
    ld hl, drive_unseen
    ld a, (hl)
    ld (hl), 0
    or a
    call nz, ShowDrive
    call QueueDrawListeningStatus ; a rejected update leaves its own path there
showWaiting:
    ld hl, msg_status_waiting
    jp showStatusConnecting.neutral

drive_unseen: db 0              ; an update changed the drive behind the screen

GoHome:
    call EsxDOS.homeDrive
    call ShowDrive
    ret c
    jp QueueDrawListeningStatus
; Show the card and the directory of the default drive. CF=1: not readable.
ShowDrive:
    call EsxDOS.queryDiskUsage
    call @drawDiskUsage
    jp EsxDOS.getCurrentDir

; D while waiting: receive on the next drive, in its current directory.
ChangeDrive:
    ld a, (EsxDOS.disk_others)
    or a
    ret z                        ; there is only one
    ld b, 16                     ; bounded: never hang if media disappears
.next:
    push bc
    call EsxDOS.nextDrive
    call ShowDrive
    pop bc
    jr nc, .ok
    djnz .next
    ret
.ok:
    call QueueDrawListeningStatus
.release:
    halt
    ld a, #FD
    in a, (#FE)
    and 4
    jr z, .release
    halt                         ; a bouncing key must not change it twice
    ret

msg_status_receiving_file: db "Receiving "
    IFDEF NEXT_UART
msg_status_receiving_count: db " 00/ 00", 0
    ELSE
msg_status_receiving_count: db " 00/ 00 (00%)", 0
    ENDIF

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
ui_scratch_end    = xfer_start_frames_hi + 2
    endmodule
