    module Wifi

    IFDEF BUILD_SEC_CORE
; =============================================================================
; IM2 TIMER — 50/60Hz tick counter independent of ROM/FRAMES
; Vector table at #FE00-#FF00, ISR at #FCFC, 32-bit counter at #FC00
; =============================================================================
IM2_TABLE  = #FE00            ; 257-byte vector table (#FE00-#FF00)
IM2_VECTOR = #FC              ; table filled with #FC → ISR at #FCFC
IM2_ISR    = #FCFC            ; ISR copied below the vector table
IM2_TICKS  = #FC00            ; 32-bit tick counter; deadlines use low word

    IFNDEF NEXT_UART
LFN_NOTICE_TICKS = IM2_TICKS + 4
LFN_NOTICE_BYTE = @LFN_NOTICE_COL64 / 2
    ASSERT (@LFN_NOTICE_COL64 & 1) == 1
    ENDIF

    IFDEF NEXT_UART
stats_tick_hz: db 50
fast_baud_active: db 0
baud_request: db 0

; Cache the nominal frame IRQ rate.  This runs on cold and warm payload entry,
; unlike Uart.init which a warm autoupdate may skip.
ReadStatsTickHz:
    ld bc, @Uart.NEXTREG_SELECT
    ld a, #05                  ; Peripheral 1: bit 2 selects 50/60 Hz
    out (c), a
    ld bc, @Uart.NEXTREG_DATA
    in a, (c)
    and #04
    ld a, 50
    jr z, .storeStatsTickHz
    ld a, 60
.storeStatsTickHz:
    ld (stats_tick_hz), a
    ret
    ENDIF

setup_im2:
    di
    ; Fill 257-byte vector table at #FE00-#FF00 with #FC
    ld hl, IM2_TABLE
    ld (hl), IM2_VECTOR
    ld de, IM2_TABLE + 1
    ld bc, 256
    ldir
    ; Copy ISR to its fixed #FCFC slot
    ld hl, .isr_data
    ld de, IM2_ISR
    ld bc, .isr_end - .isr_data
    ldir
    ld hl, 0
    ld (IM2_TICKS), hl
    ld (IM2_TICKS + 2), hl
    IFNDEF NEXT_UART
    xor a
    ld (LFN_NOTICE_TICKS), a
    ENDIF
    ; Activate IM2
    ld a, high IM2_TABLE
    ld i, a
    im 2
    IFDEF NEXT_UART
    call ReadStatsTickHz
    call @Uart.enableTurbo
    ENDIF
    ei
    ret

.isr_data:
    push af                 ; preserve interrupted condition flags
    push hl
    IFDEF NEXT_UART
    ; One entry for both sources, as measured on hardware: with the capture
    ; armed, "near full" means a UART request and anything else is a frame.
    ld a, (@Uart.cap_on)
    or a
    jr z, .isr_tick
    push bc
    ld bc, @Uart.UART_TX
    in a, (c)
    ld l, a
    and @Uart.UART_ERROR_MASK
    jr z, .isr_no_err
    push hl
    ld hl, @Uart.uart_rx_errors
    or (hl)
    ld (hl), a
    pop hl
.isr_no_err:
    bit 3, l
    jr z, .isr_frame
    ld a, (@Uart.cap_wr_h)
    cp high @Uart.CAP_END
    jr nc, .isr_full
    ld h, a
    ld l, 0
    inc b                   ; status #133B -> data #143B
.isr_drain:
    in a, (c)               ; 384 bytes wait: 256 need no status test
    ld (hl), a
    inc l
    jr nz, .isr_drain
    inc h
    ld a, h
    ld (@Uart.cap_wr_h), a
    pop bc
    jr .isr_done
.isr_full:
    ; No page left: stop asking once; the rest waits in the FIFO. Bit 0 of
    ; cap_on (set by capArm) clear means it already stopped: this is a frame.
    ld hl, @Uart.cap_on
    bit 0, (hl)
    jr z, .isr_frame
    res 0, (hl)
    ld bc, @Uart.NEXTREG_SELECT
    in a, (c)               ; keep the selection NextZXOS may be using
    nextreg #C6, 0
    out (c), a
    pop bc
    jr .isr_done
.isr_frame:
    pop bc
.isr_tick:
    ENDIF
    ; Bytewise increment makes the no-carry frame path cheaper than the old
    ; 16-bit load/inc/store while retaining a 32-bit epoch for long statistics.
    ld hl, IM2_TICKS
    inc (hl)
    jr nz, .isr_done
    inc hl
    inc (hl)
    jr nz, .isr_done
    inc hl
    inc (hl)
    jr nz, .isr_done
    inc hl
    inc (hl)
.isr_done:
    IFNDEF NEXT_UART
    ld hl, LFN_NOTICE_TICKS
    ld a, (hl)
    or a
    jr z, .isr_return
    dec (hl)
    jr nz, .isr_return
    ; Erase five glyph scans, preserving the adjacent half-cell and footer rule.
    push bc
    ld hl, #5780 + LFN_NOTICE_BYTE       ; y=167
    ld b, 5
.isr_lfn_row:
    ld a, (hl)
    and #F0
    ld (hl), a
    ld c, 31 - LFN_NOTICE_BYTE
    xor a
.isr_lfn_byte:
    inc l
    ld (hl), a
    dec c
    jr nz, .isr_lfn_byte
    ld l, #A0 + LFN_NOTICE_BYTE          ; y=168..171
    inc h
    res 3, h                            ; #57 wraps to #50 at the cell boundary
    djnz .isr_lfn_row
    pop bc
.isr_return:
    ENDIF
    pop hl
    pop af
    ei
    reti
.isr_end:
    ASSERT IM2_ISR + (.isr_end - .isr_data) <= IM2_TABLE, "IM2 ISR overlaps vector table!"

; The IM2 writer can run only between instructions.
ReadIm2Ticks:
    ld hl, (IM2_TICKS)
    ret

; A large file at 115200 baud can take more than a full 24-bit tick cycle.
; Short deadlines deliberately keep using ReadIm2Ticks and its low word.
ReadIm2Ticks32:
.retry:
    ld de, (IM2_TICKS + 2)
    ld hl, (IM2_TICKS)
    ld bc, (IM2_TICKS + 2)
    ld a, d : cp b
    jr nz, .retry
    ld a, e : cp c
    jr nz, .retry
    ret

    IFNDEF NEXT_UART
; CF=1 if DEHL ticks are too few for a speed (under 100 ms).
TooFewTicks:
    ld a, d
    or e
    or h
    ret nz
    ld a, l
    cp 5
    ret

rx_start_ticks: dd 0
FinishReceiveTimer:
    ; Sample after the last reply, including recoverable ERs and continuations.
    call ReadIm2Ticks32
    ld bc, (rx_start_ticks)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (rx_start_ticks + 2)
    sbc hl, bc
    ex de, hl
    ld c, 50
    call UI.Div32By8
    ld (session_elapsed_sec), hl
    ld (session_elapsed_sec_hi), de
    ld (session_elapsed_ticks), a
    ret
    ENDIF

StartFileTimer:
    IFNDEF NEXT_UART
    ; rx_ticks counts per file, but a chart sample can span several.
    ld hl, (UI.chart_ticks)
    ld de, (rx_ticks)
    or a
    sbc hl, de
    ex de, hl
    ld hl, 0
    ld (rx_ticks), hl
    ld (rx_ticks + 2), hl
    ld a, (UI.chart_x)
    inc a
    jr nz, .chart
    ld (UI.chart_x), a          ; first file of the operation
    ex de, hl
    ld hl, (operation_state_wire_bytes)
    ld (UI.chart_bytes), hl
.chart:
    ld (UI.chart_ticks), de
    ENDIF
    call ReadIm2Ticks32
    ld (UI.xfer_start_frames), hl
    ld (UI.xfer_start_frames_hi), de
    push hl
    ; Reuse the normal 1-second gate without new state or any startup delay:
    ; backdate only its first timestamp so it expires after ~100 ms. Once that
    ; sample runs, UI.MaybeUpdateTransferInfo stores "now" and resumes 1 Hz.
    ld de, UI.INFO_TICK_STEP - UI.INFO_FIRST_TICKS_50
    IFDEF NEXT_UART
    ld a, (stats_tick_hz)
    cp 60
    jr nz, .backdate
    ld de, 60 - UI.INFO_FIRST_TICKS_60
.backdate:
    ENDIF
    or a
    sbc hl, de
    ld (last_info_ticks), hl
    pop hl
    ret

; Return the current file's modular 32-bit elapsed ticks in DEHL.
ReadXferElapsedTicks32:
    call ReadIm2Ticks32
    ld bc, (UI.xfer_start_frames)
    or a : sbc hl, bc
    ex de, hl
    ld bc, (UI.xfer_start_frames_hi)
    sbc hl, bc
    ex de, hl
    ret

; =============================================================================
; HALT budgets (N1 — validated on HW 192.168.0.198)
; 1 HALT ≈ 20 ms with IM2 @ 50 Hz. Event-driven exits still fire early.
; Prior baseline: retry=25, gotip=500, stab=50, silence=5
; =============================================================================
WAIT_AT_RETRY    = 10
WAIT_GOTIP_MAX   = 250       ; ~5s max for GOT IP
WAIT_STABILIZE   = 15        ; ~0.3s post-ready settle
; N3 — fail-fast AT paths; keep transfer path patient
; One extra tick guarantees the minimum when the deadline starts just before ISR.
AT_TIMEOUT_TICKS   = 4       ; >=50ms at 60Hz, >=60ms at 50Hz
XFER_TIMEOUT_TICKS = 181     ; >=3s at 60Hz, >=3.6s at 50Hz
RESET_READY_TICKS   = 251     ; >=4.16s at 60Hz, >=5s at 50Hz
GPIO_READY_TICKS    = 251     ; >=4.16s at 60Hz, >=5s at 50Hz
GPIO_RESET_TRIES    = 2       ; one automatic retry replaces a second key press
MANIFEST_IDLE_TICK_HI = 4    ; 1024 ticks: >=17s at 60Hz, >=20s at 50Hz
AT_OK_TRIES      = 80        ; checkOkErr outer loops (was 200)
DRAIN_OK_TRIES   = 99        ; drainOK polls: 132 T Classic loop, window of the former 80 x 163 T (was 200)
PASSIVE_RETRIES  = 3         ; recover a lost/interleaved passive +IPD notification
PULL_IDLE       = 0
PULL_PENDING    = 1
PULL_CANCELLED  = 2         ; finish this pull, discard it, then send CA

    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV
; =============================================================================
; STARTUP — both targets use the dirty-state restore path. Next falls back to a
; physical reset when a machine soft reset left the ESP in another TAP's session.
; =============================================================================
init:
    IFDEF NEXT_UART
    call Wifi_StartupListen
    ELSE
    call Wifi_RestoreListen
    ENDIF
    jr nc, showListeningInfo

.err:
    call UI.showPressKey
    ld hl, .err_msg
    call Display.showStatusFail
    call UI.WaitKey
    call UI.showReconnecting
    call UI.showStatusConnecting
    IFDEF NEXT_UART
    call Wifi_ResetInheritedEsp
    jr c, .err
    jp showListeningInfo
    ELSE
    jr Wifi.init
    ENDIF

.err_msg: db "ESP error", 0

showListeningInfo:
    jp UI.QueueDrawShell
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

; =============================================================================
; Cerrar enlaces TCP heredados antes de abrir el servidor BridgeZX.
; Un arranque limpio importa tras usar otros TAPs que dejan el ESP con sockets
; vivos en otro protocolo/puerto.
; =============================================================================
closeAllConnections:
    ld a, '5'
.loop:
    ld (msg_at_close_id + 12), a
    push af
    ld hl, msg_at_close_id : call espSendCmdZ
    call drainOK
    call flushUartQuick
    pop af
    cp '5'
    jr nz, .next
    ld a, '0'
    jr .loop
.next:
    inc a
    cp '5'
    jr nz, .loop
    ret

; =============================================================================
; COMUNICACIÓN AT
; =============================================================================
flushUartQuick:
    ld b, 10
.loop:
    push bc
    call @Uart.uartRead
    pop bc
    ret nc
    djnz .loop
    ret

; =============================================================================
; RUTINA DE LECTURA CON TIMEOUT (CON EFECTO VISUAL)
; =============================================================================
; Start/recheck a wall-clock timeout using the low IM2 tick byte. The window is
; below 256 ticks, so modulo subtraction remains valid across byte wrap.
StartXferTimeout:
    ld a, XFER_TIMEOUT_TICKS
    jr StartTimeout

StartAtTimeout:
    ld a, AT_TIMEOUT_TICKS
StartTimeout:
    ld (timeout_limit + 1), a
    ld a, (IM2_TICKS)
    ld (xfer_timeout_delta + 1), a
    ret

XferTimeoutPending:
    ld a, (IM2_TICKS)
xfer_timeout_delta:
    sub 0
timeout_limit:
    cp XFER_TIMEOUT_TICKS
    ret                         ; C=1 pending, C=0 expired

; Patient timeout (active transfer / long waits).
readByteTimeout:
    call StartXferTimeout
.loop:
    call CheckDiscardLease
    call @Uart.uartRead
    ret c
    call CheckUserCancel
    call XferTimeoutPending
    jr c, .loop
    ret

; Fail-fast timeout for AT OK/ERROR parsing only.
readByteAtTimeout:
    call StartAtTimeout

; Read one byte against the deadline already started by the caller.  Keep BC
; intact because both UART drivers use it for their hardware ports.
readByteDeadline:
.loop:
    IFDEF NEXT_UART
    ld a, (@Uart._rx_errors)
    or a
    ret nz                      ; CF=0: damaged RX fails AT/reply cleanly
    ENDIF
    call CheckDiscardLeaseOnly
    call XferTimeoutPending
    ret nc
    push bc
    call @Uart.uartRead
    pop bc
    ret c
    jr .loop

; matchSeq - Match incoming UART bytes against null-terminated string
; Input: HL = pattern (null-terminated)
; Output: ZF=1 if matched, ZF=0 if mismatch or timeout
; Destroys: AF, C, HL
matchSeq:
    call StartAtTimeout
; +IPD matching shares one wall-clock deadline across the full prefix on both
; targets. Poll-count gaps are too short on Classic when ESP-AT is busy.
matchSeqDeadline:
    ld a, (hl)
    or a
    ret z
    push hl
    ld c, a
    call readByteDeadline
    pop hl
    jr nc, .timeout
    cp c
    ret nz
    inc hl
    jr matchSeqDeadline
.timeout:
    or 1
    ret
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; PING during a correlated inter-manifest wait must clear only parser scratch.
; It neither redraws the shell nor renews the absolute operation lease.
recv_keep_ui_preserve_lease:
    or a                        ; CF=0: keep the absolute lease
    jr recv_keep_ui.reset

; =============================================================================
; BUCLE DE RECEPCIÓN (BRIDGEZX MAIN LOOP)
; =============================================================================
recv:
    ; --- REINICIO DE VARIABLES DE ESTADO ---
    di
    ld sp, stack_top

    ld a, '0'
    ld (socket_id), a

    ; Limpiar pantalla y poner "Waiting..."
    ei
    call UI.Wifi_UiResetToWaiting

recv_keep_ui:
    scf                         ; CF=1: also restart the per-file lease
.reset:
    di
    ld sp, stack_top
    ld hl, recv_zero_start
    ld de, recv_zero_start + 1
    ld (hl), 0
    ld bc, recv_zero_end - recv_zero_start - 1
    ldir                        ; LDIR keeps CF
    ei
    jr nc, recv_no_ui
    call ReadIm2Ticks
    ld (UI.xfer_start_frames), hl

; --- ETIQUETA NECESARIA PARA REINICIOS SIN BORRAR PANTALLA ---
recv_no_ui:

