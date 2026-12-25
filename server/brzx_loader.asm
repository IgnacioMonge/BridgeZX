    device ZXSPECTRUM48

    include "payload_layout.inc"

    org #2000

; .dot loads the payload at #8000 for receiving and for Classic -send, which
; enters the payload's send section after a BASIC RAM check.
; esxDOS .dot size limit is #3C00-#2000 = 7KB. The reloaded payload verifies
; and installs a paired loader before confirming the update.

ESX_FOPEN  = #9A
ESX_FCLOSE = #9B
ESX_FREAD  = #9D
ESX_FSEEK  = #9F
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
    call restore_cpu_speed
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
    or #03
    out (c), a                  ; run loader file I/O, CRC16 and ZX0 at 28 MHz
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
    IFDEF NEXT_UART
    jp exit_print_msg           ; never silently truncate a path
    ELSE
    jp classic_msg_or_refuse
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
    IFDEF NEXT_UART
    jp exit_print_msg
    ELSE
    jp classic_msg_or_refuse
    ENDIF
.args_done:
    xor a
    ld (de), a
    ld (backup_mode), a
    IFDEF NEXT_UART
    call prepare_next_send
    jp c, exit_print_msg
    call prepare_next_send.scan_option
    ld (send_mode), a
    call check_load_sp
    jp c, exit_print_msg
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
    call validate_receive_args
    jp c, print_msg
    call check_load_sp
    jp c, print_msg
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

    call validate_container_header
    jp c, size_error
    ; BC = table_bytes, (hdr_end) = PAYLOAD_HEADER_LEN + table_bytes
    ld hl, PAYLOAD_ADDR + SEC_TABLE_OFF
    ld (read_ptr), hl
    call read_exact
    jp c, read_error
    IFDEF NEXT_UART
    call crc16_init_table
    ENDIF

    xor a
    ld (loaded_mask), a
    ld (loaded_span_cnt), a
    ld a, (send_mode)
    or a
    IFDEF NEXT_UART
    ld bc, (SEC_FLAG_BOOT + SEC_FLAG_RECV) * 256 + (SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_RCV)
    jr z, .mask_ready
    ld bc, (SEC_FLAG_BOOT + SEC_FLAG_SEND) * 256 + (SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_SND)
    ELSE
    ld bc, (SEC_FLAG_BOOT + SEC_FLAG_RECV) * 256 + (SEC_BIT_CORE | SEC_BIT_RCV | SEC_BIT_INIT)
    jr z, .mask_ready
    ld bc, (SEC_FLAG_BOOT + SEC_FLAG_SEND) * 256 + (SEC_BIT_CORE | SEC_BIT_SND)
    ENDIF
.mask_ready:
    ld a, b
    ld (boot_mask), a
    ld a, c
    ld (allowed_mask), a
    ld a, (PAYLOAD_ADDR + SEC_COUNT_OFF)
    ld (sec_left), a
    ld hl, PAYLOAD_ADDR + SEC_TABLE_OFF
    ld (sec_ptr), hl

.sec_loop:
    ld hl, (sec_ptr)
    ld a, (hl)
    ld (sec_id), a
    inc hl
    ld a, (hl)
    ld (sec_flags), a
    inc hl
    ld b, a
    ld a, (boot_mask)
    and b
    jp z, .sec_next

    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (sec_off), de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (sec_disk), de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (sec_addr), de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (sec_raw), de
    ld e, (hl) : inc hl : ld d, (hl)
    ld (sec_crc), de

    ; Validate canonical section ID, non-ZX0 flags, mode allow-mask, and no duplicate ID.
    ld a, (sec_id)
    cp 6
    jp nc, size_error
    ld e, a
    ld d, 0
    ld hl, sec_expected_flags
    add hl, de
    ld a, (sec_flags)
    and ~SEC_FLAG_ZX0
    cp (hl)
    jp nz, size_error
    ld a, (sec_id)
    inc a
    ld b, a
    xor a
    scf
.calc_bit:
    rla
    djnz .calc_bit
    ld (sec_bit), a
    ld hl, allowed_mask
    and (hl)
    jp z, size_error
    ld a, (loaded_mask)
    ld hl, sec_bit
    and (hl)
    jp nz, size_error

    call validate_section_bounds
    jp c, size_error

    ; Reject overlap between [sec_addr, sec_span_end) and prior active [start, raw_end).
    ld a, (loaded_span_cnt)
    cp 4
    jp nc, size_error
    or a
    jr z, .span_append
    ld b, a
    ld hl, loaded_spans
