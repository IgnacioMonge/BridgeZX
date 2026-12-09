    device ZXSPECTRUM48

    include "payload_layout.inc"

    org #2000

; .dot loads the payload at #8000 for receiving and for Classic -send, which
; enters the payload's send section after a BASIC RAM check.
; esxDOS .dot size limit is #3C00-#2000 = 7KB. Autoupdate replaces the
; payload safely; loader changes require reinstalling the dot command.

ESX_FOPEN  = #9A
ESX_FCLOSE = #9B
ESX_FREAD  = #9D
ESX_UNLINK = #AD
ESX_RENAME = #B0
FA_READ    = #01
COMMAND_LINE_MAX = 511            ; -send + host (127), port and quoted path (255)
    IFDEF NEXT_UART
BIN_PATH_DRIVE = '$'
    ELSE
RECEIVE_LINE_MAX = 127            ; the receiver's port and directory
BIN_PATH_DRIVE = '*'
    ENDIF


text:
    IFDEF NEXT_UART
    jp start

; Payloads replace their stack and interrupt mode. Keep this return path in
; the resident loader so warm payload updates can still leave the dot command.
nextzxos_return:
    jp nextzxos_exit
    jp NextBanner.show
    jp NextBanner.bar
    dw NEXT_BANNER_MAGIC
    ASSERT nextzxos_return = NEXTZXOS_RETURN_ADDR
    ASSERT nextzxos_return + 9 = NEXT_BANNER_MAGIC_ADDR
    ASSERT nextzxos_return + 3 = NEXT_BANNER_SHOW_ADDR
    ASSERT nextzxos_return + 6 = NEXT_BANNER_BAR_ADDR
nextzxos_exit:
    di
    ld iy, #5C3A
    ld sp, (nextzxos_sp)
    im 1
    call NextBanner.close
    ld bc, #243B
    ld a, #07
    out (c), a
    ld bc, #253B
    ld a, (nextzxos_cpu_speed)
    out (c), a
    ; NextZXOS themes need not mirror the visible screen attribute in ATTR_P.
    ; Use the caller's actual ULA attribute for CLS, then restore its print state.
    ld a, (nextzxos_screen_attr)
    ld (23693), a
    ld (23695), a
    ld a, (nextzxos_bordcr)
    ld (23624), a
    ld a, 2
    ld (23659), a                 ; ROM CLS requires the standard lower screen
    rst #18
    dw #0D6B                   ; NextZXOS-supported ROM CLS: reset console state
    ld a, (nextzxos_attr_p)
    ld (23693), a
    ld a, (nextzxos_attr_t)
    ld (23695), a
    ld ix, (nextzxos_ix)
    ld iy, (nextzxos_iy)
    ; Leave dot mode before entering the ROM reset/menu path.
    ; A plain RET resumes BASIC; RST 0 here would still run in DivMMC ROM.
    ld hl, 0
    ei
    rst #20                     ; NextZXOS: unpage dot memory, then jump to HL
    ENDIF

