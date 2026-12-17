"""SVR-10: the backup key is created whole and checked when read."""

import tempfile
import threading
import unittest
from pathlib import Path

from loro_api import db_backup


class BackupKeyTest(unittest.TestCase):
    def test_two_threads_at_first_use_get_the_same_key(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            keys: list[bytes] = []
            threads = [threading.Thread(target=lambda: keys.append(db_backup._backup_key(data))) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(len(set(keys)), 1)
            self.assertEqual(len(keys[0]), 32)
            self.assertEqual([p.name for p in data.iterdir()], ["backup.key"])

    def test_an_empty_key_file_is_refused_not_used(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "backup.key").write_bytes(b"")
            with self.assertRaises(ValueError):
                db_backup._backup_key(Path(folder))


if __name__ == "__main__":
    unittest.main()
