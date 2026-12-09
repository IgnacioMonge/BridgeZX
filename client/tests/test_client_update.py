"""Packaged desktop replacement safety without network or a real executable."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import shutil
import stat
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import client_update
from bridgezx.client_update import (
    CLIENT_METADATA_NAME,
    ClientUpdateError,
    apply_client_update_instruction,
    cleanup_completed_update,
    packaged_client_target,
    stage_client_update,
)
from bridgezx.updates import ClientRelease, Release, ReleaseAsset


class Response(io.BytesIO):
    pass


def marker(version: str = "1.2", protocol: str = "q3") -> bytes:
    return json.dumps(
        {"schema": 1, "version": version, "protocol": protocol}
    ).encode()


def windows_archive(*, version: str = "1.2", unsafe: bool = False) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("BridgeZX/BridgeZX.exe", b"new-client")
        archive.writestr(f"BridgeZX/{CLIENT_METADATA_NAME}", marker(version))
        if unsafe:
            archive.writestr("../outside.txt", b"escape")
    return stream.getvalue()


def release_for(body: bytes, version: str = "1.2") -> Release:
    name = f"BridgeZX-{version}-Windows-x64.zip"
    item = ReleaseAsset(
        name,
        f"https://github.com/example/{name}",
        len(body),
        hashlib.sha256(body).hexdigest(),
    )
    return Release(
        "1.4",
        {name: item},
        client=ClientRelease(version, {"windows-x64": name}),
        protocol="q3",
    )


class TestClientUpdateStaging(unittest.TestCase):
    def test_source_client_has_no_replaceable_target(self) -> None:
        with patch.object(client_update.sys, "frozen", False, create=True):
            self.assertIsNone(packaged_client_target())

    def test_windows_archive_is_verified_and_preflighted(self) -> None:
        body = windows_archive()
        download_events = []
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "install" / "BridgeZX"
            target.mkdir(parents=True)
            (target / "BridgeZX.exe").write_bytes(b"old-client")
            with patch.object(client_update.os, "access", return_value=True):
                staged = stage_client_update(
                    release_for(body),
                    platform_key="windows-x64",
                    target=target,
                    opener=lambda *_args, **_kwargs: Response(body),
                    download_progress=lambda written, total: download_events.append(
                        (written, total)
                    ),
                )
            self.assertEqual(staged.target, target.resolve())
            self.assertEqual(staged.launcher.read_bytes(), b"new-client")
            self.assertEqual(staged.version, "1.2")
            self.assertEqual(
                json.loads((staged.root / client_update._OWNER_NAME).read_bytes())[
                    "pid"
                ],
                os.getpid(),
            )
            self.assertEqual(
                download_events,
                [(0, len(body)), (len(body), len(body))],
            )
            client_update.discard_staged_client(staged)
            self.assertFalse(staged.root.exists())

    def test_unsafe_or_mislabeled_archive_is_removed(self) -> None:
        for body, message in (
            (windows_archive(unsafe=True), "Unsafe archive path"),
            (windows_archive(version="9.9"), "does not match release metadata"),
        ):
            with self.subTest(message=message), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "BridgeZX"
                target.mkdir()
                stages: list[str] = []
                real_mkdtemp = tempfile.mkdtemp

                def make_stage(*_args, **_kwargs):
                    stage = real_mkdtemp()
                    stages.append(stage)
                    return stage

                with (
                    patch.object(client_update.os, "access", return_value=True),
                    patch.object(client_update.tempfile, "mkdtemp", side_effect=make_stage),
                    self.assertRaisesRegex(ClientUpdateError, message),
                ):
                    stage_client_update(
                        release_for(body),
                        platform_key="windows-x64",
                        target=target,
                        opener=lambda *_args, **_kwargs: Response(body),
                    )
                self.assertEqual(len(stages), 1)
                self.assertFalse(Path(stages[0]).exists())

    def test_cancelled_download_removes_the_staging_directory(self) -> None:
        body = windows_archive()
        stages: list[str] = []
        real_mkdtemp = tempfile.mkdtemp

        def make_stage(*_args, **_kwargs):
            stage = real_mkdtemp()
            stages.append(stage)
            return stage

        cancel = Mock(side_effect=[False, True])
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(client_update.os, "access", return_value=True),
            patch.object(client_update.tempfile, "mkdtemp", side_effect=make_stage),
            self.assertRaises(InterruptedError),
        ):
            target = Path(tmp) / "BridgeZX"
            target.mkdir()
            stage_client_update(
                release_for(body),
                platform_key="windows-x64",
                target=target,
                opener=lambda *_args, **_kwargs: Response(body),
                cancel=cancel,
            )
        self.assertEqual(len(stages), 1)
        self.assertFalse(Path(stages[0]).exists())

    def test_macos_target_is_the_application_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / "BridgeZX.app" / "Contents" / "MacOS" / "BridgeZX"
            launcher.parent.mkdir(parents=True)
            launcher.touch()
            self.assertEqual(
                packaged_client_target(executable=launcher, platform_name="darwin"),
                Path(tmp).resolve() / "BridgeZX.app",
            )

    def test_macos_ditto_output_is_revalidated(self) -> None:
        process = Mock()
        process.communicate.return_value = (b"", b"")
        process.returncode = 0
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(client_update.sys, "platform", "darwin"),
            patch.object(client_update, "_validate_zip"),
            patch.object(client_update.subprocess, "Popen", return_value=process),
            patch.object(client_update, "_validate_extracted_tree") as validate,
        ):
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            client_update._extract_zip(
                Path(tmp) / "client.zip", destination, "macos-arm64"
            )
        validate.assert_called_once_with(destination, cancel=None)

    def test_macos_ditto_checks_cancel_before_start(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(client_update.sys, "platform", "darwin"),
            patch.object(client_update, "_validate_zip"),
            patch.object(client_update.subprocess, "Popen") as popen,
            self.assertRaises(InterruptedError),
        ):
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            client_update._extract_zip(
                Path(tmp) / "client.zip",
                destination,
                "macos-arm64",
                cancel=lambda: True,
            )
        popen.assert_not_called()

    def test_macos_ditto_cancel_terminates_and_reaps_process(self) -> None:
        process = Mock()
        process.poll.side_effect = [None, None]
        process.communicate.side_effect = [
            client_update.subprocess.TimeoutExpired("ditto", 0.05),
            (b"", b""),
        ]
        cancelled = Mock(side_effect=[False, False, True])
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(client_update.sys, "platform", "darwin"),
            patch.object(client_update, "_validate_zip"),
            patch.object(client_update.subprocess, "Popen", return_value=process),
            self.assertRaises(InterruptedError),
        ):
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            client_update._extract_zip(
                Path(tmp) / "client.zip",
                destination,
                "macos-arm64",
                cancel=cancelled,
            )
        process.terminate.assert_called_once()
        process.kill.assert_not_called()
        self.assertEqual(process.communicate.call_count, 2)

    def test_post_extract_validation_rejects_an_escaping_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "extracted"
            outside = Path(tmp) / "outside"
            root.mkdir()
            outside.mkdir()
            try:
                (root / "escape").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            with self.assertRaisesRegex(
                ClientUpdateError, "(?:link target|escapes staging)"
            ):
                client_update._validate_extracted_tree(root)

    def test_linux_tar_filter_preserves_launcher_execute_permission(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "client.tar.gz"
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            launcher = b"#!/bin/sh\n"
            with tarfile.open(archive, "w:gz") as packaged:
                info = tarfile.TarInfo("BridgeZX/BridgeZX")
                info.size = len(launcher)
                info.mode = 0o755
                packaged.addfile(info, io.BytesIO(launcher))
            client_update._extract_tar(archive, destination)
            extracted = destination / "BridgeZX" / "BridgeZX"
            self.assertEqual(extracted.read_bytes(), launcher)
            if os.name != "nt":
                self.assertTrue(extracted.stat().st_mode & stat.S_IXUSR)

    def test_tar_link_chain_that_can_escape_is_rejected_before_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "unsafe.tar.gz"
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            with tarfile.open(archive, "w:gz") as packaged:
                first = tarfile.TarInfo("BridgeZX/safe")
                first.type = tarfile.SYMTYPE
                first.linkname = "inner"
                packaged.addfile(first)
                escape = tarfile.TarInfo("BridgeZX/inner")
                escape.type = tarfile.SYMTYPE
                escape.linkname = "../../outside"
                packaged.addfile(escape)
            with self.assertRaisesRegex(ClientUpdateError, "escapes staging"):
                client_update._extract_tar(archive, destination)
            self.assertEqual(list(destination.iterdir()), [])

    def test_tar_forward_hard_link_is_rejected_before_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "unsafe.tar.gz"
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            with tarfile.open(archive, "w:gz") as packaged:
                link = tarfile.TarInfo("BridgeZX/alias")
                link.type = tarfile.LNKTYPE
                link.linkname = "BridgeZX/later"
                packaged.addfile(link)
                later = tarfile.TarInfo("BridgeZX/later")
                later.size = 1
                packaged.addfile(later, io.BytesIO(b"x"))
            with self.assertRaisesRegex(ClientUpdateError, "hard-link target"):
                client_update._extract_tar(archive, destination)
            self.assertEqual(list(destination.iterdir()), [])

    def test_tar_extraction_never_falls_back_to_unfiltered_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "client.tar.gz"
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            with tarfile.open(archive, "w:gz") as packaged:
                info = tarfile.TarInfo("BridgeZX/BridgeZX")
                info.size = 1
                packaged.addfile(info, io.BytesIO(b"x"))
            # Extraction is performed member-by-member so cancellation checks
            # remain effective; the unsafe bulk API must not be consulted.
            with patch.object(tarfile.TarFile, "extractall") as extract:
                client_update._extract_tar(archive, destination)
            extract.assert_not_called()
            self.assertEqual((destination / "BridgeZX" / "BridgeZX").read_bytes(), b"x")

    def test_archive_extraction_polls_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "client.tar.gz"
            destination = Path(tmp) / "extracted"
            destination.mkdir()
            with tarfile.open(archive, "w:gz") as packaged:
                info = tarfile.TarInfo("BridgeZX/BridgeZX")
                info.size = 1
                packaged.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(InterruptedError):
                client_update._extract_tar(archive, destination, cancel=lambda: True)

    def test_install_preflight_reports_real_parent_rename_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "BridgeZX"
            target.mkdir()
            with (
                patch.object(
                    client_update.os,
                    "replace",
                    side_effect=PermissionError(errno.EACCES, "access denied"),
                ),
                self.assertRaisesRegex(
                    ClientUpdateError, "cannot create and rename entries"
                ),
            ):
                client_update._preflight_install_target(target)
            self.assertEqual(list(Path(tmp).glob(".BridgeZX.update-write-*")), [])

    def test_install_preflight_rejects_mismatched_bundle_name_before_download(self) -> None:
        opener = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "BridgeZX-Custom"
            target.mkdir()
            with self.assertRaisesRegex(ClientUpdateError, "must be named BridgeZX"):
                stage_client_update(
                    release_for(windows_archive()),
                    platform_key="windows-x64",
                    target=target,
                    opener=opener,
                )
        opener.assert_not_called()

    def test_extract_zip_enforces_actual_decompressed_size_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "client.zip"
            dest = Path(tmp) / "extracted"
            dest.mkdir()
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
                zipped.writestr("BridgeZX/BridgeZX.exe", b"A" * 512)
            with (
                patch.object(client_update, "MAX_EXTRACTED_CLIENT_BYTES", 256),
                self.assertRaisesRegex(ClientUpdateError, "too large"),
            ):
                client_update._extract_zip(archive, dest, "windows-x64")

    def test_extract_tar_masks_special_mode_bits_and_blocks_escaping_parent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "client.tar.gz"
            dest = Path(tmp) / "extracted"
            dest.mkdir()
            with tarfile.open(archive, "w:gz") as packaged:
                info = tarfile.TarInfo("BridgeZX/BridgeZX")
                info.size = 1
                info.mode = 0o4755
                packaged.addfile(info, io.BytesIO(b"x"))
            posix_os = Mock(wraps=os)
            posix_os.name = "posix"
            with (
                patch.object(client_update, "os", posix_os),
                patch.object(Path, "chmod") as chmod_mock,
            ):
                client_update._extract_tar(archive, dest)
                chmod_mock.assert_called_once_with(0o755)

            outside = Path(tmp) / "outside"
            outside.mkdir()
            symlink_tar = Path(tmp) / "symlink.tar.gz"
            with tarfile.open(symlink_tar, "w:gz") as packaged:
                info = tarfile.TarInfo("BridgeZX/sub/evil")
                info.size = 1
                packaged.addfile(info, io.BytesIO(b"x"))
            with patch.object(
                Path,
                "resolve",
                side_effect=[dest, outside / "sub"],
            ):
                with self.assertRaisesRegex(ClientUpdateError, "escapes staging"):
                    client_update._extract_tar(symlink_tar, dest)


class _RunningProcess:
    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, _timeout=None):
        return 0


class _StoppedProcess(_RunningProcess):
    def poll(self):
        return 1


class TestClientUpdateActivation(unittest.TestCase):
    def _staged_update(self, root: Path) -> client_update.StagedClientUpdate:
        bundle = root / "stage" / "BridgeZX"
        target = root / "installed" / "BridgeZX"
        bundle.mkdir(parents=True)
        target.mkdir(parents=True)
        launcher = bundle / "BridgeZX.exe"
        launcher.write_bytes(b"client")
        (bundle / CLIENT_METADATA_NAME).write_bytes(marker())
        return client_update.StagedClientUpdate(
            bundle.parent,
            bundle,
            launcher,
            target,
            "1.2",
            "q3",
            "windows-x64",
        )

    def test_installer_confirms_readiness_before_old_client_closes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            staged = self._staged_update(Path(tmp))
            process = Mock()
            process.poll.return_value = None
            token = "0123456789abcdef"

            def confirm_ready(_delay):
                (staged.root / client_update._INSTALLER_READY_NAME).write_text(
                    f"{token}\n", encoding="ascii"
                )

            with (
                patch.object(client_update.secrets, "token_hex", return_value=token),
                patch.object(client_update.subprocess, "Popen", return_value=process),
                patch.object(client_update.time, "sleep", side_effect=confirm_ready),
            ):
                client_update.launch_client_installer(staged)
            process.poll.assert_called_once_with()

    def test_early_installer_exit_keeps_old_gui_and_reports_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            staged = self._staged_update(Path(tmp))
            process = Mock()

            def stop_early():
                (staged.root / "update-error.txt").write_text(
                    "ClientUpdateError: invalid instruction\n", encoding="utf-8"
                )
                return 1

            process.poll.side_effect = stop_early
            with (
                patch.object(client_update.subprocess, "Popen", return_value=process),
                self.assertRaisesRegex(ClientUpdateError, "invalid instruction"),
            ):
                client_update.launch_client_installer(staged)
            self.assertTrue(staged.root.exists())

    def test_instruction_write_failure_keeps_the_stage_retryable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            staged = self._staged_update(Path(tmp))
            with (
                patch.object(Path, "write_text", side_effect=PermissionError("disk denied")),
                patch.object(client_update.subprocess, "Popen") as launch,
                self.assertRaisesRegex(ClientUpdateError, "disk denied"),
            ):
                client_update.launch_client_installer(staged)
            launch.assert_not_called()
            self.assertTrue(staged.launcher.is_file())

    def test_installer_readiness_timeout_keeps_old_gui_running(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            staged = self._staged_update(Path(tmp))
            process = Mock()
            process.poll.return_value = None
            process.wait.return_value = -15
            with (
                patch.object(client_update.subprocess, "Popen", return_value=process),
                patch.object(client_update, "INSTALLER_READY_TIMEOUT_S", 0.0),
                self.assertRaisesRegex(ClientUpdateError, "confirm readiness"),
            ):
                client_update.launch_client_installer(staged)
            process.terminate.assert_called_once_with()
            process.wait.assert_called_once_with(1.0)

    @unittest.skipUnless(os.name == "nt", "Windows CRT flush semantics")
    def test_windows_sync_file_uses_a_flushable_descriptor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "durable.bin"
            path.write_bytes(b"durable")
            client_update._sync_file(path)

    def test_windows_replace_retries_transient_sharing_failures(self) -> None:
        self.assertEqual(client_update.WINDOWS_REPLACE_ATTEMPTS, 12)
        failure = PermissionError(errno.EACCES, "sharing violation")
        failure.winerror = 32
        with (
            patch.object(
                client_update.os, "replace", side_effect=[failure, None]
            ) as replace,
            patch.object(client_update.time, "sleep") as sleep,
        ):
            client_update._replace_windows_path(Path("source"), Path("destination"))
        self.assertEqual(replace.call_count, 2)
        sleep.assert_called_once_with(client_update.WINDOWS_REPLACE_DELAY_S)

        with (
            patch.object(client_update.os, "replace", side_effect=failure) as replace,
            patch.object(client_update.time, "sleep") as sleep,
            self.assertRaises(PermissionError),
        ):
            client_update._replace_windows_path(Path("source"), Path("destination"))
        self.assertEqual(replace.call_count, 12)
        self.assertEqual(sleep.call_count, 11)

    @unittest.skipUnless(os.name == "nt", "Windows process handles")
    def test_windows_wait_treats_an_invalid_pid_as_already_closed(self) -> None:
        self.assertTrue(client_update._wait_for_pid(0xFFFFFFFF, 0.01))

    def _layout(self, root: Path) -> tuple[Path, Path, Path]:
        stage = root / "bridgezx-client-update-test"
        source = stage / "extracted" / "BridgeZX"
        target = root / "installed" / "BridgeZX"
        source.mkdir(parents=True)
        target.mkdir(parents=True)
        (source / "BridgeZX.exe").write_bytes(b"new-client")
        (source / CLIENT_METADATA_NAME).write_bytes(marker())
        (target / "BridgeZX.exe").write_bytes(b"old-client")
        (target / "old.txt").write_text("old", encoding="ascii")
        return stage, source, target

    @unittest.skipUnless(
        sys.platform.startswith("linux") or sys.platform == "darwin",
        "POSIX atomic exchange",
    )
    def test_posix_bundle_exchange_never_removes_the_live_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            second = Path(tmp) / "second"
            first.mkdir()
            second.mkdir()
            (first / "value").write_text("old", encoding="ascii")
            (second / "value").write_text("new", encoding="ascii")
            client_update._atomic_exchange(first, second)
            self.assertEqual((first / "value").read_text(encoding="ascii"), "new")
            self.assertEqual((second / "value").read_text(encoding="ascii"), "old")

    @staticmethod
    def _instruction(stage: Path, source: Path, target: Path) -> Path:
        instruction = stage / "install.json"
        instruction.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "source": str(source),
                    "target": str(target),
                    "launcher": "BridgeZX.exe",
                    "version": "1.2",
                    "protocol": "q3",
                    "old_pid": 999999,
                    "token": "0123456789abcdef",
                    "stage": str(stage),
                }
            ),
            encoding="utf-8",
        )
        return instruction

    def test_helper_announces_readiness_after_validating_instruction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction = self._instruction(stage, source, target)

            def old_client_still_running(_pid, _timeout):
                self.assertEqual(
                    (stage / client_update._INSTALLER_READY_NAME).read_text(
                        encoding="ascii"
                    ),
                    "0123456789abcdef\n",
                )
                return False

            with (
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(
                    client_update,
                    "_wait_for_pid",
                    side_effect=old_client_still_running,
                ),
                self.assertRaisesRegex(ClientUpdateError, "old client to close"),
            ):
                apply_client_update_instruction(instruction)

    def test_replacement_keeps_backup_until_new_client_acknowledges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction = self._instruction(stage, source, target)

            def start(_launcher, *, ack=None, **_kwargs):
                if ack is not None:
                    ack.write_text("ready\n", encoding="ascii")
                return _RunningProcess()

            with (
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(client_update, "_wait_for_pid", return_value=True),
                patch.object(client_update, "_register_windows_recovery"),
                patch.object(client_update, "_unregister_windows_recovery"),
                patch.object(client_update, "_start_installed_client", side_effect=start),
            ):
                apply_client_update_instruction(instruction)

            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"new-client")
            backup_kind = "previous" if os.name == "nt" else "incoming"
            backup = target.with_name(
                f"BridgeZX.{backup_kind}-0123456789abcdef"
            )
            self.assertEqual((backup / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertEqual(
                (stage / client_update._INSTALL_COMPLETE_NAME).read_text(
                    encoding="ascii"
                ),
                "0123456789abcdef\n",
            )

    def test_failed_startup_rolls_back_the_old_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction = self._instruction(stage, source, target)

            starts = []

            def start(_launcher, *, ack=None, **kwargs):
                starts.append((ack, kwargs))
                return _StoppedProcess() if ack is not None else _RunningProcess()

            with (
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(client_update, "_wait_for_pid", return_value=True),
                patch.object(client_update, "_register_windows_recovery"),
                patch.object(client_update, "_unregister_windows_recovery"),
                patch.object(client_update, "_start_installed_client", side_effect=start),
                self.assertRaisesRegex(ClientUpdateError, "did not complete startup"),
            ):
                apply_client_update_instruction(instruction)

            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertTrue((target / "old.txt").is_file())
            self.assertFalse(
                target.with_name("BridgeZX.previous-0123456789abcdef").exists()
            )
            self.assertEqual(len(starts), 2)
            self.assertIn("rolled back", starts[1][1]["error"])
            self.assertEqual(starts[1][1]["stage"], stage.resolve())

    def test_failed_windows_rollback_keeps_backup_and_reports_recovery_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp).resolve())  # update resolves paths
            instruction = self._instruction(stage, source, target)
            backup = target.with_name("BridgeZX.previous-0123456789abcdef")
            nt_os = Mock(wraps=os)
            nt_os.name = "nt"
            calls = []

            def replace_fail_rollback(src, dst):
                calls.append((src, dst))
                if dst == target and src == backup:
                    raise PermissionError(errno.EACCES, "backup locked")
                os.replace(src, dst)

            with (
                patch.object(client_update, "os", nt_os),
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(client_update, "_wait_for_pid", return_value=True),
                patch.object(client_update, "_register_windows_recovery"),
                patch.object(client_update, "_unregister_windows_recovery") as unreg,
                patch.object(
                    client_update,
                    "_replace_windows_path",
                    side_effect=replace_fail_rollback,
                ),
                patch.object(
                    client_update,
                    "_start_installed_client",
                    return_value=_StoppedProcess(),
                ),
                self.assertRaisesRegex(
                    ClientUpdateError, "Windows rollback failed.*Previous client preserved at:"
                ),
            ):
                apply_client_update_instruction(instruction)
            self.assertTrue(backup.is_dir())
            self.assertEqual((backup / "BridgeZX.exe").read_bytes(), b"old-client")
            unreg.assert_not_called()

    def test_linux_frozen_subprocesses_sanitize_ld_library_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            staged = self._staged_update(Path(tmp))
            process = Mock()
            process.poll.return_value = None
            token = "0123456789abcdef"

            def confirm_ready(_delay):
                (staged.root / client_update._INSTALLER_READY_NAME).write_text(
                    f"{token}\n", encoding="ascii"
                )

            with (
                patch.object(client_update.sys, "platform", "linux"),
                patch.object(client_update.sys, "frozen", True, create=True),
                patch.dict(
                    os.environ,
                    {
                        "LD_LIBRARY_PATH": "/tmp/_MEIold",
                        "LD_LIBRARY_PATH_ORIG": "/usr/local/lib",
                    },
                    clear=False,
                ),
                patch.object(client_update.secrets, "token_hex", return_value=token),
                patch.object(
                    client_update.subprocess, "Popen", return_value=process
                ) as popen,
                patch.object(client_update.time, "sleep", side_effect=confirm_ready),
            ):
                client_update.launch_client_installer(staged)
                env1 = popen.call_args.kwargs["env"]
                self.assertEqual(env1["LD_LIBRARY_PATH"], "/usr/local/lib")
                self.assertNotIn("LD_LIBRARY_PATH_ORIG", env1)

            with (
                patch.object(client_update.sys, "platform", "linux"),
                patch.object(client_update.sys, "frozen", True, create=True),
                patch.dict(os.environ, {"LD_LIBRARY_PATH": "/tmp/_MEIold"}, clear=False),
                patch.object(client_update.subprocess, "Popen", return_value=process) as popen,
            ):
                os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
                client_update._start_installed_client(staged.launcher, stage=staged.root)
                env2 = popen.call_args.kwargs["env"]
                self.assertNotIn("LD_LIBRARY_PATH", env2)
                self.assertNotIn("LD_LIBRARY_PATH_ORIG", env2)

    def test_copy_failure_restarts_the_untouched_old_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction = self._instruction(stage, source, target)
            starts = []

            def start(launcher, **kwargs):
                starts.append((launcher, kwargs))
                return _RunningProcess()

            with (
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(client_update, "_wait_for_pid", return_value=True),
                patch.object(client_update, "_register_windows_recovery"),
                patch.object(client_update, "_unregister_windows_recovery"),
                patch.object(client_update, "_copy_bundle", side_effect=OSError("disk full")),
                patch.object(client_update, "_start_installed_client", side_effect=start),
                self.assertRaisesRegex(OSError, "disk full"),
            ):
                apply_client_update_instruction(instruction)

            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertEqual(starts[0][0], (target / "BridgeZX.exe").resolve())
            self.assertIn("disk full", starts[0][1]["error"])

    def test_failed_posix_rollback_keeps_the_old_bundle_and_reports_its_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction = self._instruction(stage, source, target)
            incoming = target.with_name("BridgeZX.incoming-0123456789abcdef")
            posix_os = Mock(wraps=os)
            posix_os.name = "posix"
            exchanges = []

            def exchange(first, second):
                exchanges.append((first, second))
                if len(exchanges) > 1:
                    raise ClientUpdateError("rollback denied")
                # Model the atomic swap without requiring the host's POSIX API.
                old = (first / "BridgeZX.exe").read_bytes()
                (first / "BridgeZX.exe").write_bytes((second / "BridgeZX.exe").read_bytes())
                (second / "BridgeZX.exe").write_bytes(old)

            with (
                patch.object(client_update, "os", posix_os),
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(client_update, "_wait_for_pid", return_value=True),
                patch.object(client_update, "_sync_bundle"),
                patch.object(client_update, "_sync_file"),
                patch.object(client_update, "_atomic_exchange", side_effect=exchange),
                patch.object(client_update, "_start_installed_client", return_value=_StoppedProcess()),
                patch.object(client_update, "_unregister_windows_recovery"),
            ):
                self.assertEqual(
                    client_update.bootstrap_command([client_update._INSTALL_SWITCH, str(instruction)]),
                    1,
                )
                self.assertEqual((incoming / "BridgeZX.exe").read_bytes(), b"old-client")
                notice = (stage / "update-error.txt").read_text(encoding="utf-8")
                self.assertIn("rollback denied", notice)
                self.assertIn(str(incoming.resolve()), notice)
                self.assertEqual(
                    client_update.bootstrap_command([client_update._INSTALL_SWITCH, str(instruction)]),
                    1,
                )

            notice = (stage / "update-error.txt").read_text(encoding="utf-8")
            self.assertTrue(incoming.is_dir(), notice)
            self.assertEqual((incoming / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertIn("already exists", notice)
            self.assertIn(str(incoming.resolve()), notice)
            with (
                patch.object(client_update, "_stage_owner_is_running", return_value=False),
                patch.object(client_update, "_artifact_is_stale", return_value=True),
            ):
                client_update.reconcile_client_update_artifacts(
                    target=target, temp_root=Path(tmp)
                )
            self.assertEqual((incoming / "BridgeZX.exe").read_bytes(), b"old-client")

    def test_completed_posix_update_removes_its_recovery_marker_on_clean_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction = self._instruction(stage, source, target)
            incoming = target.with_name("BridgeZX.incoming-0123456789abcdef")
            posix_os = Mock(wraps=os)
            posix_os.name = "posix"

            def exchange(first, second):
                old = (first / "BridgeZX.exe").read_bytes()
                (first / "BridgeZX.exe").write_bytes((second / "BridgeZX.exe").read_bytes())
                (second / "BridgeZX.exe").write_bytes(old)

            def start(_launcher, *, ack=None, **_kwargs):
                ack.write_text("ready\n", encoding="ascii")
                return _RunningProcess()

            with (
                patch.object(client_update, "os", posix_os),
                patch.object(client_update.sys, "executable", str(source / "BridgeZX.exe")),
                patch.object(client_update, "_wait_for_pid", return_value=True),
                patch.object(client_update, "_sync_bundle"),
                patch.object(client_update, "_sync_file"),
                patch.object(client_update, "_atomic_exchange", side_effect=exchange),
                patch.object(client_update, "_start_installed_client", side_effect=start),
                patch.object(client_update, "_unregister_windows_recovery"),
            ):
                apply_client_update_instruction(instruction)

            self.assertTrue((stage / "rollback-backup.txt").is_file())
            cleanup_completed_update(client_update.CompletedUpdateCleanup(incoming, stage))
            self.assertFalse(stage.exists())
            self.assertFalse(incoming.exists())
            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"new-client")

    def test_reconcile_preserves_only_the_recorded_failed_posix_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage, source, target = self._layout(root)
            self._instruction(stage, source, target)
            token = "0123456789abcdef"
            backup = target.with_name(f"BridgeZX.incoming-{token}")
            backup.mkdir()
            (backup / "BridgeZX.exe").write_bytes(b"old-client")
            (stage / "rollback-backup.txt").write_text(f"{token}\n", encoding="ascii")
            unrelated = target.with_name(f"BridgeZX.failed-{token}")
            unrelated.mkdir()
            with (
                patch.object(client_update, "_stage_owner_is_running", return_value=False),
                patch.object(client_update, "_artifact_is_stale", return_value=True),
            ):
                client_update.reconcile_client_update_artifacts(target=target, temp_root=root)

            self.assertTrue(stage.is_dir())
            self.assertEqual((backup / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertFalse(unrelated.exists())

    def test_durable_recovery_restores_the_backup_from_the_rename_gap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction_path = self._instruction(stage, source, target)
            with patch.object(
                client_update.sys, "executable", str(source / "BridgeZX.exe")
            ):
                instruction = client_update._validated_instruction(instruction_path)
            backup = target.with_name("BridgeZX.previous-0123456789abcdef")
            incoming = target.with_name("BridgeZX.incoming-0123456789abcdef")
            client_update._copy_bundle(source, incoming)
            os.replace(target, backup)

            with patch.object(
                client_update, "_start_installed_client", return_value=_RunningProcess()
            ) as start:
                client_update._recover_windows_install(instruction)

            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertFalse(backup.exists())
            self.assertFalse(incoming.exists())
            self.assertIn("interrupted", start.call_args.kwargs["error"])

    def test_durable_recovery_keeps_target_before_the_first_rename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction_path = self._instruction(stage, source, target)
            with patch.object(
                client_update.sys, "executable", str(source / "BridgeZX.exe")
            ):
                instruction = client_update._validated_instruction(instruction_path)
            incoming = target.with_name("BridgeZX.incoming-0123456789abcdef")
            client_update._copy_bundle(source, incoming)

            with patch.object(
                client_update, "_start_installed_client", return_value=_RunningProcess()
            ) as start:
                client_update._recover_windows_install(instruction)

            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"old-client")
            self.assertFalse(incoming.exists())
            self.assertIn("before activation", start.call_args.kwargs["error"])
            self.assertNotIn("ack", start.call_args.kwargs)

    def test_durable_recovery_retains_acknowledged_backup_until_clean_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage, source, target = self._layout(Path(tmp))
            instruction_path = self._instruction(stage, source, target)
            with patch.object(
                client_update.sys, "executable", str(source / "BridgeZX.exe")
            ):
                instruction = client_update._validated_instruction(instruction_path)
            backup = target.with_name("BridgeZX.previous-0123456789abcdef")
            incoming = target.with_name("BridgeZX.incoming-0123456789abcdef")
            client_update._copy_bundle(source, incoming)
            os.replace(target, backup)
            os.replace(incoming, target)
            (stage / "startup.ok").write_text("ready\n", encoding="ascii")

            with patch.object(
                client_update, "_start_installed_client", return_value=_RunningProcess()
            ) as start:
                client_update._recover_windows_install(instruction)

            self.assertEqual((target / "BridgeZX.exe").read_bytes(), b"new-client")
            self.assertTrue(backup.exists())
            self.assertEqual(start.call_args.kwargs["backup"], backup.resolve())
            self.assertNotIn("error", start.call_args.kwargs)

    def test_reconcile_retains_valid_rollback_and_removes_only_old_orphans(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            staging_root = root / "temp"
            staging_root.mkdir()
            target = root / "installed" / "BridgeZX"
            target.mkdir(parents=True)
            (target / CLIENT_METADATA_NAME).write_bytes(marker())
            token = "0123456789abcdef"
            backup_kind = "previous" if os.name == "nt" else "incoming"
            backup = target.with_name(f"BridgeZX.{backup_kind}-{token}")
            backup.mkdir()
            stage = staging_root / "bridgezx-client-update-complete"
            stage.mkdir()
            (stage / "startup.ok").write_text("ready\n", encoding="ascii")
            (stage / "install.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "source": str(stage / "extracted" / "BridgeZX"),
                        "target": str(target),
                        "launcher": "BridgeZX.exe",
                        "version": "1.2",
                        "protocol": "q3",
                        "old_pid": 1,
                        "token": token,
                        "stage": str(stage),
                    }
                ),
                encoding="utf-8",
            )
            orphan_stage = staging_root / "bridgezx-client-update-orphan"
            orphan_stage.mkdir()
            fresh_stage = staging_root / "bridgezx-client-update-fresh"
            fresh_stage.mkdir()
            active_stage = staging_root / "bridgezx-client-update-active"
            active_stage.mkdir()
            (active_stage / client_update._OWNER_NAME).write_text(
                json.dumps({"schema": 1, "pid": os.getpid()}), encoding="ascii"
            )
            active_token = "aaaaaaaaaaaaaaaa"
            (active_stage / "install.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "source": str(active_stage / "extracted" / "BridgeZX"),
                        "target": str(target),
                        "launcher": "BridgeZX.exe",
                        "version": "1.2",
                        "protocol": "q3",
                        "old_pid": os.getpid(),
                        "token": active_token,
                        "stage": str(active_stage),
                    }
                ),
                encoding="utf-8",
            )
            active_generated = target.with_name(
                f"BridgeZX.incoming-{active_token}"
            )
            active_generated.mkdir()
            orphan_bundle = target.with_name(
                "BridgeZX.failed-fedcba9876543210"
            )
            orphan_bundle.mkdir()
            unrelated = target.with_name("BridgeZX.previous-not-a-token")
            unrelated.mkdir()
            now = 2_000_000.0
            old = now - client_update.ORPHAN_GRACE_S - 1
            for artifact in (
                orphan_stage,
                active_stage,
                active_generated,
                orphan_bundle,
            ):
                os.utime(artifact, (old, old))
            os.utime(fresh_stage, (now, now))

            cleanups = client_update.reconcile_client_update_artifacts(
                target=target,
                temp_root=staging_root,
                now=now,
            )

            self.assertEqual(
                cleanups,
                (
                    client_update.CompletedUpdateCleanup(
                        backup.resolve(), stage.resolve()
                    ),
                ),
            )
            self.assertTrue(backup.exists())
            self.assertTrue(stage.exists())
            self.assertFalse(orphan_stage.exists())
            self.assertTrue(active_stage.exists())
            self.assertTrue(active_generated.exists())
            self.assertFalse(orphan_bundle.exists())
            self.assertTrue(fresh_stage.exists())
            self.assertTrue(unrelated.exists())

    def test_visible_new_client_ack_enables_deferred_cleanup(self) -> None:
        temp_root = Path(tempfile.gettempdir()).resolve()
        stage = Path(tempfile.mkdtemp(prefix="bridgezx-client-update-", dir=temp_root))
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "BridgeZX"
            target.mkdir()
            launcher = target / "BridgeZX.exe"
            launcher.touch()
            backup = target.with_name("BridgeZX.previous-0123456789abcdef")
            backup.mkdir()
            ack = stage / "startup.ok"
            environment = {
                client_update._ACK_ENV: str(ack),
                client_update._BACKUP_ENV: str(backup),
                client_update._STAGE_ENV: str(stage),
            }
            with (
                patch.dict(os.environ, environment, clear=False),
                patch.object(client_update.sys, "frozen", True, create=True),
                patch.object(client_update.sys, "platform", "win32"),
                patch.object(client_update.sys, "executable", str(launcher)),
            ):
                cleanup = client_update.acknowledge_client_update()
                for name in environment:
                    self.assertNotIn(name, os.environ)
            self.assertIsNotNone(cleanup)
            self.assertEqual(ack.read_text(encoding="ascii"), "ready\n")
            (stage / client_update._OWNER_NAME).write_text(
                json.dumps({"schema": 1, "pid": os.getpid()}), encoding="ascii"
            )
            cleanup_completed_update(cleanup)
            self.assertTrue(backup.exists())
            self.assertTrue(stage.exists())
            (stage / client_update._INSTALL_COMPLETE_NAME).write_text(
                "0123456789abcdef\n", encoding="ascii"
            )
            cleanup_completed_update(cleanup)
            self.assertFalse(backup.exists())
            self.assertFalse(stage.exists())

    def test_failed_startup_ack_keeps_recovery_environment(self) -> None:
        temp_root = Path(tempfile.gettempdir()).resolve()
        stage = Path(tempfile.mkdtemp(prefix="bridgezx-client-update-", dir=temp_root))
        self.addCleanup(shutil.rmtree, stage, True)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "BridgeZX"
            target.mkdir()
            launcher = target / "BridgeZX.exe"
            launcher.touch()
            backup = target.with_name("BridgeZX.previous-0123456789abcdef")
            backup.mkdir()
            environment = {
                client_update._ACK_ENV: str(stage / "startup.ok"),
                client_update._BACKUP_ENV: str(backup),
                client_update._STAGE_ENV: str(stage),
            }
            with (
                patch.dict(os.environ, environment, clear=False),
                patch.object(client_update.sys, "frozen", True, create=True),
                patch.object(client_update.sys, "executable", str(launcher)),
                patch.object(Path, "write_text", side_effect=OSError("disk full")),
            ):
                self.assertIsNone(client_update.acknowledge_client_update())
                for name, value in environment.items():
                    self.assertEqual(os.environ.get(name), value)


if __name__ == "__main__":
    unittest.main()
