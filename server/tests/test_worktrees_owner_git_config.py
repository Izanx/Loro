"""Review FSG-04: the owner's own Git diff settings must not hide an executor's work."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from loro_api import worktrees


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class OwnerGitConfigTests(unittest.TestCase):
    def test_noprefix_does_not_lose_the_work_of_a_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            config = base / "gitconfig"
            config.write_text("[diff]\n\tnoprefix = true\n\tmnemonicPrefix = true\n", encoding="utf-8")
            repo = base / "repo"
            repo.mkdir()
            with patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config)}):
                _git(base, "init", "-q", "-b", "main", str(repo))
                _git(repo, "config", "user.email", "t@example.com")
                _git(repo, "config", "user.name", "T")
                (repo / "a.txt").write_text("a\n", encoding="utf-8")
                _git(repo, "add", "-A")
                _git(repo, "commit", "-q", "-m", "init")
                tree = worktrees.create(repo, base / "trees", "w1", branch="loro/encargo-w1")
                self.addCleanup(worktrees.remove, tree)
                (tree.root / "src").mkdir()
                (tree.root / "src" / "b.py").write_text("print(1)\n", encoding="utf-8")
                (tree.root / "new.txt").write_text("new\n", encoding="utf-8")
                patch_bytes = worktrees.collect(tree)
                self.assertEqual(sorted(worktrees.changed_files(patch_bytes)), ["new.txt", "src/b.py"])
                result = worktrees.merge(tree, [])
                self.assertTrue(result.applied, result.message)
                self.assertTrue((repo / "src" / "b.py").exists())
                self.assertTrue((repo / "new.txt").exists())


if __name__ == "__main__":
    unittest.main()
