"""MP84-04 (no console windows on Windows) and MP84-05 (no free text through a .cmd launcher)."""

import subprocess
import sys
import unittest
from unittest import mock

from loro_api import engine_processes


class CmdLauncherTests(unittest.TestCase):
    def test_a_cmd_launcher_never_receives_text_that_cmd_would_read_as_commands(self) -> None:
        with mock.patch.object(engine_processes.platform, "system", return_value="Windows"):
            self.assertTrue(engine_processes.cmd_script_unsafe(["C:/x/agy.cmd", "-p", 'hola" & calc & "x']))
            self.assertTrue(engine_processes.cmd_script_unsafe(["C:/x/agy.CMD", "-p", "uno\ndos"]))
            self.assertTrue(engine_processes.cmd_script_unsafe(["C:/x/opencode.bat", "-f", "50%PATH%.txt"]))
            self.assertFalse(engine_processes.cmd_script_unsafe(["C:/x/agy.cmd", "-p", "texto simple", "--model", "m"]))
            self.assertFalse(engine_processes.cmd_script_unsafe(["C:/x/agy.exe", "-p", 'hola" & calc']))

    def test_other_systems_are_not_affected(self) -> None:
        with mock.patch.object(engine_processes.platform, "system", return_value="Linux"):
            self.assertFalse(engine_processes.cmd_script_unsafe(["agy.cmd", "-p", "a&b\n"]))


class HiddenConsoleTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "CREATE_NO_WINDOW only exists on Windows")
    def test_every_process_runs_without_a_console_window(self) -> None:
        original = subprocess.Popen.__init__
        seen: list[int] = []
        real = original

        def spy(self, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
            seen.append(kwargs.get("creationflags", 0))
            real(self, *args, **kwargs)

        engine_processes._hidden_consoles = False
        try:
            with mock.patch.object(subprocess.Popen, "__init__", spy):
                engine_processes.hide_console_windows()
                subprocess.run([sys.executable, "-c", "pass"], check=True)
            self.assertTrue(seen and seen[-1] & 0x08000000)
        finally:
            subprocess.Popen.__init__ = original  # type: ignore[method-assign]
            engine_processes._hidden_consoles = False


if __name__ == "__main__":
    unittest.main()
