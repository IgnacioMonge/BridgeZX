"""Source guards + host models for BRXQ v3 hierarchical paths."""

from pathlib import Path
import re
import unittest

from z80_control import Cpu

SERVER = Path(__file__).resolve().parents[1]

# Same set as EsxDOS.path_forbidden_chars (without '/').
FORBIDDEN = set(b'\\*?<>|":')


def section(relative: str, start: str, end: str) -> str:
    text = (SERVER / relative).read_text(encoding="utf-8")
    return text.split(start, 1)[1].split(end, 1)[0]


def equ(relative: str, name: str) -> int:
    """Read an assembler `NAME = <decimal>` definition from the source.

    Layout guards assert against the constant instead of its current value, so
    moving a column updates the expectation with the code it documents.
    """
    text = (SERVER / relative).read_text(encoding="utf-8")
    match = re.search(rf"^{name} = (\d+)$", text, re.MULTILINE)
    if match is None:
        raise AssertionError(f"{name} is not defined in {relative}")
    return int(match.group(1))


def build_path_buf_ok(path: bytes) -> bool:
    """Model EsxDOS.buildPathBuf acceptance (no FS side effects).

    Mirrors the Z80 walk: total length 1..127; no empty component (leading '/',
    trailing '/', '//'); no component may start with '.' or end with '.' or
    ' '; and every byte must be printable ASCII outside FORBIDDEN.
    """
    n = len(path)
    if n < 1 or n > 127:
        return False
    for comp in path.split(b"/"):
        if not comp:
            return False
        if comp[0] == ord(".") or comp[-1] in (ord("."), ord(" ")):
            return False
        for c in comp:
            if c < 32 or c >= 127 or c in FORBIDDEN:
                return False
    return True


def path_leaf(path: bytes) -> bytes:
    """Final component after last '/', or whole path when flat."""
    idx = path.rfind(b"/")
    return path if idx < 0 else path[idx + 1 :]


def fold_upper(data: bytes) -> bytes:
    """Model .ohf_fold: only a-z is folded, so '.' and digits stay distinct."""
    return bytes(b & 0xDF if ord("a") <= b <= ord("z") else b for b in data)


def leaf_matches_lain(manifest_path: bytes, lain_name: bytes) -> bool:
    """Model OpenHierarchicalFile leaf vs LAIN FN compare."""
    leaf = path_leaf(manifest_path)
    if not leaf or len(leaf) > 127:
        return False
    if not 1 <= len(lain_name) <= 127:
        return False
    return leaf == lain_name






def protected_target(
    cwd: bytes, relative: bytes, live: bytes, live_dir: bytes = b"BIN"
) -> bool:
    """Model the absolute protected-tree policy used by checkProtectedPath."""
    cwd = fold_upper(cwd)
    relative = fold_upper(relative)
    if len(cwd) >= 3 and cwd[1:3] == b":/":
        cwd = cwd[2:]
    if not cwd.startswith(b"/"):
        return True
    target = cwd.rstrip(b"/") + b"/" + relative
    return (
        target == b"/SYS"
        or target.startswith(b"/SYS/")
        or target == b"/TMP"
        or target.startswith(b"/TMP/")
        or target == b"/" + fold_upper(live_dir) + b"/" + fold_upper(live)
    )


def mkdir_parent_runs(paths: list[bytes]) -> list[bytes]:
    """Parents which require an MKDIR pass with adjacent-parent caching."""
    previous = b""
    runs = []
    for path in paths:
        parent, separator, _ = path.rpartition(b"/")
        if not separator:
            parent = b""
        if parent == previous:
            continue
        previous = parent
        if parent:
            runs.append(parent)
    return runs


