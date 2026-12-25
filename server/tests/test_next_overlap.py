"""Receive during the SD write (Next): the built brzxn.bin runs on a CPU model.

The instructions are the real binary's. The UART FIFO, the interrupt controller,
the ESP and the SD write are timed host models, so this proves the receiver's
logic and its failure handling. It cannot prove how the FPGA or NextZXOS behave.
Run `make -C server next-poc` first.
"""

import re
import sys
import unittest
from collections import deque
from pathlib import Path

try:
    import z80
except ImportError:  # the cycle-level CPU model is optional
    z80 = None

SERVER = Path(__file__).resolve().parents[1]
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))
BUILD = SERVER / "build/next"
MS = 28_000  # T-states per millisecond at 28 MHz
FRAME = 20 * MS
BYTE = 140  # 2 Mbaud, ten bits per byte
PULSE = 256  # how long a pulse-mode request lasts
DELAY, DELAY_END, RETURN = 0x0100, 0x0105, 0x0010
LOOP = 26  # T-states per delay-loop iteration
BLOCK = 2048
HOOKS = (  # drawing only; the transfer logic never reads their results
    "UI.MaybeUpdateProgressBar",
    "UI.MaybeUpdateTransferInfo",
    "UI.UpdateProgressBar",
    "UI.UpdateTransferInfo",
    "UI.QueueDrawMiniBarCached",
)
STOPS = {
    "Wifi.recv_no_ui.finalize_transfer": "complete",
    "UI.QueueMarkCurrentError": "aborted",  # just after the abort cleanup
}


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1
        crc &= 0xFFFF
    return crc


def payload(count: int) -> bytes:
    return bytes((index * 7 + (index >> 8) * 13) & 0xFF for index in range(count))


