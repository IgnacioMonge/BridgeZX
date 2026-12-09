; Pure writable-path selectors, shared by Classic and the Next driver page.
; Paths/masks/names passed here must be NUL-terminated outside #4000-#5FFF.
; split_selection: HL=path (at most 255 bytes), DE=256-byte mask buffer.
; CF=invalid syntax; otherwise B=final path length, A=0 literal requiring STAT,
; 1 shallow directory or 2 recursive directory (including a literal ending /).
; A filter truncates its path to DIR/ or ./; a literal only normalizes separators.
; match_selection: HL=mask, DE=leaf; Z=match. An empty mask accepts every leaf.

    IFNDEF EMBEDDED_SENDER
selection_path: dw 0
selection_mask_ptr: dw 0
selection_leaf: dw 0
selection_prefix: db 0
selection_star = selection_path
selection_retry = selection_mask_ptr
    ENDIF

split_selection:
    ld (selection_path), hl
    ld (selection_leaf), hl
    ld (selection_mask_ptr), de
    xor a
    ld (de), a
    ld (selection_prefix), a
    ld c, a                       ; current offset
    ld b, a                       ; current component length
    ld d, a                       ; current component contains a wildcard
    ld e, a                       ; prefix mode: 1 for **/, 2 for a browser mask
.scan:
    ld a, (hl)
    or a
    jr z, .leaf
    cp #5C
    jr z, .separator
    cp '/'
    jr z, .separator
    IFDEF NEXT_BROWSER_MASK_SEPARATOR
    cp NEXT_BROWSER_MASK_SEPARATOR
    jr z, .browser_mask
    ENDIF
    inc b
    cp '*'
    jr z, .wildcard
    cp '?'
    jr nz, .next
.wildcard:
    ld d, 1
.next:
    inc hl
    inc c
    jr .scan
    IFDEF NEXT_BROWSER_MASK_SEPARATOR
.browser_mask:
    ld a, e
    or d
    jr nz, .bad
    ld (hl), '/'
    ld e, 2                       ; force a leaf mask even without * or ?
    jr .prefix
    ENDIF
.separator:
    ld (hl), '/'
    ld a, e
    or a
    jr nz, .bad                   ; **/ must be the last directory component
    ld a, d
    or a
    jr z, .prefix
    call selection_is_globstar
    jr nz, .bad
    inc e
    jr .separator_done
.prefix:
    ld a, c
    inc a
    ld (selection_prefix), a
.separator_done:
    inc hl
    inc c
    ld (selection_leaf), hl
    ld b, 0
    ld d, b
    jr .scan
.leaf:
    ld a, e
    or d
    jr z, .literal
    ld a, b
    or a
    jr z, .bad                    ; **/ needs a leaf mask
    call selection_is_globstar
    jr z, .bad                    ; a final ** is not a leaf mask
    ld a, e
    IFDEF NEXT_BROWSER_MASK_SEPARATOR
    and 1                         ; only **/ descends
    ENDIF
    inc a
    push af                       ; result: shallow=1, recursive=2
    ld hl, (selection_leaf)
    ld de, (selection_mask_ptr)
.copy_mask:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, .copy_mask
    ld hl, (selection_path)
    ld a, (selection_prefix)
    or a
    jr nz, .root
    ld (hl), '.'
    inc hl
    ld (hl), '/'
    dec hl
    ld a, 2
.root:
    ld e, a
    ld d, 0
    add hl, de
    ld (hl), d
    ld b, e
    pop af
    or a
    ret
.literal:
    ld a, c
    or a
    jr z, .bad
    ld b, c
    dec hl
    ld a, (hl)
    cp '/'
    ld a, 2
    jr z, .done
    xor a
.done:
    or a
    ret
.bad:
    scf
    ret

; HL is immediately after a component of B bytes; preserve both on return.
selection_is_globstar:
    ld a, b
    cp 2
    ret nz
    push hl
    dec hl
    ld a, (hl)
    cp '*'
    jr nz, .done
    dec hl
    ld a, (hl)
    cp '*'
.done:
    pop hl
    ret

; One remembered star bounds backtracking by mask length * leaf length.
match_selection:
    ld a, (hl)
    or a
    ret z
    ld bc, 0
    ld (selection_star), bc
.compare:
    ld a, (hl)
    cp '*'
    jr z, .star
    ld a, (de)
    or a
    jr z, .end
    ld a, (hl)
    cp '?'
    jr z, .advance
    ld b, a
    ld a, (de)
    xor b
    jr z, .advance
    cp #20                        ; only ASCII letters may differ in bit 5
    jr nz, .retry
    ld a, b
    or #20
    sub 'a'
    cp 26
    jr nc, .retry
.advance:
    inc hl
    inc de
    jr .compare
.star:
    inc hl
    ld (selection_star), hl
    ld (selection_retry), de
    jr .compare
.end:
    or (hl)                       ; the name ended; the mask must end too
    ret z
.retry:
    ld hl, (selection_star)
    ld a, h
    or l
    jr z, .different
    ld de, (selection_retry)
    ld a, (de)
    or a
    jr z, .different
    inc de
    ld (selection_retry), de
    jr .compare
.different:
    or 1                          ; NZ, also when the mismatching byte is #FF
    ret
