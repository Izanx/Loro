"""C-32, what the clients do: «Send now» on a message waiting for an orchestration stops it by the orchestration's
id and then sends it. Seen in web and Android: the principal reports its own engine session as the turn's
conversation, so stopping by the orchestration's id found nothing; the orchestration went on, the message was sent
into it, the server refused it (409, already working) and it was lost («Se cortó la conexión» on Android)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import ScriptedRegistry
from fastapi import HTTPException
from starlette.requests import Request

from loro_api import server
from loro_api.config import ConfigManager
from loro_api.orchestrator import OrchestratorProfile, save_profile
from loro_api.run_slots import RunSlots, SessionView


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class SlowPrincipal:
    """A principal like a real CLI: a process that works until it is stopped, and its own session id."""

    engine_id = "agy"
    display_name = "Slow"
    capabilities = Capabilities()

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.working = asyncio.Event()

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        self.prompts.append(prompt)
        async with ctx.exec_lock:
            # What every adapter does on `init`: the run state says which engine session it is.
            ctx.runtime.update(running=True, prompt=prompt, conversation_id="sesion-del-principal",
                               cancel_requested=False)
            yield {"type": "init", "conversation_id": "sesion-del-principal"}
            try:
                if prompt.endswith("lento"):  # Keep a process running so the test can exercise cancellation.
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable, "-c", "import time; time.sleep(30)", start_new_session=True)
                    ctx.runtime["active_proc"] = proc
                    self.working.set()
                    await proc.wait()
                    if ctx.runtime.get("cancel_requested"):
                        yield {"type": "cancelled", "message": "Run cancelled"}
                        return
                yield {"type": "delta", "text": "hecho"}
                yield {"type": "done", "conversation_id": "sesion-del-principal", "response": "hecho"}
            finally:
                ctx.runtime.update(running=False, active_proc=None)


class OrchestrationIdTests(unittest.TestCase):
    def test_an_orchestrations_turn_is_found_by_its_id_whatever_session_its_principal_reports(self) -> None:
        slots = RunSlots()
        view = SessionView({}, dict, lambda _state: None)
        orchestration = slots.reserve("/tmp/proyecto", "orchestrator", "orq-1", view, direct=False)
        assert orchestration is not None
        orchestration.runtime["conversation_id"] = "sesion-del-principal"
        self.assertIs(slots.of_conversation("orq-1"), orchestration)
        self.assertIs(slots.of_conversation("sesion-del-principal"), orchestration)

    def test_a_chat_is_still_found_only_by_the_conversation_it_works_on(self) -> None:
        slots = RunSlots()
        view = SessionView({}, dict, lambda _state: None)
        chat = slots.reserve("/tmp/proyecto", "claude", "antes", view)
        assert chat is not None
        chat.runtime["conversation_id"] = "rama-nueva"  # an engine that forked the conversation
        self.assertIsNone(slots.of_conversation("antes"))
        self.assertIs(slots.of_conversation("rama-nueva"), chat)


class StopAndSendTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows keeps the SQLite file open a moment
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.project = root / "repo"
        self.project.mkdir()
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           check=True, capture_output=True)
        self.cfg = ConfigManager(data_dir=root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = SlowPrincipal()
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}}))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def turn(self, prompt: str, orchestration_id: str = "") -> list[dict[str, Any]]:
        body = json.dumps({"prompt": prompt, "workdir": str(self.project),
                           "orchestration_id": orchestration_id or None}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def working_orchestration(self) -> tuple[str, asyncio.Task[list[dict[str, Any]]]]:
        first = asyncio.create_task(self.turn("trabajo lento"))
        self.addCleanup(first.cancel)
        await asyncio.wait_for(self.engine.working.wait(), 10)
        listed = await self.endpoint("/orchestrations", "GET")(limit=5)
        return listed["orchestrations"][0]["id"], first

    async def test_stopping_by_the_orchestrations_id_stops_it(self) -> None:
        oid, first = await self.working_orchestration()
        stopped = await self.endpoint("/chat/cancel", "POST")(conversation_id=oid)
        self.assertEqual(stopped, {"cancelled": True})  # before the fix: False, and it kept working
        events = await asyncio.wait_for(first, 10)
        self.assertIn("cancelled", [e["type"] for e in events])

    async def test_stop_and_send_the_message_reaches_the_orchestration(self) -> None:
        """What «Stop and send» does: stop, and send at once. The stop takes a moment; the message waits for it
        instead of being refused as «already working», which lost it."""
        oid, first = await self.working_orchestration()
        await self.endpoint("/chat/cancel", "POST")(conversation_id=oid)
        events = await asyncio.wait_for(self.turn("el mensaje de la cola", oid), 15)
        self.assertEqual(events[-1]["type"], "done", events)
        self.assertEqual(self.engine.prompts[-1].rsplit("\n", 1)[-1], "el mensaje de la cola")
        await asyncio.wait_for(first, 10)

    async def test_a_message_to_an_orchestration_still_working_is_refused_at_once(self) -> None:
        """Not stopped: it is refused right away, as before, so the client keeps it in its queue."""
        oid, first = await self.working_orchestration()
        with self.assertRaises(HTTPException) as refused:
            await asyncio.wait_for(self.turn("otro", oid), 3)
        self.assertEqual(refused.exception.status_code, 409)
        # The clients tell it apart by this header and put the message back in their queue.
        self.assertEqual((refused.exception.headers or {}).get("X-Loro-Error"), "orchestration_working")
        await self.endpoint("/chat/cancel", "POST")(conversation_id=oid)
        await asyncio.wait_for(first, 10)


if __name__ == "__main__":
    unittest.main()
