"""`/fs/artifact` must not hand out credentials that live inside an allowed project folder."""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api import protected_paths
from loro_api.config import ConfigManager
from loro_api.server import create_app


def call(app: Any, token: str, path: str) -> int:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": "/fs/artifact", "raw_path": b"/fs/artifact", "root_path": "", "server": ("127.0.0.1", 8765),
             "query_string": f"path={path}".encode(), "client": ("192.168.1.9", 1234),
             "headers": [(b"host", b"mac.local:8765"), (b"authorization", f"Bearer {token}".encode())]}
    asyncio.run(app(scope, receive, send))
    return int(next(m["status"] for m in sent if m["type"] == "http.response.start"))


class FsArtifactTests(unittest.TestCase):
    def test_a_project_file_opens_but_a_credential_inside_the_project_folder_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve() / "home"
            (home / "proy").mkdir(parents=True)
            (home / ".ssh").mkdir()
            (home / "proy" / "nota.md").write_text("hola", encoding="utf-8")
            (home / "privado.txt").write_text("notas personales", encoding="utf-8")
            (home / ".ssh" / "id_ed25519").write_text("clave privada", encoding="utf-8")
            with (mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}),
                  mock.patch.object(protected_paths, "_extra", []), mock.patch.object(protected_paths, "_allowed", [])):
                cfg = ConfigManager(Path(tmp) / "datos")
                cfg.config.api_token = "t" * 40
                cfg.config.projects_dirs = [str(home)]  # the usual setup: the whole home as projects folder
                cfg.config.default_workdir = str(home / "proy")  # the opened project
                app = create_app(cfg_mgr=cfg)
                self.assertEqual(call(app, "t" * 40, str(home / "proy" / "nota.md")), 200)
                self.assertEqual(call(app, "t" * 40, str(home / ".ssh" / "id_ed25519")), 403)  # before: 200, the key
                # REV-023: a file of the personal folder outside any opened project is not handed out either.
                self.assertEqual(call(app, "t" * 40, str(home / "privado.txt")), 403)
                cfg.config.default_workdir = str(home)  # the default out of the box
                self.assertEqual(call(app, "t" * 40, str(home / "privado.txt")), 403)


if __name__ == "__main__":
    unittest.main()
