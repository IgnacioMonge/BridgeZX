#!/usr/bin/env python3
"""Minimal ZRCP client for ZEsarUX plus a Spectrum screen capture helper."""

from __future__ import annotations

import re
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image

PS_PATTERN = re.compile(r"--remoteprotocol-port\s+(\d+)")
MACHINE_PATTERN = re.compile(r"--machine\s+(\S+)")

# Emulated framebuffer geometry with border enabled, zoom 1.
# machine: (border_left, border_top, paper_w, paper_h, upscale)
GEOMETRY = {
    "ZXUNO": (48, 56, 256, 192, 2),
    "TBBLUE": (96, 112, 512, 384, 1),
}


def emulator_process() -> tuple[int, str]:
    """Return (zrcp_port, machine) of the running ZEsarUX instance."""
    output = subprocess.run(
        ["ps", "-ax", "-o", "command="], capture_output=True, text=True, check=True
    ).stdout
    for line in output.splitlines():
        if "MacOS/zesarux" not in line or "--remoteprotocol-port" not in line:
            continue
        port = PS_PATTERN.search(line)
        machine = MACHINE_PATTERN.search(line)
        if port and machine:
            return int(port.group(1)), machine.group(1).upper()
    raise RuntimeError("No running ZEsarUX with ZRCP enabled")


class Screen:
    """Persistent ZRCP link that renders the native Spectrum paper area."""

    def __init__(self, port: int | None = None, machine: str | None = None) -> None:
        if port is None or machine is None:
            port, machine = emulator_process()
        if machine not in GEOMETRY:
            raise RuntimeError(f"Unsupported machine {machine}")
        self.port = port
        self.machine = machine
        self.geometry = GEOMETRY[machine]
        self._lock = threading.Lock()
        self._tick_base = 0
        self._tick_last = 0
        self._scratch = Path(tempfile.mkdtemp(prefix="bridgezx-shot-"))
        self._sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        self._sock.settimeout(10)
        self._read_prompt()

    def _read_prompt(self) -> str:
        data = bytearray()
        while not data.endswith(b"> "):
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("ZRCP closed the connection")
            data.extend(chunk)
            if len(data) > 1 << 20:
                raise RuntimeError("ZRCP response too long")
        return data.decode("latin-1")

    def _command(self, text: str) -> str:
        self._sock.sendall(text.encode() + b"\n")
        return self._read_prompt()

    def command(self, text: str) -> str:
        with self._lock:
            return self._command(text)

    def grab(self) -> Image.Image:
        """Return the current paper area as a 512x384 RGB image."""
        left, top, width, height, upscale = self.geometry
        # The scratch file is shared, so the dump and the decode stay atomic.
        with self._lock:
            raw = self._scratch / "frame.bmp"
            response = self._command(f'save-screen "{raw}"')
            if "ERROR" in response.upper():
                raise RuntimeError(f"ZRCP rejected save-screen: {response.strip()}")
            with Image.open(raw) as image:
                paper = image.convert("RGB").crop(
                    (left, top, left + width, top + height)
                )
        if upscale != 1:
            paper = paper.resize(
                (width * upscale, height * upscale), Image.Resampling.NEAREST
            )
        return paper

    def save(self, destination: Path) -> Path:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        image = self.grab()
        if destination.suffix.lower() in {".jpg", ".jpeg"}:
            image.save(destination, quality=92, subsampling=0)
        else:
            image.save(destination)
        return destination

    # BridgeZX installs an IM2 handler that counts frame interrupts here.
    # Reading it gives the very clock the server uses for speed and ETA.
    IM2_TICKS = 0xFC00
    TICK_HZ = 50

    def ticks(self) -> int:
        """Monotonic emulated frame-interrupt count (wraparound corrected)."""
        with self._lock:
            reply = self._command(f"read-memory {self.IM2_TICKS} 2")
            raw = bytes.fromhex(reply.split("\n")[0].strip())
            value = raw[0] | raw[1] << 8
            self._tick_base += (value - self._tick_last) % 65536
            self._tick_last = value
            return self._tick_base

    def emulated_seconds(self) -> float:
        return self.ticks() / self.TICK_HZ

    def set_cpu_real_speed(self) -> str:
        """Put the emulated machine at the clock its real counterpart uses.

        ZEsarUX boots ZX-Uno at 14 MHz and TBBlue at 28 MHz.  At those speeds
        the host cannot sustain the UART poll loop in real time: the emulated
        50 Hz clock drifts (measured 12 Hz and 10 Hz respectively) and every
        on-screen speed and ETA inflates by the same factor.  Both machines
        hold a true 50 Hz at 3.5 MHz, and the server still clears 18 KB/s
        there, so the pacer alone sets the transfer rate.
        """
        if self.machine == "ZXUNO":
            self.command("write-port 64571 11")  # FC3B: select SCANDBLCTRL
            self.command("write-port 64827 0")  # FD3B: turbo bits 6-7 = 3.5 MHz
        elif self.machine == "TBBLUE":
            self.command("tbblue-set-register 7 0")  # Next turbo register: 3.5 MHz
        return self.command("get-cpu-turbo-speed").split("\n")[0].strip()

    def text(self) -> str:
        """Return the ZEsarUX OCR transcription of the current screen."""
        raw = self._scratch / "frame.txt"
        self.command(f'save-screen "{raw}"')
        try:
            return raw.read_text(errors="replace")
        except OSError:
            return ""

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


if __name__ == "__main__":
    screen = Screen()
    print(screen.save(Path(sys.argv[1]).expanduser().resolve()))
    screen.close()
