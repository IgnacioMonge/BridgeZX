; Shared sender/remembered-host validation. Each binary includes one copy.
    module SendEndpoint

; A = host character; CF=1 rejects it. Accepted letters become uppercase.
; Equal compares return CF=0; callers use only CF and A.
valid_host_char:
    cp '.'
    ret z
    cp '-'
    ret z
    cp '0'
    ret c
    cp '9' + 1
    ccf
    ret nc
    and #DF
    cp 'A'
    ret c
    cp 'Z' + 1
    ccf
    ret

; HL = exactly five validated decimal digits; CF=1 above TCP port 65535.
validate_port_max:
    ld de, max_port
    ld b, 5
.compare:
    ld a, (de)
    cp (hl)
    ret c
    ret nz                         ; below the limit, CF=0
    inc hl
    inc de
    djnz .compare
    ret                            ; equal to 65535, CF=0

max_port: db "65535"

    IFDEF SEND_ENDPOINT_LOADER
        DEFINE SEND_ENDPOINT_CFG
    ELSE
        IFDEF EMBEDDED_SENDER
        IFNDEF NEXT_UART
            DEFINE SEND_ENDPOINT_CFG
        ENDIF
        ENDIF
    ENDIF
    IFDEF SEND_ENDPOINT_CFG
; HL = arguments, preserved. CF=1 for a quoted source, or one unambiguous
; unquoted source (., .., wildcard or slash); bare NAME remains a hostname.
source_arg:
    push hl
    ld a, (hl)
    cp '"'
    jr z, .source
    ld d, 0
    cp '.'
    jr nz, .scan
    inc hl
    ld a, (hl)
    cp '.'
    jr nz, .dot_end
    inc hl
    ld a, (hl)
.dot_end:
    or a
    jr z, .source
    cp ' '
    jr nz, .scan
    inc d
.scan:
    ld a, (hl)
    or a
    jr z, .end
    cp ' '
    jr z, .spaces
    cp '/'
    jr z, .marker
    cp #5C
    jr z, .marker
    cp '*'
    jr z, .marker
    cp '?'
    jr nz, .next
.marker:
    ld d, 1
.next:
    inc hl
    jr .scan
.spaces:
    inc hl
    ld a, (hl)
    cp ' '
    jr z, .spaces
    or a
    jr nz, .host
.end:
    ld a, d
    or a
    jr z, .host
.source:
    pop hl
    scf
    ret
.host:
    pop hl
    or a
    ret

; HL/C = exact nonempty HOST [PORT] slice. Validate before using or saving CFG.
validate:
    ld a, c
    or a
    jr z, .invalid
    ld a, (hl)
    cp ' '
    jr z, .invalid
    cp '-'
    jr z, .invalid
    cp '.'
    jr z, .invalid
    ld b, 127
.host_char:
    ld a, (hl)
    cp ' '
    jr z, .host_spaces
    call valid_host_char
    jr c, .invalid
    inc hl
    dec c
    jr z, .valid
    djnz .host_char
    ld a, (hl)
    cp ' '
    jr nz, .invalid
.host_spaces:
    inc hl
    dec c
    jr z, .invalid
    ld a, (hl)
    cp ' '
    jr z, .host_spaces
    cp '1'
    jr c, .invalid
    ld a, c
    cp 6
    jr nc, .invalid
    push hl
    ld b, c
.port_digit:
    ld a, (hl)
    cp '0'
    jr c, .port_invalid
    cp '9' + 1
    jr nc, .port_invalid
    inc hl
    djnz .port_digit
    pop hl
    ld a, c
    cp 5
    jr c, .valid
    jp validate_port_max
.valid:
    or a
    ret
.port_invalid:
    pop hl
.invalid:
    scf
    ret
    ENDIF
    endmodule
