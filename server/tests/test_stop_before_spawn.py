"""SRV84-01 / FAB84-03: «Stop» pressed while the turn is still being prepared must stop it.

Before the engine's process exists there is nothing to end, so `cancel_run` answered `cancelled: false` (or `true`
without effect on an orchestration) and the adapter started the engine anyway: the whole turn ran, edited files and
spent quota. Now the order stays pending in the turn's state and the adapter reads it before it starts the engine."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import python_program
from test_executor_permissions import RECORDER, context

from loro_api.adapters import opencode
from loro_api.adapters.base import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.codex import CodexAdapter
from loro_api.config import ConfigManager
from loro_api.engine_processes import process_group_kwargs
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


class StopDuringPreparationTests(unittest.IsolatedAsyncioTestCase):
    async def test_opencode_does_not_start_when_stop_comes_while_it_reads_its_options(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            started = root / "started.json"
            binary = python_program(root, "opencode", RECORDER.format(str(started)))
            cfg = ConfigManager(root / "data")
            cfg.config.engine("opencode").bin = str(binary)
            ctx = context(cfg, {"engine": "opencode", "workdir": str(root)}, {})

            def flags_then_stop(_binary: str) -> frozenset[str]:
                ctx.runtime["cancel_requested"] = True  # what `cancel_run` leaves: the first check has passed
                return frozenset()

            with mock.patch.object(opencode, "run_flags", flags_then_stop):
                events = [e["type"] async for e in opencode.OpenCodeAdapter(root / "data").stream_prompt(
                    ctx=ctx, prompt="hola", mode="auto")]
            self.assertEqual(events[-1], "cancelled")
            self.assertFalse(started.exists(), "the engine never starts after Stop")

    async def test_an_engine_started_just_as_stop_came_is_stopped_at_once(self) -> None:
        proc = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(30)", **process_group_kwargs())  # as the engines start
        self.addCleanup(lambda: proc.returncode is None and proc.kill())
        runtime: dict[str, Any] = {"cancel_requested": True, "active_proc": None}
        ctx = AgentRunContext.__new__(AgentRunContext)
        ctx.runtime = runtime
        ctx.set_active_process(proc, "opencode")
        await asyncio.wait_for(proc.wait(), 10)
        self.assertIsNotNone(proc.returncode)


class OpenCodeSaysItStartedTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_resumed_conversation_also_says_it_started(self) -> None:
        """REV10-A7: only a new session sent `init`; a resumed one that failed later looked never started."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            line = '{"type": "text", "sessionID": "ses_1", "part": {"type": "text", "text": "Hola", "messageID": "m1"}}'
            binary = python_program(root, "opencode", f"print({line!r}, flush=True)\n")
            cfg = ConfigManager(root / "data")
            cfg.config.engine("opencode").bin = str(binary)
            ctx = context(cfg, {"engine": "opencode", "workdir": str(root)}, {})
            adapter = opencode.OpenCodeAdapter(root / "data")
            with mock.patch.object(opencode, "run_flags", lambda _b: frozenset()), \
                    mock.patch.object(adapter, "_session_info", mock.AsyncMock(return_value={"directory": str(root)})):
                events = [e["type"] async for e in adapter.stream_prompt(
                    ctx=ctx, prompt="hola", mode="auto", conversation_id="ses_1")]
            self.assertEqual(events.count("init"), 1, events)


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


class ConnectorStopsBeforeStartingTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_cli_connector_does_not_start_after_stop(self) -> None:
        """REV10-A6: the CLI connectors cleared the pending Stop and ran the whole turn."""
        import asyncio as aio

        from loro_api.adapters.cli import CliAgentAdapter
        from loro_api.engine_manifests import EngineManifest

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp).resolve()
            started = root / "started"

            class Fake(CliAgentAdapter):
                manifest = EngineManifest("falso", "Falso", default_bin=sys.executable)

                def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
                    return [binary, "-c", f"open({str(started)!r}, 'w').write('x')"]

            cfg = ConfigManager(root / "data").config
            for cancel in (True, False):
                runtime: dict[str, Any] = {"cancel_requested": cancel}
                ctx = AgentRunContext(cfg=cfg, runtime=runtime, download_registry={},
                                      load_state=lambda: {"workdir": str(root)}, save_state=lambda _: None,
                                      add_recent_workdir=lambda *_: None, exec_lock=aio.Lock(), state_lock=aio.Lock())
                events = [e["type"] async for e in Fake().stream_prompt(ctx, "hola")]
                self.assertEqual((events == ["cancelled"], started.exists()), (cancel, not cancel), events)


if __name__ == "__main__":
    unittest.main()
