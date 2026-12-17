"""Sprint 7 security review: each role only sees the Loro tools it may use."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from loro_api.mcp_grants import McpGrant, McpGrants
from loro_api.mcp_server import TOOLS, load_grant

PRINCIPAL_ONLY = {"loro_delegate", "loro_rate_delegation", "loro_read_report", "loro_team_status",
                  "loro_ask_user", "loro_team_message", "loro_close_decision"}


class GrantRoleListingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.grants = McpGrants(Path(self.tmp.name) / "mcp")

    def open(self, turn: str) -> McpGrant:
        return self.grants.open(engine="claude", workdir=self.tmp.name, turn_id=turn * 32, api_url="http://127.0.0.1:9")

    @staticmethod
    def listed(grant: McpGrant) -> set[str]:
        disabled = set(load_grant(str(grant.grant_path))["disabled"])
        return {tool["name"] for tool in TOOLS} - disabled

    def test_chat_does_not_see_principal_tools(self) -> None:
        listed = self.listed(self.open("a"))
        self.assertFalse(listed & PRINCIPAL_ONLY, listed & PRINCIPAL_ONLY)
        self.assertIn("loro_propose_orchestrator_profile", listed)  # a chat may still propose one

    def test_executor_does_not_see_principal_tools(self) -> None:
        grant = self.open("b")
        self.grants.make_executor(grant, "orch", "task")
        listed = self.listed(grant)
        self.assertFalse(listed & PRINCIPAL_ONLY, listed & PRINCIPAL_ONLY)
        self.assertNotIn("loro_propose_orchestrator_profile", listed)
        self.assertIn("loro_ask_principal", listed)

    def test_principal_sees_its_tools(self) -> None:
        grant = self.open("c")
        self.grants.make_principal(grant)
        listed = self.listed(grant)
        self.assertLessEqual(PRINCIPAL_ONLY, listed)
        self.assertIn("loro_propose_orchestrator_profile", listed)
        self.assertNotIn("loro_ask_principal", listed)


if __name__ == "__main__":
    unittest.main()
