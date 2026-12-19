"""Review ORC-03: a `.git/config` or hook planted by an agent never runs when Loro calls Git."""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api import mcp_tools
from loro_api.git_runner import run_git
from loro_api.orchestrator.workspace import workdir_snapshot


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class PlantedGitConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        _git(self.root, "init", "-q", "-b", "main", str(self.repo))
        _git(self.repo, "config", "user.email", "t@example.com")
        _git(self.repo, "config", "user.name", "T")
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "init")
        self.mark = self.root / "ran"
        hook = self.root / "hook.sh"
        hook.write_text(f"#!/bin/sh\ntouch {self.mark}\n", encoding="utf-8")
        hook.chmod(0o755)
        _git(self.repo, "config", "core.fsmonitor", str(hook))  # what a sandboxed agent can write into .git/config
        (self.repo / "b.txt").write_text("b\n", encoding="utf-8")

    def test_loro_git_tool_status_does_not_run_the_monitor(self) -> None:
        mcp_tools._git_exec(self.repo, "status", "--short")
        self.assertFalse(self.mark.exists())

    def test_the_commit_of_the_tool_does_not_run_a_planted_hook(self) -> None:
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text(f"#!/bin/sh\ntouch {self.mark}\n", encoding="utf-8")
        hook.chmod(0o755)
        mcp_tools._git_exec(self.repo, "add", "b.txt")
        mcp_tools._git_exec(self.repo, "commit", "-m", "x")
        self.assertFalse(self.mark.exists())

    def test_the_snapshot_and_the_runner_do_not_run_it_either(self) -> None:
        workdir_snapshot(str(self.repo))
        asyncio.run(run_git(self.repo, "status", "--short"))
        self.assertFalse(self.mark.exists())

    def test_the_planted_monitor_really_runs_without_the_fix(self) -> None:
        """Guards the test itself: plain `git status` does execute it on this machine's Git."""
        subprocess.run(["git", "-C", str(self.repo), "status", "--short"], capture_output=True)
        if not self.mark.exists():
            self.skipTest("this Git version does not run the planted monitor")
        self.assertTrue(self.mark.exists())


if __name__ == "__main__":
    unittest.main()
