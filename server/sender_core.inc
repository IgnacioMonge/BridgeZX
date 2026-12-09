; Shared ZX -> PC LAIN sender, embedded in both BridgeZX payloads (and the
; legacy BRZXNS test fixture).
; Syntax: .brzx -send [HOST [PORT]] "FILE|DIR" / .brzxn -send [HOST [PORT]] "FILE|DIR"
; PORT defaults to 6144 when the token after HOST is the last one.
;
; The ESP must run compatible ESP-AT firmware, already be associated with the
; WLAN, and answer AT commands at 115200 baud; the Next payload may first
; recover a silent ESP with the receiver's GPIO reset. This command selects
; active, single-link client mode and leaves the listener stopped on return.
; Classic stays at 115200. The Next payload sends at 2 Mbaud, returns to 115200
; on exit, and stays at 115200 when the ESP refuses the switch.

ESX_FOPEN  = #9A
ESX_FCLOSE = #9B
ESX_FREAD  = #9D
FA_READ    = #01
ESX_FOPENDIR = #A3
ESX_FREADDIR = #A4
ESX_FSTAT = #AC

TX_BUFFER_SIZE = 2048
HOST_MAX = 127
PATH_MAX = 255
NAME_MAX = 127
LINE_MAX = 15
COMMAND_BUF_SIZE = 160
; A subfolder adds at least "x/" to a wire name of at most NAME_MAX bytes.
DIR_DEPTH_MAX = NAME_MAX / 2
DIR_STACK_SIZE = DIR_DEPTH_MAX * 2
WALK_SAVE_SIZE = 4 + PATH_MAX + 1 + DIR_STACK_SIZE ; dir_len..dir_index, path_buf, dir_stack
READ_TIMEOUT_FRAMES = 500
RECEIPT_TIMEOUT_FRAMES = 1500      ; the computer syncs and publishes before replying
CONNECT_TIMEOUT_FRAMES = 1500      ; outlasts the ESP's own connect attempt
CONNECT_WAIT_FRAMES = 3000         ; redial a computer that is not listening yet
READ_BYTE_BUDGET = 16384
SCR_CT = #5C8C

    IFNDEF EMBEDDED_SENDER
text:
    jp Sender.start
    ENDIF

    module Sender

start:
    IFDEF EMBEDDED_SENDER
    IFDEF NEXT_UART
    ; Send replaces the listener. Stop capture and discard any unread bytes
    ; before saving SP/IX/IY or parse_args writes into CAP_BASE.
    di
    push hl
    call Uart.capReset
    pop hl
    ENDIF
    ENDIF
    ld (saved_sp), sp
    ld (saved_ix), ix
    ld (saved_iy), iy
    ei
    push hl
    ld hl, zero_start
    ld b, zero_end - zero_start
    xor a
.zero:
    ld (hl), a
    inc hl
    djnz .zero
    IFDEF EMBEDDED_SENDER
    IFNDEF NEXT_UART
    ld hl, dir_depth
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    ENDIF
    ENDIF
    pop hl

    call parse_args
    jr c, .usage
    call CrcInitTable
    IFDEF EMBEDDED_SENDER
    call UI.SendInit
    ENDIF
    ld a, (directory_mode)
    or a
    jr nz, .directory
    call source_is_directory
    IFDEF NEXT_UART
        jr nc, .source_type
        cp 7                       ; NextZXOS F_STAT rejects directories as EINVAL
        jr z, .directory           ; F_OPENDIR must still confirm it is a directory
        jr .source_error
.source_type:
    ELSE
        jr c, .source_error
    ENDIF
    jr nz, .directory
    call validate_leaf             ; only files have a wire name; directories stay local
    ld hl, msg_dir_name
    jr c, .failed
    IFDEF EMBEDDED_SENDER
    call send_single
    ELSE
    call send_path
    ENDIF
    jr .restore

.directory:
    call open_directory
    jr c, .dir_open_error
    IFDEF EMBEDDED_SENDER
    call send_directory
    jr .restore
    ELSE
.next:
    call next_directory_file
    jr c, .dir_read_error
    or a
    jr z, .directory_done
    ld a, 1
    ld (any_file), a
    call send_path
    or a
    jr nz, .restore
    jr .next
.directory_done:
    ld hl, msg_dir_done
    ld a, (any_file)
    or a
    jr nz, .directory_result
    ld hl, msg_dir_empty
.directory_result:
    call print_z
    xor a
    ld (exit_code), a
    jr .restore
    ENDIF

.source_error:
    ld hl, msg_open
    jr .failed
.dir_open_error:
    ld hl, msg_dir_open
    jr .failed
.dir_read_error:
    ld hl, (result_msg)
    jr .failed
.usage:
    ld hl, (result_msg)
.failed:
    ld a, 1
    ld (exit_code), a
    call print_z
.restore:
    call close_file
    call close_socket
    IFDEF EMBEDDED_SENDER
    IFDEF NEXT_UART
    call Wifi.Normalize115200
    ENDIF
    ENDIF
    call close_directory
    ld a, (exit_code)
    ld sp, (saved_sp)
    ld ix, (saved_ix)
    ld iy, (saved_iy)
    ei
    ret

send_path:
    IFDEF EMBEDDED_SENDER
    call reset_ack_state
    ld (file_open), a
    ELSE
    xor a
    ld (file_open), a
    ld (socket_open), a
    ld (pending_ack), a
    ld (ack_count), a
    ld (delivery_possible), a
    ENDIF
    IFDEF EMBEDDED_SENDER
    call UI.SendFile
    call open_file
    jr c, .open_error
    ELSE
    call open_file
    push af
    ld hl, msg_file
    call print_z
    ld hl, (leaf_ptr)
    call print_z
    ld a, 13
    call print_char
    pop af
    jr c, .open_error
    ENDIF
    call stat_size
    jr c, .failed
    IFNDEF EMBEDDED_SENDER
    call setup_esp
    jr c, .network_error
    ENDIF
    call check_cancel             ; the header alone can publish an empty file
    jr z, .cancelled
    IFDEF EMBEDDED_SENDER
    call UI.SendBegin
    ELSE
    ld hl, msg_sending
    call print_z
    ENDIF
    ; One pass: the file's CRC follows its data, and the header says so.
    ld hl, 0
    ld (file_crc), hl
    call BuildHeader
    ld a, 'T'
    ld (tx_buffer + 11), a
    call send_block
    jr c, .send_error
    call send_file
    jr c, .done
    IFNDEF EMBEDDED_SENDER
    call close_file
    ld hl, msg_waiting
    call print_z
    ENDIF
    call wait_receipt
    jr c, .ack_error
    ld hl, msg_ok
    xor a
    jr .finish

.open_error:
    ld hl, msg_open
    jr .failed
    IFNDEF EMBEDDED_SENDER
.network_error:
    ld hl, (network_message)
    jr .cancel_override
    ENDIF
.send_error:
    call classify_send_failure
    jr .finish
    IFNDEF EMBEDDED_SENDER
.cancel_override:
    ld a, (cancelled)
    or a
    jr z, .failed
    ENDIF
.cancelled:
    ld hl, msg_cancel
    jr .failed
.ack_error:
    ld a, (pending_ack)
    cp 2
    ld hl, msg_remote
    jr z, .failed
    ld hl, msg_unknown
.failed:
    ld a, 1
.finish:
    ld (exit_code), a
    ld (result_msg), hl
.done:
    call close_file
    IFNDEF EMBEDDED_SENDER
    call close_socket
    ENDIF
    ld hl, (result_msg)
    IFDEF EMBEDDED_SENDER
    call UI.SendResult
    ELSE
    call print_z
    ENDIF
    ld a, (exit_code)
    ret

; ---------------------------------------------------------------------------
; Arguments
; ---------------------------------------------------------------------------

parse_args:
    ld a, h
    or l
    jp z, .bad
    call skip_spaces
    ld de, host_buf
    ld b, HOST_MAX
.host:
    ld a, (hl)
    call is_end
    jp z, .bad
    cp ' '
    jr z, .host_done
    call valid_host_char
    jp c, .bad
    ld (de), a
    inc de
    inc hl
    djnz .host
    ld a, (hl)
    cp ' '
    jp nz, .bad
