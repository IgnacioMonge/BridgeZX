"""The client source owns the version used by every release target."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class TestVersionContract(unittest.TestCase):
    def test_one_version_feeds_client_and_both_servers(self) -> None:
        init = (ROOT / "client/bridgezx/__init__.py").read_text(encoding="utf-8")
        match = re.search(r'^__version__ = "([^"]+)"$', init, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "1.0")

        project = (ROOT / "client/pyproject.toml").read_text(encoding="utf-8")
        makefile = (ROOT / "server/Makefile").read_text(encoding="utf-8")
        boot = (ROOT / "server/boot.asm").read_text(encoding="utf-8")
        self.assertIn('dynamic = ["version"]', project)
        self.assertIn('version = {attr = "bridgezx.__version__"}', project)
        self.assertIn("VERSION_SOURCE := ../client/bridgezx/__init__.py", makefile)
        self.assertIn('include "version.inc"', boot)
        self.assertNotRegex(boot, r'Bridge(?:Next|ZX) [0-9]')

    def test_probe_metadata_uses_shared_version_and_bounded_payload(self) -> None:
        makefile = (ROOT / "server/Makefile").read_text(encoding="utf-8")
        net = (ROOT / "server/modules/net.asm").read_text(encoding="utf-8")
        self.assertIn("probe_version.inc: $(VERSION_SOURCE)", makefile)
        self.assertIn('db "OK", 13, 10, "BRIDGEZX/1 "', net)
        self.assertIn('include "probe_version.inc"', net)
        self.assertIn("PROBE_REPLY_LEN = probe_payload_end - probe_payload", net)
        self.assertIn("ASSERT PROBE_REPLY_LEN <= 64", net)
        payload = net.split("probe_payload:", 1)[1].split("probe_payload_end:", 1)[0]
        self.assertNotIn("db 0", payload)


if __name__ == "__main__":
    unittest.main()
