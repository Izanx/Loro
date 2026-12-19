"""Review SEC-05, SGF-04, SGF-07: a store whose file cannot be read is never saved over (it was read as empty)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from loro_api import project_secrets
from loro_api.conversation_notes import ConversationNotes
from loro_api.devices import DeviceStore
from loro_api.json_store import StoreUnreadable, read_store

BROKEN = '{"devices": [{"device_id": "d1", "name": "Mi móvil"'  # a truncated write


class ReadStoreTests(unittest.TestCase):
    def test_missing_is_a_new_store_and_broken_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.json"
            self.assertIsNone(read_store(path))
            path.write_text(BROKEN, encoding="utf-8")
            with self.assertRaises(StoreUnreadable):
                read_store(path)
            self.assertEqual((Path(tmp) / "a.json.unreadable").read_text(encoding="utf-8"), BROKEN)  # a copy to recover from


class DevicesTests(unittest.TestCase):
    def test_a_broken_devices_file_is_not_wiped_by_the_next_save(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "devices.json"
            path.write_text(BROKEN, encoding="utf-8")
            store = DeviceStore(path)
            self.assertIsNone(store.authenticate_token("x" * 40))  # nobody gets in
            with self.assertRaises(StoreUnreadable):
                store.create_session("master", "master")
            self.assertEqual(path.read_text(encoding="utf-8"), BROKEN)

    def test_a_healthy_file_still_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DeviceStore(Path(tmp) / "devices.json")
            self.assertTrue(store.create_session("master", "master"))


class SecretsTests(unittest.TestCase):
    def test_a_broken_secrets_file_is_not_replaced_by_one_secret(self) -> None:
        self.addCleanup(setattr, project_secrets, "_path", project_secrets._path)  # a module-level path
        with tempfile.TemporaryDirectory() as tmp:
            project_secrets.configure(Path(tmp))
            path = Path(tmp) / "project_secrets.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                project_secrets.set_secret(tmp, "API_KEY", "abc123456")
            self.assertEqual(path.read_text(encoding="utf-8"), "{not json")
            self.assertEqual(project_secrets.names(), {})  # reading stays lenient


class NotesTests(unittest.TestCase):
    def test_a_broken_notes_file_is_not_wiped_by_a_new_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "conversation_notes.json"
            notes = ConversationNotes(path)
            notes.set_notes("c1", "primera", None)
            notes.set_notes("c2", "segunda", None)
            good = path.read_text(encoding="utf-8")
            path.write_text(good[:-5], encoding="utf-8")  # truncated
            with self.assertRaises(StoreUnreadable):
                notes.set_notes("c1", "cambiada", None)
            self.assertEqual(path.read_text(encoding="utf-8"), good[:-5])
            self.assertEqual(notes.get("c1")["notes"], "")  # reading does not fail the screen


if __name__ == "__main__":
    unittest.main()
