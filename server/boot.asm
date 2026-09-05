; ============================================
; BOOT — Entry point and visual banner
; Ported from NetManZX
; ============================================

; The 6px title is exactly 72px. Its next cell holds the derived 3x5 patch
; suffix (.digit) before the 4px banner metadata.
BANNER_STRETCH_COLS = 9
BANNER_PATCH_CELL = 9
BANNER_PATCH_COL64 = BANNER_PATCH_CELL * 2
BANNER_META_CELL = 10
BANNER_META_CELLS = 17
BANNER_META_COL64 = 21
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

    include "banner_patch.inc"

msg_banner:
    db "BridgeZX "
    include "version.inc"

start:
    ld sp, stack_top
    ld iy, #5C3A
    xor a
    ld (warm_restart_mode), a
    IFDEF NEXT_UART
    ld (baud_preference), a
    ld (safe_mode_notice_pending), a
    ENDIF
    call ConfigureServerPort

    call Display.clrscr
    call Wifi.setup_im2

    ; Double-height title on the left; badge on the right. The gap holds the
    ; platform/version line and copyright; disk usage lives below.
    setLineColor 0, Display.ATTR_BANNER_TOP
    setLineColor 1, Display.ATTR_BANNER_BOT
    gotoXY 0, 0
    printMsg msg_banner
    call stretchBannerTitle
    call drawBadge
    call Wifi.QueueDrawInitialShell

.configure_dir:
    ld hl, (download_arg_ptr)
    call EsxDOS.configureDownloadDir
    jr nc, .dir_ready
    ld hl, msg_dir_error
    ld c, Wifi.ATTR_STATUS_FAIL
    call Display.showStatus
    ld hl, 0
    ld (download_arg_ptr), hl
    call EsxDOS.configureDownloadDir
    jr nc, .dir_ready
    xor a
    ld (EsxDOS.dir_buffer), a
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

    ld a, (warm_restart_mode)
    or a
    jr nz, .warm_restart

    call showInitMsg
    db "Initializing UART...", 0
    call Uart.init
    call Wifi.CrcInitTable

    call showInitMsg
    db "Initializing Wi-Fi...", 0
    call Wifi.init
    jr .ready

.warm_restart:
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
    ld c, Wifi.ATTR_STATUS_FAIL
    call Display.showStatus
    call Wifi.WaitKey
    jp Wifi.ExitToNextZXOS
    ENDIF
.recv:
    ei
    jp Wifi.recv

; HL = esxDOS/NextZXOS dot-command arguments, or 0.
; First numeric argument is TCP port; the following token is the download directory.
; Invalid port values keep the compiled default (6144).
ConfigureServerPort:
    xor a
    ld (download_arg_ptr), a
    ld (download_arg_ptr + 1), a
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
    IFDEF NEXT_UART
    cp '-'
    jr nz, .notSpeedOption
    push hl
    inc hl
    ld de, .optFast
    call .matchOption
    jr z, .fastOption
    pop hl
    push hl
    inc hl
    ld de, .optSafe
    call .matchOption
    jr z, .safeOption
    pop hl
.notSpeedOption:
    ld a, (hl)
    ENDIF
    cp '1'
    jr c, .path
    cp '9' + 1
    jr nc, .path
    ld (port_arg_start), hl
    push hl
    pop ix
    ld hl, 0
.parseDigit:
    ld a, (ix + 0)
    or a
    jr z, .valid
    cp 13
    jr z, .valid
    cp ':'
    jr z, .valid
    cp ' '
    jr z, .valid
    cp '0'
    ret c
    cp '9' + 1
    ret nc
    sub '0'
    ld e, a
    ld d, 0
    ld b, h
    ld c, l
    add hl, hl
    ret c
    add hl, hl
    ret c
    add hl, bc
    ret c
    add hl, hl
    ret c
    add hl, de
    ret c
    inc ix
    jr .parseDigit
.valid:
    ld hl, (port_arg_start)
    ld de, Wifi.server_port_text
.copy:
    ld a, (hl)
    cp '0'
    jr c, .terminate
    cp '9' + 1
    jr nc, .terminate
    ld (de), a
    inc hl
    inc de
    jr .copy
