"""The web session cookie carries the port: two Loro servers on 127.0.0.1 no longer overwrite each other's login."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.middleware import session_cookie, session_cookie_name
from loro_api.server import create_app


class SessionCookiePortTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = ConfigManager(Path(folder.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.token = self.cfg.config.api_token

    def login(self, host: str) -> tuple[str, str]:
        status, _, headers = request(self.app, "POST", "/auth/session", body={"token": self.token}, headers={"host": host})
        self.assertEqual(status, 200)
        name, _, sid = headers["set-cookie"].split(";")[0].partition("=")
        return name, sid

    def test_the_name_has_the_port(self) -> None:
        self.assertEqual(session_cookie_name("127.0.0.1:8775"), "loro_session_8775")
        self.assertEqual(session_cookie_name("127.0.0.1:8799"), "loro_session_8799")
        self.assertEqual(session_cookie_name("loro.example.net"), "loro_session")
        self.assertEqual(session_cookie_name("[::1]"), "loro_session")

    def test_login_sets_the_cookie_of_that_port(self) -> None:
        name, sid = self.login("127.0.0.1:8775")
        self.assertEqual(name, "loro_session_8775")
        self.assertEqual(request(self.app, "GET", "/knowledge", cookie=f"{name}={sid}", headers={"host": "127.0.0.1:8775"})[0], 200)

    def test_the_cookie_of_another_port_does_not_replace_ours(self) -> None:
        name, sid = self.login("127.0.0.1:8775")
        # The browser also holds the session of a test server on the same host, with another number in the name.
        cookie = f"loro_session_8799=sid-of-another-server; {name}={sid}"
        self.assertEqual(request(self.app, "GET", "/knowledge", cookie=cookie, headers={"host": "127.0.0.1:8775"})[0], 200)

    def test_a_session_without_port_still_works(self) -> None:
        _, sid = self.login("loro.local")
        self.assertEqual(session_cookie({"loro_session": sid}, "127.0.0.1:8775"), sid)
        self.assertEqual(request(self.app, "GET", "/knowledge", cookie=f"loro_session={sid}", headers={"host": "127.0.0.1:8775"})[0], 200)

    def test_logout_ends_the_session_of_that_port(self) -> None:
        name, sid = self.login("127.0.0.1:8775")
        host = {"host": "127.0.0.1:8775"}
        self.assertEqual(request(self.app, "POST", "/auth/logout", cookie=f"{name}={sid}", headers=host)[0], 200)
        self.assertEqual(request(self.app, "GET", "/knowledge", cookie=f"{name}={sid}", headers=host)[0], 401)


if __name__ == "__main__":
    unittest.main()
