import tempfile
import unittest
from pathlib import Path

from loro_api.prompt_queue import QueueChange, QueueStore


class QueueChangeTest(unittest.TestCase):
    def test_edit_and_pause_one_waiting_message(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = QueueStore(Path(folder) / "queue.sqlite3")
            store.initialize()
            store.add({"id": "a", "prompt": "uno", "engine": "x", "workdir": "", "conversation_id": None, "attachments": []})
            store.add({"id": "b", "prompt": "dos", "engine": "x", "workdir": "", "conversation_id": None, "attachments": []})
            change = QueueChange(prompt="uno editado", paused=True)
            self.assertTrue(store.change("a", change.model_dump(exclude_none=True)))
            first, second = store.items()
            self.assertEqual((first["prompt"], first["paused"]), ("uno editado", True))
            self.assertNotIn("paused", second)
            self.assertFalse(store.change("zzz", {"paused": True}))

    def test_the_attachments_of_a_waiting_message_can_be_replaced_or_emptied(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = QueueStore(Path(folder) / "queue.sqlite3")
            store.initialize()
            store.add({"id": "a", "prompt": "uno", "engine": "x", "workdir": "", "conversation_id": None,
                       "attachments": [{"id": "1.png", "filename": "a.png", "is_image": True}]})
            new = QueueChange(attachments=[{"id": "2.png", "filename": "b.png", "is_image": True}])
            self.assertTrue(store.change("a", new.model_dump(exclude_none=True)))
            self.assertEqual([x["id"] for x in store.items()[0]["attachments"]], ["2.png"])
            # An empty list is a change too: the user took them all off.
            none = QueueChange(attachments=[])
            self.assertEqual(none.model_dump(exclude_none=True), {"attachments": []})
            self.assertTrue(store.change("a", none.model_dump(exclude_none=True)))
            self.assertEqual(store.items()[0]["attachments"], [])

    def test_an_empty_change_is_not_a_change(self) -> None:
        self.assertEqual(QueueChange().model_dump(exclude_none=True), {})


if __name__ == "__main__":
    unittest.main()
