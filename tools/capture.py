#!/usr/bin/env python3
"""Drive BridgeZX transfers against the emulated Spectrum and capture screens.

Every scenario runs the real client transfer engine against the ZXESPEmu
loopback server and pulls native 512x384 frames through the ZEsarUX remote
protocol, so the captures are the emulator's own framebuffer, never a window
screenshot.  The payload stream is paced to measured hardware throughput so
the on-screen speed and ETA match what a user really sees.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(REPO / "client"))
sys.path.insert(0, str(TOOLS))

import zrcp  # noqa: E402
from bridgezx import constants as C  # noqa: E402
from bridgezx.transfer import (  # noqa: E402
    ProgressSnapshot,
    _abort_socket,
    _transfer_faults,
    probe,
    send_queue,
    wait_until_ready,
)

SHOTS = REPO / "assets/screenshots/release-1.1"
REVIEW = TOOLS / "review"
WORKDIR = Path(tempfile.gettempdir()) / "bridgezx-shots"
IP = "127.0.0.1"

# Measured throughput on real hardware.  The emulated loopback transport is
# orders of magnitude faster, so the server would never accumulate enough
# samples to display a speed or an ETA.  Pacing the payload to these rates
# makes every captured VEL/ETA value match what a user actually sees.
HARDWARE_BYTES_PER_SECOND = {"classic": 6 * 1024, "next": 19 * 1024}
PACED_BLOCK = 512  # small enough to keep the paced stream smooth


class Pacer:
    """Throttle the payload stream to a measured hardware rate.

    The rate is enforced against the *emulated* 50 Hz clock the server itself
    uses for its speed and ETA readouts, not against host wall time.  ZEsarUX
    cannot always sustain real time while the server polls the UART, so wall
    time alone would still leave the displayed speed inflated.
    """

    RESYNC_TICKS = 25  # half an emulated second of protocol gap

    def __init__(self, screen: "zrcp.Screen", bytes_per_second: int) -> None:
        self.screen = screen
        self.ticks_per_byte = screen.TICK_HZ / bytes_per_second
        self.deadline: float | None = None

    def __call__(self, stage: str, count: int) -> None:
        if stage != "payload":
            return
        now = self.screen.ticks()
        # Resynchronise after per-file protocol gaps instead of banking credit.
        if self.deadline is None or now > self.deadline + self.RESYNC_TICKS:
            self.deadline = float(now)
        self.deadline += count * self.ticks_per_byte
        while True:
            pending = self.deadline - self.screen.ticks()
            if pending <= 0:
                return
            time.sleep(min(0.02, pending / self.screen.TICK_HZ))


def paced(session: "Session", target: str, *, header_crc_override=None):
    """Transfer context that reproduces the hardware rate of ``target``."""
    return _transfer_faults(
        header_crc_override=header_crc_override,
        pacing_hook=Pacer(session.screen, HARDWARE_BYTES_PER_SECOND[target]),
    )


class Session:
    """Capture helper bound to one emulator target."""

    def __init__(self, prefix: str) -> None:
        self.screen = zrcp.Screen()
        self.prefix = prefix
        self.output = SHOTS / prefix  # Classic and Next never share a folder
        self.saved: list[str] = []
        self.output.mkdir(parents=True, exist_ok=True)
        REVIEW.mkdir(parents=True, exist_ok=True)
        turbo = self.screen.set_cpu_real_speed()
        print(f"  cpu turbo factor: {turbo} (1 = stock Spectrum speed)")

    def shot(self, name: str) -> Path:
        path = self.output / f"{name}.jpg"
        self.screen.save(path)
        self.saved.append(path.name)
        print(f"    shot {path.name}", flush=True)
        return path

    def close(self) -> None:
        self.screen.close()


# Bottom status line of the BridgeZX display; one frame per distinct message
# is enough to review every transient server state.
STATUS_STRIP = (0, 340, 512, 384)


class Watcher(threading.Thread):
    """Background sampler that keeps one frame per distinct status message."""

    def __init__(self, session: Session, name: str, interval: float = 0.04) -> None:
        super().__init__(daemon=True)
        self.session = session
        self.folder = REVIEW / f"{session.prefix}-{name}"
        self.interval = interval
        self.stopped = threading.Event()
        if self.folder.exists():
            shutil.rmtree(self.folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def run(self) -> None:
        previous = None
        index = 0
        while not self.stopped.is_set():
            try:
                frame = self.session.screen.grab()
            except Exception:  # emulator busy or link closed
                break
            status = frame.crop(STATUS_STRIP).tobytes()
            if status != previous:
                frame.save(self.folder / f"{index:04d}.png")
                previous = status
                index += 1
            self.stopped.wait(self.interval)

    def stop(self) -> None:
        self.stopped.set()
        self.join(timeout=5)
        kept = len(list(self.folder.iterdir()))
        print(f"    watch {self.folder.name}: {kept} status frames", flush=True)


def build_files(specs: list[tuple[str, int]]) -> tuple[list[Path], list[str]]:
    """Materialize local files and return (paths, requested remote names)."""
    if WORKDIR.exists():
        shutil.rmtree(WORKDIR)
    WORKDIR.mkdir(parents=True)
    paths: list[Path] = []
    for index, (remote, size) in enumerate(specs, 1):
        path = WORKDIR / f"{index:03d}-{remote.rsplit('/', 1)[-1]}"
        path.write_bytes(bytes((i * 17 + size) % 256 for i in range(size)))
        paths.append(path)
    return paths, [remote for remote, _ in specs]


def scaled(specs: list[tuple[str, int]], target: str) -> list[tuple[str, int]]:
    """Scale a queue so its visual timing stays comparable across targets.

    Byte-sized entries stay as they are: they exist to show the smallest
    possible transfer.
    """
    ratio = HARDWARE_BYTES_PER_SECOND[target] / HARDWARE_BYTES_PER_SECOND["classic"]
    return [
        (name, size if size <= 64 else round(size * ratio)) for name, size in specs
    ]


def require_ready(target: str) -> None:
    result = probe(IP, port=C.LAIN_PORT, timeout_ms=C.SEND_HANDSHAKE_TIMEOUT_MS)
    if result.status.value != "ready":
        result = wait_until_ready(IP, port=C.LAIN_PORT)
    print(f"  probe: {result.status.value} target={result.target}", flush=True)
    if result.status.value != "ready":
        raise SystemExit(f"server not ready: {result.message}")
    if result.target != target:
        raise SystemExit(f"server target is {result.target}, expected {target}")


def settle() -> None:
    ready = wait_until_ready(IP, port=C.LAIN_PORT)
    print(f"  recovered: {ready.status.value}", flush=True)


# --------------------------------------------------------------------------
# Scenario: hierarchical queue across fifteen remote directories
# --------------------------------------------------------------------------

MULTIDIR = [
    ("ASCII Mix - Queue [2026]/01 - tiny !.bin", 1),
    ("ASCII Mix - Queue [2026]/02 space & plus+.dat", 31),
    ("ASCII Mix - Queue [2026]/Level-1_(A)/03 [brackets] @home.tap", 257),
    ("ASCII Mix - Queue [2026]/Level-1_(A)/04 hash# dollar$.bin", 1023),
    ("ASCII Mix - Queue [2026]/Level-1_(A)/Depth_2+plus/05 semi; comma,.dat", 2048),
    (
        "ASCII Mix - Queue [2026]/Level-1_(A)/Depth_2+plus/Depth 3 (deep)/"
        "06 equals=caret^.tap",
        4097,
    ),
    ("ASCII Mix - Queue [2026]/Other branch {B}/07 apostrophe's file.bin", 511),
    (
        "ASCII Mix - Queue [2026]/Other branch {B}/Sub_dir @2/08 percent% and amp&.dat",
        8192,
    ),
    (
        "ASCII Mix - Queue [2026]/Other branch {B}/Sub_dir @2/Deep-3/"
        "09 backtick` tilde~.tap",
        14336,
    ),
    (
        "ASCII Mix - Queue [2026]/Punct !#$%&()+,-;=@[]^_{}~/10 MIXED_case-123.bin",
        24576,
    ),
    (
        "ASCII Mix - Queue [2026]/Punct !#$%&()+,-;=@[]^_{}~/D2 [x]/D3 {y}/D4 +z/"
        "11 thirty-two K.bin",
        32768,
    ),
    (
        "ASCII Mix - Queue [2026]/Final branch/Deep/Deeper/Deepest/"
        "12 last file.bin",
        6145,
    ),
]


def scenario_multidir(session: Session, target: str) -> None:
    print("\n=== hierarchical queue: 12 files across 15 directories ===")
    require_ready(target)
    paths, names = build_files(scaled(MULTIDIR, target))
    watcher = Watcher(session, "multidir")
    watcher.start()

    def on_info(snapshot: ProgressSnapshot) -> None:
        if snapshot.file_status not in {"ok", "error"}:
            return
        if snapshot.file_index == 5:
            session.shot("multidir-01-nested-tree-in-progress")
        elif snapshot.file_index == 9:
            session.shot("multidir-02-deep-branch-receiving")
        elif snapshot.file_index == 11:
            session.shot("multidir-03-punctuation-names-progress")

    with paced(session, target):
        result = send_queue(
            IP, paths, remote_names=names, port=C.LAIN_PORT, target=target,
            progress_info=on_info,
        )
    time.sleep(0.6)
    session.shot("multidir-04-transfer-completed")
    watcher.stop()
    print(f"  engine: ok={result.files_sent} failed={result.files_failed}")
    settle()


# --------------------------------------------------------------------------
# Scenario: more than 100 small files across a directory tree
# --------------------------------------------------------------------------

BULK_DIRS = [
    "MegaQueue 2026",
    "MegaQueue 2026/Games",
    "MegaQueue 2026/Games/Tapes",
    "MegaQueue 2026/Games/Tapes/Arcade",
    "MegaQueue 2026/Games/Snapshots",
    "MegaQueue 2026/Demos",
    "MegaQueue 2026/Demos/Scene 2026",
    "MegaQueue 2026/Demos/Scene 2026/Music",
    "MegaQueue 2026/Utils",
    "MegaQueue 2026/Utils/Disk Tools",
    "MegaQueue 2026/Docs",
    "MegaQueue 2026/Docs/Manuals",
]
BULK_EXTENSIONS = ("tap", "sna", "scr", "bin", "txt", "z80")


def bulk_specs(target: str, count: int = 101) -> list[tuple[str, int]]:
    """Small files, but large enough that the server refreshes speed and ETA.

    The server only recomputes VEL/ETA once the *current* file has run for a
    whole emulated second (and moved at least 1 KiB), so a queue of sub-second
    files would freeze both readouts at stale values.  Sizing each entry just
    over one second of the target's throughput keeps the files small while the
    readouts stay live.
    """
    unit = HARDWARE_BYTES_PER_SECOND[target]
    specs: list[tuple[str, int]] = []
    for index in range(1, count + 1):
        folder = BULK_DIRS[index % len(BULK_DIRS)]
        extension = BULK_EXTENSIONS[index % len(BULK_EXTENSIONS)]
        size = int(unit * 1.05) + (index * 211) % (unit // 3)
        specs.append((f"{folder}/file{index:03d}.{extension}", size))
    return specs


def scenario_bulk(session: Session, target: str) -> None:
    specs = bulk_specs(target)
    total = sum(size for _, size in specs)
    print(f"\n=== {len(specs)} small files across 12 directories "
          f"({total // 1024} KiB) ===")
    require_ready(target)
    paths, names = build_files(specs)
    watcher = Watcher(session, "bulk")
    watcher.start()
    seen_second_batch = False

    def on_info(snapshot: ProgressSnapshot) -> None:
        nonlocal seen_second_batch
        if (
            not seen_second_batch
            and snapshot.phase == "preparing"
            and snapshot.file_index > 1
        ):
            seen_second_batch = True
            session.shot("bulk-03-preparing-next-batch")
        if snapshot.file_status not in {"ok", "error"}:
            return
        if snapshot.file_index == 35:
            session.shot("bulk-01-receiving-over-100-file-queue")
        elif snapshot.file_index == 98:
            session.shot("bulk-02-first-batch-of-99-almost-done")
        elif snapshot.file_index == 100:
            session.shot("bulk-04-second-batch-in-progress")

    with paced(session, target):
        result = send_queue(
            IP, paths, remote_names=names, port=C.LAIN_PORT, target=target,
            progress_info=on_info,
        )
    time.sleep(0.6)
    session.shot("bulk-05-over-100-files-transfer-completed")
    watcher.stop()
    print(f"  engine: ok={result.files_sent} failed={result.files_failed}")
    settle()


# --------------------------------------------------------------------------
# Scenario: multi-file queue showing the operation-wide ETA
# --------------------------------------------------------------------------

ETA_FILE_BYTES = {"classic": 115_000, "next": 380_000}


def scenario_eta(session: Session, target: str) -> None:
    print("\n=== large queue with operation-wide ETA ===")
    require_ready(target)
    size = ETA_FILE_BYTES[target]
    paths, names = build_files(
        [
            ("Big Payloads/demo-part-1.tap", size),
            ("Big Payloads/demo-part-2.tap", size),
            ("Big Payloads/demo-part-3.tap", size),
        ]
    )
    watcher = Watcher(session, "eta")
    watcher.start()
    marks: set[str] = set()

    def on_info(snapshot: ProgressSnapshot) -> None:
        if snapshot.phase != "file" or not snapshot.bytes_total:
            return
        ratio = snapshot.bytes_sent / snapshot.bytes_total
        if snapshot.file_index == 1 and ratio > 0.20 and "a" not in marks:
            marks.add("a")
            session.shot("eta-01-file-progress-bar-and-speed")
        if snapshot.file_index == 2 and ratio > 0.45 and "b" not in marks:
            marks.add("b")
            session.shot("eta-02-operation-wide-eta")
        if snapshot.file_index == 3 and ratio > 0.7 and "c" not in marks:
            marks.add("c")
            session.shot("eta-03-last-file-of-the-operation")

    with paced(session, target):
        result = send_queue(
            IP, paths, remote_names=names, port=C.LAIN_PORT, target=target,
            progress_info=on_info,
        )
    time.sleep(0.6)
    session.shot("eta-04-large-queue-completed")
    watcher.stop()
    print(f"  engine: ok={result.files_sent} failed={result.files_failed}")
    settle()


# --------------------------------------------------------------------------
# Scenario: one rejected file proves the queue keeps going
# --------------------------------------------------------------------------

CRC_QUEUE = [
    ("Recovery Demo/intro.tap", 6144),
    ("Recovery Demo/screens/title.scr", 6912),
    ("Recovery Demo/screens/loading.scr", 6912),
    ("Recovery Demo/music/theme.pt3", 4096),
    ("Recovery Demo/levels/level-1.bin", 8192),
    ("Recovery Demo/levels/level-2.bin", 8192),
]
CRC_REJECT_INDEX = 3


def scenario_crc(session: Session, target: str) -> None:
    print("\n=== single CRC reject: the queue continues ===")
    require_ready(target)
    paths, names = build_files(scaled(CRC_QUEUE, target))
    watcher = Watcher(session, "crc")

    def crc_override(_path, index, _total, real_crc):
        return (real_crc ^ 0xFFFF) & 0xFFFF if index == CRC_REJECT_INDEX else real_crc

    def on_info(snapshot: ProgressSnapshot) -> None:
        if snapshot.file_status in {"ok", "error"} and snapshot.file_index == 5:
            session.shot("crc-01-rejected-file-queue-continues")

    watcher.start()
    with paced(session, target, header_crc_override=crc_override):
        result = send_queue(
            IP, paths, remote_names=names, port=C.LAIN_PORT, target=target,
            progress_info=on_info,
        )
    time.sleep(0.6)
    session.shot("crc-02-final-summary-with-one-error")
    watcher.stop()
    print(f"  engine: ok={result.files_sent} failed={result.files_failed}")
    settle()


# --------------------------------------------------------------------------
# Scenario: cancelling from the desktop client
# --------------------------------------------------------------------------

CANCEL_BYTES = {"classic": 400_000, "next": 1_200_000}
CANCEL_AFTER = {"classic": 96 * 1024, "next": 300 * 1024}


def scenario_cancel(session: Session, target: str) -> None:
    print("\n=== cancellation from the client and recovery ===")
    require_ready(target)
    paths, names = build_files(
        [("Cancel Demo/big-archive.tap", CANCEL_BYTES[target])]
    )
    watcher = Watcher(session, "cancel")
    watcher.start()
    active: list = []
    cancelled = False

    def on_info(snapshot: ProgressSnapshot) -> None:
        nonlocal cancelled
        if cancelled or snapshot.phase != "file":
            return
        if snapshot.bytes_sent < CANCEL_AFTER[target]:
            return
        cancelled = True
        for sock in list(active):
            _abort_socket(sock)

    try:
        with paced(session, target):
            send_queue(
                IP, paths, remote_names=names, port=C.LAIN_PORT, target=target,
                progress_info=on_info, cancel=lambda: cancelled,
                active_sock=active,
            )
    except InterruptedError:
        pass
    time.sleep(0.8)
    session.shot("cancel-01-cancelled-from-the-client")
    watcher.stop()
    settle()
    session.shot("cancel-02-server-ready-again")


# --------------------------------------------------------------------------
# Scenario: remote payload autoupdate
# --------------------------------------------------------------------------

# BRZX is the reserved solo autoupdate name for both targets; only the payload
# differs.  Sending a Next payload as BRZXN would just store an ordinary file.
UPDATE_NAME = "BRZX"
PAYLOADS = {
    "classic": Path("server/build/brzx.bin"),
    "next": Path("server/build/next/brzxn.bin"),
}


def scenario_update(session: Session, target: str) -> None:
    print("\n=== remote payload autoupdate ===")
    require_ready(target)
    source = REPO / PAYLOADS[target]
    staging = WORKDIR / "update"
    staging.mkdir(parents=True, exist_ok=True)
    payload = staging / UPDATE_NAME
    shutil.copy2(source, payload)
    print(f"  payload: {source.name} ({source.stat().st_size} bytes)")

    watcher = Watcher(session, "update", interval=0.03)
    watcher.start()
    marks: set[str] = set()

    def on_info(snapshot: ProgressSnapshot) -> None:
        if snapshot.phase != "file" or not snapshot.bytes_total:
            return
        if snapshot.bytes_sent > snapshot.bytes_total * 0.5 and "a" not in marks:
            marks.add("a")
            session.shot("update-01-sending-new-server-payload")

    with paced(session, target):
        result = send_queue(
            IP, [payload], remote_names=[UPDATE_NAME], port=C.LAIN_PORT,
            target=target, expected_target=target, progress_info=on_info,
        )
    print(f"  update result: ok={result.ok} {result.message}")
    for delay, name in (
        (0.15, "update-02-updating-server"),
        (0.9, "update-03-applying-update"),
        (3.0, "update-04-restarted-on-the-new-payload"),
    ):
        time.sleep(delay)
        session.shot(name)
    watcher.stop()
    settle()


# --------------------------------------------------------------------------
# Scenario: long file and directory names, native on Next
# --------------------------------------------------------------------------

# Sizes are Classic-scale; scaled() grows them for Next.  The same queue is
# stored and displayed as deterministic 8.3 aliases on Classic and as native
# long names on Next, which makes the pair a direct comparison.
LONG_NAMES = [
    ("ZX Spectrum Next Library/Arcade Conversions/Rainbow Islands.tap", 21_000),
    ("ZX Spectrum Next Library/Arcade Conversions/Ghosts n Goblins.tap", 24_500),
    ("ZX Spectrum Next Library/Demoscene 2026/Vertical Scroller.nex", 27_000),
    ("ZX Spectrum Next Library/Demoscene 2026/Copper Bars Demo.nex", 22_400),
    ("ZX Spectrum Next Library/Music Modules AY/Chiptune Album.pt3", 20_600),
    ("ZX Spectrum Next Library/Screenshots Layer 2/Title Screen.scr", 25_800),
    ("ZX Spectrum Next Library/Utilities and Tools/File Manager.dot", 23_200),
    ("ZX Spectrum Next Library/Documentation/NextZXOS Manual.txt", 26_400),
]


def scenario_longnames(session: Session, target: str) -> None:
    print("\n=== long file and directory names ===")
    require_ready(target)
    paths, names = build_files(scaled(LONG_NAMES, target))
    watcher = Watcher(session, "longnames")
    watcher.start()

    def on_info(snapshot: ProgressSnapshot) -> None:
        if snapshot.file_status not in {"ok", "error"}:
            return
        if snapshot.file_index == 4:
            session.shot("longnames-01-long-names-and-directories")
        elif snapshot.file_index == 7:
            session.shot("longnames-02-deep-named-tree-in-progress")

    with paced(session, target):
        result = send_queue(
            IP, paths, remote_names=names, port=C.LAIN_PORT, target=target,
            progress_info=on_info,
        )
    time.sleep(0.6)
    session.shot("longnames-03-completed-with-long-names")
    watcher.stop()
    print(f"  engine: ok={result.files_sent} failed={result.files_failed}")
    settle()


SCENARIOS = {
    "idle": None,
    "longnames": scenario_longnames,
    "multidir": scenario_multidir,
    "bulk": scenario_bulk,
    "eta": scenario_eta,
    "crc": scenario_crc,
    "cancel": scenario_cancel,
    "update": scenario_update,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("prefix", choices=("classic", "next"))
    parser.add_argument("scenarios", nargs="+", choices=tuple(SCENARIOS))
    args = parser.parse_args()

    C.CHUNK_SIZE = PACED_BLOCK
    session = Session(args.prefix)
    print(f"emulator: {session.screen.machine} zrcp={session.screen.port}")
    try:
        for name in args.scenarios:
            if name == "idle":
                require_ready(args.prefix)
                session.shot("00-server-ready-waiting-for-files")
                continue
            SCENARIOS[name](session, args.prefix)
    finally:
        session.close()
    print("\nsaved:")
    for name in session.saved:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
