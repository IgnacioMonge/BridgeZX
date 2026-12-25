"""SD drives on the Next: one card, two cards, and the D key while waiting.

The built brzxn.bin and its driver page run on the CPU model; NextZXOS is a
table of mapped drives. It proves which drive BridgeZX asks for and shows, not
how NextZXOS maps real cards; experiments/next_emulator.py runs the real one.
"""

import re
import unittest

from test_next_l2_driver import LOADER, PAGE, PageCpu

SYMBOLS = LOADER.with_name("next_l2drv.sym")
GB = 1 << 21  # 512-byte sectors
# Letter to unit. NextZXOS 2.06 gives the FAT partitions of the cards 5 and 6;
# only 4, the RAM disk, and 255, an image, have a documented meaning.
KS2 = {"C": 5, "M": 4}
KS3 = {"C": 5, "D": 6, "M": 4}


class DriveCpu(PageCpu):
    """NextZXOS with `drives` (letter to unit) on cards of `sizes` (by unit)."""

    def __init__(self, drives, default="C", *, sizes={5: 8 * GB, 6: 64 * GB}, broken=""):
        super().__init__(LOADER.read_bytes())
        self.drives, self.default, self.sizes = drives, default, sizes
        self.broken, self.asked, self.shadow = broken, [], [0, 0]
        self.held = 0
        assert self.run("L2.Load") is None and not self.f & 1
        self.calls.clear()
        for name in ("Display.showStatus", "drawDiskUsage", "UI.QueueDrawListeningStatus"):
            self.hook(name)

    def step(self):
        op, nxt = self.mem[self.pc : self.pc + 2]
        if (op, nxt) == (0xDD, 0x22):  # LD (nn),IX
            self.pc += 2
            address = self.word()
            self.mem[address : address + 2] = self.ix.to_bytes(2, "little")
        elif op == 0x76:  # HALT: the next frame
            self.pc += 1
            self.held -= 1
        elif (op, nxt) == (0xDB, 0xFE):  # IN A,(#FE): D is down for `held` frames
            self.pc += 2
            assert self.r[7] == 0xFD
            self.r[7] = 0xFF - 4 * (self.held > 0)
        elif op == 0x08:  # EX AF,AF'
            self.pc += 1
            self.r[7], self.f, *self.shadow = *self.shadow, self.r[7], self.f
        else:
            super().step()

    def esx(self, call):
        assert self.slot2 == 10, "NextZXOS needs bank 5 in slot 2"
        self.f = 0
        assert self.interrupts == (call != 0x94), "off only while +3DOS hides the table"
        if call == 0x89:  # M_GETSETDRV
            if self.r[7]:
                assert self.r[7] & 7
                self.default = chr(65 + (self.r[7] >> 3))
                self.asked.append(self.default)
            self.r[7] = ord(self.default) - 65 << 3
        elif call == 0x94 and self.pair(1) == 0x00F7:  # IDE_DOS_MAPPING
            assert self.r[1] == 7
            letter, text = chr(self.alt[5]), self.alt[0] << 8 | self.alt[1]
            assert 0x4000 <= text and text + 18 <= 0xBFE0
            self.mem[text : text + 18] = b"FAT32".ljust(18)
            self.f = 1 | (0 if letter in self.drives else 0x40)
            self.r[7] = self.drives.get(letter, 0)
        elif call == 0x94 and self.pair(1) == 0x01B4:  # IDE_CAPACITY
            assert self.alt[1] in self.drives.values(), "a unit NextZXOS gave"
            size = self.sizes.get(self.alt[1], 0)
            self.pair(1, size >> 16)
            self.pair(2, size & 0xFFFF)
            self.f = int(size > 0)
        elif call == 0xB1:  # F_GETFREE
            assert self.r[7] == ord("*")
            if self.default not in self.drives:
                self.f, self.r[7] = 1, 11
                return
            free = self.sizes.get(self.drives[self.default], 0) // 2
            self.pair(0, free >> 16)
            self.pair(1, free & 0xFFFF)
        elif call == 0xA8:  # F_GETCD takes the drive itself, not '*'
            letter = chr(65 + (self.r[7] >> 3))
            if letter in self.broken:
                self.f, self.r[7] = 1, 11
            else:
                path = f"{letter}:/\0".encode()
                self.mem[self.ix : self.ix + len(path)] = path
        else:
            super().esx(call)

    def query(self):
        assert self.run("EsxDOS.queryDiskUsage", limit=200000) is None
        return self.read("EsxDOS.disk_others") > 0, self.read("EsxDOS.disk_total", 4)

    def press(self):
        self.held = 5
        self.run("UI.ChangeDrive", limit=400000)
        assert self.held < 0, "one frame more after the release"
        start = self.addr("EsxDOS.dir_buffer")
        assert self.read("msg_disk_prefix.drive") == ord(self.default), "the letter beside the bar"
        return self.default, bytes(self.mem[start : start + 3])


