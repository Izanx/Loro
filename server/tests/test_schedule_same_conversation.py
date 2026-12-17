"""A task that keeps one conversation remembers it, and a task that does not leaves no trace of it."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from loro_api.scheduler import ResultStore, ScheduleStore, first_line, is_quiet


class SameConversationTests(unittest.TestCase):
    def test_the_conversation_is_kept_with_the_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            task = store.add(
                {"prompt": "vigila", "project": "/p", "engine": "claude", "kind": "daily", "time": "04:00",
                 "same_conversation": True},
                datetime(2026, 12, 9, 12, 0),
            )
            self.assertTrue(task["same_conversation"])
            store.update(task["id"], conversation_id="abc")
            store.ran(task["id"], "started", datetime(2026, 12, 10, 4, 0))
            kept = store.get(task["id"])
            assert kept is not None
            self.assertEqual(kept["conversation_id"], "abc")
            self.assertEqual(kept["next_run"], "2026-12-11T04:00")

    def test_editing_keeps_the_history_and_the_pause(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            now = datetime(2026, 12, 9, 12, 0)
            task = store.add({"prompt": "a", "project": "/p", "engine": "claude", "kind": "daily", "time": "04:00",
                              "same_conversation": True}, now)
            store.update(task["id"], conversation_id="abc", last_run="2026-12-09T04:00", last_status="started")
            store.set_enabled(task["id"], False, now)
            edited = store.replace(task["id"], {"prompt": "b", "project": "/p", "engine": "claude", "kind": "weekly",
                                                "time": "09:30", "weekday": 2, "same_conversation": True}, now)
            self.assertEqual((edited["prompt"], edited["kind"], edited["enabled"]), ("b", "weekly", False))
            self.assertEqual((edited["conversation_id"], edited["last_status"]), ("abc", "started"))
            moved = store.replace(task["id"], {"prompt": "b", "project": "/p", "engine": "codex", "kind": "daily",
                                               "time": "05:00", "same_conversation": True}, now)
            self.assertNotIn("conversation_id", moved)  # another engine cannot go on in that conversation
            with self.assertRaises(KeyError):
                store.replace("nope", {"prompt": "x", "project": "/p", "engine": "claude", "kind": "daily", "time": "04:00"}, now)

    def test_the_model_and_effort_are_kept_and_edited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            now = datetime(2026, 12, 9, 12, 0)
            task = store.add({"prompt": "a", "project": "/p", "engine": "claude", "model": "opus", "effort": "high",
                              "kind": "daily", "time": "04:00"}, now)
            self.assertEqual((task["model"], task["effort"]), ("opus", "high"))
            edited = store.replace(task["id"], {"prompt": "a", "project": "/p", "engine": "claude", "model": None,
                                                "effort": None, "kind": "daily", "time": "04:00"}, now)
            self.assertEqual((edited["model"], edited["effort"]), (None, None))

    def test_results_wait_until_dismissed_or_seen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ResultStore(Path(tmp) / "results.json")
            store.add("Terminada", "Hay novedades", "c1", "claude")
            store.add("Terminada", "Otra", "c2", "claude")
            first, second = store.items()
            self.assertTrue(store.dismiss(first["id"]))
            self.assertFalse(store.dismiss(first["id"]))
            store.dismiss_conversation("c2")
            self.assertEqual(store.items(), [])
            self.assertEqual(second["conversation_id"], "c2")
            store.add("Hoy", "a", "c3", "claude")
            store.add("Mañana", "b", "c3", "claude")
            self.assertEqual([item["title"] for item in store.items()], ["Mañana"])

    def test_a_report_without_news_does_not_ask_for_attention(self) -> None:
        self.assertTrue(is_quiet("Sin novedades hoy."))
        self.assertTrue(is_quiet("**Sin novedades** hoy"))
        self.assertFalse(is_quiet("**Resumen:** hay versiones nuevas"))
        # ORCA-REM-03: only the bare marker is quiet; anything that goes on reaches the user.
        self.assertTrue(is_quiet("No news."))
        self.assertFalse(is_quiet("Sin novedades, pero el build falla"))
        self.assertFalse(is_quiet("Sin novedades en dependencias. El build de Android falla desde ayer."))
        self.assertFalse(is_quiet("Sin novedades.\n\n- Ojo: el certificado caduca mañana"))
        self.assertFalse(is_quiet("No news on deps, however CI is red"))

    def test_scheduled_tasks_are_told_how_to_stay_quiet(self) -> None:
        from loro_api.knowledge_context import strip_context
        from loro_api.scheduler import quiet_request

        self.assertTrue(is_quiet("Sin novedades") and "«Sin novedades»" in quiet_request())
        self.assertEqual(strip_context(quiet_request() + "Revisa las dependencias"), "Revisa las dependencias")
        self.assertEqual(first_line("\n\n**Resumen:** hay versiones nuevas\nmás"), "Resumen: hay versiones nuevas")


if __name__ == "__main__":
    unittest.main()
