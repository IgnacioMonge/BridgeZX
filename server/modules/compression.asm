    module Wifi
    ASSERT buffer == #C000 && buffer + 8192 == crc16_table
; z1/z2 groups stage at #D000; independent 4 KiB segments decode into #C000.
; One credit per fully consumed group protects decoding, disk writes and UI.
CompressedPayload:
    ld a, (hdr_pos)
    cp 4
    jr z, .data
    ld c, a
    ld b, 4
    call accumulate_hdr_pos
    ret nz
    ld hl, (hdr_buf)
    res 7, h
    call .length
    ld (compressed_left), hl
    push hl
    ; Count the exact framed payload accepted from the wire: the four-byte
    ; group header plus its encoded body. UI sampling starts only after the
    ; complete body has been staged, so this cannot report bytes prematurely.
    ld bc, 4
    add hl, bc
    ld b, h : ld c, l
    ld de, 0
    call AddWireBytes
    pop hl
    ld de, #D000
    add hl, de
    ld (compressed_end), hl
    ld (compressed_ptr), de
    ld hl, (hdr_buf + 2)
    ld b, #80                  ; z2: 1..32768 decoded bytes per group
    ld a, (hdr_buf + 1)
    add a, a                   ; carry = raw flag
    jr nc, .decoded_length
    ld b, #10                  ; raw groups still fit one output segment
.decoded_length:
    call .length_limit
    ld de, (xfer_rem_hi)
    ld a, d : or e
    jr nz, .data
    ld de, (xfer_rem_lo)
    sbc hl, de                 ; OR E above cleared carry
    jr c, .data
    jp nz, Wifi_ProtoAbort
.data:
    ld bc, (chunk_work)
    ld a, b : or c
    ret z
    ld hl, (compressed_left)
    sbc hl, bc                 ; OR above cleared carry
    jp c, Wifi_ProtoAbort       ; no second block before its credit
    ld (compressed_left), hl
    push hl
    ld hl, (buf_ptr)
    ld de, (compressed_ptr)
    ldir
    ld (compressed_ptr), de
    pop hl
    ld a, h : or l
    ret nz
    ld hl, #D000
.segment:
    push hl
    ld hl, (hdr_buf + 2)
    ld bc, 4096
    sbc hl, bc                 ; both entries follow OR (carry clear)
    jr nc, .span
    add hl, bc
    ld b, h : ld c, l
    ld hl, 0
.span:
    ld (hdr_buf + 2), hl
    pop hl
    push bc                    ; exact output length for this segment
    ld de, buffer
    ld a, (hdr_buf + 1)
    add a, a
    jr nc, .packed
    ld bc, (hdr_buf)
    res 7, b
    ldir
    jr .decoded
.packed:
    call DecompressBlock
.decoded:
    ex (sp), hl                ; preserve encoded cursor across CRC/SD/UI
    ld a, d
    sub high buffer            ; D >= high buffer: no borrow
    ld d, a
    sbc hl, de
    jp nz, Wifi_ProtoAbort
    ld b, d : ld c, e
    xor a
    ld (compressed_mode), a
    ld (xfer_poll_divider), a
    call consumeChunk
    call CheckUserCancel       ; retain BREAK responsiveness every 4 KiB
    ld hl, compressed_mode
    inc (hl)
    pop hl
    ld bc, (hdr_buf + 2)
    ld a, b : or c
    jr nz, .segment
    ld de, (compressed_end)
    sbc hl, de                 ; OR C above cleared carry
    jp nz, Wifi_ProtoAbort
    xor a
    ld (hdr_pos), a
    ld a, (xfer_done)
    or a
    ret nz
    call sendAckFile
    jp c, Wifi_ProtoAbort
    ret
.length:
    ld b, #10
.length_limit:
    dec hl
    ld a, h
    cp b
    jp nc, Wifi_ProtoAbort
    inc hl
    ret

; Checked byte-oriented LZ: literal length 1..128, match length 3..130,
; match distance 1..256. Every source read and destination write is bounded.
DecompressBlock:
.token:
    bit 4, d
    ret nz                     ; caller checks length and resets the dictionary
    call .read
    ret nc
    bit 7, a
    jr nz, .match
    inc a
    ld c, a
    ld b, 0
    ; Bound the complete literal before copying from the staged input.
    push hl
    add hl, bc
    push de
    ld de, (compressed_end)
    scf : sbc hl, de           ; borrow iff HL + BC <= compressed_end
    pop de
    jp nc, Wifi_ProtoAbort
    ; DE < #D000 here, so #2FFF + DE + BC carries iff DE + BC > #D000.
    ld hl, #FFFF - #D000
    add hl, de
    add hl, bc
    jp c, Wifi_ProtoAbort
    pop hl
    ldir
    jr .token
.match:
    and #7F
    add a, 3
    ld c, a
    call .read
    jp nc, Wifi_ProtoAbort
    push hl
    ld b, 0
    ; Bound the whole match before LDIR; sequential copying supports overlap.
    ld hl, #FFFF - #D000
    add hl, de
    add hl, bc
    jp c, Wifi_ProtoAbort
    ld l, a : ld h, b
    push de
    ex de, hl
    scf : sbc hl, de           ; HL = destination - (distance byte + 1)
    pop de
    ld a, h
    cp high buffer
    jp c, Wifi_ProtoAbort
    ld a, c
    cp 130
    jr z, .full_match
    ldir
.match_done:
    pop hl
    jr .token
.full_match:
    ; The longest match is exactly ten groups. LDI preserves forward overlap.
    DUP 13
    ldi
    EDUP
    jp pe, .full_match
    jr .match_done

.read:
    push de
    ld de, (compressed_end)
    or a : sbc hl, de
    add hl, de
    pop de
    ret nc
    ld a, (hl)
    inc hl
    ret
    endmodule
