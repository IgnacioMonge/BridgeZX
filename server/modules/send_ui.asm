; Send mode feeds the existing queue UI. Wire names keep the sent folder
; and its subfolders, so the PC rebuilds the tree.
    module UI

    IFNDEF NEXT_UART
; Classic .brzx -send enters here from the loader with HL = its copy of the
; arguments after "-send". The loader has checked that BASIC leaves
; SEND_RAM_LOW..SEND_RAM_END free, so the receiver's screen, stack and IM2
; can be used; BASIC then resumes with carry and A=6 (EIO) on failure.
ClassicSend:
    ld (caller_sp), sp
    ld (caller_ix), ix
    ld sp, stack_top
    push hl
    call SaveCallerState
    ld iy, #5C3A
    call Display.clrscr
    call Wifi.setup_im2
    setLineColor 0, Display.ATTR_BANNER_TOP
    setLineColor 1, Display.ATTR_BANNER_TOP
    call drawLogoPreserveBuffer
    call drawBadge
    call QueueDrawInitialShell
    call drawBannerMeta
    pop hl
    call LoadSendHost
    call SendStart
    ld a, (Sender.exit_code)
    jp ReturnToBasic

; A quoted or unambiguous single source reuses the saved HOST PORT,
; kept in /BIN/BRZX.CFG. The saved text and the arguments are joined in the
; TX buffer, free until the first transfer, and parsed as typed; a missing or
; bad file ends in the usage line. HL = arguments in and out.
LoadSendHost:
    xor a
    ld (host_typed), a
    ld a, h
    or l
    ret z
    push hl
    call Sender.skip_spaces
    call Sender.SendEndpoint.source_arg
    jr c, .saved
    pop hl
    ld a, 1
    ld (host_typed), a
    ret
.saved:
    ld b, FA_READ
    call open_host_cfg
    jr nc, .read
    cp 5                          ; only missing CFG permits recovery
    jr nz, .none
    ld hl, host_cfg_backup
    ld b, FA_READ
    call open_host_cfg_path
    jr c, .none
.read:
    ld hl, Sender.tx_buffer
    push hl
    pop ix
    ld bc, HOST_MAX + 9     ; endpoint plus CR/LF; one extra catches oversize CFG
    ld iy, #5C3A
    rst #8
    db ESX_FREAD
    push af
    push bc
    call close_host_cfg
    pop bc
    pop af
    jr c, .none
    ld hl, Sender.tx_buffer
    add hl, bc
    ld (hl), 0
    ld hl, Sender.tx_buffer
    ld bc, 0
.text:
    ld a, (hl)
    cp ' '
    jr c, .join                   ; stop at CR, LF or NUL
    inc hl
    inc c
    jr .text
.join:
    ld a, c
    cp HOST_MAX + 7
    jr nc, .none
    push hl
    ld hl, Sender.tx_buffer
    call Sender.SendEndpoint.validate
    pop hl
    jr c, .none
    ld (hl), ' '
    inc hl
    ex de, hl
    pop hl
.copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, .copy
    ld hl, Sender.tx_buffer
    ret
.none:
    pop hl
    ret

; Remember a typed HOST PORT once a send succeeds; a write error is ignored.
SaveSendHost:
    ld a, (host_typed)
    or a
    ret z
    ld de, Sender.tx_buffer
    ld hl, Sender.host_buf
    call Sender.append_z
    ld a, ' '
    ld (de), a
    inc de
    ld hl, Sender.port_buf
    call Sender.append_z
    ex de, hl
    ld de, Sender.tx_buffer
    or a
    sbc hl, de
    ld b, h
    ld c, l
    ex de, hl                     ; DE still points to the saved endpoint
    ld (send_host_args), hl
    jp store_send_host
close_host_cfg:
    ld a, (host_cfg_handle)
    ld iy, #5C3A
    rst #8
    db ESX_FCLOSE
    ret

host_cfg: db "/BIN/BRZX.CFG", 0
host_cfg_backup: db "/BIN/BRZX.CFB", 0
send_host_pending_path: db "/BIN/BRZX.CFN", 0
host_cfg_handle: db 0
host_typed: db 0
send_host_args: dw 0
send_host_path = host_cfg
send_host_backup_path = host_cfg_backup
send_host_handle = host_cfg_handle
SEND_HOST_DRIVE = '*'
    include "send_host_store.inc"
open_host_cfg = store_send_host.open
open_host_cfg_path = store_send_host.open_path
    ENDIF

SendStart:
    call Sender.start
    IFNDEF NEXT_UART
    ld (return_error), a         ; BREAK at the final key keeps the result
    or a
    call z, SaveSendHost
    ENDIF
    ld hl, (Wifi.operation_state_ok)
    ld a, h
    or l
    jr nz, .stored
    ld (Wifi.operation_state_global_dirs), hl ; no file stored, no folder on the PC
