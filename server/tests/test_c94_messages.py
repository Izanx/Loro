"""C-94 B: what the principal hears about queued tasks, reports and checks."""

import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest import mock

from fastapi import FastAPI

from loro_api import i18n
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.orchestrator import (
    ChildTurn,
    Delegation,
    Executor,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    choose_executor,
    run_orchestration,
)
from loro_api.routes import orchestrator as routes

PREFERRED = "sonnet-base"
BEST = "codex-medio"
REPORT_BODY = " ".join(f"finding {i}" for i in range(500))
REPORT = REPORT_BODY + "\n\n## Report\nChanges: no files\nCommands: —\nPending: none\nRisks: low\nStatus: done"


async def no_messages(_engine: str, _conversation: str) -> list[dict[str, Any]]:
    return []


async def save(fn: Any, *args: Any) -> Any:
    return fn(*args)


class C94MessagesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.grant = McpGrant("token", "agy", folder.name, "turn", self.root, self.root, self.root,
                              role="principal", executor_ids=[PREFERRED, BEST])
        self.profile = OrchestratorProfile(
            principal=Participant("agy"),
            executors=[Executor("claude", id=PREFERRED, aptitudes={"revision": 3}),
                       Executor("codex", id=BEST, aptitudes={"revision": 5})],
            decision_mode="quality",
        )
        self.available = {"agy", "claude", "codex"}
        self.addCleanup(i18n.set_language, i18n.language())
        i18n.set_language("es")

    async def call(self, tool: str, **args: Any) -> str:
        return await run_tool(self.grant, tool, args, mock.Mock(), no_messages, ())

    async def test_tool_defers_assignment_and_principal_gets_actual_choice_and_report(self) -> None:
        response = await self.call("loro_delegate", instruction="Inspect the project", executor=PREFERRED,
                                   area="revision", difficulty="alta", writes=False)
        self.assertIn("decidirá la asignación al lanzar el encargo", response)
        store = OrchestrationStore(self.root / "orchestrations.sqlite3")
        store.initialize()
        orchestration = store.create("Review", str(self.root), self.profile)
        report_prompts: list[str] = []

        async def run_child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            if turn.role == "executor":
                response = REPORT
            elif turn.round_no == 0:
                turn.mcp_delegations.extend(self.grant.delegations)
                response = "Delegated."
            else:
                report_prompts.append(turn.prompt)
                response = "Done."
            yield {"type": "done", "response": response}

        events = [event async for event in run_orchestration(
            orchestration=orchestration, profile=self.profile, prompt="Review the project", store=store,
            run_child=run_child, files_changed=lambda _events: [], save=save, available=lambda: self.available,
        )]
        assignment = next(event for event in events if event["type"] == "delegation")
        self.assertEqual(assignment["executor_id"], BEST)
        reason = assignment["selection_reason"]
        self.assertIn("sonnet-base tiene aptitud 3 en revision", reason)
        self.assertIn("alta exige al menos 4", reason)
        (prompt,) = report_prompts
        self.assertIn(reason, prompt)
        self.assertIn(REPORT_BODY[:600].rstrip(), prompt)
        self.assertIn("Estado: terminado", prompt)
        self.assertIn("Cambios: no files", prompt)
        self.assertIn(f"léelo entero con loro_read_report (delegation_id={assignment['delegation_id']})", prompt)
        self.assertNotIn(REPORT_BODY, prompt)
        saved = next(message["text"] for message in store.messages(orchestration["id"]) if message["role"] == "report")
        self.assertIn(REPORT, saved)

    async def test_score_gap_explains_why_an_eligible_preference_was_replaced(self) -> None:
        request = Delegation("Review", executor_id=PREFERRED, area="revision")
        worker, _, reason = await choose_executor(self.profile, request, str(self.root), None, self.available, set())
        self.assertEqual(worker.id if worker else None, BEST)
        self.assertIn("sonnet-base obtuvo 9 puntos y la mejor puntuación es 15", reason)
        self.assertIn("2 puntos o menos", reason)

    async def test_invalid_delegation_fields_report_value_and_allowed_values(self) -> None:
        cases = {
            "area": ("archivos", "interfaz, codigo-complejo, codigo-sencillo, comandos, revision, "
                                  "pruebas, documentacion, investigacion, refactor"),
            "difficulty": ("urgente", "baja, media, alta"),
            "writes": ("yes", "booleano (true o false)"),
        }
        for field, (value, allowed) in cases.items():
            with self.subTest(field=field), self.assertRaises(ToolError) as error:
                await self.call("loro_delegate", instruction="Inspect the project", **{field: value})
            for expected in (field, repr(value), allowed):
                self.assertIn(expected, str(error.exception))
        self.assertEqual(self.grant.delegations, [])

    async def test_ask_user_identifies_options_that_are_too_long(self) -> None:
        long_option = "Long second option " + "x" * 110
        with self.assertRaisesRegex(ToolError, r"opción 2 .*Long second option.*129 caracteres.*120"):
            await self.call("loro_ask_user", question="Choose one", options=["Short", long_option])
        self.assertEqual(self.grant.questions, [])
        limit = "x" * 120
        await self.call("loro_ask_user", question="Choose one", options=[limit], recommended=limit)
        self.assertEqual(self.grant.questions[0]["recommended"], limit)

    async def test_ask_user_requires_the_exact_recommended_option(self) -> None:
        with self.assertRaisesRegex(ToolError, r"'Second  option'.*coincidir exactamente"):
            await self.call("loro_ask_user", question="Choose one", options=["First", "Second option"],
                            recommended="Second  option")
        self.assertEqual(self.grant.questions, [])

    async def test_project_verification_uses_600_seconds_independently_of_mcp_actions(self) -> None:
        ctx = mock.Mock()
        ctx.cfg_mgr.data_dir = self.root
        ctx.cfg_mgr.config.mcp_action_timeout = 240
        registered = routes.register(FastAPI(), ctx)
        self.profile.background = True
        (self.root / "Makefile").write_text("test:\n\ttrue\n", encoding="utf-8")  # the project's own `test` command is `make test`
        with (mock.patch.object(routes.worktrees, "repo_root", return_value=self.root),
              mock.patch.object(routes.project_secrets, "values_for", return_value={}),
              mock.patch.object(routes.project_secrets, "environment", return_value={"PATH": "/bin"}),
              mock.patch.object(routes, "run_check", return_value="OK") as run_check):
            task_tools = registered["parallel_tools_for"]({"id": "test", "workdir": str(self.root)}, self.profile)
            self.assertIsNotNone(task_tools)
            self.assertIsNotNone(task_tools.check)
            self.assertEqual(await task_tools.check("test"), "OK")
        run_check.assert_called_once_with("make test", str(self.root), 600, {"PATH": "/bin"})
        self.assertEqual(ctx.cfg_mgr.config.mcp_action_timeout, 240)