class TestDirectoryPolicyExecution(unittest.TestCase):
    def check_build(self, development):
        build = SERVER / ("build/dev" if development else "build")
        for next_uart in (False, True):
            image = build / ("next/brzxn.bin" if next_uart else "brzx.bin")
            if not image.is_file():
                self.skipTest(f"Build {image.relative_to(SERVER)} first")
            cpu = Cpu(next_uart, build_dir=build)
            root = b"C:/" if next_uart else b"/"
            live_dir, live = (b"DOT", b"BRZXN.BIN") if next_uart else (b"BIN", b"BRZX.BIN")
            cases = (
                # Dot argument, firmware CWD, relative file, allowed.
                (b"-unsafe", root, b"SYS/DIR/ONE.TAP", True),
                (b"-UnSaFe", root, b"tmp/TWO.TAP", True),
                (b"-unsafe /SYS", root + b"SYS", b"ONE.TAP", True),
                (b"-unsafe /TMP", root + b"TMP/SUB", b"TWO.TAP", True),
                (b"-unsafe", root, live_dir + b"/" + live.lower(), False),
                (b"-unsafe", root + live_dir, live, False),
                (b"-unsafe", b"BAD", b"ONE.TAP", False),
                (b"-unsafeX", root, b"SYS/ONE.TAP", development),
                (b"", root, b"sys/ONE.TAP", development),
                (b"", root, b"TMP/DIR/TWO.TAP", development),
                (b"/", root, b"sYs/ONE.TAP", development),
                (b"/", root, b"TmP/DIR/TWO.TAP", development),
                (b"/SYS", root + b"SYS", b"ONE.TAP", development),
                (b"", root + b"TMP/SUB/", b"TWO.TAP", development),
                (b"/", root, live_dir + b"/" + live.lower(), False),
                (b"/" + live_dir, root + live_dir + b"/", live, False),
                (b"/", b"BAD", b"ONE.TAP", False),
                (b"", root, live_dir + b"/" + live + b".BAK", True),
                (b"", root, live_dir + b"/" + live + b"/A", True),
                (b"", root, live_dir + b"X/" + live, True),
                (b"", root + live_dir + b"/SUB", live, True),
                (b"", root + live_dir.lower() + b"/", live.lower(), False),
                (b"", root, b"GAMES/ONE.TAP", True),
                (b"/GAMES", root + b"GAMES", b"SYS/ONE.TAP", True),
            )
            for argument, cwd, path, allowed in cases:
                with self.subTest(development=development, next_uart=next_uart,
                                  argument=argument, cwd=cwd, path=path):
                    cpu.mem[0x6000:0x6001 + len(argument)] = argument + b"\0"
                    cpu.pair(2, 0x6000)
                    cpu.run("ConfigureServerPort")
                    directory = cpu.addr("EsxDOS.dir_buffer")
                    cpu.mem[directory:directory + len(cwd) + 1] = cwd + b"\0"
                    dest = cpu.addr("EsxDOS.path_buf")
                    cpu.mem[dest:dest + len(path) + 1] = path + b"\0"
                    cpu.write("EsxDOS.open_path", dest, 2)
                    cpu.run("EsxDOS.checkProtectedPath")
                    self.assertEqual(bool(cpu.f & 1), not allowed)
                    if not allowed:
                        self.assertEqual(cpu.r[7], cpu.addr("EsxDOS.ESXDOS_INTERNAL_PROTECTED"))

    def test_release_directories(self):
        self.check_build(False)

    def test_development_directories(self):
        self.check_build(True)

    def test_classic_lfn_filter_preserves_spelling_and_rejects_invalid_bytes(self):
        cpu = Cpu(False)
        cpu.write("Wifi.probe_lfn", ord("l"))
        dest = cpu.addr("EsxDOS.path_buf")
        for char in range(256):
            path = b"X" + bytes([char]) + b"Y"
            cpu.mem[0x6000:0x6003] = path
            cpu.pair(2, 0x6000)
            cpu.r[0] = len(path)
            cpu.run("EsxDOS.buildPathBuf")
            self.assertEqual(not (cpu.f & 1), build_path_buf_ok(path), path)
            if not cpu.f & 1:
                self.assertEqual(cpu.mem[dest:dest + 4], path + b"\0")

    def test_build_path_buf_rejects_trailing_space_and_dot(self):
        for next_uart in (False, True):
            image = SERVER / "build" / ("next/brzxn.bin" if next_uart else "brzx.bin")
            if not image.is_file():
                self.skipTest(f"Build {image.relative_to(SERVER)} first")
            cpu = Cpu(next_uart)
            if not next_uart:
                cpu.write("Wifi.probe_lfn", ord("l"))
            for path, ok in (
                (b"SYS /x", False),
                (b"DOT/BRZXN.BIN ", False),
                (b"SYS./x", False),
                (b"Folder With Spaces/File.tap", True),
            ):
                with self.subTest(next_uart=next_uart, path=path):
                    cpu.mem[0x6000 : 0x6000 + len(path)] = path
                    cpu.pair(2, 0x6000)
                    cpu.r[0] = len(path)
                    cpu.run("EsxDOS.buildPathBuf")
                    self.assertEqual(not (cpu.f & 1), ok)
                    if not ok:
                        self.assertEqual(cpu.r[7], cpu.addr("EsxDOS.ESXDOS_INTERNAL_BAD_PATH"))


