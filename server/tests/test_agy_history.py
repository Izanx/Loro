"""Reopening Antigravity conversations from its transcript files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api.engines import read_conversation_messages


class AgyHistoryTests(unittest.TestCase):
    def read(self, lines: list, limit: int = 60) -> list:
        with tempfile.TemporaryDirectory() as home:
            logs = Path(home) / ".gemini/antigravity-cli/brain/conv1/.system_generated/logs"
            logs.mkdir(parents=True)
            text = "\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines)
            (logs / "transcript.jsonl").write_text(text, encoding="utf-8")
            with mock.patch.object(Path, "home", return_value=Path(home)):
                return read_conversation_messages("conv1", {}, limit)

    def test_turn_with_tools_checklist_and_answer(self) -> None:
        messages = self.read([
            {"type": "USER_INPUT", "content": "arregla el test", "created_at": "1"},
            {"type": "PLANNER_RESPONSE", "thinking": "veamos", "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": "\"pytest\""}},
                {"name": "update_steps", "args": {"steps": json.dumps([{"title": "Probar", "status": "done"}])}},
                {"name": "system_message", "args": {}},
            ]},
            {"type": "PLANNER_RESPONSE", "content": "Hecho.", "input_tokens": 10, "output_tokens": 5, "created_at": "2"},
        ])
        user, answer = messages
        self.assertEqual((user["text"], answer["text"], answer["tokens"]), ("arregla el test", "Hecho.", 15))
        self.assertEqual([s.get("tool_name", s["kind"]) for s in answer["steps"]], ["thought", "run_command", "update_steps"])
        self.assertEqual(answer["steps"][1]["detail"], "pytest")
        self.assertEqual(answer["checklist"], [{"title": "Probar", "status": "done"}])

    def test_odd_lines_do_not_cut_the_history(self) -> None:
        messages = self.read([
            {"type": "USER_INPUT", "content": "uno"},
            "no es json",
            [1, 2],
            "42",
            {"type": "PLANNER_RESPONSE", "content": ["raro"]},
            {"type": "PLANNER_RESPONSE", "tool_calls": ["texto suelto", None]},
            {"type": "PLANNER_RESPONSE", "content": "respuesta"},
            {"type": "USER_INPUT", "content": "dos"},
        ])
        self.assertEqual([m["text"] for m in messages], ["uno", "respuesta", "dos"])

    def test_limit_keeps_the_newest_and_unknown_conversation_is_empty(self) -> None:
        lines = [{"type": "USER_INPUT", "content": str(i)} for i in range(5)]
        self.assertEqual([m["text"] for m in self.read(lines, limit=2)], ["3", "4"])
        self.assertEqual(read_conversation_messages("no-existe-ninguna", {}), [])


if __name__ == "__main__":
    unittest.main()
