; Transactional HOST [PORT] storage. Caller validates text before entering.
; send_host_args points at BC bytes; paths, handle and drive belong to the caller.
; CF=1 on failure. Current CFG is rotated only after a full staged write/close.
    MACRO SEND_HOST_ESX function
    ld iy, #5C3A
    rst #8 : db function
    ENDM

STORE_ESX_FOPEN = #9A
STORE_ESX_FCLOSE = #9B
STORE_ESX_FWRITE = #9E
STORE_ESX_UNLINK = #AD
STORE_ESX_RENAME = #B0
STORE_FA_CREATE_TRUNC = #0E
store_send_host:
    push bc
    ld b, STORE_FA_CREATE_TRUNC
    ld hl, send_host_pending_path
    call .open_path
    pop bc
    ret c
    ld hl, (send_host_args)
    push hl
    pop ix
    push bc
    SEND_HOST_ESX STORE_ESX_FWRITE
    pop hl                         ; expected count
    jr c, .write_done
    or a
    sbc hl, bc
    scf
    jr nz, .write_done
    or a
.write_done:
    push af
    ld a, (send_host_handle)
    SEND_HOST_ESX STORE_ESX_FCLOSE
    pop bc                         ; C = write flags; close must also succeed
    ret c
    rr c
    ret c

    ; Rotate only after the staged write and close both succeeded. As for
    ; payload updates, never remove a backup unless the current file is closable.
    ld b, FA_READ
    call .open
    jr nc, .rotate
    cp 5                           ; an I/O error must keep the current host
    scf
    ret nz
    jr .promote
.rotate:
    ld a, (send_host_handle)
    SEND_HOST_ESX STORE_ESX_FCLOSE
    ret c
    ld hl, send_host_backup_path
    call .unlink
    ld hl, send_host_path
    ld de, send_host_backup_path
    call .rename
    ret c
.promote:
    ld hl, send_host_pending_path
    ld de, send_host_path
    call .rename
    jr c, .restore
    ld hl, send_host_backup_path
    call .unlink                   ; a removed CFG must not revive an older PC
    or a
    ret
.restore:
    ld hl, send_host_backup_path
    ld de, send_host_path
    call .rename                   ; fallback reads the backup if restore fails
    scf
    ret

    IFDEF NEXT_UART
.rename = rename_on_c
    ELSE
.rename:
    push hl
    pop ix
    ld a, SEND_HOST_DRIVE
    SEND_HOST_ESX STORE_ESX_RENAME
    ret
    ENDIF

.unlink:
    push hl
    pop ix
    ld a, SEND_HOST_DRIVE
    SEND_HOST_ESX STORE_ESX_UNLINK
    ret

; B = esxDOS mode. A = handle, CF on failure.
.open:
    ld hl, send_host_path
.open_path:
    push hl
    pop ix
    ld a, SEND_HOST_DRIVE
    SEND_HOST_ESX STORE_ESX_FOPEN
    ld (send_host_handle), a
    ret
