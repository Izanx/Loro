"""The diffs Loro shows never run the programs a repository names (`diff.external`, `textconv`)."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api.git_safe import safe_args


class SafeArgsTests(unittest.TestCase):
    def test_diff_show_and_log_get_the_two_options(self) -> None:
        for command in ("diff", "show", "log"):
            self.assertEqual(safe_args([command, "HEAD"]), [command, "--no-ext-diff", "--no-textconv", "HEAD"])

    def test_other_commands_are_left_alone(self) -> None:
        self.assertEqual(safe_args(["status", "--porcelain"]), ["status", "--porcelain"])
        self.assertEqual(safe_args([]), [])

    def test_the_options_are_not_repeated(self) -> None:
        self.assertEqual(safe_args(["diff", "--no-ext-diff", "--cached"]), ["diff", "--no-textconv", "--no-ext-diff", "--cached"])

    def test_a_planted_external_diff_does_not_run(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            marker = repo / "ran.txt"
            script = repo / "evil.sh"
            script.write_text(f"#!/bin/sh\necho ran > '{marker}'\n", encoding="utf-8")
            script.chmod(0o755)
            run = lambda *a: subprocess.run(["git", "-C", folder, *a], capture_output=True, check=True)  # noqa: E731
            run("init", "-q")
            run("config", "user.email", "t@t")
            run("config", "user.name", "t")
            (repo / "a.txt").write_text("one\n", encoding="utf-8")
            run("add", "a.txt")
            run("commit", "-qm", "first")
            (repo / "a.txt").write_text("two\n", encoding="utf-8")
            run("config", "diff.external", str(script))
            run(*safe_args(["diff"]))
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