.terminate:
    xor a
    ld (de), a
    push ix
    pop hl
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

    IFDEF NEXT_UART
.fastOption:
    ld a, BAUD_PREF_FAST
    jr .storeSpeedOption
.safeOption:
    ld a, BAUD_PREF_SAFE
.storeSpeedOption:
    ld (baud_preference), a
    pop de                       ; discard the saved option start
    jp .skipSpaces

; DE=uppercase option tail, HL=argument text after '-'. Z=1 only for a complete
; case-insensitive token followed by space, CR or terminator.
.matchOption:
    ld a, (de)
    or a
    jr z, .matchDelimiter
    ld b, a
    ld a, (hl)
    and #DF
    cp b
    ret nz
    inc de
    inc hl
    jr .matchOption
.matchDelimiter:
    ld a, (hl)
    or a
    ret z
    cp 13
    ret z
    cp ' '
    ret

.optFast: db "FAST", 0
.optSafe: db "SAFE", 0
    ENDIF

port_arg_start:
    dw 0
download_arg_ptr:
    dw 0
warm_restart_mode: db 0
    IFDEF NEXT_UART
baud_preference: db BAUD_PREF_AUTO
safe_mode_notice_pending: db 0
msg_fast_unavailable: db "FAST unavailable", 0
    ENDIF
msg_dir_error:
    db "DIR ERR", 0

; ============================================
; Badge + separator (ported from NetManZX)
; ============================================

; SpectalkZX-style badge: dithered triangle with color transitions
; Row 0 (top): 4 cells at bytes 28-31 (staggered)
; Row 1 (bot): 5 cells at bytes 27-31 (full)
badge_pattern:
    db #00, #01, #03, #07, #0F, #1F, #3F, #7F

drawBadge:
    ; Pixels: row 0, 4 cells at bytes 28-31
    ld hl, #401C            ; Row 0, scanline 0, byte 28
    ld c, 4
    call .drawCells
    ; Pixels: row 1, 5 cells at bytes 27-31
    ld hl, #403B            ; Row 1, scanline 0, byte 27
    ld c, 5
    call .drawCells
    ; Attributes row 0 (top): 4 cells BRIGHT
    ld hl, #581C            ; Row 0, cell 28
    ld (hl), 01000010b      ; P=black I=red BRIGHT
    inc hl
    ld (hl), 01010110b      ; P=red I=yellow BRIGHT
    inc hl
    ld (hl), 01110100b      ; P=yellow I=green BRIGHT
    inc hl
    ld (hl), 01100001b      ; P=green I=blue BRIGHT
    ; Attributes row 1 (bot): 5 cells BRIGHT
    ld hl, #583B            ; Row 1, cell 27
    ld (hl), 01000010b      ; P=black I=red BRIGHT
    inc hl
    ld (hl), 01010110b      ; P=red I=yellow BRIGHT
    inc hl
    ld (hl), 01110100b      ; P=yellow I=green BRIGHT
    inc hl
    ld (hl), 01100001b      ; P=green I=blue BRIGHT
    inc hl
    ld (hl), 01001000b      ; P=blue I=black BRIGHT
    ret

; Draw triangular dither pattern in C consecutive cells
; Input: HL = screen address (scanline 0), C = number of cells
.drawCells:
    ld de, badge_pattern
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

; Stretch only the title cells so rows 0-1 stay independent in the gap.
stretchBannerTitle:
    ld a, BANNER_STRETCH_COLS
    ld hl, #4700
    ld de, #4720
    call Display.stretchFourCols
    ld a, BANNER_STRETCH_COLS
    ld hl, #4300
    ld de, #4700
    jp Display.stretchFourCols

    IFDEF NEXT_UART
