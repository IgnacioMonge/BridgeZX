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
    ASSERT L2_FILE_PATH == EsxDOS.path_buf && L2_FILE_SIZE == Wifi.total_size_lo && Wifi.total_size_hi == L2_FILE_SIZE + 2, "The driver reads other payload RAM!"
    ASSERT L2_XFER_START == UI.xfer_start_frames && UI.xfer_start_frames_hi == L2_XFER_START + 2, "The driver reads other file timer RAM!"
    ASSERT L2_XFER_REM == Wifi.xfer_rem_lo && Wifi.xfer_rem_hi == L2_XFER_REM + 2, "The driver reads other remaining-bytes RAM!"
    ASSERT L2_OP_TOTAL == Wifi.operation_state_total_bytes, "The driver reads other op total RAM!"
    ASSERT L2_RATE_BYTES == Wifi.operation_state_rate_bytes, "The driver reads other rate RAM!"
    ASSERT L2_ETA_PRODUCT == UI.eta_product, "The driver reads other ETA RAM!"
    ASSERT L2_IM2_TICKS == Wifi.IM2_TICKS, "The driver reads other tick RAM!"
    ASSERT Wifi.session_elapsed_sec == Wifi.session_bytes_lo + 4 && Wifi.session_elapsed_ticks == Wifi.session_bytes_lo + 8, "Session stats layout changed!"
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

; esxDOS for the driver: A' = call, the rest as for RST 8.
Esx:
    ex af, af'
    ld (.number), a
    nextreg #52, L2_DRV_MMU2
    ex af, af'
    ld iy, #5C3A
    rst #8
.number: db 0
    push af
    ld a, (page)
    nextreg #52, a
    pop af
    ret

; Allocate one NextZXOS page and copy the dot file's driver tail into it.
; Fc=1 when no valid driver is present.
Load:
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
    ASSERT L2_DRIVER_SIZE >= L2E_END && L2_DRIVER_SIZE <= #2000
    ld hl, L2_DRV_ADDR + L2_DRIVER_SIZE - 1
    or a
    sbc hl, de
    jr nc, .fail                ; a matching prefix cannot stand in for driver code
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
; It pages RAM 7 over the interrupt table: no interrupt may come meanwhile.
Bank:
    ld de, IDE_BANK
    ld c, 7
    ld iy, #5C3A
    di
    rst #8 : db EsxDOS.ESX_P3DOS
    ei
    ret

page: db 0
magic: db "BRL2", L2_DRV_VERSION
    ASSERT $ - magic = L2_DRV_MAGIC_LEN

    endmodule
