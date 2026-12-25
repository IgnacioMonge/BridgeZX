; =============================================================================
; DIRECT SD WRITE (driver page)
; =============================================================================
; F_WRITE takes ~16-19 ms per 2 KiB; the card itself takes ~2 ms with CMD25.
; Files of 4 KiB or more are preallocated with M_SETCAPS #80 + F_FTRUNCATE,
; then streamed directly with one open CMD25 across consecutive blocks until
; the last sector (or fragment boundary) hands off to F_WRITE.
;
; Proof & cache coherency:
; - First eligible file per drive (Path A, d_verified == 0): writes a unique
;   16-byte marker via F_WRITE, closes, reopens RW, queries DISK_FILEMAP, and
;   reads sector 0 back via CMD17. Sector 0 is buffered in d_first and written
;   through NextZXOS in DiskEnd so the marker is never left cached.
; - Subsequent files on the verified drive (Path B, d_verified != 0): skips
;   marker/close/reopen. Because NextZXOS F_FTRUNCATE leaves the handle's
;   current-cluster cursor at the last cluster while F_SEEK(0) only clears the
;   valid bit, a 1-byte F_READ (on an FMODE_CREATE=#0F RW handle) invokes
;   cluster lookup to restore cluster 0 before F_SEEK(0) + DISK_FILEMAP.
;   Sectors 0..N-2 stream via open CMD25; sector N-1 (dirtied by F_FTRUNCATE)
;   and any unaligned tail go through F_WRITE at .full, which together with
;   FAT + directory reads in F_CLOSE evicts the clean sector-0 cache entry.
; - Switching drives clears d_verified; any error sets d_refused and falls back
;   to F_WRITE for the session.
; #FE/#FD in port #E7 select the card, port #EB carries its bytes.
D_SETCAPS   = #91
D_FILEMAP   = #85
D_OPEN      = #9A
D_CLOSE     = #9B
D_READ      = #9D
D_WRITE     = #9E
D_SEEK      = #9F
D_TRUNCATE  = #A2
D_CAPS_FAST = #80               ; do not erase the sectors a file gains
D_MODE_RW   = #03
D_MODE_CREATE = #0F
D_MARKER    = 16
D_MIN_SECTORS = 7               ; >= 4 KiB file => (size - 1) >> 9 >= 7 sectors

; Call esxDOS with the normal page back in slot 2. Registers as for RST 8.
    macro DESX callnum
        ex af, af'
        ld a, callnum
        ex af, af'
        call d_gate
    endm

; A = handle of the new, empty file at L2_FILE_PATH; HL = clock; IX = resident
; gate. Returns A = its handle, C = 1 when DiskWrite takes its data and 0 when
; F_WRITE does. CF=1: A = 255, no file is open.
DiskOpen:
    ld (d_handle), a
    ld (d_gate + 1), ix
    ld (d_sp), sp
    ld c, 0
    xor a
    ld (d_state), a
    ld (d_need_sec0), a
    ld de, (L2_FILE_SIZE + 2)
    ld a, (L2_FILE_SIZE + 1)
    and #F0
    or d
    or e
    jp z, .plain                ; under 4 KiB stays on F_WRITE
    ld a, (d_refused)
    or a
    jp nz, .plain

    push hl                     ; save clock for marker if Path A runs
    ld a, d                     ; BCDE = size, 16 MiB at most: 1 s at worst
    or a
    jr z, .size
    ld de, #0100
.size:
    ld b, d
    ld c, e
    ld de, (L2_FILE_SIZE)
    jr z, .sectors
    ld de, 0
.sectors:
    push bc
    push de
    ld a, e                     ; (BCDE - 1) >> 9 = sectors before last sector
    or d                        ; clears CF
    jr nz, .dec_de
    dec bc
.dec_de:
    dec de
    ld a, b
    rra
    ld a, c
    rra
    ld h, a
    ld a, d
    rra
    ld l, a
    ld (d_left), hl
    pop de
    pop bc

    push de
    push bc
    ld a, D_CAPS_FAST
    DESX D_SETCAPS
    ld a, e                     ; the setting to put back
    pop bc
    pop de
    jp c, .unsupported
    push af
    ld a, (d_handle)
    DESX D_TRUNCATE
    pop bc                      ; B = setting
    push af
    ld a, b
    DESX D_SETCAPS
    pop af
    jp c, .refuse

    pop hl                      ; restore clock
    ld a, (d_verified)
    or a
    jr nz, .fast_map

    ; Path A: first eligible file on this drive — prove DISK_FILEMAP with a
    ; unique marker written through NextZXOS and read back via CMD17.
    ld de, (L2_FILE_SIZE + 2)
    push hl                     ; marker: clock, size, a count and the refresh
    push de                     ; register, never the same twice
    ld hl, (L2_FILE_SIZE)
    push hl
    ld hl, d_count
    inc (hl)
    ld h, (hl)
    ld a, r
    ld l, a
    push hl
    ld hl, "BR"
    push hl
    ld hl, "ZX"
    push hl
    add hl, de
    push hl
    push hl

    ld hl, 0
    add hl, sp
    ld bc, D_MARKER
    call d_fwrite
    jp c, .refuse
    ld a, (d_handle)
    DESX D_CLOSE
    ld a, 255
    ld (d_handle), a
    jp c, .refuse
    ld b, D_MODE_RW
    call .open
    jp c, .refuse

    call .filemap
    jp c, .refuse
    call .check_piece
    jp c, .recreate
    call card_read              ; sector 0 to d_first
    jp c, .refuse
    ld hl, 0
    add hl, sp
    ld de, d_first
    ld b, D_MARKER
.compare:
    ld a, (de)
    cp (hl)
    jp nz, .refuse
    inc de
    inc hl
    djnz .compare

    ld a, (d_select)
    ld (d_verified_sel), a
    ld a, 1
    ld (d_verified), a
    ld (d_need_sec0), a
    ld hl, d_first
    jr .ready

.fast_map:
    ; Path B: verified drive — 1-byte F_READ triggers NextZXOS cluster lookup
    ; so DISK_FILEMAP starts at cluster 0 without closing and reopening.
    push hl                     ; 2-byte scratch on stack (outside slot 2)
    ld hl, 0
    add hl, sp
    push hl
    pop ix
    ld bc, 1
    ld a, (d_handle)
    DESX D_READ
    pop hl
    jp c, .refuse
    ld a, b
    or a
    jp nz, .refuse
    dec c
    jp nz, .refuse
    ld bc, 0
    ld de, 0
    call d_seek
    jp c, .refuse

    call .filemap
    jp c, .refuse
    ld a, (d_verified_sel)
    ld hl, d_select
    cp (hl)
    jp nz, .refuse
    call .check_piece
    jp c, .recreate
    ld hl, d_partial            ; sector 0 streams via CMD25; last sector via .full
.ready:
    ld (d_part), hl
    ld hl, 0
    ld (d_fill), hl
    ld a, 1
    ld (d_state), a
    ld c, a
    jp .plain

; Query DISK_FILEMAP for 1 extent, store d_sector/d_select, return HL=sectors.
.filemap:
    push hl                     ; one piece: card address, sectors
    push hl
    push hl
    ld hl, 0
    add hl, sp
    push hl
    pop ix
    ld de, 1
    ld a, (d_handle)
    DESX D_FILEMAP
    pop hl
    ld (d_sector), hl
    pop hl
    ld (d_sector + 2), hl
    pop hl                      ; HL = sectors of the piece
    ret c
    dec e
    scf
    ret z                       ; no entry
    ld b, #FE
    rra
    jr nc, .card
    dec b
.card:
    rra
    ccf
    ret c                       ; the card counts bytes, not sectors
    ld a, b
    ld (d_select), a
    or a
    ret

; Clamp HL (extent sectors) to d_left; CF=1 if piece < D_MIN_SECTORS.
.check_piece:
    ld de, (d_left)
    or a
    sbc hl, de
    jr nc, .whole
    add hl, de
    ld (d_left), hl
    ex de, hl
.whole:
    ld a, d
    or a
    jr nz, .long
    ld a, e
    cp D_MIN_SECTORS
    ret c                       ; in small pieces: F_WRITE, for this file only
.long:
    ld (d_area), de
    or a
    ret

.refuse:                        ; not on this system: stop trying
    xor a
    ld (d_verified), a
    inc a
    ld (d_refused), a
.recreate:
    ld a, (d_handle)
    cp 255
    jr z, .closed
    DESX D_CLOSE
.closed:
    ld b, D_MODE_CREATE
    call .open
    ld c, 0
    ld sp, (d_sp)
    ret nc
    ld a, 255
    ret
.unsupported:                   ; the file is still new and empty
    ld a, 1
    ld (d_refused), a
    ld c, 0
.plain:
    ld sp, (d_sp)
    ld a, (d_handle)
    or a
    ret
.open:
    ld hl, L2_FILE_PATH
    push hl
    pop ix
    ld a, '*'
    DESX D_OPEN
    ret c
    ld (d_handle), a
    ret

; HL = data, BC = bytes. Returns A = 1 while the next data must come here too,
; 0 once F_WRITE goes on alone. CF=1 when the data was not written. BC kept.
DiskWrite:
    push bc
    call .write
    pop bc
    ret
.write:
    ld a, (d_state)
    dec a
    jp nz, .file
.next:
    ld a, b
    or c
    jp z, .done
    ld de, (d_left)
    ld a, d
    or e
    jp z, .full
    ld de, (d_part)             ; d_first until sector 0 is complete
    ld a, d
    cp high d_first
    jr z, .part
    ld a, b
    cp 2
    jr c, .part                 ; under 512 bytes left
    ld de, (d_fill)
    ld a, d
    or e
    jr nz, .part
    push bc
    call card_sector            ; HL += 512
    pop bc
    jr c, .failed
    dec b
    dec b
    jr .next
.part:
    push hl                     ; HL = room in the partial sector
    ld hl, 512
    ld de, (d_fill)
    or a
    sbc hl, de
    sbc hl, bc
    jr nc, .all                 ; BC fits
    add hl, bc
    jr .take
.all:
    ld h, b
    ld l, c
.take:                          ; HL = bytes to copy, BC = bytes there are
    ld a, c
    sub l
    ld c, a
    ld a, b
    sbc a, h
    ld b, a                     ; BC = bytes left after them
    pop de                      ; DE = data
    push bc
    ld b, h
    ld c, l
    ld hl, (d_fill)
    push hl
    add hl, bc
    ld (d_fill), hl
    pop hl
    push de
    ld de, (d_part)
    add hl, de
    ex de, hl
    pop hl
    ldir
    ld a, (d_fill + 1)
    cp 2
    jr nz, .part_kept
    ld de, 0
    ld (d_fill), de
    ld de, (d_part)
    ld a, d
    cp high d_first
    jr nz, .part_write
    ld de, d_partial            ; sector 0 waits in d_first
    ld (d_part), de
    call d_advance
    jr .part_kept
.part_write:
    push hl
    ex de, hl
    call card_sector
    pop hl
    jr c, .part_failed
.part_kept:
    pop bc
    jp .next
.part_failed:
    pop bc
.failed:
    xor a
    ld (d_verified), a
    inc a
    ld (d_refused), a
    scf
    ret
.done:
    ld a, 1                     ; keep CMD25 open until .full or DiskEnd
    or a
    ret
.full:                          ; the piece ends here
    push hl
    push bc
    call card_stop
    jr c, .full_failed
    ld hl, (d_area)             ; BCDE = HL * 512
    xor a
    ld e, a
    add hl, hl
    rla
    ld b, a
    ld c, h
    ld d, l
    call d_seek
    jr c, .full_failed
    pop bc
    pop hl
    ld a, 2
    ld (d_state), a
.file:
    call d_fwrite
    ld a, 0
    ret
.full_failed:
    pop bc
    pop hl
    jr .failed

; Before F_CLOSE. A = handle, kept; HL = 512 free bytes outside slot 2. Stops
; any open CMD25 and gives sector 0 to NextZXOS on Path A. CF=1 when lost.
DiskEnd:
    push af
    ld a, (d_state)
    or a
    jr z, .idle
    xor a
    ld (d_state), a
    push hl
    call card_stop
    pop hl
    jr c, .lost
    ld a, (d_need_sec0)
    or a
    jr z, .idle                 ; Path B: sector 0 via CMD25, last sector via .full
    ld a, (d_part + 1)
    cp high d_first
    jr z, .idle                 ; Path A stopped before 512 bytes
    push hl
    ex de, hl
    ld hl, d_first
    ld bc, 512
    ldir
    ld d, b
    ld e, c
    call d_seek
    pop hl
    ld bc, 512
    call nc, d_fwrite
    jr c, .lost
.idle:
    pop af
    or a
    ret
.lost:
    pop af
    scf
    ret

; BCDE = position from the start.
d_seek:
    ld ix, 0
    ld l, 0
    ld a, (d_handle)
    DESX D_SEEK
    ret

; HL = data outside slot 2, BC = bytes. CF=1 unless all were written.
d_fwrite:
    push hl
    pop ix
    push bc
    ld a, (d_handle)
    DESX D_WRITE
    pop de
    ret c
    ld h, b
    ld l, c
    sbc hl, de
    ret z
    scf
    ret

d_gate: jp 0

; HL = 512 bytes for the next sector of the piece. Returns HL += 512.
; One CMD25 stays open across DiskWrite calls until .full or DiskEnd.
card_sector:
    ld a, (d_writing)
    or a
    jr nz, .data
    push hl
    ld a, #59                   ; CMD25
    call card_address
    pop hl
    jp c, card_fail
    or a
    jp nz, card_fail
    inc a
    ld (d_writing), a
.data:
    push hl
    call card_ready             ; the sector before may still be in progress
    pop hl
    jr c, card_fail
    ld a, #FC
    out (#EB), a
    ld bc, #00EB
    otir
    otir
    ld a, #FF                   ; two CRC bytes, not checked in SPI mode
    out (#EB), a
    nop
    nop
    out (#EB), a
    call card_first
    jr c, card_fail
    and #1F
    cp 5
    jr nz, card_fail
d_advance:                      ; CF=0
    push hl
    ld hl, (d_sector)
    ld de, 1
    add hl, de
    ld (d_sector), hl
    jr nc, .counted
    ld hl, (d_sector + 2)
    inc hl
    ld (d_sector + 2), hl
.counted:
    ld hl, (d_left)
    dec hl
    ld (d_left), hl
    pop hl
    or a
    ret

; End the write command, if any, and check the card's status. The card is let go
; only once it is ready: selected again while busy it would reject every command,
; and NextZXOS uses it next. Same sequence as measured in next_bench.asm.
card_stop:
    ld a, (d_writing)
    or a
    ret z
    call card_ready
    jr c, card_fail
    ld a, #FD
    out (#EB), a
    nop
    nop
    in a, (#EB)
    nop
    nop
    in a, (#EB)
    call card_ready
    jr c, card_fail
    call card_off
    xor a
    ld (d_writing), a
    ld a, #4D                   ; CMD13
    call card_plain
    jr c, card_fail
    or a
    jr nz, card_fail
    in a, (#EB)
    call card_off
    or a
    ret z
card_fail:
    ld hl, d_writing
    ld a, (hl)
    ld (hl), 0
    or a
    jr z, .off
    ld a, #4C                   ; CMD12: leave the data state
    call card_plain
    call card_ready
.off:
    call card_off
    scf
    ret

; Read the first sector of the piece to d_first.
card_read:
    ld a, #51                   ; CMD17
    call card_address
    jr c, card_fail
    or a
    jr nz, card_fail
    ld e, 10
.token:
    call card_first
    jr nc, .started
    dec e
    jr nz, .token
    jr card_fail
.started:
    cp #FE
    jr nz, card_fail
    ld hl, d_first
    ld bc, #00EB
    inir
    inir
    in a, (#EB)
    nop
    nop
    in a, (#EB)
    call card_off
    or a
    ret

; A = command. Returns the card's first answer in A, or CF=1 without one.
; card_plain sends argument 0; card_address sends the next sector.
card_address:
    ld hl, (d_sector + 2)
    ld de, (d_sector)
    jr card_command
card_plain:
    ld hl, 0
    ld d, h
    ld e, l
card_command:
    ld c, a
    ld a, (d_select)
    out (#E7), a
    nop
    in a, (#EB)                 ; from before the select: a read returns the byte
    push bc                     ; of the previous transfer and starts another
    push de
    call card_ready
    pop de
    pop bc
    ret c
    ld a, c
    ld c, #EB
    out (c), a
    nop                         ; at least 16 T between bytes, as NextZXOS does
    out (c), h
    nop
    out (c), l
    nop
    out (c), d
    nop
    out (c), e
    ld a, #FF
    out (c), a
; A = first byte that is not #FF; CF=1 after some 18 ms without it.
card_first:
    ld bc, 50
.next:
    in a, (#EB)
    cp #FF
    jr nz, .got
    djnz .next
    dec c
    jr nz, .next
    scf
    ret
.got:
    or a
    ret

; Until the card stops holding the line low. CF=1 after some 4 s.
card_ready:
    ld de, 10000
    ld b, 0
.next:
    in a, (#EB)
    cp #FF
    ret z
    djnz .next
    dec de
    ld a, d
    or e
    jr nz, .next
    scf
    ret

card_off:                       ; keeps AF
    push af
    in a, (#EB)
    ld a, #FF
    out (#E7), a
    nop
    in a, (#EB)
    pop af
    ret

d_state: db 0                   ; 0 no direct file, 1 on the card, 2 F_WRITE goes on
d_refused: db 0                 ; not zero: no direct files in this session
d_verified: db 0                ; not zero: DISK_FILEMAP proven on current drive
d_verified_sel: db 0            ; card select byte proven on current drive
d_need_sec0: db 0               ; not zero: DiskEnd must flush d_first to sector 0
d_count: db 0
d_handle: db 0
d_select: db 0
d_writing: db 0                 ; a CMD25 is open
d_sp: dw 0
d_area: dw 0                    ; sectors of the piece
d_left: dw 0                    ; of them, still to come
d_sector: ds 4                  ; card address of the next one
d_fill: dw 0                    ; bytes in the partial sector
d_part: dw 0                    ; where it is kept
