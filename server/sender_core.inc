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
ESX_FSEEK  = #9F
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
; Next file blocks with many #FF bytes, see write_ones.
ONES_STEP = 17                     ; every 17th byte is looked at
ONES_SAMPLES = 8                   ; of 120: about 7 % of the block
ONES_BURST = 64                    ; the UART's TX FIFO, and the ESP's queue
ONES_PAUSE = 1000                  ; about 1 us each at 28 MHz
RECEIPT_TIMEOUT_FRAMES = 1500      ; the computer syncs and publishes before replying
RECEIPT_NOTICE_FRAMES = 25         ; about half a second of silence
CONNECT_TIMEOUT_FRAMES = 1500      ; outlasts the ESP's own connect attempt
CONNECT_WAIT_FRAMES = 3000         ; redial a computer that is not listening yet
READ_BYTE_BUDGET = 16384
SCR_CT = #5C8C

    IFDEF EMBEDDED_SENDER
PEER_PC = 0
PEER_CLASSIC = 1
PEER_NEXT = 2
PEER_CAP_Q3F1K = 1
PEER_CAP_B2    = 2
PEER_CAP_B16   = 4
PEER_CAP_LFN   = 8
PEER_CAP_U32   = 16
PEER_CAP_TRAIL = 32
    ASSERT PEER_CAP_Q3F1K == 1 && PEER_CAP_B2 == 2 && PEER_CAP_B16 == 4 && PEER_CAP_TRAIL == 32
PROBE_TIMEOUT_FRAMES = 200
PROBE_BUF_MAX = 95
FLOW_CREDIT_TIMEOUT_FRAMES = 750
MANIFEST_TIMEOUT_FRAMES = 1450    ; < RECEIPT_TIMEOUT_FRAMES - RECEIPT_NOTICE_FRAMES (no PC wait msg)
    ENDIF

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
    IFDEF NEXT_UART
    ld hl, #00AF                   ; reset write_file_bytes.mask to XOR A : NOP
    ld (write_file_bytes.mask), hl
    ELSE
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
    jp c, .failed
    IFNDEF EMBEDDED_SENDER
    call setup_esp
    jr c, .network_error
    ENDIF
    call check_cancel             ; the header alone can publish an empty file
    jp z, .cancelled
    IFDEF EMBEDDED_SENDER
    call UI.SendBegin
    ld hl, 0
    ld (file_crc), hl
    call select_lain_leaf
    call BuildHeader
    call set_file_markers
    call send_block
    jr c, .send_error
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    jr z, .hdr_ready
    call file_size_is_zero
    jr z, .hdr_ready
    call wait_flow_credit
    jr c, .send_error
.hdr_ready:
    ELSE
    ld hl, msg_sending
    call print_z
    ; One pass: the file's CRC follows its data, and the header says so.
    ld hl, 0
    ld (file_crc), hl
    call BuildHeader
    ld a, 'T'
    ld (tx_buffer + 11), a
    call send_block
    jr c, .send_error
    ENDIF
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
    IFDEF EMBEDDED_SENDER
    cp 3
    ld hl, msg_peer_cancel
    jr z, .failed
    ENDIF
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
    IFDEF EMBEDDED_SENDER
    cp '?'
    jr z, .forb_ok
    push hl
    ld hl, EsxDOS.path_forbidden_chars
    ld c, EsxDOS.PATH_FORBIDDEN_COUNT
.forb:
    cp (hl)
    jr z, .forb_bad
    inc hl
    dec c
    jr nz, .forb
    pop hl
.forb_ok:
    ELSE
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
    IFDEF EMBEDDED_SENDER
    IFNDEF SENDER_USE_BP_CHAR_OK
.forb_bad:
    pop hl
    ENDIF
    ENDIF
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
    ld a, (sfn_mode)
    or a
    jp nz, map_sfn_path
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
    call wire_map
    ld a, (sfn_mode)
    or a
    jp nz, map_sfn_path
    or a
    ret
    ENDIF
.long:
    ld hl, msg_dir_name
    ld (result_msg), hl
    scf
    ret

; Map one path component from HL (stopping at 0 or '/') into 8.3 [A-Z0-9_] at DE.
; Out: HL = component terminator (0 or '/'), DE = past written bytes (no NUL).
; Clobbers AF, BC, IX.
map_sfn_component:
    push hl                        ; save comp_start
    ld ix, 0
.scan:
    ld a, (hl)
    or a
    jr z, .scanned
    cp '/'
    jr z, .scanned
    cp '.'
    jr nz, .scan_next
    push hl
    pop ix                         ; IX = last '.' in component
.scan_next:
    inc hl
    jr .scan
.scanned:
    ex (sp), hl                    ; HL = comp_start, TOS = comp_end
    push ix
    pop bc
    ld a, b
    or c
    jr nz, .have_stem_end
    pop bc
    push bc                        ; BC = comp_end
.have_stem_end:
    ld a, 8
    push af
.stem_loop:
    ld a, h
    cp b
    jr nz, .stem_char
    ld a, l
    cp c
    jr z, .stem_done
.stem_char:
    pop af
    or a
    jr z, .stem_skip
    dec a
    push af
    ld a, (hl)
    call sfn_char
    ld (de), a
    inc de
    inc hl
    jr .stem_loop
.stem_skip:
    xor a
    push af
.stem_done:
    pop af
    cp 8
    jr nz, .check_ext
    ld hl, sfn_default_base
    ld bc, 4
    ldir
.check_ext:
    pop hl                         ; HL = comp_end
    push ix
    pop bc
    ld a, b
    or c
    jr z, .done
    inc bc                         ; BC = last_dot + 1
    push hl
    or a
    sbc hl, bc                     ; HL = raw ext length
    ld a, h
    or l
    pop hl
    jr z, .done
    ld a, '.'
    ld (de), a
    inc de
    push hl                        ; save comp_end
    ld h, b
    ld l, c                        ; HL = ext_start
    ld b, 3
.ext_loop:
    ld a, (hl)
    or a
    jr z, .ext_done
    cp '/'
    jr z, .ext_done
    call sfn_char
    ld (de), a
    inc de
    inc hl
    djnz .ext_loop
.ext_done:
    pop hl                         ; HL = comp_end
.done:
    ret

; Map the ASCIIZ wire path at (leaf_ptr) to Classic esxDOS 8.3 ([A-Z0-9_],
; max 8.3 per component, max 126 bytes), resolving collisions against prior
; entries in the active manifest (queue_buf, suffixes 1..99).
; Out: CF=0 with leaf_ptr=wire_buf and name_len updated; CF=1 on overflow/collision.
map_sfn_path:
    ld hl, (leaf_ptr)
    ld de, command_buf
.comp:
    call map_sfn_component
.comp_tail:
    push hl
    ld hl, command_buf + 127
    or a
    sbc hl, de
    pop hl
    jp c, wire_leaf.long
    ld a, (hl)
    or a
    jr z, .done_raw
    ld (de), a                     ; copy '/'
    inc de
    inc hl
    jp .comp
