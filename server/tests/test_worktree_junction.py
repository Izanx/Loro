"""A shared folder (node_modules) is linked into a working copy; on Windows without rights, with a junction."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import worktree_include


class LinkDirectoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source, self.target = Path(self.tmp.name) / "src", Path(self.tmp.name) / "dst"
        self.source.mkdir()

    def test_a_normal_system_makes_a_symbolic_link(self) -> None:
        worktree_include._link_directory(self.source, self.target)
        # Windows without the symlink privilege makes a junction instead (it is the next test's point).
        self.assertTrue(self.target.is_symlink() or (sys.platform == "win32" and os.path.isjunction(self.target)))

    def test_windows_without_rights_falls_back_to_a_junction(self) -> None:
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(worktree_include.os, "symlink", side_effect=OSError(1314, "privilege")), \
                mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(worktree_include.subprocess, "run", return_value=done) as run:
            worktree_include._link_directory(self.source, self.target)
        self.assertEqual(run.call_args.args[0], ["cmd", "/c", "mklink", "/J", str(self.target), str(self.source)])

    def test_a_failing_junction_is_still_an_error(self) -> None:
        done = subprocess.CompletedProcess([], 1, "", "no")
        with mock.patch.object(worktree_include.os, "symlink", side_effect=OSError(1314, "privilege")), \
                mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(worktree_include.subprocess, "run", return_value=done), \
                self.assertRaises(OSError):
            worktree_include._link_directory(self.source, self.target)

    def test_other_systems_do_not_try_a_junction(self) -> None:
        with mock.patch.object(worktree_include.os, "symlink", side_effect=OSError(13, "denied")), \
                mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(worktree_include.subprocess, "run") as run, \
                self.assertRaises(OSError):
            worktree_include._link_directory(self.source, self.target)
        run.assert_not_called()


class JunctionRemovalTests(unittest.TestCase):
    """`shutil.rmtree` refuses a Windows junction and leaves it behind: Loro removes the junction itself and never walks into it."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_a_junction_is_told_apart_from_a_symbolic_link_and_from_a_folder(self) -> None:
        def attributes(value: int):
            return mock.Mock(st_file_attributes=value)

        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(worktree_include.os, "lstat", return_value=attributes(0x400)), \
                    mock.patch.object(worktree_include.os.path, "islink", return_value=False):
                self.assertTrue(worktree_include.is_junction("x"))
            with mock.patch.object(worktree_include.os, "lstat", return_value=attributes(0x400)), \
                    mock.patch.object(worktree_include.os.path, "islink", return_value=True):
                self.assertFalse(worktree_include.is_junction("x"))  # that is a symbolic link: rmtree handles it
            with mock.patch.object(worktree_include.os, "lstat", return_value=attributes(0x10)):
                self.assertFalse(worktree_include.is_junction("x"))  # a plain folder
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(worktree_include.is_junction(self.root))

    def test_a_root_that_is_itself_a_junction_is_not_walked_into(self) -> None:
        inner = self.root / "inner"
        inner.mkdir()
        listed: list[str] = []
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(worktree_include, "is_junction", side_effect=lambda path: str(path) == str(self.root)), \
                mock.patch.object(worktree_include.os, "scandir", side_effect=lambda path: listed.append(str(path)) or iter(())):
            worktree_include.release_links(self.root)
        self.assertEqual(listed, [])

    def test_release_links_removes_the_junction_and_does_not_enter_it(self) -> None:
        (self.root / "src").mkdir()
        (self.root / "src" / "mine.txt").write_text("a", encoding="utf-8")
        shared = self.root / "node_modules"
        shared.mkdir()
        (shared / "original.txt").write_text("must survive", encoding="utf-8")
        removed: list[str] = []
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(worktree_include, "is_junction", side_effect=lambda p: Path(p) == shared), \
                mock.patch.object(worktree_include.os, "rmdir", side_effect=lambda p: removed.append(str(p))):
            worktree_include.release_links(self.root)
        self.assertEqual(removed, [str(shared)])
        self.assertTrue((shared / "original.txt").exists())  # it was not walked into

    def test_remove_takes_a_junction_out_by_itself(self) -> None:
        target = self.root / "node_modules"
        target.mkdir()
        with mock.patch.object(worktree_include, "is_junction", return_value=True), \
                mock.patch.object(worktree_include.os, "rmdir") as rmdir, \
                mock.patch.object(worktree_include.shutil, "rmtree") as rmtree:
            worktree_include._remove(target)
        rmdir.assert_called_once_with(target)
        rmtree.assert_not_called()

    def test_elsewhere_release_links_does_nothing(self) -> None:
        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(worktree_include.os, "scandir") as scan:
            worktree_include.release_links(self.root)
        scan.assert_not_called()


if __name__ == "__main__":
    unittest.main()
