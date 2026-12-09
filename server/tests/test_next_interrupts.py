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
        init = source.split("init:", 1)[1].split("write:", 1)[0]
        wrapper = source.split("setBaud115200:", 1)[1].split(
            "setBaudFromTable:", 1
        )[0]
        baud = source.split("setBaudFromTable:", 1)[1].split(
            "clearRxErrors:", 1
        )[0]
        core = (SERVER.parent / "vendor/UartZX/src/next_core.inc").read_text(encoding="utf-8")

        self.assertIn("call uart_init", init)
        self.assertLess(init.index("ei"), init.index("halt"))
        self.assertIn("ld hl, uart_baud_115200", wrapper)
        self.assertIn("ld hl, uart_baud_230400", wrapper)
        self.assertIn("ld hl, uart_baud_2000000", wrapper)
        self.assertIn("jr setBaudFromTable", wrapper)
        self.assertIn("call uart_set_baud", baud)
        self.assertIn("uart_set_baud:", core)
        self.assertIn("jp po, uart_set_baud_index", core)

    def test_cold_esp_reset_runs_after_im2_is_live(self):
        boot = BOOT.read_text(encoding="utf-8")
        next_uart = NEXT.read_text(encoding="utf-8")
        esp_reset = (SERVER.parent / "vendor/UartZX/src/next_esp_reset.inc").read_text(encoding="utf-8")
        reset_ctl = (SERVER.parent / "vendor/UartZX/src/next_reset.inc").read_text(encoding="utf-8")
        label = next_uart.index("espResetPulse:")
        reset = next_uart[label:].split("setBaud115200:", 1)[0]
        self.assertIn("call uart_esp_reset", reset)
        self.assertIn("jr clearRxErrors", reset)
        self.assertIn("halt", esp_reset)
        self.assertIn("ld b, UART_RESET_FRAMES", esp_reset)
        self.assertIn("di", reset_ctl)
        self.assertIn("ei", reset_ctl)
        clear = next_uart.split("clearRxErrors:", 1)[1].split("flushBudget:", 1)[0]
        self.assertNotIn("di", clear)
        self.assertIn("ld (uart_rx_errors), a", clear)
        self.assertLess(
            boot.index("call Wifi.setup_im2"),
            boot.index("call Wifi.init"),
        )

    def test_im2_isr_inlines_rx_error_latch_without_calls_to_low_payload(self):
        net = (SERVER / "modules" / "net.asm").read_text(encoding="utf-8")
        isr = net.split(".isr_data:", 1)[1].split(".isr_end:", 1)[0]
        self.assertNotIn("call", isr)
        self.assertIn("ld hl, @Uart.uart_rx_errors", isr)

    def test_next_capture_wrappers_guard_interrupt_window_and_init_drains_raw(self):
        source = NEXT.read_text(encoding="utf-8")
        init = source.split("init:", 1)[1].split("write:", 1)[0]
        self.assertIn("ld (initialized), a", init)
        self.assertIn("call capReset", init)
        self.assertIn("call uart_read_raw", init)
        self.assertIn("jp clearRxErrors", init)

        cap_disarm = source.split("capDisarm:", 1)[1].split("capDisarmSafe:", 1)[0]
        self.assertNotIn("ei", cap_disarm)
        for name, next_label in (
            ("capDisarmSafe:", "capReset:"),
            ("capReset:", "capClear:"),
            ("capArm:", ".restore_irq:"),
            ("flushBudget:", "; WAITTXIDLE"),
        ):
            section = source.split(name, 1)[1].split(next_label, 1)[0]
            self.assertIn("ld a, i", section, name)
            self.assertIn("di", section, name)


if __name__ == "__main__":
    unittest.main()
