    module EsxDOS

    IFDEF BUILD_SEC_CORE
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
ESX_FSTAT = #AC
ESX_DRIVEINFO = #8A
ESX_P3DOS = #94
ZESARUX_ESXDOS_VERSION = #0850

FMODE_READ = #01
    IFDEF NEXT_UART
; Include FA_READ so direct SD setup can run a 1-byte F_READ after F_FTRUNCATE
; to reset NextZXOS's handle cluster cursor without closing and reopening.
FMODE_CREATE = #0F
    ELSE
FMODE_CREATE = #0E
    ENDIF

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

    macro ESX callnum
        call EsxCall : db callnum
    endm

; Calls the function in the byte after CALL. HL = path or buffer: outside dot
; commands it goes in IX, and some calls want both. esxDOS requires IY = ERR_NR
; (#5C3A) on entry; many handlers clobber it.
EsxCall:
    ex (sp), hl
    push af
    ld a, (hl)
    ld (.function), a
    pop af
    inc hl
    ex (sp), hl                 ; return after the function byte
    push hl : pop ix
    ld iy, #5C3A
    rst #8
.function: db 0
    ret

; ====================================================================
; Verificar si estamos en un directorio protegido
; Salida: Carry=1 si protegido (no escribir), Carry=0 si OK
; ====================================================================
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
    ; Classify one root component. B is zero for a path relative to /.
    ld a, (hl)
    ld b, a
    or a
    jr nz, .check
    ld hl, (open_path)
.check:
    call .protectedSystemDir
    jr z, .is_protected
    ld de, prot_live_dir
    call .cmpDir
    jr nz, .not_protected
    ld a, b
    or a
    ld a, (hl)
    jr z, .from_root
    or a
    jr z, .cwd_bin
    inc hl
    ld a, (hl)
    or a
    jr nz, .not_protected
.cwd_bin:
    ld hl, (open_path)
    jr .cmp_live_name
.from_root:
    or a
    jr z, .not_protected
    inc hl
.cmp_live_name:
    ld de, live_payload_name
    call .cmpDir
    jr nz, .not_protected
    or a                        ; exact name only, not a parent component
    jr z, .is_protected
    
.not_protected:
    or a                        ; Carry = 0 (OK)
    ret
    
.is_protected:
    ld a, ESXDOS_INTERNAL_PROTECTED
    scf                         ; Carry = 1 (Protegido)
    ret

; Z if this session blocks the top-level SYS or TMP component at HL.
.protectedSystemDir:
    ld a, (allow_system_dirs)
    or a
    ret nz
    ld de, prot_sys
    call .cmpDir
    ret z
    ld de, prot_tmp

; Match an entire component. On success A and HL identify its delimiter.
; On mismatch restore HL for the next directory test.
.cmpDir:
    push hl
.cmp_loop:
    ld a, (de)
    or a
    jr z, .cmp_end_pattern      ; Fin del patrón
    
    ld c, a                     ; Guardar char esperado
    ld a, (hl)
    cp 'a'
    jr c, .compare
    cp 'z' + 1
    jr nc, .compare
    and #DF
.compare:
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
    ret

.cmp_match:
    pop de                      ; discard original HL, keep Z
    ret

; Patrones de directorios protegidos (MAYÚSCULAS)
prot_sys: db "SYS", 0
prot_tmp: db "TMP", 0

; Buffer para directorio actual: admite hasta 255 bytes más NUL.
; Never shrink this: NextZXOS F_GETCWD writes the full path and anything past
; #7EFF lands on the #7F00 scratch (hdr_buf/fname_buf).
DIR_BUFFER_SIZE = 256
dir_buffer = #7E00

    ENDIF                       ; BUILD_SEC_CORE (split before configureDownloadDir on Classic)
    IFDEF NEXT_UART
        DEFINE ESX_INIT_HERE
    ELSE
        IFDEF BUILD_SEC_INIT
            DEFINE ESX_INIT_HERE
        ENDIF
    ENDIF
    IFDEF ESX_INIT_HERE
; HL = optional dot-command destination token, or 0 for the current directory.
; Creates one missing leaf directory, changes to it, then caches the effective CWD.
; The loader leaves dot-command space before this payload runs at #8000.
; Keep HL and IX aligned so F_MKDIR sees the same ASCIIZ path on both targets.
configureDownloadDir:
    ld a, h
    or l
    jr z, .getcwd
    ld a, (hl)
    cp '-'
    jr z, .bad_name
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
    call .chdir
    jr nc, .getcwd
    ld hl, dir_buffer
    ld a, '*'
    ESX ESX_MKDIR
    jr c, .bad
    call .chdir
    jr c, .bad
.getcwd:
    jp getCurrentDir
.chdir:
    ld hl, dir_buffer
    ld a, '*'
    ESX ESX_CHDIR
    ret
.bad_name:
    ld a, 7                      ; EINVAL — invalid destination token
.bad:
    scf
    ret
    ENDIF                       ; ESX_INIT_HERE
    IFDEF ESX_INIT_HERE
        UNDEFINE ESX_INIT_HERE
    ENDIF
    IFDEF BUILD_SEC_CORE

; Cache the CWD for the real default drive; F_GETCWD does not accept '*'.
getCurrentDir:
    xor a
    ESX ESX_GETSETDRV
    ret c
    ld hl, dir_buffer
    ESX ESX_GETCD
    ret

; ====================================================================
; BRXQ relative paths
;
; The CWD never moves: F_OPEN resolves "DIR/SUB/NAME.EXT" itself (the
; autoupdate path_update_* opens already rely on that). Keeping the CWD
; fixed lets checkProtectedPath validate each effective destination against
; the cached CWD; no per-file CHDIR runs while the client streams payload.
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
    IFDEF NEXT_UART
    call .bp_char_ok
    jr c, .bp_bad
    ENDIF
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
    call .bp_tail
    jr c, .bp_bad
    IFNDEF NEXT_UART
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
    call .bp_tail
    jr c, .bp_bad
    xor a
    ld (de), a
    ret
.bp_bad:
    ld a, ESXDOS_INTERNAL_BAD_PATH
    scf
    ret

    IFNDEF NEXT_UART
; Classic accepts long components when esxDOS reports version 0.9.0 or later. C is the current component length; the state byte stores the base
; length once a dot has been seen.
.bp_classic_ok:
    ld a, (Wifi.probe_lfn)
    cp 'l'
    ld a, (hl)
    jr z, .bp_char_ok
    push de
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
    ld d, a
    ld a, c
    sub d
    dec a
    cp 3
    jr nc, .classic_bad
    jr .classic_good
.classic_dot:
    ; Leading dots and bases over eight characters have already failed.
    ld a, (path_component_state)
    or a
    jr nz, .classic_bad
    ld a, c
    ld (path_component_state), a
.classic_good:
    pop de
    or a
    ret
.classic_bad:
    pop de
    scf
    ret
    ENDIF

; Long-name components: A = candidate char, Cy=1 when it may not appear.
; '/' is handled by the caller. Preserves every register except F.
.bp_char_ok:
    IFNDEF NEXT_UART
    ; ASCII letters are always legal. Reload the exact byte for the caller.
    and #DF
    sub 'A'
    cp 26
    ccf
    ld a, (hl)
    ret nc
    ENDIF
    cp ' '
    ret c                       ; control chars
    cp 127
    ccf
    ret c                       ; DEL and non-ASCII
    push hl
    push bc
    ld hl, path_forbidden_chars
    ld b, PATH_FORBIDDEN_COUNT
.bp_scan:
    cp (hl)
    scf
    jr z, .bp_scan_done
    inc hl
    djnz .bp_scan
    or a                        ; Cy = 0
.bp_scan_done:
    pop bc
    pop hl
    ret

; Cy=1 when the component just copied ends in '.' or ' ': esxDOS resolves "SYS."
; or "SYS " as SYS, which would bypass checkProtectedPath.
.bp_tail:
    dec de
    ld a, (de)
    inc de
    cp ' '
    scf
    ret z
    sub '.'
    sub 1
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
    ld a, '*'
    ESX ESX_MKDIR
    pop hl
    ld (hl), '/'
.mpd_next:
    inc hl
    jr .mpd_loop

; Long-name path filter ('/' separates components before .bp_char_ok runs).
path_forbidden_chars: db '\', '*', '?', '<', '>', '|', '"', ':'
PATH_FORBIDDEN_COUNT = $ - path_forbidden_chars

deleteFile:
    call closeOnly
    ; closeOnly invalidates an ambiguous firmware handle even on CF. Cleanup
    ; truth is therefore the UNLINK result: a successful removal may return ER
    ; for a CRC failure, while a failed removal remains a fatal/UNKNOWN path.
    ld a, '*'
    ld hl, (open_path)          ; exact path handed to FOPEN, flat or hierarchical
    ESX ESX_UNLINK
    ret

; ====================================================================
; Preparar archivo para escritura (con protección de directorios)
; ====================================================================
; Consume checkProtectedPath's result for the previously selected open_path.
prepareFileProtectedResult:
    jr nc, .dir_ok
    cp ESXDOS_INTERNAL_PROTECTED
    scf                         ; preserve CF=1 across cp for non-protected errors
    ret nz                      ; CWD/firmware failure remains fatal.
    ret
    
.dir_ok:
    call closeOnly
    ret c
    xor a
    ESX ESX_GETSETDRV
    ret c
    ld hl, (open_path)
    ld b, FMODE_CREATE
openFile:
    ESX ESX_FOPEN
    ret c
    ld (fhandle), a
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
    IFDEF NEXT_UART
    ld a, (direct)
    or a
    jr z, .file
    call @L2.Far : db L2E_DISK_WRITE
    ld (direct), a
    ret
.file:
    ENDIF
    ld a, (fhandle)
    push bc
    ESX ESX_FWRITE
    pop de
    ret c
    ld h, b
    ld l, c
    sbc hl, de                  ; CF=0 from ret c not taken
    ret z                       ; CF=0 when BC == DE
    scf
    ret

closeOnly:
    ld a, (fhandle)
    cp 255              ; ¿Handle inválido?
    ret z               ; Si es 255, no hay nada que cerrar

    ; FCLOSE must flush pending data; a preceding FSYNC duplicated that I/O.
    IFDEF NEXT_UART
    or a
    ld hl, buffer
    call @L2.Far : db L2E_DISK_END
    push af
    ENDIF
    ESX ESX_FCLOSE
    ld a, 255
    ld (fhandle), a
    IFDEF NEXT_UART
    inc a                       ; keeps CF
    ld (direct), a
    pop bc
    jr c, .finish_error
    rr c                        ; CF of L2E_DISK_END
    ret nc
    ELSE
    jr c, .finish_error
    or a
    ret
    ENDIF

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
    push de
    push hl
    ESX ESX_GETFREE
    jr c, .check_failed

    ; Cache every preflight result so the banner reflects space consumed by
    ; completed operations without another standalone FAT scan.
    call FreeIsVirtual
    jr z, .free_ready
.cache_free:
    call refreshDiskFree.store_free
.free_ready:
    ; Unsigned BCDE - required, propagating the low-word borrow.
    pop hl
    ex de, hl
    or a
    sbc hl, de
    pop de
    ld h, b
    ld l, c
    sbc hl, de
    jr c, .disk_full
    xor a
    ret

.check_failed:
    pop hl
    pop de
    ld a, ESXDOS_INTERNAL_DISK_QUERY
    ret

.disk_full:
    ld a, 1
    ret

fhandle db 255          ; 255 = sin handle abierto
    IFDEF NEXT_UART
direct: db 0            ; the driver page writes the file's data on the card
    ASSERT direct == fhandle + 1
    ENDIF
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
live_payload_name = path_update_final + 5

; Open the target's BRZX*.NEW for write (create/overwrite).
; Skips the CWD protected check.
; Out: Cy=1 error, A=code. Cy=0 success, fhandle set.
prepareUpdateFile:
    call closeOnly
    ret c
    ld hl, path_update_tmp
    ld b, FMODE_CREATE
    ld a, BIN_PATH_DRIVE
    jp openFile

    ENDIF                       ; BUILD_SEC_CORE (split before installUpdate on Classic)
    IFDEF NEXT_UART
        DEFINE ESX_UPD_HERE
    ELSE
        IFDEF BUILD_SEC_UPD
            DEFINE ESX_UPD_HERE
        ENDIF
    ENDIF
    IFDEF ESX_UPD_HERE
; After CRC-validated receive into BRZX.NEW: promote to /BIN/BRZX.BIN.
; Sequence: refresh BAK from current final, then promote NEW to final.
; Keep BAK after success so the loader retains a known boot fallback.
; Out: Cy=0 ok, Cy=1 fail (NEW left in place if possible; final restored if possible)
installUpdate:
    ; Ensure handle closed (caller should closeOnly first)
    call closeOnly
    ret c
    ; Never remove the bootable BAK unless FINAL is present and closable.
    ld hl, path_update_final
    ld b, FMODE_READ
    ld a, BIN_PATH_DRIVE
    call openFile
    ret c
    call closeOnly
    ret c

    ; Drop leftover BAK from a previous completed update (ignore errors)
    ld hl, path_update_bak
    call unlink_path

    ; Move live final out of the way. This must succeed before NEW can move.
    ld hl, path_update_final
    ld de, path_update_bak
    call rename_paths
    ret c

    ; Promote NEW → final
    ld hl, path_update_tmp
    ld de, path_update_final
    call rename_paths
    ret nc

.restore:
    ; NEW still present; try to put BAK back as final so .brzx stays bootable
    ld hl, path_update_bak
    ld de, path_update_final
    call rename_paths
    scf
    ret
    ENDIF                       ; ESX_UPD_HERE
    IFDEF ESX_UPD_HERE
        UNDEFINE ESX_UPD_HERE
    ENDIF
    IFDEF BUILD_SEC_CORE

; HL = path (ASCIIZ). Ignores errors.
unlink_path:
    ld a, BIN_PATH_DRIVE
.drive:
    ESX ESX_UNLINK
    ret

; HL = old path, DE = new path. Cy=1 on error.
; esxDOS wants IX = existing name, DE = new name (same ABI as FOPEN paths).
    IFDEF NEXT_UART
    include "next_rename.inc"
rename_paths = rename_on_c
    ELSE
rename_paths:
    ld a, BIN_PATH_DRIVE
.drive:
    ESX ESX_RENAME
    ret
    ENDIF

    ENDIF                       ; BUILD_SEC_CORE (split before promoteLoader on Classic)
    IFDEF NEXT_UART
        DEFINE ESX_PROMOTE_HERE
    ELSE
        IFDEF BUILD_SEC_INIT
            DEFINE ESX_PROMOTE_HERE
        ENDIF
    ENDIF
    IFDEF ESX_PROMOTE_HERE
; A reloaded image installs the loader its client staged, as an ordinary
; received file, in the receive directory. It first gets beside the loader under
; the update's NEW name, free again once the payload was promoted; the live
; loader goes only after that file is verified. On Next the receive directory
; may be on another drive than the loader, so the file is copied there.
promoteLoader:
    IFDEF NEXT_UART
    ld hl, name_loader_staged
    ld b, FMODE_READ
    ld a, '*'
    call openFile
    ret c                        ; nothing staged here
    ld (.staged), a
    ld a, 255
    ld (fhandle), a
    call prepareUpdateFile
.copy:
    jr c, .copied                ; the check below finds an incomplete copy
    ld hl, buffer
    ld bc, MAX_CHUNK
.staged = $ + 1
    ld a, 0
    ESX #9D                      ; F_READ
    jr c, .copied
    ld a, b
    or c
    ld hl, buffer
    call nz, writeChunkPtr
    jr c, .copied
    ld a, b
    or c
    jr nz, .copy
.copied:
    ld a, (.staged)
    ESX ESX_FCLOSE
    call closeOnly
    ld hl, name_loader_staged
    ld a, '*'
    call unlink_path.drive
    ELSE
    ld hl, path_update_tmp
    call .unlink_star
    ld hl, name_loader_staged
    ld de, path_update_tmp
    call .rename_star
    ret c                        ; nothing staged here
    ENDIF
    ; Verify the entire matching build, including Next's driver and dialog.
    ; The caller initializes Wifi's CRC table before entering here.
    ld hl, path_update_tmp
    ld b, FMODE_READ
    ld a, BIN_PATH_DRIVE
    call openFile
    jr c, .bad_loader_unlink
    ld hl, #FFFF
    ld (Wifi.crc_cur), hl
    ld hl, LOADER_SIZE
.read_loader:
    ld bc, #0800                  ; 2 KiB cap keeps #C000..#C7FF below Classic INIT (#D000)
    ld a, h
    cp #08
    jr nc, .loader_count
    ld b, h
    ld c, l
.loader_count:
    push hl                      ; bytes remaining
    push bc                      ; requested count
    call .read_loader_chunk
    pop de
    pop hl
    jr c, .bad_loader_close
    ld a, b
    or c
    jr z, .bad_loader_close       ; EOF before the expected length
    push hl
    ld h, d
    ld l, e
    or a
    sbc hl, bc
    pop hl
    jr c, .bad_loader_close       ; firmware returned more than requested
    or a
    sbc hl, bc
    push hl
    ld hl, buffer
    call Wifi.CrcUpdateBuf
    pop hl
    ld a, h
    or l
    jr nz, .read_loader           ; positive short reads are valid
    ld bc, 1
    call .read_loader_chunk       ; require EOF, reject any trailing bytes
    jr c, .bad_loader_close
    ld a, c
    or b
    jr nz, .bad_loader_close
    call closeOnly
    jr c, .bad_loader_unlink
    ld hl, (Wifi.crc_cur)
    ld de, LOADER_CRC
    or a
    sbc hl, de
    jr nz, .bad_loader_unlink
    jr .promote
.bad_loader_close:
    call closeOnly
.bad_loader_unlink:
    ld hl, path_update_tmp
    call .unlink_star
    scf
    ret
.promote:
    ld hl, path_loader_bak
    call .unlink_star
    jr nc, .bak_ready
    cp 5                         ; ENOENT means no stale backup existed
    jr nz, .fail_out
.bak_ready:
    ld hl, path_loader
    ld de, path_loader_bak
    call .rename_star
    ld b, 1
    jr nc, .do_promote
    cp 5                         ; ENOENT means no live loader existed
    jr nz, .fail_out
    ld b, 0
.do_promote:
    push bc
    ld hl, path_update_tmp
    ld de, path_loader
    call .rename_star
    pop bc
    jr c, .promote_fail
    dec b
    ret nz
    ld hl, path_loader_bak
    call .unlink_star
    or a                         ; live loader is promoted; ignore cleanup status
    ret
.promote_fail:
    dec b
    jr nz, .fail_out
    ld hl, path_loader_bak
    ld de, path_loader
    call .rename_star
.fail_out:
    scf
    ret
.read_loader_chunk:
    ld hl, buffer
    ld a, (fhandle)
    ESX #9D                      ; F_READ
    ret
.unlink_star = unlink_path
.rename_star = rename_paths
    ENDIF                       ; ESX_PROMOTE_HERE
    IFDEF ESX_PROMOTE_HERE
        UNDEFINE ESX_PROMOTE_HERE
    ENDIF
    IFDEF BUILD_SEC_CORE

name_loader_staged:
    IFDEF NEXT_UART
    db "BRZXN.LDR", 0
    ELSE
    db "BRZX.LDR", 0
    ENDIF
STAGED_NAME_LEN = $ - name_loader_staged - 1
path_loader:
    IFDEF NEXT_UART
    db "/DOT/BRZXN", 0
    ELSE
    db "/BIN/BRZX", 0
    ENDIF
path_loader_bak:
    IFDEF NEXT_UART
    db "/DOT/BRZXN.LBK", 0
    ELSE
    db "/BIN/BRZX.LBK", 0
    ENDIF

; Delete temp update file (CRC fail / abort)
deleteUpdateTemp:
    call closeOnly
    ; As above, report whether the bad NEW image was actually removed.
    ld hl, path_update_tmp
    jp unlink_path
    ENDIF                       ; BUILD_SEC_CORE (split before msg_upd_ren on Classic)

    IFDEF NEXT_UART
        DEFINE ESX_RELOAD_MSG_HERE
    ELSE
        IFDEF BUILD_SEC_UPD
            DEFINE ESX_RELOAD_MSG_HERE
        ENDIF
    ENDIF
    IFDEF ESX_RELOAD_MSG_HERE
; "Reload fail - reset" in the original 6px font. Each nibble indexes
; one scanline, high first. The destination survives the warm reload.
msg_upd_ren:
    hex B99B9990 0069C860 55555530 00699960 00617970 11799970
    hex 00000000 45C55550 00617970 30633330 55555530 00000000
    hex 000C0000 00000000 009A8880 0069C860 007861B0 0069C860 25C55540
msg_upd_ren_length = ($ - msg_upd_ren) / 4
    ASSERT $ - msg_upd_ren == 19 * 4
expandReloadMessage:
    ld hl, msg_upd_ren
    ld b, msg_upd_ren_length * 4
.loop:
    ld a, (hl)
    highNibbleA
    call .row
    ld a, (hl)
    inc hl
    call .row
    djnz .loop
    ret
.row:
    and 15
    push hl
    IFDEF NEXT_UART
    ld hl, .rows
    add hl, a
    ELSE
    push bc
    ld c, a
    ld b, 0
    ld hl, .rows
    add hl, bc
    ENDIF
    ld a, (hl)
    ld (de), a
    inc de
    IFNDEF NEXT_UART
    pop bc
    ENDIF
    pop hl
    ret
.rows: db 0,12,16,24,28,48,56,60,96,108,112,120,124
    ENDIF                       ; ESX_RELOAD_MSG_HERE
    IFDEF ESX_RELOAD_MSG_HERE
        UNDEFINE ESX_RELOAD_MSG_HERE
    ENDIF
    IFDEF BUILD_SEC_CORE

; ====================================================================
; Banner metadata. Classic uses M_DRIVEINFO for capacity and F_GETFREE for the
; immediate usage bar; Next uses F_GETFREE plus the driver's L2E_DRIVE.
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
    ld hl, disk_total
    ld b, 4
    call Wifi.OrBytes
    scf
    ret z                        ; call #88 only after a real drive response
    ENDIF
    xor a
    ESX ESX_DOSVERSION
    ret

    IFNDEF NEXT_UART
; esxDOS 0.9.0 answers ENOENT for this absent long name only with LFN=1; LFN=0
; rejects it as EINVAL. Preserve HL and return F_STAT status in AF for the notice.
detectLfn:
    push hl
    ld hl, lfn_probe_path
    ld de, path_buf             ; F_STAT result scratch
    ld a, '*'
    ESX ESX_FSTAT
    pop hl
    ret
lfn_probe_path: db "/BRZX.LFNX", 0
    ENDIF

; Fill disk_total and disk_free for the default drive; 0 is unknown. disk_others
; is not zero when there is another drive to change to.
; Keep interrupts enabled: NextZXOS SD I/O can fail or hang while DI.
queryDiskUsage:
    ld hl, disk_have_free
    ld b, disk_state_end - disk_have_free
    xor a
.clear:
    ld (hl), a
    inc hl
    djnz .clear
    IFDEF NEXT_UART
    call refreshDiskFree
    xor a
    call selectDrive
    ld (disk_total), hl
    ld (disk_total + 2), de
    push af
    xor a
    ESX ESX_GETSETDRV
    rrca
    rrca
    rrca
    and 31
    add a, 'A'
    ld (@msg_disk_prefix.drive), a
    pop af
    cp 2
    ret c
    ld (disk_others), a
    ret
    ELSE
    ld hl, send_tx_buffer
    ESX ESX_DRIVEINFO
    ret c
    or a
    ret z
    ld b, a                      ; mounted drives
    push bc
    xor a
    ESX ESX_GETSETDRV
    pop bc
    ld c, a
    and 7
    add a, '0'
    ld (@msg_disk_prefix.drive), a
    ld hl, home_drive
    ld a, (hl)
    or a
    jr nz, .find_active
    ld (hl), c                   ; first query: the drive .brzx was started from
.find_active:
    ld hl, send_tx_buffer
.find:
    ld a, (hl)
    cp c
    jr z, .active
    call nextDriveEntry
    djnz .find
    ld hl, send_tx_buffer        ; not listed: show the first drive
    inc b
.active:
    push hl
    call nextDriveEntry
    djnz .next_known
    ld hl, send_tx_buffer        ; the last one is followed by the first
.next_known:
    ld a, (hl)
    ld (next_drive), a
    pop hl
    cp (hl)
    jr z, .one_drive
    ld (disk_others), a
.one_drive:
    ld de, 6
    add hl, de
    ld a, (hl)
    inc a
    jr z, .virtual               ; ZEsarUX reports an all-ones virtual card
    ld de, disk_total + 3
    ld bc, 4
    lddr
    jr refreshDiskFree
.virtual:
    inc a
    ld (disk_virtual), a
    ret

; HL = M_DRIVEINFO entry: id, device, flags, 4-byte size, type and label, both
; ASCIIZ. Returns HL = the entry after it. Preserves BC.
nextDriveEntry:
    ld de, 7
    add hl, de
    call .string
.string:
    ld a, (hl)
    inc hl
    or a
    jr nz, .string
    ret
    ENDIF

; Z=1 iff BCDE is the virtual free-space sentinel. Preserves BCDEHL.
FreeIsVirtual:
    ld a, c
    and d
    and e
    inc a
    ret nz
    ld a, b
    cp #7F
    ret

refreshDiskFree:
    ld a, '*'
    ESX ESX_GETFREE
    ret c
    ; ZEsarUX esxDOS handler returns BCDE=$7FFFFFFF ("ample space").
    call FreeIsVirtual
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

; homeDrive makes the drive of the start the default one again: the system files
; are there, and on both targets F_RENAME only works on the default drive.
    IFDEF NEXT_UART
homeDrive:
    ld a, 2
    jr selectDrive
nextDrive:
    ld a, 1
; A = 0 report, 1 next SD drive, 2 restore. Returns A = SD drives, DEHL = size.
selectDrive:
    ld ix, L2.Esx
    call @L2.Far : db L2E_DRIVE
    ret
    ELSE
homeDrive:
    ld a, (home_drive)
    jr nextDrive.set
nextDrive:
    ld a, (next_drive)
.set:
    ESX ESX_GETSETDRV
    ret
home_drive: db 0
next_drive: db 0
    ENDIF

; A=available quarter-segments on entry; occupied quarter-segments on return.
; Cy=1 when total/free are unknown.
usedDiskQuarters:
    IFDEF NEXT_UART
    ASSERT disk_free == disk_have_free + 3 && disk_total == disk_have_free + 7, "L2UsedDiskQuarters disk layout changed!"
    ld hl, disk_have_free
    call @L2.Far : db L2E_USED_DISK
    ret
    ELSE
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
    ENDIF

disk_have_free: db 0
disk_virtual: db 0
disk_others: db 0
disk_free:  dw 0, 0
disk_total: dw 0, 0
disk_state_end:
    ENDIF                       ; BUILD_SEC_CORE

    endmodule
