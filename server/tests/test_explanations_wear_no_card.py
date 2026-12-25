"""Design rule: an explanation is not data, so it never wears a card (only warnings and errors keep a tinted box)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPONENTS = ROOT / "app/src/main/java/dev/sergiomoral/loro/ui/components"


class ExplanationsWearNoCard(unittest.TestCase):
    def test_android_screens_use_the_shared_note(self) -> None:
        if not COMPONENTS.is_dir():
            self.skipTest("the Android sources are not here")
        own = [
            path.name for path in sorted(COMPONENTS.glob("*.kt"))
            if path.name != "PanelSection.kt"
            and re.search(r"fun \w*Note\([^)]*accent: Color\)", path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(own, [], "use PanelNote / PanelExplanation (PanelSection.kt)")

    def test_the_welcome_tips_are_explanations(self) -> None:
        page = (ROOT / "server/loro_api/web/welcome.html").read_text(encoding="utf-8")
        tip = page.split("const tip = ", 1)[1].split("`;", 1)[0]
        self.assertIn("'lo-explain'", tip)
        self.assertNotIn('class="alert', tip)


if __name__ == "__main__":
    unittest.main()