.host_done:
    xor a
    ld (de), a
    call skip_spaces
    ld (token_ptr), hl
    ; 1-5 digits followed by another token are the port; a digit-only last
    ; token is the path (a file named 1942) and the port defaults to 6144.
    ld de, port_buf
    ld b, 5
    ld a, (hl)
    cp '1'
    jr c, .default_port
    cp '9' + 1
    jr nc, .default_port
.port:
    ld a, (hl)
    cp '0'
    jr c, .port_end
    cp '9' + 1
    jr nc, .port_end
    ld (de), a
    inc de
    inc hl
    djnz .port
.port_end:
    ld a, (hl)
    cp ' '
    jr nz, .default_port
    xor a
    ld (de), a
    call skip_spaces
    call is_end
    jr z, .default_port
    inc b
    dec b                         ; B = 5 - digits; only five digits can exceed 65535
    jr nz, .path
    push hl
    ld hl, port_buf
    call SendEndpoint.validate_port_max
    pop hl
    jr c, .bad
    jr .path
.default_port:
    ld hl, default_port
    ld de, port_buf
    ld bc, 5
    ldir
    ld hl, (token_ptr)
.path:
    ld de, path_buf
    ld c, 0
    ld a, (hl)
    cp '"'
    jr nz, .plain_path
    inc hl
.quoted_path:
    ld a, (hl)
    or a
    jr z, .bad
    cp 13
    jr z, .bad
    cp '"'
    jr z, .quoted_done
    call copy_path_char
    jr c, .bad
    jr .quoted_path
.quoted_done:
    inc hl
    jr .plain_done
.plain_path:
    ld a, (hl)
    call is_delimiter
    jr z, .plain_done
    call copy_path_char
    jr c, .bad
    jr .plain_path
.plain_done:
    call skip_spaces
    call is_end
    jr nz, .bad
.path_done:
    ld a, c
    or a
    jr z, .bad
    xor a
    ld (de), a
    IFDEF EMBEDDED_SENDER
    ld hl, path_buf
    ld de, selection_mask
    IFDEF NEXT_UART
    call L2.Far
    db L2E_SPLIT_SELECTION
    ELSE
    call split_selection
    ENDIF
    jr c, .bad
    ld (directory_mode), a
    dec a                         ; STAT/literal directory recurse; shallow=0
    ld (selection_recursive), a
    ld a, b
    ld (path_len), a
    ld (dir_len), a
    or a
    ret
    ELSE
    ld (directory_mode), a
    ld a, c
    ld (path_len), a
    ex de, hl
    dec hl                        ; last path byte; C = path length
    ld a, (hl)
    cp '/'
    jr z, .directory
    cp #5C
    jr z, .directory
    or a
    ret
.directory:
    ld (hl), '/'                   ; wire folder names use '/' only
    ld a, (path_len)
    ld (dir_len), a
    ld a, 1
    ld (directory_mode), a
    or a
    ret
    ENDIF
.bad:
    ld hl, msg_usage
    ld (result_msg), hl
    scf
    ret

    IFDEF EMBEDDED_SENDER
; Filter the raw directory leaf before copy_entry validates/maps its name.
selection_matches:
    ld hl, selection_mask
    ld a, (hl)
    or a
    ret z                         ; ordinary directories need no far call
    ld de, tx_buffer + 1
    IFDEF NEXT_UART
    call L2.Far
    db L2E_MATCH_SELECTION
    ret
    ELSE
    jp match_selection
    ENDIF

    IFNDEF NEXT_UART
    include "send_selection.inc"
    ENDIF
    ENDIF

copy_path_char:
    ld a, c
    cp PATH_MAX
    jr z, .full
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    inc c
    or a
    ret
.full:
    scf
    ret

skip_spaces:
    ld a, (hl)
    cp ' '
    ret nz
    inc hl
    jr skip_spaces

is_delimiter:
    cp ' '
    ret z
is_end:
    or a
    ret z
    cp 13
    ret z
    cp ':'
    ret

    include "send_endpoint.inc"
valid_host_char = SendEndpoint.valid_host_char

validate_leaf:
    ld hl, path_buf
    ld (leaf_ptr), hl
    ld a, (path_len)
    ld b, a
.scan:
    ld a, (hl)
    inc hl
    cp '/'
    jr z, .new_leaf
    cp #5C
    jr nz, .next
.new_leaf:
    ld (leaf_ptr), hl
.next:
    djnz .scan
    ld de, (leaf_ptr)
    or a
    sbc hl, de
    ld a, h
    or a
    jr nz, .bad
    ld a, l
    or a
    jr z, .bad
    cp NAME_MAX + 1
    jr nc, .bad
    ld (name_len), a
    ld b, a
    ex de, hl
    IFDEF EMBEDDED_SENDER
        IFDEF NEXT_UART
            DEFINE SENDER_USE_BP_CHAR_OK
        ENDIF
    ENDIF
.name:
    ld a, (hl)
    IFDEF SENDER_USE_BP_CHAR_OK
    call EsxDOS.buildPathBuf.bp_char_ok
    jr c, .bad
    ELSE
    cp 32
    jr c, .bad                    ; control bytes
    IFDEF NEXT_UART
    cp 127
    jr nc, .bad                   ; the wire leaf is printable ASCII only
    cp '?'
    jr z, .bad
    ENDIF                         ; Classic: wire_leaf maps these after F_OPEN
    cp ':'
    jr z, .bad
    cp '*'
    jr z, .bad
    cp '"'
    jr z, .bad
    cp '<'
    jr z, .bad
    cp '>'
    jr z, .bad
    cp '|'
    jr z, .bad
    ENDIF
    inc hl
    djnz .name
    dec hl
    ld a, (hl)
    cp ' '
    jr z, .bad
    cp '.'
    jr z, .bad                    ; ".", ".." and Windows-rejected trailing dots
    or a
    ret
.bad:
    scf
    ret

    IFDEF EMBEDDED_SENDER
; The wire name is path_buf from wire_base: the sent folder's own name, its
; subfolders and the leaf, so the PC rebuilds the tree.
; Out: leaf_ptr, name_len; CF=1 with result_msg set over NAME_MAX.
    IFNDEF NEXT_UART
; esxDOS 0.9.0 LFN returns Latin-1 bytes, or '?' for UCS-2 outside Latin-1.
; F_STAT/F_OPEN need those bytes in path_buf; the manifest and header use the
; printable ASCII copy in wire_buf, so the wire contract is unchanged.
; F_OPEN ignores ASCII case, so a '?' leaf may open an earlier entry that
; differs only in case. Lower-casing such a leaf makes both wire names equal,
; and the PC then refuses the second one even on a case-sensitive folder.
; Folder names keep their case; only the leaf is lower-cased.
    ENDIF
wire_leaf:
    ld a, (wire_base)
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ld a, (path_len)
    sub e
    cp NAME_MAX + 1
    jr nc, .long
    ld (name_len), a
    IFDEF NEXT_UART
    ld (leaf_ptr), hl              ; Next sends its ASCII names as stored
    or a
    ret
    ELSE
    ld c, a
    ld b, d
    ld de, wire_buf
    ld (leaf_ptr), de
    ldir
    xor a
    ld (de), a
    ld a, (dir_len)
    ld hl, wire_base
    sub (hl)
    ld e, a
    ld d, b
    ld hl, wire_buf
    add hl, de                     ; the leaf inside wire_buf
    push hl
.scan:
    ld a, (hl)
    inc hl
    or a
    jr z, .scanned
    cp '?'
    jr nz, .scan
    ld b, #20
.scanned:
    pop hl
    ld a, (hl)
    ld (hl), d                     ; end the folders while they are mapped
    push hl
    push af
    push bc
    ld hl, wire_buf
    ld b, d
    call wire_map
    pop bc
    pop af
    pop hl
    ld (hl), a
    jr wire_map
    ENDIF
.long:
    ld hl, msg_dir_name
    ld (result_msg), hl
    scf
    ret

; wire_base = the sent folder's own name, or dir_len when it has none or
; the PC would refuse it (a drive such as C:, or non-ASCII on Next).
; Out: A = that name's length, 0 without it.
set_wire_base:
    ld a, (dir_len)
    ld (wire_base), a
    call dir_component
    or a
    ret z
    push hl
    push af
    ld a, (path_len)
    push af
    ld a, (dir_len)
    dec a
    ld (path_len), a              ; the name as the leaf, separator dropped
    call validate_leaf
    pop de
    ld a, d
    ld (path_len), a
    pop de                        ; D = the name's length
    pop hl
    ld a, 0
    ret c
    push de
    ld de, path_buf
    sbc hl, de                    ; CF=0 from validate_leaf
    ld a, l
    ld (wire_base), a
    pop af
    ret

