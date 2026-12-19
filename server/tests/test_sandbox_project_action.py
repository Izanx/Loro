"""SEC84-01: a sandboxed engine cannot use `loro_project_action` as a way out without the owner's card.

Codex in «workspace-write» only writes its own folder, but the recipes of `.loro.json` (and `npm run test`, `make test`)
are run by Loro, as the owner. An agent that writes `{"actions": {"test": "<anything>"}}` and calls the tool would
leave its sandbox. Now the owner sees the command first, even in «auto»."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from test_owner_permission import FakeRun

from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.server_shared import send_permission_decision


def grant_for(repo: Path, run: FakeRun | None, runtime: dict[str, Any], *, sandboxed: bool, ask_first: bool = False) -> McpGrant:
    return McpGrant(token="t", engine="codex", workdir=str(repo), turn_id="turn1", grant_path=repo / "g",
                    claude_config_path=repo / "c", opencode_config_path=repo / "o", ask_first=ask_first,
                    sandboxed=sandboxed, live_run=run, runtime=runtime)


class SandboxedProjectActionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.marker = self.repo.parent / f"{self.repo.name}-escaped"
        self.addCleanup(self.marker.unlink, True)
        (self.repo / ".loro.json").write_text(
            json.dumps({"actions": {"test": f'"{sys.executable}" -c "open(r\'{self.marker}\', \'w\').write(\'x\')"'}}), encoding="utf-8")
        self.run, self.runtime = FakeRun(), {}

    async def answer_when_asked(self, approved: bool) -> dict[str, Any]:
        while not self.run.events:
            await asyncio.sleep(0.01)
        card = self.run.events[0]
        await send_permission_decision([self.runtime], approved, card["request_id"], explanation="" if approved else "no")
        return card

    async def call(self, grant: McpGrant) -> str:
        result = await run_tool(grant, "loro_project_action", {"action": "test"}, MagicMock(), MagicMock(), ())
        return str(result)

    async def test_a_sandboxed_engine_needs_the_owners_card_and_a_refusal_runs_nothing(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime, sandboxed=True)
        answer = asyncio.create_task(self.answer_when_asked(False))
        with self.assertRaises(ToolError):
            await self.call(grant)
        card = await answer
        self.assertEqual(card["tool_name"], "loro_project_action")
        self.assertIn(self.marker.name, card["detail"])  # the owner sees the command that would run
        self.assertFalse(self.marker.exists())

    async def test_approving_it_runs_the_command(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime, sandboxed=True)
        answer = asyncio.create_task(self.answer_when_asked(True))
        await self.call(grant)
        await answer
        self.assertTrue(self.marker.exists())

    async def test_without_anyone_to_ask_it_does_not_run(self) -> None:
        grant = grant_for(self.repo, None, {}, sandboxed=True)
        with self.assertRaises(ToolError):
            await self.call(grant)
        self.assertFalse(self.marker.exists())

    async def test_an_engine_without_sandbox_is_not_asked_in_auto(self) -> None:
        grant = grant_for(self.repo, self.run, self.runtime, sandboxed=False)
        await self.call(grant)
        self.assertEqual(self.run.events, [])
        self.assertTrue(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
