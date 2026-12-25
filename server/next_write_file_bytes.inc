; As Uart.writeBlock for BC > 0, CRC folded into each byte as sent.
; Full page-aligned 256-byte chunks run paired (2 bytes/iter) with alternating
; H' (crc_lo / crc_hi) and L-wrap termination so Core 3.02.03/04 wait states
; stay below the 140 T/B 2 Mbaud wire floor (~119.5 T/B plain, ~133.5 T/B
; masked). Sub-page tails and unaligned callers use the 1-byte .byte loop.
; The mask of a byte is the low half of the CRC table at its offset in the
; file, modulo 256: tx_buffer starts a page.
write_file_bytes:
    push bc
    exx
    pop bc                         ; B' = full 256-byte pages, C' = tail (0..255)
    ld de, (crc_work)              ; D = high, E = low, as CrcUpdate
    ld h, high crc_table
    ld a, b
    or a
    exx
    jp z, .tail_check
    ld a, l
    or a
    jp nz, .tail_fallback
    ld d, high crc_table
    ld e, l                        ; E = 0, mirrors L across each 256-byte page
    ld bc, Uart.UART_TX            ; status when read, data when written
    ld a, (.masked)
    or a
    jr nz, .page_m

.page_p:
    in a, (c)
    and Uart.UART_ERROR_MASK + Uart.UART_TX_FULL
    jr nz, .st1_p
    ld a, (hl)
    out (c), a
.s1_p:
    inc l                          ; even -> odd, never wraps
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h                          ; leave H' = crc_hi for byte 2
    xor (hl)
    ld d, a
    exx
    in a, (c)
    and Uart.UART_ERROR_MASK + Uart.UART_TX_FULL
    jr nz, .st2_p
    ld a, (hl)
    out (c), a
.s2_p:
    exx
    xor d
    ld l, a
    ld a, e
    xor (hl)
    ld d, a
    dec h                          ; restore H' = crc_lo
    ld e, (hl)
    exx
    inc l                          ; Z iff L wrapped 255 -> 0
    jp nz, .page_p
    inc h
    exx
    dec b
    exx
    jp nz, .page_p
    jr .after_pages

.st1_p:
    call .slow_p
    ret c
    jr .s1_p
.st2_p:
    call .slow_p
    ret c
    jr .s2_p
.slow_p:
    cp Uart.UART_TX_FULL
    call nz, Uart.uart_latch_rx_error
    ld a, (hl)
    ld e, a
    call Uart.write
    ld a, e
    ret

.page_m:
    in a, (c)
    and Uart.UART_ERROR_MASK + Uart.UART_TX_FULL
    jr nz, .st1_m
    ld a, (de)
    xor (hl)
    out (c), a
.s1_m:
    inc l                          ; even -> odd, never wraps
    inc e                          ; mirrors L
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h                          ; leave H' = crc_hi for byte 2
    xor (hl)
    ld d, a
    exx
    in a, (c)
    and Uart.UART_ERROR_MASK + Uart.UART_TX_FULL
    jr nz, .st2_m
    ld a, (de)
    xor (hl)
    out (c), a
.s2_m:
    exx
    xor d
    ld l, a
    ld a, e
    xor (hl)
    ld d, a
    dec h                          ; restore H' = crc_lo
    ld e, (hl)
    exx
    inc e                          ; mirrors L (wraps 255 -> 0)
    inc l                          ; Z iff L wrapped 255 -> 0
    jp nz, .page_m
    inc h
    exx
    dec b
    exx
    jp nz, .page_m

.after_pages:
    exx
    ld a, c
    or a
    exx
    jr z, .done
.tail_check:
    ld d, high crc_table
    ld bc, Uart.UART_TX
    exx
    inc b                          ; B' = 1 page of C' tail bytes
    exx
    jr .byte

.tail_fallback:
    exx
    ld a, c
    or a
    jr z, .fb_go
    inc b
.fb_go:
    exx
    ld d, high crc_table
    ld bc, Uart.UART_TX

.byte:
    in a, (c)
    and Uart.UART_ERROR_MASK + Uart.UART_TX_FULL
    jr nz, .status
.mask:
    xor a                          ; LD E,L once the computer takes the mask
.masked:
    nop                            ; LD A,(DE)
    xor (hl)
    out (c), a
.sent:
    inc hl
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
    ld d, a
    dec h
    dec c
    exx                            ; keeps Z
    jp nz, .byte
    exx
    dec b
    exx
    jp nz, .byte
.done:
    exx
    ld (crc_work), de
    exx
    ld a, (Uart.uart_rx_errors)    ; latched before or during the block
    add a, #FF
    ret
.st1_m:
    call .slow_m
    ret c
    jr .s1_m
.st2_m:
    call .slow_m
    ret c
    jr .s2_m
.slow_m:
    cp Uart.UART_TX_FULL
    call nz, Uart.uart_latch_rx_error
    ld a, (de)
    xor (hl)
    ld e, a
    call Uart.write
    ld a, e
    ld e, l                        ; restore E == L for paired loop
    ret
.status:
    cp Uart.UART_TX_FULL
    call nz, Uart.uart_latch_rx_error
    ld e, l
    ld a, (.masked)
    or a
    jr z, .plain
    ld a, (de)
.plain:
    xor (hl)
    ld e, a
    call Uart.write                ; waits for room; fails on a latched error
    ret c
    ld a, e
    jr .sent
