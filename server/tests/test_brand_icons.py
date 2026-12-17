"""The app icons come from scripts/brand_icons.py: the files in the repo must match what it generates."""

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("brand_icons", REPO / "scripts" / "brand_icons.py")
assert SPEC and SPEC.loader
brand_icons = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(brand_icons)


class BrandIconTests(unittest.TestCase):
    def test_the_android_background_is_the_generated_one(self) -> None:
        current = (REPO / "app/src/main/res/drawable/ic_launcher_background.xml").read_text(encoding="utf-8")
        self.assertEqual(current, brand_icons.android_background())

    def test_the_reference_background_is_the_generated_one(self) -> None:
        current = (REPO / "branding/loro-fondo.svg").read_text(encoding="utf-8")
        self.assertEqual(current, brand_icons.background_svg() + "\n")

    def test_the_texture_is_soft_and_always_the_same(self) -> None:
        points, edges = brand_icons.network()
        self.assertEqual((len(points), points), (34, brand_icons.network()[0]))
        self.assertTrue(edges)
        self.assertLessEqual(brand_icons.LINE_OPACITY, 0.2)
        self.assertLessEqual(brand_icons.DOT_OPACITY, 0.3)

    def test_the_menu_bar_icon_is_not_generated_here(self) -> None:
        source = (REPO / "scripts/brand_icons.py").read_text(encoding="utf-8")
        self.assertNotIn("tray.py", source.split('"""', 2)[2])


if __name__ == "__main__":
    unittest.main()
