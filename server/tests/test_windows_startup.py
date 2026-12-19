"""Windows: the login entry runs with pythonw.exe (no console) and `loro` typed in a console goes on after closing it."""
from __future__ import annotations

import ctypes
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


class ConsoleTests(unittest.TestCase):
    def test_on_windows_the_system_decides_not_isatty(self) -> None:
        """pythonw.exe gets the NUL device as its output and `isatty()` says yes to it: it has no console."""
        fake = mock.Mock()
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", fake, create=True), \
                mock.patch.object(sys, "stdout", mock.Mock(isatty=lambda: True)):
            fake.kernel32.GetConsoleWindow.return_value = 0
            self.assertFalse(launch.has_console())
            fake.kernel32.GetConsoleWindow.return_value = 4242
            self.assertTrue(launch.has_console())

    def test_elsewhere_it_is_the_terminal(self) -> None:
        with mock.patch.object(sys, "platform", "linux"):
            with mock.patch.object(sys, "stdout", mock.Mock(isatty=lambda: True)):
                self.assertTrue(launch.has_console())
            with mock.patch.object(sys, "stdout", mock.Mock(isatty=lambda: False)):
                self.assertFalse(launch.has_console())
            with mock.patch.object(sys, "stdout", None):
                self.assertFalse(launch.has_console())


class WizardStartTests(unittest.TestCase):
    def test_the_installer_starts_the_server_in_the_foreground_and_without_a_console_window(self) -> None:
        """The server the installer starts must not hand itself over to another copy (the installer reads its output) nor open a window."""
        import tempfile
        from pathlib import Path

        from loro_api import setup_wizard

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            config = mock.Mock(data_dir=Path(tmp))
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(setup_wizard.subprocess, "Popen") as popen:
                setup_wizard.start_server(config)
        command, flags = popen.call_args.args[0], popen.call_args.kwargs["creationflags"]
        self.assertIn("--foreground", command)
        self.assertTrue(flags & 0x08000000)  # CREATE_NO_WINDOW
        self.assertFalse(flags & 0x00000008)  # not DETACHED_PROCESS, which would make the interpreter open its own console


class GitOfferTests(unittest.TestCase):
    def test_git_is_offered_only_on_windows_without_git_and_with_winget(self) -> None:
        from loro_api import setup_wizard

        def offer(platform: str, git: str | None, winget: str | None) -> bool:
            with mock.patch.object(sys, "platform", platform), mock.patch.object(setup_wizard, "find_program", return_value=git), \
                    mock.patch.object(setup_wizard.shutil, "which", return_value=winget):
                return setup_wizard.git_offer()

        self.assertTrue(offer("win32", None, "C:/winget.exe"))
        self.assertFalse(offer("win32", "C:/Git/cmd/git.exe", "C:/winget.exe"))  # it has Git
        self.assertFalse(offer("win32", None, None))  # no winget: nothing to offer
        self.assertFalse(offer("darwin", None, "x"))
        self.assertFalse(offer("linux", None, "x"))

    def test_the_new_git_is_put_on_the_path_of_what_the_installer_starts_next(self) -> None:
        import os
        from pathlib import Path

        from loro_api import setup_wizard

        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(setup_wizard.subprocess, "run", return_value=done) as run, \
                mock.patch.object(setup_wizard, "find_program", return_value="C:/Program Files/Git/cmd/git.exe"), \
                mock.patch.dict(os.environ, {"PATH": "C:/old"}):
            ok, _ = setup_wizard.install_git()
            self.assertTrue(ok)
            self.assertTrue(os.environ["PATH"].startswith(str(Path("C:/Program Files/Git/cmd"))))
        self.assertEqual(run.call_args.args[0][:4], ["winget", "install", "-e", "--id"])
        self.assertIn("Git.Git", run.call_args.args[0])

    def test_a_failed_install_is_told_not_raised(self) -> None:
        from loro_api import setup_wizard

        with mock.patch.object(setup_wizard.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "sin red")):
            ok, detail = setup_wizard.install_git()
        self.assertFalse(ok)
        self.assertIn("sin red", detail)
        with mock.patch.object(setup_wizard.subprocess, "run", side_effect=OSError("no winget")):
            self.assertEqual(setup_wizard.install_git(), (False, "no winget"))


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
