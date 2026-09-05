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
ESX_DOSVERSION = #88
ESX_DRIVEINFO = #8A
ESX_P3DOS = #94
IDE_CAPACITY = #01B4
ZESARUX_ESXDOS_VERSION = #0850

FMODE_READ = #01
FMODE_CREATE = #0E

; Internal classifications never overlap the documented esxDOS ERR_NR values.
; Keep raw firmware failures untouched so callers can treat them as fatal.
ESXDOS_INTERNAL_PROTECTED      = #E0
ESXDOS_INTERNAL_BAD_PATH       = #E1
ESXDOS_INTERNAL_LEAF_MISMATCH  = #E2
ESXDOS_INTERNAL_DISK_QUERY     = #E3
ESXDOS_INTERNAL_CWD_FAILURE    = #E4
ESXDOS_DISK_FULL               = 1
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
    jr nc, .cwd_ok
    ; Preserve the fatal distinction: a firmware CWD failure is not a
    ; protected destination and must not enter the soft per-file ER path.
    ld a, ESXDOS_INTERNAL_CWD_FAILURE
    scf
    ret
.cwd_ok:
    ret

; Validate the cached CWD plus open_path as one effective destination.
; QueueLoadManifest calls this entry after one successful getCurrentDir.
checkProtectedPath:
    ; esxDOS devuelve "/DIR"; NextZXOS puede devolver "C:/DIR/".
    ; Cualquier otra forma falla cerrada.
    ld hl, dir_buffer
    ld a, (hl)
    cp '/'
    jr z, .rooted
    IFDEF NEXT_UART
    and #DF
    cp 'A'
    jp c, .is_protected
    cp 'Z' + 1
    jp nc, .is_protected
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

    ; At filesystem root, open_path may itself enter a protected tree.
    ld a, (hl)
    or a
    jr z, .cwd_root

    ; Only an exact live-directory CWD plus an exact live leaf is protected.
    ; A nested BRZX*.BIN remains an ordinary file.
    ld de, prot_live_dir
    call .cmpDir
    jr nz, .not_protected
    inc hl
    inc hl
    inc hl
    ld a, (hl)
    or a
    jr z, .cwd_bin
    cp '/'
    jr nz, .not_protected
    inc hl
    ld a, (hl)
    or a
    jr nz, .not_protected
.cwd_bin:
    ld hl, (open_path)
    jr .cmp_live_name

.cwd_root:
    ld hl, (open_path)
    ld de, prot_sys
    call .cmpDir
    jr z, .is_protected
    ld de, prot_tmp
    call .cmpDir
    jr z, .is_protected
    ld de, prot_live_dir
    call .cmpDir
    jr nz, .not_protected
    inc hl
    inc hl
    inc hl
    ld a, (hl)
    cp '/'
    jr nz, .not_protected
    inc hl

.cmp_live_name:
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
    ld a, ESXDOS_INTERNAL_PROTECTED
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
; Never shrink this: NextZXOS F_GETCWD writes the full path and anything past
; #7EFF lands on the #7F00 scratch (glyph_buf/hdr_buf/fname_buf).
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
; BRXQ relative paths
;
; The CWD never moves: F_OPEN resolves "DIR/SUB/NAME.EXT" itself (the
; autoupdate path_update_* opens already rely on that). Keeping the CWD
; fixed means checkProtectedDir still guards the one directory that
; matters and no per-file CHDIR runs while the client streams payload.
; ====================================================================
PATH_MAX = MAX_REL_PATH         ; must match client MAX_REL_PATH_LEN
; ASCIIZ CWD-relative path. No image copy is needed: buildPathBuf rewrites and
; NUL-terminates it before every read, and PrecreateManifestDirs zeroes byte 0
; before the samePathParent scan. dot.asm guards the extent against dir_buffer.
path_buf = #7D80                ; 128 bytes — uninit RAM
    IFNDEF NEXT_UART
path_component_state: db 0       ; Classic: base length before the dot, or 0
    ENDIF

