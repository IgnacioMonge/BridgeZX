"""Boundary checks for the Spectrum CIFSR parser contract."""

import unittest


def parse_cifsr_ip(quoted_ip: bytes) -> bytes:
    result = bytearray()
    for byte in quoted_ip[:16]:
        if byte == ord('"'):
            break
        result.append(byte)
    else:
        raise ValueError("missing or late closing quote")

    if not result or result.startswith(b"0."):
        raise ValueError("invalid address")
    return bytes(result)


class TestCifsrParser(unittest.TestCase):
    def test_accepts_longest_ipv4_text(self):
        self.assertEqual(
            parse_cifsr_ip(b'192.168.100.200"'),
            b"192.168.100.200",
        )

    def test_rejects_overlong_or_unassigned_address(self):
        with self.assertRaises(ValueError):
            parse_cifsr_ip(b'1234567890123456"')
        with self.assertRaises(ValueError):
            parse_cifsr_ip(b'0.0.0.0"')


if __name__ == "__main__":
    unittest.main()
