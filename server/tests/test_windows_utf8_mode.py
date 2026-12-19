"""MP84-03: on Windows the server and everything it starts run in Python's UTF-8 mode.

Windows reads what `git`, `node` and the shell print with the ANSI code page (cp1252) unless Python started with
`-X utf8`: a «Á» or an emoji in a diff or in a pull request title raised UnicodeDecodeError, and the folder of a project
under `C:\\Users\\José` broke the changes of every turn. The CI hid it because the test runner forces UTF-8."""

import unittest
from pathlib import Path
from unittest import mock

from loro_api import launch


class WindowsUtf8ModeTests(unittest.TestCase):
    def test_every_way_of_starting_the_server_carries_the_option_on_windows(self) -> None:
        with mock.patch.object(launch.sys, "platform", "win32"), mock.patch.object(launch.sys, "frozen", False, create=True):
            command = launch.server_command()
        self.assertEqual(command[1:3], ["-X", "utf8"])
        self.assertTrue(command[3].endswith("main.py") or command[3:] == ["-m", "loro_api"])

    def test_other_systems_are_left_as_they_were(self) -> None:
        with mock.patch.object(launch.sys, "platform", "darwin"), mock.patch.object(launch.sys, "frozen", False, create=True):
            self.assertNotIn("-X", launch.server_command())

    def test_the_packaged_windows_app_has_it_built_in(self) -> None:
        spec = (Path(__file__).resolve().parent.parent / "loro.spec").read_text(encoding="utf-8")
        self.assertIn('("X utf8", None, "OPTION")', spec)


if __name__ == "__main__":
    unittest.main()
