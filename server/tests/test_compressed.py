"""The history of a conversation travels compressed to the clients that take it."""

from __future__ import annotations

import gzip
import json
import unittest

from loro_api.compressed import accepts_gzip, gzip_json


class CompressedTests(unittest.TestCase):
    def test_which_clients_take_it(self) -> None:
        for header in ("gzip", "gzip, deflate, br", "br, GZIP;q=0.5"):
            self.assertTrue(accepts_gzip(header), header)
        for header in ("", "identity", "br", "gzip;q=0", "gzip; q=0.0"):
            self.assertFalse(accepts_gzip(header), header)

    def test_the_answer_comes_back_whole_and_much_lighter(self) -> None:
        content = {"messages": [{"text": "¿Listo?", "output": "línea repetida\n" * 500}]}
        response = gzip_json(content)
        self.assertEqual(response.headers["content-encoding"], "gzip")
        self.assertEqual(json.loads(gzip.decompress(response.body)), content)
        self.assertLess(len(response.body), len(json.dumps(content)) / 10)

    def test_a_broken_character_does_not_lose_the_history(self) -> None:
        self.assertIn("text", json.loads(gzip.decompress(gzip_json({"text": "a\ud800b"}).body)))


if __name__ == "__main__":
    unittest.main()
