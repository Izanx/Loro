"""The marks next to conversations and engines: working, waiting for you, changes, failed, finished."""

import unittest

from loro_api.activity_board import ActivityBoard


def states(board: ActivityBoard, *working: tuple[str | None, str, bool]) -> dict[str | None, str]:
    return {item["conversation_id"]: item["state"] for item in board.items(working)}


class ActivityBoardTests(unittest.TestCase):
    def test_how_a_turn_ends_is_kept_until_the_conversation_is_seen(self) -> None:
        board = ActivityBoard()
        board.finished("a", "claude", "done")
        board.finished("b", "agy", "error")
        board.finished("c", "agy", "done", changes=True)
        board.finished("d", "agy", "cancelled")
        self.assertEqual(states(board), {"a": "done", "b": "failed", "c": "changes"})
        for cid in "abc":
            board.seen(cid)
        self.assertEqual(states(board), {"c": "changes"})  # still waiting to be applied
        board.resolved("c")
        self.assertEqual(states(board), {})

    def test_what_is_working_now_wins_over_what_was_left(self) -> None:
        board = ActivityBoard()
        board.finished("a", "claude", "error")
        self.assertEqual(states(board, ("a", "claude", False)), {"a": "running"})
        self.assertEqual(states(board, ("a", "claude", True), ("a", "claude", False)), {"a": "waiting"})
        items = board.items([(None, "codex", False)])  # a new conversation still marks its engine
        self.assertIn({"conversation_id": None, "engine": "codex", "state": "running"}, items)


if __name__ == "__main__":
    unittest.main()
