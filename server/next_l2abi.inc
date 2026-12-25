; Next Layer 2 driver contract, shared by the payload and the driver.
; The driver follows the first 8 KiB of /DOT/BRZXN. The payload reads it
; with M_GETHANDLE into a NextZXOS page and maps that page into slot 2
; (#4000) for each call; bank 5's lower page returns afterwards.
L2_DRV_ADDR = #4000
L2_DRV_FILE_OFFSET = #2000
L2_DRV_MMU2 = 10
L2_DRV_MAGIC_LEN = 5            ; "BRL2" and the version below
L2_DRV_VERSION = 12
; Entry n is a JP at L2_DRV_ADDR + L2_DRV_MAGIC_LEN + 3 * n. Payload call
; sites name an entry by the low byte of that address.
L2E_INIT = 5                    ; -
L2E_ROW_ATTR = 8                ; A = screen row, C = attribute
L2E_ROW_TEXT = 11               ; A = screen row, C = attribute (no CRC zone)
L2E_ROW_CRC = 14                ; A = screen row, C = bright attribute
L2E_CLEAR_ROW = 17              ; A = screen row
L2E_CLEAR_CRC = 20              ; A = screen row
L2E_CLEAR_MARKER = 23           ; A = screen row
L2E_SPINNER = 26                ; A = screen row
L2E_RESULT = 29                 ; A = screen row, C = #44 OK or #42 FAIL
L2E_PENDING = 32                ; A = screen row
L2E_FILL = 35                   ; A = screen row, C = fill end 0..254, with its "NN%"
L2E_CHAR = 38                   ; A = character, L = screen row, H = column,
                                ; C = info-row ink: 0 label, 1 value, 2 alert
L2E_CHART_INIT = 41             ; - (the first speed sets the scale)
L2E_CHART_TO = 44               ; A = global progress 0..255, C = manifest flag,
                                ; HL = &Wifi.session_bytes_lo (9 bytes)
L2E_CHART_FAIL = 47             ; -
L2E_FILE_START = 50             ; -
L2E_UNCERTAIN = 53              ; A = screen row
L2E_ANIMATE = 56                ; A = frame tick
L2E_PANEL_CLEAR = 59            ; -
L2E_INFO_RECT = 62              ; E = first ULA cell, C = cells (info row)
L2E_DONE = 65                   ; - (the chart loses its head)
L2E_SEND = 68                   ; - (Next -> PC: bars and chart in send colours)
L2E_SPLIT_SELECTION = 71        ; HL path, DE mask. CF invalid, B length, A walk mode
L2E_MATCH_SELECTION = 74        ; HL = mask, DE = name, Z matches
L2E_DISK_OPEN = 77              ; A = new file, HL = clock, IX = L2.Esx, C = 0.
                                ; A = its handle, C = 1 direct. CF no file open
L2E_DISK_WRITE = 80             ; HL = data, BC = bytes. A = 1 still direct, CF error
L2E_DISK_END = 83               ; A = handle, kept; HL = 512 free bytes. CF error
L2E_DRIVE = 86                  ; A = 0 report, 1 next drive, 2 restore; IX = L2.Esx
                                ; A = drives on SD cards, DEHL = card sectors or 0
L2E_FORMAT_SIZE = 89            ; A = 0: DEHL = bytes, BC = dest -> DE = NUL;
                                ; A = 1: C = file_size+2 -> whole MiB at saved dest
L2E_COMPLETION_STATS = 92       ; HL = &Wifi.session_bytes_lo, B = Hz, C = unconfirmed -> HL
L2E_TRANSFER_STATS = 95         ; (L2_ETA_PRODUCT)=ticks, B=Hz, C=manifest, HL=sess, DE=stats -> Z skip
L2E_CALC_ETA = 98               ; DEHL = remaining, A = rate_high -> DEHL seconds
L2E_CONVERT_SEC = 101           ; DEHL = seconds -> A = hour, L = min, E = sec
L2E_USED_DISK = 104             ; A = max quarters, HL = &EsxDOS.disk_have_free -> A, CF unknown
L2E_END = 107

; Payload RAM that the driver reads.
L2_FILE_PATH = #7D80            ; path of the file being received, ASCIIZ
L2_XFER_START = #7F40           ; 32-bit tick counter at current file start
L2_XFER_REM = #7F58             ; 32-bit remaining bytes of current file
L2_FILE_SIZE = #7F8A            ; its 32-bit size
L2_OP_TOTAL = #E278             ; 32-bit global operation byte total
L2_RATE_BYTES = #E294           ; 32-bit scaled rate numerator (low word)
L2_ETA_PRODUCT = #E2D0          ; 32-bit ETA ticks / product scratch
L2_IM2_TICKS = #FC00            ; 32-bit IM2 frame counter

; ASCII File Separator cannot occur in a FAT name. The browser dialog uses it
; in place of the last slash so an exact shallow mask stays a directory walk.
    DEFINE NEXT_BROWSER_MASK_SEPARATOR #1C
