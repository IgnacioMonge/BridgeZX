; Native NextZXOS keyboard driver produces LAST_K / FLAGS on IM1 interrupts.
; All dialog work is private to the temporary runtime page until acceptance.
    module NextSendDialog
prepare:
    ld hl, command_line_buffer
    ld de, original
    ld bc, COMMAND_LINE_MAX + 1
    ldir
    ld hl, command_line_buffer
.option:
    call remember_send_host.skip_spaces
    or a
    ret z
    cp '-'
    jr nz, .done
    ld de, select_option
    call .try_opt
    jr z, .selected
    ld de, fast_option
    call .try_opt
    jr z, .option
    ld de, safe_option
    call .try_opt
    jr z, .option
    ld de, unsafe_option
    call .try_opt
    jr z, .option
.done:
    or a
    ret
.try_opt:
    push hl
    inc hl
.match:
    ld a, (de)
    or a
    jr z, .boundary
    xor (hl)
    and #DF
    jr nz, .mismatch
    inc hl
    inc de
    jr .match
.boundary:
    ld a, (hl)
    call remember_send_host.delimiter
    jr nz, .mismatch
    pop de
    ret
.mismatch:
    pop hl
    ret
.selected:
    ld (option_ptr), de
    call remember_send_host.skip_spaces
    cp '"'
    jp nz, invalid
    inc hl
    ld de, folder
    ld b, 255
.folder:
    ld a, (hl)
    inc hl
    cp '"'
    jr z, .folder_done
    cp ' '
    jp c, invalid
    cp '*'
    jp z, invalid
    cp '?'
    jp z, invalid
    ld (de), a
    inc de
    djnz .folder
    ld a, (hl)
    cp '"'
    jp nz, invalid
    inc hl
.folder_done:
    xor a
    ld (de), a
    call remember_send_host.skip_spaces
    or a
    jp nz, invalid
    ld a, (folder)
    or a
    jp z, invalid
.filter_prompt:
    call open
    ld hl, msg_filter
    call print_msg
    ld hl, filter
    ld b, 255
    call field
    jp c, cancel
    ld a, (filter)
    or a
    jr nz, .check_filter
    ld hl, default_filter
    ld de, filter
    ld bc, 2
    ldir
.check_filter:
    ld hl, filter
.filter_char:
    ld a, (hl)
    or a
    jr z, .scope
    cp '/'
    jp z, .bad_filter
    cp #5C
    jp z, .bad_filter
    cp ':'
    jp z, .bad_filter
    cp '"'
    jp z, .bad_filter
    inc hl
    jr .filter_char
.scope:
    ld hl, filter
    ld a, (hl)
    cp '*'
    jr nz, .ask_scope
    inc hl
    ld a, (hl)
    cp '*'
    jr nz, .ask_scope
    inc hl
    ld a, (hl)
    or a
    jp z, .bad_filter                ; ** alone is not a leaf selector
    jr .ask_scope
.bad_filter:
    ld hl, msg_invalid
    call print_msg
    jp .filter_prompt
.ask_scope:
    ld hl, msg_scope
    call print_msg
    ld hl, scope
    ld b, 1
    call field
    jp c, cancel
    ld a, (scope)
    or a
    jr z, .scope_ok
    and #DF
    cp 'R'
    jr z, .scope_ok
    cp 'S'
    jr z, .scope_ok
    ld hl, msg_invalid
    call print_msg
    jr .ask_scope
.scope_ok:
    ld (recursive), a
.compose:
    ld de, composed
    ; Copy the option prefix without parsing or losing its spacing/case.
    ld hl, (option_ptr)
    ld bc, command_line_buffer
    or a
    sbc hl, bc
    ld b, h
    ld c, l
    ld hl, command_line_buffer
    ld a, b
    or c
    jr z, .send
    ldir
.send:
    ld hl, send_option
    call append
    ld (source_ptr), de
    ld hl, folder
    call append
    dec de
    ld a, (de)
    inc de
    cp '/'
    jr z, .filter
    cp #5C
    jr z, .filter
    ld a, '/'
    ld (de), a
    inc de
.filter:
    ld a, (recursive)
    cp 'R'
    jr z, .recursive_mask
    dec de
    ld a, NEXT_BROWSER_MASK_SEPARATOR
    ld (de), a
    inc de
    jr .mask
