"""On Windows a console is a real terminal (ConPTY through pywinpty): commands, Ctrl+C, size, tabs and closing.

Runs only on Windows with pywinpty installed; the POSIX consoles have their own tests.
"""

import base64
import os
import sys
import tempfile
import time
import types
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from loro_api import terminal_workspace


def wait_for(condition: Callable[[], object], seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.1)
    return False


class WindowsShellTests(unittest.TestCase):
    def test_powershell_in_program_files_is_given_as_a_list(self) -> None:
        """REV10-A8: pywinpty splits a command line keeping the quotes, so a path with spaces was never found."""
        seen: list[object] = []

        class FakePty:
            pid = 7

            @classmethod
            def spawn(cls, argv: object, **_: object) -> "FakePty":
                seen.append(argv)
                return cls()

            def read(self, *_: object) -> str:
                raise EOFError

            def isalive(self) -> bool:
                return False

        shell = [r"C:\Program Files\PowerShell\7\pwsh.exe", "-NoLogo"]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(sys.modules, {"winpty": types.SimpleNamespace(PtyProcess=FakePty)}), \
                mock.patch.object(terminal_workspace, "windows_shell", return_value=shell):
            terminal_workspace.WindowsTerminal(Path(tmp), "uno")
        self.assertEqual(seen, [shell])

    def test_the_shell_is_told_to_speak_utf8_through_an_encoded_command(self) -> None:
        shell = terminal_workspace.windows_shell()
        self.assertEqual(shell[1:4], ["-NoLogo", "-NoExit", "-EncodedCommand"])
        setup = base64.b64decode(shell[4]).decode("utf-16-le")
        self.assertIn("chcp 65001", setup)
        self.assertIn("[Console]::OutputEncoding = [Text.Encoding]::UTF8", setup)


@unittest.skipUnless(os.name == "nt" and terminal_workspace.supported(), "needs Windows with ConPTY (pywinpty)")
class WindowsConsoleTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve()
        self.terminals = terminal_workspace.TerminalWorkspace()
        self.addCleanup(self.terminals.shutdown)

    def open(self, name: str = "uno") -> terminal_workspace.TerminalSession:
        info = self.terminals.start(self.project, name)
        session = self.terminals.get(self.project, info["id"])
        self.assertTrue(wait_for(lambda: "PS " in session.read(0)["text"]), session.read(0)["text"][-300:])
        return session

    def text(self, session: terminal_workspace.TerminalSession) -> str:
        return str(session.read(0)["text"])

    def test_it_is_supported_and_commands_run_in_the_project_with_accents(self) -> None:
        session = self.open()
        session.write("(Get-Location).Path; Write-Output ('MARCA-' + (1+1)); Write-Output 'Mínimo áéí'\r")
        self.assertTrue(wait_for(lambda: "MARCA-2" in self.text(session)), self.text(session)[-400:])
        output = self.text(session)
        self.assertIn(self.project.name, output)
        self.assertIn("Mínimo áéí", output)

    def test_the_console_starts_at_a_clean_prompt_without_the_setup_line(self) -> None:
        self.assertNotIn("Encoding", self.text(self.open()))

    def test_ctrl_c_stops_the_running_command_and_the_prompt_comes_back(self) -> None:
        session = self.open()
        session.write("ping -n 60 127.0.0.1\r")
        self.assertTrue(wait_for(session.busy), "the command was not seen running")
        self.assertFalse(session.write(""))  # typed into the command, not at the prompt
        session.write("\x03")
        self.assertTrue(wait_for(lambda: not session.busy()), "Ctrl+C did not stop the command")
        session.write("Write-Output VOLVIO\r")
        self.assertTrue(wait_for(lambda: "VOLVIO" in self.text(session).split("Control-C")[-1]))

    def test_the_shell_sees_the_size_it_is_resized_to(self) -> None:
        session = self.open()
        session.resize(37, 121)
        session.write("Write-Output ('TAM-' + $Host.UI.RawUI.WindowSize.Width + 'x' + $Host.UI.RawUI.WindowSize.Height)\r")
        self.assertTrue(wait_for(lambda: "TAM-121x37" in self.text(session)), self.text(session)[-400:])

    def test_several_consoles_and_closing_one_ends_what_it_ran(self) -> None:
        first, second = self.open("uno"), self.open("dos")
        self.assertEqual(len(self.terminals.list(self.project)), 2)
        first.write("ping -n 60 127.0.0.1\r")
        self.assertTrue(wait_for(first.busy))
        children = [child.pid for child in first._children()]  # type: ignore[attr-defined]
        self.terminals.close(self.project, first.id)
        self.assertTrue(wait_for(lambda: first.returncode is not None), "the shell did not end")
        import psutil
        self.assertTrue(wait_for(lambda: not any(psutil.pid_exists(pid) for pid in children)), "ping was left running")
        second.write("Write-Output SIGUE\r")
        self.assertTrue(wait_for(lambda: "SIGUE" in self.text(second)))

    def test_exit_reports_the_code_and_rejects_input(self) -> None:
        session = self.open()
        session.write("exit 3\r")
        self.assertTrue(wait_for(lambda: session.returncode is not None))
        self.assertEqual(session.returncode, 3)
        with self.assertRaises(ValueError):
            session.write("x\r")


if __name__ == "__main__":
    unittest.main()