; -----------------------------------------------------------------------------
; Bucle de espera SIMPLE
; -----------------------------------------------------------------------------
.waitIPD:
.waitIPD_loop:
    call CheckDiscardLease
    call CheckUserCancel   ; BREAK aborts active transfer/queue; Z: idle BREAK
    call z, AskIdleExit
    ; Elegir timeout según estado: rápido en espera, largo en transferencia
    call HeaderOrFileActive
    jr nz, .waitIPD_slow        ; Transferencia, manifiesto o cabecera activa -> timeout largo
    ld a, (queue_manifest_loaded)
    or a
    jr nz, .waitIPD_manifest    ; Cola cargada -> lease absoluto entre ficheros
    ld a, (operation_state_active)
    or a
    jr nz, .waitIPD_manifest    ; WAIT_NEXT keeps the same absolute lease

    ; Modo espera: polling with small delay to reduce VRAM interference
    call @Uart.uartRead
    jr c, .waitIPD_gotByte
    ld a, #FD                   ; A to G: D is the NextZXOS Browser's drive key
    in a, (#FE)
    and 4
    call z, UI.ChangeDrive
.waitIPD_delay_start:
    ld b, 20
.waitIPD_delay:
    djnz .waitIPD_delay
    jr .waitIPD_loop

.waitIPD_manifest:
    call ReadIm2Ticks
    ld de, (UI.xfer_start_frames)
    or a
    sbc hl, de
    ld a, h
    cp MANIFEST_IDLE_TICK_HI
    jp nc, Wifi_ManifestIdleAbort
    call @Uart.uartRead
    jr c, .waitIPD_gotByte
    jr .waitIPD_delay_start

.waitIPD_slow:
    ; Transferencia activa: timeout largo para detectar pérdida
    call Wifi.readByteTimeout
    jr c, .waitIPD_gotByte

    IFDEF NEXT_PASSIVE_RECV
        IFDEF NEXT_DUAL_RECV
        ld a, (legacy_flow_mode)
        or a
        jr nz, .slow_timeout_abort
        ENDIF
    ; One bounded passive pull can recover a lost one-shot +IPD hint.  Keep the
    ; guard set until real data arrives; a second idle timeout aborts.
    ld a, (active_socket_id)
    cp #FF
    jr z, .slow_timeout_abort
    ld a, (passive_recovery_used)
    or a
    jr nz, .slow_timeout_abort
    ld a, 1
    ld (passive_recovery_used), a
    ld a, PASSIVE_RETRIES
    ld (passive_retry_count), a
    ld a, (active_socket_id)
    ld (incoming_socket_id), a
    xor a
    ld (ignore_chunk), a
    jp .passiveRequest
.slow_timeout_abort:
    ENDIF

    ; Timeout real durante transferencia -> error
    jp Wifi_PayloadTimeoutAbort

.waitIPD_gotByte:
    cp '+' : jp z, .waitIPD_gotPlus
    cp '0' : jr c, .waitIPD_notSocketId
    cp '9' + 1 : jr nc, .waitIPD_notSocketId
    IFDEF NEXT_UART
    jp .maybeClosedPrefix
    ELSE
    ld (incoming_socket_id), a
    jr .waitIPD_loop
    ENDIF
.waitIPD_notSocketId:
    IFNDEF NEXT_UART
    cp 'C' : jp z, .maybeClosed
    ENDIF
    cp 'r' : jr z, .maybeReady
    cp 'W' : jr z, .maybeWifiEvent

.waitIPD_back:
    jp .waitIPD_loop

.maybeReady:
    ld hl, .seq_ready : call matchSeq : jr nz, .waitIPD_back
    ld d, 0                       ; wait for WIFI GOT IP before restoring
    jr .handleEspEvent
.seq_ready: db "eady", 0

.maybeWifiEvent:
    ld hl, .seq_wifi : call matchSeq
    jr nz, .waitIPD_back
    call readByteAtTimeout : jr nc, .waitIPD_back
    cp 'G' : jr z, .maybeWifiGotIp
    cp 'D' : jr z, .maybeWifiDisconnect
    jr .waitIPD_back
.seq_wifi: db "IFI ", 0

.maybeWifiGotIp:
    ld hl, .seq_wifi_got_ip : call matchSeq : jr nz, .waitIPD_back
    ld d, 1                       ; association is ready: restore listener
    jr .handleEspEvent
.seq_wifi_got_ip: db "OT IP", 0

.maybeWifiDisconnect:
    ld hl, .seq_wifi_disconnect : call matchSeq : jr nz, .waitIPD_back
    ld d, 0
.handleEspEvent:
    call ResetActiveSocket
    ; A global operation remains active while waiting for its next manifest.
    ; ESP association chatter must abort only local socket/manifest ownership;
    ; the absolute operation lease owns an otherwise-idle continuation wait.
    call TransferSocketStateActive
    jp nz, Wifi_ProtoAbort
    ld a, d
    or a
    jp z, .waitIPD
    call Wifi_RestoreListen
    ; Wifi_RestoreListen already exhausted soft and reset recovery. Do not call
    ; Wifi.init here: its success UI resets the global continuation state.
    jp c, .waitIPD
.esp_event_restored:
    IFDEF NEXT_UART
    call RestoreSessionBaud
    ENDIF
    call UI.QueueDrawListeningStatus
    jp .waitIPD
.seq_wifi_disconnect: db "ISCONNECT", 0

.waitIPD_gotPlus:
    ; Match "IPD," after the '+'
    call StartXferTimeout
    ld hl, .seq_ipd : call matchSeqDeadline
    ; A truncated foreign notification during WAIT_NEXT must not destroy the
    ; correlated operation or restart its absolute lease.
    jp nz, .inter_manifest_local_drop
.ipd_prefix_ok:
    ld a, #FF
    ld (incoming_socket_id), a
    jr .readSock
    IFDEF EMBEDDED_SENDER
.seq_ipd = @Sender.ipd_tail
    ELSE
.seq_ipd: db "IPD,", 0
    ENDIF

.readSock:
    call readByteDeadline : jp nc, .inter_manifest_local_drop
.readSock_byte_ok:
    cp '0' : jp c, .inter_manifest_local_drop
    cp '4'+1 : jp nc, .inter_manifest_local_drop
    ld (incoming_socket_id), a
    call readByteDeadline
    jp nc, .inter_manifest_local_drop
    cp ','
    jp nz, .inter_manifest_local_drop
.sockDone:
    ld a, (incoming_socket_id)
    cp #FF
    jp z, .waitIPD
    ld hl,0
    ld d, 6                       ; five digits plus zero sentinel
.cil1:
    push hl
    call readByteDeadline : jr nc, .lenParseTimeout
    pop hl
    IFDEF NEXT_DUAL_RECV
    ld b, a
    ld a, (legacy_flow_mode)
    or a
    ld a, b
    jr z, .cilPassiveDelimiter
    cp ':'
    jr .cilDelimiter
.cilPassiveDelimiter:
    cp 13
.cilDelimiter:
    ELSE
        IFDEF NEXT_PASSIVE_RECV
        cp 13
        ELSE
        cp ':'
        ENDIF
    ENDIF
    jr nz, .cilDigit
    ld a, d
    cp 6
    jr z, .lenParseInvalid
    jr .storeAvail
.cilDigit:
    cp '0' : jr c, .lenParseInvalid
    cp '9'+1 : jr nc, .lenParseInvalid
    dec d
    jr z, .lenParseInvalid
    sub '0'
    ld c,l : ld b,h
    add hl,hl
    add hl,hl
    add hl,bc
    add hl,hl : jr c, .lenParseInvalid
    ld c,a : ld b,0
    add hl,bc : jr c, .lenParseInvalid
    jr .cil1

.lenParseTimeout:
    pop hl : jp .inter_manifest_local_drop
.lenParseInvalid:
    jp .inter_manifest_local_drop
.storeAvail:
    ld (data_avail), hl
    IFDEF NEXT_PASSIVE_RECV
    ld a, PASSIVE_RETRIES
    ld (passive_retry_count), a
    ENDIF
    ld a, (active_socket_id)
    cp #FF
    jr nz, .checkSocket
    ld a, (incoming_socket_id)
    ld (active_socket_id), a
.checkSocket:
    ld b, a
    ld a, (incoming_socket_id)
    cp b
    jr z, .acceptSocket
    ld a, 1
    ld (ignore_chunk), a
    jr .chunkLoop
.acceptSocket:
    ld (socket_id), a
    xor a
    ld (ignore_chunk), a

.chunkLoop:
    ld hl, (data_avail)
    ld a, h : or l : jp nz, .haveData  ; JP usado por seguridad (distancia)

    ; --- FIN DE FICHERO DETECTADO ---
    ld a, (xfer_done) : or a : jp z, .waitIPD

; Shared success path: CRC + FSYNC/FCLOSE + ACK.
; Used by end-of-chunk and by CLOSED when xfer_done is already set.
.finalize_transfer:
    ; 1. Validar CRC
    call CrcVerify
    jp c, .crc_fail

    ; --- ÉXITO (CRC OK) ---
    ; A positive ACK commits the file. Always close successfully first.
    call EsxDOS.closeOnly
    jr c, .finalize_close_fail
    xor a
    ld (file_opened), a

    ; Autoupdate: promote the CRC-validated NEW while the client is still
    ; waiting for its definitive reply. A failed promotion returns ER and the
    ; current payload stays available; a successful one restarts from FINAL.
    ld a, (update_mode)
    or a
    jr z, .finalize_not_upd
    IFNDEF NEXT_UART
    ld a, SEC_UPD
    call @LoadOverlay
    jr c, .finalize_update_rejected
    ENDIF
    call EsxDOS.installUpdate
    jr c, .finalize_update_rejected
    call flushUartQuick         ; clear ESP chatter before CIPSEND OK
    call sendAck
    jp c, .update_success       ; committed; client correctly reports UNKNOWN
    ; Unlike a normal queue file, an update immediately replaces the running
    ; payload.  Wait until ESP-AT confirms that OK\r\n left its send path;
    ; otherwise the reload can tear down the socket before the CLI sees ACK.
    call checkSendOkErr
    jr c, .update_success       ; committed; client correctly reports UNKNOWN
    ; The CLI closes this TCP connection only after _recv_reply() has consumed
    ; OK\r\n.  That close is the end-to-end receipt missing from SEND OK.
    ; Best effort: a late or missing CLOSED must not strand an installed FINAL.
    call WaitUpdateClientClose
    jr .update_success

.finalize_update_rejected:
    ; Never leave the ESP accepting sockets while the Z80 is halted on a
    ; rollback screen. The client receives a definitive rejection and the old
    ; running payload returns to its listener.
    call sendNak
    jp c, Wifi_ProtoAbort
    jp WaitKeyResetToRecv.reset ; the next queue starts its own chart

.finalize_close_fail:
    ld a, (update_mode)
    or a
    jr z, .finalize_close_abort
    ; closeOnly invalidates the ambiguous handle. Remove NEW once here; the
    ; generic abort must not repeat the same cleanup after a close failure.
    call EsxDOS.deleteUpdateTemp
    xor a
    ld (update_mode), a
    ld (file_opened), a
.finalize_close_abort:
    jp Wifi_ProtoAbort

.finalize_not_upd:
    ; Signal only the last success of the operation on both targets.
    ; The sender still awaits OK, keeping the quiet window before the next frame.
    call UI.LoadBatchProgress
    cp b
    jr nz, .finalize_reply_ready
    ld a, (operation_state_final_manifest)
    or a
    jr z, .wait_next_manifest
    call BeepSuccess
    jr .finalize_reply_ready
.wait_next_manifest:
    ld a, (active_socket_id)
    ld (operation_state_expected_socket), a
    ld a, 1
    ld (operation_state_expected_close), a
    ld hl, msg_status_wait_next
    call Display.showStatusNeutral
    call maybeQueryAndRefreshDiskUsageBar
.finalize_reply_ready:
    call sendAckFile
    jp c, Wifi_ProtoAbort

    call QueueMarkCurrentOk
    IFNDEF NEXT_UART
    call DrawFileEndUnlessLast  ; before its bytes join the session totals
    ENDIF

    ; Acumular bytes a la estadística de sesión
    call AddSessionBytes

    ; --- LÓGICA DE FIN DE LOTE ---
    call UI.LoadBatchProgress
    cp b
    IFDEF NEXT_UART
    jp nz, recv_keep_ui
    ELSE
    jr z, .check_batch_end
.next_file:                     ; B = the finished file
    ; Turn the page while the PC prepares the next file, not once it arrives.
    ld a, b
    inc a
    call UI.QueueEnsurePage
    jp recv_keep_ui
    ENDIF

.check_batch_end:
    ld a, (operation_state_final_manifest)
    or a
    jp z, .local_manifest_complete
    call OperationBytesComplete
    jp nz, Wifi_ProtoAbort
    jr .batch_complete

.update_success:
    jp RestartInstalledPayload      ; never returns

.batch_complete:
    IFNDEF NEXT_UART
    call FinishReceiveTimer      ; stop before repainting any failed rows
    ENDIF
    ld hl, (operation_state_failed)
    ld a, h
    or l
    jr nz, .batch_complete_failed
    ld hl, UI.msg_status_ok
    ld c, UI.ATTR_STATUS_OK
    jr .batch_complete_status
.batch_complete_failed:
    call UI.QueueDrawFailures
    IFDEF NEXT_UART
    ld c, UI.ATTR_STATUS_WARN   ; amber; the failed count is red in the corner
    ELSE
    ld c, UI.ATTR_STATUS_FAIL
    ENDIF
.batch_complete_status:
    push hl
    push bc
    call UI.QueueDrawCompletionInfo
    call queryAndRefreshDiskUsageBar
    call OperationStateInit
    pop bc
    pop hl
    call Display.showStatus

    ; Resetear contadores de sesión
    ld hl, 0
    ld (session_bytes_lo), hl
    ld (session_bytes_hi), hl
    call ResetActiveSocket

    call WaitNetworkOrRecv
    ; Only a key returns; network wake jumps straight into the parser.
    jp Wifi_RestoredWait.flush   ; empty table + zero xfer state + Waiting status

.crc_fail:
    ; --- FALLO (CRC ERROR) ---
    ; Mark UI FAIL, delete bad file, tell PC with ER (not OK) so a multi-file
    ; batch can continue. Full stop only if this was the last file or NAK fails.
    IFNDEF NEXT_UART
    call DrawFileEndUnlessLast
    ENDIF
    call QueueMarkReceiveFail

    ld a, (update_mode)
    or a
    jr z, .crc_fail_normal_del
    ; Never leave a bad update as final; only wipe temp
    ld hl, msg_status_del_upd
    call Display.showStatusFail
    call EsxDOS.deleteUpdateTemp
    jp c, Wifi_ProtoAbort
    ; Keep update_mode set through status selection so CRC rejection cannot be
    ; mistaken for a normal queue continuation. It is cleared after the
    ; truthful rejection status is painted, before the listener is rearmed.
    jr .crc_fail_after_del

.crc_fail_normal_del:
    ; Status band (DH red), independent of the text cursor
    call UI.showStatusDeleting
    call EsxDOS.deleteFile
    jp c, Wifi_ProtoAbort

.crc_fail_after_del:
    ; Cleanup has classified the bad payload. Prevent any later fatal path from
    ; repeating close/unlink on the same file.
    xor a
    ld (file_opened), a

.file_fail_accounted:
    ; ER carries the same optional timing as OK. Client advances queue on ER.
    ; Count failed file toward batch total so the percentage still advances
    call AddSessionBytes

    ; Continuation status work must finish while the client still waits for ER.
    ; The terminal status is deferred to the single final-screen render.
    call UI.LoadBatchProgress
    cp b
    jr z, .crc_fail_last_status
    ld hl, UI.msg_status_crc_cont
    call Display.showStatusFail
    jr .crc_fail_reply
.crc_fail_last_status:
    ld a, (operation_state_final_manifest)
    or a
    jr nz, .crc_fail_reply
    ld a, (update_mode)
    or a
    jr z, .crc_fail_operation_status
    ld hl, msg_err_update
    ld c, UI.ATTR_STATUS_FAIL
    jr .crc_fail_show_status
.crc_fail_operation_status:
    ; Manifestless BRZX updates do not own a correlated global operation.
    ; Remember CLOSED only for a real inter-manifest continuation wait.
    ld a, (operation_state_active)
    or a
    jr z, .crc_fail_wait_status
    ld a, (active_socket_id)
    ld (operation_state_expected_socket), a
    ld a, 1
    ld (operation_state_expected_close), a
    call maybeQueryAndRefreshDiskUsageBar
.crc_fail_wait_status:
    ld hl, msg_status_wait_next
    ld c, UI.ATTR_STATUS_NEUTRAL
.crc_fail_show_status:
    call Display.showStatus
.crc_fail_reply:
    ; Beep before ER for the same reason as the OK path: client still waits.
    call BeepError
    call sendNakFile
    jr c, .crc_fail_link_dead

    call UI.LoadBatchProgress
    cp b
    ; More files expected: keep queue UI, wait for next LAIN frame.
    IFDEF NEXT_UART
    jp nz, recv_keep_ui
    ELSE
    jp nz, .next_file
    ENDIF

.crc_fail_batch_end:                 ; last file of batch
    ld a, (update_mode)
    or a
    jp nz, CleanupRejectedUpdate
    jp .check_batch_end          ; OK and ER share final byte checks and rendering
.local_manifest_complete:
    ; The local batch is fully accounted once ACK/ER is on the wire. Release
    ; its parser/socket ownership immediately so a continuation +IPD may arrive
    ; before the ESP reports the old link's CLOSED notification.
    call QueueResetLocalManifest
    call ResetActiveSocket
    jp recv_keep_ui

.crc_fail_link_dead:
    ; The payload was already classified/deleted, but the definitive ER never
    ; left the server. Abort the operation through the normal listener restore.
    jp Wifi_ProtoAbort

.haveData:
    IFDEF NEXT_PASSIVE_RECV
        IFDEF NEXT_DUAL_RECV
        ld a, (legacy_flow_mode)
        or a
        jr z, .passiveRequest
        push hl
        ld de, (block_part)
        call IsBank16Payload
        jr nz, .legacySmallRoom
        ld a, d
        and #1F
        ld d, a
        ld hl, #2000
        or a
        sbc hl, de                  ; bytes left in current 8 KiB bank (1..8192)
        call ClampToFileRemaining
        ex de, hl
        jr .legacyHaveRoom
.legacySmallRoom:
        ld hl, MAX_CHUNK
        or a
        sbc hl, de                  ; MAX_CHUNK - block_part (1..2048)
        ld a, (hdr_phase)
        cp 4
        jr nz, .legacySmallDone
        ld a, (manifest_mode)
        or a
        call z, ClampToFileRemaining
.legacySmallDone:
        ex de, hl
.legacyHaveRoom:
        pop hl
        or a : sbc hl, de : jr nc, .capped
        add hl, de
        ex de, hl
        ld hl, 0
.capped:
        ld (data_avail), hl
        ex de, hl
        jp .readChunk
        ELSE
    jr .passiveRequest
        ENDIF
    ELSE
    ; Raw IPDs append behind unflushed data, including ignored sockets
    ; whose bytes must never overwrite that prefix. z1/z2 own the upper 4 KiB.
    ld de, #1000
    ld a, (compressed_mode)
    or a
    jr nz, .activeCap
    push hl
    ld hl, MAX_CHUNK
    ld de, (raw_pending)
    sbc hl, de                   ; OR cleared carry
    ex de, hl
    pop hl
.activeCap:
    or a : sbc hl, de : jr c, .useRemaining
    ld (data_avail), hl
    ex de, hl
    jr .readChunk
.useRemaining:
    ld hl, (data_avail)
    ld de, 0
    ld (data_avail), de
    ENDIF

    IFDEF NEXT_PASSIVE_RECV
.passiveRequest:
    ld a, (incoming_socket_id)
    ld (passive_recv_id), a
    IFDEF NEXT_UART
    ld hl, pull_ahead
    ld a, (hl)
    or a
    jr nz, .passiveWaitPlus     ; already requested before the SD write
    ENDIF
.passiveRequestSame:
    ld hl, msg_at_ciprecvdata
    call espSendCmdZ
    jp c, Wifi_PayloadTimeoutAbort
    IFDEF NEXT_UART
    ld a, PULL_PENDING
    ld (pull_ahead), a          ; keep pending until its full payload is drained
    ENDIF
.passiveWaitPlus:
    ld a, 1
    ld (passive_line_start), a
.passiveNext:
    call readByteTimeout
    jp nc, .passiveRetryOrAbort
.passiveDispatch:
    cp '+'
    jp z, .passiveGotPlus
    cp 13
    jr z, .passiveWaitPlus
    cp 10
    jr z, .passiveWaitPlus
    ld c, a
    ld a, (passive_line_start)
    or a
    jr z, .passiveNext
    xor a
    ld (passive_line_start), a
    ld a, c
    cp 'O'
    jr z, .passiveMaybeOk
    cp 'E'
    jr z, .passiveMaybeError
    cp '0'
    jr c, .passiveNext
    cp '9' + 1
    jr c, .passiveMaybeClosed
    jr .passiveNext
.passiveMaybeError:
    ld hl, checkAtReply.errTail
    call .passiveMatchLong
    jr nz, .passiveNext
    jp .passiveRetryOrWait       ; retry before depending on another one-shot +IPD
.passiveMaybeOk:
    ; Some firmware answers an empty pull with a bare OK instead of a zero
    ; length. The previous data reply's trailing OK is emitted before the ESP
    ; answers the next pull, so only an OK beyond that owed trailer ends it.
    call readByteTimeout
    jp nc, .passiveRetryOrAbort
    cp 'K'
    jr nz, .passiveDispatch
    ld a, (passive_ok_owed)
    or a
    jp z, .passiveRetryOrWait
    xor a
    ld (passive_ok_owed), a
    jr .passiveWaitPlus
.passiveMaybeClosed:
    ; Client cancellation can interleave "<id>,CLOSED" with the pending pull.
    ; Consume it as a complete URC; unrelated digits remain harmless chatter.
    push af
    call readByteTimeout
    jr nc, .passiveClosedTimeout
    cp ','
    jr nz, .passiveClosedNoise
    call readByteTimeout
    jr nc, .passiveClosedTimeout
    cp 'C'
    jr nz, .passiveClosedNoise
    ld hl, seq_closed_tail
    call .passiveMatchLong
    jr nz, .passiveClosedNoise
    pop af
    ld c, a
    ld a, (operation_state_expected_close)
    or a
    jr z, .passiveClosedNotExpected
    ld hl, operation_state_expected_socket
    ld a, c
    cp (hl)
    jr nz, .passiveClosedNotExpected
    xor a
    ld (operation_state_expected_close), a
    dec a
    ld (hl), a
    jp .passiveWaitPlus
.passiveClosedNotExpected:
    ld a, (ignore_chunk)
    or a
    jr z, .passiveClosedCheckActive
    ld hl, passive_recv_id
    ld a, c
    cp (hl)
    jr z, .passiveClosedIgnored
.passiveClosedCheckActive:
    ld a, c
    ld hl, active_socket_id
    cp (hl)
    jp nz, .passiveWaitPlus
    ld (incoming_socket_id), a
    IFDEF NEXT_UART
    xor a
    ld (pull_ahead), a
    ENDIF
    jp .closedConfirmed
.passiveClosedIgnored:
    IFDEF NEXT_UART
    call FinishPassivePull
    ENDIF
.passiveDropIgnored:
    ld hl, 0
    ld (data_avail), hl
    xor a
    ld (ignore_chunk), a
    ld (passive_ok_owed), a
    jp .waitIPD
.passiveClosedTimeout:
    pop af
    jp .passiveRetryOrAbort
.passiveClosedNoise:
    pop af
    jp .passiveNext
.passiveGotPlus:
    call readByteTimeout
    jp nc, .passiveRetryOrAbort
    cp 'I'
    jp z, .passiveGotIpd
    cp 'C'
    jp nz, .passivePlusMismatch
    ld hl, .passivePullTail
    call .passiveMatchLong
    jp nz, .passivePlusMismatch
    ; NONOS AT 1.x: +CIPRECVDATA,<len>:<data>
    ; ESP-AT 2.x:   +CIPRECVDATA:<len>,<data>
    call readByteTimeout
    jp nc, Wifi_PayloadTimeoutAbort
    cp ':'
    jr z, .passiveModernSep
    cp ','
    jr nz, .passiveLenAbort
    ld a, ':'
    jr .passiveSetSep
.passiveModernSep:
    ld a, ','
.passiveSetSep:
    ld (.passiveLenSep + 1), a
    ld hl, 0
    ld d, 5                       ; four digits plus zero sentinel
.passiveLen:
    push hl
    call readByteTimeout
    jr nc, .passiveLenTimeout
    pop hl
.passiveLenSep:
    cp ','
    jr z, .passiveLenCheck
    cp 13
    jr nz, .passiveLenDigit
    ld a, h
    or l
    jr nz, .passiveLenAbort
.passiveLenCheck:
    ld a, d
    cp 5
    jr z, .passiveLenAbort
    jr .passiveLenDone
.passiveLenDigit:
    cp '0'
    jr c, .passiveLenAbort
    cp '9' + 1
    jr nc, .passiveLenAbort
    dec d
    jr z, .passiveLenAbort
    sub '0'
    ld c, l : ld b, h
    add hl, hl
    add hl, hl
    add hl, bc
    add hl, hl
    IFDEF NEXT_UART
        add hl, a
    ELSE
        ld c, a : ld b, 0
        add hl, bc
    ENDIF
    jr .passiveLen
.passiveLenTimeout:
    pop hl
    jp Wifi_PayloadTimeoutAbort
.passiveLenAbort:
    jp Wifi_ProtoAbort
.passiveLenDone:
    ld a, 1
    ld (passive_ok_owed), a     ; every +CIPRECVDATA reply ends with OK
    ld a, h : or l
    ; Do not drain the trailing command reply here. Passive wait ignores the
    ; documented OK chatter, while preserving any following +IPD notification.
    jr z, .passiveRetryOrWait    ; some AT variants report an empty pull as len=0
.passiveLenNonzero:
    ld a, (ignore_chunk)
    or a
    jr nz, .passiveLenKeepRecovery
    xor a
    ld (passive_recovery_used), a
.passiveLenKeepRecovery:
    ld a, PASSIVE_RETRIES
    ld (passive_retry_count), a
    push hl
    ld de, 2049
    or a
    sbc hl, de
    pop hl
    jr nc, .passiveLenAbort
    ld b, h : ld c, l
    ; +IPD length is a snapshot. More TCP data may arrive before this pull,
    ; so the returned length can exceed the earlier notification.
    ld de, 0
    ld (data_avail), de
    ld h, b : ld l, c
    jp .readChunk

.passiveGotIpd:
    ld hl, .passiveIpdTail
    call .passiveMatchLong
    jr nz, .passivePlusMismatch
    call readByteTimeout
    jr nc, .passiveRetryOrAbort
    ld hl, passive_recv_id
    cp (hl)
    jr nz, .passiveSkipIpd
    ld a, PASSIVE_RETRIES
    ld (passive_retry_count), a
.passiveSkipIpd:
    call readByteTimeout
    jr nc, .passiveRetryOrAbort
    cp 10
    jr nz, .passiveSkipIpd
    jp .passiveWaitPlus

.passivePlusMismatch:
    jp .passiveNext

.passiveRetryOrWait:
    IFDEF NEXT_UART
    call FinishPassivePull
    ENDIF
    ld a, (passive_retry_count)
    or a
    jr nz, .passiveRetryDec
    xor a
    ld (passive_ok_owed), a
    jp .waitIPD

.passiveRetryOrAbort:
    IFDEF NEXT_UART
    call FinishPassivePull
    ENDIF
    ld a, (passive_retry_count)
    or a
    jr nz, .passiveRetryDec
    ld a, (ignore_chunk)
    or a
    jp z, Wifi_PayloadTimeoutAbort
    jp .passiveDropIgnored
.passiveRetryDec:
    dec a
    ld (passive_retry_count), a
    jp .passiveRequestSame

; ESP URCs can interrupt pull replies; use a wall-clock budget so CPU turbo does
; not shorten the permitted gap inside either header.
.passiveMatchLong:
    ld a, (hl)
    or a
    ret z
    push hl
    ld c, a
    push bc
    call readByteTimeout
    pop bc
    pop hl
    jr c, .passiveMatchGot
    IFDEF NEXT_UART
    call FinishPassivePull
    ENDIF
    or 1
    ret
.passiveMatchGot:
    cp c
    ret nz
    inc hl
    jr .passiveMatchLong

.passivePullTail: db "IPRECVDATA", 0
.passiveIpdTail = recv_no_ui.seq_ipd + 1
    ENDIF

; =====================================================================
; TIGHT RECV LOOP - Inline UART polling, zero stack overhead per byte
; Registers during loop:
;   DE = destination pointer (buffer)
;   FAST_UART: BC = UART port, H = DATA selector, L = status scratch
;              BC' = bytes left, DE' = CRC, HL' = CRC table cursor
;   Other paths: HL = bytes remaining to read
; =====================================================================
.readChunk:
    call CheckDiscardLease
    push hl                     ; Save chunk size for consumeChunk later
    IFDEF NEXT_UART
    ld de, (block_part)         ; 0 with passive receive
    IFDEF NEXT_DUAL_RECV
    call IsBank16Payload
    jr nz, .readChunkBuf
    ld a, (rx_bank_pages)
    bit 5, d
    jr z, .readChunkMap
    ld a, (rx_bank_pages + 1)
.readChunkMap:
    nextreg #52, a              ; map active 8 KiB RX bank into slot 2 (#4000-#5FFF)
    ld a, d
    and #1F
    or #40
    ld d, a
    jr .readChunkDstOk
.readChunkBuf:
    ENDIF
    ld a, d : add a, high buffer : ld d, a
.readChunkDstOk:
    ELSE
    call ReadIm2Ticks
    ld (rx_burst), hl
    ld de, (raw_pending)
    ld a, d : or high buffer : ld d, a
    ENDIF
    ; Compute a provisional CRC while UART pacing leaves the Z80 idle.  It is
    ; committed only for chunks that began wholly inside the file payload.
    exx
    IFDEF FAST_UART
    ; Keep the count with the CRC. Reuse the saved length without growing
    ; the stack so H in the port bank can hold the DATA selector.
    pop bc
    push bc
    ENDIF
    ld de, (crc_cur)
    ld h, high crc16_table
    exx

    IFDEF FAST_UART
    ; === ZX-Uno/divTIesus optimized inline UART polling ===
    ; C stays #3B throughout, only B toggles between #FC (addr) and #FD (data)
    ; Hot path: after a byte, reselect STAT and try again without re-arming the
    ; wall-clock idle timeout until the line goes idle.
    ld hl, @Uart.UART_DATA_REG * 256 + low xfer_poll_divider
    ld c, #3B
    ; A TX poll or uartReady may have cached the first payload byte.
    ld a, (@Uart._is_recv)
    or a
    jr z, .fast_recv_select_stat
    xor a
    ld (@Uart._is_recv), a
    ld a, (@Uart._rx_byte)
    ld b, #FC
    jr .fast_recv_store_byte

.fast_recv_select_stat:
    ld b, #FC
    ld a, @Uart.UART_STAT_REG
    out (c), a
    inc b                       ; B=#FD

.fast_recv_arm_timeout:
    ; Bypass the JR in StartXferTimeout to keep the last of the three
    ; STAT samples at +312 T from DATA without interrupts.
    ld a, XFER_TIMEOUT_TICKS
    call StartTimeout

.fast_recv_poll:
    call .fast_recv_three
.fast_recv_result:
    jp p, .fast_recv_late

.fast_recv_store_byte:
    ld (de), a
    inc de
    exx
    xor d
    ld l, a
    ld a, e
    ld e, (hl)
    inc h
    xor (hl)
    ld d, a
    dec h
    dec bc
    ld a, b
    or c
    exx
    jp z, .fast_recv_done

    ld a, @Uart.UART_STAT_REG
    out (c), a
    inc b
    in a, (c)
    add a, a
    jp c, .fast_recv_got_byte
    jp .fast_recv_arm_timeout

; A holds the high DATA port byte across all three polls. Return S clear
; on a miss. On a hit DEC B sets S and OUT and IN A,(n) preserve it.
.fast_recv_three:
    ld a, b
    DUP 2
    in l, (c)
    jp m, .fast_recv_read_data
    EDUP
    in l, (c)
    ret p
.fast_recv_read_data:
    dec b
    out (c), h
    in a, (#3B)
    ret

.fast_recv_got_byte:
    ld a, b
.fast_recv_read_late:
    dec b
    out (c), h
    in a, (#3B)
    ; JP takes as long as RET. A shorter exit would advance the next poll.
    jp .fast_recv_result

.fast_recv_late:
    ; A is still #FD. Five more polls complete this idle group of eight.
    in l, (c)
    jp m, .fast_recv_read_late
    DUP 4
    in a, (c)
    add a, a
    jr c, .fast_recv_got_byte
    EDUP

    ; L was used for status.
    ld hl, xfer_poll_divider
    dec (hl)
    ld h, @Uart.UART_DATA_REG
    jr nz, .fast_recv_poll
    ; low byte wrapped: cheap BREAK sample (~each 2048 idle polls)
    push bc
    push de
    push hl
    call UI.CheckBreak
    pop hl
    pop de
    pop bc
    jr z, .fast_recv_user_cancel
    call CheckDiscardLease
    call XferTimeoutPending
    jr c, .fast_recv_poll
    pop bc
    jp Wifi_PayloadTimeoutAbort

.fast_recv_user_cancel:
    pop bc                     ; chunk size saved at .readChunk
    jp Wifi_UserCancel

    ELSE
    ; === Generic recv loop (portable, any UART driver) ===
.gen_recv_reset:
    IFDEF NEXT_UART
    ; Bytes captured during the SD write come first; same CRC fold as below.
.capTake:
    ld (.capWanted + 1), hl
    call @Uart.capNext
    jr z, .capDirect            ; nothing captured, interrupt off: read the UART
    ld b, h
    ld c, l                     ; BC = source
    ld a, (@Uart.cap_wr_h)
    ld h, a
    ld l, 0
    or a
    sbc hl, bc                  ; HL = captured and unread (not zero)
    push bc
    ld b, h
    ld c, l
.capWanted:
    ld hl, 0                    ; bytes this chunk still needs
    or a
    sbc hl, bc
    jr nc, .capCount            ; take all captured; HL = still needed
    add hl, bc
    ld b, h
    ld c, l                     ; take only what the chunk needs
    ld hl, 0
.capCount:
    ex (sp), hl                 ; HL = source, stack = still needed
.capCopy:
    ld a, (hl)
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
    ldi
    jp pe, .capCopy
    ld (@Uart.cap_rd), hl
    pop hl
    ld a, h
    or l
    jr nz, .capTake                 ; more may have been captured meanwhile
    ld a, (@Uart.uart_rx_errors)
    or a
    jp nz, .gen_recv_abort
    jp .fast_recv_done
.capDirect:
    ld hl, (.capWanted + 1)
.gen_recv_rearm:                ; nothing is captured again within this chunk
    ENDIF
    call StartXferTimeout

.gen_recv_poll:
    push de
    push hl
    call @Uart.uartRead
    pop hl
    pop de
    jr c, .gen_recv_got_byte

    ld a, (xfer_poll_divider)
    dec a
    ld (xfer_poll_divider), a
    jr nz, .gen_recv_poll
    push de
    push hl
    call UI.CheckBreak
    pop hl
    pop de
    jr z, .gen_recv_user_cancel
    call CheckDiscardLease
    call XferTimeoutPending
    jr c, .gen_recv_poll
.gen_recv_timeout:
    IFDEF NEXT_DUAL_RECV
    nextreg #52, L2_DRV_MMU2
    ENDIF
    pop bc
    jp Wifi_PayloadTimeoutAbort

.gen_recv_user_cancel:
    IFDEF NEXT_UART
    ld a, (pull_ahead)
    or a
    jr z, .gen_recv_cancel_now
    ld a, PULL_CANCELLED
    ld (pull_ahead), a
    call CheckDiscardLease
    call XferTimeoutPending
    jr nc, .gen_recv_timeout
    jr .gen_recv_poll            ; finish this pull within its existing deadline
.gen_recv_cancel_now:
    IFDEF NEXT_DUAL_RECV
    nextreg #52, L2_DRV_MMU2
    ENDIF
    ENDIF
    pop bc
    jp Wifi_UserCancel

.gen_recv_got_byte:
    IFDEF NEXT_UART
    ; uartRead may return a cached byte without selecting the RX port.
    ld bc, @Uart.UART_RX
    jr .gen_recv_store
.gen_recv_hw_byte:
    inc b                       ; STATUS #133B -> RX #143B
    in a, (c)
    ENDIF
.gen_recv_store:
    ld (de), a
    IFDEF NEXT_UART
    ; uartRead has consumed any soft-cached byte before this burst. No ISR or
    ; callee owns the shadow set, so fold CRC here as on the Classic fast path.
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
    ENDIF
    inc de
    dec hl
    ld a, h
    or l
    jr z, .fast_recv_done

    ; Keep draining a UART burst before re-arming the idle timeout.
    IFDEF NEXT_UART
.gen_recv_status:
    ; BC stays on RX across storage/CRC; EXX and the ISR preserve it.
    dec b                       ; RX #143B -> STATUS #133B
.gen_recv_status_tx:            ; entry with BC already on STATUS #133B
    in a, (c)
    ; One combined test on the single-byte path (0 extra cycles when RX=1):
    ; bit 0 = RX ready, bit 3 = near-full (>=384 B), bits 2,6 = errors.
    and @Uart.UART_ERROR_MASK + @Uart.UART_RX_NEAR_FULL + @Uart.UART_RX_READY
    dec a
    jr z, .gen_recv_hw_byte     ; only RX_READY: fast single-byte drain
    inc a                       ; recover masked status
    jr z, .gen_recv_rearm       ; idle (0x00)
    cp @Uart.UART_RX_NEAR_FULL
    jr z, .gen_recv_rearm       ; 0x08: synthetic idle status in tests
    cp @Uart.UART_RX_NEAR_FULL + @Uart.UART_RX_READY
    jr z, .gen_recv_near_full
.gen_recv_err:
    call @Uart.uart_latch_rx_error
.gen_recv_abort:
    jp Wifi_ProtoAbort

.gen_recv_near_full:
    ; Single RX reader invariant: .capDirect already disarmed IM2 capture (cap_on = 0).
    push hl                     ; save original remaining bytes
    push de                     ; save slice start for CRC or clean refusal
    ld b, 0                     ; room = 256 when H != 0
    ld a, h
    or a
    jr nz, .near_full_go
    ld b, l                     ; < 256 bytes left: drain exact tail L (1..255)
.near_full_go:
    ex de, hl                   ; HL = buffer destination
    ld e, b                     ; E = room (preserved by uart_read_near_full)
    call @Uart.uart_read_near_full
    jr c, .near_full_ok         ; CF=1: clean burst, HL=dst+N, BC=0x133B
    pop de                      ; restore destination
    pop hl                      ; restore remaining bytes
    jr nz, .gen_recv_abort      ; CF=0, NZ: error already latched in uart_rx_errors
    jp .gen_recv_rearm          ; CF=0, Z: clean <384 B refusal; resume single-byte poll
.near_full_ok:
    ex (sp), hl                 ; HL = slice start, stack = [dst+N, orig_rem]
    ld a, e                     ; A = drained count (0 = 256, or 1..255)
    call CrcUpdateBurst         ; updates DE', H'=high crc16_table; preserves BC (0x133B)
    pop de                      ; DE = dst+N
    pop hl                      ; HL = orig_rem
    ld a, h
    or a
    jr nz, .near_full_dec
    ld l, a                     ; H==0: drained all L bytes -> HL=0
    jr .fast_recv_done
.near_full_dec:
    dec h                       ; H!=0: drained 256 bytes
    ld a, h
    or l
    jr nz, .gen_recv_status_tx  ; BC is already UART_TX (#133B)
    ; fall through to .fast_recv_done with HL = 0
    ELSE
    push de
    push hl
    call @Uart.uartRead
    pop hl
    pop de
    jr c, .gen_recv_got_byte
    jr .gen_recv_reset
    ENDIF

    ENDIF

.fast_recv_done:
    IFNDEF NEXT_UART
    call ReadIm2Ticks
    ld bc, (rx_burst)
    or a
    sbc hl, bc
    ld (rx_burst), hl
    ENDIF
    pop bc
    IFDEF NEXT_DUAL_RECV
    nextreg #52, L2_DRV_MMU2
    ENDIF
    IFDEF NEXT_UART
    call FinishPassivePull      ; discard this block before CRC/SD/another pull
    ENDIF
    ; ESP-AT documents OK after +CIPRECVDATA. Leave it as harmless listener
    ; chatter instead of draining through a parser that could consume the next
    ; asynchronous +IPD notification.
    ld a, (ignore_chunk)
    or a
    jp nz, .chunkLoop
    ; A chunk that starts in payload cannot contain the next LAIN frame: the
    ; sender waits for this file's ACK.  Keep the old bounded behaviour for a
    ; malformed peer that sends beyond xfer_rem, and for manifest/header data.
    xor a
    ld (xfer_poll_divider), a
    IFNDEF NEXT_UART
    ld a, (compressed_mode)
    or a
    jr nz, .recv_crc_ready
    ENDIF
    ld a, (hdr_phase)
    cp 4
    jr nz, .recv_crc_ready
    ld a, (manifest_mode)
    or a
    jr nz, .recv_crc_ready
    ld hl, (xfer_rem_hi)
    ld a, h
    or l
    jr nz, .recv_crc_commit
    ld hl, (xfer_rem_lo)
    or a
    sbc hl, bc
    jr c, .recv_crc_ready
.recv_crc_commit:
    exx
    ld (crc_cur), de
    exx
    IFDEF NEXT_DUAL_RECV
    ld a, (legacy_flow_mode)
    or a
    jr z, .block_ready
    ; The ESP cuts a block at each TCP segment. Read all of it before the SD
    ; write: nothing else can arrive then, as the desktop waits for its credit.
    ld hl, (block_part)
    add hl, bc
    ld b, h
    ld c, l
    ld (block_part), hl
    ld a, (fn_buf + 1)
    cp 'C'
    jr nz, .small_block_check
    ld a, b
    cp #40                      ; 16 KiB banked block full (#4000)
    jr z, .block_end
    jr .file_end
.small_block_check:
    ld a, c
    or a
    jr nz, .file_end
    ld a, b
    and ((LEGACY_FLOW_1K_BLOCK_BYTES >> 8) - 1)
    jr nz, .file_end
    bit 2, b
    jr z, .block_end            ; 2 KiB: the buffer is full
    ld a, (fn_buf + 1)
    cp 'B'                      ; FB: blocks of 2 KiB, so 1 KiB is half of one
    jr nz, .block_end
.file_end:
    ld hl, (xfer_rem_hi)
    ld a, h
    or l
    jr nz, .block_gathering
    ld hl, (xfer_rem_lo)
    or a
    sbc hl, bc
    jr z, .block_end
    jr nc, .block_gathering
.block_end:
    ld hl, 0
    ld (block_part), hl
.block_ready:
    ENDIF
    ld a, 1
    ld (xfer_poll_divider), a
.recv_crc_ready:
    call consumeChunk
.block_gathering:
    call CheckUserCancel
    IFDEF NEXT_PASSIVE_RECV
        IFDEF NEXT_DUAL_RECV
        ld a, (legacy_flow_mode)
        or a
        jp nz, .chunkLoop
        ENDIF
    ld a, (xfer_done)
    or a
    jp z, .passiveRequest       ; drain buffered TCP data without losing +IPD hints
    ENDIF
    jp .chunkLoop

    IFDEF NEXT_UART
.maybeClosedPrefix:
    ; In mux mode CLOSED is "<id>,CLOSED". Validate the prefix before replacing
    ; the socket selected by +IPD; digits in "Recv 4 bytes" are only chatter.
    push af
    call readByteAtTimeout
    jr nc, .closedPrefixTimeout
    cp ','
    jr nz, .closedPrefixBad
    call readByteAtTimeout
    jr nc, .closedPrefixTimeout
    cp 'C'
    jr nz, .closedPrefixBad
    pop af
    ld (incoming_socket_id), a
    jr .maybeClosed
.closedPrefixBad:
    pop bc
    jp .waitIPD_gotByte
.closedPrefixTimeout:
    pop af
    jp .waitIPD
    ENDIF

.maybeClosed:
    ; Match "LOSED" after the 'C'
    ld hl, seq_closed_tail : call matchSeq : jp nz, .waitIPD

.closedConfirmed:
    ld a, (operation_state_expected_close)
    or a
    jr z, .closedActive
    ld a, (incoming_socket_id)
    ld hl, operation_state_expected_socket
    cp (hl)
    jr nz, .closedActive
    xor a
    ld (operation_state_expected_close), a
    dec a
    ld (operation_state_expected_socket), a
    ; The completed batch released its local state after ACK/ER. This CLOSED
    ; may arrive after traffic for the next link, so it must not reset parser,
    ; active socket, local manifest, UI, or the absolute continuation lease.
    jp .waitIPD
.closedActive:
    ld a, (incoming_socket_id)
    ld hl, active_socket_id
    cp (hl)
    jp nz, .waitIPD
.closedNormal:
    ld a, (xfer_done) : or a
    ; Same finalizer as empty-chunk path (CRC + close + ACK). Do not
    ; close/success without ACK — that left the PC WaitingAck forever.
    jp nz, .finalize_transfer

.closed_continue:
    ; A control name alone does not attribute this socket to the live op_id.
    call PendingSocketUnrelated
    jr c, .inter_manifest_local_drop
.closed_continue_local:
    ld hl, file_opened
    ld b, 5
    call OrBytes
    jp nz, Wifi_ClosedAbort
    ld a, (queue_manifest_loaded) : or a
    jp nz, Wifi_ClosedAbort
    call ResetActiveSocket
    jp .waitIPD

; Drop only a local, unattributable socket/parser attempt while WAIT_NEXT is
; holding the operation-wide lease.  A live manifest has an attributable
; continuation and must still take the fatal path on timeout/malformed input.
.inter_manifest_local_drop:
    ld a, (operation_state_active)
    or a
    jr z, .inter_drop_idle
    call PendingSocketUnrelated
    jp nc, Wifi_ProtoAbort
    call QueueResetLocalManifest
    call ResetActiveSocket
    ld a, #FF
    ld (incoming_socket_id), a
    jp recv_keep_ui_preserve_lease
.inter_drop_idle:
    call TransferSocketStateActive
    jp nz, Wifi_ProtoAbort
    jp .waitIPD_loop

; =============================================================================
; RUTINAS DE ABORTO (UNIFICADAS)
; =============================================================================

; Entrada unificada para abortos.
; Flujo: reset SP, beep, cerrar/borrar archivo si abierto,
;        rearmar/restaurar listener y esperar tecla o red.
; HL/C may be preloaded for status (Wifi_UserCancel); else FAIL defaults.
Wifi_UserCancel:
    ld a, (active_socket_id)
    cp #FF
    jr z, .notify_done
    IFDEF NEXT_UART
    ; BREAK waits for the pending pull above; only its short AT trailer remains.
    call OverlapAbort
    ENDIF
    call Wifi_FlushSilence
    call sendCancel
    jr c, .notify_done
.reply_sent:
    call checkSendOkErr
    jr c, .notify_done
    ; The reply must reach the client before cleanup. The client closes
    ; after consuming it; that CLOSED is the end-to-end delivery barrier.
    call WaitUpdateClientClose
.notify_done:
    ; "Cancelled" — BREAK or correlated BRXCANCEL: the peer-close status tail.
    jr Wifi_ClosedAbort

Wifi_ManifestIdleAbort:
    scf
    jr generic_abort_reason

generic_abort:
    or a
generic_abort_reason:
    ld hl, UI.msg_status_fail       ; "Aborted" — closed / proto / timeout
    ld c, UI.ATTR_STATUS_FAIL
generic_abort_status:
    ; Do NOT hold DI across esxDOS/ESP — freezes the machine (divMMC needs IF).
    ld sp, stack_top
    ei
    IFDEF NEXT_DUAL_RECV
    nextreg #52, L2_DRV_MMU2
    ENDIF
    push af
    push hl
    push bc
    IFDEF NEXT_UART
    call @L2.Far : db L2E_DONE  ; no chart head beside the reason
    call OverlapAbort           ; leaves HL at the capture pages: status saved first
    ENDIF
    call UI.QueueMarkCurrentError
    call ResetActiveSocket
    ; 1) Final reason once (Cancelled or Aborted) + beep
    pop bc
    pop hl
    call Display.showStatus
    call BeepError

    ; 2) Delete partial silently (no extra status lines — avoids message spam)
    ld a, (update_mode)
    or a
    jr z, .ga_norm_del
    call EsxDOS.deleteUpdateTemp
    jr .ga_del_done
.ga_norm_del:
    ld a, (file_opened)
    or a
    jr z, .ga_after_del
    call EsxDOS.deleteFile
.ga_del_done:
    ; closeOnly invalidates an ambiguous handle; unlink failure must not leave
    ; the receive state claiming that a file is still open.
    xor a
    ld (file_opened), a
.ga_after_del:
    xor a
    ld (update_mode), a

    ; 3) Restore listen while keeping the final reason visible.
    call UI.showReconnecting
    pop af
    jr nc, Wifi_FullRestoreWait
    IFDEF NEXT_UART
    call Wifi_RearmServerVerified
    ELSE
    call Wifi_RearmServer
    ENDIF
    call nc, getMyIp
    jr nc, Wifi_RestoredWait
Wifi_FullRestoreWait:
    call Wifi_RestoreListen
    ; Same automatic retry as init, without clearing the result on success.
    IFDEF NEXT_UART
    call c, Wifi_StartupListen
    ELSE
    call c, Wifi_RestoreListen
    ENDIF
    jr nc, Wifi_RestoredWait
    call Wifi.init.err
    IFDEF NEXT_UART
    call RestoreSessionBaud
    ENDIF
    jp recv                      ; the retry key acknowledged the result
Wifi_RestoredWait:
    IFDEF NEXT_UART
    call RestoreSessionBaud
    ENDIF
    call UI.QueueDrawReadyStatus
    call WaitNetworkOrRecv
    ; Only a key returns; network wake jumps straight into the parser.
    call Wifi_FlushSilence
.flush:
    call Wifi_FlushSilence
    jp WaitResetToRecv

; --- Entry points for abort ---

Wifi_ClosedAbort:
    ; An orderly peer close while a transfer is active is the desktop client's
    ; cancellation signal. Timeouts, Wi-Fi loss and protocol faults stay Aborted.
    ld hl, msg_status_cancel
    ld c, UI.ATTR_STATUS_FAIL
    or a
    jr generic_abort_status

Wifi_ProtoAbort:
    jr generic_abort

Wifi_PayloadTimeoutAbort:
    IFDEF NEXT_UART
    call FinishPassivePull      ; deferred BREAK also wins if the pull stalls
    ENDIF
Wifi_EnvelopeAbort:
    ld a, (discard_mode)
    cp 4
    jr z, DropUnrelatedSocket
    call PendingSocketUnrelated
    jr c, DropUnrelatedSocket
    jr Wifi_ProtoAbort

; CF=1 only for an unattributable socket during WAIT_NEXT. Parser mode/name
; alone is insufficient: a BRXQ header must identify the active operation.
; Partial BRXCANCEL bodies cannot cancel before full CRC/op_id validation.
PendingSocketUnrelated:
    ld a, (operation_state_active)
    or a
    ret z
    ld a, (queue_manifest_loaded)
    or a
    ret nz
    ld a, (update_mode)
    or a
    ret nz
    ld a, (manifest_mode)
    or a
    jr z, .unrelated
    ld a, (cancel_mode)
    or a
    jr nz, .unrelated
    jp ManifestMatchesActiveOperation
.unrelated:
    scf
    ret

; Foreign payloads never gain a fresh lease by keeping the UART busy.
; Preserve the live receive loop's BC/DE/HL; only AF is scratch.
; Active receive loops abort immediately on a latched Next UART RX error.
; Non-receive AT/reply deadlines call CheckDiscardLeaseOnly directly so RX
; errors fail their caller cleanly instead of unwinding into Wifi_ProtoAbort.
CheckDiscardLease:
    IFDEF NEXT_UART
    ld a, (@Uart._rx_errors)
    or a
    jr nz, Wifi_ProtoAbort
    ENDIF
    jp CheckDiscardLeaseOnly
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE
CheckDiscardLeaseOnly:
    ld a, (discard_mode)
    cp 4
    ret nz
    ld a, (operation_state_active)
    or a
    ret z
    push hl
    push de
    call ReadIm2Ticks
    ld de, (UI.xfer_start_frames)
    or a
    sbc hl, de
    ld a, h
    cp MANIFEST_IDLE_TICK_HI
    pop de
    pop hl
    jp nc, Wifi_ManifestIdleAbort
    ret
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; Bound a foreign drain to 2 MiB independently of the active queue's budget.
StartDiscardUnrelated:
    ld hl, 0
    ld de, (xfer_rem_lo)
    or a
    sbc hl, de
    ld hl, #20
    ld de, (xfer_rem_hi)
    sbc hl, de
    jr c, DropUnrelatedSocket
    ld a, 4
    ld (discard_mode), a
    ld (hdr_phase), a
    ret

; Oversized/stalled foreign frames cannot require draining their declaration.
; CIPCLOSE and the UART flush are bounded; no operation state/lease is renewed.
DropUnrelatedSocket:
    ld a, (active_socket_id)
    cp #FF
    jr z, .reset
    ld (msg_at_close_id + 12), a
    ld hl, msg_at_close_id
    call espSendCmdZ
    call Wifi_FlushSilence
.reset:
    call QueueResetLocalManifest
    call ResetActiveSocket
    jp recv_keep_ui_preserve_lease

; BREAK cancels active work. Returns Z only for BREAK while idle: just the main
; loop asks then, since elsewhere a reply may be arriving.
CheckUserCancel:
    call UI.CheckBreak
    ret nz
    call TransferStateActive
    ret z
    IFDEF NEXT_UART
    ld a, (pull_ahead)
    or a
    jr z, .cancel_now
    ld a, PULL_CANCELLED
    ld (pull_ahead), a           ; wait for this pull, then discard it and send CA
    ret
.cancel_now:
    ENDIF
    jp Wifi_UserCancel
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

AskIdleExit:
    call UI.AskExit
    ret c                        ; the next operation draws its own status
    jp UI.showWaiting

    IFDEF NEXT_UART
ExitToNextZXOS:
    ld sp, stack_top
    call @Uart.capDisarmSafe    ; NextZXOS gets the pulse interrupt mode back
    ELSE
ExitToBasic:
    ld sp, stack_top
    ENDIF
    ei
    ld hl, msg_status_exit
    ld c, UI.ATTR_STATUS_NEUTRAL
    call Display.showStatus

    ; Skip ESP probing/reset if Uart.init never touched the UART (e.g. -send preflight error).
    ld a, (@Uart.initialized)
    or a
    jr z, .release_wait_start

    ; Leave the shared ESP ready for the next dot command. Explicit ERROR is
    ; harmless for an already-selected setting; silence falls back to reset.
    IFDEF NEXT_UART
    call Normalize115200
    jr c, .reset_esp
    ENDIF
    call Wifi_EnsureCommandMode
    jr c, .reset_esp
    call closeAllConnections
    IFDEF NEXT_UART              ; Classic's rearm already left both at 0
    ld hl, msg_cipmode0
    call .set_exit_mode
    jr c, .reset_esp
    ENDIF
    ld hl, msg_at_server_off
    call .set_exit_mode
    jr c, .reset_esp
    IFDEF NEXT_UART
    ld hl, msg_at_ciprecvmode0
    call .set_exit_mode
    jr c, .reset_esp
    ENDIF
    ld hl, msg_cipmux0
    call .set_exit_mode
    jr nc, .release_break
.reset_esp:
    IFDEF NEXT_UART
    call Wifi_HardReset115200
    ELSE
    ld hl, msg_at_rst
    call espSendAtCmdZ           ; the next program starts from a fresh ESP
    ENDIF

.release_break:
    IFDEF NEXT_UART
    call @Uart.setBaud115200
    ENDIF
.release_wait_start:
    ld b, 100
.release_wait:
    call UI.CheckBreak
    jr nz, .return
    halt
    djnz .release_wait
.return:
    call EsxDOS.homeDrive
    IFDEF NEXT_UART
    IFDEF NEXT_DUAL_RECV
    call RxBankFree
    ENDIF
    call @L2.Free
    jp NEXTZXOS_RETURN_ADDR
    ELSE
    ld a, (return_error)         ; a finished -send keeps its result
    jp ReturnToBasic
    ENDIF

.set_exit_mode:
    call espSendAtCmdZ
    ret c
    call checkOkErr
    ret nc
    or a                         ; explicit ERROR is an idempotent result
    ret nz
    scf                          ; no response: use the reset fallback
    ret

    IFDEF NEXT_UART
msg_status_exit: db "Returning to NextZXOS", 0
    ELSE
msg_status_exit: db "Returning to BASIC", 0
    ENDIF
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; Z=0 when local socket/header/manifest state is active; destroys A/B.
TransferSocketStateActive:
    push hl
    call HeaderOrFileActive
    pop hl
    ret nz
    ld a, (queue_manifest_loaded)
    or a
    ret

; Z=0 when any local or global operation state is active; destroys A/B.
TransferStateActive:
    call TransferSocketStateActive
    ret nz
    ld a, (operation_state_active)
    or a
    ret

ResetActiveSocket:
    ld a, #FF
    ld (active_socket_id), a
    IFDEF NEXT_UART
    xor a
    ld (pull_ahead), a
    ENDIF
    IFDEF NEXT_PASSIVE_RECV
    xor a
    ld (passive_ok_owed), a
    ENDIF
    ret

WaitNetworkOrRecv:
    call UI.WaitKeyOrNetwork
    ret nc
.listen:
    call QueueResetShellState
    call UI.QueueDrawListeningStatus
    jp recv_keep_ui

WaitKeyResetToRecv:
    call UI.showPressKey
    call UI.WaitKey
.reset:
    call ResetActiveSocket
    jr WaitResetToRecv

WaitNetworkResetToRecv:
    call UI.showPressKey
    call ResetActiveSocket
    call WaitNetworkOrRecv

WaitResetToRecv:
    call UI.QueueDrawShell
    call UI.ResetTransferStats
    jp recv
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

HeaderOrFileActive:
    ld hl, manifest_mode        ; four contiguous flags, asserted below
    jr OrFourBytes
PayloadRemaining:
    ld hl, xfer_rem_lo
OrFourBytes:
    ld b, 4
; HL = start, B = count (> 0). Returns A = bitwise OR of bytes, Z iff all zero, CF = 0.
; Destroys HL, B, A. Preserves C, DE.
OrBytes:
    xor a
.loop:
    or (hl)
    inc hl
    djnz .loop
    ret
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; =============================================================================
; RUTINA GENÉRICA DE ACUMULACIÓN DE FASE
; Entrada:
;   B = expected length
;   DE = destination buffer base address
;   HL = pointer to position variable in memory
; Modifica: buf_ptr, chunk_work, la variable de posición
; Salida: Z=1 si fase completa, Z=0 si faltan datos (ret al caller)
; =============================================================================
accumulate_hdr_pos:
    ld hl, hdr_pos
accumulate_hdr:
    ld de, hdr_buf
accumulate_phase:
    ld c, (hl)
    ; Calcular bytes restantes = expected - current
    ld a, b
    sub c                   ; A = bytes needed = default take
    ret z                   ; Ya completo (Z=1)

    push bc                 ; B=expected, C=current
    push hl                 ; pos var pointer

    ; Destination = dest_buf + current
    ld h, d
    ld l, e
    ld b, 0
    add hl, bc
    ex de, hl

    ; take = min(chunk_work, needed), kept in A
    ld bc, (chunk_work)
    inc b : dec b : jr nz, .ap_take_need   ; chunk_work > 255, take = needed
    cp c
    jr c, .ap_take_need                    ; needed < chunk_work
    ld a, c                                ; chunk_work <= needed
.ap_take_need:

    ; Source = buf_ptr, count = take
    ld hl, (buf_ptr)
    ld b, 0
    ld c, a
    push bc
    ldir
    ld (buf_ptr), hl

    ; Update position: pos += take
    pop bc                  ; C=take
    pop hl
    pop de                  ; D=expected, E=old pos
    ld a, c
    add a, e
    ld (hl), a
    cp d
    push af

    ; Update chunk_work -= take (BC still 0:take from pop bc above)
    ld hl, (chunk_work)
    or a
    sbc hl, bc
    ld (chunk_work), hl

    pop af                  ; Z=1 if pos == expected
    ret

    IFDEF NEXT_UART
; Request the next block before the SD write so it arrives while F_WRITE runs.
; Only for passive receive inside a queued file with more payload to come: the
; sender stops at each file end until it has its reply. Not during a direct SD
; write, which lost data every time it was tried, and not in active q3f1k mode,
; where an early credit can leave Recv/SEND OK/+IPD racing the 512 B FIFO.
; HL = data, BC = length; both preserved.
PullAhead:
    push hl
    ld a, (@Uart.cap_on)
    ld hl, @Uart.cap_off
    or (hl)
    ld hl, @EsxDOS.direct
    or (hl)
    ld hl, update_mode
    or (hl)
    IFDEF NEXT_DUAL_RECV
    ld hl, legacy_flow_mode
    or (hl)
    ENDIF
    jr nz, .done
    ld hl, (xfer_rem_hi)
    ld a, h
    or l
    jr nz, .more
    ld hl, (xfer_rem_lo)
    sbc hl, bc
    jr z, .done                 ; this block ends the file
.more:
    push bc
    ld hl, msg_at_ciprecvdata
    call espSendCmdZ
    pop bc
    jr c, .done                 ; not sent: the normal request follows the write
    ld a, PULL_PENDING
    ld (pull_ahead), a
    call @Uart.capArm
.done:
    pop hl
    ret

; One terminal boundary for data, empty/error replies and expired pulls.
; Cancellation dispatches before the received block can reach CRC/SD/retry.
FinishPassivePull:
    ld a, (pull_ahead)
    cp PULL_CANCELLED
    jp z, Wifi_UserCancel
    xor a                       ; PULL_IDLE
    ld (pull_ahead), a
    ret

; An abort leaves nothing armed or captured. A UART error ends early requests
; until the server is restarted; later files use the serial path. AF preserved.
OverlapAbort:
    push af
    ld a, (@Uart._rx_errors)
    or a
    jr z, .clean
    ld (@Uart.cap_off), a
.clean:
    call @Uart.capReset
    xor a
    ld (pull_ahead), a
    pop af
    ret
    ENDIF

; =============================================================================
; LÓGICA DE FASES
; =============================================================================
consumeChunk:
    IFDEF NEXT_UART
    ld hl, buffer
    ELSE
    ld hl, (raw_pending)
    ld a, h : or high buffer : ld h, a
    ENDIF
    ld (buf_ptr), hl
    ld (chunk_work), bc
    ld a, (xfer_done) : or a : ret nz
.loop:
    ld bc, (chunk_work)
    ld a, b : or c : ret z
    ld a, (hdr_phase)
    or a : jr z, .phase0
    dec a : jr z, .phase1
    dec a : jp z, .phase2
    dec a : jp z, .phase3
    dec a : jp z, .payload
    ; Phase 5: 2-byte trailing CRC16 (LE) for T*/X* queued files.
    ld b, 2
    ld de, expected_crc
    ld hl, hdr_pos
    call accumulate_phase
    ret nz
    jp .mark_done

.phase0: ; HEADER (10 bytes -> hdr_buf)
    ld b, 10
    call accumulate_hdr_pos
    ret nz                  ; Faltan datos, volver a esperar chunk
    ; Fase completa
    call validateHeader : jp c, Wifi_EnvelopeAbort
    ld a, 1 : jp .set_phase

.phase1: ; FILE MARKER (2 bytes -> fn_buf)
    ld b, 2
    ld de, fn_buf
    ld hl, fn_pos
    call accumulate_phase
    ret nz
    IFDEF NEXT_UART
    xor a
    ld (mask_phase), a
    ENDIF
    ld a, (fn_buf) : cp 'F'
    jr z, .file_marker
    IFNDEF NEXT_UART
    cp 'R' : jr z, .queued_marker ; rx1: RN/RL only for a queued file
    cp 'T' : jp nz, .badFn        ; P2P: TN trailing-CRC only for a queued file
    ELSE
    cp 'T' : jr z, .queued_marker ; P2P: TN/TB/TC trailing-CRC queued file
    cp 'X' : jp nz, .badFn        ; P2P: XN/XB/XC masked trailing-CRC queued file
    ENDIF
.queued_marker:
    ld a, (queue_manifest_loaded)
    or a : jp z, .badFn
.file_marker:
    ld a, (fn_buf+1) : cp 'N'
    IFDEF NEXT_DUAL_RECV
    jr z, .marker_ok
    cp 'B'                       ; b2: a file in blocks of 2 KiB
    jr z, .marker_ok
    cp 'C'                       ; b16: a queued file in banked 16 KiB blocks
    jr z, .marker_b16
    ; Legacy/PC FT and FX aliases -> normalize to TN / XN (queued files only).
    ld b, a
    ld a, (fn_buf)
    cp 'F'
    jp nz, .badFn
    ld a, (queue_manifest_loaded)
    or a
    jp z, .badFn
    ld a, b
    cp 'T'
    jr z, .norm_tx
    cp 'X'
    jp nz, .badFn
.norm_tx:
    ld (fn_buf), a
    ld a, 'N'
    ld (fn_buf + 1), a
    jr .marker_ok
.marker_b16:
    ld a, (legacy_flow_mode)
    or a
    jp z, .badFn
    ld a, (rx_bank_pages + 1)
    or a
    jp z, .badFn
    ld a, (queue_manifest_loaded)
    or a
    jp z, .badFn
    jr .marker_ok
    ENDIF
    IFNDEF NEXT_UART
    jr z, .classic_n
    cp 'T'                       ; FT alias -> normalize to TN (queued files only)
    jr z, .classic_ft
    ; FL/RL restores bit 31 as raw length, only for a queued high-bit header.
    cp 'L' : jp nz, .badFn
    ld a, (fn_buf) : cp 'T' : jp z, .badFn
    ld a, (compressed_mode)
    or a : jp z, .badFn
    jr .classic_raw_u32
.classic_ft:
    ld a, (fn_buf) : cp 'F' : jp nz, .badFn
    ld a, (queue_manifest_loaded) : or a : jp z, .badFn
    ld hl, 'T' | ('N' << 8)
    ld (fn_buf), hl
    jr .classic_raw_u32
.classic_n:
    ld a, (fn_buf) : cp 'T' : jr nz, .marker_ok
.classic_raw_u32:
    xor a
    ld (compressed_mode), a
    ld (probe_mode), a
    ld hl, (hdr_buf+6) : ld (xfer_rem_hi), hl
    ELSE
        IFNDEF NEXT_DUAL_RECV
        jp nz, .badFn
        ENDIF
    ENDIF
.marker_ok:
    ld hl, (xfer_rem_lo) : ld (total_size_lo), hl
    ld hl, (xfer_rem_hi) : ld (total_size_hi), hl
    ld a, 2
    jp .set_phase

.phase2: ; META (3 bytes -> hdr_buf reutilizado)
    ld b, 3
    ld hl, meta_pos
    call accumulate_hdr
    ret nz
    ; Extraer y validar valores. Un manifiesto fija secuencia y total del lote.
    ld a, (hdr_buf)
    ld b, a
    ld a, (hdr_buf+1)
    ld c, a
    ; While WAIT_NEXT is active, defer malformed BRXCANCEL envelope metadata
    ; to the bounded drain path.  The nine-byte name length identifies the
    ; control candidate; a valid 0/1 envelope continues to normal name/magic
    ; validation below. Idle malformed behavior remains fatal as before.
    ld a, (operation_state_active)
    or a
    jr z, .meta_validate
    ld a, (queue_manifest_loaded)
    or a
    jr nz, .meta_validate
    ld a, (hdr_buf+2)
    cp 9
    jr nz, .meta_validate
    ld a, b
    or a
    jr nz, .meta_cancel_candidate
    ld a, c
    cp 1
    jr nz, .meta_cancel_candidate
.meta_validate:
    ld a, (queue_manifest_loaded)
    or a
    jr z, .meta_store
    ld a, (probe_mode)
    or a
    jp nz, Wifi_ProtoAbort
    ld a, (batch_curr)
    inc a
    cp b
    jp nz, Wifi_ProtoAbort
    ld a, (batch_total)
    cp c
    jp nz, Wifi_ProtoAbort
.meta_store:
    ld a, b
    ld (batch_curr), a
    ld a, c
    ld (batch_total), a
    or a : jp z, Wifi_EnvelopeAbort                 ; batch_total must be >= 1
    cp 100 : jp nc, Wifi_EnvelopeAbort              ; protocol/UI limit is 99 files
    cp b : jp c, Wifi_EnvelopeAbort                 ; batch_total must be >= batch_curr
    ld a, (hdr_buf+2)  : ld (name_len), a
    cp 1 : jp c, .badNameLen
    ld c, a                     ; C = name_len (batch_total is stored)
    ld a, (queue_manifest_loaded)
    or a
    ld a, c
    jr z, .p2_short_name
    inc b : dec b               ; B = batch_curr
    jr z, .p2_short_name
    cp MAX_REL_PATH + 1
    jr c, .p2_name_ok
.p2_short_name:                 ; longer manifest names also fail here
    cp 13 : jp nc, .badNameLen
    jr .p2_name_ok
.meta_cancel_candidate:
    ; Keep the complete LAIN envelope in the normal filename phase.  The
    ; payload remainder does not include these name bytes; rejecting here
    ; would desynchronise the stream by draining the filename as payload.
    ld a, b
    ld (batch_curr), a
    ld a, c
    ld (batch_total), a
    ld a, (hdr_buf+2)
    ld (name_len), a
.p2_name_ok:
    xor a
    ld (name_pos), a
    ld a, 3
.set_phase:
    ld (hdr_phase), a
    jp .loop

.phase3: ; FILENAME (queued leaf -> path_buf; control transfer -> fname_buf)
    ld a, (name_len)
    ld b, a
    call SelectLainNameBuffer
    ld hl, name_pos
    call accumulate_phase
    ret nz

.p3_done:
    ld a, (name_len) : ld l, a : ld h, 0
    call SelectLainNameBuffer
    add hl, de : xor a : ld (hl), a
    xor a
    ld (update_mode), a
    ld a, (probe_mode) : or a : jr z, .p3_normal
.p3_probe_ack:
    call sendProbeAck
    jp c, Wifi_EnvelopeAbort
    call ResetActiveSocket
    ld a, (operation_state_active)
    or a
    jp nz, recv_keep_ui_preserve_lease
    jp recv

.p3_normal:
    ; A manifest-backed frame is always queue data. Its manifest path is
    ; authoritative, even when the LAIN leaf happens to be the reserved BRZX
    ; control name used by manifestless autoupdate sessions.
    ld a, (queue_manifest_loaded)
    or a
    jr z, .p3_classify
    ld a, (batch_curr)
    or a
    jr z, .p3_classify
    jr .p3_file
.p3_classify:
    call IsAutoUpdate
    jr nz, .p3_not_upd
.p3_update:
    ; Autoupdate is outside BRXQ. A second client must not replace the server
    ; while a correlated operation is waiting for its next manifest. Drain its
    ; payload, return ER, and preserve the original operation and lease.
    ld a, (operation_state_active)
    or a
    jr z, .p3_update_idle
.p3_reject_unrelated:
    call StartDiscardUnrelated
    jp .loop
.p3_update_idle:
    ld a, (batch_total)
    dec a
    jp nz, Wifi_ProtoAbort       ; BRZX autoupdate must be a 1/1 transfer
    ld a, 1
    ld (update_mode), a
    ld (UI.drive_unseen), a      ; no time to read the card with the payload coming
    call EsxDOS.homeDrive
    call EsxDOS.getCurrentDir
    call UI.QueueDrawListeningStatus
    xor a
    ld (hdr_pos), a              ; reuse hdr_buf for the payload prefix
    ; UI: show update banner in status
    ld hl, msg_status_updating
    call Display.showStatusNeutral
.p3_not_upd:
    call IsCancelFrame
    jr nz, .p3_not_cancel
    call StartCancelFrame
    jp .loop
.p3_not_cancel:
    call IsQueueManifest
    jr nz, .p3_file
    ld a, (batch_curr)
    or a
    jr z, .queue_manifest_index_ok
    ; BRXQUEUE is the manifest envelope, whose LAIN index is always zero.
    ; While WAIT_NEXT is active, drain an unrelated malformed envelope and
    ; preserve the global operation/lease. Idle malformed behavior is retained.
    ld a, (operation_state_active)
    or a
    jp z, Wifi_ProtoAbort
    jp .p3_reject_unrelated
.queue_manifest_index_ok:
    call StartQueueManifest
    IFDEF NEXT_DUAL_RECV
    call SendLegacyFlowCredit
    jp c, Wifi_EnvelopeAbort
    ENDIF
    jp .loop

.p3_file:
    ; Between manifests there is no legal data file: the next frame must be
    ; BRXQUEUE (or a correlated cancel). Drain an unrelated client's payload
    ; and release only that socket instead of aborting the live operation.
    ld a, (operation_state_active)
    or a
    jr z, .p3_file_owned
    ld a, (queue_manifest_loaded)
    or a
    jr z, .p3_reject_unrelated
.p3_file_owned:
    ld a, (batch_curr)
    or a
    jp z, Wifi_ProtoAbort
    ; BRZX autoupdate is a control transfer: it carries no BRXQ manifest by
    ; design, so only a normal queued file may demand one here.
    ld a, (update_mode)
    or a
    jr nz, .p3_file_checked
    ld a, (queue_manifest_loaded)
    or a
    jp z, Wifi_ProtoAbort       ; BRXQ v3 normal files require a manifest
.p3_file_checked:
    call ValidateManifestBudget
    jp c, Wifi_ProtoAbort
    call UI.QueueDrawCurrentFile

    ; Manifest queues pre-check their full byte budget while the client is
    ; idle. Checked FWRITE still owns any late disk-full error.

    ; Footer/bar: non-manifest already drawn by UI.QueueDrawCurrentFile →
    ; UI.QueueDrawLowerPanel (UI.DrawEmptyBar + UI.QueueDrawInfo). Manifest batch
    ; drew footer at QueueLoadManifest (idle window). NEVER redraw 40+
    ; glyphs here — client is already streaming payload.
    ld a, (update_mode)
    or a
    jr nz, .space_ok              ; keep "UPDATING SERVER..." visible
    call UI.showStatusReceivingFile
    jr .space_ok

; --- MANEJADORES DE ERROR ---

.err_update_invalid:
    ld hl, msg_err_update
    jr .diskAbortUnsynced

.err_update_size:
    ld hl, msg_err_update_size
.diskAbortUnsynced:
    or a                        ; CF=0: drain with Wifi_FlushSilence

.diskAbort:
    push af
    push hl
    jr c, .diskAbortSynced
    call Wifi_FlushSilence
.diskAbortSynced:
    IFDEF NEXT_UART
    ld a, (UI.queue_lower_panel_drawn)
    or a
    jr z, .diskAbortNoL2
    call @L2.Far : db L2E_DONE
.diskAbortNoL2:
    ENDIF
    call UI.QueueMarkCurrentError
    call UI.Wifi_UiClearTransferArea
    pop hl
    call Display.showStatusFail
    call BeepError

    ; Sin ACK: el PC debe detener la cola igual que en un fallo de CRC.
    ; A sender may already be streaming more than FlushSilence can drain, so
    ; close/re-arm the TCP server before accepting another LAIN header.
    xor a
    ld (update_mode), a
    pop af
    jp c, WaitNetworkResetToRecv
    call ResetActiveSocket
    call UI.showReconnecting
    jp Wifi_FullRestoreWait

.space_ok:
    ld a, (update_mode)
    or a
    jr z, .space_normal_file
    ; --- AUTOUPDATE: always /BIN/BRZX.NEW (never overwrite live until CRC OK) ---
    ; Accept any 16-bit BRX2/BRN2 container length (>= PAYLOAD_HEADER_LEN, <= #FFFF).
    ld hl, (xfer_rem_hi)
    ld a, h
    or l
    jr nz, .err_update_size
    ld hl, (xfer_rem_lo)
    ld bc, PAYLOAD_HEADER_LEN
    sbc hl, bc                  ; CF=0 from OR L
    jr c, .err_update_invalid
.upd_size_ok:
    call EsxDOS.prepareUpdateFile
    jp c, .fileCreateFail
    ld a, 1
    ld (file_opened), a
    jr .space_opened

.space_normal_file:
    ; BRXQ v3: the manifest path is authoritative for every queued file.
    call OpenHierarchicalFile
    jp c, .hierCreateFail
    ld a, 1 : ld (file_opened), a
    IFDEF NEXT_UART
    ld a, (@EsxDOS.fhandle)
    ld hl, (IM2_TICKS)
    ld ix, @L2.Esx
    ld c, 0
    or a
    call @L2.Far : db L2E_DISK_OPEN
    ld l, a
    ld h, c
    ld (@EsxDOS.fhandle), hl
    jp c, Wifi_ProtoAbort
    ENDIF
.space_opened:
    ; Opened or recoverably rejected: start the same payload timer/credits.
    call StartFileTimer
    ld a, (batch_curr)
    cp 1
    jr nz, .session_tick_ready
    ld hl, (queue_buf + 30)
    dec hl
    ld a, h
    or l
    jr nz, .session_tick_ready
    ld (session_elapsed_sec), hl
    ld (session_elapsed_sec_hi), hl
    ld (session_elapsed_ticks), a
.session_tick_ready:
    call UI.InitProgressGate

    IFNDEF NEXT_UART
    ld a, (compressed_mode)
    or a
    jr z, .compression_ready
    ld hl, (chunk_work)
    ld a, h : or l
    jp nz, Wifi_ProtoAbort       ; client must wait for the initial credit
    xor a
    ld (hdr_pos), a
    call sendAckFile
    jp c, Wifi_ProtoAbort
.compression_ready:
    ENDIF
    ; Zero-byte queued files carry no payload bytes (and no q3f1k block credit).
    ; Trailing-CRC files (T*/X*) still read their 2-byte CRC in phase 5.
    call PayloadRemaining
    jr nz, .enter_payload
    call EnterTrailingCrcIfNeeded
    jp c, .loop
    jp .mark_done
.enter_payload:
    ; Fase 4: Payload
    IFDEF NEXT_DUAL_RECV
    ld a, 4 : ld (hdr_phase), a
    call SendLegacyFlowCredit
    jp c, Wifi_ProtoAbort
    jp .loop
    ELSE
    jp .payload_phase
    ENDIF

.payload:
    IFNDEF NEXT_UART
    ; The speed counts the time that file data takes on the UART, once per
    ; burst: the decoder comes back here with each block.
    ld a, (manifest_mode)
    or a
    jr nz, .burst_counted
    ld hl, (rx_burst)
    ld (rx_burst), a
    ld (rx_burst + 1), a
    ld de, (rx_ticks)
    add hl, de
    ld (rx_ticks), hl
    jr nc, .burst_counted
    ld hl, (rx_ticks + 2)
    inc hl
    ld (rx_ticks + 2), hl
.burst_counted:
    ld a, (compressed_mode)
    or a
    jp nz, CompressedPayload
    ENDIF
    ld bc, (chunk_work)
    ld hl, (xfer_rem_hi) : ld a, h : or l : jr nz, .lenReady
    ld hl, (xfer_rem_lo) : push hl : or a : sbc hl, bc : pop hl
    jr nc, .lenReady
    ld b, h : ld c, l

.lenReady:
    ld a, b : or c : jr z, .mark_done

    ld a, (manifest_mode)
    or a
    jp nz, .manifest_payload

    ld a, (update_mode)
    or a
    call nz, ValidateUpdatePrefix
    jr nc, .update_prefix_ok
    ; The desktop side may still be writing. Drain to the payload boundary,
    ; then return ER after it can be received reliably.
    ld a, 1
    ld (discard_mode), a
.update_prefix_ok:

    ; --- CHECK DISCARD MODE ---
    ld a, (discard_mode)
    or a
    jr nz, .discard_only

    IFDEF NEXT_DUAL_RECV
    ld a, (fn_buf + 1)
    cp 'C'
    jr nz, .plain_payload
    call WriteBankedPayload
    jp c, Wifi_ProtoAbort
    jr .update_counters
.plain_payload:
    ENDIF

    ; Modo normal: CRC + escribir
    ld hl, (buf_ptr)
    ld a, (xfer_poll_divider)
    or a
    jr nz, .payload_crc_ready
    call CrcUpdateBuf
.payload_crc_ready:
    IFDEF NEXT_UART
    call UnmaskPayloadIfX
    call PullAhead
    call EsxDOS.writeChunkPtr
    jp c, Wifi_ProtoAbort
    ELSE
    call WritePayload
    jp c, Wifi_ProtoAbort
    ENDIF

.discard_only:
    ; Solo actualizar contadores, no escribir ni CRC

.update_counters:
    call UpdateCountersBC

    ; UpdateCountersBC returns Z for an empty high word. The final render
    ; already paints the progress and the rate, even for one-chunk files.
    jr nz, .pending
    ld hl, (xfer_rem_lo)
    ld a, h : or l
    jr nz, .pending
    call EnterTrailingCrcIfNeeded
    jr nc, .mark_done
    ld hl, (chunk_work)
    or a
    sbc hl, bc
    ld (chunk_work), hl
    jp .loop
.pending:
    ; Skip progress bar en modo discard
    ld a, (discard_mode)
    or a
    jr nz, .skip_progress

    ; BC must be chunk size for UI.MaybeUpdateProgressBar (gate subtract).
    ; The percentage and file bar share the byte gate. TransferInfo is about
    ; 1 Hz; on Classic it also adds the due chart columns.
    call UI.MaybeUpdateProgressBar
    call UI.MaybeUpdateTransferInfo  ; Vel/ETA ~1Hz; no VRAM if digits same

.skip_progress:
    IFNDEF NEXT_UART
    ret
    ENDIF
    IFDEF NEXT_DUAL_RECV
    ld a, (discard_mode)
    cp 4
    jr z, .check_xfer_done      ; never credit a rejected foreign socket
    call MaybeLegacyFlowAck
    jp c, Wifi_EnvelopeAbort
    ENDIF
.check_xfer_done:
    call PayloadRemaining
    ret nz

.mark_done:
    ld a, (manifest_mode)
    or a
    jp nz, .manifest_complete

    ; Si estamos en discard mode, mostrar error y reiniciar
    ld a, (discard_mode)
    or a
    jr nz, .discard_complete

    IFDEF NEXT_UART
    call UI.UpdateTransferInfo  ; first: a small file has no speed until now
    call UI.UpdateProgressBar
    ELSE
    call ReadXferElapsedTicks32 ; for DrawFileEnd: without the close and reply
    ld (UI.eta_product), hl
    ld (UI.eta_product + 2), de
    call UI.LoadBatchProgress
    cp b
    call z, DrawFileEnd         ; the other files draw it after their reply
    ENDIF
    ; Complete the cached minibar without rebuilding its fixed bitmap.
    call UI.QueueDrawMiniBarCached

    ld a, 1 : ld (xfer_done), a
    ld hl, 0 : ld (chunk_work), hl : ret

.discard_complete:
    ld a, (update_mode)
    or a
    jr z, .discard_not_update
    ; A bad target signature was drained completely: delete its empty/partial
    ; temp file, then make the rejected update explicit to the waiting client.
    call EsxDOS.deleteUpdateTemp
    jp c, Wifi_ProtoAbort
    ld hl, msg_err_update
    call Display.showStatusFail
    call BeepError
    call sendNak
    jp c, Wifi_ProtoAbort
    jp CleanupRejectedUpdate
.discard_not_update:
    ld a, (discard_mode)
    cp 2
    jr z, .discard_soft_er
    cp 3
    jr z, .discard_file_er
    cp 4
    jr nz, .discard_protected
.discard_control_er:
    ; Invalid/foreign controls are isolated from a live BRXQ operation.
    call sendNak
    ; The foreign peer may already have closed, making CIPSEND fail. That must
    ; not give it a second path to abort the correlated operation.
    jp DropUnrelatedSocket.reset    ; reset manifest/socket, keep the lease
.discard_file_er:
    ; No file was opened. Reuse CRC failure accounting and continuation,
    ; without attempting to unlink the manifest's existing destination.
    call QueueMarkReceiveFail
    jp recv_no_ui.file_fail_accounted
.discard_soft_er:
    ; Invalid manifest: an attributable continuation remains fatal.
    call BeepError
    jp .manifest_invalid_owned   ; ER; malformed continuation is never retryable
.discard_protected:
    ; Cerrar conexión (cliente verá timeout)
    call Wifi_ResetESP
    call Wifi_FlushSilence
    call BeepError

    ld hl, msg_protected_error
    call Display.showStatusFail
    jp WaitKeyResetToRecv

.manifest_payload:
    ld hl, (buf_ptr)
    call CrcUpdateBuf
    ld de, (manifest_ptr)
    push bc
    ldir
    ld (manifest_ptr), de
    pop bc
    call UpdateCountersBC
    IFDEF NEXT_DUAL_RECV
    call MaybeLegacyFlowAck
    jp c, Wifi_EnvelopeAbort
    ENDIF
    jp .check_xfer_done

.manifest_complete:
    ld a, (cancel_mode)
    or a
    jr z, .manifest_queue_complete
    call CrcVerify
    jr c, .discard_control_er
    call ValidateCancelPayload
    jr c, .discard_control_er
    call sendAck
    jp c, Wifi_ProtoAbort
    jp Wifi_UserCancel.reply_sent
.manifest_queue_complete:
    call CrcVerify
    jr c, .manifest_invalid
    call QueueLoadManifest
    jr c, .manifest_invalid
.manifest_loaded:
    ; The first correlated manifest checks the complete operation budget while
    ; the client is idle. Later manifests reuse that accepted global total.
    ld hl, (queue_buf + 30)
    dec hl
    ld a, h
    or l
    jr nz, .manifest_space_ok
.manifest_space_check:
    ld hl, (operation_state_total_bytes)
    ld de, (operation_state_total_bytes + 2)
    ; BRXQ always targets the current queue drive. Autoupdate is manifestless
    ; and performs its own /BIN preflight outside this path.
    ld a, '*'
    call EsxDOS.checkDiskSpace
    or a
    jr nz, .manifest_disk_full
    call refreshDiskUsageBar
.manifest_space_ok:
    xor a
    ld (file_opened), a
    ld (manifest_mode), a
    ; Keep the inter-manifest transition visually stable. The first manifest
    ; advances from list receipt to filesystem preparation; continuations
    ; retain the already-painted next-batch band until file reception resumes.
    ld hl, (queue_buf + 30)
    dec hl
    ld a, h
    or l
    jr nz, .manifest_folder_status_done
    ld hl, msg_status_preparing_transfer
    call Display.showStatusNeutral
.manifest_folder_status_done:
    call PrecreateManifestDirs
    jr c, .manifest_invalid
    ; Publish only after SD preparation succeeds. The previous manifest stays
    ; visible until this point; global chrome/footer/bar remain intact.
    call UI.QueueCommitManifestView
    call UI.QueueDrawListeningStatus
    ; Paint the first Receiving counter while the client is still blocked on
    ; the manifest ACK. Restore batch_curr so the first file metadata remains
    ; sequence 1; its later status call becomes the fast unchanged-state path.
    ld a, 1
    ld (batch_curr), a
    call UI.showStatusReceivingFile
    xor a
    ld (batch_curr), a
    call sendManifestAck
    jp c, Wifi_ProtoAbort
    jp recv_keep_ui

.manifest_disk_full:
    ld hl, msg_err_full
    cp @EsxDOS.ESXDOS_DISK_FULL
    jr z, .manifest_disk_msg
    ld hl, msg_err_disk_query
.manifest_disk_msg:
    push hl
    call sendNak
    pop hl
    jp c, Wifi_ProtoAbort
    scf
    jp .diskAbort

.manifest_invalid:
    ld a, (operation_state_active)
    or a
    jr z, .manifest_invalid_owned
    call ManifestMatchesActiveOperation
    jp c, .discard_control_er     ; foreign/unattributable: preserve live op
.manifest_invalid_owned:
    call sendNak
    jp c, Wifi_ProtoAbort
    ld a, (operation_state_active)
    or a
    jp nz, Wifi_ProtoAbort       ; continuation setup ER aborts the operation
    jp recv_keep_ui

.badFn = Wifi_EnvelopeAbort
.badNameLen = Wifi_EnvelopeAbort

.hierCreateFail:
    cp @EsxDOS.ESXDOS_INTERNAL_PROTECTED
    jr z, .fileCreateFail
    cp @EsxDOS.ESXDOS_INTERNAL_BAD_PATH
    jr z, .hier_soft_er
    cp @EsxDOS.ESXDOS_INTERNAL_LEAF_MISMATCH
    jr z, .hier_soft_er
    ; Any other code is not PROTECTED: .fileCreateFail takes it to the abort.

.fileCreateFail:
    ; Raw esxDOS ERR_NR values remain fatal; only our named protected result
    ; enters the bounded drain/ER path.
    cp @EsxDOS.ESXDOS_INTERNAL_PROTECTED
    jp nz, Wifi_ProtoAbort

    ; --- DIRECTORIO PROTEGIDO ---
    ; 1. Marcar que estamos en modo descarte
    ld a, 1
    ld (discard_mode), a

    ; 2. Seguir recibiendo datos pero sin escribir
    ;    Reutilizamos el loop de payload pero sin llamar a writeChunkPtr
.payload_phase:
    ld a, 4 : jp .set_phase         ; Fase payload

.hier_soft_er:

    ; Leaf mismatch / bad path: drain payload then ER (recoverable).
    ld a, 3
    ld (discard_mode), a
    jp .space_opened

    IFNDEF NEXT_UART
; A finished file's last chart columns, percentage, speed and ETA.
DrawFileEndUnlessLast:
    call UI.LoadBatchProgress
    cp b
    ret z
DrawFileEnd:
    call UI.ChartSample         ; first: UpdateProgressBar completes the chart
    call UI.UpdateProgressBar
    ld hl, (UI.eta_product)
    ld de, (UI.eta_product + 2)
    jp UI.UpdateTransferInfoAtTicks
    ENDIF

CleanupRejectedUpdate:
    xor a
    ld (update_mode), a
    ld (last_progress), a
    call UI.QueueMarkCurrentError
    IFDEF NEXT_UART
    call @L2.Far : db L2E_DONE
    ENDIF
    call UI.QueueClearLowerPanel
    jp WaitNetworkResetToRecv   ; keypress returns to waiting; probe keeps listening

; Select storage for the LAIN FN currently being parsed. Manifest-backed file
; leaves may be 127 bytes and use path_buf temporarily; control-transfer
; names retain the fixed 13-byte fname_buf contract.
SelectLainNameBuffer:
    ld de, fname_buf
    ld a, (queue_manifest_loaded)
    or a
    ret z
    ld a, (batch_curr)
    or a
    ret z
    ld de, @EsxDOS.path_buf
    ret

; Z=1 if LAIN name is exactly "BRZX" (hidden autoupdate package)
IsAutoUpdate:
    ld hl, fname_buf
IsAutoUpdateAtHL:
    ld de, msg_autoupdate_name
    jp CompareAsciiz

IsQueueManifest:
    ld hl, fname_buf
    ld de, msg_manifest_name
    jp CompareAsciiz

IsCancelFrame:
    ld hl, fname_buf
    ld de, msg_cancel_name
    jp CompareAsciiz
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE
CompareAsciiz:
.loop:
    ld a, (de)
    or a
    jr z, .end
    cp (hl)
    ret nz
    inc hl
    inc de
    jr .loop
.end:
    ld a, (hl)
    or a
    ret
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; Carry rejects bad magic, no active operation, or a foreign op_id.
ValidateCancelPayload:
    ld a, (operation_state_active)
    or a
    jr z, .bad
    ld hl, queue_buf
    ld de, msg_cancel_magic
    ld b, 4
    call CompareDeHl
    jr nz, .bad
.op_id:                         ; HL -> 8 op_id bytes; ManifestMatches shares this
    ld de, operation_state_op_id
    ld b, 8
    call CompareDeHl
    ret z                       ; CF=0: the final CP matched
.bad:
    scf
    ret

; CF=0 when manifest_ptr >= queue_buf+40 and queue_buf starts with "BRXQ" + v3.
; Leaves HL = queue_buf + 5 on match.
CheckBrxqHeader:
    ld hl, (manifest_ptr)
    ld de, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    or a
    sbc hl, de
    ret c
    ld hl, queue_buf
    ld de, ManifestMatchesActiveOperation.magic
    ld b, 5
    call CompareDeHl
    ret z
    scf
    ret

; CF=0 only when the buffered BRXQ body can be attributed to the active op_id.
; Rejection never accepts these bytes; it only decides whether a setup error is
; allowed to abort the existing operation or must be isolated as unrelated.
ManifestMatchesActiveOperation:
    call CheckBrxqHeader
    ret c
    ld hl, queue_buf + 18
    jr ValidateCancelPayload.op_id
.magic = brxq_magic
.foreign = ValidateCancelPayload.bad

; BRXQ v3: resolve manifest path for batch_curr.
; The manifest path is authoritative; LAIN FN must match its exact leaf.
; Cy=0 open; Cy=1 A=an internal classification or raw esxDOS code.
; Open the file for batch_curr using its BRXQ v3 manifest entry.
; Both leaf-only and hierarchical entries resolve through path_buf. Directories
; already exist: PrecreateManifestDirs made them at manifest ACK.
; Cy=0 open; Cy=1 A=an internal classification or raw esxDOS code.
OpenHierarchicalFile:
    call QueueFindCurrentName
    jr nc, .ohf_have
    ld a, @EsxDOS.ESXDOS_INTERNAL_BAD_PATH
    scf
    ret
.ohf_have:
    push hl
    push bc
    call .ohf_leaf_matches
    pop bc
    pop hl
    ret c
    call EsxDOS.buildPathBuf        ; manifest path -> exact ASCIIZ path_buf
    ret c
    jp EsxDOS.prepareValidatedFileAtPath

; The manifest says where the file goes, the LAIN header says what is being
; streamed. Refuse to write when they disagree rather than guess.
.ohf_leaf_matches:
.ohf_leaf_reset:
    ld c, 0                         ; length of final component
.ohf_find_leaf:
    ld a, b
    or a
    jr z, .ohf_leaf_found
    ld a, (hl)
    inc hl
    dec b
    cp '/'
    jr z, .ohf_leaf_reset
    inc c
    jr .ohf_find_leaf
.ohf_leaf_found:                    ; A = B = 0, CF=0 from OR A
    sbc hl, bc                      ; HL = manifest leaf
    ld de, @EsxDOS.path_buf         ; exact LAIN leaf, ASCIIZ
    or c                            ; Z: empty leaf, nothing to compare
    ld b, c
    call nz, CompareDeHl
    jr nz, .ohf_leaf_bad
    ld a, (de)
    or a
    ret z
.ohf_leaf_bad:
    ld a, @EsxDOS.ESXDOS_INTERNAL_LEAF_MISMATCH
    scf
    ret
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

; Compare B bytes at DE with HL: Z=1/CF=0 when all match, NZ at the first mismatch.
; Shared by the leaf check and the BRXQ/BRXCANCEL magic and op_id checks.
CompareDeHl:
    ld a, (de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz CompareDeHl
    ret

; HL = upper 4 bytes of op_id (queue_buf+22 or operation_state_op_id+4).
; Returns A = 0 (PC, Z=1), 1 (Classic "P2PT", Z=0), or 5 (Next "P2PX", Z=0),
; and HL = 2-char ASCII badge ("PC", "ZX", or "NX").
ClassifySenderTag:
    ld de, .p2p
    ld b, 3
    call CompareDeHl
    jr nz, .pc
    ld a, (hl)
    ld hl, 'Z' | ('X' << 8)
    sub 'T'
    jr z, .classic
    cp 'X' - 'T'
    jr nz, .pc
    ld l, 'N'
.classic:
    inc a
    ret
.pc:
    ld hl, 'P' | ('C' << 8)
    xor a
    ret
.p2p: db "P2P"
brxq_magic: db "BRXQ", QUEUE_MANIFEST_VERSION
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; Create every directory the accepted manifest needs, while the client is idle
; waiting for the manifest ACK. Doing it at file-open time instead drops UART
; bytes on Classic, the same reason the disk-space precheck lives here.
; QueueLoadManifest validated every entry before reaching this sole call site;
; only this creation pass is allowed to touch the SD.
PrecreateManifestDirs:
    ; Empty path_buf represents the root parent. It also forces the first
    ; nested path through MKDIR instead of comparing against the final path
    ; left behind by the validation pass.
    xor a
    ld (@EsxDOS.path_buf), a
    ld hl, queue_buf + QUEUE_MANIFEST_HEADER_BYTES
    ld a, (queue_buf + 5)
    ld b, a
.pmd_loop:
    push bc                         ; B = entries left
    ld bc, QUEUE_MANIFEST_NAME_LEN_OFF
    add hl, bc
    ld c, (hl)
    inc hl                          ; HL = name bytes
    push hl
    push bc
    ld b, c
    call EsxDOS.samePathParent
    pop bc
    pop hl
    jr z, .pmd_advance              ; adjacent file has the same parent
    push hl
    push bc                         ; C = name length
    ld b, c
    call EsxDOS.buildPathBuf
    call nc, EsxDOS.makePathDirs
    pop bc
    pop hl
.pmd_advance:
    ld b, 0
    add hl, bc                      ; HL = next entry
    pop bc
    djnz .pmd_loop
    ret

StartQueueManifest:
    ld hl, (xfer_rem_hi)
    ld a, h
    or l
    jr nz, .invalid
    ld hl, (xfer_rem_lo)
    ld de, QUEUE_BUF_SIZE + 1   ; OR L above cleared carry
    sbc hl, de
    jr nc, .invalid
    ld hl, queue_buf
    ld (manifest_ptr), hl
    ld a, 1
    ld (manifest_mode), a
    ld a, (operation_state_active)
    or a
    jr nz, .status_done
    IFNDEF NEXT_UART
    ; The first manifest starts one clock across opens, all files and gaps.
    call ReadIm2Ticks32
    ld (rx_start_ticks), hl
    ld (rx_start_ticks + 2), de
    ENDIF
    ld hl, msg_status_manifest
    call Display.showStatusNeutral
.status_done:
    ld a, 4
    ld (hdr_phase), a
    ret
.invalid:
    ; Do not reply while the client may still be streaming the rejected body.
    ; Mode 2 is a malformed idle manifest. During a live operation there is no
    ; bounded body from which to authenticate op_id, so isolate it as an
    ; unrelated control (mode 4) rather than letting another client abort.
    ld a, (operation_state_active)
    or a
    jp nz, StartDiscardUnrelated
    ld a, 2
    ld (discard_mode), a
    jr .status_done

; Receive the fixed BRXCANCEL body through queue_buf without replacing the
; active manifest. Invalid sizes are drained and rejected without touching the
; correlated operation.
StartCancelFrame:
    ; The control envelope is fixed: index=0,total=1.  Invalid metadata is
    ; drained and answered ER without touching the active operation.
    ld a, (batch_curr)
    or a
    jr nz, .invalid
    ld a, (batch_total)
    cp 1
    jr nz, .invalid
    ld hl, (xfer_rem_hi)
    ld a, h
    or l
    jr nz, .invalid
    ld hl, (xfer_rem_lo)
    ld de, 12                   ; OR L above cleared carry
    sbc hl, de
    jr nz, .invalid
    ld hl, queue_buf
    ld (manifest_ptr), hl
    ld a, 1
    ld (manifest_mode), a
    ld (cancel_mode), a
    jr StartQueueManifest.status_done
.invalid:
    jp StartDiscardUnrelated

; Bind each queued file to the manifest's exact aggregate payload budget.
; session_bytes contains completed files; total_size is the current declaration.
ValidateManifestBudget:
    ld a, (queue_manifest_loaded)
    or a
    ret z

    call UI.LoadBatchProgress
    sub b                        ; A=0 iff this is the last file
    ld hl, (session_bytes_lo)
    ld de, (operation_state_batch_base)
    or a
    sbc hl, de
    ex de, hl
    ld hl, (session_bytes_hi)
    ld bc, (operation_state_batch_base + 2)
    sbc hl, bc

    ex de, hl
    ld bc, (total_size_lo)
    add hl, bc
    ex de, hl
    ld bc, (total_size_hi)
    adc hl, bc
    jr c, .invalid

    ld bc, (queue_buf + 8)
    sbc hl, bc
    jr nz, .different
    ex de, hl
    ld bc, (queue_buf + 6)
    sbc hl, bc
    jr nz, .different
    ret                         ; exact sum allowed before trailing 0-byte files (CF=0)

.different:
    jr nc, .invalid
    sub 1                        ; smaller sum requires another file
    ret

.invalid:
    scf
    ret



; =============================================================================
; VALIDACIÓN DE HEADER
; =============================================================================
ValidateUpdatePrefix:
    ld a, (hdr_pos)
    cp PAYLOAD_PREFIX_LEN
    jr z, .check

    push bc
    ld hl, (buf_ptr)
    push hl
    ld hl, (chunk_work)
    push hl

    ld b, PAYLOAD_PREFIX_LEN
    call accumulate_hdr_pos

    pop hl
    ld (chunk_work), hl
    pop hl
    ld (buf_ptr), hl
    pop bc

    ld a, (hdr_pos)
    cp PAYLOAD_PREFIX_LEN
    jr nz, .ok
.check:
    ld a, (hdr_buf)
    cp PAYLOAD_JP_OPCODE
    jr nz, .bad
    ld hl, (hdr_buf + PAYLOAD_ENTRY_OFF)
    ld de, PAYLOAD_CORE_ADDR
    or a
    sbc hl, de
    jr c, .bad
    ld hl, PAYLOAD_ADDR + PAYLOAD_RAM_MAX - 1
    ld de, (hdr_buf + PAYLOAD_ENTRY_OFF)
    or a
    sbc hl, de
    jr c, .bad
    ld hl, (hdr_buf + PAYLOAD_SIG_OFF)
    ld de, 'B' | ('R' << 8)
    or a
    sbc hl, de
    jr nz, .bad
    ld hl, (hdr_buf + PAYLOAD_SIG_OFF + 2)
    IFDEF NEXT_UART
    ld de, 'N' | ('2' << 8)
    ELSE
    ld de, 'X' | ('2' << 8)
    ENDIF
    or a
    sbc hl, de
    jr nz, .bad
    ld hl, (hdr_buf + PAYLOAD_LEN_OFF)
    ld de, (total_size_lo)
    or a
    sbc hl, de
    jr nz, .bad
.ok:
    or a
    ret
.bad:
    scf
    ret

validateHeader:
    ld hl, (hdr_buf)
    ld de, 'L' | ('A' << 8)
    or a : sbc hl, de : jr nz, .badHdr
    ld hl, (hdr_buf+2)
    ld de, 'I' | ('N' << 8)
    or a : sbc hl, de : jr nz, .badHdr
    ld hl, (hdr_buf+4) : ld (xfer_rem_lo), hl
    ld hl, (hdr_buf+6)
    IFNDEF NEXT_UART
    ld a, h
    and #80
    ld (compressed_mode), a
    jr z, .plain_header
    ld a, (queue_manifest_loaded)
    or a
    jr nz, .compressed_file
    ld a, (operation_state_active)
    or a
    jp nz, recv_no_ui.inter_manifest_local_drop
    jp Wifi_ProtoAbort          ; compression is only legal inside a manifest
.compressed_file:
    res 7, h
.plain_header:
    ENDIF
    ld (xfer_rem_hi), hl
    ld hl, (hdr_buf+8) : ld (expected_crc), hl
    ld hl, #FFFF : ld (crc_cur), hl
    inc hl : ld (done_lo), hl : ld (done_hi), hl
    call PayloadRemaining
    ld a, 0
    jr nz, .notProbe
    ld a, (queue_manifest_loaded)
    or a
    ld a, 0
    jr nz, .notProbe            ; inside a loaded manifest, size==0 is a 0-byte file
    inc a
.notProbe:
    ld (probe_mode), a
    ret

.badHdr:
    scf : ret

; Set hdr_phase=5, hdr_pos=0 and CF=1 if the active file carries trailing CRC (T*/X*).
; Preserves BC.
EnterTrailingCrcIfNeeded:
    ld a, (manifest_mode)
    or a
    ret nz                      ; CF=0 (manifests never carry trailing CRC)
    ld a, (fn_buf)
    cp 'T'
    jr z, .yes
    IFDEF NEXT_UART
    cp 'X'
    jr z, .yes
    ENDIF
    or a                        ; CF=0
    ret
.yes:
    xor a
    ld (hdr_pos), a
    ld a, 5
    ld (hdr_phase), a
    scf
    ret

    IFDEF NEXT_UART
; Undo FX/XN/XB/XC wire mask in place using crc16_table low bytes (#E000..#E0FF)
; after CRC verification and before SD write. Preserves HL and BC.
UnmaskPayloadIfX:
    ld a, (fn_buf)
    cp 'X'
    ret nz
    push hl
    push bc
    ld a, (mask_phase)
    ld e, a
    ld d, high crc16_table
.loop:
    ld a, (de)
    xor (hl)
    ld (hl), a
    inc hl
    inc e
    dec bc
    ld a, b
    or c
    jr nz, .loop
    ld a, e
    ld (mask_phase), a
    pop bc
    pop hl
    ret
    ENDIF

    IFDEF NEXT_DUAL_RECV
; Z=1 iff active b16 (FC) file payload (never manifest/cancel/update).
IsBank16Payload:
    ld a, (hdr_phase)
    cp 4
    ret nz
    ld a, (manifest_mode)
    or a
    ret nz
    ld a, (fn_buf + 1)
    cp 'C'
    ret

; HL = bank_room (1..8192). Clamp HL to xfer_rem - block_part when xfer_rem_hi == 0.
ClampToFileRemaining:
    ld de, (xfer_rem_hi)
    ld a, d
    or e
    ret nz
    push hl
    ld hl, (xfer_rem_lo)
    ld de, (block_part)
    or a
    sbc hl, de
    jr c, .keep
    ld a, h
    or l
    jr z, .keep
    pop de                      ; DE = bank_room
    push hl
    or a
    sbc hl, de
    pop hl
    ret c                       ; remaining < bank_room
    ex de, hl
    ret
.keep:
    pop hl
    ret

; Flush BC bytes (1..16384) from rx_bank_pages[0..1] to SD in <= MAX_CHUNK
; (2 KiB) slices via buffer. Always restores MMU2 = L2_DRV_MMU2 before any SD
; write or return, and preserves BC (total flushed bytes) for UpdateCountersBC.
WriteBankedPayload:
    push bc
    ld hl, #4000
    ld a, (rx_bank_pages)
    ld (.cur_page), a
.slice:
    ld a, b
    or c
    jr z, .done
    push bc
    ld a, b
    cp high MAX_CHUNK
    jr c, .have_len
    ld bc, MAX_CHUNK
.have_len:
    push bc
.cur_page = $ + 1
    ld a, 0
    nextreg #52, a
    ld de, buffer
    ldir
    nextreg #52, L2_DRV_MMU2
    pop bc
    push hl
    push bc
    ld hl, buffer
    ld a, (xfer_poll_divider)
    or a
    call z, CrcUpdateBuf
    call UnmaskPayloadIfX
    call EsxDOS.writeChunkPtr
    pop de
    pop hl
    pop bc
    jr c, .fail
    push hl
    ld h, b
    ld l, c
    or a
    sbc hl, de
    ld b, h
    ld c, l
    pop hl
    ld a, h
    cp #60
    jr nz, .slice
    ld h, #40
    ld a, (rx_bank_pages + 1)
    ld (.cur_page), a
    jr .slice
.done:
    pop bc
    ret
.fail:
    pop bc
    ret

; Allocate two 8 KiB NextZXOS pages for b16 (FC) active receive.
; On success patches probe_b16_suffix to ",b16". On failure frees any partial
; page and keeps b16 unadvertised (falling back to b2/FB).
RxBankAlloc:
    ld a, (rx_bank_pages)
    or a
    ret nz
    call .alloc_one
    ret nc
    ld (rx_bank_pages), a
    call .alloc_one
    jp nc, RxBankFree
    ld (rx_bank_pages + 1), a
    ld hl, ',' | ('b' << 8)
    ld (probe_b16_suffix), hl
    ld hl, '1' | ('6' << 8)
    ld (probe_b16_suffix + 2), hl
    ret
.alloc_one:
    exx
    ld hl, #0001
    exx
    call @L2.Bank
    ld a, e
    ret
    ENDIF                       ; NEXT_DUAL_RECV
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE
    IFDEF NEXT_DUAL_RECV

; Free both b16 pages if allocated. Idempotent and safe when unallocated.
RxBankFree:
    ld hl, rx_bank_pages
    call .free_one
    ld hl, rx_bank_pages + 1
.free_one:
    ld a, (hl)
    or a
    ret z
    ld (hl), 0
    exx
    ld e, a
    ld hl, #0003
    exx
    jp @L2.Bank
    ENDIF                       ; NEXT_DUAL_RECV
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV
    IFDEF NEXT_DUAL_RECV

; q3f1k acknowledges each complete non-final block after its consumer has
; finished, so the sender cannot outrun SD/UI or manifest processing.
MaybeLegacyFlowAck:
    call PayloadRemaining
    ret z
    ld hl, (done_lo)
    ld a, l
    or a
    ret nz
    ld a, (fn_buf + 1)
    cp 'C'
    ld a, h
    jr nz, .small_ack
    and #3F                     ; 16 KiB boundary (#4000)
    ret nz
    jr SendLegacyFlowCredit
.small_ack:
    and ((LEGACY_FLOW_1K_BLOCK_BYTES >> 8) - 1)
    ret nz
    ; q3f1k is receiver-driven: the client cannot send the next block until
    ; this credit arrives, so draining residual ESP chatter is safe here.

; q3f1k initial/continuation credit. Modern q3 remains passive and sends none.
SendLegacyFlowCredit:
    ld a, (legacy_flow_mode)
    or a
    ret z
    call flushUartQuick
    jp sendAck
    ENDIF

    IFNDEF NEXT_UART
; CRC has covered just this fragment. Keep BC at that size for the counters.
; Drain the entire pending prefix on a full buffer or the last file byte.
; Decoded segments and update validation keep their existing write boundaries.
WritePayload:
    ld a, (update_mode)
    or a
    jp nz, EsxDOS.writeChunkPtr
    ld a, (compressed_end + 1)
    or a
    jp nz, EsxDOS.writeChunkPtr
    ld de, (xfer_rem_hi)
    ld a, d : or e
    jr nz, .more
    ld de, (xfer_rem_lo)
    ld a, d : cp b
    jr nz, .more
    ld a, e : cp c
    jr nz, .more
    ld de, (raw_pending)
    ld a, d : or e
    jp z, EsxDOS.writeChunkPtr
    ex de, hl
    add hl, bc
    jr .flush
.more:
    ld de, (raw_pending)
    ld a, d : or e
    jr nz, .append
    ; Only the first IPD can contain both a header and some file data.
    ld a, h : sub high buffer : or l
    jr z, .append
    push bc
    ld de, buffer
    ldir
    pop bc
    ld de, 0
.append:
    ex de, hl
    add hl, bc
    ld (raw_pending), hl
    ld a, h : cp high MAX_CHUNK
    jr z, .flush
    or a
    ret
.flush:
    push bc
    ld b, h : ld c, l
    ld hl, 0 : ld (raw_pending), hl
    ld hl, buffer
    call EsxDOS.writeChunkPtr
    pop bc
    ret
    ENDIF

UpdateCountersBC:
    ld de, 0
    IFNDEF NEXT_UART
    ld a, (compressed_end + 1)
    or a
    call z, AddWireBytes
    ELSE
    ld hl, (done_lo) : add hl, bc : ld (done_lo), hl
    ld hl, (done_hi) : adc hl, de : ld (done_hi), hl
    ENDIF
    ld hl, (buf_ptr) : add hl, bc : ld (buf_ptr), hl
    ld hl, (xfer_rem_lo) : or a : sbc hl, bc : ld (xfer_rem_lo), hl
    ; DE is still zero from the high-word done update above.
    ld hl, (xfer_rem_hi) : sbc hl, de : ld (xfer_rem_hi), hl
    ret

    IFNDEF NEXT_UART
; done += BC, with DE = 0 for the carry into the high word.
AddWireBytes:
    ld hl, (done_lo) : add hl, bc : ld (done_lo), hl
    ld hl, (done_hi) : adc hl, de : ld (done_hi), hl
    ret
    ENDIF

; Manifest ACK: answer OT/OX for P2P Spectrum senders carrying "P2PT"/"P2PX"
; in the upper 32 bits of op_id (queue_buf+22..25); PC peers always get OK.
sendManifestAck:
    ld hl, queue_buf + 22
    call ClassifySenderTag
    jr z, sendAck
    IFDEF NEXT_UART
    dec a
    jr z, .ot
    ld hl, ox_payload
    jr sendReply4
    ENDIF
.ot:
    ld hl, ot_payload
    jr sendReply4
ot_payload: db "OT", 13, 10, 0
    IFDEF NEXT_UART
ox_payload: db "OX", 13, 10, 0
    ENDIF

sendAck:
    ld hl, ack_payload
    jr sendReply4

; Explicit peer cancellation.  Distinct from ER: the client must stop the
; whole queue instead of treating BREAK as a recoverable per-file failure.
sendCancel:
    ld hl, cancel_payload
    jr sendReply4

; End-to-end reply barrier for autoupdate and user cancellation.  Wait for
; "<active-id>,CLOSED" using one absolute transfer deadline; other ESP chatter
; or socket ids are ignored.
; CF=0 only when the client that received the reply has closed its TCP connection.
; Expiry is reported, never fatal: the caller boots the installed FINAL either
; way. In the normal path the matching close is consumed here.
WaitUpdateClientClose:
    call StartXferTimeout
    ld de, 1024
.scan:
    call .read
    jr nc, .fail
    ld b, a
    ld a, (active_socket_id)
    cp b
    jr nz, .scan
    ld hl, .closed_tail
.match:
    ld a, (hl)
    or a
    ret z
    ld c, a
    push hl
    call .read
    pop hl
    jr nc, .fail
    cp c
    jr nz, .scan
    inc hl
    jr .match
.fail:
    scf
    ret
.read:
    ld a, d : or e : ret z
    dec de
    jp readByteDeadline
.closed_tail: db ",CLOSED", 0

    IFNDEF NEXT_UART
sendAckFile:
    ld a, (fn_buf) : cp 'R' : jr nz, sendAck
    ld hl, ack_payload
    jr sendTimedReply
sendNakFile:
    ld a, (fn_buf) : cp 'R' : jr nz, sendNak
    ld hl, nak_payload
sendTimedReply:
    ; Between frames hdr_buf is free. Keep the four binary bytes out of ASCIIZ.
    ld de, hdr_buf
    ld bc, 4
    ldir
    ld hl, rx_ticks
    ld c, 4
    ldir
    ld hl, hdr_buf
    ld b, 8
    jr sendReplyN
    ENDIF

; Per-file failure but ready for next frame (CRC / recoverable).
sendNak:
    IFDEF NEXT_UART
sendAckFile = sendAck
sendNakFile = sendNak
    ENDIF
    ld hl, nak_payload
    ; fall through

sendReply4:
    IFNDEF NEXT_UART
    ld b, 4
sendReplyN:
    ld a, b : add a, '0' : ld (ack_cipsend_id + 2), a
    ENDIF
    push hl
    ld a, (socket_id) : ld (ack_cipsend_id), a
    ld hl, ack_cipsend
    jr sendReplyCommand

; Probe identity is strict generation 2 with one explicit queue capability.
sendProbeAck:
    ld hl, probe_payload
    push hl
    ld a, (socket_id) : ld (probe_cipsend_id), a
    ld hl, probe_cipsend
    IFNDEF NEXT_UART
    ld b, PROBE_REPLY_LEN
    ENDIF
sendReplyCommand:
    IFNDEF NEXT_UART
    push bc                      ; keep the exact payload count across the prompt
    ENDIF
    call espSendZ
    jr c, .fail
    ; ESP-AT returns OK then '>'. Use the patient wall-clock transfer deadline:
    ; the reply is only four bytes and a false fail makes a committed file
    ; appear UNKNOWN to the client.
    call StartXferTimeout
    ld b, 128
    ld c, 1                     ; track start-of-line for ERROR/FAIL/link checks
.waitPrompt:
    call readByteDeadline
    jr nc, .noPrompt
.dispatch:
    cp '>' : jr z, .sendPayload
    cp 13 : jr z, .sol
    cp 10 : jr z, .sol
    dec c
    jr nz, .mid
    cp 'E' : jr z, .tryErr
    cp 'F' : jr z, .tryFail
    cp 'l' : jr z, .tryLink
.mid:
    ld c, 0
    djnz .waitPrompt
    jr .noPrompt
.sol:
    ld c, 1
    djnz .waitPrompt
    IFDEF NEXT_UART
    jr .fail
    ELSE
.noPrompt:
    ; A live +IPD can hide the BREAK prompt beyond the normal reply budget.
    ; Only CA may drain to the original deadline. If the prompt was lost,
    ; finish the four-byte reservation before any AT recovery command.
    pop bc
    pop hl
    ld de, cancel_payload
    or a
    sbc hl, de
    scf
    ret nz
    ex de, hl
.cancelPrompt:
    call readByteDeadline
    jr nc, espSendReply
    cp '>'
    jr nz, .cancelPrompt
    jr espSendReply
    ENDIF
.tryErr:
    ld hl, checkAtReply.errTail
    jr .trySeq
.tryFail:
    ld hl, checkAtReply.failTail
    jr .trySeq
.tryLink:
    ld hl, .linkTail
.trySeq:
    call matchSeqDeadline
    jr z, .fail
    ld c, a
    call XferTimeoutPending
    jr nc, .fail
    ld a, c
    ld c, 0
    jr .dispatch
.fail:
    IFDEF NEXT_UART
.noPrompt:
    ELSE
    pop bc
    ENDIF
    pop hl
    scf
    ret
.sendPayload:
    IFDEF NEXT_UART
    pop hl
    jp espSendZ                  ; no firmware-specific post-send receipt
    ELSE
    pop bc
    pop hl
    jr espSendReply
    ENDIF
.linkTail: db "ink is", 0

    IFNDEF NEXT_UART
; The ESP may deliver RX while the last reply byte is waiting for TX.
; Reuse the one-byte cache. With C=0 the UART holds the next byte via CTS.
espSendReply:
    push de
    ld de, @Uart._rx_byte
    ld c, 1
    ld a, 64                     ; up to 64 x 16 polls per byte if IM2 stops
.retry:
    push af
    push bc                      ; remember B to detect forward progress
    call @Uart.duplexSend
    jr nc, .accepted
    ld a, (@Uart.uart_tx_failed)
    or a
    jr nz, .failed
    call XferTimeoutPending      ; same absolute deadline as the prompt
    jr nc, .failed
    pop af                       ; A = previous B, leave both new cursors intact
    cp b
    jr z, .sameByte
    pop af
    ld a, 63                     ; first busy window of a different byte
    jr .retry
.sameByte:
    pop af
    dec a
    jr nz, .retry
    scf
    jr .restore_cache
.failed:
    pop af
    pop af
    scf
    jr .restore_cache
.accepted:
    pop af
    pop af
    or a
.restore_cache:
    ld a, c
    dec a                        ; preserve carry on both exits
    jr z, .empty
    ld a, 1
.empty:
    ld (@Uart._is_recv), a
    pop de
    ret
    ENDIF
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

ack_cipsend: db "AT+CIPSEND="
    IFNDEF NEXT_UART
ack_cipsend_id: db '0', ",4", 13, 10, 0, 0
    ELSE
ack_cipsend_id: db '0', ",4", 13, 10, 0
    ENDIF
ack_payload: db "OK", 13, 10, 0
nak_payload: db "ER", 13, 10, 0
cancel_payload: db "CA", 13, 10, 0

probe_cipsend: db "AT+CIPSEND="
probe_cipsend_id:
    db '0', ",", '0' + PROBE_REPLY_LEN / 10, '0' + PROBE_REPLY_LEN % 10, 13, 10, 0
probe_payload:
    db "OK", 13, 10, "BRIDGEZX/2 "
    IFDEF NEXT_UART
        db "next "
    ELSE
        db "classic "
    ENDIF
probe_version_text:
    include "probe_version.inc"
    db " q3"
    IFDEF NEXT_DUAL_RECV
probe_flow_suffix: db ',', ',', ','
    db ",b2"
probe_b16_suffix: db ',', ',', ',', ','
    ENDIF
    db ",u32"
    db ",pair"
probe_receipt: db "inactive"
    ASSERT $ - probe_receipt = PAIR_TICKET_LEN
    IFNDEF NEXT_UART
    db ",z1,z2,rx1,"
probe_lfn: db "sfn"                 ; startup selects "lfn" on esxDOS 0.9.0+
    ENDIF
    db 13, 10
probe_payload_end:
PROBE_REPLY_LEN = probe_payload_end - probe_payload
    ASSERT PROBE_REPLY_LEN <= 64, "Probe metadata reply exceeds the client receive bound"
    db 0
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

; =============================================================================
; GET IP (CIFSR)
; =============================================================================
msg_at_cifsr: db "+CIFSR", 0
getMyIp:
    xor a
    ld (ipAddr), a             ; invalidate stale address before every query
    ld hl, msg_at_cifsr : call espSendAtCmdZ
    jr c, .err
    ld b, 255                   ; scan the complete bounded CIFSR response
.scan:
    call Wifi.readByteAtTimeout
    jr nc, .timeout_err
    cp '+' : jr nz, .next
    ld hl, .seq_staip          ; '+' already consumed; match the exact tail
    push bc                    ; matchSeqDeadline uses C for matching
    call matchSeq
    pop bc
    jr z, .infoStart
.next:
    djnz .scan
    jr .timeout_err             ; no exact STAIP line within the bound
.infoStart:
    ld hl, ipAddr
    ld b, 16                    ; 15 chars plus the closing quote
.copyIpLoop:
    call Wifi.readByteAtTimeout   ; preserves BC and HL on both targets
    jr nc, .timeout_err
    cp '"' : jr z, .finish
    ld (hl), a
    inc hl
    djnz .copyIpLoop
    jr .err                     ; malformed/overlong CIFSR response
.finish:
    xor a : ld (hl), a
    call checkOkErr
    jr c, .err
    ; Reject empty IP and "0.x.x.x" (no valid ESP IP starts with "0.")
    ld a, (ipAddr) : and a : jr z, .err
    cp '0' : jr nz, .valid
    ld a, (ipAddr+1) : cp '.' : jr z, .err
.valid:
    or a
    ret
.timeout_err:
.err:
    xor a
    ld (ipAddr), a
    scf
    ret
.seq_staip: db "CIFSR:STAIP,\"", 0
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

; =============================================================================
; HELPERS AT/UART
; =============================================================================
espSendZ:
    ; Send ASCIIZ in HL. On Classic Uart.write may CF=1 on TX timeout — retry
    ; briefly; on Next Uart.write latches uart_tx_failed / uart_rx_errors.
    ld a, (hl)
    and a
    ret z
    IFNDEF NEXT_UART
    ld b, 4
.es_try:
    ld a, (hl)
    call @Uart.write            ; Classic preserves BC and HL
    jr nc, .es_ok
    djnz .es_try
    scf                         ; give up this string (caller usually ignores)
    ret
    ELSE
    push hl
    call @Uart.write
    pop hl
    ret c
    ENDIF
.es_ok:
    inc hl
    jr espSendZ

; espSendAtCmdZ - Send "AT" + null-terminated string + CRLF
espSendAtCmdZ:
    push hl
    ld hl, at_prefix
    call espSendZ
    pop hl
    ret c
    ; fall through
; espSendCmdZ - Send null-terminated string + CRLF
espSendCmdZ:
    call espSendZ
    ret c
    ld hl, .crlf
    jr espSendZ
.crlf = ack_payload + 2
at_prefix: db "AT", 0

; Command acceptance and post-payload delivery are different AT responses.
checkSendOkErr:
    call StartXferTimeout
    ld a, #FF                   ; patient deadline via readByteDeadline
    jr checkAtReply.start
checkOkErr:
    xor a                       ; fail-fast AT timeout via readByteAtTimeout
; BC and HL are scratch. On timeout .readByte unwinds directly to the caller.
checkAtReply:
.start:
    ld (.mode + 1), a
    or a
    ld a, 'S'
    jr nz, .char
    ld a, 'O'
.char:
    ld (.successChar + 1), a
    ld c, AT_OK_TRIES + 1
.loop:
    call .readByte

.successChar:
    cp 'O' : jr z, .okStart
    cp 'E' : jr z, .errStart
    cp 'F' : jr z, .failStart
    cp 13 : jr z, .loop
    cp 10 : jr z, .loop
.skipLine:
    call .readByte
.mismatch:
    cp 10 : jr nz, .skipLine
    jr .loop

.okStart:
    cp 'S' : jr nz, .okTail
    ld hl, .sendPrefix
    ld b, 4
.prefix:
    call .readByte
    cp (hl)
    jr nz, .mismatch
    inc hl
    djnz .prefix
    call .readByte : cp 'F' : jr z, .failStart
    cp 'O' : jr nz, .mismatch
.okTail:
    call .readByte : cp 'K' : jr nz, .mismatch
    ld b, 0
    jr .lineEnd

.errStart:
    ld hl, checkAtReply.errTail
    ld b, 4
    jr .matchTail
.failStart:
    ld hl, checkAtReply.failTail
    ld b, 3
.matchTail:
    call .readByte
    cp (hl)
    jr nz, .mismatch
    inc hl
    djnz .matchTail
    ld b, 1                        ; explicit complete ERROR/FAIL, not timeout
.lineEnd:
    call .readByte
    cp 13
    jr nz, .lineLF
    call .readByte
.lineLF:
    cp 10
    jr nz, .mismatch               ; repeats CP 10 there, then skips the line
    ld a, b
    or a
    ret z                          ; success only at the end of an exact OK line
    scf
    ret

; Returns only with a byte (CF=1). The tries or the AT deadline running out
; leaves checkAtReply itself: its body never pushes, so one POP drops the
; return address into it and RET reaches checkAtReply's caller.
.readByte:
    dec c
    jr z, .readFailed
.mode:
    ld a, 0
    or a
    jr nz, .deadline
    call readByteAtTimeout
    ret c
    jr .readFailed
.deadline:
    call readByteDeadline
    ret c
.readFailed:
    pop af
.timeout_err:
    xor a                           ; distinguish timeout from a complete ERROR/FAIL
    scf
    ret

.sendPrefix: db "END "
.errTail: db "RROR", 0
.failTail: db "AIL", 0
; =============================================================================
; UART drain until silence — NetManZX flushInput pattern
; =============================================================================
; Drain UART until sustained silence (NetManZX Wifi.flushInput pattern).
; Hard byte cap + busy silence polls — never infinite; survives post-IPD flood.
; =============================================================================
Wifi_FlushSilence:
    ei
    IFDEF NEXT_UART
    IFDEF NEXT_PASSIVE_RECV
    xor a
    ld (passive_ok_owed), a
    ld d, a
    ld e, a                     ; 65536 samples: drain 115200 chatter before resetting errors
    ELSE
    ld de, 0
    ENDIF
    call @Uart.flushBudget
    ret nc
    call @Uart.clearRxErrors
    scf
    ret
    ELSE
    ld bc, 2048            ; hard byte cap (bail if continuous garbage)
.restartQuiet:
    ld de, 10000           ; silence poll budget (tight loop, no HALTs)
.flushLoop:
    push bc
    call @Uart.uartRead    ; Classic preserves DE
    pop bc
    jr nc, .flushQuiet
    dec bc
    ld a, b : or c
    jr nz, .restartQuiet
    ret                    ; cap exhausted
.flushQuiet:
    dec de
    ld a, d : or e
    jr nz, .flushLoop
    ret
    ENDIF

; =============================================================================
; Recover AT command mode without assuming the ESP's current session state.
; Probe first; only use the transparent-mode escape after proper guard times.
; =============================================================================
Wifi_EnsureCommandMode:
    call Wifi_FlushSilence
    call .try_at
    ret nc

    ; ESP-AT requires silence on both sides of the raw +++ sequence.
    ld b, 50                     ; ~1 s pre-guard
.pre_guard:
    halt
    djnz .pre_guard
    ld hl, .escape
    call espSendZ                ; exactly +++, no CR/LF
    ld b, 75                     ; ~1.5 s post-guard (NetManZX)
.post_guard:
    halt
    djnz .post_guard
    call Wifi_FlushSilence

.try_at:
    ld c, 3
.retry_at:
    push bc
    ld hl, msg_at_cmd
    call espSendAtCmdZ
    call nc, checkOkErr
    pop bc
    ret nc
    ld b, WAIT_AT_RETRY
.retry_wait:
    halt
    djnz .retry_wait
    dec c
    jr nz, .retry_at
    scf
    ret

.escape: db "+++", 0
    ENDIF                       ; BUILD_SEC_CORE
    IFDEF BUILD_SEC_RCV

    IFDEF NEXT_UART
; Next cold start. A machine soft reset does not reset the ESP, so another
; TAP can leave CIPMODE/CIPMUX/CIPSERVER answering AT while :6144 is closed.
Wifi_ResetInheritedEsp:
    call Wifi_HardReset115200
    ret c
    call Wifi_WaitForIp
    ret c
    jp Wifi_RearmServer

; After a reset, wait only for the state BridgeZX actually needs: a valid IP.
Wifi_WaitForIp:
    ld e, 12
.retry:
    push de
    call getMyIp
    pop de
    ret nc
    dec e
    jr z, .timeout
    ld b, 25
.pause:
    halt
    djnz .pause
    jr .retry
.timeout:
    scf
    ret

; =============================================================================
; Next startup entry. BridgeZX only works from a known 115200 state, so a single
; short AT probe decides the boot: an answer continues into the normal rearm,
; silence resets the ESP at once. No escape sequence, no guard times and no
; other baud is tried -- an inherited session BridgeZX cannot use is worthless,
; and discovering it only delays the reset that has to happen anyway.
; =============================================================================
Wifi_StartupListen:
    ei
    call VerifyAt115200
    jr c, Wifi_ResetInheritedEsp
    call Wifi_RearmServerVerified
    jr c, Wifi_ResetInheritedEsp
    call getMyIp
    ret nc
    jr Wifi_ResetInheritedEsp
    ENDIF

; =============================================================================
; Restore TCP listen after cancel / fail — NetManZX-hardened sequence.
; 1) recover command mode, including a correctly guarded +++ fallback
; 2) soft: CIPMODE=0 + ATE0/CIPDINFO/CIPMUX + close + CIPSERVER on port
; 3) Next: physical ESP reset if command mode is still unreachable
; 4) hard: AT+RST, match full "ready", GOT IP, full reconfig (retries)
; =============================================================================
Wifi_RestoreListen:
    IFDEF NEXT_UART
    ; UART corruption or latched TX failure invalidates recovery probes.
    ld a, (@Uart._rx_errors)
    ld hl, @Uart.uart_tx_failed
    or (hl)
    jp nz, Wifi_ResetInheritedEsp
    ELSE
    ld a, 1
    ld (@Uart.initialized), a
    ENDIF
    ei
    call Wifi_EnsureCommandMode
    jr nc, .soft_path
    IFDEF NEXT_UART
    ; A live accelerated session has already been probed at its native baud. Avoid
    ; repeating the escape/probe before GPIO; only local 115200 gets a second
    ; inherited-session probe.
    ld a, (fast_baud_active)
    or a
    jr nz, .gpio_reset
    call @Uart.setBaud2000000
    ld a, 2
    ld (fast_baud_active), a
    call Wifi_EnsureCommandMode
    jr nc, .soft_path
