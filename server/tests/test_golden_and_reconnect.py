"""Golden transcripts, reconnection, queue and quota tests (sprint 1, task 5).

Covers:
- Golden transcripts: each fake adapter scenario yields the right events.
- OpenCode todowrite checklist and task subagent mapping.
- LiveRun reconnection: a listener that drops and reattaches gets every event.
- LiveRun cursor resumption with after_seq.
- Queue semantics: follow-after-seq + push (simulating encolar + seguir).
- Quota fence: quota_before and quota_after_edit scenarios stop the run correctly.
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from loro_api import live_run
from loro_api.adapters.opencode import TOOL_NAMES, _activity_events, _tool_step
from loro_api.quota_errors import (
    classify_error,
    effective_quota_percent,
    had_side_effects,
    remaining_quota_percent,
)
from tests.fakes import ScriptedAdapter

# ──  Golden transcripts (fake adapter)  ──────────────────────────────────────

class FakeGoldenTranscriptsTests(unittest.IsolatedAsyncioTestCase):
    async def test_ok_scenario_yields_init_status_and_delta(self) -> None:
        adapter = ScriptedAdapter(scenario="ok")
        events = [e async for e in adapter.stream_prompt(workdir=".", ctx=adapter)]
        types = [e["type"] for e in events]
        self.assertEqual(types, ["init", "status", "delta", "done"])

    async def test_edit_scenario_includes_edit_file_step(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            adapter = ScriptedAdapter(scenario="edit")
            events = [e async for e in adapter.stream_prompt(workdir=td, ctx=adapter)]
            tool_names = [e.get("tool_name") for e in events if e.get("tool_name")]
            self.assertIn("edit_file", tool_names)
            self.assertTrue((Path(td) / "fake-edit.txt").exists())

    async def test_fail_mid_yields_delta_then_error(self) -> None:
        adapter = ScriptedAdapter(scenario="fail_mid")
        events = [e async for e in adapter.stream_prompt(workdir=".", ctx=adapter)]
        types = [e["type"] for e in events]
        self.assertEqual(types, ["init", "status", "delta", "error"])

    async def test_quota_before_yields_only_init_and_quota_error(self) -> None:
        adapter = ScriptedAdapter(scenario="quota_before")
        events = [e async for e in adapter.stream_prompt(workdir=".", ctx=adapter)]
        types = [e["type"] for e in events]
        self.assertEqual(types, ["init", "error"])
        self.assertEqual(classify_error(events[-1]["message"]), "quota")

    async def test_quota_after_edit_yields_status_edit_and_quota_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            adapter = ScriptedAdapter(scenario="quota_after_edit")
            events = [e async for e in adapter.stream_prompt(workdir=td, ctx=adapter)]
            self.assertIn("edit_file", [e.get("tool_name") for e in events])
            self.assertEqual(events[-1]["type"], "error")
            self.assertEqual(classify_error(events[-1]["message"]), "quota")

    async def test_memory_scenario_includes_turn_id_in_output(self) -> None:
        class FakeCtx:
            system_wrapper = "[[LORO:contexto]]\nTurno abc123def45678901 — contexto\n[[/LORO:contexto]]"
        adapter = ScriptedAdapter(scenario="memory")
        events = [e async for e in adapter.stream_prompt(workdir=".", ctx=FakeCtx())]
        response = "".join(e.get("text", "") for e in events if e.get("type") == "delta")
        self.assertIn("abc123def45678901", response)
        self.assertIn("LORO:memory", response)


# ──  OpenCode tool mapping (golden transcripts)  ─────────────────────────────

class OpenCodeStepTests(unittest.TestCase):
    def test_todowrite_maps_to_update_checklist(self) -> None:
        part = {
            "tool": "todowrite",
            "state": {
                "status": "completed",
                "input": {
                    "todos": [
                        {"content": "Revisar código", "status": "in_progress"},
                        {"content": "Escribir tests", "status": "pending"},
                    ]
                },
            },
        }
        step = _tool_step(part)
        assert step is not None
        self.assertEqual(step["tool_name"], "update_checklist")


    def test_task_maps_to_invoke_subagent(self) -> None:
        part = {
            "tool": "task",
            "state": {
                "status": "running",
                "input": {"description": "Buscar bugs", "subagent_type": "explore"},
            },
        }
        step = _tool_step(part)
        assert step is not None
        self.assertEqual(step["tool_name"], "invoke_subagent")

    def test_all_opencode_tools_map_to_known_loro_tools(self) -> None:
        for opencode_tool, loro_tool in TOOL_NAMES.items():
            with self.subTest(opencode_tool=opencode_tool):
                part = {
                    "tool": opencode_tool,
                    "state": {
                        "status": "completed",
                        "input": {
                            "command": "echo ok",
                            "filePath": "/tmp/a.txt",
                            "pattern": "*.py",
                            "query": "test",
                            "url": "https://example.com",
                            "description": "Ayudante",
                            "title": "Título",
                        },
                    },
                }
                step = _tool_step(part)
                assert step is not None, f"No step for {opencode_tool}"
                self.assertEqual(step["tool_name"], loro_tool)

    def test_tool_step_parses_state_properly(self) -> None:
        part = {
            "tool": "bash",
            "state": {
                "status": "completed",
                "input": {"command": "ls -la"},
                "metadata": {"exit": 0, "output": "total 42"},
            },
        }
        step = _tool_step(part)
        assert step is not None
        self.assertEqual(step["tool_name"], "run_command")
        self.assertEqual(step["command"], "ls -la")
        self.assertEqual(step["step_state"], "DONE")
        self.assertEqual(step["exit_code"], 0)

    def test_tool_step_failed_state(self) -> None:
        part = {
            "tool": "read",
            "state": {"status": "error", "error": "File not found", "input": {"filePath": "/nope"}},
        }
        step = _tool_step(part)
        assert step is not None
        self.assertEqual(step["step_state"], "FAILED")
        self.assertEqual(step["tool_name"], "view_file")

    def test_tool_step_running_state(self) -> None:
        part = {
            "tool": "edit",
            "state": {"status": "running", "input": {"filePath": "/tmp/f.py"}},
        }
        step = _tool_step(part)
        assert step is not None
        self.assertEqual(step["step_state"], "RUNNING")
        self.assertEqual(step["tool_name"], "edit_file")
        self.assertIn("/tmp/f.py", step["paths"])

    def test_tool_step_handles_missing_state_gracefully(self) -> None:
        part = {"tool": "unknown", "state": {"status": ""}}
        step = _tool_step(part)
        assert step is not None
        self.assertEqual(step["tool_name"], "unknown")
        self.assertEqual(step["step_state"], "RUNNING")


# ──  LiveRun reconnection  ──────────────────────────────────────────────────

class LiveRunReconnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_reconnection_gets_all_events_without_duplicates(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            for text in ("Hola ", "mundo", "!"):
                yield {"type": "delta", "text": text}
            yield {"type": "done", "response": "Hola mundo!"}

        run = live_run.LiveRun(events=_gen())
        # First listener reads one event then "drops"
        first_listener = run.follow()
        self.assertEqual((await anext(first_listener))["text"], "Hola ")
        await first_listener.aclose()  # type: ignore[attr-defined]

        # Second listener reconnects and gets all events
        second_listener = run.follow()
        events = [e async for e in second_listener]
        self.assertEqual([e["text"] for e in events if e["type"] == "delta"], ["Hola ", "mundo", "!"])

    async def test_reconnection_with_cursor_skips_seen_events(self) -> None:
        gate = asyncio.Event()

        async def _gen() -> AsyncIterator[dict[str, Any]]:
            for text in ("1", "2", "3"):
                yield {"type": "delta", "text": text}
            await gate.wait()
            yield {"type": "delta", "text": "4"}
            yield {"type": "done", "response": "1234"}

        run = live_run.LiveRun(events=_gen())
        # Read first two events
        follower = run.follow()
        first_two: list[dict[str, Any]] = []
        async for ev in follower:
            first_two.append(ev)
            if len(first_two) == 2:
                break

        self.assertEqual([e["seq"] for e in first_two], [1, 2])

        # Push an event while disconnected (simulating queued message result)
        await run.push({"type": "progress_voice", "text": "mitad"})
        gate.set()

        # Reconnect with cursor = 2, should resume from seq 3
        resumed = [e async for e in run.follow(after_seq=2)]
        seqs = [e["seq"] for e in resumed]
        texts = [e.get("text", "") for e in resumed if e.get("type") in ("delta", "progress_voice")]
        # After breaking at seq 2, the generator may have already yielded "3".
        # push "mitad" → seq 4, then gate.set() → "4" → seq 5, done → seq 6
        self.assertEqual(seqs, [3, 4, 5, 6])
        self.assertEqual(texts, ["3", "mitad", "4"])

    async def test_multiple_listeners_get_same_events(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            for i in range(3):
                await asyncio.sleep(0)
                yield {"type": "delta", "text": str(i)}
            yield {"type": "done", "response": "xyz"}

        run = live_run.LiveRun(events=_gen())

        async def collect() -> list[int]:
            return [e["seq"] async for e in run.follow()]

        a, b, c = await asyncio.gather(collect(), collect(), collect())
        self.assertEqual(a, [1, 2, 3, 4])
        self.assertEqual(b, [1, 2, 3, 4])
        self.assertEqual(c, [1, 2, 3, 4])

    async def test_run_finished_reconnects_still_get_all_events(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "delta", "text": "hecho"}
            yield {"type": "done", "response": "hecho"}

        run = live_run.LiveRun(events=_gen())
        await run.wait_finished()
        events = [e async for e in run.follow()]
        self.assertEqual([e["type"] for e in events], ["delta", "done"])

    async def test_error_event_marks_run_as_finished(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "delta", "text": "empiezo"}
            yield {"type": "error", "message": "se rompió"}

        run = live_run.LiveRun(events=_gen())
        await run.wait_finished()
        events = [e async for e in run.follow()]
        self.assertEqual(events[-1]["type"], "error")
        self.assertTrue(run.finished)

    async def test_stale_cursor_does_not_hang_on_finished_run(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "delta", "text": "x"}
            yield {"type": "done", "response": "x"}

        run = live_run.LiveRun(events=_gen())
        await run.wait_finished()
        self.assertEqual([e async for e in run.follow(after_seq=99)], [])

    async def test_push_between_reconnects(self) -> None:
        """Simulate server-side event push between reconnects."""
        gate = asyncio.Event()
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "status", "state": "tool", "tool_name": "bash", "detail": "echo 1"}
            yield {"type": "permission_request", "id": "perm-1"}
            await gate.wait()
            yield {"type": "delta", "text": "siguiendo"}
            yield {"type": "done", "response": "listo"}

        run = live_run.LiveRun(events=_gen())
        # Read the first event then disconnect (generator may have added more)
        follower = run.follow()
        first = await anext(follower)
        self.assertEqual(first["type"], "status")

        # While disconnected, push permission decision
        await run.push({"type": "permission_decision", "permission_id": "perm-1", "granted": True})

        # The decision should be in the event list before the run continues
        self.assertIn("perm-1", str(run._events))

        gate.set()
        await run.wait_finished()

        # Reconnect, should get all events including the pushed one
        resumed = [e async for e in run.follow(after_seq=1)]
        types = [e["type"] for e in resumed]
        self.assertIn("permission_decision", types)
        self.assertIn("permission_request", types)
        self.assertIn("delta", types)
        self.assertIn("done", types)


# ──  Queue simulation tests  ─────────────────────────────────────────────────

class QueueSimulationTests(unittest.IsolatedAsyncioTestCase):
    """Simulate the client-side queue: enqueue messages while a run is active,
    send them after the run finishes (via push), and verify ordering."""

    async def test_enqueued_messages_appear_after_run_finishes(self) -> None:
        gate = asyncio.Event()

        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "status", "tool_name": "bash", "step_state": "RUNNING"}
            yield {"type": "delta", "text": "respuesta"}
            await gate.wait()
            yield {"type": "done", "response": "respuesta"}

        run = live_run.LiveRun(events=_gen())
        # Read one event, then "enqueue" a follow-up while run is still going
        follower = run.follow()
        self.assertEqual((await anext(follower))["type"], "status")

        # Push the enqueued message's result BEFORE the run finishes
        await run.push({"type": "delta", "text": " respuesta al encargo en cola"})
        gate.set()

        # Reconnect and get all events
        resumed = [e async for e in run.follow(after_seq=1)]
        texts = [e.get("text", "") for e in resumed if e.get("type") == "delta"]
        self.assertEqual("".join(texts), "respuesta respuesta al encargo en cola")

    async def test_stop_then_follow_sends_enqueued(self) -> None:
        """Stop command while a run is active; enqueued message should go after stop."""
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            await asyncio.sleep(0.01)  # Simulate the engine taking time before its first text.
            yield {"type": "delta", "text": "trabajando"}
            yield {"type": "cancelled", "message": "Ejecución cancelada"}

        run = live_run.LiveRun(events=_gen())
        # Enqueue a new message while run is ongoing
        await run.push({"type": "delta", "text": "nuevo mensaje"})
        await run.wait_finished()

        events = [e async for e in run.follow()]
        types = [e["type"] for e in events]
        self.assertIn("cancelled", types)
        self.assertIn("delta", types)

    async def test_quota_error_stops_run_and_preserves_events(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "status", "tool_name": "bash"}
            yield {"type": "error", "message": "You've hit your usage limit"}
            # Generator stops here; no more events

        run = live_run.LiveRun(events=_gen())
        await run.wait_finished()
        events = [e async for e in run.follow()]
        self.assertEqual(events[-1]["type"], "error")
        self.assertTrue(run.finished)
        self.assertEqual(classify_error(events[-1]["message"]), "quota")


# ──  Quota fence tests  ──────────────────────────────────────────────────────

class QuotaFenceTests(unittest.TestCase):
    def test_quota_before_scenario_is_classified_as_quota(self) -> None:
        self.assertEqual(classify_error("You've hit your usage limit. Try again in 2 hours."), "quota")

    def test_quota_after_edit_preserves_side_effects(self) -> None:
        self.assertTrue(had_side_effects([
            {"type": "status", "state": "tool", "tool_name": "edit_file"},
        ]))
        self.assertFalse(had_side_effects([
            {"type": "status", "state": "tool", "tool_name": "view_file"},
        ]))

    def test_claude_real_quota_is_quota(self) -> None:
        msg = "You've hit your 5-hour limit · resets 11:50am (Europe/Madrid)"
        self.assertEqual(classify_error(msg), "quota")

    def test_effective_quota_zero_is_sin_cuota(self) -> None:
        snap = [{"group": "Codex", "window": "5h", "remaining_percent": 0}]
        self.assertEqual(effective_quota_percent(snap, "codex", ""), 0)

    def test_effective_quota_partial_works(self) -> None:
        snap = [
            {"group": "Codex", "window": "5h", "remaining_percent": 42},
            {"group": "Codex", "window": "Semanal", "remaining_percent": 90},
        ]
        self.assertEqual(effective_quota_percent(snap, "codex", ""), 42)

    def test_effective_quota_near_empty_weekly_wins(self) -> None:
        snap = [
            {"group": "Codex", "window": "5h", "remaining_percent": 95},
            {"group": "Codex", "window": "Semanal", "remaining_percent": 3},
        ]
        self.assertEqual(effective_quota_percent(snap, "codex", ""), 3)

    def test_auth_error_not_quota(self) -> None:
        self.assertEqual(classify_error("Not logged in. Please run codex login"), "auth")


# ──  LiveRun monkey patching: watchdog low-level behaviour  ─────────────────

class LiveRunWatchdogTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_without_listeners_is_not_cancelled_immediately(self) -> None:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "delta", "text": "a"}
            await asyncio.sleep(0.05)  # Simulate streaming before a client attaches.
            yield {"type": "done", "response": "a"}

        run = live_run.LiveRun(events=_gen())
        # Start without attaching followers.
        await asyncio.wait_for(run.wait_finished(), 2)
        self.assertTrue(run.finished)
        events = [e async for e in run.follow()]
        self.assertEqual(events[-1]["type"], "done")

    async def test_permission_abandoned_triggers_callback(self) -> None:
        cancelled: list[bool] = []
        release = asyncio.Event()

        async def _gen() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "permission_request", "id": "p1"}
            await release.wait()
            yield {"type": "cancelled", "message": "Permiso expirado"}

        async def on_abandoned() -> None:
            cancelled.append(True)
            release.set()

        from unittest import mock

        with mock.patch.object(live_run, "WATCHDOG_INTERVAL", 0.01), \
                mock.patch.object(live_run, "ABANDONED_PERMISSION_SECONDS", 0.02):
            run = live_run.LiveRun(events=_gen(), on_abandoned=on_abandoned)
            await asyncio.wait_for(run.wait_finished(), 2)

        self.assertEqual(cancelled, [True])


class OpenCodeActivityTests(unittest.TestCase):
    def events(self, status: str, step_id: str, runtime: dict, seen: dict, tool: str = "task", **args: object) -> list:
        part = {"tool": tool, "state": {"status": status, "input": args or {"description": "Buscar"}}}
        step = _tool_step(part)
        assert step is not None
        return _activity_events(part, step, step_id, runtime, seen)

    def test_a_subagent_that_arrives_finished_is_done(self) -> None:
        runtime: dict = {}
        [event] = self.events("completed", "a", runtime, {})
        self.assertTrue(event["done"])
        self.assertTrue(runtime["subagents"][0]["done"])

    def test_a_running_subagent_finishes_once_and_equal_roles_stay_apart(self) -> None:
        runtime: dict = {}
        seen: dict = {}
        self.assertFalse(self.events("running", "a", runtime, seen)[0]["done"])
        self.assertFalse(self.events("running", "b", runtime, seen)[0]["done"])
        self.assertEqual(self.events("running", "a", runtime, seen), [])
        self.assertTrue(self.events("completed", "a", runtime, seen)[0]["done"])
        self.assertEqual(self.events("completed", "a", runtime, seen), [])
        self.assertEqual([s["done"] for s in runtime["subagents"]], [True, False])

    def test_todowrite_becomes_a_checklist(self) -> None:
        runtime: dict = {}
        [event] = self.events("completed", "c", runtime, {}, tool="todowrite",
                              todos=[{"content": "Probar", "status": "completed"}, {"content": ""}])
        self.assertEqual(event["steps"], [{"title": "Probar", "status": "completed"}])


class OpenRouterQuotaScopeTests(unittest.TestCase):
    def test_the_openrouter_key_only_limits_openrouter_models(self) -> None:
        quotas = [{"group": "OpenRouter ($0.00 rest.)", "remaining_percent": 0}]
        self.assertEqual(remaining_quota_percent(quotas, "opencode", "openrouter/x/y"), 0)
        self.assertIsNone(remaining_quota_percent(quotas, "opencode", "anthropic/z"))



if __name__ == "__main__":
    unittest.main()
