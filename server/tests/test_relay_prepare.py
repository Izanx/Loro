"""A reviewed relay is stored once and never sent by preparation."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from loro_api.config import ConfigManager
from loro_api.schemas import ChatRequest, RelayPrepareRequest, SessionUpdateRequest
from loro_api.server import create_app
from loro_api.task_store import TaskStore


class FakeAdapter:
    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.calls: list[dict[str, object]] = []
        self.fail = False
        self.missing_done_id = False
        self.started: asyncio.Event | None = None
        self.release: asyncio.Event | None = None

    def is_available(self, _config: object) -> bool:
        return True

    async def read_messages(self, *_args: object) -> list[dict[str, str]]:
        return [{"role": "user", "text": "Continuar la tarea"}]

    async def stream_prompt(self, **kwargs: object):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        self.prompts.append(str(kwargs["prompt"]))
        yield {"type": "init", "conversation_id": "new-thread"}
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            await self.release.wait()
        if self.fail:
            yield {"type": "error", "message": "Fallo simulado"}
        else:
            done = {"type": "done", "response": "Hecho"}
            if not self.missing_done_id:
                done["conversation_id"] = "new-thread"
            yield done


class FakeRegistry:
    def __init__(self) -> None:
        self.adapter = FakeAdapter()
        self.codex = self.adapter
        self.claude = self.adapter

    def get_adapter(self, _engine: str) -> FakeAdapter:
        return self.adapter


class RelayPrepareTests(unittest.TestCase):
    def test_prepare_is_idempotent_and_does_not_execute(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            with patch("loro_api.server.create_registry", return_value=FakeRegistry()):
                app = create_app(cfg)
            prepare = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/tasks/relays"
            )
            request = RelayPrepareRequest(
                request_id="request_1", source_engine="codex",
                source_conversation_id="thread-1", target_engine="claude",
                title="Tarea", goal="Completar trabajo", approved_packet="Paquete aprobado",
                target_workdir=temp,
            )
            first = asyncio.run(prepare(request))
            second = asyncio.run(prepare(request))
            self.assertEqual(first, second)
            self.assertEqual(first["state"], "pending")
            store = TaskStore(cfg.data_dir / "turn-activity.sqlite3")
            self.assertEqual(store.get_relay("request_1")["approved_packet"], "Paquete aprobado")
            self.assertEqual(store.task_for_conversation("codex", "thread-1")["id"], first["task_id"])
            status = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/tasks/relays/{request_id}"
            )
            self.assertEqual(asyncio.run(status("request_1")), first)
            self.assertNotIn("approved_packet", asyncio.run(status("request_1")))

            changed = request.model_copy(update={"approved_packet": "Otro paquete"})
            with self.assertRaises(HTTPException) as error:
                asyncio.run(prepare(changed))
            self.assertEqual(error.exception.status_code, 409)
            changed_goal = request.model_copy(update={"goal": "Otro objetivo"})
            with self.assertRaises(HTTPException) as error:
                asyncio.run(prepare(changed_goal))
            self.assertEqual(error.exception.status_code, 409)

    def test_secret_requires_new_review_before_persisting(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            with patch("loro_api.server.create_registry", return_value=FakeRegistry()):
                app = create_app(cfg)
            prepare = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/tasks/relays"
            )
            request = RelayPrepareRequest(
                request_id="request_2", source_engine="codex",
                source_conversation_id="thread-1", target_engine="claude",
                title="Tarea", goal="Completar trabajo",
                approved_packet="Token: ghp_" + "a" * 36,
                target_workdir=temp,
            )
            with self.assertRaises(HTTPException) as error:
                asyncio.run(prepare(request))
            self.assertEqual(error.exception.status_code, 409)
            self.assertIsNone(TaskStore(cfg.data_dir / "turn-activity.sqlite3").get_relay("request_2"))

    def test_stream_uses_stored_packet_once_and_links_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            registry = FakeRegistry()
            with patch("loro_api.server.create_registry", return_value=registry):
                app = create_app(cfg)
            prepare = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/tasks/relays"
            )
            start = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/tasks/relays/{request_id}/stream"
            )
            request = RelayPrepareRequest(
                request_id="request_3", source_engine="codex",
                source_conversation_id="thread-1", target_engine="claude",
                title="Tarea", goal="Completar trabajo", approved_packet="Paquete aprobado",
                target_workdir=temp,
            )

            async def run() -> list[str]:
                await prepare(request)
                response = await start("request_3")
                return [chunk async for chunk in response.body_iterator]

            chunks = asyncio.run(run())
            self.assertEqual(registry.adapter.prompts, ["Paquete aprobado"])
            self.assertEqual(registry.adapter.calls[0]["conversation_id"], "")
            self.assertEqual(registry.adapter.calls[0]["workdir"], str(Path(temp).resolve()))
            self.assertTrue(any('"type": "done"' in chunk for chunk in chunks))
            store = TaskStore(cfg.data_dir / "turn-activity.sqlite3")
            self.assertEqual(store.get_relay("request_3")["state"], "completed")
            self.assertEqual(store.task_for_conversation("claude", "new-thread")["id"],
                             store.get_relay("request_3")["task_id"])
            detail = next(route.endpoint for route in app.routes
                          if getattr(route, "path", None) == "/tasks/{task_id}")
            task_view = asyncio.run(detail(store.get_relay("request_3")["task_id"]))
            self.assertEqual(
                [(row["engine"], row["role"]) for row in task_view["conversations"]],
                [("codex", "origin"), ("claude", "relay")],
            )
            with self.assertRaises(HTTPException) as error:
                asyncio.run(start("request_3"))
            self.assertEqual(error.exception.status_code, 409)

    def test_failed_stream_is_not_replayed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            registry = FakeRegistry()
            registry.adapter.fail = True
            with patch("loro_api.server.create_registry", return_value=registry):
                app = create_app(cfg)
            prepare = next(route.endpoint for route in app.routes
                           if getattr(route, "path", None) == "/tasks/relays")
            start = next(route.endpoint for route in app.routes
                         if getattr(route, "path", None) == "/tasks/relays/{request_id}/stream")
            request = RelayPrepareRequest(
                request_id="request_4", source_engine="codex",
                source_conversation_id="thread-1", target_engine="claude",
                title="Tarea", goal="Completar trabajo", approved_packet="Paquete aprobado",
                target_workdir=temp,
            )

            async def run() -> None:
                await prepare(request)
                response = await start("request_4")
                _ = [chunk async for chunk in response.body_iterator]

            asyncio.run(run())
            failed = TaskStore(cfg.data_dir / "turn-activity.sqlite3").get_relay("request_4")
            self.assertEqual(failed["state"], "failed")
            self.assertEqual(failed["target_conversation_id"], "new-thread")
            with self.assertRaises(HTTPException):
                asyncio.run(start("request_4"))

    def test_a_second_run_in_the_same_project_is_rejected_during_relay(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            registry = FakeRegistry()
            with patch("loro_api.server.create_registry", return_value=registry):
                app = create_app(cfg)
            prepare = next(route.endpoint for route in app.routes
                           if getattr(route, "path", None) == "/tasks/relays")
            start = next(route.endpoint for route in app.routes
                         if getattr(route, "path", None) == "/tasks/relays/{request_id}/stream")
            session = next(route.endpoint for route in app.routes
                           if getattr(route, "path", None) == "/session")
            chat = next(route.endpoint for route in app.routes
                        if getattr(route, "path", None) == "/chat/stream")

            async def run() -> list[str]:
                registry.adapter.started = asyncio.Event()
                registry.adapter.release = asyncio.Event()
                for request_id in ("request_a", "request_b"):
                    await prepare(RelayPrepareRequest(
                        request_id=request_id, source_engine="codex",
                        source_conversation_id="thread-1", target_engine="claude",
                        title="Tarea", goal="Completar trabajo",
                        approved_packet="Paquete aprobado", target_workdir=temp,
                    ))
                first = await start("request_a")
                first_task = asyncio.create_task(
                    _read_stream(first.body_iterator)
                )
                await asyncio.wait_for(registry.adapter.started.wait(), timeout=2)
                with self.assertRaises(HTTPException) as error:
                    await start("request_b")
                self.assertEqual(error.exception.status_code, 409)
                regular = await chat(ChatRequest(prompt="No debe ejecutarse", workdir=temp))
                regular_chunks = await _read_stream(regular.body_iterator)
                self.assertTrue(any("en curso" in chunk for chunk in regular_chunks))
                await session(SessionUpdateRequest(model="otro"))  # the session is free to change
                registry.adapter.release.set()
                await asyncio.wait_for(first_task, timeout=2)
                return regular_chunks

            async def _read_stream(body: object) -> list[str]:
                return [chunk async for chunk in body]  # type: ignore[attr-defined]

            chunks = asyncio.run(run())
            self.assertTrue(any("en curso" in chunk for chunk in chunks))
            self.assertEqual(registry.adapter.prompts, ["Paquete aprobado"])
            store = TaskStore(cfg.data_dir / "turn-activity.sqlite3")
            self.assertEqual(store.get_relay("request_b")["state"], "pending")

    def test_done_without_conversation_id_is_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            registry = FakeRegistry()
            registry.adapter.missing_done_id = True
            with patch("loro_api.server.create_registry", return_value=registry):
                app = create_app(cfg)
            prepare = next(route.endpoint for route in app.routes
                           if getattr(route, "path", None) == "/tasks/relays")
            start = next(route.endpoint for route in app.routes
                         if getattr(route, "path", None) == "/tasks/relays/{request_id}/stream")

            async def run() -> list[str]:
                await prepare(RelayPrepareRequest(
                    request_id="request_c", source_engine="codex",
                    source_conversation_id="thread-1", target_engine="claude",
                    title="Tarea", goal="Completar trabajo",
                    approved_packet="Paquete aprobado", target_workdir=temp,
                ))
                response = await start("request_c")
                return [chunk async for chunk in response.body_iterator]

            chunks = asyncio.run(run())
            self.assertTrue(any("no devolvió" in chunk for chunk in chunks))
            self.assertFalse(any('"type": "done"' in chunk for chunk in chunks))
            store = TaskStore(cfg.data_dir / "turn-activity.sqlite3")
            self.assertEqual(store.get_relay("request_c")["state"], "failed")

    def test_server_restart_marks_unknown_run_interrupted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp) / "data")
            cfg.config.projects_dirs = [temp]  # the target is an opened project, not the data folder
            registry = FakeRegistry()
            with patch("loro_api.server.create_registry", return_value=registry):
                app = create_app(cfg)
            prepare = next(route.endpoint for route in app.routes
                           if getattr(route, "path", None) == "/tasks/relays")
            asyncio.run(prepare(RelayPrepareRequest(
                request_id="request_d", source_engine="codex",
                source_conversation_id="thread-1", target_engine="claude",
                title="Tarea", goal="Completar trabajo",
                approved_packet="Paquete aprobado", target_workdir=temp,
            )))
            store = TaskStore(cfg.data_dir / "turn-activity.sqlite3")
            self.assertTrue(store.claim_relay("request_d"))
            with patch("loro_api.server.create_registry", return_value=registry):
                create_app(cfg)
            self.assertEqual(store.get_relay("request_d")["state"], "interrupted")
            self.assertFalse(store.claim_relay("request_d"))


if __name__ == "__main__":
    unittest.main()