; Validate + copy a BRXQ path into path_buf without changing its bytes.
; HL = path bytes, B = length (not ASCIIZ, 1..PATH_MAX).
; The client preserves valid ASCII spelling, but these bytes arrive off the wire:
; revalidate here so a hostile or buggy peer cannot escape the download dir.
; Out: Cy=0 OK; Cy=1 A=3 invalid path. Destroys AF, BC, DE, HL.
buildPathBuf:
    ld a, b
    or a
    jr z, .bp_bad
    cp PATH_MAX + 1
    jr nc, .bp_bad
    ld de, path_buf
    ld c, 0                     ; length of the component in progress
    IFNDEF NEXT_UART
    xor a
    ld (path_component_state), a
    ENDIF
.bp_loop:
    ld a, b
    or a
    jr z, .bp_end
    ld a, (hl)
    cp '/'
    jr z, .bp_sep
    ld a, c
    or a
    jr nz, .bp_char
    ld a, (hl)
    cp '.'                      ; blocks "." and ".." without a special case
    jr z, .bp_bad
.bp_char:
    IFNDEF NEXT_UART
    call .bp_classic_ok
    jr c, .bp_bad
    ENDIF
    ld a, (hl)
    call .bp_char_ok
    jr c, .bp_bad
    ld (de), a
    inc de
    inc hl
    dec b
    inc c
    jr .bp_loop
.bp_sep:
    ld a, c
    or a
    jr z, .bp_bad               ; leading or doubled '/'
    IFNDEF NEXT_UART
    call .bp_classic_end
    jr c, .bp_bad
    xor a
    ld (path_component_state), a
    ENDIF
    ld a, '/'
    ld (de), a
    inc de
    inc hl
    dec b
    ld c, 0
    jr .bp_loop
.bp_end:
    ld a, c
    or a
    jr z, .bp_bad               ; trailing '/'
    IFNDEF NEXT_UART
    call .bp_classic_end
    jr c, .bp_bad
    ENDIF
    xor a
    ld (de), a
    or a
    ret
.bp_bad:
    ld a, ESXDOS_INTERNAL_BAD_PATH
    scf
    ret

    IFNDEF NEXT_UART
; Classic accepts only DOS 8.3 components. C is the current component length;
; the state byte stores the base length once a dot has been seen.
.bp_classic_ok:
    push bc
    push de
    ld a, (hl)
    cp '.'
    jr z, .classic_dot
    cp '0'
    jr c, .classic_letter
    cp '9' + 1
    jr c, .classic_shape
.classic_letter:
    cp 'A'
    jr c, .classic_bad
    cp 'Z' + 1
    jr c, .classic_shape
    cp '_'
    jr nz, .classic_bad
.classic_shape:
    ld a, (path_component_state)
    or a
    jr nz, .classic_ext
    ld a, c
    cp 8
    jr nc, .classic_bad
    jr .classic_good
.classic_ext:
    ld e, c
    ld a, (path_component_state)
    ld d, a
    ld a, e
    sub d
    dec a
    cp 3
    jr nc, .classic_bad
    jr .classic_good
.classic_dot:
    ld a, c
    or a
    jr z, .classic_bad
    cp 9
    jr nc, .classic_bad
    ld a, (path_component_state)
    or a
    jr nz, .classic_bad
    ld a, c
    ld (path_component_state), a
.classic_good:
    pop de
    pop bc
    or a
    ret
.classic_bad:
    pop de
    pop bc
    scf
    ret

.bp_classic_end:
    push de
    ld a, (path_component_state)
    or a
    jr z, .classic_base_end
    ld e, c
    ld d, a
    ld a, e
    sub d
    dec a
    or a
    jr z, .classic_end_bad
    cp 4
    jr nc, .classic_end_bad
    pop de
    or a
    ret
.classic_base_end:
    ld a, c
    cp 9
    jr nc, .classic_end_bad
    pop de
    or a
    ret
.classic_end_bad:
    pop de
    scf
    ret
    ENDIF

; A = candidate char. Cy=1 when it may not appear in a path component.
; Same forbidden set as setFilenameFromWifi; '/' is handled by the caller.
.bp_char_ok:
    cp ' '
    ret c                       ; control chars
    cp 127
    jr nc, .bp_char_bad         ; DEL and non-ASCII
    push hl
    push bc
    ld c, a
    ld hl, setFilenameFromWifi.forbidden + 1
