"""Windows: the login entry runs with pythonw.exe (no console) and `loro` typed in a console goes on after closing it."""
from __future__ import annotations

import subprocess
import sys
import unittest
from unittest import mock

import uvicorn
from fastapi import FastAPI

from loro_api import launch


class WindowlessProcessTests(unittest.TestCase):
    def test_uvicorn_cannot_start_without_console_streams_and_the_fix_gives_it_some(self) -> None:
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            with self.assertRaises(ValueError):  # what killed the server at login on Windows
                uvicorn.Config(FastAPI(), log_level="info")
            launch.ensure_std_streams()
            self.assertIsNotNone(sys.stdout)
            self.assertIsNotNone(sys.stderr)
            uvicorn.Config(FastAPI(), log_level="info")  # now it can

    def test_real_streams_are_left_alone(self) -> None:
        out, err = sys.stdout, sys.stderr
        launch.ensure_std_streams()
        self.assertIs(sys.stdout, out)
        self.assertIs(sys.stderr, err)


class DetachTests(unittest.TestCase):
    base = dict(platform="win32", frozen=False, headless=False, foreground=False, console=True, forced_foreground=False)

    def test_a_console_on_windows_detaches(self) -> None:
        self.assertTrue(launch.should_detach(**self.base))

    def test_it_stays_put_for_services_packaged_apps_flags_and_other_systems(self) -> None:
        for change in ({"headless": True}, {"frozen": True}, {"foreground": True}, {"console": False},
                       {"forced_foreground": True}, {"platform": "darwin"}, {"platform": "linux"}):
            self.assertFalse(launch.should_detach(**{**self.base, **change}), change)

    def test_the_relaunch_has_no_console_and_asks_to_stay_in_the_foreground(self) -> None:
        with mock.patch.object(launch.subprocess, "Popen") as popen, \
                mock.patch.object(launch, "server_command", return_value=["pythonw.exe", "main.py"]):
            self.assertTrue(launch.relaunch_detached(["--port", "9000"]))
        command = popen.call_args.args[0]
        self.assertEqual(command, ["pythonw.exe", "main.py", "--port", "9000", "--foreground"])
        flags = popen.call_args.kwargs["creationflags"]
        self.assertTrue(flags & 0x00000008 and flags & 0x08000000)  # DETACHED_PROCESS and CREATE_NO_WINDOW

    def test_a_relaunch_that_cannot_start_reports_it(self) -> None:
        with mock.patch.object(launch.subprocess, "Popen", side_effect=OSError("no")), \
                mock.patch.object(launch, "server_command", return_value=["x"]):
            self.assertFalse(launch.relaunch_detached([]))
        self.assertTrue(subprocess is launch.subprocess)


if __name__ == "__main__":
    unittest.main()
