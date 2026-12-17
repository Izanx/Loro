"""Who can do what, checked against the real application."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request, websocket_rejected

from loro_api.config import ConfigManager
from loro_api.server import create_app


class AccessTestCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = ConfigManager(Path(folder.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.master = self.cfg.config.api_token

    def pair(self, scope: str = "full", name: str = "movil") -> tuple[str, str]:
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.master, body={"scope": scope})
        status, issued, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": name})
        self.assertEqual(status, 200, issued)
        return issued["token"], issued["device_id"]

    def login(self, token: str) -> str:
        status, _, headers = request(self.app, "POST", "/auth/session", body={"token": token})
        self.assertEqual(status, 200)
        return headers["set-cookie"].split(";")[0]

    def code(self, method: str, url: str, **kwargs: object) -> int:
        return request(self.app, method, url, **kwargs)[0]  # type: ignore[arg-type]


class AuthenticationTests(AccessTestCase):
    def test_nothing_is_served_without_a_valid_key(self) -> None:
        for url in ("/status", "/conversations", "/knowledge", "/mcp/config", "/updates", "/fs/artifact?path=/etc/hosts",
                    "/devices", "/api/setup/state"):
            self.assertEqual(self.code("GET", url), 401, url)
            self.assertEqual(self.code("GET", url, token="no-es"), 401, url)

    def test_login_cookie_is_httponly_and_works(self) -> None:
        _, _, headers = request(self.app, "POST", "/auth/session", body={"token": self.master})
        cookie = headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertNotIn(self.master, headers["set-cookie"])
        self.assertEqual(self.code("GET", "/knowledge", cookie=headers["set-cookie"].split(";")[0]), 200)

    def test_logout_ends_the_session(self) -> None:
        cookie = self.login(self.master)
        self.assertEqual(self.code("POST", "/auth/logout", cookie=cookie), 200)
        self.assertEqual(self.code("GET", "/knowledge", cookie=cookie), 401)

    def test_guessing_is_limited_and_spoofed_headers_do_not_reset_it(self) -> None:
        for attempt in range(20):
            self.code("POST", "/auth/session", body={"token": "x"}, headers={"x-forwarded-for": f"10.0.0.{attempt}"})
        self.assertEqual(self.code("POST", "/auth/session", body={"token": self.master}), 429)
        self.assertEqual(self.code("POST", "/auth/session", body={"token": self.master}, ip="198.51.100.9"), 200)

    def test_another_site_cannot_open_the_chat_socket(self) -> None:
        self.assertTrue(websocket_rejected(self.app, "/ws/chat", token=self.master, origin="https://malo.example"))


class PairingTests(AccessTestCase):
    def test_a_code_works_once(self) -> None:
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.master, body={})
        self.assertEqual(self.code("POST", "/pair", body={"code": code["code"].lower()}), 200)
        self.assertEqual(self.code("POST", "/pair", body={"code": code["code"]}), 401)
        self.assertEqual(self.code("POST", "/pair", body={"code": "00000000"}), 401)

    def test_a_paired_device_cannot_manage_the_server(self) -> None:
        token, device = self.pair()
        for method, url in (("GET", "/devices"), ("POST", "/pair/code"), ("DELETE", f"/devices/{device}"),
                            ("POST", "/api/setup/token/regenerate"), ("POST", "/api/setup/config"),
                            ("GET", "/api/setup/state"), ("POST", "/api/setup/restart")):
            self.assertEqual(self.code(method, url, token=token, body={}), 403, url)
        self.assertEqual(self.code("GET", "/knowledge", token=token), 200)

    def test_revoking_a_device_ends_its_token_and_sessions(self) -> None:
        token, device = self.pair()
        cookie = self.login(token)
        self.assertEqual(self.code("DELETE", f"/devices/{device}", token=self.master), 200)
        self.assertEqual(self.code("GET", "/knowledge", token=token), 401)
        self.assertEqual(self.code("GET", "/knowledge", cookie=cookie), 401)

    def test_regenerating_the_key_closes_the_sessions_opened_with_it(self) -> None:
        owner_cookie = self.login(self.master)
        token, _ = self.pair()
        device_cookie = self.login(token)
        self.assertEqual(self.code("POST", "/api/setup/token/regenerate", token=self.master, body={}), 200)
        self.assertEqual(self.code("GET", "/knowledge", token=self.master), 401)
        self.assertEqual(self.code("GET", "/knowledge", cookie=owner_cookie), 401)
        # By default the phones are expelled too (SEG-05): their key and their sessions stop working.
        self.assertEqual(self.code("GET", "/knowledge", token=token), 401)
        self.assertEqual(self.code("GET", "/knowledge", cookie=device_cookie), 401)

    def test_regenerating_without_expelling_keeps_paired_devices(self) -> None:
        token, _ = self.pair()
        self.assertEqual(self.code("POST", "/api/setup/token/regenerate", token=self.master,
                                   body={"expel_devices": False}), 200)
        self.assertEqual(self.code("GET", "/knowledge", token=token), 200)


class ReadOnlyDeviceTests(AccessTestCase):
    def test_a_read_only_device_cannot_change_anything(self) -> None:
        token, _ = self.pair("readonly")
        self.assertEqual(self.code("GET", "/knowledge", token=token), 200)
        for method, url in (("POST", "/session"), ("POST", "/chat/cancel"), ("PUT", "/mcp/config"),
                            ("PUT", "/updates"), ("POST", "/updates/engines/claude"), ("POST", "/projects/add"),
                            ("POST", "/knowledge/memories"), ("DELETE", "/conversations/abc"),
                            ("GET", "/terminal/sessions?project=/tmp")):
            self.assertEqual(self.code(method, url, token=token, body={}), 403, url)
        self.assertTrue(websocket_rejected(self.app, "/ws/chat", token=token))
        self.assertTrue(websocket_rejected(self.app, "/ws/terminal", token=token))


class TerminalSwitchTests(AccessTestCase):
    def test_every_terminal_route_is_closed_while_the_terminal_is_off(self) -> None:
        self.assertFalse(self.cfg.config.allow_remote_terminal)
        q = "project=/tmp"
        body = {"project": "/tmp", "name": "x", "command": "id", "text": "id\r", "columns": 80, "rows": 24}
        for method, url in (("GET", f"/terminal/profiles?{q}"), ("POST", "/terminal/profiles"),
                            ("DELETE", f"/terminal/profiles?{q}&name=x"), ("GET", f"/terminal/sessions?{q}"),
                            ("POST", "/terminal/sessions"), ("GET", f"/terminal/sessions/abc?{q}"),
                            ("POST", "/terminal/sessions/abc/input"), ("POST", "/terminal/sessions/abc/resize"),
                            ("DELETE", f"/terminal/sessions/abc?{q}"), ("POST", "/terminal/exec")):
            status = self.code(method, url, token=self.master, body=body)
            self.assertEqual(status, 403, f"{method} {url} -> {status}")

    def test_public_dict_strips_token(self) -> None:
        cfg = self.cfg.config
        self.assertNotIn("api_token", cfg.to_public_dict())
        self.assertIsInstance(cfg.api_token, str)
        self.assertGreater(len(cfg.api_token), 10)


if __name__ == "__main__":
    unittest.main()
