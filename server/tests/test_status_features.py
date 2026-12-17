"""/status tells a client what this server can do (CAL-05)."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import API_LEVEL, SERVER_FEATURES, create_app


class StatusFeaturesTests(unittest.TestCase):
    def test_status_reports_level_and_features(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        app = create_app(cfg_mgr=cfg)
        status, data, _ = request(app, "GET", "/status", token=cfg.config.api_token)
        self.assertEqual(status, 200)
        self.assertEqual(data["api_level"], API_LEVEL)
        self.assertEqual(data["features"], list(SERVER_FEATURES))
        self.assertIn("client_message_id", data["features"])

    def test_status_lists_orchestrations_with_background_delegations(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        app = create_app(cfg_mgr=cfg)
        _, data, _ = request(app, "GET", "/status", token=cfg.config.api_token)
        self.assertEqual(data["background"], [])
        app.state.background_jobs["orq-1"] = [object()]
        _, data, _ = request(app, "GET", "/status", token=cfg.config.api_token)
        self.assertEqual(data["background"], ["orq-1"])


if __name__ == "__main__":
    unittest.main()