; HL = the sent folder's own name inside path_buf, A = its length. A=0 for a
; single file, the root or a name starting with '.': those go without it.
dir_component:
    ld a, (directory_mode)
    or a
    ret z
    ld a, (dir_len)
    dec a                         ; drop the trailing separator
    ld b, a
    ld hl, path_buf
    ld d, h
    ld e, l
.scan:
    ld a, b
    or a
    jr z, .found
    dec b
    ld a, (hl)
    inc hl
    cp '/'
    jr z, .separator
    cp #5C
    jr nz, .scan
.separator:
    ld d, h
    ld e, l
    jr .scan
.found:
    sbc hl, de                    ; CF=0 from OR
    ex de, hl
    ld a, (hl)
    cp '.'
    ld a, e
    ret nz
    xor a
    ret
    ENDIF

    IFNDEF NEXT_UART
; Map HL..NUL to printable ASCII; B=#20 lower-cases ASCII capitals.
wire_map:
.loop:
    ld a, (hl)
    or a
    ret z
    cp '?'
    jr z, .under
    cp 127
    jr c, .ascii
    sub #C0
    jr c, .under                  ; #7F-#BF, NBSP included: never a space
    ld c, a
    and #1F
    ld de, wire_latin1
    add a, e
    ld e, a
    jr nc, .entry
    inc d
.entry:
    ld a, c
    and #20                       ; #E0-#FF are the lower case of #C0-#DF
    ex de, hl
    or (hl)
    ex de, hl
    jr .put
.ascii:
    cp 'A'
    jr c, .next
    cp 'Z' + 1
    jr nc, .next
    or b
    jr .put
.under:
    ld a, '_'
.put:
    ld (hl), a
.next:
    inc hl
    jr .loop
; shortcut: one slot per case pair, so #FF shares #DF's 's'; split it if a name needs 'y'.
wire_latin1:
    db "AAAAAAACEEEEIIIIDNOOOOOxOUUUUYTs"
    ENDIF

; ---------------------------------------------------------------------------
; File pass and CRC
; ---------------------------------------------------------------------------

esx_path_ix:
    ld hl, path_buf
    push hl
    pop ix                         ; resident NextZXOS calls use IX, dot calls HL
    ld a, '*'
    ld iy, #5C3A
    ret

; CF=error, NZ=directory, Z=file. Reuse the TX buffer before any transfer.
source_is_directory:
    ld de, tx_buffer
    call esx_path_ix
    rst #8
    db ESX_FSTAT
    ret c
    ld a, (tx_buffer + 2)
    and #10
    ret

open_directory:
    call esx_path_ix
    IFDEF NEXT_UART
        ld bc, #1000               ; preserve long names on NextZXOS (C=0)
    ELSE
        ld bc, 0                   ; esxDOS 0.9.0 LFN=1 returns long names, else 8.3
    ENDIF
    rst #8
    db ESX_FOPENDIR
    ret c
    ld (dir_handle), a
    ld a, 1
    ld (dir_open), a
    ld a, (directory_mode)
    or a
    ret nz                         ; explicit trailing separator already present
    ld a, (path_len)
    cp PATH_MAX
    jr z, .too_long
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ld (hl), '/'
    inc hl
    ld (hl), 0
    inc a
    ld (path_len), a
    ld (dir_len), a
    or a
    ret
.too_long:
    scf
    ret

open_file:
    call esx_path_ix
    ld b, FA_READ
    rst #8
    db ESX_FOPEN
    ret c
    ld (handle), a
    ld a, 1
    ld (file_open), a
    or a
    ret

close_directory:
    ld hl, dir_open
    jr close_handle
close_file:
    ld hl, file_open
close_handle:
    ld a, (hl)
    or a
    ret z
    ld (hl), 0
    inc hl
    ld a, (hl)
    ld iy, #5C3A
    rst #8
    db ESX_FCLOSE
    ret

; Return A=1 with path_buf/leaf_ptr ready, A=0 at end, or CF=1 on error.
; Volume labels are skipped. The resident sender walks subfolders depth
; first with one handle: entering one stacks the parent's entry count, and
; leaving it reopens the parent and skips that many entries. Dot, hidden and
; system folders are skipped. The standalone sender keeps a flat walk.
next_directory_file:
.read:
    call read_entry
    ret c
    or a
    jr z, .end
    ld a, (tx_buffer)
    bit 3, a                       ; MSDOS volume label
    jr nz, .read
    bit 4, a                       ; directory
    IFDEF EMBEDDED_SENDER
    jr z, .file
    ld a, (selection_recursive)
    or a
    jr z, .read
    ld a, (tx_buffer)
    jr .folder
.file:
    call selection_matches
    jr nz, .read
    ELSE
    jr nz, .read
    ENDIF
    call copy_entry
    ret c
    ld a, 1
    or a
    ret
.end:
    IFDEF EMBEDDED_SENDER
    ld hl, dir_depth
    or (hl)
    ret z                          ; end of the sent folder: A=0, NC
    dec (hl)
    ld a, (hl)
    inc a                          ; send_directory: files here sit in depth+1 counted levels
    ld hl, dirs_counted
    cp (hl)
    jr nc, .counted
    ld (hl), a
.counted:
    ld a, (dir_len)
    dec a
    ld c, a
    ld b, 0
    ld hl, path_buf
    add hl, bc                     ; this folder's own '/'
.parent:
    dec hl
    dec c
    ld a, (hl)
    cp '/'
    jr nz, .parent
    inc c
    ld a, c
    ld (dir_len), a
    ld a, (dir_depth)
    add a, a
    ld l, a
    ld h, b
    ld de, dir_stack
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    jr .resume
.folder:
    and #06                        ; hidden or system
    jr nz, .read
    ld a, (tx_buffer + 1)
    cp '.'                         ; ".", ".." and dot folders
    jr z, .read
    call copy_entry
    ret c
    ld a, (path_len)
    inc a                          ; and its '/'
    jp z, copy_entry.bad
    ld c, a
    ld hl, wire_base
    sub (hl)
    cp NAME_MAX                    ; leave room for a one-byte leaf
    jp nc, copy_entry.bad          ; this also bounds dir_depth to DIR_DEPTH_MAX
    ld a, (dir_depth)
    ld l, a
    inc a
    ld (dir_depth), a
    ld h, 0
    add hl, hl
    ld de, dir_stack
    add hl, de
    ld de, (dir_index)
    ld (hl), e
    inc hl
    ld (hl), d
    ld a, c
    ld (dir_len), a
    ld b, 0
    ld hl, path_buf - 1
    add hl, bc
    ld (hl), '/'
    ld hl, 0
.resume:
    call reopen_directory
    ret c
    jp .read
    ELSE
    ret
    ENDIF

; F_READDIR one entry into tx_buffer: A=0 at the end, CF=1 with result_msg.
read_entry:
    call check_cancel
    ld hl, msg_cancel
    jr z, .error
    ld hl, tx_buffer
    push hl
    pop ix
    ld a, (dir_handle)
    ld iy, #5C3A
    rst #8
    db ESX_FREADDIR
    ld hl, msg_dir_read
    jr c, .error
    or a
    ret z
    ld hl, (dir_index)
    inc hl
    ld (dir_index), hl
    ret
.error:
    ld (result_msg), hl
    scf
    ret

; Append the entry's name at path_buf+dir_len and validate it as a leaf.
copy_entry:
    ld a, (dir_len)
    ld c, a
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ex de, hl
    ld hl, tx_buffer + 1
.copy:
    ld a, (hl)
    or a
    jr z, .copied
    ld a, c
    cp PATH_MAX
    jr z, .bad
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    inc c
    jr .copy
.copied:
    xor a
    ld (de), a
    ld a, c
    ld (path_len), a
    call validate_leaf
    ret nc
.bad:
    ld hl, msg_dir_name
    ld (result_msg), hl
    scf
    ret

    IFDEF EMBEDDED_SENDER
; Reopen path_buf up to dir_len and skip HL entries: the walk resumes there.
reopen_directory:
    push hl
    call close_directory
    ld a, (dir_len)
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ld (hl), d
    call open_directory
    pop bc
    ld hl, msg_dir_open
    jr c, .error
    ld hl, 0
    ld (dir_index), hl
