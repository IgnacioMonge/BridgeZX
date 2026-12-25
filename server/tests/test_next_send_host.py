"""Run the Next loader's -send host memory; esxDOS files are scripted."""

import re
import unittest

from test_sender_execution import SERVER, SenderCpu

CFG = "/DOT/BRZXN.CFG"
PENDING, BACKUP = "/DOT/BRZXN.CFN", "/DOT/BRZXN.CFB"
OPEN, CLOSE, READ, WRITE, UNLINK, RENAME = 0x9A, 0x9B, 0x9D, 0x9E, 0xAD, 0xB0
GETSETDRV = 0x89


class NextLoaderCpu(SenderCpu):
    TARGET = "next/brzxn"
    DRIVE = "$"
    default = "D"  # the receiving drive need not be the system one

    def __init__(self, files=None, *, writable=True, write_count=None,
                 write_error=False, close_error=False, read_error=False,
                 rename_fail=(), unlink_error=False, close_error_at=None,
                 open_errors=None, keys=b"", runtime_error=None, rom_error_at=None):
        super().__init__()
        stem = SERVER / "build" / self.TARGET
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                stem.with_name(stem.name + "-loader.sym").read_text(),
                re.M,
            )
        }
        self.mem = bytearray(65536)
        binary = stem.read_bytes()
        self.mem[0x2000 : 0x2000 + len(binary)] = binary
        self.runtime_binary = binary[self.symbols.get("NEXT_SEND_FILE_OFFSET", len(binary)):]
        if self.runtime_binary:
            self.mem[0x8000:0x8000 + len(self.runtime_binary)] = self.runtime_binary
        self.keys = list(keys)
        self.runtime_error = runtime_error
        self.rom_error_at = rom_error_at
        self.error_handler = 0
        self.error_handlers = []
        self.rom_errors = 0
        self.runtime_calls = []
        self.bank_actions = []
        self.slot4 = 4
        self.interrupts_enabled = True
        self.mapping_stacks = []
        self.other_page = bytearray(0x2000)
        self.next_reg = 0
        self.input = lambda port: self.slot4 if port == 0x253B else 0xFF
        self.output = self.runtime_out
        self.embedded = False  # dot-command esxDOS calls pass HL
        self.files = dict(files or {})
        self.writable = writable
        self.open_file = None
        self.write_count = write_count
        self.write_error = write_error
        self.close_error = close_error
        self.close_error_at = close_error_at
        self.read_error = read_error
        self.rename_fail = set(rename_fail)
        self.unlink_error = unlink_error
        self.open_errors = dict(open_errors or {})
        self.opened_paths = []

    def runtime_out(self, port, value):
        if port == 0x243B:
            self.next_reg = value
        elif port == 0x253B and self.next_reg == 0x54 and self.slot4 != value:
            assert not self.interrupts_enabled, "MMU4/stack switch must be atomic"
            self.mapping_stacks.append((value, self.sp))
            self.other_page, self.mem[0x8000:0xA000] = self.mem[0x8000:0xA000], self.other_page
            self.slot4 = value

    def step(self):
        prefix = self.mem[self.pc]
        if prefix in (0xF3, 0xFB):
            self.interrupts_enabled = prefix == 0xFB
        fault = (self.rom_error_at == "open" and prefix == 0xDF or
                 self.rom_error_at == "prompt" and prefix == 0xD7 and self.pc < 0x8000 or
                 self.rom_error_at == "field" and prefix == 0xD7 and self.pc >= 0x8000)
        if fault and self.error_handler and not self.rom_errors:
            self.rom_errors += 1
            self.r[7] = 8  # BASIC 9 STOP statement, as documented for M_ERRH
            self.pair(1, self.pc + (3 if prefix == 0xDF else 1))
            self.push(0xBEEF)  # firmware need not retain the interrupted call stack
            self.push(0xCAFE)
            self.pc = self.error_handler
            return
        if self.mem[self.pc] == 0xDF:  # supported RST18 48K ROM gateway
            entry = int.from_bytes(self.mem[self.pc + 1:self.pc + 3], "little")
            assert entry == 0x1601 and self.r[7] == 2
            self.mem[23633:23635] = b"\x34\x12"
            self.pc += 3
            return
        if self.mem[self.pc] == 0x76:  # explicit IM1 keyboard boundary
            key = self.keys.pop(0) if self.keys else 27
            self.mem[23611] |= 0x20
            self.mem[23560] = key
        call = self.mem[(self.pc + 1) & 0xFFFF]
        if self.mem[self.pc] == 0xCF and call in (0x8D, 0x94, 0x95, 0x9F):
            self.pc += 2
            self.runtime_calls.append(call)
            self.f = 0
            if call == 0x94:
                action = self.alt[4] * 256 + self.alt[5]
                self.bank_actions.append(action)
                assert self.pair(1) == 0x01BD and self.r[1] == 7
                assert action in (1, 3)
                if action == 3:
                    assert self.alt[3] == 42
                self.r[3] = 42
                self.f = int(self.runtime_error != "allocate" or action != 1)
            elif call == 0x95:
                self.error_handler = self.pair(2)
                self.error_handlers.append(self.error_handler)
            elif call == 0x8D:
                self.r[7] = 99
                self.f = 1  # actual NextZXOS 2.06 convention
            elif self.runtime_error == "seek":
                self.f = 1
            return
        if self.mem[self.pc] == 0xCF and call == READ and self.r[7] == 99:
            self.pc += 2
            self.runtime_calls.append(READ)
            chunk = self.runtime_binary
            if self.runtime_error == "short":
                chunk = chunk[:-1]
            elif self.runtime_error == "magic":
                chunk = b"BAD!" + chunk[4:]
            self.mem[self.pair(2):self.pair(2) + len(chunk)] = chunk
            self.pair(0, len(chunk))
            self.f = int(self.runtime_error == "read")
            return
        call = self.mem[(self.pc + 1) & 0xFFFF]
        if self.mem[self.pc] == 0xCF and call == GETSETDRV:
            self.pc += 2
            assert self.iy == 0x5C3A
            self.iy, self.f = 0xDEAD, 0
            if self.r[7]:
                self.default = chr(65 + (self.r[7] >> 3))
            self.r[7] = ord(self.default) - 65 << 3
            for pair in range(3):
                self.pair(pair, 0xBAD)
            return
        if self.mem[self.pc] != 0xCF or call not in (OPEN, CLOSE, READ, WRITE, UNLINK, RENAME):
            return super().step()
        self.pc += 2
        self.esx_calls.append(call)
        assert self.iy == 0x5C3A
        self.iy = 0xDEAD  # every following call must reload the firmware pointer
        self.f = 0
        if call == OPEN:
            assert self.ix == self.pair(2) and self.r[7] == ord(self.DRIVE)
            path = bytes(self.mem[self.ix :]).split(b"\0", 1)[0].decode()
            self.opened_paths.append(path)
            if path in self.open_errors:
                self.r[7], self.f = self.open_errors[path], 1
                return
            if self.r[0] == 0x0E and self.writable:
                self.files[path] = b""
            elif self.r[0] != 0x01 or path not in self.files:
                self.r[7] = 5  # ENOENT
                self.f = 1
                return
            self.open_file, self.esx_pos = path, 0
            self.r[7] = 5
        elif call == READ:
            chunk = self.files[self.open_file][
                self.esx_pos : self.esx_pos + self.pair(0)
            ]
            self.mem[self.pair(2) : self.pair(2) + len(chunk)] = chunk
            self.esx_pos += len(chunk)
            self.pair(0, len(chunk))
            self.f = int(self.read_error)
        elif call == WRITE:
            start = self.pair(2)
            count = self.pair(0) if self.write_count is None else self.write_count
            self.files[self.open_file] += bytes(self.mem[start : start + count])
            self.pair(0, count)
            self.f = int(self.write_error)
        elif call == CLOSE:
            self.esx_closed.append(self.r[7])
            self.pair(0, 0xBAD)  # close may clobber the transfer's returned count
            self.f = int(self.close_error or len(self.esx_closed) == self.close_error_at)
        else:
            path = bytes(self.mem[self.ix :]).split(b"\0", 1)[0].decode()
            if call == UNLINK:
                if self.unlink_error or path not in self.files:
                    self.f = 1
                else:
                    del self.files[path]
            else:
                dest = bytes(self.mem[self.pair(1) :]).split(b"\0", 1)[0].decode()
                if self.DRIVE == "$":  # NextZXOS 2.06 renames nothing off the default drive
                    assert (self.default, self.r[7]) == ("C", ord("*")) and ":" not in path + dest
                # F_RENAME never replaces an existing destination.
                if (path, dest) in self.rename_fail or path not in self.files or dest in self.files:
                    self.f = 1
                else:
                    self.files[dest] = self.files.pop(path)

    def args(self, text):
        buffer = self.addr("command_line_buffer")
        self.mem[buffer : buffer + len(text) + 1] = text + b"\0"
        self.pair(1, buffer + len(text))

    def line(self):
        return bytes(self.mem[self.addr("command_line_buffer") :]).split(b"\0", 1)[0]

    def remember(self, text):
        self.args(text)
        self.run("remember_send_host")
        assert self.default == "D"
        return bool(self.f & 1)

    def enter(self, text):
        self.args(text)
        self.pair(2, self.addr("command_line_buffer"))
        self.run("text", ("open_payload", "read_exact"))


