"""A terminal tells whether it is running a command, and when a long one ends (COD-06)."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from loro_api import terminal_workspace
from loro_api.terminal_workspace import TerminalWorkspace


def wait_for(condition, seconds: float = 10.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


@unittest.skipUnless(os.name == "posix" and terminal_workspace.supported(), "needs a POSIX terminal")
class TerminalActivityTests(unittest.TestCase):
    def test_busy_while_a_command_runs_and_one_notice_when_a_long_one_ends(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            terminals = TerminalWorkspace()
            self.addCleanup(terminals.shutdown)
            # Exercise job control without loading the login shell's startup files.
            with mock.patch.dict("os.environ", {"SHELL": "/bin/sh", "HOME": folder, "ENV": ""}):
                started = terminals.start(Path(folder), "t")
            session = terminals.get(Path(folder), started["id"])
            self.assertTrue(wait_for(lambda: session.read(0)["text"] and not session.busy()))
            self.assertTrue(session.write("sleep 2\r"))
            self.assertTrue(wait_for(session.busy))
            self.assertEqual(terminals.tick(100.0), 0)
            self.assertFalse(session.write("x"))  # typed into the command, not the prompt
            self.assertTrue(wait_for(lambda: not session.busy()))
            self.assertEqual(terminals.tick(100.0 + terminal_workspace.LONG_COMMAND_SECONDS), 1)
            self.assertEqual((terminals.tick(200.0), session.describe()["finished"]), (0, 1))

    def test_the_shell_sees_the_size_the_screen_resizes_the_terminal_to(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            terminals = TerminalWorkspace()
            self.addCleanup(terminals.shutdown)
            with mock.patch.dict("os.environ", {"SHELL": "/bin/sh", "HOME": folder, "ENV": ""}):
                started = terminals.start(Path(folder), "t")
            session = terminals.get(Path(folder), started["id"])
            self.assertTrue(wait_for(lambda: session.read(0)["text"] and not session.busy()))
            session.resize(37, 121)
            session.write("stty size\r")
            self.assertTrue(wait_for(lambda: "37 121" in session.read(0)["text"]))


if __name__ == "__main__":
    unittest.main()