.stored:
    ; Metadata uses processed as its cursor. Only file outcomes belong in
    ; the completion summary when planning or a manifest was rejected.
    ld de, (Wifi.operation_state_failed)
    add hl, de
    ld (Wifi.operation_state_processed), hl
    ld a, (Wifi.queue_manifest_loaded)
    or a
    call nz, QueueDrawCompletionInfo
    ld a, (send_unconfirmed)
    or a
    call z, showPressKey         ; keep the destination visible for verification
    IFDEF NEXT_UART
    call WaitLastKey
    jp Wifi.ExitToNextZXOS
    ELSE
    jp WaitLastKey
    ENDIF

SendInit:
    call Wifi.QueueResetShellState
    call ResetTransferStats
    ld hl, Wifi.session_bytes_lo
    ld b, Wifi.session_elapsed_ticks - Wifi.session_bytes_lo + 1
    xor a
.clear:
    ld (hl), a
    inc hl
    djnz .clear
    ld (Wifi.discard_mode), a     ; only Wifi.recv clears it; CORE deadlines read it
    inc a
    ld (Wifi.operation_state_active), a
    ; ZX->PC op_id names the sender for the computer's banner: 2 Classic, 3 Next.
    ; Bit 8 offers to mask the files; the computer accepts with "OX".
    IFDEF NEXT_UART
    ld hl, #0103
    ld (Wifi.operation_state_op_id), hl
    ELSE
    inc a
    ld (Wifi.operation_state_op_id), a
    ENDIF
    IFDEF NEXT_UART
    call @L2.Far : db L2E_SEND  ; send colours for the bars and the chart
    ELSE
    ld a, BAR_INK_SEND
    ld (QueuePaintMiniBarAttrs.fill), a
    ld a, CHART_INK_SEND | #40
    ld (DrawEmptyBar.ink), a
    ENDIF
    ; Same status renderer and fixed count field in both directions.
    ld hl, msg_send_prefix
    ld de, msg_status_receiving_file
    ld bc, 10
    ldir
    ld hl, msg_send_destination
    call QueueDrawTopStatusBody
    ld hl, Sender.host_buf
    ld b, 28
    call putStr64Max
    ld a, ':'
    call putChar64
    ld hl, Sender.port_buf
    call putStr64
    call QueueTopStatusDone
    ld hl, msg_send_listing
SendStatus:
    jp Display.showStatusNeutral

SendFile:
    ld hl, 0
    ld (Wifi.total_size_hi), hl
    ld (Wifi.xfer_rem_hi), hl
    ; Pending work must not look complete while CRC/connection is prepared,
    ; including an empty file. SendBegin installs its actual byte denominator.
    inc hl
    ld (Wifi.total_size_lo), hl
    ld (Wifi.xfer_rem_lo), hl
    jp QueueDrawCurrentFile

SendBegin:
    ld hl, Sender.file_size
    push hl
    ld de, Wifi.total_size_lo
    ld bc, 4
    ldir
    pop hl
    ld de, Wifi.xfer_rem_lo
    ld c, 4                       ; B = 0 after LDIR
    ldir
    IFNDEF NEXT_UART
    ; An empty file reaches SendResult without a single SendProgress call.
    ld (Wifi.done_lo), bc : ld (Wifi.done_hi), bc
    ld (Wifi.rx_burst), bc
    ENDIF
    call Wifi.StartFileTimer
    call ResetTransferStats
    IFNDEF NEXT_UART
    call InitProgressGate
    ENDIF
    call QueuePaintSpeedEta
    jp showStatusReceivingFile

SendProgress:
    ld hl, Sender.remaining
    ld de, Wifi.xfer_rem_lo
    ld bc, 4
    ldir
    IFNDEF NEXT_UART
    ; Classic sends raw payload, so confirmed progress is also the wire count.
    call LoadFileProgressIntoCalc
    ld (Wifi.done_lo), hl : ld (Wifi.done_hi), de
    call SendClock
    ENDIF
    ; No graphics between the final SEND OK and the PC receipt.
    ld hl, (Sender.remaining)
    ld de, (Sender.remaining + 2)
    ld a, h
    or l
    or d
    or e
    ret z
    IFNDEF NEXT_UART
    ld bc, (Sender.send_len)
    call MaybeUpdateProgressBar
    ELSE
    call UpdateProgressBar
    call QueueDrawMiniBarCached
    ENDIF
    jp MaybeUpdateTransferInfo

    IFNDEF NEXT_UART
