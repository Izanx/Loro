"""C-52: a delegation whose scope takes whole folders is warned, with the concrete files its instruction names."""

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
from loro_api.mcp_tools import run_tool
from loro_api.worktrees import broad_scope


class BroadScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for path in ("server/api/routes.py", "server/api/models.py", "server/main.py", "docs/notas.md"):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text("x", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)

    def test_whole_trees_are_broad_and_plain_folders_or_files_are_not(self) -> None:
        found = broad_scope(self.root, ["server", "docs", "server/main.py", "."], "Arregla routes.py del servidor")
        self.assertEqual(found, [("server", ["server/api/routes.py"]), (".", ["server/api/routes.py"])])

    def test_the_delegate_tool_warns_about_a_broad_scope(self) -> None:
        store = KnowledgeStore(self.root / "k.sqlite3")
        store.initialize()
        grant = McpGrant(token="t", engine="claude", workdir=str(self.root), turn_id="turn1",
                         grant_path=self.root / "g.json", claude_config_path=self.root / "c.json",
                         opencode_config_path=self.root / "o.json", role="principal")

        async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
            return []

        def delegate(scope: list[str]) -> str:
            args = {"instruction": "Arregla models.py", "scope": scope}
            return asyncio.run(run_tool(grant, "loro_delegate", args,
                                        KnowledgeService(store, self.root / "skills"), no_messages, ()))

        self.assertIn("server → server/api/models.py", delegate(["server"]))
        self.assertNotIn("server →", delegate(["server/api/models.py"]))
        self.assertEqual(len(grant.delegations), 2)

    def test_the_delegate_tool_says_who_would_get_the_task(self) -> None:  # C-107
        store = KnowledgeStore(self.root / "k.sqlite3")
        store.initialize()
        grant = McpGrant(token="t", engine="claude", workdir=str(self.root), turn_id="turn1",
                         grant_path=self.root / "g.json", claude_config_path=self.root / "c.json",
                         opencode_config_path=self.root / "o.json", role="principal")

        async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
            return []

        async def preview(request: Any) -> str:
            return f" Loro will give it to codex-1, not to {request.executor_id}: score."

        grant.preview_assignment = preview
        grant.executor_ids = ["sonnet-1", "codex-1"]
        answer = asyncio.run(run_tool(grant, "loro_delegate", {"instruction": "Arregla models.py", "executor": "sonnet-1"},
                                      KnowledgeService(store, self.root / "skills"), no_messages, ()))
        self.assertIn("codex-1, not to sonnet-1", answer)


if __name__ == "__main__":
    unittest.main()
