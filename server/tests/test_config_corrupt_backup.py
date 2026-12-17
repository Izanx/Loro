"""SEC-14: a settings file that does not parse is kept as config.json.bad before defaults take over."""

import tempfile
import unittest
from pathlib import Path

from loro_api.config import ConfigManager


class CorruptConfigTest(unittest.TestCase):
    def test_the_unreadable_file_is_copied_aside(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "config.json").write_text('{"port": 1234, "host": ', encoding="utf-8")
            manager = ConfigManager(data)
            self.assertTrue(manager.config.api_token)
            self.assertEqual((data / "config.json.bad").read_text(encoding="utf-8"), '{"port": 1234, "host": ')


if __name__ == "__main__":
    unittest.main()
