; Host setup and browser selectors run in a private NextZXOS page. The resident
; loader and all caller RAM mappings survive cancellation/configuration-only use.
prepare_next_send:
    ld (next_send_args_end), de
    call .scan_option
    ret c
    or a
    ret z
    jp .load

; Shared option scanner for resident loader (#2000) and MMU4 dialog (#8000).
; Skips leading spaces and -fast/-safe/-unsafe/-paired. Returns A=1 for -send,
; A=2 for -select (DE = option start '-', HL = past token), A=0 otherwise (CF=0),
; or CF=1 with HL = msg_unknown_opt for an invalid -* option.
.scan_option:
    ld hl, command_line_buffer
.scan:
    ld a, (hl)
    cp ' '
    jr nz, .option
    inc hl
    jr .scan
.option:
    or a
    ret z
    cp '-'
    jr nz, .positional
    ld de, next_send_option
    call .try_opt
    jr z, .is_send
    ld de, next_select_option
    call .try_opt
    jr z, .is_select
    ld de, next_fast_option
    call .try_opt
    jr z, .scan
    ld de, next_safe_option
    call .try_opt
    jr z, .scan
    ld de, next_unsafe_option
    call .try_opt
    jr z, .scan
    ld de, next_paired_option
    call .try_opt
    jr z, .scan
.unknown:
    ld hl, msg_unknown_opt
    scf
    ret
.is_send:
    ld a, 1
    or a
    ret
.is_select:
    ld a, 2
    or a
    ret
.positional:
    sub '0'
    cp 10
    jr nc, .none
.digits:
    inc hl
    ld a, (hl)
    sub '0'
    cp 10
    jr c, .digits
    ld a, (hl)
    cp ' '
    jr z, .sep
    cp ':'
    jr nz, .none
.sep:
    inc hl
    ld a, (hl)
    cp ' '
    jr z, .sep
    cp ':'
    jr z, .sep
    cp '-'
    jr z, .unknown
.none:
    xor a
    ret
.try_opt:
    push hl
    inc hl
    call .match
    jr z, .try_hit
    pop hl
    ret
.try_hit:
    pop de
    ret
.match:
    ld a, (de)
    or a
    jr z, .boundary
    xor (hl)
    and #DF
    ret nz
    inc hl
    inc de
    jr .match
.boundary:
    ld a, (hl)
    or a
    ret z
    cp ' '
    ret
.load:
    exx
    ld (next_send_alt_hl), hl
    ld hl, 1
    exx
    call .bank
    jp nc, .error_restore_alt
    ld a, e
    ld (next_send_page), a
    ld bc, #243B
    ld a, #54
    out (c), a
    inc b
    in a, (c)
    ld (next_send_mmu), a
    ld (next_send_original_sp), sp
    di
    ld a, (next_send_page)
    out (c), a
    ld sp, #A000                 ; caller stack may itself live in MMU4
    ei
    ld iy, #5C3A
    rst #8 : db #8D              ; M_GETHANDLE: carry not reliable on 2.06
    ld (next_send_handle), a
    ld bc, 0
    ld de, NEXT_SEND_FILE_OFFSET
    ld l, b
    ld ix, 0
    ld iy, #5C3A
    rst #8 : db #9F
    jr c, .failed
    ld a, (next_send_handle)
    ld hl, #8000
    push hl : pop ix
    ld bc, next_send_runtime_file_end - #8000
    ld iy, #5C3A
    rst #8 : db #9D
    jr c, .failed
    ld hl, next_send_runtime_file_end - #8000
    or a
    sbc hl, bc
    jr nz, .failed
    ld hl, (#8000)
    ld de, #5242                ; "BR"
    or a
    sbc hl, de
    jr nz, .failed
    ld hl, (#8002)
    ld de, #3153                ; "S1"
    or a
    sbc hl, de
    jr nz, .failed
    ld hl, .rom_error
    ld iy, #5C3A
    rst #8 : db #95             ; M_ERRH catches BREAK at ROM scroll prompts
    ld (next_send_call_sp), sp
    ld de, (next_send_args_end)
    call remember_send_host
    jr .release
.rom_error:
    ld sp, (next_send_call_sp)   ; ROM exceptions discard the nested dialog stack
    ld hl, NextSendDialog.msg_cancel
    call NextSendDialog.abort
    push hl
    call NextSendDialog.close
    pop hl
    scf
    jr .release
.failed:
    ld hl, msg_next_send_runtime
    scf
.release:
    push af
    jr nc, .message_done
    ld de, next_send_message
.message_copy:
    ld a, (hl)
    inc hl
    ld (de), a
    inc de
    or a
    jr nz, .message_copy
    ld hl, next_send_message
.message_done:
    ld (next_send_result_hl), hl
    pop hl                      ; AF was saved before copying the message
    ld (next_send_result_af), hl
    ld hl, 0
    ld iy, #5C3A
    rst #8 : db #95             ; restore standard ROM-error handling before exit
    ld bc, #243B
    ld a, #54
    out (c), a
    inc b
    ld a, (next_send_mmu)
    di
    out (c), a
    ld sp, (next_send_original_sp)
    ei
    exx
    ld a, (next_send_page)
    ld e, a
    ld hl, 3
    exx
    call .bank
    exx
    ld hl, (next_send_alt_hl)
    exx
    ld hl, (next_send_result_af)
    push hl
    pop af
    ld hl, (next_send_result_hl)
    ret
.bank:
    ld de, #01BD                ; IDE_BANK through M_P3DOS
    ld c, 7
    ld iy, #5C3A
    rst #8 : db #94
    ret
.error_restore_alt:
    exx
    ld hl, (next_send_alt_hl)
    exx
.error:
    ld hl, msg_next_send_runtime
    scf
    ret
next_send_original_sp: dw 0
next_send_result_af: dw 0
next_send_result_hl: dw 0
next_send_call_sp: dw 0
next_send_args_end: dw 0
next_send_alt_hl: dw 0
next_send_page: db 0
next_send_mmu: db 0
next_send_handle: db 0
msg_next_send_runtime: db 13, "BRZXN send runtime load failed", 13, 0
next_send_message: ds 128
next_send_option: db "SEND", 0
next_select_option: db "SELECT", 0
next_fast_option: db "FAST", 0
next_safe_option: db "SAFE", 0
next_unsafe_option: db "UNSAFE", 0
next_paired_option: db "PAIRED", 0
