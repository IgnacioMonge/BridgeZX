#!/usr/bin/env python3
"""PyInstaller / direct entry for BridgeZX GUI."""
import sys

from bridgezx.client_update import bootstrap_command

if __name__ == "__main__":
    bootstrap_result = bootstrap_command(sys.argv[1:])
    if bootstrap_result is not None:
        raise SystemExit(bootstrap_result)

    from bridgezx.gui.app import main

    main()
