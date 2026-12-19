"""Old chat attachments are removed from the temporary folder (the agy adapter stopped deleting them after each turn)."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from loro_api.config import purge_old_files


class PurgeTests(unittest.TestCase):
    def test_only_old_files_with_the_prefix_go(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            now = time.time()
            old, recent, other, nested = (folder / "loro_api_file_old.png", folder / "loro_api_file_new.png",
                                          folder / "otra-cosa.txt", folder / "loro_api_file_dir")
            for path in (old, recent, other):
                path.write_text("x", encoding="utf-8")
            nested.mkdir()
            for path in (old, other):
                os.utime(path, (now - 40 * 86400, now - 40 * 86400))
            removed = purge_old_files(folder, "loro_api_file_", 30 * 86400, now=now)
            self.assertEqual(removed, 1)
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists() and other.exists() and nested.exists())  # other files and folders untouched

    def test_a_missing_folder_is_not_an_error(self) -> None:
        self.assertEqual(purge_old_files(Path("/no/existe/de/verdad"), "x", 1), 0)


if __name__ == "__main__":
    unittest.main()