.skip:
    ld a, b
    or c
    ret z
    push bc
    call read_entry
    pop bc
    ret c
    dec bc
    or a
    jr nz, .skip
    ld hl, msg_changed
.error:
    ld (result_msg), hl
    scf
    ret
    ENDIF

read_chunk:
    ld hl, tx_buffer                ; dot-command RST #08 ABI uses HL, not IX
    IFDEF EMBEDDED_SENDER
    push hl
    pop ix
    ENDIF
    ld a, (handle)
    ld iy, #5C3A
    rst #8
    db ESX_FREAD
    ret

; file_size from F_STAT (u32 at +7), bounded to 2 MiB. CF=1: HL = message.
; The data pass still fails a file whose length differs when it is read.
stat_size:
    call source_is_directory
    ld hl, msg_open
    ret c
    scf
    ret nz
    ld hl, tx_buffer + 7
    ld de, file_size
    ld bc, 4
    ldir
    IFDEF EMBEDDED_SENDER
    ld hl, (file_size)
    ld de, (file_size + 2)
    call EsxDOS.checkFileSizeLimit
    ld hl, msg_large
    ret
    ELSE
    ld bc, 0
    call add_file_size
    ld hl, msg_large
    ret

add_file_size:
    ld hl, (file_size)
    add hl, bc
    ld (file_size), hl
    ld hl, (file_size + 2)
    jr nc, .high
    inc hl
.high:
    ld (file_size + 2), hl
    ld a, h
    or a
    jr nz, .large
    ld a, l
    cp #20
    jr c, .ok
    jr nz, .large
    ld hl, (file_size)
    ld a, h
    or l
    jr nz, .large
.ok:
    or a
    ret
.large:
    scf
    ret

    ENDIF
    IFDEF EMBEDDED_SENDER
CrcInitTable = Wifi.CrcInitTable
CrcUpdate = Wifi.CrcUpdateBuf
    ELSE
; Generate a command-local split CRC table. It lives inside the dot-command
; image rather than at the receiver's fixed #E000 scratch address.
CrcInitTable:
    ld hl, crc_table
    xor a
.index:
    push af
    ld d, a
    ld e, 0
    ld b, 8
.bit:
    sla e
    rl d
    jr nc, .store_bit
    ld a, d
    xor #10
    ld d, a
    ld a, e
    xor #21
    ld e, a
.store_bit:
    djnz .bit
    ld (hl), e
    inc h
    ld (hl), d
    dec h
    inc l
    pop af
    inc a
    jr nz, .index
    ret

; HL=buffer, BC=count, crc_work is little-endian CCITT state.
CrcUpdate:
    ld a, b
    or c
    ret z
    push hl
    push bc
    exx
    ld de, (crc_work)
    ld h, high crc_table
    exx
    ld a, c
    dec bc
    inc b
    ld c, b
    ld b, a
.byte:
    ld a, (hl)
    inc hl
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
    ld d, a
    dec h
    exx
    djnz .byte
    dec c
    jr nz, .byte
    exx
    ld (crc_work), de
    exx
    pop bc
    pop hl
    ret
    ENDIF

; Actual wire-header constructor, also used by sender execution tests.
BuildHeader:
    ld hl, lain_magic
    ld de, tx_buffer
    ld bc, 4
    ldir
    ld hl, file_size              ; file_crc follows the 32-bit size
    ld c, 6
    ldir
    ex de, hl
    ld (hl), 'F'
    inc hl
    ld (hl), 'N'
    inc hl
    IFDEF EMBEDDED_SENDER
    ld a, (Wifi.batch_curr)
    ld (hl), a
    ELSE
    ld (hl), 1
    ENDIF
    inc hl
    IFDEF EMBEDDED_SENDER
    ld a, (Wifi.batch_total)
    ld (hl), a
    ELSE
    ld (hl), 1
    ENDIF
    inc hl
    ld a, (name_len)
    ld (hl), a
    inc hl
    ld b, a
    ld de, (leaf_ptr)
.name:
    ld a, (de)
    ld (hl), a
    inc de
    inc hl
    djnz .name
    ld bc, -tx_buffer
    add hl, bc
    ld b, h
    ld c, l
    ld hl, tx_buffer
    ret

reset_pass:
    ld hl, #FFFF
    ld (crc_work), hl
    inc hl
    IFNDEF EMBEDDED_SENDER
    ld (progress_bytes), hl
    ENDIF
    ret

send_file:
    ld hl, (file_size)
    ld (remaining), hl
    ld hl, (file_size + 2)
    ld (remaining + 2), hl
    call reset_pass
    call .ahead
.loop:
    ld a, (ahead_bad)
    or a
    jr nz, .changed
    call check_cancel
    jr z, .cancel
    ld bc, (ahead_len)
    ld a, b
    or c
    jr z, .end
    ld hl, tx_buffer
    ld a, 1                        ; the bytes also update the file CRC
    call begin_block
    jr c, .send_fail
    IFNDEF NEXT_UART
    call wait_send_ok
    jr c, .send_fail
    ENDIF
    ld bc, (send_len)
    call subtract_remaining
    call advance_progress
    call .ahead
    IFDEF NEXT_UART
    ; The progress and the next read ran while the ESP took the block in: the
    ; UART's 512-byte FIFO holds its reply meanwhile.
    call wait_send_ok
    jr c, .send_fail
    ENDIF
    jr .loop
.end:
    ; The CRC ends the file and lets the computer publish it, an empty one
    ; included: even a lost SEND OK can follow publication. No SD or
    ; graphics work comes between it and the wait for the receipt.
    ld hl, (crc_work)
    ld (tx_buffer), hl
    ld hl, tx_buffer
    ld bc, 2
    xor a
    call prepare_block
    jr c, .send_fail
    ld a, 1
    ld (delivery_possible), a
    call send_prepared_block
    jr c, .send_fail
    or a
    ret
.cancel:
.send_fail:
    call classify_send_failure
    jr .store_result
.changed:
    ld hl, msg_changed
    ld a, 1
.store_result:
    ld (exit_code), a
    ld (result_msg), hl
    scf
    ret

; Read the next block into tx_buffer: ahead_len bytes, 0 at the end of the
; file. ahead_bad is set when the file is not as long as announced.
.ahead:
    ld bc, TX_BUFFER_SIZE
    ld hl, (remaining + 2)
    ld a, h
    or l
    jr nz, .read
    ld hl, (remaining)
    ld a, h
    or l
    jr z, .past_end
    sbc hl, bc
    jr nc, .read
    ld bc, (remaining)
.read:
    call read_chunk
    jr c, .bad
    ld a, b
    or c
    jr z, .bad
    xor a
    jr .store
.past_end:
    ld bc, 1                       ; one more byte must not exist
    call read_chunk
    jr c, .bad
    ld a, b
    or c
    jr z, .store
.bad:
    ld a, 1
.store:
    ld (ahead_bad), a
    ld (ahead_len), bc
    ret

; A final block may already be stored on the PC. Only a PC receipt settles it;
; BREAK and transport failure must not suggest that it is safe to resend.
classify_send_failure:
    ld a, (pending_ack)
    ld hl, msg_remote
    cp 2
    jr z, .error
    dec a
    jr z, .confirmed
    ld hl, msg_unknown
    ld a, (delivery_possible)
    or a
    jr nz, .error
    ld hl, msg_send
    ld a, (cancelled)
    or a
    jr z, .error
    ld hl, msg_cancel
.error:
    ld a, 1
    ret
.confirmed:
    ld hl, msg_ok
    xor a
    ret

subtract_remaining:
    ld hl, (remaining)
    or a
    sbc hl, bc
    ld (remaining), hl
    ld hl, (remaining + 2)
    jr nc, .high
    dec hl
.high:
    ld (remaining + 2), hl
    ret

; ---------------------------------------------------------------------------
; ESP-AT client mode and bounded transmission
; ---------------------------------------------------------------------------

; Active receive, no IPD info, one link. Explicit ERROR on close/server/mode
; means already done or unsupported; network_message names a failure.
configure_single_link:
    ld hl, msg_setup
    ld (network_message), hl
    ld hl, cmd_echo_off
    ld b, CONFIGURE_COMMANDS
