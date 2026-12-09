; =============================================================================
; NEXT LAYER 2 UI: PAYLOAD SIDE
; =============================================================================
; The drawing code lives in next_l2drv.asm, carried after the first 8 KiB of
; /DOT/BRZXN. Load copies it into a NextZXOS page; Far maps that page into
; slot 2 for one driver call. Payload call sites pass values in registers.
    include "next_l2abi.inc"

    module L2

IDE_BANK = #01BD
M_GETHANDLE = #8D
F_SEEK = #9F
F_READ = #9D
; A warm restart reloads the payload image and keeps this byte.
PAGE_PARK = UI_SCRATCH_BASE + UI_SCRATCH_SIZE
    ASSERT PAGE_PARK < queue_buf, "Layer 2 page park overlaps the queue buffer!"

; Call driver entry n: CALL L2.Far : DB n. AF, BC, DE and HL pass both ways.
; Before Load succeeds the call does nothing.
Far:
    ex (sp), hl
    push af
    ld a, (hl)
    inc hl
    ld (.entry), a
    ld a, (page)
    or a
    jr z, .off
    nextreg #52, a
    pop af
    ex (sp), hl
.entry = $ + 1
    call L2_DRV_ADDR
    push af
    nextreg #52, L2_DRV_MMU2
    pop af
    ret
.off:
    pop af
    ex (sp), hl
    ret

; Cold start: a new page receives the dot file's tail. A warm restart keeps
; the page the previous image loaded. Fc=1 when no valid driver is present.
Load:
    ld a, (warm_restart_mode)
    or a
    jr z, .cold
    ld a, (PAGE_PARK)
    ld (page), a
    call Check
    ret nc
.cold:
    exx
    ld hl, #0001                ; ZX memory, allocate
    exx
    call Bank
    ccf
    ret c                       ; no free page
    ld a, e
    ld (page), a
    ld (PAGE_PARK), a
    ld iy, #5C3A
    rst #8 : db M_GETHANDLE      ; NextZXOS 2.06 returns Fc=1 here: F_SEEK checks
    ld (.handle), a
    ld bc, 0
    ld de, L2_DRV_FILE_OFFSET
    ld l, b                     ; from the start (L from dot code, IXL otherwise)
    ld ix, 0
    ld iy, #5C3A
    rst #8 : db F_SEEK
    jr c, .fail
    ld de, L2_DRV_ADDR
.chunk:
    push de
    ld bc, MAX_CHUNK
    ld a, d
    cp high (L2_DRV_ADDR + #2000 - MAX_CHUNK)
    jr c, .read_size_ok
    ld hl, L2_DRV_ADDR + #2000
    or a
    sbc hl, de                  ; clamp chunk to remaining space before #6000
    ld b, h
    ld c, l
.read_size_ok:
    ld hl, buffer
    push hl : pop ix
.handle = $ + 1
    ld a, 0
    ld iy, #5C3A
    rst #8 : db F_READ
    pop de
    jr c, .fail
    ld a, b
    or c
    jr z, .read
    ld a, (page)
    nextreg #52, a
    ld hl, buffer
    ldir
    nextreg #52, L2_DRV_MMU2
    ld a, d
    cp high (L2_DRV_ADDR + #2000)
    jr c, .chunk
.read:
    ld hl, L2_DRV_ADDR
    or a
    sbc hl, de
    jr z, .fail                 ; reject 0-byte driver read
    call Check
    ret nc
.fail:
    call Free
    scf
    ret

; Fc=0 when the page starts with this payload's driver magic and version.
Check:
    ld a, (page)
    or a
    scf
    ret z
    nextreg #52, a
    ld hl, L2_DRV_ADDR
    ld de, magic
    ld b, L2_DRV_MAGIC_LEN
.cmp:
    ld a, (de)
    cp (hl)
    scf
    jr nz, .done
    inc hl
    inc de
    djnz .cmp
    or a
.done:
    nextreg #52, L2_DRV_MMU2
    ret

; Returns the driver page to NextZXOS before the payload exits.
Free:
    ld a, (page)
    or a
    ret z
    exx
    ld e, a
    ld hl, #0003                ; ZX memory, free page E
    exx
    xor a
    ld (page), a
    ld (PAGE_PARK), a

; IDE_BANK through M_P3DOS; arguments in the alternate set. Fc=1 success.
Bank:
    ld de, IDE_BANK
    ld c, 7
    ld iy, #5C3A
    rst #8 : db EsxDOS.ESX_P3DOS
    ret

page: db 0
magic: db "BRL2", L2_DRV_VERSION
    ASSERT $ - magic = L2_DRV_MAGIC_LEN

    endmodule