class TestHierarchicalPathModels(unittest.TestCase):
    def test_path_rules_reject_leading_slash_dotdot_and_empty(self):
        for bad in (
            b"",
            b"/GAME.TAP",
            b"../X.TAP",
            b"A/../B.TAP",
            b"./X.TAP",
            b".HIDDEN",
            b"DEMOS\\GAME.TAP",
            b"C:/X.TAP",
            b"A//B.TAP",
            b"DEMOS/",
            b"A/B\x00C.TAP",
            b"A/GA*E.TAP",
            b"A/GA\x7fE.TAP",
            b"A/GA\x80E.TAP",
            b"SYS /x",
            b"DOT/BRZXN.BIN ",
            b"A /B",
            b"FILE ",
        ):
            with self.subTest(path=bad):
                self.assertFalse(build_path_buf_ok(bad))

    def test_path_rules_accept_long_mixed_case_ascii_names(self):
        path127 = b"AAAAAAAA/" * 13 + b"BBBBBB.TAP"
        for good in (
            b"GAME.TAP",
            b"DEMOS/GAME.TAP",
            b"A/B/C.BIN",
            b"UTIL/READ.ME",
            b"LONGNAME.TAP",
            b"Long mixed Case filename.tap",
            b"Folder With Spaces/Another long filename.bas",
            b"A/B/C/D/E.F",
            b"X" * 12,
            b"DIR/" + b"Y" * 12,
            path127,
        ):
            with self.subTest(path=good):
                self.assertTrue(build_path_buf_ok(good), good)
        self.assertFalse(build_path_buf_ok(path127 + b"X"))

    def test_leaf_match_model_is_exact_and_rejects_mismatch(self):
        self.assertTrue(leaf_matches_lain(b"DEMOS/GAME.TAP", b"GAME.TAP"))
        self.assertTrue(
            leaf_matches_lain(
                b"Demos/Long mixed Case filename.tap",
                b"Long mixed Case filename.tap",
            )
        )
        self.assertFalse(leaf_matches_lain(b"DEMOS/game.tap", b"GAME.TAP"))
        self.assertFalse(leaf_matches_lain(b"GAME.TAP", b"game.tap"))
        self.assertFalse(leaf_matches_lain(b"DEMOS/GAME.TAP", b"OTHER.TAP"))
        self.assertFalse(leaf_matches_lain(b"DEMOS/GAME.TAP", b"GAME.TAPX"))
        self.assertFalse(leaf_matches_lain(b"DEMOS/", b"DEMOS"))
        self.assertFalse(leaf_matches_lain(b"A/B.TAP", b""))

    def test_fold_does_not_collapse_digits_or_dot(self):
        # The old blanket `and #DF` mapped '1'->0x11 and '.'->0x0E, so
        # distinct names could compare equal. Only a-z may fold.
        self.assertNotEqual(fold_upper(b"A1.TAP"), fold_upper(b"A\x11\x0eTAP"))
        self.assertEqual(fold_upper(b"a1.tap"), b"A1.TAP")

    def test_protection_uses_the_effective_absolute_target(self):
        live = b"BRZX.BIN"
        for cwd, path in (
            (b"/", b"SYS/X.TAP"),
            (b"/", b"TMP/SUB/X.TAP"),
            (b"/", b"BIN/BRZX.BIN"),
            (b"C:/", b"bin/brzx.bin"),
            (b"/SYS/GAMES", b"X.TAP"),
            (b"/BIN", b"BRZX.BIN"),
        ):
            with self.subTest(cwd=cwd, path=path):
                self.assertTrue(protected_target(cwd, path, live))
        for cwd, path in (
            (b"/GAMES", b"SYS/X.TAP"),
            (b"/", b"SYSTEM/X.TAP"),
            (b"/", b"TMPX/X.TAP"),
            (b"/", b"BIN/OTHER.BIN"),
            (b"/BIN", b"SUB/BRZX.BIN"),
        ):
            with self.subTest(cwd=cwd, path=path):
                self.assertFalse(protected_target(cwd, path, live))

        next_live = b"BRZXN.BIN"
        self.assertTrue(
            protected_target(b"/DOT", next_live, next_live, live_dir=b"DOT")
        )
        self.assertTrue(
            protected_target(b"C:/", b"dot/brzxn.bin", next_live, live_dir=b"DOT")
        )
        self.assertFalse(
            protected_target(b"/BIN", next_live, next_live, live_dir=b"DOT")
        )

    def test_mkdir_pass_is_skipped_only_for_adjacent_equal_parents(self):
        paths = [
            b"A/ONE.TAP",
            b"A/TWO.TAP",
            b"A/B/THREE.TAP",
            b"A/B/FOUR.TAP",
            b"ROOT.TAP",
            b"A/FIVE.TAP",
            b"A/SIX.TAP",
        ]
        self.assertEqual(
            [b"A", b"A/B", b"A"],
            mkdir_parent_runs(paths),
        )


VISIBLE = 11
FIRST_ROW = 6
NAME_MAX = 25


def build_line_table(paths):
    """Model QueueBuildLineTable: one line per file, one per directory header.

    Returns (file_line, total_lines, header_lines) with 0-based display lines.
    """
    file_line = {}
    header_lines = {}
    prev_dir = None
    line = 0
    for i, path in enumerate(paths, start=1):
        d = path[: path.rfind("/") + 1] if "/" in path else ""
        if d != prev_dir:
            prev_dir = d
            if d:
                if line % VISIBLE == VISIBLE - 1:
                    line += 1
                header_lines[line] = d
                line += 1
        file_line[i] = line
        line += 1
    return file_line, line, header_lines


def elide(name, max_len=NAME_MAX):
    """Model QueueDrawElidedName: '~' plus the last whole components."""
    if len(name) <= max_len:
        return name
    tail = name[-(max_len - 1) :]
    cut = tail.find("/")
    return "~" + (tail[cut:] if cut >= 0 else tail)


