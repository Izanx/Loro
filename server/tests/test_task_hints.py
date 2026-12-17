import unittest

from loro_api.task_hints import task_suggestion_reason

EDIT_DONE = {"type": "status", "state": "tool", "tool_name": "edit_file", "step_state": "DONE"}
EDIT_RUNNING = {**EDIT_DONE, "step_state": "RUNNING"}
READ_DONE = {"type": "status", "state": "tool", "tool_name": "view_file", "step_state": "DONE"}


class TaskSuggestionTest(unittest.TestCase):
    def test_confirmed_edit_suggests_even_on_first_turn(self) -> None:
        self.assertEqual(task_suggestion_reason(1, [EDIT_DONE], has_task=False), "edits")

    def test_unconfirmed_edit_or_read_does_not_count(self) -> None:
        self.assertIsNone(task_suggestion_reason(1, [EDIT_RUNNING, READ_DONE], has_task=False))

    def test_three_turns_suggest(self) -> None:
        self.assertIsNone(task_suggestion_reason(2, [], has_task=False))
        self.assertEqual(task_suggestion_reason(3, [], has_task=False), "turns")

    def test_never_when_task_exists(self) -> None:
        self.assertIsNone(task_suggestion_reason(9, [EDIT_DONE], has_task=True))


if __name__ == "__main__":
    unittest.main()
