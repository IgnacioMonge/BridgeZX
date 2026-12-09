; Next Layer 2 driver contract, shared by the payload and the driver.
; The driver follows the first 8 KiB of /DOT/BRZXN. The payload reads it
; with M_GETHANDLE into a NextZXOS page and maps that page into slot 2
; (#4000) for each call; bank 5's lower page returns afterwards.
L2_DRV_ADDR = #4000
L2_DRV_FILE_OFFSET = #2000
L2_DRV_MMU2 = 10
L2_DRV_MAGIC_LEN = 5            ; "BRL2" and the version below
L2_DRV_VERSION = 6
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
L2E_FILL = 35                   ; A = screen row, C = fill end 0..254
L2E_CHAR = 38                   ; A = character, L = screen row, H = column,
                                ; C = info-row ink: 0 label, 1 value, 2 alert
L2E_CHART_INIT = 41             ; A = baud level: 0 115200, 1 230400, 2 2 Mbaud
L2E_CHART_TO = 44               ; A = global progress 0..255, C = KB/s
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
L2E_END = 77

; ASCII File Separator cannot occur in a FAT name. The browser dialog uses it
; in place of the last slash so an exact shallow mask stays a directory walk.
    DEFINE NEXT_BROWSER_MASK_SEPARATOR #1C