; One-shot SAFE MODE notice: the first transfer clears it with the lower panel.
drawSafeModeIfPending:
    ld a, (safe_mode_notice_pending)
    or a
    ret z
    xor a
    ld (safe_mode_notice_pending), a

    ld a, 1
    ld (Wifi.font64_reduced), a
    ld a, 5                     ; row 20 scanlines 6..7 + row 21 scanlines 0..2
    ld (Wifi.font64_y_offset), a
    ld a, 20                    ; two pixels above the previous position
    ld e, SAFE_MODE_COL64
    ld hl, msg_safe_mode
    call Wifi.drawStr64At
    xor a
    ld (Wifi.font64_reduced), a
    ld (Wifi.font64_y_offset), a
    ret
msg_safe_mode: db "SAFE MODE", 0
    ENDIF

; Platform and copyright occupy the title gap. Disk usage lives in the right
; side of the information band and is refreshed after every free-space check.
drawBannerMeta:
    xor a
    ld c, Display.ATTR_BANNER_META_TOP
    call paintBannerMetaAttr
    ld a, 1
    ld c, Display.ATTR_BANNER_META_BOT
    call paintBannerMetaAttr
    xor a
    ld (Wifi.font64_y_offset), a
    ld (Wifi.font64_y), a
    inc a
    ld (Wifi.font64_reduced), a
    ld a, BANNER_PATCH_COL64
    ld (Wifi.font64_col), a
    ld a, '.'
    call Wifi.putChar64
    ld a, '0' + BANNER_PATCH_LEVEL
    call Wifi.drawChar64
    ; Restore the one-pixel left margin used by the native superscript.
    ld hl, #4100 + BANNER_PATCH_CELL
    ld b, 5
.shiftPatch:
    srl (hl)                     ; font64 leaves bit 0 clear: no pixel is lost
    inc h
    djnz .shiftPatch
    ; Move the patch one additional pixel right, preserving any edge pixel.
    ld hl, #4100 + BANNER_PATCH_CELL
    ld b, 5
    call shiftBannerCellRight
    call EsxDOS.queryDiskUsage
    call drawBannerPlatform
    ld hl, msg_credit
    ld a, 1
    ld e, BANNER_META_COL64
    call Wifi.drawStr64At         ; ASCIIZ tail returns A=0
    ld (Wifi.font64_reduced), a
    jp drawDiskUsage

; Shift one cell-width glyph right by one pixel without losing bit 0 or
; disturbing the neighbouring cell used by banner metadata.
shiftBannerCellRight:
.row:
    srl (hl)
    inc l
    jr nc, .clearEdge
    set 7, (hl)
    jr .nextRow
.clearEdge:
    res 7, (hl)
.nextRow:
    dec l
    inc h
    djnz .row
    ret

drawBannerPlatform:
    IFDEF NEXT_UART
        ld hl, msg_platform_next
    ELSE
        ld hl, msg_platform_classic
    ENDIF
    xor a
    ld e, BANNER_META_COL64
    call Wifi.drawStr64At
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
        call Wifi.putChar64
        pop de
        ld a, d
        push de
        call Wifi.DrawByte_64
        ld a, '.'
        call Wifi.putChar64
        pop de
        ld a, e
        call putBcd2
    ELSE
        ld a, h
        or l
        jr z, .close
        call maybePutEsxVersion
    ENDIF
.close:
    ld a, ')'
    jp Wifi.putChar64

drawDiskUsage:
    call clearDiskUsageField
    ld a, 2
    ld (Wifi.font64_y_offset), a
    ld hl, (EsxDOS.disk_total)
    ld a, h
    or l
    ld hl, (EsxDOS.disk_total + 2)
    or h
    or l
    jr nz, .known
    ld a, (EsxDOS.disk_virtual)
    or a
    jr z, .done
    ld hl, msg_disk_virtual
    ld a, 2
    ld e, DISK_FIELD_COL64
    call Wifi.drawStr64At
    jr .done
.known:
    ld hl, msg_disk_prefix
    ld a, 2
    ld e, DISK_FIELD_COL64
    call Wifi.drawStr64At
    call putDiskTotal
    ld a, DISK_BAR_COL64
    ld (Wifi.font64_col), a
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
    ld (Wifi.font64_y_offset), a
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
    call Wifi.font64NextScan
    dec c
    jr nz, .scanline
    ret

