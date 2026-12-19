"""C-8: /ws/terminal keeps listening while a command runs, so "cancel" stops it (and what it started) at once."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from posix_only import posix_only

from loro_api import protected_paths
from loro_api.config import ConfigManager
from loro_api.server import create_app


def process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def wait_dead(pid: int, seconds: float = 2.0) -> bool:
    """The process is gone (an orphan is reaped by init a moment after its parent dies)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not process_alive(pid):
            return True
        await asyncio.sleep(0.05)
    return not process_alive(pid)


class SocketClient:
    """A WebSocket to the app through ASGI: real middleware and routes, no network."""

    def __init__(self, app: Any, token: str) -> None:
        self.inbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        scope = {"type": "websocket", "path": "/ws/terminal", "raw_path": b"/ws/terminal", "query_string": b"",
                 "root_path": "", "scheme": "ws", "subprotocols": [],
                 "headers": [(b"host", b"loro.local"), (b"authorization", f"Bearer {token}".encode())],
                 "client": ("203.0.113.7", 50000), "server": ("loro.local", 80)}
        self.inbox.put_nowait({"type": "websocket.connect"})
        self.task = asyncio.create_task(app(scope, self.inbox.get, self.outbox.put))

    async def accepted(self) -> bool:
        return (await asyncio.wait_for(self.outbox.get(), 10))["type"] == "websocket.accept"

    def send(self, data: dict[str, Any]) -> None:
        self.inbox.put_nowait({"type": "websocket.receive", "text": json.dumps(data)})

    async def receive(self, timeout: float = 10) -> dict[str, Any]:
        while True:
            message = await asyncio.wait_for(self.outbox.get(), timeout)
            if message["type"] == "websocket.send":
                return json.loads(message["text"])
            if message["type"] == "websocket.close":
                return {"type": "closed"}

    async def close(self) -> None:
        self.inbox.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 10)


class TerminalSocketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        home = root / "home"
        self.project = home / "proy"
        self.elsewhere = root / "otra"
        for path in (self.project, self.elsewhere):
            path.mkdir(parents=True)
        for patcher in (mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}),
                        mock.patch.object(protected_paths, "_extra", []),
                        mock.patch.object(protected_paths, "_allowed", [])):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(root / "data")
        self.cfg.config.default_workdir = str(self.project)
        self.cfg.config.allow_remote_terminal = True
        self.socket = SocketClient(create_app(cfg_mgr=self.cfg), self.cfg.config.api_token)
        self.assertTrue(await self.socket.accepted())

    async def asyncTearDown(self) -> None:
        await self.socket.close()

    @posix_only("sh")

    async def test_cancel_stops_a_long_command_and_its_children_at_once(self) -> None:
        self.socket.send({"type": "exec", "command": "sh -c 'sleep 30 & echo $!; wait'"})
        first = await self.socket.receive()
        self.assertEqual(first["type"], "stdout", first)
        child = int(first["text"])
        started = time.monotonic()
        self.socket.send({"type": "cancel"})
        done = await self.socket.receive(timeout=5)
        self.assertEqual(done["type"], "done", done)
        self.assertNotEqual(done["returncode"], 0)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertTrue(await wait_dead(child), "the command's child survived the cancel")

    @posix_only("sh")

    async def test_a_second_command_waits_for_the_first(self) -> None:
        self.socket.send({"type": "exec", "command": "echo ready; sleep 30"})
        self.assertEqual(await self.socket.receive(), {"type": "stdout", "text": "ready\n"})
        self.socket.send({"type": "exec", "command": "echo hola"})
        refused = await self.socket.receive()
        self.assertEqual(refused["type"], "error")
        self.socket.send({"type": "cancel"})
        self.assertEqual((await self.socket.receive(timeout=5))["type"], "done")
        self.socket.send({"type": "exec", "command": "echo hola"})
        self.assertEqual(await self.socket.receive(), {"type": "stdout", "text": "hola\n"})
        self.assertEqual(await self.socket.receive(), {"type": "done", "returncode": 0})

    @posix_only("sh")

    async def test_a_line_over_the_reader_limit_does_not_block_the_command(self) -> None:
        # SEC-06: 200 KB without a newline used to raise in the reader and leave the process stuck on a full pipe.
        self.socket.send({"type": "exec", "command": "head -c 200000 /dev/zero | tr '\\0' a; echo; echo fin"})
        seen: list[dict[str, Any]] = []
        while True:
            message = await self.socket.receive(timeout=10)
            seen.append(message)
            if message["type"] == "done":
                break
        self.assertEqual(seen[-1], {"type": "done", "returncode": 0})
        self.assertTrue(any("fin" in str(m.get("text", "")) for m in seen), seen)

    async def test_turning_the_terminal_off_stops_the_next_command(self) -> None:
        self.cfg.config.allow_remote_terminal = False
        self.socket.send({"type": "exec", "command": "echo hola"})
        self.assertEqual(await self.socket.receive(), {"type": "error", "text": "Activa la terminal remota en Configurar."})

    async def test_only_in_an_opened_project_and_never_empty(self) -> None:
        self.socket.send({"type": "exec", "command": "echo hola", "workdir": str(self.elsewhere)})
        self.assertEqual((await self.socket.receive())["type"], "error")
        self.socket.send({"type": "exec", "command": "   "})
        self.assertEqual(await self.socket.receive(), {"type": "error", "text": "Comando vacío"})


if __name__ == "__main__":
    unittest.main()
