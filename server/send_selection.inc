; Pure writable-path selectors, shared by Classic and the Next driver page.
; Paths/masks/names passed here must be NUL-terminated outside #4000-#5FFF.
; split_selection: HL=path (at most 255 bytes), DE=256-byte mask buffer.
; CF=invalid syntax; otherwise B=final path length, A=0 literal requiring STAT,
; 1 shallow directory or 2 recursive directory (including a literal ending /).
; A filter truncates its path to DIR/ or ./; a literal only normalizes separators.
; match_selection: HL=mask, DE=leaf; Z=match. An empty mask accepts every leaf.

split_selection:
    push hl                       ; (sp+6) path_ptr
    push de                       ; (sp+4) mask_ptr
    xor a
    ld (de), a
    push af                       ; (sp+2) prefix_len in A (0)
    push hl                       ; (sp+0) leaf_ptr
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
    pop af                        ; drop old leaf_ptr
    pop af                        ; drop old prefix_len
    ld a, c
    inc a
    push af                       ; store new prefix_len
    jr .store_leaf
.separator_done:
    pop af                        ; drop old leaf_ptr
.store_leaf:
    inc hl
    inc c
    push hl                       ; store new leaf_ptr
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
    ld c, a                       ; result: shallow=1, recursive=2
    pop hl                        ; leaf_ptr
    pop af                        ; prefix_len
    pop de                        ; mask_ptr
    push af                       ; save prefix_len (path_ptr remains below)
.copy_mask:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, .copy_mask
    pop af                        ; prefix_len
    pop hl                        ; path_ptr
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
    ld a, c
    or a
    ret
.literal:
    ld a, c
    or a
    jr z, .bad
    ld b, c
    dec hl
    ld a, (hl)
    pop hl
    pop hl
    pop hl
    pop hl
    cp '/'
    ld a, 2
    jr z, .done
    xor a
.done:
    or a
    ret
.bad:
    pop hl
    pop hl
    pop hl
    pop hl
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
    ld bc, 0                      ; BC = mask pointer after '*', 0 if none
    push de                       ; stack slot = leaf retry pointer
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
    ld a, (de)
    xor (hl)
    jr z, .advance
    cp #20                        ; only ASCII letters may differ in bit 5
    jr nz, .retry
    ld a, (hl)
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
    ld b, h
    ld c, l
    pop af
    push de
    jr .compare
.end:
    or (hl)                       ; the name ended; the mask must end too
    jr z, .matched
.retry:
    ld a, b
    or c
    jr z, .different
    pop de
    ld a, (de)
    or a
    jr z, .different_popped
    inc de
    push de
    ld h, b
    ld l, c
    jr .compare
.different:
    pop af
.different_popped:
    or 1                          ; NZ, also when the mismatching byte is #FF
    ret
.matched:
    pop hl                        ; discard retry slot without altering Z=1
    ret
