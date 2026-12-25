import tempfile
import unittest
from pathlib import Path

from loro_api.config import keep_unreadable


class KeepUnreadableTest(unittest.TestCase):
    def test_moves_a_broken_file_aside(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "contracts.json"
            path.write_text("{broken", encoding="utf-8")
            keep_unreadable(path)
            self.assertFalse(path.exists())
            self.assertEqual((Path(tmp) / "contracts.json.unreadable").read_text(encoding="utf-8"), "{broken")

    def test_missing_file_is_fine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            keep_unreadable(Path(tmp) / "none.json")


if __name__ == "__main__":
    unittest.main()
