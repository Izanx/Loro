"""Sprint 7 security review: a link inside a listed folder never brings a protected path into a copy."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import needs_symlinks

from loro_api import protected_paths, worktree_include, worktrees


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


@needs_symlinks()
class IncludeLinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.secrets = base / "ssh"  # stands for ~/.ssh: registered as protected below
        self.secrets.mkdir()
        (self.secrets / "id_ed25519").write_text("clave privada\n", encoding="utf-8")
        self.other = base / "otra"
        self.other.mkdir()
        (self.other / "datos.txt").write_text("nada secreto\n", encoding="utf-8")
        self.repo = base / "repo"
        self.repo.mkdir()
        git(base, "init", "-q", str(self.repo))
        (self.repo / ".gitignore").write_text(".env.d/\nconfig/\n", encoding="utf-8")
        (self.repo / "app.py").write_text("print(1)\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "inicio")
        (self.repo / ".env.d").mkdir()
        (self.repo / ".env.d" / "app.env").write_text("A=1\n", encoding="utf-8")
        (self.repo / ".env.d" / "clave").symlink_to(self.secrets / "id_ed25519")
        (self.repo / "config").mkdir()
        (self.repo / "config" / "datos.txt").symlink_to(self.other / "datos.txt")
        (self.repo / ".worktreeinclude").write_text(".env.d/\nconfig/\n", encoding="utf-8")
        self.store = base / "copias"
        patcher = mock.patch.object(protected_paths, "_extra", [self.secrets])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_link_to_a_protected_path_skips_its_folder(self) -> None:
        tree = worktrees.create(self.repo, self.store, "c1")
        self.addCleanup(worktrees.remove, tree)
        self.assertIn((".env.d", worktree_include.PROTECTED), tree.included.skipped)  # shown in the copy's notice
        self.assertFalse((tree.root / ".env.d").exists())
        self.assertFalse((tree.root / ".env.d" / "clave").is_symlink())
        # A link to something that is not protected is still copied as a link.
        self.assertIn("config", tree.included.copied)
        self.assertTrue((tree.root / "config" / "datos.txt").is_symlink())


if __name__ == "__main__":
    unittest.main()
