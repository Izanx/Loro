"""Scheduled tasks: when they are due, and what happens after a run or a long sleep (AUT-01)."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from loro_api import maintenance, scheduler

NOW = datetime(2026, 12, 9, 10, 30)  # a Wednesday


class SchedulerTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = scheduler.ScheduleStore(self.root / "schedules.json")

    def test_next_time_of_each_kind(self) -> None:
        cases = {
            "2026-12-10T09:00:00": {"kind": "daily", "time": "09:00"},
            "2026-12-09T23:00:00": {"kind": "daily", "time": "23:00"},
            "2026-12-14T08:00:00": {"kind": "weekly", "weekday": 0, "time": "08:00"},
            "2026-12-16T10:00:00": {"kind": "weekly", "weekday": 2, "time": "10:00"},
            "2026-12-09T16:30:00": {"kind": "hours", "every": 6},
        }
        for expected, task in cases.items():
            self.assertEqual(scheduler.next_run(task, NOW).isoformat(), expected, task)
        self.assertIsNone(scheduler.next_run({"kind": "once", "at": "2026-12-01T09:00"}, NOW))

    def test_a_missed_task_runs_once_and_a_one_off_ends(self) -> None:
        daily = self.store.add({"kind": "daily", "time": "11:00", "prompt": "revisa"}, NOW)
        once = self.store.add({"kind": "once", "at": "2026-12-09T12:00", "prompt": "una"}, NOW)
        woke = datetime(2026, 12, 13, 15, 0)
        self.assertEqual({t["id"] for t in self.store.due(woke)}, {daily["id"], once["id"]})
        for task in self.store.due(woke):
            self.store.ran(task["id"], "started", woke)
        self.assertEqual(self.store.due(woke), [])
        self.assertEqual(self.store.get(daily["id"])["next_run"], "2026-12-14T11:00")
        self.assertFalse(self.store.get(once["id"])["enabled"])

    def test_wrong_times_are_refused(self) -> None:
        for task in ({"kind": "daily", "time": "25:00"}, {"kind": "hours", "every": 0},
                     {"kind": "once", "at": "ayer"}, {"kind": "otra"}):
            with self.assertRaises(ValueError, msg=task):
                self.store.add({"prompt": "x", **task}, NOW)

    def test_cleaning_only_touches_its_own_leftovers(self) -> None:
        data, temp = self.root / "data", self.root / "temp"
        (data / "copies").mkdir(parents=True)
        (data / "copies-removed").mkdir()
        temp.mkdir()
        for path in (data / "copies" / "viva", data / "copies-removed" / "parche", temp / "pre_a", temp / "otro"):
            path.write_text("12345", encoding="utf-8")
        self.assertEqual(maintenance.clean("attachments", data, temp, "pre_", {"pre_a"}), 0)  # still queued
        self.assertEqual(maintenance.clean("attachments", data, temp, "pre_"), 5)
        self.assertEqual(maintenance.clean("removed_copies", data, temp, "pre_"), 5)
        self.assertTrue((data / "copies" / "viva").exists() and (temp / "otro").exists())
        report = maintenance.diagnostics("1", {"port": 8775}, [], [], "token abc123secreto", ("abc123secreto",))
        self.assertNotIn("abc123secreto", report)


if __name__ == "__main__":
    unittest.main()
