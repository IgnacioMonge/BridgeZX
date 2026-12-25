; =============================================================================
; SD DRIVES (driver page)
; =============================================================================
; A Next with two SD cards maps a drive on each: C: holds the system, and the
; second card is usually D:. Only drives on a card count, so the RAM disk and
; mounted images never take the place of a destination.
V_GETSETDRV = #89
V_P3DOS     = #94
V_MAPPING   = #00F7             ; IDE_DOS_MAPPING: L letter, BC 18-byte text
V_CAPACITY  = #01B4             ; IDE_CAPACITY: C unit

; IX = resident gate. A = 0 reports the default drive, 1 first makes the next
; one the default, 2 only restores the default changed by 1. Returns A = drives
; on SD cards, DEHL = 512-byte sectors of the default drive's card, 0 unknown.
DriveSelect:
    ld (d_gate + 1), ix
    dec a
    jr z, .next
    dec a
    jr nz, .report
    ld a, (v_home)
    or a
    ret z                       ; never changed
.set:                           ; A = letter
    sub 'A'
    add a, a
    add a, a
    add a, a
    inc a                       ; not zero: set, not get
    DESX V_GETSETDRV
    push af
    xor a
    ld (d_verified), a          ; re-prove DISK_FILEMAP marker after any drive switch
    pop af
    ret
.next:
    call .current
    ld b, a
    ld a, (v_home)
    or a
    jr nz, .step_init
    ld a, b
    ld (v_home), a
.step_init:
    ld c, 16                    ; bounded scan over A..P
.step:
    ld a, b
    inc a
    cp 'P' + 1
    jr c, .letter
    ld a, 'A'
.letter:
    push bc
    push af
    call .card
    pop de                      ; D = candidate letter
    pop bc
    jr nc, .found
    ld b, d
    dec c
    jr nz, .step
    jr .report                  ; no SD card found: report cleanly without hanging
.found:
    ld a, d
    call .set
    xor a
    ld (d_refused), a           ; the other card may take direct writes
.report:
    ld bc, 'A' << 8             ; letter, drives
.count:
    push bc
    ld a, b
    call .card
    pop bc
    ccf
    ld a, c
    adc a, 0
    ld c, a
    inc b
    ld a, b
    cp 'P' + 1
    jr c, .count
    push bc
    call .current
    call .card
    ld hl, 0
    ld d, h
    ld e, l
    jr c, .known                ; not on a card: no size to show
    exx
    ld b, 0
    ld c, a
    exx
    ld de, V_CAPACITY
    call .p3dos
    jr c, .known                ; CF=1 is success here
    ld hl, 0
    ld d, h
    ld e, l
.known:
    pop bc
    ld a, c
    ret

; A = letter of the default drive.
.current:
    xor a
    DESX V_GETSETDRV
    rrca
    rrca
    rrca
    and 15
    add a, 'A'
    ret

; A = letter. CF=0 and A = unit when the drive is on an SD card. NextZXOS
; documents two units that are not: 4, the RAM disk, and 255, a mounted image.
; Any other number goes to V_CAPACITY as it came, whatever it means.
.card:
    exx
    ld l, a
    ld bc, L2_FILE_PATH         ; no file is being received
    exx
    ld de, V_MAPPING
    call .p3dos
    ccf
    ret c
    scf
    ret z                       ; not mapped
    inc a
    ret z
    cp 4 + 1
    scf
    ret z
    dec a
    or a
    ret

; +3DOS pages RAM 7 over the interrupt table: no interrupt may come meanwhile.
.p3dos:
    ld c, 7
    di
    DESX V_P3DOS
    ei
    ret

v_home: db 0                    ; default drive to restore on exit, 0 unchanged
