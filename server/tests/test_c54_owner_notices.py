"""C-54: a proposed orchestrator profile tells the owner like a memory proposal does (chat, Activity, badges)."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import run_tool
from loro_api.orchestrator import (
    ChildTurn,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    run_orchestration,
)
from loro_api.owner_notices import ORCHESTRATOR_PROFILE, merge_notices, owner_notice
from loro_api.server import create_app

PROFILE = {
    "principal": {"engine": "claude", "mode": "plan"},
    "executors": [{"id": "codex-1", "engine": "codex", "cost": "low", "default": True}],
}


async def _save(fn: Any, *args: Any, **kwargs: Any) -> Any:
    return fn(*args, **kwargs)


class OwnerNoticeTests(unittest.TestCase):
    def test_a_notice_is_kind_title_and_id(self) -> None:
        notice = owner_notice(ORCHESTRATOR_PROFILE, "  Sonnet +\n 3 Haiku ", "abc")
        self.assertEqual(notice, {"kind": "orchestrator_profile", "title": "Sonnet + 3 Haiku", "id": "abc"})
        self.assertEqual(len(owner_notice("capability", "x" * 500)["title"]), 120)

    def test_merging_keeps_each_notice_once_and_in_order(self) -> None:
        a = owner_notice(ORCHESTRATOR_PROFILE, "A", "1")
        b = owner_notice(ORCHESTRATOR_PROFILE, "B", "2")
        self.assertEqual(merge_notices([a], None, [b, dict(a), "junk"]), [a, b])  # type: ignore[list-item]


class ProposalNoticeTests(unittest.TestCase):
    def test_proposing_a_profile_leaves_a_notice_in_the_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kstore = KnowledgeStore(root / "knowledge.sqlite3")
            kstore.initialize()
            ostore = OrchestrationStore(root / "orch.sqlite3")
            ostore.initialize()

            async def no_history(_e: str, _c: str) -> list[dict[str, Any]]:
                return []

            grant = McpGrant(
                token="t", engine="codex", workdir=tmp, conversation_id="c", previous=None, turn_id="turn",
                grant_path=root / "g.json", claude_config_path=root / "c.json", opencode_config_path=root / "o.json",
            )
            asyncio.run(run_tool(grant, "loro_propose_orchestrator_profile",
                                 {"name": "Barato", "summary": "s", "profile": PROFILE},
                                 KnowledgeService(kstore, root / "skills"), no_history, (), orchestrations=ostore))
            [proposal] = ostore.list_profile_proposals("pending")
            self.assertEqual(grant.notices, [{"kind": ORCHESTRATOR_PROFILE, "title": "Barato", "id": proposal["id"]}])

    def test_the_orchestrator_final_done_carries_the_notices_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            profile = OrchestratorProfile(principal=Participant("claude"))
            orch = store.create("t", tmp, profile)
            notice = owner_notice(ORCHESTRATOR_PROFILE, "Barato", "p1")

            async def run_child(turn: ChildTurn) -> Any:
                yield {"type": "delta", "text": "Hecho."}
                yield {"type": "done", "conversation_id": "p1", "response": "Hecho.", "owner_notices": [notice, notice]}

            async def go() -> list[dict[str, Any]]:
                return [ev async for ev in run_orchestration(
                    orchestration=orch, profile=profile, prompt="hola", store=store,
                    run_child=run_child, files_changed=lambda _e: [], save=_save)]

            done = asyncio.run(go())[-1]
            self.assertEqual(done["type"], "done")
            self.assertEqual(done["owner_notices"], [notice])


class InboxRowTests(unittest.TestCase):
    def test_a_pending_profile_has_its_own_row_and_counts(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        app = create_app(cfg_mgr=cfg)
        store = OrchestrationStore(cfg.data_dir / "orchestrations.sqlite3")
        store.initialize()
        store.create_profile_proposal("Barato", OrchestratorProfile.from_dict(PROFILE), source="agent:codex")
        token = cfg.config.api_token
        _, status, _ = request(app, "GET", "/status", token=token)
        self.assertEqual(status["pending_proposals"]["orchestrator"], 1)
        self.assertEqual(status["pending_proposals"]["total"], 1)
        _, inbox, _ = request(app, "GET", "/inbox", token=token, headers={"X-Loro-Lang": "es"})
        rows = [item for item in inbox["items"] if item["kind"] == "proposals"]
        self.assertEqual([(r["target"], r["title"]) for r in rows],
                         [("orchestrator", "1 propuestas del orquestador por revisar")])


if __name__ == "__main__":
    unittest.main()
