; ============================================
; BOOT — Entry point and visual banner
; Ported from NetManZX
; ============================================

BANNER_META_COL64 = 32
BANNER_META_ROW = 1
BANNER_META_Y_OFFSET = -1
SAFE_MODE_COL64 = 64 - 9

; Right side of the top information band. An 8-character capacity field and
; 12 bar glyphs share all 20 font64 columns with a fixed boundary.
DISK_FIELD_CELL = 22
DISK_FIELD_CELLS = 10
DISK_FIELD_HEIGHT = 7
DISK_FIELD_COL64 = 44
DISK_BAR_COL64 = 52
DISK_BAR_SEGMENTS = 12
DISK_BAR_MAX_QUARTERS = DISK_BAR_SEGMENTS * 4
DISK_FIELD_END_COL64 = 64
DISK_GLYPH_FULL = 128
DISK_GLYPH_THREE_QUARTER = 129
DISK_GLYPH_HALF = 130
DISK_GLYPH_QUARTER = 131
DISK_GLYPH_EMPTY = 132
DISK_FIELD_ADDR = #4240 + DISK_FIELD_CELL

BAUD_PREF_AUTO = 0
BAUD_PREF_FAST = 1
BAUD_PREF_SAFE = 2

    IFNDEF NEXT_UART
    include "banner_logo.inc"
    ENDIF

start:
    IFNDEF NEXT_UART
    ld (caller_sp), sp
    ld (caller_ix), ix
    ENDIF
    ld sp, stack_top
    ld iy, #5C3A
    IFNDEF NEXT_UART
    call SaveCaller
    ELSE
    ld a, h
    or l
    jr z, .cold
    ld a, (hl)
    cp '!'
    jp z, RelaunchLoader         ; a reloaded image restarts through its own loader
.cold:
    ENDIF
    call ConfigureServerPort

    call Display.clrscr
    IFDEF NEXT_UART
    ld hl, (NEXT_BANNER_MAGIC_ADDR)
    ld de, -NEXT_BANNER_MAGIC
    add hl, de
    ld a, h
    or l
    jp nz, missingBannerLoader
    call NEXT_BANNER_SHOW_ADDR
    call L2.Load                 ; before .close_handles drops the dot's file
    jp c, missingBannerLoader
    call L2.Far : db L2E_INIT
    ENDIF
    call Wifi.setup_im2
    setLineColor 0, Display.ATTR_BANNER_TOP
    setLineColor 1, Display.ATTR_BANNER_TOP
    IFNDEF NEXT_UART
    call drawLogo
    call drawBadge
    ENDIF
    call UI.QueueDrawInitialShell

    IFDEF NEXT_UART
    ld hl, (send_arg_ptr)
    ld a, h
    or l
    jr nz, .dir_ready             ; sending keeps the browser's current directory
    ENDIF

.configure_dir:
    ld hl, (download_arg_ptr)
    call EsxDOS.configureDownloadDir
    jr nc, .dir_ready
    ld hl, msg_dir_error
    ld c, UI.ATTR_STATUS_FAIL
    call Display.showStatus
    IFDEF NEXT_UART
    jp waitKeyReturnToLoader     ; UART has not been initialized
    ELSE
    ei
.dir_failed:
    halt                        ; payload replaced the caller's stack: cannot RET
    jr .dir_failed
    ENDIF
.dir_ready:

    ; Copy/use the dot arguments before any esxDOS call can reuse their buffer.
    ; Then close stale handles left by NMI/reset or the self-reloader.
    ld b, 16
.close_handles:
    push bc
    ld iy, #5C3A
    ld a, b
    dec a
    rst #08
    db #9B
    pop bc
    djnz .close_handles

    call drawBannerMeta

    IFDEF NEXT_UART
    ld hl, (send_arg_ptr)
    ld a, h
    or l
    jp nz, UI.SendStart
    ENDIF

    IFNDEF NEXT_UART
    ld a, (warm_restart_mode)
    or a
    jr nz, .warm_restart
    ENDIF
    call showInitMsg
    db "Initializing UART...", 0
    call Uart.init
    call Wifi.CrcInitTable

    call showInitMsg
    db "Initializing Wi-Fi...", 0
    call Wifi.init
    IFNDEF NEXT_UART
    jr .ready

