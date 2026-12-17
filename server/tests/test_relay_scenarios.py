"""Relay flow end to end with the scripted fake engine: failures are tagged, never replayed."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fakes import ScriptedAdapter, ScriptedRegistry

from loro_api.config import ConfigManager
from loro_api.schemas import ChatRequest, MemoryCreateRequest, RelayPrepareRequest
from loro_api.server import create_app
from loro_api.task_store import TaskStore


def _route(app: Any, path: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path)


def _events(chunks: list[Any]) -> list[dict[str, Any]]:
    text = "".join(c.decode() if isinstance(c, bytes) else c for c in chunks)
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


class RelayScenarioTests(unittest.TestCase):
    def run_relay(self, scenario: str, request_id: str) -> tuple[list[dict[str, Any]], dict[str, Any], Path]:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        cfg.config.projects_dirs = [str(temp)]
        adapter = ScriptedAdapter(scenario)
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        prepare, start = _route(app, "/tasks/relays"), _route(app, "/tasks/relays/{request_id}/stream")
        workdir = temp / "project"
        workdir.mkdir()
        request = RelayPrepareRequest(
            request_id=request_id, source_engine="codex", source_conversation_id="thread-1",
            target_engine="claude", title="Tarea", goal="Objetivo", approved_packet="Paquete",
            target_workdir=str(workdir),
        )

        async def run() -> list[dict[str, Any]]:
            await prepare(request)
            response = await start(request_id)
            return _events([chunk async for chunk in response.body_iterator])

        events = asyncio.run(run())
        relay = TaskStore(cfg.data_dir / "turn-activity.sqlite3").get_relay(request_id)
        return events, relay, workdir

    def test_quota_before_any_work_is_tagged_without_effects(self) -> None:
        events, relay, _ = self.run_relay("quota_before", "req_quota_before")
        error = next(e for e in events if e["type"] == "error")
        self.assertEqual(error["error_kind"], "quota")
        self.assertFalse(error["had_effects"])
        self.assertEqual(relay["state"], "failed")

    def test_real_claude_limit_wording_reaches_relay_clients(self) -> None:
        events, relay, _ = self.run_relay("claude_real_quota", "req_claude_limit")
        error = next(e for e in events if e["type"] == "error")
        self.assertEqual(error["error_kind"], "quota")
        self.assertFalse(error["had_effects"])
        self.assertEqual(relay["state"], "failed")

    def test_quota_after_edit_reports_effects(self) -> None:
        events, relay, workdir = self.run_relay("quota_after_edit", "req_quota_after")
        error = next(e for e in events if e["type"] == "error")
        self.assertEqual(error["error_kind"], "quota")
        self.assertTrue(error["had_effects"])
        self.assertTrue((workdir / "fake-edit.txt").exists())
        self.assertEqual(relay["state"], "failed")

    def test_failure_mid_turn_is_other_and_not_replayed(self) -> None:
        events, relay, _ = self.run_relay("fail_mid", "req_fail_mid")
        error = next(e for e in events if e["type"] == "error")
        self.assertEqual(error["error_kind"], "other")
        self.assertEqual(relay["state"], "failed")

    def test_successful_edit_completes(self) -> None:
        events, relay, workdir = self.run_relay("edit", "req_edit")
        self.assertTrue(any(e["type"] == "done" for e in events))
        self.assertEqual(relay["state"], "completed")
        self.assertEqual(relay["target_conversation_id"], "fake-thread")
        self.assertTrue((workdir / "fake-edit.txt").exists())

    def test_reattach_replays_and_follows_a_hanging_relay(self) -> None:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        cfg.config.projects_dirs = [str(temp)]
        adapter = ScriptedAdapter("hang")
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        prepare, start = _route(app, "/tasks/relays"), _route(app, "/tasks/relays/{request_id}/stream")
        follow = _route(app, "/tasks/relays/{request_id}/events")
        request = RelayPrepareRequest(
            request_id="req_hang", source_engine="codex", source_conversation_id="thread-1",
            target_engine="claude", title="Tarea", goal="Objetivo", approved_packet="Paquete",
            target_workdir=str(temp),
        )

        async def run() -> list[dict[str, Any]]:
            await prepare(request)
            first = await start("req_hang")
            first_chunk = await first.body_iterator.__anext__()  # the client sees "init", then drops
            self.assertIn('"init"', first_chunk if isinstance(first_chunk, str) else first_chunk.decode())
            again = await follow("req_hang")
            adapter.release.set()
            return _events([chunk async for chunk in again.body_iterator])

        events = asyncio.run(run())
        self.assertEqual([e["type"] for e in events][0], "init")
        self.assertEqual(events[-1]["type"], "done")

    def test_chat_with_confirmed_edit_suggests_a_task(self) -> None:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        cfg.config.projects_dirs = [str(temp)]
        adapter = ScriptedAdapter("edit")
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        chat = _route(app, "/chat/stream")

        async def run() -> list[dict[str, Any]]:
            response = await chat(ChatRequest(prompt="Cambia el archivo", workdir=str(temp)))
            return _events([chunk async for chunk in response.body_iterator])

        done = next(e for e in asyncio.run(run()) if e["type"] == "done")
        self.assertEqual(done.get("task_suggestion"), "edits")


    def test_chat_delivers_knowledge_and_takes_proposals(self) -> None:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        cfg.config.projects_dirs = [str(temp)]
        adapter = ScriptedAdapter("memory")
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        chat, create = _route(app, "/chat/stream"), _route(app, "/knowledge/memories")
        overview = _route(app, "/knowledge")

        async def turn(conversation_id: str | None) -> list[dict[str, Any]]:
            response = await chat(ChatRequest(prompt="Mira los logs", workdir=str(temp), conversation_id=conversation_id))
            return _events([chunk async for chunk in response.body_iterator])

        async def run() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
            await create(MemoryCreateRequest(text="El usuario prefiere respuestas cortas", category="preferencia"))
            first = await turn("")
            second = await turn("fake-thread")
            return first, second, await overview(None)

        first, second, state = asyncio.run(run())
        done = next(e for e in first if e["type"] == "done")
        self.assertEqual(done["response"], "Hecho.")
        self.assertEqual(len(done["memory_proposals"]), 1)
        self.assertEqual(done["memory_proposals"][0]["status"], "pending")
        self.assertIn("respuestas cortas", adapter.calls[0]["ctx"].system_wrapper)
        # Unchanged context: the follow-up turn only gets the short reminder with its own turn id.
        self.assertNotIn("respuestas cortas", adapter.calls[1]["ctx"].system_wrapper)
        # The same proposal again while the first one waits: not stored twice (ORCA-REM-11).
        self.assertFalse(next(e for e in second if e["type"] == "done").get("memory_proposals"))
        self.assertEqual(len(state["proposals"]), 1)
        self.assertEqual(len(state["memories"]), 1)


if __name__ == "__main__":
    unittest.main()
