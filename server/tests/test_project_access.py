"""PUB84-12: which folders a request may work in (`ProjectAccess`): opened projects only, never the home, a drive root or secrets."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from loro_api.config import ConfigManager
from loro_api.project_access import ProjectAccess
from loro_api.session_store import SessionStore


class _NoProjectUse:
    def touch(self, path: str) -> None:
        pass


class ProjectAccessTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        patch = mock.patch("pathlib.Path.home", return_value=self.home)
        patch.start()
        self.addCleanup(patch.stop)
        self.cfg = ConfigManager(self.root / "data")
        self.cfg.config.default_workdir = str(self.home)
        self.cfg.config.projects_dirs = []  # the defaults can sit above the temp folder (on Windows it is under the user's)
        self.access = ProjectAccess(self.cfg, SessionStore(self.cfg, _NoProjectUse()))  # type: ignore[arg-type]

    def check(self, folder: Path) -> int:
        try:
            asyncio.run(self.access.ensure_registered(folder))
        except HTTPException as error:
            return error.status_code
        return 200

    def test_a_folder_nobody_opened_is_refused(self) -> None:
        other = self.root / "elsewhere"
        other.mkdir()
        self.assertEqual(self.check(other), 403)

    def test_a_configured_projects_folder_allows_what_is_inside(self) -> None:
        parent = self.root / "projects"
        (parent / "app").mkdir(parents=True)
        self.cfg.config.projects_dirs = [str(parent)]
        self.assertEqual(self.check(parent / "app"), 200)

    def test_the_home_and_the_disk_root_are_never_projects(self) -> None:
        self.assertEqual(self.check(self.home), 403)
        self.assertEqual(self.check(Path(self.home.anchor)), 403)

    def test_a_folder_with_credentials_is_refused(self) -> None:
        keys = self.home / ".ssh"
        keys.mkdir()
        self.cfg.config.projects_dirs = [str(self.home)]
        self.assertEqual(self.check(keys), 403)


class WorkspaceFilesRouteTests(unittest.TestCase):
    """`/workspace/download` and `/workspace/archive` never leave the project, whatever the path says."""

    def setUp(self) -> None:
        from loro_api.server import create_app

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "proj").mkdir()
        (self.home / "proj" / "a.txt").write_text("dentro", encoding="utf-8")
        (self.home / "secreto.txt").write_text("FUERA", encoding="utf-8")
        patcher = mock.patch("pathlib.Path.home", return_value=self.home / "nadie")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.update({"default_workdir": str(self.home / "proj"), "projects_dirs": [str(self.home / "proj")]})
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)
        self.project = str(self.home / "proj")

    def get(self, route: str, path: str) -> tuple[int, str]:
        from asgi_client import request

        status, body, _ = request(self.app, "GET", f"{route}?project={self.project}&path={path}", token=self.token)
        return status, body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)

    def test_a_file_inside_is_served(self) -> None:
        status, body = self.get("/workspace/download", "a.txt")
        self.assertEqual((status, body), (200, "dentro"))

    def test_paths_that_climb_out_are_refused(self) -> None:
        from asgi_client import request

        for path in ("../secreto.txt", "a.txt/../../secreto.txt", str(self.home / "secreto.txt")):
            status, body = self.get("/workspace/download", path)
            self.assertNotEqual(status, 200, path)
            self.assertNotIn("FUERA", body)
            status, body, _ = request(
                self.app, "POST", "/workspace/archive", token=self.token, body={"project": self.project, "paths": [path]},
            )
            self.assertIn(status, (400, 403, 404), path)
            self.assertNotIn(b"FUERA", body if isinstance(body, bytes) else str(body).encode())


if __name__ == "__main__":
    unittest.main()
