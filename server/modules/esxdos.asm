    module EsxDOS

ESX_GETSETDRV = #89
ESX_FOPEN = #9A
ESX_FCLOSE = #9B
ESX_FWRITE = #9E
ESX_GETFREE = #B1
ESX_UNLINK = #AD
ESX_GETCD = #A8             ; Obtener directorio actual
ESX_CHDIR = #A9
ESX_MKDIR = #AA
ESX_RENAME = #B0

FMODE_READ = #01
FMODE_CREATE = #0E
    IFDEF NEXT_UART
BIN_PATH_DRIVE = '$'
    ELSE
BIN_PATH_DRIVE = '*'
    ENDIF

; esxDOS requires IY = ERR_NR (#5C3A) on entry; many handlers clobber it.
    macro ESX callnum
        ld iy, #5C3A
        rst #8 : db callnum
    endm

; ====================================================================
; Verificar si estamos en un directorio protegido
; Salida: Carry=1 si protegido (no escribir), Carry=0 si OK
; ====================================================================
checkProtectedDir:
    call getCurrentDir
    jr c, .is_protected         ; Sin CWD fiable, no escribir
    
    ; 3. Comparar con directorios protegidos. esxDOS devuelve "/DIR";
    ; NextZXOS puede devolver "C:/DIR/". Cualquier otra forma falla cerrada.
    ld hl, dir_buffer
    ld a, (hl)
    cp '/'
    jr z, .rooted
    IFDEF NEXT_UART
    and #DF
    cp 'A'
    jr c, .is_protected
    cp 'Z' + 1
    jr nc, .is_protected
    inc hl
    ld a, (hl)
    cp ':'
    jr nz, .is_protected
    inc hl
    ld a, (hl)
    cp '/'
    jr nz, .is_protected
    ELSE
    jr .is_protected
    ENDIF
.rooted:
    inc hl
    
    ; Verificar /SYS  
    ld de, prot_sys
    call .cmpDir
    jr z, .is_protected
    
    ; Verificar /TMP  
    ld de, prot_tmp
    call .cmpDir
    jr z, .is_protected

    ; Keep the live payload safe while allowing ordinary /BIN files and the
    ; separate .NEW autoupdate path. /BIN subdirectories are not the live path.
    ld de, prot_bin
    call .cmpDir
    jr nz, .not_protected
    inc hl
    inc hl
    inc hl
    ld a, (hl)
    or a
    jr z, .cmp_live_name
    cp '/'
    jr nz, .not_protected
    inc hl
    ld a, (hl)
    or a
    jr nz, .not_protected
.cmp_live_name:
    ld hl, filename
    ld de, live_payload_name
.cmp_live_payload:
    ld a, (de)
    or a
    jr z, .cmp_live_end
    ld c, a
    ld a, (hl)
    cp 'a'
    jr c, .cmp_live_char
    cp 'z' + 1
    jr nc, .cmp_live_char
    and #DF
.cmp_live_char:
    cp c
    jr nz, .not_protected
    inc hl
    inc de
    jr .cmp_live_payload
.cmp_live_end:
    ld a, (hl)
    or a
    jr z, .is_protected
    
.not_protected:
    or a                        ; Carry = 0 (OK)
    ret
    
.is_protected:
    scf                         ; Carry = 1 (Protegido)
    ret

; Compara directorio (case-insensitive)
; HL = string actual (después de /), DE = string esperado (ej: "BIN")
; Z=1 si coincide el directorio
.cmpDir:
    push hl
.cmp_loop:
    ld a, (de)
    or a
    jr z, .cmp_end_pattern      ; Fin del patrón
    
    ld c, a                     ; Guardar char esperado
    ld a, (hl)
    and #DF                     ; Force uppercase (a-z -> A-Z)
    cp c
    jr nz, .cmp_fail            ; No coincide
    
    inc hl
    inc de
    jr .cmp_loop
    
.cmp_end_pattern:
    ; Patrón terminó, verificar que dir también termine o sea subdir
    ld a, (hl)
    or a                        ; Fin de string = match exacto
    jr z, .cmp_match
    cp '/'                      ; Subdirectorio = también protegido
    jr z, .cmp_match
    
.cmp_fail:
    pop hl
    or 1                        ; Z = 0 (no coincide)
    ret

.cmp_match:
    pop hl
    xor a                       ; Z = 1 (coincide)
    ret

; Patrones de directorios protegidos (MAYÚSCULAS)
prot_sys: db "SYS", 0
prot_tmp: db "TMP", 0

; Buffer para directorio actual: admite hasta 255 bytes más NUL.
DIR_BUFFER_SIZE = 256
dir_buffer = #7E00

; HL = optional dot-command destination token, or 0 for the current directory.
; Creates one missing leaf directory, changes to it, then caches the effective CWD.
; The loader leaves dot-command space before this payload runs at #8000.
; Keep HL and IX aligned so F_MKDIR sees the same ASCIIZ path on both targets.
configureDownloadDir:
    ld a, h
    or l
    jr z, .getcwd
    ld de, dir_buffer
    ld b, DIR_BUFFER_SIZE - 1
.copy:
    ld a, (hl)
    or a
    jr z, .copied
    cp 13
    jr z, .copied
    cp ' '
    jr z, .copied
    cp ':'                       ; same-drive paths only
    jr z, .bad_name
    ld (de), a
    inc hl
    inc de
    djnz .copy
    ld a, (hl)                   ; accept exactly 255 chars only if terminated
    or a
    jr z, .copied
    cp 13
    jr z, .copied
    cp ' '
    jr nz, .bad_name
.copied:
    xor a
    ld (de), a
    ld hl, dir_buffer
    call .chdir
    jr nc, .getcwd
    ld hl, dir_buffer
    push hl : pop ix
    ld a, '*'
    ESX ESX_MKDIR
    jr c, .bad
    ld hl, dir_buffer
    call .chdir
    jr c, .bad
.getcwd:
    jr getCurrentDir
.chdir:
    push hl : pop ix
    ld a, '*'
    ESX ESX_CHDIR
    ret
.bad_name:
    ld a, 7                      ; EINVAL — invalid destination token
.bad:
    scf
    ret

; Cache the CWD for the real default drive; F_GETCWD does not accept '*'.
getCurrentDir:
    xor a
    ESX ESX_GETSETDRV
    ret c
    ld hl, dir_buffer
    push hl : pop ix
    ESX ESX_GETCD
    ret

; ====================================================================
; Build filename from caller-provided ASCIIZ input at HL.
; ====================================================================
setFilenameFromWifi:
    ld de, filename
    ld b, 12
    ld c, 1                  
.sf_loop:
    ld a, (hl)
    or a
    jr z, .sf_done
    cp 32 : jr c, .sf_ctrl      ; control chars < 32 → underscore
    jr nz, .sf_filter
    ld a, c : or a : ld a, 32 : jr z, .sf_filter
.sf_ctrl:
    ld a, '_'
.sf_filter:
    cp 127 : jr z, .sf_ctrl     ; DEL → underscore
    push hl : push bc
    ld hl, .forbidden : ld b, a
.sf_chk:
    ld a, (hl) : or a : jr z, .sf_ok
    cp b : jr z, .sf_bad
    inc hl : jr .sf_chk
.sf_bad:
    ld b, '_'
.sf_ok:
    ld a, b : pop bc : pop hl
    jr .sf_store
.forbidden: db '/', '\', '*', '?', '<', '>', '|', '"', ':', 0
.sf_store:
    ld (de), a
    inc de : inc hl : xor a : ld c, a
    djnz .sf_loop
.sf_done:
    xor a : ld (de), a
    ret

deleteFile:
    call closeOnly
    push af                     ; always try cleanup, but preserve FCLOSE failure
    ld a, '*'
    ld hl, filename
    push hl : pop ix            ; esxDOS quirk: some calls require HL=path AND IX=path
    ESX ESX_UNLINK
    jr c, .delete_failed
    pop af
    ret
.delete_failed:
    pop af
    scf
    ret

; ====================================================================
; Preparar archivo para escritura (con protección de directorios)
; ====================================================================
prepareFile:
    ; --- Verificar directorio protegido ---
    call checkProtectedDir
    jr nc, .dir_ok
    
    ; Directorio protegido - retornar código 2, sin mensaje
    ld a, 2
    scf
    ret
    
.dir_ok:
    call closeOnly
    jr nc, .closed
    xor a
    ld c, 0
    scf
    ret
.closed:
    xor a
    ESX ESX_GETSETDRV
    jr nc, .drv_ok
    ld hl, msg_drv_err
    ld c, 2
    scf
    ret
.drv_ok:
    ld hl, filename
    push hl : pop ix            ; esxDOS FOPEN here requires HL=path + IX=path
    ld b, FMODE_CREATE
    ESX ESX_FOPEN
    jr c, .err

    ld (fhandle), a
    ret
.err:
    ld hl, msg_fopen_err
    ld c, 3
    scf
    ret

writeChunkPtr:
    ld a, (fhandle)
    ld ix, hl
    push bc
    ESX ESX_FWRITE
    pop de
    jr c, .fwrite_err_ptr
    ld a, b
    cp d
    jr nz, .partial_write
    ld a, c
    cp e
    jr nz, .partial_write

    or a
    ret

.partial_write:
    ld hl, msg_fwrite_partial
    ld c, 1
    scf
    ret
.fwrite_err_ptr:
    ld hl, msg_fwrite
    ld c, 2
    scf
    ret

closeOnly:
    ld a, (fhandle)
    cp 255              ; ¿Handle inválido?
    ret z               ; Si es 255, no hay nada que cerrar

    ; FCLOSE must flush pending data; a preceding FSYNC duplicated that I/O.
    ESX ESX_FCLOSE
    jr c, .finish_error
    ld a, 255
    ld (fhandle), a
    or a
    ret

.finish_error:
    ld a, 255               ; handle state is unknown: never reuse it
    ld (fhandle), a
    xor a                 ; generic I/O error, never protected-dir sentinel 2
    scf
    ret

;; ====================================================================
; Comprobación de espacio en disco
; Input: A = drive, DEHL = bytes required. F_GETFREE returns 512-byte blocks in BCDE.
; Output: A=0 enough space; A=1 insufficient space; A=2 query failed.
; ====================================================================
checkDiskSpace:
    push af
    ; ceil(required bytes / 512), kept as a 32-bit DEHL value.
    ld a, h
    and 1
    or l
    ld c, a
    ld b, 9
    call Wifi.ShiftRightN_32
    ld a, c
    or a
    jr z, .blocks_ready
    inc hl
    ld a, h
    or l
    jr nz, .blocks_ready
    inc de
.blocks_ready:
    pop af
    push hl
    push de
    ESX ESX_GETFREE
    jr c, .check_failed

    pop hl              ; required high word
    ld a, b
    cp h
    jr nz, .cmp_hi_done
    ld a, c
    cp l
    jr nz, .cmp_hi_done

    pop hl              ; required low word
    ld a, d
    cp h
    jr nz, .cmp_lo_done
    ld a, e
    cp l
    jr c, .disk_full
    jr .space_ok

.cmp_lo_done:
    jr c, .disk_full
    jr .space_ok

.cmp_hi_done:
    pop hl              ; discard required low word
    jr c, .disk_full

.space_ok:
    xor a
    ret

.check_failed:
    pop de
    pop hl
    ld a, 2
    ret

.disk_full:
    ld a, 1
    ret

; ====================================================================
; Comprobar límite de tamaño (2 MB exactos permitidos)
; Input: DEHL = bytes
; ====================================================================
checkFileSizeLimit:
    ld a, d
    or a
    jr nz, .too_big
    
    ld a, e
    cp #20
    jr c, .ok
    jr nz, .too_big
    ld a, h
    or l
    jr nz, .too_big
    
.ok:
    or a
    ret

.too_big:
    scf
    ret

msg_fwrite db "FW", 0
msg_fwrite_partial db "FW short", 0
msg_drv_err db "Drv", 0
msg_fopen_err db "FO", 0
msg_err_a db " err A=", 0
msg_fopen_file db 13, "F:", 0
fhandle db 255          ; 255 = sin handle abierto
filename = #7F71       ; 13 bytes — uninit RAM


; Absolute paths for safe autoupdate (code space, not 13-byte filename slot)
path_update_tmp:
    IFDEF NEXT_UART
    db "/BIN/BRZXN.NEW", 0
    ELSE
    db "/BIN/BRZX.NEW", 0
    ENDIF
path_update_final:
    IFDEF NEXT_UART
    db "/BIN/BRZXN.BIN", 0
    ELSE
    db "/BIN/BRZX.BIN", 0
    ENDIF
path_update_bak:
    IFDEF NEXT_UART
    db "/BIN/BRZXN.BAK", 0
    ELSE
    db "/BIN/BRZX.BAK", 0
    ENDIF
prot_bin: db "BIN", 0
live_payload_name:
    IFDEF NEXT_UART
    db "BRZXN.BIN", 0
    ELSE
    db "BRZX.BIN", 0
    ENDIF

; Open /BIN/BRZX.NEW for write (create/overwrite). Skips CWD protected check.
; Out: Cy=1 error, A=code. Cy=0 success, fhandle set.
prepareUpdateFile:
    call closeOnly
    jr nc, .up_closed
    xor a
    ld c, 0
    scf
    ret
.up_closed:
    ld hl, path_update_tmp
    push hl : pop ix
    ld b, FMODE_CREATE
    ld a, BIN_PATH_DRIVE
    ESX ESX_FOPEN
    jr c, .up_err
    ld (fhandle), a
    or a
    ret
.up_err:
    ld hl, msg_fopen_err
    ld c, 2
    scf
    ret

; After CRC-validated receive into BRZX.NEW: promote to /BIN/BRZX.BIN.
; Sequence: refresh BAK from current final, then promote NEW to final.
; Keep BAK after success so the loader retains a known boot fallback.
; Out: Cy=0 ok, Cy=1 fail (NEW left in place if possible; final restored if possible)
installUpdate:
    ; Ensure handle closed (caller should closeOnly first)
    ld a, (fhandle)
    cp 255
    jr z, .closed
    call closeOnly
    jr nc, .closed
    xor a
    ld c, 0
    scf
    ret
.closed:
    ; Never remove the bootable BAK unless FINAL is present and closable.
    ld hl, path_update_final
    push hl : pop ix
    ld b, FMODE_READ
    ld a, BIN_PATH_DRIVE
    ESX ESX_FOPEN
    jr c, .ren_fail
    ld (fhandle), a
    call closeOnly
    jr c, .ren_fail

    ; Drop leftover BAK from a previous completed update (ignore errors)
    ld hl, path_update_bak
    call unlink_path

    ; Move live final out of the way. This must succeed before NEW can move.
    ld hl, path_update_final
    ld de, path_update_bak
    call rename_paths
    jr c, .ren_fail

    ; Promote NEW → final
    ld hl, path_update_tmp
    ld de, path_update_final
    call rename_paths
    jr c, .restore

    ; Success: retain BAK for the loader fallback.
    or a
    ret

.restore:
    ; NEW still present; try to put BAK back as final so .brzx stays bootable
    ld hl, path_update_bak
    ld de, path_update_final
    call rename_paths
.ren_fail:
    ld hl, msg_upd_ren
    ld c, 1
    scf
    ret

; HL = path (ASCIIZ). Ignores errors.
unlink_path:
    ld a, BIN_PATH_DRIVE
    push hl : pop ix
    ESX ESX_UNLINK
    ret

; HL = old path, DE = new path. Cy=1 on error.
; esxDOS wants IX = existing name, DE = new name (same ABI as FOPEN paths).
rename_paths:
    ld a, BIN_PATH_DRIVE
    push hl : pop ix            ; IX = old path
    ESX ESX_RENAME
    ret

; Delete temp update file (CRC fail / abort)
deleteUpdateTemp:
    call closeOnly
    push af                     ; always try cleanup, but preserve FCLOSE failure
    ld hl, path_update_tmp
    call unlink_path
    jr c, .delete_failed
    pop af
    ret
.delete_failed:
    pop af
    scf
    ret

msg_upd_ren: db "Rollback - reset", 0


    endmodule
