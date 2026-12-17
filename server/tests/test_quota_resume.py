"""65: «carry on when the quota is back» is a one-off task in that conversation, listed and cancellable."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from loro_api.scheduler import ScheduleStore


class QuotaResumeTests(unittest.TestCase):
    def test_it_is_a_one_off_task_that_keeps_its_conversation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            now = datetime(2026, 12, 12, 10, 0)
            task = store.add({"prompt": "go on", "project": "/p", "engine": "claude", "kind": "once", "at": "2026-12-12T19:01",
                              "same_conversation": True, "resume": True, "conversation_id": "abc"}, now)
            self.assertEqual((task["resume"], task["conversation_id"], task["next_run"]), (True, "abc", "2026-12-12T19:01"))
            self.assertEqual(store.due(datetime(2026, 12, 12, 19, 0)), [])
            self.assertEqual([t["id"] for t in store.due(datetime(2026, 12, 12, 19, 2))], [task["id"]])
            store.ran(task["id"], "started", datetime(2026, 12, 12, 19, 2))
            done = store.get(task["id"])
            assert done is not None
            self.assertFalse(done["enabled"])  # a one-off is over once it ran

    def test_a_reset_in_the_past_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            with self.assertRaises(ValueError):
                store.add({"prompt": "go on", "project": "/p", "engine": "claude", "kind": "once", "at": "2026-12-12T08:00",
                           "resume": True}, datetime(2026, 12, 12, 10, 0))

    def test_editing_keeps_the_resume_mark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            now = datetime(2026, 12, 12, 10, 0)
            task = store.add({"prompt": "go on", "project": "/p", "engine": "claude", "kind": "once", "at": "2026-12-12T19:01",
                              "resume": True, "same_conversation": True, "conversation_id": "abc"}, now)
            edited = store.replace(task["id"], {"prompt": "go on, carefully", "project": "/p", "engine": "claude", "kind": "once",
                                                "at": "2026-12-12T20:00", "same_conversation": True}, now)
            self.assertTrue(edited["resume"])
            self.assertEqual(edited["conversation_id"], "abc")


if __name__ == "__main__":
    unittest.main()
