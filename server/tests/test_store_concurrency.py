"""FSG-05, FSG-06, FSG-14: los almacenes que leen y reescriben desde hilos no pierden registros."""

import tempfile
import threading
import unittest
from pathlib import Path

from loro_api import protected_paths, turn_changes
from loro_api.config import atomic_write_text
from loro_api.conversation_copies import Copy, CopyStore


def in_threads(count: int, work) -> list[BaseException]:  # type: ignore[no-untyped-def]
    errors: list[BaseException] = []

    def run(n: int) -> None:
        try:
            work(n)
        except BaseException as exc:  # noqa: BLE001 - the test reports what a thread raised
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(n,)) for n in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


class ConcurrentWritesTest(unittest.TestCase):
    def test_atomic_write_from_many_threads_never_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.json"
            self.assertEqual(in_threads(20, lambda n: atomic_write_text(path, str(n))), [])
            self.assertTrue(path.read_text(encoding="utf-8").isdigit())
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["x.json"])

    def test_twenty_threads_saving_copies_keep_all_twenty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            store = CopyStore(root / "copies.json", root / "copies")

            def save(n: int) -> None:
                store.save(Copy(f"c{n}", str(root), str(root), str(root), str(root), "base"))

            self.assertEqual(in_threads(20, save), [])
            self.assertEqual(len(store.all()), 20)

    def test_turn_history_keeps_every_turn_saved_from_threads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.assertEqual(in_threads(15, lambda n: turn_changes.save(data, "conv", "/p", f"b{n}", f"a{n}")), [])
            record = turn_changes._load(turn_changes._record(data, "conv"))
            self.assertEqual(len(record["turns"]), 15)


class ScheduleStoreThreadsTest(unittest.TestCase):
    def test_concurrent_updates_keep_every_change(self) -> None:
        from datetime import datetime

        from loro_api.scheduler import ScheduleStore

        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            ids = []
            for n in range(12):
                ids.append(store.add({"kind": "daily", "time": "09:00", "prompt": f"p{n}", "engine": "claude",
                                      "project": tmp, "mode": "plan"}, datetime(2026, 1, 1))["id"])
            self.assertEqual(in_threads(12, lambda n: store.update(ids[n], last_status=f"s{n}")), [])
            self.assertEqual(sorted(t["last_status"] for t in store.all()), sorted(f"s{n}" for n in range(12)))


class CopiesAreWorkFoldersTest(unittest.TestCase):
    def test_conversation_copies_are_not_protected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp).resolve() / "data"
            (data / "copies" / "abc").mkdir(parents=True)
            protected_paths.protect_data_dir(data)
            self.assertFalse(protected_paths.is_protected(data / "copies" / "abc" / "a.txt"))
            self.assertTrue(protected_paths.is_protected(data / "devices.json"))


if __name__ == "__main__":
    unittest.main()
