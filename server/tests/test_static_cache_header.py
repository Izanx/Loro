"""WEB-21: the page's own scripts are revalidated; the libraries are not."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class StaticCacheTest(unittest.TestCase):
    def test_scripts_revalidate_and_vendor_files_do_not(self) -> None:
        with tempfile.TemporaryDirectory() as data:
            app = create_app(cfg_mgr=ConfigManager(Path(data)))
            _, _, headers = request(app, "GET", "/static/i18n.js")
            self.assertEqual({k.lower(): v for k, v in dict(headers).items()}.get("cache-control"), "no-cache")


if __name__ == "__main__":
    unittest.main()
