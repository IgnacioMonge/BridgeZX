"""Execute BRXQ single-manifest byte validation before operation-state writes."""

import struct
import unittest

import test_control_execution
from z80_control import Cpu


class TestManifestTotalsExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_control_execution.TestControlExecution.setUpClass()

    def test_file_budget_requires_exact_sum_only_for_the_last_file(self):
        for next_uart in (False, True):
            cpu = Cpu(next_uart)
            cpu.write("queue_manifest_loaded", 1)
            cpu.write("batch_total", 2)
            offset = cpu.addr("queue_buf") + 6
            for base, consumed, size, budget in (
                (0, 0, 0, 0),
                (0xFFFF, 1, 0xFFFE, 0x10000),
                (0xFFFF, 1, 0xFFFF, 0x10000),
                (0x10000, 0, 2, 1),
                (0, 0x80000000, 0x7FFFFFFF, 0xFFFFFFFF),
                (0, 0x80000000, 0x80000000, 0xFFFFFFFF),
            ):
                cpu.write("operation_state_batch_base", base, 4)
                cpu.write("session_bytes_lo", base + consumed, 4)
                cpu.write("total_size_lo", size, 4)
                cpu.mem[offset:offset + 4] = budget.to_bytes(4, "little")
                for current in (1, 2):
                    with self.subTest(next=next_uart, current=current, size=size, budget=budget):
                        cpu.write("batch_curr", current)
                        expected = consumed + size == budget if current == 2 else consumed + size <= budget
                        stack = cpu.sp
                        cpu.run("ValidateManifestBudget")
                        self.assertEqual(not (cpu.f & 1), expected)
                        self.assertEqual(cpu.sp, stack)

    def test_fresh_manifest_byte_totals_before_state_commit(self):
        cases = (
            (1000, 1001, 1, False),
            (0, 1, 1, False),
            (0xFFFF, 0x10000, 1, False),
            (0x10000, 0x10001, 1, False),
            (0x7FFFFFFF, 0x80000000, 1, False),
            (0xFFFFFFFE, 0xFFFFFFFF, 1, False),
            (1001, 1000, 1, False),
            (0x10000, 0xFFFF, 1, False),
            (0, 0, 1, True),
            (1000, 1000, 1, True),
            (0x10000, 0x10000, 1, True),
            (0xFFFFFFFF, 0xFFFFFFFF, 1, True),
            (1000, 1001, 2, True),
            (0xFFFF, 0x10000, 2, True),
            (0xFFFFFFFF, 0xFFFFFFFF, 2, True),
        )
        for next_uart in (False, True):
            for local_bytes, global_bytes, count, accepted in cases:
                with self.subTest(next=next_uart, local=local_bytes,
                                  global_bytes=global_bytes, manifests=count):
                    cpu = Cpu(next_uart)
                    header = struct.pack(
                        "<4sBBI8sQHHHHIH", b"BRXQ", 3, 1, local_bytes,
                        b"  1.0 KB", 1, count, 0, 1, count, global_bytes, 0,
                    )
                    queue = cpu.addr("queue_buf")
                    cpu.mem[queue:queue + len(header)] = header
                    start, end = cpu.addr("operation_state_base"), cpu.addr("operation_state_end")
                    cpu.mem[start:end] = b"\xA5" * (end - start)
                    cpu.write("operation_state_active", 0)
                    cpu.write("session_bytes_lo", 0x12345678, 4)
                    cpu.write("xfer_speed_kbs", 17)
                    before = bytes(cpu.mem[start:end])
                    stack = cpu.sp
                    cpu.run("OperationStateAcceptManifest")
                    self.assertEqual(not (cpu.f & 1), accepted)
                    self.assertEqual(cpu.sp, stack)
                    if accepted:
                        self.assertEqual(cpu.read("operation_state_active"), 1)
                        self.assertEqual(cpu.read("operation_state_final_manifest"), int(count == 1))
                        self.assertEqual(cpu.read("operation_state_total_bytes", 4), global_bytes)
                    else:
                        self.assertEqual(bytes(cpu.mem[start:end]), before)
                        self.assertEqual(cpu.read("session_bytes_lo", 4), 0x12345678)
                        self.assertEqual(cpu.read("xfer_speed_kbs"), 17)


if __name__ == "__main__":
    unittest.main()