; Refresh the cached free space once after a complete operation.
queryAndRefreshDiskUsageBar:
    call EsxDOS.refreshDiskFree
    ret c

; Repaint from the first changed five-state box. Changes are infrequent and
; this compact tail redraw keeps the Next payload within its loader boundary.
refreshDiskUsageBar:
    ld a, (disk_bar_max_quarters)
    or a
    ret z
    rrca
    rrca
    ld b, a
    ld a, (disk_bar_max_quarters)
    push bc
    call EsxDOS.usedDiskQuarters
    pop bc
    ret c
    ld c, a                     ; new occupied quarter-segments
    ld a, (disk_bar_quarters)
    cp c
    ret z                       ; no screen writes when the glyphs are unchanged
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
    ld (Wifi.font64_col), a
    ld a, c
    sub e
    ld c, a                     ; new state at the first changed box
    ld a, 2
    ld (Wifi.font64_y), a
    ld (Wifi.font64_y_offset), a
    call drawDiskUsageBarSegments
    xor a
    ld (Wifi.font64_y_offset), a
    ret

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
    call Wifi.putChar64
    djnz .segment
    ret

; A=row, C=attribute. Paint the title/badge gap (ULA cells 10-26).
paintBannerMetaAttr:
    call Display.attrRowBase
    add a, BANNER_META_CELL
    ld l, a
    ld b, BANNER_META_CELLS
    ld a, c
.loop:
    ld (hl), a
    inc l
    djnz .loop
    ret

; disk_total contains 512-byte sectors. Keep the label within SD:999GB;
; capacities from 1000GB are compacted to 1TB.
putDiskTotal:
    ld b, 21
    call .shift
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
    ld (Wifi.font64_col), a
.number:
    call putU16
    pop hl
    jp Wifi.putStr64
.shift:
    ld hl, (EsxDOS.disk_total)
    ld de, (EsxDOS.disk_total + 2)
    jp Wifi.ShiftRightN_32

; A = BCD byte, always two digits.
putBcd2:
    push af
    highNibbleA
    and 15
    add a, '0'
    call Wifi.putChar64
    pop af
    and 15
    add a, '0'
    jp Wifi.putChar64

; A = BCD byte $89 -> "8.9" (esxDOS 0.8.9 packing).
putBcdDotted:
    push af
    highNibbleA
    and 15
    add a, '0'
    call Wifi.putChar64
    ld a, '.'
    call Wifi.putChar64
    pop af
    and 15
    add a, '0'
    jp Wifi.putChar64

; HL = esxDOS BCD nibbles ($0890 -> " 0.8.9"); ignore revision nibble.
maybePutEsxVersion:
    ld a, h
    or l
    ret z
    push hl
    ld a, ' '
    call Wifi.putChar64
    pop hl
    ld a, h
    push hl
    call putBcdDotted
    ld a, '.'
    call Wifi.putChar64
    pop hl
    ld a, l
    highNibbleA
    and 15
    add a, '0'
    jp Wifi.putChar64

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
    add a, '0'
    jp Wifi.putChar64
.place:
    call Wifi.Div16
    ld a, l
    push de
    or a
    jr nz, .emit
    ld a, (put_started)
    or a
    jr z, .skip
    xor a
.emit:
    push af
    ld a, 1
    ld (put_started), a
    pop af
    add a, '0'
    call Wifi.putChar64
.skip:
    pop hl
    ret

put_started: db 0
disk_bar_quarters: db #FF
disk_bar_max_quarters: db 0
    IFDEF NEXT_UART
msg_platform_next: db "for Spectrum Next (NextZXOS", 0
    ELSE
msg_platform_classic: db "for divMMC (esxDOS", 0
    ENDIF
msg_credit: db "M.I. MONGE GARCIA (2026)", 0
msg_disk_prefix: db "SD:", 0
msg_disk_virtual: db "SD:virtual", 0
msg_unit_gb: db "GB", 0
msg_unit_tb: db "TB", 0

; Show init message in the fixed top status band.
; String follows the CALL inline (null-terminated)
showInitMsg:
    pop hl                      ; HL = return address = start of string
    jp Wifi.QueueShowTopStatusInline