.gpio_reset:
    ; A Next reset leaves the ESP running. Reset it independently when the
    ; software escape/probe sequence cannot recover its inherited state.
    jp Wifi_ResetInheritedEsp
    ENDIF
    jr .reset_path

.soft_path:
    IFDEF NEXT_UART
    call Wifi_RearmServerVerified
    ELSE
    call Wifi_RearmServer
    ENDIF
    jr nc, .refresh_ip
.reset_path:
    call Wifi_ResetESP
    ret c
.refresh_ip:
    jp getMyIp

; Close links and stop the server before restoring mux/passive mode.
Wifi_RearmServer:
    call closeAllConnections
    ; Other applications can leave CIPMODE=1. Mux/server changes are rejected
    ; or silently ignored until transparent mode is cleared.
    ld hl, msg_cipmode0
    call espSendAtCmdZ
    call checkOkErr ; ERROR if already 0 is fine
    ld hl, msg_at_server_off
    call espSendAtCmdZ
    call checkOkErr ; ERROR if already off is fine; still bounce on
    call Wifi_FlushSilence
    IFDEF NEXT_UART
    ret c
    ENDIF
    ; ESP-AT can reject CIPMUX/CIPRECVMODE while a server is active.
    ld hl, cmd_list_basic
    call SendCmdListCheck
    ret c
    IFNDEF NEXT_UART
    ; DIRECT can leave passive notices without payload bytes. Classic needs active +IPD.
    ld hl, msg_at_ciprecvmode0
    call espSendAtCmdZ
    ret c
    call checkOkErr
    jr nc, .active_receive_ready
    ; Active-only firmware can reject the command explicitly.
    or a
    scf
    ret z                           ; silence still requires recovery