.span_chk:
    push bc
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    push hl
    ld hl, (sec_span_end)
    or a
    sbc hl, de
    pop hl
    jr c, .span_next_skip
    jr z, .span_next_skip
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    push hl
    ex de, hl
    ld de, (sec_addr)
    or a
    sbc hl, de
    pop hl
    jr c, .span_ok
    jr z, .span_ok
    pop bc
    jp size_error
.span_next_skip:
    inc hl
    inc hl
.span_ok:
    pop bc
    djnz .span_chk
.span_append:
    ld a, (loaded_span_cnt)
    add a, a
    add a, a
    ld e, a
    ld d, 0
    ld hl, loaded_spans
    add hl, de
    ld de, (sec_addr)
    ld (hl), e : inc hl : ld (hl), d : inc hl
    ld de, (sec_raw_end)
    ld (hl), e : inc hl : ld (hl), d
    ld hl, loaded_span_cnt
    inc (hl)

    ld a, (sec_id)
    cp SEC_CORE
    jr nz, .not_core
    ; Entry point (#8001..#8002) must lie inside CORE
    ld hl, (PAYLOAD_ADDR + PAYLOAD_ENTRY_OFF)
    ld de, (sec_addr)
    or a
    sbc hl, de
    jp c, size_error
    ld de, (sec_raw)
    or a
    sbc hl, de
    jp nc, size_error
    jr .sec_seek
.not_core:
    IFNDEF NEXT_UART
    cp SEC_SND
    jr nz, .sec_seek
    ld hl, (sec_addr)
    ld (snd_load_addr), hl
    ld hl, (sec_raw)
    ld (snd_raw_size), hl
    ENDIF

.sec_seek:
    ld bc, (sec_disk)
    ld a, b
    or c
    jr z, .sec_crc_check
    ld a, (handle)
    ld bc, 0
    ld de, (sec_off)
    ld l, b                       ; seek from start (dot code: L=0, main RAM: IXL=0)
    ld ix, 0
    ld iy, #5C3A
    rst #8 : db ESX_FSEEK
    jp c, read_error
    ld hl, (sec_stage)
    ld (read_ptr), hl
    ld bc, (sec_disk)
    call read_exact
    jp c, read_error

.sec_crc_check:
    ld hl, (sec_stage)
    ld bc, (sec_disk)
    call crc16_buf
    ld hl, (sec_crc)
    or a
    sbc hl, de
    jp nz, verify_open_error
    ld a, (sec_flags)
    and SEC_FLAG_ZX0
    jr z, .sec_mark
    ld hl, (sec_stage)
    ld de, (sec_addr)
    IFDEF NEXT_UART
    call NextBanner.dzx0_v2
    ELSE
    call dzx0_v2
    ENDIF
    ld hl, (sec_addr)
    ld bc, (sec_raw)
    add hl, bc
    or a
    sbc hl, de
    jp nz, verify_open_error

.sec_mark:
    ld a, (sec_bit)
    ld hl, loaded_mask
    or (hl)
    ld (hl), a

.sec_next:
    ld hl, (sec_ptr)
    ld de, SEC_ENTRY_SIZE
    add hl, de
    ld (sec_ptr), hl
    ld hl, sec_left
    dec (hl)
    jp nz, .sec_loop

    ld a, (send_mode)
    or a
    IFDEF NEXT_UART
    ld b, SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_RCV
    jr z, .req_ready
    ld b, SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_SND
.req_ready:
    ELSE
    ld b, SEC_BIT_CORE | SEC_BIT_RCV | SEC_BIT_INIT
    jr z, .req_ready
    ld b, SEC_BIT_CORE
.req_ready:
    ENDIF
    ld a, (loaded_mask)
    and b
    cp b
    jp nz, size_error

read_done:
    ld iy, #5C3A
    ld a, (handle)
    rst #8 : db ESX_FCLOSE
    call verify_payload
    jp c, verify_error
    IFNDEF NEXT_UART
    ld a, (send_mode)
    or a
    call nz, validate_send_section
    jp c, start_send.old
    ENDIF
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
    ld a, b
    or c                         ; also clears CF
    jr z, .err
    pop hl
    sbc hl, bc
    ret c
    ex de, hl
    ld hl, (read_ptr)
    add hl, bc
    ld (read_ptr), hl
    ld b, d
    ld c, e
    jr .loop
.err:
    pop bc
    scf
    ret

; Validate container section count and total_file_size >= hdr_end.
; Out: CF=0 valid, BC = table_bytes, (hdr_end) = PAYLOAD_HEADER_LEN + table_bytes; CF=1 invalid.
validate_container_header:
    ld a, (PAYLOAD_ADDR + SEC_COUNT_OFF)
    or a
    jr z, .bad
    cp MAX_SECTIONS + 1
    jr nc, .bad
    ; A * 12 (max 96), hdr_end = 27 + A * 12 (max 123 <= 128)
    add a, a
    add a, a
    ld c, a
    add a, a
    add a, c
    ld b, 0
    ld c, a
    add a, PAYLOAD_HEADER_LEN
    ld (hdr_end), a
    ld e, a
    ld d, 0
    ld hl, (PAYLOAD_ADDR + PAYLOAD_LEN_OFF)
    or a
    sbc hl, de
    ret nc
.bad:
    scf
    ret

; Validate one loaded section entry (sec_flags, sec_off, sec_disk, sec_addr, sec_raw)
; and compute sec_stage = load_addr (raw) or load_addr + raw + ZX0_INPLACE_DELTA - disk (ZX0).
; Out: CF=0 valid; CF=1 out of bounds.
validate_section_bounds:
    ld hl, (sec_disk)
    ld de, (sec_raw)
    ld a, (sec_flags)
    and SEC_FLAG_ZX0
    jr nz, .chk_zx0
    or a
    sbc hl, de
    jr nz, .bad
    jr .chk_file
.chk_zx0:
    ld a, h
    or l
    jr z, .bad
    or a
    sbc hl, de
    jr nc, .bad
.chk_file:
    ; File bounds: file_off >= hdr_end and file_off + disk_size <= total_len
    ld hl, (sec_off)
    ld a, (hdr_end)
    ld e, a
    ld d, 0
    or a
    sbc hl, de
    jr c, .bad
    ld hl, (sec_off)
    ld de, (sec_disk)
    add hl, de
    jr c, .bad
    ex de, hl
    ld hl, (PAYLOAD_ADDR + PAYLOAD_LEN_OFF)
    or a
    sbc hl, de
    jr c, .bad
    ; RAM bounds: PAYLOAD_CORE_ADDR <= load_addr and end_bound <= PAYLOAD_ADDR + PAYLOAD_RAM_MAX
    ld hl, (sec_addr)
    ld de, PAYLOAD_CORE_ADDR
    or a
    sbc hl, de
    jr c, .bad
    ld hl, (sec_addr)
    ld de, (sec_raw)
    add hl, de
    jr c, .bad
    ld (sec_raw_end), hl
    ld a, (sec_flags)
    and SEC_FLAG_ZX0
    jr z, .chk_ram_ceil
    ld de, ZX0_INPLACE_DELTA
    add hl, de
    jr c, .bad
.chk_ram_ceil:
    ld (sec_span_end), hl
    ex de, hl
    ld hl, PAYLOAD_ADDR + PAYLOAD_RAM_MAX
    or a
    sbc hl, de
    jr c, .bad
    ex de, hl
    ld de, (sec_disk)
    or a
    sbc hl, de
    ld (sec_stage), hl
    ret
.bad:
    scf
    ret

    IFDEF NEXT_UART
LOADER_CRC_TABLE = #E000
    ASSERT LOADER_CRC_TABLE >= PAYLOAD_ADDR + PAYLOAD_RAM_MAX_NEXT, "Loader CRC table overlaps payload!"

crc16_init_table:
    ld hl, LOADER_CRC_TABLE
.gen_idx:
    ld d, l
    ld e, 0
    ld b, 8
.gen_bits:
    sla e
    rl d
    jr nc, .gen_nopoly
    ld a, d
    xor #10
    ld d, a
    ld a, e
    xor #21
    ld e, a
.gen_nopoly:
    djnz .gen_bits
    ld (hl), e                  ; low[index] at #E000
    inc h
    ld (hl), d                  ; high[index] at #E100
    dec h
    inc l
    jr nz, .gen_idx
    ret

; In:  HL = buffer, BC = byte count
; Out: DE = CRC16-CCITT (init #FFFF), HL = HL + BC, BC = 0; AF clobbered; HL' preserved.
crc16_buf:
    ld de, #FFFF
    ld a, b
    or c
    ret z
    dec bc
    ld a, c
    srl b
    rra
    ld c, b
    inc c
    ld b, a
    inc b
    exx
    push hl
    ld de, #FFFF
    ld a, d
    ld h, high (LOADER_CRC_TABLE + 256)
    jr nc, .odd
    dec h
    exx
.pair:
    xor (hl)
    inc hl
    exx
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
.odd:
    exx
    xor (hl)
    inc hl
    exx
    ld l, a
    ld a, e
    xor (hl)
    dec h
    ld e, (hl)
    exx
    djnz .pair
    dec c
    jp nz, .pair
    exx
    ld b, a
    ld c, e
    pop hl
    push bc
    exx
    pop de
    ret

restore_cpu_speed:
    ld bc, #243B
    ld a, #07
    out (c), a
    ld bc, #253B
    ld a, (nextzxos_cpu_speed)
    out (c), a
    ret
    ELSE
crc16_buf:
    include "crc16_fast.inc"
dzx0_v2:
    include "dzx0_v2.inc"
    ENDIF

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

    IFDEF NEXT_UART
    include "next_rename.inc"
    ENDIF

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
    IFDEF NEXT_UART
    jp rename_on_c
    ELSE
    ld a, BIN_PATH_DRIVE
    jr .rename
    ENDIF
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
    ELSE
exit_print_msg:
    call restore_cpu_speed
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
    db "BRN2"
    ELSE
    db "BRX2"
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
send_mode:
    db 0
boot_mask:
    db 0
hdr_end:
    db 0
sec_left:
    db 0
sec_id:
    db 0
sec_flags:
    db 0
loaded_mask:
    db 0
allowed_mask:
    db 0
sec_bit:
    db 0
loaded_span_cnt:
    db 0
loaded_spans:
    ds 16
sec_raw_end:
    dw 0
sec_span_end:
    dw 0
sec_expected_flags:
    db SEC_FLAG_BOOT, SEC_FLAG_RECV, SEC_FLAG_SEND, SEC_FLAG_RECV, SEC_FLAG_ONDEMAND, SEC_FLAG_BOOT
sec_ptr:
    dw 0
sec_off:
    dw 0
sec_disk:
    dw 0
sec_addr:
    dw 0
sec_raw:
    dw 0
sec_crc:
    dw 0
sec_stage:
    dw 0
    IFNDEF NEXT_UART
snd_load_addr:
    dw 0
snd_raw_size:
    dw 0
    ENDIF
msg_drive: db 13, "DIR ERR - drive", 13, 0
msg_unknown_opt: db 13, "Unknown option", 13, 0
msg_load_sp: db 13, "Stack in load RAM; CLEAR 65367", 13, 0
    IFDEF NEXT_UART
LOAD_SP_SAFE_HI = LOADER_CRC_TABLE + 512 + 64
    ELSE
LOAD_SP_SAFE_HI = PAYLOAD_ADDR + PAYLOAD_RAM_MAX_CLASSIC + 64
    ENDIF
; Reject SP inside PAYLOAD_ADDR-1..LOAD_SP_SAFE_HI-1 before opening the payload.
; CALL #2000 stores the return address at [SP, SP+1], so SP <= #7FFE clears #8000;
; SP >= LOAD_SP_SAFE_HI clears staging RAM.
check_load_sp:
    ld hl, 2
    add hl, sp
    ld de, PAYLOAD_ADDR - 1
    or a
    sbc hl, de
    ccf
    ret nc
    ld de, LOAD_SP_SAFE_HI - (PAYLOAD_ADDR - 1)
    or a
    sbc hl, de
    ret nc
    ld hl, msg_load_sp
    scf
    ret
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

; Reject unknown -* options (leading or after an optional port) before opening
; BRZX.BIN so typos never reach ConfigureServerPort as a folder name.
validate_receive_args:
    ld hl, command_line_buffer
.scan:
    ld a, (hl)
    cp ' '
    jr nz, .token
    inc hl
    jr .scan
.token:
    or a
    ret z
    cp '-'
    jr nz, .positional
    ld de, .opt_unsafe
    call .try_unsafe
    jr z, .scan
.unknown:
    ld hl, msg_unknown_opt
    scf
    ret
.try_unsafe:
    inc hl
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
.positional:
    sub '0'
    cp 10
    jr nc, .ok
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
    jr nz, .ok
.sep:
    inc hl
    ld a, (hl)
    cp ' '
    jr z, .sep
    cp ':'
    jr z, .sep
    cp '-'
    jr z, .unknown
.ok:
    or a
    ret
.opt_unsafe: db "UNSAFE", 0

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

; Verify the loaded Classic -send section carries its BRS2 signature.
; Out: CF=0 valid, CF=1 invalid (call before repair_backup!).
validate_send_section:
    ld a, (loaded_mask)
    and SEC_BIT_SND
    jr z, .bad
    ld hl, (snd_raw_size)
    ld de, SEND_SECTION_SIG_OFF + 4
    or a
    sbc hl, de
    jr c, .bad
    ld hl, (snd_load_addr)
    ld de, SEND_SECTION_SIG_OFF
    add hl, de
    ld de, send_sig
    jp match_sig
.bad:
    scf
    ret

; Enter the validated Classic -send section.
start_send:
    ld ix, (classic_ix)
    ld hl, command_line_buffer
    ld de, (snd_load_addr)
    push de
    ret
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
