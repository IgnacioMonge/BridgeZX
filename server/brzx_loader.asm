    device ZXSPECTRUM48

    include "payload_layout.inc"

    org #2000

; Small .dot stub: loads /BIN/BRZX.BIN (server payload) to #8000 and jumps.
; esxDOS .dot size limit is #3C00-#2000 = 7KB; the server is ~10KB so it
; cannot be a single fat .dot. Autoupdate replaces BRZX.BIN safely.

ESX_FOPEN  = #9A
ESX_FCLOSE = #9B
ESX_FREAD  = #9D
ESX_UNLINK = #AD
ESX_RENAME = #B0
FA_READ    = #01
COMMAND_LINE_MAX = 127
    IFDEF NEXT_UART
BIN_PATH_DRIVE = '$'
    ELSE
BIN_PATH_DRIVE = '*'
    ENDIF


text:
    jp start

    IFDEF NEXT_UART
; Payloads replace their stack and interrupt mode. Keep this return path in
; the resident loader so warm payload updates can still leave the dot command.
nextzxos_return:
    di
    ld iy, #5C3A
    ld sp, (nextzxos_sp)
    im 1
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
    xor a
    ei
    ret
    ASSERT nextzxos_return = NEXTZXOS_RETURN_ADDR
    ENDIF

start:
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
    ld b, COMMAND_LINE_MAX
.copy_args:
    ld a, (hl)
    or a
    jr z, .args_done
    cp 13
    jr z, .args_done
    ld (de), a
    inc hl
    inc de
    djnz .copy_args
.args_done:
    xor a
    ld (de), a
    ld (backup_mode), a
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
    or a
    sbc hl, de
    ld a, h
    or l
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
    ld iy, #5C3A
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
    or e
    jr z, .err
    pop hl
    or a
    sbc hl, de
    jr c, .bad_len
    push hl
    ld hl, (read_ptr)
    add hl, de
    ld (read_ptr), hl
    pop hl
    push hl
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
.check_max:
    push hl
    ld de, PAYLOAD_MAX
    or a
    sbc hl, de
    pop hl
    jr c, .ok
    jr z, .ok
    jr .bad
.ok:
    push hl
    ld de, PAYLOAD_ADDR
    add hl, de
    dec hl
    ld de, (PAYLOAD_ADDR + PAYLOAD_ENTRY_OFF)
    or a
    sbc hl, de
    jr c, .entry_bad
    ex de, hl
    ld de, PAYLOAD_ADDR + PAYLOAD_HEADER_LEN
    or a
    sbc hl, de
    jr c, .entry_bad
    pop hl
    or a
    ret
.entry_bad:
    pop hl
    jr .bad
.bad:
    scf
    ret

verify_payload:
    ld a, (PAYLOAD_ADDR)
    cp PAYLOAD_JP_OPCODE
    jr nz, .bad
    ld hl, PAYLOAD_ADDR + PAYLOAD_SIG_OFF
    ld de, payload_sig
    ld b, 4
.loop:
    ld a, (de)
    cp (hl)
    jr nz, .bad
    inc hl
    inc de
    djnz .loop
    or a
    ret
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
    jr nz, print_msg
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
    IFDEF NEXT_UART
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
    ENDIF
command_line_buffer:
    ds COMMAND_LINE_MAX + 1

    ASSERT $ <= #3C00, "brzx loader exceeds dot command limit! Current: ", $
    IFDEF NEXT_UART
        savebin "brzxn", text, $ - text
    ELSE
        savebin "brzx", text, $ - text
    ENDIF