.warm_restart:
    call EsxDOS.promoteLoader    ; the loader is not resident: the next .brzx loads it
    call showInitMsg
    db "Applying update...", 0
    call Wifi.CrcInitTable
.warm_restore:
    call Wifi.Wifi_RestoreListen
    jr nc, .warm_ready
    ld a, (warm_restart_mode)
    dec a
    ld (warm_restart_mode), a
    jr z, .warm_fallback
    ld b, 50                     ; ~1 s quiet window before retry
.warm_retry_wait:
    halt
    djnz .warm_retry_wait
    jr .warm_restore
.warm_fallback:
    call Wifi.init
    jr .ready
.warm_ready:
    call Wifi.showListeningInfo
    ENDIF

.ready:
    IFDEF NEXT_UART
    ld a, (baud_preference)
    cp BAUD_PREF_SAFE
    jr z, .selectSafeBaud
    call Wifi.Enable2000000
    jr nc, .fastBaudResult
    call Wifi.init
    xor a
.fastBaudResult:
    or a
    jr nz, .recv
    ld a, (baud_preference)
    cp BAUD_PREF_FAST
    jr z, .fastBaudUnavailable
.selectSafeBaud:
    call Wifi.Enable230400
    jr nc, .safeBaudReady
    call Wifi.init
.safeBaudReady:
    ld a, 1
    ld (safe_mode_notice_pending), a
    jr .recv
.fastBaudUnavailable:
    ld hl, msg_fast_unavailable
    ld c, UI.ATTR_STATUS_FAIL
    call Display.showStatus
    call UI.WaitKey
    jp Wifi.ExitToNextZXOS
    ENDIF
.recv:
    ei
    jp Wifi.recv

; HL = esxDOS/NextZXOS dot-command arguments, or 0.
; Receive options precede the optional TCP port and download directory.
; Invalid port values keep the compiled default (6144).
ConfigureServerPort:
    ld de, download_arg_ptr       ; reset every option before parsing
    ld b, BOOT_ARG_STATE_BYTES
    xor a
.clearState:
    ld (de), a
    inc de
    djnz .clearState
    IFDEF DEV_SYSTEM_DIRS
    inc a
    ld (allow_system_dirs), a
    ENDIF
    ld a, h
    or l
    ret z
    ld a, (hl)
    cp '!'                        ; internal marker from payload self-reload
    jr nz, .skipSpaces
    ld a, 3                       ; warm restore attempts before asking for a key
    ld (warm_restart_mode), a
    inc hl
.skipSpaces:
    ld a, (hl)
    cp ' '
    jr nz, .firstDigit
    inc hl
    jr .skipSpaces
.firstDigit:
    or a
    ret z
    cp 13
    ret z
    cp '-'
    jr nz, .portOrPath
    IFDEF NEXT_UART
    ld de, .optSend
    call .matchOption
    jp z, .sendOption
    ld de, .optFast
    call .matchOption
    jp z, .fastOption
    ld de, .optSafe
    call .matchOption
    jp z, .safeOption
    ENDIF
    ld de, .optUnsafe
    call .matchOption
    jr nz, .portOrPath
    ld a, 1
    ld (allow_system_dirs), a
    jr .skipSpaces
.portOrPath:
    ld a, (hl)
    call .portChar
    jr z, .path
    jr c, .path
    ld (port_arg_start), hl
    push hl
    pop ix
    ld hl, 0
    ld d, h                       ; D stays zero for ADD HL,DE
.parseDigit:
    ld a, (ix + 0)
    call .portChar
    jr z, .valid
    jr c, .notPort
    sub '0'
    ld e, a
    ld b, h
    ld c, l
    add hl, hl
    jr c, .overflow
    add hl, hl
    jr c, .overflow
    add hl, bc
    jr c, .overflow
    add hl, hl
    jr c, .overflow
    add hl, de
    jr c, .overflow
    inc ix
    jr .parseDigit
