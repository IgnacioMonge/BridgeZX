; Both loaders save an explicit -to HOST [PORT] without loading the payload.
; Next also remembers legacy HOST [PORT] sends and HOST alone. A quoted or
; unambiguous single source reuses its saved endpoint. Classic retains its
; payload's post-success autosave. Runs after copying the command arguments.

SEND_HOST_MAX = 133                ; HOST (127), space and PORT (5)

SEND_HOST_DRIVE = BIN_PATH_DRIVE
send_host_handle = handle
    include "send_host_store.inc"

; DE = NUL ending command_line_buffer. CF=0 runs the payload; CF=1 returns to
; BASIC/NextZXOS after printing HL.
remember_send_host:
    IFDEF NEXT_UART
    ld (send_host_end), de
    xor a
    ld (NextSendDialog.dialog_open), a
    call NextSendDialog.prepare
    jr c, .dialog_return
    ld de, (send_host_end)
    call .body
.dialog_return:
    push af
    push hl
    call NextSendDialog.close
    pop hl
    pop af
    ret
    ENDIF
.body:
    ld (send_host_end), de
    ld hl, command_line_buffer
    IFDEF NEXT_UART
.option:
    call .skip_spaces
    cp '-'
    jp nz, .keep                   ; receive arguments end the options
    inc hl
    push hl
    ld de, send_host_option
    ld b, 4
.match:
    ld a, (de)
    xor (hl)
    and #DF
    jr nz, .other_option
    inc de
    inc hl
    djnz .match
    ld a, (hl)
    call .delimiter
    jr z, .send
.other_option:
    pop hl
    call .token_end
    jr .option
.send:
    pop af                         ; drop the option start
    ENDIF
    call .skip_spaces
    or a
    ret z                          ; bare -send: the payload shows usage
    ld (send_host_args), hl
    cp '-'
    jr nz, .legacy
    inc hl
    ld a, (hl)
    and #DF
    cp 'T'
    jr nz, .legacy
    inc hl
    ld a, (hl)
    and #DF
    cp 'O'
    jr nz, .legacy
    inc hl
    ld a, (hl)
    call .delimiter
    jr nz, .legacy
    call .skip_spaces
    or a
    jr z, .bad_to
    ld (send_host_args), hl
    ld hl, (send_host_end)
.to_trim:
    dec hl
    ld a, (hl)
    cp ' '
    jr z, .to_trim
    inc hl
    ld (hl), 0
    call .save
    jr .save_report
.bad_to:
    ld hl, msg_host_usage
    IFNDEF NEXT_UART
    ld a, 1
    or a
    ENDIF
    scf
    ret
.legacy:
    ld hl, (send_host_args)
    IFDEF NEXT_UART
    call SendEndpoint.source_arg
    jr c, .use_saved
    call .token_end                ; HOST
    ld d, h
    ld e, l
    call .skip_spaces
    or a
    jr z, .save_only
.path:
    ld d, h                        ; DE = start of the last token, the path
    ld e, l
    call .token_end
    call .skip_spaces
    or a
    jr nz, .path
    ex de, hl
.trim:
    dec hl
    ld a, (hl)
    cp ' '
    jr z, .trim
    inc hl
    call .save                     ; best effort: the send runs either way
    ENDIF
.keep:
    or a
    ret

.save_only:
    ex de, hl
    ld (hl), a                     ; A = 0 ends HOST for the message
    call .save
.save_report:
    ld hl, msg_host_saved
    jr nc, .report
    ld hl, msg_host_unsaved
.report:
    IFNDEF NEXT_UART
    push af
    ENDIF
    call print_msg
    ld hl, (send_host_args)
    call print_msg
    ld hl, msg_host_end
    IFNDEF NEXT_UART
    pop af
    ld a, 0
    jr nc, .saved_ok
    inc a
.saved_ok:
    or a
    ENDIF
    scf
    ret

.use_saved:
    IFDEF NEXT_UART
    ld b, FA_READ
    call store_send_host.open
    jr nc, .read_saved
    cp 5                           ; only ENOENT permits a recovery file
    jr nz, .keep
    ld hl, send_host_backup_path
    ld b, FA_READ
    call store_send_host.open_path                ; interrupted promotion keeps the old host
    jp c, NextSendDialog.first_host ; first send asks before loading the payload
