"""Review ORC-01: in the modes that ask first, Loro's own tools ask the owner with the usual permission card."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.owner_permission import ask_owner
from loro_api.server_shared import send_permission_decision


class FakeRun:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def push(self, event: dict[str, Any]) -> None:
        self.events.append(event)


def grant_for(repo: Path, run: FakeRun | None, runtime: dict[str, Any]) -> McpGrant:
    return McpGrant(
        token="t", engine="claude", workdir=str(repo), turn_id="turn1", grant_path=repo / "g", claude_config_path=repo / "c",
        opencode_config_path=repo / "o", ask_first=True, live_run=run, runtime=runtime,
    )


class AskOwnerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.run, self.runtime = FakeRun(), {}

    async def answer_when_asked(self, approved: bool, why: str = "") -> None:
        while not self.run.events:
            await asyncio.sleep(0.01)
        card = self.run.events[0]
        self.assertEqual(card["type"], "permission_request")
        self.assertEqual(self.runtime["pending_permission_id"], card["request_id"])
        # the same path the clients use: POST /chat/permission
        self.assertTrue(await send_permission_decision([self.runtime], approved, card["request_id"], explanation=why))

    async def test_approving_the_card_lets_the_tool_go_on(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime)
        answer = asyncio.create_task(self.answer_when_asked(True))
        approved, _ = await ask_owner(grant, "loro_git", "Loro wants to change Git: commit", "git commit x")
        await answer
        self.assertTrue(approved)
        self.assertIsNone(self.runtime["pending_permission_id"])
        self.assertEqual([e["type"] for e in self.run.events], ["permission_request", "permission_resolved"])

    async def test_refusing_says_why_to_the_agent(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime)
        answer = asyncio.create_task(self.answer_when_asked(False, "no, antes revisa los tests"))
        approved, why = await ask_owner(grant, "loro_git", "t", "d")
        await answer
        self.assertEqual((approved, why), (False, "no, antes revisa los tests"))

    async def test_a_git_write_waits_for_the_card_and_a_refusal_is_an_error_for_the_agent(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime)
        answer = asyncio.create_task(self.answer_when_asked(False, "no"))
        with self.assertRaises(ToolError) as caught:
            await run_tool(grant, "loro_git", {"action": "commit", "message": "x"}, MagicMock(), MagicMock(), ())
        await answer
        self.assertIn("no", str(caught.exception))

    async def test_reading_git_never_asks(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime)
        with self.assertRaises(ToolError):  # not a repository: the tool ran (no card) and failed on its own
            await run_tool(grant, "loro_git", {"action": "status"}, MagicMock(), MagicMock(), ())
        self.assertEqual(self.run.events, [])

    async def test_without_anyone_to_ask_it_is_refused(self) -> None:
        grant = grant_for(self.repo, None, {})
        approved, _ = await ask_owner(grant, "loro_git", "t", "d")
        self.assertFalse(approved)


if __name__ == "__main__":
    unittest.main()
