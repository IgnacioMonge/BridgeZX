"""Boundary model for the Next soft-listener verification response."""

import unittest


STATUS_PREFIX = b"+CIPSERVER:1,"


def _check_ok_err(data: bytes) -> None:
    for index in range(len(data)):
        tail = data[index:]
        if tail.startswith((b"ERROR", b"FAIL")):
            raise ValueError("negative AT reply")
        if tail.startswith(b"OK"):
            if b"\n" not in tail[2:]:
                raise ValueError("unterminated OK")
            return
    raise ValueError("missing final OK")


def parse_cipserver(response: bytes, expected_port: bytes = b"6144") -> bytes | None:
    if not 1 <= len(expected_port) <= 5 or not expected_port.isdigit():
        raise ValueError("invalid configured port")
    start = response.find(STATUS_PREFIX)
    if start < 0:
        if any(line.removesuffix(b"\r") in (b"ERROR", b"FAIL")
               for line in response.split(b"\n")[:-1]):
            return None
        raise ValueError("missing exact listener status")
    start += len(STATUS_PREFIX)
    end = start + len(expected_port)
    if response[start:end] != expected_port:
        raise ValueError("wrong listener port")
    if end >= len(response) or response[end] not in b"\r\n,":
        raise ValueError("wrong listener delimiter")
    _check_ok_err(response[end + 1 :])
    return expected_port


class TestCipserverParser(unittest.TestCase):
    def test_accepts_line_noise_and_extra_fields(self):
        self.assertEqual(
            parse_cipserver(
                b"\r\n+CIPSERVER:1,6144,0\r\nOK\r\n"
            ),
            b"6144",
        )

    def test_accepts_all_allowed_delimiters(self):
        for delimiter in (b"\r", b"\n", b","):
            with self.subTest(delimiter=delimiter):
                self.assertEqual(
                    parse_cipserver(
                        b"+CIPSERVER:1,6144" + delimiter + b"OK\r\n"
                    ),
                    b"6144",
                )

    def test_accepts_explicit_unsupported_query(self):
        for response in (b"\r\nERROR\r\n", b"noise\r\nFAIL\r\n"):
            with self.subTest(response=response):
                self.assertIsNone(parse_cipserver(response))

    def test_rejects_timeout_mode_port_and_prefix_mismatch(self):
        responses = (
            b"ERROR", b"FAIL\r", b"ERRORjunk\r\n", b"noiseFAIL\r\n",
            b"SEND FAIL\r\n",
            b"+CIPSERVER:1,6144\r\nERROR\r\n",
            b"+CIPSERVER:1,6144\r\n",
            b"OK\r\n",
            b"+CIPSERVER:0,6144\r\nOK\r\n",
            b"+CIPSERVER:1,6145\r\nOK\r\n",
            b"+CIPSERVER;1,6144\r\nOK\r\n",
            b"+CIPSERVER:1,6144;\r\nOK\r\n",
        )
        for response in responses:
            with self.subTest(response=response):
                with self.assertRaises(ValueError):
                    parse_cipserver(response)


if __name__ == "__main__":
    unittest.main()