SendClock:
    ld hl, (Wifi.rx_burst)
    xor a
    ld (Wifi.rx_burst), a
    ld (Wifi.rx_burst + 1), a
    ld de, (Wifi.rx_ticks)
    add hl, de
    ld (Wifi.rx_ticks), hl
    ret nc
    ld hl, (Wifi.rx_ticks + 2)
    inc hl
    ld (Wifi.rx_ticks + 2), hl
    ret
    ENDIF

SendResult:
    ld a, (Sender.exit_code)
    or a
    jr nz, .failed
    IFNDEF NEXT_UART
    call SendClock
    call ChartSample            ; first: UpdateProgressBar completes the chart
    ELSE
    call UpdateTransferInfo     ; first: a small file has no speed until now
    ENDIF
    call UpdateProgressBar
    call Wifi.QueueMarkCurrentOk
    jp Wifi.AddSessionBytes
.failed:
    push hl
    call Wifi.QueueMarkCurrentFail
    ld a, (Sender.delivery_possible)
    or a
    jr z, .reason
    ld a, (Sender.pending_ack)
    or a
    jr nz, .reason
    inc a
    ld (send_unconfirmed), a
    IFDEF NEXT_UART
    ld a, (Wifi.batch_curr)
    call QueueRowForIndex
    call @L2.Far : db L2E_UNCERTAIN
    ELSE
    ld a, (font64_y)
    call QueueClearCrcAtRow
    ENDIF
    ld hl, msg_send_unknown
    call QueuePrintCrcAtCol
    ld c, ATTR_STATUS_WARN
    jr .show
.reason:
    ld c, ATTR_STATUS_FAIL
.show:
    pop hl
    jp Display.showStatus

msg_send_prefix: db "  Sending "    ; the status skips leading blanks
msg_send_destination: db "ZX -> ", 0
msg_send_listing: db "Listing files", 0
msg_send_unknown: db "??", 0
msg_completion_check: db " CHK ", 0
    endmodule

    module Sender
; Count, size and partition the complete selection before networking.
; Every BRXQ manifest is sent before the first file on one TCP connection.
send_single:
    ld hl, (leaf_ptr)
    ld de, path_buf
    or a
    sbc hl, de
    ld a, l
    ld (dir_len), a
    ld (wire_base), a             ; the wire name is the leaf alone
    call plan_file
    jp c, plan_error
    jp send_batches

send_directory:
    ld a, 1
    ld (directory_mode), a
    ld a, (dir_len)
    ld (root_len), a
    call set_wire_base            ; the sent folder's own name leads every wire name
    sub 1
    sbc a, a
    and 1                         ; an unnamed root is no folder on the PC
    ld (dirs_counted), a
.scan:
    call next_directory_file
    jp c, plan_error
    or a
    jr z, .scanned
    ; Count each folder once, at its first file. dirs_counted trails the
    ; depth+1 levels open here and is clamped when a folder is left.
    ld a, (dir_depth)
    inc a
    ld hl, dirs_counted
    ld b, (hl)
    ld (hl), a
    sub b
    IFDEF NEXT_UART
    ld hl, (Wifi.operation_state_global_dirs)
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, (Wifi.operation_state_global_dirs)
    add hl, de
    ENDIF
    ld (Wifi.operation_state_global_dirs), hl
    call wire_leaf                ; partition with the same name length as the manifest
    jp c, plan_error
    call plan_file
    jp c, plan_error
    jr .scan
.scanned:
    call rewind_selection
    jp nc, send_batches
    jp plan_error

; F_STAT returns u32 bytes at +7. The transfer still computes its CRC and
; exact size from the open file; metadata never substitutes for the wire CRC.
plan_size:
    call stat_size
    ret nc
.error:
    ld (result_msg), hl
    scf
    ret

plan_file:
    call plan_size
    ret c
    ld hl, (Wifi.operation_state_global_files)
    inc hl
    ld (Wifi.operation_state_global_files), hl
    ld de, 1000
    or a
    sbc hl, de
    jr nc, .too_many
    ld de, file_size
    ld hl, Wifi.operation_state_total_bytes
    call Wifi.AddSessionBytes.add_u32
    ld hl, msg_too_large
    jr c, plan_size.error
    call plan_partition
    call check_classic_lfn_bounds
    or a
    ret
.too_many:
    ld hl, msg_many_files
    jr plan_size.error

; Flag classic_lfn_over if the current wire path exceeds Classic esxDOS 0.9.0
; LFN bounds (> 126 total bytes or any component > 65 bytes).
check_classic_lfn_bounds:
    ld a, (name_len)
    cp 127
    jr nc, .over
    ld hl, (leaf_ptr)
    ld b, a
    ld c, 0
.scan:
    ld a, (hl)
    inc hl
    cp '/'
    jr z, .reset
    inc c
    ld a, c
    cp 66
    jr nc, .over
    jr .next
.reset:
    ld c, 0
