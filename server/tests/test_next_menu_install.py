"""Execute BRZXMENU with a filesystem and documented NextZXOS API stubs.

No ROM, SD-card, keyboard or timing emulation is claimed. Build first:
  cd server/build/next
  sjasmplus --nologo --sym=brzxmenu.sym ../../next_menu_install.asm
"""

import re
import unittest
from pathlib import Path

from z80_control import Cpu


SERVER = Path(__file__).resolve().parents[1]
STEM = SERVER / "build/next/brzxmenu"
SOURCE = SERVER / "next_menu_install.asm"
CFG = "/NEXTZXOS/enBrowsext.cfg"
STAGE = "/NEXTZXOS/enBrowsext.brzx-new"
BACKUP = "/NEXTZXOS/enBrowsext.brzx-bak"
PREVIOUS = "/NEXTZXOS/enBrowsext.brzx-prev"
SEND = b'seNd to PC::<.brzxn -send "|"'
SELECT = b'Filter...:d:<.brzxn -select "|"'
RECORDS = SEND + b"\r\n" + SELECT + b"\r\n"
VERSION, OPEN, CLOSE, READ, WRITE, UNLINK, RENAME = (
    0x88, 0x9A, 0x9B, 0x9D, 0x9E, 0xAD, 0xB0
)
GETSETDRV = 0x89


