"""Review FSG-03: a restart keeps the copies of pending versions and cleans the rest through Git."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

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