.next:
    djnz .scan
    ret
.over:
    ld a, 1
    ld (classic_lfn_over), a
    ret

; Mirror build_batch's conservative buffer boundary during the first pass so
; BRXQ's total-manifests field is known before the first metadata byte.
plan_partition:
    ld a, (Wifi.operation_state_next_ordinal)
    or a
    jr z, .new
    cp UI.QUEUE_MAX_FILES
    jr z, .new
    ld hl, (Wifi.operation_state_next_offset)
    ld de, QUEUE_BUF_SIZE - (NAME_MAX + Wifi.QUEUE_MANIFEST_ENTRY_BYTES)
    or a
    sbc hl, de
    jr c, .add
.new:
    ld hl, (Wifi.operation_state_total_manifests)
    inc hl
    ld (Wifi.operation_state_total_manifests), hl
    ld hl, Wifi.QUEUE_MANIFEST_HEADER_BYTES
    ld (Wifi.operation_state_next_offset), hl
    ld hl, 0
    ld (Wifi.operation_state_next_ordinal), hl
.add:
    ld hl, (Wifi.operation_state_next_offset)
    ld de, Wifi.QUEUE_MANIFEST_ENTRY_BYTES
    add hl, de
    ld a, (name_len)
    IFDEF NEXT_UART
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    add hl, de
    ENDIF
    ld (Wifi.operation_state_next_offset), hl
    ld hl, Wifi.operation_state_next_ordinal
    inc (hl)
    ret

send_batches:
    ld hl, (Wifi.operation_state_global_files)
    ld a, h
    or l
    ld hl, msg_dir_empty
    jp z, plan_success
    ld hl, (Wifi.operation_state_total_bytes)
    ld de, (Wifi.operation_state_total_bytes + 2)
    ld bc, Wifi.operation_state_global_ascii
    call format_size
    ld hl, Wifi.operation_state_global_ascii
    ld b, 8
    call pad_ascii
    call first_batch
    jp c, plan_error
    ; Keep the accepted Next queue preview visible while the connection is
    ; prepared. Later payload batches replace it as their files are sent.
    call Wifi.QueueManifestReady
    call UI.QueueCommitManifestView
    ld a, 1
    ld (Wifi.batch_curr), a
    call UI.SendFile
    xor a
    ld (Wifi.batch_curr), a
    call setup_esp
    jp c, send_network_error
    call probe_peer
    jp c, send_network_error
    ld a, (peer_kind)
    or a
    jr nz, .p2p_start
    call setup_esp
    jp c, send_network_error
.metadata_batch:
    call check_cancel
    jp z, send_network_error.cancel
    call send_manifest
    jp c, plan_error
    call advance_manifest
    jr z, .metadata_done
    call build_batch
    jp c, plan_error
    jr .metadata_batch
.metadata_done:
    call rewind_selection
    jp c, plan_error
    call reset_batch_cursor
    ; Single-manifest sends already hold the exact manifest in queue_buf and
    ; committed it before setup_esp; skip the redundant third directory pass.
    ld hl, (Wifi.operation_state_total_manifests)
    dec hl
    ld a, h
    or l
    jr z, .send
.payload_batch:
    call save_walk
    call build_batch
    jp c, plan_error
    call Wifi.QueueManifestReady
    call UI.QueueCommitManifestView
    call restore_walk              ; walk the batch again to open each file
    jp c, plan_error
.send:
    ld hl, Wifi.batch_curr
    inc (hl)
    ; Reject a changed enumeration before sending another file.
    call processed_vs_files
    jp nc, plan_changed
    call next_stored_leaf
    jp c, plan_error
    call send_path
    or a
    ret nz
    ld a, (Wifi.batch_curr)
    ld hl, Wifi.batch_total
    cp (hl)
    jr nz, .send
    ld hl, Wifi.operation_state_next_ordinal
    inc (hl)
    call processed_vs_files
    jr nz, .payload_batch
    call Wifi.OperationBytesComplete
    jp nz, plan_changed
    ld hl, msg_ok
    jp plan_success

; Spectrum-to-Spectrum P2P loop: one TCP connection per manifest so the
; receiver can run its normal per-manifest WAIT_NEXT lifecycle.
.p2p_start:
    ld a, (peer_caps)
    and PEER_CAP_U32
    ld hl, msg_peer_update
    jp z, plan_fail
    ld a, (peer_kind)
    cp PEER_CLASSIC
    jr nz, .p2p_ready
    ld a, (peer_caps)
    and PEER_CAP_LFN
    jr z, .p2p_sfn
    ld a, (classic_lfn_over)
    or a
    jr z, .p2p_ready
.p2p_sfn:
    call replan_sfn
    jp c, plan_error
    jr .p2p_connect
