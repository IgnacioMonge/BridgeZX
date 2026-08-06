; ============================================
; BOOT — Entry point and visual banner
; Ported from NetManZX
; ============================================

; Visible title; emulator build identity is carried by the launcher name.
; Keep <= 27 chars (badge overwrites cells 28-31 on row 0).
msg_banner:
    IFDEF NEXT_UART
        db "BridgeNext "
    ELSE
        db "BridgeZX "
    ENDIF
    include "version.inc"

start:
    ld sp, stack_top
    ld iy, #5C3A
    xor a
    ld (warm_restart_mode), a
    ld (update_pending), a
    call ConfigureServerPort

    call Display.clrscr
    call Wifi.setup_im2

    ; Double-height banner: rows 0-1
    setLineColor 0, Display.ATTR_BANNER_TOP
    setLineColor 1, Display.ATTR_BANNER_BOT
    gotoXY 0, 0
    printMsg msg_banner
    call Display.stretchRows01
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
    call Wifi.Enable230400
    jr nc, .recv
    call Wifi.init
    jr .ready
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
    jr z, .warmMarker
    cp '?'                        ; staged update: commit on first ready probe
    jr nz, .skipSpaces
    ld a, 1
    ld (update_pending), a
.warmMarker:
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

port_arg_start:
    dw 0
download_arg_ptr:
    dw 0
warm_restart_mode: db 0
update_pending: db 0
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

; Show init message in the fixed top status band.
; String follows the CALL inline (null-terminated)
showInitMsg:
    pop hl                      ; HL = return address = start of string
    jp Wifi.QueueShowTopStatusInline