.valid:
    ld a, h
    or l
    jr z, .overflow               ; port zero keeps the compiled default
    ld hl, (port_arg_start)
.trimZeros:
    ld a, (hl)
    cp '0'
    jr nz, .copyPort
    inc hl
    jr .trimZeros                ; fit the five significant digits + NUL
.copyPort:
    ld de, Wifi.server_port_text
.copy:
    ld a, (hl)
    call .portChar
    jr z, .terminate
    jr c, .terminate
    ld (de), a
    inc hl
    inc de
    jr .copy
.terminate:
    xor a
    ld (de), a
.overflow:                        ; resume after the port token at IX
    push ix
    pop hl
.skipPort:
    ld a, (hl)
    call .portChar
    jr z, .findPath
    jr c, .notPort
    inc hl
    jr .skipPort
.notPort:
    ld hl, (port_arg_start)       ; a nonnumeric first token is a directory
    jr .path
.findPath:
    ld a, (hl)
    cp ' '
    jr z, .advancePath
    cp ':'
    jr z, .advancePath
    or a
    ret z
    cp 13
    ret z
.path:
    ld (download_arg_ptr), hl
    ret
.advancePath:
    inc hl
    jr .findPath

; A = argument byte. Z=1: it ends the token (NUL, CR, ':' or space).
; Otherwise C=1 when it is not a decimal digit.
.portChar:
    or a
    ret z
    cp 13
    ret z
    cp ':'
    ret z
    cp ' '
    ret z
    cp '0'
    ret c
    cp '9' + 1
    ccf
    ret

    IFDEF NEXT_UART
.sendOption:
    ld (send_arg_ptr), hl
    ret
.fastOption:
    ld a, BAUD_PREF_FAST
    jr .storeSpeedOption
.safeOption:
    ld a, BAUD_PREF_SAFE
.storeSpeedOption:
    ld (baud_preference), a
    jp .skipSpaces
    ENDIF

; HL points to '-', DE to an uppercase option name. On a complete match
; return Z with HL at the delimiter. On a mismatch restore the token start.
.matchOption:
    push hl
    inc hl
.matchChar:
    ld a, (de)
    or a
    jr z, .matchDelimiter
    ld b, a
    ld a, (hl)
    and #DF
    cp b
    jr nz, .mismatch
    inc de
    inc hl
    jr .matchChar
.matchDelimiter:
    ld a, (hl)
    or a
    jr z, .matched
    cp 13
    jr z, .matched
    cp ' '
    jr nz, .mismatch
.matched:
    pop de
    ret
.mismatch:
    pop hl
    ret

.optUnsafe: db "UNSAFE", 0
    IFDEF NEXT_UART
.optFast: db "FAST", 0
.optSafe: db "SAFE", 0
.optSend: db "SEND", 0
    ENDIF

port_arg_start:
    dw 0
download_arg_ptr:
    dw 0
allow_system_dirs: db 0
warm_restart_mode: db 0
    IFDEF NEXT_UART
baud_preference: db BAUD_PREF_AUTO
send_arg_ptr: dw 0
safe_mode_notice_pending: db 0
    ENDIF
BOOT_ARG_STATE_BYTES = $ - download_arg_ptr   ; all zero before parsing
    ASSERT BAUD_PREF_AUTO == 0
    IFDEF NEXT_UART
msg_fast_unavailable: db "FAST unavailable", 0
    ENDIF
msg_dir_error:
    IFDEF NEXT_UART
    db "DIR ERR - press key", 0
    ELSE
    db "DIR ERR - reset", 0
    ENDIF

; ============================================
; Badge + separator (ported from NetManZX)
; ============================================

; SpectalkZX-style badge: dithered triangle with color transitions
; Row 0 (top): 4 cells at bytes 28-31 (staggered)
; Row 1 (bot): 5 cells at bytes 27-31 (full)
    IFNDEF NEXT_UART
; Experiment B: four 4-px bands on pixel rows 3..12 (height of the "e"),
; 1 px left every 2 scanlines; each cell holds only black and one colour.
badge_top:
    db #00, #00, #00, #0F, #0F, #1E, #1E, #3C
