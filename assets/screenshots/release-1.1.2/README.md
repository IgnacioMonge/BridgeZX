# BridgeZX 1.1.2 screenshots

All six release images use an exact 13:10 aspect ratio. Desktop captures retain
the full application; server captures contain only the useful Spectrum screen,
without emulator chrome or surrounding black space.

## Desktop client

| Platform and target | File |
|---|---|
| Windows Classic queue ready | `desktop/windows-classic-queue-ready.png` |
| Windows downloading to Classic | `desktop/windows-classic-transfer-in-progress.png` |
| Windows downloading to Next | `desktop/windows-next-transfer-in-progress.png` |
| Linux downloading | `desktop/linux-transfer-in-progress.png` |
| Linux transfer cancelled | `desktop/linux-transfer-cancelled.png` |
| macOS folder scan summary | `desktop/macos-folder-scan-summary.png` |
| macOS downloading | `desktop/macos-transfer-in-progress.png` |
| macOS About during transfer | `desktop/macos-about-during-transfer.png` |

Each image should show the complete BridgeZX window during a real transfer.
Keep the detected target photo, readiness state, queue, current progress,
speed, ETA, transferred bytes and **Cancel** control visible. Avoid private
paths and unrelated windows.

## Spectrum servers

| Target | File |
|---|---|
| Classic server waiting for files | `classic/server-ready-sd-banner.png` |
| Classic transfer in progress | `classic/server-transfer-in-progress.png` |
| Classic transfer completed | `classic/server-transfer-completed.png` |
| Next server waiting for files | `next/server-ready-sd-banner.png` |
| Next transfer in progress | `next/server-transfer-in-progress.png` |

Both screens show **Waiting for files** with the 1.1.2 patch suffix, platform,
DOS version, uppercase copyright, IP, port, destination and fixed-width SD
meter legible.
