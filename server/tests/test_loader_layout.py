"""Assembled loader boundaries and Next UI scratch ownership."""

import unittest
from pathlib import Path

from z80_control import Cpu

SERVER = Path(__file__).resolve().parents[1]


class TestLoaderLayout(unittest.TestCase):
    def test_payload_length_and_entry_boundaries(self):
        for next_uart in (False, True):
            cpu = Cpu(next_uart, loader=True)
            ram_ceiling = 0x8000 + cpu.addr("PAYLOAD_RAM_MAX")
            # Header validation: 1 <= sec_count <= 8 and total_len >= 27 + 12*sec_count
            for sec_count in (0, 1, 4, 8, 9, 255):
                hdr_end = 27 + sec_count * 12
                for total_len in sorted({0, 26, 27, hdr_end - 1, hdr_end, hdr_end + 1, 0xFFFF}):
                    with self.subTest(next=next_uart, sec_count=sec_count, total_len=total_len):
                        cpu.mem[0x8007:0x8009] = (total_len & 0xFFFF).to_bytes(2, "little")
                        cpu.mem[0x8019] = sec_count
                        sp = cpu.sp
                        cpu.run("validate_container_header")
                        valid = 1 <= sec_count <= 8 and total_len >= hdr_end
                        self.assertEqual(not (cpu.f & 1), valid)
                        self.assertEqual(cpu.sp, sp)
                        if valid:
                            self.assertEqual(cpu.pair(0), sec_count * 12)
                            self.assertEqual(cpu.read("hdr_end"), hdr_end)

            # Section bounds: file_off/disk_size/load_addr/raw_size without 16-bit wrap
            cpu.write("hdr_end", 87)
            cpu.mem[0x8007:0x8009] = (0x8000).to_bytes(2, "little")
            cases = (
                # (flags, foff, dsz, laddr, rsz, expected, expected_stage)
                (0x02, 87, 100, 0x8080, 100, True, 0x8080),
                (0x02, 86, 100, 0x8080, 100, False, None),  # file_off < hdr_end
                (0x02, 0x7FA0, 0x60, 0x8080, 0x60, True, 0x8080),
                (0x02, 0x7FA0, 0x61, 0x8080, 0x61, False, None),  # exceeds total_len
                (0x02, 0xFFF0, 0x20, 0x8080, 0x20, False, None),  # file_off + disk_size wraps
                (0x02, 87, 100, 0x807F, 100, False, None),  # load_addr < PAYLOAD_CORE_ADDR
                (0x02, 87, 0x100, ram_ceiling - 0x100, 0x100, True, ram_ceiling - 0x100),
                (0x02, 87, 0x101, ram_ceiling - 0x100, 0x101, False, None),  # exceeds RAM ceiling
                (0x02, 87, 0x100, 0xFF80, 0x100, False, None),  # load_addr + raw_size wraps
                (0x02, 87, 100, 0x8080, 101, False, None),  # raw section: disk_size != raw_size
                # SEC_FLAG_ZX0 (0x01): 0 < disk < raw, load + raw + 16 <= ceiling
                (0x03, 87, 70, 0x8080, 100, True, 0x8080 + 100 + 16 - 70),
                (0x03, 87, 0, 0x8080, 100, False, None),  # disk_size == 0
                (0x03, 87, 100, 0x8080, 100, False, None),  # disk_size == raw_size
                (0x03, 87, 101, 0x8080, 100, False, None),  # disk_size > raw_size
                (0x03, 87, 0x80, ram_ceiling - 0x110, 0x100, True, ram_ceiling - 0x80),
                (0x03, 87, 0x80, ram_ceiling - 0x10F, 0x100, False, None),  # exceeds ceiling with delta
                (0x03, 87, 0x80, 0xFEF8, 0x100, False, None),  # load + raw + 16 wraps
            )
            for flags, foff, dsz, laddr, rsz, expected, stage in cases:
                with self.subTest(
                    next=next_uart, flags=flags, foff=foff, dsz=dsz, laddr=hex(laddr), rsz=rsz
                ):
                    cpu.write("sec_flags", flags)
                    cpu.write("sec_off", foff, 2)
                    cpu.write("sec_disk", dsz, 2)
                    cpu.write("sec_addr", laddr, 2)
                    cpu.write("sec_raw", rsz, 2)
                    sp = cpu.sp
                    cpu.run("validate_section_bounds")
                    self.assertEqual(not (cpu.f & 1), expected)
                    self.assertEqual(cpu.sp, sp)
                    if expected:
                        self.assertEqual(cpu.read("sec_stage", 2), stage)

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
