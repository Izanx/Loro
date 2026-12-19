"""C-47: files the orchestrator's principal sends come out as downloads, live and when reopened."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from loro_api.engines import extract_send_files
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import run_tool
from loro_api.orchestrator import (
    ChildTurn,
    Executor,
    MergeOutcome,
    OrchestrationStore,
    OrchestratorProfile,
    ParallelTools,
    Participant,
    offer_sent_files,
    run_orchestration,
)


async def _save(fn: Any, *args: Any) -> Any:
    return fn(*args)


class PrincipalSendsFileTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "informe.txt"
        self.file.write_text("hola", encoding="utf-8")
        self.store = OrchestrationStore(self.root / "o.sqlite3")
        self.store.initialize()
        self.registry: dict[str, Path] = {}

    def principal(self, profile: OrchestratorProfile | None = None) -> tuple[OrchestratorProfile, dict[str, Any]]:
        profile = profile or OrchestratorProfile(principal=Participant("claude"),
                                                 executors=[Executor("codex", id="c1", default=True)])
        return profile, self.store.create("t", str(self.root), profile)

    def finished(self, turn: ChildTurn, raw: str) -> dict[str, Any]:
        """What the adapter and the server's runner leave in the done: clean text, registered files."""
        clean, atts = extract_send_files(raw, self.registry)
        for att in [*atts, *turn.mcp_attachments]:
            turn.attachment_paths[att["id"]] = str(self.registry[att["id"]])
        return {"type": "done", "conversation_id": "p1", "response": clean, "attachments": atts}

    def orchestrate(self, profile: OrchestratorProfile, orch: dict[str, Any], run_child: Any, **extra: Any) -> list[dict[str, Any]]:
        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="Pásame el informe", store=self.store,
                run_child=run_child, files_changed=lambda _e: [], save=_save, **extra)]
        return asyncio.run(go())

    def assert_offered(self, events: list[dict[str, Any]], oid: str) -> None:
        done = events[-1]
        self.assertEqual(done["type"], "done", events)
        self.assertNotIn("[[SEND_FILE", done["response"])
        self.assertEqual([a["name"] for a in done["attachments"]], ["informe.txt"])
        self.assertNotIn("path", done["attachments"][0])  # the path never goes to the clients live
        att_id = done["attachments"][0]["id"]
        self.assertEqual(self.registry[att_id], self.file.resolve())
        principal = [m for m in self.store.messages(oid) if m["role"] == "principal"][-1]
        self.assertNotIn("[[SEND_FILE", principal["text"])
        self.assertEqual([a["id"] for a in principal["meta"]["attachments"]], [att_id])
        # Reopened after a restart: the download registry is empty and the saved file is offered again.
        fresh: dict[str, Path] = {}
        reopened = offer_sent_files(self.store.messages(oid), fresh)
        saved = next(m for m in reopened if m["role"] == "principal" and m["meta"].get("attachments"))
        self.assertEqual(saved["meta"]["attachments"][0]["id"], att_id)
        self.assertNotIn("path", saved["meta"]["attachments"][0])
        self.assertEqual(fresh[att_id], self.file.resolve())

    def test_send_file_line_becomes_a_download(self) -> None:
        profile, orch = self.principal()
        raw = f"Aquí lo tienes.\n[[SEND_FILE:{self.file}]]"

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            yield {"type": "delta", "text": raw}
            yield self.finished(turn, raw)

        events = self.orchestrate(profile, orch, run_child)
        self.assertEqual(events[-1]["response"], "Aquí lo tienes.")
        self.assert_offered(events, orch["id"])
        self.assertEqual(len(self.registry), 1)  # registered once, by the adapter

    def test_loro_send_file_tool_becomes_a_download(self) -> None:
        profile, orch = self.principal()
        knowledge_store = KnowledgeStore(self.root / "k.sqlite3")
        knowledge_store.initialize()
        knowledge = KnowledgeService(knowledge_store, self.root / "skills")

        async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
            return []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            # The server's runner binds the turn's list to the grant, as with the questions (C-44).
            grant = McpGrant(token="t", engine="claude", workdir=str(self.root), turn_id=turn.turn_id,
                             grant_path=self.root / "g.json", claude_config_path=self.root / "c.json",
                             opencode_config_path=self.root / "o.json", role="principal")
            grant.attachments = turn.mcp_attachments
            await run_tool(grant, "loro_send_file", {"path": str(self.file)}, knowledge, no_messages, (),
                           download_registry=self.registry)
            yield {"type": "delta", "text": "Te lo he adjuntado."}
            yield self.finished(turn, "Te lo he adjuntado.")

        events = self.orchestrate(profile, orch, run_child)
        self.assertEqual(events[-1]["response"], "Te lo he adjuntado.")
        self.assert_offered(events, orch["id"])

    def test_background_hand_over_keeps_the_file(self) -> None:
        profile, orch = self.principal(OrchestratorProfile.from_dict({
            "principal": {"engine": "claude"}, "max_rounds": 3, "background": True,
            "executors": [{"id": "c1", "engine": "codex", "default": True}],
        }))

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            if turn.role == "executor":
                yield {"type": "done", "conversation_id": "e1", "response": "hecho"}
                return
            raw = (f"Te dejo el plan y lo encargo.\n[[SEND_FILE:{self.file}]]\n"
                   f"[[LORO:delegate turn={turn.turn_id}]]\nHaz la tarea\n[[/LORO]]")
            yield {"type": "delta", "text": raw}
            yield self.finished(turn, raw)

        async def create(name: str) -> Any:
            (self.root / name).mkdir()
            return SimpleNamespace(workdir=self.root / name)

        async def finish(_tree: Any, _id: str, apply: bool = True, **_kw: Any) -> MergeOutcome:
            return MergeOutcome(apply, "", [])

        async def remove(_tree: Any) -> None:
            pass

        handed: list[Any] = []
        events = self.orchestrate(profile, orch, run_child, available=lambda: {"claude", "codex"},
                          parallel=ParallelTools(create, finish, remove),
                          hand_off=lambda batch, _what: handed.append(batch))
        self.assertEqual(events[-1].get("background"), 1, events)
        self.assert_offered(events, orch["id"])

        async def drain() -> None:
            async for _ev in handed[0]:
                pass
        asyncio.run(drain())

    def test_marker_inside_code_stays_and_no_file_means_no_attachments(self) -> None:
        profile, orch = self.principal()
        raw = f"Así se pide:\n```\n[[SEND_FILE:{self.file}]]\n```"

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            yield {"type": "delta", "text": raw}
            yield self.finished(turn, raw)

        events = self.orchestrate(profile, orch, run_child)
        self.assertIn("[[SEND_FILE:", events[-1]["response"])
        self.assertNotIn("attachments", events[-1])
        principal = [m for m in self.store.messages(orch["id"]) if m["role"] == "principal"][-1]
        self.assertNotIn("attachments", principal["meta"])


if __name__ == "__main__":
    unittest.main()