.recursive_mask:
    ld hl, globstar
    call append
.mask:
    ld hl, filter
    call append
    push de
    ld hl, (source_ptr)
    ex de, hl
    or a
    sbc hl, de
    ld a, h
    pop de
    or a
    jp nz, too_long
    ld a, '"'
    ld (de), a
    inc de
    xor a
    ld (de), a
    ld hl, composed + COMMAND_LINE_MAX
    or a
    sbc hl, de                  ; DE points at the new command terminator
    jp c, too_long
    ld hl, composed
    ld de, command_line_buffer
.copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, .copy
    dec de
    ld (send_host_end), de
    or a
    ret

; Append NUL text without its terminator. Composed is deliberately oversized.
append:
    ld a, (hl)
    inc hl
    or a
    ret z
    ld (de), a
    inc de
    jr append

first_host:
    call validate_source
    jp c, invalid
    call open
    ld hl, msg_host
    call print_msg
    ld hl, send_host_text
    ld b, 127
    call field
    jp c, cancel
    ld hl, send_host_text
    ld bc, 0
.host_end:
    ld a, (hl)
    or a
    jr z, .port
    inc c
    inc hl
    jr .host_end
.port:
    ld a, c
    or a
    jp z, .bad_endpoint
    ld (hl), ' '
    inc hl
    ld (port_ptr), hl
    push bc
    ld hl, msg_port
    call print_msg
    ld hl, (port_ptr)
    ld b, 5
    call field
    pop bc
    jp c, cancel
    ld hl, (port_ptr)
    ld a, (hl)
    or a
    jr nz, .endpoint
    ld de, (port_ptr)
    ld hl, default_port
    push bc
    ld bc, 5
    ldir
    pop bc
.endpoint:
    ld hl, send_host_text
    ld bc, 0
.count:
    ld a, (hl)
    or a
    jr z, .validate
    inc c
    inc hl
    jr .count
.validate:
    ld (endpoint_length), bc
    ld hl, send_host_text
    call SendEndpoint.validate
    jp c, .bad_endpoint
    ld hl, (send_host_end)
    ld bc, (endpoint_length)
    add hl, bc
    inc hl
    ld de, command_line_buffer + COMMAND_LINE_MAX + 1
    or a
    sbc hl, de
    jp nc, too_long
    ld hl, (send_host_args)
    push hl
    ld hl, send_host_text
    ld (send_host_args), hl
    ld bc, (endpoint_length)
    call store_send_host
    pop hl
    ld (send_host_args), hl
    jp c, unsaved
    ld bc, (endpoint_length)
    jp remember_send_host.splice

.bad_endpoint:
    ld hl, msg_invalid
    call print_msg
    jp first_host

; Validate the single source before creating CFG. Reuse the production selector.
validate_source:
    ld hl, (send_host_args)
    ld de, folder
    ld c, 0
    ld b, 0
    ld a, (hl)
    cp '"'
    jr nz, .copy
    inc b
    inc hl
.copy:
    ld a, (hl)
    or a
    jr z, .end
    cp '"'
    jr z, .quote
    cp ' '
    jr nz, .store
    inc b
    dec b
    jr z, .end
.store:
    inc c
    jr z, .bad
    ld (de), a
    inc de
    inc hl
    jr .copy
.quote:
    dec b
    jr nz, .bad
    inc hl
.end:
    ld a, b
    or a
    jr nz, .bad
    xor a
    ld (de), a
    ld a, c
    or a
    jr z, .bad
    call remember_send_host.skip_spaces
    or a
    jr nz, .bad
    ld hl, folder
    ld de, filter
    jp split_selection
.bad:
    scf
    ret

open:
    ld a, (dialog_open)
    or a
    ret nz
    inc a
    ld (dialog_open), a
    ld hl, (23633)              ; CURCHL: browser/BASIC may have selected input
    ld (saved_channel), hl
    ld a, (23611)
    ld (dialog_flags), a
    ld a, (23617)
    ld (dialog_mode), a
    ld a, 2                    ; explicit upper output channel, via supported ROM API
    ld iy, #5C3A
    rst #18 : dw #1601
    ret
