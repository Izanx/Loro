"""«Second opinion», «Committee», and reading what an executor did (ORQ-13, ORQ-10, ORQ-03)."""

import asyncio
import unittest
from typing import Any
from unittest import mock

from test_background_delegation import BackgroundDelegationTests

from loro_api import team_reviews
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.orchestrator import OrchestratorProfile


def profile(*executors: str) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({
        "principal": {"engine": "claude"}, "max_rounds": 1, "background": True,
        "executors": [{"engine": engine, "id": f"{engine}-{n}", "default": n == 0} for n, engine in enumerate(executors)],
    })


class PrepareTests(unittest.TestCase):
    def test_the_turn_only_reads_and_names_the_other_engines(self) -> None:
        asked, note, turn = team_reviews.prepare("second_opinion", "¿SQLite o JSON?", profile("claude", "agy"))
        self.assertEqual(asked, "Segunda opinión: ¿SQLite o JSON?")
        self.assertIn("agy-1", note)
        self.assertNotIn("claude-0", note)
        self.assertEqual((turn.max_executor_mode, turn.background, turn.max_rounds), ("plan", False, 2))
        asked, note, turn = team_reviews.prepare("committee", "", profile("agy", "codex"))
        self.assertIn("lo que acabamos de hablar", asked)
        self.assertEqual(turn.max_rounds, 3)

    def test_the_principal_reads_only_too_even_if_its_profile_allows_writing(self) -> None:
        original = profile("claude", "agy")
        original.principal.mode = "auto"
        for kind in ("second_opinion", "committee"):
            _, _, turn = team_reviews.prepare(kind, "x", original)
            self.assertEqual(turn.principal.mode, "plan", kind)
        self.assertEqual(original.principal.mode, "auto")  # the saved profile is not touched

    def test_a_team_that_cannot_give_it_is_told_why(self) -> None:
        with self.assertRaisesRegex(ValueError, "motor distinto"):
            team_reviews.prepare("second_opinion", "x", profile("claude"))
        with self.assertRaisesRegex(ValueError, "dos motores"):
            team_reviews.prepare("committee", "x", profile("agy", "agy"))


class ExecutorDetailTests(BackgroundDelegationTests):
    """Reuses that harness: one engine playing principal and executor."""

    async def test_the_principal_stays_free_and_gets_the_report_later(self) -> None:
        self.skipTest("covered there")

    async def test_background_work_can_be_stopped_and_is_listed_as_waiting(self) -> None:
        self.skipTest("covered there")

    async def test_the_report_and_conversation_of_a_task_can_be_read(self) -> None:
        self.engine.executor_may_finish.set()

        async def read_messages(*_args: object) -> list[dict[str, Any]]:
            return [{"role": "user", "text": "crea el informe"}, {"role": "assistant", "text": "Hecho: informe.txt"}]

        self.engine.read_messages = read_messages  # type: ignore[attr-defined]
        events = await asyncio.wait_for(self.turn("encarga el informe"), 20)
        oid, delegation = events[-1]["orchestration_id"], next(e for e in events if e["type"] == "delegation")

        async def finished() -> bool:
            detail = await self.detail(oid)
            return not detail["background"] and not detail["running"] and detail["messages"][-1]["role"] == "principal"

        await self.until(finished)
        read = self.endpoint("/orchestrations/{orchestration_id}/delegations/{delegation_id}", "GET")
        detail = await read(oid, delegation["delegation_id"])
        self.assertEqual((detail["engine"], detail["instruction"]), ("agy", "crea el informe"))
        self.assertIn("Hecho: informe.txt", detail["report"])
        self.assertEqual(len(detail["messages"]), 2)

        store = self.app_store(oid)
        knowledge = mock.Mock()
        grant = McpGrant.__new__(McpGrant)
        grant.role, grant.orchestration_id = "principal", oid
        text = await run_tool(grant, "loro_read_report", {"delegation_id": delegation["delegation_id"]},
                              knowledge, None, (), store)  # type: ignore[arg-type]
        self.assertIn("Hecho: informe.txt", str(text))
        grant.role = "agent"
        with self.assertRaises(ToolError):
            await run_tool(grant, "loro_read_report", {"delegation_id": "x"}, knowledge, None, (), store)  # type: ignore[arg-type]

    def app_store(self, _oid: str) -> Any:
        from loro_api.orchestrator import OrchestrationStore

        return OrchestrationStore(self.cfg.data_dir / "orchestrations.sqlite3")


del BackgroundDelegationTests


if __name__ == "__main__":
    unittest.main()
