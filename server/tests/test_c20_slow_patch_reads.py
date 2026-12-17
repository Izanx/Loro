"""C-20 (REV-033): accepting and discarding session changes read the patches without holding the shared lock, so
`/status` answers while a slow read goes on; and what another request saved meanwhile is merged, not overwritten."""

from __future__ import annotations

import asyncio
import inspect
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from loro_api.adapters.claude import ClaudeAdapter
from loro_api.config import ConfigManager
from loro_api.schemas import SessionDiffActionRequest
from loro_api.server import create_app


def endpoint(app: Any, path: str, method: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", "") == path and method in getattr(r, "methods", ()))


class _Patches:
    """A fake Claude session: the keys of its recorded changes, and a reject that only reports them."""

    def __init__(self, keys: set[str]) -> None:
        self.keys = keys

    def patch_keys(self, target: str | None) -> set[str]:
        return set(self.keys)

    def reject(self, target: str, approved: set[str], rejected: set[str]) -> set[str]:
        return set(self.keys)


class SlowPatchReadTests(unittest.IsolatedAsyncioTestCase):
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
        self.accept = endpoint(self.app, "/diff/accept", "POST")
        self.reject = endpoint(self.app, "/diff/reject", "POST")
        self.status = endpoint(self.app, "/status", "GET")
        nonlocals = inspect.getclosurevars(self.accept).nonlocals
        self.load_state = nonlocals["load_state"]
        self.save_state = nonlocals["save_state"]

    def set_session(self, **changes: Any) -> None:
        state = self.load_state()
        state.update(engine="claude", conversation_id="c1", workdir=str(self.project), **changes)
        self.save_state(state)

    def slow_patches(self, keys: set[str]) -> tuple[asyncio.Event, asyncio.Event, Any]:
        """Makes the Claude patch read wait until the test sets `release`; `reading` is set once it has started."""
        reading, release = asyncio.Event(), asyncio.Event()

        async def read(_adapter: Any, cfg: Any, cid: str) -> _Patches:
            reading.set()
            await release.wait()
            return _Patches(keys)

        return reading, release, patch.object(ClaudeAdapter, "read_session_patches", read)

    def request(self) -> SessionDiffActionRequest:
        return SessionDiffActionRequest(conversation_id="c1", engine="claude", workdir=str(self.project), path="a.txt")

    async def test_status_answers_while_a_slow_patch_read_is_running(self) -> None:
        self.set_session()
        reading, release, slow = self.slow_patches({"k1"})
        with slow, patch("loro_api.routes.engines.get_docker_containers", AsyncMock(return_value=[])):
            task = asyncio.create_task(self.accept(self.request()))
            await asyncio.wait_for(reading.wait(), 5)  # the read has started and waits for the test
            status = await asyncio.wait_for(self.status(), 5)
            self.assertFalse(task.done())
            release.set()
            result = await asyncio.wait_for(task, 5)
        self.assertIn("ram", status)
        self.assertEqual(result, {"ok": True, "approved_count": 1})
        self.assertEqual(self.load_state()["approved_session_changes"]["c1"], ["k1"])

    async def test_changes_saved_while_the_patches_are_read_are_kept(self) -> None:
        self.set_session(approved_session_changes={"c1": ["otro"]})
        reading, release, slow = self.slow_patches({"k1", "k2"})
        with slow:
            task = asyncio.create_task(self.accept(self.request()))
            await asyncio.wait_for(reading.wait(), 5)
            # Another request, while the accept waits: it approves one change and discards k2.
            meanwhile = self.load_state()
            meanwhile["approved_session_changes"]["c1"].append("mas")
            meanwhile["rejected_codex_changes"] = {"c1": ["k2"]}
            self.save_state(meanwhile)
            release.set()
            result = await asyncio.wait_for(task, 5)
        self.assertEqual(result, {"ok": True, "approved_count": 3})
        state = self.load_state()
        self.assertEqual(state["approved_session_changes"]["c1"], ["k1", "mas", "otro"])  # k2 is not approved
        self.assertEqual(state["rejected_codex_changes"], {"c1": ["k2"]})

    async def test_status_answers_while_a_discard_reads_the_patches(self) -> None:
        self.set_session()
        reading, release, slow = self.slow_patches({"k1"})
        with slow, patch("loro_api.routes.engines.get_docker_containers", AsyncMock(return_value=[])):
            task = asyncio.create_task(self.reject(self.request()))
            await asyncio.wait_for(reading.wait(), 5)
            status = await asyncio.wait_for(self.status(), 5)
            self.assertFalse(task.done())
            release.set()
            result = await asyncio.wait_for(task, 5)
        self.assertIn("ram", status)
        self.assertTrue(result["ok"])
        self.assertEqual(self.load_state()["rejected_codex_changes"], {"c1": ["k1"]})


if __name__ == "__main__":
    unittest.main()
