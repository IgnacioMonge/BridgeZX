; Standalone NextZXOS dot command; all scratch stays below the #3C00 TSTACK.
; M_DOSVERSION selects the active language, '$' always selects the boot drive.
; Read/compact in RAM, create/verify a separate file, then rename with backup.
    DEVICE ZXSPECTRUMNEXT
    ORG #2000

MAX_CONFIG = 4096
    MACRO ESX function
    ld iy, #5C3A
    rst #8 : db function
    ENDM

start:
    push ix
    push iy
    xor a
    ld (seen), a
    ld (changed), a
    ld (comment), a
    ld (new_config), a
    ld (have_backup), a
    ESX #88                        ; documented ROM language: L first, H second
    jp c, bad_os
    ld a, b
    cp 'N'
    jp nz, bad_os
    ld a, c
    cp 'X'
    jp nz, bad_os
    ; Context-sensitive Browsext.cfg was introduced in NextZXOS 2.07.
    ld a, d                        ; M_DOSVERSION returns BCD major/minor in DE
    cp #02
    jp c, old_os
    jr nz, .version_supported
    ld a, e
    cp #07
    jp c, old_os
.version_supported:
    ld a, l
    call language_char
    jp c, bad_os
    ld (config_language), a
    ld (stage_language), a
    ld (backup_language), a
    ld (previous_language), a
    ld a, h
    call language_char
    jp c, bad_os
    ld (config_language+1), a
    ld (stage_language+1), a
    ld (backup_language+1), a
    ld (previous_language+1), a
    ld hl, msg_target
    call print
    ld hl, config_path
    call print_line

    ld hl, config_path
    call open_read
    jr nc, read_config
    cp 5                           ; only ENOENT permits recovery
    jp nz, io_error
    ld hl, backup_path
    call open_read
    jr c, .no_backup
    call close
    jp c, io_error
    ld hl, backup_path
    ld de, config_path
    call rename
    jp c, recovery_error
    ld hl, msg_recovered
    call print_line
    ld hl, config_path
    call open_read
    jp c, io_error
    jr read_config
.no_backup:
    cp 5
    jp nz, io_error
    ld a, 1
    ld (new_config), a
    ld (changed), a
    ld hl, msg_create
    call print_line
    ld hl, (config_language)
    ld de, 'e'+'n'*256
    or a
    sbc hl, de
    jr z, .empty
    ld hl, english_path
    call open_read
    jr nc, .english
    cp 5
    jp nz, io_error
.empty:
    ld hl, buffer
    ld (source_end), hl
    ld (output_end), hl
    jr prepare
.english:
    ld hl, msg_english
    call print_line
read_config:
    ld hl, buffer
    ld de, MAX_CONFIG + 1          ; DE = remaining buffer capacity
.loop:
    ld a, d
    or e
    jr z, .close_check             ; read MAX_CONFIG + 1 bytes -> too_large
    push hl
    push de
    ld b, d
    ld c, e
    call read                      ; BC = bytes read, CF = error
    pop hl                         ; HL = previous remaining
    pop de                         ; DE = previous buffer pointer
    jr c, .read_err
    ld a, b
    or c
    jr z, .eof
    or a
    sbc hl, bc
    jr c, .read_err
    ex de, hl                      ; HL = previous ptr, DE = new remaining
    add hl, bc
    jr .loop
.read_err:
    call close
    jp io_error
.eof:
    ex de, hl
.close_check:
    push hl
    call close
    pop hl
    jp c, io_error
    ld (source_end), hl
    ld de, buffer
    ld (output_end), de
    or a
    sbc hl, de
    ld de, MAX_CONFIG + 1
    or a
    sbc hl, de
    jp nc, too_large
prepare:
    call transform
    ld hl, (output_end)
    ld de, buffer
    or a
    sbc hl, de
    ld (output_size), hl
    ld de, MAX_CONFIG
    or a
    sbc hl, de
    jp c, .size_ok
    jp nz, too_large
.size_ok:
    ld a, (changed)
    or a
    jp z, already_installed

    ; Never truncate the source or an interrupted staged file. Keep two backups.
    ld hl, backup_path
    call open_read
    jr c, .backup_absent
    call close
    jp c, io_error
    ld a, 1
    ld (have_backup), a
    jr .stage
