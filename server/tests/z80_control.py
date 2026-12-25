"""Small binary runner for control-path tests, not a Spectrum emulator.

Only the exercised instructions and flags are modeled. Unknown opcodes
fail closed. UART, clock and UI hooks are explicit in each test; there are no
hardware timing, interrupt or disk emulation claims.
"""

import re
import sys
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parents[1]
if str(_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_SERVER_DIR))
from pack_container import load_container_into_mem  # noqa: E402


class Cpu:
    def __init__(
        self,
        next_uart=False,
        *,
        loader=False,
        build_dir=None,
        mount_l2=None,
        mode="recv",
        extra_sections=(),
    ):
        root = build_dir or Path(__file__).resolve().parents[1] / "build"
        self.root = root
        stem = root / "next/brzxn" if next_uart else root / "brzx"
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                stem.with_name(stem.name + ("-loader.sym" if loader else "-audit.sym")).read_text(), re.M
            )
        }
        self.mem = bytearray(65536)
        binary = (stem if loader else stem.with_suffix(".bin")).read_bytes()
        if loader:
            self.mem[0x2000 : 0x2000 + len(binary)] = binary
        else:
            self.container = load_container_into_mem(
                self.mem, binary, mode=mode, extra_ids=tuple(extra_sections)
            )
        self.r = [0] * 8  # B C D E H L (HL) A
        self.alt = [0] * 6
        self.f = 0
        self.sp = 0xFB00
        self.pc = 0
        self.hooks = {}
        self.input = lambda port: 0
        self.output = lambda port, value: None
        self.steps = 0
        if mount_l2 is None:
            mount_l2 = next_uart and not loader
        if mount_l2 and "L2.page" in self.symbols:
            self.mount_l2_driver()

    def mount_l2_driver(self, page=42):
        dot = (self.root / "next/brzxn").read_bytes()
        off = self.symbols["L2_DRV_FILE_OFFSET"]
        size = self.symbols.get("L2_DRIVER_SIZE", 0x2000)
        driver = bytearray(dot[off : off + size])
        for entry in range(self.symbols["L2E_INIT"], self.symbols["L2E_SPLIT_SELECTION"], 3):
            driver[entry] = 0xC9
        self.driver_page = driver.ljust(0x2000, b"\0")
        self.l2_page_num = page
        self.slot2 = self.symbols["L2_DRV_MMU2"]
        self.write("L2.page", page)

    def addr(self, name):
        if name in self.symbols:
            return self.symbols[name]
        for prefix in ("Wifi.", "UI.", "Display.", "EsxDOS.", "Uart."):
            keyed = prefix + name
            if keyed in self.symbols:
                return self.symbols[keyed]
        raise KeyError(name)

    def read(self, name, size=1):
        a = self.addr(name)
        return int.from_bytes(self.mem[a:a + size], "little")

    def write(self, name, value, size=1):
        a = self.addr(name)
        self.mem[a:a + size] = value.to_bytes(size, "little")

    def pair(self, n, value=None):
        if value is None:
            return self.sp if n == 3 else self.r[n * 2] * 256 + self.r[n * 2 + 1]
        value &= 65535
        if n == 3:
            self.sp = value
        else:
            self.r[n * 2:n * 2 + 2] = [value >> 8, value & 255]

    def reg(self, n, value=None):
        if value is None:
            return self.mem[self.pair(2)] if n == 6 else self.r[n]
        if n == 6:
            self.mem[self.pair(2)] = value & 255
        else:
            self.r[n] = value & 255

    def flags(self, value, bits=8):
        self.f = (64 if value & ((1 << bits) - 1) == 0 else 0) | int(
            value < 0 or value >= 1 << bits
        )

    def fetch(self):
        value = self.mem[self.pc]
        self.pc = (self.pc + 1) & 65535
        return value

    def word(self):
        return self.fetch() | self.fetch() << 8

    def push(self, value):
        self.sp = (self.sp - 2) & 65535
        self.mem[self.sp:self.sp + 2] = (value & 65535).to_bytes(2, "little")

    def pop(self):
        value = int.from_bytes(self.mem[self.sp:self.sp + 2], "little")
        self.sp = (self.sp + 2) & 65535
        return value

    def condition(self, n):
        return (
            not self.f & 64,
            bool(self.f & 64),
            not self.f & 1,
            bool(self.f & 1),
            not self.f & 4,
            bool(self.f & 4),
            not self.f & 128,
            bool(self.f & 128),
        )[n]

    def nextreg(self, reg, value):
        """Model MMU2 switching when the Next L2 driver page is mounted."""
        if reg == 0x52 and hasattr(self, "driver_page") and self.slot2 != value:
            assert value in (self.l2_page_num, self.symbols["L2_DRV_MMU2"])
            self.driver_page, self.mem[0x4000:0x6000] = self.mem[0x4000:0x6000], self.driver_page
            self.slot2 = value

    def hook(self, name, action=lambda cpu: None):
        self.hooks[self.addr(name)] = action

    def run(self, name, stops=(), limit=200000):
        self.pc = self.addr(name)
        stops = {self.addr(s): s for s in stops}
        self.push(0)
        for _ in range(limit):
            if self.pc == 0 or self.pc in stops:
                return stops.get(self.pc)
            if self.pc in self.hooks:
                self.hooks[self.pc](self)
                self.pc = self.pop()
            else:
                self.step()
        raise AssertionError(f"instruction limit at {self.pc:04x}")

    def step(self):
        self.steps += 1
        at = self.pc
        op = self.fetch()
        if op == 0:
            return
        if op in (0xF3, 0xFB):
            self.interrupts = op == 0xFB
        elif 0x40 <= op <= 0x7F and op != 0x76:
            self.reg((op >> 3) & 7, self.reg(op & 7))
        elif op & 0xC7 == 0x06:
            self.reg((op >> 3) & 7, self.fetch())
        elif op & 0xCF == 0x01:
            self.pair((op >> 4) & 3, self.word())
        elif op in (0x02, 0x12):
            self.mem[self.pair(op >> 4)] = self.r[7]
        elif op in (0x0A, 0x1A):
            self.r[7] = self.mem[self.pair(op >> 4)]
        elif op in (0x22, 0x2A, 0x32, 0x3A):
            a = self.word()
            if op == 0x22:
                self.mem[a:a + 2] = self.pair(2).to_bytes(2, "little")
            elif op == 0x2A:
                self.pair(2, int.from_bytes(self.mem[a:a + 2], "little"))
            elif op == 0x32:
                self.mem[a] = self.r[7]
            else:
                self.r[7] = self.mem[a]
        elif op & 0xCF in (0x03, 0x0B):
            n = (op >> 4) & 3
            self.pair(n, self.pair(n) + (1 if op & 15 == 3 else -1))
        elif op & 0xC7 in (0x04, 0x05):
            n = (op >> 3) & 7
            carry = self.f & 1
            v = (self.reg(n) + (1 if op & 7 == 4 else -1)) & 255
            self.reg(n, v)
            self.flags(v)
            self.f |= carry | (v & 128)
        elif op & 0xCF == 0x09:
            v = self.pair(2) + self.pair((op >> 4) & 3)
            self.f = (self.f & 64) | int(v > 65535)
            self.pair(2, v)
        elif 0x80 <= op <= 0xBF or op & 0xC7 == 0xC6:
            v = self.reg(op & 7) if op < 0xC0 else self.fetch()
            kind, a, carry = (op >> 3) & 7, self.r[7], self.f & 1
            result = (a + v, a + v + carry, a - v, a - v - carry,
                      a & v, a ^ v, a | v, a - v)[kind]
            self.flags(result)
            self.f |= result & 128  # S for JP P/M after 8-bit ALU operations
            if kind != 7:
                self.r[7] = result & 255
        elif op in (0x07, 0x0F, 0x17, 0x1F):
            a, carry = self.r[7], self.f & 1
            if op in (0x07, 0x17):
                self.r[7] = ((a << 1) | (a >> 7 if op == 7 else carry)) & 255
                carry = a >> 7
            else:
                self.r[7] = (a >> 1) | ((a & 1 if op == 15 else carry) << 7)
                carry = a & 1
            self.f = (self.f & 64) | carry
        elif op == 0x37:
            self.f |= 1
        elif op == 0x3F:  # CCF; Z unchanged
            self.f ^= 1
        elif op in (0x18, 0x20, 0x28, 0x30, 0x38, 0x10):
            offset = self.fetch()
            if op == 0x10:
                self.r[0] = (self.r[0] - 1) & 255
                take = bool(self.r[0])
            else:
                take = op == 0x18 or self.condition((op - 0x20) >> 3)
            if take:
                self.pc = (self.pc + (offset if offset < 128 else offset - 256)) & 65535
        elif op in (0xC3, 0xCD) or op & 0xC7 in (0xC2, 0xC4):
            dest = self.word()
            if op in (0xC3, 0xCD) or self.condition((op >> 3) & 7):
                if op == 0xCD or op & 7 == 4:
                    self.push(self.pc)
                self.pc = dest
        elif op == 0xC9 or op & 0xC7 == 0xC0:
            if op == 0xC9 or self.condition((op >> 3) & 7):
                self.pc = self.pop()
        elif op & 0xCF in (0xC1, 0xC5):
            n = (op >> 4) & 3
            if op & 15 == 5:
                self.push(self.r[7] << 8 | self.f if n == 3 else self.pair(n))
            else:
                v = self.pop()
                if n == 3:
                    self.r[7], self.f = v >> 8, v & 255
                else:
                    self.pair(n, v)
        elif op == 0xEB:
            self.r[2:4], self.r[4:6] = self.r[4:6], self.r[2:4]
        elif op == 0xE3:  # EX (SP),HL; SP and flags unchanged
            value = self.pop()
            self.push(self.pair(2))
            self.pair(2, value)
        elif op == 0xD9:
            self.r[:6], self.alt = self.alt, self.r[:6]
        elif op == 0xCB:
            cb = self.fetch()
            n, kind = cb & 7, (cb >> 3) & 7
            v, carry = self.reg(n), self.f & 1
            if cb >> 6 == 1:
                self.f = carry | (0 if v & (1 << kind) else 64)
            elif cb >> 6 in (2, 3):
                self.reg(n, v & ~(1 << kind) if cb >> 6 == 2 else v | (1 << kind))
            elif cb >> 6 == 0 and kind in (2, 3, 4, 7):
                if kind in (2, 4):
                    result, out = (v << 1) | (carry if kind == 2 else 0), v >> 7
                else:
                    result, out = (v >> 1) | (carry << 7 if kind == 3 else 0), v & 1
                self.reg(n, result)
                self.flags(result & 255)
                self.f |= out
            else:
                raise AssertionError(f"unmodeled CB {cb:02x}")
        elif op == 0xDB:  # IN A,(n) uses the old A for the high port byte.
            self.r[7] = self.input(self.r[7] << 8 | self.fetch())
        elif op == 0xED:
            ed = self.fetch()
            n = (ed >> 4) & 3
            if ed == 0x57:  # LD A, I; P/V = IFF2
                self.r[7] = 0
                self.f = (self.f & 1) | (4 if getattr(self, "interrupts", False) else 0)
            elif ed == 0xA3:  # OUTI
                b = (self.r[0] - 1) & 255
                self.r[0] = b
                hl = self.pair(2)
                self.output(self.pair(0), self.mem[hl])
                self.pair(2, hl + 1)
                self.f = (self.f & 1) | (64 if b == 0 else 0)
            elif ed == 0xA0:  # LDI sets P/V while BC remains nonzero
                self.mem[self.pair(1)] = self.mem[self.pair(2)]
                self.pair(2, self.pair(2) + 1)
                self.pair(1, self.pair(1) + 1)
                self.pair(0, self.pair(0) - 1)
                self.f = (self.f & 0xC1) | (4 if self.pair(0) else 0)
            elif ed == 0xB0:  # LDIR; Z/C unchanged, sequential copies may overlap
                source, dest = self.pair(2), self.pair(1)
                for _ in range(self.pair(0) or 65536):
                    self.mem[dest] = self.mem[source]
                    source, dest = (source + 1) & 65535, (dest + 1) & 65535
                self.pair(0, 0)
                self.pair(1, dest)
                self.pair(2, source)
            elif ed == 0xB8:  # LDDR; Z/C unchanged, copies downwards
                source, dest = self.pair(2), self.pair(1)
                for _ in range(self.pair(0) or 65536):
                    self.mem[dest] = self.mem[source]
                    source, dest = (source - 1) & 65535, (dest - 1) & 65535
                self.pair(0, 0)
                self.pair(1, dest)
                self.pair(2, source)
            elif ed == 0xA2:  # INI: (HL) = in(BC); HL++; B--
                v = self.input(self.pair(0))
                hl = self.pair(2)
                self.mem[hl] = v
                self.pair(2, hl + 1)
                b = (self.r[0] - 1) & 255
                self.r[0] = b
                self.f = (self.f & 1) | (b & 128) | (64 if b == 0 else 0) | 2
            elif ed == 0x91 or ed == 0x92:  # Next NEXTREG n,n / n,A
                reg = self.fetch()
                self.nextreg(reg, self.fetch() if ed == 0x91 else self.r[7])
            elif ed == 0x30:  # Next MUL D,E; flags unchanged
                self.pair(1, self.r[2] * self.r[3])
            elif ed == 0x31:  # Next ADD HL,A, flags unchanged
                self.pair(2, self.pair(2) + self.r[7])
            elif ed == 0x32:  # Next ADD DE,A, flags unchanged
                self.pair(1, self.pair(1) + self.r[7])
            elif ed == 0x23:  # Next SWAPNIB, flags unchanged
                self.r[7] = (self.r[7] << 4 | self.r[7] >> 4) & 255
            elif ed == 0x56:  # IM 1: no interrupt is modeled
                pass
            elif ed == 0x5F:  # LD A, R
                v = self.steps & 0x7F
                self.r[7] = v
                self.f = (self.f & 1) | (0x40 if not v else 0)
            elif ed == 0x44:  # NEG
                self.flags(-self.r[7])
                self.r[7] = -self.r[7] & 255
            elif ed & 0xCF in (0x42, 0x4A):
                v = self.pair(n) + (self.f & 1)
                result = self.pair(2) + (v if ed & 15 == 10 else -v)
                self.flags(result, 16)
                self.pair(2, result)
            elif ed & 0xCF in (0x43, 0x4B):
                a = self.word()
                if ed & 15 == 3:
                    self.mem[a:a + 2] = self.pair(n).to_bytes(2, "little")
                else:
                    self.pair(n, int.from_bytes(self.mem[a:a + 2], "little"))
            elif ed & 0xC7 == 0x40:
                v, carry = self.input(self.pair(0)), self.f & 1
                self.reg((ed >> 3) & 7, v)
                self.flags(v)
                self.f |= carry | (v & 128)
            elif ed & 0xC7 == 0x41:
                self.output(self.pair(0), self.reg((ed >> 3) & 7))
            else:
                raise AssertionError(f"unmodeled ED {ed:02x}")
        else:
            raise AssertionError(f"unmodeled opcode {op:02x} at {at:04x}")
