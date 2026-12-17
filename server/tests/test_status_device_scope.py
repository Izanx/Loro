"""A client learns from /status whether its device is read-only, so it does not try to open a socket or send."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.devices import DeviceStore
from loro_api.server import create_app


class DeviceScopeTests(unittest.TestCase):
    def test_status_says_what_the_device_may_do(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            store = DeviceStore(cfg.data_dir / "devices.json")
            tokens = {}
            for scope in ("readonly", "full"):
                code = store.create_pairing_code(scope=scope)["code"]
                tokens[scope] = store.exchange_pairing_code(code, name=scope)["token"]
            for scope, token in tokens.items():
                status, data, _ = request(app, "GET", "/status", token=token)
                self.assertEqual((status, data["device_scope"]), (200, scope))
            status, data, _ = request(app, "GET", "/status", token=cfg.config.api_token)
            self.assertEqual((status, data["device_scope"]), (200, "master"))
            # and the read-only one is still refused a socket and a write, as the client expects
            self.assertEqual(request(app, "POST", "/chat/cancel", token=tokens["readonly"], body={})[0], 403)


if __name__ == "__main__":
    unittest.main()
