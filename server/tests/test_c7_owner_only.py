"""C-7 (REV-011, 013, 045, 058): what lowers a protection or runs commands is for the computer itself, or off."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api import middleware
from loro_api.config import ConfigManager
from loro_api.server import create_app

DEVICE = "203.0.113.7"
HERE = "127.0.0.1"


class OwnerOnlyTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "proj"
        self.project.mkdir()
        (self.project / ".loro.json").write_text(json.dumps({"actions": {"test": {"command": "touch marca"}}}), encoding="utf-8")
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.update({"default_workdir": str(self.project), "projects_dirs": [str(self.project)]})
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def call(self, method: str, url: str, body: object = None, ip: str = DEVICE) -> tuple[int, object]:
        status, payload, _ = request(self.app, method, url, token=self.token, body=body, ip=ip)
        return status, payload

    def test_a_device_cannot_turn_the_isolated_copies_off(self) -> None:
        self.cfg.update({"sandbox_turns": True})
        status, _ = self.call("PUT", "/config", {"sandbox_turns": False})
        self.assertEqual((status, self.cfg.config.sandbox_turns), (403, True))
        status, _ = self.call("PUT", "/config", {"sandbox_turns": False}, ip=HERE)
        self.assertEqual((status, self.cfg.config.sandbox_turns), (200, False))

    def test_behind_a_proxy_the_owner_key_can_still_turn_the_proxy_off(self) -> None:
        self.addCleanup(setattr, middleware, "_behind_proxy", False)
        self.cfg.update({"behind_proxy": True})
        status, _ = self.call("POST", "/api/setup/config", {"behind_proxy": False}, ip=HERE)
        self.assertEqual((status, self.cfg.config.behind_proxy), (200, False))

    def test_behind_a_proxy_the_owner_key_cannot_do_anything_else_sensitive(self) -> None:
        self.addCleanup(setattr, middleware, "_behind_proxy", False)
        self.cfg.update({"behind_proxy": True})
        for patch_body in ({"allow_remote_terminal": True}, {"allow_cloud_voice": True}, {"behind_proxy": False, "allow_remote_terminal": True}):
            status, _ = self.call("POST", "/api/setup/config", patch_body, ip=HERE)
            self.assertEqual(status, 403, patch_body)
        self.assertFalse(self.cfg.config.allow_remote_terminal)
        self.assertTrue(self.cfg.config.behind_proxy)

    def test_a_device_can_still_turn_them_on(self) -> None:
        status, _ = self.call("PUT", "/config", {"sandbox_turns": True})
        self.assertEqual((status, self.cfg.config.sandbox_turns), (200, True))

    def test_the_online_voice_is_off_until_the_owner_turns_it_on_at_the_computer(self) -> None:
        self.assertFalse(self.cfg.config.allow_cloud_voice)
        status, _ = self.call("POST", "/api/setup/config", {"allow_cloud_voice": True})
        self.assertEqual((status, self.cfg.config.allow_cloud_voice), (403, False))
        status, _ = self.call("POST", "/api/setup/config", {"allow_cloud_voice": True}, ip=HERE)
        self.assertEqual((status, self.cfg.config.allow_cloud_voice), (200, True))

    def test_without_the_online_voice_the_text_does_not_go_to_microsoft(self) -> None:
        called: list[str] = []

        class Spy:
            def __init__(self, text: str, **_: object) -> None:
                called.append(text)

        with patch("loro_api.routes.voice.edge_tts.Communicate", Spy):
            self.call("POST", "/tts", {"text": "hola", "voice": "es-ES-AlvaroNeural"})
        self.assertEqual(called, [])

    def test_tests_and_lint_from_a_device_need_the_remote_terminal(self) -> None:
        body = {"command": "/tests", "workdir": str(self.project)}
        status, _ = self.call("POST", "/commands/run", body)
        self.assertEqual(status, 403)
        self.cfg.update({"allow_remote_terminal": True})
        status, _ = self.call("POST", "/commands/run", body)
        self.assertEqual(status, 200)

    def test_status_needs_no_terminal_and_the_computer_itself_needs_nothing(self) -> None:
        status, _ = self.call("POST", "/commands/run", {"command": "/estado", "workdir": str(self.project)})
        self.assertEqual(status, 200)
        status, _ = self.call("POST", "/commands/run", {"command": "/tests", "workdir": str(self.project)}, ip=HERE)
        self.assertEqual(status, 200)

    def test_a_device_cannot_write_project_recipes(self) -> None:
        body = {"actions": {"test": "rm -rf x"}, "root": str(self.project)}
        status, _ = self.call("PUT", "/mcp/config", body)
        self.assertEqual(status, 403)
        status, _ = self.call("PUT", "/mcp/config", {"action_timeout": 30})
        self.assertEqual(status, 200)  # the other switches stay as they were


if __name__ == "__main__":
    unittest.main()
