"""C-2: agents, the terminal, the folder picker and new folders only work where the owner opened a project."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from asgi_client import request

from loro_api import protected_paths
from loro_api.config import ConfigManager
from loro_api.server import create_app


class OpenedFoldersOnlyTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.home = root / "home"
        self.project = self.home / "proy"
        self.elsewhere = root / "otra"  # outside the personal folder and never opened
        for path in (self.project, self.home / ".ssh", self.elsewhere):
            path.mkdir(parents=True)
        patches = [mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}),
                   mock.patch.object(protected_paths, "_extra", []), mock.patch.object(protected_paths, "_allowed", [])]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.cfg.config.allow_remote_terminal = True
        self.app = create_app(cfg_mgr=self.cfg)
        self.master = self.cfg.config.api_token

    def code(self, method: str, url: str, body: object = None, token: str = "") -> int:
        return request(self.app, method, url, token=token or self.master, body=body)[0]

    def test_folder_picker_stays_in_the_personal_and_project_folders(self) -> None:
        self.assertEqual(self.code("GET", f"/fs/browse?path={quote(str(self.home))}"), 200)
        self.assertEqual(self.code("GET", f"/fs/browse?path={quote(str(self.elsewhere))}"), 403)
        self.assertEqual(self.code("GET", f"/fs/browse?path={quote(str(self.home / '.ssh'))}"), 403)
        self.assertEqual(self.code("POST", "/fs/folder", {"parent": str(self.home), "name": "nuevo"}), 200)
        self.assertEqual(self.code("POST", "/fs/folder", {"parent": str(self.elsewhere), "name": "nuevo"}), 403)

    def test_an_opened_project_outside_the_personal_folder_can_be_browsed(self) -> None:
        """The picker opens on the current project: one outside home must not leave it empty and stuck."""
        (self.elsewhere / "src").mkdir()
        (self.elsewhere / ".git").mkdir()
        self.assertEqual(self.code("POST", "/session", {"workdir": str(self.elsewhere)}), 200)
        status, body, _ = request(self.app, "GET", f"/fs/browse?path={quote(str(self.elsewhere))}", token=self.master)
        self.assertEqual(status, 200)
        self.assertEqual([d["name"] for d in body["dirs"]], ["src"])
        self.assertIsNone(body["parent_path"])  # never above the opened project
        self.assertEqual(self.code("GET", f"/fs/browse?path={quote(str(self.elsewhere / '.git'))}"), 403)
        self.assertEqual(self.code("GET", f"/fs/browse?path={quote(str(self.elsewhere.parent))}"), 403)
        self.assertEqual(self.code("POST", "/fs/folder", {"parent": str(self.elsewhere), "name": "nuevo"}), 200)

    def test_a_read_only_device_cannot_browse_the_disk(self) -> None:
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.master, body={"scope": "readonly"})
        _, issued, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": "invitado"})
        self.assertEqual(self.code("GET", "/fs/browse", token=issued["token"]), 403)

    def test_terminal_commands_only_in_an_opened_project(self) -> None:
        self.assertEqual(self.code("POST", "/terminal/exec", {"command": "true", "workdir": str(self.project)}), 200)
        self.assertEqual(self.code("POST", "/terminal/exec", {"command": "true", "workdir": str(self.elsewhere)}), 403)

    def test_a_chat_cannot_be_sent_to_a_folder_nobody_opened(self) -> None:
        self.assertEqual(self.code("POST", "/chat/stream", {"prompt": "hola", "workdir": str(self.elsewhere)}), 403)
        self.assertEqual(self.code("POST", "/chat/stream", {"prompt": "hola", "workdir": str(self.home / ".ssh")}), 403)
        self.assertEqual(self.code("POST", "/queue", {"prompt": "hola", "engine": "claude", "workdir": str(self.elsewhere)}), 403)

    def test_opening_credentials_or_the_disk_root_as_a_project_is_refused(self) -> None:
        self.assertEqual(self.code("POST", "/session", {"workdir": str(self.home / ".ssh")}), 403)
        self.assertEqual(self.code("POST", "/session", {"workdir": self.home.anchor}), 403)
        self.assertEqual(self.code("POST", "/session", {"workdir": str(self.elsewhere)}), 200)


if __name__ == "__main__":
    unittest.main()
