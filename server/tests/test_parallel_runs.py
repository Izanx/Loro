"""Several conversations work at once, one per project (CONV-06)."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import CHAT_END, request, wait_for_stream, wait_until
from fakes import ScriptedRegistry

from loro_api.config import ConfigManager
from loro_api.live_run import LiveRun, current_live_run
from loro_api.run_slots import RunSlots, SessionView, same_project
from loro_api.server import create_app


def view() -> SessionView:
    return SessionView({}, dict, lambda _state: None)


class SlotRuleTests(unittest.TestCase):
    def test_one_per_project_and_as_many_projects_as_wanted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            slots = RunSlots()
            first = slots.reserve(f"{tmp}/a", "agy", "c1", view())
            self.assertIsNotNone(first)
            self.assertIsNone(slots.reserve(f"{tmp}/a", "agy", "c2", view()))
            self.assertIsNone(slots.reserve(f"{tmp}/a/dentro", "agy", None, view()))
            self.assertIsNone(slots.reserve(f"{tmp}/b", "agy", "c1", view()))  # the same conversation
            for index in range(6):
                self.assertIsNotNone(slots.reserve(f"{tmp}/p{index}", "agy", None, view()))
            assert first is not None
            slots.release(first)
            self.assertIsNotNone(slots.reserve(f"{tmp}/a", "agy", "c2", view()))

    def test_new_in_finds_only_a_new_conversation_of_that_project(self) -> None:  # REV-062
        with tempfile.TemporaryDirectory() as tmp:
            slots = RunSlots()
            named = slots.reserve(f"{tmp}/a", "agy", "c1", view())
            self.assertIsNotNone(named)
            self.assertIsNone(slots.new_in(f"{tmp}/a"))  # the turn of a named conversation is not «new»
            fresh = slots.reserve(f"{tmp}/b", "agy", None, view())
            self.assertIs(slots.new_in(f"{tmp}/b"), fresh)
            self.assertIs(slots.new_in(f"{tmp}/b/sub"), fresh)
            self.assertIsNone(slots.new_in(f"{tmp}/c"))  # never the newest one elsewhere

    def test_a_new_chat_never_adopts_the_turn_of_another_engine_or_of_a_post(self) -> None:  # N-33
        with tempfile.TemporaryDirectory() as tmp:
            slots = RunSlots()
            fresh = slots.reserve(f"{tmp}/a", "claude", None, view())
            assert fresh is not None
            self.assertIsNone(slots.new_in(f"{tmp}/a", "codex"))
            self.assertIs(slots.new_in(f"{tmp}/a", "claude"), fresh)
            fresh.unattended = True  # a post started it: «Stop» in a new chat of that folder must not reach it either
            self.assertIsNone(slots.new_in(f"{tmp}/a"))

    def test_a_client_asking_for_its_conversation_gets_its_turn_and_not_the_newest(self) -> None:
        # 21-dic: a Claude turn and, later, a Codex one in another conversation. The phone asked `/status` without
        # saying which conversation, got the Codex turn and showed its own running Claude turn as finished.
        with tempfile.TemporaryDirectory() as tmp:
            slots = RunSlots()
            mine = slots.reserve(f"{tmp}/a", "claude", "mine", view())
            other = slots.reserve(f"{tmp}/b", "codex", "other", view())
            self.assertIs(slots.pick("mine", f"{tmp}/b"), mine)
            self.assertIs(slots.pick("other", f"{tmp}/a"), other)
            self.assertIs(slots.pick("gone", f"{tmp}/c"), other)  # unknown: the newest, so «working elsewhere» shows

    def test_the_home_folder_does_not_hold_every_project(self) -> None:
        home = str(Path.home())
        self.assertTrue(same_project(home, home))
        self.assertFalse(same_project(home, f"{home}/proyecto"))

    def test_a_finished_turn_only_moves_a_session_still_in_its_chat(self) -> None:
        shared: dict[str, Any] = {"engine": "agy", "workdir": "/tmp/a", "conversation_id": None, "turns": 0}

        def save(state: dict[str, Any]) -> None:
            shared.clear()
            shared.update(state)

        mine = SessionView(shared, lambda: dict(shared), save)
        state = mine.load()
        state.update(conversation_id="nueva", turns=1, custom_titles={"nueva": "Título"})
        mine.save(state)
        self.assertEqual((shared["conversation_id"], shared["turns"]), ("nueva", 1))

        shared["conversation_id"] = "otra"  # the user moved on
        state.update(turns=2)
        mine.save(state)
        self.assertEqual((shared["conversation_id"], shared["turns"]), ("otra", 1))
        self.assertEqual(shared["custom_titles"], {"nueva": "Título"})


class Working:
    """An engine whose turns end when the test says so."""

    engine_id = "agy"
    display_name = "Working"

    def __init__(self) -> None:
        self.turns: dict[str, asyncio.Event] = {}
        self.runs: list[LiveRun] = []

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        done = self.turns[prompt] = asyncio.Event()
        if (run := current_live_run()) is not None:
            self.runs.append(run)
        async with ctx.exec_lock:
            ctx.runtime.update(running=True, conversation_id=f"c-{prompt}", prompt=prompt, text="", steps=[])
            try:
                yield {"type": "init", "conversation_id": f"c-{prompt}"}
                await done.wait()
                yield {"type": "done", "conversation_id": f"c-{prompt}", "response": prompt}
            finally:
                ctx.runtime["running"] = False


class ParallelOverTheServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name in ("a", "b"):
            (self.root / name).mkdir()
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.projects_dirs = [str(self.root)]  # «a» and «b» are opened projects
        self.engine = Working()
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine))
        patcher.start()
        self.addCleanup(patcher.stop)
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

    async def asyncTearDown(self) -> None:
        for event in self.engine.turns.values():
            event.set()
        try:
            await asyncio.wait_for(asyncio.gather(*(run.wait_finished() for run in self.engine.runs)), 5)
        finally:
            self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(self.socket, 5)

    def say(self, message: dict[str, Any]) -> None:
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})

    async def cancel(self, **target: str) -> None:
        # A pong confirms the preceding command on this socket was handled.
        expected = sum(e["type"] == "pong" for e in self.received)
        self.say({"type": "cancel", **target})
        self.say({"type": "ping"})
        await wait_until(lambda: sum(e["type"] == "pong" for e in self.received) > expected, "pong")

    async def chat(self, prompt: str, project: str) -> None:
        self.say({"type": "chat", "prompt": prompt, "client_message_id": prompt,
                        "workdir": str(self.root / project), "conversation_id": None})
        await wait_for_stream(self.received, prompt, "init", "error")

    def of(self, stream: str) -> list[str]:
        return [m["type"] for m in self.received if m.get("stream_id") == stream]

    async def test_two_projects_work_at_once_and_stop_reaches_only_the_one_asked(self) -> None:
        await self.chat("uno", "a")
        await self.chat("dos", "b")
        await self.chat("tres", "a")  # its project is busy
        self.assertEqual((self.of("uno"), self.of("dos")), (["init"], ["init"]))
        self.assertEqual(self.of("tres"), ["error"])
        self.assertEqual(sorted(self.engine.turns), ["dos", "uno"])
        self.engine.turns["dos"].set()
        await wait_for_stream(self.received, "dos", *CHAT_END)
        self.assertEqual((self.of("uno"), self.of("dos")), (["init"], ["init", "done"]))

    async def test_a_cancel_without_conversation_or_folder_stops_nothing(self) -> None:  # REV-062
        stopped: list[str] = []

        async def stop(state: dict[str, Any]) -> bool:  # the fake engine has no process to kill
            stopped.append(str(state.get("prompt") or ""))
            return True

        await self.chat("uno", "a")
        await self.chat("dos", "b")
        with mock.patch("loro_api.run_service.cancel_runtime_proc", stop):
            await self.cancel()
            self.assertEqual(stopped, [])  # before: the turn of the shared session's chat
            await self.cancel(workdir=str(self.root / "b"))  # a new chat, by its folder
            self.assertEqual(stopped, ["dos"])
            await self.cancel(conversation_id="c-uno")
            self.assertEqual(stopped, ["dos", "uno"])


class CancelRouteTests(unittest.TestCase):
    def test_the_route_asks_which_conversation(self) -> None:  # REV-062
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(data_dir=Path(tmp))
            app = create_app(cfg_mgr=cfg)
            status, body, _ = request(app, "POST", "/chat/cancel", token=cfg.config.api_token,
                                      headers={"x-loro-lang": "en"})
            self.assertEqual(status, 400, body)
            self.assertIn("Say which conversation to stop.", str(body))
            for query in ("conversation_id=nada", f"workdir={tmp}"):
                status, body, _ = request(app, "POST", f"/chat/cancel?{query}", token=cfg.config.api_token)
                self.assertEqual((status, body), (200, {"cancelled": False}))


if __name__ == "__main__":
    unittest.main()


class StatusRouteTests(unittest.TestCase):
    """21-dic: `/status` describes the turn the client asks about, never the shared session's chat by default."""

    def test_a_new_chat_asks_by_its_folder_and_gets_only_the_new_turn_there(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            made: list[RunSlots] = []

            def capture(*args: Any, **kwargs: Any) -> RunSlots:
                made.append(RunSlots(*args, **kwargs))
                return made[-1]

            cfg = ConfigManager(data_dir=Path(tmp) / "data")
            with mock.patch("loro_api.server.RunSlots", side_effect=capture):
                app = create_app(cfg_mgr=cfg)
            slots = made[0]
            a, b = f"{tmp}/a", f"{tmp}/b"
            slots.reserve(a, "claude", None, view())  # this client's new chat, still without an id
            slots.reserve(b, "codex", "theirs", view())  # another client's chat, newer

            def shown(query: str) -> Any:
                status, body, _ = request(app, "GET", f"/status{query}", token=cfg.config.api_token)
                self.assertEqual(status, 200, body)
                return body["active_run"]["conversation_id"]

            self.assertEqual(shown("?conversation_id=theirs"), "theirs")
            self.assertIsNone(shown(f"?workdir={a}"))  # the new chat's own turn (no id yet), not «theirs»
            self.assertEqual(request(app, "GET", f"/status?workdir={tmp}/c", token=cfg.config.api_token)[1]
                             ["active_run"]["running"], False)  # nothing new there: nothing, not the newest elsewhere