.active_receive_ready:
    ENDIF
    IFDEF NEXT_DUAL_RECV
    ld a, (legacy_flow_mode)
    or a
    jr nz, .receive_mode_ready
    IFDEF NEXT_FORCE_LEGACY_FLOW
    ld a, 1
    jr .legacy_receive_mode
    ENDIF
    ld hl, msg_at_ciprecvmode1
    call espSendAtCmdZ
    ret c
    call checkOkErr
    jr nc, .receive_mode_ready
    or a
    scf
    ret z                           ; timeout/dead ESP remains a hard failure
.legacy_receive_mode:
    ld (legacy_flow_mode), a
    ld hl, 'f' | ('1' << 8)
    ld (probe_flow_suffix), hl
    ld a, 'k'
    ld (probe_flow_suffix + 2), a
    call RxBankAlloc
.receive_mode_ready:
    ENDIF
    ld hl, msg_at_server_on
    call espSendAtCmdZ
    call nc, checkOkErr
    ret c
    call Wifi_FlushSilence
    or a
    ret

    IFDEF NEXT_UART
; Untrusted soft recovery must prove that CIPSERVER bound the requested port.
Wifi_RearmServerVerified:
    call Wifi_RearmServer
    ret c

; Query the listener after a soft rearm.  The raw rearm remains the trusted
; post-reset path because ESP-AT can report OK without changing an inherited
; listener port.
Wifi_VerifyServer:
    ld hl, msg_at_cipserver_query
    call espSendAtCmdZ
    ret c
    ; Listener binding can outlive the short per-byte AT parser budget.
    call StartXferTimeout
    ld b, 255
