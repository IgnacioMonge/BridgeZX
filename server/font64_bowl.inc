; 64-column 3x6 font for the transfer UI: Bow Commander's (Shrek / MB Maniax,
; public domain), from the Spectranext 1.3 firmware's /sys/browser.tap. Rows
; are raw 4-bit patterns; \ ^ ` ~ and 127 keep the original BridgeZX glyphs.
; Z and the parentheses are BridgeZX's: Bow's Z repeats its 2 and its
; parentheses read as brackets.
font64_packed:
    db #00,#00,#00,#44,#44,#04,#AA,#00,#00,#0A,#EA,#EA,#0E,#CE,#6E,#A2
    db #44,#8A,#4A,#4A,#E6,#44,#80,#00,#48,#88,#84,#42,#22,#24,#04,#E4
    db #E4,#04,#4E,#44,#00,#04,#48,#00,#0E,#00,#00,#00,#CC,#22,#44,#88
    db #EA,#AA,#AE,#4C,#44,#4E,#E2,#E8,#AE,#E2,#62,#AE,#8A,#AE,#22,#E8
    db #E2,#AE,#E8,#EA,#AE,#EA,#22,#22,#EA,#EA,#AE,#EA,#E2,#AE,#00,#40
    db #40,#00,#40,#48,#02,#48,#42,#00,#E0,#E0,#08,#42,#48,#EA,#64,#04
    db #4A,#EE,#86,#EA,#EA,#AA,#EA,#CA,#AE,#EA,#88,#AE,#CA,#AA,#AC,#E8
    db #C8,#8E,#E8,#C8,#88,#EA,#8E,#AE,#AA,#EA,#AA,#E4,#44,#4E,#E2,#22
    db #AE,#AA,#CA,#AA,#88,#88,#AE,#AE,#AA,#AA,#EA,#AA,#AA,#EA,#AA,#AE
    db #EA,#E8,#88,#EA,#AA,#EE,#EA,#EC,#AA,#E8,#E2,#AE,#E4,#44,#44,#AA
    db #AA,#AE,#AA,#AA,#A4,#AA,#EE,#E4,#AA,#4A,#AA,#AA,#AE,#2E,#E2,#48
    db #8E,#64,#44,#46,#88,#44,#22,#62,#22,#26,#4A,#00,#00,#00,#00,#0E
    db #88,#40,#00,#0E,#2E,#AE,#88,#EA,#AE,#0E,#88,#8E,#22,#EA,#AE,#0E
    db #AE,#8E,#68,#C8,#88,#0E,#AE,#2E,#88,#EA,#AA,#40,#C4,#4E,#20,#22
    db #AE,#88,#AC,#AA,#88,#88,#86,#0A,#EA,#AA,#0E,#AA,#AA,#0E,#AA,#AE
    db #0E,#AE,#88,#0E,#AE,#22,#0E,#88,#88,#0E,#8E,#2E,#4E,#44,#46,#0A
    db #AA,#AE,#0A,#AA,#A4,#0A,#AE,#EE,#0A,#A4,#AA,#0A,#AE,#2C,#0E,#2E
    ; Private UI glyph: code 127 = lower-left corner.
    db #8E,#64,#84,#46,#96,#66,#69,#C4,#24,#4C,#5A,#00,#00,#88,#8E,#00
