import tempfile
import time
import unittest
from pathlib import Path

from loro_api.recency import AUTO_ARCHIVE_SECONDS, ProjectUse, is_old, parse_time


class RecencyTest(unittest.TestCase):
    def test_reads_the_formats_the_engines_write(self) -> None:
        self.assertGreater(parse_time("2026-12-09 11:57"), 0)
        self.assertEqual(parse_time("2026-12-09T10:00:00Z"), parse_time("2026-12-09T11:00:00+01:00"))
        self.assertEqual(parse_time(1_765_000_000_000), 1_765_000_000)
        self.assertEqual(parse_time(1_765_000_000), 1_765_000_000)

    def test_unreadable_is_zero(self) -> None:
        self.assertEqual(parse_time(""), 0)
        self.assertEqual(parse_time("ayer"), 0)
        self.assertEqual(parse_time(None), 0)

    def test_old_after_twelve_months(self) -> None:
        now = time.time()
        self.assertFalse(is_old(int(now) - 100, now))
        self.assertTrue(is_old(int(now - AUTO_ARCHIVE_SECONDS - 10), now))
        self.assertFalse(is_old(0, now))  # unknown date: never archived

    def test_project_use_is_remembered(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            use = ProjectUse(Path(folder) / "use.json")
            self.assertEqual(use.all(), {})
            use.touch("/a")
            self.assertIn("/a", ProjectUse(Path(folder) / "use.json").all())


if __name__ == "__main__":
    unittest.main()