.scan:
    call readByteDeadline
    jr nc, .fail
    cp '+'
    jr z, .status
    cp 'E'
    jr z, .maybe_error
    cp 'F'
    jr z, .maybe_fail
    cp 13
    jr z, .next
    jr .mismatch
.status:
    ld hl, msg_cipserver_status
    inc hl                    ; '+' was consumed by the bounded scan
    call matchSeqDeadline
    jr z, .prefix_found
    jr .mismatch
.skipLine:
    call readByteDeadline
    jr nc, .fail
.mismatch:
    cp 10
    jr z, .next
    djnz .skipLine             ; ignore the rest of an unrelated AT line
    jr .fail
.next:
    djnz .scan
    jr .fail

.maybe_error:
    ld hl, checkAtReply.errTail
    call matchSeqDeadline
    jr z, .reply_end
    jr .mismatch
.maybe_fail:
    ld hl, checkAtReply.failTail
    call matchSeqDeadline
    jr nz, .mismatch
.reply_end:
    ; Only standalone, complete ERROR/FAIL means an unsupported query.
    call readByteDeadline
    jr nc, .fail
    cp 13
    jr nz, .reply_lf
    call readByteDeadline
    jr nc, .fail
.reply_lf:
    cp 10
    jr nz, .mismatch
.unsupported_query:
    ; Older ESP-AT implements CIPSERVER=<...> but not CIPSERVER?.  The server
    ; was already stopped and recreated successfully, so keep the soft path.
    call Wifi_FlushSilence
    or a
    ret

