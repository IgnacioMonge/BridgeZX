"""Server release update checks without network or Qt."""

from __future__ import annotations

import binascii
import hashlib
import http.client
import io
import json
import runpy
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridgezx import constants as C
from bridgezx.transfer import ProbeResult, ProbeStatus, TransferResult
from bridgezx.updates import (
    MAX_RELEASE_JSON_BYTES,
    Release,
    ReleaseAsset,
    ServerRelease,
    UpdateError,
    UpdateNetworkError,
    _HttpsOnlyRedirectHandler,
    _https_urlopen,
    _open,
    _read_bounded,
    _unpack_server_pair,
    apply_update,
    current_client_platform,
    download_release_asset,
    fetch_latest_release,
    parse_update_manifest,
    plan_updates,
    version_key,
)


class Response(io.BytesIO):
    pass


def payload(signature: bytes, size: int = 64) -> bytes:
    """Build a minimal valid single-section BRX2/BRN2 container of exact size."""
    header_size = C.BRZX_PAYLOAD_HEADER_BYTES + C.BRZX_SECTION_ENTRY_BYTES  # 39
    assert size >= header_size + 1, size
    core = b"x" * (size - header_size)
    core_crc = binascii.crc_hqx(core, 0xFFFF)
    entry = C.BRZX_PAYLOAD_CORE_ADDRESS
    header = (
        b"\xc3"
        + entry.to_bytes(2, "little")
        + signature
        + size.to_bytes(2, "little")
        + bytes(16)  # no BLD1 record unless paired_payload sets it
        + bytes((1, 0))  # section_count=1, flags=0
        + struct.pack(
            "<BBHHHHH",
            0,  # SEC_CORE
            0x02,  # SEC_FLAG_BOOT
            header_size,
            len(core),
            C.BRZX_PAYLOAD_CORE_ADDRESS,
            len(core),
            core_crc,
        )
    )
    return header + core


def paired_payload(signature: bytes, loader: bytes) -> bytes:
    image = bytearray(payload(signature))
    image[9:13] = b"BLD1"
    image[13:15] = len(loader).to_bytes(2, "little")
    image[15:17] = binascii.crc_hqx(loader, 0xFFFF).to_bytes(2, "little")
    image[17:25] = bytes(8)
    return bytes(image)


def asset(name: str, body: bytes) -> dict:
    return {
        "name": name,
        "browser_download_url": f"https://github.com/example/{name}",
        "size": len(body),
        "digest": f"sha256:{hashlib.sha256(body).hexdigest()}",
    }


