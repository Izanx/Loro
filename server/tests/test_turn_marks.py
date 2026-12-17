import unittest

from loro_api.run_service import _TurnMarks


class TurnMarksTest(unittest.TestCase):
    def test_marks_record_first_of_each_kind_and_ignore_subagents(self) -> None:
        marks = _TurnMarks()
        marks.see({"type": "init"})
        marks.see({"type": "delta", "text": "x", "agent_role": "worker"})
        marks.see({"type": "status"})
        marks.see({"type": "delta", "text": "hola"})
        marks.see({"type": "delta", "text": "otra"})
        self.assertEqual(list(marks.marks), ["init", "first_status", "first_text"])
        self.assertIn("engine=claude", marks.summary("claude"))
