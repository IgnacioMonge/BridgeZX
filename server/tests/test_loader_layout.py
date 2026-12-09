"""Assembled loader boundaries and Next UI scratch ownership."""

import unittest
from pathlib import Path

from z80_control import Cpu

SERVER = Path(__file__).resolve().parents[1]


class TestLoaderLayout(unittest.TestCase):
    def test_payload_length_and_entry_boundaries(self):
        for next_uart in (False, True):
            cpu = Cpu(next_uart, loader=True)
            maximum = cpu.addr("PAYLOAD_MAX")
            lengths = {*range(13), 127, 128, 255, 256, maximum - 1,
                       maximum, maximum + 1, 0x7FFF, 0x8000, 0xFFFF}
            for length in sorted(lengths):
                entries = {0, 0x7FFF, 0x8000, 0x8008, 0x8009, 0xFFFF,
                           (0x8000 + length - 1) & 0xFFFF,
                           (0x8000 + length) & 0xFFFF}
                for entry in sorted(entries):
                    with self.subTest(next=next_uart, length=length, entry=entry):
                        cpu.mem[0x8001:0x8003] = entry.to_bytes(2, "little")
                        cpu.pair(2, length)
                        sp = cpu.sp
                        cpu.run("validate_payload_len")
                        valid = 9 <= length <= maximum and 0x8009 <= entry < 0x8000 + length
                        self.assertEqual(not cpu.f & 1, valid)
                        self.assertEqual(cpu.pair(2), length)
                        self.assertEqual(cpu.sp, sp)

    def test_classic_arguments_live_after_the_saved_loader(self):
        from test_sender_execution import ClassicLoaderCpu

        cpu = ClassicLoaderCpu()
        size = (SERVER / "build/brzx").stat().st_size
        self.assertEqual(0x2000 + size, cpu.addr("loader_file_end"))
        self.assertEqual(cpu.addr("command_line_buffer"), 0x2000 + size)
        self.assertLessEqual(cpu.addr("command_line_buffer") + 512, 0x3C00)
        cpu.mem[0x2000 + size:0x3C00] = bytes([0xA5]) * (0x1C00 - size)
        # The real entry copies the complete line and writes its terminator.
        cpu.mem[0x6000:0x6005] = b"6144\0"
        cpu.pair(2, 0x6000)
        cpu.run("text", ("open_payload",))
        start = cpu.addr("command_line_buffer")
        self.assertEqual(bytes(cpu.mem[start:start + 5]), b"6144\0")

    def test_text_sender_fixture_saves_only_initialized_image(self):
        from test_sender_execution import SenderCpu

        cpu = SenderCpu(True)
        size = (SERVER / "build/next/brzxns").stat().st_size
        self.assertEqual(0x2000 + size, cpu.addr("Sender.code_end"))
        self.assertLessEqual(cpu.addr("Sender.code_end"), cpu.addr("Sender.crc_table"))
        self.assertLessEqual(cpu.addr("Sender.crc_table_end"), cpu.addr("Sender.tx_buffer"))
        self.assertLessEqual(cpu.addr("Sender.sender_end"), 0x3C00)
        self.assertEqual(bytes(cpu.mem[0x2000 + size:cpu.addr("Sender.sender_end")]),
                         bytes([0xA5]) * (cpu.addr("Sender.sender_end") - 0x2000 - size))

    def test_next_status_suffix_initializes_scratch_and_keeps_driver_page(self):
        cpu = Cpu(True)
        first = cpu.addr("UI_EXTRA_SCRATCH")
        last = cpu.addr("UI.status_text") + 11
        self.assertEqual(first, cpu.addr("L2.PAGE_PARK") + 1)
        self.assertLessEqual(last, cpu.addr("queue_buf"))
        for value, expected in ((0, b" (0 ERR)\0"), (9, b" (9 ERR)\0"),
                                (99, b" (99 ERR)\0"), (999, b" (999 ERR)\0")):
            with self.subTest(value=value):
                cpu.mem[first - 1:last + 1] = bytes([0xA5]) * (last - first + 2)
                cpu.pair(2, value)
                cpu.pair(1, cpu.addr("UI.msg_err_tail"))
                cpu.pair(0, cpu.addr("UI.msg_status_done_errors"))
                cpu.run("UI.SetStatusSuffix")
                text = cpu.addr("UI.status_text")
                self.assertEqual(bytes(cpu.mem[text:text + len(expected)]), expected)
                self.assertEqual(cpu.read("L2.PAGE_PARK"), 0xA5)
                self.assertEqual(cpu.mem[last], 0xA5)


if __name__ == "__main__":
    unittest.main()