.bp_scan:
    ld a, (hl)
    or a
    jr z, .bp_char_pass
    cp c
    jr z, .bp_scan_bad
    inc hl
    jr .bp_scan
.bp_char_pass:
    ld a, c
    pop bc
    pop hl
    or a                        ; Cy = 0
    ret
.bp_scan_bad:
    pop bc
    pop hl
.bp_char_bad:
    scf
    ret
; Z=1 when the manifest path at HL/B has the same exact parent as path_buf.
; path_buf retains the most recent path which reached makePathDirs, so callers
; can suppress repeated SD writes for adjacent files in the same directory.
; Input: HL=current path bytes, B=length. Clobbers AF/BC/DE/HL.
samePathParent:
    push hl
    ld c, 0                     ; current parent length
    ld d, 0                     ; current byte offset
.spp_current:
    ld a, b
    or a
    jr z, .spp_current_done
    ld a, (hl)
    cp '/'
    jr nz, .spp_current_next
    ld c, d
.spp_current_next:
    inc d
    inc hl
    djnz .spp_current
.spp_current_done:
    ld hl, path_buf
    ld b, 0                     ; previous byte offset
    ld e, 0                     ; previous parent length
.spp_previous:
    ld a, (hl)
    or a
    jr z, .spp_previous_done
    cp '/'
    jr nz, .spp_previous_next
    ld e, b
.spp_previous_next:
    inc b
    inc hl
    jr .spp_previous
.spp_previous_done:
    ld a, e
    cp c
    jr nz, .spp_not_same
    pop hl
    ld de, path_buf
    ld b, c
.spp_compare:
    ld a, b
    or a
    ret z
    ld a, (de)
    cp (hl)
    ret nz
    inc de
    inc hl
    djnz .spp_compare
    xor a
    ret
.spp_not_same:
    pop hl
    or 1                        ; guarantee NZ
    ret

; MKDIR every directory prefix of path_buf, relative to the current CWD.
; Call only from the manifest ACK window: MKDIR is an SD write and doing it
; per file drops UART bytes on Classic, exactly like the F_GETFREE precheck.
; An existing directory returns Cy and is ignored; a genuine failure surfaces
; later as the per-file FOPEN error.
makePathDirs:
    ld hl, path_buf
.mpd_loop:
    ld a, (hl)
    or a
    ret z
    cp '/'
    jr nz, .mpd_next
    ld (hl), 0                  ; terminate at this component, MKDIR, restore
    push hl
    ld hl, path_buf
    push hl : pop ix
    ld a, '*'
    ESX ESX_MKDIR
    pop hl
    ld (hl), '/'
.mpd_next:
    inc hl
    jr .mpd_loop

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
    ; closeOnly invalidates an ambiguous firmware handle even on CF. Cleanup
    ; truth is therefore the UNLINK result: a successful removal may return ER
    ; for a CRC failure, while a failed removal remains a fatal/UNKNOWN path.
    ld a, '*'
    ld hl, (open_path)          ; exact path handed to FOPEN, flat or hierarchical
    push hl : pop ix            ; esxDOS quirk: some calls require HL=path AND IX=path
    ESX ESX_UNLINK
    ret

; ====================================================================
; Preparar archivo para escritura (con protección de directorios)
; ====================================================================
; Open the leaf in filename[] directly under the CWD.
prepareFile:
    ld hl, filename
    jr prepareFileHL

prepareFileHL:
    ld (open_path), hl
    ; --- Verificar directorio protegido ---
    call checkProtectedDir
prepareFileProtectedResult:
    jr nc, .dir_ok
    cp ESXDOS_INTERNAL_PROTECTED
    ret nz                      ; CWD/firmware failure remains fatal.
    ld a, ESXDOS_INTERNAL_PROTECTED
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
    ld hl, (open_path)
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

; Manifest loading already cached and validated the CWD. Recheck the effective
; protected path without repeating F_GETSETDRV + F_GETCD for every queued file.
prepareValidatedFileAtPath:
    ld hl, path_buf
    ld (open_path), hl
    call checkProtectedPath
    jr prepareFileProtectedResult

