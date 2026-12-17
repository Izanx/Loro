"""REV-032: the note on a cut diff is in the language of the request."""

import unittest

from loro_api import i18n
from loro_api.diff_limit import DIFF_LIMIT, truncate_diff


class TruncateDiffTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_language("es")

    def test_a_short_diff_is_left_as_it_is(self) -> None:
        self.assertEqual(truncate_diff("+a"), "+a")
        self.assertEqual(truncate_diff("x" * DIFF_LIMIT), "x" * DIFF_LIMIT)

    def test_a_long_diff_is_cut_with_a_translated_note(self) -> None:
        i18n.set_language("en")
        self.assertEqual(truncate_diff("abcdef", limit=3), "abc\n... [diff truncated]")
        i18n.set_language("es")
        self.assertEqual(truncate_diff("abcdef", limit=3), "abc\n... [diff truncado]")


if __name__ == "__main__":
    unittest.main()
