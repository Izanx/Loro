"""SRV84-03/04/05/06 and FAB84-13: stores that lose notes under concurrent writes, copies that vanish when the
list is unreadable, and one damaged database that left the others without backup."""

import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from loro_api.abandoned_runs import AbandonedRuns
from loro_api.conversation_copies import CopyStore
from loro_api.db_backup import backup_all, decrypt_backup
from loro_api.json_store import StoreUnreadable
from loro_api.scheduler import ResultStore


def run_in_threads(count: int, work) -> None:  # noqa: ANN001
    threads = [threading.Thread(target=work, args=(n,)) for n in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


class StoreLocksTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_abandoned_runs_keep_every_note_written_at_once(self) -> None:
        store = AbandonedRuns(self.root / "abandoned-runs.json")
        run_in_threads(16, lambda n: store.add(detail=f"d{n}", conversation_id=f"c{n}", engine="claude"))
        self.assertEqual(len(store.items()), 16)

    def test_schedule_results_keep_every_note_written_at_once(self) -> None:
        store = ResultStore(self.root / "schedule-results.json")
        run_in_threads(16, lambda n: store.add(f"t{n}", "x", f"c{n}", "claude"))
        self.assertEqual(len(store.items()), 16)

    def test_a_broken_abandoned_file_is_kept_aside_before_it_is_replaced(self) -> None:
        path = self.root / "abandoned-runs.json"
        path.write_text("{no es json", encoding="utf-8")
        AbandonedRuns(path).add(detail="x", conversation_id=None, engine=None)
        self.assertEqual((self.root / "abandoned-runs.json.unreadable").read_text(encoding="utf-8"), "{no es json")

    def test_an_unreadable_copies_file_is_not_overwritten_by_the_next_save(self) -> None:
        path = self.root / "copies.json"
        path.write_text("[{roto", encoding="utf-8")
        store = CopyStore(path, self.root / "copies")
        with self.assertRaises(StoreUnreadable):
            store.save(object())  # type: ignore[arg-type]  # refused before it looks at the copy
        self.assertEqual(path.read_text(encoding="utf-8"), "[{roto")
        self.assertTrue((self.root / "copies.json.unreadable").exists())


class BackupTests(unittest.TestCase):
    def test_a_damaged_database_does_not_stop_the_other_copies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data / "a.sqlite3").write_bytes(b"esto no es sqlite" * 50)
            good = sqlite3.connect(data / "b.sqlite3")
            good.execute("create table t(x)")
            good.execute("insert into t values (7)")
            good.commit()
            good.close()
            made = backup_all(data)
            self.assertEqual([p.name.split(".")[0] for p in made], ["b"])
            restored = Path(tmp) / "restored.sqlite3"
            restored.write_bytes(decrypt_backup(made[0], data))
            check = sqlite3.connect(restored)
            try:
                self.assertEqual(check.execute("select x from t").fetchone(), (7,))
            finally:
                check.close()


if __name__ == "__main__":
    unittest.main()
