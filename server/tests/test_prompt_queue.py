"""The queue lives in the server (CONV-02): when a message goes out, when it waits, and what a client sees."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import request, wait_until
from fakes import ScriptedAdapter, ScriptedRegistry

from loro_api import prompt_queue
from loro_api.config import ConfigManager
from loro_api.prompt_queue import PromptQueue, QueueRequest, QueueStore
from loro_api.server import create_app


class Server:
    """Stands in for what the queue asks of the server: one turn per project."""

    def __init__(self, folder: Path) -> None:
        self.folder = str(folder)
        self.working: set[str] = set()
        self.sent: list[str] = []
        self.cancelled = 0
        self.quota: int | None = 0
        self.queue = PromptQueue(
            QueueStore(folder / "queue.sqlite3"), default_workdir=lambda: self.folder, reserve=self._reserve,
            start=self._start, cancel=self._cancel, quota_remaining=self._quota,
        )
        self.queue.initialize()

    @property
    def busy(self) -> bool:
        return self.folder_key() in self.working

    @busy.setter
    def busy(self, value: bool) -> None:
        (self.working.add if value else self.working.discard)(self.folder_key())

    def folder_key(self, folder: str = "") -> str:
        return str(Path(folder or self.folder).resolve())

    async def _reserve(self, item: dict[str, Any]) -> str | None:
        project = self.folder_key(item["workdir"])
        if project in self.working:
            return None
        self.working.add(project)
        return project

    async def _start(self, item: dict[str, Any], _slot: str) -> None:
        self.sent.append(item["prompt"])

    async def _cancel(self, item: dict[str, Any]) -> bool:
        self.cancelled += 1
        return self.folder_key(item["workdir"]) in self.working

    async def _quota(self, _engine: str, _model: str) -> int | None:
        return self.quota

    async def add(self, prompt: str, **extra: Any) -> None:
        fields: dict[str, Any] = {"prompt": prompt, "engine": "agy", "conversation_id": "c1", **extra}
        self.queue.add(QueueRequest(**fields))
        await self.settle()

    async def end(self, outcome: str = "done", kind: str = "", folder: str = "") -> None:
        self.working.discard(self.folder_key(folder))
        self.queue.turn_ended(self.folder_key(folder), outcome, kind)
        await self.settle()


    async def settle(self) -> None:
        await asyncio.wait_for(asyncio.gather(*tuple(self.queue._tasks)), 5)


class QueueRulesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.server = Server(self.folder)
        self.queue = self.server.queue

    async def test_messages_go_out_one_after_another_and_once(self) -> None:
        await self.server.add("uno", id="a")
        await self.server.add("dos", id="b")
        await self.server.add("dos", id="b")  # sent again after a drop
        self.assertEqual(self.server.sent, ["uno"])
        await self.server.end()
        self.assertEqual(self.server.sent, ["uno", "dos"])
        self.assertEqual(self.queue.snapshot()["items"], [])

    async def test_a_resend_of_a_message_that_already_started_does_not_run_twice(self) -> None:
        """FAB84-02: with the project free the message leaves the queue at once; if the answer is lost on the way, the
        client sends the same id again and the agent did the same thing twice."""
        await self.server.add("borra la rama vieja", id="m1")
        self.assertEqual(self.server.sent, ["borra la rama vieja"])
        await self.server.end()
        await self.server.add("borra la rama vieja", id="m1")  # the client never heard back
        await self.server.add("borra la rama vieja", id="m1")
        self.assertEqual(self.server.sent, ["borra la rama vieja"])
        self.assertEqual(self.queue.snapshot()["items"], [])
        await self.server.add("otra cosa", id="m2")  # a different message still goes
        self.assertEqual(self.server.sent, ["borra la rama vieja", "otra cosa"])

    async def test_a_message_stays_in_the_queue_until_its_turn_has_started(self) -> None:
        seen: list[int] = []

        async def start(item: dict[str, Any], _slot: str) -> None:
            seen.append(len(self.queue.snapshot()["items"]))  # a crash right here must not lose it (ORC-13)

        self.queue._start = start
        await self.server.add("uno")
        self.assertEqual(seen, [1])
        self.assertEqual(self.queue.snapshot()["items"], [])

    async def blocked_reserve(self) -> tuple[asyncio.Event, list[str]]:
        """The reservation waits on a gate, as the real one may (a turn letting go of its folder)."""
        gate, released = asyncio.Event(), []
        reserve = self.server._reserve

        async def slow(item: dict[str, Any]) -> str | None:
            await gate.wait()
            return await reserve(item)

        self.queue._reserve = slow
        self.queue._release = lambda slot: (released.append(slot), self.server.working.discard(slot))
        return gate, released

    async def test_a_message_removed_while_its_turn_is_reserved_never_starts(self) -> None:
        gate, released = await self.blocked_reserve()
        self.queue.add(QueueRequest(prompt="Hola", engine="agy", conversation_id="c1", id="m1"))
        await asyncio.sleep(0.05)
        self.queue.remove("m1")
        gate.set()
        await self.server.settle()
        self.assertEqual(self.server.sent, [])
        self.assertEqual(released, [self.server.folder_key()], "the folder it took is given back")
        self.assertFalse(self.server.busy)

    async def test_a_message_edited_while_its_turn_is_reserved_goes_out_as_edited(self) -> None:
        gate, _released = await self.blocked_reserve()
        self.queue.add(QueueRequest(prompt="Hola", engine="agy", conversation_id="c1", id="m1"))
        await asyncio.sleep(0.05)
        self.queue.change("m1", prompt_queue.QueueChange(prompt="Adiós"))
        gate.set()
        await self.server.settle()
        self.assertEqual(self.server.sent, ["Adiós"])

    async def test_a_message_that_is_already_starting_can_no_longer_be_removed_or_edited(self) -> None:
        """REV10-M2: an orchestration waits inside its start, so the answer was 200 and the principal got it anyway."""
        from fastapi import HTTPException

        gate = asyncio.Event()

        async def slow_start(item: dict[str, Any], _slot: str) -> None:
            await gate.wait()
            self.server.sent.append(item["prompt"])

        self.queue._start = slow_start
        self.queue.add(QueueRequest(prompt="Hola", engine="agy", conversation_id="c1", id="m1"))
        await asyncio.sleep(0.05)
        for refused in (lambda: self.queue.remove("m1"),
                        lambda: self.queue.change("m1", prompt_queue.QueueChange(prompt="Adiós"))):
            with self.assertRaises(HTTPException) as caught:
                refused()
            self.assertEqual(caught.exception.status_code, 409)
        gate.set()
        await self.server.settle()
        self.assertEqual(self.server.sent, ["Hola"])
        self.queue.add(QueueRequest(prompt="Otro", engine="agy", conversation_id="c1", id="m2"))
        self.queue.remove("m2")  # what started is no longer marked: the next one is free to remove

    async def test_a_message_held_while_its_turn_is_reserved_waits(self) -> None:
        gate, released = await self.blocked_reserve()
        self.queue.add(QueueRequest(prompt="Hola", engine="agy", conversation_id="c1", id="m1"))
        await asyncio.sleep(0.05)
        self.queue.change("m1", prompt_queue.QueueChange(paused=True))
        gate.set()
        await self.server.settle()
        self.assertEqual(self.server.sent, [])
        self.assertEqual(len(self.queue.snapshot()["items"]), 1)
        self.assertEqual(len(released), 1)

    async def test_a_turn_that_is_still_closing_does_not_pause_the_queue_and_is_tried_again(self) -> None:
        tries: list[int] = []

        async def start(item: dict[str, Any], _slot: str) -> None:
            tries.append(1)
            if len(tries) == 1:
                self.server.busy = False  # an orchestration holds no slot of its own
                raise prompt_queue.NotYet  # the previous turn of the orchestration had not finished closing
            self.server.sent.append(item["prompt"])

        self.queue._start = start
        with mock.patch.object(prompt_queue, "RETRY_SECONDS", 0.01):
            await self.server.add("uno")
            await wait_until(lambda: self.server.sent == ["uno"], "the message went out on the retry")
        self.assertEqual((len(tries), self.queue.snapshot()["paused"], self.queue.snapshot()["items"]), (2, "", []))

    async def test_stop_and_errors_pause_until_the_user_goes_on(self) -> None:
        self.server.busy = True
        await self.server.add("uno")
        await self.server.end("cancelled")
        self.assertEqual((self.server.sent, self.queue.snapshot()["paused"]), ([], "stopped"))
        self.queue.resume()
        await self.server.settle()
        self.assertEqual(self.server.sent, ["uno"])

    async def test_send_now_stops_the_turn_without_pausing(self) -> None:
        self.server.busy = True
        await self.server.add("uno", id="a")
        await self.server.add("dos", id="b")
        await self.queue.send_now("b")
        await self.server.end("cancelled")
        self.assertEqual((self.server.cancelled, self.server.sent), (1, ["dos"]))
        self.assertEqual(self.queue.snapshot()["paused"], "")

    async def test_send_now_works_on_the_first_waiting_message_too(self) -> None:
        self.server.busy = True
        await self.server.add("uno", id="a")
        await self.server.add("dos", id="b")
        await self.queue.send_now("a")
        await self.server.end("cancelled")
        self.assertEqual((self.server.cancelled, self.server.sent), (1, ["uno"]))
        self.assertEqual([item["prompt"] for item in self.queue.snapshot()["items"]], ["dos"])

    async def test_out_of_quota_it_goes_on_by_itself_when_there_is_some(self) -> None:
        self.server.busy = True
        with mock.patch.object(prompt_queue, "QUOTA_CHECK_SECONDS", 0.01):
            await self.server.add("uno")
            await self.server.end("error", "quota")
            self.assertEqual((self.server.sent, self.queue.snapshot()["paused"]), ([], "quota"))
            self.server.quota = 80
            await wait_until(lambda: bool(self.server.sent), "dispatch after quota returns")
        self.assertEqual(self.server.sent, ["uno"])

    async def test_each_project_has_its_own_turn_and_its_own_pause(self) -> None:
        other = str(self.folder.parent / f"{self.folder.name}-otro")
        self.server.busy = True
        await self.server.add("aquí")
        await self.server.add("en otro proyecto", workdir=other)
        self.assertEqual(self.server.sent, ["en otro proyecto"])  # the busy project does not hold the rest
        await self.server.add("otro más", workdir=other)
        await self.server.end("error", folder=other)
        await self.server.end("done")
        self.assertEqual(self.server.sent, ["en otro proyecto", "aquí"])
        self.assertEqual([i["prompt"] for i in self.queue.snapshot()["items"]], ["otro más"])
        self.assertEqual(self.queue.snapshot()["paused"], "stopped")

    async def test_a_new_conversation_gives_its_id_to_what_waits(self) -> None:
        self.server.busy = True
        await self.server.add("uno", conversation_id=None, workdir=str(self.folder))
        self.queue.conversation_started("agy", str(self.folder), "nueva")
        self.assertEqual(self.queue.snapshot()["items"][0]["conversation_id"], "nueva")

    async def test_nothing_goes_out_by_itself_after_a_restart_or_when_held(self) -> None:
        self.server.busy = True
        await self.server.add("uno")
        other = Server(self.folder)
        self.assertEqual(other.queue.snapshot()["paused"], "restart")
        other.queue.clear()
        await other.add("guardado en el móvil", hold=True)
        self.assertEqual(other.sent, [])
        self.assertEqual(other.queue.waiting_for(other.queue.store.items()), ["held"])

    async def test_a_held_message_does_not_stop_the_rest(self) -> None:  # FAB84-15
        await self.server.add("retenido", hold=True)
        self.assertEqual(self.server.sent, [])
        await self.server.add("normal")
        await asyncio.sleep(0.05)
        self.assertEqual(self.server.sent, ["normal"])


class QueueOverTheServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.cfg = ConfigManager(data_dir=Path(folder.name))
        self.cfg.config.default_workdir = folder.name
        self.adapter = ScriptedAdapter("ok")
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.adapter))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(cfg_mgr=self.cfg)

    async def test_a_connected_client_sees_the_queue_and_the_turn_the_server_starts(self) -> None:
        incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        received: list[dict[str, Any]] = []
        finished = asyncio.Event()
        incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                data = json.loads(message["text"])
                received.append(data)
                if data["type"] == "done":
                    finished.set()

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.cfg.config.api_token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000),
                 "server": ("loro.local", 80), "subprotocols": []}
        socket = asyncio.create_task(self.app(scope, incoming.get, send))
        await wait_until(lambda: any(e["type"] == "queue" for e in received), "initial queue snapshot")
        self.app.state.prompt_queue.add(QueueRequest(prompt="haz algo", engine="agy", id="q1"))
        await asyncio.wait_for(finished.wait(), 10)
        incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(socket, 5)

        kinds = [m["type"] for m in received]
        self.assertEqual(kinds[0], "queue")
        self.assertIn("queue_started", kinds)
        self.assertEqual(self.adapter.calls[0]["prompt"], "haz algo")
        turn = [m for m in received if m.get("stream_id") == "q1"]
        self.assertEqual((turn[0]["type"], turn[-1]["type"]), ("init", "done"))
        self.assertLess(kinds.index("queue_started"), kinds.index("init"))


class QueueRouteTests(unittest.TestCase):
    def test_read_add_and_clear(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cfg = ConfigManager(data_dir=Path(tmp))
            app = create_app(cfg_mgr=cfg)
            token = cfg.config.api_token
            # Held, so nothing is run.
            body = {"prompt": "hola", "engine": "agy", "conversation_id": "otra", "id": "x", "hold": True}
            status, data, _ = request(app, "POST", "/queue", token=token, body=body)
            self.assertEqual((status, [i["prompt"] for i in data["items"]]), (200, ["hola"]))
            self.assertEqual(request(app, "POST", "/queue", token=token, body={**body, "engine": "nope"})[0], 400)
            self.assertEqual(request(app, "POST", "/queue/nada/now", token=token)[0], 404)
            self.assertEqual(request(app, "DELETE", "/queue", token=token)[1]["items"], [])


if __name__ == "__main__":
    unittest.main()
