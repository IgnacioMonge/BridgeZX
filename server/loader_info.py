"""Bind an assembled server payload to its complete companion dot command."""

import binascii
from pathlib import Path
import sys


if __name__ == "__main__":
    loader = Path(sys.argv[1])
    image = loader.read_bytes()
    info = (
        f"LOADER_SIZE = {len(image)}\nLOADER_CRC = {binascii.crc_hqx(image, 0xFFFF)}\n"
    )
    if len(sys.argv) > 2:
        driver = Path(sys.argv[2]).read_bytes()
        if not image.startswith(driver, 0x2000):
            raise SystemExit(
                "Next loader does not contain the assembled Layer 2 driver"
            )
        info += f"L2_DRIVER_SIZE = {len(driver)}\n"
    loader.with_name("loader_info.inc").write_text(info, encoding="ascii")
