import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api import worktrees


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


class WorktreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        (self.repo / "web").mkdir(parents=True)
        git(base, "init", "-q", str(self.repo))
        (self.repo / "web" / "a.txt").write_text("uno\n", encoding="utf-8")
        (self.repo / "server.py").write_text("print(1)\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "inicio")
        # Uncommitted and untracked work of the user must be in the copy and never lost.
        (self.repo / "server.py").write_text("print(2)\n", encoding="utf-8")
        (self.repo / "notas.txt").write_text("sin seguimiento\n", encoding="utf-8")
        self.store = base / "trees"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_copy_starts_from_the_current_state_and_patch_has_only_new_work(self) -> None:
        tree = worktrees.create(self.repo / "web", self.store, "t1")
        self.assertEqual(tree.workdir, tree.root / "web")
        self.assertEqual((tree.root / "server.py").read_text(encoding="utf-8"), "print(2)\n")
        self.assertTrue((tree.root / "notas.txt").exists())
        (tree.workdir / "b.txt").write_text("nuevo\n", encoding="utf-8")
        patch = worktrees.collect(tree)
        self.assertEqual(worktrees.changed_files(patch), ["web/b.txt"])
        ok, _ = worktrees.apply(tree.project_root, patch)
        self.assertTrue(ok)
        self.assertEqual((self.repo / "web" / "b.txt").read_text(encoding="utf-8"), "nuevo\n")
        self.assertEqual((self.repo / "server.py").read_text(encoding="utf-8"), "print(2)\n")  # user's work intact
        worktrees.remove(tree)
        self.assertFalse(tree.root.exists())

    def test_two_parallel_copies_and_a_conflict_that_touches_nothing(self) -> None:
        a = worktrees.create(self.repo, self.store, "a")
        b = worktrees.create(self.repo, self.store, "b")
        (a.root / "web" / "a.txt").write_text("de A\n", encoding="utf-8")
        (b.root / "web" / "a.txt").write_text("de B\n", encoding="utf-8")
        self.assertTrue(worktrees.apply(a.project_root, worktrees.collect(a))[0])
        ok, reason = worktrees.apply(b.project_root, worktrees.collect(b))
        self.assertFalse(ok)
        self.assertTrue(reason)
        self.assertEqual((self.repo / "web" / "a.txt").read_text(encoding="utf-8"), "de A\n")
        self.assertEqual((self.repo / "server.py").read_text(encoding="utf-8"), "print(2)\n")
        worktrees.remove(a)
        worktrees.remove(b)

    def test_a_project_on_a_subfolder_of_the_repository_keeps_its_scope(self) -> None:
        # FAB84-04: the scope is relative to the project (`src`), the patch to the repository (`web/src/k.txt`).
        (self.repo / "web" / "src").mkdir()
        tree = worktrees.create(self.repo / "web", self.store, "sub")
        self.assertEqual(worktrees.rooted(tree, ["src", "."]), ["web/src", "web"])
        (tree.workdir / "src").mkdir(exist_ok=True)
        (tree.workdir / "src" / "k.txt").write_text("dentro\n", encoding="utf-8")
        result = worktrees.merge(tree, ["src"])
        self.assertTrue(result.applied, result)
        self.assertEqual((self.repo / "web" / "src" / "k.txt").read_text(encoding="utf-8"), "dentro\n")
        self.assertEqual(worktrees.files_outside_scope(["web/src/k.txt", "server.py"], worktrees.rooted(tree, ["src"])),
                         ["server.py"])
        worktrees.remove(tree)

    def test_not_a_repository(self) -> None:
        with tempfile.TemporaryDirectory() as plain:
            self.assertIsNone(worktrees.repo_root(plain))
            with self.assertRaises(worktrees.WorktreeError):
                worktrees.create(plain, self.store, "x")

    def test_scopes(self) -> None:
        self.assertFalse(worktrees.scopes_overlap(["web"], ["server"]))
        self.assertTrue(worktrees.scopes_overlap(["web"], ["web/static"]))
        self.assertTrue(worktrees.scopes_overlap([], ["server"]))
        self.assertTrue(worktrees.scopes_overlap(["."], ["server"]))


if __name__ == "__main__":
    unittest.main()
