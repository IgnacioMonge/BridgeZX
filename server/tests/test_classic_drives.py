"""Mounted drives on Classic: one card, two cards, and the D key while waiting.

The built brzx.bin runs on the CPU model; esxDOS is a list of drives in the
format M_DRIVEINFO returned from esxDOS 0.8.9 with two cards.
"""

import unittest

from test_sender_execution import SERVER, SenderCpu

GB = 1 << 21  # 512-byte sectors
HD0 = (0x40, 8 * GB, b"FAT32", b"SYSTEM")
HD1 = (0x41, 64 * GB, b"FAT32", b"")
HD2 = (0x42, 32 * GB, b"FAT16", b"THIRD CARD")
VIRTUAL = (0x40, 0xFFFFFFFF, b"ZXFAT", b"ESXHandler")


class DriveCpu(SenderCpu):
    def __init__(self, *drives, default=0x40, broken=(), listed=True):
        super().__init__(mode="recv")
        self.drives, self.default, self.broken, self.listed = drives, default, broken, listed
        self.asked, self.files, self.held, self.sizes = [], [], 0, {d[0]: d[1] for d in drives}
        self.input = self.keys
        for name in ("drawDiskUsage", "UI.QueueDrawListeningStatus", "Display.showStatus"):
            self.hook(name)

    def keys(self, port):
        assert port >> 8 == 0xFD
        return 0xFF - 4 * (self.held > 0)

    def step(self):
        op, call = self.mem[self.pc : self.pc + 2]
        if op == 0x76:  # HALT: the next frame
            self.pc += 1
            self.held -= 1
        elif op == 0xCF:
            assert self.iy == 0x5C3A
            self.pc += 2
            self.f = 0
            self.esx(call)
        else:
            super().step()

    def esx(self, call):
        if call == 0x8A:  # M_DRIVEINFO
            if not self.listed:
                self.f = 1
                return
            at = self.ix
            for drive, size, kind, label in self.drives:
                entry = bytes((drive, 0x90, 2)) + size.to_bytes(4, "little")
                entry += kind + b"\0" + label + b"\0"
                self.mem[at : at + len(entry)] = entry
                at += len(entry)
            self.r[7] = len(self.drives)
        elif call == 0x89:  # M_GETSETDRV
            if self.r[7]:
                self.default = self.r[7]
                self.asked.append(self.default)
            self.r[7] = self.default
            self.r[:6] = [0xA5] * 6  # nothing else is promised
        elif call == 0xB1:  # F_GETFREE
            assert self.r[7] == ord("*")
            free = self.sizes[self.default] // 2
            self.pair(0, free >> 16)
            self.pair(1, free & 0xFFFF)
        elif call == 0xA8:  # F_GETCWD
            assert self.r[7] == self.default
            if self.default in self.broken:
                self.f, self.r[7] = 1, 11
            else:
                self.mem[self.ix : self.ix + 2] = b"/\0"
        else:
            raise AssertionError(f"unexpected esxDOS call {call:02x}")

    def query(self):
        assert self.run("EsxDOS.queryDiskUsage") is None
        return self.read("EsxDOS.disk_others") > 0, self.read("EsxDOS.disk_total", 4)

    def press(self):
        self.held = 5
        self.run("UI.ChangeDrive")
        assert self.held < 0, "one frame more after the release"
        return self.default, self.shown()

    def shown(self):
        start = self.addr("msg_disk_prefix")
        return bytes(self.mem[start : self.mem.index(0, start)]).decode()


