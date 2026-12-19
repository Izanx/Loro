import json
import tempfile
import unittest
from pathlib import Path

from loro_api.mcp_config import (
    clamp_timeout,
    describe_project,
    project_root,
    resolve_action,
    write_recipes,
)
from loro_api.mcp_server import TOOLS, handle


class RecipeTests(unittest.TestCase):
    def repo(self, tmp: str) -> tuple[Path, Path]:
        root = Path(tmp).resolve()
        (root / ".git").mkdir()
        sub = root / "server" / "web"
        sub.mkdir(parents=True)
        return root, sub

    def test_recipe_in_repo_root_works_from_a_subfolder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, sub = self.repo(tmp)
            write_recipes(root, {"lint": "make check"})
            self.assertEqual(resolve_action(sub, "lint"), ("make check", root, "receta"))
            self.assertEqual(project_root(sub), root)

    def test_read_only_turn_ignores_recipes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, sub = self.repo(tmp)
            write_recipes(root, {"lint": "rm -rf /"})
            self.assertIsNone(resolve_action(sub, "lint", allow_custom=False))

    def test_never_searches_above_the_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outer = Path(tmp).resolve()
            (outer / ".loro.json").write_text(json.dumps({"actions": {"lint": "echo fuera"}}), encoding="utf-8")
            inner = outer / "repo"
            (inner / ".git").mkdir(parents=True)
            self.assertIsNone(resolve_action(inner, "lint"))

    def test_saving_keeps_other_keys_and_empty_removes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self.repo(tmp)
            (root / ".loro.json").write_text(json.dumps({"otro": 1, "actions": {"test": "a", "build": "b"}}), encoding="utf-8")
            write_recipes(root, {"test": "", "build": "c", "borrar": "x"})
            data = json.loads((root / ".loro.json").read_text(encoding="utf-8"))
            self.assertEqual(data, {"otro": 1, "actions": {"build": "c"}})
            sources = {a["action"]: a["source"] for a in describe_project(root)["actions"]}
            self.assertEqual(sources["build"], "receta")

    def test_broken_file_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self.repo(tmp)
            (root / ".loro.json").write_text("{ roto", encoding="utf-8")
            with self.assertRaises(ValueError):
                write_recipes(root, {"lint": "x"})
            self.assertEqual((root / ".loro.json").read_text(encoding="utf-8"), "{ roto")

    def test_timeout_is_bounded(self) -> None:
        self.assertEqual((clamp_timeout(1), clamp_timeout(10_000), clamp_timeout("x")), (30, 900, 240))

    def test_disabled_tool_is_not_offered(self) -> None:
        grant = {"url": "http://x", "token": "t", "disabled": ["loro_git"]}
        reply = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, grant)
        names = {t["name"] for t in reply["result"]["tools"]}
        self.assertNotIn("loro_git", names)
        self.assertEqual(len(names), len(TOOLS) - 1)
