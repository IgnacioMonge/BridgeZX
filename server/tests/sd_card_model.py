"""Standalone host model of the Spectrum Next SPI SD card for CMD17/CMD25 tests."""

from __future__ import annotations

import struct
from collections import deque
from typing import Any

MS = 28_000


class Card:
    """The SD card behind ports E7/EB: the sectors of the model's files.

    As in the core's spi_master.vhd, a read returns the byte of the transfer
    before it and starts the next one, so the first read after a select says
    nothing about the card.
    """

    def __init__(self, machine: Any) -> None:
        self.machine = machine
        self.areas: dict[str, list[tuple[int, int, int]]] = {}  # card, first, sectors
        self.select, self.mode, self.block = 0xFF, 0, None
        self.command, self.reply = bytearray(), deque()
        self.at = self.busy = self.writes = 0
        self.latch = 0xFF
        self.foreign: list[int] = []

    def map(self, name: str) -> list[tuple[int, int, int]]:
        sectors = -(-len(self.machine.disk[name]) // 512)
        pieces = self.machine.faults.get("pieces", (sectors,))
        first, out = 0, []
        for index, size in enumerate(pieces):
            size = min(size, sectors - first)
            out.append((0x12FFF0 + index * 0x10000, first, size))
            first += size
        self.areas = {name: out}
        return out

    def place(self, address: int) -> tuple[bytearray, int] | None:
        for name, areas in self.areas.items():
            for start, first, sectors in areas:
                if start <= address < start + sectors and name in self.machine.disk:
                    return self.machine.disk[name], (first + address - start) * 512
        return None

    def read(self) -> int:
        value, self.latch = self.latch, self.shift()
        return value

    def shift(self) -> int:
        if self.select == 0xFF:
            return 0xFF
        if self.reply:
            return self.reply.popleft()
        return 0 if self.machine.time() < self.busy else 0xFF

    def write(self, value: int) -> None:
        self.latch = 0xFF
        if self.select == 0xFF:
            return
        assert self.machine.time() >= self.busy or self.block is not None, "card is busy"
        if self.block is not None:
            self.block.append(value)
            if len(self.block) == 514:
                self.store(bytes(self.block[:512]))
        elif self.command or value & 0xC0 == 0x40:
            self.command.append(value)
            if len(self.command) == 6:
                self.execute()
        elif self.mode and value == (0xFE if self.mode == 0x58 else 0xFC):
            self.block = bytearray()
        elif self.mode == 0x59 and value == 0xFD:
            self.mode = 0
            self.reply.append(0xFF)
            self.busy = self.machine.time() + self.machine.faults.get("card_busy", MS)
        else:
            assert value == 0xFF, f"byte {value:02X} out of place"

    def execute(self) -> None:
        code, address = self.command[0], int.from_bytes(self.command[1:5], "big")
        self.command.clear()
        if code == 0x51:
            place = self.place(address)
            data = bytes(place[0][place[1] :][:512]) if place else struct.pack(
                "<I", address) * 128
            self.reply.extend(b"\xff\0\xff\xff\xfe" + data.ljust(512, b"\0") + b"\0\0")
        elif code in (0x58, 0x59):
            assert not self.mode
            self.mode, self.at = code, address
            self.reply.extend(b"\xff\0")
        elif code == 0x4C:
            self.mode, self.block = 0, None
            self.reply.extend(b"\xff\0")
        elif code == 0x4D:
            assert not self.mode
            self.reply.extend(b"\xff\0\0")
        else:
            raise AssertionError(f"card command {code:02X}")

    def store(self, data: bytes) -> None:
        faults, self.block = self.machine.faults, None
        self.writes += 1
        if self.writes == faults.get("card_reject"):
            self.reply.append(0x0D)
            return
        place = self.place(self.at)
        if place:
            place[0][place[1] : place[1] + 512] = data
        else:
            self.foreign.append(self.at)
        self.at += 1
        self.reply.append(0xE5)
        stall = self.writes == faults.get("card_stall")
        self.busy = self.machine.time() + (6000 * MS if stall else MS // 4)
        if self.mode == 0x58:
            self.mode = 0
