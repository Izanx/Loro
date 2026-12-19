"""Deleting in the workspace waits for `workspace_write_lock` (REV-026) and the conversation list reads the
session under `state_lock` (REV-042), like the rest of the endpoints."""

from __future__ import annotations

import asyncio
import inspect
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from loro_api.config import ConfigManager
from loro_api.schemas import WorkspaceEntryRequest
from loro_api.server import create_app


def endpoint(app: Any, path: str, method: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", "") == path and method in getattr(r, "methods", ()))


def cell(function: Any, name: str) -> Any:
    """The closure cell holding `name` in a route handler."""
    return function.__closure__[function.__code__.co_freevars.index(name)]


class LockTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "proj"
        self.project.mkdir()
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.update({"default_workdir": str(self.project), "projects_dirs": [str(self.project)]})
        self.app = create_app(cfg_mgr=self.cfg)

    def observe_acquire(self, lock: asyncio.Lock) -> asyncio.Event:
        attempted = asyncio.Event()
        real_acquire = lock.acquire

        async def acquire() -> bool:
            attempted.set()
            return await real_acquire()

        patcher = patch.object(lock, "acquire", acquire)
        patcher.start()
        self.addCleanup(patcher.stop)
        return attempted

    async def test_delete_waits_for_a_save_in_progress(self) -> None:
        target = self.project / "notes.txt"
        target.write_text("draft", encoding="utf-8")
        delete = endpoint(self.app, "/workspace/delete", "POST")
        lock: asyncio.Lock = inspect.getclosurevars(
            endpoint(self.app, "/workspace/move", "POST")).nonlocals["workspace_write_lock"]  # the lock saves take
        async with lock:  # a save holding the lock
            attempted = self.observe_acquire(lock)
            task = asyncio.create_task(delete(WorkspaceEntryRequest(project=str(self.project), path="notes.txt")))
            await asyncio.wait_for(attempted.wait(), 1)
            self.assertTrue(target.exists())
            self.assertFalse(task.done())
        result = await asyncio.wait_for(task, 5)
        self.assertTrue(result["ok"])  # `trashed` is True only where the system has a trash (macOS, desktop Linux)
        self.assertFalse(target.exists())

    async def test_conversation_list_reads_the_session_under_the_lock(self) -> None:
        listing = endpoint(self.app, "/conversations", "GET")
        lock: asyncio.Lock = inspect.getclosurevars(endpoint(self.app, "/models", "GET")).nonlocals["state_lock"]
        holder = cell(listing, "load_state")
        real = holder.cell_contents
        read = asyncio.Event()

        def spy() -> dict[str, Any]:
            read.set()
            return real()

        holder.cell_contents = spy
        self.addCleanup(setattr, holder, "cell_contents", real)
        async with lock:  # someone writing state.json
            attempted = self.observe_acquire(lock)
            task = asyncio.create_task(listing(limit=1, engine="claude"))
            await asyncio.wait_for(attempted.wait(), 1)
            self.assertFalse(read.is_set())
        try:
            await asyncio.wait_for(read.wait(), 1)
        finally:
            task.cancel()  # listing real engine history is not the point here
            await asyncio.gather(task, return_exceptions=True)


if __name__ == "__main__":
    unittest.main()