class MenuCpu(Cpu):
    default = "D"  # the user's drive need not be the system one

    def __init__(self, files=None, *, language="en", supported=True, version=0x0209,
                 failures=(), short_write=False, corrupt_stage=False,
                 close_error_at=None, directory=True, read_chunk=None):
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                STEM.with_suffix(".sym").read_text(), re.M
            )
        }
        self.mem = bytearray(b"\xa5" * 65536)
        binary = STEM.read_bytes()
        self.mem[0x2000:0x2000 + len(binary)] = binary
        self.r, self.alt = [0] * 8, [0] * 6
        self.ix, self.iy, self.sp = 0x1234, 0x5678, 0xFB00
        self.f = self.pc = self.steps = 0
        self.hooks = {}
        self.input, self.output = lambda port: 0xFF, lambda port, value: None
        self.files = dict(files or {})
        self.language, self.supported = language, supported
        self.version = version
        self.failures = set(failures)
        self.short_write, self.corrupt_stage = short_write, corrupt_stage
        self.close_error_at, self.directory = close_error_at, directory
        self.read_chunk = read_chunk
        self.path, self.position, self.closes = None, 0, 0
        self.calls, self.printed = [], bytearray()

    def string(self, address):
        return bytes(self.mem[address:]).split(b"\0", 1)[0].decode("ascii")

    def fail(self, code=8):
        self.r[7], self.f = code, 1

    def step(self):
        opcode = self.mem[self.pc]
        if opcode in (0xDD, 0xFD):
            register = "ix" if opcode == 0xDD else "iy"
            operation = self.mem[self.pc + 1]
            self.pc += 2
            if operation == 0x21:
                setattr(self, register, self.word())
            elif operation == 0xE5:
                self.push(getattr(self, register))
            elif operation == 0xE1:
                setattr(self, register, self.pop())
            else:
                raise AssertionError(f"unexpected indexed instruction {operation:02x}")
            return
        if opcode == 0xD7:
            assert self.iy == 0x5C3A
            self.pc += 1
            self.printed.append(self.r[7])
            return
        if opcode != 0xCF:
            return super().step()
        function = self.mem[self.pc + 1]
        self.pc += 2
        assert self.iy == 0x5C3A
        self.iy = 0xDEAD             # each API call must restore ROM's IY
        self.f = 0
        if function == VERSION:
            self.calls.append((function, None))
            if not self.supported:
                return self.fail(14)
            self.pair(0, ord("N") * 256 + ord("X"))
            self.pair(1, self.version)
            self.pair(2, ord(self.language[0]) + ord(self.language[1]) * 256)
            self.r[7] = 0
            return
        if function == GETSETDRV:
            if self.r[7]:
                self.default = chr(65 + (self.r[7] >> 3))
            self.r[7] = ord(self.default) - 65 << 3
            for pair in range(3):
                self.pair(pair, 0xBAD)
            return
        path = self.string(self.ix) if function in (OPEN, UNLINK, RENAME) else self.path
        self.calls.append((function, path))
        if (function, path) in self.failures:
            return self.fail()
        if function in (OPEN, UNLINK):
            assert self.r[7] == ord("$")  # boot drive, never current drive
        if function == OPEN:
            assert self.ix == self.pair(2)
            mode = self.r[0]
            if mode == 1:
                if path not in self.files:
                    return self.fail(5)
            else:
                assert mode == 6, "installer must never truncate an existing file"
                if not self.directory:
                    return self.fail(5)
                if path in self.files:
                    return self.fail(7)
                self.files[path] = b""
            self.path, self.position, self.r[7] = path, 0, 9
        elif function == READ:
            assert self.ix == self.pair(2) and self.r[7] == 9
            count = self.pair(0)
            if self.read_chunk is not None:
                count = min(count, self.read_chunk)
            data = self.files[path][self.position:self.position + count]
            if self.corrupt_stage and path.endswith("brzx-new") and data:
                data = bytes((data[0] ^ 1,)) + data[1:]
            self.mem[self.ix:self.ix + len(data)] = data
            self.position += len(data)
            self.pair(0, len(data))
            self.pair(1, len(data))  # documented DE count and HL following read
            self.pair(2, self.ix + len(data))
        elif function == WRITE:
            assert self.ix == self.pair(2) and self.r[7] == 9
            count = self.pair(0) - int(self.short_write)
            self.files[path] += bytes(self.mem[self.ix:self.ix + count])
            self.pair(0, count)
        elif function == CLOSE:
            assert self.r[7] == 9
            self.closes += 1
            self.pair(0, 0xBAD)     # returned READ/WRITE count must survive CLOSE
            if self.closes == self.close_error_at:
                return self.fail()
        elif function == UNLINK:
            if path not in self.files:
                return self.fail(5)
            del self.files[path]
        elif function == RENAME:
            destination = self.string(self.pair(1))
            # NextZXOS 2.06 renames nothing off the default drive.
            assert (self.default, self.r[7]) == ("C", ord("*"))
            assert ":" not in path + destination
            if ((RENAME, path, destination) in self.failures or
                    path not in self.files or destination in self.files):
                return self.fail()
            self.files[destination] = self.files.pop(path)
        else:
            raise AssertionError(f"unexpected API function {function:02x}")

    def install(self):
        # Dirt outside dot-command RAM detects accidentally borrowed BASIC RAM.
        before_low = bytes(self.mem[:0x2000])
        before_high = bytes(self.mem[0x3C00:0xF000])
        self.run("start", limit=1000000)
        assert (self.ix, self.iy, self.sp) == (0x1234, 0x5678, 0xFB00)
        assert self.default == "D"
        assert bytes(self.mem[:0x2000]) == before_low
        assert bytes(self.mem[0x3C00:0xF000]) == before_high
        return bytes(self.printed)