.prefix_found:
    ld hl, server_port_text
    call matchSeqDeadline       ; configured port is bounded to 1..5 digits
    jr nz, .fail
.delimiter:
    call readByteDeadline
    jr nc, .fail
    cp 13
    jr z, .check_tail
    cp 10
    jr z, .check_tail
    cp ','
    jr nz, .fail
.check_tail:
    call checkOkErr
    ret nc
.fail:
    scf
    ret
    ENDIF

; =============================================================================
; Full ESP reset. Next always uses its GPIO reset; Classic keeps the legacy
; NetManZX AT+RST retry path.
; =============================================================================
Wifi_ResetESP:
    IFDEF NEXT_UART
    jp Wifi_ResetInheritedEsp
    ELSE
    ld a, 3                ; MAX_RETRIES (NetManZX)
.retry_reset:
    push af
    call Wifi_FlushSilence

    ; AT ping first (ignore CF — still issue RST if dead)
    ld hl, msg_at_cmd
    call espSendAtCmdZ
    call checkOkErr

    ld hl, msg_at_rst
    call espSendAtCmdZ
    ; Wait full "ready" under one real wall-clock deadline. Empty UART polls
    ; and normal gaps between letters must not be mistaken for reset failure.
    ld bc, 4096            ; byte budget
    ld a, RESET_READY_TICKS
    call StartTimeout