.backup_absent:
    cp 5
    jp nz, io_error
.stage:
    ld hl, stage_path
    ld b, #06                      ; write + create NEW, never truncate
    call open
    jp c, stage_error
    ld bc, (output_size)
    ld hl, buffer
    push hl
    pop ix
    ld a, (handle)
    ESX #9E
    ld hl, (output_size)
    jr c, .write_done
    or a
    sbc hl, bc
    scf
    jr nz, .write_done
    or a
.write_done:
    push af
    call close
    pop de
    jr c, .staged_failed
    bit 0, e
    jr nz, .staged_failed
    call verify_stage
    jr c, .staged_failed
    ld a, (new_config)
    or a
    jr nz, .promote_new
    ld a, (have_backup)
    or a
    jr z, .backup_current
    ld hl, previous_path
    call unlink
    jr nc, .rotate_backup
    cp 5
    jr nz, .staged_failed
.rotate_backup:
    ld hl, backup_path
    ld de, previous_path
    call rename
    jr c, .staged_failed
.backup_current:
    ld hl, config_path
    ld de, backup_path
    call rename
    jr c, .staged_failed
.promote_new:
    ld hl, stage_path
    ld de, config_path
    call rename
    jr nc, .installed
    ld a, (new_config)
    or a
    jr nz, .staged_failed
    ld hl, backup_path
    ld de, config_path
    call rename                    ; on failure next invocation retries recovery
    jr nc, .staged_failed
    ld hl, stage_path
    call unlink
    jp recovery_error
.staged_failed:
    ld hl, stage_path
    call unlink                    ; this invocation created it; original retained
    jp io_error
.installed:
    ld hl, msg_installed
    call print_line
    ld a, (new_config)
    or a
    jr nz, success
    ld hl, msg_backup
    call print
    ld hl, backup_path
    call print_line
    jr success

already_installed:
    ld hl, msg_already
    call print_line
success:
    pop iy
    pop ix
    xor a
    ret

language_char:
    cp 'a'
    ret c
    cp 'z'+1
    ccf
    ret

; Compact complete unrelated records in place, retaining every original byte.
; Only executable .brzxn -send/-select and legacy .brzxns records are replaced.
transform:
    ld hl, buffer
.line:
    call at_end
    jp z, .append
    ld (line_start), hl
.leading:
    call at_end
    jr z, .text_end
    ld a, (hl)
    cp ' '
    jr z, .whitespace
    cp 9
    jr nz, .comment_check
.whitespace:
    inc hl
    jr .leading
.comment_check:
    cp '#'
    jr z, .comment
    cp ';'
    jr nz, .scan
.comment:
    ld a, 1
    ld (comment), a
.scan:
    call at_end
    jr z, .text_end
    ld a, (hl)
    cp 13
    jr z, .text_end
    cp 10
    jr z, .text_end
    inc hl
    jr .scan
.text_end:
    ld (text_end), hl
    call at_end
    jr z, .next
    ld a, (hl)
    inc hl
    cp 13
    jr nz, .next
    call at_end
    jr z, .next
    ld a, (hl)
    cp 10
    jr nz, .next
    inc hl
.next:
    ld (next_line), hl
    ld a, (comment)
    or a
    jr nz, .keep
    ld hl, (line_start)
    call bridge_record
    jr nc, .keep
    ld hl, (line_start)
    ld de, action_send
    ld a, 1
    call canonical
    jr z, .keep
    ld hl, (line_start)
    ld de, action_select
    ld a, 2
    call canonical
    jr z, .keep
    ld a, 1
    ld (changed), a
    jr .advance
.keep:
    ld hl, (next_line)
    ld de, (line_start)
    or a
    sbc hl, de
    push hl
    pop bc
    ex de, hl
    ld de, (output_end)
    ldir
    ld (output_end), de
.advance:
    xor a
    ld (comment), a
    ld hl, (next_line)
    jp .line
.append:
    ld de, (output_end)
    ld a, (seen)
    bit 0, a
    ld hl, action_send
    call z, append_action
    ld a, (seen)
    bit 1, a
    ld hl, action_select
    call z, append_action
    ld (output_end), de
    ret

