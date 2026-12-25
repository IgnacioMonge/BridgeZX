"""Run the real Classic dot entry and the BRZX.BIN send section it enters."""

import unittest

import test_sender_execution as sender_execution
from test_sender_execution import SERVER, ClassicLoaderCpu, SenderCpu, _asciiz
from z80_control import Cpu
from test_next_send_host import (
    NextLoaderCpu, ClassicEndpointCpu, WRITE,
)

ENTRY_SP = 0xFF4E  # ZX-Uno + esxDOS 0.9.0 dot entry after a default boot
STKEND = 23653
EIO = 6


class TestEndpointConfiguration(unittest.TestCase):
    TARGETS = ((NextLoaderCpu, "/DOT/BRZXN", b"BRZXN"),
               (ClassicEndpointCpu, "/BIN/BRZX", b"BRZX"))

    def test_explicit_endpoint_is_saved_without_loading_the_payload(self):
        for cls, stem, name in self.TARGETS:
            for args in (b"pc", b"pc 1", b"pc 65535", b"PC.lan   7000",
                         b"a" * 127 + b" 65535"):
                with self.subTest(target=name, args=args):
                    cpu = cls({stem + ".CFG": b"old-pc 7000"})
                    cpu.ix = 0x4567
                    cpu.enter(b"-send -to " + args + b"  ")
                    self.assertNotEqual(cpu.pc, cpu.addr("open_payload"))
                    self.assertEqual(cpu.files[stem + ".CFG"], args)
                    self.assertIn(name + b" host saved: " + args + b"\r", bytes(cpu.printed))
                    if cls is ClassicEndpointCpu:
                        self.assertEqual(cpu.f & 1, 0)
                        self.assertEqual(cpu.ix, 0x4567)

    def test_explicit_endpoint_rejects_bad_ports_and_extra_tokens(self):
        for cls, stem, name in self.TARGETS:
            for args in (b"", b"   ", b"-bad", b".bad", b"bad@host", b'"pc"', b"a" * 128,
                         b"pc 0", b"pc 65536", b"pc 99999", b"pc 123456",
                         b"pc 01", b"pc 7000 ONE", b"pc ONE"):
                with self.subTest(target=name, args=args):
                    cpu = cls({stem + ".CFG": b"old-pc 7000"})
                    cpu.ix = 0x4567
                    cpu.enter(b"-send -to " + args)
                    self.assertNotEqual(cpu.pc, cpu.addr("open_payload"))
                    self.assertEqual(cpu.files[stem + ".CFG"], b"old-pc 7000")
                    self.assertNotIn(WRITE, cpu.esx_calls)
                    self.assertNotIn(name + b" host saved:", bytes(cpu.printed))
                    if cls is ClassicEndpointCpu:
                        self.assertEqual((cpu.r[7], cpu.f & 1), (EIO, 1))
                        self.assertEqual(cpu.ix, 0x4567)

    def test_explicit_endpoint_failures_preserve_the_good_configuration(self):
        for cls, stem, name in self.TARGETS:
            for failure in ({"writable": False}, {"write_count": 2},
                            {"write_error": True}, {"close_error": True},
                            {"rename_fail": ((stem + ".CFN", stem + ".CFG"),)},
                            {"open_errors": {stem + ".CFG": 8}}):
                with self.subTest(target=name, failure=failure):
                    cpu = cls({stem + ".CFG": b"old-pc 7000"}, **failure)
                    cpu.ix = 0x4567
                    cpu.enter(b"-send -to new-pc 7001")
                    self.assertEqual(cpu.files[stem + ".CFG"], b"old-pc 7000")
                    self.assertIn(name + b" host not saved:", bytes(cpu.printed))
                    self.assertNotEqual(cpu.pc, cpu.addr("open_payload"))
                    if cls is ClassicEndpointCpu:
                        self.assertEqual((cpu.r[7], cpu.f & 1), (EIO, 1))
                        self.assertEqual(cpu.ix, 0x4567)

    def test_classic_legacy_typed_host_does_not_save_in_the_loader(self):
        cpu = ClassicEndpointCpu({"/BIN/BRZX.CFG": b"old-pc 7000"})
        cpu.sp = 0xFF50
        cpu.enter(b"-send pc 7001 ONE")
        self.assertEqual(cpu.pc, cpu.addr("open_payload"))
        self.assertEqual(cpu.files["/BIN/BRZX.CFG"], b"old-pc 7000")
        self.assertEqual(cpu.esx_calls, [])

    def test_classic_configuring_endpoint_needs_no_payload_ram(self):
        cpu = ClassicEndpointCpu()
        cpu.sp = 0x5B02
        cpu.mem[STKEND:STKEND + 2] = (0xA000).to_bytes(2, "little")
        cpu.enter(b"-SeNd -To pc.lan 7000")
        self.assertEqual(cpu.files["/BIN/BRZX.CFG"], b"pc.lan 7000")
        self.assertIn(b"BRZX host saved:", bytes(cpu.printed))