.read_saved:
    ld hl, send_host_text
    push hl
    pop ix
    ld bc, SEND_HOST_MAX + 3        ; allow a full endpoint followed by CR/LF
    SEND_HOST_ESX ESX_FREAD
    push af                        ; close keeps the flags and count of the read
    push bc
    ld a, (handle)
    SEND_HOST_ESX ESX_FCLOSE
    pop bc
    pop af
    jr c, .keep
    ld hl, send_host_text
    add hl, bc
    ld (hl), 0
    ld hl, send_host_text
    ld bc, 0
.length:
    ld a, (hl)
    cp ' '
    jr c, .splice                  ; NUL, CR or LF ends the saved text
    inc hl
    inc c
    jr .length
.splice:
    ld a, c
    or a
    jr z, .keep
    cp SEND_HOST_MAX + 1
    jr nc, .keep
    push bc
    ld hl, send_host_text
    call SendEndpoint.validate
    pop bc
    jr c, .keep
    ld hl, (send_host_end)
    push hl
    add hl, bc
    inc hl                         ; HL = terminator after "HOST [PORT] "
    ex de, hl
    ld hl, command_line_buffer + COMMAND_LINE_MAX
    or a
    sbc hl, de
    pop hl                         ; HL = current terminator
    jr c, .too_long
    push bc
    push hl
    ld bc, (send_host_args)
    or a
    sbc hl, bc
    inc hl                         ; path bytes and NUL
    ld b, h
    ld c, l
    pop hl
    lddr
    pop bc
    ld de, (send_host_args)
    ld hl, send_host_text
    ldir
    ld a, ' '
    ld (de), a
    jp .keep
.too_long:
    jp NextSendDialog.too_long      ; never truncate the path
    ENDIF

; HL = end of the HOST [PORT] text at send_host_args. CF when it is not saved.
.save:
    ld de, (send_host_args)
    or a
    sbc hl, de
    ld b, h
    ld c, l
    ld a, h
    or a
    scf
    ret nz
    ld a, l
    cp SEND_HOST_MAX + 1
    ccf
    ret c                          ; too long for a valid HOST [PORT]
    push bc
    ld hl, (send_host_args)
    call SendEndpoint.validate     ; never truncate CFG for invalid arguments
    pop bc
    ret c
    jp store_send_host

.skip_spaces:
    ld a, (hl)
    cp ' '
    ret nz
    inc hl
    jr .skip_spaces

; HL = token start -> first byte after it. A quoted token may hold spaces.
.token_end:
    ld a, (hl)
    cp '"'
    jr z, .quoted
.unquoted:
    call .delimiter
    ret z
    inc hl
    ld a, (hl)
    jr .unquoted
.quoted:
    inc hl
    ld a, (hl)
    or a
    ret z
    cp '"'
    jr nz, .quoted
    inc hl
    ret

; The argument copy already ended the line at CR and unquoted ':'.
.delimiter:
    or a
    ret z
    cp ' '
    ret

    IFDEF NEXT_UART
send_host_option: db "SEND"
send_host_path: db "/DOT/BRZXN.CFG", 0
send_host_pending_path: db "/DOT/BRZXN.CFN", 0
send_host_backup_path: db "/DOT/BRZXN.CFB", 0
msg_host_saved: db 13, "BRZXN host saved: ", 0
msg_host_unsaved: db 13, "BRZXN host not saved: ", 0
    ELSE
send_host_path: db "/BIN/BRZX.CFG", 0
send_host_pending_path: db "/BIN/BRZX.CFN", 0
send_host_backup_path: db "/BIN/BRZX.CFB", 0
msg_host_saved: db 13, "BRZX host saved: ", 0
msg_host_unsaved: db 13, "BRZX host not saved: ", 0
    ENDIF
msg_host_usage: db 13, "-to HOST [PORT]", 13, 0
msg_host_end: db 13, 0
send_host_end: dw 0
send_host_args: dw 0

    DEFINE SEND_ENDPOINT_LOADER
    include "send_endpoint.inc"
