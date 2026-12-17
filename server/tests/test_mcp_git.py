"""Tests for E1: safe Git operations through Loro's MCP tool."""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool


def _init_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@loro.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Loro Test"], cwd=repo, check=True)
    (repo / "README.md").write_text("hola\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "inicial"], cwd=repo, check=True, capture_output=True)


def _grant(repo: Path, *, read_only: bool = False, allow_publish: bool = False) -> McpGrant:
    return McpGrant(
        token="tok",
        engine="claude",
        workdir=str(repo),
        turn_id="turn1234",
        grant_path=repo / ".g.json",
        claude_config_path=repo / ".c.json",
        opencode_config_path=repo / ".o.json",
        read_only=read_only,
        allow_publish=allow_publish,
    )


async def _noop_read(_e: str, _c: str) -> list[dict[str, Any]]:
    return []


class McpGitTests(unittest.TestCase):
    def test_status_diff_commit_and_branch_work_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            _init_repo(repo)
            ks = KnowledgeService(KnowledgeStore(root / "knowledge.sqlite3"), root)
            grant = _grant(repo)

            (repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (repo / ".env").write_text("SECRET=123\n", encoding="utf-8")

            st = asyncio.run(run_tool(grant, "loro_git", {"action": "status"}, ks, _noop_read, ()))
            self.assertIn("Rama: main", st)
            self.assertIn("app.py", st)

            # Explicit commit of .env must be blocked
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(grant, "loro_git", {"action": "commit", "message": "bad", "files": [".env"]}, ks, _noop_read, ()))

            # Path traversal outside repo must be blocked
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(grant, "loro_git", {"action": "diff", "files": ["../escape.txt"]}, ks, _noop_read, ()))

            # Automatic commit stages app.py while skipping .env
            committed = asyncio.run(run_tool(grant, "loro_git", {"action": "commit", "message": "añadir app"}, ks, _noop_read, ()))
            self.assertIn("[main ", committed)
            show = subprocess.run(["git", "show", "--name-only", "--format="], cwd=repo, check=True, capture_output=True, text=True).stdout
            self.assertIn("app.py", show)
            self.assertNotIn(".env", show)

            # Branch creation & merge guard
            br = asyncio.run(run_tool(grant, "loro_git", {"action": "branch", "branch": "feat/demo"}, ks, _noop_read, ()))
            self.assertEqual(br, "Rama activa: feat/demo")
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(grant, "loro_git", {"action": "merge", "branch": "main"}, ks, _noop_read, ()))

    def test_read_only_and_push_permissions_are_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            _init_repo(repo)
            ks = KnowledgeService(KnowledgeStore(root / "knowledge.sqlite3"), root)

            ro_grant = _grant(repo, read_only=True, allow_publish=False)
            (repo / "README.md").write_text("edit\n", encoding="utf-8")
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(ro_grant, "loro_git", {"action": "commit", "message": "no"}, ks, _noop_read, ()))

            rw_no_pub = _grant(repo, read_only=False, allow_publish=False)
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(rw_no_pub, "loro_git", {"action": "push", "confirm_risky": True}, ks, _noop_read, ()))

            rw_pub = _grant(repo, read_only=False, allow_publish=True)
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(rw_pub, "loro_git", {"action": "push"}, ks, _noop_read, ()))


if __name__ == "__main__":
    unittest.main()
