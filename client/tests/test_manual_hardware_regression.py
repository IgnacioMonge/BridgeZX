"""Contract for the official manual hardware regression."""

import unittest

import manual_multifile_crc as hardware


class ManualHardwareRegressionTests(unittest.TestCase):
    def test_all_selects_every_scenario_and_safe_destination(self):
        args = hardware._parse_args(["--scenario", "all"])

        self.assertEqual(args.destination, "brzxtest")
        self.assertEqual(
            hardware.OFFICIAL_SCENARIOS,
            (
                "batch",
                "multibatch",
                "large",
                "limit",
                "cancel",
                "terminal",
                "lease",
            ),
        )


if __name__ == "__main__":
    unittest.main()
