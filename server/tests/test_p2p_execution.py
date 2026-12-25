"""End-to-end dual-Z80 P2P execution tests (real SND <-> real RCV over virtual ESP-AT).

Connects an assembled BridgeZX sender CPU (brzx.bin / brzxn.bin SND section) to
an assembled BridgeZX receiver CPU (brzx.bin / brzxn.bin RCV section) through a
cooperative virtual ESP-AT TCP bridge and virtual esxDOS filesystem. No LAIN,
BRXQ, PING, OT/OX, flow-credit, or masking frames are mocked: both ends execute
their real Z80 code.
"""

from __future__ import annotations

import sys
import unittest
from collections import deque
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
CLIENT = SERVER.parent / "client"
for p in (str(SERVER), str(CLIENT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_next_b16 import BANK0, BANK1, Bank16Cpu  # noqa: E402
from test_sender_execution import SenderCpu  # noqa: E402
from test_send_ui_execution import NextSendCpu  # noqa: E402
from z80_control import Cpu  # noqa: E402


class _ReceiverBase:
    """Common virtual esxDOS + ESP-AT server hooks for Classic and Next RCV CPUs."""

    def _init_receiver(
        self,
        *,
        next_uart: bool,
        classic_lfn: bool = True,
        legacy_flow: bool = False,
        b2: bool = True,
        b16: bool = False,
        old_13x: bool = False,
        break_after_rx: int | None = None,
    ):
        self.next_uart = next_uart
        self.rx_queue = deque()
        self.tx_buf = bytearray()
        self.esx_files: dict[str, bytearray] = {}
        self.esx_dirs: set[str] = set()
        self.open_handles: dict[int, tuple[str, int]] = {}  # handle -> (path, pos)
        self.next_handle = 3
        self.cwd = "C:/IN/" if next_uart else "/IN"
        self.zxuno_reg = 0
        self.idle_polls = 0
        self.rx_bytes_delivered = 0
        self.break_after_rx = break_after_rx
        self.completed = False
        self.cancelled = False
        self.aborted: str | None = None
        self.manifest_acks: list[bytes] = []

        # Run real CRC table init before entering Wifi.recv.
        self.run("Wifi.CrcInitTable")
        if next_uart:
            self.write("Wifi.legacy_flow_mode", 1 if legacy_flow else 0)
            if legacy_flow:
                # Patch probe_flow_suffix to "f1k" as startup does on ESP-AT 1.2.0.0.
                suf = self.addr("Wifi.probe_flow_suffix")
                self.mem[suf : suf + 3] = b"f1k"
            if not b2:
                # Hide ",b2" to simulate a 1 KiB-only q3f1k peer.
                b2_off = self.addr("Wifi.probe_flow_suffix") + 3
                self.mem[b2_off : b2_off + 3] = b",,,"
            if b16:
                self.mem[self.addr("Wifi.rx_bank_pages") : self.addr("Wifi.rx_bank_pages") + 2] = (
                    bytes((BANK0, BANK1))
                )
                b16_off = self.addr("Wifi.probe_b16_suffix")
                self.mem[b16_off : b16_off + 4] = b",b16"
        else:
            lfn_addr = self.addr("Wifi.probe_lfn")
            self.mem[lfn_addr : lfn_addr + 3] = b"lfn" if classic_lfn else b"sfn"

        # Seed EsxDOS.dir_buffer with safe non-protected CWD.
        dbuf = self.addr("EsxDOS.dir_buffer")
        raw_cwd = self.cwd.encode("ascii") + b"\0"
        self.mem[dbuf : dbuf + len(raw_cwd)] = raw_cwd

        # Configure hardware/UI hooks.
        self.hook("UI.Wifi_UiResetToWaiting")
        self.hook("UI.QueueDrawListeningStatus")
        self.hook("UI.QueueDrawCurrentFile")
        self.hook("UI.QueueCommitManifestView")
        self.hook("UI.QueueClearLowerPanel")
        self.hook("UI.Wifi_UiClearTransferArea")
        self.hook("UI.QueueDrawCompletionInfo")
        self.hook("UI.QueueDrawMiniBarCached")
        self.hook("UI.QueuePaintSpeedEta")
        self.hook("UI.InitProgressGate")
        self.hook("UI.MaybeUpdateProgressBar")
        self.hook("UI.MaybeUpdateTransferInfo")
        self.hook("UI.UpdateProgressBar")
        self.hook("UI.UpdateTransferInfo")
        self.hook("UI.showStatusReceivingFile")
        self.hook("UI.showPressKey")
        self.hook("UI.showReconnecting")
        self.hook("Display.showStatus")
        self.hook("Display.showStatusNeutral")
        self.hook("Display.showStatusFail")
        self.hook("Wifi.BeepSuccess")
        self.hook("Wifi.BeepError")
        self.hook("refreshDiskUsageBar")
        self.hook("Wifi.flushUartQuick")
        self.hook("Wifi.Wifi_FlushSilence")
        if next_uart:
            def fake_l2_far(c):
                ret = int.from_bytes(c.mem[c.sp : c.sp + 2], "little")
                c.mem[c.sp : c.sp + 2] = ((ret + 1) & 0xFFFF).to_bytes(2, "little")
                c.f &= ~1

            self.hook("L2.Far", fake_l2_far)
            self.hook("Uart.capReset")
            self.hook("Uart.capArm")
            self.hook("Uart.capDisarm")
            self.hook("Uart.capNext", lambda c: setattr(c, "f", 0x40))  # Z=1: nothing captured
            self.hook("Wifi.PullAhead")
            self.hook("Wifi.FinishPassivePull")
        else:
            self.hook("Wifi.DrawFileEnd")
            self.hook("Wifi.DrawFileEndUnlessLast")
            self.hook("Wifi.ReadXferElapsedTicks32")
            self.hook("Wifi.ReadIm2Ticks32")

        if old_13x:
            # Simulate an older 1.3.x Spectrum receiver that answers OK (not OT/OX).
            send_ack = self.addr("Wifi.sendAck")
            self.hook("Wifi.sendManifestAck", lambda c: setattr(c, "pc", send_ack))

        # Capture completion / abort / cancel terminal states.
        def on_complete(c):
            c.completed = True

        def on_cancel(c):
            c.cancelled = True

        def on_abort(name):
            def _h(c):
                c.aborted = name
            return _h

        self.hook("Wifi.WaitNetworkOrRecv", on_complete)
        self.hook("Wifi.WaitKeyResetToRecv", on_cancel)
        self.hook("Wifi.Wifi_ClosedAbort", on_cancel)
        for label in (
            "Wifi.Wifi_ProtoAbort",
            "Wifi.Wifi_EnvelopeAbort",
            "Wifi.Wifi_PayloadTimeoutAbort",
            "Wifi.Wifi_ManifestIdleAbort",
        ):
            self.hook(label, on_abort(label))

        # Intercept sendReply4 to log negotiated manifest replies cleanly while still running real code?
        # Even simpler: log them inside the ESP-AT server TX handler!

    def frame(self):
        ticks = self.addr("Wifi.IM2_TICKS")
        value = int.from_bytes(self.mem[ticks : ticks + 4], "little") + 1
        self.mem[ticks : ticks + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    def _read_rx_byte(self):
        if self.rx_queue:
            self.idle_polls = 0
            self.rx_bytes_delivered += 1
            return self.rx_queue.popleft(), True
        self.idle_polls += 1
        return 0, False

    def _handle_esx(self, call: int):
        if call == 0x89:  # M_GETSETDRV
            self.r[7] = 0x40
            self.f = 0
        elif call == 0xA8:  # F_GETCWD
            dst = self.ix
            raw = self.cwd.encode("ascii") + b"\0"
            self.mem[dst : dst + len(raw)] = raw
            self.f = 0
        elif call == 0xB1:  # F_GETFREE -> plenty of space (64 MiB in 512B blocks)
            self.pair(0, 0x0002)  # BC
            self.pair(1, 0x0000)  # DE
            self.f = 0
        elif call == 0xAA:  # F_MKDIR
            path = bytes(self.mem[self.ix :]).split(b"\0", 1)[0].decode("ascii")
            self.esx_dirs.add(path)
            self.f = 0
        elif call == 0x9A:  # F_OPEN
            path = bytes(self.mem[self.ix :]).split(b"\0", 1)[0].decode("ascii")
            mode = self.r[0]
            if mode & 0x02:  # create/write
                self.esx_files[path] = bytearray()
            elif path not in self.esx_files:
                self.r[7] = 5
                self.f = 1
                return
            h = self.next_handle
            self.next_handle = 3 + ((self.next_handle - 2) % 200)
            self.open_handles[h] = (path, 0)
            self.r[7] = h
            self.f = 0
        elif call == 0x9E:  # F_WRITE
            h = self.r[7]
            cnt = self.pair(0)
            src = self.ix
            path, pos = self.open_handles[h]
            buf = self.esx_files[path]
            buf[pos : pos + cnt] = self.mem[src : src + cnt]
            self.open_handles[h] = (path, pos + cnt)
            self.pair(0, cnt)
            self.f = 0
        elif call == 0x9B:  # F_CLOSE
            self.open_handles.pop(self.r[7], None)
            self.f = 0
        elif call == 0xAD:  # F_UNLINK
            path = bytes(self.mem[self.ix :]).split(b"\0", 1)[0].decode("ascii")
            self.esx_files.pop(path, None)
            self.f = 0
        else:
            raise AssertionError(f"unexpected receiver esxDOS call {call:02x}")

    def _receiver_step_prefix(self) -> bool:
        """Handle IX/IY, EI/DI, HALT, RST #08, and IN A,(n) for receiver CPUs."""
        op = self.mem[self.pc]
        nxt = self.mem[(self.pc + 1) & 0xFFFF]
        if op in (0xDD, 0xFD):
            reg = "ix" if op == 0xDD else "iy"
            if nxt in (0x21, 0x22, 0x2A, 0xE1, 0xE5, 0x23, 0x2B):
                self.steps += 1
                if nxt == 0xE5:
                    self.push(getattr(self, reg))
                    self.pc = (self.pc + 2) & 0xFFFF
                elif nxt == 0xE1:
                    setattr(self, reg, self.pop())
                    self.pc = (self.pc + 2) & 0xFFFF
                elif nxt == 0x23:
                    setattr(self, reg, (getattr(self, reg) + 1) & 0xFFFF)
                    self.pc = (self.pc + 2) & 0xFFFF
                elif nxt == 0x2B:
                    setattr(self, reg, (getattr(self, reg) - 1) & 0xFFFF)
                    self.pc = (self.pc + 2) & 0xFFFF
                else:
                    addr = int.from_bytes(self.mem[self.pc + 2 : self.pc + 4], "little")
                    if nxt == 0x21:
                        setattr(self, reg, addr)
                    elif nxt == 0x2A:
                        setattr(self, reg, int.from_bytes(self.mem[addr : addr + 2], "little"))
                    else:
                        self.mem[addr : addr + 2] = getattr(self, reg).to_bytes(2, "little")
                    self.pc = (self.pc + 4) & 0xFFFF
                return True
            if nxt in (0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x77,
                       0x46, 0x4E, 0x56, 0x5E, 0x66, 0x6E, 0x7E):
                self.steps += 1
                d = self.mem[(self.pc + 2) & 0xFFFF]
                if d >= 128:
                    d -= 256
                ea = (getattr(self, reg) + d) & 0xFFFF
                if (nxt & 0xF8) == 0x70:
                    self.mem[ea] = self.r[nxt & 7]
                else:
                    self.r[(nxt >> 3) & 7] = self.mem[ea]
                self.pc = (self.pc + 3) & 0xFFFF
                return True
        if op in (0xFB, 0xF3, 0x76):
            self.steps += 1
            self.pc = (self.pc + 1) & 0xFFFF
            return True
        if op == 0xDB:  # IN A,(n)
            self.steps += 1
            low = self.mem[(self.pc + 1) & 0xFFFF]
            self.r[7] = self.input((self.r[7] << 8) | low)
            self.pc = (self.pc + 2) & 0xFFFF
            return True
        if op == 0xCF:  # RST #08
            self.steps += 1
            call = self.mem[(self.pc + 1) & 0xFFFF]
            self.pc = (self.pc + 2) & 0xFFFF
            self._handle_esx(call)
            return True
        return False


class NextReceiverCpu(_ReceiverBase, Bank16Cpu):
    def __init__(self, *, legacy_flow: bool = False, b2: bool = True, b16: bool = False,
                 old_13x: bool = False, break_after_rx: int | None = None):
        Bank16Cpu.__init__(self)
        self._init_receiver(
            next_uart=True, legacy_flow=legacy_flow, b2=b2, b16=b16,
            old_13x=old_13x, break_after_rx=break_after_rx,
        )
        self.input = self._next_in

    def _next_in(self, port):
        if port == 0x133B:
            n = len(self.rx_queue)
            if n == 0:
                self.idle_polls += 1
                return 0x00
            status = 0x01
            if n >= self.near_full_threshold:
                status |= 0x08
            return status
        if port == 0x143B:
            val, _ = self._read_rx_byte()
            return val
        if (port & 0xFF) == 0xFE:
            if self.break_after_rx is not None and self.rx_bytes_delivered >= self.break_after_rx:
                return 0xFE
            return 0xFF
        return 0xFF

    def step(self):
        if self._receiver_step_prefix():
            return
        Bank16Cpu.step(self)


class ClassicReceiverCpu(_ReceiverBase, Cpu):
    def __init__(self, *, classic_lfn: bool = True, old_13x: bool = False,
                 break_after_rx: int | None = None):
        Cpu.__init__(self, False)
        self._init_receiver(
            next_uart=False, classic_lfn=classic_lfn,
            old_13x=old_13x, break_after_rx=break_after_rx,
        )
        self.input = self._classic_in
        self.output = self._classic_out

    def _classic_out(self, port, val):
        if port == 0xFC3B:
            self.zxuno_reg = val

    def _classic_in(self, port):
        if port == 0xFD3B:
            if self.zxuno_reg == 0xC7:  # STAT: bit 7 = RX ready, bit 6 = TX busy (0)
                if self.rx_queue:
                    return 0x80
                self.idle_polls += 1
                return 0x00
            if self.zxuno_reg == 0xC6:  # DATA
                val, _ = self._read_rx_byte()
                return val
        if (port & 0xFF) == 0xFE:
            if self.break_after_rx is not None and self.rx_bytes_delivered >= self.break_after_rx:
                return 0xFE
            return 0xFF
        return 0xFF

    def step(self):
        if self._receiver_step_prefix():
            return
        Cpu.step(self)


class DualZ80P2pHarness:
    """Cooperative scheduler wiring one real SND CPU to one real RCV CPU via ESP-AT."""

    def __init__(self, sender: NextSendCpu, receiver: NextReceiverCpu | ClassicReceiverCpu,
                 *, passive_recv: bool, tcp_mtu: int = 1460):
        self.sender = sender
        # Keep both CPUs on the harness's synchronized logical clock rather than
        # SenderCpu's single-CPU fast-forward polling clock.
        self.sender.wait_loop = None
        self.receiver = receiver
        self.passive_recv = passive_recv
        self.tcp_mtu = tcp_mtu

        # Virtual TCP state.
        self.link_open = False
        self.link_id = -1
        self.s2r_tcp = deque()  # bytes sent by sender, waiting in receiver's ESP TCP buffer
        self.passive_notified = False
        self.connections = 0
        self.sender_to_recv_frames: list[bytes] = []
        self.recv_to_sender_replies: list[bytes] = []

        # Sender ESP-AT client state.
        self.s_rx = deque()
        self.s_cmd = bytearray()
        self.s_send_rem = 0
        self.s_send_buf = bytearray()
        self.s_idle = 0

        # Receiver ESP-AT server state.
        self.r_cmd = bytearray()
        self.r_send_rem = 0
        self.r_send_buf = bytearray()

        self._wire_sender()
        self._wire_receiver()

    def _wire_sender(self):
        s = self.sender

        def s_init(c):
            self.s_rx.clear()
            c.f = 0

        def s_read(c):
            if self.s_rx:
                self.s_idle = 0
                c.r[7] = self.s_rx.popleft()
                c.f = 1
            else:
                self.s_idle += 1
                c.r[7] = 0
                c.f = 0

        def s_write(c):
            b = c.r[7]
            c.f = 0
            if self.s_send_rem:
                self.s_send_buf.append(b)
                self.s_send_rem -= 1
                if self.s_send_rem == 0:
                    payload = bytes(self.s_send_buf)
                    self.s_send_buf.clear()
                    self.s_rx.extend(b"SEND OK\r\n")
                    self._deliver_s2r(payload)
                return
            self.s_cmd.append(b)
            if not self.s_cmd.endswith(b"\r\n"):
                return
            cmd = bytes(self.s_cmd)
            self.s_cmd.clear()
            if cmd.startswith(b"AT+CIPSTART="):
                self.connections += 1
                self.link_id = (self.link_id + 1) % 5
                self.link_open = True
                self.passive_notified = False
                self.s2r_tcp.clear()
                self.receiver.rx_queue.extend(f"{self.link_id},CONNECT\r\n".encode())
                self.s_rx.extend(b"CONNECT\r\nOK\r\n")
            elif cmd.startswith(b"AT+CIPSEND="):
                self.s_send_rem = int(cmd[11:-2])
                self.s_send_buf.clear()
                self.s_rx.extend(b"OK\r\n>")
            elif cmd == b"AT+CIPCLOSE\r\n":
                if self.link_open:
                    self.link_open = False
                    self.receiver.rx_queue.extend(f"{self.link_id},CLOSED\r\n".encode())
                    self.s_rx.extend(b"CLOSED\r\nOK\r\n")
                else:
                    self.s_rx.extend(b"ERROR\r\n")
            else:
                self.s_rx.extend(b"OK\r\n")

        def s_write_block(c):
            start, length = c.pair(2), c.pair(0)
            for addr in range(start, start + length):
                c.r[7] = c.mem[addr]
                s_write(c)
            c.pair(2, start + length)
            c.pair(0, 0)
            c.f = 0

        s.hook("Uart.init", s_init)
        s.hook("Uart.uartRead", s_read)
        s.hook("Uart.write", s_write)
        s.hook("Wifi.Wifi_FlushSilence", s_init)
        if s.next_uart:
            s.hook("Uart.writeBlock", s_write_block)
            s.hook("Uart.setBaud2000000")
            s.hook("Uart.setBaud230400")
            s.hook("Uart.setBaud115200")
            s.hook("Uart.waitTxIdle")

    def _deliver_s2r(self, payload: bytes):
        if not self.link_open:
            return
        self.sender_to_recv_frames.append(payload)
        if self.passive_recv:
            self.s2r_tcp.extend(payload)
            if not self.passive_notified:
                self.passive_notified = True
                self.receiver.rx_queue.extend(
                    f"\r\n+IPD,{self.link_id},{len(self.s2r_tcp)}\r\n".encode()
                )
        else:
            # Active ESP-AT mode: emit TCP segments up to tcp_mtu bytes.
            for off in range(0, len(payload), self.tcp_mtu):
                seg = payload[off : off + self.tcp_mtu]
                self.receiver.rx_queue.extend(
                    f"\r\n+IPD,{self.link_id},{len(seg)}:".encode() + seg
                )

    def _wire_receiver(self):
        r = self.receiver

        def r_read(c):
            val, ok = c._read_rx_byte()
            c.r[7] = val
            c.f = int(ok)

        def r_ready(c):
            if c.rx_queue:
                c.r[7] = c.rx_queue[0]
                c.f = 1
            else:
                c.idle_polls += 1
                c.f = 0

        def r_tx_byte(b: int):
            if self.r_send_rem:
                self.r_send_buf.append(b)
                self.r_send_rem -= 1
                if self.r_send_rem == 0:
                    reply = bytes(self.r_send_buf)
                    self.r_send_buf.clear()
                    self.recv_to_sender_replies.append(reply)
                    r.rx_queue.extend(b"\r\nSEND OK\r\n")
                    if self.link_open:
                        self.s_rx.extend(f"+IPD,{len(reply)}:".encode() + reply)
                return
            self.r_cmd.append(b)
            if not self.r_cmd.endswith(b"\r\n"):
                return
            cmd = bytes(self.r_cmd)
            self.r_cmd.clear()
            if cmd.startswith(b"AT+CIPSEND="):
                _, length_s = cmd[11:-2].split(b",")
                self.r_send_rem = int(length_s)
                self.r_send_buf.clear()
                r.rx_queue.extend(b"OK\r\n>")
            elif cmd.startswith(b"AT+CIPRECVDATA="):
                _, req_s = cmd[15:-2].split(b",")
                req = int(req_s)
                take = min(req, len(self.s2r_tcp))
                chunk = bytes(self.s2r_tcp.popleft() for _ in range(take))
                if take:
                    r.rx_queue.extend(f"+CIPRECVDATA,{take}:".encode() + chunk + b"\r\nOK\r\n")
                    if self.s2r_tcp:
                        r.rx_queue.extend(
                            f"\r\n+IPD,{self.link_id},{len(self.s2r_tcp)}\r\n".encode()
                        )
                    else:
                        self.passive_notified = False
                else:
                    self.passive_notified = False
                    r.rx_queue.extend(b"OK\r\n")
            elif cmd == b"AT\r\n" or cmd.startswith((b"AT+CIPCLOSE", b"AT+CIP")):
                r.rx_queue.extend(b"OK\r\n")
            else:
                raise AssertionError(f"unexpected receiver AT command/garbage: {cmd!r}")

        def r_write(c):
            r_tx_byte(c.r[7])
            c.f = 0

        def r_write_block(c):
            start, length = c.pair(2), c.pair(0)
            for addr in range(start, start + length):
                r_tx_byte(c.mem[addr])
            c.pair(2, start + length)
            c.pair(0, 0)
            c.f = 0

        def r_duplex_send(c):
            # Classic espSendReply uses Uart.duplexSend(HL=buf, B=len).
            hl = c.pair(2)
            cnt = c.r[0]
            for i in range(cnt):
                r_tx_byte(c.mem[(hl + i) & 0xFFFF])
            c.pair(2, (hl + cnt) & 0xFFFF)
            c.r[0] = 0
            c.f = 0

        r.hook("Uart.uartRead", r_read)
        r.hook("Uart.uartReady", r_ready)
        r.hook("Uart.write", r_write)
        if r.next_uart:
            r.hook("Uart.writeBlock", r_write_block)
        else:
            r.hook("Uart.duplexSend", r_duplex_send)

    def run(self, *, max_rounds: int = 80_000, slice_steps: int = 250):
        s, r = self.sender, self.receiver
        s_ret = 0xFFFF
        s.push(s_ret)
        s.pc = s.addr("Sender.start")
        r.pc = r.addr("Wifi.recv")

        s_done = False
        tail_rounds = 0
        for _ in range(max_rounds):
            if not s_done:
                self.s_idle = 0
                for _ in range(slice_steps):
                    if s.pc == s_ret:
                        s_done = True
                        break
                    if s.pc in s.hooks:
                        s.hooks[s.pc](s)
                        s.pc = s.pop()
                    else:
                        SenderCpu.step(s)
                    if self.s_idle >= 8:
                        break
            r.idle_polls = 0
            for _ in range(slice_steps):
                if r.completed or r.cancelled or r.aborted:
                    break
                if r.pc in r.hooks:
                    before = r.pc
                    r.hooks[r.pc](r)
                    if r.completed or r.cancelled or r.aborted:
                        break
                    if r.pc == before:
                        r.pc = r.pop()
                else:
                    r.step()
                if r.idle_polls >= 8:
                    break
            if r.aborted:
                break
            if s_done:
                if r.completed or r.cancelled:
                    break
                tail_rounds += 1
                if tail_rounds > 400:
                    break
                if r.idle_polls >= 8:
                    r.frame()
            elif self.s_idle >= 8 and r.idle_polls >= 8:
                s.frame()
                r.frame()
        if not s_done:
            raise AssertionError(
                f"P2P sender did not finish (pc={s.pc:04x}, r_pc={r.pc:04x}, "
                f"r_aborted={r.aborted}, replies={self.recv_to_sender_replies!r})"
            )


def _make_sender(next_uart: bool, arg: str, tree: dict | None = None,
                 single_file: tuple[str, bytes] | None = None) -> tuple[NextSendCpu, list[bytes]]:
    cpu = NextSendCpu(next_uart, mode="send")
    text = arg.encode("latin1") + b"\0"
    cpu.mem[0x6000 : 0x6000 + len(text)] = text
    cpu.pair(2, 0x6000)
    statuses: list[bytes] = []
    cpu.hook("Display.showStatus", lambda c: statuses.append(
        bytes(c.mem[c.pair(2) :]).split(b"\0", 1)[0]))
    if single_file is not None:
        name, data = single_file
        cpu.esx_files = {name: data}
    if tree is not None:
        def build(node, path):
            entries = cpu.esx_dir_entries[path] = []
            for k, v in node.items():
                if isinstance(v, dict):
                    entries.append((0x10, k))
                    build(v, f"{path}/{k}")
                else:
                    entries.append((0, k))
                    cpu.esx_files[f"{path}/{k}"] = v

        cpu.esx_dir_entries = {}
        cpu.esx_files = {}
        root = next(iter(tree))
        build(tree[root], root)
    return cpu, statuses


class TestP2pExecution(unittest.TestCase):
    def test_all_four_target_combinations_folder_zero_byte_and_ff_runs(self):
        """Real SND <-> Real RCV across Next->Next, Next->Classic, Classic->Next, Classic->Classic."""
        ff_payload = b"\xFF" * 320 + bytes(range(256)) + b"\x00\x55\xAA\xFF" * 70
        nested_payload = bytes((i * 29 + 7) & 0xFF for i in range(2500))
        tree = {
            "PACK": {
                "EMPTY.BIN": b"",
                "FFRUN.BIN": ff_payload,
                "SUB": {"NESTED.TAP": nested_payload},
            }
        }
        expected = {
            "PACK/EMPTY.BIN": b"",
            "PACK/FFRUN.BIN": ff_payload,
            "PACK/SUB/NESTED.TAP": nested_payload,
        }
        for s_next, r_next, expect_manifest_ack in (
            (True, True, b"OX\r\n"),    # Next -> Next (masked XN)
            (True, False, b"OT\r\n"),   # Next -> Classic (unmasked TN)
            (False, True, b"OT\r\n"),   # Classic -> Next (unmasked TN)
            (False, False, b"OT\r\n"),  # Classic -> Classic (unmasked TN)
        ):
            with self.subTest(sender_next=s_next, receiver_next=r_next):
                sender, statuses = _make_sender(s_next, '192.168.0.64 6144 "PACK"', tree=tree)
                receiver = (
                    NextReceiverCpu(legacy_flow=False)
                    if r_next
                    else ClassicReceiverCpu(classic_lfn=True)
                )
                net = DualZ80P2pHarness(sender, receiver, passive_recv=r_next)
                net.run()
                self.assertIsNone(receiver.aborted)
                self.assertTrue(receiver.completed)
                self.assertEqual(sender.r[7], 0, statuses)
                self.assertEqual(net.connections, 2)  # 1 probe + 1 manifest
                self.assertEqual(net.recv_to_sender_replies[1], expect_manifest_ack)
                self.assertEqual(
                    {k: bytes(v) for k, v in receiver.esx_files.items()},
                    expected,
                )
                self.assertIn("PACK", receiver.esx_dirs)
                self.assertIn("PACK/SUB", receiver.esx_dirs)

    def test_next_q3f1k_credit_modes_b16_b2_and_1k_including_large_manifest(self):
        """Test all three q3f1k block sizes (16K XC, 2K TB, 1K TN + >1K manifest)."""
        # 1) Next -> Next (q3f1k, b2, b16): 20 KiB file with #FF runs (XC masked banked) + 0-byte.
        big_ff = b"\xFF" * 4096 + bytes((i * 31 + (i >> 8)) & 0xFF for i in range(16384 + 123))
        sender, statuses = _make_sender(
            True, '192.168.0.122 6144 "B16"',
            tree={"B16": {"ZERO.BIN": b"", "HUGE.BIN": big_ff}},
        )
        receiver = NextReceiverCpu(legacy_flow=True, b2=True, b16=True)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=200_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        # replies[0]=probe banner, replies[1]=q3f1k manifest header credit OK, replies[2]=OX
        self.assertEqual(net.recv_to_sender_replies[1:3], [b"OK\r\n", b"OX\r\n"])
        self.assertEqual(receiver.slot2, 10)  # MMU2 cleanly restored
        self.assertEqual(bytes(receiver.esx_files["B16/ZERO.BIN"]), b"")
        self.assertEqual(bytes(receiver.esx_files["B16/HUGE.BIN"]), big_ff)

        # 2) Classic -> Next (q3f1k, b2, no b16): 5 KiB file -> TB (2 KiB credits).
        mid = bytes((i * 17) & 0xFF for i in range(5123))
        sender, statuses = _make_sender(False, '192.168.0.122 6144 "MID.BIN"',
                                        single_file=("MID.BIN", mid))
        receiver = NextReceiverCpu(legacy_flow=True, b2=True, b16=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=120_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        self.assertEqual(bytes(receiver.esx_files["MID.BIN"]), mid)

        # 3) Classic -> Next (q3f1k 1 KiB only, no b2/b16) + manifest > 1024 B (mid-manifest credit!).
        many = {f"FILE_{i:02d}_LONGNAME_FOR_BIG_MANIFEST.BIN": bytes([i]) * (i + 1)
                for i in range(25)}
        many["BIG1K.BIN"] = bytes((i * 13) & 0xFF for i in range(2500))
        sender, statuses = _make_sender(False, '192.168.0.122 6144 "M1K"', tree={"M1K": many})
        receiver = NextReceiverCpu(legacy_flow=True, b2=False, b16=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=200_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        self.assertEqual(
            {k: bytes(v) for k, v in receiver.esx_files.items()},
            {f"M1K/{k}": v for k, v in many.items()},
        )

    def test_classic_sfn_83_translation_collisions_and_lfn_over65_fallback(self):
        """Next and Classic senders translate long/colliding names to valid Classic 8.3 SFN."""
        folder = {
            "My Games": {
                **{f"Long Game {i:02d}.tap": f"game-{i}".encode() for i in range(11)},
                "README": b"readme-text",
                "sub-dir": {"weird name!.snapshot": b"snap-bytes"},
            }
        }
        expected_sfn = {
            "MY_GAMES/LONG_GAM.TAP": b"game-0",
            **{f"MY_GAMES/LONG_GA{i}.TAP": f"game-{i}".encode() for i in range(1, 10)},
            "MY_GAMES/LONG_G10.TAP": b"game-10",
            "MY_GAMES/README": b"readme-text",
            "MY_GAMES/SUB_DIR/WEIRD_NA.SNA": b"snap-bytes",
        }
        for s_next in (True, False):
            with self.subTest(sender_next=s_next):
                sender, statuses = _make_sender(s_next, '192.168.0.198 6144 "My Games"', tree=folder)
                receiver = ClassicReceiverCpu(classic_lfn=False)
                net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
                net.run(max_rounds=160_000)
                self.assertIsNone(receiver.aborted)
                self.assertTrue(receiver.completed)
                self.assertEqual(sender.r[7], 0, statuses)
                self.assertEqual(
                    {k: bytes(v) for k, v in receiver.esx_files.items()},
                    expected_sfn,
                )

        # Classic LFN peer with a component > 65 chars automatically triggers SFN replanning.
        long_leaf = "A" * 66 + ".BIN"
        sender, statuses = _make_sender(True, f'192.168.0.198 6144 "{long_leaf}"',
                                        single_file=(long_leaf, b"over65"))
        receiver = ClassicReceiverCpu(classic_lfn=True)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run()
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        self.assertEqual(
            {k: bytes(v) for k, v in receiver.esx_files.items()},
            {"AAAAAAAA.BIN": b"over65"},
        )

    def test_old_13x_spectrum_receiver_is_rejected_with_update_message(self):
        """Spectrum receivers without u32 or OT/OX are rejected cleanly (no 2-pass fallback)."""
        files = {"OLD": {"EMPTY.BIN": b"", "PAYLOAD.BIN": bytes(range(256)) * 4}}
        # 1) Probe banner lacks u32 -> stops immediately after probe (1 connection).
        sender, statuses = _make_sender(True, '192.168.0.198 6144 "OLD"', tree=files)
        receiver = ClassicReceiverCpu(classic_lfn=True, old_13x=False)
        paddr = receiver.addr("Wifi.probe_payload")
        probe_bytes = bytearray(receiver.mem[paddr : paddr + 64])
        idx = probe_bytes.index(b",u32")
        probe_bytes[idx : idx + 4] = b",,,,"
        receiver.mem[paddr : paddr + 64] = probe_bytes
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=120_000)
        self.assertEqual(net.connections, 1)
        self.assertEqual(sender.r[7], 1)
        self.assertEqual(statuses[-1], b"Update receiver to 1.4.0+")
        self.assertEqual(receiver.esx_files, {})

        # 2) Probe advertises u32, but manifest receives plain OK instead of OT/OX.
        for s_next, r_next, legacy in ((True, False, False), (False, True, True)):
            with self.subTest(sender_next=s_next, receiver_next=r_next):
                sender, statuses = _make_sender(s_next, '192.168.0.198 6144 "OLD"', tree=files)
                receiver = (
                    NextReceiverCpu(legacy_flow=legacy, b2=True, b16=False, old_13x=True)
                    if r_next
                    else ClassicReceiverCpu(classic_lfn=True, old_13x=True)
                )
                net = DualZ80P2pHarness(sender, receiver, passive_recv=r_next and not legacy)
                net.run(max_rounds=120_000)
                self.assertEqual(sender.r[7], 1)
                self.assertEqual(statuses[-1], b"Update receiver to 1.4.0+")
                self.assertEqual(net.recv_to_sender_replies[1], b"OK\r\n")
                self.assertEqual(receiver.esx_files, {})

    def test_multi_manifest_p2p_reconnects_tcp_per_manifest_cleanly(self):
        """46 files with 80-byte names: 2 manifests on Next, replanned to 1 on Classic sfn."""
        entries = {f"{i:02d}_" + ("X" * 73) + ".BIN": f"file-{i:02d}".encode() for i in range(46)}
        # 1) Next -> Next: 80-byte names stay 80 bytes -> 2 manifests, 3 TCP connections.
        sender, statuses = _make_sender(True, '192.168.0.64 6144 "M"', tree={"M": entries})
        receiver = NextReceiverCpu(legacy_flow=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=True)
        net.run(max_rounds=300_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        self.assertGreaterEqual(net.connections, 3)  # 1 probe + >=2 manifests
        self.assertEqual(
            {k: bytes(v) for k, v in receiver.esx_files.items()},
            {f"M/{k}": v for k, v in entries.items()},
        )

        # 2) Next -> Classic (sfn): initially planned as 2 manifests, replan_sfn shrinks
        #    them to 1 manifest (2 TCP connections total) with unique 8.3 names!
        sender, statuses = _make_sender(True, '192.168.0.198 6144 "M"', tree={"M": entries})
        receiver = ClassicReceiverCpu(classic_lfn=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=300_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        self.assertEqual(net.connections, 2)  # 1 probe + 1 shrunk SFN manifest
        self.assertEqual(len(receiver.esx_files), 46)
        self.assertEqual(
            sorted(bytes(v) for v in receiver.esx_files.values()),
            sorted(entries.values()),
        )

    def test_receiver_break_sends_ca_and_sender_stops_without_unconfirmed(self):
        """BREAK on the receiver sends real CA\\r\\n and the sender stops early cleanly."""
        data = bytes((i * 19 + 3) & 0xFE for i in range(10240))  # 5 blocks, no trailing 0xFF
        sender, statuses = _make_sender(True, '192.168.0.198 6144 "CANCEL.BIN"',
                                        single_file=("CANCEL.BIN", data))
        # Trigger BREAK on receiver after ~1500 RX bytes (mid-file payload).
        receiver = ClassicReceiverCpu(classic_lfn=True, break_after_rx=1500)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=120_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.cancelled)
        self.assertIn(b"CA\r\n", net.recv_to_sender_replies)
        self.assertEqual(sender.r[7], 1)
        self.assertEqual(sender.read("Sender.pending_ack"), 3)
        self.assertEqual(sender.read("UI.send_unconfirmed"), 0)
        self.assertEqual(statuses[-1], b"Cancelled by receiver")
        # Fast-stop verified: full transfer is 10 frames (PING+2 manifest+hdr+5 chunks+CRC).
        self.assertLess(len(net.sender_to_recv_frames), 10)
        self.assertNotEqual(len(net.sender_to_recv_frames[-1]), 2)  # CRC trailer never sent

    def test_z05_trailing_empty_files_succeed_across_all_four_target_pairs(self):
        """Z05 regression: trailing 0-byte files must pass ValidateManifestBudget."""
        for folder_name, files in (
            ("TE", {"A_ONE.BIN": b"x", "Z_EMPTY.BIN": b""}),
            ("EE", {"A.BIN": b"", "B.BIN": b""}),
        ):
            tree = {folder_name: files}
            expected = {f"{folder_name}/{k}": v for k, v in files.items()}
            for s_next, r_next in ((True, True), (True, False), (False, True), (False, False)):
                with self.subTest(folder=folder_name, s_next=s_next, r_next=r_next):
                    sender, statuses = _make_sender(s_next, f'192.168.0.64 6144 "{folder_name}"', tree=tree)
                    receiver = (
                        NextReceiverCpu(legacy_flow=False)
                        if r_next
                        else ClassicReceiverCpu(classic_lfn=True)
                    )
                    net = DualZ80P2pHarness(sender, receiver, passive_recv=r_next)
                    net.run()
                    self.assertIsNone(receiver.aborted)
                    self.assertTrue(receiver.completed)
                    self.assertEqual(sender.r[7], 0, statuses)
                    self.assertEqual({k: bytes(v) for k, v in receiver.esx_files.items()}, expected)

    def test_z01_p2p_rejects_collisions_and_allows_non_colliding_multibatch_sfn(self):
        """Z01 regression: reject Latin-1/SFN/dir collisions before sending; allow 105 unique SFN."""
        # 1) Classic -> Next LFN: café.txt (Latin-1) + cafe.txt collapse to cafe.txt.
        latin_tree = {"L": {b"caf\xe9.txt".decode("latin1"): b"one", "cafe.txt": b"two"}}
        sender, statuses = _make_sender(False, '192.168.0.64 6144 "L"', tree=latin_tree)
        receiver = NextReceiverCpu(legacy_flow=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=True)
        net.run(max_rounds=120_000)
        self.assertEqual(sender.r[7], 1)
        self.assertEqual(statuses[-1], b"Duplicate destination name")
        self.assertEqual(receiver.esx_files, {})

        # 2) Next -> Classic SFN: 100 colliding files across 2 batches.
        col100 = {"C100": {f"Long Game {i:02d}.tap": f"g-{i}".encode() for i in range(100)}}
        sender, statuses = _make_sender(True, '192.168.0.198 6144 "C100"', tree=col100)
        receiver = ClassicReceiverCpu(classic_lfn=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=400_000)
        self.assertEqual(sender.r[7], 1)
        self.assertEqual(statuses[-1], b"Duplicate destination name")
        self.assertEqual(receiver.esx_files, {})

        # 3) Next -> Classic SFN: sibling directories A-B and A_B merge to A_B.
        dir_col = {"D": {"A-B": {"one.txt": b"1"}, "A_B": {"two.txt": b"2"}}}
        sender, statuses = _make_sender(True, '192.168.0.198 6144 "D"', tree=dir_col)
        receiver = ClassicReceiverCpu(classic_lfn=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=120_000)
        self.assertEqual(sender.r[7], 1)
        self.assertEqual(statuses[-1], b"Duplicate destination name")
        self.assertEqual(receiver.esx_files, {})

        # 4) Positive control: 105 non-colliding SFN files across 2 batches succeed intact.
        ok105 = {f"G{i:03d}.BIN": bytes([i & 0xFF]) for i in range(105)}
        sender, statuses = _make_sender(True, '192.168.0.198 6144 "OK105"', tree={"OK105": ok105})
        receiver = ClassicReceiverCpu(classic_lfn=False)
        net = DualZ80P2pHarness(sender, receiver, passive_recv=False)
        net.run(max_rounds=500_000)
        self.assertIsNone(receiver.aborted)
        self.assertTrue(receiver.completed)
        self.assertEqual(sender.r[7], 0, statuses)
        self.assertEqual(
            {k: bytes(v) for k, v in receiver.esx_files.items()},
            {f"OK105/{k}": v for k, v in ok105.items()},
        )


if __name__ == "__main__":
    unittest.main()