; Z only for the first exact canonical record; duplicate records are removed.
canonical:
    ld (candidate), a
    ld a, (seen)
    ld b, a
    ld a, (candidate)
    and b
    jr nz, .different
.compare:
    ld a, (de)
    or a
    jr z, .end
    ld b, a
    call char
    jr c, .different
    cp b
    jr nz, .different
    inc de
    jr .compare
.end:
    call char
    jr nc, .different
    ld a, (candidate)
    ld b, a
    ld a, (seen)
    or b
    ld (seen), a
    xor a
    ret
.different:
    ld a, 1
    or a
    ret

append_action:
    ld a, 1
    ld (changed), a
    push hl
    ld hl, buffer
    or a
    sbc hl, de
    pop hl
    jr z, .copy
    dec de
    ld a, (de)
    inc de
    cp 10
    jr z, .copy
    cp 13
    jr z, .copy
    ld a, 13
    ld (de), a
    inc de
    ld a, 10
    ld (de), a
    inc de
.copy:
    ld a, (hl)
    or a
    jr z, .newline
    ld (de), a
    inc hl
    inc de
    jr .copy
.newline:
    ld a, 13
    ld (de), a
    inc de
    ld a, 10
    ld (de), a
    inc de
    ret

; CF identifies our command, never the menu label or an unrelated action.
bridge_record:
.separator:
    call char
    jr c, .no
    cp '<'
    jr nz, .separator
.space:
    call char
    jr c, .no
    cp ' '
    jr z, .space
    cp 9
    jr z, .space
    dec hl
    ld de, command
    call match
    jr c, .no
    call char
    jr c, .no
    cp 's'
    jr z, .legacy
    cp 'S'
    jr nz, .option_space
.legacy:
    call char                      ; old .brzxns sender
    jr c, .yes
    cp ' '
    jr z, .yes
    cp 9
    jr z, .yes
    jr .no
.option_space:
    cp ' '
    jr z, .option
    cp 9
    jr nz, .no
.option:
    call char
    jr c, .no
    cp ' '
    jr z, .option
    cp 9
    jr z, .option
    dec hl
    push hl
    ld de, option_send
    call match
    pop hl
    jr nc, .send
    ld de, option_select
    call match
    jr c, .no
    jr .boundary
.send:
    ld de, option_send
    call match
.boundary:
    call char
    jr c, .yes
    cp ' '
    jr z, .yes
    cp 9
    jr z, .yes
.no:
    or a
    ret
.yes:
    ; Historic browser entries pass the selected item, not a user's fixed file.
    ld hl, (text_end)
.trim:
    dec hl
    ld a, (hl)
    cp ' '
    jr z, .trim
    cp 9
    jr z, .trim
    cp '"'
    jr nz, .no
    dec hl
    ld a, (hl)
    cp '|'
    jr nz, .no
    dec hl
    ld a, (hl)
    cp '"'
    jr nz, .no
    dec hl
    ld a, (hl)
    cp ' '
    jr z, .selected
    cp 9
    jr nz, .no
.selected:
    scf
    ret

; Case insensitive ASCII token, bounded by the current record's text end.
match:
    ld a, (de)
    or a
    ret z
    ld b, a
    call char
    ret c
    or #20
    cp b
    scf
    ret nz
    inc de
    jr match

; Next record byte in A, CF=end. BC and DE preserved.
char:
    push bc
    push hl
    ld bc, (text_end)
    or a
    sbc hl, bc
    pop hl
    pop bc
    scf
    ret z
    ld a, (hl)
    inc hl
    or a
    ret

at_end:
    push bc
    push hl
    ld bc, (source_end)
    or a
    sbc hl, bc
    pop hl
    pop bc
    ret

; Verify the entire staged file including EOF before any rename of the source.
verify_stage:
    ld hl, stage_path
    call open_read
    ret c
    ld hl, buffer
    ld (verify_pointer), hl
    ld hl, (output_size)
    ld (remaining), hl
.chunk:
    ld hl, (remaining)
    ld bc, 256
    ld a, h
    or a
    jr nz, .read
    ld b, h
    ld c, l
    inc bc                         ; the final read must also see EOF