def middle_elide(name, max_len=NAME_MAX):
    """Model QueueDrawMiddleName: balanced prefix + suffix around '...'."""
    if len(name) <= max_len:
        return name
    visible = max_len - 3
    tail = visible // 2
    head = visible - tail
    return name[:head] + "..." + name[-tail:]


class TestQueueLineLayoutModel(unittest.TestCase):
    def test_headers_take_a_line_and_root_files_take_none(self):
        paths = [
            "ONE.TAP",
            "TWO.TAP",
            "MYGAME/A.ASM",
            "MYGAME/B.ASM",
            "MYGAME/SRC/E.ASM",
        ]
        file_line, total, headers = build_line_table(paths)
        self.assertEqual(file_line, {1: 0, 2: 1, 3: 3, 4: 4, 5: 6})
        self.assertEqual(headers, {2: "MYGAME/", 5: "MYGAME/SRC/"})
        self.assertEqual(total, 7)
        # The header always owns the line directly above its first file.
        self.assertEqual(file_line[3] - 1, 2)
        self.assertEqual(file_line[5] - 1, 5)

    def test_split_directory_only_costs_a_repeated_header(self):
        # The server rule is local, so a client that interleaves directories
        # is ugly, never wrong: every file still gets its own line.
        paths = ["A/X.TAP", "B/Y.TAP", "A/Z.TAP"]
        file_line, total, headers = build_line_table(paths)
        self.assertEqual(sorted(headers.values()), ["A/", "A/", "B/"])
        self.assertEqual(len(set(file_line.values())), len(paths))
        self.assertEqual(total, 6)

    def test_rows_follow_the_line_table_not_the_index(self):
        paths = ["MYGAME/A.ASM", "MYGAME/SRC/E.ASM"]
        file_line, _total, _headers = build_line_table(paths)
        top = 0
        self.assertEqual(file_line[1] - top + FIRST_ROW, FIRST_ROW + 1)
        self.assertEqual(file_line[2] - top + FIRST_ROW, FIRST_ROW + 3)

    def test_pages_are_blocks_of_lines(self):
        paths = [f"D{i // 4}/F{i}.TAP" for i in range(40)]
        file_line, total, headers = build_line_table(paths)
        self.assertGreaterEqual(total, 40 + 10)
        self.assertTrue(all(line % VISIBLE != VISIBLE - 1 for line in headers))
        for idx, line in file_line.items():
            top = line - (line % VISIBLE)
            row = line - top + FIRST_ROW
            self.assertGreaterEqual(row, FIRST_ROW)
            self.assertLess(row, FIRST_ROW + VISIBLE)

    def test_directory_header_never_orphans_at_the_end_of_a_page(self):
        paths = [f"ROOT{i}.TAP" for i in range(10)] + ["DIR/FIRST.TAP"]
        file_line, total, headers = build_line_table(paths)
        self.assertEqual(headers, {11: "DIR/"})
        self.assertEqual(file_line[11], 12)
        self.assertEqual(total, 13)

    def test_elision_keeps_the_tail_and_snaps_to_a_separator(self):
        self.assertEqual(elide("MYGAME/SRC", 22), "MYGAME/SRC")
        self.assertEqual(
            elide("MYGAME/DATA/LEVELS/SUBLEVELS", 22),
            "~/LEVELS/SUBLEVELS",
        )
        # Snapping forward must shorten the draw bound too. Otherwise the
        # renderer leaks bytes from the following manifest entry onto screen.
        self.assertLessEqual(len(elide("ROOT/PARENT/CHILD", 22)), 22)
        # No separator in the tail: the raw tail is drawn.
        self.assertEqual(elide("A/" + "B" * 30, 22), "~" + "B" * 21)
        self.assertEqual(elide("/VERYLONGDIRNAME", 16), "/VERYLONGDIRNAME")

    def test_middle_elision_keeps_identity_and_extension(self):
        self.assertEqual(
            middle_elide("Dustin con nombre largo.tap", 22),
            "Dustin con...largo.tap",
        )
        self.assertEqual(middle_elide("DentroPrueba"), "DentroPrueba")
        self.assertEqual(len(middle_elide("X" * 40, 18)), 18)


