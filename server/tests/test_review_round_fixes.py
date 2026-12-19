"""Fixes of the last review: unreadable stores are not overwritten, background loops survive, the queue is checked."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from loro_api.json_store import StoreUnreadable
from loro_api.scheduler import ResultStore, ScheduleStore

SERVER = Path(__file__).resolve().parents[1] / "loro_api"


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_an_unreadable_schedule_file_is_not_overwritten(self) -> None:
        path = self.folder / "schedules.json"
        path.write_text("{not json", encoding="utf-8")
        store = ScheduleStore(path)
        self.assertEqual(store.all(), [])
        with self.assertRaises(StoreUnreadable):
            store.add({"prompt": "x", "project": "/p", "engine": "claude", "kind": "daily", "time": "08:00"}, datetime.now())
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")
        self.assertTrue(path.with_name("schedules.json.unreadable").exists())

    def test_a_task_with_a_bad_next_run_does_not_break_the_due_list(self) -> None:
        path = self.folder / "schedules.json"
        path.write_text('[{"id": "a", "enabled": true, "next_run": "garbage"}, {"id": "b", "enabled": true, "next_run": "2000-01-01T00:00"}]', encoding="utf-8")
        self.assertEqual([task["id"] for task in ScheduleStore(path).due(datetime.now())], ["b"])

    def test_an_unreadable_results_file_is_not_overwritten(self) -> None:
        path = self.folder / "results.json"
        path.write_text("oops", encoding="utf-8")
        store = ResultStore(path)
        self.assertEqual(store.items(), [])
        with self.assertRaises(StoreUnreadable):
            store.add("title", "text", None, "claude")
        self.assertEqual(path.read_text(encoding="utf-8"), "oops")


class LifespanTests(unittest.TestCase):
    def test_the_queue_check_is_started_and_every_loop_catches_its_errors(self) -> None:
        source = (SERVER / "server.py").read_text(encoding="utf-8")
        self.assertIn("asyncio.create_task(dispatch_queue())", source)
        for loop in ("follow_terminals", "follow_schedules", "watch_resources", "dispatch_queue"):
            body = source.split(f"async def {loop}()", 1)[1].split("\n        async def ", 1)[0].split("\n        terminal_watch", 1)[0]
            self.assertIn("except Exception", body, loop)


if __name__ == "__main__":
    unittest.main()
