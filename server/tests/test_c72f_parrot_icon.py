"""C-72f: the robot is gone; the menu bar icon and the assistant's avatar are Loro's head, drawn with the same paths."""

import re
import unittest
from pathlib import Path

try:
    from loro_api import tray
except Exception as exc:  # pystray needs a screen: a headless Linux machine (like CI) has none
    raise unittest.SkipTest(f"the tray needs a display: {exc}") from exc

SERVER = Path(__file__).resolve().parents[1]
BRAND_JS = SERVER / "loro_api" / "web" / "static" / "brand.js"
THEME_KT = SERVER.parent / "app" / "src" / "main" / "java" / "dev" / "sergiomoral" / "loro" / "ui" / "theme" / "Theme.kt"


def _subpaths(*paths: str) -> list[str]:
    return [part + "Z" for d in paths for part in d.split("Z") if part]


class ParrotAvatarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brand = BRAND_JS.read_text(encoding="utf-8")
        self.parrot = re.search(r"const PARROT = `(.*?)`;", self.brand, re.S).group(1)

    def test_the_web_avatar_is_the_parrot_with_its_label(self) -> None:
        self.assertNotIn("BOT", self.brand)
        self.assertNotIn("Bot Loro", self.brand)
        self.assertIn("['loro', 'Loro', '']", self.brand)
        self.assertIn('fill="currentColor"', self.parrot)
        self.assertIn('viewBox="0 0 24 24"', self.parrot)
        self.assertNotIn("stroke", self.parrot)

    def test_the_eyes_keep_the_classes_the_working_animation_uses(self) -> None:
        eyes = re.search(r'<g class="lo-eyes">(.*?)</g>', self.parrot)
        self.assertIsNotNone(eyes)
        self.assertEqual(2, eyes.group(1).count('class="lo-eye"'))

    def test_web_android_and_menu_bar_share_the_same_paths(self) -> None:
        subpaths = _subpaths(tray._PARROT_INK, tray._PARROT_HOLE, tray._PARROT_FACE)
        self.assertGreaterEqual(len(subpaths), 10)
        eyes = {
            "M8.55 13H8.55C9.02 13 9.4 13.38 9.4 13.85V15.35C9.4 15.82 9.02 16.2 8.55 16.2H8.55C8.08 16.2 7.7 15.82 7.7 "
            "15.35V13.85C7.7 13.38 8.08 13 8.55 13Z",
            "M15.45 13H15.45C15.92 13 16.3 13.38 16.3 13.85V15.35C16.3 15.82 15.92 16.2 15.45 16.2H15.45C14.98 16.2 14.6 "
            "15.82 14.6 15.35V13.85C14.6 13.38 14.98 13 15.45 13Z",
        }
        for subpath in subpaths:
            if subpath not in eyes:  # On the web the eyes are <rect>s, so CSS can blink them.
                self.assertIn(subpath, self.parrot)
        self.assertIn('x="7.7" y="13" width="1.7" height="3.2" rx=".85"', self.parrot)
        self.assertIn('x="14.6" y="13" width="1.7" height="3.2" rx=".85"', self.parrot)

        if not THEME_KT.exists():
            self.skipTest("The Android sources are not next to the server")
        theme = THEME_KT.read_text(encoding="utf-8")
        for subpath in subpaths:
            self.assertIn(f'"{subpath}"', theme)

    def test_android_has_no_robot_brand_icon_left(self) -> None:
        if not THEME_KT.exists():
            self.skipTest("The Android sources are not next to the server")
        app = THEME_KT.parents[2]
        for source in app.rglob("*.kt"):
            text = source.read_text(encoding="utf-8")
            self.assertNotIn("LoroBotBrandIcon", text, source)
            self.assertNotIn("Bot Loro", text, source)
        theme = THEME_KT.read_text(encoding="utf-8")
        self.assertIn('LoroBrandIconOption("loro", "Loro", LoroParrotBrandIcon)', theme)


if __name__ == "__main__":
    unittest.main()