.p2p_ready:
    call p2p_validate_unique
    jp c, plan_error
    call rewind_selection
    jp c, plan_error
    call reset_batch_cursor
    ld hl, (Wifi.operation_state_total_manifests)
    dec hl
    ld a, h
    or l
    jr z, .p2p_ready_one
    call first_batch
    jp c, plan_error
    call rewind_selection
    jp c, plan_error
    call reset_batch_cursor
    jr .p2p_connect
.p2p_ready_one:
    call finish_manifest           ; write dynamic P2P op_id into Manifest #1
    jr .p2p_connect
.p2p_next_batch:
    call save_walk
    call build_batch
    jp c, plan_error
    call Wifi.QueueManifestReady
    call UI.QueueCommitManifestView
    call restore_walk              ; walk the batch again to open each file
    jp c, plan_error
.p2p_connect:
    ld hl, peer_caps
    res 5, (hl)                    ; clear PEER_CAP_TRAIL; negotiated per manifest
    IFDEF NEXT_UART
    ld hl, #00AF                   ; reset mask to XOR A : NOP until peer replies OX
    ld (write_file_bytes.mask), hl
    ENDIF
    call setup_esp
    jp c, send_network_error
    call check_cancel
    jp z, send_network_error.cancel
    call send_manifest
    jp c, plan_error
    ld a, (peer_caps)
    and PEER_CAP_TRAIL
    ld hl, msg_peer_update
    jp z, plan_fail
.p2p_send:
    ld hl, Wifi.batch_curr
    inc (hl)
    call processed_vs_files
    jp nc, plan_changed
    call next_stored_leaf
    jp c, plan_error
    call send_path
    or a
    ret nz
    ld a, (Wifi.batch_curr)
    ld hl, Wifi.batch_total
    cp (hl)
    jr nz, .p2p_send
    call close_socket_sync
    ld hl, Wifi.operation_state_next_ordinal
    inc (hl)
    call processed_vs_files
    jr nz, .p2p_next_batch
    call Wifi.OperationBytesComplete
    jp nz, plan_changed
    ld hl, msg_ok
plan_success:
    ld c, UI.ATTR_STATUS_OK
    call Display.showStatus
    xor a
    ld (exit_code), a
    ret

; Switch wire_leaf to Classic 8.3 SFN mode, recount total_manifests using
; build_batch so collision-suffixed lengths partition identically, rebuild
; Manifest #1, and refresh the queue preview UI.
replan_sfn:
    ld a, 1
    ld (sfn_mode), a
    ld hl, 0
    ld (Wifi.operation_state_total_manifests), hl
    call p2p_validate_unique
    ret c
    call rewind_selection
    ret c
    call reset_batch_cursor
    ld hl, (Wifi.operation_state_total_manifests)
    dec hl
    ld a, h
    or l
    jr z, .commit_one
    call first_batch
    ret c
    call rewind_selection
    ret c
    call reset_batch_cursor
    jr .commit
.commit_one:
    call finish_manifest
.commit:
    call Wifi.QueueManifestReady
    call UI.QueueCommitManifestView
    or a
    ret

; Validate operation-wide P2P filename and directory uniqueness before TCP #2.
; When sfn_mode != 0, also counts operation_state_total_manifests.
; Out: CF=0 unique, CF=1 with result_msg set.
p2p_validate_unique:
    ld a, 1
    ld (p2p_checking), a
    ld (p2p_check_dirs), a
    call rewind_selection
    jp c, .fail
    call reset_batch_cursor
    ld a, (directory_mode)
    or a
    jr z, .batch_loop
    call check_dir_unique
    jp c, .fail
.batch_loop:
    xor a
    ld (sfn_batch_suffixed), a
    call build_batch
    jp c, .fail
    ld a, (sfn_mode)
    or a
    jr z, .chk_cross
    ld hl, (Wifi.operation_state_total_manifests)
    inc hl
    ld (Wifi.operation_state_total_manifests), hl
.chk_cross:
    ld a, (directory_mode)
    or a
    jp z, .next_batch
    ; Forward cross-batch check if prior + current < global_files.
    ld hl, (Wifi.operation_state_processed)
    ld a, (Wifi.batch_total)
    ld e, a
    ld d, 0
    add hl, de
    ld de, (Wifi.operation_state_global_files)
    or a
    sbc hl, de
    jr nc, .chk_rev
    call save_walk
    xor a
    ld (p2p_check_dirs), a
    ld a, (sfn_mode)
    ld (sfn_raw_only), a
.fwd_loop:
    call next_directory_file
    jr c, .cross_fail
    or a
    jr z, .fwd_done
    call wire_leaf
    jr c, .cross_fail
    ld a, (Wifi.batch_total)
    call sfn_exists_in_queue
    jr z, .cross_dup
    ld a, (sfn_mode)
    ld hl, sfn_batch_suffixed
    and (hl)
    jr z, .fwd_loop
    ld a, (Wifi.batch_total)
    call sfn_prefix6_exists_in_queue
    jr nz, .fwd_loop
