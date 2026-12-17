"""Task 73: with «Show the plan before delegating», the principal first answers with a plan in a read-only turn;
nothing is delegated until the owner says «Go ahead»; «Change» redoes it and «Cancel» drops it."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import ScriptedRegistry
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import run_tool
from loro_api.orchestration_live import build_live
from loro_api.orchestrator import (
    ChildTurn,
    Delegation,
    Executor,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    principal_instructions,
    run_orchestration,
    save_profile,
)
from loro_api.orchestrator.plan import (
    APPROVED,
    CANCELLED,
    PENDING,
    REPLACED,
    approved_note,
    pending_plan,
    steps_for,
)


async def _save(fn: Any, *args: Any) -> Any:
    return fn(*args)


def _profile(**raw: Any) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({
        "principal": {"engine": "claude"},
        "executors": [{"engine": "codex", "id": "c1", "default": True}, {"engine": "agy", "id": "a1"}],
        "plan_first": True, **raw,
    })


class ProfileTests(unittest.TestCase):
    def test_the_option_is_off_by_default_and_kept(self) -> None:
        self.assertFalse(OrchestratorProfile.from_dict({"principal": {"engine": "claude"}}).plan_first)
        profile = _profile()
        self.assertTrue(profile.plan_first)
        self.assertTrue(OrchestratorProfile.from_dict(profile.as_dict()).plan_first)

    def test_the_principal_is_told_only_in_a_plan_turn(self) -> None:
        profile = _profile()
        self.assertIn("loro_delegate", principal_instructions(profile, "t1", mcp=True, round_no=0, plan_turn=True))
        plan_text = principal_instructions(profile, "t1", mcp=True, round_no=0, plan_turn=True)
        normal = principal_instructions(profile, "t1", mcp=True, round_no=0)
        self.assertGreater(len(plan_text), len(normal))
        self.assertTrue(plan_text.startswith(normal[:200]))


class StepTests(unittest.TestCase):
    def test_tasks_share_a_step_only_with_separate_declared_scopes(self) -> None:
        a = Delegation("a", scope=["app/"])
        b = Delegation("b", scope=["server/"])
        c = Delegation("c", scope=["server/x.py"])  # overlaps with b
        d = Delegation("d")  # no scope: alone
        self.assertEqual(steps_for([a, b, c, d], 2), [1, 1, 2, 3])
        self.assertEqual(steps_for([a, b, c], 1), [1, 2, 3])
        self.assertEqual(steps_for([], 3), [])


class LoopTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = OrchestrationStore(Path(folder.name) / "orch.sqlite3")
        self.store.initialize()
        self.turns: list[ChildTurn] = []

    def run_turn(self, profile: OrchestratorProfile, principal: Any, plan_turn: bool) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        orch = self.store.create("t", "/tmp", profile)

        async def run_child(turn: ChildTurn) -> Any:
            self.turns.append(turn)
            if turn.role == "executor":
                yield {"type": "done", "conversation_id": "e1", "response": "## Report\nStatus: done"}
                return
            async for ev in principal(turn):
                yield ev

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="Arregla el login", store=self.store, run_child=run_child,
                files_changed=lambda _e: [], save=_save, plan_turn=plan_turn)]

        return orch, asyncio.run(go())

    def test_a_plan_turn_reads_only_and_its_delegations_become_the_plan(self) -> None:
        async def principal(turn: ChildTurn) -> Any:
            turn.mcp_delegations.append({"instruction": "Arregla el formulario\nen app/login", "executor": "a1",
                                         "scope": ["app/"], "writes": True, "verification": "make test"})
            turn.mcp_delegations.append({"instruction": "Ajusta la API", "scope": ["server/"], "writes": True})
            yield {"type": "delta", "text": "Primero el formulario y luego la API."}
            yield {"type": "done", "conversation_id": "p1", "response": "Primero el formulario y luego la API."}

        orch, events = self.run_turn(_profile(max_parallel=2), principal, plan_turn=True)
        self.assertEqual([t.role for t in self.turns], ["principal"])  # no executor ran
        self.assertTrue(self.turns[0].read_only)
        self.assertNotIn("delegation", [ev["type"] for ev in events])
        plan = next(ev["plan"] for ev in events if ev["type"] == "plan")
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["plan"], plan)
        self.assertEqual(done["response"], "Primero el formulario y luego la API.")
        self.assertEqual(plan["status"], PENDING)
        self.assertEqual([item["n"] for item in plan["items"]], [1, 2])
        first, second = plan["items"]
        self.assertEqual((first["executor_id"], first["engine"]), ("a1", "agy"))
        self.assertEqual(first["title"], "Arregla el formulario")
        self.assertIn("Comprobación: make test", first["instruction"])
        self.assertEqual(second["executor_id"], "c1")
        # No parallel tools in this orchestration: one after the other, one round each.
        self.assertEqual([item["step"] for item in plan["items"]], [1, 2])
        self.assertEqual((plan["rounds"], plan["max_rounds"]), (2, 3))
        saved = self.store.messages(orch["id"])[-1]
        self.assertEqual((saved["role"], saved["meta"]["plan"]["id"]), ("principal", plan["id"]))
        self.assertEqual(pending_plan(self.store.messages(orch["id"])), plan)

    def test_text_blocks_also_become_the_plan(self) -> None:
        async def principal(turn: ChildTurn) -> Any:
            text = f"El plan.\n[[LORO:delegate turn={turn.turn_id}]]\nEscribe los tests\n[[/LORO]]"
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": "p1", "response": text}

        _, events = self.run_turn(_profile(), principal, plan_turn=True)
        self.assertEqual([t.role for t in self.turns], ["principal"])
        self.assertEqual(events[-1]["plan"]["items"][0]["title"], "Escribe los tests")
        self.assertEqual(events[-1]["response"], "El plan.")

    def test_a_plan_turn_without_delegations_is_a_plain_answer(self) -> None:
        async def principal(turn: ChildTurn) -> Any:
            yield {"type": "delta", "text": "Son las tres."}
            yield {"type": "done", "conversation_id": "p1", "response": "Son las tres."}

        orch, events = self.run_turn(_profile(), principal, plan_turn=True)
        self.assertNotIn("plan", events[-1])
        self.assertEqual(events[-1]["response"], "Son las tres.")
        self.assertIsNone(pending_plan(self.store.messages(orch["id"])))

    def test_without_the_plan_turn_delegations_run_as_always(self) -> None:
        async def principal(turn: ChildTurn) -> Any:
            if len(self.turns) == 1:
                turn.mcp_delegations.append({"instruction": "Ajusta la API", "writes": True})
            yield {"type": "done", "conversation_id": "p1", "response": "Hecho."}

        _, events = self.run_turn(_profile(), principal, plan_turn=False)
        self.assertEqual([t.role for t in self.turns], ["principal", "executor", "principal"])
        self.assertFalse(any(t.read_only for t in self.turns))
        self.assertNotIn("plan", [ev["type"] for ev in events])


class StoreTests(unittest.TestCase):
    def test_status_changes_once_and_only_from_pending(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "orch.sqlite3")
            store.initialize()
            orch = store.create("t", tmp, _profile())
            plan = {"id": "p1", "status": PENDING, "items": [{"n": 1, "step": 1, "instruction": "x", "executor_id": "c1"}]}
            store.add_message(orch["id"], "user", "Hazlo")
            store.add_message(orch["id"], "principal", "Plan", {"plan": plan})
            self.assertEqual(pending_plan(store.messages(orch["id"]))["id"], "p1")
            self.assertTrue(store.set_plan_status(orch["id"], "p1", APPROVED, only_from=PENDING))
            self.assertFalse(store.set_plan_status(orch["id"], "p1", APPROVED, only_from=PENDING))
            self.assertFalse(store.set_plan_status(orch["id"], "other", CANCELLED))
            self.assertIsNone(pending_plan(store.messages(orch["id"])))
            self.assertEqual(store.messages(orch["id"])[-1]["meta"]["plan"]["status"], APPROVED)
            # A message of the owner after a plan leaves it without an answer pending.
            store.add_message(orch["id"], "principal", "Otro", {"plan": {**plan, "id": "p2"}})
            store.add_message(orch["id"], "user", "Otra cosa")
            self.assertIsNone(pending_plan(store.messages(orch["id"])))

    def test_the_approved_note_lists_each_task_with_its_step_and_executor(self) -> None:
        note = approved_note({"items": [{"n": 1, "step": 1, "executor_id": "c1", "instruction": "Haz A"},
                                        {"n": 2, "step": 2, "executor_id": "a1", "instruction": "Haz B"}]})
        self.assertIn("c1", note)
        self.assertIn("Haz A", note)
        self.assertIn("Haz B", note)

    def test_the_live_view_shows_the_planned_tasks_while_the_plan_waits(self) -> None:
        orch = {"id": "o1", "title": "t", "workdir": "/tmp"}
        plan = {"id": "p1", "status": PENDING, "rounds": 1, "max_rounds": 3,
                "items": [{"n": 1, "step": 1, "title": "Haz A", "instruction": "Haz A", "executor_id": "c1", "engine": "codex",
                           "model": ""}]}
        messages = [{"seq": 1, "role": "user", "text": "x", "meta": {}, "created_at": "2026-12-10T10:00:00"},
                    {"seq": 2, "role": "principal", "text": "Plan", "meta": {"plan": plan}, "created_at": "2026-12-10T10:01:00"}]
        view = build_live(orch, _profile().as_dict(), messages)
        self.assertEqual(view["home"]["plan"]["items"][0], {"n": 1, "step": 1, "title": "Haz A", "executor_id": "c1",
                                                            "engine": "codex", "model": ""})
        messages[1]["meta"]["plan"] = {**plan, "status": CANCELLED}
        self.assertIsNone(build_live(orch, _profile().as_dict(), messages)["home"]["plan"])


class DelegateToolTests(unittest.TestCase):
    def test_in_a_plan_turn_the_tool_says_the_task_only_joins_the_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            grant = McpGrant(token="t", engine="claude", workdir=tmp, turn_id="turn1", grant_path=root / "g.json",
                             claude_config_path=root / "c.json", opencode_config_path=root / "o.json", role="principal")

            async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
                return []

            def call() -> str:
                return asyncio.run(run_tool(grant, "loro_delegate", {"instruction": "Haz A"}, mock.Mock(),
                                            no_messages, ()))

            normal = call()
            grant.plan_only = True
            planned = call()
            self.assertNotEqual(normal, planned)
            self.assertEqual(len(grant.delegations), 2)  # both are kept: the plan reads them


class Engine:
    """A fake engine for every role: the principal plans or delegates with the text block; executors report."""

    engine_id = "agy"
    display_name = "Fake"

    class capabilities:  # noqa: N801 - the shape of AgentCapabilities
        keeps_workdir = True
        supports_quotas = False
        read_only_mode = True

    def __init__(self) -> None:
        self.turns: list[dict[str, Any]] = []

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        wrapper = ctx.system_wrapper
        turn = re.search(r"\[\[LORO:delegate turn=([0-9a-f]+)", wrapper)
        planning = "PRIMERO EL PLAN" in wrapper or "PLAN FIRST" in wrapper
        self.turns.append({"mode": kwargs.get("mode"), "prompt": prompt, "planning": planning, "principal": bool(turn)})
        yield {"type": "init", "conversation_id": "conv-p" if turn else "conv-e"}
        if turn is None:
            text = "## Report\nChanges: x\nStatus: done"
        elif planning or "aprobado tu plan" in prompt or "approved your plan" in prompt:
            text = f"Plan en un paso.\n[[LORO:delegate turn={turn.group(1)}]]\nEscribe los tests\n[[/LORO]]"
        else:
            text = "Terminado."
        yield {"type": "delta", "text": text}
        yield {"type": "done", "conversation_id": "conv-p" if turn else "conv-e", "response": text}


class EndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.project = root / "repo"
        self.project.mkdir()
        self.cfg = ConfigManager(data_dir=root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = Engine()
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))  # type: ignore[arg-type]
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile(
            principal=Participant("agy"), executors=[Executor("agy", id="a1", default=True)], plan_first=True))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    @staticmethod
    def request(body: dict[str, Any]) -> Request:
        raw = json.dumps(body).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": raw, "more_body": False}

        return Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)

    async def stream(self, body: dict[str, Any]) -> Any:
        return await self.endpoint("/orchestrations/stream", "POST")(self.request({"workdir": str(self.project), **body}))

    async def events(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        response = await self.stream(body)
        return await asyncio.wait_for(
            self._read(response), 20)

    @staticmethod
    async def _read(response: Any) -> list[dict[str, Any]]:
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def plan_status(self, oid: str) -> list[str]:
        data = await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid)
        return [m["meta"]["plan"]["status"] for m in data["messages"] if (m.get("meta") or {}).get("plan")]

    async def test_go_ahead_runs_the_plan_and_only_once(self) -> None:
        events = await self.events({"prompt": "Añade tests"})
        done = events[-1]
        oid, plan = done["orchestration_id"], done["plan"]
        self.assertEqual(len(self.engine.turns), 1)
        self.assertEqual(self.engine.turns[0]["mode"], "plan")  # the engine itself only reads
        self.assertTrue(self.engine.turns[0]["planning"])
        self.assertEqual((plan["items"][0]["executor_id"], plan["items"][0]["engine"]), ("a1", "agy"))
        live = await self.endpoint("/orchestrations/{orchestration_id}/live", "GET")(oid)
        self.assertEqual(live["home"]["plan"]["id"], plan["id"])

        events = await self.events({"orchestration_id": oid, "plan_action": "approve", "plan_id": plan["id"]})
        kinds = [ev["type"] for ev in events]
        self.assertIn("delegation", kinds)
        self.assertIn("report", kinds)
        self.assertEqual(events[-1]["response"], "Terminado.")
        self.assertNotIn("plan", events[-1])
        self.assertFalse(any(t["planning"] for t in self.engine.turns[1:]))
        self.assertNotEqual(self.engine.turns[1]["mode"], "plan")
        self.assertIn("Escribe los tests", self.engine.turns[1]["prompt"])  # the approved plan, given back
        self.assertEqual(await self.plan_status(oid), [APPROVED])
        live = await self.endpoint("/orchestrations/{orchestration_id}/live", "GET")(oid)
        self.assertIsNone(live["home"]["plan"])

        turns = len(self.engine.turns)
        refused = self.endpoint("/orchestrations/stream", "POST")
        with self.assertRaises(Exception) as caught:
            await refused(self.request({"orchestration_id": oid, "plan_action": "approve", "plan_id": plan["id"]}))
        self.assertEqual(getattr(caught.exception, "status_code", None), 409)
        self.assertEqual(len(self.engine.turns), turns)

    async def test_change_redoes_the_plan_and_cancel_drops_it(self) -> None:
        first = (await self.events({"prompt": "Añade tests"}))[-1]
        oid = first["orchestration_id"]
        second = (await self.events({"orchestration_id": oid, "prompt": "Solo los del servidor"}))[-1]
        self.assertNotEqual(second["plan"]["id"], first["plan"]["id"])
        self.assertTrue(self.engine.turns[-1]["planning"])
        self.assertEqual(self.engine.turns[-1]["mode"], "plan")
        self.assertIn("Solo los del servidor", self.engine.turns[-1]["prompt"])
        self.assertTrue("cambios en el plan" in self.engine.turns[-1]["prompt"]
                        or "changes to the plan" in self.engine.turns[-1]["prompt"])
        self.assertEqual(await self.plan_status(oid), [REPLACED, PENDING])

        cancel = self.endpoint("/orchestrations/{orchestration_id}/plans/{plan_id}/cancel", "POST")
        self.assertEqual((await cancel(oid, second["plan"]["id"]))["status"], CANCELLED)
        self.assertEqual(await self.plan_status(oid), [REPLACED, CANCELLED])
        with self.assertRaises(Exception) as caught:
            await cancel(oid, second["plan"]["id"])
        self.assertEqual(getattr(caught.exception, "status_code", None), 409)
        turns = len(self.engine.turns)
        with self.assertRaises(Exception) as caught:
            await self.stream({"orchestration_id": oid, "plan_action": "approve", "plan_id": second["plan"]["id"]})
        self.assertEqual(getattr(caught.exception, "status_code", None), 409)
        self.assertEqual(len(self.engine.turns), turns)  # nothing ran


if __name__ == "__main__":
    unittest.main()
