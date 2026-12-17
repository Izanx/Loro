"""C-99: installing a found skill only leaves a proposal for the owner to approve; foreign hosts are refused."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import skill_discovery
from loro_api.config import ConfigManager
from loro_api.server import create_app

SKILL = "---\nname: Tidy Commits\ndescription: Short commit messages\n---\nWrite short commit messages."
CANDIDATE = {"source": "github", "ref": "a/tidy", "name": "tidy", "description": "d",
             "raw_url": "https://raw.githubusercontent.com/a/tidy/HEAD/SKILL.md"}


class DiscoverRoutesTest(unittest.TestCase):
    def setUp(self) -> None:
        data, project = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.addCleanup(project.cleanup)
        self.project = Path(project.name).resolve()
        self.cfg = ConfigManager(Path(data.name))
        self.cfg.update({"projects_dirs": [str(self.project)]})
        self.app = create_app(cfg_mgr=self.cfg)
        patch = mock.patch.object(skill_discovery, "default_fetch", lambda url: SKILL)
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, method: str, url: str, body: dict | None = None):
        return request(self.app, method, url, token=self.cfg.config.api_token, body=body)

    def test_install_leaves_a_pending_proposal_and_creates_no_file(self) -> None:
        status, data, _ = self.call("POST", "/knowledge/discover/install", {**CANDIDATE, "scope": "project", "project": str(self.project)})
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "pending")
        self.assertEqual(data["name"], "tidy-commits")
        self.assertEqual(data["origin"], "community:github:a/tidy")
        self.assertFalse((self.project / ".agents").exists())

    def test_detail_refuses_a_foreign_host(self) -> None:
        status, _, _ = self.call("POST", "/knowledge/discover/detail", {**CANDIDATE, "raw_url": "https://evil.example/x"})
        self.assertEqual(status, 400)

    def test_short_search_is_refused(self) -> None:
        self.assertEqual(self.call("GET", "/knowledge/discover?q=a")[0], 422)


if __name__ == "__main__":
    unittest.main()