.cross_dup:
    ld hl, msg_dup_name
    ld (result_msg), hl
.cross_fail:
    xor a
    ld (sfn_raw_only), a
    jr .fail
.fwd_done:
    xor a
    ld (sfn_raw_only), a
    call restore_walk
    jr c, .fail
    ld a, 1
    ld (p2p_check_dirs), a
.chk_rev:
    ; Reverse cross-batch check only when sfn_mode != 0, batch suffixed, and prior > 0.
    ld a, (sfn_mode)
    ld hl, sfn_batch_suffixed
    and (hl)
    jr z, .next_batch
    ld hl, (Wifi.operation_state_processed)
    ld a, h
    or l
    jr z, .next_batch
    call save_walk
    xor a
    ld (p2p_check_dirs), a
    ld a, 1
    ld (sfn_raw_only), a
    call rewind_selection
    jr c, .cross_fail
    ld bc, (Wifi.operation_state_processed)
.rev_loop:
    ld a, b
    or c
    jr z, .rev_done
    push bc
    call next_directory_file
    pop bc
    jr c, .cross_fail
    or a
    jr z, .rev_done
    push bc
    call wire_leaf
    pop bc
    jr c, .cross_fail
    push bc
    ld a, (Wifi.batch_total)
    call sfn_exists_in_queue
    pop bc
    jr z, .cross_dup
    dec bc
    jr .rev_loop
.rev_done:
    xor a
    ld (sfn_raw_only), a
    call restore_walk
    jr c, .fail
    ld a, 1
    ld (p2p_check_dirs), a
.next_batch:
    call advance_manifest
    jp nz, .batch_loop
    xor a
    ld (p2p_checking), a
    ld (p2p_check_dirs), a
    ld (sfn_raw_only), a
    ret
.fail:
    xor a
    ld (p2p_checking), a
    ld (p2p_check_dirs), a
    ld (sfn_raw_only), a
    scf
    ret
send_network_error:
    ld hl, (network_message)
    ld a, (cancelled)
    or a
    jr z, .store
.cancel:
    ld hl, msg_cancel
.store:
    ld (result_msg), hl
    jp plan_error

first_batch:
    call reset_batch_cursor
build_batch:
    xor a
    ld (Wifi.batch_curr), a
    ld (Wifi.batch_total), a
    ld hl, (Wifi.operation_state_processed)
    ld (queue_buf + 28), hl
    ld hl, queue_buf + Wifi.QUEUE_MANIFEST_HEADER_BYTES
    ld (plan_ptr), hl
    ld h, a                       ; A remains 0 from xor a above
    ld l, a
    ld (queue_buf + 6), hl
    ld (queue_buf + 8), hl
.fill:
    ; Reserve the longest valid leaf before advancing the directory handle.
    ; ponytail: reserve a maximum record (up to 134 spare bytes per batch);
    ; use exact lookahead only if batch density becomes a measured bottleneck.
    ld hl, (plan_ptr)
    ld de, queue_buf + QUEUE_BUF_SIZE - (NAME_MAX + Wifi.QUEUE_MANIFEST_ENTRY_BYTES)
    or a
    sbc hl, de
    jr nc, .show
    ld a, (Wifi.batch_total)
    cp UI.QUEUE_MAX_FILES
    jr z, .show
    ld a, (directory_mode)
    or a
    jr z, .single
    call next_directory_file
    jr c, .error
    or a
    jr z, .show
    jr .entry
.single:
    ld a, (Wifi.batch_total)
    or a
    jr nz, .show
.entry:
    call plan_size
    jr c, .error
    call wire_leaf
    jr c, .error
    ld a, (p2p_checking)
    or a
    jr z, .no_dup_chk
    ld a, (sfn_mode)
    or a
    jr nz, .no_dup_chk
    ld a, (Wifi.batch_total)
    or a
    jr z, .no_dup_chk
    call sfn_exists_in_queue
    jr nz, .no_dup_chk
    ld hl, msg_dup_name
    ld (result_msg), hl
    scf
    ret
.no_dup_chk:
    call plan_entry
    jr c, .changed
    jr .fill
.show:
    ld a, (Wifi.batch_total)
    or a
    jr z, .changed
    ld (queue_buf + 5), a
    call finish_manifest
    or a
    ret
.changed:
    ld hl, msg_changed
    ld (result_msg), hl
.error:
    scf
    ret