.done_raw:
    xor a
    ld (de), a
    ex de, hl
    ld de, command_buf
    or a
    sbc hl, de
    ld a, l                       ; .comp_tail already bounds the length to 127
    cp 127
    jp nc, wire_leaf.long
    ld (name_len), a
    ld c, a
    ld b, 0
    inc bc                         ; include NUL
    ld hl, command_buf
    ld de, wire_buf
    ld (leaf_ptr), de
    ldir
    ld a, (sfn_raw_only)
    or a
    ret nz                         ; raw unsuffixed SFN path for cross-batch check
    ; Check collisions against prior entries in queue_buf (0..k-1).
    ld a, (Wifi.batch_curr)
    or a
    jr z, .dedup_build
    dec a
    jr .dedup_go
.dedup_build:
    ld a, (Wifi.batch_total)
.dedup_go:
    or a
    ret z
    ld (.prior_cnt), a
    call sfn_exists_in_queue
    ret nz
    ld a, 1
    ld (sfn_batch_suffixed), a
.try_suffix:
    push af
    call sfn_build_suffixed
    jr c, .suffix_fail
    ld a, (.prior_cnt)
    call sfn_exists_in_queue
    jr nz, .suffix_ok
    pop af
    inc a
    cp 100
    jr c, .try_suffix
.dup_fail:
    ld hl, msg_dup_name
    ld (result_msg), hl
    scf
    ret
.suffix_ok:
    pop af
    or a
    ret
.suffix_fail:
    pop af
    jp wire_leaf.long
.prior_cnt: db 0
sfn_default_base: db "FILE"

sfn_char:
    cp 'a'
    jr c, .upper
    cp 'z' + 1
    jr nc, .upper
    and #DF
.upper:
    cp '0'
    jr c, .under
    cp '9' + 1
    ret c
    cp 'A'
    jr c, .under
    cp 'Z' + 1
    ret c
    cp '_'
    ret z
.under:
    ld a, '_'
    ret

; Compare B bytes at DE and HL case-insensitively (ASCII 'a'..'z' -> 'A'..'Z').
; Out: Z=1 iff equal; clobbers A, C, B, DE, HL.
compare_de_hl_ci:
    ld a, b
    or a
    ret z
.loop:
    ld a, (de)
    call .upper
    ld c, a
    ld a, (hl)
    call .upper
    cp c
    ret nz
    inc de
    inc hl
    djnz .loop
    ret
.upper:
    cp 'a'
    ret c
    cp 'z' + 1
    ret nc
    and #DF
    ret

; Input: A = number of prior entries in queue_buf (> 0).
; Out: Z=1 if wire_buf (len name_len) already exists (ASCII CI); NZ=1 if unique.
sfn_exists_in_queue:
    ld b, a
    ld hl, queue_buf + Wifi.QUEUE_MANIFEST_HEADER_BYTES
.loop:
    push bc
    ld de, Wifi.QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, de
    ld c, (hl)
    inc hl
    ld a, (name_len)
    cp c
    jr nz, .next
    push hl
    push bc
    ld b, c
    ld de, (leaf_ptr)
    call compare_de_hl_ci
    pop bc
    pop hl
    jr z, .found
.next:
    ld b, 0
    add hl, bc
    pop bc
    djnz .loop
    or 1
    ret
.found:
    pop bc
    xor a
    ret

; Input: A = number of prior entries in queue_buf (> 0).
; Checks whether wire_buf (raw unsuffixed 8.3 path) shares dir prefix,
; extension, and first 6 stem chars (or exact stem when < 6) with any entry
; in queue_buf (ASCII CI). Used only across batches when sfn_batch_suffixed != 0.
; Out: Z=1 if potential cross-batch suffix collision; NZ=1 if clear.
sfn_prefix6_exists_in_queue:
    ld (.cnt), a
    ; Compute dir1_len (including trailing '/') for wire_buf.
    ld hl, wire_buf
    ld c, 0
    ld b, 0
.d1:
    ld a, (hl)
    or a
    jr z, .d1_done
    inc hl
    inc c
    cp '/'
    jr nz, .d1
    ld b, c
    jr .d1
.d1_done:
    ld a, b
    ld (.dir1_len), a
    ; Scan leaf1 stem_len and ext_ptr/ext_len.
    ld e, a
    ld d, 0
    ld hl, wire_buf
    add hl, de
    ld (.leaf1), hl
    ld c, 0
.s1:
    ld a, (hl)
    or a
    jr z, .s1_end
    cp '.'
    jr z, .s1_end
    inc hl
    inc c
    jr .s1
.s1_end:
    ld a, c
    ld (.stem1_len), a
    ld (.ext1), hl
    ld b, 0
.e1:
    ld a, (hl)
    or a
    jr z, .e1_end
    inc hl
    inc b
    jr .e1
.e1_end:
    ld a, b
    ld (.ext1_len), a

    ld a, (.cnt)
    ld b, a
    ld hl, queue_buf + Wifi.QUEUE_MANIFEST_HEADER_BYTES
.entry:
    push bc
    ld de, Wifi.QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, de
    ld c, (hl)
    inc hl                         ; HL = entry name start, C = entry len
    push hl
    push bc
    ; Find dir2_len (including trailing '/').
    ld d, 0
    ld e, 0
    ld b, c
.d2:
    ld a, b
    or a
    jr z, .d2_done
    ld a, (hl)
    inc hl
    inc e
    cp '/'
    jr nz, .d2_next
    ld d, e
.d2_next:
    dec b
    jr .d2
.d2_done:
    ld a, (.dir1_len)
    cp d
    jr nz, .miss
    pop bc
    pop hl
    push hl
    push bc
    ld b, d
    ld de, wire_buf
    call compare_de_hl_ci
    jr nz, .miss
    ; HL = leaf2 start; compute leaf2_len = C - dir1_len.
    ld a, (.dir1_len)
    ld e, a
    ld a, c
    sub e
    ld e, a                        ; E = leaf2_len
    push hl                        ; TOS = leaf2 start
    ld c, 0                        ; C = stem2_len
.s2:
    ld a, e
    or a
    jr z, .s2_end
    ld a, (hl)
    cp '.'
    jr z, .s2_end
    inc hl
    inc c
    dec e
    jr .s2
.s2_end:
    ; Compare stem: if both >= 6 compare 6 bytes, else require equal length.
    ld a, (.stem1_len)
    cp 6
    jr c, .stem_short
    ld a, c
    cp 6
    jr c, .miss_pop
    ld b, 6
    jr .stem_cmp
.stem_short:
    cp c
    jr nz, .miss_pop
    ld b, a
.stem_cmp:
    ex (sp), hl                    ; HL = leaf2 start, TOS = ext2_ptr
    push de                        ; E = ext2_len
    ld de, (.leaf1)
    call compare_de_hl_ci
    pop de
    pop hl                         ; HL = ext2_ptr
    jr nz, .miss
    ; Compare ext (including leading '.').
    ld a, (.ext1_len)
    cp e
    jr nz, .miss
    ld b, a
    ld de, (.ext1)
    call compare_de_hl_ci
    jr nz, .miss
    pop bc
    pop hl
    pop bc
    xor a
    ret
