"""Server release update checks without network or Qt."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import constants as C
from bridgezx.transfer import TransferResult
from bridgezx.updates import (
    MAX_RELEASE_JSON_BYTES,
    Release,
    ReleaseAsset,
    UpdateError,
    _https_urlopen,
    apply_update,
    current_client_platform,
    fetch_latest_release,
    parse_update_manifest,
    plan_updates,
    version_key,
)


class Response(io.BytesIO):
    pass


def payload(signature: bytes, size: int = 32) -> bytes:
    return b"\xc3\x09\x80" + signature + size.to_bytes(2, "little") + b"x" * (size - 9)


def asset(name: str, body: bytes) -> dict:
    return {
        "name": name,
        "browser_download_url": f"https://github.com/example/{name}",
        "size": len(body),
        "digest": f"sha256:{hashlib.sha256(body).hexdigest()}",
    }


def legacy_release_json(version: str = "v1.2.3") -> bytes:
    classic = payload(b"BRX1")
    next_payload = payload(b"BRN1")
    return json.dumps(
        {
            "tag_name": version,
            "draft": False,
            "prerelease": False,
            "assets": [asset("brzx.bin", classic), asset("brzxn.bin", next_payload)],
        }
    ).encode()


def component_release(
    *,
    release_version: str = "1.3",
    client_version: str = "1.2",
    server_version: str = "1.1",
    protocol: str = "q3",
) -> tuple[bytes, bytes, dict[str, bytes]]:
    names = {
        "windows-x64": f"BridgeZX-{client_version}-Windows-x64.zip",
        "linux-x86_64": f"BridgeZX-{client_version}-Linux-x86_64.tar.gz",
        "macos-arm64": f"BridgeZX-{client_version}-macOS-arm64.zip",
        "macos-x86_64": f"BridgeZX-{client_version}-macOS-x86_64.zip",
    }
    server_names = {
        "classic": f"brzx-{server_version}.bin",
        "next": f"brzxn-{server_version}.bin",
    }
    manifest = json.dumps(
        {
            "schema": 1,
            "release": release_version,
            "protocol": protocol,
            "client": {"version": client_version, "assets": names},
            "servers": {
                target: {"version": server_version, "asset": name}
                for target, name in server_names.items()
            },
        }
    ).encode()
    blobs = {
        **{name: f"archive:{name}".encode() for name in names.values()},
        server_names["classic"]: payload(b"BRX1"),
        server_names["next"]: payload(b"BRN1"),
        "bridgezx-update.json": manifest,
    }
    index = json.dumps(
        {
            "tag_name": f"v{release_version}",
            "draft": False,
            "prerelease": False,
            "assets": [asset(name, body) for name, body in blobs.items()],
        }
    ).encode()
    return index, manifest, blobs


class TestVersionsAndReleaseMetadata(unittest.TestCase):
    def test_default_https_opener_uses_packaged_ca_bundle(self) -> None:
        request = Mock()
        context = Mock()
        response = Response(b"")
        with (
            patch("bridgezx.updates.certifi.where", return_value="/bundle/cacert.pem"),
            patch(
                "bridgezx.updates.ssl.create_default_context", return_value=context
            ) as create_context,
            patch("bridgezx.updates.urlopen", return_value=response) as open_url,
        ):
            self.assertIs(_https_urlopen(request, timeout=3.0), response)

        create_context.assert_called_once_with(cafile="/bundle/cacert.pem")
        open_url.assert_called_once_with(request, timeout=3.0, context=context)

    def test_release_workflow_publishes_exact_update_payloads(self) -> None:
        workflow = (ROOT.parent / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('artifacts/brzx-${server_version}.bin', workflow)
        self.assertIn('artifacts/brzxn-${server_version}.bin', workflow)
        self.assertIn("mkdir -p artifacts/zx artifacts/next/DOT", workflow)
        self.assertIn('"../BridgeZX-${server_version}-Next.zip" DOT', workflow)
        self.assertIn('if [[ "${release_version}" == "${server_version}" ]]', workflow)
        self.assertIn("write-update-manifest.py", workflow)
        self.assertIn("release-assets/bridgezx-update.json", workflow)
        self.assertEqual(workflow.count("python scripts/build.py --archive"), 3)
        self.assertIn('test -x "$verify_dir/BridgeZX/BridgeZX"', workflow)
        self.assertNotIn('7z a -ttar "../artifacts/BridgeZX-${version}', workflow)
        self.assertNotIn("Compress-Archive -Path dist/BridgeZX", workflow)

    def test_component_manifest_and_fetch_are_digest_verified(self) -> None:
        index, manifest, blobs = component_release()
        parsed = parse_update_manifest(
            manifest,
            release_version="1.3",
            assets={
                item["name"]: ReleaseAsset(
                    item["name"],
                    item["browser_download_url"],
                    item["size"],
                    item["digest"].removeprefix("sha256:"),
                )
                for item in json.loads(index)["assets"]
            },
        )
        self.assertEqual(parsed.client.version, "1.2")
        self.assertEqual(parsed.servers["classic"].version, "1.1")
        self.assertEqual(parsed.servers["next"].asset, "brzxn-1.1.bin")

        routes = {
            "https://api.github.com/repos/IgnacioMonge/BridgeZX/releases/latest": index,
            "https://github.com/example/bridgezx-update.json": blobs[
                "bridgezx-update.json"
            ],
        }

        def opener(request, **_kwargs):
            return Response(routes[request.full_url])

        fetched = fetch_latest_release(opener=opener)
        self.assertEqual(fetched, parsed)

        routes["https://github.com/example/bridgezx-update.json"] = manifest + b"!"
        with self.assertRaisesRegex(UpdateError, "exceeds|declared size|digest"):
            fetch_latest_release(opener=opener)

    def test_manifest_rejects_component_asset_name_drift(self) -> None:
        index, manifest, _blobs = component_release()
        assets = {
            item["name"]: ReleaseAsset(
                item["name"],
                item["browser_download_url"],
                item["size"],
                item["digest"].removeprefix("sha256:"),
            )
            for item in json.loads(index)["assets"]
        }
        data = json.loads(manifest)
        data["servers"]["classic"]["asset"] = "brzx.bin"
        with self.assertRaisesRegex(UpdateError, "exact classic payload"):
            parse_update_manifest(
                json.dumps(data).encode(), release_version="1.3", assets=assets
            )

    def test_update_plan_selects_client_server_or_paired_actions(self) -> None:
        index, manifest, _blobs = component_release(
            client_version="1.2", server_version="1.2"
        )
        assets = {
            item["name"]: ReleaseAsset(
                item["name"],
                item["browser_download_url"],
                item["size"],
                item["digest"].removeprefix("sha256:"),
            )
            for item in json.loads(index)["assets"]
        }
        release = parse_update_manifest(
            manifest, release_version="1.3", assets=assets
        )
        both = plan_updates(
            release,
            "1.1",
            platform_key="windows-x64",
            server_target="classic",
            server_version="1.1",
            server_protocol="q3",
        )
        self.assertTrue(both.client_available)
        self.assertTrue(both.server_available)
        self.assertFalse(both.paired)
        self.assertFalse(both.blocked)

        client_only = plan_updates(
            release,
            "1.1",
            platform_key="windows-x64",
            server_target="classic",
            server_version="1.2",
            server_protocol="q3",
        )
        self.assertTrue(client_only.client_available)
        self.assertFalse(client_only.server_available)

        server_only = plan_updates(
            release,
            "1.2",
            platform_key="windows-x64",
            server_target="classic",
            server_version="1.1",
            server_protocol="q3",
        )
        self.assertFalse(server_only.client_available)
        self.assertTrue(server_only.server_available)

        q4_release = Release(
            release.version,
            release.assets,
            client=release.client,
            servers=release.servers,
            protocol="q4",
        )
        unpaired = plan_updates(
            q4_release, "1.1", current_protocol="q3", platform_key="windows-x64"
        )
        self.assertTrue(unpaired.blocked)
        unknown_server_protocol = plan_updates(
            q4_release,
            "1.1",
            current_protocol="q3",
            platform_key="windows-x64",
            server_target="classic",
            server_version="1.1",
        )
        self.assertTrue(unknown_server_protocol.blocked)
        paired = plan_updates(
            q4_release,
            "1.1",
            current_protocol="q3",
            platform_key="windows-x64",
            server_target="classic",
            server_version="1.1",
            server_protocol="q3",
        )
        self.assertTrue(paired.paired)
        self.assertFalse(paired.blocked)

        contraction = plan_updates(
            release,
            "1.2",
            current_protocol="q3",
            platform_key="windows-x64",
            server_target="classic",
            server_version="1.1",
            server_protocol="q4",
        )
        self.assertTrue(contraction.server_available)
        self.assertTrue(contraction.blocked)
        self.assertIn("downgrade", contraction.blocked_reason.lower())

    def test_client_platform_mapping_is_explicit(self) -> None:
        self.assertEqual(
            current_client_platform(system="win32", machine="AMD64"),
            "windows-x64",
        )
        self.assertEqual(
            current_client_platform(system="darwin", machine="arm64"),
            "macos-arm64",
        )
        self.assertEqual(
            current_client_platform(system="darwin", machine="x86_64"),
            "macos-x86_64",
        )
        self.assertEqual(
            current_client_platform(system="win32", machine="ARM64"),
            "windows-x64",
        )
        self.assertIsNone(current_client_platform(system="linux", machine="riscv64"))

    def test_unsupported_client_does_not_block_independent_server_update(self) -> None:
        index, manifest, _bodies = component_release(
            client_version="1.2",
            server_version="1.2",
            protocol="q3",
        )
        assets = {
            item["name"]: ReleaseAsset(
                item["name"],
                item["browser_download_url"],
                item["size"],
                item["digest"].removeprefix("sha256:"),
            )
            for item in json.loads(index)["assets"]
        }
        release = parse_update_manifest(
            manifest, release_version="1.3", assets=assets
        )
        with patch(
            "bridgezx.updates.current_client_platform", return_value=None
        ):
            independent = plan_updates(
                release,
                "1.1",
                server_target="classic",
                server_version="1.1",
                server_protocol="q3",
            )
        self.assertFalse(independent.client_available)
        self.assertTrue(independent.client_note)
        self.assertTrue(independent.server_available)
        self.assertFalse(independent.blocked)

        paired_release = Release(
            release.version,
            release.assets,
            client=release.client,
            servers=release.servers,
            protocol="q4",
        )
        with patch(
            "bridgezx.updates.current_client_platform", return_value=None
        ):
            paired = plan_updates(
                paired_release,
                "1.1",
                current_protocol="q3",
                server_target="classic",
                server_version="1.1",
                server_protocol="q3",
            )
        self.assertTrue(paired.server_available)
        self.assertTrue(paired.blocked)
        self.assertIn("platform", paired.blocked_reason.lower())

    def test_stable_numeric_versions_normalize_trailing_zeroes(self) -> None:
        self.assertEqual(version_key("1.0"), version_key("v1.0.0"))
        self.assertGreater(version_key("1.0.1"), version_key("1.0"))
        for malformed in ("1", "v1.2.3-rc1", "1.2.x", " 1.2 beta "):
            with self.subTest(malformed=malformed), self.assertRaises(UpdateError):
                version_key(malformed)

    def test_release_index_validation_remains_bounded(self) -> None:
        body = legacy_release_json()
        fetched = fetch_latest_release(opener=lambda *_a, **_k: Response(body))
        self.assertEqual(set(fetched.servers), {"classic", "next"})

        cases = []
        duplicate = json.loads(body)
        duplicate["assets"].append(dict(duplicate["assets"][0]))
        cases.append(duplicate)
        for field, value in (
            ("browser_download_url", "http://example/brzx.bin"),
            ("size", C.BRZX_PAYLOAD_MAX_BYTES + 1),
            ("digest", "sha256:bad"),
        ):
            data = json.loads(body)
            data["assets"][0][field] = value
            cases.append(data)
        for malformed in cases:
            with self.subTest(), self.assertRaises(UpdateError):
                encoded = json.dumps(malformed).encode()
                fetch_latest_release(opener=lambda *_a, **_k: Response(encoded))

        for version in ("v1", "v1.2.3-rc1"):
            with self.subTest(version=version), self.assertRaises(UpdateError):
                encoded = legacy_release_json(version)
                fetch_latest_release(opener=lambda *_a, **_k: Response(encoded))
        with self.assertRaises(UpdateError):
            oversized = b" " * (MAX_RELEASE_JSON_BYTES + 1)
            fetch_latest_release(opener=lambda *_a, **_k: Response(oversized))

        def missing(*_args, **_kwargs):
            raise HTTPError("https://example", 404, "Not Found", {}, None)

        with self.assertRaisesRegex(UpdateError, "No published"):
            fetch_latest_release(opener=missing)


class TestApplyUpdate(unittest.TestCase):
    def _release(self, classic: bytes, next_payload: bytes | None = None) -> Release:
        next_payload = next_payload or payload(b"BRN1")
        assets = {}
        for name, body in (("brzx.bin", classic), ("brzxn.bin", next_payload)):
            assets[name] = ReleaseAsset(
                name,
                f"https://github.com/example/{name}",
                len(body),
                hashlib.sha256(body).hexdigest(),
            )
        return Release("1.2.3", assets)

    def test_stage_is_named_brzx_sent_alone_and_always_cleaned(self) -> None:
        body = payload(b"BRX1")
        staged = []
        download_events = []

        def sender(
            _ip,
            paths,
            *,
            progress=None,
            cancel=None,
            active_sock=None,
            expected_target=None,
            expected_version=None,
            expected_capabilities=None,
        ):
            self.assertEqual(len(paths), 1)
            self.assertEqual(paths[0].name, "BRZX")
            self.assertTrue(paths[0].exists())
            staged.append(paths[0])
            self.assertEqual(expected_target, "classic")
            self.assertEqual(expected_version, "1.2.3")
            self.assertEqual(expected_capabilities, frozenset({"q3"}))
            self.assertIsNone(cancel)
            self.assertIsNone(active_sock)
            progress("Sending")
            return TransferResult(True, "confirmed")

        messages = []
        result = apply_update(
            "192.0.2.1",
            self._release(body),
            "classic",
            opener=lambda *_a, **_k: Response(body),
            sender=sender,
            progress=messages.append,
            download_progress=lambda written, total: download_events.append(
                (written, total)
            ),
        )
        self.assertTrue(result.ok)
        self.assertFalse(staged[0].exists())
        self.assertIn("Payload verified", " ".join(messages))
        self.assertEqual(
            download_events,
            [(0, len(body)), (len(body), len(body))],
        )

    def test_wrong_target_or_digest_never_reaches_sender(self) -> None:
        wrong = payload(b"BRN1")
        sender = Mock()
        with self.assertRaisesRegex(UpdateError, "wrong target"):
            apply_update(
                "192.0.2.1",
                self._release(wrong),
                "classic",
                opener=lambda *_a, **_k: Response(wrong),
                sender=sender,
            )
        sender.assert_not_called()

        good = payload(b"BRX1")
        release = self._release(good)
        broken = good[:-1] + b"!"
        with self.assertRaisesRegex(UpdateError, "digest"):
            apply_update(
                "192.0.2.1",
                release,
                "classic",
                opener=lambda *_a, **_k: Response(broken),
                sender=sender,
            )
        sender.assert_not_called()

    def test_oversized_metadata_is_rejected_before_download_or_send(self) -> None:
        body = payload(b"BRX1")
        release = self._release(body)
        bad = ReleaseAsset(
            "brzx.bin",
            "https://github.com/example/brzx.bin",
            C.BRZX_PAYLOAD_MAX_BYTES + 1,
            release.assets["brzx.bin"].sha256,
        )
        release = Release(release.version, {**release.assets, "brzx.bin": bad})
        opener = Mock()
        sender = Mock()
        with self.assertRaisesRegex(UpdateError, "metadata"):
            apply_update(
                "192.0.2.1", release, "classic", opener=opener, sender=sender
            )
        opener.assert_not_called()
        sender.assert_not_called()

    def test_sender_success_unknown_and_failure_are_preserved(self) -> None:
        body = payload(b"BRX1")
        release = self._release(body)
        outcomes = (
            TransferResult(True, "confirmed"),
            TransferResult(False, "unconfirmed", outcome_unknown=True),
            TransferResult(False, "rejected"),
        )
        for expected in outcomes:
            with self.subTest(expected=expected):
                actual = apply_update(
                    "192.0.2.1",
                    release,
                    "classic",
                    opener=lambda *_a, **_k: Response(body),
                    sender=lambda *_a, **_k: expected,
                )
                self.assertIs(actual, expected)


if __name__ == "__main__":
    unittest.main()
