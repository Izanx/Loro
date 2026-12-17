"""C-6 (REV-002, REV-009): the security log records what really happened, after the checks, and nothing else."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api import audit
from loro_api.config import ConfigManager
from loro_api.server import create_app


def kinds_and_details() -> list[tuple[str, str]]:
    return [(e["kind"], e["detail"]) for e in reversed(audit.recent(1000))]


class SecurityLogAfterCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def pair_phone(self) -> tuple[str, str]:
        """A paired phone: returns (device_id, token)."""
        code = request(self.app, "POST", "/api/setup/pair-code", token=self.key, body={})[1]["code"]
        status, issued, _ = request(self.app, "POST", "/pair", body={"code": code, "name": "Móvil"})
        self.assertEqual(status, 200, issued)
        devices = request(self.app, "GET", "/api/setup/devices", token=self.key)[1]["devices"]
        return next(d["id"] for d in devices if d.get("name") == "Móvil"), issued["token"]

    def test_revoking_an_invented_device_leaves_no_false_entry(self) -> None:
        self.assertEqual(request(self.app, "DELETE", "/devices/no-existe", token=self.key)[0], 404)
        self.assertNotIn("device_revoked", [k for k, _ in kinds_and_details()])

    def test_revoking_a_real_device_is_recorded_once_it_is_revoked(self) -> None:
        device_id, _ = self.pair_phone()
        self.assertEqual(request(self.app, "DELETE", f"/devices/{device_id}", token=self.key)[0], 200)
        self.assertIn(("device_revoked", device_id), kinds_and_details())

    def test_signing_out_leaves_a_trace(self) -> None:
        status, _, headers = request(self.app, "POST", "/auth/session", token=self.key, body={"token": self.key})
        self.assertEqual(status, 200)
        sid = headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
        self.assertEqual(request(self.app, "POST", "/auth/logout", token=self.key, cookie=f"loro_session={sid}")[0], 200)
        self.assertIn("web_logout", [k for k, _ in kinds_and_details()])

    def test_closing_every_session_leaves_a_trace_with_the_count(self) -> None:
        self.assertEqual(request(self.app, "POST", "/devices/logout-all", token=self.key)[0], 200)
        self.assertIn(("sessions_closed", "0 sesiones"), kinds_and_details())

    def test_a_rejected_settings_change_leaves_no_entry(self) -> None:
        # 400: an invalid notice address is refused before anything changes
        status, _, _ = request(self.app, "POST", "/api/setup/config", token=self.key,
                               body={"notify_webhook_url": "ftp://no-vale"})
        self.assertEqual(status, 400)
        # 403: engines can only be changed from the computer itself (this request comes from another address)
        status, _, _ = request(self.app, "POST", "/api/setup/config", token=self.key, body={"engines": {}}, ip="203.0.113.7")
        self.assertEqual(status, 403)
        self.assertNotIn("settings_changed", [k for k, _ in kinds_and_details()])
        self.assertNotIn("remote_terminal_enabled", [k for k, _ in kinds_and_details()])

    def test_an_applied_settings_change_is_recorded(self) -> None:
        status, _, _ = request(self.app, "POST", "/api/setup/config", token=self.key, body={"notify_webhook_url": ""})
        self.assertEqual(status, 200)
        self.assertIn(("settings_changed", "notify_webhook_url"), kinds_and_details())


if __name__ == "__main__":
    unittest.main()
