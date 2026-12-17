"""WEB-12: the pages load no style or font from Google; the icon font is served from /static."""

import unittest
from pathlib import Path

from loro_api.middleware import CSP

WEB = Path(__file__).resolve().parents[1] / "loro_api" / "web"


class NoGoogleFontsTests(unittest.TestCase):
    def test_pages_do_not_link_google(self) -> None:
        for page in ("chat.html", "setup.html", "welcome.html"):
            html = (WEB / page).read_text(encoding="utf-8")
            self.assertNotIn("googleapis", html, page)
            self.assertNotIn("gstatic", html, page)
            self.assertIn("/static/material-symbols.css", html, page)

    def test_the_icon_font_is_in_the_bundle_and_the_csp_does_not_allow_google(self) -> None:
        self.assertGreater((WEB / "static" / "fonts" / "material_symbols_outlined.woff2").stat().st_size, 100_000)
        self.assertNotIn("google", CSP)
        self.assertNotIn("gstatic", CSP)


if __name__ == "__main__":
    unittest.main()
