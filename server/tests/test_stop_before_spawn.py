"""SRV84-01 / FAB84-03: «Stop» pressed while the turn is still being prepared must stop it.

Before the engine's process exists there is nothing to end, so `cancel_run` answered `cancelled: false` (or `true`
without effect on an orchestration) and the adapter started the engine anyway: the whole turn ran, edited files and
spent quota. Now the order stays pending in the turn's state and the adapter reads it before it starts the engine."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

from fakes import python_program
from test_executor_permissions import RECORDER, context

from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.codex import CodexAdapter
from loro_api.config import ConfigManager
from loro_api.run_service import RunService
from loro_api.run_slots import RunSlots


class AdapterStopsBeforeStartingTests(unittest.IsolatedAsyncioTestCase):
    async def run_engine(self, engine: str, *, cancel: bool) -> tuple[list[str], bool]:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            started = root / "started.json"
            binary = python_program(root, engine, RECORDER.format(str(started)))
            cfg = ConfigManager(root / "data")
            cfg.config.engine(engine).bin = str(binary)
            state: dict[str, Any] = {"engine": engine, "workdir": str(root)}
            ctx = context(cfg, state, {})
            if cancel:
                ctx.runtime["cancel_requested"] = True  # what `cancel_run` leaves when there is no process yet
            adapter = ClaudeAdapter(root / "data") if engine == "claude" else CodexAdapter(root / "data")
            events = [e["type"] async for e in adapter.stream_prompt(ctx=ctx, prompt="hola", mode="auto")]
            return events, started.exists()

    async def test_claude_and_codex_do_not_start_after_stop(self) -> None:
        for engine in ("claude", "codex"):
            events, started = await self.run_engine(engine, cancel=True)
            self.assertEqual(events, ["cancelled"], engine)
            self.assertFalse(started, engine)

    async def test_without_stop_they_start_as_always(self) -> None:
        for engine in ("claude", "codex"):
            _, started = await self.run_engine(engine, cancel=False)
            self.assertTrue(started, engine)


class CancelRunWithoutProcessTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_leaves_the_order_pending_and_says_it_was_taken(self) -> None:
        slots = RunSlots()
        slot = slots.reserve("/tmp/p", "claude", None, None, direct=True)  # type: ignore[arg-type]
        assert slot is not None
        self.assertFalse(slot.runtime["cancel_requested"])
        service = RunService.__new__(RunService)  # `cancel_run` only reads the slot
        self.assertTrue(await RunService.cancel_run(service, slot))
        self.assertTrue(slot.runtime["cancel_requested"])
        self.assertTrue(slot.cancel_event.is_set())
        await asyncio.sleep(0)


if __name__ == "__main__":
    unittest.main()
