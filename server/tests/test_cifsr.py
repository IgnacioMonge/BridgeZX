"""Boundary checks for the Spectrum CIFSR parser contract."""

import unittest


STAIP_PREFIX = b'+CIFSR:STAIP,"'


def parse_cifsr_ip(response: bytes) -> bytes:
    if not response.endswith(b"\r\nOK\r\n"):
        raise ValueError("missing final OK")

    prefix = response.find(STAIP_PREFIX)
    if prefix < 0:
        raise ValueError("missing STAIP")

    start = prefix + len(STAIP_PREFIX)
    end = response.find(b'"', start)
    if end < 0 or end - start > 15:
        raise ValueError("missing or late closing quote")
    result = response[start:end]

    if not result or result.startswith(b"0."):
        raise ValueError("invalid address")
    return bytes(result)


class TestCifsrParser(unittest.TestCase):
    def test_accepts_staip_after_apip_and_apmac(self):
        self.assertEqual(
            parse_cifsr_ip(
                b'\r\n+CIFSR:APIP,"192.168.4.1"\r\n'
                b'+CIFSR:APMAC,"aa:bb:cc:dd:ee:ff"\r\n'
                b'+CIFSR:STAIP,"192.168.100.200"\r\nOK\r\n'
            ),
            b"192.168.100.200",
        )

    def test_rejects_non_staip_or_incomplete_responses(self):
        responses = {
            "APIP only": b'\r\n+CIFSR:APIP,"192.168.4.1"\r\nOK\r\n',
            "STAIP6": b'\r\n+CIFSR:STAIP6,"fe80::1"\r\nOK\r\n',
            "empty": b'\r\n+CIFSR:STAIP,""\r\nOK\r\n',
            "unassigned": b'\r\n+CIFSR:STAIP,"0.0.0.0"\r\nOK\r\n',
            "overlong": b'\r\n+CIFSR:STAIP,"1234567890123456"\r\nOK\r\n',
            "missing quote": b'\r\n+CIFSR:STAIP,"192.168.4.10\r\nOK\r\n',
            "missing OK": b'\r\n+CIFSR:STAIP,"192.168.4.10"\r\n',
        }
        for name, response in responses.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    parse_cifsr_ip(response)


if __name__ == "__main__":
    unittest.main()