class ClassicSendCpu(SenderCpu):
    """The Classic payload, with the I/IM/OUT/ROM-call opcodes ClassicSend uses."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.i = 0x3F
        self.im = 1
        self.rom_calls = []
        self.outs = []
        self.output = lambda port, value: self.outs.append((port & 0xFF, value))

    def step(self):
        op, nxt = self.mem[self.pc], self.mem[(self.pc + 1) & 0xFFFF]
        if op == 0xED and nxt in (0x47, 0x57, 0x56, 0x5E):  # LD I,A / LD A,I / IM
            if nxt == 0x47:
                self.i = self.r[7]
            elif nxt == 0x57:
                self.r[7] = self.i
            else:
                self.im = 1 if nxt == 0x56 else 2
        elif op == 0xD3:  # OUT (n),A
            self.output(self.r[7] << 8 | nxt, self.r[7])
        elif op == 0xDF:  # RST #18: esxDOS calls the 48K ROM routine in the next word
            self.rom_calls.append(
                int.from_bytes(self.mem[self.pc + 1 : self.pc + 3], "little")
            )
            self.pc += 1
        else:
            return super().step()
        self.steps += 1
        self.pc = (self.pc + 2) & 0xFFFF


class TestClassicLoaderExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sender_execution.TestSenderExecution.setUpClass()

    def cpu(self, args, *, entry_sp=ENTRY_SP, stkend=0x6000):
        cpu = ClassicLoaderCpu()
        cpu.sp = entry_sp + 2  # run() pushes the dot command's return address
        cpu.mem[STKEND : STKEND + 2] = stkend.to_bytes(2, "little")
        cpu.mem[0x6000 : 0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        return cpu

    def test_send_selector_is_one_case_insensitive_token(self):
        for token in (b"-send", b"-SEND", b"-SeNd"):
            for lead, ending, copied in (
                (b"", b"\0", b""),
                (b"  ", b"\r", b""),
                (b"", b":PRINT 1", b""),
                (b" ", b" pc 6144 file\0", b" pc 6144 file"),
            ):
                with self.subTest(token=token, ending=ending):
                    cpu = self.cpu(lead + token + ending)
                    self.assertEqual(
                        cpu.run("text", ("check_send_ram", "open_payload")),
                        "check_send_ram",
                    )
                    self.assertEqual(cpu.read("send_mode"), 0xFF)
                    self.assertEqual(_asciiz(cpu, "command_line_buffer"), copied)
                    self.assertEqual(cpu.esx_calls, [])
        for args in (
            b"send",
            b"x-send",
            b"7000 /GAMES",
            b"-unsafe 6144 /GAMES",
            b"./-dir",
        ):
            with self.subTest(args=args):
                cpu = self.cpu(args + b"\0")
                self.assertEqual(
                    cpu.run("text", ("check_send_ram", "open_payload")), "open_payload"
                )
                self.assertEqual(cpu.read("send_mode"), 0)
                self.assertEqual(_asciiz(cpu, "command_line_buffer"), args)

        for args in (
            b"-sned",
            b"-sender",
            b"-sen",
            b"-sendx",
            b"-send\t",
            b"--send",
            b"-safe 6144 /GAMES",
            b"6144 -sned",
            b"-",
        ):
            with self.subTest(invalid_option=args):
                cpu = self.cpu(args + b"\0")
                cpu.ix = 0x5678
                self.assertIsNone(cpu.run("text", ("open_payload",)))
                self.assertIn(b"Unknown option", bytes(cpu.printed))
                self.assertEqual(cpu.esx_calls, [])
                self.assertEqual(cpu.ix, 0x5678)

    def test_receive_arguments_reject_overflow_before_opening_payload(self):
        exact = b"6144 " + b"A/" * 60 + b"DE"
        self.assertEqual(len(exact), 127)
        for ending in (b"\0tail", b"\rtail", b":PRINT 1\r"):
            with self.subTest(ending=ending):
                cpu = self.cpu(exact + ending)
                self.assertEqual(cpu.run("text", ("open_payload",)), "open_payload")
                self.assertEqual(_asciiz(cpu, "command_line_buffer"), exact)
                self.assertEqual(cpu.esx_calls, [])

        for args in (
            exact + b"X",
            b"6144 " + b"A/" * 60 + b"DEST123",
            b'6144 "' + b"A" * 121 + b':"',
        ):
            with self.subTest(args=args):
                cpu = self.cpu(args + b"\0")
                end = cpu.addr("command_line_buffer") + 128
                guard = cpu.mem[end]
                original = bytes(cpu.mem[0x6000:0x6200])
                sp = cpu.sp
                self.assertIsNone(cpu.run("text", ("open_payload",)))
                self.assertEqual(cpu.sp, sp)
                self.assertEqual(cpu.esx_calls, [])
                self.assertIn(b"BRZX arguments too long", bytes(cpu.printed))
                self.assertEqual(cpu.mem[end], guard)
                self.assertEqual(bytes(cpu.mem[0x6000:0x6200]), original)

    def test_send_arguments_take_511_bytes_after_the_selector(self):
        host, path = b"H" * 127, b"a/" * 184 + b"xx.bin"
        exact = b" " + host + b' 65535 "' + path + b'"'
        self.assertEqual(len(exact), 511)
        for args, ok in ((exact, True), (exact + b"z", False)):
            with self.subTest(length=len(args)):
                cpu = self.cpu(b"-send" + args + b":PRINT 1\0")
                stop = cpu.run("text", ("check_send_ram", "open_payload"))
                self.assertEqual(cpu.esx_calls, [])
                if ok:
                    self.assertEqual(stop, "check_send_ram")
                    self.assertEqual(_asciiz(cpu, "command_line_buffer"), args)
                else:
                    self.assertIsNone(stop)
                    self.assertEqual((cpu.r[7], cpu.f & 1), (EIO, 1))
                    self.assertIn(b"BRZX arguments too long", bytes(cpu.printed))

    def test_send_ram_guard_boundaries_refuse_before_any_esxdos_call(self):
        for stkend, entry_sp, refused in (
            (0x7D80, 0xFF01, False),
            (0x7D81, ENTRY_SP, True),
            (0x6000, 0xFF00, True),
            (0x9000, 0xFB00, True),
        ):
            with self.subTest(stkend=hex(stkend), entry_sp=hex(entry_sp)):
                cpu = self.cpu(b"-send pc A.TXT\0", entry_sp=entry_sp, stkend=stkend)
                before = bytes(cpu.mem)
                stop = cpu.run("text", ("open_payload",))
                if not refused:
                    self.assertEqual(stop, "open_payload")
                    continue
                self.assertIsNone(stop)
                self.assertEqual(cpu.sp, entry_sp + 2)
                self.assertEqual((cpu.r[7], cpu.f & 1), (EIO, 1))
                self.assertEqual(cpu.esx_calls, [])
                self.assertIn(b"-send needs RAM 32128-65280 free", bytes(cpu.printed))
                # Only dot RAM and the loader's own stack frames below the entry SP change.
                for begin, end in (
                    (0, 0x2000),
                    (0x3C00, entry_sp - 16),
                    (entry_sp, 0x10000),
                ):
                    self.assertEqual(
                        cpu.mem[begin:end], before[begin:end], (begin, end)
                    )

    def payload_image(self):
        return (SERVER / "build/brzx.bin").read_bytes()

    def test_receive_handoff_passes_the_shared_buffer_to_the_payload(self):
        from pack_container import (
            SEC_FLAG_BOOT,
            SEC_FLAG_RECV,
            SEC_FLAG_ZX0,
            parse_container,
        )
        from zx0 import dzx0_v2_decode

        directory = b"/" + b"A/" * 60 + b"D"
        args = b"7000 " + directory
        self.assertEqual(len(args), 127)
        cpu = self.cpu(args + b":PRINT 1\r", entry_sp=0xFB00)
        image = self.payload_image()
        info = parse_container(image)
        start = cpu.addr("PAYLOAD_ADDR")
        cpu.esx_files = {"/BIN/BRZX.BIN": image}
        payload = Cpu()
        snd_addr = payload.addr("send_section")
        cpu.symbols["SND_ENTRY"] = snd_addr
        self.assertEqual(
            cpu.run("text", ("PAYLOAD_ADDR", "SND_ENTRY"), limit=2000000),
            "PAYLOAD_ADDR",
        )
        self.assertEqual(
            bytes(cpu.mem[start : start + info.header_size]),
            image[: info.header_size],
        )
        for sec in info.sections:
            if sec.sec_flags & (SEC_FLAG_BOOT | SEC_FLAG_RECV):
                raw = (
                    dzx0_v2_decode(sec.data, sec.raw_size)[0]
                    if (sec.sec_flags & SEC_FLAG_ZX0)
                    else sec.data
                )
                self.assertEqual(
                    bytes(cpu.mem[sec.load_addr : sec.load_addr + sec.raw_size]), raw
                )
        self.assertEqual(cpu.esx_closed, [3])
        self.assertEqual(cpu.pair(2), cpu.addr("command_line_buffer"))
        self.assertEqual(_asciiz(cpu, "command_line_buffer"), args)

        for name in ("Display.clrscr", "Wifi.server_port_text", "download_arg_ptr"):
            cpu.symbols[name] = payload.addr(name)
        self.assertEqual(cpu.run("PAYLOAD_ADDR", ("Display.clrscr",)), "Display.clrscr")
        self.assertEqual(_asciiz(cpu, "Wifi.server_port_text"), b"7000")
        pointer = cpu.read("download_arg_ptr", 2)
        self.assertEqual(
            bytes(cpu.mem[pointer : pointer + len(directory) + 1]), directory + b"\0"
        )

    def test_send_enters_only_a_signed_send_section(self):
        from pack_container import (
            PAYLOAD_HEADER_LEN,
            SEC_ENTRY_SIZE,
            SEC_ENTRY_STRUCT,
            SEC_FLAG_ZX0,
            SEC_SND,
            crc16_ccitt,
            parse_container,
        )
        from zx0 import dzx0_v2_decode, zx0_v2

        image = self.payload_image()
        info = parse_container(image)
        snd_idx = [s.sec_id for s in info.sections].index(SEC_SND)
        snd = info.sections[snd_idx]
        snd_raw, _ = (
            dzx0_v2_decode(snd.data, snd.raw_size)
            if (snd.sec_flags & SEC_FLAG_ZX0)
            else (snd.data, 0)
        )
        self.assertEqual(snd_raw[3:7], b"BRS2")

        # Build a valid CRC16-clean container whose decompressed SND lacks "BRS2".
        bad_raw = bytearray(snd_raw)
        bad_raw[6] ^= 0x20
        bad_packed = zx0_v2(bytes(bad_raw))
        # Rebuild container bytes with bad_packed in place of snd.data.
        prefix = bytearray(image[: snd.file_off])
        suffix = image[snd.file_off + snd.disk_size :]
        delta = len(bad_packed) - snd.disk_size
        unsigned = bytearray(prefix + bad_packed + suffix)
        unsigned[7:9] = len(unsigned).to_bytes(2, "little")
        for i, sec in enumerate(info.sections):
            off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
            if i == snd_idx:
                SEC_ENTRY_STRUCT.pack_into(
                    unsigned, off, sec.sec_id, sec.sec_flags, sec.file_off,
                    len(bad_packed), sec.load_addr, sec.raw_size, crc16_ccitt(bad_packed),
                )
            elif sec.file_off > snd.file_off:
                SEC_ENTRY_STRUCT.pack_into(
                    unsigned, off, sec.sec_id, sec.sec_flags, sec.file_off + delta,
                    sec.disk_size, sec.load_addr, sec.raw_size, sec.crc16,
                )

        # A container without SEC_SND (clear SEC_FLAG_SEND bit): stale RAM must not count.
        no_snd = bytearray(image)
        no_snd[PAYLOAD_HEADER_LEN + snd_idx * SEC_ENTRY_SIZE + 1] = 0
        for name, data in (
            ("current", image),
            ("unsigned", bytes(unsigned)),
            ("no_snd", bytes(no_snd)),
        ):
            with self.subTest(payload=name):
                cpu = self.cpu(b"-send pc A.TXT:PRINT 1\0")
                cpu.symbols["SND_ENTRY"] = snd.load_addr
                cpu.mem[snd.load_addr : snd.load_addr + 7] = snd_raw[:7]
                cpu.esx_files = {"/BIN/BRZX.BIN": data}
                stop = cpu.run("text", ("SND_ENTRY",), limit=2000000)
                self.assertEqual(cpu.esx_closed, [3])
                if name == "current":
                    self.assertEqual(stop, "SND_ENTRY")
                    self.assertEqual(cpu.pair(2), cpu.addr("command_line_buffer"))
                    self.assertEqual(_asciiz(cpu, "command_line_buffer"), b" pc A.TXT")
                    self.assertEqual(cpu.sp, ENTRY_SP)
                else:
                    self.assertIsNone(stop)
                    self.assertEqual((cpu.r[7], cpu.f & 1), (EIO, 1))
                    self.assertIn(b"Update BRZX.BIN for -send", bytes(cpu.printed))

    def test_entry_ix_is_preserved_and_send_failures_return_eio(self):
        image = self.payload_image()
        snd_addr = Cpu().addr("send_section")

        cpu = self.cpu(b"7000 /GAMES\0", entry_sp=0xFB00)
        cpu.symbols["SND_ENTRY"] = snd_addr
        cpu.ix = 0x4567
        cpu.esx_files = {"/BIN/BRZX.BIN": image}
        self.assertEqual(
            cpu.run("text", ("PAYLOAD_ADDR", "SND_ENTRY"), limit=2000000),
            "PAYLOAD_ADDR",
        )
        self.assertEqual(cpu.ix, 0x4567)

        cpu = self.cpu(b"-send pc A.TXT\0")
        cpu.symbols["SND_ENTRY"] = snd_addr
        cpu.ix = 0x4567
        cpu.esx_files = {"/BIN/BRZX.BIN": image}
        self.assertEqual(cpu.run("text", ("SND_ENTRY",), limit=2000000), "SND_ENTRY")
        self.assertEqual(cpu.ix, 0x4567)

        # Missing BRZX.BIN (and BAK) on -send returns CF=1, A=6 (EIO) and keeps IX.
        cpu = self.cpu(b"-send pc A.TXT\0")
        cpu.symbols["SND_ENTRY"] = snd_addr
        cpu.ix = 0x4567
        cpu.esx_files = {}
        self.assertIsNone(cpu.run("text", ("SND_ENTRY",)))
        self.assertEqual((cpu.r[7], cpu.f & 1, cpu.ix), (EIO, 1, 0x4567))
        self.assertIn(b"Open BRZX.BIN fail", bytes(cpu.printed))

        # Missing BRZX.BIN on receive keeps CF=0 and restores IX.
        cpu = self.cpu(b"7000 /GAMES\0")
        cpu.ix = 0x4567
        cpu.esx_files = {}
        self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",)))
        self.assertEqual((cpu.f & 1, cpu.ix), (0, 0x4567))

        # Unquoted drive error on -send also routes through send_refused.
        cpu = self.cpu(b"-send D:A.TXT\0")
        cpu.ix = 0x4567
        self.assertIsNone(cpu.run("text", ("open_payload",)))
        self.assertEqual((cpu.r[7], cpu.f & 1, cpu.ix), (EIO, 1, 0x4567))
        self.assertIn(b"DIR ERR - drive", bytes(cpu.printed))

    def test_classic_send_restores_the_basic_caller(self):
        attrs, bordcr, arguments = bytes((0x38, 0, 0x39, 1)), 0x28, 0x2399
        for exit_code in (0, 1):
            with self.subTest(exit_code=exit_code):
                cpu = ClassicSendCpu()
                cpu.sp, cpu.ix, cpu.iy = ENTRY_SP + 2, 0x1234, 0x5C3A
                cpu.mem[23693:23697] = attrs
                cpu.mem[23624] = bordcr
                section = bytes(cpu.mem[0xC000:0xC100])
                seen = {}

                def im2(c):
                    c.i, c.im = 0xFE, 2

                def logo(c):  # drawLogo unpacks its rows into the RX buffer at #C000
                    c.mem[0xC000:0xC100] = b"\xaa" * 256

                def send(c):
                    seen.update(
                        hl=c.pair(2),
                        sp=c.sp,
                        section=bytes(c.mem[0xC000:0xC100]) == section,
                    )
                    c.write("Sender.exit_code", exit_code)
                    c.mem[23693:23697] = bytes(4)
                    c.mem[23624] = 0
                    c.ix = c.iy = 0

                for label in (
                    "Display.clrscr",
                    "Display.setAttr",
                    "drawBadge",
                    "UI.QueueDrawInitialShell",
                    "drawBannerMeta",
                ):
                    cpu.hook(label)
                cpu.hook("Wifi.setup_im2", im2)
                cpu.hook("drawLogo", logo)
                cpu.hook("UI.SendStart", send)
                cpu.pair(2, arguments)
                self.assertIsNone(cpu.run("UI.ClassicSend"))
                self.assertEqual(seen["hl"], arguments)
                self.assertTrue(seen["section"], "Sender.start ran over the logo")
                self.assertLessEqual(seen["sp"], cpu.addr("stack_top"))
                self.assertEqual(
                    (cpu.sp, cpu.ix, cpu.iy), (ENTRY_SP + 2, 0x1234, 0x5C3A)
                )
                self.assertEqual((cpu.i, cpu.im), (0x3F, 1))
                self.assertEqual(bytes(cpu.mem[23693:23697]), attrs)
                self.assertEqual(cpu.mem[23624], bordcr)
                self.assertEqual(cpu.mem[23659], 2)  # DF_SZ for ROM CLS
                self.assertEqual(cpu.outs, [(0xFE, 5)])
                self.assertEqual(cpu.rom_calls, [0x0D6B])
                self.assertEqual(bytes(cpu.mem[0xC000:0xC100]), section)
                self.assertEqual(
                    (cpu.r[7] if exit_code else 0, cpu.f & 1),
                    (EIO if exit_code else 0, exit_code),
                )


class TestClassicIdleBreakExecution(unittest.TestCase):
    """Idle BREAK leaves the ESP for the next program and returns to BASIC."""

    @classmethod
    def setUpClass(cls):
        sender_execution.TestSenderExecution.setUpClass()

    CALLER = dict(sp=ENTRY_SP, ix=0x1234, i=0x3F, bordcr=0x28, attrs=bytes((0x38, 0, 0x39, 1)))

    def park(self, cpu, base):
        c = self.CALLER
        cpu.mem[base : base + 10] = (
            c["sp"].to_bytes(2, "little") + c["ix"].to_bytes(2, "little")
            + bytes((c["i"], c["bordcr"])) + c["attrs"]
        )

    def text_at(self, cpu, address):
        end = cpu.mem.index(0, address)
        return bytes(cpu.mem[address:end]).decode()

    def idle_break(self, cpu, *, esp_answers=True, presses=(True, False)):
        commands, presses = [], iter(presses)  # the BREAK that confirms

        def check_break(c):  # Z while SPACE and CAPS SHIFT are down
            c.f = c.f | 0x40 if next(presses, False) else c.f & ~0x40

        def send(c):
            commands.append(self.text_at(c, c.pair(2)))
            c.f &= ~1

        def reply(c):  # CF=0 OK; CF=1 with A=0 is silence
            c.r[7] = 0
            c.f = c.f & ~1 if esp_answers else c.f | 1

        cpu.hook("UI.CheckBreak", check_break)
        cpu.hook("Wifi.TransferStateActive", lambda c: setattr(c, "f", c.f | 0x40))
        self.statuses = []
        cpu.hook("Display.showStatus", lambda c: self.statuses.append(self.text_at(c, c.pair(2))))
        self.keys(cpu, (False, True))
        cpu.hook("Uart.uartReady", lambda c: setattr(c, "f", c.f & ~1))
        cpu.hook("Uart.uartRead", lambda c: setattr(c, "f", c.f & ~1))
        cpu.hook("Wifi.Wifi_EnsureCommandMode", lambda c: setattr(c, "f", c.f & ~1))
        cpu.hook("Wifi.closeAllConnections")
        cpu.hook("Wifi.espSendAtCmdZ", send)
        cpu.hook("Wifi.checkOkErr", reply)
        cpu.write("Uart.initialized", 1)
        return commands

    @staticmethod
    def keys(cpu, down, then=True):  # one value per keyboard scan
        scans = iter(down)
        cpu.hook("UI.AnyKeyDown", lambda c: setattr(c, "f", c.f | 1 if next(scans, then) else c.f & ~1))

    def test_idle_break_asks_and_another_key_keeps_listening(self):
        cpu = ClassicSendCpu()
        self.park(cpu, cpu.addr("caller_ctx"))
        commands = self.idle_break(cpu, presses=(False,))
        self.keys(cpu, (True, False, True, False))  # BREAK released, another key
        self.assertIsNone(cpu.run("Wifi.AskIdleExit"))
        self.assertEqual((commands, cpu.rom_calls), ([], []))
        self.assertEqual(self.statuses, ["BREAK again to exit", "Waiting for files"])

    def test_a_held_break_never_confirms_itself(self):
        cpu = ClassicSendCpu()
        self.park(cpu, cpu.addr("caller_ctx"))
        commands = self.idle_break(cpu, presses=(True,) * 600)
        self.keys(cpu, ())
        self.assertIsNone(cpu.run("Wifi.AskIdleExit"))
        self.assertEqual((commands, cpu.rom_calls), ([], []))

    def test_break_outside_the_idle_loop_does_not_ask(self):
        cpu = ClassicSendCpu(mode="recv")
        commands = self.idle_break(cpu)
        self.assertIsNone(cpu.run("Wifi.CheckUserCancel"))
        self.assertTrue(cpu.f & 0x40)  # Z: the main loop asks
        self.assertEqual((commands, self.statuses), ([], []))

    def test_network_data_dismisses_the_exit_question(self):
        cpu = ClassicSendCpu()
        self.park(cpu, cpu.addr("caller_ctx"))
        commands = self.idle_break(cpu, presses=(True, False))
        self.keys(cpu, (), then=False)

        def ready(c):  # the byte stays cached for the receive loop
            c.r[7], c.f = ord("+"), c.f | 1

        cpu.hook("Uart.uartReady", ready)
        self.assertIsNone(cpu.run("Wifi.AskIdleExit"))
        self.assertEqual((commands, cpu.rom_calls), ([], []))
        self.assertEqual(self.statuses, ["BREAK again to exit"])

    def test_break_before_the_last_key_leaves_without_asking(self):
        cpu = ClassicSendCpu()
        self.park(cpu, cpu.addr("caller_ctx"))
        cpu.sp = ENTRY_SP + 2
        self.idle_break(cpu, presses=(True, False))
        self.assertIsNone(cpu.run("UI.WaitLastKey"))
        self.assertEqual(cpu.rom_calls, [0x0D6B])
        self.assertEqual(self.statuses, ["Returning to BASIC"])

    def test_idle_break_returns_to_the_saved_basic_caller(self):
        for esp_answers, sent in (
            (True, ["+CIPSERVER=0", "+CIPMUX=0"]),
            (False, ["+CIPSERVER=0", "+RST"]),
        ):
            with self.subTest(esp_answers=esp_answers):
                cpu = ClassicSendCpu()
                self.park(cpu, cpu.addr("caller_ctx"))
                cpu.sp = ENTRY_SP + 2  # run() pushes the return address at ENTRY_SP
                cpu.i, cpu.im, cpu.ix, cpu.iy = 0xFE, 2, 0, 0
                commands = self.idle_break(cpu, esp_answers=esp_answers)
                self.assertIsNone(cpu.run("Wifi.AskIdleExit"))
                self.assertEqual(commands, sent)
                self.assertEqual((cpu.sp, cpu.ix, cpu.iy), (ENTRY_SP + 2, 0x1234, 0x5C3A))
                self.assertEqual((cpu.i, cpu.im), (0x3F, 1))
                self.assertEqual(bytes(cpu.mem[23693:23697]), self.CALLER["attrs"])
                self.assertEqual((cpu.mem[23624], cpu.mem[23659]), (0x28, 2))
                self.assertEqual(cpu.outs, [(0xFE, 5)])
                self.assertEqual(cpu.rom_calls, [0x0D6B])
                self.assertEqual(cpu.f & 1, 0)

    def test_break_at_a_press_key_prompt_returns_with_the_send_result(self):
        for result, expected in ((0, (0, 0)), (1, (EIO, 1))):
            with self.subTest(send_result=result):
                cpu = ClassicSendCpu()
                self.park(cpu, cpu.addr("caller_ctx"))
                cpu.write("return_error", result)
                cpu.sp = ENTRY_SP + 2
                commands = self.idle_break(cpu, presses=(True, True, False))
                self.keys(cpu, (False, True, False, True))  # BREAK twice
                self.assertIsNone(cpu.run("UI.WaitKey"))
                self.assertEqual(commands, ["+CIPSERVER=0", "+CIPMUX=0"])
                self.assertEqual(cpu.sp, ENTRY_SP + 2)
                self.assertEqual((cpu.r[7] if result else 0, cpu.f & 1), expected)

    def test_break_whose_caps_shift_comes_first_still_returns(self):
        # Only CAPS SHIFT is down when the key is first seen; SPACE follows.
        cpu = ClassicSendCpu()
        self.park(cpu, cpu.addr("caller_ctx"))
        cpu.sp = ENTRY_SP + 2
        commands = self.idle_break(cpu)
        breaks = iter((False, True, True))
        cpu.hook("UI.CheckBreak", lambda c: setattr(c, "f", c.f | 0x40 if next(breaks, False) else c.f & ~0x40))
        self.keys(cpu, (False, True, True, False))  # held, released, again
        self.assertIsNone(cpu.run("UI.WaitKey"))
        self.assertEqual(commands, ["+CIPSERVER=0", "+CIPMUX=0"])
        self.assertEqual(cpu.rom_calls, [0x0D6B])

    def test_idle_break_keeps_listening_without_a_safe_caller(self):
        cpu = ClassicSendCpu()
        commands = self.idle_break(cpu)
        cpu.write("caller_sp", 0, 2)
        self.assertIsNone(cpu.run("Wifi.AskIdleExit"))
        self.assertEqual((commands, cpu.rom_calls, cpu.im), ([], [], 1))

    def test_entry_keeps_the_caller_only_when_basic_leaves_the_payload_ram(self):
        cases = (
            (ENTRY_SP, 0x6000, True),
            (0xFF01, 0x7D80, True),
            (0xFF00, 0x6000, False),  # BASIC's stack inside the payload RAM
            (ENTRY_SP, 0x7D81, False),  # BASIC data reaches #7D80
        )
        for sp, stkend, kept in cases:
            with self.subTest(sp=hex(sp), stkend=hex(stkend)):
                cpu = ClassicSendCpu()
                cpu.mem[STKEND : STKEND + 2] = stkend.to_bytes(2, "little")
                cpu.mem[23693:23697] = self.CALLER["attrs"]
                cpu.mem[23624] = 0x28
                cpu.mem[0x6000:0x6005] = b"6144\0"
                cpu.write("caller_sp", sp, 2)
                cpu.pair(2, 0x6000)
                self.assertIsNone(cpu.run("SaveCaller"))
                self.assertEqual(cpu.pair(2), 0x6000)
                self.assertEqual(cpu.read("caller_sp", 2), sp if kept else 0)
                self.assertEqual(cpu.read("caller_i"), 0x3F)
                self.assertEqual(bytes(cpu.mem[cpu.addr("caller_attrs") :][:4]), self.CALLER["attrs"])

    def test_autoupdate_hands_the_caller_to_the_reloaded_payload(self):
        park, magic = 0xF2F0, 0xB5
        cpu = ClassicSendCpu(mode="recv", extra_sections=(4,))
        self.assertEqual((cpu.addr("CALLER_PARK"), cpu.addr("CALLER_MAGIC")), (park, magic))
        self.park(cpu, cpu.addr("caller_ctx"))
        self.assertEqual(cpu.run("Wifi.RestartInstalledPayload", ("queue_buf",)), "queue_buf")
        parked = bytes(cpu.mem[park : park + 11])
        self.assertEqual(parked[0], magic)

        for marker, kept in ((magic, True), (0, False)):
            with self.subTest(parked=bool(marker)):
                cpu = ClassicSendCpu()  # the reloaded image starts with no caller
                cpu.mem[park : park + 11] = bytes((marker,)) + parked[1:]
                cpu.mem[STKEND : STKEND + 2] = (0x6000).to_bytes(2, "little")
                qargs = cpu.addr("queue_buf") + 0x100
                cpu.mem[qargs:qargs + 6] = b"!6144\0"
                cpu.write("caller_sp", 0xFB00, 2)  # the old payload's stack
                cpu.pair(2, qargs)
                self.assertIsNone(cpu.run("SaveCaller"))
                self.assertEqual(cpu.mem[park], 0)  # taken once
                self.assertEqual(cpu.read("caller_sp", 2), ENTRY_SP if kept else 0)
                if kept:
                    ctx = cpu.addr("caller_ctx")
                    self.assertEqual(bytes(cpu.mem[ctx : ctx + 10]), parked[1:])

    def test_z06_save_caller_keeps_bang_directory_outside_queue_buf_as_cold_start(self):
        cpu = ClassicSendCpu()
        park = 0xF2F0
        cpu.mem[park] = 0xB5
        cpu.mem[STKEND : STKEND + 2] = (0x6000).to_bytes(2, "little")
        cpu.mem[0x2900:0x2907] = b"!GAMES\0"
        cpu.write("caller_sp", ENTRY_SP, 2)
        cpu.pair(2, 0x2900)
        self.assertIsNone(cpu.run("SaveCaller"))
        self.assertEqual(cpu.read("caller_sp", 2), ENTRY_SP)
        self.assertEqual(cpu.mem[park], 0xB5)  # parked marker untouched


if __name__ == "__main__":
    unittest.main()