class ClassicEndpointCpu(NextLoaderCpu):
    TARGET = "brzx"
    DRIVE = "*"


def payload_parse(line):
    """Feed the text after -send to the embedded payload's real parse_args."""
    cpu = SenderCpu(True, embedded=True)
    args = line.split(b"-send", 1)[1] + b"\0"
    cpu.mem[0x6000 : 0x6000 + len(args)] = args
    cpu.pair(2, 0x6000)
    cpu.run("parse_args")
    if cpu.f & 1:
        return None
    return tuple(
        bytes(cpu.mem[cpu.addr(name) :]).split(b"\0", 1)[0]
        for name in ("host_buf", "port_buf", "path_buf")
    )


class TestNextSendHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        loader = SERVER / "build/next/brzxn"
        inputs = [SERVER / name for name in (
            "brzx_loader.asm", "brzxn_loader.asm", "next_send_host.asm",
            "send_endpoint.inc", "send_host_store.inc", "payload_layout.inc",
            "next_send_dialog.asm", "next_send_runtime.asm")]
        if not loader.exists() or any(p.stat().st_mtime > loader.stat().st_mtime for p in inputs):
            raise AssertionError("Missing/stale Next loader: run make -C server next-poc")

    def test_quoted_path_uses_the_saved_host_and_port(self):
        for saved in (b"192.168.0.211 7000", b"192.168.0.211 7000\r\n"):
            cpu = NextLoaderCpu({CFG: saved})
            self.assertFalse(cpu.remember(b'-fast  -SeNd  "My file.tap"'))
            self.assertEqual(
                cpu.line(), b'-fast  -SeNd  192.168.0.211 7000 "My file.tap"'
            )
            self.assertEqual(cpu.esx_calls, [OPEN, READ, CLOSE])
            self.assertEqual(
                payload_parse(cpu.line().replace(b"SeNd", b"send")),
                (b"192.168.0.211", b"7000", b"My file.tap"),
            )

    def test_single_unambiguous_source_reuses_the_saved_endpoint(self):
        for source in (b".", b"..", b"*.tap", b"file?.bin", b"GAMES/ONE",
                       b"./ONE", b"../GAMES", b"/GAMES", b"GAMES\\ONE"):
            with self.subTest(source=source):
                cpu = NextLoaderCpu({CFG: b"pc.lan 7000"})
                self.assertFalse(cpu.remember(b"-send " + source + b"  "))
                self.assertEqual(cpu.line(), b"-send pc.lan 7000 " + source + b"  ")
                self.assertNotIn(WRITE, cpu.esx_calls)

    def test_ambiguous_names_and_explicit_hosts_keep_the_legacy_convention(self):
        for args, saved in ((b"NAME", b"NAME"), (b"1942", b"1942"),
                            (b"pc *.tap", b"pc")):
            with self.subTest(args=args):
                cpu = NextLoaderCpu({CFG: b"old"})
                cpu.remember(b"-send " + args)
                self.assertEqual(cpu.files[CFG], saved)
        for args in (b"-pc ONE", b".pc ONE"):
            with self.subTest(args=args):
                cpu = NextLoaderCpu({CFG: b"old"})
                self.assertFalse(cpu.remember(b"-send " + args))
                self.assertEqual(cpu.line(), b"-send " + args)
                self.assertEqual(cpu.files[CFG], b"old")

    def test_malformed_saved_endpoint_is_never_spliced(self):
        for saved in (b"", b" ", b" 7000", b"-bad", b".bad", b"bad@host", b"pc 0", b"pc 65536",
                      b"pc 123456", b"pc 7000 extra", b"a" * 128,
                      b"a" * 127 + b" 65535x"):
            for source in (b'"ONE"', b"*.tap", b"."):
                with self.subTest(saved=saved, source=source):
                    cpu = NextLoaderCpu({CFG: saved})
                    line = b"-send " + source
                    self.assertFalse(cpu.remember(line))
                    self.assertEqual(cpu.line(), line)
                    self.assertEqual(cpu.files[CFG], saved)

    def test_maximum_endpoint_with_crlf_is_accepted(self):
        saved = b"a" * 127 + b" 65535"
        cpu = NextLoaderCpu({CFG: saved + b"\r\n"})
        cpu.remember(b'-send "ONE"')
        self.assertEqual(cpu.line(), b'-send ' + saved + b' "ONE"')

    def test_the_browser_line_without_saved_host_can_cancel_setup(self):
        cpu = NextLoaderCpu()
        self.assertTrue(cpu.remember(b'-send "|"'))
        self.assertEqual(cpu.line(), b'-send "|"')
        self.assertEqual(cpu.esx_calls, [OPEN, OPEN])
        self.assertIsNone(payload_parse(cpu.line()))

    def test_typed_host_and_port_are_saved_and_the_line_is_kept(self):
        for line, saved in (
            (b'-send 192.168.0.211 "GAME.TAP"', b"192.168.0.211"),
            (b'-send  pc.lan   7000   "A B/"', b"pc.lan   7000"),
            (b"-send 10.0.0.1 1942", b"10.0.0.1"),
            (b'-fast -SeNd PC-1.lan 1 "A B.tap"', b"PC-1.lan 1"),
            (b'-send PC-1.lan 65535 "A B.tap"', b"PC-1.lan 65535"),
            (b'-send ' + b'a' * 127 + b' "A B.tap"', b'a' * 127),
            (b'-send ' + b'a' * 127 + b' 65535 "A B.tap"',
             b'a' * 127 + b' 65535'),
            (b"-send pc.lan 65536", b"pc.lan"),  # final numeric token is a path
        ):
            with self.subTest(line=line):
                cpu = NextLoaderCpu({CFG: b"old"})
                self.assertFalse(cpu.remember(line))
                self.assertEqual(cpu.line(), line)
                self.assertEqual(cpu.files[CFG], saved)

    def test_a_failed_save_still_sends(self):
        cpu = NextLoaderCpu(writable=False)
        self.assertFalse(cpu.remember(b'-send 192.168.0.211 "GAME.TAP"'))
        self.assertEqual(cpu.esx_calls, [OPEN])

    def test_invalid_host_or_port_never_replaces_the_saved_computer(self):
        saved = b"old-pc.lan 7000"
        for args in (b"-bad", b".bad", b"bad@host", b"bad_host", b"a" * 128,
                     b'-bad "game.tap"', b'.bad "game.tap"',
                     b'bad@host "game.tap"', b'bad_host "game.tap"',
                     b'a' * 128 + b' "game.tap"',
                     b'pc 65536 "game.tap"', b'pc 99999 "game.tap"',
                     b'pc 0 "game.tap"', b'pc 123456 "game.tap"'):
            with self.subTest(args=args):
                cpu = NextLoaderCpu({CFG: saved})
                cpu.enter(b"-fast -SeNd " + args)
                self.assertEqual(cpu.files[CFG], saved)
                self.assertNotIn(WRITE, cpu.esx_calls)
                self.assertNotIn(b"BRZXN host saved:", bytes(cpu.printed))
                # A later browser action still reaches the previous computer.
                cpu.enter(b'-send "|"')
                self.assertEqual(payload_parse(cpu.line()),
                                 (b"OLD-PC.LAN", b"7000", b"|"))

    def test_failed_write_or_close_is_not_reported_saved(self):
        for failure in ({"write_count": 2}, {"write_error": True},
                        {"close_error": True}):
            with self.subTest(failure=failure):
                cpu = NextLoaderCpu(**failure)
                cpu.enter(b"-send pc.lan")
                self.assertIn(b"BRZXN host not saved: pc.lan\r", bytes(cpu.printed))
                self.assertEqual(cpu.esx_calls, [OPEN, WRITE, CLOSE])
                self.assertEqual(cpu.esx_closed, [5])
                cpu = NextLoaderCpu(**failure)
                cpu.enter(b'-fast -send pc.lan 65535 "A B.tap"')
                self.assertEqual(cpu.pc, cpu.addr("open_payload"))
                self.assertEqual(cpu.line(), b'-fast -send pc.lan 65535 "A B.tap"')
                self.assertEqual(cpu.esx_calls, [OPEN, WRITE, CLOSE])

    def test_failed_save_preserves_the_previous_browser_computer(self):
        for prior in (None, b"old-pc.lan 7000"):
            for failure in ({"write_count": 2}, {"write_error": True},
                            {"close_error": True}):
                with self.subTest(prior=prior, failure=failure):
                    files = {} if prior is None else {CFG: prior}
                    cpu = NextLoaderCpu(files, **failure)
                    cpu.enter(b"-send new-pc.lan")
                    self.assertEqual(cpu.files.get(CFG), prior)
                    cpu.enter(b'-send "|"')
                    self.assertEqual(payload_parse(cpu.line()),
                                     None if prior is None else
                                     (b"OLD-PC.LAN", b"7000", b"|"))

    def test_promotion_failure_retains_or_recovers_the_previous_computer(self):
        for failures in (((CFG, BACKUP),), ((PENDING, CFG),),
                         ((PENDING, CFG), (BACKUP, CFG))):
            with self.subTest(failures=failures):
                cpu = NextLoaderCpu({CFG: b"old-pc.lan 7000"}, rename_fail=failures)
                cpu.enter(b"-send new-pc.lan")
                self.assertIn(b"BRZXN host not saved:", bytes(cpu.printed))
                cpu.enter(b'-send "|"')
                self.assertEqual(payload_parse(cpu.line()),
                                 (b"OLD-PC.LAN", b"7000", b"|"))

    def test_stale_backup_is_replaced_only_with_a_closable_current_config(self):
        cpu = NextLoaderCpu({CFG: b"old-pc.lan", BACKUP: b"older-pc.lan"})
        cpu.enter(b"-send new-pc.lan")
        self.assertEqual(cpu.files[CFG], b"new-pc.lan")
        self.assertNotIn(BACKUP, cpu.files)
        cpu = NextLoaderCpu({CFG: b"old-pc.lan", BACKUP: b"older-pc.lan"},
                            unlink_error=True)
        cpu.enter(b"-send new-pc.lan")
        self.assertIn(b"BRZXN host not saved:", bytes(cpu.printed))
        self.assertEqual(cpu.files[CFG], b"old-pc.lan")
        cpu = NextLoaderCpu({CFG: b"old-pc.lan", BACKUP: b"older-pc.lan"},
                            close_error_at=2)
        cpu.enter(b"-send new-pc.lan")
        self.assertIn(b"BRZXN host not saved:", bytes(cpu.printed))
        self.assertEqual(cpu.files[CFG], b"old-pc.lan")
        self.assertEqual(cpu.files[BACKUP], b"older-pc.lan")
        self.assertNotIn(UNLINK, cpu.esx_calls)

    def test_removing_config_after_a_success_forgets_the_computer(self):
        cpu = NextLoaderCpu({CFG: b"old-pc.lan"})
        cpu.enter(b"-send new-pc.lan")
        self.assertEqual(cpu.files[CFG], b"new-pc.lan")
        self.assertNotIn(BACKUP, cpu.files)
        del cpu.files[CFG]
        cpu.enter(b'-send "|"')
        self.assertIsNone(payload_parse(cpu.line()))

    def test_config_io_error_never_falls_back_to_a_different_computer(self):
        cpu = NextLoaderCpu({CFG: b"current-pc.lan", BACKUP: b"older-pc.lan"},
                            open_errors={CFG: 8})
        cpu.enter(b"-send new-pc.lan")
        self.assertIn(b"BRZXN host not saved:", bytes(cpu.printed))
        self.assertEqual(cpu.files[CFG], b"current-pc.lan")
        self.assertEqual(cpu.files[BACKUP], b"older-pc.lan")
        self.assertNotIn(RENAME, cpu.esx_calls)
        cpu.enter(b'-send "|"')
        self.assertIsNone(payload_parse(cpu.line()))
        self.assertNotIn(BACKUP, cpu.opened_paths)

    def test_a_payload_started_from_its_backup_is_put_back_in_place(self):
        for files in ({}, {"/DOT/BRZXN.BIN": b"bad"}):
            with self.subTest(files=files):
                cpu = NextLoaderCpu(files | {"/DOT/BRZXN.BAK": b"good"})
                cpu.write("backup_mode", 1)
                cpu.r[7] = 1
                self.assertIsNone(cpu.run("repair_backup"))
                self.assertEqual(cpu.files, {"/DOT/BRZXN.BIN": b"good"})
                self.assertEqual(cpu.default, "D")

    def test_saved_host_read_keeps_its_count_and_error_across_close(self):
        cpu = NextLoaderCpu({CFG: b"old-pc.lan 65535"})
        cpu.enter(b'-send "A B.tap"')
        self.assertEqual(payload_parse(cpu.line()),
                         (b"OLD-PC.LAN", b"65535", b"A B.tap"))
        cpu = NextLoaderCpu({CFG: b"old-pc.lan"}, read_error=True)
        cpu.enter(b'-send "A B.tap"')
        self.assertEqual(cpu.line(), b'-send "A B.tap"')
        self.assertEqual(cpu.esx_calls, [OPEN, READ, CLOSE])

    def test_host_alone_is_saved_without_loading_the_payload(self):
        for host in (b"192.168.0.211", b"a" * 127):
            for writable, word in ((True, b"saved"), (False, b"not saved")):
                cpu = NextLoaderCpu(writable=writable)
                cpu.enter(b"-send " + host + b"  ")
                self.assertNotEqual(cpu.pc, cpu.addr("open_payload"))
                self.assertIn(
                    b"BRZXN host " + word + b": " + host + b"\r", bytes(cpu.printed)
                )
                self.assertEqual(cpu.files.get(CFG), host if writable else None)

    def test_other_arguments_touch_no_file(self):
        for line in (b"", b"6144 /games", b"-fast", b"-paired 7000 /games", b"./-dir", b"!", b"-send"):
            with self.subTest(line=line):
                cpu = NextLoaderCpu({CFG: b"10.0.0.1"})
                self.assertFalse(cpu.remember(line))
                self.assertEqual(cpu.line(), line)
                self.assertEqual(cpu.esx_calls, [])

    def test_unknown_dash_options_are_rejected_before_opening_payload(self):
        for line in (b"-sned", b"-sender x", b"--send", b"-fast -foo", b"6144 -sned", b"-"):
            with self.subTest(line=line):
                cpu = NextLoaderCpu({CFG: b"10.0.0.1"})
                cpu.mem[0x6000:0x6001 + len(line)] = line + b"\r"
                cpu.pair(2, 0x6000)
                self.assertIsNone(cpu.run("text", ("open_payload",)))
                self.assertIn(b"Unknown option", bytes(cpu.printed))
                self.assertEqual(cpu.esx_calls, [])
                self.assertEqual(cpu.files[CFG], b"10.0.0.1")

    def test_a_line_that_would_overflow_is_refused_unchanged(self):
        line = b'-send "' + b"a" * 485 + b'"'  # one byte past the 511-byte buffer
        cpu = NextLoaderCpu({CFG: b"192.168.0.211 7000"})
        self.assertTrue(cpu.remember(line))
        self.assertEqual(cpu.pair(2), cpu.addr("msg_args_long"))
        self.assertEqual(cpu.line(), line)
        fits = b'-send "' + b"a" * 484 + b'"'
        self.assertFalse(cpu.remember(fits))
        self.assertEqual(len(cpu.line()), 511)


if __name__ == "__main__":
    unittest.main()
