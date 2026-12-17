"""C-60: every turn of an orchestration tells the open clients when it starts and ends.

The web asks the server again only when the socket says something moved (REV-069). The «Live» view hears
`orchestration_live`, `orchestration_update` and `team`; the marks of the list hear `activity`. A principal turn
that started without saying so (the owner answered a card, a report arrived) left «Waiting for your answer» on
screen while the principal was already working.
"""

import asyncio
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import wait_until
from fakes import ScriptedRegistry
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.live_run import LiveRun, current_live_run
from loro_api.orchestrator import OrchestratorProfile, save_profile
from loro_api.prompt_queue import PromptQueue


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Team:
    """Principal and executor in one engine. «pregunta» asks the owner with a card (loro_ask_user), «encarga»
    hands a task to the background; any other principal turn works until the test lets it go."""

    engine_id = "claude"
    display_name = "Team"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.principal_may_finish = asyncio.Event()
        self.executor_may_finish = asyncio.Event()
        self.principal_working = asyncio.Event()
        self.principal_run: LiveRun | None = None

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        folder = Path(kwargs["workdir"] or ctx.load_state()["workdir"])
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, prompt=prompt, text="", steps=[])
            try:
                grant = ctx.extra.get("mcp")
                if "crea el informe" in prompt and "executor=" not in ctx.system_wrapper:
                    await self.executor_may_finish.wait()
                    (folder / "informe.txt").write_text("listo", encoding="utf-8")
                    answer = "Hecho: informe.txt"
                elif prompt.endswith("encarga el informe") and (turn := re.search(r"turn=([0-9a-f]{8,64})", ctx.system_wrapper)):
                    answer = f"Lo encargo.\n[[LORO:delegate turn={turn.group(1)}]]\ncrea el informe\n[[/LORO]]"
                elif prompt.endswith("pregunta"):
                    grant.questions.append({"question": "¿Seguimos?", "options": ["Sí", "No"], "is_multi_select": False,
                                            "recommended": "Sí", "allow_free_text": True})
                    answer = "Te pregunto."
                else:
                    self.principal_run = current_live_run()
                    self.principal_working.set()
                    await self.principal_may_finish.wait()
                    answer = "Respuesta del principal."
                yield {"type": "init", "conversation_id": "c-team"}
                yield {"type": "delta", "text": answer}
                yield {"type": "done", "conversation_id": "c-team", "response": answer}
            finally:
                ctx.runtime["running"] = False


class OrchestrationTurnEventsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.project = root / "repo"
        self.project.mkdir()
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           check=True, capture_output=True)
        cfg = ConfigManager(data_dir=root / "data")
        cfg.config.default_workdir = str(self.project)
        self.engine = Team()
        self.told: list[dict[str, Any]] = []
        told = self.told
        announce = PromptQueue.announce

        def spy(queue: PromptQueue, message: dict[str, Any]) -> None:
            told.append(message)
            announce(queue, message)

        for patcher in (mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
                        mock.patch("loro_api.routes.background.BACKGROUND_RETRY_SECONDS", 0.05),
                        mock.patch.object(PromptQueue, "announce", spy)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=cfg)
        save_profile(cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "claude"}, "executor": {"engine": "claude"}, "background": True}))
        self.addAsyncCleanup(self.let_everything_finish)

    async def let_everything_finish(self) -> None:
        self.engine.principal_may_finish.set()
        self.engine.executor_may_finish.set()
        await wait_until(lambda: not self.app.state.background_jobs, "background jobs to finish")
        if self.engine.principal_run is not None:
            await asyncio.wait_for(self.engine.principal_run.wait_finished(), 5)

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def turn(self, prompt: str, orchestration_id: str = "") -> list[dict[str, Any]]:
        body = json.dumps({"prompt": prompt, "workdir": str(self.project), "orchestration_id": orchestration_id}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def live_state(self, oid: str) -> str:
        return str((await self.endpoint("/orchestrations/{orchestration_id}/live", "GET")(oid))["state"])

    def mark(self, message: dict[str, Any], oid: str) -> str:
        return next((item["state"] for item in message["items"] if item["conversation_id"] == oid), "")

    def told_since(self, start: int, oid: str) -> list[str]:
        """What the clients heard about this orchestration: `activity` with its mark, or the event's type."""
        heard = []
        for message in self.told[start:]:
            if message.get("type") == "activity":
                heard.append(f"activity:{self.mark(message, oid)}")
            elif message.get("orchestration_id") == oid:
                heard.append(str(message["type"]))
        return heard

    async def until(self, condition: Any) -> None:
        for _ in range(200):
            if await condition():
                return
            await asyncio.sleep(0.05)
        self.fail("it never happened")

    async def test_answering_the_card_tells_the_live_view_that_the_principal_works(self) -> None:
        asked = await asyncio.wait_for(self.turn("pregunta"), 20)
        oid = asked[-1]["orchestration_id"]
        self.assertIn("question", [e["type"] for e in asked])
        self.assertEqual(await self.live_state(oid), "waiting_answer")

        start = len(self.told)
        answer = asyncio.create_task(self.turn("Sí", oid))
        await asyncio.wait_for(self.engine.principal_working.wait(), 20)
        await wait_until(
            lambda: {"activity:running", "orchestration_live"}.issubset(self.told_since(start, oid)),
            "principal's live announcement",
        )
        heard = self.told_since(start, oid)
        # The list's mark and the «Live» view both hear that it works again, before the turn ends.
        self.assertIn("activity:running", heard)
        self.assertIn("orchestration_live", heard)
        self.assertEqual(await self.live_state(oid), "running")

        start = len(self.told)
        self.engine.principal_may_finish.set()
        await asyncio.wait_for(answer, 20)
        heard = self.told_since(start, oid)
        self.assertIn("orchestration_live", heard)
        self.assertEqual([h for h in heard if h.startswith("activity:")][-1], "activity:done")
        self.assertEqual(await self.live_state(oid), "idle")

    async def test_a_turn_from_another_device_is_announced_when_it_starts(self) -> None:
        first = asyncio.create_task(self.turn("hola"))
        await asyncio.wait_for(self.engine.principal_working.wait(), 20)
        await wait_until(lambda: any(e["type"] == "orchestration_live" for e in self.told),
                         "orchestration live announcement")
        started = [m for m in self.told if m.get("type") == "orchestration_live"]
        self.assertTrue(started, self.told)  # the page that did not send it learns it from the socket
        self.engine.principal_may_finish.set()
        await asyncio.wait_for(first, 20)

    async def test_a_background_report_starts_a_turn_that_every_client_hears(self) -> None:
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        oid = done["orchestration_id"]
        self.assertEqual(done["background"], 1)
        self.assertEqual(await self.live_state(oid), "background")

        start = len(self.told)
        self.engine.executor_may_finish.set()
        await asyncio.wait_for(self.engine.principal_working.wait(), 20)
        await wait_until(
            lambda: {"activity:running", "orchestration_update", "orchestration_live"}.issubset(self.told_since(start, oid)),
            "background report turn announcement",
        )
        heard = self.told_since(start, oid)
        # The executor ended (its mark leaves «running» only while nothing works) and the report turn started.
        self.assertIn("orchestration_update", heard)
        self.assertIn("orchestration_live", heard)
        self.assertEqual([h for h in heard if h.startswith("activity:")][-1], "activity:running")
        self.assertEqual(await self.live_state(oid), "running")

        start = len(self.told)
        self.engine.principal_may_finish.set()

        async def ended() -> bool:
            return "activity:done" in self.told_since(start, oid) and await self.live_state(oid) == "idle"

        await self.until(ended)
        self.assertIn("orchestration_live", self.told_since(start, oid))


if __name__ == "__main__":
    unittest.main()