.miss_pop:
    pop hl
.miss:
    pop bc
    pop hl
    ld b, 0
    add hl, bc
    pop bc
    dec b
    jp nz, .entry
    or 1
    ret
.cnt: db 0
.dir1_len: db 0
.leaf1: dw 0
.stem1_len: db 0
.ext1: dw 0
.ext1_len: db 0

; Validate that immediate subdirectories in the open directory (at index 0)
; map to unique destination names and do not collide with immediate files.
; Uses DIR_SEEN_BUF inside tx_buffer+320..tx_buffer+TX_BUFFER_SIZE (clear of F_READDIR).
; Reopens current dir at index 0 on success. Out: CF=0 ok, CF=1 with result_msg set.
DIR_SEEN_BUF = send_tx_buffer + 320
check_dir_unique:
    ld a, (selection_recursive)
    or a
    ret z
    ld hl, DIR_SEEN_BUF
    ld (dir_seen_ptr), hl
.pass1:
    call read_entry
    ret c
    or a
    jr z, .pass1_done
    ld a, (tx_buffer)
    bit 3, a                       ; volume label
    jr nz, .pass1
    bit 4, a                       ; directory
    jr z, .pass1
    and #06                        ; hidden or system
    jr nz, .pass1
    ld a, (tx_buffer + 1)
    cp '.'                         ; ".", "..", dot folders
    jr z, .pass1
    call .map_entry
    ret c
    call .find_seen
    jr z, .dup
    ; Append [len, bytes..., 0] if it fits in DIR_SEEN_BUF..tx_buffer+TX_BUFFER_SIZE.
    ld hl, (dir_seen_ptr)
    ld a, (name_len)
    add a, 2
    ld e, a
    ld d, 0
    push hl
    add hl, de
    jr c, .dup_pop
    ld de, send_tx_buffer + TX_BUFFER_SIZE + 1
    or a
    sbc hl, de
    pop hl
    jr nc, .dup
    ld a, (name_len)
    ld (hl), a
    inc hl
    ex de, hl
    ld hl, wire_buf
    ld c, a
    ld b, 0
    ldir
    xor a
    ld (de), a
    inc de
    ld (dir_seen_ptr), de
    jr .pass1
.dup_pop:
    pop hl
.dup:
    ld hl, msg_dup_name
    ld (result_msg), hl
    scf
    ret
.pass1_done:
    ; If no subdirs were recorded, reopen index 0 and return ok.
    ld hl, (dir_seen_ptr)
    ld de, DIR_SEEN_BUF
    or a
    sbc hl, de
    jr z, .reopen_ok
    ld hl, 0
    call reopen_directory
    ret c
.pass2:
    call read_entry
    ret c
    or a
    jr z, .reopen_ok
    ld a, (tx_buffer)
    bit 3, a
    jr nz, .pass2
    bit 4, a
    jr nz, .pass2
    call selection_matches
    jr nz, .pass2
    call .map_entry
    ret c
    call .find_seen
    jr z, .dup
    jr .pass2
.reopen_ok:
    ld hl, 0
    jp reopen_directory
; Map tx_buffer+1 component into wire_buf and set name_len.
.map_entry:
    ld hl, tx_buffer + 1
    ld de, wire_buf
    ld a, (sfn_mode)
    or a
    jr z, .map_lfn
    call map_sfn_component
    xor a
    ld (de), a
    ex de, hl
    ld de, wire_buf
    or a
    sbc hl, de
    ld a, l
    ld (name_len), a
    ret
.map_lfn:
    ld c, 0
.copy_lfn:
    ld a, (hl)
    or a
    jr z, .lfn_copied
    ld a, c
    cp NAME_MAX
    jr z, .lfn_long
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    inc c
    jr .copy_lfn
.lfn_copied:
    xor a
    ld (de), a
    ld a, c
    ld (name_len), a
    IFNDEF NEXT_UART
    ld hl, wire_buf
    ld b, 0
    call wire_map
    ENDIF
    or a
    ret
.lfn_long:
    ld hl, msg_dir_name
    ld (result_msg), hl
    scf
    ret
; Z=1 iff wire_buf (len name_len) matches any [len, bytes..., 0] in DIR_SEEN_BUF.
.find_seen:
    ld hl, DIR_SEEN_BUF
.fs_loop:
    push hl
    ld de, (dir_seen_ptr)
    or a
    sbc hl, de
    pop hl
    jr nc, .fs_miss
    ld c, (hl)
    inc hl
    ld a, (name_len)
    cp c
    jr nz, .fs_next
    push hl
    push bc
    ld b, c
    ld de, wire_buf
    call compare_de_hl_ci
    pop bc
    pop hl
    ret z
.fs_next:
    ld b, 0
    add hl, bc
    inc hl                         ; skip trailing NUL
    jr .fs_loop
.fs_miss:
    or 1
    ret

; Input: A = suffix (1..99); command_buf = unsuffixed ASCIIZ 8.3 path.
; Writes suffixed path into wire_buf and updates name_len; CF=1 if > 126 bytes.
sfn_build_suffixed:
    ld c, a
    ld hl, command_buf
    ld d, h
    ld e, l
.find_leaf:
    ld a, (hl)
    or a
    jr z, .leaf_found
    inc hl
    cp '/'
    jr nz, .find_leaf
    ld d, h
    ld e, l
    jr .find_leaf
.leaf_found:
    ld h, d
    ld l, e
.find_dot:
    ld a, (hl)
    or a
    jr z, .dot_found
    cp '.'
    jr z, .dot_found
    inc hl
    jr .find_dot
.dot_found:
    push hl                        ; TOS = ext_ptr
    or a
    sbc hl, de                     ; L = base_len (1..8)
    ld a, c
    cp 10
    ld b, 7
    jr c, .got_max
    dec b                          ; 2 digits -> max 6 base chars
.got_max:
    ld a, l
    cp b
    jr c, .keep_ok
    ld a, b                        ; A = keep_base = min(base_len, max_base)
.keep_ok:
    ex de, hl                      ; HL = leaf_start
    ld e, a
    ld d, 0
    add hl, de                     ; HL = leaf_start + keep_base
    ld de, command_buf
    or a
    sbc hl, de                     ; HL = prefix_len + keep_base
    ; Pre-check exact final length <= 126 before writing wire_buf.
    ex (sp), hl                    ; HL = ext_ptr, TOS = prefix_plus_keep
    push hl                        ; save ext_ptr
    ld b, 0
.ext_len:
    ld a, (hl)
    or a
    jr z, .ext_len_done
    inc hl
    inc b
    jr .ext_len
.ext_len_done:
    pop hl                         ; HL = ext_ptr
    pop de                         ; DE = prefix_plus_keep
    push hl                        ; TOS = ext_ptr
    ld a, c
    cp 10
    ld a, 1
    jr c, .digits_ok
    inc a