def server_zip(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, body in entries:
            bundle.writestr(name, body)
    return data.getvalue()


def legacy_release_json(version: str = "v1.2.3") -> bytes:
    classic = payload(b"BRX2")
    next_payload = payload(b"BRN2")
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
    release_version: str = "1.4",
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
        server_names["classic"]: payload(b"BRX2"),
        server_names["next"]: payload(b"BRN2"),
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

    def test_https_opener_rejects_non_https_redirects_and_wraps_http_exception(self) -> None:
        context = Mock()
        opener = Mock()
        opener.open.return_value = Response(b"ok")
        req = Request("https://github.com/example/release.json")
        with (
            patch("bridgezx.updates.certifi.where", return_value="/bundle/cacert.pem"),
            patch("bridgezx.updates.ssl.create_default_context", return_value=context),
            patch("bridgezx.updates.HTTPSHandler", return_value="https-handler") as https_handler,
            patch("bridgezx.updates.build_opener", return_value=opener) as build,
        ):
            _https_urlopen(req, timeout=2.5)
        https_handler.assert_called_once_with(context=context)
        handlers = build.call_args.args
        self.assertEqual(handlers[0], "https-handler")
        self.assertIsInstance(handlers[1], _HttpsOnlyRedirectHandler)
        opener.open.assert_called_once_with(req, timeout=2.5)

        handler = _HttpsOnlyRedirectHandler()
        fp = Mock()
        with self.assertRaisesRegex(UpdateError, "non-HTTPS"):
            handler.redirect_request(
                req, fp, 302, "Found", {}, "http://insecure.example/payload.bin"
            )
        fp.close.assert_called_once_with()
        redirected = handler.redirect_request(
            req, Mock(), 302, "Found", {}, "https://objects.githubusercontent.com/payload.bin"
        )
        self.assertEqual(redirected.full_url, "https://objects.githubusercontent.com/payload.bin")

        with self.assertRaises(UpdateNetworkError):
            _open(
                Mock(side_effect=http.client.IncompleteRead(b"partial")),
                req,
                1.0,
            )
        bad_resp = Mock()
        bad_resp.read.side_effect = http.client.IncompleteRead(b"partial")
        with self.assertRaises(UpdateNetworkError):
            _read_bounded(bad_resp, 100)
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "asset.bin"
            stream_resp = Mock()
            stream_resp.read.side_effect = http.client.IncompleteRead(b"partial")
            with self.assertRaises(UpdateNetworkError):
                download_release_asset(
                    ReleaseAsset("brzx.bin", "https://example/brzx.bin", 4, "0" * 64),
                    dest,
                    max_size=100,
                    opener=lambda *_a, **_k: stream_resp,
                )
            self.assertFalse(dest.exists())

    def test_release_workflow_publishes_exact_update_payloads(self) -> None:
        workflow = (ROOT.parent / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('artifacts/brzx-${server_version}.bin', workflow)
        self.assertIn('artifacts/brzxn-${server_version}.bin', workflow)
        self.assertIn("make -C server brzx next-poc senders", workflow)
        for source, destination in (
            ("brzx", "zx/BRZX"), ("brzx.bin", "zx/BRZX.BIN"),
            ("next/brzxn", "next/DOT/BRZXN"),
            ("next/brzxn.bin", "next/DOT/BRZXN.BIN"),
            ("next/brzxmenu", "next/BRZXMENU.DOT"),
        ):
            self.assertIn(f"cp server/build/{source} artifacts/{destination}", workflow)
        self.assertIn('"../BridgeZX-${server_version}-ZX.zip" BRZX BRZX.BIN', workflow)
        self.assertIn('"../BridgeZX-${server_version}-Next.zip" DOT BRZXMENU.DOT', workflow)
        self.assertIn('if [[ "${release_version}" == "${server_version}" ]]', workflow)
        self.assertIn("write-update-manifest.py", workflow)
        self.assertIn("release-assets/bridgezx-update.json", workflow)
        self.assertIn("Automatic updater: Classic payload", workflow)
        self.assertIn("Legacy updater compatibility: Next", workflow)
        self.assertEqual(workflow.count("python scripts/build.py --archive"), 3)
        self.assertIn('test -x "$verify_dir/BridgeZX/BridgeZX"', workflow)
        self.assertNotIn('7z a -ttar "../artifacts/BridgeZX-${version}', workflow)
        self.assertNotIn("Compress-Archive -Path dist/BridgeZX", workflow)

    def test_release_builds_run_only_for_stable_repository_tags(self) -> None:
        workflow = (ROOT.parent / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        trigger = workflow.split("permissions:", 1)[0]
        self.assertIn('tags:\n      - "v*"', trigger)
        self.assertNotIn("branches:", trigger)
        self.assertNotIn("pull_request", trigger)
        self.assertNotIn("workflow_dispatch", trigger)
        for job in ("server", "windows", "linux", "macos"):
            body = workflow.split(f"  {job}:\n", 1)[1].split("    steps:", 1)[0]
            self.assertIn("if: github.repository == 'IgnacioMonge/BridgeZX'", body)

    def test_component_manifest_and_fetch_are_digest_verified(self) -> None:
        index, manifest, blobs = component_release()
        parsed = parse_update_manifest(
            manifest,
            release_version="1.4",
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

    def test_generated_manifest_selects_both_exact_server_packages(self):
        manifest = runpy.run_path(str(ROOT / "scripts/write-update-manifest.py"))[
            "manifest"
        ]()
        assets = {}
        for name in manifest["client"]["assets"].values():
            assets[name] = ReleaseAsset(name, f"https://example/{name}", 1, "0" * 64)
        for spec in manifest["servers"].values():
            for key in ("asset", "package"):
                name = spec[key]
                assets[name] = ReleaseAsset(
                    name, f"https://example/{name}", 1, "0" * 64
                )

        def parse():
            return parse_update_manifest(
                json.dumps(manifest).encode(),
                release_version=manifest["release"],
                assets=assets,
            )

        release = parse()
        for target, suffix in (("classic", "ZX"), ("next", "Next")):
            plan = plan_updates(
                release, "0.1", server_target=target, server_version="0.1"
            )
            expected = f"BridgeZX-{release.servers[target].version}-{suffix}.zip"
            self.assertEqual(plan.server_asset.name, expected)
        manifest["servers"]["classic"]["package"] = manifest["servers"]["next"][
            "package"
        ]
        with self.assertRaisesRegex(UpdateError, "exact classic server package"):
            parse()
        del manifest["servers"]["classic"]["package"]  # schema 1 before package support
        self.assertIsNone(parse().servers["classic"].package)
        del assets[manifest["servers"]["next"]["package"]]
        with self.assertRaisesRegex(UpdateError, "exact next server package"):
            parse()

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
                json.dumps(data).encode(), release_version="1.4", assets=assets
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
            manifest, release_version="1.4", assets=assets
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
            manifest, release_version="1.4", assets=assets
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
    def setUp(self):
        wait = patch("bridgezx.transfer.wait_until_ready", return_value=ProbeResult(
            ProbeStatus.READY, "Ready", target="classic", version="1.2.3"
        ))
        self.settled = wait.start()
        self.addCleanup(wait.stop)

    def _release(self, classic: bytes, next_payload: bytes | None = None) -> Release:
        next_payload = next_payload or payload(b"BRN2")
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
        body = payload(b"BRX2")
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
            port=None,
            remote_names=None,
            target=None,
        ):
            self.assertEqual(
                (target, port, remote_names), ("classic", C.LAIN_PORT, ["BRZX"])
            )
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

    def apply_pair(self, target, members, sender, **kwargs):
        name = f"BridgeZX-1.2.3-{'ZX' if target == 'classic' else 'Next'}.zip"
        blob = server_zip(members)
        archive = ReleaseAsset(
            name, f"https://example/{name}", len(blob), hashlib.sha256(blob).hexdigest()
        )
        spec = ServerRelease("1.2.3", "unused.bin", name)
        release = Release("1.2.3", {name: archive}, servers={target: spec})
        return apply_update(
            "192.0.2.1",
            release,
            target,
            opener=lambda *_a, **_k: Response(blob),
            sender=sender,
            **kwargs,
        )

    def test_pair_is_validated_staged_then_activated_for_each_target(self):
        for target, stem, signature in (
            ("classic", "BRZX", b"BRX2"),
            ("next", "DOT/BRZXN", b"BRN2"),
        ):
            with self.subTest(target=target):
                boot = bytearray(32 if target == "classic" else 0x2100)
                if target == "next":
                    boot[12:14], boot[0x2000:0x2004] = b"TM", b"BRL2"
                image = paired_payload(signature, boot)
                reads = []

                def send(ip, paths, **options):
                    self.assertEqual(options["expected_target"], target)
                    reads.append((options["remote_names"][0], paths[0].read_bytes()))
                    if len(reads) == 2:
                        self.assertEqual(options["expected_version"], "1.2.3")
                        token = reads[-1][1][17:25].decode("ascii")
                        self.assertRegex(token, "^[0-9a-f]{8}$")
                        self.assertEqual(options["expected_capabilities"], {"q3", "pair" + token})
                        self.settled.return_value.capabilities = frozenset(options["expected_capabilities"])
                    return TransferResult(True, "ACK")

                self.settled.return_value = ProbeResult(
                    ProbeStatus.READY, "Ready", target=target, version="1.2.3"
                )
                result = self.apply_pair(
                    target,
                    [(stem, boot), (stem + ".BIN", image), ("LICENSE.txt", b"extra")],
                    send,
                )
                self.assertTrue(result.ok)
                self.assertEqual(
                    reads[0], (stem.split("/")[-1] + ".LDR", boot)
                )
                name, wire = reads[1]
                self.assertEqual(name, "BRZX")
                self.assertEqual(wire[:17] + bytes(8) + wire[25:], image)
                self.assertEqual(self.settled.call_args.kwargs["required_capabilities"],
                                 {"q3", "pair" + wire[17:25].decode("ascii")})
                self.assertEqual(self.settled.call_args.kwargs["initial_delay_ms"], 5000)

    def test_incomplete_or_incompatible_package_never_stages_the_loader(self):
        send = Mock()
        for entries in (
            [("BRZX", b"loader")],
            [("DOT/BRZXN", b"unexpected"), ("BRZX.BIN", payload(b"BRX2"))],
            [("BRZX", b"x" * 8193), ("BRZX.BIN", payload(b"BRX2"))],
            [("BRZX", b"loader"), ("BRZX.BIN", payload(b"BRN2"))],
        ):
            with (
                self.subTest(members=[name for name, _ in entries]),
                self.assertRaises(UpdateError),
            ):
                self.apply_pair("classic", entries, send)
        send.assert_not_called()

    def test_uncertain_loader_or_cancel_between_stages_never_activates_payload(self):
        members = [("BRZX", b"loader"), ("BRZX.BIN", paired_payload(b"BRX2", b"loader"))]
        send = Mock(
            return_value=TransferResult(False, "receipt lost", outcome_unknown=True)
        )
        result = self.apply_pair("classic", members, send)
        self.assertFalse(result.ok)
        self.assertFalse(
            result.outcome_unknown
        )  # GUI must retry the pair, not verify the old server
        self.assertEqual(send.call_count, 1)
        send.reset_mock()
        send.return_value = TransferResult(True, "ACK")
        with self.assertRaises(InterruptedError):
            self.apply_pair("classic", members, send, cancel=lambda: send.called)
        self.assertEqual(send.call_count, 1)
        self.settled.assert_not_called()

    def test_duplicate_loader_prevents_any_transfer(self):
        members = [
            ("BRZX", b"first"),
            ("BRZX", b"second"),
            ("BRZX.BIN", payload(b"BRX2")),
        ]
        send = Mock()
        with (
            self.assertWarnsRegex(UserWarning, "Duplicate name"),
            self.assertRaisesRegex(UpdateError, "exactly one BRZX"),
        ):
            self.apply_pair("classic", members, send)
        send.assert_not_called()

    def test_payload_receipt_does_not_confirm_wrong_version_after_settling(self):
        self.settled.return_value = ProbeResult(
            ProbeStatus.READY, "Ready", target="classic", version="1.2.2"
        )
        send = Mock(return_value=TransferResult(True, "ACK"))
        result = self.apply_pair(
            "classic", [("BRZX", b"boot"), ("BRZX.BIN", paired_payload(b"BRX2", b"boot"))], send
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.outcome_unknown)
        self.assertEqual(send.call_count, 2)

    def test_wrong_target_or_digest_never_reaches_sender(self) -> None:
        wrong = payload(b"BRN2")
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

        good = payload(b"BRX2")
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
        body = payload(b"BRX2")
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
        body = payload(b"BRX2")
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

    def test_apply_update_uses_only_release_protocol_for_capability_check(self) -> None:
        body = payload(b"BRX2")
        asset_item = ReleaseAsset(
            "brzx-2.0.bin",
            "https://github.com/example/brzx-2.0.bin",
            len(body),
            hashlib.sha256(body).hexdigest(),
        )
        release = Release(
            "2.0",
            {"brzx-2.0.bin": asset_item},
            servers={"classic": ServerRelease("2.0", "brzx-2.0.bin")},
            protocol="q4",
        )
        seen_caps = []

        def sender(_ip, _paths, **kwargs):
            seen_caps.append(kwargs["expected_capabilities"])
            return TransferResult(True, "ok")

        self.settled.return_value = ProbeResult(
            ProbeStatus.READY, "Ready", target="classic", version="2.0"
        )
        result = apply_update(
            "192.0.2.1",
            release,
            "classic",
            opener=lambda *_a, **_k: Response(body),
            sender=sender,
        )
        self.assertTrue(result.ok)
        self.assertEqual(seen_caps, [frozenset({"q4"})])
        self.assertEqual(
            self.settled.call_args.kwargs["required_capabilities"],
            frozenset({"q4"}),
        )

    def test_unpack_server_pair_bounds_reads_and_wraps_runtime_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "server.zip"
            archive.write_bytes(
                server_zip([("BRZX", b"boot"), ("BRZX.BIN", payload(b"BRX2"))])
            )
            fake_stream = Mock()
            fake_stream.__enter__ = Mock(return_value=fake_stream)
            fake_stream.__exit__ = Mock(return_value=False)
            fake_stream.read.return_value = b"boot" + b"X" * 10
            with (
                patch("bridgezx.updates.zipfile.ZipFile.open", return_value=fake_stream),
                self.assertRaisesRegex(UpdateError, "member size"),
            ):
                _unpack_server_pair(archive, "classic")

            with (
                patch(
                    "bridgezx.updates.zipfile.ZipFile.open",
                    side_effect=NotImplementedError("unsupported compression"),
                ),
                self.assertRaisesRegex(UpdateError, "Invalid server ZIP"),
            ):
                _unpack_server_pair(archive, "classic")


if __name__ == "__main__":
    unittest.main()
