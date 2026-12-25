"""The owner's panel warns when requests come through a proxy or tunnel and «Behind a proxy or a tunnel» is off."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api import middleware
from loro_api.config import ConfigManager
from loro_api.server import create_app

HERE = "127.0.0.1"
LOCAL = {"host": "127.0.0.1:8765"}


class ProxyHintTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.app = create_app(cfg_mgr=self.cfg)
        middleware._proxy_hint = None
        self.addCleanup(setattr, middleware, "_proxy_hint", None)
        self.addCleanup(setattr, middleware, "_behind_proxy", False)

    def hint(self) -> object:
        status, payload, _ = request(self.app, "GET", "/api/setup/state", ip=HERE, headers=LOCAL)
        self.assertEqual(status, 200)
        return payload["proxy_hint"]

    def visit(self, headers: dict[str, str], ip: str = HERE, method: str = "GET", path: str = "/health") -> None:
        request(self.app, method, path, ip=ip, headers={**LOCAL, **headers})

    def test_a_plain_visit_on_this_computer_raises_nothing(self) -> None:
        self.visit({})
        self.assertIsNone(self.hint())

    def test_a_tunnel_header_raises_the_hint(self) -> None:
        for header in ("x-forwarded-for", "cf-connecting-ip", "x-forwarded-proto", "via"):
            middleware._proxy_hint = None
            self.visit({header: "203.0.113.7"})
            self.assertEqual((self.hint() or {}).get("why"), header, header)

    def test_a_proxy_that_only_adds_the_scheme_is_not_this_computer(self) -> None:
        scope = {"type": "http", "client": (HERE, 5000), "headers": [(b"host", b"127.0.0.1:8765"), (b"x-forwarded-proto", b"https")]}
        self.assertFalse(middleware.is_direct_local_scope(scope))

    def test_a_proxy_that_hides_everything_shows_itself_through_the_public_origin(self) -> None:
        self.cfg.update({"public_url": "https://loro.example.com"})
        self.visit({"origin": "https://loro.example.com"}, method="POST", path="/auth/session")
        self.assertEqual((self.hint() or {}).get("why"), "origin")

    def test_a_hostile_page_cannot_raise_a_false_alarm(self) -> None:
        self.cfg.update({"public_url": "https://loro.example.com"})
        self.visit({"origin": "https://evil.example"}, method="POST", path="/auth/session")
        self.assertIsNone(self.hint())

    def test_requests_from_other_computers_do_not_count(self) -> None:
        self.visit({"x-forwarded-for": "198.51.100.1"}, ip="203.0.113.7")
        self.assertIsNone(self.hint())

    def test_with_the_setting_on_there_is_nothing_to_warn_about(self) -> None:
        self.visit({"x-forwarded-for": "203.0.113.7"})
        self.assertIsNotNone(self.hint())
        self.cfg.update({"behind_proxy": True})
        status, payload, _ = request(self.app, "GET", "/api/setup/state", token=self.cfg.config.api_token, ip=HERE, headers=LOCAL)
        self.assertEqual((status, payload["proxy_hint"]), (200, None))


if __name__ == "__main__":
    unittest.main()
