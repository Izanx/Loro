"""C-40: a permission nobody answers in the background is abandoned, and agy's silence limit waits for it.
C-41: an executor out of quota in the background is replaced like in the foreground."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from fakes import ScriptedRegistry, python_program
from starlette.requests import Request

from loro_api import server
from loro_api.adapters.agy import AgyAdapter
from loro_api.adapters.base import AgentRunContext
from loro_api.config import ConfigManager
from loro_api.orchestrator import (
    ChildTurn,
    MergeOutcome,
    OrchestrationStore,
    OrchestratorProfile,
    ParallelTools,
    run_orchestration,
    save_profile,
)
from loro_api.schemas import PermissionDecisionRequest
from loro_api.server_shared import send_permission_decision

# ----- C-40: permissions in the background ---------------------------------------------------------


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Stdin:
    written: list[bytes] = []

    def write(self, data: bytes) -> None:
        Stdin.written.append(data)

    async def drain(self) -> None:
        pass


class AsksPermission:
    """Principal and executor on one engine; the executor asks a permission and waits for the answer,
    or until its process is stopped."""

    engine_id = "agy"
    display_name = "Team"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.asked = asyncio.Event()
        self.principal_prompts: list[str] = []
        self.executor_end = ""
        self.asks_owner: dict[str, bool] = {}  # 72: who may ask the owner (only executors)

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        folder = Path(kwargs["workdir"] or ctx.load_state()["workdir"])
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, prompt=prompt, text="", steps=[])
            try:
                if "crea el informe" in prompt and "executor=" not in ctx.system_wrapper:
                    self.asks_owner["executor"] = bool(ctx.extra.get("asks_owner"))
                    async for ev in self.executor(ctx, folder):
                        yield ev
                    return
                self.principal_prompts.append(prompt)
                self.asks_owner["principal"] = bool(ctx.extra.get("asks_owner"))
                turn = re.search(r"turn=([0-9a-f]{8,64})", ctx.system_wrapper)
                answer = (f"Lo encargo.\n[[LORO:delegate turn={turn.group(1)}]]\ncrea el informe\n[[/LORO]]"
                          if prompt.endswith("encarga el informe") and turn else "Respuesta del principal.")
                yield {"type": "init", "conversation_id": "c-team"}
                yield {"type": "delta", "text": answer}
                yield {"type": "done", "conversation_id": "c-team", "response": answer}
            finally:
                ctx.runtime["running"] = False

    async def executor(self, ctx: Any, folder: Path) -> Any:
        proc = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(60)", start_new_session=True)
        answered = asyncio.Event()
        ctx.runtime.update(active_proc=proc, active_stdin=Stdin(), pending_permission_id="perm-1",
                           permission_answered=answered.set)
        yield {"type": "init", "conversation_id": "c-exec"}
        yield {"type": "permission_request", "request_id": "perm-1", "tool_name": "Bash", "detail": "ls",
               "title": "Permitir Bash"}
        self.asked.set()
        waiting = [asyncio.ensure_future(answered.wait()), asyncio.ensure_future(proc.wait())]
        await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
        for task in waiting:
            task.cancel()
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        ctx.runtime.update(active_proc=None, active_stdin=None, pending_permission_id=None)
        if not answered.is_set():
            self.executor_end = "stopped"
            yield {"type": "cancelled", "message": "Detenido"}
            return
        self.executor_end = "answered"
        (folder / "informe.txt").write_text("listo", encoding="utf-8")
        yield {"type": "delta", "text": "Hecho: informe.txt"}
        yield {"type": "done", "conversation_id": "c-exec", "response": "Hecho: informe.txt"}


class BackgroundPermissionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           check=True, capture_output=True)
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = AsksPermission()
        for patcher in (mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
                        mock.patch.object(server, "BACKGROUND_RETRY_SECONDS", 0.05),
                        mock.patch("loro_api.live_run.ABANDONED_PERMISSION_SECONDS", 0.6)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}, "background": True}))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def turn(self, prompt: str) -> list[dict[str, Any]]:
        body = json.dumps({"prompt": prompt, "workdir": str(self.project)}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def detail(self, oid: str) -> dict[str, Any]:
        return await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid)

    async def until(self, condition: Any, seconds: float = 10) -> None:
        for _ in range(int(seconds / 0.05)):
            if await condition():
                return
            await asyncio.sleep(0.05)
        self.fail("it never happened")

    async def abandoned(self, oid: str) -> list[dict[str, Any]]:
        items = (await self.endpoint("/inbox", "GET")())["items"]
        return [i for i in items if i["kind"] == "abandoned" and i["conversation_id"] == oid]

    async def test_an_unanswered_executor_permission_is_denied_and_the_work_goes_on(self) -> None:
        # 72 replaces C-40's cancel for executors: the request is denied and the executor goes on without it.
        Stdin.written.clear()
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        oid = done["orchestration_id"]
        await asyncio.wait_for(self.engine.asked.wait(), 10)

        async def reported() -> bool:
            detail = await self.detail(oid)
            return not detail["background"] and not detail["running"] and len(self.engine.principal_prompts) == 2

        await self.until(reported)
        self.assertEqual(self.engine.executor_end, "answered")
        [decision] = [json.loads(line) for line in Stdin.written]
        self.assertEqual(decision["request_id"], "perm-1")
        self.assertFalse(decision["approved"])
        self.assertEqual(await self.abandoned(oid), [])  # nothing was cancelled

    async def test_an_executor_permission_waits_in_the_inbox_with_its_engine(self) -> None:
        with mock.patch("loro_api.live_run.ABANDONED_PERMISSION_SECONDS", 30):
            done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
            oid = done["orchestration_id"]
            await asyncio.wait_for(self.engine.asked.wait(), 10)
            items = (await self.endpoint("/inbox", "GET")())["items"]
            [item] = [i for i in items if i["kind"] == "permission"]
            self.assertEqual(item["conversation_id"], oid)
            self.assertEqual(item["engine"], "orchestrator")
            self.assertEqual(item["executor_engine"], "agy")
            self.assertEqual(item["request_id"], "perm-1")
            self.assertIn("pide permiso", item["title"])
            self.assertEqual(item["detail"], "Permitir Bash")
            self.assertEqual(self.engine.asks_owner, {"principal": False, "executor": True})
            # The background board says what it asks, for the card under the answer.
            [row] = (await self.detail(oid))["team"]
            self.assertEqual(row["permission"]["request_id"], "perm-1")
            self.assertEqual(row["permission"]["executor_engine"], "agy")
            await self.endpoint("/chat/permission", "POST")(PermissionDecisionRequest(approved=True, request_id="perm-1"))

            async def reported() -> bool:
                return len(self.engine.principal_prompts) == 2 and not (await self.detail(oid))["background"]

            await self.until(reported)
            self.assertEqual(self.engine.executor_end, "answered")

    async def test_an_answer_in_time_lets_the_work_go_on(self) -> None:
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        oid = done["orchestration_id"]
        await asyncio.wait_for(self.engine.asked.wait(), 10)
        await self.endpoint("/chat/permission", "POST")(PermissionDecisionRequest(approved=True, request_id="perm-1"))

        async def reported() -> bool:
            detail = await self.detail(oid)
            return not detail["background"] and not detail["running"] and len(self.engine.principal_prompts) == 2

        await self.until(reported)
        await asyncio.sleep(1)  # past the deadline: nothing is abandoned afterwards
        self.assertEqual(self.engine.executor_end, "answered")
        self.assertEqual(await self.abandoned(oid), [])
        self.assertEqual((self.project / "informe.txt").read_text(encoding="utf-8"), "listo")


# ----- C-40: agy's silence limit -----------------------------------------------------------------------

# «Ask» with agy goes through `agy acp`.
FAKE_AGY = """
import json, sys
def send(m): print(json.dumps({"jsonrpc": "2.0", **m}), flush=True)
for line in sys.stdin:
    m = json.loads(line); method = m.get("method")
    if method == "initialize":
        send({"id": m["id"], "result": {"protocolVersion": 1, "agentCapabilities": {}}})
    elif method == "session/new":
        send({"id": m["id"], "result": {"sessionId": "c1"}})
    elif method == "session/prompt":
        send({"id": "p1", "method": "session/request_permission", "params": {
            "toolCall": {"toolCallId": "a", "name": "run_command", "rawInput": {"CommandLine": "ls"}},
            "options": [{"optionId": "allow", "kind": "allow_once"}, {"optionId": "deny", "kind": "reject_once"}]}})
        sys.stdin.readline()  # the user's answer
        send({"method": "session/update", "params": {"sessionId": "c1", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "hecho"}}}})
        send({"id": m["id"], "result": {"stopReason": "end_turn"}})
    elif method:
        send({"id": m["id"], "result": {}})
