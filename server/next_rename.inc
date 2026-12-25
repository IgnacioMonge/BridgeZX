; HL = old name, DE = new name, both on C: and without a drive letter.
; CF and A as F_RENAME, whose NextZXOS 2.06 version refuses names with a letter
; (error 19) and any file off the default drive (17), even with A = '$'. So C:
; is the default drive for as long as the call takes.
rename_on_c:
    push hl
    push de
    xor a                        ; 0 reads the default drive
    call .drive
    inc a                        ; not 0: put it back
    ld (.back), a
    ld a, ('C' - 'A') << 3 | 1
    call .drive
    pop de
    pop hl
    push hl
    pop ix
    ld a, '*'
    ld iy, #5C3A
    rst #8 : db #B0              ; F_RENAME
    push af
.back = $ + 1
    ld a, 0
    call .drive
    pop af
    ret
.drive:
    ld iy, #5C3A
    rst #8 : db #89              ; M_GETSETDRV
    ret
