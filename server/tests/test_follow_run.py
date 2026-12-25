"""Following a turn that is working, and sending again right after stopping one."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api import project_secrets
from loro_api.config import ConfigManager
from loro_api.server import create_app

RUNNING = "11111111-1111-1111-1111-111111111111"


async def call(app: Any, token: str, path: str, body: dict[str, Any], method: str = "POST") -> tuple[int, str]:
    payload = json.dumps(body).encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(b"host", b"loro.local"), (b"authorization", f"Bearer {token}".encode()),
                    (b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())],
        "client": ("203.0.113.7", 50000), "server": ("loro.local", 80),
    }
    sent = False
    status = 0
    out = bytearray()

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if sent:
            await asyncio.Future()  # The client remains connected until the response ends.
        sent = True
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        else:
            out.extend(message.get("body", b""))

    await asyncio.wait_for(app(scope, receive, send), timeout=10)
    return status, out.decode()


class FollowRunTests(unittest.TestCase):
    def setUp(self) -> None:
        folders = [tempfile.TemporaryDirectory() for _ in range(2)]
        for folder in folders:
            self.addCleanup(folder.cleanup)
        data, home = (Path(f.name).resolve() for f in folders)
        patcher = mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        (home / ".gemini/antigravity-cli/brain/otra").mkdir(parents=True)  # an Antigravity conversation to open
        self.cfg = ConfigManager(data)
        self.app = create_app(cfg_mgr=self.cfg)

    def run_while_working(self, scenario: Any) -> None:
        async def main() -> None:
            started, release = asyncio.Event(), asyncio.Event()
            runtimes: list[dict[str, Any]] = []

            async def working(_self: Any, ctx: Any, **_: Any) -> Any:
                async with ctx.exec_lock:
                    ctx.runtime.update(running=True, cancel_requested=False, conversation_id=RUNNING)
                    runtimes.append(ctx.runtime)
                    started.set()
                    try:
                        await release.wait()
                        yield {"type": "done", "conversation_id": RUNNING, "response": "hecho"}
                    finally:
                        ctx.runtime["running"] = False

            with mock.patch("loro_api.adapters.agy.AgyAdapter.stream_prompt", new=working):
                first = asyncio.create_task(
                    call(self.app, self.cfg.config.api_token, "/chat/stream", {"prompt": "uno"})
                )
                await asyncio.wait_for(started.wait(), timeout=5)
                try:
                    await scenario(runtimes[0], release, first)
                finally:
                    release.set()
                    await first

        asyncio.run(main())

    def test_another_chat_can_be_opened_and_the_finished_turn_does_not_pull_you_back(self) -> None:
        token = self.cfg.config.api_token

        async def scenario(_runtime: dict[str, Any], release: asyncio.Event, first: asyncio.Task) -> None:
            for change in ({"conversation_id": RUNNING}, {"conversation_id": "otra"}, {"model": "x"},
                           {"new_session": True}):
                status, _ = await call(self.app, token, "/session", change)
                self.assertEqual(status, 200, change)
            release.set()
            await asyncio.wait_for(first, 5)
            _, body = await call(self.app, token, "/status", {}, method="GET")
            self.assertIsNone(json.loads(body)["session"]["conversation_id"])

        self.run_while_working(scenario)

    def test_reconnecting_to_a_run_does_not_show_a_secret(self) -> None:
        token = self.cfg.config.api_token
        project_secrets.set_secret(str(self.cfg.data_dir), "API_KEY", "muy-secreto-123")

        async def scenario(runtime: dict[str, Any], _release: asyncio.Event, _first: asyncio.Task) -> None:
            runtime["text"] = "la clave es muy-secreto-123"
            status, body = await call(self.app, token, "/status", {}, method="GET")
            self.assertEqual(status, 200)
            self.assertNotIn("muy-secreto-123", body)
            self.assertIn("API_KEY", body)

        self.run_while_working(scenario)

    def test_a_message_sent_while_the_previous_one_stops_waits_for_it(self) -> None:
        token = self.cfg.config.api_token

        async def scenario(runtime: dict[str, Any], release: asyncio.Event, _first: asyncio.Task) -> None:
            # Messages of the conversation that is working: another conversation would start beside it, read-only (C-32).
            _, body = await call(self.app, token, "/chat/stream", {"prompt": "dos", "conversation_id": RUNNING})
            self.assertIn('"error_kind": "busy"', body)
            runtime["cancel_requested"] = True
            asyncio.get_running_loop().call_later(0.1, release.set)
            _, body = await call(self.app, token, "/chat/stream", {"prompt": "tres", "conversation_id": RUNNING})
            self.assertNotIn('"error_kind": "busy"', body)

        self.run_while_working(scenario)


if __name__ == "__main__":
    unittest.main()
