"""SEC-13: la dirección del webhook de avisos solo se entrega a quien tiene la clave."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app

LOCAL = {"host": "127.0.0.1:8765"}
WEBHOOK = "https://ntfy.sh/loro-secreto-1234"


class SetupStateWebhookTest(unittest.TestCase):
    def test_only_the_owner_sees_the_webhook_address(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            cfg.update({"notify_webhook_url": WEBHOOK})
            app = create_app(cfg_mgr=cfg)
            status, anonymous, _ = request(app, "GET", "/api/setup/state", ip="127.0.0.1", headers=LOCAL)
            self.assertEqual(status, 200)
            self.assertEqual(anonymous["config"]["notify_webhook_url"], "")
            self.assertTrue(anonymous["config"]["notify_webhook_hidden"])
            self.assertNotIn("loro-secreto", str(anonymous))
            _, owner, _ = request(app, "GET", "/api/setup/state", token=cfg.config.api_token)
            self.assertEqual(owner["config"]["notify_webhook_url"], WEBHOOK)

    def test_nothing_is_marked_hidden_when_there_is_no_webhook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(cfg_mgr=ConfigManager(Path(tmp)))
            _, anonymous, _ = request(app, "GET", "/api/setup/state", ip="127.0.0.1", headers=LOCAL)
            self.assertFalse(anonymous["config"]["notify_webhook_hidden"])


class SetupStateFallbackTest(unittest.TestCase):
    def test_the_setup_state_says_when_the_server_fell_back_to_this_computer(self) -> None:
        from loro_api import tls

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(cfg_mgr=ConfigManager(Path(tmp)))
            try:
                tls.listen_host("0.0.0.0", "self_signed", None)
                self.assertTrue(request(app, "GET", "/api/setup/state", ip="127.0.0.1", headers=LOCAL)[1]["tls_fallback"])
            finally:
                tls.listen_host("0.0.0.0", "off", None)  # leaves the module as found
            self.assertFalse(request(app, "GET", "/api/setup/state", ip="127.0.0.1", headers=LOCAL)[1]["tls_fallback"])


if __name__ == "__main__":
    unittest.main()