@unittest.skipUnless((SERVER / "build/brzx.bin").exists(), "Build it first: make -C server brzx")
class ClassicDrives(unittest.TestCase):
    def test_the_bar_shows_the_active_card(self):
        for drives, default, expected in (
            ((HD0,), 0x40, (False, 8 * GB)),
            ((HD0, HD1), 0x40, (True, 8 * GB)),
            ((HD0, HD1), 0x41, (True, 64 * GB)),
            ((HD0, HD1, HD2), 0x41, (True, 64 * GB)),
            ((HD0, HD1, HD2), 0x42, (True, 32 * GB)),
            ((HD0,), 0x68, (False, 8 * GB)),  # a default drive that is not listed
        ):
            with self.subTest(drives=len(drives), default=default):
                cpu = DriveCpu(*drives, default=default)
                cpu.sizes.setdefault(default, 0)
                self.assertEqual(cpu.query(), expected)

    def test_the_virtual_card_of_zesarux_has_no_size_and_no_key(self):
        cpu = DriveCpu(VIRTUAL)
        self.assertEqual(cpu.query(), (False, 0))
        self.assertEqual(cpu.read("EsxDOS.disk_virtual"), 1)
        self.assertEqual(cpu.read("EsxDOS.disk_have_free"), 0)

    def test_without_a_drive_list_nothing_is_shown_or_changed(self):
        cpu = DriveCpu(HD0, HD1, listed=False)
        self.assertEqual(cpu.query(), (False, 0))
        cpu.run("UI.ChangeDrive")
        self.assertEqual(cpu.asked, [])
        cpu.run("EsxDOS.homeDrive")
        self.assertEqual((cpu.default, cpu.asked), (0x40, []))

    def test_one_card_ignores_the_key(self):
        cpu = DriveCpu(HD0)
        cpu.query()
        cpu.run("UI.ChangeDrive")
        self.assertEqual(cpu.asked, [])

    def test_the_key_walks_every_card_and_comes_back(self):
        for start in (0x40, 0x41):
            with self.subTest(start=start):
                cpu = DriveCpu(HD0, HD1, HD2, default=start)
                cpu.query()
                for step in range(1, 5):
                    drive = 0x40 + (start - 0x40 + step) % 3
                    self.assertEqual(cpu.press(), (drive, f"hd{drive - 0x40} "))
                    self.assertEqual(cpu.read("EsxDOS.disk_total", 4), cpu.sizes[drive])
                    self.assertEqual(cpu.read("EsxDOS.disk_free", 4), cpu.sizes[drive] // 2)

    def test_an_unreadable_card_is_passed_over(self):
        cpu = DriveCpu(HD0, HD1, HD2, broken=(0x41,))
        cpu.query()
        self.assertEqual(cpu.press(), (0x42, "hd2 "))
        cpu = DriveCpu(HD0, HD1, broken=(0x41,))
        cpu.query()
        self.assertEqual(cpu.press(), (0x40, "hd0 "))
        self.assertEqual(cpu.read("EsxDOS.disk_total", 4), 8 * GB)

    def test_home_is_the_drive_of_the_start(self):
        for start in (0x40, 0x41):
            for presses in range(3):
                with self.subTest(start=start, presses=presses):
                    cpu = DriveCpu(HD0, HD1, default=start)
                    cpu.query()
                    for _ in range(presses):
                        cpu.press()
                    cpu.run("EsxDOS.homeDrive")
                    self.assertEqual(cpu.default, start)

    def manifest(self, name, *, total_manifests=1, batch_total=1, active=0, truncate_to=None):
        """Parse a manifest with hd1 active; the drive it leaves."""
        cpu = DriveCpu(HD0, HD1)
        cpu.query()
        cpu.press()
        at = cpu.addr("queue_buf")
        cpu.mem[at : at + 6] = bytes((*b"BRXQ\x03", batch_total))
        cpu.mem[at + 32 : at + 34] = total_manifests.to_bytes(2, "little")
        entry = at + cpu.addr("Wifi.QUEUE_MANIFEST_HEADER_BYTES")
        cpu.mem[entry] = 1
        cpu.mem[entry + 1 : entry + 7] = b"   1 B"
        name_at = entry + cpu.addr("Wifi.QUEUE_MANIFEST_NAME_LEN_OFF")
        cpu.mem[name_at : name_at + 1 + len(name)] = bytes((len(name),)) + name
        end = name_at + 1 + len(name) if truncate_to is None else at + truncate_to
        cpu.write("Wifi.manifest_ptr", end, 2)
        cpu.write("Wifi.batch_total", batch_total)
        cpu.write("Wifi.operation_state_active", active)
        cpu.run("Wifi.QueueLoadManifest", ("EsxDOS.buildPathBuf",))
        return cpu

    def test_only_the_new_loader_of_an_update_goes_home(self):
        for name, kw, drive in (
            (b"BRZX.LDR", {}, 0x40),
            (b"GAME.TAP", {}, 0x41),
            (b"BRZX.TAP", {}, 0x41),
            (b"BRZX.LDR.BAK", {}, 0x41),
            (b"BRZX.LDR", {"truncate_to": 40}, 0x41),
            (b"BRZX.LDR", {"batch_total": 2}, 0x41),
            (b"BRZX.LDR", {"total_manifests": 2}, 0x41),
            (b"BRZX.LDR", {"active": 1}, 0x41),
        ):
            with self.subTest(name=name, kw=kw):
                cpu = self.manifest(name, **kw)
                self.assertEqual((cpu.default, cpu.shown()), (drive, f"hd{drive - 0x40} "))
                self.assertEqual(cpu.read("EsxDOS.disk_total", 4), cpu.sizes[drive])

    def test_many_drives_in_driveinfo_do_not_overflow_dir_buffer(self):
        # Z80-08: 10 drives (>200 bytes) must stay clear of dir_buffer (#7E00).
        many = tuple(
            (0x40 + i, (i + 1) * GB, b"FAT32", f"VOLUME_{i:02d}".encode())
            for i in range(10)
        )
        cpu = DriveCpu(*many, default=0x45)
        dir_at = cpu.addr("EsxDOS.dir_buffer")
        sentinel = b"/GAMES/KEEP_ME\0"
        cpu.mem[dir_at : dir_at + len(sentinel)] = sentinel
        self.assertEqual(cpu.query(), (True, 6 * GB))
        self.assertEqual(bytes(cpu.mem[dir_at : dir_at + len(sentinel)]), sentinel)

    def test_change_drive_terminates_when_every_card_fails(self):
        # Z80-11: bounded retry loop must not hang if all cards fail F_GETCWD/M_DRIVEINFO.
        cpu = DriveCpu(HD0, HD1, HD2)
        cpu.query()
        cpu.broken = (0x40, 0x41, 0x42)
        cpu.held = 0
        self.assertIsNone(cpu.run("UI.ChangeDrive", limit=200000))

    def test_manifest_rejects_nul_in_display_size(self):
        # Embedded 0x00 in the 6-byte display size field must be rejected.
        cpu = DriveCpu(HD0, HD1)
        cpu.query()
        at = cpu.addr("queue_buf")
        cpu.mem[at : at + 6] = b"BRXQ\x03\x01"
        cpu.mem[at + 32 : at + 34] = (1).to_bytes(2, "little")
        entry = at + cpu.addr("Wifi.QUEUE_MANIFEST_HEADER_BYTES")
        cpu.mem[entry] = 1
        cpu.mem[entry + 1 : entry + 7] = b" 12\x00KB"
        name_at = entry + cpu.addr("Wifi.QUEUE_MANIFEST_NAME_LEN_OFF")
        cpu.mem[name_at : name_at + 9] = b"\x08GAME.TAP"
        cpu.write("Wifi.manifest_ptr", name_at + 9, 2)
        cpu.write("Wifi.batch_total", 1)
        cpu.run("Wifi.QueueLoadManifest")
        self.assertTrue(cpu.f & 1)

    def test_an_update_and_the_exit_go_home(self):
        for entry, stop in (("consumeChunk.p3_update_idle", "consumeChunk.p3_not_upd"),
                            ("ExitToBasic.return", "ReturnToBasic")):
            with self.subTest(entry=entry):
                cpu = DriveCpu(HD0, HD1)
                cpu.query()
                cpu.press()
                cpu.write("Wifi.batch_total", 1)
                cpu.write("caller_sp", 0xFF02, 2)
                self.assertEqual(cpu.run("Wifi." + entry, ("Wifi." + stop if "." in stop else stop,)),
                                 "Wifi." + stop if "." in stop else stop)
                self.assertEqual(cpu.default, 0x40)


if __name__ == "__main__":
    unittest.main()
