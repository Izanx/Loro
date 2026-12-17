"""The web files are served with the right type even when the computer's own list (the Windows registry) says otherwise."""

from __future__ import annotations

import mimetypes
import unittest


class StaticMimeTypesTests(unittest.TestCase):
    def test_scripts_and_styles_have_their_type_even_if_the_system_says_text_plain(self) -> None:
        mimetypes.add_type("text/plain", ".js")  # what some Windows machines hold for .js
        mimetypes.add_type("text/plain", ".css")
        from loro_api import server
        server.register_static_types()
        self.assertEqual(mimetypes.guess_type("app.js")[0], "text/javascript")
        self.assertEqual(mimetypes.guess_type("style.css")[0], "text/css")
        self.assertEqual(mimetypes.guess_type("manifest.webmanifest")[0], "application/manifest+json")


if __name__ == "__main__":
    unittest.main()
