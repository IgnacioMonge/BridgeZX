# BridgeZX 1.0 — Twin Spectrum: multiplatform client

Python **3.10+** client for BridgeZX on the ZX Spectrum (LAIN v2 over TCP `:6144`).

One codebase for **macOS, Windows, and Linux**:

| Interface | Command | Deps |
|-----------|---------|------|
| **Desktop GUI** | `python3 -m bridgezx gui` | `PySide6` |
| **CLI** | `bridgezx probe/send/history` | stdlib |

## Features

- LAIN v2 handshake, queue manifest, CRC-16-CCITT, 8.3 names
- Multi-file queue (add files/folders, **drag & drop**, reorder, remove)
- Automatic one-shot connection check when files enter the queue, plus optional manual probe
- Progress with **file · KB/s · ETA · bytes**
- Cancel in-flight transfer (Send ↔ Cancel)
- IP history (`~/.config/bridgezx/config.json`)
- Dark UI (Qt 6), **About dialog with the current BridgeZX logo**
- macOS `.app`, Windows `.exe`, and Linux packaging scripts

## Run (dev)

```bash
cd client
python3 -m pip install -e ".[dev]"   # PySide6 + optional PyInstaller
python3 -m bridgezx gui
```

CLI:

```bash
python3 -m bridgezx probe 192.168.0.198
python3 -m bridgezx send 192.168.0.198 game.tap extra.dat
python3 -m bridgezx update --target classic 192.168.0.198 ../server/build/brzx.bin
python3 -m bridgezx update --target next 192.168.0.198 ../server/build/next/brzxn.bin
```

## Update a running Spectrum server from GitHub

In the desktop app, enter the running server IP, click the BridgeZX banner,
then choose **Check Updates** in **About BridgeZX**. The app identifies the
connected Classic/Next server, checks the latest stable `BridgeZX` GitHub
release, downloads and SHA-256-verifies the matching payload, installs it, and
confirms the restarted server. Windows, Linux and macOS use the same banner.

The online update replaces only the payload. Install both loader and payload
manually for the first 1.0 upgrade or whenever release notes require it.

## Package

**macOS** (builds `dist.noindex/BridgeZX.app` so Spotlight only sees the installed `/Applications/BridgeZX.app`):

```bash
bash scripts/build-mac-app.sh
open /Applications/BridgeZX.app
# Spotlight: type BridgeZX
```

Set `BRIDGEZX_VENV` to reuse a specific virtual environment, for example:

```bash
BRIDGEZX_VENV="$HOME/.venvs/bridgezx" bash scripts/build-mac-app.sh
```

Re-install only (no rebuild):

```bash
bash scripts/install-mac-app.sh
```

**Windows**:

```powershell
pwsh -File scripts/build-win.ps1
.\dist\BridgeZX\BridgeZX.exe
```

The build uses an isolated `.venv` and, when no venv exists, resolves `py -3`
or `python` from `PATH`. Override the bootstrap interpreter with
`-Python C:\path\to\python.exe` when needed.

**Linux** (builds an application directory in `dist/BridgeZX`):

```bash
# Debian/Ubuntu/Linux Mint build and X11 runtime prerequisites:
sudo apt install python3-venv libxcb-cursor0

bash scripts/build-linux.sh
./dist/BridgeZX/BridgeZX
```

The script creates or reuses `.venv`, installs the declared build
dependencies there, and packages the GUI with PyInstaller. Set `PYTHON` to
select another Python interpreter or `BRIDGEZX_VENV` to use another virtual
environment.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Server (Spectrum SD)

- `/BIN/BRZX` ← stub `server/build/brzx`
- `/BIN/BRZX.BIN` ← payload `server/build/brzx.bin`
- Run: `.brzx [port] [directory]` (defaults: port 6144 and current directory).
- Experimental Next: `/BIN/BRZXN` + `/BIN/BRZXN.BIN`; run `.brzxn [port] [directory]`.
  Install both files when upgrading to the target-specific Next memory layout;
  older loaders reject later Next payloads above 10,960 bytes.
- A missing final directory is created automatically; its parent must already exist.
- For a custom port, invoke the client as `bridgezx --port 7000 send <ip> <files...>`.

## Practical limits

- Hard cap: **2 MiB per file** (server + client).
- WiFi/UART + SD on a real Spectrum is happiest with **small games/assets** (tens–hundreds of KB). Multi‑megabyte transfers can stall or abort under load; that is a link/hardware ceiling more than a UI bug.
