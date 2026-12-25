"""What each running task tells the phone's ongoing notice: its last step, model, project and parallel executors."""

from __future__ import annotations

import unittest

from loro_api import i18n
from loro_api.run_service import RunService, last_step
from loro_api.run_slots import RunSlots, SessionView


def service(slots: RunSlots) -> RunService:
    found = object.__new__(RunService)
    found.slots = slots
    return found


class LastStepTest(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")

    def test_the_newest_step_that_is_not_a_thought_in_a_few_fields(self) -> None:
        main = {"steps": [{"kind": "tool", "tool_name": "Read", "paths": ["/p/a.py"], "started_at": "2026-12-20T10:00:00"},
                          {"kind": "thought", "text": "hmm", "started_at": "2026-12-20T10:00:05"}]}
        child = {"steps": [{"kind": "tool", "tool_name": "Bash", "command": "make " + "x" * 400,
                            "started_at": "2026-12-20T10:00:03"}]}
        step = last_step([main, child])
        assert step is not None
        self.assertEqual(step["tool_name"], "Bash")  # the child's step is newer than the parent's
        self.assertEqual(len(step["command"]), 200)
        self.assertTrue(step["label"])
        self.assertEqual(last_step([main])["paths"], ["/p/a.py"])  # type: ignore[index]
        self.assertIsNone(last_step([{"steps": []}, {}]))

    def test_what_a_terminal_tool_runs_is_a_command_even_when_the_step_only_has_a_detail(self) -> None:
        claude = {"steps": [{"kind": "tool", "tool_name": "bash", "detail": "cd /p && make test"}]}  # the name Claude steps store
        self.assertEqual(last_step([claude])["command"], "cd /p && make test")  # type: ignore[index]
        read = {"steps": [{"kind": "tool", "tool_name": "Read", "detail": "/p/a.py", "paths": ["/p/a.py"]}]}
        self.assertEqual(last_step([read])["command"], "")  # type: ignore[index]


class RunSummaryTest(unittest.TestCase):
    def test_a_chat_turn_and_an_orchestration_with_executors(self) -> None:
        slots = RunSlots()
        slot = slots.reserve("/p", "claude", "c1", SessionView({"model": "opus"}, dict, lambda _state: None))
        assert slot is not None
        slot.runtime.update(running=True, steps=[{"kind": "tool", "tool_name": "Read", "paths": ["/p/MEMORY.md"]}])
        summary = service(slots).run_summary(slot)
        self.assertEqual((summary["model"], summary["project"], summary["running"]), ("opus", slot.origin, True))
        self.assertEqual(summary["step"]["paths"], ["/p/MEMORY.md"])
        self.assertEqual((summary["working"], summary["working_engines"]), (0, []))
        self.assertTrue(summary["started_at"])
        slot.children.extend([{"running": True, "engine": "codex"}, {"running": True, "engine": "claude"},
                              {"running": False, "engine": "agy"}])
        summary = service(slots).run_summary(slot)
        self.assertEqual((summary["working"], summary["working_engines"]), (2, ["claude", "codex"]))


if __name__ == "__main__":
    unittest.main()
