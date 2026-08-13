#!/usr/bin/env python3
"""Send a 40-file mixed-CRC batch twice; pass 2 verifies autowakeup.

Usage: python tests/repeat_40_crc_wakeup.py [--once] [spectrum-ip]
"""

from __future__ import annotations

import time
import sys

import manual_multifile_crc as test

SIZES = (
    1, 2, 3, 7, 15, 17, 31, 63, 127, 128,
    255, 257, 511, 512, 767, 1023, 1024, 1536, 2047, 2048,
    3073, 4095, 4096, 5000, 6144, 7001, 8191, 8192, 9999, 10000,
    12001, 12288, 14335, 14336, 16000, 16384, 20001, 24576, 28672, 32768,
)
BAD_INDEXES = {4, 9, 15, 19, 24, 30, 35, 39}
EXTENSIONS = ("DAT", "BIN", "TAP", "BAS", "ZX", "TXT", "RAW", "COD")

test.SPECS = [
    (
        f"{'BAD' if index in BAD_INDEXES else 'FILE'}{index:02d}.{EXTENSIONS[(index - 1) % len(EXTENSIONS)]}",
        size,
        index in BAD_INDEXES,
    )
    for index, size in enumerate(SIZES, 1)
]


def run_when_ready(run: int) -> int:
    for attempt in range(1, 21):
        result = test.main()
        if result != 1:
            return result
        print(f"RUN {run}: server not ready, retry {attempt}/20", flush=True)
        time.sleep(1)
    return 1


def main() -> int:
    once = "--once" in sys.argv
    if once:
        sys.argv.remove("--once")
    runs = (1,) if once else (1, 2)
    for run in runs:
        print(f"\n=== 40-FILE CRC RUN {run}/{len(runs)} ===", flush=True)
        result = run_when_ready(run)
        print(f"RUN_{run}_EXIT={result}", flush=True)
        if result:
            return result
        if run == 1:
            time.sleep(3)
    print("PASS: batch complete" if once else "PASS: second consecutive batch confirms autowakeup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
