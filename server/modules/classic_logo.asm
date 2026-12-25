; Startup only. RX can overwrite both the artwork and the routine afterwards.
    include "banner_logo.inc"

; Unpack the wordmark into the idle receive buffer with the wire decoder,
; copy its 16 scanlines to rows 0-1 and give "zx" its cyan cells.
; Safe wrapper for -send when SND code occupies #C000..#C0FF (runs from CORE).
drawLogoPreserveBuffer:
    ld hl, buffer
    ld de, send_tx_buffer
    ld bc, LOGO_ROWS * LOGO_BYTES
    push bc
    ldir
    call drawLogo
    ld hl, send_tx_buffer
    ld de, buffer
    pop bc
    ldir
    ret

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