class Receiver:
    def __init__(self, data: bytes, *, mode: str = "recv", **faults):
        self.data, self.faults = data, faults
        self.cpu = cpu = z80.Z80Machine()
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                (BUILD / "brzxn-audit.sym").read_text(),
                re.M,
            )
        }
        from pack_container import listing_z80n_addresses, materialize_ram_image
        cpu.set_memory_block(
            0x8000, materialize_ram_image((BUILD / "brzxn.bin").read_bytes(), mode=mode)
        )
        cpu.set_memory_block(DELAY, bytes.fromhex("1b7ab320fb"))
        # Z80N opcodes the CPU model lacks: swapnib, add hl,a, nextreg.
        self.z80n = listing_z80n_addresses(
            (BUILD / "brzxn-audit.lst").read_text(encoding="utf-8", errors="replace"),
            mode=mode,
        )
        image, slot = self.at("Wifi.setup_im2.isr_data"), self.at("Wifi.IM2_ISR")
        end = self.at("Wifi.setup_im2.isr_end")
        self.z80n |= {slot + a - image for a in self.z80n if image <= a < end}
        self.hooks = {self.at(name) for name in HOOKS}
        self.stops = {self.at(name): result for name, result in STOPS.items()}
        self.isr_exit = slot + self.at("Wifi.setup_im2.isr_done") - image
        for address in (
            8, DELAY_END, RETURN, self.isr_exit, *self.z80n, *self.hooks, *self.stops
        ):
            cpu.set_breakpoint(address)
        cpu.set_input_callback(self.read)
        cpu.set_output_callback(self.write)
        cpu.set_get_int_vector_callback(lambda: 0xFF)  # every table entry is the same
        self.now = self.budget = 0
        self.running = False
        self.result = None
        self.selected = 0
        self.registers = {0xC4: 0x81}
        self.requests: dict[str, int | None] = {}
        self.next_frame = FRAME
        self.near_full = False
        self.frames = self.drains = self.arms = 0
        self.fifo: deque[int] = deque()
        self.pending: deque[tuple[int, int]] = deque()
        self.last_arrival = 0
        self.overflow_bit = 0
        self.overflows = self.peak = self.pulls = self.writes = 0
        self.tx = bytearray()
        self.commands: list[bytes] = []
        self.position = 0
        self.file = bytearray()
        self.job = None
        self.started = None
        self.in_isr = False
        self.entry_selected = 0
        self.clobbers = self.isr_nextregs = 0
        self.cancel_clean = None
        self.break_seen = None
        self.break_pulls = self.break_writes = None

    # ------------------------------------------------------------ helpers
    def at(self, name: str) -> int:
        return self.symbols[name]

    def peek(self, name: str, size: int = 1) -> int:
        address = self.at(name)
        return int.from_bytes(self.cpu.memory[address : address + size], "little")

    def poke(self, name: str, value: int, size: int = 1) -> None:
        address = self.at(name)
        self.cpu.memory[address : address + size] = value.to_bytes(size, "little")

    def clock(self) -> int:
        return self.now + (self.budget - self.cpu.ticks_to_stop if self.running else 0)

    def pop(self) -> int:
        cpu = self.cpu
        value = cpu.memory[cpu.sp] | cpu.memory[(cpu.sp + 1) & 0xFFFF] << 8
        cpu.sp = (cpu.sp + 2) & 0xFFFF
        return value

    def ret(self, *, carry: bool = False) -> None:
        self.cpu.f = (self.cpu.f & 0xFE) | int(carry)
        self.cpu.pc = self.pop()

    # ------------------------------------------------------------ UART and ESP
    def arrive(self) -> None:
        now, size = self.clock(), self.faults.get("fifo", 512)
        while self.pending and self.pending[0][0] <= now:
            _, byte = self.pending.popleft()
            if size and len(self.fifo) >= size:
                self.overflows += 1
                self.overflow_bit = 4
            else:
                self.fifo.append(byte)
                self.peak = max(self.peak, len(self.fifo))

    def queue(self, text: bytes, delay: int) -> None:
        start = max(self.clock() + delay, self.last_arrival + BYTE)
        for index, byte in enumerate(text):
            self.pending.append((start + index * BYTE, byte))
        self.last_arrival = start + len(text) * BYTE

    def command(self, line: bytes) -> None:
        self.commands.append(line)
        if line.startswith(b"AT+CIPSEND="):
            return self.queue(b"\r\nOK\r\n>", MS)
        if line == b"CA":  # clean only if nothing else was still on its way
            self.cancel_clean = not self.fifo and not self.pending
            self.queue(b"\r\nRecv 4 bytes\r\n\r\nSEND OK\r\n", MS)
            return self.queue(b"0,CLOSED\r\n", 5 * MS)
        if not line.startswith(b"AT+CIPRECVDATA="):
            return
        self.pulls += 1
        if self.started is None:
            self.started = self.clock()
        faults = self.faults
        delay = faults.get("latency", 26 * MS // 10)
        if self.pulls == faults.get("closed_at"):
            return self.queue(b"0,CLOSED\r\n", delay)
        if self.pulls in faults.get("errors", ()):
            return self.queue(b"\r\nERROR\r\n", delay)
        if self.pulls in faults.get("silent", ()):
            return
        if self.pulls in faults.get("empty", ()):
            return self.queue(b"\r\nOK\r\n", delay)
        count = faults.get("sizes", lambda pull: BLOCK)(self.pulls)
        chunk = self.data[self.position : self.position + count]
        self.position += len(chunk)
        if not chunk:
            return self.queue(b"\r\nOK\r\n", delay)
        header = b"+CIPRECVDATA:%d," if faults.get("modern") else b"+CIPRECVDATA,%d:"
        notice = b"\r\n+IPD,0,1460\r\n" * int(faults.get("notices", 0))
        reply = notice + header % len(chunk) + chunk + b"\r\nOK\r\n"
        split = faults.get("split_reply")
        if split is not None:
            self.queue(reply[:split], delay)
            if faults.get("silent_tail"):
                return
            return self.queue(reply[split:], delay + 150 * MS)
        self.queue(reply, delay)

    def read(self, port: int) -> int:
        self.arrive()
        if port == 0x243B:
            return self.selected
        if port == 0x253B:
            return self.registers.get(self.selected, 0)
        if port == 0x133B:
            status = (
                0x10
                | self.overflow_bit
                | int(bool(self.fifo))
                | (8 if len(self.fifo) >= 384 else 0)
            )
            self.overflow_bit = 0
            return status
        if port == 0x143B:
            return self.fifo.popleft() if self.fifo else 0
        if port & 0xFF == 0xFE:  # keyboard: BREAK is CAPS SHIFT + SPACE
            held = self.clock() >= self.faults.get("break_at", float("inf"))
            if held and self.break_seen is None:  # the poll that starts the cancel
                self.break_seen = (
                    self.peek("Wifi.pull_ahead"),
                    self.peek("Uart.cap_on"),
                )
                self.break_pulls, self.break_writes = self.pulls, self.writes
            return 0xFE if held and port >> 8 in (0x7F, 0xFE) else 0xFF
        return 0xFF

    def write(self, port: int, value: int) -> None:
        if port == 0x243B:
            self.selected = value
        elif port == 0x253B:
            self.register(self.selected, value)
        elif port == 0x133B:
            self.tx.append(value)
            if self.tx.endswith(b"\r\n"):
                line, self.tx = bytes(self.tx[:-2]), bytearray()
                self.command(line)

    def register(self, number: int, value: int) -> None:
        if number in (0xC8, 0xC9, 0xCA):  # status: writing ones clears
            return
        self.registers[number] = value
        if self.in_isr:
            self.isr_nextregs += 1
        if number == 0xC6 and value & 2:
            self.arms += 1
        if number in (0xC0, 0xC6):
            self.requests.pop("uart", None)
            self.near_full = False

    # ------------------------------------------------------------ interrupts
    def hw(self) -> bool:
        return bool(self.registers.get(0xC0, 0) & 1)

    def sources(self) -> None:
        now = self.clock()
        while now >= self.next_frame:
            self.next_frame += FRAME
            self.frames += 1
            self.requests["frame"] = None if self.hw() else now + PULSE
        level = (
            len(self.fifo) >= 384
            and bool(self.registers.get(0xC6, 0) & 2)
            and not self.faults.get("no_uart_irq")
        )
        if self.hw():
            if level:
                self.requests["uart"] = None
            else:
                self.requests.pop("uart", None)
        elif level and not self.near_full:
            self.requests["uart"] = now + PULSE
        self.near_full = level
        for name, expiry in list(self.requests.items()):
            if expiry is not None and now > expiry:
                del self.requests[name]

    def deliver(self) -> None:
        self.arrive()
        self.sources()
        if not self.requests or not self.cpu.iff1:
            return
        serving = next(iter(self.requests))
        self.cpu.ticks_to_stop = 100
        if self.cpu.on_handle_active_int():
            self.now += 100 - self.cpu.ticks_to_stop
            self.in_isr, self.entry_selected = True, self.selected
            if serving != "uart" or not self.hw():
                del self.requests[serving]

    # ------------------------------------------------------------ execution
    def step(self) -> None:
        self.deliver()
        events = [self.next_frame, self.now + 50_000]
        if self.pending:
            events.append(max(self.pending[0][0], self.now + 2000))
        if self.requests:
            events.append(self.now + 64)  # masked or pulse: look again soon
        self.budget = max(1, min(events) - self.now)
        self.cpu.ticks_to_stop = self.budget
        self.running = True
        hit = self.cpu.run() & self.cpu._BREAKPOINT_HIT
        self.now += self.budget - self.cpu.ticks_to_stop
        self.running = False
        if hit:
            self.breakpoint()

    def breakpoint(self) -> None:
        cpu, pc = self.cpu, self.cpu.pc
        if pc == 8:
            self.esxdos()
        elif pc == DELAY_END:
            self.delay_done()
        elif pc in self.z80n:
            self.extended()
        elif pc in self.hooks:
            self.ret()
        elif pc == self.isr_exit:  # pop hl : pop af : ei : reti
            self.in_isr = False
            self.clobbers += self.selected != self.entry_selected
            cpu.hl = self.pop()
            cpu.af = self.pop()
            cpu.iff1 = cpu.iff2 = True
            cpu.pc = self.pop()
        elif pc in self.stops:
            self.result = self.stops[pc]
        elif pc == RETURN:
            self.result = "returned"

    def extended(self) -> None:
        cpu = self.cpu
        opcode = cpu.memory[cpu.pc + 1]
        if opcode == 0x23:
            cpu.a = (cpu.a << 4 | cpu.a >> 4) & 0xFF
        elif opcode == 0x31:
            cpu.hl = (cpu.hl + cpu.a) & 0xFFFF
        else:
            number = cpu.memory[cpu.pc + 2]
            if self.faults.get("nextreg_selects"):  # in case the FPGA does
                self.selected = number
            value = cpu.memory[cpu.pc + 3] if opcode == 0x91 else cpu.a
            self.register(number, value)
        cpu.pc += {0x23: 2, 0x31: 2, 0x91: 4, 0x92: 3}[opcode]

    def run(self, seconds: float = 30) -> str:
        self.result = None
        limit = self.now + int(seconds * 1000) * MS
        while self.result is None:
            if self.now > limit:
                raise RuntimeError(f"Receiver still running at {self.cpu.pc:04X}")
            self.step()
        return self.result

    def call(self, name: str) -> None:
        cpu = self.cpu
        cpu.sp = (cpu.sp - 2) & 0xFFFF
        cpu.memory[cpu.sp] = RETURN & 0xFF
        cpu.memory[(cpu.sp + 1) & 0xFFFF] = RETURN >> 8
        cpu.pc = self.at(name)
        assert self.run() == "returned", name

    # ------------------------------------------------------------ SD
    def esxdos(self) -> None:
        cpu = self.cpu
        returned = self.pop()
        operation = cpu.memory[returned]
        if operation != 0x9E:
            raise AssertionError(f"Unexpected esxDOS call {operation:02X}")
        cpu.sp = (cpu.sp - 2) & 0xFFFF
        cpu.memory[cpu.sp] = (returned + 1) & 0xFF
        cpu.memory[(cpu.sp + 1) & 0xFFFF] = (returned + 1) >> 8
        self.writes += 1
        count = cpu.bc
        self.file += bytes(cpu.memory[cpu.ix : cpu.ix + count])
        faults = self.faults
        duration = int(faults.get("write_ms", 19.5) * MS * count / BLOCK) + MS // 2
        masked = (
            faults.get("masked", 0)
            if self.writes == faults.get("masked_write", 2)
            else 0
        )
        before = min(faults.get("masked_at", 6 * MS), duration) if masked else 0
        self.job = dict(
            before=before // LOOP,
            masked=masked // LOOP,
            left=max(1, (duration - before) // LOOP),
            count=count,
        )
        self.delay_next()

    def delay_next(self) -> None:
        job, cpu = self.job, self.cpu
        phase = "before" if job["before"] else "masked" if job["masked"] else "left"
        cpu.iff1 = cpu.iff2 = phase != "masked"  # a stretch the ROM runs with DI
        cpu.de, job[phase] = (
            min(job[phase], 0xFFFF),
            job[phase] - min(job[phase], 0xFFFF),
        )
        cpu.pc = DELAY

    def delay_done(self) -> None:
        job, cpu = self.job, self.cpu
        if job["before"] or job["masked"] or job["left"]:
            return self.delay_next()
        cpu.iff1 = cpu.iff2 = True
        cpu.bc = job["count"]
        self.ret()

    # ------------------------------------------------------------ scenario
    def receive(self, size: int | None = None, *, seconds: float = 30, **state) -> str:
        """Enter the receive loop in the middle of a queued file's payload."""
        cpu = self.cpu
        size = len(self.data) if size is None else size
        if not self.pulls:
            cpu.sp = self.at("stack_top")
            self.call("Wifi.setup_im2")
            self.call("Wifi.CrcInitTable")
        for name in ("socket_id", "incoming_socket_id", "active_socket_id"):
            self.poke("Wifi." + name, ord("0"))
        self.poke("Wifi.hdr_phase", 4)
        self.poke("Wifi.file_opened", 1)
        self.poke("Wifi.xfer_done", 0)
        self.poke("Wifi.xfer_rem_lo", size, 4)
        self.poke("Wifi.total_size_lo", size, 4)
        self.poke("Wifi.crc_cur", 0xFFFF, 2)
        self.poke("EsxDOS.fhandle", 3)
        self.poke("Wifi.batch_curr", 1)
        self.poke("Wifi.batch_total", 1)
        for name, value in state.items():
            self.poke(name, value)
        self.file = bytearray()
        cpu.sp = self.at("stack_top")
        cpu.iff1 = cpu.iff2 = True
        cpu.pc = self.at("Wifi.recv_no_ui.passiveRequest")
        self.started = None
        return self.run(seconds)

    def ms_per_block(self) -> float:
        return (self.now - self.started) / MS / (len(self.file) / BLOCK)

    def status_message(self) -> int:
        """HL saved by generic_abort_status for showStatus, at the abort stop."""
        sp = self.cpu.sp  # return address, then the pushed BC, HL and AF
        return self.cpu.memory[sp + 4] | self.cpu.memory[sp + 5] << 8

    def quiet(self) -> bool:
        """Nothing armed and the Next back in its normal interrupt mode."""
        return (
            self.peek("Uart.cap_on") == 0
            and not self.registers.get(0xC6, 0)
            and not self.registers.get(0xC0, 0)
        )


@unittest.skipUnless(z80, "needs the z80 CPU model package")
class NextOverlap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (BUILD / "brzxn.bin").exists():
            raise unittest.SkipTest("Build the Next server first")
        cls.data = payload(20 * BLOCK + 700)

    def complete(self, data=None, *, clock=True, state=None, **faults):
        data = self.data if data is None else data
        model = Receiver(data, **faults)
        self.assertEqual(model.receive(**(state or {})), "complete")
        self.assertEqual(bytes(model.file), data)
        self.assertEqual(model.peek("Wifi.crc_cur", 2), crc16(data))
        self.assertEqual(model.overflows, 0)
        self.assertEqual(model.peek("Uart._rx_errors"), 0)
        self.assertEqual(model.peek("Wifi.pull_ahead"), 0)
        self.assertTrue(model.quiet())
        if clock:  # the frame clock kept time through the drains
            self.assertAlmostEqual(
                model.peek("Wifi.IM2_TICKS", 3), model.frames, delta=2
            )
        return model

    def test_blocks_arrive_during_the_write_and_the_file_is_intact(self):
        model = self.complete()
        self.assertEqual(model.pulls, 21)
        self.assertEqual(model.writes, 21)
        self.assertEqual(model.arms, 20)  # every block but the last asks ahead
        plain = self.complete(state={"Uart.cap_off": 1})
        self.assertEqual(plain.arms, 0)
        self.assertLess(model.ms_per_block(), plain.ms_per_block() * 0.9)

    def test_last_block_is_never_requested_ahead(self):
        for size in (BLOCK, 2 * BLOCK, 5 * BLOCK, 5 * BLOCK + 1, 300):
            with self.subTest(size=size):
                model = self.complete(payload(size))
                blocks = -(-size // BLOCK)
                self.assertEqual(model.pulls, blocks)
                self.assertEqual(model.arms, blocks - 1)

    def test_a_second_file_overlaps_from_a_clean_start(self):
        model = self.complete()
        second = payload(7 * BLOCK + 11)
        model.data, model.position, armed = second, 0, model.arms
        self.assertEqual(model.receive(), "complete")
        self.assertEqual(bytes(model.file), second)
        self.assertEqual(model.peek("Wifi.crc_cur", 2), crc16(second))
        self.assertEqual(model.arms - armed, 7)
        self.assertEqual(model.overflows, 0)

    def test_send_disarms_and_empties_capture_before_parsing_arguments(self):
        for armed in (0, 0xF3, 0xF2):
            with self.subTest(armed=armed):
                model = Receiver(b"", mode="send")
                cpu = model.cpu
                base = model.at("Uart.CAP_BASE")
                # Unread bytes may remain even with near-full disabled.
                model.poke("Uart.cap_rd", base + 32, 2)
                model.poke("Uart.cap_wr_h", (base >> 8) + 1)
                model.poke("Uart.cap_on", armed)
                model.registers.update({0xC0: int(bool(armed)), 0xC6: (armed & 1) * 2})
                cpu.set_memory_block(0x6000, b'pc 6144 "file.bin"\0')
                cpu.hl = 0x6000
                cpu.sp = model.at("stack_top")
                cpu.pc = model.at("Sender.start")
                parser = model.at("Sender.parse_args")
                model.stops[parser] = "parse"
                cpu.set_breakpoint(parser)
                self.assertEqual(model.run(), "parse")
                self.assertTrue(model.quiet())
                self.assertEqual(model.peek("Uart.cap_rd", 2), base)
                self.assertEqual(model.peek("Uart.cap_wr_h"), base >> 8)
                self.assertEqual(cpu.hl, 0x6000)
                self.assertTrue(cpu.iff1)

    def test_over_two_mib_passes_crc_with_capture_ram_left_dirty(self):
        data = payload(2 * 1024 * 1024 + 1)
        expected_crc = crc16(data)
        model = Receiver(data)
        start = model.at("Sender.host_buf")
        end = model.at("Sender.command_buf") + model.at("COMMAND_BUF_SIZE")
        self.assertEqual(start, model.at("Uart.CAP_BASE"))
        self.assertLessEqual(end, model.at("Uart.CAP_END"))
        scratch = b"\xa5" * (end - start)
        model.cpu.set_memory_block(start, scratch)
        model.poke("Wifi.expected_crc", expected_crc, 2)

        self.assertEqual(model.receive(seconds=60), "complete")
        self.assertEqual(model.file, data)
        self.assertEqual(model.writes, 1025)
        self.assertEqual(model.arms, 1024)
        self.assertNotEqual(model.cpu.memory[start:end], scratch)
        self.assertEqual(model.overflows, 0)
        self.assertTrue(model.quiet())
        model.call("Wifi.CrcVerify")
        self.assertFalse(model.cpu.f & 1)

    def test_short_empty_modern_and_noticed_replies(self):
        cases = dict(
            short=dict(sizes=lambda pull: 1460 if pull % 3 == 0 else BLOCK),
            tiny=dict(sizes=lambda pull: 200 if pull % 2 else BLOCK),
            empty=dict(empty=(2, 3, 9)),
            modern=dict(modern=True),
            notices=dict(notices=True),
            page_edges=dict(sizes=lambda pull: (238, 494, 750, 1774)[pull % 4]),
        )
        for name, faults in cases.items():
            with self.subTest(name):
                self.complete(**faults)

    def test_a_reply_longer_than_the_pages_keeps_time_and_selection(self):
        # Eight +IPD notices push the window past seven pages plus 384 bytes.
        model = self.complete(notices=8, nextreg_selects=True)
        self.assertGreater(model.isr_nextregs, 0)
        self.assertEqual(model.clobbers, 0)

    def test_write_faster_or_slower_than_the_reply(self):
        for name, faults in dict(
            fast_write=dict(write_ms=3),
            slow_esp=dict(latency=40 * MS),
            slow_write=dict(write_ms=60),
        ).items():
            with self.subTest(name):
                self.complete(**faults)

    def test_updates_keep_the_serial_path(self):
        image = (BUILD / "brzxn.bin").read_bytes()  # a valid update payload
        model = self.complete(image, state={"Wifi.update_mode": 1})
        self.assertEqual(model.arms, 0)

    def test_overflow_aborts_cleanly_and_later_files_go_serial(self):
        # 1.2 ms with interrupts masked inside F_WRITE, while the reply streams.
        model = Receiver(self.data, masked=12 * MS // 10)
        self.assertEqual(model.receive(), "aborted")
        self.assertGreater(model.overflows, 0)
        self.assertEqual(model.peek("Uart.cap_off") != 0, True)
        self.assertTrue(model.quiet())
        self.assertEqual(model.peek("Uart.cap_rd", 2), model.at("Uart.CAP_BASE"))
        # The same server, next file: no early request, complete and intact.
        model.pending.clear()
        model.fifo.clear()
        model.poke("Uart._rx_errors", 0)  # cleared by the listener restore
        model.data, model.position, armed = payload(6 * BLOCK), 0, model.arms
        self.assertEqual(model.receive(), "complete")
        self.assertEqual(bytes(model.file), model.data)
        self.assertEqual(model.arms, armed)

    def test_short_masked_stretch_loses_nothing(self):
        self.complete(masked=5 * MS // 10, masked_write=3)

    def test_no_uart_interrupt(self):
        # An unlimited FIFO (an emulator with timed writes): nothing is lost.
        # Frame interrupts do the draining there, so its frame clock runs slow.
        self.complete(no_uart_irq=True, fifo=0, clock=False)
        # A real FIFO without the interrupt: detected, aborted, switched off.
        model = Receiver(self.data, no_uart_irq=True)
        self.assertEqual(model.receive(), "aborted")
        self.assertNotEqual(model.peek("Uart.cap_off"), 0)
        self.assertTrue(model.quiet())

    def test_break_tells_the_client_after_the_reply_in_flight(self):
        windows = set()
        for ms in range(90, 200, 9):
            with self.subTest(ms=ms):
                model = Receiver(self.data, break_at=ms * MS)
                self.assertEqual(model.receive(), "aborted")
                self.assertIn(b"CA", model.commands)
                self.assertTrue(model.cancel_clean)
                self.assertTrue(model.quiet())
                self.assertEqual(model.peek("Uart.cap_off"), 0)
                self.assertEqual(model.status_message(), model.at("Wifi.msg_status_cancel"))
                windows.add(model.break_seen[0])
        self.assertIn(1, windows)  # BREAK seen inside an early-request window

    def test_break_drains_delayed_fast_empty_and_error_replies(self):
        # A quick SD write can return before the ESP has even started its reply.
        # Payload contains a fake terminal line: only the declared length ends it.
        data = (b"\r\nOK\r\nERROR\r\n" * 4000)[:len(self.data)]
        cases = dict(
            fast_write=dict(write_ms=3),
            slow_esp=dict(latency=40 * MS),
            modern=dict(write_ms=3, modern=True),
            notices=dict(notices=8),
            split_header=dict(split_reply=7),
            split_payload=dict(split_reply=200),
            empty=dict(latency=40 * MS, empty=tuple(range(1, 30))),
            error=dict(latency=40 * MS, errors=tuple(range(1, 30))),
            serial=dict(write_ms=3, state={"Uart.cap_off": 1}),
        )
        for name, faults in cases.items():
            with self.subTest(name=name):
                state = faults.pop("state", {})
                model = Receiver(data, break_at=90 * MS, **faults)
                self.assertEqual(model.receive(**state), "aborted")
                self.assertIn(b"CA", model.commands)
                self.assertTrue(model.cancel_clean)
                self.assertEqual(model.overflows, 0)
                self.assertTrue(model.quiet())
                self.assertEqual(model.pulls, model.break_pulls)
                self.assertEqual(model.writes, model.break_writes)
                self.assertEqual(model.status_message(), model.at("Wifi.msg_status_cancel"))

    def test_break_during_a_silent_pull_is_bounded_and_still_sends_cancel(self):
        cases = dict(
            before_reply=dict(silent=(2,)),
            partial_header=dict(split_reply=7, silent_tail=True),
            partial_payload=dict(split_reply=200, silent_tail=True),
        )
        for name, faults in cases.items():
            with self.subTest(name=name):
                model = Receiver(self.data, break_at=90 * MS, **faults)
                self.assertEqual(model.receive(seconds=5), "aborted")
                self.assertIn(b"CA", model.commands)
                self.assertTrue(model.cancel_clean)
                self.assertGreater(model.now / MS, 3000)
                self.assertLess(model.now / MS, 4000)
                self.assertEqual(model.pulls, model.break_pulls)
                self.assertEqual(model.writes, model.break_writes)
                self.assertEqual(model.overflows, 0)
                self.assertTrue(model.quiet())
                self.assertEqual(model.status_message(), model.at("Wifi.msg_status_cancel"))

    def test_close_after_deferred_break_leaves_nothing_armed(self):
        model = Receiver(self.data, break_at=80 * MS, latency=40 * MS, closed_at=2)
        self.assertEqual(model.receive(), "aborted")
        self.assertIsNotNone(model.break_seen)
        self.assertTrue(model.quiet())
        self.assertEqual(model.peek("Wifi.pull_ahead"), 0)
        self.assertEqual(model.overflows, 0)
        self.assertEqual(model.status_message(), model.at("Wifi.msg_status_cancel"))

    def test_a_new_file_after_cancel_has_no_latched_break_or_uart_state(self):
        model = Receiver(self.data, break_at=90 * MS, write_ms=3)
        self.assertEqual(model.receive(), "aborted")
        self.assertIn(b"CA", model.commands)
        self.assertTrue(model.cancel_clean)
        self.assertEqual(model.peek("Wifi.pull_ahead"), 0)
        self.assertTrue(model.quiet())
        # Release BREAK and start another file. Do not clear UART/capture state
        # or the cancellation latch: the assembled abort path must have done it.
        model.faults.pop("break_at")
        model.data, model.position, armed = payload(7 * BLOCK + 11), 0, model.arms
        self.assertEqual(model.receive(), "complete")
        self.assertEqual(model.file, model.data)
        self.assertEqual(model.peek("Wifi.crc_cur", 2), crc16(model.data))
        self.assertEqual(model.arms - armed, 7)
        self.assertEqual(model.overflows, 0)
        self.assertTrue(model.quiet())

    def test_close_inside_the_window_leaves_nothing_armed(self):

        model = Receiver(self.data, closed_at=4)
        self.assertEqual(model.receive(), "aborted")
        self.assertEqual(model.status_message(), model.at("Wifi.msg_status_cancel"))
        self.assertTrue(model.quiet())
        self.assertEqual(model.peek("Uart.cap_off"), 0)

    def test_capture_rx_error_aborts_before_committing_chunk(self):
        model = Receiver(self.data)
        cpu = model.cpu
        model.poke("Uart._rx_errors", 0x44)
        base = model.at("Uart.CAP_BASE")
        cpu.set_memory_block(base, self.data[:16])
        model.poke("Uart.cap_rd", base, 2)
        model.poke("Uart.cap_wr_h", (base >> 8) + 1)
        model.poke("Uart.cap_on", 0)
        cpu.sp = model.at("stack_top")
        cpu.sp = (cpu.sp - 2) & 0xFFFF
        cpu.memory[cpu.sp] = 16
        cpu.memory[(cpu.sp + 1) & 0xFFFF] = 0
        cpu.hl = 16
        cpu.de = model.at("buffer")
        cpu.pc = model.at("Wifi.recv_no_ui.capTake")
        self.assertEqual(model.run(), "aborted")
        self.assertTrue(model.quiet())

    def test_pull_ahead_skips_when_already_armed_and_reset_clears_passive_state(self):
        model = Receiver(self.data)
        model.poke("Wifi.active_socket_id", ord("1"))
        model.poke("Wifi.pull_ahead", 1)
        model.poke("Wifi.passive_ok_owed", 1)
        model.poke("Uart.cap_on", 0xF3)
        model.poke("Wifi.xfer_rem_hi", 1, 2)
        model.cpu.hl = model.at("buffer")
        model.cpu.bc = BLOCK
        model.call("Wifi.PullAhead")
        self.assertEqual(model.commands, [])
        self.assertEqual(model.arms, 0)
        model.call("Wifi.ResetActiveSocket")
        self.assertEqual(model.peek("Wifi.active_socket_id"), 0xFF)
        self.assertEqual(model.peek("Wifi.pull_ahead"), 0)
        self.assertEqual(model.peek("Wifi.passive_ok_owed"), 0)

    def test_near_full_burst_drains_28mhz_fifo_without_overflow(self):
        for size in (BLOCK, 1460, 200, 199):
            with self.subTest(size=size):
                chunk = payload(size)
                model = Receiver(chunk)
                model.call("Wifi.CrcInitTable")
                model.poke("Wifi.crc_cur", 0xFFFF, 2)
                if size >= 384:
                    # Pre-fill to the 384-byte near-full threshold and feed remaining bytes
                    # faster than 2 Mbaud (115 T/byte vs 140 T/byte) across the chunk.
                    model.fifo.extend(chunk[:384])
                    for index, byte in enumerate(chunk[384:]):
                        model.pending.append((model.now + (index + 1) * 115, byte))
                    expected_left = 0
                else:
                    # Pre-fill chunk plus trailing framing bytes to stay >= 384 B after byte 0
                    # so .near_full_tail executes without touching the bytes beyond chunk.
                    trailing = bytes([0xAA] * (385 - size))
                    model.fifo.extend(chunk + trailing)
                    expected_left = len(trailing)

                cpu = model.cpu
                cpu.sp = model.at("stack_top")
                cpu.hl = size
                cpu.pc = model.at("Wifi.recv_no_ui.readChunk")
                done = model.at("Wifi.recv_no_ui.fast_recv_done")
                model.stops[done] = "chunk_done"
                cpu.set_breakpoint(done)
                self.assertEqual(model.run(), "chunk_done")
                self.assertEqual(model.overflows, 0)
                self.assertEqual(model.peek("Uart._rx_errors"), 0)
                buf_addr = model.at("buffer")
                self.assertEqual(bytes(cpu.memory[buf_addr : buf_addr + size]), chunk)
                self.assertEqual(cpu.alt_de, crc16(chunk))
                self.assertEqual(model.peek("Wifi.crc_cur", 2), 0xFFFF)
                self.assertEqual(len(model.fifo), expected_left)


if __name__ == "__main__":
    unittest.main()
