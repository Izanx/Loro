"""ORC-11: memorias y skills solo se escriben en proyectos que el dueño abrió."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class KnowledgeProjectTest(unittest.TestCase):
    def setUp(self) -> None:
        data, project, other = (tempfile.TemporaryDirectory() for _ in range(3))
        for folder in (data, project, other):
            self.addCleanup(folder.cleanup)
        self.project, self.other = Path(project.name).resolve(), Path(other.name).resolve()
        self.cfg = ConfigManager(Path(data.name))
        self.cfg.update({"projects_dirs": [str(self.project)]})
        self.app = create_app(cfg_mgr=self.cfg)

    def post(self, url: str, body: dict) -> int:
        return request(self.app, "POST", url, token=self.cfg.config.api_token, body=body)[0]

    def test_a_folder_that_was_not_opened_is_refused(self) -> None:
        skill = {"name": "mi-skill", "description": "d", "content": "c", "scope": "project", "project": str(self.other)}
        self.assertEqual(self.post("/knowledge/skill-proposals", skill), 403)
        self.assertEqual(self.post("/knowledge/import", {"project": str(self.other), "memories": [], "skills": []}), 403)
        memory = {"text": "t", "scope": "project", "project": str(self.other), "category": "otro"}
        self.assertEqual(self.post("/knowledge/memories", memory), 403)
        self.assertFalse((self.other / ".agents").exists())

    def test_an_opened_project_is_accepted(self) -> None:
        body = {"project": str(self.project), "memories": [], "skills": []}
        self.assertEqual(self.post("/knowledge/import", body), 200)


if __name__ == "__main__":
    unittest.main()
