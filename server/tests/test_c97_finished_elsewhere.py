"""C-97: a conversation that ends while the owner watches another one must stay marked as «to review».

Two chats run in two projects. The first keeps working; the second ends. Whatever the owner is looking at, the
finished one has to show in the board («activity», sent to every socket, and again to a socket that connects
later) and in `/conversations` (`has_unread`, `running`), under the same identifier both use.
"""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import CHAT_END, wait_for_stream, wait_until
from fakes import ScriptedRegistry

from loro_api.config import ConfigManager
from loro_api.live_run import LiveRun, current_live_run
from loro_api.server import create_app


class Engine:
    """Behaves like the real adapters: the engine names the conversation (`init`) and a finished turn marks its
    conversation unread on the shared set (`runtime["unread_cids"]`, the server's `slots.unread`).

    `id_at_init=False`: the engine names the conversation only when the turn ends (no id while it works).
    `id_at_done`: the conversation gets a different, definitive id when the turn ends.
    """

    engine_id = "agy"
    display_name = "Engine"

    def __init__(self, *, id_at_init: bool = True, id_at_done: bool = False) -> None:
        self.id_at_init = id_at_init
        self.id_at_done = id_at_done
        self.turns: dict[str, asyncio.Event] = {}
        self.runs: list[LiveRun] = []
        self.stored: list[str] = []  # the engine's own history: what /conversations lists

    def is_available(self, _config: object) -> bool:
        return True

    async def list_conversations(self, _config: object, limit: int = 20, **_kwargs: Any) -> list[dict[str, Any]]:
        return [{"id": cid, "title": cid, "modified": "2026-12-12T10:00:00", "workdir": ""} for cid in self.stored]

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        done = self.turns[prompt] = asyncio.Event()
        if (run := current_live_run()) is not None:
            self.runs.append(run)
        cid = f"c-{prompt}"
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, conversation_id=None, prompt=prompt, text="", steps=[])
            try:
                if self.id_at_init:
                    ctx.runtime["conversation_id"] = cid
                    self.stored.append(cid)
                    yield {"type": "init", "conversation_id": cid}
                else:
                    self.stored.append(cid)
                await done.wait()
                final = f"f-{prompt}" if self.id_at_done else cid
                self.stored[self.stored.index(cid)] = final  # its history keeps the definitive id
                ctx.runtime["unread_cids"].add(final)
                yield {"type": "done", "conversation_id": final, "response": prompt}
            finally:
                ctx.runtime["running"] = False


class Socket:
    """One client of `/ws/chat`: what it receives, and what it sends."""

    def __init__(self, app: Any, token: str) -> None:
        self.incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.received: list[dict[str, Any]] = []
        self.incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                self.received.append(json.loads(message["text"]))

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000),
                 "server": ("loro.local", 80), "subprotocols": []}
        self.task = asyncio.create_task(app(scope, self.incoming.get, send))

    def say(self, message: dict[str, Any]) -> None:
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})

    async def flush(self) -> None:
        """A pong comes after everything the socket had to send before it."""
        expected = sum(e["type"] == "pong" for e in self.received)
        self.say({"type": "ping"})
        await wait_until(lambda: sum(e["type"] == "pong" for e in self.received) > expected, "pong")

    def last_activity(self) -> dict[str, Any]:
        return [m for m in self.received if m["type"] == "activity"][-1]

    async def close(self) -> None:
        self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 5)


def states(message: dict[str, Any]) -> dict[str, str]:
    return {item["conversation_id"]: item["state"] for item in message["items"]}


class FinishedWhileWatchingOtherTests(unittest.IsolatedAsyncioTestCase):
    """The owner's socket sees A working while B ends. Subclasses change how the engine names the conversations."""

    id_at_init = True
    id_at_done = False
    finished_id = "c-dos"  # the id the finished conversation has in the list and on the board
    running_id = "c-uno"  # the id the working one has while it works (None: the engine has not named it yet)

    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows: the case bank may still be writing
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name in ("a", "b"):
            (self.root / name).mkdir()
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.projects_dirs = [str(self.root)]
        self.engine = Engine(id_at_init=self.id_at_init, id_at_done=self.id_at_done)
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.sockets: list[Socket] = []
        self.watching = self.open_socket()

    def open_socket(self) -> Socket:
        socket = Socket(self.app, self.cfg.config.api_token)
        self.sockets.append(socket)
        return socket

    async def asyncTearDown(self) -> None:
        for event in self.engine.turns.values():
            event.set()
        try:
            await asyncio.wait_for(asyncio.gather(*(run.wait_finished() for run in self.engine.runs)), 5)
        finally:
            for socket in self.sockets:
                await socket.close()

    async def chat(self, prompt: str, project: str) -> None:
        self.watching.say({"type": "chat", "prompt": prompt, "client_message_id": prompt,
                           "workdir": str(self.root / project), "conversation_id": None})
        await wait_until(lambda: prompt in self.engine.turns, f"the turn «{prompt}» starts")
        await self.watching.flush()  # what the socket was told about the start is in

    async def get(self, path: str) -> Any:
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
                 "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
                 "headers": [(b"host", b"loro.local"),
                             (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())],
                 "client": ("203.0.113.7", 50000), "server": ("loro.local", 80)}
        body = bytearray()
        status = 0
        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if sent:
                await asyncio.Future()
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                body.extend(message.get("body", b""))

        await self.app(scope, receive, send)
        self.assertEqual(status, 200, bytes(body))
        return json.loads(bytes(body))

    async def finish_dos_while_uno_works(self) -> None:
        await self.chat("uno", "a")  # keeps working
        await self.chat("dos", "b")
        self.engine.turns["dos"].set()
        await wait_for_stream(self.watching.received, "dos", *CHAT_END)
        await self.watching.flush()

    async def test_the_watching_socket_is_told_and_the_list_marks_it(self) -> None:
        await self.finish_dos_while_uno_works()
        expected = {self.running_id: "running", self.finished_id: "done"}
        # Windows delivers the «activity» a moment after the end of the stream; macOS and Linux have it by then.
        await wait_until(lambda: states(self.watching.last_activity()) == expected, "the board marks the finished chat")
        self.assertEqual(states(self.watching.last_activity()), expected)
        listed = {c["id"]: c for c in (await self.get("/conversations"))["conversations"]}
        self.assertTrue(listed[self.finished_id]["has_unread"])
        self.assertFalse(listed[self.finished_id]["running"])
        if self.running_id:
            self.assertTrue(listed[self.running_id]["running"])

    async def test_a_socket_that_connects_later_still_gets_the_mark(self) -> None:  # reconnecting the app
        await self.finish_dos_while_uno_works()
        expected = {self.running_id: "running", self.finished_id: "done"}
        await wait_until(lambda: states(self.watching.last_activity()) == expected, "the board marks the finished chat")
        later = self.open_socket()
        await later.flush()
        self.assertEqual(states(later.last_activity()), expected)


class FinishedWhileWatchingOtherWithNewIdTests(FinishedWhileWatchingOtherTests):
    """The engine names the conversation again when its turn ends (provisional id, then the definitive one)."""

    id_at_done = True
    finished_id = "f-dos"


class FinishedWhileWatchingOtherNamedAtEndTests(FinishedWhileWatchingOtherTests):
    """The engine names the conversation only when its turn ends: it has no id while it works."""

    id_at_init = False
    finished_id = "c-dos"
    running_id = None


if __name__ == "__main__":
    unittest.main()
