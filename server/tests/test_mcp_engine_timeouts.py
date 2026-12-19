import json
import tempfile
import unittest
from pathlib import Path

from loro_api.mcp_config import MAX_TIMEOUT
from loro_api.mcp_grants import ENGINE_TOOL_WAIT_SECONDS, McpGrants
from loro_api.mcp_tools import ToolError, _run_project_action_sync


class EngineToolTimeoutTests(unittest.TestCase):
    def test_engines_wait_longer_than_the_longest_action(self) -> None:
        self.assertGreater(ENGINE_TOOL_WAIT_SECONDS, MAX_TIMEOUT)
        with tempfile.TemporaryDirectory() as tmp:
            grants = McpGrants(Path(tmp))
            grant = grants.open(engine="opencode", workdir=tmp, turn_id="t" * 16, api_url="http://127.0.0.1:1")
            claude = json.loads(grant.claude_config_path.read_text(encoding="utf-8"))["mcpServers"]["loro"]
            opencode = json.loads(grant.opencode_config_path.read_text(encoding="utf-8"))["mcp"]["loro"]
            self.assertEqual(claude["timeout"], ENGINE_TOOL_WAIT_SECONDS * 1000)
            self.assertEqual(opencode["timeout"], ENGINE_TOOL_WAIT_SECONDS * 1000)
            grants.close(grant)


class TurnDeadlineTests(unittest.TestCase):
    def test_action_never_outlives_the_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".loro.json").write_text(json.dumps({"actions": {"lint": "echo hecho"}}), encoding="utf-8")
            grants = McpGrants(Path(tmp) / "mcp")
            almost_over = grants.open(engine="claude", workdir=tmp, turn_id="a" * 16, api_url="u", turn_seconds=80)
            with self.assertRaises(ToolError):
                _run_project_action_sync(almost_over, {"action": "lint"})
            fresh = grants.open(engine="claude", workdir=tmp, turn_id="b" * 16, api_url="u", turn_seconds=900)
            self.assertIn("hecho", _run_project_action_sync(fresh, {"action": "lint"}))