.digits_ok:
    add a, b                       ; A = digits + ext_len (1..6)
    add a, e                       ; E = prefix_plus_keep (<= 126)
    jr c, .too_long
    cp 127
    jr nc, .too_long
    ld (name_len), a
    ; Copy prefix_plus_keep bytes into wire_buf.
    push bc                        ; save C = suffix
    ld b, d
    ld c, e
    ld hl, command_buf
    ld de, wire_buf
    ldir
    pop bc
    ld a, c
    cp 10
    jr c, .ones
    ld b, '0'
.tens:
    sub 10
    inc b
    cp 10
    jr nc, .tens
    push af
    ld a, b
    ld (de), a
    inc de
    pop af
.ones:
    add a, '0'
    ld (de), a
    inc de
    pop hl                         ; HL = ext_ptr
.copy_ext:
    ld a, (hl)
    ld (de), a
    or a
    ret z
    inc hl
    inc de
    jr .copy_ext
.too_long:
    pop hl                         ; discard ext_ptr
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
    IFNDEF EMBEDDED_SENDER
    push hl
    pop ix                         ; resident NextZXOS calls use IX, dot calls HL
    ld iy, #5C3A
    ENDIF
    ld a, '*'
    ret

; CF=error, NZ=directory, Z=file. Reuse the TX buffer before any transfer.
source_is_directory:
    ld de, tx_buffer
    call esx_path_ix
    IFDEF EMBEDDED_SENDER
    call EsxDOS.EsxCall : db ESX_FSTAT
    ELSE
    rst #8
    db ESX_FSTAT
    ENDIF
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
    IFDEF EMBEDDED_SENDER
    call EsxDOS.EsxCall : db ESX_FOPENDIR
    ELSE
    rst #8
    db ESX_FOPENDIR
    ENDIF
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
    IFDEF NEXT_UART
    ld hl, path_buf
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ENDIF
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
    IFDEF EMBEDDED_SENDER
    call EsxDOS.EsxCall : db ESX_FOPEN
    ELSE
    rst #8
    db ESX_FOPEN
    ENDIF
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
    IFDEF EMBEDDED_SENDER
    call EsxDOS.EsxCall : db ESX_FCLOSE
    ELSE
    ld iy, #5C3A
    rst #8
    db ESX_FCLOSE
    ENDIF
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
    call reopen_directory
    ret c
    ld a, (p2p_check_dirs)
    or a
    call nz, check_dir_unique
    ret c
    jp .read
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
    ld a, (dir_handle)
    IFDEF EMBEDDED_SENDER
    call EsxDOS.EsxCall : db ESX_FREADDIR
    ELSE
    push hl
    pop ix
    ld iy, #5C3A
    rst #8
    db ESX_FREADDIR
    ENDIF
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
    IFDEF NEXT_UART
    ld hl, path_buf
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ENDIF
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
    IFDEF NEXT_UART
    ld hl, path_buf
    add hl, a
    ld (hl), 0
    ELSE
    ld e, a
    ld d, 0
    ld hl, path_buf
    add hl, de
    ld (hl), d
    ENDIF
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
    ld a, (handle)
    IFDEF EMBEDDED_SENDER
    call EsxDOS.EsxCall : db ESX_FREAD
    ELSE
    ld iy, #5C3A
    rst #8
    db ESX_FREAD
    ENDIF
    ret

; file_size from F_STAT (u32 at +7). CF=1: HL = message.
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
    or a
    ret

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
    IFDEF EMBEDDED_SENDER
    ld hl, 0
    ld (flow_sent), hl
    ENDIF
    call reset_pass
    call .ahead
.loop:
    ld a, (ahead_bad)
    or a
    jp nz, .changed
    call check_cancel
    jp z, .cancel
    IFDEF EMBEDDED_SENDER
    ld a, (pending_ack)
    cp 2                           ; stop immediately on early remote ER (2) or CA (3)
    jp nc, .send_fail
    ENDIF
    ld bc, (ahead_len)
    ld a, b
    or c
    jr z, .end
    ld hl, tx_buffer
    ld a, 1                        ; the bytes also update the file CRC
    call begin_block
    jr c, .send_fail
    ld bc, (send_len)
    call subtract_remaining
    IFDEF EMBEDDED_SENDER
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    call nz, advance_flow_sent
    ENDIF
    IFDEF NEXT_UART
    call advance_progress
    ENDIF
    ; The block has left tx_buffer. Next buffers the reply in its FIFO.
    ; Classic relies on ESP CTS during F_READ and draws only after SEND OK.
    call .ahead
    call wait_send_ok
    jr c, .send_fail
    IFNDEF NEXT_UART
    call advance_progress
    ENDIF
    IFDEF EMBEDDED_SENDER
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    jr z, .loop
    ld hl, (flow_sent)
    ld a, h
    or l
    jr nz, .loop
    call remaining_is_zero
    jr z, .loop
    call wait_flow_credit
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
    IFDEF EMBEDDED_SENDER
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    jr z, .cap_rem
    call flow_block_size           ; DE = #4000 / #0800 / #0400
    ex de, hl
    ld de, (flow_sent)
    or a
    sbc hl, de                     ; remaining bytes in current flow block
    push hl
    sbc hl, bc                     ; compare with TX_BUFFER_SIZE (CF=0)
    pop hl
    jr nc, .cap_rem
    ld b, h
    ld c, l
.cap_rem:
    ENDIF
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
    IFDEF NEXT_UART
    push bc
    call read_chunk
    pop hl
    jr c, .bad
    sbc hl, bc                     ; a short block would shift the mask of the next
    jr nz, .bad
    ELSE
    call read_chunk
    jr c, .bad
    ld a, b
    or c
    jr z, .bad
    ENDIF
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

; A final block may already be stored on the receiver. Only a receipt settles
; it; BREAK and transport failure must not suggest that it is safe to resend.
classify_send_failure:
    ld a, (pending_ack)
    ld hl, msg_remote
    cp 2
    jr z, .error
    IFDEF EMBEDDED_SENDER
    ld hl, msg_peer_cancel
    cp 3
    jr z, .error
    ENDIF
    ld c, a
    ld a, (delivery_possible)
    or a
    jr z, .undelivered            ; an OK before the last bytes is only a q3f1k credit
    dec c
    jr z, .confirmed
    ld hl, msg_unknown
    jr .error
.undelivered:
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

    IFDEF EMBEDDED_SENDER
