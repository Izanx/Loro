"""Tests for E2: compact project/status/file/search/progress MCP tools."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool


def _grant(repo: Path, *, read_only: bool = False, allow_publish: bool = False) -> McpGrant:
    return McpGrant(
        token="tok",
        engine="claude",
        workdir=str(repo),
        turn_id="turn-e2",
        grant_path=repo / ".g.json",
        claude_config_path=repo / ".c.json",
        opencode_config_path=repo / ".o.json",
        read_only=read_only,
        allow_publish=allow_publish,
    )


async def _noop_read(_e: str, _c: str) -> list[dict[str, Any]]:
    return []


class McpE2ToolsTests(unittest.TestCase):
    def test_project_action_reads_recipe_and_guards_deploy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proj"
            repo.mkdir()
            (repo / ".loro.json").write_text(
                json.dumps({"actions": {"test": "echo tests-ok", "deploy": "echo deployed"}}),
                encoding="utf-8",
            )
            ks = KnowledgeService(KnowledgeStore(root / "k.sqlite3"), root)
            grant = _grant(repo, read_only=False, allow_publish=True)

            out = asyncio.run(run_tool(grant, "loro_project_action", {"action": "test"}, ks, _noop_read, ()))
            self.assertIn("OK", out)
            self.assertIn("tests-ok", out)

            with self.assertRaises(ToolError):
                asyncio.run(run_tool(grant, "loro_project_action", {"action": "deploy"}, ks, _noop_read, ()))

            dep = asyncio.run(
                run_tool(grant, "loro_project_action", {"action": "deploy", "confirm_risky": True}, ks, _noop_read, ())
            )
            self.assertIn("deployed", dep)

    def test_send_file_search_status_and_progress_throttle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "proj"
            repo.mkdir()
            sample = repo / "salida.txt"
            sample.write_text("hola mundo\n", encoding="utf-8")
            ks = KnowledgeService(KnowledgeStore(root / "k.sqlite3"), root)
            grant = _grant(repo)
            downloads: dict[str, Path] = {}

            res_file = asyncio.run(
                run_tool(
                    grant,
                    "loro_send_file",
                    {"path": "salida.txt"},
                    ks,
                    _noop_read,
                    (),
                    download_registry=downloads,
                )
            )
            self.assertIn("salida.txt", res_file)
            self.assertEqual(len(grant.attachments), 1)
            self.assertEqual(len(downloads), 1)

            async def _search(_wd: str, q: str, _lim: int) -> list[dict[str, Any]]:
                return [{"id": "c1", "engine": "claude", "title": "Fix auth", "snippet": f"match {q} with sk-secret"}]

            res_search = asyncio.run(
                run_tool(
                    grant,
                    "loro_search_conversations",
                    {"query": "auth"},
                    ks,
                    _noop_read,
                    ("sk-secret",),
                    search_conversations=_search,
                )
            )
            self.assertIn("Fix auth", res_search)
            self.assertNotIn("sk-secret", res_search)

            async def _status() -> str:
                return "Motores habilitados: claude, codex"

            res_status = asyncio.run(
                run_tool(grant, "loro_server_status", {}, ks, _noop_read, (), server_status=_status)
            )
            self.assertIn("claude", res_status)

            emitted: list[dict[str, Any]] = []

            async def _on_prog(ev: dict[str, Any]) -> None:
                emitted.append(ev)

            p1 = asyncio.run(
                run_tool(grant, "loro_report_progress", {"message": "Pasando tests"}, ks, _noop_read, (), on_progress=_on_prog)
            )
            p2 = asyncio.run(
                run_tool(grant, "loro_report_progress", {"message": "Otro hito"}, ks, _noop_read, (), on_progress=_on_prog)
            )
            p3 = asyncio.run(
                run_tool(
                    grant,
                    "loro_report_progress",
                    {"message": "Falló un test", "level": "warning"},
                    ks,
                    _noop_read,
                    (),
                    on_progress=_on_prog,
                )
            )
            self.assertEqual(p1, "Hito enviado.")
            self.assertIn("límite de frecuencia", p2)
            self.assertEqual(p3, "Hito enviado.")
            self.assertEqual(len(emitted), 2)


if __name__ == "__main__":
    unittest.main()
