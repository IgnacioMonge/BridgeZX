"""Execute malformed-notification and destination-elision regressions."""

import unittest

import test_control_execution
from z80_control import Cpu


class TestAuditReceiveExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_control_execution.TestControlExecution.setUpClass()

    def test_malformed_ipd_aborts_local_transfer_before_first_manifest_acceptance(self):
        states = ({}, {"hdr_pos": 1}, {"hdr_phase": 1}, {"manifest_mode": 1},
                  {"file_opened": 1}, {"queue_manifest_loaded": 1},
                  {"update_mode": 1, "file_opened": 1, "hdr_phase": 2})
        attempts = (("readSock", b""), ("readSock", b"x"), ("readSock", b"1"),
                    ("sockDone", b""), ("sockDone", b"12"),
                    ("waitIPD_gotPlus", b"IP"))
        for next_uart in (False, True):
            for state in states:
                for entry, data in attempts:
                    with self.subTest(next=next_uart, state=state, entry=entry, data=data):
                        cpu = Cpu(next_uart)
                        for name, value in state.items():
                            cpu.write(name, value)
                        cpu.write("incoming_socket_id", ord("1"))
                        test_control_execution.TestControlExecution.feed(
                            self, cpu, data, "readByteDeadline")
                        stops = ("Wifi_ProtoAbort", "recv_no_ui.waitIPD_loop")
                        expected = stops[0] if state else stops[1]
                        self.assertEqual(cpu.run("recv_no_ui." + entry, stops), expected)

    def test_destination_tail_keeps_long_leaf_with_trailing_separator(self):
        cases = (
            (b"/", b"/"), (b"C:/", b"C:/"),
            (b"C:/SHORT/", b"C:/SHORT/"),
            (b"C:/GAMES/0123456789ABCDEFG/", b"~0123456789ABCDEFG/"),
            (b"C:/GAMES/0123456789ABCDEFG", b"~/0123456789ABCDEFG"),
            (b"C:/VERY_LONG_PARENT/SHORT/", b"~/SHORT/"),
            (b"C:/" + b"X" * 30 + b"/", b"~" + b"X" * 17 + b"/"),
        )
        for next_uart in (False, True):
            for path, expected in cases:
                with self.subTest(next=next_uart, path=path):
                    cpu = Cpu(next_uart)
                    start = cpu.addr("EsxDOS.dir_buffer")
                    cpu.mem[start:start + len(path) + 1] = path + b"\0"
                    drawn = bytearray()
                    cpu.hook("putChar64", lambda c: drawn.append(c.r[7]))

                    def text(c):
                        ptr, length = c.pair(2), c.r[0]
                        drawn.extend(c.mem[ptr:ptr + length])

                    cpu.hook("putStr64Max", text)
                    sp = cpu.sp
                    cpu.run("QueueDrawDestination")
                    self.assertEqual(bytes(drawn), expected)
                    self.assertLessEqual(len(drawn), cpu.addr("DEST_NAME_MAX"))
                    self.assertEqual(cpu.read("elide_max"), cpu.addr("QUEUE_NAME_MAX"))
                    self.assertEqual(cpu.sp, sp)

    def test_listening_status_shows_sender_tag_and_fits_top_band(self):
        for next_uart in (False, True):
            update_dest = b"/DOT/BRZXN.BIN" if next_uart else b"/BIN/BRZX.BIN"
            cases = (
                ("idle", 0, 0, b"192.168.0.198", b"6144", b"/GAMES", b"P2PX",
                 b"192.168.0.198:6144  > /GAMES"),
                ("pc", 1, 0, b"192.168.0.198", b"6144", b"/GAMES", b"\x12\x34\x56\x78",
                 b"[PC] 192.168.0.198:6144 > /GAMES"),
                ("classic", 1, 0, b"192.168.0.198", b"6144", b"/GAMES", b"P2PT",
                 b"[ZX] 192.168.0.198:6144 > /GAMES"),
                ("next", 1, 0, b"192.168.0.198", b"6144", b"/GAMES", b"P2PX",
                 b"[NX] 192.168.0.198:6144 > /GAMES"),
                ("autoupdate", 0, 1, b"192.168.0.198", b"6144", b"/GAMES", b"P2PX",
                 b"[PC] 192.168.0.198:6144 > " + update_dest),
            )
            for label, active, update, ip, port, dest, op_hi, expected in cases:
                with self.subTest(next=next_uart, case=label):
                    cpu = Cpu(next_uart)
                    cpu.mem[cpu.addr("Wifi.ipAddr"):cpu.addr("Wifi.ipAddr") + len(ip) + 1] = ip + b"\0"
                    cpu.mem[cpu.addr("Wifi.server_port_text"):cpu.addr("Wifi.server_port_text") + len(port) + 1] = port + b"\0"
                    cpu.mem[cpu.addr("EsxDOS.dir_buffer"):cpu.addr("EsxDOS.dir_buffer") + len(dest) + 1] = dest + b"\0"
                    cpu.write("Wifi.operation_state_active", active)
                    cpu.write("Wifi.update_mode", update)
                    op_off = cpu.addr("Wifi.operation_state_op_id") + 4
                    cpu.mem[op_off:op_off + 4] = op_hi
                    drawn = bytearray()
                    cpu.hook("UI.QueuePrepareTopStatus")
                    cpu.hook("UI.drawChar64", lambda c: drawn.append(c.r[7]))
                    sp = cpu.sp
                    cpu.run("UI.QueueDrawListeningStatus")
                    self.assertEqual(bytes(drawn), expected)
                    self.assertLessEqual(len(drawn), 44)
                    self.assertLessEqual(cpu.read("UI.font64_col"), 44)
                    self.assertEqual(cpu.read("UI.elide_max"), cpu.addr("QUEUE_NAME_MAX"))
                    self.assertEqual(cpu.sp, sp)

            with self.subTest(next=next_uart, case="worst_case_bounds"):
                cpu = Cpu(next_uart)
                ip = b"255.255.255.255"
                port = b"65535"
                dest = b"C:/VERY_LONG_FOLDER/SUBFOLDER/TARGET/"
                cpu.mem[cpu.addr("Wifi.ipAddr"):cpu.addr("Wifi.ipAddr") + len(ip) + 1] = ip + b"\0"
                cpu.mem[cpu.addr("Wifi.server_port_text"):cpu.addr("Wifi.server_port_text") + len(port) + 1] = port + b"\0"
                cpu.mem[cpu.addr("EsxDOS.dir_buffer"):cpu.addr("EsxDOS.dir_buffer") + len(dest) + 1] = dest + b"\0"
                cpu.write("Wifi.operation_state_active", 1)
                cpu.write("Wifi.update_mode", 0)
                op_off = cpu.addr("Wifi.operation_state_op_id") + 4
                cpu.mem[op_off:op_off + 4] = b"P2PX"
                drawn = bytearray()
                cpu.hook("UI.QueuePrepareTopStatus")
                cpu.hook("UI.drawChar64", lambda c: drawn.append(c.r[7]))
                sp = cpu.sp
                cpu.run("UI.QueueDrawListeningStatus")
                self.assertTrue(bytes(drawn).startswith(b"[NX] 255.255.255.255:65535 > ~"))
                self.assertLessEqual(len(drawn), 44)
                self.assertLessEqual(cpu.read("UI.font64_col"), 44)
                self.assertEqual(cpu.read("UI.elide_max"), cpu.addr("QUEUE_NAME_MAX"))
                self.assertEqual(cpu.sp, sp)


if __name__ == "__main__":
    unittest.main()