open_path: dw filename          ; path handed to FOPEN: filename[] or path_buf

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
    ld a, 255
    ld (fhandle), a
    jr c, .finish_error
    or a
    ret

.finish_error:
    xor a                 ; generic I/O error, never protected-dir sentinel 2
    scf
    ret

;; ====================================================================
; Comprobación de espacio en disco
; Input: A = drive, DEHL = bytes required. F_GETFREE returns 512-byte blocks in BCDE.
; Output: A=0 enough space; A=ESXDOS_DISK_FULL insufficient space;
; A=ESXDOS_INTERNAL_DISK_QUERY query failed.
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

    ; Cache every preflight result so the banner reflects space consumed by
    ; completed operations without another standalone FAT scan.
    ld a, b
    cp #7F
    jr nz, .cache_free
    ld a, c
    cp #FF
    jr nz, .cache_free
    ld a, d
    cp #FF
    jr nz, .cache_free
    ld a, e
    cp #FF
    jr z, .free_ready
.cache_free:
    ld (disk_free), de
    ld (disk_free + 2), bc
    ld a, 1
    ld (disk_have_free), a
.free_ready:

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
    ld a, ESXDOS_INTERNAL_DISK_QUERY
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
fhandle db 255          ; 255 = sin handle abierto
filename = #7F71       ; 13 bytes — uninit RAM


; Absolute paths for safe autoupdate (code space, not 13-byte filename slot)
path_update_tmp:
    IFDEF NEXT_UART
    db "/DOT/BRZXN.NEW", 0
    ELSE
    db "/BIN/BRZX.NEW", 0
    ENDIF
path_update_final:
    IFDEF NEXT_UART
    db "/DOT/BRZXN.BIN", 0
    ELSE
    db "/BIN/BRZX.BIN", 0
    ENDIF
path_update_bak:
    IFDEF NEXT_UART
    db "/DOT/BRZXN.BAK", 0
    ELSE
    db "/BIN/BRZX.BAK", 0
    ENDIF
prot_live_dir:
    IFDEF NEXT_UART
    db "DOT", 0
    ELSE
    db "BIN", 0
    ENDIF
live_payload_name:
    IFDEF NEXT_UART
    db "BRZXN.BIN", 0
    ELSE
    db "BRZX.BIN", 0
    ENDIF

; Open the target's BRZX*.NEW for write (create/overwrite).
; Skips the CWD protected check.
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
    ; As above, report whether the bad NEW image was actually removed.
    ld hl, path_update_tmp
    call unlink_path
    ret

msg_upd_ren: db "Reload fail - reset", 0
msg_upd_ren_length = $ - msg_upd_ren - 1

; ====================================================================
; Banner metadata. Classic uses M_DRIVEINFO for capacity and F_GETFREE for the
; immediate usage bar; Next uses F_GETFREE plus +3DOS IDE_CAPACITY.
; ====================================================================

; M_DOSVERSION. Cy=1 on esxDOS <= 0.8.6 (broken hook). Cy=0 otherwise:
; NextZXOS returns B='N', C='X', D=major, E=BCD minor (e.g. $0207).
; esxDOS 0.8.7+ returns HL as packed BCD nibbles
; (0.8.9 revision 0 -> $0890).
queryDosVersion:
    IFNDEF NEXT_UART
    ld a, (disk_virtual)
    or a
    jr z, .real
    ld hl, ZESARUX_ESXDOS_VERSION ; launcher's default esxmmc085.rom
    or a
    ret
.real:
    ld hl, (disk_total)
    ld a, h
    or l
    ld hl, (disk_total + 2)
    or h
    or l
    scf
    ret z                        ; call #88 only after a real drive response
    ENDIF
    xor a
    ESX ESX_DOSVERSION
    ret

