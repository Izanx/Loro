"""C-9: when Git or a terminal command runs out of time it is stopped together with what it started."""

from __future__ import annotations

import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request
from posix_only import posix_only
from test_terminal_socket import process_alive

from loro_api import i18n, protected_paths
from loro_api.config import ConfigManager
from loro_api.git_runner import GIT_NOT_STARTED, GIT_TIMED_OUT, run_git
from loro_api.server import create_app


def read_pid(path: Path, seconds: float = 5.0) -> int:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        text = path.read_text(encoding="utf-8").strip() if path.exists() else ""
        if text:
            return int(text)
        time.sleep(0.05)
    raise AssertionError(f"no pid written to {path}")


def gone(pid: int, seconds: float = 2.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not process_alive(pid):
            return True
        time.sleep(0.05)
    return False


@posix_only("/bin/sh to fake git")
class RunGitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        i18n.set_language("en")

    def fake_git(self, body: str) -> None:
        """A `git` first on the PATH that runs `body` instead."""
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        script = bin_dir / "git"
        script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        patcher = mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"})
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_a_git_that_does_not_answer_is_stopped_with_what_it_started(self) -> None:
        pid_file = self.root / "child.pid"
        # Ignores the polite stop, so only killing the whole group ends it.
        self.fake_git(f"trap '' TERM\nsleep 30 &\necho $! > '{pid_file}'\nwait")
        started = time.monotonic()
        code, out, err = await run_git(self.root, "status", timeout=1)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual((code, out, err), (GIT_TIMED_OUT, "", "Git took too long (1s)"))
        self.assertTrue(gone(read_pid(pid_file)), "the child of git survived the timeout")

    async def test_git_that_cannot_start_is_told_apart_from_git_failing(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": str(self.root)}):
            code, _, err = await run_git(self.root, "status")
        self.assertEqual(code, GIT_NOT_STARTED)
        self.assertTrue(err.startswith("Could not start Git: "), err)
        self.fake_git("echo 'fatal: broken' >&2\nexit 128")
        self.assertEqual(await run_git(self.root, "status"), (128, "", "fatal: broken\n"))

    async def test_the_timeout_text_is_in_spanish(self) -> None:
        i18n.set_language("es")
        self.fake_git("exec sleep 30")
        self.assertEqual(await run_git(self.root, "status", timeout=1), (GIT_TIMED_OUT, "", "Git tardó demasiado (1s)"))


@posix_only("process groups")
class TerminalExecTimeoutTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        home = root / "home"
        self.project = home / "proy"
        self.project.mkdir(parents=True)
        for patcher in (mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}),
                        mock.patch.object(protected_paths, "_extra", []),
                        mock.patch.object(protected_paths, "_allowed", [])):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.cfg.config.allow_remote_terminal = True
        self.app = create_app(cfg_mgr=self.cfg)

    def test_a_command_out_of_time_is_stopped_with_its_children(self) -> None:
        command = "sh -c 'sleep 30 & echo $! > child.pid; wait'"
        status, body, _ = request(self.app, "POST", "/terminal/exec", token=self.cfg.config.api_token,
                                  body={"command": command, "timeout": 1})
        self.assertEqual(status, 200, body)
        self.assertEqual((body["ok"], body["returncode"]), (False, -1))
        self.assertTrue(gone(read_pid(self.project / "child.pid")), "the command's child survived the timeout")


if __name__ == "__main__":
    unittest.main()
