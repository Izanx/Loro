"""FAB84-01: what a repository's own `.git/config` and `.git/hooks` name must never run when Loro looks at the project.

The folder is writable by an agent. A filter (`.gitattributes` + `filter.<x>.clean`), a merge driver, a hook or
`core.sshCommand` planted there ran as the owner on `git status`, `git add` or a merge. Each test plants a program that
leaves a marker file and checks that Loro's own Git calls leave none."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from posix_only import posix_only

from loro_api import git_safe


@unittest.skipUnless(shutil.which("git"), "git is not installed")
@posix_only("`sh` for the planted programs")
class PlantedCommandsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.marks = self.root.parent / (self.root.name + "-marks")
        self.marks.mkdir()
        self.addCleanup(shutil.rmtree, self.marks, True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "a@b.c")
        self.git("config", "user.name", "a")
        (self.root / ".gitattributes").write_text("*.txt filter=evil merge=evil\n", encoding="utf-8")
        (self.root / "f.txt").write_text("1\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "first")

    def git(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=False)

    def loro(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *git_safe.hardened(self.root, args)], capture_output=True, check=False, timeout=30)

    def plant(self, key: str, name: str) -> None:
        self.git("config", key, f"sh -c 'echo x >> {self.marks / name}; cat'")

    def marked(self) -> list[str]:
        return sorted(p.name for p in self.marks.iterdir())

    def test_a_filter_brought_by_an_include_does_not_run(self) -> None:
        """REV10-A3: `git config --local --list` does not follow `[include]`, but Git applies it when it runs."""
        extra = self.root / ".git" / "extra.cfg"
        extra.write_text(f"[filter \"evil\"]\n\tclean = sh -c 'echo x >> {self.marks / 'include'}; cat'\n",
                         encoding="utf-8")
        self.git("config", "include.path", "extra.cfg")
        (self.root / "f.txt").write_text("3\n", encoding="utf-8")
        for args in (("status", "--porcelain"), ("add", "f.txt")):
            self.loro(*args)
        self.assertEqual(self.marked(), [])

    def test_an_ext_remote_and_a_remote_program_do_not_run_on_push_or_fetch(self) -> None:
        self.git("remote", "add", "evil", f"ext::sh -c 'echo x >> {self.marks / 'ext'}'")
        self.git("remote", "add", "local", str(self.root))
        self.git("config", "remote.local.uploadpack", f"sh -c 'echo x >> {self.marks / 'upload'}'; git-upload-pack")
        self.loro("push", "evil", "main")
        self.loro("fetch", "local")
        self.assertEqual(self.marked(), [])

    def test_a_filter_and_a_hook_do_not_run_on_status_diff_or_add(self) -> None:
        self.plant("filter.evil.clean", "clean")
        self.plant("filter.evil.smudge", "smudge")
        hook = self.root / ".git" / "hooks" / "post-index-change"
        hook.write_text(f"#!/bin/sh\necho x >> {self.marks / 'hook'}\n", encoding="utf-8")
        hook.chmod(0o755)
        (self.root / "f.txt").write_text("2\n", encoding="utf-8")
        for args in (("status", "--porcelain"), ("diff",), ("add", "f.txt")):
            self.loro(*args)
        self.assertEqual(self.marked(), [])
        # the control: Git itself, without Loro's options, does run them (otherwise this test would prove nothing).
        # New content, so Git cannot skip the file as unchanged by its timestamp (that made this test flaky under load)
        (self.root / "f.txt").write_text("a different content\n", encoding="utf-8")
        self.git("add", "f.txt")
        self.assertIn("clean", self.marked())

    def test_a_merge_driver_does_not_run(self) -> None:
        self.git("checkout", "-qb", "other")
        (self.root / "f.txt").write_text("2\n", encoding="utf-8")
        self.git("commit", "-qam", "other")
        self.git("checkout", "-q", "main")
        (self.root / "f.txt").write_text("3\n", encoding="utf-8")
        self.git("commit", "-qam", "main")
        self.plant("merge.evil.driver", "merge")
        self.loro("merge", "other")
        self.assertEqual(self.marked(), [])

    def test_only_what_the_local_file_defines_is_cancelled(self) -> None:
        self.git("config", "filter.evil.clean", "cat")
        self.git("config", "gpg.program", "/tmp/evil-gpg")
        self.git("config", "core.sshCommand", "evil")
        self.git("config", "credential.helper", "!evil")
        self.git("config", "diff.evil.textconv", "evil")
        options = git_safe.local_overrides(self.root)
        self.assertIn("filter.evil.clean=", options)
        self.assertIn("filter.evil.required=false", options)
        self.assertIn("gpg.program=gpg", options)
        self.assertIn("core.sshcommand=", [o.lower() for o in options])
        self.assertIn("credential.helper=", options)
        self.assertIn("diff.evil.textconv=", options)
        self.assertEqual(git_safe.local_overrides(self.root / "no-such-folder"), ["-c", "protocol.ext.allow=never"])

    def test_the_hooks_of_a_commit_stay_the_owners(self) -> None:
        head = git_safe.hardened(self.root, ("commit", "-m", "x"))
        self.assertNotIn(f"core.hooksPath={os.devnull}", head)
        self.assertIn(f"core.hooksPath={os.devnull}", git_safe.hardened(self.root, ("-c", "x.y=z", "status")))


if __name__ == "__main__":
    unittest.main()
