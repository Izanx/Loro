"""66: a task that runs only if the project changed is skipped while the project is as at its last run."""

import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from loro_api.scheduler import ScheduleStore, project_fingerprint


def git(folder: str, *args: str) -> None:
    subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


class OnlyIfChangedTests(unittest.TestCase):
    def test_the_fingerprint_moves_with_every_kind_of_change(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            git(folder, "init", "-b", "main")
            Path(folder, "a.txt").write_text("one\n", encoding="utf-8")
            git(folder, "add", "a.txt")
            git(folder, "commit", "-m", "first")
            clean = project_fingerprint(folder)
            self.assertTrue(clean)
            self.assertEqual(project_fingerprint(folder), clean)
            Path(folder, "a.txt").write_text("two\n", encoding="utf-8")
            edited = project_fingerprint(folder)
            self.assertNotEqual(edited, clean)
            Path(folder, "b.txt").write_text("x\n", encoding="utf-8")
            self.assertNotEqual(project_fingerprint(folder), edited)
            git(folder, "add", "-A")
            git(folder, "commit", "-m", "second")
            self.assertNotEqual(project_fingerprint(folder), clean)

    def test_a_folder_without_git_has_no_fingerprint(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(project_fingerprint(folder), "")

    def test_editing_a_task_keeps_its_last_fingerprint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ScheduleStore(Path(tmp) / "schedules.json")
            now = datetime(2026, 12, 9, 12, 0)
            task = store.add({"prompt": "a", "project": "/p", "engine": "claude", "kind": "daily", "time": "04:00",
                              "only_if_changed": True}, now)
            store.update(task["id"], last_fingerprint="abc")
            edited = store.replace(task["id"], {"prompt": "b", "project": "/p", "engine": "claude", "kind": "daily",
                                                "time": "05:00", "only_if_changed": True}, now)
            self.assertEqual(edited["last_fingerprint"], "abc")


if __name__ == "__main__":
    unittest.main()