finish_manifest:
    ld hl, brxq_prefix
    ld de, queue_buf
    ld bc, 5
    ldir
    ld hl, Wifi.operation_state_global_ascii
    ld de, queue_buf + 10
    ld c, 8
    ldir
    ; The operation state mirrors header offsets 18..39; offset 28 keeps the
    ; batch base that build_batch stored there.
    ld hl, (queue_buf + 28)
    push hl
    ld hl, Wifi.operation_state_op_id
    ld c, 40 - 18
    ldir
    pop hl
    ld (queue_buf + 28), hl
    ret

send_manifest:
    call reset_ack_state
    ld hl, (plan_ptr)
    ld de, queue_buf
    or a
    sbc hl, de
    ld (file_size), hl
    call reset_pass
    ld (file_size + 2), hl
    ld bc, (file_size)
    ld hl, queue_buf
    call CrcUpdate
    ld hl, (crc_work)
    ld (file_crc), hl
    ld hl, Wifi.msg_manifest_name
    ld (leaf_ptr), hl
    ld a, 8
    ld (name_len), a
    call BuildHeader
    call send_block
    jr c, .failed
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    jr z, .hdr_credit_ok
    call wait_flow_credit
    jr c, .failed
.hdr_credit_ok:
    ld hl, queue_buf
    ld (plan_ptr), hl
    ld hl, (file_size)
    ld (remaining), hl
    ld hl, 0
    ld (remaining + 2), hl
.body:
    ld hl, (remaining)
    ld a, h
    or l
    jr z, .receipt
    ld b, h
    ld c, l
    ld de, TX_BUFFER_SIZE
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    jr z, .chunk_cap
    ld d, #04                      ; 1024 B q3f1k manifest chunks
.chunk_cap:
    or a
    sbc hl, de
    jr c, .send
    ld b, d
    ld c, e
.send:
    push bc
    ld hl, (plan_ptr)
    call send_block
    pop bc
    jr c, .failed
    ld hl, (plan_ptr)
    add hl, bc
    ld (plan_ptr), hl
    call subtract_remaining
    ld a, (peer_caps)
    and PEER_CAP_Q3F1K
    jr z, .body
    ld hl, (remaining)
    ld a, h
    or l
    jr z, .receipt
    call wait_flow_credit
    jr c, .failed
    jr .body
.receipt:
    call start_timeout
    ld hl, MANIFEST_TIMEOUT_FRAMES
    ld (timeout_frames), hl
    call wait_final_ack.check
    ret nc
.failed:
    call classify_send_failure
    or a
    ret z
    ld (result_msg), hl
    scf
    ret

advance_manifest:
    ld a, (Wifi.batch_total)
    IFDEF NEXT_UART
    ld hl, (Wifi.operation_state_processed)
    add hl, a
    ELSE
    ld e, a
    ld d, 0
    ld hl, (Wifi.operation_state_processed)
    add hl, de
    ENDIF
    ld (Wifi.operation_state_processed), hl
    ld hl, Wifi.operation_state_next_ordinal
    inc (hl)
processed_vs_files:
    ld hl, (Wifi.operation_state_processed)
    ld de, (Wifi.operation_state_global_files)
    or a
    sbc hl, de
    ret

rewind_selection:
    ld a, (directory_mode)
    or a
    jp z, validate_leaf
    ld a, (root_len)
    ld (dir_len), a
    xor a
    ld (dir_depth), a
    ld h, a
    ld l, a
    jp reopen_directory

; build_batch reads a whole batch ahead; the payload pass walks it again
; from this copy to open each stored name.
reset_batch_cursor:
    ld hl, 0
    ld (Wifi.operation_state_processed), hl
    inc hl
    ld (Wifi.operation_state_next_ordinal), hl
    ret

    ASSERT dir_depth == dir_len + 1 && dir_index == dir_depth + 1 && path_buf == dir_index + 2 && dir_stack == path_buf + PATH_MAX + 1 && WALK_SAVE_SIZE == 4 + PATH_MAX + 1 + DIR_STACK_SIZE
save_walk:
    ld hl, dir_len
    ld de, walk_save
    ld bc, WALK_SAVE_SIZE
    ldir
    ret

restore_walk:
    ld a, (directory_mode)
    or a
    ret z
    ld hl, walk_save
    ld de, dir_len
    ld bc, WALK_SAVE_SIZE
    ldir
    ld hl, (dir_index)
    jp reopen_directory

; The manifest holds each file's wire name. Walk to the stored name for
; F_OPEN, and stop if its wire name no longer matches.
next_stored_leaf:
    ld a, (directory_mode)
    or a
    jr z, .wire                    ; a single file keeps its stored path
    call next_directory_file       ; A=1 file, A=0 end, CF error
    ret c
    or a
    jr z, .changed
