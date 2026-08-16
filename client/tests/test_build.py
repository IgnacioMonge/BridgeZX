"""Build-system contract tests that do not require Qt or a native build host."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
import zipfile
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
    def test_pyinstaller_collects_certifi_ca_bundle(self) -> None:
        command = build._pyinstaller_command(
            ROOT,
            Path("python"),
            build.MACOS_ARM64,
            ROOT / "build",
            ROOT / "dist",
            ROOT / "build-info.json",
            ROOT / "app-icon.png",
        )
        collect = command.index("--collect-data")
        self.assertEqual(command[collect + 1], "certifi")

    def test_macos_icon_falls_back_to_png_when_iconutil_rejects_iconset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resources = root / "bridgezx" / "gui" / "resources"
            resources.mkdir(parents=True)
            source = resources / "app_icon.png"
            source.write_bytes(b"png")
            build_dir = root / "build"

            def run(command, **_kwargs):
                if command[0] == "iconutil":
                    raise subprocess.CalledProcessError(1, command)

            with patch.object(build, "_run", side_effect=run):
                icon = build._make_macos_icon(root, build_dir)

            self.assertEqual(icon, source)

    def test_stdlib_archives_keep_the_bundle_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "dist" / "BridgeZX"
            bundle.mkdir(parents=True)
            (bundle / "BridgeZX").write_bytes(b"client")

            windows = build._archive_bundle(root, build.WINDOWS, bundle, "1.2")
            with zipfile.ZipFile(windows) as archive:
                self.assertIn("BridgeZX/BridgeZX", archive.namelist())

            linux = build._archive_bundle(root, build.LINUX, bundle, "1.2")
            with tarfile.open(linux, "r:gz") as archive:
                self.assertIn("BridgeZX/BridgeZX", archive.getnames())

    def test_client_metadata_is_written_by_the_build_entry_point(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "client-version.json"
            build._write_client_metadata(output, version="1.2", protocol="q3")
            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8")),
                {"schema": 1, "version": "1.2", "protocol": "q3"},
            )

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
        dependencies = project["project"]["dependencies"]
        self.assertEqual(dependencies, ["certifi>=2026.7.22"])
        self.assertNotIn("PySide6", " ".join(dependencies))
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