"""


class AgySilenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_silence_does_not_count_while_a_permission_waits(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        script = python_program(folder, "agy", FAKE_AGY)
        cfg = ConfigManager(data_dir=folder / "data").config
        cfg.default_workdir = str(folder)
        settings = cfg.engine("agy")
        settings.bin = str(script)
        settings.timeout_seconds = -14  # silence limit of 1 s
        runtime: dict[str, Any] = {"unread_cids": set()}
        state = {"workdir": str(folder), "safe_mode": True, "conversation_id": None}
        ctx = AgentRunContext(cfg=cfg, runtime=runtime, download_registry={}, load_state=lambda: state,
                              save_state=lambda _s: None, add_recent_workdir=lambda _s, _w: None,
                              exec_lock=asyncio.Lock(), state_lock=asyncio.Lock())
        events: list[dict[str, Any]] = []
        asked = asyncio.Event()

        async def consume() -> None:  # the adapter keeps running on its own, as in a real turn
            async for ev in AgyAdapter().stream_prompt(ctx, "hola", model="m", conversation_id=""):
                events.append(ev)
                if ev["type"] == "permission_request":
                    asked.set()

        with mock.patch("loro_api.adapters.agy.agy_env", return_value=None):
            run = asyncio.create_task(consume())
            await asyncio.wait_for(asked.wait(), 10)
            await asyncio.sleep(3.5)  # the user takes longer than the silence limit to answer
            request = next(ev["request_id"] for ev in events if ev["type"] == "permission_request")
            self.assertTrue(await send_permission_decision([runtime], True, request))
            await asyncio.wait_for(run, 10)
        self.assertEqual(events[-1]["type"], "done", events)
        self.assertEqual(events[-1]["response"], "hecho")


# ----- C-41: executors out of quota in the background ----------------------------------------------------

TEAM = {"principal": {"engine": "agy"}, "max_rounds": 3, "background": True, "quota_policy": "auto"}


def worker(executor_id: str, engine: str, default: bool = False) -> dict[str, Any]:
    return {"id": executor_id, "engine": engine, "default": default}


class BackgroundQuotaTests(unittest.TestCase):
    def run_background(self, profile: dict[str, Any], quota: set[str], effects: bool = False,
                       ) -> tuple[list[dict[str, Any]], list[ChildTurn], OrchestrationStore, str]:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        store = OrchestrationStore(root / "o.sqlite3")
        store.initialize()
        prof = OrchestratorProfile.from_dict(profile)
        orch = store.create("t", str(root), prof)
        calls: list[ChildTurn] = []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            calls.append(turn)
            engine = turn.participant.engine
            yield {"type": "init", "conversation_id": f"{engine}-{len(calls)}"}
            if turn.role == "executor" and engine in quota:
                yield {"type": "error", "message": "usage limit", "error_kind": "quota", "had_effects": effects}
                return
            if turn.role == "executor":
                text = f"hecho por {engine}"
            else:
                text = f"Encargo.\n[[LORO:delegate turn={turn.turn_id}]]\nHaz la tarea\n[[/LORO]]"
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": f"{engine}-{len(calls)}", "response": text}

        async def create(name: str) -> Any:
            (root / name).mkdir()
            return SimpleNamespace(workdir=root / name)

        async def finish(_tree: Any, _id: str, apply: bool = True, **_kw: Any) -> MergeOutcome:
            return MergeOutcome(apply, "", [])

        async def remove(_tree: Any) -> None:
            pass

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        handed: list[Any] = []

        async def go() -> list[dict[str, Any]]:
            events = [ev async for ev in run_orchestration(
                orchestration=orch, profile=prof, prompt="Haz algo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "claude", "codex", "opencode"},
                parallel=ParallelTools(create, finish, remove), hand_off=lambda batch, _what: handed.append(batch),
            )]
            self.assertEqual(events[-1].get("background"), 1, events)
            return [ev async for ev in handed[0]]  # what goes on in the background

        return asyncio.run(go()), calls, store, orch["id"]

    @staticmethod
    def executors(calls: list[ChildTurn]) -> list[str]:
        return [t.participant.engine for t in calls if t.role == "executor"]

    def test_more_than_one_replacement_from_the_team(self) -> None:
        profile = {**TEAM, "executors": [worker("claude-1", "claude", True), worker("codex-1", "codex"),
                                         worker("opencode-1", "opencode")]}
        events, calls, _store, _oid = self.run_background(profile, {"claude", "codex"})
        self.assertEqual(self.executors(calls), ["claude", "codex", "opencode"])
        self.assertEqual([(e["from"], e["to"]) for e in events if e["type"] == "substitution"],
                         [("claude", "codex"), ("codex", "opencode")])
        report = next(e for e in events if e["type"] == "report")
        self.assertEqual((report["executor_id"], report["text"].split("\n")[0]), ("opencode-1", "hecho por opencode"))

    def test_a_fallback_engine_takes_over_when_nobody_in_the_team_can(self) -> None:
        profile = {**TEAM, "executors": [worker("claude-1", "claude", True)], "fallback_engines": ["codex"]}
        events, calls, store, oid = self.run_background(profile, {"claude"})
        self.assertEqual(self.executors(calls), ["claude", "codex"])
        sub = next(e for e in events if e["type"] == "substitution")
        self.assertEqual((sub["from"], sub["to"]), ("claude", "codex"))
        report = next(e for e in events if e["type"] == "report")
        self.assertEqual(report["engine"], "codex")
        self.assertTrue(report["executor_id"].startswith("fallback-codex-"))
        self.assertFalse(any(e["type"] == "executor_error" for e in events))
        self.assertTrue(any(m["meta"].get("substitution") for m in store.messages(oid)))

    def test_after_effects_it_is_replaced_too_and_everyone_is_told(self) -> None:
        profile = {**TEAM, "executors": [worker("claude-1", "claude", True), worker("codex-1", "codex")]}
        events, calls, _store, _oid = self.run_background(profile, {"claude"}, effects=True)
        self.assertEqual(self.executors(calls), ["claude", "codex"])
        replacement = [t for t in calls if t.role == "executor"][-1]
        self.assertIn("estado real", replacement.prompt)  # the new executor checks what was left
        principal = next(e for e in events if e["type"] == "_principal_prompt")["text"]
        self.assertIn("después de ejecutar comandos o editar archivos). Sigue Codex", principal)  # and the principal knows
        self.assertIn("hecho por codex", principal)

    def test_attempts_end_when_no_engine_is_left(self) -> None:
        profile = {**TEAM, "executors": [worker("claude-1", "claude", True), worker("codex-1", "codex")],
                   "fallback_engines": ["opencode"]}
        events, calls, _store, _oid = self.run_background(profile, {"claude", "codex", "opencode"})
        self.assertEqual(self.executors(calls), ["claude", "codex", "opencode"])  # each engine once, no loop
        self.assertEqual(len([e for e in events if e["type"] == "executor_error"]), 1)
        self.assertIn("El ejecutor falló", next(e for e in events if e["type"] == "_principal_prompt")["text"])


if __name__ == "__main__":
    unittest.main()
