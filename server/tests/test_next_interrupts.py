import unittest
from pathlib import Path


NEXT = Path(__file__).resolve().parents[1] / "drivers" / "next.asm"


class TestNextInterruptContract(unittest.TestCase):
    def test_baud_setup_enables_frame_irq_before_uart_halt(self):
        source = NEXT.read_text(encoding="utf-8")
        baud = source.split("setBaud115200:", 1)[1].split(".baud_table:", 1)[0]

        self.assertNotIn("ld a, i", baud)
        self.assertNotIn("jp po", baud)
        self.assertLess(baud.index("di"), baud.index("in a, (c)"))
        self.assertLess(baud.index("in a, (c)"), baud.index("ei"))
        self.assertLess(baud.index("ei"), baud.index("ret"))


if __name__ == "__main__":
    unittest.main()
