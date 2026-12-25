import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import needs_symlinks

from loro_api import i18n, worktree_include, worktrees
from loro_api.conversation_copies import CopyStore
from loro_api.turn_copies import included_lines


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


@needs_symlinks()
class WorktreeIncludeTests(unittest.TestCase):
    """Task 63: a copy carries the ignored files it needs to build, and nothing else."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.outside = base / "fuera"
        self.outside.mkdir()
        (self.outside / "secreto.txt").write_text("no\n", encoding="utf-8")
        self.repo = base / "repo"
        self.repo.mkdir()
        git(base, "init", "-q", str(self.repo))
        (self.repo / ".gitignore").write_text(".env\nlocal.properties\nnode_modules\nbuild/\nenlace\ngrande\n", encoding="utf-8")
        (self.repo / "app.py").write_text("print(1)\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "inicio")
        (self.repo / ".env").write_text("API_KEY=uno\n", encoding="utf-8")
        (self.repo / "local.properties").write_text("sdk.dir=/sdk\n", encoding="utf-8")
        (self.repo / "node_modules" / "pkg").mkdir(parents=True)
        (self.repo / "node_modules" / "pkg" / "index.js").write_text("module.exports = 1\n", encoding="utf-8")
        (self.repo / "enlace").symlink_to(self.outside)
        self.store = base / "copias"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def include(self, *lines: str) -> None:
        (self.repo / ".worktreeinclude").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def status(self, tree: worktrees.Worktree) -> str:
        return git(tree.root, "status", "--porcelain", "--untracked-files=all")

    def test_listed_ignored_files_reach_the_copy_and_stay_untracked(self) -> None:
        self.include("# lo que hace falta para compilar", ".env", "local.properties", "node_modules/")
        tree = worktrees.create(self.repo, self.store, "c1")
        self.assertEqual((tree.root / ".env").read_text(encoding="utf-8"), "API_KEY=uno\n")
        self.assertEqual((tree.root / "local.properties").read_text(encoding="utf-8"), "sdk.dir=/sdk\n")
        self.assertTrue((tree.root / "node_modules" / "pkg" / "index.js").is_file())
        self.assertFalse((tree.root / "node_modules").is_symlink())  # copied, not linked
        self.assertEqual(tree.included.copied, [".env", "local.properties", "node_modules"])
        # Never in the baseline, the patch or a commit of the copy.
        self.assertEqual(git(tree.root, "ls-tree", "-r", "--name-only", tree.baseline).split(),
                         [".gitignore", ".worktreeinclude", "app.py"])
        self.assertEqual(self.status(tree), "")
        self.assertEqual(worktrees.collect(tree), b"")
        worktrees.remove(tree)

    def test_paths_outside_the_project_are_refused(self) -> None:
        self.include("../fuera/secreto.txt", str(self.outside / "secreto.txt"), "enlace", ".git/config", "*.env",
                     "no-existe")
        tree = worktrees.create(self.repo, self.store, "c2")
        self.assertEqual(tree.included.copied, [])
        self.assertEqual(dict(tree.included.skipped), {
            "../fuera/secreto.txt": worktree_include.OUTSIDE, str(self.outside / "secreto.txt"): worktree_include.OUTSIDE,
            "enlace": worktree_include.OUTSIDE, ".git/config": worktree_include.OUTSIDE,
            "*.env": worktree_include.OUTSIDE, "no-existe": worktree_include.MISSING})
        self.assertFalse((tree.root / "enlace").exists())
        worktrees.remove(tree)

    def test_a_tracked_or_unignored_file_is_not_taken(self) -> None:
        (self.repo / "notas.txt").write_text("sin ignorar\n", encoding="utf-8")
        self.include("app.py", "notas.txt")
        tree = worktrees.create(self.repo, self.store, "c3")
        self.assertEqual(sorted(tree.included.skipped), [("app.py", worktree_include.NOT_IGNORED),
                                                          ("notas.txt", worktree_include.NOT_IGNORED)])
        worktrees.remove(tree)

    def test_an_entry_over_the_limit_is_skipped_and_the_copy_goes_on(self) -> None:
        (self.repo / "grande").write_bytes(b"x" * (2 * 1024 * 1024))
        (self.repo / ".loro.json").write_text(json.dumps({"copy": {"max_size_mb": 1}}), encoding="utf-8")
        self.include("grande", ".env")
        tree = worktrees.create(self.repo, self.store, "c4")
        self.assertEqual(tree.included.copied, [".env"])
        self.assertEqual(tree.included.skipped, [("grande", worktree_include.TOO_BIG)])
        self.assertFalse((tree.root / "grande").exists())
        worktrees.remove(tree)

    def test_entry_limit(self) -> None:
        (self.repo / ".loro.json").write_text(json.dumps({"copy": {"max_entries": 2}}), encoding="utf-8")
        self.include("node_modules", ".env")
        tree = worktrees.create(self.repo, self.store, "c5")
        self.assertEqual(tree.included.copied, [".env"])
        self.assertEqual(tree.included.skipped, [("node_modules", worktree_include.TOO_BIG)])
        worktrees.remove(tree)

    def test_the_list_is_read_from_the_original_never_from_the_copy(self) -> None:
        self.include(".env")
        tree = worktrees.create(self.repo, self.store, "c6")
        (tree.root / ".worktreeinclude").write_text("local.properties\n", encoding="utf-8")
        (tree.root / ".env").unlink()
        worktrees.sync(tree)  # brings what is missing, by the original's list
        self.assertTrue((tree.root / ".env").is_file())
        self.assertFalse((tree.root / "local.properties").exists())
        worktrees.remove(tree)

    def test_plain_copy_when_the_clone_is_not_possible(self) -> None:
        self.include(".env", "node_modules")
        with mock.patch.object(worktree_include, "_CLONE", ["/usr/bin/false"]), \
                mock.patch.object(worktree_include.sys, "platform", "darwin"):
            tree = worktrees.create(self.repo, self.store, "c7")
        self.assertEqual(tree.included.copied, [".env", "node_modules"])
        self.assertEqual((tree.root / ".env").read_text(encoding="utf-8"), "API_KEY=uno\n")
        self.assertTrue((tree.root / "node_modules" / "pkg" / "index.js").is_file())
        worktrees.remove(tree)

    @unittest.skipUnless(sys.platform == "darwin", "APFS clone")
    def test_clone_on_macos(self) -> None:
        target = Path(self.tmp.name) / "clon"
        self.assertTrue(worktree_include._clone(self.repo / "node_modules", target)
                        or not target.exists())  # a volume that cannot clone answers False and leaves nothing
        if target.exists():
            self.assertTrue((target / "pkg" / "index.js").is_file())

    def test_shared_folders_are_linked_and_removing_the_copy_keeps_the_original(self) -> None:
        (self.repo / ".loro.json").write_text(json.dumps({"copy": {"shared": ["node_modules", "../fuera"]}}), encoding="utf-8")
        tree = worktrees.create(self.repo, self.store, "c8")
        link = tree.root / "node_modules"
        self.assertTrue(link.is_symlink())
        # Windows reads it back as \\?\C:\..., and a runner's temp folder may come with its short (8.3) names.
        target = os.readlink(link).removeprefix("\\\\?\\")
        self.assertEqual(os.path.realpath(target), os.path.realpath(self.repo / "node_modules"))
        self.assertEqual(tree.included.shared, ["node_modules"])
        self.assertEqual(tree.included.skipped, [("../fuera", worktree_include.OUTSIDE)])
        self.assertEqual(self.status(tree), "")
        worktrees.remove(tree)
        self.assertTrue((self.repo / "node_modules" / "pkg" / "index.js").is_file())

    def test_a_link_git_would_track_is_taken_out(self) -> None:
        # `build/` only matches folders: a link called `build` would be tracked, so it must not stay.
        (self.repo / "build").mkdir()
        (self.repo / ".loro.json").write_text(json.dumps({"copy": {"shared": ["build"]}}), encoding="utf-8")
        tree = worktrees.create(self.repo, self.store, "c9")
        self.assertFalse((tree.root / "build").is_symlink())
        self.assertEqual(tree.included.skipped, [("build", worktree_include.NOT_IGNORED)])
        self.assertEqual(self.status(tree), "")
        worktrees.remove(tree)

    def test_executor_copy_brings_them_outside_its_baseline(self) -> None:
        self.include(".env")
        tree = worktrees.create(self.repo, self.store, "c10", branch="loro/encargo-c10")
        self.assertTrue((tree.root / ".env").is_file())
        self.assertEqual(worktrees.collect(tree), b"")
        worktrees.remove(tree)

    def test_a_conversation_copy_remembers_and_tells_what_it_brought(self) -> None:
        self.include(".env", "../fuera")
        store = CopyStore(self.store / "copias.json", self.store)
        copy = store.create(str(self.repo))
        again = store.get(copy.id)
        assert again is not None
        self.assertEqual(again.copied, [".env"])
        self.assertEqual(again.skipped, [["../fuera", worktree_include.OUTSIDE]])
        i18n.set_language("en")
        try:
            self.assertEqual(included_lines(again), ["Copied into the copy: .env.",
                                                     "Not copied: ../fuera (outside the project)."])
        finally:
            i18n.set_language("es")
        self.assertEqual(included_lines(again)[0], "Copiados a la copia: .env.")
        store.drop(again)


if __name__ == "__main__":
    unittest.main()
