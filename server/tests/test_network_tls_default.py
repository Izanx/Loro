"""Opening the server to the network turns HTTPS on unless the owner asked for plain HTTP (SEG-03)."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class NetworkTlsDefaultTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(data_dir=Path(tmp.name))
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def save(self, body: dict) -> dict:
        status, data, _ = request(self.app, "POST", "/api/setup/config", token=self.token, body=body)
        self.assertEqual(status, 200, data)
        return data

    def test_opening_to_the_network_turns_https_on(self) -> None:
        self.assertEqual(self.cfg.config.tls_mode, "off")
        self.save({"host": "0.0.0.0"})
        self.assertEqual(self.cfg.config.tls_mode, "self_signed")

    def test_an_explicit_plain_http_choice_is_respected(self) -> None:
        self.save({"host": "0.0.0.0", "tls_mode": "off"})
        self.assertEqual(self.cfg.config.tls_mode, "off")

    def test_staying_on_this_computer_keeps_plain_http(self) -> None:
        self.save({"host": "127.0.0.1"})
        self.assertEqual(self.cfg.config.tls_mode, "off")


if __name__ == "__main__":
    unittest.main()
