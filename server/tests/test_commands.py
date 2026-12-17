from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.commands import list_commands_for_engine
from loro_api.config import ConfigManager
from loro_api.server import create_app


class CommandsCatalogTests(unittest.TestCase):
    def test_commands_differ_per_engine_and_include_generics(self) -> None:
        agy_cmds = {c["cmd"] for c in list_commands_for_engine("agy")}
        claude_cmds = {c["cmd"] for c in list_commands_for_engine("claude")}
        opencode_cmds = {c["cmd"] for c in list_commands_for_engine("opencode")}
        codex_cmds = {c["cmd"] for c in list_commands_for_engine("codex")}

        for generic in ("/estado", "/tests", "/lint", "/diffs", "/prompts", "/ayuda"):
            self.assertIn(generic, agy_cmds)
            self.assertIn(generic, claude_cmds)
            self.assertIn(generic, opencode_cmds)
            self.assertIn(generic, codex_cmds)

        self.assertIn("/plan", agy_cmds)
        self.assertIn("/grill-me", agy_cmds)
        self.assertIn("/teamwork", agy_cmds)
        self.assertNotIn("/grill-me", claude_cmds)
        self.assertNotIn("/grill-me", codex_cmds)
        self.assertIn("/compact", claude_cmds)
        self.assertIn("/compact", opencode_cmds)
        self.assertIn("/compact", codex_cmds)

    def test_commands_sorted_alphabetically_with_prompts_at_end(self) -> None:
        prompts = [
            {"id": "1", "title": "Zeta", "content": "ultimo"},
            {"id": "2", "title": "Alfa", "content": "primero"},
        ]
        items = list_commands_for_engine("agy", prompts=prompts)
        cmds = [c["cmd"] for c in items]
        regular = cmds[:-2]
        tail = cmds[-2:]
        self.assertEqual(regular, sorted(regular, key=str.lower))
        self.assertEqual(tail, ["/alfa", "/zeta"])


class CommandsApiTests(unittest.TestCase):
    def test_get_commands_and_run_local_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            cfg_mgr = ConfigManager(data_dir=data_dir)
            tok = cfg_mgr.config.api_token
            app = create_app(cfg_mgr=cfg_mgr)

            status, _, _ = request(
                app,
                "POST",
                "/prompts",
                token=tok,
                body={"title": "Mi Check", "content": "Comprueba todo"},
            )
            self.assertEqual(status, 200)

            status, data, _ = request(app, "GET", "/commands?engine=claude", token=tok)
            self.assertEqual(status, 200)
            cmds = {c["cmd"]: c for c in data["commands"]}
            self.assertIn("/compact", cmds)
            self.assertNotIn("/boost", cmds)
            self.assertIn("/estado", cmds)
            self.assertIn("/mi-check", cmds)

            status, help_res, _ = request(
                app,
                "POST",
                "/commands/run",
                token=tok,
                body={"command": "/ayuda", "engine": "codex"},
            )
            self.assertEqual(status, 200)
            self.assertTrue(help_res["handled"])
            self.assertIn("/estado", help_res["text"])
            self.assertIn("/compact", help_res["text"])

            status, diff_res, _ = request(
                app,
                "POST",
                "/commands/run",
                token=tok,
                body={"command": "/diffs"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(diff_res["action"], "open_diffs")


if __name__ == "__main__":
    unittest.main()
