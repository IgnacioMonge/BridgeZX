"""Release, client, server, and wire versions have one explicit contract."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class TestVersionContract(unittest.TestCase):
    def test_component_versions_feed_their_own_release_targets(self) -> None:
        versions_source = (ROOT / "client/bridgezx/versions.py").read_text(
            encoding="utf-8"
        )
        versions = dict(
            re.findall(r'^(\w+_VERSION) = "([^"]+)"$', versions_source, re.MULTILINE)
        )
        protocol = re.search(
            r'^WIRE_PROTOCOL = "([^"]+)"$', versions_source, re.MULTILINE
        )
        self.assertEqual(
            versions,
            {
                "RELEASE_VERSION": "1.3.0",
                "CLIENT_VERSION": "1.3.0",
                "SERVER_VERSION": "1.3.0",
            },
        )
        self.assertIsNotNone(protocol)

        init = (ROOT / "client/bridgezx/__init__.py").read_text(encoding="utf-8")
        self.assertIn("from .versions import CLIENT_VERSION", init)
        self.assertIn("__version__ = CLIENT_VERSION", init)

        project = (ROOT / "client/pyproject.toml").read_text(encoding="utf-8")
        makefile = (ROOT / "server/Makefile").read_text(encoding="utf-8")
        boot = (ROOT / "server/boot.asm").read_text(encoding="utf-8")
        self.assertIn('dynamic = ["version"]', project)
        self.assertIn('version = {attr = "bridgezx.__version__"}', project)
        self.assertIn("VERSION_SOURCE := ../client/bridgezx/versions.py", makefile)
        self.assertIn("SERVER_VERSION", makefile)
        self.assertIn('include "probe_version.inc"', boot)
        self.assertNotRegex(boot, r'Bridge(?:Next|ZX) [0-9]')

    def test_probe_metadata_uses_shared_version_and_bounded_payload(self) -> None:
        makefile = (ROOT / "server/Makefile").read_text(encoding="utf-8")
        versions = (ROOT / "client/bridgezx/versions.py").read_text(encoding="utf-8")
        net = (ROOT / "server/modules/net.asm").read_text(encoding="utf-8")
        self.assertIn("probe_version.inc: $(VERSION_SOURCE)", makefile)
        self.assertIn('db "OK", 13, 10, "BRIDGEZX/2 "', net)
        protocol = re.search(
            r'^WIRE_PROTOCOL = "([^"]+)"$', versions, re.MULTILINE
        )
        self.assertIsNotNone(protocol)
        self.assertIn(f'db " {protocol.group(1)}"', net)
        self.assertIn('include "probe_version.inc"', net)
        self.assertIn("PROBE_REPLY_LEN = probe_payload_end - probe_payload", net)
        self.assertIn("ASSERT PROBE_REPLY_LEN <= 64", net)
        payload = net.split("probe_payload:", 1)[1].split("probe_payload_end:", 1)[0]
        self.assertNotIn("db 0", payload)


if __name__ == "__main__":
    unittest.main()
