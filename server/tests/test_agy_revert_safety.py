"""Review SVR-01: reverting what agy did never deletes a file that already existed."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import agy_session_changes as changes


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class RevertTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        _git(self.root, "init", "-q", "-b", "main", str(self.project))
        _git(self.project, "config", "user.email", "t@example.com")
        _git(self.project, "config", "user.name", "T")
        (self.project / "config.py").write_text("DEBUG = False\n", encoding="utf-8")
        _git(self.project, "add", "-A")
        _git(self.project, "commit", "-q", "-m", "init")
        self.transcript = self.root / "transcript.jsonl"

    def run_revert(self, calls: list[dict], target: Path, **patches: object) -> tuple[bool, str]:
        self.transcript.write_text("\n".join(json.dumps({"tool_calls": [c]}) for c in calls), encoding="utf-8")
        with mock.patch.object(changes, "_find_transcript_path", return_value=self.transcript):
            return changes.revert_session_file_changes("c1", str(target), str(self.project))

    def write_call(self, path: Path, content: str) -> dict:
        return {"name": "write_file", "args": {"Path": str(path), "Content": content}}

    def test_a_rewritten_file_goes_back_to_what_is_committed_and_is_not_deleted(self) -> None:
        target = self.project / "config.py"
        target.write_text("DEBUG = True\n", encoding="utf-8")  # what agy wrote over it
        ok, message = self.run_revert([self.write_call(target, "DEBUG = True\n")], target)
        self.assertTrue(ok, message)
        self.assertEqual(target.read_text(encoding="utf-8"), "DEBUG = False\n")

    def test_the_diff_of_a_rewritten_file_is_a_modification_not_a_new_file(self) -> None:
        target = self.project / "config.py"
        target.write_text("DEBUG = True\n", encoding="utf-8")
        self.transcript.write_text(json.dumps({"tool_calls": [self.write_call(target, "DEBUG = True\n")]}), encoding="utf-8")
        with mock.patch.object(changes, "_find_transcript_path", return_value=self.transcript):
            result = changes.get_session_changes("c1", str(self.project))
        self.assertEqual(result["files"][0]["status"], "M")

    def test_a_new_file_goes_to_the_trash_never_a_hard_delete(self) -> None:
        target = self.project / "new.py"
        target.write_text("x = 1\n", encoding="utf-8")
        with mock.patch.object(changes, "move_to_trash", return_value=False):
            ok, _ = self.run_revert([self.write_call(target, "x = 1\n")], target)
        self.assertFalse(ok)
        self.assertTrue(target.exists())  # no Trash available: it stays
        with mock.patch.object(changes, "move_to_trash", return_value=True) as trash:
            ok, _ = self.run_revert([self.write_call(target, "x = 1\n")], target)
        self.assertTrue(ok)
        trash.assert_called_once()

    def test_a_path_outside_the_project_is_not_touched(self) -> None:
        outside = self.root / "outside.txt"
        outside.write_text("mine\n", encoding="utf-8")
        ok, _ = self.run_revert([self.write_call(outside, "x\n")], outside)
        self.assertFalse(ok)
        self.assertTrue(outside.exists())

    def test_an_edit_keeps_windows_line_endings_and_skips_an_ambiguous_replacement(self) -> None:
        target = self.project / "win.txt"
        target.write_bytes(b"a = 2\r\nb = 1\r\n")
        edit = {"name": "edit_file", "args": {"Path": str(target), "Target": "a = 1", "Replacement": "a = 2"}}
        ok, message = self.run_revert([edit], target)
        self.assertTrue(ok, message)
        self.assertEqual(target.read_bytes(), b"a = 1\r\nb = 1\r\n")
        target.write_bytes(b"a = 2\na = 2\n")  # the replacement is in two places: which one was edited?
        ok, _ = self.run_revert([edit], target)
        self.assertFalse(ok)
        self.assertEqual(target.read_bytes(), b"a = 2\na = 2\n")


if __name__ == "__main__":
    unittest.main()