.command:
    push bc
    push hl
    call run_command
    pop hl
    pop bc
    jr nc, .skip_command
    or a                           ; silence/cancel remains fatal
    scf
    ret z
    ld a, b
    sub CONFIGURE_COMMANDS - 4
    cp 3                           ; CIPCLOSE, CIPSERVER and CIPRECVMODE are
    ccf                            ; relaxed: ERROR/FAIL means already/unsupported
    ret c
.skip_command:
    ld a, (hl)
    inc hl
    or a
    jr nz, .skip_command
    djnz .command
    ret

setup_esp:
    ld hl, msg_esp
    ld (network_message), hl
    call Uart.init                 ; also drains the previous file's CLOSED chatter
    ld a, (esp_configured)
    or a
    jr nz, .connect
    ld hl, msg_check_esp
    call print_z
    IFNDEF NEXT_UART
    ; A Classic reset leaves the receiver's mux server running, and ESP-AT
    ; can refuse single-link mode until it restarts. Restart it once and
    ; configure again: the state a power cycle gives.
    call configure_esp
    jr nc, .configured
    call cancel_latched
    ret c
    ld hl, msg_resetting
    call print_z
    ld hl, cmd_rst
    call send_command
    ret c
    call wait_got_ip
    call cancel_latched
    ret c
    call configure_esp
    ret c
.configured:
    ELSE
    ld hl, cmd_at
    call run_command
    IFDEF EMBEDDED_SENDER
    jr nc, .fast
    ; Another tool may have left the ESP at a different baud. Recover with the
    ; receiver's GPIO reset instead of asking the user to run .brzxn first.
.reset:
    call cancel_latched
    ret c
    ld hl, msg_resetting
    call print_z
    call Wifi.Wifi_HardReset115200
    ret c
    call wait_got_ip
    ld hl, cmd_at
    call run_command
    jr .configure
    ; A refused switch leaves the ESP at an unknown rate: the same reset
    ; brings back 115200, and this operation then stays there.
.fast:
    call enable_fast
    jr c, .reset
.configure:
    ENDIF
    ret c
    IFDEF EMBEDDED_SENDER
    call cancel_latched
    ret c
    ENDIF
    call configure_single_link
    ret c
    ENDIF
    ld a, 1
    ld (esp_configured), a
.connect:
    IFDEF EMBEDDED_SENDER
    IFDEF NEXT_UART
    call cancel_latched
    ret c
    ENDIF
; The computer may not be listening yet: redial each refusal for
; CONNECT_WAIT_FRAMES, then ask before another round. A dial without a final
; answer is never repeated, so a late link is never dialled over.
.round:
    call Wifi.ReadIm2Ticks
    ld de, CONNECT_WAIT_FRAMES
    add hl, de
    ld (connect_deadline), hl
    ENDIF
    ld hl, msg_connecting
    call print_z
    IFDEF EMBEDDED_SENDER
.dial:
    ENDIF
    ld hl, msg_connect
    ld (network_message), hl
    call build_cipstart
    ld hl, command_buf
    IFDEF EMBEDDED_SENDER
    call send_command
    ret c
    call start_timeout
    ld hl, CONNECT_TIMEOUT_FRAMES
    ld (timeout_frames), hl
    call wait_ok.line
    jr nc, .open
    ld c, a                        ; 1 refused, 0 no final answer
    ld a, (cancelled)
    or a
    jr nz, .cancel                 ; BREAK latched while dialling
    or c
    scf
    ret z                          ; no final answer
    ld hl, (Display.last_status_ptr)
    ld de, msg_waiting
    or a
    sbc hl, de
    ex de, hl
    call nz, print_z
    ei
    ld b, 50
.pause:
    halt
    call check_cancel
    jr z, .cancel
    djnz .pause
    call Wifi.ReadIm2Ticks
    ex de, hl
    ld hl, (connect_deadline)
    or a
    sbc hl, de
    bit 7, h
    jr z, .dial
    ld hl, msg_retry
    call print_z
.released:
    halt
    call UI.AnyKeyDown
    jr c, .released
.press:
    halt
    call UI.AnyKeyDown
    jr nc, .press
.held:
    call check_cancel              ; CAPS lands before SPACE: decide on release
    halt
    call UI.AnyKeyDown
    jr c, .held
    ld a, (cancelled)
    or a
    jr z, .round
.cancel:
    ld hl, msg_cancel
    ld (network_message), hl
    scf
    ret
.open:
    ELSE
    call run_command
    ret c
    ENDIF
    ld a, 1
    ld (socket_open), a
    or a
    ret

    IFNDEF NEXT_UART
; CF=0 once the ESP answers AT and accepts single-link client mode.
configure_esp:
    ld hl, msg_esp
    ld (network_message), hl
    ld hl, cmd_at
    call run_command
    ret c
    jp configure_single_link
    ENDIF

; CF=1 once BREAK has been latched.
cancel_latched:
    ld a, (cancelled)
    or a
    ret z
    scf
    ret

run_command:
    call send_command
    jp c, wait_ok.timeout
    jp wait_ok

    IFDEF EMBEDDED_SENDER
        IFDEF NEXT_UART
            DEFINE SENDER_USE_ESP_AT_CMD
        ENDIF
    ENDIF
    IFDEF SENDER_USE_ESP_AT_CMD
send_command = Wifi.espSendAtCmdZ
    ELSE
send_command:
.loop:
    ld a, (hl)
    inc hl
    or a
    jr z, .crlf
    call Uart.write
    ret c
    jr .loop
.crlf:
    ld a, 13
    call Uart.write
    ret c
    ld a, 10
    jp Uart.write
    ENDIF
    IFDEF EMBEDDED_SENDER
reset_ack_state:
    ld hl, pending_ack
    xor a
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    ret
    ENDIF

send_block:
    xor a
    call prepare_block
    ret c
send_prepared_block:
    call transmit_block
    ret c
    jp wait_send_ok

; HL = data, BC = length: AT+CIPSEND and '>' prompt. A = 1 folds bytes into CRC.
prepare_block:
    ld (fold_crc), a
    ld (send_ptr), hl
    ld (send_len), bc
    call build_cipsend
    ld hl, command_buf
    call run_command               ; "OK" precedes '>'; ERROR fails without the silence wait
    ret c
    jp wait_prompt

; HL = data, BC = length, A = 1 to fold CRC: prepare and transmit one block.
; The caller collects SEND OK with wait_send_ok.
begin_block:
    call prepare_block
    ret c
transmit_block:
    ld hl, (send_ptr)
    ld bc, (send_len)
    IFNDEF NEXT_UART
    jp write_bytes
    ELSE
    ; Whole and unpaced also at 2 Mbaud: a NXSEND probe run sent 8 MiB that
    ; way on a real Next and the ESP lost no byte.
    ld a, (fold_crc)
    or a
    jp z, Uart.writeBlock

; As Uart.writeBlock for BC > 0, CRC folded into each byte: 123 T before the
; Next's 28 MHz wait states, near the 140 T a byte takes on the line at 2 Mbaud.
write_file_bytes:
    ld d, b
    ld e, c                        ; DE = bytes left
    exx
    ld de, (crc_work)              ; D = high, E = low, as CrcUpdate
    ld h, high crc_table
    exx
    ld bc, Uart.UART_TX            ; status when read, data when written
.byte:
    in a, (c)
    and Uart.UART_ERROR_MASK + Uart.UART_TX_FULL
    jr nz, .status
    ld a, (hl)
    out (c), a
.sent:
    inc hl
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
    ld d, a
    dec h
    exx
    dec de
    ld a, d
    or e
    jr nz, .byte
    exx
    ld (crc_work), de
    exx
    ld a, (Uart.uart_rx_errors)    ; latched before or during the block
    add a, #FF
    ret
.status:
    cp Uart.UART_TX_FULL
    call nz, Uart.uart_latch_rx_error
    ld a, (hl)
    call Uart.write                ; waits for room; fails on a latched error
    ret c
    ld a, (hl)
    jr .sent
    ENDIF

    IFDEF NEXT_UART
    IFDEF EMBEDDED_SENDER
; Switch the ESP, then this UART, to 2 Mbaud and check a full AT/OK there.
; CF=1 when the ESP does not answer; fast_baud_active stays 0.
enable_fast:
    ld de, Wifi.msg_at_uart_2000000 + 10
    call Uart.formatBaud2000000
    ld hl, Wifi.msg_at_uart_2000000
    call Wifi.espSendAtCmdZ
    ret c
    call Uart.waitTxIdle
    call Wifi.WaitTwoFrames
    call Uart.setBaud2000000
    call Wifi.Wifi_FlushSilence
    ld hl, cmd_at
    call run_command
    ret c
    ld a, 2
    ld (Wifi.fast_baud_active), a
    ret
    ENDIF
    ENDIF

    IFNDEF NEXT_UART
