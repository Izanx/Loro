"""Remote sync, stash, single blocks and working copies (COD-09, COD-10)."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import git_extras
from loro_api.config import ConfigManager
from loro_api.server import create_app


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


class GitExtrasTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.root = self.base / "proyecto"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "user.email", "t@t")
        self.file = self.root / "a.txt"
        self.lines = [f"linea {n}" for n in range(40)]
        self.write(self.lines)
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "uno")

    def write(self, lines: list[str]) -> None:
        self.file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def two_blocks(self) -> list[str]:
        changed = list(self.lines)
        changed[1], changed[35] = "primera", "segunda"
        self.write(changed)
        diff = git(self.root, "diff", "--", "a.txt").encode()
        return [hunk.decode() for hunk in git_extras.split_hunks(diff)[1]]

    def test_one_block_is_staged_unstaged_or_discarded(self) -> None:
        first, second = self.two_blocks()
        git_extras.apply_hunk(self.root, "a.txt", first, "stage")
        self.assertIn("+primera", git(self.root, "diff", "--cached"))
        self.assertNotIn("+segunda", git(self.root, "diff", "--cached"))
        staged = git_extras.split_hunks(git(self.root, "diff", "--cached").encode())[1][0].decode()
        git_extras.apply_hunk(self.root, "a.txt", staged, "unstage")
        self.assertEqual(git(self.root, "diff", "--cached"), "")
        git_extras.apply_hunk(self.root, "a.txt", second.replace("\n", "\r\n"), "discard")
        self.assertIn("primera", self.file.read_text(encoding="utf-8"))
        self.assertNotIn("segunda", self.file.read_text(encoding="utf-8"))

    def test_a_block_that_changed_is_not_touched(self) -> None:
        first, _ = self.two_blocks()
        self.write([line.replace("primera", "otra") for line in self.file.read_text(encoding="utf-8").splitlines()])
        with self.assertRaises(git_extras.StaleDiff):
            git_extras.apply_hunk(self.root, "a.txt", first, "discard")
        self.assertIn("otra", self.file.read_text(encoding="utf-8"))

    def test_ahead_behind_pull_and_stash(self) -> None:
        self.assertIsNone(git_extras.overview(self.root, [])["ahead"])
        git(self.base, "clone", "-q", "--bare", str(self.root), "remoto.git")
        git(self.base, "clone", "-q", "remoto.git", "otro")
        git(self.root, "remote", "add", "origin", str(self.base / "remoto.git"))
        git(self.root, "fetch", "-q")
        git(self.root, "branch", "-q", "--set-upstream-to", "origin/main")
        other = self.base / "otro"
        (other / "b.txt").write_text("b\n", encoding="utf-8")
        git(other, "add", ".")
        git(other, "commit", "-qm", "dos")
        git(other, "push", "-q")
        git_extras.fetch(self.root)
        state = git_extras.overview(self.root, [])
        self.assertEqual((state["ahead"], state["behind"]), (0, 1))
        git_extras.pull(self.root)
        self.assertTrue((self.root / "b.txt").exists())

        (self.root / "nuevo.txt").write_text("n\n", encoding="utf-8")
        git_extras.stash(self.root, "push")
        self.assertFalse((self.root / "nuevo.txt").exists())
        saved = git_extras.overview(self.root, [])["stashes"][0]
        with self.assertRaises(git_extras.StaleDiff):
            git_extras.stash(self.root, "drop", saved["ref"], "0" * 40)
        git_extras.stash(self.root, "pop", saved["ref"], saved["id"])
        self.assertTrue((self.root / "nuevo.txt").exists())

    def test_working_copies_are_added_listed_and_only_removed_when_clean(self) -> None:
        path = Path(git_extras.add_worktree(self.root, "tarea/uno"))
        self.assertEqual(path, self.base / "proyecto-tarea-uno")
        rows = git_extras.worktree_list(self.root, [])
        self.assertEqual([(r["branch"], r["main"]) for r in rows], [("main", True), ("tarea/uno", False)])
        (path / "a.txt").write_text("sin guardar\n", encoding="utf-8")
        with self.assertRaises(git_extras.GitError):
            git_extras.remove_worktree(self.root, str(path), [])
        git(path, "checkout", "-q", "--", "a.txt")
        for refused, managed in ((self.root, []), (path, [self.base])):
            with self.assertRaises(git_extras.GitError):
                git_extras.remove_worktree(self.root, str(refused), managed)
        git_extras.remove_worktree(self.root, str(path), [])
        self.assertFalse(path.exists())
        with self.assertRaises(git_extras.GitError):
            git_extras.add_worktree(self.root, "-x")

    def test_a_remote_that_wants_a_login_says_how_to_save_it(self) -> None:
        raw = "fatal: could not read Username for 'https://git.example.dev': Device not configured"
        self.assertIn("git push", git_extras.readable(raw))
        self.assertNotIn("Device not configured", git_extras.readable(raw))
        self.assertEqual(git_extras.readable("error: nothing to do"), "error: nothing to do")

    def test_the_endpoints_only_reach_opened_projects(self) -> None:
        with tempfile.TemporaryDirectory() as data:
            # On Windows the temp folder sits inside the personal one, which counts as opened: use another one as home.
            home = Path(data) / "home"
            home.mkdir()
            with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
                self.assert_only_opened_projects(Path(data))

    def assert_only_opened_projects(self, data: Path) -> None:
        cfg = ConfigManager(data)
        app = create_app(cfg_mgr=cfg)
        for url, body in (("/git/remote", {"action": "pull"}), ("/git/stash", {"action": "push"}),
                          ("/git/worktree", {"action": "add", "branch": "x"})):
            status = request(app, "POST", url, token=cfg.config.api_token, body={**body, "workdir": str(self.root)})[0]
            self.assertEqual(status, 403, url)


if __name__ == "__main__":
    unittest.main()


class PushNewBranchTests(unittest.TestCase):
    """ORCA-GIT-05: a branch never pushed gets its upstream; a plain push would fail."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.remote = base / "remoto.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True)
        self.root = base / "proyecto"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "a.txt").write_text("a\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "uno")

    def test_new_branch_is_pushed_with_its_upstream(self) -> None:
        self.assertEqual(git_extras.push_args(self.root), ["push"])  # no remote: Git's own error stays
        git(self.root, "remote", "add", "origin", str(self.remote))
        git(self.root, "switch", "-q", "-c", "loro/abc123")
        args = git_extras.push_args(self.root)
        self.assertEqual(args, ["push", "--set-upstream", "origin", "HEAD"])
        git(self.root, *args)
        self.assertIn("loro/abc123", git(self.remote, "branch"))
        self.assertEqual(git_extras.push_args(self.root), ["push"])
