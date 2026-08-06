"""Server release update checks without network or Qt."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import Mock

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
    apply_update,
    check_latest_release,
    parse_release,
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


def release_json(version: str = "v1.2.3") -> tuple[bytes, bytes, bytes]:
    classic = payload(b"BRX1")
    next_payload = payload(b"BRN1")
    body = json.dumps(
        {
            "tag_name": version,
            "draft": False,
            "prerelease": False,
            "assets": [asset("brzx.bin", classic), asset("brzxn.bin", next_payload)],
        }
    ).encode()
    return body, classic, next_payload


class TestVersionsAndReleaseMetadata(unittest.TestCase):
    def test_release_workflow_publishes_exact_update_payloads(self) -> None:
        workflow = (ROOT.parent / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        for source, asset_name in (
            ("server/build/brzx.bin", "brzx.bin"),
            ("server/build/next/brzxn.bin", "brzxn.bin"),
        ):
            self.assertIn(f"cp {source} artifacts/{asset_name}", workflow)
            self.assertIn(f"artifacts/{asset_name}", workflow)

    def test_stable_numeric_versions_normalize_trailing_zeroes(self) -> None:
        self.assertEqual(version_key("1.0"), version_key("v1.0.0"))
        self.assertGreater(version_key("1.0.1"), version_key("1.0"))
        for malformed in ("1", "v1.2.3-rc1", "1.2.x", " 1.2 beta "):
            with self.subTest(malformed=malformed), self.assertRaises(UpdateError):
                version_key(malformed)

    def test_check_compares_current_version_without_network(self) -> None:
        body, _classic, _next = release_json("v1.0.0")
        result = check_latest_release("1.0", opener=lambda *_a, **_k: Response(body))
        self.assertFalse(result.available)
        newer = check_latest_release(
            "0.9.9", opener=lambda *_a, **_k: Response(body)
        )
        self.assertTrue(newer.available)

        old_without_payloads = json.dumps(
            {
                "tag_name": "v0.5.3",
                "draft": False,
                "prerelease": False,
                "assets": [],
            }
        ).encode()
        old = check_latest_release(
            "1.0", opener=lambda *_a, **_k: Response(old_without_payloads)
        )
        self.assertFalse(old.available)

    def test_release_requires_one_exact_asset_per_target(self) -> None:
        body, _classic, _next = release_json()
        parsed = parse_release(body)
        self.assertEqual(set(parsed.assets), {"brzx.bin", "brzxn.bin"})

        data = json.loads(body)
        data["assets"].append(dict(data["assets"][0]))
        with self.assertRaisesRegex(UpdateError, "duplicate brzx.bin"):
            parse_release(json.dumps(data).encode())

    def test_check_requires_only_selected_target_and_reports_no_release(self) -> None:
        body, _classic, _next = release_json()
        data = json.loads(body)
        data["assets"] = data["assets"][:1]
        selected = check_latest_release(
            "1.0",
            target="classic",
            opener=lambda *_a, **_k: Response(json.dumps(data).encode()),
        )
        self.assertTrue(selected.available)
        with self.assertRaisesRegex(UpdateError, "brzxn.bin"):
            check_latest_release(
                "1.0",
                target="next",
                opener=lambda *_a, **_k: Response(json.dumps(data).encode()),
            )

        def missing(*_args, **_kwargs):
            raise HTTPError("https://example", 404, "Not Found", {}, None)

        with self.assertRaisesRegex(UpdateError, "No published"):
            check_latest_release("1.0", target="classic", opener=missing)

        data = json.loads(body)
        data["assets"] = data["assets"][:1]
        with self.assertRaisesRegex(UpdateError, "brzxn.bin"):
            parse_release(json.dumps(data).encode())

        data = json.loads(body)
        data["tag_name"] = "v1.0"
        self.assertEqual(parse_release(json.dumps(data).encode()).version, "1.0")
        for malformed in ("v1", "v1.2.3-rc1"):
            data["tag_name"] = malformed
            with self.subTest(malformed=malformed), self.assertRaises(UpdateError):
                parse_release(json.dumps(data).encode())

    def test_release_rejects_bad_transport_size_digest_and_json_bound(self) -> None:
        body, _classic, _next = release_json()
        cases = []
        for field, value in (
            ("browser_download_url", "http://example/brzx.bin"),
            ("size", C.BRZX_PAYLOAD_MAX_BYTES + 1),
            ("digest", "sha256:bad"),
        ):
            data = json.loads(body)
            data["assets"][0][field] = value
            cases.append(json.dumps(data).encode())
        for malformed in cases:
            with self.subTest(), self.assertRaises(UpdateError):
                parse_release(malformed)
        with self.assertRaises(UpdateError):
            parse_release(b" " * (MAX_RELEASE_JSON_BYTES + 1))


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

        def sender(
            _ip,
            paths,
            *,
            progress=None,
            expected_target=None,
            expected_version=None,
        ):
            self.assertEqual(len(paths), 1)
            self.assertEqual(paths[0].name, "BRZX")
            self.assertTrue(paths[0].exists())
            staged.append(paths[0])
            self.assertEqual(expected_target, "classic")
            self.assertEqual(expected_version, "1.2.3")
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
        )
        self.assertTrue(result.ok)
        self.assertFalse(staged[0].exists())
        self.assertIn("Payload verified", " ".join(messages))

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