class TestHierarchicalPathSourceGuards(unittest.TestCase):
    def test_brxq_version_3_only_accepted_at_manifest_parse(self):
        queue = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        load = section(
            "modules/queue_ui.asm",
            "QueueLoadManifest:",
            "QueueDrawManifestPage:",
        )
        self.assertIn("QUEUE_MANIFEST_VERSION = 3", queue)
        self.assertIn("QUEUE_MANIFEST_HEADER_BYTES = 40", queue)
        self.assertNotIn("QUEUE_MANIFEST_VERSION_PATHS", queue)
        self.assertNotIn("entry_actual", queue)
        self.assertNotIn("queue_files_ptr", queue)
        self.assertIn("call CheckBrxqHeader", load)
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        hdr = section("modules/net.asm", "CheckBrxqHeader:", "ManifestMatchesActiveOperation:")
        self.assertIn(
            "ld de, ManifestMatchesActiveOperation.magic\n"
            "    ld b, 5\n"
            "    call CompareDeHl",
            hdr,
        )
        self.assertIn(
            'brxq_magic: db "BRXQ", QUEUE_MANIFEST_VERSION',
            net,
        )
        self.assertIn(".magic = brxq_magic", net)
        # Manifest entry name_len 1..127 (MAX_REL_PATH)
        self.assertIn(
            "cp 1\n    jr c, .bad\n    cp MAX_REL_PATH + 1\n    jr nc, .bad",
            load,
        )

    def test_lain_name_len_routes_manifest_leaf_to_path_buf(self):
        meta = section("modules/net.asm", ".meta_store:", ".phase3:")
        phase3 = section("modules/net.asm", ".phase3:", ".p3_done:")
        self.assertIn("ld a, (hdr_buf+2)  : ld (name_len), a", meta)
        self.assertIn("cp 1 : jp c, .badNameLen", meta)
        self.assertIn("cp MAX_REL_PATH + 1", meta)
        self.assertIn("cp 13 : jp nc, .badNameLen", meta)
        self.assertIn("call SelectLainNameBuffer", phase3)

    def test_path_buf_validates_every_component_off_the_wire(self):
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        bp = section("modules/esxdos.asm", "buildPathBuf:", "makePathDirs:")
        layout = (SERVER / "payload_layout.inc").read_text(encoding="utf-8")
        self.assertIn("MAX_REL_PATH = 127", layout)
        self.assertIn("PATH_MAX = MAX_REL_PATH", esx)
        # path_buf lives in uninit RAM, so its PATH_MAX + 1 extent is guarded at
        # assembly time instead of by a `ds` directive reserving image bytes.
        self.assertIn("path_buf = #7D80", esx)
        self.assertIn(
            "ASSERT EsxDOS.path_buf + EsxDOS.PATH_MAX + 1 <= EsxDOS.dir_buffer",
            (SERVER / "dot.asm").read_text(encoding="utf-8"),
        )
        self.assertIn("cp PATH_MAX + 1\n    jr nc, .bp_bad", bp)
        # No component may start with '.', which blocks "." and ".."
        self.assertIn("cp '.'                      ; blocks", bp)
        # Empty path, empty component (leading '/' or '//'), trailing '/'
        self.assertEqual(3, bp.count("or a\n    jr z, .bp_bad"))
        # Classic validates DOS 8.3 aliases; Next keeps the long-name path.
        self.assertIn("call .bp_classic_ok", bp)
        self.assertIn("cp 3", bp)
        self.assertIn("cp 8", bp)
        self.assertNotIn("ld de, filename", bp)
        # Long-name bytes go through the shared forbidden table; '/' is a
        # separator before the filter runs.
        self.assertIn("ld hl, path_forbidden_chars\n", bp)
        self.assertNotIn(".bp_forbidden:", bp)
        self.assertIn(
            "path_forbidden_chars: db '\\', '*', '?', '<', '>', '|', '\"', ':'\n"
            "PATH_FORBIDDEN_COUNT = $ - path_forbidden_chars",
            esx,
        )
        self.assertIn("cp ' '\n    ret c", bp)
        self.assertIn("cp 127\n    ccf\n    ret c", bp)
        # esxDOS resolves "SYS." as SYS: every long-name component ends in a
        # non-dot byte. Classic switches to that filter on esxDOS 0.9.0+.
        self.assertEqual(2, bp.count("call .bp_tail"))
        self.assertIn("sub '.'\n    sub 1\n    ret", bp)
        self.assertEqual(1, bp.count("ld a, (Wifi.probe_lfn)\n    cp 'l'"))

    def test_directories_are_created_in_the_manifest_ack_window(self):
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        # Directory preparation happens before the ACK, while the client is
        # idle. Never during payload streaming.
        accept = section(
            "modules/net.asm",
            ".manifest_loaded:",
            ".manifest_disk_full:",
        )
        self.assertIn("call PrecreateManifestDirs", accept)
        self.assertLess(
            accept.index("call PrecreateManifestDirs"),
            accept.index("call UI.QueueCommitManifestView"),
        )
        self.assertLess(
            accept.index("call UI.QueueCommitManifestView"),
            accept.index("call sendManifestAck"),
        )
        self.assertIn("jr c, .manifest_invalid", accept)
        self.assertIn("PrecreateManifestDirs:", net)
        precreate = section(
            "modules/net.asm", "PrecreateManifestDirs:", "StartQueueManifest:"
        )
        self.assertNotIn(".pmd_validate:", precreate)
        self.assertIn("ld (@EsxDOS.path_buf), a", precreate)
        self.assertLess(
            precreate.index("ld (@EsxDOS.path_buf), a"),
            precreate.index(".pmd_loop:"),
        )
        self.assertIn("call EsxDOS.samePathParent", precreate)
        self.assertIn("jr z, .pmd_advance", precreate)
        self.assertEqual(1, precreate.count("call EsxDOS.buildPathBuf"))
        self.assertIn("call nc, EsxDOS.makePathDirs", precreate)
        parent_cache = section(
            "modules/esxdos.asm", "samePathParent:", "makePathDirs:"
        )
        self.assertEqual(2, parent_cache.count("cp '/'"))
        self.assertIn("ld hl, path_buf", parent_cache)
        self.assertIn("ld de, path_buf", parent_cache)
        self.assertIn("cp c", parent_cache)
        self.assertIn("ret nz", parent_cache)
        load = section(
            "modules/queue_ui.asm", "QueueLoadManifest:", "QueueDrawManifestPage:"
        )
        self.assertIn("call EsxDOS.getCurrentDir", load)
        self.assertIn("call EsxDOS.buildPathBuf", load)
        self.assertIn("ld (@EsxDOS.open_path), hl", load)
        self.assertIn("call nc, EsxDOS.checkProtectedPath", load)
        self.assertLess(
            load.index(".name_bounded:"), load.index("call EsxDOS.buildPathBuf")
        )
        self.assertLess(
            load.index("call nc, EsxDOS.checkProtectedPath"),
            load.index("ld (queue_manifest_loaded), a"),
        )
        manifest_complete = section(
            "modules/net.asm", ".manifest_queue_complete:", ".manifest_disk_full:"
        )
        self.assertLess(
            manifest_complete.index("call QueueLoadManifest"),
            manifest_complete.index("call PrecreateManifestDirs"),
        )
        # The per-file open must not touch the CWD or write to the SD.
        open_gate = section(
            "modules/net.asm",
            ".space_normal_file:",
            ".space_opened:",
        )
        self.assertIn("call OpenHierarchicalFile", open_gate)
        admission = section("modules/net.asm", ".p3_file_owned:", ".p3_file_checked:")
        self.assertIn("ld a, (queue_manifest_loaded)\n    or a\n    jp z, Wifi_ProtoAbort", admission)
        self.assertNotIn(".flat_file", open_gate)
        ohf = section(
            "modules/net.asm",
            "OpenHierarchicalFile:",
            "PrecreateManifestDirs:",
        )
        for banned in ("ESX_MKDIR", "ESX_CHDIR", "makePathDirs"):
            self.assertNotIn(banned, ohf)
        self.assertIn("call EsxDOS.buildPathBuf", ohf)
        self.assertIn("jp EsxDOS.prepareValidatedFileAtPath", ohf)
        self.assertNotIn(".ohf_use_flat:", ohf)
        self.assertNotIn("call EsxDOS.setFilenameFromWifi", ohf)
        self.assertIn("ld de, @EsxDOS.path_buf", ohf)
        self.assertIn("cp (hl)", ohf)
        self.assertIn("ld a, @EsxDOS.ESXDOS_INTERNAL_LEAF_MISMATCH\n    scf\n    ret", ohf)
        # MKDIR only exists in the manifest-time helper.
        mpd = section("modules/esxdos.asm", "makePathDirs:", "; ======")
        self.assertIn("ESX ESX_MKDIR", mpd)

    def test_open_by_path_keeps_cwd_fixed_and_drops_session_snapshot(self):
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        net = (SERVER / "modules/net.asm").read_text(encoding="utf-8")
        # The whole session-CWD save/restore machinery is gone: nothing moves
        # the CWD per file, so there is nothing to restore.
        for dead in (
            "session_cwd",
            "snapshotSessionCwd",
            "restoreSessionCwd",
            "ensureRelativePath",
        ):
            self.assertNotIn(dead, esx)
            self.assertNotIn(dead, net)
        # One FOPEN, selected by pointer.
        cached_open = esx.split("prepareValidatedFileAtPath:", 1)[1].split(
            "open_path:", 1
        )[0]
        self.assertIn("call checkProtectedPath", cached_open)
        self.assertIn("jr prepareFileProtectedResult", cached_open)
        self.assertNotIn("getCurrentDir", cached_open)
        self.assertNotIn("prepareFile:", esx)
        self.assertNotIn("checkProtectedDir:", esx)
        self.assertIn("ld hl, (open_path)", esx)
        self.assertEqual(1, esx.count("ESX ESX_FOPEN"))
        self.assertIn("ESX ESX_FOPEN\n    ret c\n    ld (fhandle), a", esx)

    def test_fopen_error_never_prints_uninitialized_control_filename(self):
        error_path = section(
            "modules/net.asm", ".hierCreateFail:", "SelectLainNameBuffer:"
        )
        self.assertNotIn("@EsxDOS.filename", error_path)
        self.assertNotIn("EsxDOS.filename", error_path)
        self.assertNotIn("Display.putStr", error_path)
        self.assertNotIn("printMsg", error_path)

    def test_crc_delete_status_uses_the_current_manifest_leaf(self):
        status = section(
            "modules/ui.asm", "showStatusDeleting:", "msg_status_deleting:"
        )
        self.assertNotIn("EsxDOS.filename", status)
        self.assertIn("call Wifi.QueueFindCurrentName", status)
        self.assertIn("call QueuePathLeafDepth", status)
        self.assertIn("ld b, 12", status)

    def test_dir_buffer_keeps_its_full_256_byte_getcwd_window(self):
        esx = (SERVER / "modules/esxdos.asm").read_text(encoding="utf-8")
        dot = (SERVER / "dot.asm").read_text(encoding="utf-8")
        # NextZXOS F_GETCWD writes the full path; a 128-byte buffer at #7E80
        # would overrun into the #7F00 scratch (hdr_buf/fname_buf).
        self.assertIn("DIR_BUFFER_SIZE = 256\ndir_buffer = #7E00", esx)
        self.assertNotIn("dir_buffer = #7E80", esx)
        self.assertIn(
            "EsxDOS.dir_buffer + EsxDOS.DIR_BUFFER_SIZE <= Wifi.hdr_buf",
            dot,
        )

    def test_line_table_is_built_once_and_looked_up_in_O1(self):
        queue = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        load = section(
            "modules/queue_ui.asm",
            "QueueLoadManifest:",
            "QueueDrawManifestPage:",
        )
        self.assertIn("call UI.QueueBuildLineTable", load)
        # Built at manifest load, never while files stream.
        build = section(
            "modules/queue_ui.asm", "QueueBuildLineTable:", "QueueLineForIndex:"
        )
        self.assertNotIn("ESX ", build)  # no esxDOS work in the builder
        self.assertIn("QUEUE_VISIBLE_FILES", build)
        self.assertIn("sub QUEUE_VISIBLE_FILES", build)
        self.assertIn("keep header and first file on one page", build)
        self.assertIn("call QueueCachePagePointer", build)
        self.assertIn("QUEUE_MAX_PAGES                = 20", queue)
        # Worst case: each of 99 files starts a new directory. The line-table
        # builder pads a directory header away from the last row of a page.
        line = 0
        for _index in range(99):
            if line % 11 == 10:
                line += 1
            line += 2
        self.assertEqual(line, 217)
        self.assertLessEqual((line + 10) // 11, 20)
        self.assertIn("queue_page_ptrs                = Wifi.operation_state_end", queue)
        ensure = section(
            "modules/queue_ui.asm",
            "QueueEnsureCurrentPage:",
            "QueueClearUnusedPageRows:",
        )
        self.assertIn("call QueueDrawManifestPage", ensure)
        self.assertIn("call QueueClearUnusedPageRows", ensure)
        self.assertLess(
            ensure.index("call QueueDrawManifestPage"),
            ensure.index("call QueueClearUnusedPageRows"),
        )
        self.assertNotIn("call QueueClearRow\n    call QueueDrawManifestPage", ensure)
        page_draw = section(
            "modules/queue_ui.asm", "QueueDrawManifestPage:", "QueueVisibleRowForIndex:"
        )
        self.assertIn("call QueueLoadPagePointer", page_draw)
        self.assertIn("jr z, .page_done", page_draw)
        lookup = section(
            "modules/queue_ui.asm", "QueueLineForIndex:", "QueueRowForLineVisible:"
        )
        self.assertNotIn("djnz", lookup)
        self.assertIn("jr nz, .manifest", lookup)
        self.assertIn("dec a                       ; control-transfer line", lookup)
        self.assertIn("ld de, file_line", lookup)
        # Both row helpers go through the O(1) manifest/control selector.
        for name, end in (
            ("QueueVisibleRowForIndex:", "QueueDrawLeafIndented:"),
            ("QueueRowForIndex:", ".clamp_lo:"),
        ):
            body = section("modules/queue_ui.asm", name, end)
            self.assertIn("QueueLineForIndex", body)
            self.assertNotIn("queue_page_start", body)
        # The table is uninit RAM, not 100 zero bytes of payload image.
        self.assertIn("file_line = #E200", queue)
        self.assertNotIn("file_line: ds", queue)

    def test_first_page_range_is_computed_before_info_panel_is_drawn(self):
        commit = section(
            "modules/queue_ui.asm",
            "QueueCommitManifestView:",
            "QueueDrawManifestPage:",
        )

        self.assertLess(
            commit.index("call QueueDrawManifestPage"),
            commit.index("jp z, QueueDrawLowerPanel"),
        )
        self.assertIn("ld a, (queue_lower_panel_drawn)", commit)

    def test_directory_headers_show_only_the_final_component_and_no_file_number(self):
        header = section(
            "modules/queue_ui.asm",
            "QueueMaybeDrawDirHeader:",
            "QueueDrawManifestEntry:",
        )
        entry = section(
            "modules/queue_ui.asm", "QueueDrawManifestEntry:", "QueueMarkCurrentOk:"
        )
        self.assertNotIn("DrawByte2_64", header)  # no number on a header row
        self.assertIn("call DrawGlobalIndex3", entry)  # files keep global DDD
        # Header owns the line above its first file.
        self.assertIn("call QueueLineForIndex\n    dec a", header)
        self.assertIn("call QueueRowForLineVisible\n    ret c", header)
        self.assertIn("dec a                       ; drop the trailing '/'", header)
        self.assertIn("call QueuePathLeafDepth", header)
        self.assertIn("jp QueueDrawLeafAtDepth.draw", header)  # same elision as the files
        self.assertNotIn("call QueueDrawActiveMarkerAtRow", header)

    def test_file_rows_indent_the_leaf_by_bounded_parent_depth(self):
        queue = (SERVER / "modules/queue_ui.asm").read_text(encoding="utf-8")
        header = section(
            "modules/queue_ui.asm", "QueueMaybeDrawDirHeader:", "QueueDrawManifestEntry:"
        )
        leaf = section(
            "modules/queue_ui.asm", "QueueDrawLeafIndented:", "QueueDrawElidedName:"
        )
        self.assertIn("cp 3", header)  # directory headers stop at two columns
        self.assertIn("ld a, 2", header)
        self.assertIn("call QueuePathLeafDepth", leaf)
        self.assertIn("add a, QUEUE_NAME_COL", leaf)
        self.assertIn("cp 4", leaf)
        self.assertIn("dec a                       ; separators -> parent header depth", leaf)
        self.assertIn("sub c\n    ld (elide_max), a", leaf)
        self.assertIn("call QueueDrawMiddleName", leaf)
        self.assertIn("jp QueueResetElideMax", leaf)
        self.assertIn(
            "QueueResetElideMax:\n"
            "    ld a, QUEUE_NAME_MAX\n"
            "    ld (elide_max), a\n"
            "    ret",
            queue,
        )
        # An autoupdate row draws its LAIN leaf directly; no manifest lookup
        # or indentation helper is needed in this fallback.
        current = section(
            "modules/queue_ui.asm", "QueueDrawCurrentFile:", "QueueMarkCurrentOk:"
        )
        self.assertNotIn("QueueFindCurrentName", current)
        self.assertNotIn("QueueDrawLeafIndented", current)
        self.assertIn(
            "ld a, QUEUE_NAME_COL\n"
            "    ld (font64_col), a\n"
            "    ld hl, Wifi.fname_buf\n"
            "    ld b, QUEUE_NAME_MAX\n"
            "    call putStr64Max",
            current,
        )
        self.assertNotIn(
            "ld b, QUEUE_NAME_MAX\n    call putStr64Max",
            queue.split("QueueDrawManifestEntry:", 1)[1],
        )

    def test_elision_never_reads_past_the_selected_tail(self):
        elider = section(
            "modules/queue_ui.asm", "QueueDrawElidedName:", "QueueMaybeDrawDirHeader:"
        )
        # B already contains the shorter suffix length when separator snapping
        # succeeds; putChar64 preserves it while drawing the '~' marker.
        snapped = elider.split(".qden_snapped:", 1)[1].split(".qden_whole:", 1)[0]
        self.assertIn("call putChar64", snapped)
        self.assertNotIn("call putStr64", snapped)
        self.assertNotIn("ld b, a", snapped)

    def test_middle_elider_draws_a_bounded_prefix_and_suffix(self):
        middle = section(
            "modules/queue_ui.asm", "QueueDrawMiddleName:", "QueueDrawElidedName:"
        )
        self.assertIn("sub 3", middle)
        self.assertIn("srl a", middle)
        self.assertIn("ex (sp), hl", middle)
        self.assertIn("ld hl, msg_ellipsis", middle)
        self.assertIn("ld b, c\n    jp putStr64Max", middle)

    def test_directory_comparison_is_by_content_not_position(self):
        cmp_body = section(
            "modules/queue_ui.asm", "QueueSameDirAsPrev:", "QueueRememberDir:"
        )
        # A wire manifest that interleaves directories must not be trusted to
        # be grouped: compare the bytes.
        self.assertIn("ld de, (prev_dir_ptr)", cmp_body)
        self.assertIn("djnz .qsd_cmp", cmp_body)
        self.assertIn("ld a, (prev_dir_len)\n    cp c", cmp_body)

    def test_hier_failures_stay_recoverable_per_file(self):
        hier_fail = section(
            "modules/net.asm",
            ".hierCreateFail:",
            ".fileCreateFail:",
        )
        self.assertIn(
            "cp @EsxDOS.ESXDOS_INTERNAL_PROTECTED\n    jr z, .fileCreateFail",
            hier_fail,
        )
        self.assertIn(
            "cp @EsxDOS.ESXDOS_INTERNAL_BAD_PATH\n    jr z, .hier_soft_er",
            hier_fail,
        )
        self.assertIn(
            "cp @EsxDOS.ESXDOS_INTERNAL_LEAF_MISMATCH\n    jr z, .hier_soft_er",
            hier_fail,
        )


if __name__ == "__main__":
    unittest.main()