.wait_ready:
    call Wifi_ReadBcUntilDeadline
    jr nc, .rst_fail
    cp 'r' : jr nz, .wait_ready
    ld hl, recv_no_ui.seq_ready
.match_ready_tail:
    ld a, (hl)
    or a
    jr z, .ready_found
    call Wifi_ReadBcUntilDeadline
    jr nc, .rst_fail
    cp (hl)
    jr nz, .wait_ready
    inc hl
    jr .match_ready_tail
.ready_found:
    pop af                 ; success — drop retry count
    jr Wifi_AfterEspReset
.rst_fail:
    pop af
    dec a
    jr z, Wifi_ConfigureListen ; last resort: reconfig even without ready
    ld b, 50
.rst_pause:
    halt
    djnz .rst_pause
    jr .retry_reset

; After a physical or AT reset: use CIFSR if already associated, otherwise
; wait for WIFI GOT IP, then bind the listener.
Wifi_AfterEspReset:
    call Wifi_FlushSilence
    call getMyIp
    jr nc, Wifi_ConfigureListen
    ld de, WAIT_GOTIP_MAX
.wait_gotip:
    halt
    push de
    ld b, 40
.gip_loop:
    push bc
    call @Uart.uartRead
    pop bc
    jr nc, .gip_next
    cp 'P'
    jr z, .got_ip
.gip_next:
    djnz .gip_loop
    pop de
    dec de
    ld a, d : or e
    jr nz, .wait_gotip
    jr Wifi_ConfigureListen

.got_ip:
    pop de
    ld b, WAIT_STABILIZE
.stabilize:
    halt
    djnz .stabilize

Wifi_ConfigureListen:
    ld a, 3
.configure_retry:
    push af
    call Wifi_FlushSilence
    call Wifi_RearmServer
    jr c, .configure_failed
    pop af
    or a
    ret

.configure_failed:
    pop af
    dec a
    jr z, .configure_give_up
    ld b, WAIT_AT_RETRY
.configure_pause:
    halt
    djnz .configure_pause
    jr .configure_retry
.configure_give_up:
    call Wifi_FlushSilence
    scf
    ret
    ENDIF
    ENDIF                       ; BUILD_SEC_RCV
    IFDEF BUILD_SEC_CORE

    IFDEF NEXT_UART
; Match the complete ESP reset banner under one wall-clock deadline.
; Input A=deadline ticks; BC is an internal 4096-byte budget.
; CF=0 only after the exact "ready" sequence; CF=1 on timeout.
Wifi_WaitReady:
    ld bc, 4096
    call StartTimeout
.wait:
    call .read
    jr nc, .timeout
    cp 'r'
    jr nz, .wait
    ld hl, seq_ready_core
.match_tail:
    ld a, (hl)
    or a
    jr z, .ready
    call .read
    jr nc, .timeout
    cp (hl)
    jr nz, .wait
    inc hl
    jr .match_tail
.ready:
    or a
    ret
.timeout:
    scf
    ret

; Boot chatter can latch framing/overflow before the usable ready banner.
; Only this reset matcher may recover that latch: return an invalid character
; to discard any partial match, then resume under the same byte/time budgets.
; Transfer and ordinary AT readers retain their sticky-error behavior.
.read:
    ld a, b
    or c
    ret z
.poll:
    call XferTimeoutPending
    ret nc
    push bc
    call @Uart.uartRead
    pop bc
    jr c, .got
    ld a, (@Uart._rx_errors)
    or a
    jr z, .poll
    xor a
    ld (@Uart._rx_errors), a       ; hardware error was already read/cleared
.got:
    dec bc                       ; a fault event also consumes the byte budget
    scf
    ret
    ENDIF

    IFNDEF NEXT_UART
; One UART byte under BC byte budget and the deadline started by the caller.
; CF=1 got (BC--); CF=0 only when the byte budget or real deadline expires.
Wifi_ReadBcUntilDeadline:
    ld a, b
    or c
    ret z
.poll:
    call XferTimeoutPending
    ret nc
    push bc
    call @Uart.uartRead
    pop bc
    jr nc, .poll
    dec bc
    scf
    ret
    ENDIF

    IFDEF NEXT_UART
; Physical reset followed by a fresh 115200 UART startup and bounded ready wait.
; Retry one failed pulse: real hardware has recovered on the following pulse.
; CF=0 only after the exact "ready" sequence; CF=1 after both attempts time out.
Wifi_HardReset115200:
    ld b, GPIO_RESET_TRIES
.reset:
    push bc
    call @Uart.init
    call @Uart.espResetPulse
    xor a
    ld (fast_baud_active), a
    ld a, GPIO_READY_TICKS
    call Wifi_WaitReady
    pop bc
    ret nc
    djnz .reset
    ret

; Verify command mode at local 115200. Both transmit and full AT/OK parsing must
; pass before accepting the baud and clearing the fast-baud marker.
VerifyAt115200:
    call @Uart.setBaud115200
    call Wifi_FlushSilence
    ld hl, msg_at_cmd
    call espSendAtCmdZ
    ret c
    call checkOkErr
    ret c
    xor a
    ld (fast_baud_active), a
    or a
    ret

; Switch both UART endpoints only after the 115200 listener is ready. Returns
; A=1/2 for active SAFE/FAST, or A=0 after recovering an unsupported link.
Enable230400:
    ld a, 1
    jr EnableBaud

Enable2000000:
    ld a, 2

EnableBaud:
    ld (baud_request), a
    call Wifi_FlushSilence
    ld a, (baud_request)
    dec a
    ld hl, msg_at_uart_230400
    jr z, .sendCommand
    ld de, msg_at_uart_2000000 + 10
    call @Uart.formatBaud2000000
    ld hl, msg_at_uart_2000000
.sendCommand:
    call espSendAtCmdZ
    jr c, .recover115200
    call @Uart.waitTxIdle
    call WaitTwoFrames
    ld a, (baud_request)
    dec a
    jr z, .set230400
    call @Uart.setBaud2000000
    jr .verify
.set230400:
    call @Uart.setBaud230400
.verify:
    call Wifi_FlushSilence
    ld hl, msg_at_cmd
    call espSendAtCmdZ
    jr c, .recover115200
    call checkOkErr
    jr c, .recover115200
    ld a, (baud_request)
    ld (fast_baud_active), a
    or a
    ret

.recover115200:
    call Wifi_ResetInheritedEsp
    ret c
    xor a
    ret
    ENDIF

    IFDEF NEXT_UART
; Every outgoing warm update must inherit the accepted 115200 baud.
Normalize115200:
    ld a, (fast_baud_active)
    or a
    ret z
    call Wifi_FlushSilence
    ld hl, msg_at_uart_115200
    call espSendAtCmdZ
    jr c, .hardReset115200
    call @Uart.waitTxIdle
    call WaitTwoFrames
    call VerifyAt115200
    ret nc

.hardReset115200:
    call Wifi_HardReset115200
    ret c
    jp Wifi_EnsureCommandMode

WaitTwoFrames:
    ld b, 2
.waitFrame:
    halt
    djnz .waitFrame
    ret

; Recover fast baud after an unexpected runtime reset back to 115200.
RestoreSessionBaud:
    ld a, (fast_baud_active)
    or a
    ret nz
    ld a, (baud_preference)
    or a
    jr nz, .safe
    call Enable2000000
    ret c
    or a
    ret nz
.safe:
    jp Enable230400
    ENDIF

; =============================================================================
; AT COMMAND STRINGS + TABLES
; =============================================================================
    IFDEF NEXT_UART
seq_ready_core: db "eady", 0
    ENDIF
; AT-prefixed strings: "AT" sent by espSendAtCmdZ helper, only tail stored here
    IFNDEF NEXT_UART
msg_at_rst: db "+RST", 0
    ENDIF
msg_ate0: db "E0", 0
msg_cipmode0: db "+CIPMODE=0", 0
msg_cipmux0: db "+CIPMUX=0", 0
msg_at_ciprecvmode0: db "+CIPRECVMODE=0", 0
msg_at_server_off: db "+CIPSERVER=0", 0
msg_at_cipdinfo: db "+CIPDINFO=0", 0
msg_cipmux: db "+CIPMUX=1", 0
    IFDEF NEXT_PASSIVE_RECV
msg_at_ciprecvmode1: db "+CIPRECVMODE=1", 0
    ENDIF
    IFDEF NEXT_UART
msg_at_uart_230400: db "+UART_CUR=230400,8,1,0,0", 0
msg_at_uart_2000000: db "+UART_CUR=2000000,8,1,0,0", 0
msg_at_uart_115200: db "+UART_CUR=115200,8,1,0,0", 0
msg_at_cipserver_query: db "+CIPSERVER?", 0
msg_cipserver_status: db "+CIPSERVER:1,", 0
    ENDIF
