"""Git, diff and file search only work in folders the user opened (SEG-04)."""

import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class GitScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.proj = self.home / "proj"
        self.other = self.home / "otro"
        for folder in (self.proj, self.other):
            folder.mkdir()
            subprocess.run(["git", "init", "-q", str(folder)], check=True)
            (folder / "a.txt").write_text("hola\n", encoding="utf-8")
        (self.home / "Library" / "Keychains").mkdir(parents=True)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.update({"default_workdir": str(self.proj), "projects_dirs": [str(self.proj)]})
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def test_unregistered_repository_is_refused(self) -> None:
        for path in ("/git/workspace", "/diff", "/fs/files"):
            status, _, _ = request(self.app, "GET", f"{path}?workdir={self.other}", token=self.token)
            self.assertEqual(status, 403, path)

    def test_registered_project_still_works(self) -> None:
        status, _, _ = request(self.app, "GET", f"/git/workspace?workdir={self.proj}", token=self.token)
        self.assertEqual(status, 200)
        status, body, _ = request(self.app, "GET", f"/fs/files?workdir={self.proj}&q=a", token=self.token)
        self.assertEqual(status, 200)
        self.assertIn("a.txt", str(body))

    def test_git_writes_are_refused_outside_projects(self) -> None:
        status, _, _ = request(self.app, "POST", "/git/stage", token=self.token,
                               body={"workdir": str(self.other), "path": "a.txt", "staged": True})
        self.assertEqual(status, 403)
        self.assertFalse(
            subprocess.run(["git", "-C", str(self.other), "diff", "--cached", "--name-only"],
                           capture_output=True, text=True).stdout.strip()
        )

    def test_orchestrator_worktrees_stay_usable(self) -> None:
        worktree = self.home / "data" / "worktrees" / "ejecutor-1"
        worktree.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(worktree)], check=True)
        (worktree / "b.txt").write_text("x\n", encoding="utf-8")
        status, body, _ = request(self.app, "GET", f"/fs/files?workdir={worktree}&q=b", token=self.token)
        self.assertEqual(status, 200)
        self.assertIn("b.txt", str(body))

    def test_folder_browser_hides_credential_folders(self) -> None:
        status, body, _ = request(self.app, "GET", f"/fs/browse?path={self.home / 'Library'}", token=self.token)
        self.assertEqual(status, 200)
        self.assertNotIn("Keychains", str(body))

    def _antigravity_conversation(self, cid: str, folder: Path) -> None:
        """The real Antigravity summaries table, so the folder is read as in production."""
        db = self.home / ".gemini/antigravity-cli/conversation_summaries.db"
        db.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS conversation_summaries (conversation_id TEXT, workspace_uris TEXT)")
            conn.execute("INSERT INTO conversation_summaries VALUES (?, ?)", (cid, json.dumps([folder.as_uri()])))

    def test_an_imported_conversation_shows_the_diff_of_its_own_folder(self) -> None:
        self._antigravity_conversation("importada", self.other)
        for cid, expected in (("importada", 200), ("otra", 403)):
            status, _, _ = request(
                self.app, "GET", f"/diff?workdir={self.other}&conversation_id={cid}&source=git", token=self.token,
            )
            self.assertEqual(status, expected, cid)

    def test_an_imported_subfolder_does_not_expose_a_repository_of_the_personal_folder(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.home)], check=True)
        (self.home / "secreto.txt").write_text("personal\n", encoding="utf-8")
        sub = self.home / "suelta"
        sub.mkdir()
        self._antigravity_conversation("importada", sub)
        status, body, _ = request(
            self.app, "GET", f"/diff?workdir={sub}&conversation_id=importada", token=self.token,
        )
        self.assertEqual(status, 200)
        self.assertNotIn("secreto.txt", str(body))

    def test_a_long_untracked_file_says_it_is_cut(self) -> None:  # REV-035
        (self.proj / "new.txt").write_text("".join(f"l{i}\n" for i in range(305)), encoding="utf-8")
        (self.proj / "short.txt").write_text("a\nb\n", encoding="utf-8")
        url = f"/diff?workdir={self.proj}&source=git&git_scope=worktree&path="
        status, body, _ = request(self.app, "GET", url + "new.txt", token=self.token, headers={"x-loro-lang": "en"})
        self.assertEqual(status, 200, body)
        self.assertIn("+l299\n... [only the first 300 of 305 lines]", body["diff"])
        self.assertNotIn("l300", body["diff"])
        status, body, _ = request(self.app, "GET", url + "new.txt", token=self.token, headers={"x-loro-lang": "es"})
        self.assertIn("[solo las primeras 300 de 305 líneas]", body["diff"])
        status, body, _ = request(self.app, "GET", url + "short.txt", token=self.token)
        self.assertTrue(body["diff"].endswith("+a\n+b"), body["diff"])

    def test_diff_requires_registered_project_message(self) -> None:
        status, body, _ = request(self.app, "GET", f"/diff?workdir={self.other}", token=self.token)
        self.assertEqual(status, 403)
        self.assertIn("Abre el proyecto", str(body))

    def test_diff_with_subdir_of_registered_project_works(self) -> None:
        sub = self.proj / "src"
        sub.mkdir()
        (sub / "b.py").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.proj), "add", "."], check=True)
        status, body, _ = request(self.app, "GET", f"/diff?workdir={sub}&source=git&git_scope=combined", token=self.token)
        self.assertEqual(status, 200)

    def test_git_status_blocked_for_unregistered_project(self) -> None:
        status, body, _ = request(self.app, "GET", f"/git/workspace?workdir={self.other}", token=self.token)
        self.assertEqual(status, 403)
        self.assertIn("Abre el proyecto", str(body))

    def test_personal_folder_is_also_blocked(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.home)], check=True)
        (self.home / "readme.txt").write_text("personal\n", encoding="utf-8")
        status, _, _ = request(self.app, "GET", f"/git/workspace?workdir={self.home}", token=self.token)
        self.assertEqual(status, 403)

    def test_home_subfolder_outside_projects_dirs_is_blocked(self) -> None:
        proj2 = self.home / "proyecto-sin-registrar"
        proj2.mkdir()
        subprocess.run(["git", "init", "-q", str(proj2)], check=True)
        (proj2 / "codigo.txt").write_text("fuera\n", encoding="utf-8")
        status, _, _ = request(self.app, "GET", f"/diff?workdir={proj2}&source=git&git_scope=combined", token=self.token)
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
