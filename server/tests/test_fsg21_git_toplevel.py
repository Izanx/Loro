"""FSG-21: Git actions do not climb to a repository that starts at the home folder."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class GitToplevelTest(unittest.TestCase):
    def test_a_project_inside_a_repository_rooted_at_home_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as data:
            home = Path(folder).resolve()
            project = home / "proyecto"
            project.mkdir()
            subprocess.run(["git", "-C", str(home), "init", "-q"], check=True, capture_output=True)
            cfg = ConfigManager(Path(data))
            cfg.update({"projects_dirs": [str(home)]})
            app = create_app(cfg_mgr=cfg)
            with mock.patch("pathlib.Path.home", return_value=home):
                status, body, _ = request(app, "GET", f"/git/workspace?workdir={project}", token=cfg.config.api_token)
            self.assertEqual(status, 403, body)

    def test_a_project_that_is_itself_the_repository_still_works(self) -> None:
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as data:
            root = Path(folder).resolve()
            project = root / "proyecto"
            project.mkdir()
            subprocess.run(["git", "-C", str(project), "init", "-q"], check=True, capture_output=True)
            cfg = ConfigManager(Path(data))
            cfg.update({"projects_dirs": [str(root)]})
            app = create_app(cfg_mgr=cfg)
            with mock.patch("pathlib.Path.home", return_value=root.parent):
                status, body, _ = request(app, "GET", f"/git/workspace?workdir={project}", token=cfg.config.api_token)
            self.assertEqual(status, 200, body)


if __name__ == "__main__":
    unittest.main()
