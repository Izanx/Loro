"""C-32: «Send now» never stops an orchestration without asking, and a message to a busy project starts at once,
read-only, instead of waiting."""

import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import CHAT_END, wait_for_stream
from fakes import ScriptedRegistry
from fastapi import HTTPException
from starlette.requests import Request
from test_conversation_copies import Writer, git

from loro_api.config import ConfigManager
from loro_api.engines import strip_title_blocks
from loro_api.knowledge_context import extract_needs_write, read_only_request
from loro_api.live_run import current_live_run
from loro_api.orchestrator import OrchestratorProfile, save_profile
from loro_api.prompt_queue import STOPS_ORCHESTRATION, PromptQueue, QueueRequest, QueueStore
from loro_api.run_slots import RunSlots, SessionView
from loro_api.server import create_app


class PlanCapabilities:
    keeps_workdir = True
    supports_quotas = False
    read_only_mode = True


class PlanWriter(Writer):
    """A Writer whose plan mode only reads, as the four engines enforce it; it says when it would need to write."""

    capabilities = PlanCapabilities()

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[dict[str, Any]] = []
        self.orchestration_started = asyncio.Event()

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        self.calls.append({"prompt": prompt, "mode": kwargs["mode"], "read_only": ctx.extra.get("read_only"),
                           "wrapper": ctx.system_wrapper})
        if kwargs["mode"] != "plan":
            async for event in super().stream_prompt(**kwargs):
                if prompt == "organiza" and event["type"] == "init":
                    self.orchestration_started.set()
                yield event
            return
        if (run := current_live_run()) is not None:
            self.runs[prompt] = run
        cid = kwargs["conversation_id"] or f"c-{prompt}"
        ctx.runtime.update(running=True, conversation_id=cid, prompt=prompt)
        yield {"type": "init", "conversation_id": cid}
        if prompt in self.hold:
            await self.hold[prompt].wait()
        answer = f"Leído: {prompt}"
        if prompt.startswith("cambia"):
            turn = re.search(r"needs_write turn=(\w+)", ctx.system_wrapper)
            assert turn is not None
            answer = f"Para hacer esto tengo que modificar archivos.\n[[LORO:needs_write turn={turn.group(1)}]]\n[[/LORO]]"
        yield {"type": "delta", "text": answer}
        ctx.runtime["running"] = False
        yield {"type": "done", "conversation_id": cid, "response": answer}


class BusyProjectTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        (self.project / "base.txt").write_text("v1", encoding="utf-8")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.engine = PlanWriter()
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))
        patcher.start()
        self.addCleanup(patcher.stop)
        save_profile(self.cfg.data_dir / "orchestrator.json",
                     OrchestratorProfile.from_dict({"principal": {"engine": "agy"}}))
        self.app = create_app(cfg_mgr=self.cfg)
        self.incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.received: list[dict[str, Any]] = []
        self.incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                self.received.append(json.loads(message["text"]))

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000),
                 "server": ("loro.local", 80), "subprotocols": []}
        self.socket = asyncio.create_task(self.app(scope, self.incoming.get, send))
        self.orchestration: asyncio.Task[list[dict[str, Any]]] | None = None

    async def asyncTearDown(self) -> None:
        for event in self.engine.hold.values():
            event.set()
        if self.orchestration is not None:
            await asyncio.wait_for(self.orchestration, 10)
        try:
            for prompt in self.engine.hold:
                if any(e.get("stream_id") == prompt and e["type"] == "init" for e in self.received):
                    await wait_for_stream(self.received, prompt, *CHAT_END)
                    await asyncio.wait_for(self.engine.runs[prompt].wait_finished(), 5)
        finally:
            self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(self.socket, 5)

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def chat(self, prompt: str, conversation: str | None = None) -> None:
        message = {"type": "chat", "prompt": prompt, "client_message_id": prompt, "workdir": str(self.project),
                   "conversation_id": conversation}
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})
        kinds = (*CHAT_END, "init") if prompt in self.engine.hold else CHAT_END
        await wait_for_stream(self.received, prompt, *kinds)
        if prompt not in self.engine.hold and (run := self.engine.runs.get(prompt)) is not None:
            await asyncio.wait_for(run.wait_finished(), 5)

    def stream(self, name: str) -> list[dict[str, Any]]:
        return [m for m in self.received if m.get("stream_id") == name]

    async def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, str], Any]:
        raw = json.dumps(body).encode() if body is not None else b""
        status, headers, out = 0, {}, bytearray()
        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if sent:
                await asyncio.Future()  # The client remains connected until the response ends.
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status, headers
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = {k.decode().lower(): v.decode() for k, v in message.get("headers", [])}
            else:
                out.extend(message.get("body", b""))

        head = [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())]
        if body is not None:
            head += [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode())]
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
                 "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": head,
                 "client": ("203.0.113.7", 50000), "server": ("loro.local", 80)}
        await asyncio.wait_for(self.app(scope, receive, send), 20)
        return status, headers, json.loads(out) if out else None

    async def start_orchestration(self) -> None:
        """An orchestration takes the project and keeps working until the test lets it go."""
        self.engine.hold["organiza"] = asyncio.Event()
        body = json.dumps({"prompt": "organiza", "workdir": str(self.project)}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)

        async def events() -> list[dict[str, Any]]:
            return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

        self.orchestration = asyncio.create_task(events())
        await asyncio.wait_for(self.engine.orchestration_started.wait(), 5)
        status, _, body_out = await self.request("GET", "/status")
        self.assertEqual((status, body_out["busy_kind"]), (200, "orchestration"))

    async def queue_for(self, conversation: str, prompt: str) -> str:
        status, _, snapshot = await self.request("POST", "/queue", {
            "prompt": prompt, "engine": "agy", "workdir": str(self.project), "conversation_id": conversation})
        self.assertEqual(status, 200)
        return str(snapshot["items"][-1]["id"])

    async def test_send_now_does_not_stop_an_orchestration_unless_confirmed(self) -> None:
        await self.chat("antigua")
        await self.start_orchestration()
        item = await self.queue_for("c-antigua", "espera")

        status, headers, body = await self.request("POST", f"/queue/{item}/now")
        self.assertEqual((status, headers.get("x-loro-error")), (409, STOPS_ORCHESTRATION))
        self.assertEqual(body["detail"], "Esto parará la orquestación")
        assert self.orchestration is not None
        self.assertFalse(self.orchestration.done())  # still working
        _, _, queue = await self.request("GET", "/queue")
        self.assertEqual([i["id"] for i in queue["items"]], [item])

        status, _, _ = await self.request("POST", f"/queue/{item}/now", {"stop": True})
        self.assertEqual(status, 200)
        self.engine.hold["organiza"].set()  # the stopped principal lets go of the engine
        events = await asyncio.wait_for(self.orchestration, 10)
        self.assertIn(events[-1]["type"], ("cancelled", "done", "error"))
        await wait_for_stream(self.received, item, *CHAT_END)
        self.assertTrue((self.project / "espera.txt").exists())  # it went out once the project was free

    async def test_continue_in_a_copy_runs_beside_the_orchestration(self) -> None:
        """What «Continue in a copy» sends: a new conversation, which works in its own copy at once."""
        await self.chat("antigua")
        await self.start_orchestration()
        item = await self.queue_for("c-antigua", "espera")
        self.assertEqual((await self.request("DELETE", f"/queue/{item}"))[0], 200)

        await self.chat("en-copia", "")
        done = self.stream("en-copia")[-1]
        self.assertEqual((done["type"], done["sandbox"]["files"]), ("done", ["en-copia.txt"]))
        self.assertFalse((self.project / "en-copia.txt").exists())
        assert self.orchestration is not None
        self.assertFalse(self.orchestration.done())  # nothing was stopped

    async def test_a_message_to_a_busy_project_starts_read_only_instead_of_queueing(self) -> None:
        await self.chat("antigua")
        await self.start_orchestration()

        await self.chat("pregunta", "c-antigua")
        events = self.stream("pregunta")
        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue(events[-1]["read_only"])
        self.assertNotIn("needs_write", events[-1])
        self.assertTrue(any(e.get("tool_name") == "read_only_turn" for e in events))
        call = next(c for c in self.engine.calls if c["prompt"] == "pregunta")
        self.assertEqual((call["mode"], call["read_only"]), ("plan", True))
        self.assertIn("needs_write turn=", call["wrapper"])
        self.assertFalse((self.project / "pregunta.txt").exists())
        _, _, queue = await self.request("GET", "/queue")
        self.assertEqual(queue["items"], [])
        status, _, session = await self.request("GET", "/status")
        self.assertNotEqual(session["session"]["mode"], "plan")  # the user's mode stays theirs

        await self.chat("cambia el título", "c-antigua")
        done = self.stream("cambia el título")[-1]
        self.assertEqual((done["needs_write"], done["can_copy"]), (True, True))
        self.assertNotIn("LORO", done["response"])
        self.assertIn("modificar archivos", done["response"])
        assert self.orchestration is not None
        self.assertFalse(self.orchestration.done())

    async def test_an_engine_without_a_read_only_mode_still_waits(self) -> None:
        self.engine.capabilities = type("Caps", (), {"keeps_workdir": True, "supports_quotas": False})()
        await self.chat("antigua")
        await self.start_orchestration()
        await self.chat("pregunta", "c-antigua")
        refused = self.stream("pregunta")[-1]
        self.assertEqual((refused["type"], refused["error_kind"]), ("error", "busy"))


    async def orchestrate(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        raw = json.dumps(body).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": raw, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def test_a_later_orchestration_message_reads_while_the_project_is_busy(self) -> None:
        """C-53: the principal of an orchestration that already exists is not refused; it only reads."""
        first = await asyncio.wait_for(self.orchestrate({"prompt": "organiza", "workdir": str(self.project)}), 15)
        oid = next(e["orchestration_id"] for e in first if e.get("orchestration_id"))
        self.engine.hold["antigua"] = asyncio.Event()
        await self.chat("antigua")  # a chat holds the project

        events = await asyncio.wait_for(
            self.orchestrate({"prompt": "sigue", "orchestration_id": oid, "workdir": str(self.project)}), 15)
        self.assertNotIn("busy", [e.get("error_kind") for e in events])
        self.assertTrue(any(e.get("tool_name") == "read_only_turn" for e in events))
        call = next(c for c in self.engine.calls if "sigue" in c["prompt"])
        self.assertEqual(call["mode"], "plan")
        self.assertIn("this turn only reads", call["prompt"].replace("este turno solo lee", "this turn only reads"))
        self.assertFalse((self.project / "encargo.txt").exists())  # nothing written beside the chat


class SendNowRuleTests(unittest.IsolatedAsyncioTestCase):
    async def test_an_orchestration_is_only_stopped_when_confirmed(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cancelled: list[str] = []

            async def cancel(item: dict[str, Any]) -> bool:
                cancelled.append(item["id"])
                return True

            async def reserve(_item: dict[str, Any]) -> None:
                return None

            async def start(_item: dict[str, Any], _slot: Any) -> None:
                return None

            async def quota(_engine: str, _model: str) -> None:
                return None

            queue = PromptQueue(QueueStore(Path(tmp) / "q.sqlite3"), default_workdir=lambda: tmp, reserve=reserve,
                                start=start, cancel=cancel, quota_remaining=quota,
                                blocker_kind=lambda _item: "orchestration")
            queue.initialize()
            item = queue.add(QueueRequest(prompt="hola", engine="agy", workdir=tmp))["items"][0]["id"]
            with self.assertRaises(HTTPException) as refused:
                await queue.send_now(item)
            self.assertEqual(refused.exception.headers, {"X-Loro-Error": STOPS_ORCHESTRATION})
            self.assertEqual(cancelled, [])
            await queue.send_now(item, stop=True)
            self.assertEqual(cancelled, [item])


class ReadOnlySlotTests(unittest.TestCase):
    def test_a_read_only_turn_blocks_nobody_but_its_own_conversation(self) -> None:
        slots = RunSlots()
        view = SessionView({}, dict, lambda _state: None)
        busy = slots.reserve("/p", "orchestrator", "orq", view, direct=False)
        self.assertIsNotNone(busy)
        self.assertIsNone(slots.reserve("/p", "agy", "c1", view))
        reader = slots.reserve("/p", "agy", "c1", view, read_only=True)
        self.assertIsNotNone(reader)
        self.assertIsNone(slots.reserve("/p", "agy", "c1", view, read_only=True))  # never twice
        slots.release(busy)
        self.assertIsNone(slots.blocker("/p", "c2"))  # the reader does not keep others out
        self.assertIs(slots.blocker("/p", "c1"), reader)

    def test_the_read_only_mode_does_not_become_the_users(self) -> None:
        shared = {"engine": "agy", "conversation_id": "c1", "workdir": "/p", "mode": "auto"}
        saved: list[dict[str, Any]] = []
        view = SessionView(shared, lambda: dict(shared), saved.append)
        view.keep_mode = True
        view.save({**shared, "mode": "plan", "turns": 3})
        self.assertEqual((saved[-1]["mode"], saved[-1]["turns"]), ("auto", 3))

    def test_the_needs_write_block_is_found_and_hidden(self) -> None:
        self.assertIn("needs_write turn=abc123ff", read_only_request("abc123ff"))
        text = "No puedo.\n[[LORO:needs_write turn=abc123ff]]\n[[/LORO]]\n"
        self.assertEqual(extract_needs_write(text, "abc123ff"), ("No puedo.", True))
        self.assertEqual(extract_needs_write(text, "other000"), (text, False))
        self.assertEqual(strip_title_blocks(text), "No puedo.")  # read again from history


if __name__ == "__main__":
    unittest.main()
