"""Build-system contract tests that do not require Qt or a native build host."""

from __future__ import annotations

import importlib.util
import sys
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build.py"
SPEC = importlib.util.spec_from_file_location("bridgezx_build_script", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
build = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = build
SPEC.loader.exec_module(build)


class TestBuildTargetSelection(unittest.TestCase):
    def test_supported_native_targets_are_explicit(self) -> None:
        self.assertIs(
            build.detect_target(system="win32", machine="AMD64", pointer_bits=64),
            build.WINDOWS,
        )
        self.assertIs(
            build.detect_target(system="linux", machine="x86_64", pointer_bits=64),
            build.LINUX,
        )
        self.assertIs(
            build.detect_target(system="darwin", machine="arm64", pointer_bits=64),
            build.MACOS_ARM64,
        )
        self.assertIs(
            build.detect_target(system="darwin", machine="x86_64", pointer_bits=64),
            build.MACOS_X86_64,
        )

    def test_unsupported_hosts_fail_before_dependency_install(self) -> None:
        with self.assertRaisesRegex(build.BuildError, "64-bit Python"):
            build.detect_target(system="win32", machine="AMD64", pointer_bits=32)
        with self.assertRaisesRegex(build.BuildError, "Unsupported Linux"):
            build.detect_target(system="linux", machine="aarch64", pointer_bits=64)
        with self.assertRaisesRegex(build.BuildError, "Unsupported build platform"):
            build.detect_target(system="freebsd", machine="x86_64", pointer_bits=64)

    def test_release_asset_names_match_update_manifest_contract(self) -> None:
        self.assertEqual(
            build.archive_name("1.2", build.WINDOWS),
            "BridgeZX-1.2-Windows-x64.zip",
        )
        self.assertEqual(
            build.archive_name("1.2", build.LINUX),
            "BridgeZX-1.2-Linux-x86_64.tar.gz",
        )
        self.assertEqual(
            build.archive_name("1.2", build.MACOS_ARM64),
            "BridgeZX-1.2-macOS-arm64.zip",
        )


class TestBuildDependencies(unittest.TestCase):
    def test_active_venv_interpreter_path_is_not_resolved_to_base_python(self) -> None:
        executable = ROOT / ".venv" / "bin" / "python"
        args = SimpleNamespace(venv=None, no_install=False, python=None)
        with (
            patch.object(build.sys, "prefix", str(ROOT / ".venv")),
            patch.object(build.sys, "base_prefix", "/base-python"),
            patch.object(build.sys, "executable", str(executable)),
        ):
            self.assertEqual(build._build_python(ROOT, args), executable)

    def test_cli_has_no_mandatory_qt_dependency(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(project["project"]["dependencies"], [])
        extras = project["project"]["optional-dependencies"]
        self.assertIn("PySide6", " ".join(extras["gui"]))
        self.assertIn("pyinstaller", " ".join(extras["build"]).lower())

    def test_platform_scripts_delegate_to_one_entry_point(self) -> None:
        linux = (ROOT / "scripts" / "build-linux.sh").read_text(encoding="utf-8")
        mac = (ROOT / "scripts" / "build-mac-app.sh").read_text(encoding="utf-8")
        windows = (ROOT / "scripts" / "build-win.ps1").read_text(encoding="utf-8")
        install = (ROOT / "scripts" / "install-mac-app.sh").read_text(encoding="utf-8")
        self.assertIn('"$ROOT/scripts/build.py"', linux)
        self.assertIn('"$ROOT/scripts/build.py" --install', mac)
        self.assertIn('"$ROOT/scripts/build.py" --install-only', install)
        self.assertIn('scripts\\build.py', windows)
        self.assertNotIn("PyInstaller", linux + mac + install + windows)
        self.assertNotIn("pip install", linux + mac + install + windows)


if __name__ == "__main__":
    unittest.main()