; Fill disk_total and/or disk_free. Cy=1 if neither could be read.
; Keep interrupts enabled: NextZXOS SD I/O can fail or hang while DI.
queryDiskUsage:
    xor a
    ld (disk_have_free), a
    ld (disk_virtual), a
    ld hl, 0
    ld (disk_total), hl
    ld (disk_total + 2), hl
    ld (disk_free), hl
    ld (disk_free + 2), hl
    IFDEF NEXT_UART
    call refreshDiskFree
    xor a
    call queryDiskCapacity
    jr nc, .ok
    ld a, 1
    call queryDiskCapacity
    ELSE
    ld hl, path_buf
    push hl : pop ix             ; external esxDOS calls take pointers in IX
    ESX ESX_DRIVEINFO
    jr c, .ok
    or a
    jr z, .ok
    ld hl, (path_buf + 3)
    ld de, (path_buf + 5)
    ld a, h
    and l
    and d
    and e
    inc a
    jr nz, .store_total
    ld a, 1                     ; ZEsarUX reports an all-ones virtual card
    ld (disk_virtual), a
    jr .ok
.store_total:
    ld (disk_total), hl
    ld (disk_total + 2), de
    call refreshDiskFree
    ENDIF
.ok:
    ld a, (disk_virtual)
    or a
    ret nz
    ld a, (disk_have_free)
    or a
    ret nz
    ld hl, (disk_total)
    ld a, h
    or l
    ld hl, (disk_total + 2)
    or h
    or l
    scf
    ret z
    or a
    ret

refreshDiskFree:
    ld a, '*'
    ESX ESX_GETFREE
    ret c
    ; ZEsarUX esxDOS handler returns BCDE=$7FFFFFFF ("ample space").
    ld a, b
    cp #7F
    jr nz, .store_free
    ld a, c
    cp #FF
    jr nz, .store_free
    ld a, d
    cp #FF
    jr nz, .store_free
    ld a, e
    cp #FF
    jr nz, .store_free
    ld a, 1
    ld (disk_virtual), a
    ret
.store_free:
    ld (disk_free), de
    ld (disk_free + 2), bc
    ld a, 1
    ld (disk_have_free), a
    or a
    ret

    IFDEF NEXT_UART
; A=unit 0/1. +3DOS IDE_CAPACITY via M_P3DOS: C'=unit, DEHL=512-byte
; sectors, Fc=1 success (opposite polarity to esxDOS). M_P3DOS owns the
; temporary RAM7 stack for C=7.
queryDiskCapacity:
    exx
    ld b, 0
    ld c, a
    exx
    ld de, IDE_CAPACITY
    ld c, 7
    ESX ESX_P3DOS
    ccf
    ret c
    ld a, h
    or l
    or d
    or e
    scf
    ret z
    ld (disk_total), hl
    ld (disk_total + 2), de
    or a
    ret
    ENDIF

; A=available quarter-segments on entry; occupied quarter-segments on return.
; Cy=1 when total/free are unknown.
usedDiskQuarters:
    push af
    ld a, (disk_have_free)
    or a
    jr z, .unknown
    ; Pick the highest useful 16-bit window from both sector counts, then keep
    ; total below 1024 so free*52 fits without u32 maths.
    ld a, (disk_total + 3)
    or a
    jr z, .middle
    ld bc, (disk_total + 2)
    ld hl, (disk_free + 2)
    jr .normalize
.middle:
    ld a, (disk_total + 2)
    or a
    jr z, .low
    ld bc, (disk_total + 1)
    ld hl, (disk_free + 1)
    jr .normalize
.low:
    ld bc, (disk_total)
    ld hl, (disk_free)
.normalize:
    ld a, b
    and #FC
    jr nz, .shift
.ready:
    ld a, b
    or c
    jr z, .zero
    or a
    sbc hl, bc
    jr nc, .zero
    add hl, bc
.multiply:
    pop af
    push af
    push bc
    ld c, a
    ld de, hl
    ld hl, 0
    ld b, 6                     ; maximum is 52 quarter-segments
.mul:
    srl c
    jr nc, .mul_next
    add hl, de
.mul_next:
    sla e
    rl d
    djnz .mul
    pop bc
    call Wifi.Div16
    pop af
    sub l                       ; ceil((total-free)*quarters/total)
    ret
.shift:
    srl b
    rr c
    srl h
    rr l
    jr .normalize
.zero:
    pop af
    xor a
    ret
.unknown:
    pop af
    scf
    ret

disk_have_free: db 0
disk_virtual: db 0
disk_free:  dw 0, 0
disk_total: dw 0, 0

    endmodule