badge_bot:
    db #3C, #78, #78, #F0, #F0, #00, #00, #00
    ASSERT badge_bot == badge_top + 8

drawBadge:
    ld hl, #401C            ; Row 0, scanline 0, byte 28
    ld c, 4
    ld de, badge_top
    call .drawCells         ; leaves C and DE = badge_bot
    ld hl, #403C            ; Row 1, scanline 0, byte 28
    call .drawCells
    ld hl, #581C            ; Row 0, cell 28
    call .attrs
    ld l, #3C               ; Row 1, cell 28
.attrs:
    ld (hl), 01000010b      ; P=black I=red BRIGHT
    inc l
    ld (hl), 01000110b      ; P=black I=yellow BRIGHT
    inc l
    ld (hl), 01000100b      ; P=black I=green BRIGHT
    inc l
    ld (hl), 01000001b      ; P=black I=blue BRIGHT
    ret

; Draw triangular dither pattern in C consecutive cells
; Input: HL = screen address (scanline 0), C = number of cells
.drawCells:
    ld b, 8
.scanLoop:
    push bc
    push hl
    ld a, (de)
    ld b, c                 ; B = number of cells
.byteLoop:
    ld (hl), a
    inc l
    djnz .byteLoop
    pop hl
    inc h                   ; next scanline
    inc de
    pop bc
    djnz .scanLoop
    ret

; Unpack the wordmark into the idle receive buffer with the wire decoder,
; copy its 16 scanlines to rows 0-1 and give "zx" its cyan cells.
drawLogo:
    ld hl, logo_lz_end
    ld (Wifi.compressed_end), hl
    ld hl, logo_lz
    ld de, buffer
    call Wifi.DecompressBlock
    ld hl, buffer
    ld de, #4000
    ld a, LOGO_ROWS
.row:
    push af
    push de
    ld bc, LOGO_BYTES
    ldir
    pop de
    ex de, hl
    call UI.font64NextScan
    ex de, hl
    pop af
    dec a
    jr nz, .row
    ld hl, #5800 + LOGO_CYAN_CELL
    call .cyan
    ld l, #20 + LOGO_CYAN_CELL
    call .cyan
    ld l, 0                     ; HL = #5800
    ld b, LOGO_BYTES
.shade:
    res 6, (hl)                 ; upper logo cells only; metadata stays bright
    inc l
    djnz .shade
    ret
.cyan:
    ld b, LOGO_CYAN_CELLS
.cell:
    ld (hl), 01000101b      ; P=black I=cyan BRIGHT
    inc l
    djnz .cell
    ret
    ENDIF

    IFNDEF NEXT_UART
; HL = arguments, preserved. start has stored the dot entry SP and IX. Keep
; that caller only while BASIC leaves SEND_RAM_LOW..SEND_RAM_END free, as the
; loader checks for -send; a warm reload ('!') takes the caller its
; predecessor parked. caller_sp = 0 means idle BREAK cannot return.
SaveCaller:
    push hl
    ld a, (hl)
    cp '!'
    jr nz, .cold
    ld hl, CALLER_PARK
    ld a, (hl)
    ld (hl), 0                  ; a parked caller is taken once
    cp CALLER_MAGIC
    jr nz, .refuse              ; reloaded by a payload that parks none
    inc hl
    ld de, caller_ctx
    ld bc, CALLER_CTX_SIZE
    ldir
    jr .check
.cold:
    call SaveCallerState
.check:
    ld hl, (23653)              ; STKEND: first byte above BASIC's data
    ld de, SEND_RAM_LOW + 1
    or a
    sbc hl, de
    jr nc, .refuse
    ld hl, (caller_sp)
    ld de, SEND_RAM_END
    or a
    sbc hl, de
    jr nc, .keep
.refuse:
    ld hl, 0
    ld (caller_sp), hl
.keep:
    pop hl
    ret

; Also used by ClassicSend after it stores SP and IX.
SaveCallerState:
    ld a, i
    ld (caller_i), a
    ld hl, 23693                ; ATTR_P, MASK_P, ATTR_T, MASK_T
    ld de, caller_attrs
    ld bc, 4
    ldir
    ld a, (23624)               ; BORDCR
    ld (caller_bordcr), a
    ret

