import asyncio
import json
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from posix_only import posix_only

from loro_api import mcp_server
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrants
from loro_api.mcp_tools import ToolError, run_tool


class McpServerProtocolTests(unittest.TestCase):
    grant = {"url": "http://127.0.0.1:1", "token": "t"}

    def test_initialize_list_and_notifications(self) -> None:
        init = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2025-03-26"}}, self.grant)
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        self.assertIsNone(mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, self.grant))
        tools = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, self.grant)
        self.assertIn("loro_propose_memory", [t["name"] for t in tools["result"]["tools"]])
        unknown = mcp_server.handle({"jsonrpc": "2.0", "id": 3, "method": "resources/list"}, self.grant)
        self.assertEqual(unknown["error"]["code"], -32601)

    def test_tool_call_forwards_to_server(self) -> None:
        with patch.object(mcp_server, "call_server", return_value=("hola", False)) as call:
            reply = mcp_server.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                       "params": {"name": "loro_read_memory", "arguments": {"id": "x"}}}, self.grant)
        call.assert_called_once_with(self.grant, "loro_read_memory", {"id": "x"})
        self.assertEqual(reply["result"]["content"][0]["text"], "hola")
        bad = mcp_server.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "rm"}}, self.grant)
        self.assertIn("error", bad)


class McpGrantTests(unittest.TestCase):
    @posix_only("0600 permission bits")
    def test_files_are_private_and_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            grants = McpGrants(Path(tmp) / "mcp")
            g = grants.open(engine="claude", workdir=tmp, turn_id="a" * 32, api_url="http://127.0.0.1:9")
            self.assertEqual(stat.S_IMODE(g.grant_path.stat().st_mode), 0o600)
            self.assertEqual(json.loads(g.grant_path.read_text(encoding="utf-8"))["token"], g.token)
            self.assertNotIn(g.token, g.claude_config_path.read_text(encoding="utf-8"))  # token only in the grant file
            self.assertIs(grants.get(g.token), g)
            self.assertIsNone(grants.get("otro"))
            grants.close(g)
            self.assertFalse(g.grant_path.exists() or g.claude_config_path.exists())
            self.assertIsNone(grants.get(g.token))


class McpToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        store = KnowledgeStore(root / "k.sqlite3")
        store.initialize()
        self.knowledge = KnowledgeService(store, root)
        self.other = root / "otro"
        self.other.mkdir()
        self.private = store.add("Solo de otro proyecto", scope="project", project=str(self.other))
        self.grants = McpGrants(root / "mcp")
        self.grant = self.grants.open(engine="codex", workdir=str(root), turn_id="b" * 32, api_url="http://x",
                                      previous=("claude", "c1"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def call(self, tool: str, args: dict) -> str:
        async def messages(_e: str, _c: str) -> list[dict]:
            return [{"role": "user", "text": f"m{i} Bearer abc.def"} for i in range(8)]

        return asyncio.run(run_tool(self.grant, tool, args, self.knowledge, messages, ()))

    def test_cannot_read_other_projects_memory(self) -> None:
        with self.assertRaises(ToolError):
            self.call("loro_read_memory", {"id": self.private["id"]})

    def test_proposal_is_pending_and_tracked_by_grant(self) -> None:
        self.assertIn("pendiente", self.call("loro_propose_memory", {"text": "Usa uv", "scope": "general", "category": "entorno"}))
        self.assertEqual(self.grant.proposals[0]["status"], "pending")
        with self.assertRaises(ToolError):
            self.call("loro_propose_memory", {"text": "token sk-abcdefghijklmnopqrstuvwx", "scope": "general", "category": "entorno"})

    def test_previous_conversation_pages_and_redacts(self) -> None:
        first = self.call("loro_previous_conversation", {})
        self.assertIn("cursor=6", first)
        self.assertNotIn("abc.def", first)
        self.assertIn("m7", self.call("loro_previous_conversation", {"cursor": 6}))


if __name__ == "__main__":
    unittest.main()