class TestNextMenuInstall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not STEM.exists() or SOURCE.stat().st_mtime > STEM.stat().st_mtime:
            raise AssertionError("Missing/stale BRZXMENU: build next_menu_install.asm first")

    def test_published_example_and_binary_use_the_exact_agreed_records(self):
        example = SERVER.parent / "docs/examples/nextzxos-send.cfg"
        self.assertEqual(example.read_bytes().splitlines(), [SEND, SELECT])
        cpu = MenuCpu()
        self.assertEqual(cpu.string(cpu.addr("action_send")).encode(), SEND)
        self.assertEqual(cpu.string(cpu.addr("action_select")).encode(), SELECT)

    def test_exact_actions_and_preservation_of_all_newline_styles(self):
        for original in (b"", b"Edit:f:<.zed \"|\"\r", b"Other::<.other\n",
                         b"#comment\r\n\xffcustom:d:<.app \"|\"\rNoNewline",
                         b"\r\n\n\rOpaque\0bytes\xff\r\n"):
            with self.subTest(original=original):
                cpu = MenuCpu({CFG: original})
                message = cpu.install()
                separator = b"" if not original or original.endswith((b"\r", b"\n")) else b"\r\n"
                self.assertEqual(cpu.files[CFG], original + separator + RECORDS)
                self.assertEqual(cpu.files[BACKUP], original)
                self.assertNotIn(STAGE, cpu.files)
                self.assertIn(b"installed.", message)
                self.assertIn(BACKUP.encode(), message)

    def test_legacy_and_duplicate_commands_are_replaced_without_matching_labels(self):
        untouched = (b'seNd::Unrelated<.other -send "|"\r\n'
                     b'Filter:d:Other<.brzxn -selected "|"\n'
                     b'#old<.brzxn -send "|"\r'
                     b' \t#old<.brzxn -send "|"\r'
                     b';old<.brzxn -select "|"\n'
                     b'Send game::<.brzxn -send "fixed.tap"\r\n'
                     b'Send all::<.brzxn -send "*"\r\n'
                     b'Keep::<.brzxnsomething "|"\r\n')
        old = (b'Old::To PC<.BRZXN\t-SEND 192.168.0.2 "|"\r'
               b'Old:d:Selected<.brzxn -select "|"\n'
               b'Previous::<.brzxns "|"\r\n')
        cpu = MenuCpu({CFG: untouched + old + RECORDS + RECORDS})
        cpu.install()
        self.assertEqual(cpu.files[CFG], untouched + RECORDS)

    def test_repeated_install_is_byte_identical_and_does_not_write(self):
        cpu = MenuCpu({CFG: b"Stock\n"})
        cpu.install()
        after = dict(cpu.files)
        again = MenuCpu(after)
        self.assertIn(b"already installed", again.install())
        self.assertEqual(again.files, after)
        self.assertFalse(any(call in (WRITE, UNLINK, RENAME) for call, _ in again.calls))

    def test_old_prompt_records_migrate_once_to_actions_without_confirmation(self):
        for language, prior in (
            (
                "en",
                b'seNd::Send to computer<.brzxn -send "|"\r\n'
                b'Filter:d:Selective send...<.brzxn -select "|"\r\n',
            ),
            (
                "es",
                b'seNd::Enviar al PC<.brzxn -send "|"\r\n'
                b'Filter:d:Envio selectivo...<.brzxn -select "|"\r\n',
            ),
        ):
            with self.subTest(language=language):
                target = CFG.replace("enBrowsext", language + "Browsext")
                cpu = MenuCpu({target: b"Stock\n" + prior}, language=language)
                cpu.install()
                self.assertEqual(cpu.files[target], b"Stock\n" + RECORDS)
                again = MenuCpu(cpu.files, language=language)
                self.assertIn(b"already installed", again.install())
                self.assertEqual(again.files, cpu.files)

    def test_existing_exact_records_keep_their_location_and_line_endings(self):
        original = SEND + b"\nStock\r" + SELECT
        cpu = MenuCpu({CFG: original})
        cpu.install()
        self.assertEqual(cpu.files, {CFG: original})

    def test_installed_spanish_actions_upgrade_once_in_the_active_menu(self):
        target = CFG.replace("enBrowsext", "esBrowsext")
        stock = b'Editar:f:<.zed "|"\n'
        original = (
            stock + b'eNviar a PC::<.brzxn -send "|"\r\n'
            b'Selectivo...:d:<.brzxn -select "|"\r\n'
        )
        cpu = MenuCpu({CFG: b"English stock\r\n", target: original}, language="es")
        self.assertIn(b"BridgeZX browser actions installed.", cpu.install())
        self.assertEqual(cpu.files[target], stock + RECORDS)
        self.assertEqual(cpu.files[target.replace(".cfg", ".brzx-bak")], original)
        self.assertEqual(cpu.files[CFG], b"English stock\r\n")
        again = MenuCpu(cpu.files, language="es")
        self.assertIn(b"already installed", again.install())
        self.assertEqual(again.files, cpu.files)

    def test_missing_active_uses_english_as_base_without_modifying_it(self):
        original = b"Edited English stock\r\n"
        target = CFG.replace("enBrowsext", "esBrowsext")
        cpu = MenuCpu({CFG: original}, language="es")
        self.assertIn(b"English file remains unchanged", cpu.install())
        self.assertEqual(cpu.files[CFG], original)
        self.assertEqual(cpu.files[target], original + RECORDS)

    def test_missing_active_creates_file_when_english_already_has_actions(self):
        english = b"Stock\r\n" + RECORDS
        target = CFG.replace("enBrowsext", "esBrowsext")
        cpu = MenuCpu({CFG: english}, language="es")
        self.assertIn(b"BridgeZX browser actions installed.", cpu.install())
        self.assertEqual(cpu.files[CFG], english)
        self.assertEqual(cpu.files[target], english)

    def test_new_menu_with_no_existing_language_files(self):
        for language in ("en", "es", "de"):
            with self.subTest(language=language):
                cpu = MenuCpu(language=language)
                cpu.install()
                self.assertEqual(
                    cpu.files,
                    {CFG.replace("enBrowsext", language + "Browsext"): RECORDS},
                )

    def test_invalid_or_unsupported_os_never_opens_files(self):
        for options in ({"supported": False}, {"language": "e\x00"}, {"language": "EN"}):
            with self.subTest(options=options):
                cpu = MenuCpu({CFG: b"Stock"}, **options)
                self.assertIn(b"Needs NextZXOS", cpu.install())
                self.assertEqual(cpu.calls, [(VERSION, None)])
                self.assertEqual(cpu.files, {CFG: b"Stock"})

    def test_pre_207_nextzxos_reports_requirement_without_touching_card(self):
        for version in (0x0194, 0x0200, 0x0206):
            with self.subTest(version=version):
                original = {CFG: b"Stock", BACKUP: b"Original", STAGE: b"Pending"}
                cpu = MenuCpu(original, version=version)
                self.assertIn(b"need NextZXOS 2.07 or newer", cpu.install())
                self.assertEqual(cpu.calls, [(VERSION, None)])
                self.assertEqual(cpu.files, original)

    def test_207_and_later_bcd_versions_install(self):
        for version in (0x0207, 0x0209, 0x0210, 0x0300, 0x1000):
            with self.subTest(version=version):
                cpu = MenuCpu(version=version)
                self.assertIn(b"actions installed.", cpu.install())
                self.assertEqual(cpu.files, {CFG: RECORDS})

    def test_size_bound_is_safe_and_accepts_exact_limit(self):
        stock = b"X" * (4096 - len(RECORDS) - 2)
        cpu = MenuCpu({CFG: stock})
        cpu.install()
        self.assertEqual(cpu.files[CFG], stock + b"\r\n" + RECORDS)
        self.assertEqual(len(cpu.files[CFG]), 4096)
        again = MenuCpu(cpu.files)
        self.assertIn(b"already installed", again.install())
        self.assertEqual(again.files, cpu.files)
        for size in (4096, 4097):
            cpu = MenuCpu({CFG: b"X" * size})
            self.assertIn(b"exceeds 4096", cpu.install())
            self.assertEqual(cpu.files, {CFG: b"X" * size})

    def test_existing_stage_is_never_overwritten(self):
        original = {CFG: b"Stock\r", STAGE: b"Interrupted stage"}
        cpu = MenuCpu(original)
        cpu.install()
        self.assertEqual(cpu.files, original)

    def test_updated_os_menu_installs_again_with_rotating_backups(self):
        cpu = MenuCpu({CFG: b"First stock\r"})
        cpu.install()
        for current, previous in ((b"Second stock\r", b"First stock\r"),
                                  (b"Third stock\r", b"Second stock\r"),
                                  (b"Fourth stock\r", b"Third stock\r")):
            with self.subTest(current=current):
                files = dict(cpu.files)
                files[CFG] = current
                cpu = MenuCpu(files)
                self.assertIn(b"actions installed.", cpu.install())
                self.assertEqual(cpu.files[CFG], current + RECORDS)
                self.assertEqual(cpu.files[BACKUP], current)
                self.assertEqual(cpu.files[PREVIOUS], previous)

    def test_rotation_failures_keep_current_and_previous_originals(self):
        originals = {CFG: b"Latest stock", BACKUP: b"Previous stock", PREVIOUS: b"Older stock"}
        for failure in ((UNLINK, PREVIOUS), (RENAME, BACKUP, PREVIOUS),
                        (RENAME, CFG, BACKUP), (RENAME, STAGE, CFG)):
            with self.subTest(failure=failure):
                cpu = MenuCpu(originals, failures={failure})
                self.assertNotIn(b"actions installed.", cpu.install())
                self.assertEqual(cpu.files[CFG], originals[CFG])
                self.assertIn(originals[BACKUP], cpu.files.values())

    def test_io_write_close_and_verification_failures_preserve_original(self):
        failures = [
            {"failures": {(OPEN, CFG)}},
            {"failures": {(READ, CFG)}},
            {"close_error_at": 1},
            {"failures": {(OPEN, STAGE)}},
            {"failures": {(WRITE, STAGE)}},
            {"short_write": True},
            {"close_error_at": 2},
            {"failures": {(READ, STAGE)}},
            {"close_error_at": 3},
            {"corrupt_stage": True},
            {"failures": {(RENAME, CFG, BACKUP)}},
            {"failures": {(RENAME, STAGE, CFG)}},
        ]
        for options in failures:
            with self.subTest(options=options):
                cpu = MenuCpu({CFG: b"Custom\r\n"}, **options)
                self.assertNotIn(b"actions installed.", cpu.install())
                self.assertEqual(cpu.files[CFG], b"Custom\r\n")

    def test_double_rename_failure_keeps_backup_and_recovers_on_rerun(self):
        cpu = MenuCpu({CFG: b"Custom\r"}, failures={
            (RENAME, STAGE, CFG), (RENAME, BACKUP, CFG)
        })
        self.assertIn(b"original is in backup", cpu.install())
        self.assertNotIn(CFG, cpu.files)
        self.assertNotIn(STAGE, cpu.files)
        self.assertEqual(cpu.files[BACKUP], b"Custom\r")
        recovered = MenuCpu(cpu.files)
        message = recovered.install()
        self.assertIn(b"Recovered original menu", message)
        self.assertIn(b"BridgeZX browser actions installed.", message)
        self.assertEqual(recovered.files[CFG], b"Custom\r" + RECORDS)
        self.assertEqual(recovered.files[BACKUP], b"Custom\r")

    def test_missing_directory_and_real_read_errors_do_not_create_empty_menu(self):
        cpu = MenuCpu(directory=False)
        self.assertIn(b"Cannot create stage", cpu.install())
        self.assertEqual(cpu.files, {})
        for path in (CFG, BACKUP):
            cpu = MenuCpu({CFG: b"Stock"}, failures={(OPEN, path)})
            cpu.install()
            self.assertEqual(cpu.files, {CFG: b"Stock"})

    def test_staged_verification_handles_short_reads(self):
        cpu = MenuCpu({CFG: b"Stock\r"}, read_chunk=7)
        cpu.install()
        self.assertEqual(cpu.files[CFG], b"Stock\r" + RECORDS)

    def test_read_config_handles_short_reads_and_size_bounds(self):
        stock = b"Line::<.app\r\n" * 10
        cpu = MenuCpu({CFG: stock}, read_chunk=7)
        self.assertIn(b"BridgeZX browser actions installed.", cpu.install())
        self.assertEqual(cpu.files[CFG], stock + RECORDS)

        exact = b"X" * (4096 - len(RECORDS) - 2)
        cpu = MenuCpu({CFG: exact}, read_chunk=257)
        self.assertIn(b"BridgeZX browser actions installed.", cpu.install())
        self.assertEqual(cpu.files[CFG], exact + b"\r\n" + RECORDS)

        oversized = b"X" * 4097
        cpu = MenuCpu({CFG: oversized}, read_chunk=257)
        self.assertIn(b"exceeds 4096", cpu.install())
        self.assertEqual(cpu.files, {CFG: oversized})

        cpu = MenuCpu({CFG: stock}, read_chunk=7, failures={(READ, CFG)})
        self.assertIn(b"I/O/verification failed", cpu.install())
        self.assertEqual(cpu.files, {CFG: stock})


if __name__ == "__main__":
    unittest.main()
