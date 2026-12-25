"""Review FSG-03: a restart keeps the copies of pending versions and cleans the rest through Git."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import worktrees
from loro_api.orchestrator.models import OrchestratorProfile
from loro_api.orchestrator.store import OrchestrationStore


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class OrphanCopiesTests(unittest.TestCase):
    def test_pending_copy_stays_and_the_rest_leaves_no_trace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()
            _git(base, "init", "-q", "-b", "main", str(repo))
            _git(repo, "config", "user.email", "t@example.com")
            _git(repo, "config", "user.name", "T")
            (repo / "a.txt").write_text("a\n", encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "init")
            trees = base / "trees"
            keep = worktrees.create(repo, trees, "version-1", branch="loro/version-1")
            gone = worktrees.create(repo, trees, "encargo-2", branch="loro/encargo-2")
            self.assertEqual(worktrees.discard_orphans(trees, [keep.root]), 1)
            self.assertTrue(keep.root.is_dir())
            self.assertFalse(gone.root.exists())
            self.assertNotIn("encargo-2", _git(repo, "branch", "--list"))
            self.assertNotIn("encargo-2", _git(repo, "worktree", "list"))
            self.assertIn("version-1", _git(repo, "branch", "--list"))
            worktrees.remove(keep)

    def test_srv84_02_work_not_committed_is_saved_as_a_patch_before_the_copy_goes(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base = Path(tmp)
            repo = base / "repo"
            repo.mkdir()
            _git(base, "init", "-q", "-b", "main", str(repo))
            _git(repo, "config", "user.email", "t@example.com")
            _git(repo, "config", "user.name", "T")
            (repo / "a.txt").write_text("a\n", encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "init")
            trees = base / "trees"
            worked = worktrees.create(repo, trees, "encargo-3", branch="loro/encargo-3")
            idle = worktrees.create(repo, trees, "encargo-4", branch="loro/encargo-4")
            (worked.root / "a.txt").write_text("a\nmitad del trabajo\n", encoding="utf-8")
            (worked.root / "nuevo.py").write_text("print('x')\n", encoding="utf-8")
            (worked.root / "__pycache__").mkdir()
            (worked.root / "__pycache__" / "x.pyc").write_bytes(b"noise")
            rescue = base / "interrupted-tasks"
            self.assertEqual(worktrees.discard_orphans(trees, rescue_dir=rescue), 2)
            patch = (rescue / worked.root.name).with_suffix(".patch").read_text(encoding="utf-8")
            self.assertIn("mitad del trabajo", patch)
            self.assertIn("nuevo.py", patch)
            self.assertNotIn("pyc", patch)
            self.assertFalse((rescue / f"{idle.root.name}.patch").exists())  # a copy that changed nothing saves nothing
            self.assertFalse(worked.root.exists())
            # and the patch applies on the project, which is the point of keeping it
            _git(repo, "apply", "--check", str((rescue / worked.root.name).with_suffix(".patch")))

    def _copy(self, tmp: str) -> tuple[Path, Path, worktrees.Worktree]:
        base = Path(tmp).resolve()
        repo = base / "repo"
        _git(base, "init", "-q", "-b", "main", str(repo))
        _git(repo, "config", "user.email", "t@example.com")
        _git(repo, "config", "user.name", "T")
        (repo / "a.txt").write_text("a\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "init")
        return base, repo, worktrees.create(repo, base / "trees", "encargo-5", branch="loro/encargo-5")

    def test_a_restart_saves_the_work_of_a_copy_whose_index_was_left_locked(self) -> None:
        """Review 0.9.0, ORQ-2: `git add` failed on the leftover lock, and the copy went with nothing saved."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base, _, tree = self._copy(tmp)
            (tree.root / "nuevo.py").write_text("print('x')\n", encoding="utf-8")
            Path(_git(tree.root, "rev-parse", "--absolute-git-dir").strip(), "index.lock").write_text("")
            self.assertIn(b"nuevo.py", worktrees.collect(tree))
            worktrees.discard_orphans(base / "trees", rescue_dir=base / "saved")
            self.assertIn("nuevo.py", (base / "saved" / "encargo-5.patch").read_text(encoding="utf-8"))

    def test_a_copy_that_cannot_be_read_is_moved_aside_whole(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base, _, tree = self._copy(tmp)
            (tree.root / "nuevo.py").write_text("print('x')\n", encoding="utf-8")
            with mock.patch.object(worktrees, "_snapshot_tree", side_effect=worktrees.WorktreeError("broken")):
                worktrees.discard_orphans(base / "trees", rescue_dir=base / "saved")
            self.assertTrue((base / "saved" / "encargo-5" / "nuevo.py").is_file())
            self.assertFalse(tree.root.exists())

    def test_a_repository_made_inside_the_copy_reaches_the_project_as_files(self) -> None:
        for commits in (False, True):
            with self.subTest(commits=commits), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                _, repo, tree = self._copy(tmp)
                app = tree.root / "app"
                _git(tree.root, "init", "-q", str(app))
                (app / "canción.txt").write_text("x\n", encoding="utf-8")
                (app / ".gitignore").write_text("build\n", encoding="utf-8")
                (app / "build").mkdir()
                (app / "build" / "o").write_text("x", encoding="utf-8")
                if commits:
                    _git(app, "add", "-A")
                    _git(app, "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-q", "-m", "x")
                    _git(tree.root, "add", "app")
                    _git(tree.root, "commit", "-q", "-m", "the agent commits the pointer")
                (tree.root / "b.txt").write_text("b\n", encoding="utf-8")
                result = worktrees.merge(tree, ())
                self.assertTrue(result.applied, result.message)
                self.assertEqual((repo / "app" / "canción.txt").read_text(encoding="utf-8"), "x\n")
                self.assertTrue((repo / "b.txt").is_file())
                self.assertFalse((repo / "app" / "build").exists())
                tree.baseline = worktrees.accept(tree)
                self.assertEqual(worktrees.collect(tree), b"")  # nothing waits twice
                worktrees.remove(tree)

    def test_the_owners_half_done_cherry_pick_is_left_alone(self) -> None:
        """Review 0.9.0, ORQ-1: the executor's commits were refused by Git and the abort undid the owner's work."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            _, repo, tree = self._copy(tmp)
            (tree.root / "feature.txt").write_text("f\n", encoding="utf-8")
            _git(tree.root, "add", "-A")
            _git(tree.root, "commit", "-q", "-m", "work")
            _git(repo, "checkout", "-q", "-b", "otra")
            (repo / "a.txt").write_text("otra\n", encoding="utf-8")
            _git(repo, "commit", "-q", "-am", "otra")
            _git(repo, "checkout", "-q", "main")
            (repo / "a.txt").write_text("main\n", encoding="utf-8")
            _git(repo, "commit", "-q", "-am", "main")
            subprocess.run(["git", "-C", str(repo), "cherry-pick", "otra"], capture_output=True, check=False)
            (repo / "a.txt").write_text("resuelto a mano\n", encoding="utf-8")
            result = worktrees.merge(tree, ())
            self.assertFalse(result.applied)
            self.assertIn(b"feature.txt", result.kept_patch)
            self.assertEqual((repo / "a.txt").read_text(encoding="utf-8"), "resuelto a mano\n")
            self.assertTrue((repo / ".git" / "CHERRY_PICK_HEAD").exists())
            self.assertFalse((repo / "feature.txt").exists())

    def test_store_lists_the_copies_of_pending_versions_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            orch = store.create("t", tmp, OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "executors": [{"engine": "codex", "id": "codex-1"}]}))
            copy = lambda root: {"root": root}  # noqa: E731
            store.add_message(orch["id"], "principal", "a", {"versions": {
                "id": "v1", "status": "pending", "items": [{"n": 1, "copy": copy("/x/1")}, {"n": 2, "copy": copy("/x/2")}]}})
            store.add_message(orch["id"], "principal", "b", {"versions": {
                "id": "v2", "status": "applied", "items": [{"n": 1, "copy": copy("/x/3")}]}})
            self.assertEqual(sorted(store.pending_version_roots()), ["/x/1", "/x/2"])


if __name__ == "__main__":
    unittest.main()
