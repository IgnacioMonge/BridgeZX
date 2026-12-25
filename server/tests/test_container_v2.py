"""BRX2/BRN2 container format, loader, overlay, and cross-section call-boundary tests."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
ROOT = SERVER.parent
for p in (str(SERVER), str(ROOT / "client")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bridgezx.transfer import validate_server_payload  # noqa: E402
from pack_container import (  # noqa: E402
    PAYLOAD_ADDR,
    PAYLOAD_CORE_ADDR,
    PAYLOAD_HEADER_LEN,
    SEC_CORE,
    SEC_ENTRY_SIZE,
    SEC_ENTRY_STRUCT,
    SEC_FLAG_BOOT,
    SEC_FLAG_ONDEMAND,
    SEC_FLAG_RECV,
    SEC_FLAG_SEND,
    SEC_FLAG_ZX0,
    SEC_INIT,
    SEC_RCV,
    SEC_SND,
    SEC_UART_HI,
    SEC_UPD,
    ZX0_INPLACE_DELTA,
    materialize_ram_image,
    pack_container,
    parse_container,
)
from zx0 import dzx0_v2_decode  # noqa: E402
from test_sender_execution import ClassicLoaderCpu, SenderCpu  # noqa: E402
from z80_control import Cpu  # noqa: E402


class NextLoaderV2Cpu(SenderCpu):
    """Execute the real /DOT/BRZXN loader against virtual /DOT/BRZXN.BIN/BAK files."""

    def __init__(self, args: bytes = b""):
        super().__init__(next_uart=True, embedded=False)
        stem = SERVER / "build/next/brzxn"
        self.symbols = {
            name: int(value, 16)
            for name, value in re.findall(
                r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                stem.with_name("brzxn-loader.sym").read_text(encoding="utf-8"),
                re.M,
            )
        }
        self.mem = bytearray(65536)
        raw = stem.read_bytes()
        self.mem[0x2000 : 0x2000 + min(len(raw), 0x2000)] = raw[:0x2000]
        self.embedded = False
        self.hook("prepare_next_send", lambda c: setattr(c, "f", c.f & ~1))
        self.hook("NextBanner.open", lambda c: None)
        self.mem[0x6000 : 0x6000 + len(args) + 1] = args + b"\0"
        self.pair(2, 0x6000)
        self.sp = 0xFF40
        self.iy = 0x5C3A
        self.esx_files = {}
        self.selected_reg = 0
        self.cpu_speed = 0

    def step(self):
        op, nxt = self.mem[self.pc], self.mem[(self.pc + 1) & 0xFFFF]
        if op == 0xCF and nxt == 0x10:
            super().step()
        elif op == 0xD7:  # RST #10 print
            self.printed.append(self.r[7])
            self.pc = (self.pc + 1) & 0xFFFF
            self.steps += 1
        elif op == 0xED and nxt in (0x78, 0x79):  # IN A,(C) / OUT (C),A
            port = self.pair(0)
            if nxt == 0x79:
                if port == 0x243B:
                    self.selected_reg = self.r[7]
                elif port == 0x253B and self.selected_reg == 0x07:
                    self.cpu_speed = self.r[7]
            else:
                if port == 0x253B and self.selected_reg == 0x07:
                    self.r[7] = self.cpu_speed
                else:
                    self.r[7] = 0
            self.pc = (self.pc + 2) & 0xFFFF
            self.steps += 1
        else:
            super().step()


class TestContainerV2(unittest.TestCase):
    def assert_container_loaded(self, mem: bytearray, image: bytes, *, mode: str):
        info = parse_container(image)
        self.assertEqual(
            bytes(mem[PAYLOAD_ADDR : PAYLOAD_ADDR + info.header_size]),
            image[: info.header_size],
        )
        mask = SEC_FLAG_BOOT | (SEC_FLAG_RECV if mode == "recv" else SEC_FLAG_SEND)
        for sec in info.sections:
            if sec.sec_flags & mask:
                raw = (
                    dzx0_v2_decode(sec.data, sec.raw_size)[0]
                    if (sec.sec_flags & SEC_FLAG_ZX0)
                    else sec.data
                )
                self.assertEqual(
                    bytes(mem[sec.load_addr : sec.load_addr + sec.raw_size]),
                    raw,
                    f"Section {sec.sec_id} mismatch in mode={mode}",
                )

    def test_real_release_and_dev_containers_pass_packer_and_client_validation(self):
        targets = (
            ("classic", b"BRX2", SERVER / "build/brzx.bin", SERVER / "build/brzx",
             [SEC_CORE, SEC_RCV, SEC_SND, SEC_INIT, SEC_UPD]),
            ("classic", b"BRX2", SERVER / "build/dev/brzx.bin", SERVER / "build/dev/brzx",
             [SEC_CORE, SEC_RCV, SEC_SND, SEC_INIT, SEC_UPD]),
            ("next", b"BRN2", SERVER / "build/next/brzxn.bin", SERVER / "build/next/brzxn",
             [SEC_CORE, SEC_UART_HI, SEC_RCV, SEC_SND]),
            ("next", b"BRN2", SERVER / "build/dev/next/brzxn.bin", SERVER / "build/dev/next/brzxn",
             [SEC_CORE, SEC_UART_HI, SEC_RCV, SEC_SND]),
        )
        for target, sig, image_path, loader_path, expected_ids in targets:
            with self.subTest(image=str(image_path)):
                raw = image_path.read_bytes()
                info = parse_container(raw)
                self.assertEqual(info.signature, sig)
                self.assertEqual(info.total_size, len(raw))
                self.assertEqual([s.sec_id for s in info.sections], expected_ids)
                self.assertEqual(info.loader_size, loader_path.stat().st_size)
                for sec in info.sections:
                    self.assertTrue(sec.sec_flags & SEC_FLAG_ZX0, f"sec {sec.sec_id} not ZX0")
                    self.assertLess(sec.disk_size, sec.raw_size)
                    decoded, min_delta = dzx0_v2_decode(sec.data, sec.raw_size)
                    self.assertEqual(len(decoded), sec.raw_size)
                    self.assertLessEqual(min_delta, ZX0_INPLACE_DELTA)
                companion = validate_server_payload(image_path, target=target)
                self.assertEqual(companion, (info.loader_size, info.loader_crc))

    def test_next_loader_loads_recv_and_send_modes_and_rejects_corrupt_containers(self):
        image = (SERVER / "build/next/brzxn.bin").read_bytes()
        info = parse_container(image)

        for args, mode in ((b"6144", "recv"), (b"-send pc 6144 A.TAP", "send")):
            with self.subTest(mode=mode):
                cpu = NextLoaderV2Cpu(args)
                cpu.esx_files = {"/DOT/BRZXN.BIN": image}
                stop = cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000)
                self.assertEqual(stop, "PAYLOAD_ADDR")
                self.assertEqual(cpu.esx_closed, [3])
                self.assert_container_loaded(cpu.mem, image, mode=mode)

        # Reject legacy BRN1, missing SEC_CORE, forged raw_size, and 1-bit CRC flip
        # (proving CRC16 fires BEFORE dzx0_v2 touches destination RAM!).
        legacy = bytearray(image)
        legacy[3:7] = b"BRN1"
        no_core = bytearray(image)
        no_core[PAYLOAD_HEADER_LEN] = 99
        corrupt_crc = bytearray(image)
        core_sec = info.sections[0]
        corrupt_crc[core_sec.file_off + 10] ^= 0x01
        forged_raw = bytearray(image)
        SEC_ENTRY_STRUCT.pack_into(
            forged_raw,
            PAYLOAD_HEADER_LEN,
            core_sec.sec_id,
            core_sec.sec_flags,
            core_sec.file_off,
            core_sec.disk_size,
            core_sec.load_addr,
            core_sec.raw_size + 1,
            core_sec.crc16,
        )
        for name, bad in (
            ("legacy_v1", legacy),
            ("no_core", no_core),
            ("corrupt_crc", corrupt_crc),
            ("forged_raw_size", forged_raw),
        ):
            with self.subTest(bad=name):
                cpu = NextLoaderV2Cpu(b"6144")
                sentinel = bytes([0xA5]) * 64
                cpu.mem[PAYLOAD_CORE_ADDR : PAYLOAD_CORE_ADDR + 64] = sentinel
                cpu.esx_files = {"/DOT/BRZXN.BIN": bytes(bad)}
                stop = cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000)
                self.assertIsNone(stop)
                self.assertTrue(bytes(cpu.printed).startswith(b"\rBad BRZXN.BIN"))
                if name == "corrupt_crc":
                    # dzx0_v2 must never have written into CORE load_addr!
                    self.assertEqual(
                        bytes(cpu.mem[PAYLOAD_CORE_ADDR : PAYLOAD_CORE_ADDR + 64]),
                        sentinel,
                    )

    def test_classic_loader_rejects_corrupt_crc_before_decompression(self):
        image = (SERVER / "build/brzx.bin").read_bytes()
        info = parse_container(image)
        core_sec = info.sections[0]
        corrupt = bytearray(image)
        corrupt[core_sec.file_off + 12] ^= 0x80

        cpu = ClassicLoaderCpu()
        cpu.sp = 0xFF50
        cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
        cpu.mem[0x6000:0x6005] = b"6144\0"
        cpu.pair(2, 0x6000)
        sentinel = bytes([0xA5]) * 64
        cpu.mem[PAYLOAD_CORE_ADDR : PAYLOAD_CORE_ADDR + 64] = sentinel
        cpu.esx_files = {"/BIN/BRZX.BIN": bytes(corrupt)}
        stop = cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000)
        self.assertIsNone(stop)
        self.assertIn(b"Bad BRZX.BIN load", bytes(cpu.printed))
        self.assertEqual(
            bytes(cpu.mem[PAYLOAD_CORE_ADDR : PAYLOAD_CORE_ADDR + 64]), sentinel
        )

    def test_classic_load_overlay_upd_happy_path_and_failure_guards(self):
        image = (SERVER / "build/brzx.bin").read_bytes()
        info = parse_container(image)
        upd = next(s for s in info.sections if s.sec_id == SEC_UPD)
        upd_raw, _ = dzx0_v2_decode(upd.data, upd.raw_size)

        # Happy path: live /BIN/BRZX.BIN matches fingerprint + CRC16 -> ZX0 unpacks UPD at #C000.
        cpu = SenderCpu(False, embedded=True, mode="recv")
        cpu.esx_files = {"/BIN/BRZX.BIN": image}
        cpu.mem[upd.load_addr : upd.load_addr + upd.raw_size] = bytes(upd.raw_size)
        cpu.r[7] = SEC_UPD
        self.assertIsNone(cpu.run("LoadOverlay"))
        self.assertEqual(cpu.f & 1, 0)
        self.assertEqual(cpu.esx_closed, [3])
        self.assertEqual(
            bytes(cpu.mem[upd.load_addr : upd.load_addr + upd.raw_size]), upd_raw
        )

        # Corrupt compressed byte in UPD -> CRC16 rejects BEFORE dzx0_v2 touches load_addr!
        corrupt_upd = bytearray(image)
        corrupt_upd[upd.file_off + 5] ^= 0x40
        cpu = SenderCpu(False, embedded=True, mode="recv")
        cpu.esx_files = {"/BIN/BRZX.BIN": bytes(corrupt_upd)}
        sentinel = bytes([0xA5]) * 16
        cpu.mem[upd.load_addr + 32 : upd.load_addr + 48] = sentinel
        cpu.r[7] = SEC_UPD
        self.assertIsNone(cpu.run("LoadOverlay"))
        self.assertEqual(cpu.f & 1, 1)
        self.assertEqual(cpu.esx_closed, [3])
        self.assertEqual(
            bytes(cpu.mem[upd.load_addr + 32 : upd.load_addr + 48]), sentinel
        )

        # Missing file -> CF=1.
        cpu = SenderCpu(False, embedded=True, mode="recv")
        cpu.esx_files = {}
        cpu.r[7] = SEC_UPD
        self.assertIsNone(cpu.run("LoadOverlay"))
        self.assertEqual(cpu.f & 1, 1)

        # Mismatched version on SD (different total_len or loader_crc) -> CF=1.
        mismatched = bytearray(image)
        mismatched[15] ^= 0xFF
        cpu = SenderCpu(False, embedded=True, mode="recv")
        cpu.esx_files = {"/BIN/BRZX.BIN": bytes(mismatched)}
        cpu.r[7] = SEC_UPD
        self.assertIsNone(cpu.run("LoadOverlay"))
        self.assertEqual(cpu.f & 1, 1)
        self.assertEqual(cpu.esx_closed, [3])

        # Unknown section ID -> CF=1 without touching disk.
        cpu = SenderCpu(False, embedded=True, mode="recv")
        cpu.esx_files = {"/BIN/BRZX.BIN": image}
        cpu.r[7] = 99
        self.assertIsNone(cpu.run("LoadOverlay"))
        self.assertEqual(cpu.f & 1, 1)
        self.assertEqual(cpu.esx_calls, [])

        # Refuses to load a section whose load_addr is below buffer (#C000).
        cpu = SenderCpu(False, embedded=True, mode="recv")
        cpu.esx_files = {"/BIN/BRZX.BIN": image}
        cpu.r[7] = SEC_CORE
        self.assertIsNone(cpu.run("LoadOverlay"))
        self.assertEqual(cpu.f & 1, 1)
        self.assertEqual(cpu.esx_calls, [])

    def test_restart_blob_reloads_zx0_container_and_rejects_corrupt_crc(self):
        for next_uart, path, bin_path, extra in (
            (False, "/BIN/BRZX.BIN", SERVER / "build/brzx.bin", (SEC_UPD,)),
            (True, "/DOT/BRZXN.BIN", SERVER / "build/next/brzxn.bin", ()),
        ):
            image = bin_path.read_bytes()
            with self.subTest(next_uart=next_uart, case="ok"):
                cpu = SenderCpu(next_uart, embedded=True, mode="recv", extra_sections=extra)
                if next_uart:
                    cpu.hook("Wifi.Normalize115200")
                    cpu.hook("L2.Free")
                    cpu.hook("Wifi.RxBankFree")
                    cpu.hook("Uart.capDisarm")
                cpu.esx_files = {path: image}
                # Run RestartInstalledPayload -> copies restart_blob_src into queue_buf -> reloads into #8000!
                stop = cpu.run(
                    "Wifi.RestartInstalledPayload", ("PAYLOAD_ADDR",), limit=2000000
                )
                self.assertEqual(stop, "PAYLOAD_ADDR")
                self.assert_container_loaded(cpu.mem, image, mode="recv")

            with self.subTest(next_uart=next_uart, case="corrupt_crc"):
                corrupt = bytearray(image)
                info = parse_container(image)
                corrupt[info.sections[0].file_off + 8] ^= 0x20
                cpu = SenderCpu(next_uart, embedded=True, mode="recv", extra_sections=extra)
                if next_uart:
                    cpu.hook("Wifi.Normalize115200")
                    cpu.hook("L2.Free")
                    cpu.hook("Wifi.RxBankFree")
                    cpu.hook("Uart.capDisarm")
                cpu.esx_files = {path: bytes(corrupt)}
                fatal_addr = cpu.addr("Wifi.restart_blob_src.fatal")
                cpu.symbols["RELOAD_FATAL"] = fatal_addr
                stop = cpu.run(
                    "Wifi.RestartInstalledPayload",
                    ("PAYLOAD_ADDR", "RELOAD_FATAL"),
                    limit=2000000,
                )
                self.assertEqual(stop, "RELOAD_FATAL")

    def test_uncompressed_no_zx0_container_also_loads_via_z80_loaders(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            out_next = Path(td) / "brzxn_raw.bin"
            info = pack_container(
                "next",
                SERVER / "build/next",
                SERVER / "build/next/brzxn-audit.sym",
                out_next,
                compress=False,
            )
            self.assertTrue(all(not (s.sec_flags & SEC_FLAG_ZX0) for s in info.sections))
            raw_img = out_next.read_bytes()
            cpu = NextLoaderV2Cpu(b"6144")
            cpu.esx_files = {"/DOT/BRZXN.BIN": raw_img}
            stop = cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000)
            self.assertEqual(stop, "PAYLOAD_ADDR")
            self.assert_container_loaded(cpu.mem, raw_img, mode="recv")

    def test_cross_overlay_call_audit_prevents_unloaded_overlay_jumps(self):
        """Scan every assembled CALL/JP in every section against allowed live targets."""
        for target, build_dir, lst_name, sym_name in (
            ("classic", SERVER / "build", "brzx-audit.lst", "brzx-audit.sym"),
            ("next", SERVER / "build/next", "brzxn-audit.lst", "brzxn-audit.sym"),
        ):
            with self.subTest(target=target):
                info = parse_container((build_dir / ("brzxn.bin" if target == "next" else "brzx.bin")).read_bytes())
                by_id = {s.sec_id: s for s in info.sections}
                core = by_id[SEC_CORE]
                rcv = by_id[SEC_RCV]
                snd = by_id[SEC_SND]
                core_r = (core.load_addr, core.load_addr + core.raw_size)
                rcv_r = (rcv.load_addr, rcv.load_addr + rcv.raw_size)
                snd_r = (snd.load_addr, snd.load_addr + snd.raw_size)

                def in_range(addr: int, span: tuple[int, int]) -> bool:
                    return span[0] <= addr < span[1]

                # Scan opcodes inside each section's raw binary for absolute CALL/JP
                # instructions (0xC3, 0xC2/CA/D2/DA/E2/EA/F2/FA, 0xCD, 0xC4/CC/D4/DC/E4/EC/F4/FC).
                # Better yet, parse the authoritative sjasmplus listing so data bytes are never misread as opcodes!
                cur_sec = None
                sec_markers = {
                    "DEFINE BUILD_SEC_CORE": SEC_CORE,
                    "DEFINE BUILD_SEC_RCV": SEC_RCV,
                    "DEFINE BUILD_SEC_SND": SEC_SND,
                    "DEFINE BUILD_SEC_INIT": SEC_INIT,
                    "DEFINE BUILD_SEC_UPD": SEC_UPD,
                }
                lst = (build_dir / lst_name).read_text(encoding="utf-8", errors="replace")
                syms = {
                    name: int(val, 16)
                    for name, val in re.findall(
                        r"^(\S+): EQU 0x([0-9A-Fa-f]+)$",
                        (build_dir / sym_name).read_text(encoding="utf-8"),
                        re.M,
                    )
                }
                # Allowed destinations per section:
                # - SND may ONLY call/jp into CORE, SND, or (Next) UART_HI — NEVER RCV/INIT/UPD!
                # - RCV may NEVER call/jp into SND!
                # - UART_HI may ONLY call/jp into CORE or UART_HI — NEVER RCV/SND!
                uart_r = (
                    (by_id[SEC_UART_HI].load_addr, by_id[SEC_UART_HI].load_addr + by_id[SEC_UART_HI].raw_size)
                    if SEC_UART_HI in by_id
                    else (0, 0)
                )
                init_r = (
                    (by_id[SEC_INIT].load_addr, by_id[SEC_INIT].load_addr + by_id[SEC_INIT].raw_size)
                    if SEC_INIT in by_id
                    else (0, 0)
                )
                upd_r = (
                    (by_id[SEC_UPD].load_addr, by_id[SEC_UPD].load_addr + by_id[SEC_UPD].raw_size)
                    if SEC_UPD in by_id
                    else (0, 0)
                )
                # Build reverse symbol map for crisp diagnostics
                addr_names: dict[int, list[str]] = {}
                for n, a in syms.items():
                    addr_names.setdefault(a, []).append(n)

                # Allowed CORE -> overlay references (mode-gated entrypoints or
                # receive-only helpers). Non-address constants (LOADER_CRC) and
                # shared RAM buffer (#C000) are excluded explicitly.
                core_allow = (
                    {
                        "UI.SendStart",
                        "UI.msg_completion_check",
                        "Wifi.init",
                        "Wifi.recv",
                        "Wifi.Wifi_ResetInheritedEsp",
                        "Wifi.CheckBrxqHeader",
                        "Wifi.CheckDiscardLease",
                        "Wifi.CheckUserCancel",
                        "Wifi.Wifi_ManifestIdleAbort",
                    }
                    if target == "next"
                    else {
                        "ConfigureServerPort",
                        "EsxDOS.configureDownloadDir",
                        "EsxDOS.promoteLoader",
                        "Wifi.init",
                        "Wifi.Wifi_RestoreListen",
                        "Wifi.showListeningInfo",
                        "Wifi.recv",
                        "Wifi.CheckBrxqHeader",
                        "Wifi.CheckDiscardLease",
                        "Wifi.CheckUserCancel",
                        "Wifi.Wifi_ManifestIdleAbort",
                        "Wifi.accumulate_hdr_pos",
                        "Wifi.AddWireBytes",
                        "Wifi.Wifi_ProtoAbort",
                        "Wifi.consumeChunk",
                        "Wifi.sendAckFile",
                    }
                )
                core_skip_names = {"buffer", "LOADER_CRC"}

                violations = []
                for line in lst.splitlines():
                    stripped = line.strip()
                    if "org NEXT_UART_HI_ADDR" in line and "~" not in line[:20]:
                        cur_sec = SEC_UART_HI
                        continue
                    for marker, sid in sec_markers.items():
                        if marker in line and "~" not in line[:20]:
                            cur_sec = sid
                            break
                    if cur_sec is None or "~" in line[:20]:
                        continue
                    if cur_sec == SEC_CORE:
                        m_core = re.match(
                            r"^\s*\d+[+ ]*([0-9A-Fa-f]{4})\s+(?:[0-9A-Fa-f]{2}\s+)+(.*)$",
                            line,
                        )
                        if m_core:
                            asm = m_core.group(2).split(";", 1)[0]
                            if re.search(r"\b(?:call|jp|ld|dw)\b", asm, re.I):
                                for tok in re.findall(r"[@A-Za-z_][A-Za-z0-9_.]*", asm):
                                    t = tok.lstrip("@")
                                    if t in core_skip_names:
                                        continue
                                    for cand in (t, "Wifi." + t, "UI." + t, "EsxDOS." + t, "Display." + t):
                                        if cand in syms:
                                            addr = syms[cand]
                                            if (
                                                in_range(addr, rcv_r)
                                                or in_range(addr, init_r)
                                                or in_range(addr, upd_r)
                                                or (target == "next" and in_range(addr, snd_r))
                                            ) and cand not in core_allow:
                                                violations.append(("CORE->overlay", m_core.group(1), cand, hex(addr), stripped))
                                            break
                    m = re.match(
                        r"^\s*\d+[+ ]*([0-9A-Fa-f]{4})\s+([0-9A-Fa-f]{2})\s+([0-9A-Fa-f]{2})\s+([0-9A-Fa-f]{2})\s+(?:call|jp)\b",
                        line,
                        re.I,
                    )
                    if not m:
                        continue
                    pc = int(m.group(1), 16)
                    op = int(m.group(2), 16)
                    if op not in (0xC3, 0xCD, 0xC2, 0xCA, 0xD2, 0xDA, 0xE2, 0xEA, 0xF2, 0xFA,
                                  0xC4, 0xCC, 0xD4, 0xDC, 0xE4, 0xEC, 0xF4, 0xFC):
                        continue
                    dst = int(m.group(3), 16) | (int(m.group(4), 16) << 8)
                    if cur_sec == SEC_SND:
                        # SND cannot jump into INIT (#D000), UPD (#C000 if outside SND), or beyond SND/CORE/UART_HI
                        if not (in_range(dst, core_r) or in_range(dst, snd_r) or in_range(dst, uart_r) or dst < 0x4000):
                            violations.append((cur_sec, hex(pc), hex(dst), addr_names.get(dst, []), stripped))
                        # Also check symbolic target name isn't an RCV-only symbol aliased onto SND's address!
                        m_sym = re.search(r"\b(?:call|jp)\s+(?:(?:nz|z|nc|c|po|pe|p|m)\s*,\s*)?([@A-Za-z_][A-Za-z0-9_.]*)", line, re.I)
                        if m_sym:
                            sname = m_sym.group(1).lstrip("@")
                            if sname.startswith("Wifi.") and sname in syms and in_range(syms[sname], rcv_r):
                                violations.append(("SND->Wifi(RCV)", hex(pc), sname, hex(dst), stripped))
                    elif cur_sec == SEC_RCV:
                        m_sym = re.search(r"\b(?:call|jp)\s+(?:(?:nz|z|nc|c|po|pe|p|m)\s*,\s*)?([@A-Za-z_][A-Za-z0-9_.]*)", line, re.I)
                        if m_sym:
                            sname = m_sym.group(1).lstrip("@")
                            if (sname.startswith("Sender.") or sname in ("UI.ClassicSend", "UI.SendStart")) and sname in syms:
                                violations.append(("RCV->SND", hex(pc), sname, hex(dst), stripped))
                    elif cur_sec == SEC_UART_HI:
                        if not (in_range(dst, core_r) or in_range(dst, uart_r) or dst < 0x4000):
                            violations.append(("UART_HI->overlay", hex(pc), hex(dst), addr_names.get(dst, []), stripped))

                self.assertEqual(violations, [], f"Illegal cross-overlay branches in {target}: {violations}")

    def test_next_loader_enables_28mhz_early_restores_on_exit_and_matches_crc16(self):
        from binascii import crc_hqx

        image = (SERVER / "build/next/brzxn.bin").read_bytes()
        cpu = NextLoaderV2Cpu(b"6144")
        cpu.cpu_speed = 0x00
        seen_open_speed = []
        open_payload_addr = cpu.addr("open_payload")
        orig_step = cpu.step

        def trace_open_speed():
            if cpu.pc == open_payload_addr:
                seen_open_speed.append(cpu.cpu_speed)
            orig_step()

        cpu.step = trace_open_speed
        cpu.esx_files = {"/DOT/BRZXN.BIN": image}
        stop = cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000)
        self.assertEqual(stop, "PAYLOAD_ADDR")
        self.assertEqual(seen_open_speed, [0x03])
        self.assertEqual(cpu.cpu_speed, 0x03)

        # Early exit (missing file, corrupt CRC, or unknown -* option) restores caller speed.
        info = parse_container(image)
        corrupt = bytearray(image)
        corrupt[info.sections[0].file_off + 10] ^= 0x01
        for case, files, args in (
            ("missing_bin", {}, b"6144"),
            ("corrupt_crc", {"/DOT/BRZXN.BIN": bytes(corrupt)}, b"6144"),
            ("unknown_option", {"/DOT/BRZXN.BIN": image}, b"-sned"),
        ):
            with self.subTest(case=case):
                bad_cpu = NextLoaderV2Cpu(args)
                bad_cpu.cpu_speed = 0x01
                bad_cpu.hooks.pop(bad_cpu.addr("prepare_next_send"), None)
                bad_cpu.esx_files = files
                self.assertIsNone(bad_cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
                self.assertEqual(bad_cpu.cpu_speed, 0x01)
                self.assertGreater(len(bad_cpu.printed), 0)

        # Table-driven CRC16-CCITT matches binascii.crc_hqx and preserves BASIC's HL'.
        crc_cpu = NextLoaderV2Cpu()
        crc_cpu.run("crc16_init_table")
        for length in (0, 1, 2, 3, 255, 256, 257, 511, 512, 513, 4096):
            data = bytes(((i * 37 + 11) ^ (i >> 5)) & 0xFF for i in range(length))
            crc_cpu.mem[0x8000 : 0x8000 + length] = data
            crc_cpu.alt[4], crc_cpu.alt[5] = 0x27, 0x58
            crc_cpu.pair(2, 0x8000)
            crc_cpu.pair(0, length)
            self.assertIsNone(crc_cpu.run("crc16_buf"))
            self.assertEqual(crc_cpu.pair(1), crc_hqx(data, 0xFFFF), length)
            self.assertEqual((crc_cpu.alt[4], crc_cpu.alt[5]), (0x27, 0x58))

    def test_a1_check_ok_err_returns_explicit_error_in_send_mode(self):
        """A1 regression: checkAtReply reads ERROR/FAIL tails from CORE, never RCV."""
        for next_uart in (False, True):
            for reply in (b"ERROR\r\n", b"FAIL\r\n"):
                with self.subTest(next_uart=next_uart, reply=reply):
                    cpu = SenderCpu(next_uart, embedded=True, mode="send")
                    cpu.write("Wifi.discard_mode", 0)
                    stream = bytearray(reply)

                    def read_uart(c):
                        if stream:
                            c.r[7] = stream.pop(0)
                            c.f |= 1
                        else:
                            c.f &= ~1

                    cpu.hook("Uart.uartRead", read_uart)
                    if next_uart:
                        cpu.write("Uart._rx_errors", 0)
                    cpu.assert_ok = cpu.run("Wifi.checkOkErr")
                    self.assertIsNone(cpu.assert_ok)
                    self.assertEqual(cpu.f & 1, 1)
                    self.assertNotEqual(cpu.r[7], 0, "ERROR/FAIL misclassified as timeout")

    def test_a3_send_init_clears_discard_mode_before_deadline_checks(self):
        """A3 regression: SendInit zeroes Wifi.discard_mode so CORE never jumps into RCV."""
        for next_uart in (False, True):
            with self.subTest(next_uart=next_uart):
                cpu = SenderCpu(next_uart, embedded=True, mode="send")
                cpu.write("Wifi.discard_mode", 4)
                for lbl in (
                    "UI.QueueDrawTopStatusBody",
                    "UI.QueueTopStatusDone",
                    "UI.putStr64Max",
                    "UI.putStr64",
                    "UI.putChar64",
                    "Display.showStatusNeutral",
                ):
                    cpu.hook(lbl)
                if next_uart:
                    def fake_l2_far(c):
                        ret = int.from_bytes(c.mem[c.sp : c.sp + 2], "little")
                        c.mem[c.sp : c.sp + 2] = ((ret + 1) & 0xFFFF).to_bytes(2, "little")
                        c.f &= ~1

                    cpu.hook("L2.Far", fake_l2_far)
                self.assertIsNone(cpu.run("UI.SendInit"))
                self.assertEqual(cpu.read("Wifi.discard_mode"), 0)

                # Poison ticks past MANIFEST_IDLE_TICK_HI; CheckDiscardLeaseOnly must return cleanly.
                abort_hit = []
                cpu.hook("Wifi.Wifi_ManifestIdleAbort", lambda c: abort_hit.append(True))
                cpu.write("Wifi.operation_state_active", 1)
                cpu.write("UI.xfer_start_frames", 0, 2)
                cpu.write("Wifi.IM2_TICKS", 2000, 4)
                self.assertIsNone(cpu.run("Wifi.CheckDiscardLeaseOnly"))
                self.assertEqual(abort_hit, [])

    def test_a6_loaders_reject_stack_inside_load_ram_without_opening_payload(self):
        """A6 regression: SP inside PAYLOAD_ADDR+1..LOAD_SP_SAFE_HI-1 is rejected early."""
        next_img = (SERVER / "build/next/brzxn.bin").read_bytes()
        for sp, refused in (
            (0x7FFE, False),
            (0x7FFF, True),
            (0x8000, True),
            (0xBFFE, True),
            (0xE23F, True),
            (0xE240, False),
        ):
            with self.subTest(target="next", sp=hex(sp)):
                cpu = NextLoaderV2Cpu(b"6144")
                cpu.cpu_speed = 0x01
                cpu.sp = sp + 2
                cpu.esx_files = {"/DOT/BRZXN.BIN": next_img}
                stop = cpu.run("text", ("open_payload",), limit=500000)
                if refused:
                    self.assertIsNone(stop)
                    self.assertEqual(cpu.esx_calls, [])
                    self.assertEqual(cpu.cpu_speed, 0x01)
                    self.assertIn(b"Stack in load RAM", bytes(cpu.printed))
                else:
                    self.assertEqual(stop, "open_payload")

        # Z02: SP=0x7FFE survives header read into 0x8000 on truncated payload.
        for is_next, path, cls_factory in (
            (False, "/BIN/BRZX.BIN", lambda: ClassicLoaderCpu()),
            (True, "/DOT/BRZXN.BIN", lambda: NextLoaderV2Cpu(b"6144")),
        ):
            with self.subTest(z02_truncated_return_next=is_next):
                cpu = cls_factory()
                cpu.sp = 0x7FFE + 2
                if not is_next:
                    cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
                    cpu.mem[0x6000:0x6005] = b"6144\0"
                    cpu.pair(2, 0x6000)
                cpu.esx_files = {path: b"\xC3\x80\x80" + b"X" * 24}
                self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=500000))
                self.assertNotEqual(cpu.mem[0x7FFE], 0xC3)
                self.assertIn(b"Bad ", bytes(cpu.printed))

        classic_img = (SERVER / "build/brzx.bin").read_bytes()
        for sp, refused in (
            (0x7FFE, False),
            (0x7FFF, True),
            (0x8000, True),
            (0xBFFE, True),
            (0xD7FF, True),
            (0xD800, False),
        ):
            with self.subTest(target="classic", sp=hex(sp)):
                cpu = ClassicLoaderCpu()
                cpu.sp = sp + 2
                cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
                cpu.mem[0x6000:0x6005] = b"6144\0"
                cpu.pair(2, 0x6000)
                cpu.esx_files = {"/BIN/BRZX.BIN": classic_img}
                stop = cpu.run("text", ("open_payload",), limit=500000)
                if refused:
                    self.assertIsNone(stop)
                    self.assertEqual(cpu.esx_calls, [])
                    self.assertIn(b"Stack in load RAM", bytes(cpu.printed))
                else:
                    self.assertEqual(stop, "open_payload")

    def test_a7_loaders_and_reloader_require_mode_sections_and_fallback_to_bak(self):
        """A7 regression: skipping a mandatory section triggers size_error / BAK fallback / fatal."""
        def clear_sec_flags(image: bytes, sec_id: int) -> bytes:
            out = bytearray(image)
            count = out[25]
            for i in range(count):
                off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
                if out[off] == sec_id:
                    out[off + 1] &= ~(SEC_FLAG_BOOT | SEC_FLAG_RECV | SEC_FLAG_SEND)
            return bytes(out)

        classic_img = (SERVER / "build/brzx.bin").read_bytes()
        next_img = (SERVER / "build/next/brzxn.bin").read_bytes()

        # Classic loader: missing SEC_RCV fails without BAK, falls back to valid BAK.
        bad_c = clear_sec_flags(classic_img, SEC_RCV)
        cpu = ClassicLoaderCpu()
        cpu.sp = 0xFF50
        cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
        cpu.mem[0x6000:0x6005] = b"6144\0"
        cpu.pair(2, 0x6000)
        cpu.esx_files = {"/BIN/BRZX.BIN": bad_c}
        self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
        self.assertIn(b"Bad BRZX.BIN size", bytes(cpu.printed))

        cpu = ClassicLoaderCpu()
        cpu.sp = 0xFF50
        cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
        cpu.mem[0x6000:0x6005] = b"6144\0"
        cpu.pair(2, 0x6000)
        cpu.esx_files = {"/BIN/BRZX.BIN": bad_c, "/BIN/BRZX.BAK": classic_img}
        self.assertEqual(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000), "PAYLOAD_ADDR")
        self.assert_container_loaded(cpu.mem, classic_img, mode="recv")

        # Next loader: missing SEC_RCV, SEC_UART_HI (recv), or SEC_SND (send) rejected.
        for args, drop_id in (
            (b"6144", SEC_RCV),
            (b"6144", SEC_UART_HI),
            (b"-send pc 6144 A.TAP", SEC_SND),
        ):
            with self.subTest(next_drop=drop_id, args=args):
                cpu = NextLoaderV2Cpu(args)
                cpu.esx_files = {"/DOT/BRZXN.BIN": clear_sec_flags(next_img, drop_id)}
                self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
                self.assertIn(b"Bad BRZXN.BIN size", bytes(cpu.printed))

        # Warm reloader: missing SEC_RCV (Classic & Next) or SEC_UART_HI (Next) -> RELOAD_FATAL.
        for next_uart, path, img, drop_id, extra in (
            (False, "/BIN/BRZX.BIN", classic_img, SEC_RCV, (SEC_UPD,)),
            (True, "/DOT/BRZXN.BIN", next_img, SEC_RCV, ()),
            (True, "/DOT/BRZXN.BIN", next_img, SEC_UART_HI, ()),
        ):
            with self.subTest(reloader_next=next_uart, drop=drop_id):
                cpu = SenderCpu(next_uart, embedded=True, mode="recv", extra_sections=extra)
                if next_uart:
                    cpu.hook("Wifi.Normalize115200")
                    cpu.hook("L2.Free")
                    cpu.hook("Wifi.RxBankFree")
                    cpu.hook("Uart.capDisarm")
                cpu.esx_files = {path: clear_sec_flags(img, drop_id)}
                cpu.symbols["RELOAD_FATAL"] = cpu.addr("Wifi.restart_blob_src.fatal")
                stop = cpu.run(
                    "Wifi.RestartInstalledPayload",
                    ("PAYLOAD_ADDR", "RELOAD_FATAL"),
                    limit=2000000,
                )
                self.assertEqual(stop, "RELOAD_FATAL")

    def test_z03_loaders_and_reloader_reject_bad_flags_dups_and_overlap(self):
        """Z03 regression: reject SND flags #09->#0D, duplicate sec_id, and active overlap."""
        classic_img = (SERVER / "build/brzx.bin").read_bytes()
        next_img = (SERVER / "build/next/brzxn.bin").read_bytes()

        def flip_snd_recv(image: bytes) -> bytes:
            out = bytearray(image)
            for i in range(out[25]):
                off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
                if out[off] == SEC_SND:
                    out[off + 1] |= SEC_FLAG_RECV  # #09 -> #0D
            return bytes(out)

        def dup_rcv(image: bytes) -> bytes:
            out = bytearray(image)
            count = out[25]
            rcv_entry = None
            for i in range(count):
                off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
                if out[off] == SEC_RCV:
                    rcv_entry = bytes(out[off : off + SEC_ENTRY_SIZE])
            assert rcv_entry is not None
            end_tbl = PAYLOAD_HEADER_LEN + count * SEC_ENTRY_SIZE
            out[end_tbl : end_tbl + SEC_ENTRY_SIZE] = rcv_entry
            out[25] = count + 1
            return bytes(out)

        def overlap_rcv_core(image: bytes) -> bytes:
            out = bytearray(image)
            for i in range(out[25]):
                off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
                if out[off] == SEC_RCV:
                    # Shift load_addr down 16 B into CORE while keeping valid CRC/file bytes.
                    sec_id, sec_flags, file_off, disk, addr, raw, crc = SEC_ENTRY_STRUCT.unpack_from(out, off)
                    SEC_ENTRY_STRUCT.pack_into(out, off, sec_id, sec_flags, file_off, disk, addr - 16, raw, crc)
            return bytes(out)

        def overlap_snd_core(image: bytes) -> bytes:
            out = bytearray(image)
            for i in range(out[25]):
                off = PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE
                if out[off] == SEC_SND:
                    sec_id, sec_flags, file_off, disk, addr, raw, crc = SEC_ENTRY_STRUCT.unpack_from(out, off)
                    SEC_ENTRY_STRUCT.pack_into(out, off, sec_id, sec_flags, file_off, disk, addr - 16, raw, crc)
            return bytes(out)

        for label, mut in (
            ("snd_0d", flip_snd_recv),
            ("dup_rcv", dup_rcv),
            ("overlap_core", overlap_rcv_core),
        ):
            bad_c = mut(classic_img)
            bad_n = mut(next_img)
            next_modes = (b"6144",) if label == "overlap_core" else (b"6144", b"-send pc 6144 A.TAP")
            for args in next_modes:
                with self.subTest(case=label, target="next", args=args):
                    cpu = NextLoaderV2Cpu(args)
                    cpu.esx_files = {"/DOT/BRZXN.BIN": bad_n}
                    self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
                    self.assertIn(b"Bad BRZXN.BIN size", bytes(cpu.printed))
            if label == "overlap_core":
                with self.subTest(case="overlap_snd_core", target="next", args=b"-send pc 6144 A.TAP"):
                    cpu = NextLoaderV2Cpu(b"-send pc 6144 A.TAP")
                    cpu.esx_files = {"/DOT/BRZXN.BIN": overlap_snd_core(next_img)}
                    self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
                    self.assertIn(b"Bad BRZXN.BIN size", bytes(cpu.printed))
            with self.subTest(case=label, target="classic", args=b"6144"):
                cpu = ClassicLoaderCpu()
                cpu.sp = 0xFF50
                cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
                cpu.mem[0x6000:0x6005] = b"6144\0"
                cpu.pair(2, 0x6000)
                cpu.esx_files = {"/BIN/BRZX.BIN": bad_c}
                self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
                self.assertIn(b"Bad BRZX.BIN size", bytes(cpu.printed))
            for next_uart, path, img, extra in (
                (False, "/BIN/BRZX.BIN", bad_c, (SEC_UPD,)),
                (True, "/DOT/BRZXN.BIN", bad_n, ()),
            ):
                with self.subTest(case=label, reloader_next=next_uart):
                    cpu = SenderCpu(next_uart, embedded=True, mode="recv", extra_sections=extra)
                    if next_uart:
                        cpu.hook("Wifi.Normalize115200")
                        cpu.hook("L2.Free")
                        cpu.hook("Wifi.RxBankFree")
                        cpu.hook("Uart.capDisarm")
                    cpu.esx_files = {path: img}
                    cpu.symbols["RELOAD_FATAL"] = cpu.addr("Wifi.restart_blob_src.fatal")
                    stop = cpu.run(
                        "Wifi.RestartInstalledPayload",
                        ("PAYLOAD_ADDR", "RELOAD_FATAL"),
                        limit=2000000,
                    )
                    self.assertEqual(stop, "RELOAD_FATAL")

    def test_z04_classic_send_bad_backup_does_not_overwrite_primary(self):
        """Z04 regression: failed primary open + invalid BAK must not UNLINK/RENAME."""
        image = (SERVER / "build/brzx.bin").read_bytes()
        info = parse_container(image)
        no_snd = bytearray(image)
        for i, sec in enumerate(info.sections):
            if sec.sec_id == SEC_SND:
                no_snd[PAYLOAD_HEADER_LEN + i * SEC_ENTRY_SIZE + 1] = 0
        cpu = ClassicLoaderCpu()
        cpu.sp = 0xFF50
        cpu.mem[23653:23655] = (0x6000).to_bytes(2, "little")
        args = b"-send pc A.TXT\0"
        cpu.mem[0x6000 : 0x6000 + len(args)] = args
        cpu.pair(2, 0x6000)
        cpu.esx_files = {"/BIN/BRZX.BAK": bytes(no_snd)}
        self.assertIsNone(cpu.run("text", ("PAYLOAD_ADDR",), limit=2000000))
        self.assertEqual((cpu.r[7], cpu.f & 1), (6, 1))
        self.assertIn(b"Update BRZX.BIN for -send", bytes(cpu.printed))
        self.assertNotIn(0xAD, cpu.esx_calls)
        self.assertNotIn(0xB0, cpu.esx_calls)


if __name__ == "__main__":
    unittest.main()
