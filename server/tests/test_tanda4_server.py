"""Tanda 4 (0.8.4 reviews): BOM in JSON files, private attach copies, drive roots, PID in the journal at start."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api.config import ConfigManager
from loro_api.protected_paths import is_home_or_above
from loro_api.routes.projects import _copy_private
from loro_api.run_journal import RunJournal, TrackedRun
from loro_api.worktrees import _blob


class BomTests(unittest.TestCase):
    def test_a_settings_file_saved_with_a_bom_is_still_read(self) -> None:  # FAB84-18
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "config.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"api_token": "t" * 40}).encode())
            self.assertEqual(ConfigManager(data).config.api_token, "t" * 40)
            self.assertFalse((data / "config.json.bad").exists())


class AttachTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_the_attached_copy_is_private(self) -> None:  # FAB84-12
        with tempfile.TemporaryDirectory() as folder:
            source, dest = Path(folder) / "a.txt", Path(folder) / "b.txt"
            source.write_text("hola", encoding="utf-8")
            source.chmod(0o644)
            _copy_private(source, dest)
            self.assertEqual(dest.read_text(encoding="utf-8"), "hola")
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)


class RootTests(unittest.TestCase):
    def test_the_root_of_any_drive_and_the_home_are_not_projects(self) -> None:  # FAB84-16
        root = Path(Path.home().anchor)
        self.assertTrue(is_home_or_above(root))
        self.assertTrue(is_home_or_above(Path.home()))
        with tempfile.TemporaryDirectory() as folder, mock.patch("pathlib.Path.home", return_value=Path(folder) / "home"):
            self.assertFalse(is_home_or_above(Path(folder) / "home" / "project"))


class JournalPidTests(unittest.TestCase):
    def test_the_pid_is_recorded_when_the_process_starts(self) -> None:  # FAB84-14
        with tempfile.TemporaryDirectory() as folder:
            journal = RunJournal(Path(folder) / "runs.sqlite3")
            journal.initialize()
            run = journal.start(engine="codex", conversation_id=None, workdir=folder, prompt="x")
            runtime: dict = {}
            TrackedRun(journal, runtime, run)
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                runtime["journal_note_process"](proc)  # what AdapterContext.set_active_process does at spawn
                with journal._connection() as conn:
                    row = conn.execute("SELECT pid FROM runs WHERE id = ?", (run,)).fetchone()
                self.assertEqual(row[0], proc.pid)
            finally:
                proc.kill()
                proc.wait()


class DamagedJournalTests(unittest.TestCase):
    def test_a_damaged_journal_is_kept_aside_and_the_server_can_start(self) -> None:  # PUB84-12
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "runs.sqlite3"
            path.write_bytes(b"not a database" * 50)
            journal = RunJournal(path)
            journal.initialize()
            self.assertTrue((Path(folder) / "runs.sqlite3.unreadable").is_file())
            self.assertEqual(journal.recover(), [])


class SecretCompareTests(unittest.TestCase):
    def test_non_ascii_secrets_are_a_mismatch_not_an_error(self) -> None:  # PUB84-12
        from loro_api.secret_compare import same_secret

        self.assertTrue(same_secret("abc", "abc"))
        self.assertFalse(same_secret("abc", "abé"))
        self.assertFalse(same_secret("é", "e"))
        self.assertTrue(same_secret("é", "é"))
        self.assertFalse(same_secret("abc", ""))


class BlobTests(unittest.TestCase):
    def test_a_missing_blob_is_none(self) -> None:  # FAB84-17: the path now travels with the blob
        self.assertIsNone(_blob(Path("."), "0000000", "a.txt"))


class TrayNoticeTests(unittest.TestCase):
    def test_rescued_work_is_announced_once(self) -> None:  # the tray notice for interrupted-tasks
        try:
            from loro_api.tray import TrayController as TrayApp
        except Exception as error:  # pystray needs a display on some systems
            self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "interrupted-tasks").mkdir()
            (data / "interrupted-tasks" / "a.patch").write_text("x", encoding="utf-8")
            notes: list[str] = []
            fake = mock.Mock()
            fake.cfg_mgr.data_dir = data
            fake.icon.notify = lambda text, title: notes.append(text)
            TrayApp._notify_rescued_work(fake)
            TrayApp._notify_rescued_work(fake)
            self.assertEqual(len(notes), 1)


if __name__ == "__main__":
    unittest.main()
