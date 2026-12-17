"""C-25: the web pages come from one table (REV-006) and the online voices follow the language (REV-014)."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class PagesAndVoicesTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = ConfigManager(Path(folder.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_every_page_and_file_of_the_web_app_is_served_with_its_type(self) -> None:
        expected = {
            "/": "text/html", "/app": "text/html", "/chat": "text/html", "/setup": "text/html", "/ui": "text/html",
            "/welcome": "text/html", "/manifest.webmanifest": "application/manifest+json",
            "/sw.js": "application/javascript", "/icon-192.png": "image/png", "/icon-512.png": "image/png",
        }
        for path, kind in expected.items():
            status, _, headers = request(self.app, "GET", path, token=self.key)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers.get("content-type", "").startswith(kind), (path, headers.get("content-type")))

    def test_online_voices_only_of_the_language_in_use(self) -> None:
        for lang, prefix, other in (("es", "es-", "en-"), ("en", "en-", "es-")):
            status, body, _ = request(self.app, "GET", "/tts/voices", token=self.key, headers={"x-loro-lang": lang})
            self.assertEqual(status, 200)
            ids = [v["id"] for v in body["voices"] if not v["id"].startswith("local:")]
            self.assertTrue(ids)
            self.assertTrue(all(i.startswith(prefix) for i in ids), ids)
            self.assertFalse(any(i.startswith(other) for i in ids))


if __name__ == "__main__":
    unittest.main()
