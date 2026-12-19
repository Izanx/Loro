"""Sprint 7 security review: files whose names Git quotes (accents, quotes) still go through the scope check."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from posix_only import posix_only

from loro_api import worktrees


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class QuotedPathTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        self.repo.mkdir()
        (self.repo / "uno.txt").write_text("uno\n", encoding="utf-8")
        (self.repo / "canción.txt").write_text("canción\n", encoding="utf-8")
        _git(base, "init", "-q", "-b", "main", str(self.repo))
        _git(self.repo, "config", "user.email", "test@example.com")
        _git(self.repo, "config", "user.name", "Test")
        _git(self.repo, "config", "core.quotepath", "true")  # Git's default, made explicit
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "init")
        self.trees = base / "trees"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def copy(self) -> worktrees.Worktree:
        tree = worktrees.create(self.repo, self.trees, "w1", branch="loro/encargo-w1")
        self.addCleanup(worktrees.remove, tree)
        return tree

    def test_accented_file_is_listed(self) -> None:
        tree = self.copy()
        (tree.root / "uno.txt").write_text("uno del ejecutor\n", encoding="utf-8")
        (tree.root / "canción.txt").write_text("canción del ejecutor\n", encoding="utf-8")
        patch = worktrees.collect(tree)
        self.assertIn(b'"a/canci\\303\\263n.txt"', patch)  # Git really quotes it
        self.assertEqual(sorted(worktrees.changed_files(patch)), ["canción.txt", "uno.txt"])
        rest, held = worktrees.split_patch(patch, ["canción.txt"])
        self.assertEqual(worktrees.changed_files(held), ["canción.txt"])
        self.assertEqual(worktrees.changed_files(rest), ["uno.txt"])

    def test_accented_file_outside_scope_with_owner_changes_is_kept(self) -> None:
        tree = self.copy()
        (tree.root / "uno.txt").write_text("uno del ejecutor\n", encoding="utf-8")
        (tree.root / "canción.txt").write_text("canción del ejecutor\n", encoding="utf-8")
        (self.repo / "canción.txt").write_text("canción del dueño\n", encoding="utf-8")  # uncommitted work of the owner
        result = worktrees.merge(tree, ["uno.txt"])
        self.assertTrue(result.applied, result.message)
        self.assertIn("canción.txt", result.files)
        self.assertEqual(result.outside_kept, ["canción.txt"])
        self.assertEqual(worktrees.changed_files(result.kept_patch), ["canción.txt"])
        self.assertEqual((self.repo / "uno.txt").read_text(encoding="utf-8"), "uno del ejecutor\n")
        self.assertEqual((self.repo / "canción.txt").read_text(encoding="utf-8"), "canción del dueño\n")

    @posix_only("file names with quotes or tabs")
    def test_quotes_and_b_slash_inside_names(self) -> None:
        tree = self.copy()
        (tree.root / "x b").mkdir()
        (tree.root / "x b" / "y.txt").write_text("y\n", encoding="utf-8")
        (tree.root / 'comillas "a".txt').write_text("z\n", encoding="utf-8")
        (tree.root / "tab\there.txt").write_text("t\n", encoding="utf-8")
        patch = worktrees.collect(tree)
        self.assertEqual(sorted(worktrees.changed_files(patch)),
                         sorted(['comillas "a".txt', "tab\there.txt", "x b/y.txt"]))
        rest, held = worktrees.split_patch(patch, ["x b/y.txt"])
        self.assertEqual(worktrees.changed_files(held), ["x b/y.txt"])
        self.assertEqual(sorted(worktrees.changed_files(rest)), sorted(['comillas "a".txt', "tab\there.txt"]))

    def test_header_parser(self) -> None:
        parse = worktrees._header_path
        self.assertEqual(parse(b'diff --git "a/canci\\303\\263n.txt" "b/canci\\303\\263n.txt"\n'), "canción.txt")
        self.assertEqual(parse(b"diff --git a/x b/y b/x b/y\n"), "x b/y")
        self.assertEqual(parse(b"diff --git a/uno.txt b/uno.txt\n"), "uno.txt")
        self.assertIsNone(parse(b"+diff --git a/uno.txt b/uno.txt\n"))
        self.assertIsNone(parse(b"index 123..456 100644\n"))


if __name__ == "__main__":
    unittest.main()