; Out: DE = q3f1k flow-credit block size (#4000, #0800, or #0400).
flow_block_size:
    ld a, (peer_caps)
    ld de, #4000
    bit 2, a                       ; PEER_CAP_B16
    ret nz
    ld d, #08
    bit 1, a                       ; PEER_CAP_B2
    ret nz
    ld d, #04
    ret

; Add BC (send_len) to flow_sent; wrap to 0 when the q3f1k block completes.
advance_flow_sent:
    ld hl, (flow_sent)
    add hl, bc
    call flow_block_size
    push hl
    or a
    sbc hl, de
    pop hl
    jr c, .store
    ld hl, 0
.store:
    ld (flow_sent), hl
    ret

file_size_is_zero:
    push hl
    ld hl, file_size
    jr u32_is_zero
remaining_is_zero:
    push hl
    ld hl, remaining
u32_is_zero:
    ld a, (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    pop hl
    ret

; ZX peers match LAIN header name against the final leaf component of the
; authoritative BRXQ manifest path; PC peers receive the full relative path.
select_lain_leaf:
    ld a, (peer_kind)
    or a
    ret z
    ld hl, (leaf_ptr)
    ld a, (name_len)
    ld b, a
    ld d, h
    ld e, l
    ld c, 0
.scan:
    ld a, (hl)
    inc hl
    cp '/'
    jr z, .slash
    inc c
    jr .next
.slash:
    ld d, h
    ld e, l
    ld c, 0
.next:
    djnz .scan
    ld (leaf_ptr), de
    ld a, c
    ld (name_len), a
    ret

; Patch LAIN marker bytes at tx_buffer+10..11 while preserving HL and BC.
set_file_markers:
    ld a, (peer_kind)
    or a
    jr nz, .p2p
    IFDEF NEXT_UART
    ld a, (write_file_bytes.masked)
    or a
    ld a, 'X'                      ; masked: the CRC covers the bytes as sent
    jr nz, .pc_b11
    ENDIF
    ld a, 'T'
.pc_b11:
    ld (tx_buffer + 11), a
    ret
.p2p:
    IFDEF NEXT_UART
    ld a, (write_file_bytes.masked)
    or a
    ld a, 'X'
    jr nz, .p2p_b10
    ENDIF
    ld a, 'T'
.p2p_b10:
    ld (tx_buffer + 10), a
    ld a, (peer_caps)
    bit 0, a                       ; PEER_CAP_Q3F1K
    ret z                          ; keep 'N' (TN/XN)
    bit 2, a                       ; PEER_CAP_B16
    ld a, 'C'
    jr nz, .set_b11
    ld a, (peer_caps)
    bit 1, a                       ; PEER_CAP_B2
    ret z                          ; keep 'N' (1 KiB q3f1k)
    ld a, 'B'
.set_b11:
    ld (tx_buffer + 11), a
    ret
    ENDIF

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
    IFDEF EMBEDDED_SENDER
    ld hl, configure_cmds
    ld b, CONFIGURE_COMMANDS
.command:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push bc
    push hl
    ex de, hl
    call run_command
    pop hl
    pop bc
    jr nc, .next_cmd
    or a                           ; silence/cancel remains fatal
    scf
    ret z
    ld a, b
    sub CONFIGURE_COMMANDS - 4
    cp 3                           ; CIPCLOSE, CIPSERVER and CIPRECVMODE are
    ccf                            ; relaxed: ERROR/FAIL means already/unsupported
    ret c
.next_cmd:
    djnz .command
    ret
    ELSE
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
    ENDIF

setup_esp:
    ld hl, msg_esp
    ld (network_message), hl
    IFDEF EMBEDDED_SENDER
    ; Never call Uart.init once configured: on Next it resets baud to 115200
    ; and clears the RTS frame bit while the ESP stays at fast baud.
    ld a, (esp_configured)
    or a
    jr nz, .drain_connect
    call Uart.init
    ELSE
    call Uart.init                 ; also drains the previous file's CLOSED chatter
    ld a, (esp_configured)
    or a
    jr nz, .connect
    ENDIF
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
    ld hl, esp_flow
    res 0, (hl)                    ; fallback 115200 runs without ESP RTS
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
    jr .connect
    IFDEF EMBEDDED_SENDER
.drain_connect:
    ld b, 0                        ; drain up to 256 stray RX bytes, preserving baud/RTS
.drain_rx:
    push bc
    call Uart.uartRead
    pop bc
    jr nc, .connect
    djnz .drain_rx
    ENDIF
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
        DEFINE SENDER_USE_ESP_AT_CMD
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
    ld (probe_mode), a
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
    IFDEF EMBEDDED_SENDER
    ld a, (fold_crc)
    or a
    jp z, write_bytes
    push hl
    push bc
    call Wifi.ReadIm2Ticks
    ld (Wifi.rx_burst), hl
    pop bc
    pop hl
    call write_bytes
    ret c
    call Wifi.ReadIm2Ticks
    ld bc, (Wifi.rx_burst)
    or a
    sbc hl, bc
    ld (Wifi.rx_burst), hl
    or a
    ret
    ELSE
    jp write_bytes
    ENDIF
    ELSE
    ; Whole and unpaced also at 2 Mbaud: a NXSEND probe run sent 8 MiB that
    ; way on a real Next and the ESP lost no byte. Runs of #FF, which that run
    ; did not have, stopped a real one. The mask keeps them off the line. For a
    ; computer that cannot undo it, blocks with many #FF bytes go paced, and so
    ; does a block that ends in #FF. An ESP that holds the line itself needs none
    ; of that. It clears its quiet-line interrupt after it empties the FIFO, and a
    ; last byte that came meanwhile would stay there: that byte goes alone.
    IFDEF EMBEDDED_SENDER
    ld a, (esp_flow)
    rrca
    jr nc, .free
    dec bc
    ld a, b
    or c
    call nz, .free
    ret c
    call Uart.waitTxIdle           ; 55 ms at most
    call nc, Uart.waitTxIdle
    call write_ones.pause
    ld bc, 1
.free:
    ENDIF
    ld a, (fold_crc)
    or a
    jp z, Uart.writeBlock
    IFDEF EMBEDDED_SENDER
    ld a, (write_file_bytes.masked)
    or a
    jp nz, write_file_bytes
    ld a, (esp_flow)
    rrca
    jp c, write_file_bytes
    push bc
    add hl, bc
    dec hl
    ld a, (hl)
    ld hl, (send_ptr)
    inc a
    jr z, .ones
    ld de, ONES_STEP
    ld bc, TX_BUFFER_SIZE / ONES_STEP * 256 + ONES_SAMPLES
.sample:
    ld a, (hl)
    inc a
    jr nz, .other
    dec c
    jr z, .ones
.other:
    add hl, de
    djnz .sample
.ones:
    pop bc
    ld hl, (send_ptr)
    jp z, write_ones               ; ADD HL and DJNZ keep the Z of the last test
    jp write_file_bytes
    ENDIF

    IFNDEF EMBEDDED_SENDER
    include "next_write_file_bytes.inc"
    ENDIF
    ENDIF

    IFDEF NEXT_UART
    IFDEF EMBEDDED_SENDER
; HL = data, BC = length > 0 of a file block with many #FF bytes or one at its
; end; CF=1 as Uart.writeBlock. ESP-AT 1.7.6.0 reads its UART on two interrupts:
; 100 bytes waiting, or a line quiet for two bytes. Each takes one of 64 queue
; places and with none free the bytes stay in a 128-byte FIFO, which overflows.
; Inferred from two stops on a real KS3, gone with these bursts: #FF, high but
; for its start bit, also counts as quiet and fills that queue. A burst has no more
; bytes than the queue has places and the pause lets the ESP empty it. The last
; byte goes alone: an interrupt still at work on earlier bytes would clear its
; timeout and leave it unread in the FIFO.
write_ones:
    call CrcUpdate                 ; keeps BC and HL
    dec bc
.burst:
    ld a, b
    or a
    jr nz, .more
    ld a, c
    cp ONES_BURST + 1
    jr c, .last
.more:
    push bc
    ld bc, ONES_BURST
    call Uart.writeBlock           ; HL = next byte
    pop bc
    ret c
    call .pause
    ld a, c
    sub ONES_BURST
    ld c, a
    jr nc, .burst
    dec b
    jr .burst
.last:
    call Uart.writeBlock
    ret c
    call Uart.waitTxIdle
    call .pause
    ld bc, 1
    jp Uart.writeBlock
.pause:
    ld de, ONES_PAUSE
.wait:
    dec de
    ld a, d
    or e
    jr nz, .wait
    ret

; Switch the ESP, then this UART, to 2 Mbaud and check a full AT/OK there.
; ESP-AT 1.2.0.0, which has no passive receive, repeats and loses bytes at that
; rate: its UART interrupt and its AT task both update the free space of a
; receive buffer, and one update can undo the other. With its RTS on it reads
; the FIFO without that buffer and holds this UART while the FIFO is full.
; Boards before the KS2 lack that line and get 230400. CF=1 when the ESP does
; not answer.
esp_flow = Wifi.msg_at_uart_2000000 + 24
enable_fast:
    ld hl, cmd_receive_mode
    call run_command
    jr nc, .fast
    or a                           ; silence is no answer
    scf
    ret z
    ld a, Uart.NEXTREG_BOARD
    call Uart.readNextReg
    cp 2                           ; the KS2; the KS3 is 3
    ld hl, Wifi.msg_at_uart_230400
    ld a, 1
    jr c, .switch
    ld hl, esp_flow
    set 0, (hl)                    ; '1': RTS on
    ld a, #80                      ; the ESP may hold the line for longer than the
    ld (Uart.uart_write_full + 3), a   ; 13 ms of UART_TX_POLLS: allow 105 ms
.fast:
    ld de, Wifi.msg_at_uart_2000000 + 10
    call Uart.formatBaud2000000
    ld hl, Wifi.msg_at_uart_2000000
    ld a, 2
.switch:
    ld (Wifi.baud_request), a
    call Wifi.espSendAtCmdZ
    ret c
    call Uart.waitTxIdle
    call Wifi.WaitTwoFrames
    ld a, (Wifi.baud_request)
    ld (Wifi.fast_baud_active), a  ; from here BREAK must bring 115200 back
    dec a
    jr z, .set230400
    call Uart.setBaud2000000
    ld a, (esp_flow)
    rrca
    jr nc, .verify
    ld bc, Uart.UART_FRAME
    ld a, Uart.UART_FRAME_8N1 + #20
    out (c), a                     ; obey that RTS
    jr .verify
.set230400:
    call Uart.setBaud230400
.verify:
    call Wifi.Wifi_FlushSilence
    ld hl, cmd_at
    jp run_command
    ENDIF
    ENDIF

    IFNDEF NEXT_UART
; HL = data, BC = length. Only file blocks commit the CRC after the last byte.
; RTS holds RX. After 1536 busy samples for one byte, latch uart_tx_failed and return CF=1.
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
    ; Keep the DATA selector in D. These jumps pace the fifth poll just
    ; beyond the measured divTIESUS busy interval at 3.5 MHz.
    ld de, Uart.UART_DATA_REG * 256 + 4
.early:
    in a, (c)
    and Uart.UART_BYTE_SENDING
    jp z, .fetch
    dec e
    jp nz, .early
    ld e, (hl)
    ASSERT Uart.UART_BYTE_SENDING == #40
    in a, (c)
    add a, a                       ; TX busy moves to S, ignoring pending RX
    jp p, .ready
    or 0                           ; busy only: keep poll seven and the timeout in phase
    in a, (c)
    add a, a
    jp p, .ready
    ld de, #06FA                   ; 250 + 5 * 256 samples after the first six
.busy:
    in a, (c)
    add a, a
    jp p, .reload
    dec e
    jr nz, .busy
    dec d
    jr nz, .busy
    call Uart.uart_tx_fail
    jr .done
.reload:
    ld d, Uart.UART_DATA_REG
.fetch:
    ld e, (hl)
.ready:
    dec b
    out (c), d
    inc b
    out (c), e
    ld a, e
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

    IFDEF EMBEDDED_SENDER
; Close the active socket and consume ESP-AT's OK/ERROR so the next CIPSTART
; cannot misread CIPCLOSE's reply as CONNECT OK.
close_socket_sync:
    ld a, (socket_open)
    or a
    ret z
    xor a
    ld (socket_open), a
    ld hl, cmd_close
    call run_command
    or a
    ret

; Probe the connected TCP peer with a 19-byte LAIN PING frame, classify
; PC / Classic / Next and capabilities, close the probe socket, and assign a
; dynamic P2P op_id for Spectrum peers. CF=1 only on cancel or TX failure.
probe_peer:
    xor a
    ld (peer_kind), a              ; default: PC (compatible with PC 1.3.x)
    ld a, PEER_CAP_LFN | PEER_CAP_U32
    ld (peer_caps), a
    call reset_ack_state
    xor a
    ld (probe_len), a
    ld (tx_buffer), a
    inc a
    ld (probe_mode), a
    ld hl, ping_frame
    ld bc, PING_FRAME_LEN
    call send_block
    jr nc, .wait
    xor a
    ld (probe_mode), a
    call close_socket_sync
    ld a, (cancelled)
    or a
    jr nz, .cancel
    ld a, (pending_ack)
    or a
    jr nz, .parse                  ; peer answered (e.g. ER) before SEND OK
    ld a, (probe_len)
    or a
    jr nz, .parse
    ld hl, msg_send
    ld (network_message), hl
    scf
    ret
.wait:
    call start_timeout
    ld hl, PROBE_TIMEOUT_FRAMES
    ld (timeout_frames), hl
.wait_loop:
    ld a, (pending_ack)
    or a
    jr nz, .wait_done
    call check_cancel
    jr z, .wait_cancel
    call read_line_ack
    jr nc, .wait_done
    or a
    jr z, .wait_loop               ; +IPD consumed; re-check pending_ack
    ld hl, line_closed
    call line_equals
    jr nz, .wait_loop
    xor a
    ld (socket_open), a            ; peer already closed the probe socket
    jr .wait_done
.wait_cancel:
    xor a
    ld (probe_mode), a
    call close_socket_sync
.cancel:
    ld hl, msg_cancel
    ld (network_message), hl
    scf
    ret
.wait_done:
    xor a
    ld (probe_mode), a
    call close_socket_sync
    ld a, (cancelled)
    or a
    jr nz, .cancel
.parse:
    call parse_probe_reply
    ld a, (peer_kind)
    or a
    ret z                          ; PC keeps SendInit's static op_id (2 / #0103)
    ; Dynamic non-zero 64-bit op_id: low 32 bits from IM2_TICKS + R,
    ; high 32 bits = "P2PX" (Next) or "P2PT" (Classic) for manifest OT/OX.
    ld hl, (Wifi.IM2_TICKS)
    set 0, l                       ; guarantee non-zero op_id
    ld (Wifi.operation_state_op_id), hl
    ld a, (Wifi.IM2_TICKS + 2)
    ld (Wifi.operation_state_op_id + 2), a
    ld a, r
    ld (Wifi.operation_state_op_id + 3), a
    ld hl, p2p_op_tag
    ld de, Wifi.operation_state_op_id + 4
    ld bc, 4
    ldir
    or a
    ret

parse_probe_reply:
    ld a, (probe_len)
    cp PROBE_PREFIX_LEN + 1
    ret c
    ld de, tx_buffer
    ld hl, probe_prefix
    ld b, PROBE_PREFIX_LEN
    call Wifi.CompareDeHl
    ret nz                         ; no BRIDGEZX/2 banner -> PC 1.3.x fallback
    ; DE = tx_buffer + PROBE_PREFIX_LEN (start of target token)
    ld hl, target_pc
    ld b, 3
    push de
    call Wifi.CompareDeHl
    pop hl
    ret z                          ; "pc ": keep default PEER_PC, LFN|U32
    ex de, hl
    ld hl, target_classic
    ld b, 8
    push de
    call Wifi.CompareDeHl
    pop hl
    jr nz, .try_next
    ld bc, 8
    add hl, bc
    ld a, PEER_CLASSIC
    ld (peer_kind), a
    xor a
    ld (peer_caps), a              ; Classic needs explicit "lfn" token
    jr .skip_ver
.try_next:
    ex de, hl
    ld hl, target_next
    ld b, 5
    push de
    call Wifi.CompareDeHl
    pop hl
    ret nz                         ; unknown target -> keep PC default
    ld bc, 5
    add hl, bc
    ld a, PEER_NEXT
    ld (peer_kind), a
    ld a, PEER_CAP_LFN             ; Next always supports long names
    ld (peer_caps), a
.skip_ver:
    ld a, (hl)
    cp ' '
    jr z, .caps_start
    cp ' ' + 1
    ret c
    inc hl
    jr .skip_ver
.caps_start:
    inc hl
.cap_loop:
    ld a, (hl)
    cp ','
    jr nz, .cap_word
    inc hl                         ; skip empty comma slots (e.g. ",,,")
    jr .cap_loop
.cap_word:
    cp ' ' + 1
    ret c                          ; stop at NUL, CR, LF, or space
    ld d, h
    ld e, l                        ; DE = token start
    ld b, 0
.cap_scan:
    ld a, (hl)
    cp ','
    jr z, .cap_match
    cp ' ' + 1
    jr c, .cap_match
    inc hl
    inc b
    jr .cap_scan
.cap_match:
    push hl                        ; save delimiter position
    ld hl, cap_table
.tbl_loop:
    ld a, (hl)                     ; expected token length (0 = end)
    or a
    jr z, .tbl_done
    inc hl
    ld c, (hl)                     ; capability bitmask
    inc hl
    push af
    cp b
    jr nz, .tbl_skip
    push hl
    push de
    push bc
    call Wifi.CompareDeHl
    pop bc
    pop de
    pop hl
    jr nz, .tbl_skip
    pop af
    ld a, (peer_caps)
    or c
    ld (peer_caps), a
    jr .tbl_done
.tbl_skip:
    pop af
    push de
    ld e, a
    ld d, 0
    add hl, de
    pop de
    jr .tbl_loop
.tbl_done:
    pop hl
    jr .cap_loop
    ENDIF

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
    IFDEF EMBEDDED_SENDER
    call Uart.uartRead
    jr c, .got
    ENDIF
.poll:
    IFNDEF EMBEDDED_SENDER
    call Uart.uartRead
    jr c, .got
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
    IFDEF EMBEDDED_SENDER
    ret z                          ; timed out, carry clear
    ; Only a file receipt uses both the long timeout and ACK mode.
    ; Repaint once without HALT, leaving the parser and deadline intact.
    ld de, RECEIPT_TIMEOUT_FRAMES - RECEIPT_NOTICE_FRAMES
    sbc hl, de
    jr nz, .poll
    ld a, (read_line.mode_byte)
    dec a
    jr nz, .poll
    ld hl, UI.msg_wait_receipt
    ld (Display.last_status_ptr), hl
    call Display.RefreshStatus
    jr .poll
    ELSE
    jr nz, .poll
    ENDIF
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
    IFDEF NEXT_UART
    ld hl, line_buf
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, line_buf
    add hl, de
    ENDIF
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

; The computer flushes and publishes the file before its final reply.
wait_receipt:
    call start_timeout
    ld hl, RECEIPT_TIMEOUT_FRAMES
    ld (timeout_frames), hl
    jr wait_final_ack.check

    IFDEF EMBEDDED_SENDER
; Wait for one q3f1k flow-control OK credit; clears pending_ack/ack_count on
; success while preserving delivery_possible, and keeps ER/CA intact on error.
wait_flow_credit:
    call start_timeout
    ld hl, FLOW_CREDIT_TIMEOUT_FRAMES
    ld (timeout_frames), hl
    call wait_final_ack.check
    ret c
    xor a
    ld (pending_ack), a
    ld (ack_count), a
    ret
    ENDIF

wait_final_ack:
    call start_timeout
.check:
    ld a, (pending_ack)
    or a
    jr z, .scan
    dec a
    ret z                         ; OK/OT/OX; OR above cleared carry
    scf
    ret                           ; ER or CA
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

; '+' has already been consumed. Capture one active-mode +IPD fragment.
; CF=0 only for timeout/cancel.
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
    IFDEF EMBEDDED_SENDER
    xor a
    ld (ipd_remaining), a
    ld b, a
.len_digit:
    push bc
    call read_byte
    pop bc
    ret nc
    cp ':'
    jr z, .len_done
    cp '0'
    jr c, .ignored
    cp '9' + 1
    jr nc, .ignored
    sub '0'
    ld c, a
    ld a, (ipd_remaining)
    cp 26
    jr nc, .ignored
    ld d, a
    add a, a
    add a, a
    add a, d
    add a, a
    jr c, .ignored
    add a, c
    jr c, .ignored
    ld (ipd_remaining), a
    inc b
    jr .len_digit
.len_done:
    ld a, b
    or a
    jr z, .ignored
    ld a, (ipd_remaining)
    or a
    jr z, .ignored
    ELSE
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
    ENDIF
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
    IFDEF EMBEDDED_SENDER
    ld a, (probe_mode)
    or a
    jr z, .normal_ack
    ld a, (probe_len)
    cp PROBE_BUF_MAX
    jr nc, .probe_check
    ld e, a
    ld d, 0
    ld hl, tx_buffer
    add hl, de
    ld (hl), c
    inc hl
    ld (hl), 0
    inc a
    ld (probe_len), a
.probe_check:
    cp 4
    jr nz, .probe_banner
    ld hl, ack_er
    ld de, tx_buffer
    ld b, 4
    call Wifi.CompareDeHl
    jr z, .er
    ret
.probe_banner:
    ld a, c
    cp 10
    ret nz
    ld a, (probe_len)
    cp PROBE_PREFIX_LEN + 1
    ret c
    ld hl, probe_prefix
    ld de, tx_buffer
    ld b, PROBE_PREFIX_LEN
    call Wifi.CompareDeHl
    ret nz
    jr .ok
.normal_ack:
    ENDIF
    ld a, (ack_count)
    cp 4
    jr c, .store
    xor a
    ld (ack_count), a
.store:
    IFDEF NEXT_UART
    ld hl, ack_buf
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, ack_buf
    add hl, de
    ENDIF
    ld (hl), c
    inc a
    ld (ack_count), a
    cp 4
    ret nz
    ld hl, ack_ok
    call ack_equals
    jr z, .ok
    IFDEF EMBEDDED_SENDER
    ld hl, ack_ot
    call ack_equals
    jr z, .ot
    IFDEF NEXT_UART
    ld hl, ack_masked
    call ack_equals
    jr z, .masked
    ENDIF
    ld hl, ack_ca
    call ack_equals
    jr z, .ca
    ENDIF
    ld hl, ack_er
    call ack_equals
    jr z, .er
    xor a
    ld (ack_count), a
    ret
    IFDEF EMBEDDED_SENDER
    IFDEF NEXT_UART
.masked:
    ld hl, #1A5D                   ; LD E,L : LD A,(DE)
    ld (write_file_bytes.mask), hl
    ENDIF
.ot:
    ld hl, peer_caps
    set 5, (hl)                    ; PEER_CAP_TRAIL
    ENDIF
.ok:
    ld a, 1
    ld (pending_ack), a
    ret
    IFDEF EMBEDDED_SENDER
.ca:
    ld a, 3
    ld (pending_ack), a
    ret
    ENDIF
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
print_z equ UI.SendStatus
advance_progress equ UI.SendProgress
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
    IFNDEF NEXT_UART
cmd_rst = Wifi.msg_at_rst
    ENDIF
cmd_close_all: db "+CIPCLOSE=5", 0
configure_cmds:
    dw Wifi.msg_ate0, Wifi.msg_cipmode0, cmd_close_all
    dw Wifi.msg_at_server_off, Wifi.msg_at_ciprecvmode0
    dw Wifi.msg_at_cipdinfo, Wifi.msg_cipmux0
CONFIGURE_COMMANDS = 7
cmd_close: db "+CIPCLOSE", 0
cmd_start_prefix: db "+CIPSTART=\"TCP\",\"", 0
cmd_start_middle: db "\",", 0
cmd_send_prefix: db "+CIPSEND=", 0
    IFDEF NEXT_UART
cmd_receive_mode: db "+CIPRECVMODE?", 0
ack_masked: db "OX", 13, 10
    ENDIF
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
ack_ca = Wifi.cancel_payload
ack_ot: db "OT", 13, 10
ping_frame:
    db "LAIN"
    dd 0
    dw #FFFF
    db "FN", 0, 1, 4, "PING"
PING_FRAME_LEN = $ - ping_frame
probe_prefix: db "OK", 13, 10, "BRIDGEZX/2 "
PROBE_PREFIX_LEN = $ - probe_prefix
target_pc: db "pc "
target_classic: db "classic "
target_next: db "next "
cap_table:
    db 5, PEER_CAP_Q3F1K, "q3f1k"
    db 2, PEER_CAP_B2,    "b2"
    db 3, PEER_CAP_B16,   "b16"
    db 3, PEER_CAP_LFN,   "lfn"
    db 3, PEER_CAP_U32,   "u32"
    db 0
p2p_op_tag:
    IFDEF NEXT_UART
    db "P2PX"
    ELSE
    db "P2PT"
    ENDIF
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
msg_dup_name: db "Duplicate destination name", 0
msg_dir_empty: db "No files to send", 0
msg_changed: db "Source changed; check destination", 0
msg_resetting: db "Resetting ESP...", 0
msg_esp: db "ESP not responding; check ESP module", 0
msg_setup: db "ESP setup failed; retry", 0
msg_connect: db "Cannot connect: check IP/listener/firewall", 0
msg_send: db "Send failed; check connection", 0
msg_remote: db "Rejected; see receiver", 0
msg_peer_cancel: db "Cancelled by receiver", 0
msg_peer_update: db "Update receiver to 1.4.0+", 0
msg_unknown: db "Unconfirmed. Check PC. Any key", 0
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
host_buf = @send_work
    ASSERT host_buf == Uart.CAP_BASE, "Next sender must reuse the capture pages"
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
peer_kind = plan_ptr + 2           ; 0=PC, 1=Classic, 2=Next
peer_caps = peer_kind + 1          ; PEER_CAP_* bitmask
probe_mode = peer_caps + 1         ; 1 while capturing probe banner into tx_buffer
probe_len = probe_mode + 1         ; bytes stored in tx_buffer (0..PROBE_BUF_MAX)
flow_sent = probe_len + 1          ; bytes sent in current q3f1k block
sfn_mode = flow_sent + 2           ; 1 when translating wire names to Classic 8.3
classic_lfn_over = sfn_mode + 1    ; 1 if any path exceeds Classic LFN 65/126 bounds
p2p_checking = classic_lfn_over + 1
p2p_check_dirs = p2p_checking + 1
sfn_batch_suffixed = p2p_check_dirs + 1
sfn_raw_only = sfn_batch_suffixed + 1
dir_seen_ptr = sfn_raw_only + 1
    IFDEF NEXT_UART
dir_len = dir_seen_ptr + 2
dir_depth = dir_len + 1
dir_index = dir_depth + 1
zero_end = dir_index + 2
path_buf = zero_end
    ELSE
zero_end = dir_seen_ptr + 2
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
wire_buf = command_buf + COMMAND_BUF_SIZE
walk_save = wire_buf + NAME_MAX + 1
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
    IFDEF NEXT_UART
    IFDEF EMBEDDED_SENDER
    ASSERT low tx_buffer = 0, "the mask needs a page-aligned TX buffer"
    ENDIF
    ENDIF
    ASSERT crc_table_end - crc_table = 512, "sender CRC table changed"
    IFNDEF EMBEDDED_SENDER
    ASSERT crc_table_end <= tx_buffer, "sender CRC table overlaps TX buffer"
    ELSE
    ASSERT tx_buffer_end <= crc_table, "sender TX buffer overlaps CRC table"
    ENDIF
    ASSERT code_end <= tx_buffer, "sender code overlaps TX buffer"

    endmodule
