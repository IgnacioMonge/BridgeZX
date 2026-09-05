import unittest
from pathlib import Path


SERVER = Path(__file__).resolve().parents[1]
NEXT = SERVER / "drivers" / "next.asm"
BOOT = SERVER / "boot.asm"


class TestNextInterruptContract(unittest.TestCase):
    def test_enable_turbo_preserves_the_callers_interrupt_window(self):
        source = NEXT.read_text(encoding="utf-8")
        turbo = source.split("enableTurbo:", 1)[1].split(
            "; =============================================================================", 1
        )[0]
        self.assertNotIn("\n    di\n", turbo)
        self.assertNotIn("\n    ei\n", turbo)

    def test_baud_setup_enables_frame_irq_before_uart_halt(self):
        source = NEXT.read_text(encoding="utf-8")
        wrapper = source.split("setBaud115200:", 1)[1].split(
            "setBaudFromTable:", 1
        )[0]
        baud = source.split("setBaudFromTable:", 1)[1].split(
            "baud_table_115200:", 1
        )[0]

        self.assertIn("ld hl, baud_table_115200", wrapper)
        self.assertIn("ld hl, baud_table_230400", wrapper)
        self.assertIn("ld hl, baud_table_2000000", wrapper)
        self.assertIn("jr setBaudFromTable", wrapper)
        self.assertIn(
            "baud_table_230400:\n    dw 122, 124, 128, 130, 135, 139, 143, 117",
            source,
        )
        self.assertIn(
            "baud_table_2000000:\n    dw 14, 14, 15, 15, 16, 16, 17, 14",
            source,
        )

        self.assertNotIn("ld a, i", baud)
        self.assertNotIn("jp po", baud)
        self.assertLess(baud.index("di"), baud.index("in a, (c)"))
        self.assertLess(baud.index("in a, (c)"), baud.index("ei"))
        self.assertLess(baud.index("ei"), baud.index("ret"))

    def test_cold_esp_reset_runs_after_im2_is_live(self):
        boot = BOOT.read_text(encoding="utf-8")
        next_uart = NEXT.read_text(encoding="utf-8")
        label = next_uart.index("espResetPulse:")
        reset = next_uart[label:].split("setBaud115200:", 1)[0]
        self.assertIn("Requires working frame interrupts", next_uart[label - 260:label])
        self.assertIn("\n    halt\n", reset)
        self.assertIn("ld b, 25", reset)
        self.assertNotIn("ld b, 180", reset)
        self.assertEqual(reset.count("\n    di\n"), 2)
        self.assertEqual(reset.count("\n    ei\n"), 2)
        release = reset.split("xor a                        ; release ESP reset", 1)[1]
        self.assertIn("out (c), a\n    ei\n    ret", release)
        self.assertLess(
            boot.index("call Wifi.setup_im2"),
            boot.index("call Wifi.init"),
        )


if __name__ == "__main__":
    unittest.main()