msg_at_server_on: db "+CIPSERVER=1,"
server_port_text: db "6144", 0, 0   ; fifth digit + terminator capacity
server_port_text_end:
SERVER_PORT_DIGITS = server_port_text_end - server_port_text - 2
    ASSERT SERVER_PORT_DIGITS >= 1, "server port must have a digit"
    ASSERT SERVER_PORT_DIGITS <= 5, "server port must be at most 5 digits"
msg_at_cmd = at_prefix + 2
msg_at_close_id: db "AT+CIPCLOSE=0", 0
    IFDEF NEXT_PASSIVE_RECV
msg_at_ciprecvdata: db "AT+CIPRECVDATA="
; Rechained Next receive loop: validate 2 KiB bursts on hardware before promotion.
passive_recv_id: db '0', ",2048", 0
    ENDIF

drainOK:
    ld e, DRAIN_OK_TRIES        ; uartRead preserves DE; the sole caller ignores DE/flags
.loop:
    call @Uart.uartRead
    jr nc, .no
    cp 'K' : ret z
.no:
    dec e
    jr nz, .loop
    ret
    ENDIF                       ; BUILD_SEC_CORE

    IFDEF BUILD_SEC_RCV
seq_closed_tail = WaitUpdateClientClose.closed_tail + 2
; Command list tables
cmd_list_basic:
    IFDEF NEXT_DUAL_RECV
    dw msg_ate0, msg_at_cipdinfo, msg_cipmux, 0
    ELSE
        IFDEF NEXT_PASSIVE_RECV
        dw msg_ate0, msg_at_cipdinfo, msg_cipmux, msg_at_ciprecvmode1, 0
        ELSE
        dw msg_ate0, msg_at_cipdinfo, msg_cipmux, 0
        ENDIF
    ENDIF
; SendCmdListCheck - send AT commands from table, check OK/ERR after each
; Input: HL = pointer to word table (null-terminated)
; Output: C=1 if any command failed
SendCmdListCheck:
.loop:
    ld e, (hl) : inc hl
    ld d, (hl) : inc hl
    ld a, d : or e : ret z       ; end of list, C=0 (success)
    push hl
    ex de, hl
    call espSendAtCmdZ
    call nc, checkOkErr
    pop hl
    jr nc, .loop                  ; OK → next command
    ret                           ; C=1 (error)
    ENDIF                       ; BUILD_SEC_RCV

    IFDEF NEXT_UART
        IFDEF BUILD_SEC_RCV
            DEFINE NET_UPD_HERE
        ENDIF
    ELSE
        IFDEF BUILD_SEC_UPD
            DEFINE NET_UPD_HERE
        ENDIF
    ENDIF
    IFDEF NET_UPD_HERE
; Reload the installed FINAL without invoking another dot-command. If FINAL
; cannot be opened, fall back to BAK before declaring the update unrecoverable.
; The copied blob executes from queue_buf while replacing the payload at #8000.
RestartInstalledPayload:
    IFDEF NEXT_UART
    ; Best effort: the new image starts through its loader and brings the ESP
    ; up from any state, so a failed baud change must not strand the update.
    call Normalize115200
    call @L2.Free
    xor a
    ld (@L2.PAGE_PARK), a
    ENDIF
    IFDEF NEXT_DUAL_RECV
    call RxBankFree
    ENDIF
    IFNDEF NEXT_UART
    ; The reloaded payload keeps returning to this BASIC caller.
    ld hl, CALLER_PARK
    ld (hl), CALLER_MAGIC
    inc hl
    ex de, hl
    ld hl, caller_ctx
    ld bc, CALLER_CTX_SIZE
    ldir
    ENDIF
    ld de, restart_blob_src.args
    ld a, '!'
    ld (de), a
    inc de
    IFDEF NEXT_UART
    ld a, (baud_preference)
    or a
    jr z, .copy_port
    ld hl, .safe
    ld bc, 6
    ldir
.copy_port:
    ENDIF
    ld hl, server_port_text
    ld bc, 6
    ldir
    ld hl, restart_blob_src
    ld de, queue_buf
    ld bc, restart_blob_end - restart_blob_src
    ldir
    ; Cache all glyphs before F_READ can replace the renderer.
    ld de, restart_blob_src.error_glyphs
    call EsxDOS.expandReloadMessage
    jp queue_buf
    IFDEF NEXT_UART
.safe: db "-safe "
    ENDIF

restart_blob_src:
    DISP queue_buf
.entry:
    IFDEF NEXT_UART
    di
    call @Uart.capDisarm
    ld hl, #EDFB                ; EI : RETI keeps IM2 alive without touching #8000..#D563
    ld (IM2_ISR), hl
    ld a, #4D
    ld (IM2_ISR + 2), a
    ENDIF
    ei
    ld hl, @EsxDOS.path_update_final
    call .open
    jr nc, .opened
    ld hl, @EsxDOS.path_update_bak
    call .open
    jp c, .fatal
.opened:
    ld (.handle), a

    ld hl, PAYLOAD_ADDR
    ld (.read_ptr), hl
    ld bc, PAYLOAD_HEADER_LEN
    call .read_exact
    jp c, .fatal

    ld a, (PAYLOAD_ADDR)
    cp PAYLOAD_JP_OPCODE
    jp nz, .fatal
    ld hl, PAYLOAD_ADDR + PAYLOAD_SIG_OFF
    ld de, .signature
    ld b, 4
.sig_loop:
    ld a, (de)
    cp (hl)
    jp nz, .fatal
    inc hl
    inc de
    djnz .sig_loop

    ld a, (PAYLOAD_ADDR + SEC_COUNT_OFF)
    or a
    jp z, .fatal
    cp MAX_SECTIONS + 1
    jp nc, .fatal
    ld (.sec_left), a
    ; table_bytes = sec_count * 12 (max 96), hdr_end = 27 + table_bytes (max 123)
    add a, a
    add a, a
    ld c, a
    add a, a
    add a, c
    ld b, 0
    ld c, a                       ; BC = table_bytes
    add a, PAYLOAD_HEADER_LEN
    ld (.hdr_end), a
    ld e, a
    ld d, 0
    ld hl, (PAYLOAD_ADDR + PAYLOAD_LEN_OFF)
    or a
    sbc hl, de
    jp c, .fatal                  ; total_file_size < hdr_end

    ld hl, PAYLOAD_ADDR + SEC_TABLE_OFF
    ld (.read_ptr), hl
    call .read_exact
    jp c, .fatal

    xor a
    ld (.loaded_mask), a
    ld (.loaded_span_cnt), a
    ld hl, PAYLOAD_ADDR + SEC_TABLE_OFF
    ld (.sec_ptr), hl

.sec_loop:
    ld hl, (.sec_ptr)
    ld a, (hl)
    ld (.sec_id), a
    inc hl
    ld a, (hl)
    ld (.sec_flags), a
    inc hl
    and SEC_FLAG_BOOT + SEC_FLAG_RECV
    jp z, .sec_next

    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (.sec_off), de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (.sec_disk), de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (.sec_addr), de
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    ld (.sec_raw), de
    ld e, (hl) : inc hl : ld d, (hl)
    ld (.sec_crc), de

    ; Validate canonical section ID, non-ZX0 flags, mode allow-mask, and no duplicate ID.
    ld a, (.sec_id)
    cp 6
    jp nc, .fatal
    ld e, a
    ld d, 0
    ld hl, .sec_expected_flags
    add hl, de
    ld a, (.sec_flags)
    and ~SEC_FLAG_ZX0
    cp (hl)
    jp nz, .fatal
    ld a, (.sec_id)
    inc a
    ld b, a
    xor a
    scf
.calc_bit:
    rla
    djnz .calc_bit
    ld (.sec_bit), a
    IFDEF NEXT_UART
    and SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_RCV
    ELSE
    and SEC_BIT_CORE | SEC_BIT_RCV | SEC_BIT_INIT
    ENDIF
    jp z, .fatal
    ld a, (.loaded_mask)
    ld hl, .sec_bit
    and (hl)
    jp nz, .fatal

    ; Validate disk_size vs raw_size (exact for raw, 0 < disk < raw for ZX0)
    ld hl, (.sec_disk)
    ld de, (.sec_raw)
    ld a, (.sec_flags)
    and SEC_FLAG_ZX0
    jr nz, .chk_zx0
    or a
    sbc hl, de
    jp nz, .fatal
    jr .chk_file
.chk_zx0:
    ld a, h
    or l
    jp z, .fatal
    or a
    sbc hl, de
    jp nc, .fatal
.chk_file:
    ; File bounds: file_off >= hdr_end and file_off + disk_size <= total_len
    ld hl, (.sec_off)
    ld a, (.hdr_end)
    ld e, a
    ld d, 0
    or a
    sbc hl, de
    jp c, .fatal
    ld hl, (.sec_off)
    ld de, (.sec_disk)
    add hl, de
    jp c, .fatal
    ex de, hl
    ld hl, (PAYLOAD_ADDR + PAYLOAD_LEN_OFF)
    or a
    sbc hl, de
    jp c, .fatal

    ; RAM bounds: PAYLOAD_CORE_ADDR <= load_addr and end_bound <= PAYLOAD_ADDR + PAYLOAD_RAM_MAX
    ld hl, (.sec_addr)
    ld de, PAYLOAD_CORE_ADDR
    or a
    sbc hl, de
    jp c, .fatal
    ld hl, (.sec_addr)
    ld de, (.sec_raw)
    add hl, de
    jp c, .fatal
    ld (.sec_raw_end), hl
    ld a, (.sec_flags)
    and SEC_FLAG_ZX0
    jr z, .chk_ram_ceil
    ld de, ZX0_INPLACE_DELTA
    add hl, de
    jp c, .fatal
.chk_ram_ceil:
    ld (.sec_span_end), hl
    ex de, hl
    ld hl, PAYLOAD_ADDR + PAYLOAD_RAM_MAX
    or a
    sbc hl, de
    jp c, .fatal
    ex de, hl
    ld de, (.sec_disk)
    or a
    sbc hl, de
    ld (.sec_stage), hl

    ; Reject overlap between [sec_addr, sec_span_end) and prior active [start, raw_end).
    ld a, (.loaded_span_cnt)
    cp 4
    jp nc, .fatal
    or a
    jr z, .span_append
    ld b, a
    ld hl, .loaded_spans
.span_chk:
    push bc
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    push hl
    ld hl, (.sec_span_end)
    or a
    sbc hl, de
    pop hl
    jr c, .span_next_skip
    jr z, .span_next_skip
    ld e, (hl) : inc hl : ld d, (hl) : inc hl
    push hl
    ex de, hl
    ld de, (.sec_addr)
    or a
    sbc hl, de
    pop hl
    jr c, .span_ok
    jr z, .span_ok
    pop bc
    jp .fatal
.span_next_skip:
    inc hl
    inc hl
.span_ok:
    pop bc
    djnz .span_chk
.span_append:
    ld a, (.loaded_span_cnt)
    add a, a
    add a, a
    ld e, a
    ld d, 0
    ld hl, .loaded_spans
    add hl, de
    ld de, (.sec_addr)
    ld (hl), e : inc hl : ld (hl), d : inc hl
    ld de, (.sec_raw_end)
    ld (hl), e : inc hl : ld (hl), d
    ld hl, .loaded_span_cnt
    inc (hl)

    ; CORE must contain entry point (#8001..#8002)
    ld a, (.sec_id)
    cp SEC_CORE
    jr nz, .sec_seek
    ld hl, (PAYLOAD_ADDR + PAYLOAD_ENTRY_OFF)
    ld de, (.sec_addr)
    or a
    sbc hl, de
    jp c, .fatal
    ld de, (.sec_raw)
    or a
    sbc hl, de
    jp nc, .fatal

.sec_seek:
    ld bc, (.sec_disk)
    ld a, b
    or c
    jr z, .sec_crc_check
    ld a, (.handle)
    ld bc, 0
    ld de, (.sec_off)
    ld l, b
    ld ix, 0
    ld iy, #5C3A
    rst #8 : db #9F               ; ESX_FSEEK from start (L + IXL = 0)
    jp c, .fatal
    ld hl, (.sec_stage)
    ld (.read_ptr), hl
    ld bc, (.sec_disk)
    call .read_exact
    jp c, .fatal

.sec_crc_check:
    ld hl, (.sec_stage)
    ld bc, (.sec_disk)
    call .crc16_buf
    ld hl, (.sec_crc)
    or a
    sbc hl, de
    jp nz, .fatal
    ld a, (.sec_flags)
    and SEC_FLAG_ZX0
    jr z, .sec_mark
    ld hl, (.sec_stage)
    ld de, (.sec_addr)
    call .dzx0_v2
    ld hl, (.sec_addr)
    ld bc, (.sec_raw)
    add hl, bc
    or a
    sbc hl, de
    jp nz, .fatal

.sec_mark:
    ld a, (.sec_bit)
    ld hl, .loaded_mask
    or (hl)
    ld (hl), a

.sec_next:
    ld hl, (.sec_ptr)
    ld de, SEC_ENTRY_SIZE
    add hl, de
    ld (.sec_ptr), hl
    ld hl, .sec_left
    dec (hl)
    jp nz, .sec_loop

    ld a, (.loaded_mask)
    IFDEF NEXT_UART
    and SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_RCV
    cp SEC_BIT_CORE | SEC_BIT_UART_HI | SEC_BIT_RCV
    ELSE
    and SEC_BIT_CORE | SEC_BIT_RCV | SEC_BIT_INIT
    cp SEC_BIT_CORE | SEC_BIT_RCV | SEC_BIT_INIT
    ENDIF
    jp nz, .fatal

.loaded:
    ld a, (.handle)
    ld iy, #5C3A
    rst #8 : db #9B               ; ESX_FCLOSE; new boot sweeps stale handles
    ld hl, .args
    jp PAYLOAD_ADDR

; Never return into the old payload: even its error renderer may be replaced.
; Only this relocated code, cached glyphs, firmware close and VRAM remain safe.
.fatal:
    ld a, (.handle)
    cp 255
    jr z, .show_error
    ld iy, #5C3A
    rst #8 : db #9B
.show_error:
    di
    ld hl, #50C0
    ld c, 8
.clear_scan:
    ld b, 64
    xor a
.clear_byte:
    ld (hl), a
    inc l
    djnz .clear_byte
    inc h
    ld l, #C0
    dec c
    jr nz, .clear_scan
    ld hl, #5AC0
    ld b, 64
    ld a, UI.ATTR_STATUS_FAIL
.paint_attr:
    ld (hl), a
    inc hl
    djnz .paint_attr
    ld hl, .error_glyphs
    ld e, #C0 + (32 - EsxDOS.msg_upd_ren_length) / 2
    ld c, EsxDOS.msg_upd_ren_length
.draw_char:
    call .draw_half
    set 5, e
    call .draw_half
    res 5, e
    inc e
    dec c
    jr nz, .draw_char
    IFDEF NEXT_UART
    ; No image can be started. Leave the message up for about three seconds
    ; at 28 MHz, then soft reset: the loader falls back to BAK when relaunched.
    ld bc, 0
    ld e, 50
.stop:
    dec bc
    ld a, b
    or c
    jr nz, .stop
    dec e
    jr nz, .stop
    nextreg #02, #01
    ELSE
.stop:
    halt                         ; dot mode keeps the esxDOS ROM at #0000: no reset from here
    jr .stop
    ENDIF
.draw_half:
    ld d, #50
    ld b, 4
.draw_scan:
    ld a, (hl)
    inc hl
    ld (de), a
    inc d
    ld (de), a
    inc d
    djnz .draw_scan
    ret

.read_exact:
    ld a, b
    or c
    ret z
    push bc
    ld hl, (.read_ptr)
    push hl : pop ix
    ld a, (.handle)
    ld iy, #5C3A
    rst #8 : db #9D               ; ESX_FREAD
    jr c, .read_err
    ld d, b
    ld e, c
    ld a, d
    or e
    jr z, .read_err
    pop hl
    sbc hl, de                     ; CF=0 from OR E
    ret c
    push hl
    ld hl, (.read_ptr)
    add hl, de
    ld (.read_ptr), hl
    pop hl
    push hl : pop bc
    jr .read_exact
.read_err:
    pop bc
    scf
    ret

.open:
    push hl : pop ix
    ld b, #01                      ; FA_READ
    ld a, @EsxDOS.BIN_PATH_DRIVE
    ld iy, #5C3A
    rst #8 : db #9A               ; ESX_FOPEN
    ret

.crc16_buf:
    include "crc16_fast.inc"
.dzx0_v2:
    include "dzx0_v2.inc"

.signature:
    IFDEF NEXT_UART
    db "BRN2"
    ELSE
    db "BRX2"
    ENDIF
.handle: db 255
.read_ptr: dw 0
.sec_ptr: dw 0
.sec_left: db 0
.sec_id: db 0
.sec_flags: db 0
.hdr_end: db 0
.loaded_mask: db 0
.sec_bit: db 0
.loaded_span_cnt: db 0
.loaded_spans: ds 16
.sec_raw_end: dw 0
.sec_span_end: dw 0
.sec_expected_flags:
    db SEC_FLAG_BOOT, SEC_FLAG_RECV, SEC_FLAG_SEND, SEC_FLAG_RECV, SEC_FLAG_ONDEMAND, SEC_FLAG_BOOT
.sec_off: dw 0
.sec_disk: dw 0
.sec_addr: dw 0
.sec_raw: dw 0
.sec_crc: dw 0
.sec_stage: dw 0
.args:                           ; "!-safe 65535" + NUL, outside the copied blob
.error_glyphs = .args + 13
    ENT
restart_blob_end:
    ASSERT restart_blob_end - restart_blob_src <= QUEUE_BUF_SIZE, "Reload blob exceeds queue buffer!"
    ASSERT EsxDOS.msg_upd_ren_length > 0 && EsxDOS.msg_upd_ren_length <= 32
    ASSERT restart_blob_src.error_glyphs + EsxDOS.msg_upd_ren_length * 8 <= queue_buf + QUEUE_BUF_SIZE, "Reload code, arguments and glyphs exceed queue buffer!"
    IFNDEF NEXT_UART
    ASSERT restart_blob_src.error_glyphs + EsxDOS.msg_upd_ren_length * 8 <= CALLER_PARK, "Reload glyphs overlap the parked caller!"
    ASSERT CALLER_PARK + 1 + CALLER_CTX_SIZE <= queue_buf + QUEUE_BUF_SIZE, "Parked caller exceeds queue buffer!"
    ENDIF
    ENDIF                       ; NET_UPD_HERE
    IFDEF NET_UPD_HERE
        UNDEFINE NET_UPD_HERE
    ENDIF

    IFDEF BUILD_SEC_CORE
; =============================================================================
; MENSAJES DE ERROR DE PROTOCOLO / DISCO
; =============================================================================
msg_status_del_upd: db "Deleting update", 0
msg_autoupdate_name: db "BRZX", 0
msg_manifest_name: db "BRXQUEUE", 0
msg_cancel_name: db "BRXCANCEL", 0
msg_cancel_magic = msg_cancel_name
msg_status_manifest: db "Receiving file list...", 0
msg_status_preparing_transfer: db "Preparing files...", 0
msg_status_wait_next: db "Preparing next batch of files...", 0
msg_status_cancel: db "Cancelled", 0
msg_err_full: db "SD full", 0
msg_err_disk_query: db "SD check err", 0
msg_status_updating: db "UPDATING SERVER...", 0
msg_err_update: db "Bad BRZX image", 0
msg_err_update_size: db "BRZX too large", 0
msg_protected_error: db "Protected dir", 0

; =============================================================================
; VARIABLES Y BUFFERS
; =============================================================================

; --- Variables cleared to 0 on each recv (contiguous uninitialized scratch) ---
; recv borra este bloque con LDIR. No insertar variables no-zero aquí.
recv_zero_start = UI.ui_scratch_end
manifest_mode   = recv_zero_start
file_opened     = manifest_mode + 1
hdr_phase       = file_opened + 1
hdr_pos         = hdr_phase + 1
fn_pos          = hdr_pos + 1
name_pos        = fn_pos + 1
discard_mode    = name_pos + 1
cancel_mode     = discard_mode + 1
ignore_chunk    = cancel_mode + 1
meta_pos        = ignore_chunk + 1
name_len        = meta_pos + 1
xfer_done       = name_len + 1
probe_mode      = xfer_done + 1
update_mode     = probe_mode + 1
last_info_ticks = update_mode + 1
bar_step        = last_info_ticks + 2
bar_countdown   = bar_step + 2
xfer_rem_lo     = bar_countdown + 2
xfer_rem_hi     = xfer_rem_lo + 2
done_lo         = xfer_rem_hi + 2
done_hi         = done_lo + 2
buf_ptr         = done_hi + 2
data_avail      = buf_ptr + 2
chunk_work      = data_avail + 2
manifest_ptr    = chunk_work + 2
    IFDEF NEXT_PASSIVE_RECV
passive_retry_count = manifest_ptr + 2
passive_recovery_used = passive_retry_count + 1
passive_ok_owed     = passive_recovery_used + 1
pull_ahead          = passive_ok_owed + 1       ; PULL_IDLE/PENDING/CANCELLED
block_part          = pull_ahead + 1            ; bytes of an unfinished q3f1k block
recv_zero_end       = block_part + 2
    ELSE
compressed_mode    = manifest_ptr + 2
compressed_left    = compressed_mode + 1
compressed_ptr     = compressed_left + 2
compressed_end     = compressed_ptr + 2
raw_pending        = compressed_end + 2
recv_zero_end      = raw_pending + 2
    ENDIF
    ASSERT file_opened == manifest_mode + 1 && hdr_phase == file_opened + 1 && hdr_pos == hdr_phase + 1
    ASSERT fn_pos == hdr_pos + 1 && name_pos == fn_pos + 1
    ASSERT xfer_rem_hi == xfer_rem_lo + 2

; --- Variables NOT cleared on recv ---
; Percentage in the Classic status. It survives recv_keep_ui between queue files.
last_progress: db 0
batch_curr: db 0
batch_total: db 0
    IFDEF NEXT_DUAL_RECV
legacy_flow_mode: db 0
rx_bank_pages: db 0, 0
    ENDIF
    IFDEF NEXT_PASSIVE_RECV
passive_line_start: db 1
    ENDIF
socket_id: db '0'
incoming_socket_id: db #FF
active_socket_id: db #FF

; --- Buffers en RAM no inicializada (#7F00+, siempre se escriben antes de leer) ---
hdr_buf   = #7F08      ; 10 bytes
fn_buf    = #7F12      ; 2 bytes
fname_buf = #7F14      ; 13 bytes
ipAddr    = #7F21      ; 16 bytes

; --- Variables en RAM no inicializada (#7F80+) ---
    IFNDEF NEXT_UART
; Ticks of the current file behind every speed on Classic: only while the UART
; transfers file data (receive and send). TIME and ETA keep elapsed time.
rx_ticks          = #7F82   ; 4 bytes
rx_burst          = #7F7E   ; 2 bytes: start of the block being transferred, then its ticks
    ENDIF
tmp_take          = #7F81   ; 1 byte (reserved; accumulate_phase now keeps take in A)
total_size_lo     = #7F8A   ; 2 bytes
total_size_hi      = #7F8C   ; 2 bytes
    IFDEF NEXT_UART
mask_phase        = #7F8E   ; 1 byte: mod-256 wire unmask offset for X* files
    ENDIF
xfer_poll_divider  = #7F8F   ; sample BREAK/tick timeout every 256 polls
    ENDIF                       ; BUILD_SEC_CORE

    endmodule
