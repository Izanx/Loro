"""REV10-B12: `Loro.exe doctor` and `--print-token` showed nothing in the packaged Windows program."""

import re
import unittest
from pathlib import Path

SPEC = Path(__file__).resolve().parents[1] / "loro.spec"


class WindowsConsoleTests(unittest.TestCase):
    def test_the_windows_program_has_a_real_console_that_hides_itself_when_made_for_it(self) -> None:
        """`AttachConsole` cannot work in a `--onefile` program (its code runs in a child of the bootloader, which has
        no console); a console program with `hide_console="hide-early"` prints to the terminal and hides the window
        Windows opens for a double click (checked in the Windows VM)."""
        spec = SPEC.read_text(encoding="utf-8")
        windows = spec[spec.index('elif platform.system() == "Windows":'):spec.index("else:\n    exe = EXE(")]
        self.assertRegex(windows, r"console=True")
        self.assertRegex(windows, r'hide_console="hide-early"')
        self.assertIsNone(re.search(r"console=False", windows))


if __name__ == "__main__":
    unittest.main()
