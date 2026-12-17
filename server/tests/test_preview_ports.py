"""The ports previewed in a project are offered again, newest first (task 36)."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api import preview
from loro_api.config import ConfigManager
from loro_api.server import create_app


class PreviewPortTests(unittest.TestCase):
    def test_recent_first_without_repeats_and_per_project(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            history = preview.PortHistory(Path(folder) / "ports.json")
            for port in (3000, 5173, 3000):
                history.add("/a", port)
            self.assertEqual((history.of("/a"), history.of("/b")), ([3000, 5173], []))
            for port in range(8000, 8020):
                history.add("/a", port)
            self.assertEqual(len(history.of("/a")), preview.PORTS_KEPT)

    def test_the_list_needs_the_token(self) -> None:
        with tempfile.TemporaryDirectory() as data:
            app = create_app(cfg_mgr=ConfigManager(Path(data)))
            self.assertEqual(request(app, "GET", f"/preview-ports?project={data}")[0], 401)


if __name__ == "__main__":
    unittest.main()