.read:
    ld hl, scratch
    call read
    jr c, .failed
    ld a, b
    or c
    jr z, .eof
    ld hl, (remaining)
    or a
    sbc hl, bc
    jr c, .failed
    ld (remaining), hl
    ld hl, scratch
    ld de, (verify_pointer)
.compare:
    ld a, (de)
    cp (hl)
    jr nz, .failed
    inc hl
    inc de
    dec bc
    ld a, b
    or c
    jr nz, .compare
    ld (verify_pointer), de
    jr .chunk
.eof:
    ld hl, (remaining)
    ld a, h
    or l
    jr nz, .failed
    jp close
.failed:
    call close
    scf
    ret

open_read:
    ld b, 1
open:
    push hl
    pop ix
    ld a, '$'
    ESX #9A
    ld (handle), a
    ret
read:
    push hl
    pop ix
    ld a, (handle)
    ESX #9D
    ret
close:
    ld a, (handle)
    ESX #9B
    ret
rename:
    push hl
    pop ix
    ld a, '$'
    ESX #B0
    ret
unlink:
    push hl
    pop ix
    ld a, '$'
    ESX #AD
    ret

bad_os:
    ld hl, msg_os
    jr error
old_os:
    ld hl, msg_old_os
    jr error
too_large:
    ld hl, msg_large
    jr error
stage_error:
    ld hl, msg_stage
    call print_line
    ld hl, stage_path
    jr error
recovery_error:
    ld hl, msg_recovery
    call print_line
    ld hl, backup_path
    jr error
io_error:
    ld hl, msg_io
error:
    call print_line
    pop iy
    pop ix
    xor a                          ; message already displayed; normal BASIC return
    ret
print_line:
    call print
    ld a, 13
    ld iy, #5C3A
    rst #10
    ret
print:
    ld a, (hl)
    or a
    ret z
    push hl
    ld iy, #5C3A
    rst #10
    pop hl
    inc hl
    jr print

command: db '.brzxn', 0
option_send: db '-send', 0
option_select: db '-select', 0
action_send: db 'seNd to PC::<.brzxn -send "|"', 0
action_select: db 'Filter...:d:<.brzxn -select "|"', 0
config_path: db '/NEXTZXOS/'
config_language: db 'enBrowsext.cfg', 0
english_path: db '/NEXTZXOS/enBrowsext.cfg', 0
stage_path: db '/NEXTZXOS/'
stage_language: db 'enBrowsext.brzx-new', 0
backup_path: db '/NEXTZXOS/'
backup_language: db 'enBrowsext.brzx-bak', 0
previous_path: db '/NEXTZXOS/'
previous_language: db 'enBrowsext.brzx-prev', 0
msg_target: db 'Menu: ', 0
msg_installed: db 'BridgeZX browser actions installed.', 13, 'Reopen the browser to reload its menu.', 0
msg_backup: db 'Original backup: ', 0
msg_already: db 'BridgeZX browser actions already installed.', 0
msg_os: db 'Needs NextZXOS with a valid ROM language.', 0
msg_old_os: db 'Browser actions need NextZXOS 2.07 or newer.', 0
msg_create: db 'Active menu absent; creating the named file.', 0
msg_english: db 'Using existing enBrowsext.cfg as the base;', 13, 'the English file remains unchanged.', 0
msg_large: db 'Menu with actions exceeds 4096 bytes;', 13, 'no changes.', 0
msg_stage: db 'Cannot create stage. Check free space/write', 13, 'access; remove stale stage only after checking:', 0
msg_io: db 'Menu I/O/verification failed; not installed.', 0
msg_recovered: db 'Recovered original menu from backup.', 0
msg_recovery: db 'Rename failed; original is in backup.', 13, 'Restore it to the named menu, or rerun:', 0
handle: db 0
seen: db 0
changed: db 0
candidate: db 0
comment: db 0
new_config: db 0
have_backup: db 0
source_end: dw 0
output_end: dw 0
output_size: dw 0
line_start: dw 0
text_end: dw 0
next_line: dw 0
verify_pointer: dw 0
remaining: dw 0
binary_end:
scratch: ds 256
buffer: ds MAX_CONFIG+128
    ASSERT $ <= #3C00
    SAVEBIN 'brzxmenu', start, binary_end-start
