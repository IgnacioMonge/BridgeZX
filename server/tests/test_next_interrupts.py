import unittest
from pathlib import Path


NEXT = Path(__file__).resolve().parents[1] / "drivers" / "next.asm"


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
            "setBaud230400:", 1
        )[0]
        baud = source.split("setBaudFromTable:", 1)[1].split(
            "baud_table_115200:", 1
        )[0]

        self.assertIn("ld hl, baud_table_115200", wrapper)
        self.assertIn("jr setBaudFromTable", wrapper)

        self.assertNotIn("ld a, i", baud)
        self.assertNotIn("jp po", baud)
        self.assertLess(baud.index("di"), baud.index("in a, (c)"))
        self.assertLess(baud.index("in a, (c)"), baud.index("ei"))
        self.assertLess(baud.index("ei"), baud.index("ret"))


if __name__ == "__main__":
    unittest.main()
