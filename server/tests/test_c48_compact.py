"""C-48: the orchestrator's principal is told when its conversation grows long, can compact it or continue in a
new conversation with a summary, and the profile can do the latter on its own at the end of each batch."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import ScriptedRegistry
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.context_hints import long_conversation
from loro_api.orchestrator import (
    ChildTurn,
    OrchestrationStore,
    OrchestratorProfile,
    principal_context,
    run_orchestration,
    save_profile,
)

WINDOW = 200_000


def usage(tokens: int, window: int = WINDOW) -> dict[str, int]:
    return {"input_tokens": 10, "output_tokens": 5, "context_tokens": tokens, "context_window": window}


async def _save(fn: Any, *args: Any) -> Any:
    return fn(*args)


class ThresholdTests(unittest.TestCase):
    def test_the_notice_needs_the_threshold_of_the_chat(self) -> None:
        self.assertIsNone(long_conversation("claude", "", usage(100_000)))  # 50 %
        self.assertIsNone(long_conversation("claude", "", usage(138_000)))  # 69 %
        hint = long_conversation("claude", "", usage(140_000))
        assert hint is not None
        self.assertEqual((hint["percent"], hint["can_compact"]), (70, True))
        # A huge window: under 70 %, but resending 200,000 tokens each turn is already expensive.
        self.assertIsNone(long_conversation("codex", "", usage(199_000, 1_000_000)))
        hint = long_conversation("codex", "", usage(200_000, 1_000_000))
        assert hint is not None
        self.assertTrue(hint["can_compact"])


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = OrchestrationStore(Path(folder.name) / "orch.sqlite3")
        self.store.initialize()
        self.prompts: list[tuple[str | None, str]] = []

    def orchestrate(self, profile: OrchestratorProfile, tokens: int, prompt: str = "Sigue",
                    **extra: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        orch = self.store.get(extra.pop("oid")) if "oid" in extra else self.store.create("t", "/tmp", profile)
        assert orch is not None

        async def run_child(turn: ChildTurn) -> Any:
            self.prompts.append((turn.conversation_id, turn.prompt))
            yield {"type": "init", "conversation_id": turn.conversation_id or f"c-{len(self.prompts)}"}
            yield {"type": "delta", "text": "Hecho."}
            yield {"type": "done", "conversation_id": turn.conversation_id or f"c-{len(self.prompts)}",
                   "response": "Hecho.", "usage": usage(tokens)}

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt=prompt, store=self.store, run_child=run_child,
                files_changed=lambda _e: [], save=_save, **extra)]

        return orch, asyncio.run(go())

    def profile(self, **raw: Any) -> OrchestratorProfile:
        return OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, **raw})

    def test_the_notice_comes_past_the_threshold_and_not_before(self) -> None:
        orch, events = self.orchestrate(self.profile(), 100_000)
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["context_usage"]["percent"], 50)  # the meter, always
        self.assertNotIn("compact_hint", done)
        self.assertEqual(principal_context(self.store.messages(orch["id"]))[1], None)

        _, events = self.orchestrate(self.profile(), 150_000, oid=orch["id"])
        done = events[-1]
        self.assertEqual(done["compact_hint"]["percent"], 75)
        self.assertTrue(done["compact_hint"]["can_compact"])
        # Kept with the principal's answer, so it is there when the orchestration is reopened.
        meter, hint = principal_context(self.store.messages(orch["id"]))
        self.assertEqual((meter or {}).get("percent"), 75)
        self.assertEqual((hint or {}).get("percent"), 75)

    def test_compact_after_each_batch_starts_a_new_conversation_on_its_own(self) -> None:
        profile = self.profile(compact_after_batch=True)
        orch, events = self.orchestrate(profile, 160_000, work_running=lambda: False)
        notices = [ev for ev in events if ev["type"] == "context_notice"]
        self.assertEqual(len(notices), 1, events)
        self.assertTrue(notices[0]["auto"])
        self.assertEqual(events[-1]["context_notice"]["context"], "fresh")
        self.assertNotIn("compact_hint", events[-1])
        self.assertIsNone(self.store.get(orch["id"])["principal_conversation_id"])
        self.assertEqual(principal_context(self.store.messages(orch["id"])), (None, None))

        # Its next turn starts a new conversation, with the summary.
        self.orchestrate(profile, 20_000, prompt="Y ahora los tests", oid=orch["id"], work_running=lambda: False)
        conversation, prompt = self.prompts[-1]
        self.assertIsNone(conversation)
        self.assertIn("Sigue", prompt)  # the history before
        self.assertTrue(prompt.endswith("Y ahora los tests"))

    def test_compact_after_each_batch_waits_while_tasks_work_in_the_background(self) -> None:
        profile = self.profile(compact_after_batch=True)
        orch, events = self.orchestrate(profile, 160_000, work_running=lambda: True)
        self.assertFalse([ev for ev in events if ev["type"] == "context_notice"])
        self.assertEqual(events[-1]["compact_hint"]["percent"], 80)  # the user is still told
        self.assertEqual(self.store.get(orch["id"])["principal_conversation_id"], "c-1")

    def test_without_the_option_nothing_changes_on_its_own(self) -> None:
        orch, events = self.orchestrate(self.profile(), 160_000, work_running=lambda: False)
        self.assertFalse([ev for ev in events if ev["type"] == "context_notice"])
        self.assertEqual(self.store.get(orch["id"])["principal_conversation_id"], "c-1")


class Principal:
    """A fake engine playing the principal: it remembers each prompt and the conversation it was given."""

    engine_id = "agy"
    display_name = "Principal"

    class capabilities:  # noqa: N801 - the shape of AgentCapabilities
        keeps_workdir = True
        supports_quotas = False

    def __init__(self) -> None:
        self.turns: list[tuple[str, str]] = []
        self.tokens = 180_000

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt, cid = kwargs["ctx"], kwargs["prompt"], kwargs.get("conversation_id") or ""
        async with ctx.exec_lock:
            self.turns.append((cid, prompt))
            new = cid or f"conv-{len(self.turns)}"
            yield {"type": "init", "conversation_id": new}
            answer = "" if prompt == "/compact" else "Listo."
            if answer:
                yield {"type": "delta", "text": answer}
            yield {"type": "done", "conversation_id": new, "response": answer, "usage": usage(self.tokens)}


class EndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = Principal()
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))  # type: ignore[arg-type]
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict({"principal": {"engine": "agy"}}))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    @staticmethod
    def request(path: str, body: dict[str, Any] | None) -> Request:
        raw = json.dumps(body).encode() if body is not None else b""

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": raw, "more_body": False}

        return Request({"type": "http", "method": "POST", "path": path, "headers": []}, receive)

    @staticmethod
    async def events(response: Any) -> list[dict[str, Any]]:
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def turn(self, prompt: str, oid: str | None = None) -> list[dict[str, Any]]:
        body = {"prompt": prompt, "workdir": str(self.project), "orchestration_id": oid}
        response = await self.endpoint("/orchestrations/stream", "POST")(self.request("/orchestrations/stream", body))
        return await asyncio.wait_for(self.events(response), 20)

    async def detail(self, oid: str) -> dict[str, Any]:
        return dict(await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid))

    async def test_new_conversation_empties_the_principal_and_its_next_turn_has_the_summary(self) -> None:
        done = (await self.turn("Prepara la versión 2"))[-1]
        oid = done["orchestration_id"]
        self.assertEqual(done["compact_hint"]["percent"], 90)
        data = await self.detail(oid)
        self.assertEqual(data["orchestration"]["principal_conversation_id"], "conv-1")
        self.assertEqual((data["context_usage"]["percent"], data["compact_hint"]["percent"]), (90, 90))

        new = self.endpoint("/orchestrations/{orchestration_id}/new-conversation", "POST")
        answer = await new(oid, self.request("/x", None))
        self.assertTrue(answer["ok"])
        data = await self.detail(oid)
        self.assertIsNone(data["orchestration"]["principal_conversation_id"])
        self.assertEqual((data["context_usage"], data["compact_hint"]), (None, None))  # the meter starts again
        self.assertEqual(data["messages"][-1]["role"], "notice")

        self.engine.tokens = 12_000
        await self.turn("Y ahora publica", oid)
        conversation, prompt = self.engine.turns[-1]
        self.assertEqual(conversation, "")  # a new conversation of the engine
        self.assertIn("Prepara la versión 2", prompt)  # the summary of the old one
        self.assertIn("Listo.", prompt)
        self.assertIn("Y ahora publica", prompt)
        self.assertEqual((await self.detail(oid))["context_usage"]["percent"], 6)

        # Once the principal answered in its new conversation, the summary is not repeated.
        await self.turn("Gracias", oid)
        conversation, prompt = self.engine.turns[-1]
        self.assertEqual(conversation, "conv-2")
        self.assertNotIn("Prepara la versión 2", prompt)

    async def test_compact_sends_the_engine_command_in_the_principal_conversation(self) -> None:
        oid = (await self.turn("Prepara la versión 2"))[-1]["orchestration_id"]
        compact = self.endpoint("/orchestrations/{orchestration_id}/compact", "POST")
        events = await asyncio.wait_for(self.events(await compact(oid, self.request("/x", {}))), 20)
        self.assertEqual(events[-1]["type"], "done", events)
        self.assertEqual(events[-1]["context_notice"]["context"], "compacted")
        self.assertEqual(self.engine.turns[-1], ("conv-1", "/compact"))
        data = await self.detail(oid)
        self.assertEqual(data["orchestration"]["principal_conversation_id"], "conv-1")
        self.assertEqual(data["context_usage"], None)

    async def test_with_tasks_in_the_background_both_ask_for_confirmation(self) -> None:
        oid = (await self.turn("Prepara la versión 2"))[-1]["orchestration_id"]
        self.app.state.background_jobs[oid] = [mock.Mock(pending_permission_id=lambda: None, runtime={"prompt": "x"})]
        self.addCleanup(self.app.state.background_jobs.pop, oid, None)
        new = self.endpoint("/orchestrations/{orchestration_id}/new-conversation", "POST")
        compact = self.endpoint("/orchestrations/{orchestration_id}/compact", "POST")
        for action in (new, compact):
            refused = await action(oid, self.request("/x", {}))
            self.assertEqual(refused.status_code, 409)
            self.assertEqual(json.loads(refused.body)["code"], "work_running")
        self.assertEqual((await self.detail(oid))["orchestration"]["principal_conversation_id"], "conv-1")
        self.assertTrue((await new(oid, self.request("/x", {"confirm": True})))["ok"])
        self.assertIsNone((await self.detail(oid))["orchestration"]["principal_conversation_id"])

    async def test_clients_that_only_stream_use_the_kinds_of_the_stream(self) -> None:
        oid = (await self.turn("Prepara la versión 2"))[-1]["orchestration_id"]
        stream = self.endpoint("/orchestrations/stream", "POST")
        self.app.state.background_jobs[oid] = [mock.Mock(pending_permission_id=lambda: None, runtime={"prompt": "x"})]
        refused = await stream(self.request("/x", {"orchestration_id": oid, "kind": "new_conversation"}))
        self.assertEqual(json.loads(refused.body)["code"], "work_running")
        self.app.state.background_jobs.pop(oid)

        events = await self.events(await stream(self.request("/x", {"orchestration_id": oid, "kind": "compact"})))
        self.assertEqual(events[-1]["context_notice"]["context"], "compacted")
        self.assertEqual(self.engine.turns[-1], ("conv-1", "/compact"))
        events = await self.events(await stream(self.request("/x", {"orchestration_id": oid, "kind": "new_conversation"})))
        self.assertEqual([ev["type"] for ev in events], ["context_notice", "done"])
        self.assertIsNone((await self.detail(oid))["orchestration"]["principal_conversation_id"])


if __name__ == "__main__":
    unittest.main()