; A = 0 to return OK, else BASIC gets carry and esxDOS EIO (the reason is on
; screen). Restores the caller saved by start or ClassicSend; ROM CLS leaves
; BASIC's standard screen.
ReturnToBasic:
    or a
    jr z, .status
    ld a, 6                     ; esxDOS EIO
.status:
    ld (return_error), a
    di
    ld a, (caller_i)
    ld i, a
    im 1
    ld sp, (caller_sp)
    ld ix, (caller_ix)
    ld iy, #5C3A
    ld hl, caller_attrs
    ld de, 23693
    ld bc, 4
    ldir
    ld a, (caller_bordcr)
    ld (23624), a
    rrca
    rrca
    rrca
    and 7
    out (#FE), a
    ld a, 2
    ld (23659), a               ; ROM CLS requires the standard lower screen
    ei
    rst #18
    dw #0D6B                    ; ROM CLS through esxDOS
    ld a, (return_error)
    or a
    ret z
    scf
    ret

; RestartInstalledPayload parks these bytes, in this order, at CALLER_PARK.
caller_ctx:
caller_sp: dw 0
caller_ix: dw 0
caller_i: db 0
caller_bordcr: db 0
caller_attrs: ds 4
CALLER_CTX_SIZE = $ - caller_ctx
return_error: db 0
    ENDIF

    IFDEF NEXT_UART
; One-shot SAFE MODE notice: the first transfer clears it with the lower panel.
drawSafeModeIfPending:
    ld a, (safe_mode_notice_pending)
    or a
    ret z
    xor a
    ld (safe_mode_notice_pending), a

    ld a, 1
    ld (UI.font64_reduced), a
    ld a, 5                     ; row 20 scanlines 6..7 + row 21 scanlines 0..2
    ld (UI.font64_y_offset), a
    ld a, 20                    ; two pixels above the previous position
    ld e, SAFE_MODE_COL64
    ld hl, msg_safe_mode
    call UI.drawStr64At
    xor a
    ld (UI.font64_reduced), a
    ld (UI.font64_y_offset), a
    ret
msg_safe_mode: db "SAFE MODE", 0
    ENDIF

; Shared version/platform line; Next exposes it through transparent tiles.
drawBannerMeta:
    ld hl, 1 << 8 | (BANNER_META_Y_OFFSET & #FF)
    ld (UI.font64_y_offset), hl  ; and font64_reduced = 1
    ASSERT UI.font64_reduced == UI.font64_y_offset + 1
    call EsxDOS.queryDiskUsage
    call drawBannerPlatform
    xor a
    ld (UI.font64_y_offset), a
    ld (UI.font64_reduced), a
    jr drawDiskUsage

drawBannerPlatform:
    IFDEF NEXT_UART
        ld hl, msg_platform_next
    ELSE
        ld hl, msg_platform_classic
    ENDIF
    ld a, BANNER_META_ROW
    ld e, BANNER_META_COL64
    call UI.drawStr64At
    call EsxDOS.queryDosVersion
    jr c, .close
    IFDEF NEXT_UART
        ld a, b
        cp 'N'
        jr nz, .close
        ld a, c
        cp 'X'
        jr nz, .close
        ld a, d
        or e
        jr z, .close
        push de
        ld a, ' '
        call UI.putChar64
        pop de
        ld a, d
        push de
        call UI.DrawByte_64
        ld a, '.'
        call UI.putChar64
        pop de
        ld a, e
        call putBcd2
    ELSE
        ld a, h
        or l
        jr z, .close
        ld a, h
        cp #09                      ; long names start with esxDOS 0.9.0
        jr c, .version
        ld a, 'l'
        ld (Wifi.probe_lfn), a
        call EsxDOS.detectLfn
        jr nc, .supported           ; existing long path
        cp 5                        ; ENOENT: valid long path, file absent
        jr nz, .version
.supported:
        call .version               ; finish the version before moving the text cursor
        jp showSupportedLfnNotice
.version:
        call maybePutEsxVersion
    ENDIF
.close:
    ld a, ')'
    jp UI.putChar64

    IFNDEF NEXT_UART
showSupportedLfnNotice:
    ld a, 6                     ; first ink at y=167, above the rule at y=173
    ld (UI.font64_y_offset), a
    ld a, UI.QUEUE_PROGRESS_ROW
    ld e, LFN_NOTICE_COL64
    ld hl, msg_lfn_supported
    call UI.drawStr64At
    ld a, 3 * 50
    ld (Wifi.LFN_NOTICE_TICKS), a
    ret
msg_lfn_supported: db "LFN SUPPORTED", 0
LFN_NOTICE_COL64 = 64 - ($ - msg_lfn_supported - 1)
    ENDIF

drawDiskUsage:
    call clearDiskUsageField
    ld a, 2
    ld (UI.font64_y_offset), a
    ld hl, EsxDOS.disk_total
    ld b, 4
    call Wifi.OrBytes
    jr nz, .known
    ld a, (EsxDOS.disk_virtual)
    or a
    jr z, .done
    ld hl, msg_disk_virtual
    ld a, 2
    ld e, DISK_FIELD_COL64
    call UI.drawStr64At
    jr .done
.known:
    ld hl, msg_disk_prefix
    ld a, 2
    ld e, DISK_FIELD_COL64
    call UI.drawStr64At
    call putDiskTotal
    ld a, DISK_BAR_COL64
    ld (UI.font64_col), a
    ld b, DISK_BAR_SEGMENTS
    ld a, DISK_BAR_MAX_QUARTERS
    ld (disk_bar_max_quarters), a
    push bc
    call EsxDOS.usedDiskQuarters
    pop bc
    jr c, .done
    ld (disk_bar_quarters), a
    call drawDiskUsageBar
.done:
    xor a
    ld (UI.font64_y_offset), a
    ret

clearDiskUsageField:
    ld hl, DISK_FIELD_ADDR
    ld c, DISK_FIELD_HEIGHT
.scanline:
    push hl
    ld b, DISK_FIELD_CELLS
    xor a
.cell:
    ld (hl), a
    inc l
    djnz .cell
    pop hl
    call UI.font64NextScan
    dec c
    jr nz, .scanline
    ret

; Refresh the cached free space once after a complete operation.
queryAndRefreshDiskUsageBar:
    call EsxDOS.refreshDiskFree
    ret c

; Classic repaints from the first changed box; Next copies its tilemap rows.
refreshDiskUsageBar:
    ld a, (disk_bar_max_quarters)
    or a
    ret z
    IFNDEF NEXT_UART
    rrca
    rrca
    ld b, a
    ld a, (disk_bar_max_quarters)
    push bc
    ENDIF
    call EsxDOS.usedDiskQuarters
    IFNDEF NEXT_UART
    pop bc
    ENDIF
    ret c
    ld c, a                     ; new occupied quarter-segments
    ld a, (disk_bar_quarters)
    cp c
    ret z                       ; no screen writes when the glyphs are unchanged
    IFDEF NEXT_UART
    ld a, c
    ld (disk_bar_quarters), a
    or a                        ; preserve the successful disk-query result
    jp NEXT_BANNER_BAR_ADDR
    ELSE
    cp #FF
    jr z, .all
    cp c
    jr c, .range
    ld a, c
.range:
    and #FC
    ld e, a
    rrca
    rrca
    ld d, a                     ; first changed box
    ld a, b
    sub d
    ld b, a                     ; redraw through the right edge
    jr .position
.all:
    ld de, 0                    ; first successful sample draws the whole bar
.position:
    ld a, c
    ld (disk_bar_quarters), a
    ld a, DISK_BAR_COL64
    add a, d
    ld (UI.font64_col), a
    ld a, c
    sub e
    ld c, a                     ; new state at the first changed box
    ld a, 2
    ld (UI.font64_y), a
    ld (UI.font64_y_offset), a
    call drawDiskUsageBarSegments
    xor a
    ld (UI.font64_y_offset), a
    ret
    ENDIF

; Called after a complete non-final manifest while the client still waits for
; ACK/ER. Project this manifest onto cached free sectors; the comparatively
; slow F_GETFREE runs only if that projection reaches another visual state.
; Sub-sector remainders are deliberately deferred to the authoritative final
; sample, avoiding a persistent accumulator for at most 511 bytes per batch.
maybeQueryAndRefreshDiskUsageBar:
    ld a, (disk_bar_max_quarters)
    or a
    ret z
    ld hl, (queue_buf + 6)
    ld de, (queue_buf + 8)
    ld b, 9
    call Wifi.ShiftRightN_32

    ; Keep disk_free as the projection until a real query replaces it. The
    ; initial whole-operation preflight guarantees no normal underflow.
    ex de, hl                    ; DE=sector low word, HL=sector high word
    push hl
    ld hl, (EsxDOS.disk_free)
    or a
    sbc hl, de
    ex (sp), hl                  ; stack=projected low, HL=sector high word
    ex de, hl
    ld hl, (EsxDOS.disk_free + 2)
    sbc hl, de
    jr nc, .projected
    pop hl                       ; discard the uncommitted projected low word
    jr .query                    ; external consumption: sample immediately
.projected:
    ld (EsxDOS.disk_free + 2), hl
    pop hl
    ld (EsxDOS.disk_free), hl

    ld a, (disk_bar_max_quarters)
    call EsxDOS.usedDiskQuarters
    ld c, a
    ld a, (disk_bar_quarters)
    cp c
    ret nc
.query:
    jp queryAndRefreshDiskUsageBar

; A=occupied quarter-segments, B=visible segments. The font renderer keeps the bar
; on the label baseline; monochrome patterns avoid attribute clashes.
drawDiskUsageBar:
    ld c, a
drawDiskUsageBarSegments:
    IFDEF NEXT_UART
    ld a, (disk_bar_quarters)
    jp NEXT_BANNER_BAR_ADDR
    ELSE
.segment:
    ld a, c
    sub 4
    jr nc, .full
    ld c, 0
    neg
    add a, DISK_GLYPH_FULL      ; 128..132 = full through empty
    jr .draw
.full:
    ld c, a
    ld a, DISK_GLYPH_FULL
.draw:
    call UI.putChar64
    djnz .segment
    ret

    ENDIF

; disk_total contains 512-byte sectors. Keep the label within SD:999GB;
; capacities from 1000GB are compacted to 1TB.
putDiskTotal:
    ld hl, (EsxDOS.disk_total)
    ld de, (EsxDOS.disk_total + 2)
    ld b, 21
    call Wifi.ShiftRightN_32
    ld bc, 1000
    or a
    sbc hl, bc
    jr c, .gb
    ld hl, 1
    ld de, msg_unit_tb
    jr .emit
.gb:
    add hl, bc
    ld de, msg_unit_gb
.emit:
    push de
    ld a, h
    or a
    jr nz, .number
    ld a, l
    cp 10
    jr nc, .number
    ld a, DISK_FIELD_COL64 + 4  ; skip the transparent pad without clobbering HL
    ld (UI.font64_col), a
.number:
    call putU16
    pop hl
    jp UI.putStr64

; A = BCD byte, always two digits.
    IFDEF NEXT_UART
putBcd2:
    push af
    highNibbleA
    call putLowDigit
    pop af
putLowDigit:
    and 15
    jp UI.putDigit64

    ELSE
; A = BCD byte $89 -> "8.9" (esxDOS 0.8.9 packing).
putBcdDotted:
    push af
    call putHighDigit
    ld a, '.'
    call UI.putChar64
    pop af
    jr putLowDigit

; HL = esxDOS BCD nibbles ($0890 -> " 0.8.9"); ignore revision nibble.
maybePutEsxVersion:
    ld a, h
    or l
    ret z
    push hl
    ld a, ' '
    call UI.putChar64
    pop hl
    ld a, h
    push hl
    call putBcdDotted
    ld a, '.'
    call UI.putChar64
    pop hl
    ld a, l
putHighDigit:
    highNibbleA
putLowDigit:
    and 15
    jp UI.putDigit64

    ENDIF
; HL = 0..2048, no leading zeros.
putU16:
    xor a
    ld (put_started), a
    ld bc, 1000
    call .place
    ld bc, 100
    call .place
    ld bc, 10
    call .place
    ld a, l
    jp UI.putDigit64
.place:
    call Wifi.Div16
    push de
    ld a, (put_started)
    or l                        ; L = digit 0..9
    jr z, .skip                 ; leading zero
    ld (put_started), a         ; any nonzero value marks the first digit
    ld a, l
    call UI.putDigit64
.skip:
    pop hl
    ret

put_started: db 0
disk_bar_quarters: db #FF
disk_bar_max_quarters: db 0
msg_platform_next:
msg_platform_classic:
    include "probe_version.inc"
    IFDEF NEXT_UART
    db " (NextZXOS", 0
    ELSE
    db " (esxDOS", 0
    ENDIF
msg_disk_prefix: db "SD:", 0
msg_disk_virtual: db "SD:virtual", 0
msg_unit_gb: db "GB", 0
msg_unit_tb: db "TB", 0

; Show init message in the fixed top status band.
; String follows the CALL inline (null-terminated)
showInitMsg:
    pop hl                      ; HL = return address = start of string
    push hl
.scan:
    ld a, (hl)
    inc hl
    and a
    jr nz, .scan
    ex (sp), hl                 ; resume after the NUL; HL = string
    jp UI.QueueDrawTopStatus

    IFDEF NEXT_UART
; The restart code of the previous image entered here with "!" and its options.
; That image's resident loader may not match this payload, so nothing of it is
; used: install a staged loader, leave dot mode and start BRZXN again from main
; RAM. M_EXECCMD is not allowed inside a dot command; RST #20 ends this one.
M_EXECCMD = #8F
RelaunchLoader:
    inc hl
    ld de, relaunch_code.options
    ld b, 12
.copy:
    ld a, (hl)
    ld (de), a
    or a
    jr z, .copy_done
    inc hl
    inc de
    djnz .copy
    xor a
    ld (de), a
.copy_done:
    call EsxDOS.promoteLoader
    ld a, (L2.PAGE_PARK)         ; return the previous image's driver page
    ld (L2.page), a
    call L2.Check
    call nc, L2.Free
    di
    call Uart.capDisarm          ; NextZXOS gets the pulse interrupt mode back
    im 1
    nextreg #69, 0               ; the new loader saves this as the caller's video
    nextreg #15, 0
    nextreg #68, 0
    nextreg #43, 0
    nextreg #6B, 0
    ld hl, relaunch_code
    ld de, queue_buf
    ld bc, relaunch_code.end - relaunch_code
    ldir
    ld sp, queue_buf
    ld hl, queue_buf
.leave:
    rst #20                      ; NextZXOS: unpage dot memory, then jump to HL
relaunch_code:                   ; runs at queue_buf
    ld ix, queue_buf + .command - relaunch_code
    rst #8 : db M_EXECCMD        ; returns only if BRZXN did not start or failed
    nextreg #02, #01             ; soft reset: the NextZXOS menu, never a dead screen
.command: db "BRZXN "
.options: ds 13                  ; "-fast " or "-safe ", port digits, NUL
.end:

missingBannerLoader:
    ld hl, msg_banner_loader_required
    call Display.putStr
waitKeyReturnToLoader:
    ld de, 4000                  ; bounded release wait without relying on HALT/EI
.release:
    ld bc, #00FE
    in a, (c)
    cpl
    and #1F
    jr z, .wait
    ld b, 0
.delay:
    djnz .delay
    dec de
    ld a, d
    or e
    jr nz, .release
.wait:
    ld bc, #00FE
    in a, (c)
    cpl
    and #1F
    jr z, .wait
    call L2.Free
    jp NEXTZXOS_RETURN_ADDR
msg_banner_loader_required:
    db "Reinstall /DOT/BRZXN and BRZXN.BIN.", 13
    db "Press a key to return to NextZXOS.", 0
    ENDIF
