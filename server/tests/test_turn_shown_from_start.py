"""21-dic: a queued message vanished from the screen and its answer landed under the previous one; a nightly report
took the owner into a separate copy without a word.

- A turn is shown working, with its message, from the moment it is launched: before its engine says it works (a
  client that looked in that gap reloaded the chat over the new turn and lost it).
- A scheduled task that changed nothing leaves no copy behind when its engine's conversations can go on elsewhere.
- The history of a conversation says when it works in a copy apart, so clients can show it.
"""

import asyncio
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import arequest, wait_until
from fakes import ScriptedAdapter, ScriptedRegistry

from loro_api.config import ConfigManager
from loro_api.prompt_queue import QueueRequest
from loro_api.server import create_app


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True)
    return done.stdout


class ServerCase(unittest.IsolatedAsyncioTestCase):
    scenario = "hang"

    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = self.root / "repo"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        (self.project / "a.txt").write_text("a\n", encoding="utf-8")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        # The fake engine never says it works (`runtime["running"]`): the whole turn is the gap before a real one does.
        self.adapter = ScriptedAdapter(self.scenario)
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.adapter))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.token = self.cfg.config.api_token
        self.addAsyncCleanup(self.let_go)

    async def let_go(self) -> None:
        self.adapter.release.set()
        await asyncio.sleep(0.2)

    async def idle(self) -> None:
        for _ in range(300):
            if not (await self.status())["runs"]:
                return
            await asyncio.sleep(0.05)
        self.fail("the turn did not end")

    def copy_of(self, conversation_id: str) -> dict[str, Any] | None:
        listed = self.root / "data" / "copies.json"
        items = json.loads(listed.read_text(encoding="utf-8")) if listed.exists() else []
        return next((c for c in items if c.get("conversation_id") == conversation_id), None)

    async def status(self) -> dict[str, Any]:
        code, body, _ = await arequest(self.app, "GET", "/status", token=self.token)
        self.assertEqual(code, 200)
        return body


class TurnShownFromStartTests(ServerCase):
    async def test_a_queued_message_is_working_with_its_text_before_the_engine_says_so(self) -> None:
        prompt = "anota en el changelog la revisión de compatibilidad con esas versiones " + "x" * 200
        self.app.state.prompt_queue.add(QueueRequest(prompt=prompt, engine="agy", id="q1", workdir=str(self.project)))
        await wait_until(lambda: bool(self.adapter.calls), "the queued turn reaching the engine")
        status = await self.status()
        run = status["active_run"]
        self.assertTrue(run["running"], "a client looking now would reload the chat over the new turn")
        self.assertEqual(run["prompt"], prompt)  # whole, so the client can tell it from the last message it has
        self.assertTrue(status["runs"] and status["runs"][0]["running"])
        self.adapter.release.set()
        await self.idle()
        self.assertFalse((await self.status())["active_run"]["running"])

    async def test_a_message_sent_over_the_socket_too(self) -> None:
        incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        received: list[dict[str, Any]] = []
        incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                received.append(json.loads(message["text"]))

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {self.token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000), "server": ("loro.local", 80),
                 "subprotocols": []}
        socket = asyncio.create_task(self.app(scope, incoming.get, send))
        message = {"type": "chat", "prompt": "ahora imagino que sigues trabajando", "client_message_id": "m1",
                   "workdir": str(self.project)}
        incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})
        await wait_until(lambda: bool(self.adapter.calls), "the turn reaching the engine")
        run = (await self.status())["active_run"]
        self.assertEqual((run["running"], run["prompt"]), (True, "ahora imagino que sigues trabajando"))
        self.adapter.release.set()
        await wait_until(lambda: any(e.get("type") == "done" for e in received), "the answer")
        incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(socket, 5)


class ScheduledCopyTests(ServerCase):
    scenario = "ok"

    async def run_task(self, **extra: Any) -> str:
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "vigila las versiones", "project": str(self.project), "engine": "agy", "kind": "daily",
            "time": "03:00", **extra})
        self.assertEqual(code, 200, task)
        code, _, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
        self.assertEqual(code, 200)
        await wait_until(lambda: bool(self.adapter.calls), "the task reaching the engine")
        await self.idle()
        await asyncio.sleep(0.1)
        return str(self.adapter.calls[0]["workdir"])

    async def test_a_task_that_changed_nothing_leaves_no_copy_and_its_report_opens_in_the_project(self) -> None:
        folder = await self.run_task()
        self.assertNotEqual(Path(folder).resolve(), self.project, "the task itself runs apart from the owner's work")
        self.assertIsNone(self.copy_of(self.adapter.conversation_id))
        self.assertFalse(Path(folder).exists())
        code, body, _ = await arequest(self.app, "GET", f"/conversations/{self.adapter.conversation_id}/messages",
                                       token=self.token)
        self.assertEqual((code, body["in_copy"]), (200, False))

    async def test_a_task_that_changed_something_keeps_its_copy_and_says_so(self) -> None:
        self.adapter.scenario = "edit"
        await self.run_task()
        copy = self.copy_of(self.adapter.conversation_id)
        self.assertIsNotNone(copy, "its changes wait there to be applied")
        _, body, _ = await arequest(self.app, "GET", f"/conversations/{self.adapter.conversation_id}/messages",
                                    token=self.token)
        self.assertTrue(body["in_copy"])

    async def test_a_task_that_goes_on_in_the_same_conversation_keeps_its_copy(self) -> None:
        await self.run_task(same_conversation=True)
        self.assertIsNotNone(self.copy_of(self.adapter.conversation_id))


if __name__ == "__main__":
    unittest.main()
