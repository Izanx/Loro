"""SEG-02 and SEG-07: who gets the key, and a flood of guesses that must not lock the owner out."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.devices import create_local_ticket
from loro_api.server import create_app

LOCAL = {"ip": "127.0.0.1", "headers": {"host": "127.0.0.1:8775"}}


class OwnerSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        self.app = create_app(cfg_mgr=self.cfg)

    def login(self, token: str) -> tuple[int, str]:
        status, _, headers = request(self.app, "POST", "/auth/session", body={"token": token}, **LOCAL)
        return status, headers.get("set-cookie", "").split(";")[0]

    def test_the_key_is_not_given_to_whoever_just_asks(self) -> None:
        status, body, _ = request(self.app, "GET", "/api/setup/state", **LOCAL)
        self.assertEqual(status, 200)
        self.assertNotIn(self.cfg.config.api_token, str(body))

    def test_the_ticket_of_the_tray_opens_one_owner_session(self) -> None:
        ticket = create_local_ticket()
        status, cookie = self.login(ticket)
        self.assertEqual(status, 200)
        _, body, _ = request(self.app, "GET", "/api/setup/state", cookie=cookie, **LOCAL)
        self.assertEqual(body["api_token"], self.cfg.config.api_token)
        self.assertEqual(self.login(ticket)[0], 401)

    def test_the_owner_chooses_how_often_to_back_up(self) -> None:
        key = self.cfg.config.api_token
        status, body, _ = request(self.app, "POST", "/api/setup/config", token=key, body={"backup_every_hours": 168}, **LOCAL)
        self.assertEqual((status, body["config"]["backup_every_hours"], body["api_token"]), (200, 168, key))
        self.assertEqual(ConfigManager(self.cfg.data_dir).config.backup_every_hours, 168)

    def test_a_ticket_is_useless_from_another_computer(self) -> None:
        status, _, _ = request(self.app, "POST", "/auth/session", body={"token": create_local_ticket()})
        self.assertEqual(status, 401)

    def test_a_flood_of_guesses_does_not_lock_the_owner_out(self) -> None:
        for i in range(205):
            request(self.app, "GET", "/status", token="mala", ip=f"198.51.100.{i % 250}")
        status, _, _ = request(self.app, "GET", "/status", token=self.cfg.config.api_token, ip="192.168.1.50")
        self.assertEqual(status, 200)
        status, _, _ = request(self.app, "POST", "/pair", body={"code": "x"}, ip="198.51.100.9")
        self.assertEqual(status, 429)


if __name__ == "__main__":
    unittest.main()