; HL = data, BC = length. One ZX-Uno UART write per byte, CRC folded into the
; wait for the shift register: 195 T a byte, under 304 T of line at 115200.
; RX is not polled: the UART holds the ESP back with RTS meanwhile.
; CF=1, uart_tx_failed latched, if TX stays busy for 1536 samples (18 ms,
; as long as Uart.write's 256 retries).
write_bytes:
    ld a, b
    or c
    ret z
    push bc
    exx
    pop bc                         ; BC' counts bytes while HL advances through the data
    ld de, (crc_work)              ; D = high, E = low, as CrcUpdateBuf
    ld h, high Wifi.crc16_table
    exx
    ld c, low Uart.ZXUNO_ADDR      ; both ZX-Uno ports share C
.byte:
    ld b, high Uart.ZXUNO_ADDR
    ld a, Uart.UART_STAT_REG
    out (c), a
    inc b
    ld de, #0600
.busy:
    in a, (c)
    and Uart.UART_BYTE_SENDING
    jr z, .ready
    dec e
    jr nz, .busy
    dec d
    jr nz, .busy
    call Uart.uart_tx_fail
    jr .done
.ready:
    dec b
    ld a, Uart.UART_DATA_REG
    out (c), a
    inc b
    ld a, (hl)
    out (c), a
    inc hl
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
    dec h
    ld d, a
    dec bc
    ld a, b
    or c
    exx
    jr nz, .byte
    ld a, (fold_crc)
    or a
    jr z, .done
    exx
    ld (crc_work), de
    exx
.done:
    ret
    ENDIF

build_cipstart:
    ld de, command_buf
    ld hl, cmd_start_prefix
    call append_z
    ld hl, host_buf
    call append_z
    ld hl, cmd_start_middle
    call append_z
    ld hl, port_buf
    call append_z
    xor a
    ld (de), a
    ret

build_cipsend:
    ld de, command_buf
    ld hl, cmd_send_prefix
    call append_z
    ld hl, (send_len)
append_number:
    xor a
    ld (number_started), a
    ld bc, -1000
    call .digit
    ld bc, -100
    call .digit
    ld c, -10                     ; B stays #FF
    call .digit
    ld a, l
    add a, '0'
    ld (de), a
    inc de
    xor a
    ld (de), a
    ret
; A leading zero is written but not kept; number_started then holds a digit.
.digit:
    ld a, '0' - 1
.subtract:
    inc a
    add hl, bc
    jr c, .subtract
    sbc hl, bc                    ; carry is clear: restore the last step
    ld (de), a
    cp '0'
    jr nz, .keep
    ld a, (number_started)
    or a
    ret z
.keep:
    ld (number_started), a
    inc de
    ret

append_z:
    ld a, (hl)
    inc hl
    or a
    ret z
    ld (de), a
    inc de
    jr append_z

close_socket:
    ld a, (socket_open)
    or a
    ret z
    xor a
    ld (socket_open), a
    ld hl, cmd_close
    jp send_command                ; best effort, no unbounded receipt wait

; ---------------------------------------------------------------------------
; Exact ESP line and PC acknowledgement parsing
; ---------------------------------------------------------------------------

start_timeout:
    ld hl, READ_TIMEOUT_FRAMES
    ld (timeout_frames), hl
    ld hl, READ_BYTE_BUDGET
    ld (byte_budget), hl
    ret

read_byte:
    ld hl, (byte_budget)
    ld a, h
    or l
    ret z
.poll:
    IFDEF NEXT_UART
    call Uart.uartRead
    jr c, .got
    ELSE
    IFNDEF EMBEDDED_SENDER
    call Uart.uartRead
    jr c, .got
    ENDIF
    ENDIF
    ; BREAK is only latched here: an ESP-AT exchange (CIPSEND prompt, SEND OK,
    ; receipts) must finish, or the later AT+CIPCLOSE is lost as data or busy.
    call check_cancel
    IFDEF NEXT_UART
    ld a, (Uart.uart_rx_errors)
    or a
    jr nz, .none
    ENDIF
    IFNDEF EMBEDDED_SENDER
    halt
    ELSE
    ; Keep polling until the next frame tick instead of sleeping in HALT:
    ; the ESP's OK and SEND OK cost up to a frame each per 2 KB block.
    ld a, (Wifi.IM2_TICKS)
    ld e, a
.frame:
    call Uart.uartRead
    jr c, .got
    ld a, (Wifi.IM2_TICKS)
    cp e
    jr z, .frame
    ENDIF
    ld hl, (timeout_frames)
    dec hl
    ld (timeout_frames), hl
    ld a, h
    or l
    jr nz, .poll
.none:
    or a
    ret
.got:
    ld hl, (byte_budget)
    dec hl
    ld (byte_budget), hl
    scf
    ret

read_line_ack:
    ld a, 1
    jr read_line.mode
read_line_prompt:
    ld a, '>'
    jr read_line.mode
read_line:
    xor a
.mode:
    ld (.mode_byte), a
.next_line:
    xor a
    ld (line_len), a
.next:
    call read_byte
    ret nc
    cp '+'
    jr z, .ipd
.stop_mode:
    ld e, a
.mode_byte = $ + 1
    ld a, 0
    cp '>'
    ld a, e
    jr nz, .not_stop
    cp '>'
    jr nz, .not_stop
    scf
    ret
.not_stop:
    cp 13
    jr z, .next
    cp 10
    jr z, .end
    call line_put
    jr .next
.ipd:
    call consume_ipd
    ret nc
    ld a, (.mode_byte)
    dec a
    jr nz, .next_line
    xor a                        ; A=0 signals +IPD handled for wait_final_ack
    scf
    ret
.end:
    call line_end
    jr nc, .next_line
    ld a, 1                      ; non-'>' and non-zero for wait_prompt / wait_final_ack
    scf
    ret

; A = line byte. LINE_MAX + 1 in line_len marks an overflowed line.
line_put:
    ld c, a
    ld a, (line_len)
    cp LINE_MAX + 1
    ret nc
    ld e, a
    ld d, 0
    ld hl, line_buf
    add hl, de
    ld (hl), c                    ; index LINE_MAX is the terminator slot
    inc a
    ld (line_len), a
    ret

; CF=1 with line_buf NUL-terminated; CF=0 for an empty or overflowed line.
line_end:
    ld a, (line_len)
    or a
    ret z
    cp LINE_MAX + 1
    ret nc
    xor a
    call line_put                 ; the terminator; line_len is reset before reuse
    scf
    ret

line_equals:
    ld de, line_buf
    IFDEF EMBEDDED_SENDER
    jp Wifi.CompareAsciiz
    ELSE
.loop:
    ld a, (de)
    cp (hl)
    ret nz
    or a
    ret z
    inc de
    inc hl
    jr .loop
    ENDIF

wait_ok:
    call start_timeout
.line:
    call read_line
    jr nc, .timeout
    ld hl, line_ok
    call line_equals
    jr z, .ok
    ld hl, line_error
    call line_equals
    jr z, .explicit
    ld hl, line_fail
    call line_equals
    jr nz, .line
.explicit:
    ld a, 1
    scf
    ret
.timeout:
    xor a
    scf
    ret
.ok:
    xor a
    ret

wait_prompt:
    call start_timeout
.line:
    call read_line_prompt
    jr nc, wait_send_ok.fail
    cp '>'
    jr z, wait_send_ok.ok
    ld hl, line_error
    call line_equals
    jr z, wait_send_ok.fail
    ld hl, line_closed
    call line_equals
    jr z, wait_send_ok.fail
    jr .line

wait_send_ok:
    call start_timeout
.line:
    call read_line
    jr nc, .fail
    ld hl, line_send_ok
    call line_equals
    jr z, .ok
    ld hl, line_send_fail
    call line_equals
    jr z, .fail
    ld hl, line_error
    call line_equals
    jr z, .fail
    ld hl, line_closed
    call line_equals
    jr nz, .line
.fail:
    scf
    ret
.ok:
    or a
    ret

; The computer flushes and hard-links the file before its final reply.
wait_receipt:
    call start_timeout
    ld hl, RECEIPT_TIMEOUT_FRAMES
    ld (timeout_frames), hl
    jr wait_final_ack.check

wait_final_ack:
    call start_timeout
.check:
    ld a, (pending_ack)
    or a
    jr z, .scan
    dec a
    ret z                         ; OK; OR above cleared carry
    scf
    ret                           ; ER
.scan:
    call read_line_ack
    jr nc, .fail
    or a
    jr z, .check
    ld hl, line_closed
    call line_equals
    jr nz, .scan
.fail:
    scf
    ret

; '+' has already been consumed. Capture one active-mode +IPD fragment of the
; four-byte application receipt. CF=0 only for timeout/cancel.
consume_ipd:
    ld hl, ipd_tail
.prefix:
    ld a, (hl)
    or a
    jr z, .length
    push hl
    call read_byte
    pop hl
    ret nc
    cp (hl)
    jr nz, .ignored
    inc hl
    jr .prefix
.length:
    call read_byte
    ret nc
    cp '1'
    jr c, .ignored
    cp '4' + 1
    jr nc, .ignored
    sub '0'
    ld (ipd_remaining), a
    call read_byte
    ret nc
    cp ':'
    jr nz, .ignored
.payload:
    call read_byte
    ret nc
    call consume_ack_byte
    ld a, (ipd_remaining)
    dec a
    ld (ipd_remaining), a
    jr nz, .payload
.ignored:
    scf
    ret

consume_ack_byte:
    ld c, a
    ld a, (pending_ack)
    or a
    ret nz
    ld a, (ack_count)
    cp 4
    jr c, .store
    xor a
    ld (ack_count), a
.store:
    ld e, a
    ld d, 0
    ld hl, ack_buf
    add hl, de
    ld (hl), c
    inc a
    ld (ack_count), a
    cp 4
    ret nz
    ld hl, ack_ok
    call ack_equals
    jr z, .ok
    ld hl, ack_er
    call ack_equals
    jr z, .er
    xor a
    ld (ack_count), a
    ret
.ok:
    ld a, 1
    ld (pending_ack), a
    ret
.er:
    ld a, 2
    ld (pending_ack), a
    ret

ack_equals:
    ld de, ack_buf
    ld b, 4
    IFDEF EMBEDDED_SENDER
    jp Wifi.CompareDeHl
    ELSE
.compare:
    ld a, (de)
    cp (hl)
    ret nz
    inc de
    inc hl
    djnz .compare
    xor a
    ret
    ENDIF

    IFDEF EMBEDDED_SENDER
; After a reset the ESP re-associates on its own. Wait for its GOT IP line;
; on silence continue anyway and let CIPSTART report the real state.
wait_got_ip:
    call start_timeout
.line:
    call read_line
    ret nc
    ld hl, line_got_ip
    call line_equals
    jr nz, .line
    ret
line_got_ip: db "WIFI GOT IP", 0
    ENDIF

; Z once BREAK has been seen: the latch stops the batch at the next safe point.
check_cancel:
    ld a, (cancelled)
    dec a
    ret z
    IFDEF EMBEDDED_SENDER
    call UI.CheckBreak
    ret nz
    ld a, 1
    ld (cancelled), a
    ret
    ELSE
    ld a, #7F
    in a, (#FE)
    and 1
    ret nz
    ld a, #FE
    in a, (#FE)
    and 1
    ret nz
    ld a, 1
    ld (cancelled), a
    xor a
    ret
    ENDIF

    IFDEF EMBEDDED_SENDER
print_z:
    jp UI.SendStatus
advance_progress:
    jp UI.SendProgress
    ELSE
print_z:
    ld a, (hl)
    inc hl
    or a
    ret z
    call print_char
    jr print_z

; ROM output is only used between chunks, outside CRC and UART byte loops.
; Preserve the counters/pointers even if the ROM's output channel uses them.
print_char:
    push af
    ld a, #FF                     ; batch output must never stop at "scroll?"
    ld (SCR_CT), a
    pop af
    push af
    push bc
    push de
    push hl
    push ix
    push iy
    rst #10
    pop iy
    pop ix
    pop hl
    pop de
    pop bc
    pop af
    ret

advance_progress:
    ld hl, (progress_bytes)
    add hl, bc
    ld (progress_bytes), hl
    ret nc
    ld a, '.'
    jr print_char
    ENDIF

lain_magic: db "LAIN"
default_port: db "6144", 0
    IFDEF SENDER_USE_ESP_AT_CMD
cmd_at = Wifi.msg_at_cmd
; setup_esp sends these in order; the third to fifth are relaxed.
cmd_echo_off: db "E0", 0
cmd_mode: db "+CIPMODE=0", 0
cmd_close_all: db "+CIPCLOSE=5", 0
cmd_server_off: db "+CIPSERVER=0", 0
cmd_active_recv: db "+CIPRECVMODE=0", 0
cmd_ipdinfo: db "+CIPDINFO=0", 0
cmd_single: db "+CIPMUX=0", 0
CONFIGURE_COMMANDS = 7
cmd_close: db "+CIPCLOSE", 0
cmd_start_prefix: db "+CIPSTART=\"TCP\",\"", 0
cmd_start_middle: db "\",", 0
cmd_send_prefix: db "+CIPSEND=", 0
    ELSE
    IFDEF EMBEDDED_SENDER
cmd_at = Wifi.at_prefix
    ELSE
cmd_at: db "AT", 0
    ENDIF
; setup_esp sends these in order; the third to fifth are relaxed.
cmd_echo_off: db "ATE0", 0
cmd_mode: db "AT+CIPMODE=0", 0
cmd_close_all: db "AT+CIPCLOSE=5", 0
cmd_server_off: db "AT+CIPSERVER=0", 0
cmd_active_recv: db "AT+CIPRECVMODE=0", 0
cmd_ipdinfo: db "AT+CIPDINFO=0", 0
cmd_single: db "AT+CIPMUX=0", 0
CONFIGURE_COMMANDS = 7
cmd_close: db "AT+CIPCLOSE", 0
    IFNDEF NEXT_UART
cmd_rst: db "AT+RST", 0
    ENDIF
cmd_start_prefix: db "AT+CIPSTART=\"TCP\",\"", 0
cmd_start_middle: db "\",", 0
cmd_send_prefix: db "AT+CIPSEND=", 0
    ENDIF
line_error: db "ERROR", 0
line_closed: db "CLOSED", 0
line_send_ok: db "SEND OK", 0
line_send_fail: db "SEND FAIL", 0
line_ok = line_send_ok + 5
line_fail = line_send_fail + 5
ipd_tail: db "IPD,", 0
    IFDEF EMBEDDED_SENDER
ack_ok = Wifi.ack_payload
ack_er = Wifi.nak_payload
    ELSE
ack_ok: db "OK", 13, 10
ack_er: db "ER", 13, 10
    ENDIF

    IFDEF EMBEDDED_SENDER
msg_ok = UI.msg_status_ok
msg_check_esp: db "Checking ESP...", 0
msg_connecting: db "Connecting...", 0
msg_waiting: db "Waiting for the computer (BREAK cancels)", 0
msg_retry: db "Not listening: key retries, BREAK exits", 0
    IFDEF NEXT_UART
msg_usage: db ".brzxn -send [HOST [PORT]] \"PATH|MASK\"", 0
    ELSE
msg_usage: db ".brzx -send [HOST [PORT]] \"PATH|MASK\"", 0
    ENDIF
msg_open: db "Open failed; check path", 0
msg_dir_open: db "Directory open failed", 0
msg_dir_read: db "Directory read failed", 0
msg_dir_name: db "Unsupported file name/path", 0
msg_dir_empty: db "No files to send", 0
msg_large: db "File exceeds 2 MiB", 0
msg_changed: db "Source changed; check destination", 0
msg_resetting: db "Resetting ESP...", 0
msg_esp: db "ESP not responding; check ESP module", 0
msg_setup: db "ESP setup failed; retry", 0
msg_connect: db "Cannot connect: check IP/listener/firewall", 0
msg_send: db "Send failed; check connection", 0
msg_remote: db "Rejected; see receiver", 0
msg_unknown: db "Unconfirmed; check destination", 0
msg_cancel = Wifi.msg_status_cancel
    ELSE
msg_ok: db 13, "Sent OK", 13, 0
msg_check_esp: db 13, "Checking ESP...", 13, 0
msg_connecting: db "Connecting...", 13, 0
msg_sending: db "Sending (.=64 KiB)", 13, 0
msg_waiting: db 13, "Waiting for confirmation...", 13, 0
msg_file: db 13, "File: ", 0
msg_usage: db 13, "Usage: HOST [PORT] \"FILE|DIR\"", 13, 0
msg_open: db 13, "Open failed", 13, 0
msg_dir_open: db 13, "Directory open failed", 13, 0
msg_dir_read: db 13, "Directory read failed", 13, 0
msg_dir_name: db 13, "Unsupported file name/path", 13, 0
msg_dir_done: db 13, "Directory sent; subdirs skipped", 13, 0
msg_dir_empty: db 13, "No regular files; subdirs skipped", 13, 0
msg_large: db 13, "File exceeds 2 MiB", 13, 0
msg_changed: db 13, "Source changed; check destination", 13, 0
msg_esp: db 13, "ESP not responding at 115200", 13, "Check Wi-Fi / ESP setup", 13, 0
msg_setup: db 13, "ESP setup failed", 13, "Check ESP-AT configuration", 13, 0
msg_connect: db 13, "Cannot connect to receiver", 13, "Check destination, listener, firewall", 13, 0
msg_send: db 13, "Send failed; check connection", 13, 0
msg_remote: db 13, "Receiver rejected file", 13, "See receiver for the reason", 13, 0
msg_unknown: db 13, "Final status unknown", 13, "Check destination before resending", 13, 0
msg_cancel: db 13, "Cancelled", 13, 0
    ENDIF

result_msg: dw msg_usage
exit_code: db 1

    IFNDEF EMBEDDED_SENDER
saved_sp: dw 0
saved_ix: dw 0
saved_iy: dw 0
zero_start:
file_open: db 0
handle: db 0
dir_open: db 0
dir_handle: db 0
directory_mode: db 0
dir_len: db 0
dir_depth: db 0
dir_index: dw 0
any_file: db 0
esp_configured: db 0
socket_open: db 0
cancelled: db 0
pending_ack: db 0                  ; 0: none, 1: PC OK, 2: PC ER
ack_count: db 0
delivery_possible: db 0
fold_crc: db 0
ahead_bad: db 0
ahead_len: dw 0
network_message: dw 0
progress_bytes: dw 0
ipd_remaining: db 0
path_len: db 0
name_len: db 0
leaf_ptr: dw 0
file_size: ds 4
file_crc: dw 0
    ASSERT file_crc = file_size + 4
crc_work: dw 0
remaining: ds 4
send_ptr: dw 0
token_ptr = send_ptr               ; argument scratch; no block is sent yet
send_len: dw 0
number_started: db 0
timeout_frames: dw 0
byte_budget: dw 0
line_len: db 0
zero_end:
host_buf: ds HOST_MAX + 1
port_buf: ds 6
path_buf: ds PATH_MAX + 1
line_buf: ds LINE_MAX + 1
ack_buf: ds 4
command_buf: ds COMMAND_BUF_SIZE
    ELSE
    IFDEF NEXT_UART
host_buf = Uart.CAP_BASE
port_buf = host_buf + HOST_MAX + 1
SCALAR_WORK_BASE = port_buf + 6
    ELSE
SCALAR_WORK_BASE = EsxDOS.path_buf
    ENDIF
saved_sp = SCALAR_WORK_BASE
saved_ix = saved_sp + 2
saved_iy = saved_ix + 2
zero_start = saved_iy + 2
file_open = zero_start
handle = file_open + 1
dir_open = handle + 1
dir_handle = dir_open + 1
directory_mode = dir_handle + 1
root_len = directory_mode + 1
wire_base = root_len + 1
dirs_counted = wire_base + 1
connect_deadline = dirs_counted + 1
esp_configured = connect_deadline + 2
socket_open = esp_configured + 1
cancelled = socket_open + 1
pending_ack = cancelled + 1        ; 0: none, 1: PC OK, 2: PC ER
ack_count = pending_ack + 1
delivery_possible = ack_count + 1
fold_crc = delivery_possible + 1
ahead_bad = fold_crc + 1
ahead_len = ahead_bad + 1
network_message = ahead_len + 2
ipd_remaining = network_message + 2
path_len = ipd_remaining + 1
name_len = path_len + 1
leaf_ptr = name_len + 1
file_size = leaf_ptr + 2
file_crc = file_size + 4
    ASSERT file_crc = file_size + 4
crc_work = Wifi.crc_cur
remaining = file_crc + 2
send_ptr = remaining + 4
token_ptr = send_ptr               ; argument scratch; no block is sent yet
send_len = send_ptr + 2
number_started = send_len + 2
timeout_frames = number_started + 1
byte_budget = timeout_frames + 2
line_len = byte_budget + 2
plan_ptr = line_len + 1
    IFDEF NEXT_UART
dir_len = plan_ptr + 2
dir_depth = dir_len + 1
dir_index = dir_depth + 1
zero_end = dir_index + 2
path_buf = zero_end
    ELSE
selection_path = plan_ptr + 2
selection_mask_ptr = selection_path + 2
selection_leaf = selection_mask_ptr + 2
selection_prefix = selection_leaf + 2
selection_star = selection_path
selection_retry = selection_mask_ptr
zero_end = selection_prefix + 1
    ASSERT zero_end <= EsxDOS.dir_buffer, "Classic sender scratch overlaps dir_buffer!"
host_buf = send_work
port_buf = host_buf + HOST_MAX + 1
dir_len = port_buf + 6
dir_depth = dir_len + 1
dir_index = dir_depth + 1
path_buf = dir_index + 2
    ENDIF
dir_stack = path_buf + PATH_MAX + 1 ; walk_save copies path_buf with it
line_buf = dir_stack + DIR_STACK_SIZE
ack_buf = line_buf + LINE_MAX + 1
command_buf = ack_buf + 4
    IFDEF NEXT_UART
walk_save = command_buf + COMMAND_BUF_SIZE
    ELSE
wire_buf = command_buf + COMMAND_BUF_SIZE
walk_save = wire_buf + NAME_MAX + 1
    ENDIF
; Send and receive are exclusive; the receiver's directory scratch is idle
; throughout planning, manifests and payloads, unlike argument/TX scratch.
selection_mask = EsxDOS.dir_buffer
    ASSERT PATH_MAX + 1 <= EsxDOS.DIR_BUFFER_SIZE, "Selection mask exceeds directory scratch!"
selection_recursive = walk_save + WALK_SAVE_SIZE
send_work_used = selection_recursive + 1
    IFDEF NEXT_UART
    ASSERT send_work_used <= Uart.CAP_END, "Sender work buffers exceed capture pages!"
    ENDIF
    ASSERT ack_count == pending_ack + 1 && delivery_possible == ack_count + 1
    ENDIF
    ASSERT handle == file_open + 1 && dir_handle == dir_open + 1
    ASSERT zero_end > zero_start && zero_end - zero_start <= 255

    endmodule

    IFNDEF EMBEDDED_SENDER
    IFDEF NEXT_UART
        include "drivers/next.asm"
    ELSE
        include "drivers/divmmc.asm"
    ENDIF
    ENDIF

    module Sender

code_end:
    IFDEF EMBEDDED_SENDER
; Directions are exclusive. Reuse the receiver's work RAM and UART driver.
crc_table = Wifi.crc16_table
crc_table_end = crc_table + 512
tx_buffer = send_tx_buffer
tx_buffer_end = tx_buffer + TX_BUFFER_SIZE
    ELSE
crc_table_padding:
    ds (-$) & #FF
crc_table:
    ds 512
crc_table_end:
tx_buffer:
    ds TX_BUFFER_SIZE
tx_buffer_end:
    ENDIF
sender_end:

    ASSERT tx_buffer_end - tx_buffer = TX_BUFFER_SIZE, "sender TX buffer changed"
    ASSERT low crc_table = 0, "sender CRC table must be page-aligned"
    ASSERT crc_table_end - crc_table = 512, "sender CRC table changed"
    IFNDEF EMBEDDED_SENDER
    ASSERT crc_table_end <= tx_buffer, "sender CRC table overlaps TX buffer"
    ELSE
    ASSERT tx_buffer_end <= crc_table, "sender TX buffer overlaps CRC table"
    ENDIF
    ASSERT code_end <= tx_buffer, "sender code overlaps TX buffer"

    endmodule
