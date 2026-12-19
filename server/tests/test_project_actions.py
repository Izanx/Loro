"""Tests for per-project quick actions (detection, .loro.json, legacy compatibility)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from posix_only import posix_only

from loro_api.mcp_config import write_recipes
from loro_api.project_actions import (
    detect_project_actions,
    merged_project_actions,
    normalize_saved_profiles,
)


class ProjectActionsTests(unittest.TestCase):
    def test_run_is_the_dev_or_start_script(self) -> None:
        from loro_api.project_actions import actions_of_kind
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(json.dumps({"scripts": {"start": "node a.js", "dev": "vite"}}), encoding="utf-8")
            found = actions_of_kind(root, None, "run")
            self.assertEqual([a["command"] for a in found], ["npm run dev"])
            (root / "package.json").write_text(json.dumps({"scripts": {"test": "x"}}), encoding="utf-8")
            self.assertEqual(actions_of_kind(root, None, "run"), [])

    def test_a_saved_run_recipe_wins(self) -> None:
        from loro_api.project_actions import actions_of_kind
        with tempfile.TemporaryDirectory() as tmp:
            found = actions_of_kind(Path(tmp), {"run": "python3 app.py"}, "run")
            self.assertEqual([a["command"] for a in found], ["python3 app.py"])

    def test_normalizes_legacy_string_and_dict_profiles(self) -> None:
        items = normalize_saved_profiles({
            "Tests": "pytest -q",
            "Deploy": "ssh prod ./deploy.sh",
            "Build": {"command": "./gradlew assembleDebug", "confirm": False},
        })
        by_name = {i["name"]: i for i in items}
        self.assertFalse(by_name["Tests"]["confirm"])
        self.assertTrue(by_name["Deploy"]["confirm"])
        self.assertFalse(by_name["Build"]["confirm"])
        self.assertEqual(by_name["Build"]["source"], "saved")

    def test_reads_loro_json_and_merges_with_saved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".loro.json").write_text(
                json.dumps({
                    "actions": [
                        {"name": "Tests", "command": "pytest"},
                        {"name": "Desplegar", "command": "./deploy.sh", "confirm": True},
                    ]
                }),
                encoding="utf-8",
            )
            merged = merged_project_actions(root, {"Tests": {"command": "pytest -k fast", "confirm": False}})
            by_name = {i["name"]: i for i in merged}
            self.assertEqual(by_name["Tests"]["command"], "pytest -k fast")
            self.assertEqual(by_name["Tests"]["source"], "saved")
            self.assertTrue(by_name["Desplegar"]["confirm"])
            self.assertEqual(by_name["Desplegar"]["source"], "config")

    def test_autodetects_node_and_gradle_stacks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"lint": "eslint .", "test": "vitest", "deploy": "wrangler deploy"}}),
                encoding="utf-8",
            )
            actions = detect_project_actions(root)
            by_name = {i["name"]: i for i in actions}
            self.assertIn("Lint", by_name)
            self.assertIn("Tests", by_name)
            self.assertTrue(by_name["Deploy"]["confirm"])
            self.assertFalse(by_name["Tests"]["confirm"])

    def test_both_screens_share_one_recipe_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".loro.json").write_text(
                json.dumps({"actions": {"lint": "./check.sh lint", "test": "./check.sh test"}}), encoding="utf-8")
            (root / "pyproject.toml").write_text("[tool.ruff]", encoding="utf-8")
            (root / "tests").mkdir()
            names = {i["name"]: i["command"] for i in merged_project_actions(root, {"mio": "ls"})}
            self.assertEqual(names, {"mio": "ls", "Lint": "./check.sh lint", "Tests": "./check.sh test"})

    def test_saving_from_mcp_keeps_a_list_style_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".loro.json").write_text(json.dumps({"actions": [
                {"name": "Deploy", "command": "./d.sh", "confirm": True}, {"name": "Semillas", "command": "./seed.sh"},
            ]}), encoding="utf-8")
            write_recipes(root, {"lint": "ruff check ."})
            saved = json.loads((root / ".loro.json").read_text(encoding="utf-8"))["actions"]
            self.assertEqual(saved, {
                "deploy": {"command": "./d.sh", "confirm": True}, "Semillas": "./seed.sh", "lint": "ruff check .",
            })

    @posix_only(".venv/bin/python (it is .venv\\Scripts\\python.exe)")
    def test_detection_has_no_personal_paths_and_matches_whole_words(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text("", encoding="utf-8")
            (root / "tests").mkdir()
            (root / ".venv" / "bin").mkdir(parents=True)
            (root / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
            commands = [a["command"] for a in detect_project_actions(root)]
            self.assertIn(".venv/bin/python -m unittest discover -s tests -q", commands)
            self.assertFalse([c for c in commands if ".cache" in c])
        flags = {i["name"]: i["confirm"] for i in normalize_saved_profiles({"ver productos": "ls", "subir": "git push"})}
        self.assertEqual(flags, {"ver productos": False, "subir": True})


if __name__ == "__main__":
    unittest.main()
