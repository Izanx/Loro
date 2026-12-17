"""SVR-18: the security log still shows what came before a rotation; storage ignores a file that vanished."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import audit, maintenance


class AuditRotationTests(unittest.TestCase):
    def test_recent_reads_the_previous_generation_and_bad_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            audit.configure(data, lambda: "")
            old = data / "audit.old.jsonl"
            old.write_bytes(json.dumps({"kind": "old"}).encode() + b"\n\xff\xfe\n")
            (data / "audit.jsonl").write_text(json.dumps({"kind": "new"}) + "\n", encoding="utf-8")
            self.assertEqual([e["kind"] for e in audit.recent()], ["new", "old"])
            self.assertEqual(len(audit.recent(limit=1)), 1)


class StorageTests(unittest.TestCase):
    def test_a_file_that_disappears_counts_zero(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            gone = Path(folder) / "x"
            self.assertEqual(maintenance._size(gone), 0)
            with mock.patch.object(maintenance, "_files", return_value=[gone]):
                rows = maintenance.storage(Path(folder), Path(folder), "up-")
            self.assertTrue(all(row["bytes"] == 0 for row in rows))


if __name__ == "__main__":
    unittest.main()
