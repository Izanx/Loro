"""Tests for E6: configurable transactional sandbox turns."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api import worktrees
from loro_api.config import ConfigManager


class SandboxTurnsTests(unittest.TestCase):
    def test_sandbox_turns_config_toggles_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            self.assertFalse(mgr.config.sandbox_turns)
            mgr.update({"sandbox_turns": True})
            self.assertTrue(mgr.config.sandbox_turns)
            reloaded = ConfigManager(Path(tmp))
            self.assertTrue(reloaded.config.sandbox_turns)
            mgr.update({"sandbox_turns": False})
            self.assertFalse(ConfigManager(Path(tmp)).config.sandbox_turns)

    def test_worktree_sandbox_collect_and_apply_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "t@vox.local"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Vox"], cwd=repo, check=True)
            (repo / "a.txt").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

            tree = worktrees.create(repo, root / "wt", "turn-demo")
            (tree.workdir / "a.txt").write_text("v2\n", encoding="utf-8")
            patch = worktrees.collect(tree)
            files = worktrees.changed_files(patch)
            worktrees.remove(tree)

            self.assertEqual(files, ["a.txt"])
            # Real repo is untouched until apply
            self.assertEqual((repo / "a.txt").read_text(encoding="utf-8"), "v1\n")
            ok, _ = worktrees.apply(repo, patch)
            self.assertTrue(ok)
            self.assertEqual((repo / "a.txt").read_text(encoding="utf-8"), "v2\n")


if __name__ == "__main__":
    unittest.main()