close:
    ld a, (dialog_open)
    or a
    ret z
    ld hl, (saved_channel)
    ld (23633), hl
    ld a, (dialog_flags)
    ld (23611), a
    ld a, (dialog_mode)
    ld (23617), a
    ret

; HL buffer, B maximum characters. RETURN accepts; BREAK/Escape cancels.
; ROM keyboard processing owns repeats/shift; no ASCII lookup table is invented.
field:
    ld (field_ptr), hl
    ld a, b
    ld (field_max), a
    xor a
    ld (field_count), a
    ld (hl), a
    ld a, (23611)                ; FLAGS: L-mode key decoding, clear pending key
    ld (saved_flags), a
    and #DF
    or 8
    ld (23611), a
    ld a, (23617)                ; MODE: normal rather than extended/graphics
    ld (saved_mode), a
    xor a
    ld (23617), a
    ld iy, #5C3A
    ei
.key:
    halt
    ld a, #7F
    in a, (#FE)
    and 1
    jr nz, .pending
    ld a, #FE
    in a, (#FE)
    and 1
    jr z, .cancel
.pending:
    ld a, (23611)
    and #20
    jr z, .key
    ld a, (23611)
    and #DF
    ld (23611), a
    ld a, (23560)                ; LAST_K from the native IM1 keyboard driver
    cp 27
    jr z, .cancel
    cp 13
    jr z, .accept
    cp 12
    jr z, .delete
    cp 32
    jr c, .key
    cp 127
    jr nc, .key
    ld c, a
    ld a, (field_max)
    ld b, a
    ld a, (field_count)
    cp b
    jr nc, .key
    inc a
    ld (field_count), a
    ld hl, (field_ptr)
    ld (hl), c
    inc hl
    ld (hl), 0
    ld (field_ptr), hl
    ld a, c
    rst #10
    jr .key
.delete:
    ld a, (field_count)
    or a
    jr z, .key
    dec a
    ld (field_count), a
    ld hl, (field_ptr)
    dec hl
    ld (hl), 0
    ld (field_ptr), hl
    ld a, 8
    rst #10
    ld a, ' '
    rst #10
    ld a, 8
    rst #10
    jr .key
.accept:
    or a
    jr .restore
.cancel:
    scf
.restore:
    push af
    ld a, (saved_flags)
    ld (23611), a
    ld a, (saved_mode)
    ld (23617), a
    ld a, 13
    rst #10
    pop af
    ret

cancel:
    ld hl, msg_cancel
    jr abort
invalid:
    ld hl, msg_invalid
    jr abort
unsaved:
    ld hl, msg_unsaved
    jr abort
too_long:
    ld hl, msg_args_long
abort:
    push hl
    ld hl, original
    ld de, command_line_buffer
    ld bc, COMMAND_LINE_MAX + 1
    ldir
    pop hl
    scf
    ret

select_option: db "SELECT", 0
fast_option: db "FAST", 0
safe_option: db "SAFE", 0
unsafe_option: db "UNSAFE", 0
send_option: db '-send "', 0
globstar: db "**/", 0
default_filter: db "*", 0
default_port: db "6144", 0
msg_filter: db 13, "Filter [*]: ", 0
msg_scope: db 13, "Shallow/Recursive [S]: ", 0
msg_host: db 13, "PC host (BREAK cancels): ", 0
msg_port: db 13, "Port [6144]: ", 0
msg_cancel: db 13, "Send cancelled", 13, 0
msg_invalid: db 13, "Invalid send selection/host/port", 13, 0
msg_unsaved: db 13, "BRZXN host not saved", 13, 0
dialog_open: db 0
dialog_flags: db 0
dialog_mode: db 0
saved_channel: dw 0
source_ptr: dw 0
option_ptr: dw 0
port_ptr: dw 0
endpoint_length: dw 0
field_ptr: dw 0
field_count: db 0
field_max: db 0
saved_flags: db 0
saved_mode: db 0
recursive: db 0
    include "send_selection.inc"
    endmodule
next_send_runtime_file_end:
    module NextSendDialog
scope: ds 2
filter: ds 256
folder: ds 256
original: ds COMMAND_LINE_MAX + 1
composed: ds COMMAND_LINE_MAX + 400
    endmodule
next_send_runtime_end:
