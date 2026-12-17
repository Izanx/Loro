"""C-46: the final review also runs with a profile that works in the background, and the principal knows
whether it is on. C-47: the principal's answer comes out without Loro blocks and with its proposals."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import ScriptedRegistry
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.orchestrator import (
    ChildTurn,
    Executor,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    principal_instructions,
    run_orchestration,
    save_profile,
)

REVIEWER = re.compile(r"^(Eres el revisor final|You are the final reviewer)")


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Team:
    """One engine playing principal, executor and reviewer. The executor writes a file in its copy."""

    engine_id = "agy"
    display_name = "Team"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.principal_prompts: list[str] = []
        self.review_prompts: list[str] = []

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        folder = Path(kwargs["workdir"] or ctx.load_state()["workdir"])
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, prompt=prompt, text="", steps=[])
            try:
                turn = re.search(r"turn=([0-9a-f]{8,64})", ctx.system_wrapper)
                if REVIEWER.match(prompt):
                    self.review_prompts.append(prompt)
                    answer = "VEREDICTO: publicar"
                elif "crea el informe" in prompt and "executor=" not in ctx.system_wrapper:
                    (folder / "informe.txt").write_text("listo", encoding="utf-8")
                    answer = "Hecho: informe.txt"
                else:
                    self.principal_prompts.append(prompt)
                    if prompt.endswith("encarga el informe") and turn:
                        answer = f"Lo encargo.\n[[LORO:delegate turn={turn.group(1)}]]\ncrea el informe\n[[/LORO]]"
                    else:
                        answer = "Revisado: el informe está bien."
                yield {"type": "init", "conversation_id": "c-team"}
                yield {"type": "delta", "text": answer}
                yield {"type": "done", "conversation_id": "c-team", "response": answer}
            finally:
                ctx.runtime["running"] = False


class BackgroundFinalReviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           check=True, capture_output=True)
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = Team()
        for patcher in (mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
                        mock.patch("loro_api.routes.background.BACKGROUND_RETRY_SECONDS", 0.05)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}, "background": True, "final_review": True}))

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

    async def test_the_turn_that_gets_a_background_report_runs_the_final_review(self) -> None:
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        self.assertEqual((done["type"], done.get("background")), ("done", 1), done)
        self.assertEqual(self.engine.review_prompts, [])  # nothing changed yet: no review in the handing-over turn
        oid = done["orchestration_id"]
        detail = self.endpoint("/orchestrations/{orchestration_id}", "GET")

        async def reviewed() -> bool:
            messages = (await detail(oid))["messages"]
            return any(m["role"] == "report" and (m.get("meta") or {}).get("review") for m in messages) \
                and messages[-1]["role"] == "principal" and not (await detail(oid))["running"]

        for _ in range(300):
            if await reviewed():
                break
            await asyncio.sleep(0.05)
        else:
            self.fail(f"the final review never ran: {self.engine.review_prompts} {(await detail(oid))['messages']}")
        self.assertEqual((self.project / "informe.txt").read_text(encoding="utf-8"), "listo")
        self.assertEqual(len(self.engine.review_prompts), 1)
        self.assertIn("informe.txt", self.engine.review_prompts[0])  # the files the copy's merge changed


async def _save(fn: Any, *args: Any) -> Any:
    return fn(*args)


class PrincipalChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = OrchestrationStore(self.root / "o.sqlite3")
        self.store.initialize()

    def test_the_principal_is_told_whether_the_final_review_is_on(self) -> None:
        on = OrchestratorProfile(principal=Participant("claude"), final_review=True)
        off = OrchestratorProfile(principal=Participant("claude"))
        self.assertIn("revisión final está ACTIVADA", principal_instructions(on, "t" * 16, mcp=True, round_no=0))
        self.assertIn("revisión final está DESACTIVADA", principal_instructions(off, "t" * 16, mcp=True, round_no=0))

    def test_a_patch_the_principal_applies_by_hand_goes_to_the_final_review(self) -> None:
        profile = OrchestratorProfile(principal=Participant("claude"), final_review=True,
                                      executors=[Executor("codex", id="c1", default=True)])
        orch = self.store.create("t", str(self.root), profile)
        folder: dict[str, tuple[int, int]] = {}
        reviews: list[str] = []

        async def snapshot() -> dict[str, tuple[int, int]]:
            return dict(folder)

        async def run_child(turn: ChildTurn) -> Any:
            if turn.role == "executor":  # the reviewer
                reviews.append(turn.prompt)
                yield {"type": "done", "response": "VEREDICTO: publicar"}
                return
            folder[str(self.root / "app.py")] = (1, 10)  # `git apply` of a patch set aside by a merge
            yield {"type": "delta", "text": "Apliqué el parche."}
            yield {"type": "done", "conversation_id": "p1", "response": "Apliqué el parche."}

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="aplica el parche", store=self.store,
                run_child=run_child, files_changed=lambda _e: [], save=_save, snapshot=snapshot)]

        events = asyncio.run(go())
        self.assertEqual(events[-1]["type"], "done", events)
        self.assertEqual(len(reviews), 1, events)
        self.assertIn("app.py", reviews[0])


class PrincipalAnswerTests(unittest.TestCase):
    """C-47: the principal's answer as the plain chat leaves it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = OrchestrationStore(self.root / "o.sqlite3")
        self.store.initialize()
        self.profile = OrchestratorProfile(principal=Participant("claude"))
        self.orch = self.store.create("t", str(self.root), self.profile)

    def orchestrate(self, raw: str, done_extra: dict[str, Any]) -> list[dict[str, Any]]:
        async def run_child(turn: ChildTurn) -> Any:
            text = raw.replace("TURN", turn.turn_id)
            yield {"type": "delta", "text": text}
            # The runner (finish_knowledge_turn) already read the proposals and cleaned the title from `response`.
            yield {"type": "done", "conversation_id": "p1", "response": "limpia", **done_extra}

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=self.orch, profile=self.profile, prompt="hola", store=self.store,
                run_child=run_child, files_changed=lambda _e: [], save=_save)]

        return asyncio.run(go())

    def test_the_answer_comes_out_without_loro_blocks(self) -> None:
        raw = ("Hecho: he revisado el informe.\n"
               "[[LORO:title turn=TURN]]\nRevisión del informe\n[[/LORO]]\n"
               "[[LORO:memory turn=TURN scope=project category=entorno]]\nlos tests van con unittest\n[[/LORO]]\n"
               "[[LORO:skill turn=TURN scope=project name=probar]]\ndescription: cómo probar\n# Probar\n[[/LORO]]\n")
        events = self.orchestrate(raw, {})
        done = events[-1]
        self.assertEqual((done["type"], done["response"]), ("done", "Hecho: he revisado el informe."), events)
        saved = [m for m in self.store.messages(self.orch["id"]) if m["role"] == "principal"][-1]
        self.assertEqual(saved["text"], "Hecho: he revisado el informe.")

    def test_a_block_quoted_in_the_middle_of_the_answer_stays(self) -> None:
        raw = "Escribe esto al final: [[LORO:memory …]] y ciérralo.\nNada más."
        self.assertEqual(self.orchestrate(raw, {})[-1]["response"], raw)

    def test_the_final_done_carries_the_principal_proposals(self) -> None:
        memory = {"id": "m1", "text": "los tests van con unittest"}
        skill = {"id": "s1", "name": "probar"}
        done = self.orchestrate("Hecho.", {"memory_proposals": [memory], "skill_proposals": [skill]})[-1]
        self.assertEqual(done["memory_proposals"], [memory])
        self.assertEqual(done["skill_proposals"], [skill])
        plain = self.orchestrate("Hecho.", {})[-1]
        self.assertNotIn("memory_proposals", plain)
        self.assertNotIn("skill_proposals", plain)


if __name__ == "__main__":
    unittest.main()
