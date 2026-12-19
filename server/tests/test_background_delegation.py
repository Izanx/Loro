"""A delegation in the background leaves the principal free; its report reaches it in a later turn (ORQ-04)."""

import asyncio
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import JsonBody, ScriptedRegistry
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.orchestrator import OrchestratorProfile, save_profile


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Team:
    """One engine playing principal and executor; the executor waits until the test lets it go."""

    engine_id = "agy"
    display_name = "Team"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.executor_may_finish = asyncio.Event()
        self.principal_prompts: list[str] = []

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        folder = Path(kwargs["workdir"] or ctx.load_state()["workdir"])
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, prompt=prompt, text="", steps=[])
            try:
                if "crea el informe" in prompt and "executor=" not in ctx.system_wrapper:
                    await self.executor_may_finish.wait()
                    (folder / "informe.txt").write_text("listo", encoding="utf-8")
                    answer = "Hecho: informe.txt"
                else:
                    self.principal_prompts.append(prompt)
                    turn = re.search(r"turn=([0-9a-f]{8,64})", ctx.system_wrapper)
                    if prompt.endswith("encarga el informe") and turn:
                        answer = f"Lo encargo.\n[[LORO:delegate turn={turn.group(1)}]]\ncrea el informe\n[[/LORO]]"
                    else:
                        answer = "Respuesta del principal."
                yield {"type": "init", "conversation_id": "c-team"}
                yield {"type": "delta", "text": answer}
                yield {"type": "done", "conversation_id": "c-team", "response": answer}
            finally:
                ctx.runtime["running"] = False


class BackgroundDelegationTests(unittest.IsolatedAsyncioTestCase):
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
        self.engine = Team()
        for patcher in (mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
                        mock.patch.object(server, "BACKGROUND_RETRY_SECONDS", 0.05)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}, "background": True}))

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

    async def detail(self, oid: str) -> dict[str, Any]:
        return await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid)

    async def until(self, condition: Any) -> None:
        for _ in range(200):
            if await condition():
                return
            await asyncio.sleep(0.05)
        self.fail("it never happened")

    async def test_the_principal_stays_free_and_gets_the_report_later(self) -> None:
        events = await asyncio.wait_for(self.turn("encarga el informe"), 20)
        done = events[-1]
        self.assertEqual((done["type"], done["background"]), ("done", 1), events)
        self.assertIn("delegation", [e["type"] for e in events])
        oid = done["orchestration_id"]
        first = await self.detail(oid)
        self.assertEqual(first["background"], 1)
        # The bar counts from when the work started: opening it again later gives the same moment.
        self.assertTrue(first["background_since"])

        answer = await asyncio.wait_for(self.turn("¿cómo va?", oid), 20)  # while the executor still works
        self.assertEqual((await self.detail(oid))["background_since"], first["background_since"])
        self.assertEqual(answer[-1]["type"], "done")
        self.assertIn("segundo plano", self.engine.principal_prompts[-1])
        self.assertFalse((self.project / "informe.txt").exists())

        self.engine.executor_may_finish.set()

        async def reported() -> bool:
            detail = await self.detail(oid)
            return (not detail["background"] and not detail["running"]
                    and detail["messages"][-1]["role"] == "principal" and len(self.engine.principal_prompts) == 3)

        await self.until(reported)
        self.assertEqual((self.project / "informe.txt").read_text(encoding="utf-8"), "listo")
        self.assertIn("Hecho: informe.txt", self.engine.principal_prompts[-1])
        roles = [m["role"] for m in (await self.detail(oid))["messages"]]
        self.assertEqual(roles.count("user"), 2)  # the report is not shown as something the user said

    async def test_background_work_can_be_stopped_and_is_listed_as_waiting(self) -> None:
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        oid = done["orchestration_id"]
        items = (await self.endpoint("/inbox", "GET")())["items"]
        self.assertEqual([i["kind"] for i in items if i["conversation_id"] == oid], ["background"])
        await self.endpoint("/inbox/dismiss", "POST")(JsonBody({"run_id": f"background:{oid}"}))
        self.engine.executor_may_finish.set()  # a stopped executor of a fake engine ends by itself

        async def gone() -> bool:
            return oid not in self.app.state.background_jobs and not (await self.detail(oid))["background"]

        await self.until(gone)
        self.assertEqual(len(self.engine.principal_prompts), 1)  # no report turn after stopping


if __name__ == "__main__":
    unittest.main()
