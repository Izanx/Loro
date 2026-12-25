"""Design rule: every action button of the Android app carries an icon. A Loro button takes it from its label, so the label
must be in ButtonIcons.kt (or the button draws its own icon and passes `autoIcon = false`)."""
import re
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parents[2] / "app/src/main/java/dev/sergiomoral/loro/ui"
BUTTON = re.compile(r"LoroTextButton\((?:[^{}]|\{[^{}]*\})*\)\s*\{\s*Text\(([^\n]*)")
# A key of the terminal, not an action.
EXEMPT = {"Tab"}


class AndroidButtonsHaveIcons(unittest.TestCase):
    def test_every_label_has_its_icon(self) -> None:
        if not UI.is_dir():
            self.skipTest("the Android sources are not here")
        icons = set(re.findall(r'"([^"]+)" to Icons', (UI / "components/ButtonIcons.kt").read_text(encoding="utf-8")))
        missing = {}
        for path in sorted(UI.rglob("*.kt")):
            for button in BUTTON.finditer(path.read_text(encoding="utf-8")):
                if "autoIcon = false" in button.group(0):
                    continue
                labels = re.match(r'(?:if \([^"]*\) )?"([^"$]+)"(?: else "([^"$]+)")?', button.group(1))
                for label in (labels.groups() if labels else ()):
                    if label and label not in icons and label not in EXEMPT:
                        missing[label] = path.name
        self.assertEqual(missing, {}, "add the label to ButtonIcons.kt")
