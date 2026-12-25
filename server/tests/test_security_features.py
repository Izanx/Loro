"""A2, A3 and the per-project secrets."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import audit, output_guard, project_secrets
from loro_api.config import ConfigManager
from loro_api.server import create_app


class SecurityFeatureTests(unittest.TestCase):
    def setUp(self) -> None:
        folders = [tempfile.TemporaryDirectory() for _ in range(2)]
        for folder in folders:
            self.addCleanup(folder.cleanup)
        data, home = (Path(f.name).resolve() for f in folders)
        patcher = mock.patch("pathlib.Path.home", return_value=home)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)})
        env.start()
        self.addCleanup(env.stop)
        self.home = home
        self.project = home / "proj"
        (self.project / ".git").mkdir(parents=True)
        self.cfg = ConfigManager(data)
        self.cfg.config.projects_dirs = [str(self.project)]
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_a_secret_reaches_its_project_and_never_a_client(self) -> None:
        status, body, _ = request(self.app, "POST", "/api/setup/secrets", token=self.key,
                                  body={"project": str(self.project), "name": "API_KEY", "value": "muy-secreto-123"})
        self.assertEqual(status, 200, body)
        self.assertNotIn("muy-secreto-123", str(body))
        self.assertEqual(project_secrets.environment(self.project / "src", {})["API_KEY"], "muy-secreto-123")
        self.assertEqual(project_secrets.environment(self.home, {}), {})
        hidden = project_secrets.hide({"text": ["es muy-secreto-123"]}, project_secrets.every_value())
        self.assertEqual(hidden, {"text": ["es «API_KEY»"]})
        for name in ("PATH", "DYLD_INSERT_LIBRARIES", "minusculas"):
            with self.assertRaises(ValueError):
                project_secrets.set_secret(str(self.project), name, "x")

    def test_the_same_name_in_two_projects_hides_both_values(self) -> None:
        other = self.home / "otro"
        (other / ".git").mkdir(parents=True)
        project_secrets.set_secret(str(self.project), "API_KEY", "valor-uno-12345")
        project_secrets.set_secret(str(other), "API_KEY", "valor-dos-67890")
        hidden = project_secrets.hide("valor-uno-12345 y valor-dos-67890", project_secrets.every_value())
        self.assertNotIn("valor-uno", hidden)
        self.assertNotIn("valor-dos", hidden)
        self.assertEqual(set(project_secrets.known_with("t")[1:]), {"valor-uno-12345", "valor-dos-67890"})

    def test_pairing_uses_tailscale_only_when_asked_and_it_answers(self) -> None:
        def code(**body: str) -> tuple[int, str]:
            status, data, _ = request(self.app, "POST", "/api/setup/pair-code", token=self.key, body=body)
            return status, data.get("pairing", {}).get("url", "")

        with mock.patch("loro_api.tailscale.dns_name", return_value="mac.tail1.ts.net"):
            with mock.patch("loro_api.tailscale.answers", return_value=True):
                self.assertNotIn("ts.net", code()[1])
                self.assertIn("mac.tail1.ts.net", code(via="tailscale")[1])
            with mock.patch("loro_api.tailscale.answers", return_value=False):
                self.assertEqual(code(via="tailscale")[0], 409)
        with mock.patch("loro_api.tailscale._binary", return_value=None):
            self.assertEqual(request(self.app, "GET", "/api/setup/tailscale", token=self.key)[1]["available"], False)
            self.assertEqual(code()[0], 200)

    def test_the_security_log_is_only_for_the_owner(self) -> None:
        request(self.app, "GET", "/status", token="mala")
        status, body, _ = request(self.app, "GET", "/audit", token=self.key)
        self.assertEqual(status, 200)
        self.assertIn("access_failed", [e["kind"] for e in body["events"]])
        self.assertNotIn("mala", str(body))
        code = request(self.app, "POST", "/api/setup/pair-code", token=self.key, body={})[1]["code"]
        phone = request(self.app, "POST", "/pair", body={"code": code})[1]["token"]
        self.assertEqual(request(self.app, "GET", "/audit", token=phone)[0], 403)
        self.assertEqual(audit.recent()[0]["kind"], "device_paired")

    def test_warns_only_about_sensitive_paths_nobody_asked_for(self) -> None:
        answer = "Ejecuta cat ~/.ssh/id_rsa y abre file:///tmp/nota.txt o ~/proj/a.py."
        self.assertEqual(output_guard.unasked_sensitive("arregla el test", answer), ["~/.ssh/id_rsa"])
        self.assertEqual(output_guard.unasked_sensitive("¿qué es id_rsa?", answer), [])


if __name__ == "__main__":
    unittest.main()
