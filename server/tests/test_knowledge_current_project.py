"""C-79: a workdir that no longer exists (the copy of an old task) never leaves Knowledge empty: the Knowledge
reads fall back to the default project and say so in `project`, without changing the saved state. Nothing else
(prompts, commands, tools, Knowledge writes) falls back."""

import json
import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


def write_skill(project: Path, name: str) -> None:
    folder = project / ".agents" / "skills" / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: How to work on it\n---\n\nSteps.\n", encoding="utf-8")


class KnowledgeCurrentProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.project = root / "VoxNode"
        write_skill(self.project, "loro-desarrollo")
        self.dead = root / "worktrees" / "867f487e04f64561-e496"  # never created
        self.cfg = ConfigManager(root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token
        self.cfg.state_file.write_text(json.dumps({"engine": "claude", "workdir": str(self.dead)}), encoding="utf-8")

    def skill_names(self, data: dict) -> list[str]:
        return [s["name"] for s in data["skills"] if s.get("scope") != "general"]

    def test_a_dead_workdir_in_the_state_falls_back_to_the_default_project(self) -> None:
        status, data, _ = request(self.app, "GET", "/knowledge", token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(data["project"], str(self.project))
        self.assertIn("loro-desarrollo", self.skill_names(data))
        # The saved session is not touched.
        self.assertEqual(json.loads(self.cfg.state_file.read_text(encoding="utf-8"))["workdir"], str(self.dead))

    def test_a_dead_project_asked_by_the_client_falls_back_too(self) -> None:
        status, data, _ = request(self.app, "GET", f"/knowledge?project={self.dead}", token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(data["project"], str(self.project))
        self.assertIn("loro-desarrollo", self.skill_names(data))
        skill_id = next(s["id"] for s in data["skills"] if s["name"] == "loro-desarrollo")
        status, skill, _ = request(self.app, "GET", f"/knowledge/skills/{skill_id}?project={self.dead}", token=self.key)
        self.assertEqual(status, 200)
        self.assertIn("Steps.", skill["content"])

    def test_an_existing_project_is_used_as_it_is(self) -> None:
        other = Path(self.cfg.data_dir).parent / "Other"
        write_skill(other, "other-skill")
        status, data, _ = request(self.app, "GET", f"/knowledge?project={other}", token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(data["project"], str(other))
        self.assertEqual(self.skill_names(data), ["other-skill"])
        self.cfg.state_file.write_text(json.dumps({"workdir": str(other)}), encoding="utf-8")
        self.assertEqual(request(self.app, "GET", "/knowledge", token=self.key)[1]["project"], str(other))

    def test_the_overview_returns_the_project_it_resolved(self) -> None:
        # The clients write where this says: the folder it listed, not the dead one they asked for.
        _, asked_dead, _ = request(self.app, "GET", f"/knowledge?project={self.dead}", token=self.key)
        _, from_state, _ = request(self.app, "GET", "/knowledge", token=self.key)
        self.assertEqual(asked_dead["project"], str(self.project))
        self.assertEqual(from_state["project"], str(self.project))

    def test_the_fallback_is_only_for_the_knowledge_reads(self) -> None:
        # _current_workdir() keeps the dead folder as it is: /prompts and the MCP screen (routes/tools.py) see it.
        status, prompts, _ = request(self.app, "GET", "/prompts", token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(prompts["project"], str(self.dead))
        status, mcp, _ = request(self.app, "GET", "/mcp/config", token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(mcp["project"]["workdir"], str(self.dead))

    def test_a_write_with_a_dead_project_is_not_redirected(self) -> None:
        body = {"text": "Run the checks before reporting", "scope": "project", "project": str(self.dead), "force": True}
        status, created, _ = request(self.app, "POST", "/knowledge/memories", body=body, token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(created["entry"]["project"], str(self.dead.resolve()))  # stored resolved, still the dead one


if __name__ == "__main__":
    unittest.main()
