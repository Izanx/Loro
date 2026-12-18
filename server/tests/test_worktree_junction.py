"""A shared folder (node_modules) is linked into a working copy; on Windows without rights, with a junction."""
from __future__ import annotations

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
        self.assertTrue(self.target.is_symlink())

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
                mock.patch.object(worktree_include.subprocess, "run") as run, \
                self.assertRaises(OSError):
            worktree_include._link_directory(self.source, self.target)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
