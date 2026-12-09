"""Execute BRZXN's production dialog and resident overlay loader.

Only the IM1 keyboard boundary and NextZXOS disk/bank calls are scripted.
"""

import unittest

from test_next_send_host import (
    BACKUP,
    CFG,
    PENDING,
    READ,
    WRITE,
    NextLoaderCpu,
    payload_parse,
)


class TestNextSendDialog(unittest.TestCase):
    def test_first_browser_send_saves_then_continues_immediately(self):
        cpu = NextLoaderCpu(keys=b"pc.lan\r\r")
        cpu.enter(b'-send "GAMES/My game.tap"')
        self.assertEqual(cpu.files[CFG], b"pc.lan 6144")
        self.assertEqual(
            payload_parse(cpu.line()), (b"PC.LAN", b"6144", b"GAMES/My game.tap")
        )
        self.assertEqual(cpu.pc, cpu.addr("open_payload"))
        self.assertIn(WRITE, cpu.esx_calls)
        self.assertEqual(cpu.slot4, 4)
        self.assertEqual(cpu.runtime_calls, [0x94, 0x8D, 0x9F, READ, 0x95, 0x95, 0x94])

    def test_manual_implicit_path_also_prompts_and_accepts_explicit_port(self):
        cpu = NextLoaderCpu(keys=b"10.0.0.8\r7000\r")
        self.assertFalse(cpu.remember(b"-fast -send ./ONE"))
        self.assertEqual(cpu.files[CFG], b"10.0.0.8 7000")
        self.assertEqual(cpu.line(), b"-fast -send 10.0.0.8 7000 ./ONE")

    def test_valid_backup_is_reused_without_prompt_or_write(self):
        cpu = NextLoaderCpu({BACKUP: b"previous.lan 7001"})
        self.assertFalse(cpu.remember(b'-send "ONE"'))
        self.assertEqual(cpu.line(), b'-send previous.lan 7001 "ONE"')
        self.assertNotIn(WRITE, cpu.esx_calls)
        self.assertNotIn(b"PC host", cpu.printed)

    def test_shallow_and_recursive_selectors_keep_prefix_spacing_and_quotes(self):
        for keys, expected in (
            (b"\r\r", b"Games with spaces\x1c*"),
            (b"*.tap\rR\r", b"Games with spaces/**/*.tap"),
            (b"ONE.TAP\rs\r", b"Games with spaces\x1cONE.TAP"),
            (b"file?.bin\rr\r", b"Games with spaces/**/file?.bin"),
        ):
            with self.subTest(keys=keys):
                cpu = NextLoaderCpu({CFG: b"pc.lan 6144"}, keys=keys)
                self.assertFalse(cpu.remember(b'-fast  -SeLeCt "Games with spaces"'))
                self.assertEqual(
                    cpu.line(), b'-fast  -send pc.lan 6144 "' + expected + b'"'
                )
                self.assertEqual(
                    payload_parse(cpu.line()),
                    (b"PC.LAN", b"6144", b"Games with spaces/"),
                )
                self.assertNotIn(WRITE, cpu.esx_calls)

    def test_select_then_first_setup_is_one_send(self):
        cpu = NextLoaderCpu(keys=b"*.tap\rr\rmy-pc\r65535\r")
        self.assertFalse(cpu.remember(b'-select "GAMES/"'))
        self.assertEqual(cpu.line(), b'-send my-pc 65535 "GAMES/**/*.tap"')
        self.assertEqual(cpu.files[CFG], b"my-pc 65535")

    def test_exact_shallow_filter_preserves_folder_and_skips_same_named_directory(self):
        from test_send_ui_execution import TestSendUIExecution

        sender = TestSendUIExecution()
        for readme, names in ((b"x", [b"GAMES/README"]), ({"INNER": b"x"}, [])):
            with self.subTest(readme=readme):
                dialog = NextLoaderCpu(keys=b"readme\r\rpc.lan\r\r")
                self.assertFalse(dialog.remember(b'-select "GAMES"'))
                args = dialog.line().split(b"-send ", 1)[1]
                cpu = sender.cpu(args.decode("ascii"))
                sender.tree(
                    cpu,
                    {
                        "README": readme,
                        "SUB": {"README": b"nested"},
                        "README2": b"other",
                    },
                    "GAMES",
                )
                writes = sender.uart(cpu, [b"x"] if names else [])
                cpu.hook("Display.showStatus")
                cpu.run("Sender.start", limit=2_000_000)
                self.assertEqual(cpu.r[7], 0)
                self.assertEqual(
                    [frame[15 : 15 + frame[14]] for frame in cpu.sent_frames[1:]], names
                )
                self.assertEqual(
                    {p.rstrip(b"/") for p in cpu.esx_dir_opened}, {b"GAMES"}
                )
                if not names:
                    self.assertFalse(writes)

    def test_cancellation_at_each_prompt_restores_line_and_configuration(self):
        line = b'-fast -select "GAMES"'
        for keys in (
            b"\x1b",
            b"*.tap\r\x1b",
            b"*.tap\rr\r\x1b",
            b"*.tap\rr\rpc.lan\r\x1b",
        ):
            with self.subTest(keys=keys):
                cpu = NextLoaderCpu(keys=keys)
                self.assertTrue(cpu.remember(line))
                self.assertEqual(cpu.line(), line)
                self.assertNotIn(CFG, cpu.files)
                self.assertNotIn(WRITE, cpu.esx_calls)

    def test_invalid_endpoint_never_writes_or_starts_selected_send(self):
        for keys in (b"\r", b"-bad\r\r", b".bad\r\r", b"bad@host\r\r", b"pc\r0\r", b"pc\r65536\r"):
            with self.subTest(keys=keys):
                cpu = NextLoaderCpu(keys=keys)
                self.assertTrue(cpu.remember(b'-send "ONE"'))
                self.assertEqual(cpu.line(), b'-send "ONE"')
                self.assertNotIn(WRITE, cpu.esx_calls)

    def test_failed_first_setup_write_cancels_without_partial_command(self):
        for failure in (
            {"write_error": True},
            {"write_count": 2},
            {"close_error": True},
        ):
            with self.subTest(failure=failure):
                cpu = NextLoaderCpu(keys=b"pc\r\r", **failure)
                self.assertTrue(cpu.remember(b'-send "ONE"'))
                self.assertNotIn(CFG, cpu.files)
                self.assertEqual(cpu.line(), b'-send "ONE"')
                self.assertIn(
                    b"not saved", bytes(cpu.mem[cpu.pair(2) :]).split(b"\0", 1)[0]
                )

    def test_invalid_selector_and_scope_leave_saved_host_untouched(self):
        for keys in (
            b"sub/*.tap\r",
            b"../*\r",
            b"**\r",
            b'bad"mask\r',
            b"bad:mask\r",
            b"*.tap\rx\r",
            b"*.tap\r \r",
        ):
            with self.subTest(keys=keys):
                cpu = NextLoaderCpu({CFG: b"old-pc"}, keys=keys)
                self.assertTrue(cpu.remember(b'-select "GAMES"'))
                self.assertEqual(cpu.files, {CFG: b"old-pc"})
                self.assertEqual(cpu.line(), b'-select "GAMES"')
                self.assertEqual(cpu.esx_calls, [])

    def test_selection_length_limit_is_checked_before_saved_host_write(self):
        for length, failed in ((253, False), (254, True)):
            with self.subTest(length=length):
                folder = b"A" * length
                line = b'-select "' + folder + b'"'
                cpu = NextLoaderCpu({CFG: b"pc"}, keys=b"\r\r")
                self.assertEqual(cpu.remember(line), failed)
                self.assertEqual(
                    cpu.line(), line if failed else b'-send pc "' + folder + b'\x1c*"'
                )
                self.assertNotIn(WRITE, cpu.esx_calls)

    def test_field_delete_length_and_keyboard_state_restoration(self):
        cpu = NextLoaderCpu(keys=b"bad\x0c\x0c\x0cpc.lan\r\r")
        cpu.mem[23611], cpu.mem[23617] = 0x41, 2
        self.assertFalse(cpu.remember(b'-send "ONE"'))
        self.assertEqual(cpu.files[CFG], b"pc.lan 6144")
        self.assertEqual((cpu.mem[23611], cpu.mem[23617]), (0x41, 2))

    def test_overlay_cleanup_preserves_caller_ram_on_cancel_and_config_only(self):
        for line, keys in (
            (b'-send "ONE"', b"\x1b"),
            (b"-send -to pc.lan", b""),
            (b"-send pc.lan", b""),
        ):
            with self.subTest(line=line):
                cpu = NextLoaderCpu(keys=keys)
                original = bytes(range(256)) * 32
                cpu.mem[0x8000:0xA000] = original
                cpu.enter(line)
                self.assertEqual(bytes(cpu.mem[0x8000:0xA000]), original)
                self.assertEqual(cpu.slot4, 4)
                self.assertEqual(cpu.runtime_calls[-1], 0x94)

    def test_overlay_read_failures_restore_page_and_return_resident_error(self):
        for failure in ("seek", "read", "short", "magic"):
            with self.subTest(failure=failure):
                cpu = NextLoaderCpu(runtime_error=failure)
                original = bytes(cpu.mem[0x8000:0xA000])
                cpu.enter(b'-send "ONE"')
                self.assertEqual(bytes(cpu.mem[0x8000:0xA000]), original)
                self.assertEqual(cpu.slot4, 4)
                self.assertIn(b"send runtime load failed", cpu.printed)
                self.assertEqual(cpu.runtime_calls[-1], 0x94)

    def test_break_matrix_cancels_and_restores_channel_and_keyboard_state(self):
        cpu = NextLoaderCpu({CFG: b"pc"})
        cpu.input = lambda port: 0xFE if port & 255 == 0xFE else 0xFF
        cpu.mem[23631:23633] = b"\xaa\x55"
        cpu.mem[23633:23635] = b"\xbe\xba"
        cpu.mem[23611], cpu.mem[23617] = 0x41, 2
        self.assertTrue(cpu.remember(b'-select "GAMES"'))
        self.assertEqual(cpu.line(), b'-select "GAMES"')
        self.assertEqual(cpu.mem[23631:23633], b"\xaa\x55")
        self.assertEqual(cpu.mem[23633:23635], b"\xbe\xba")
        self.assertEqual((cpu.mem[23611], cpu.mem[23617]), (0x41, 2))
        self.assertNotIn(WRITE, cpu.esx_calls)

    def test_invalid_values_can_be_corrected_in_the_same_dialog(self):
        cpu = NextLoaderCpu(keys=b"../*\rMy *.tap\rx\rr\rbad@host\r\rpc.lan\r7000\r")
        self.assertFalse(cpu.remember(b'-select "GAMES"'))
        self.assertEqual(cpu.line(), b'-send pc.lan 7000 "GAMES/**/My *.tap"')
        self.assertEqual(cpu.files[CFG], b"pc.lan 7000")
        self.assertEqual(cpu.esx_calls.count(WRITE), 1)

    def test_invalid_source_does_not_prompt_or_create_configuration(self):
        for source in (
            b'"' + b"A" * 256 + b'"',
            b'"GAMES" extra',
            b'"GAMES',
            b'"**"',
            b'""',
        ):
            with self.subTest(source=source):
                cpu = NextLoaderCpu(keys=b"pc\r\r")
                self.assertTrue(cpu.remember(b"-send " + source))
                self.assertNotIn(WRITE, cpu.esx_calls)
                self.assertNotIn(b"PC host", cpu.printed)

    def test_allocation_failure_leaves_caller_mapping_untouched(self):
        cpu = NextLoaderCpu(runtime_error="allocate")
        original = bytes(cpu.mem[0x8000:0xA000])
        cpu.enter(b'-send "ONE"')
        self.assertEqual(bytes(cpu.mem[0x8000:0xA000]), original)
        self.assertEqual(cpu.slot4, 4)
        self.assertEqual(cpu.bank_actions, [1])
        self.assertIn(b"send runtime load failed", cpu.printed)

    def test_rom_errors_unwind_dialog_and_release_private_page(self):
        for phase in ("open", "prompt", "field"):
            with self.subTest(phase=phase):
                cpu = NextLoaderCpu(keys=b"abc", rom_error_at=phase)
                original = bytes(range(256)) * 32
                cpu.mem[0x8000:0xA000] = original
                cpu.mem[23631:23633] = b"\xaa\x55"
                cpu.mem[23633:23635] = b"\xbe\xba"
                cpu.mem[23611], cpu.mem[23617] = 0x41, 2
                line = b'-fast -select "GAMES"'
                cpu.enter(line)
                self.assertEqual(cpu.rom_errors, 1)
                self.assertEqual(cpu.line(), line)
                self.assertEqual(bytes(cpu.mem[0x8000:0xA000]), original)
                self.assertEqual(cpu.mem[23631:23633], b"\xaa\x55")
                self.assertEqual(cpu.mem[23633:23635], b"\xbe\xba")
                self.assertEqual((cpu.mem[23611], cpu.mem[23617]), (0x41, 2))
                self.assertEqual(cpu.slot4, 4)
                self.assertEqual(cpu.bank_actions, [1, 3])
                self.assertEqual(
                    cpu.error_handlers, [cpu.addr("prepare_next_send.rom_error"), 0]
                )
                self.assertEqual(cpu.error_handler, 0)
                self.assertNotIn(WRITE, cpu.esx_calls)
                self.assertIn(b"Send cancelled", cpu.printed)
                self.assertEqual(cpu.sp, 0xFB00)

    def test_caller_stack_inside_mmu4_survives_private_runtime_paging(self):
        cases = (
            (b"-send -to pc.lan", b"", None),
            (b"-send pc.lan", b"", None),
            (b'-send "ONE"', b"\x1b", None),
            (b'-select "GAMES"', b"\x1b", None),
            (b'-send "ONE"', b"pc.lan\r\r", None),
            (b'-select "GAMES"', b"abc", "field"),
        )
        for stack in (0x8400, 0x9FF0):
            for line, keys, fault in cases:
                with self.subTest(stack=hex(stack), line=line, fault=fault):
                    cpu = NextLoaderCpu(keys=keys, rom_error_at=fault)
                    original = bytes(range(256)) * 32
                    cpu.mem[0x8000:0xA000] = original
                    cpu.other_page[:] = bytes([0xA5]) * 0x2000
                    cpu.sp = stack
                    cpu.enter(line)
                    # Ordinary calls may use scratch below SP. Live frames above
                    # SP and BASIC data outside that bounded stack stay intact.
                    self.assertEqual(
                        bytes(cpu.mem[0x8000 : stack - 128]),
                        original[: stack - 128 - 0x8000],
                    )
                    self.assertEqual(
                        bytes(cpu.mem[stack:0xA000]), original[stack - 0x8000 :]
                    )
                    self.assertEqual(cpu.slot4, 4)
                    self.assertEqual(cpu.bank_actions, [1, 3])
                    self.assertEqual(cpu.mapping_stacks, [(42, stack - 4), (4, 0xA000)])
                    self.assertTrue(cpu.interrupts_enabled)
                    if cpu.pc == cpu.addr("open_payload"):
                        # Dot return and the stopped open_payload call remain.
                        self.assertEqual(cpu.sp, stack - 4)
                    else:
                        self.assertEqual(cpu.sp, stack)

    def test_unrelated_options_and_paths_do_not_load_runtime(self):
        for line in (
            b"6144 /GAMES/-send",
            b"-sender foo",
            b"-sender -select \"/DIR\"",
            b"-selective foo",
            b"-fast /GAMES/-select",
            b"-se 6144",
        ):
            with self.subTest(line=line):
                cpu = NextLoaderCpu()
                cpu.enter(line)
                self.assertEqual(cpu.runtime_calls, [])

    def test_send_stops_option_scan_before_select(self):
        for line in (b'-send -select "/DIR"', b'-fast -send -select "/DIR"'):
            with self.subTest(line=line):
                cpu = NextLoaderCpu({CFG: b"pc.lan 6144"}, keys=b"BAD\r")
                self.assertFalse(cpu.remember(line))
                self.assertEqual(cpu.line(), line)
                self.assertEqual(cpu.files[CFG], b"pc.lan 6144")

    def test_field_sets_iy_and_prepare_next_send_preserves_alt_hl(self):
        cpu = NextLoaderCpu(keys=b"a\r")
        iy_seen = []
        orig_step = cpu.step
        def trace():
            if cpu.mem[cpu.pc] in (0x76, 0xD7) and cpu.pc >= 0x8000:
                iy_seen.append((cpu.mem[cpu.pc], cpu.iy))
            orig_step()
        cpu.step = trace
        cpu.iy = 0xDEAD
        cpu.mem[0x6000:0x6010] = b"\x00" * 16
        cpu.pair(2, 0x6000)
        cpu.r[0] = 8
        cpu.run("NextSendDialog.field")
        self.assertTrue(iy_seen)
        self.assertTrue(all(iy == 0x5C3A for _, iy in iy_seen))

        for line, keys, rt_err, rom_err in (
            (b'-send "ONE"', b"pc.lan\r\r", None, None),
            (b'-send "ONE"', b"\x1b", None, None),
            (b'-select "GAMES"', b"abc", None, "field"),
            (b'-send "ONE"', b"", "allocate", None),
        ):
            with self.subTest(line=line, rt_err=rt_err, rom_err=rom_err):
                cpu = NextLoaderCpu(keys=keys, runtime_error=rt_err, rom_error_at=rom_err)
                cpu.alt[4:6] = [0x27, 0x58]
                cpu.enter(line)
                self.assertEqual(cpu.alt[4:6], [0x27, 0x58])

    def test_split_selection_rejects_empty_and_malformed_browser_masks(self):
        for path in (b"", b"**/foo\x1c*", b"dir*\x1c*", b"a\x1cb\x1cc"):
            with self.subTest(path=path):
                cpu = NextLoaderCpu()
                cpu.mem[0x8000:0x8000 + len(cpu.runtime_binary)] = cpu.runtime_binary
                cpu.mem[0x6000:0x6000 + len(path) + 1] = path + b"\0"
                cpu.pair(2, 0x6000)
                cpu.pair(1, 0x6200)
                cpu.run("NextSendDialog.split_selection")
                self.assertTrue(cpu.f & 1)
        for path, expected_path, expected_mask in (
            (b"/DIR\x1c*", b"/DIR/", b"*"),
            (b"\x1c*", b"/", b"*"),
        ):
            with self.subTest(path=path):
                cpu = NextLoaderCpu()
                cpu.mem[0x8000:0x8000 + len(cpu.runtime_binary)] = cpu.runtime_binary
                cpu.mem[0x6000:0x6000 + len(path) + 1] = path + b"\0"
                cpu.pair(2, 0x6000)
                cpu.pair(1, 0x6200)
                cpu.run("NextSendDialog.split_selection")
                self.assertFalse(cpu.f & 1)
                self.assertEqual(cpu.r[7], 1)
                self.assertEqual(bytes(cpu.mem[0x6000:]).split(b"\0", 1)[0], expected_path)
                self.assertEqual(bytes(cpu.mem[0x6200:]).split(b"\0", 1)[0], expected_mask)


if __name__ == "__main__":
    unittest.main()