@unittest.skipUnless(LOADER.exists(), "Build the Next pair first: make -C server next-poc")
class NextDrives(unittest.TestCase):
    def test_the_bar_shows_the_card_of_the_default_drive(self):
        for drives, default, expected in (
            (KS2, "C", (False, 8 * GB)),
            (KS3, "C", (True, 8 * GB)),
            (KS3, "D", (True, 64 * GB)),
            ({"C": 5, "D": 5, "E": 6}, "D", (True, 8 * GB)),  # two partitions on one card
            ({"C": 5, "D": 255}, "C", (False, 8 * GB)),        # a mounted image is no card
            (KS3 | {"P": 6}, "P", (True, 64 * GB)),
        ):
            with self.subTest(drives=drives, default=default):
                self.assertEqual(DriveCpu(drives, default).query(), expected)

    def test_any_numbering_of_the_cards_works(self):
        for first, second in ((0, 1), (1, 0), (2, 3), (5, 6), (7, 15), (3, 5)):
            sizes = {first: 8 * GB, second: 64 * GB}
            with self.subTest(units=(first, second)):
                cpu = DriveCpu({"C": first, "D": second, "M": 4}, sizes=sizes)
                self.assertEqual(cpu.query(), (True, 8 * GB))
                self.assertEqual(cpu.press(), ("D", b"D:/"))
                self.assertEqual(cpu.read("EsxDOS.disk_total", 4), 64 * GB)

    def test_an_unknown_size_is_zero(self):
        self.assertEqual(DriveCpu(KS3, "D", sizes={5: 8 * GB}).query(), (True, 0))
        self.assertEqual(DriveCpu(KS3, "M").query(), (True, 0))

    def test_one_card_ignores_the_key(self):
        cpu = DriveCpu(KS2)
        cpu.query()
        cpu.calls.clear()
        cpu.run("UI.ChangeDrive")
        self.assertEqual((cpu.calls, cpu.asked), ([], []))

    def test_the_key_changes_destination_and_card_and_comes_back(self):
        cpu = DriveCpu(KS3)
        cpu.query()
        for expected, size in (("D", 64 * GB), ("C", 8 * GB), ("D", 64 * GB)):
            self.assertEqual(cpu.press(), (expected, f"{expected}:/".encode()))
            self.assertEqual(cpu.read("EsxDOS.disk_total", 4), size)
            self.assertEqual(cpu.read("EsxDOS.disk_free", 4), size // 2)

    def test_an_unreadable_card_is_passed_over(self):
        cpu = DriveCpu(KS3, broken="D")
        cpu.query()
        self.assertEqual(cpu.press(), ("C", b"C:/"))
        self.assertEqual(cpu.read("EsxDOS.disk_total", 4), 8 * GB)

    def test_leaving_restores_only_a_changed_drive(self):
        for presses, start in ((0, "C"), (1, "C"), (2, "C"), (1, "D")):
            with self.subTest(presses=presses, start=start):
                cpu = DriveCpu(KS3, start)
                cpu.query()
                for _ in range(presses):
                    cpu.press()
                cpu.asked.clear()
                self.assertIsNone(cpu.run("EsxDOS.homeDrive"))
                self.assertEqual((cpu.default, cpu.asked), (start, [start] * (presses > 0)))

    def test_an_update_goes_home(self):
        cpu = DriveCpu(KS3)
        cpu.query()
        cpu.press()
        cpu.write("Wifi.batch_total", 1)
        stop = "Wifi.consumeChunk.p3_not_upd"
        self.assertEqual(cpu.run("Wifi.consumeChunk.p3_update_idle", (stop,)), stop)
        self.assertEqual(cpu.default, "C")

    def test_another_card_may_take_direct_writes_again(self):
        refused = int(re.search(r"^d_refused: EQU 0x(\w+)", SYMBOLS.read_text(), re.M)[1], 16)
        verified = int(re.search(r"^d_verified: EQU 0x(\w+)", SYMBOLS.read_text(), re.M)[1], 16)
        cpu = DriveCpu(KS3)
        cpu.query()
        page = bytearray(cpu.pages[PAGE])
        page[refused - 0x4000] = 1
        page[verified - 0x4000] = 1
        cpu.pages[PAGE] = bytes(page)
        cpu.press()
        self.assertEqual(cpu.pages[PAGE][refused - 0x4000], 0)
        self.assertEqual(cpu.pages[PAGE][verified - 0x4000], 0)
        # Restoring the home drive must also clear d_verified so marker proof reruns.
        page = bytearray(cpu.pages[PAGE])
        page[verified - 0x4000] = 1
        cpu.pages[PAGE] = bytes(page)
        self.assertIsNone(cpu.run("EsxDOS.homeDrive"))
        self.assertEqual(cpu.pages[PAGE][verified - 0x4000], 0)

    def test_change_drive_terminates_when_all_cards_disappear(self):
        # Z80-11: bounded DriveSelect.next & UI.ChangeDrive must not hang if cards vanish.
        cpu = DriveCpu(KS3)
        cpu.query()
        cpu.drives = {}
        cpu.broken = "CD"
        cpu.held = 0
        self.assertIsNone(cpu.run("UI.ChangeDrive", limit=400000))


if __name__ == "__main__":
    unittest.main()