.wire:
    call wire_leaf
    ret c
    call Wifi.QueueFindCurrentName
    ld a, (name_len)
    cp b
    jr nz, .changed
    ld de, (leaf_ptr)
    call Wifi.CompareDeHl
    jr nz, .changed
    ret
.changed:
    ld hl, msg_changed
    ld (result_msg), hl
    scf
    ret

plan_changed:
    ld hl, msg_changed
    jr plan_fail
plan_error:
    ld hl, (result_msg)
plan_fail:
    ld (result_msg), hl
    ld a, 1
    ld (exit_code), a
    jp Display.showStatusFail

plan_entry:
    ld hl, Wifi.batch_total
    inc (hl)
    ld a, (hl)
    ld hl, (plan_ptr)
    ld (hl), a
    inc hl
    ld b, h
    ld c, l
    ld hl, (file_size)
    ld de, (file_size + 2)
    push bc
    call format_size
    pop hl
    ; Four-digit MiB values need whole units to fit the six-byte entry.
    ld a, e
    sub l
    cp Wifi.QUEUE_MANIFEST_SIZE_BYTES + 1
    jr c, .fits
    push hl
    IFDEF NEXT_UART
    ld a, (file_size + 2)
    ld c, a
    ld a, 1
    call format_size.far
    ELSE
    ld hl, (size_whole)
    ld a, (file_size + 2)
    bit 3, a
    jr z, .rounded
    inc hl
.rounded:
    ld a, 'M'
    call format_size.integer
    ENDIF
    pop hl
.fits:
    ld b, Wifi.QUEUE_MANIFEST_SIZE_BYTES
    call pad_ascii
    ld de, file_size
    ld hl, queue_buf + 6
    call Wifi.AddSessionBytes.add_u32
    ret c                         ; file sizes changed since the initial scan
    ld hl, (plan_ptr)
    ld de, Wifi.QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, de
    ld a, (name_len)
    ld (hl), a
    inc hl
    ex de, hl
    ld hl, (leaf_ptr)
    ld c, a
    ld b, 0
    ldir
    ld (plan_ptr), de
    or a
    ret

; Replace format_size's NUL and remaining fixed field bytes with spaces.
pad_ascii:
.scan:
    ld a, (hl)
    or a
    jr z, .spaces
    inc hl
    djnz .scan
    ret
.spaces:
    ld (hl), ' '
    inc hl
    djnz .spaces
    ret

; DEHL=bytes, BC=ASCIIZ destination, DE returns the NUL position.
; Match the receiver's B / rounded-up K / one-decimal M presentation.
format_size:
    IFDEF NEXT_UART
    xor a
.far:
    call @L2.Far : db L2E_FORMAT_SIZE
    ret
    ELSE
    ld (size_dest), bc
    ld a, d
    or a
    jr nz, .mega
    ld a, e
    cp 16
    jr nc, .mega
    or a
    jr nz, .kilo
    ld a, h
    cp 4
    jr nc, .kilo
    ld a, 'B'
    jr .integer
.kilo:
    ld bc, 1023
    add hl, bc
    jr nc, .shift
    inc de
.shift:
    ld b, 10
    call Wifi.ShiftRightN_32
    ld a, 'K'
.integer:
    push af
    ld de, (size_dest)
    call append_number
    pop af
    jr .suffix
.mega:
    ld a, e
    and 15
    ld c, a
    ld b, 4
.whole:
    srl d
    rr e
    djnz .whole
    ld (size_whole), de
    ld e, c
    ld d, 0
    ; Fraction is at most 20 bits; fraction*10 + 0.5 MiB fits 24 bits.
    add hl, hl : rl e : rl d
    push de
    push hl
    add hl, hl : rl e : rl d
    add hl, hl : rl e : rl d
    pop bc
    add hl, bc
    ex de, hl
    pop bc
    adc hl, bc
    ex de, hl
    ; Match ties-to-even at exact .25/.75 MiB boundaries.
    ld a, h
    or l
    jr nz, .round
    ld a, e
    and 31
    cp 8
    ld a, e
    jr z, .rounded
.round:
    ld a, e
    add a, 8
.rounded:
    rrca : rrca : rrca : rrca
    and 15
    ld hl, (size_whole)
    cp 10
    jr c, .fraction
    inc hl
    xor a
.fraction:
    push af
    ld de, (size_dest)
    call append_number
    ld a, '.'
    ld (de), a
    inc de
    pop af
    add a, '0'
    ld (de), a
    inc de
    ld a, 'M'
.suffix:
    ld (de), a
    inc de
    xor a
    ld (de), a
    ret

size_dest = command_buf
size_whole = command_buf + 2
    ENDIF
msg_many_files: db "Maximum 999 files per selection", 0
msg_too_large: db "Selection must be under 4 GiB", 0
brxq_prefix = Wifi.ManifestMatchesActiveOperation.magic
    endmodule