start:
    IFNDEF NEXT_UART
    ASSERT start = text
    ld (classic_ix), ix
    call dispatch_send             ; CF: HL is past "-send"
    sbc a, a
    ld (send_mode), a
    ENDIF
    IFDEF NEXT_UART
    ld (nextzxos_sp), sp
    ld (nextzxos_ix), ix
    ld (nextzxos_iy), iy
    ld bc, #243B
    ld a, #07
    out (c), a
    ld bc, #253B
    in a, (c)
    ld (nextzxos_cpu_speed), a
    ld a, (23693)
    ld (nextzxos_attr_p), a
    ld a, (23695)
    ld (nextzxos_attr_t), a
    ld a, (23624)
    ld (nextzxos_bordcr), a
    ld a, (#5800)
    ld (nextzxos_screen_attr), a
    ENDIF
    ; Copy dot-command arguments before any esxDOS call can reuse their buffer.
    ld de, command_line_buffer
    ld a, h
    or l
    jr z, .args_done
    xor a
    ld (args_quoted), a
    ld bc, COMMAND_LINE_MAX
    IFNDEF NEXT_UART
    ld a, (send_mode)
    or a
    jr nz, .copy_args
    ld bc, RECEIVE_LINE_MAX
    ENDIF
.copy_args:
    ld a, (hl)
    or a
    jr z, .args_done
    cp 13
    jr z, .args_done
    cp '"'
    jr nz, .check_colon
    ld a, (args_quoted)
    xor 1
    ld (args_quoted), a
    ld a, '"'
.check_colon:
    cp ':'                       ; BASIC statement terminator outside quotes
    jr nz, .store_arg
    ld a, (args_quoted)
    or a
    jr z, .unquoted_colon
    ld a, ':'
.store_arg:
    push af
    ld a, b
    or c
    jr z, .args_too_long
    pop af
    ld (de), a
    inc hl
    inc de
    dec bc
    jr .copy_args
.args_too_long:
    pop af
    ld hl, msg_args_long
    IFNDEF NEXT_UART
    jp classic_msg_or_refuse
    ELSE
    jp print_msg                 ; never silently truncate a path
    ENDIF
.unquoted_colon:
    ; Reject a drive token (D:, D:/dir or D:dir) before losing its colon.
    ; DE points one past the copied bytes. Only inspect bytes inside the copy.
    ld b, h
    ld c, l                      ; original colon, for a chained BASIC command
    ld hl, command_line_buffer + 1
    or a
    sbc hl, de
    ld h, d
    ld l, e
    dec hl
    jr z, .drive_letter          ; exactly one copied byte
    jr nc, .args_done            ; no copied bytes
    dec hl
    ld a, (hl)
    inc hl
    cp ' '
    jr nz, .args_done
.drive_letter:
    ld a, (hl)
    and #DF
    sub 'A'
    cp 26
    jr nc, .args_done
    ld h, b
    ld l, c
.after_drive:
    inc hl
    ld a, (hl)
    cp ' '
    jr z, .after_drive
    cp #A3                       ; 128K and 48K BASIC keyword tokens
    jr nc, .args_done
    ld hl, msg_drive
    IFNDEF NEXT_UART
    jp classic_msg_or_refuse
    ELSE
    jp print_msg
    ENDIF
.args_done:
    xor a
    ld (de), a
    ld (backup_mode), a
    IFDEF NEXT_UART
    call prepare_next_send
    jp c, print_msg
    ELSE
    ld a, (send_mode)
    or a
    jr z, .receive_args
    call remember_send_host
    jr nc, .check_ram
    jp nz, send_refused
    jp print_msg
.check_ram:
    call check_send_ram
    jp c, send_refused
.receive_args:
    ENDIF
    ld iy, #5C3A
    ld hl, payload_path_abs
    ld a, BIN_PATH_DRIVE
    call open_payload
    jr nc, open_ok
    ld hl, payload_path_rel
    ld a, '*'
    call open_payload
    jp c, open_error

open_ok:
    ld (handle), a
    ld hl, PAYLOAD_ADDR
    ld (read_ptr), hl
    ld bc, PAYLOAD_HEADER_LEN
    call read_exact
    jp c, read_error
    call verify_payload
    jp c, verify_open_error

    ld hl, (PAYLOAD_ADDR + PAYLOAD_LEN_OFF)
    call validate_payload_len
    jp c, size_error
    ld de, PAYLOAD_HEADER_LEN
    sbc hl, de                   ; CF=0 from the check
    jr z, read_done
    push hl
    pop bc
    ld hl, PAYLOAD_ADDR + PAYLOAD_HEADER_LEN
    ld (read_ptr), hl
    call read_exact
    jp c, read_error

read_done:
    ld iy, #5C3A
    ld a, (handle)
    rst #8 : db ESX_FCLOSE
    call verify_payload
    jp c, verify_error
    ld a, (backup_mode)
    or a
    call nz, repair_backup
    IFDEF NEXT_UART
    call NextBanner.open
    ENDIF
    ld iy, #5C3A
    IFNDEF NEXT_UART
    ld a, (send_mode)
    or a
    jp nz, start_send
    ld ix, (classic_ix)
    ENDIF
    ld hl, command_line_buffer
    jp PAYLOAD_ADDR

read_exact:
.loop:
    ld a, b
    or c
    ret z
    push bc
    ld hl, (read_ptr)
    push hl
    pop ix
    ld a, (handle)
    ld iy, #5C3A
    rst #8 : db ESX_FREAD
    jr c, .err
    ld d, b
    ld e, c
    ld a, d
    or e                         ; also clears CF
    jr z, .err
    pop hl
    sbc hl, de
    jr c, .bad_len
    push hl
    ld hl, (read_ptr)
    add hl, de
    ld (read_ptr), hl
    pop bc
    jr .loop
.err:
    pop bc
.bad_len:
    scf
    ret

validate_payload_len:
    ld a, h
    or a
    jr nz, .check_max
    ld a, l
    cp PAYLOAD_HEADER_LEN
    jr c, .bad
.check_max:                     ; CF=0 on both paths
    push hl
    ld de, PAYLOAD_MAX + 1
    sbc hl, de
    pop hl
    jr nc, .bad
    push hl
    ld de, PAYLOAD_ADDR
    add hl, de                   ; at most #D7C0: CF=0
    dec hl
    ld de, (PAYLOAD_ADDR + PAYLOAD_ENTRY_OFF)
    sbc hl, de
    jr c, .entry_done
    ex de, hl
    ld de, PAYLOAD_ADDR + PAYLOAD_HEADER_LEN
    sbc hl, de
.entry_done:
    pop hl
    ret                         ; CF reports either entry bound
.bad:
    scf
    ret

verify_payload:
    ld a, (PAYLOAD_ADDR)
    cp PAYLOAD_JP_OPCODE
    jr nz, match_sig.bad
    ld hl, PAYLOAD_ADDR + PAYLOAD_SIG_OFF
    ld de, payload_sig
match_sig:                         ; HL, DE = four bytes to compare; CF on mismatch
    ld b, 4
.loop:
    ld a, (de)
    cp (hl)
    jr nz, .bad
    inc hl
    inc de
    djnz .loop
    ret                          ; CF=0 from the last equal compare
.bad:
    scf
    ret

; A validated BAK is already resident. Best-effort repair keeps BAK on any
; failure and moves it to FINAL only after the invalid/missing FINAL is removed.
repair_backup:
    cp 2
    jr z, .unlink_rel
    ld hl, payload_path_abs
    ld a, BIN_PATH_DRIVE
    jr .unlink
.unlink_rel:
    ld hl, payload_path_rel
    ld a, '*'
.unlink:
    push hl : pop ix
    ld iy, #5C3A
    rst #8 : db ESX_UNLINK

    ld a, (backup_mode)
    cp 2
    jr z, .rename_rel
    ld hl, payload_backup_abs
    ld de, payload_path_abs
    ld a, BIN_PATH_DRIVE
    jr .rename
.rename_rel:
    ld hl, payload_backup_rel
    ld de, payload_path_rel
    ld a, '*'
.rename:
    push hl : pop ix
    ld iy, #5C3A
    rst #8 : db ESX_RENAME
    ret

open_payload:
    push hl
    pop ix
    ld b, FA_READ
    ld iy, #5C3A
    rst #8 : db ESX_FOPEN
    ret

read_error:
    call close_payload
    ld hl, msg_read
    jr load_failed

close_payload:
    ld iy, #5C3A
    ld a, (handle)
    rst #8 : db ESX_FCLOSE
    ret

open_error:
    ld hl, msg_open
    jr load_failed

verify_open_error:
    call close_payload
verify_error:
    ld hl, msg_bad
    jr load_failed

size_error:
    call close_payload
    ld hl, msg_size
load_failed:
    ld a, (backup_mode)
    or a
    jr nz, .msg
    inc a
    ld (backup_mode), a
    ld (read_ptr), hl            ; preserve the primary failure diagnostic
    ld hl, payload_backup_abs
    ld a, BIN_PATH_DRIVE
    call open_payload
    jp nc, open_ok
    ld a, 2                       ; relative fallback on the current drive
    ld (backup_mode), a
    ld hl, payload_backup_rel
    ld a, '*'
    call open_payload
    jp nc, open_ok
    ld hl, (read_ptr)
.msg:
    IFNDEF NEXT_UART
classic_msg_or_refuse:
    ld a, (send_mode)
    or a
    jp nz, send_refused
    ENDIF
print_msg:
    ld iy, #5C3A
.loop:
    ld a, (hl)
    inc hl
    or a
    jr z, .done
    rst #10
    jr .loop
.done:
    IFDEF NEXT_UART
    ld ix, (nextzxos_ix)
    ld iy, (nextzxos_iy)
    ELSE
    ld ix, (classic_ix)
    ENDIF
    ret

payload_path_abs:
    IFDEF NEXT_UART
    db "/DOT/BRZXN.BIN", 0
    ELSE
    db "/BIN/BRZX.BIN", 0
    ENDIF
payload_path_rel = payload_path_abs + 5
payload_backup_abs:
    IFDEF NEXT_UART
    db "/DOT/BRZXN.BAK", 0
    ELSE
    db "/BIN/BRZX.BAK", 0
    ENDIF
payload_backup_rel = payload_backup_abs + 5
payload_sig:
    IFDEF NEXT_UART
    db "BRN1"
    ELSE
    db "BRX1"
    ENDIF
msg_open:
    IFDEF NEXT_UART
    db 13, "Open BRZXN.BIN fail", 13, 0
    ELSE
    db 13, "Open BRZX.BIN fail", 13, 0
    ENDIF
msg_read:
    IFDEF NEXT_UART
    db 13, "Read BRZXN.BIN fail", 13, 0
    ELSE
    db 13, "Read BRZX.BIN fail", 13, 0
    ENDIF
msg_bad:
    IFDEF NEXT_UART
    db 13, "Bad BRZXN.BIN load", 13, 0
    ELSE
    db 13, "Bad BRZX.BIN load", 13, 0
    ENDIF
msg_size:
    IFDEF NEXT_UART
    db 13, "Bad BRZXN.BIN size", 13, 0
    ELSE
    db 13, "Bad BRZX.BIN size", 13, 0
    ENDIF
handle:
    db 0
read_ptr:
    dw 0
backup_mode:
    db 0
msg_drive: db 13, "DIR ERR - drive", 13, 0
    IFDEF NEXT_UART
args_quoted: db 0
msg_args_long: db 13, "BRZXN arguments too long", 13, 0
nextzxos_sp:
    dw 0
nextzxos_ix:
    dw 0
nextzxos_iy:
    dw 0
nextzxos_cpu_speed:
    db 0
nextzxos_attr_p:
    db 0
nextzxos_attr_t:
    db 0
nextzxos_bordcr:
    db 0
nextzxos_screen_attr:
    db 0
    include "next_send_runtime.asm"
    include "next_banner.asm"
; CFG is consumed before NextBanner.open replaces its saved palette.
send_host_text = NextBanner.palette_saved
    ds SEND_HOST_MAX + 4 - NextBanner.TM_PALETTE_BYTES
command_line_buffer:
    ds COMMAND_LINE_MAX + 1
    ELSE
msg_args_long: db 13, "BRZX arguments too long", 13, 0

args_quoted: db 0
send_mode: db 0                    ; #FF: -send enters the payload's send section
classic_ix: dw 0
msg_send_ram: db 13, "-send needs RAM 32128-65280 free", 13, 0
msg_send_old: db 13, "Update BRZX.BIN for -send", 13, 0

; CF and HL past the token for "-send" (any case) before a delimiter. Runs
; before the argument copy, which then takes the rest of the line.
dispatch_send:
    ld a, h
    or l
    ret z
    push hl
.skip:
    ld a, (hl)
    cp ' '
    jr nz, .option
    inc hl
    jr .skip
.option:
    cp '-'
    jr nz, .receive
    inc hl
    ld de, send_option
    ld b, 4
.loop:
    ld a, (de)
    xor (hl)
    and #DF
    jr nz, .receive
    inc de
    inc hl
    djnz .loop
    ld a, (hl)
    or a
    jr z, .send
    cp 13
    jr z, .send
    cp ':'
    jr z, .send
    cp ' '
    jr nz, .receive
.send:
    pop de
    scf
    ret
.receive:
    pop hl
    or a
    ret
send_option: db "SEND"

; Sending uses the receiver's RAM SEND_RAM_LOW..SEND_RAM_END and then returns
; to BASIC. Refuse while BASIC data or the caller's stack lies in that range.
check_send_ram:
    ld hl, (23653)                ; STKEND: first byte above BASIC's data
    ld de, SEND_RAM_LOW + 1
    or a
    sbc hl, de
    jr nc, .in_use
    ld hl, 2                      ; the caller's stack, above this return address
    add hl, sp
    ld de, SEND_RAM_END
    or a
    sbc hl, de
    ret nc
.in_use:
    ld hl, msg_send_ram
    scf
    ret

; An older BRZX.BIN is shorter than the signature; RAM there may be stale.
start_send:
    ld hl, (PAYLOAD_ADDR + PAYLOAD_LEN_OFF)
    ld de, SEND_SECTION_ADDR - PAYLOAD_ADDR + SEND_SECTION_SIG_OFF + 4
    or a
    sbc hl, de
    jr c, .old
    ld hl, SEND_SECTION_ADDR + SEND_SECTION_SIG_OFF
    ld de, send_sig
    call match_sig
    jr c, .old
    ld ix, (classic_ix)
    ld hl, command_line_buffer
    jp SEND_SECTION_ADDR
.old:
    ld hl, msg_send_old
; A refused send stops BASIC like a failed one.
send_refused:
    call print_msg
    ld a, 6                       ; esxDOS EIO
    scf
    ret
send_sig: db SEND_MAGIC
    include "next_send_host.asm"
loader_file_end:
command_line_buffer:
    ds COMMAND_LINE_MAX + 1
    ENDIF

    ASSERT $ <= #3C00, "brzx loader exceeds dot command limit! Current: ", $
    IFDEF NEXT_UART
; NextZXOS loads the first 8 KiB and leaves the dot file open after them. The
; payload reads the Layer 2 driver from there (next_l2abi.inc).
        include "next_l2abi.inc"
        ds #4000 - $
        ASSERT $ - text = L2_DRV_FILE_OFFSET
        incbin "next_l2drv.bin"
NEXT_SEND_FILE_OFFSET = $ - text
        disp #8000
        db "BRS1"
        include "next_send_host.asm"
        include "next_send_dialog.asm"
        ASSERT next_send_runtime_end <= #9C00, "Next send runtime leaves less than 1 KiB of private stack!"
        ent
        savebin "brzxn", text, NEXT_SEND_FILE_OFFSET + next_send_runtime_file_end - #8000
    ELSE
        savebin "brzx", text, loader_file_end - text
    ENDIF
