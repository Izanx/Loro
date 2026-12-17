"""UX-12: each waiting message tells why it waits."""

import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.prompt_queue import PromptQueue, QueueStore


class QueueWaitingTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.reason = ""

        async def nothing(*_args: Any) -> Any:
            return None

        self.queue = PromptQueue(
            QueueStore(self.folder / "queue.sqlite3"), default_workdir=lambda: str(self.folder),
            reserve=nothing, start=nothing, cancel=nothing, quota_remaining=nothing,
            blocker_reason=lambda _item: self.reason,
        )
        self.queue.initialize()

    def item(self, id_: str, folder: str = "", **extra: Any) -> dict[str, Any]:
        return {"id": id_, "workdir": folder or str(self.folder), "prompt": id_, **extra}

    def test_what_runs_in_its_way_is_the_reason(self) -> None:
        self.reason = "own_turn"
        self.assertEqual(self.queue.waiting_for([self.item("a")]), ["own_turn"])

    def test_the_ones_behind_in_the_same_folder_wait_for_the_first(self) -> None:
        self.assertEqual(self.queue.waiting_for([self.item("a"), self.item("b")]), ["", "behind"])

    def test_behind_the_first_one_wins_over_the_turn_in_its_way(self) -> None:
        # With a turn running, the first waits for it and the second goes after the first (UX-12 text).
        self.reason = "own_turn"
        self.assertEqual(self.queue.waiting_for([self.item("a"), self.item("b")]), ["own_turn", "behind"])

    def test_another_folder_does_not_wait_behind(self) -> None:
        other = self.folder / "otro"
        other.mkdir()
        self.assertEqual(self.queue.waiting_for([self.item("a"), self.item("b", str(other))]), ["", ""])

    def test_a_held_message_says_so_and_the_snapshot_carries_the_reason(self) -> None:
        self.queue.store.add(self.item("a", hold=True))
        items = self.queue.snapshot()["items"]
        self.assertEqual([i["waiting_for"] for i in items], ["held"])


if __name__ == "__main__":
    unittest.main()
