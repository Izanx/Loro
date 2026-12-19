"""Tests for B3: scope validation before applying parallel worktree patches."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api import worktrees


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


class WorktreeScopeGuardTests(unittest.TestCase):
    def test_files_outside_scope_detects_violations(self) -> None:
        self.assertEqual(worktrees.files_outside_scope(["web/a.js", "server/b.py"], ["web"]), ["server/b.py"])
        self.assertEqual(worktrees.files_outside_scope(["web/a.js"], ["web/"]), [])
        self.assertEqual(worktrees.files_outside_scope(["server/b.py"], []), [])

    def test_out_of_scope_patch_is_not_applied_and_is_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            _git(root, "init")
            _git(root, "config", "user.email", "test@example.com")
            _git(root, "config", "user.name", "Test")
            (root / "web").mkdir()
            (root / "server").mkdir()
            (root / "web" / "ok.txt").write_text("base\n", encoding="utf-8")
            (root / "server" / "secret.txt").write_text("untouched\n", encoding="utf-8")
            _git(root, "add", "-A")
            _git(root, "commit", "-m", "init")

            trees = Path(tmp) / "trees"
            patches = Path(tmp) / "patches"
            tree = worktrees.create(str(root), trees, "d1")
            try:
                (tree.root / "web" / "ok.txt").write_text("changed\n", encoding="utf-8")
                (tree.root / "server" / "secret.txt").write_text("hijacked\n", encoding="utf-8")
                patch = worktrees.collect(tree)
                files = worktrees.changed_files(patch)
                outside = worktrees.files_outside_scope(files, ["web"])
                self.assertEqual(outside, ["server/secret.txt"])

                # Simulate finish_sync guard: do not apply when outside is non-empty, keep patch
                applied = False
                if not outside:
                    applied, _ = worktrees.apply(tree.project_root, patch)
                else:
                    patches.mkdir(parents=True, exist_ok=True)
                    (patches / "d1.patch").write_bytes(patch)

                self.assertFalse(applied)
                self.assertEqual((root / "server" / "secret.txt").read_text(encoding="utf-8"), "untouched\n")
                self.assertEqual((root / "web" / "ok.txt").read_text(encoding="utf-8"), "base\n")
                self.assertTrue((patches / "d1.patch").is_file())
            finally:
                worktrees.remove(tree)


if __name__ == "__main__":
    unittest.main()
