import tempfile
import unittest
from pathlib import Path

from loro_api import spoken
from loro_api.activity import ActivityStore, TurnActivity


class TurnTimingTest(unittest.TestCase):
    def test_timing_is_saved_even_without_steps_and_fills_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ActivityStore(Path(tmp) / "a.sqlite3")
            store.save("codex", "c1", "hola", TurnActivity())
            messages = [{"role": "assistant", "text": "hola", "steps": [{"kind": "thought", "text": "x"}]}]
            store.enrich("codex", "c1", messages)
            self.assertGreater(messages[0]["duration_seconds"], 0)
            self.assertTrue(messages[0]["started_at"])
            self.assertEqual(messages[0]["steps"], [{"kind": "thought", "text": "x"}])

    def test_user_message_gets_the_turn_start_time(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ActivityStore(Path(tmp) / "a.sqlite3")
            store.save("codex", "c1", "hola", TurnActivity())
            messages = [{"role": "user", "text": "q"}, {"role": "assistant", "text": "hola"}]
            store.enrich("codex", "c1", messages)
            self.assertTrue(messages[0]["created_at"])
            self.assertTrue(messages[1]["created_at"])

    def test_every_step_has_start_and_end(self) -> None:
        activity = TurnActivity()
        activity.record({"type": "status", "tool_name": "Bash", "step_index": 1})
        step = activity.steps["1"]
        self.assertTrue(step["started_at"] and step["ended_at"])

    def test_engine_times_are_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ActivityStore(Path(tmp) / "a.sqlite3")
            store.save("claude", "c1", "ok", TurnActivity())
            messages = [{"role": "assistant", "text": "ok", "started_at": "2026-01-01T00:00:00+00:00"}]
            store.enrich("claude", "c1", messages)
            self.assertEqual(messages[0]["started_at"], "2026-01-01T00:00:00+00:00")

    def test_spoken_duration_only_for_turns_over_a_minute(self) -> None:
        self.assertEqual(spoken.took(45), "")
        self.assertTrue(spoken.took(65))
        self.assertIn("3", spoken.took(200))


if __name__ == "__main__":
    unittest.main()
