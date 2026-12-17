"""Tests for named orchestrator profiles, decision modes, MCP proposals, agy DB usage, and cancellation/tokens."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.adapters.agy import read_agy_conversation_usage
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.orchestrator import (
    Delegation,
    Executor,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    ProfileStore,
    choose_executor,
    load_profile,
    run_orchestration,
)
from loro_api.orchestrator.markers import _strip_orphan_delegate_markup


def _pb_varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _pb_msg(field_no: int, payload: bytes) -> bytes:
    return _pb_varint((field_no << 3) | 2) + _pb_varint(len(payload)) + payload


def _pb_int(field_no: int, value: int) -> bytes:
    return _pb_varint((field_no << 3) | 0) + _pb_varint(value)


def _gen_metadata_blob(inp: int, out: int, cache: int) -> bytes:
    usage = _pb_int(2, inp) + _pb_int(3, out) + _pb_int(5, cache)
    return _pb_msg(1, _pb_msg(4, usage))


class ProfileStoreTests(unittest.TestCase):
    def test_legacy_migration_versions_and_external_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "orchestrator.json"
            legacy = OrchestratorProfile(
                principal=Participant("claude", "sonnet@medium", mode="plan"),
                executors=[Executor("codex", "gpt-6.2-sol", id="codex-1", default=True)],
            )
            path.write_text(json.dumps(legacy.as_dict()), encoding="utf-8")

            store = ProfileStore(path)
            st = store.load_state()
            self.assertEqual(st["active_id"], "default")
            self.assertEqual(len(st["profiles"]), 1)
            self.assertEqual(load_profile(path).principal.engine, "claude")

            # Create, rename, activate, delete
            created = store.create_profile("Rápido", legacy, activate=True)
            self.assertEqual(store.load_state()["active_id"], created["id"])
            store.update_profile(created["id"], name="Rápido v2")
            self.assertEqual(store.active_profile().name, "Rápido v2")
            self.assertGreaterEqual(len(store.load_state()["versions"]), 1)

            # Loro's own saves must never look like an outside edit
            self.assertIsNone(store.load_state()["external_change"])

            # Simulate external edit
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw["profiles"][0]["name"] = "Editado fuera"
            path.write_text(json.dumps(raw), encoding="utf-8")
            ext_state = store.load_state()
            self.assertIsNotNone(ext_state["external_change"])
            diff = ext_state["external_change"]["diff"]
            added = [ln for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
            removed = [ln for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
            # Only the outside edit shows up, even though the file was rewritten in a compact format
            self.assertEqual(len(added), 1, diff)
            self.assertIn("Editado fuera", added[0])
            self.assertIn("Predeterminado", removed[0])
            self.assertNotIn("Rápido v2", added[0])
            self.assertTrue(ext_state["external_change"]["previous_timestamp"])

            # Restore previous version (taken before rename to "Rápido v2")
            vid = ext_state["versions"][0]["id"]
            restored = store.restore_version(vid)
            self.assertIsNone(restored["external_change"])
            self.assertEqual(store.active_profile().name, "Rápido")

            # Delete non-active and cannot delete last
            store.activate_profile("default")
            store.delete_profile(created["id"])
            with self.assertRaises(ValueError):
                store.delete_profile("default")


class DecisionModeTests(unittest.TestCase):
    def test_quality_vs_economy_selection(self) -> None:
        expensive_best = Executor(
            "claude", "sonnet", id="claude-1", cost="high",
            aptitudes={"codigo-complejo": 5}, default=False,
        )
        cheap_good = Executor(
            "agy", "gemini-4-hydrogen", id="gemini-1", cost="low",
            aptitudes={"codigo-complejo": 4}, default=False,
        )
        req = Delegation(instruction="Refactorea", area="codigo-complejo", difficulty="baja", writes=False)

        async def pick(mode: str) -> str:
            prof = OrchestratorProfile(
                principal=Participant("claude"), executors=[expensive_best, cheap_good], decision_mode=mode,
            )
            chosen, _, _ = await choose_executor(prof, req, "/tmp", None, {"claude", "agy"}, set())
            return chosen.id if chosen else ""

        self.assertEqual(asyncio.run(pick("quality")), "claude-1")
        self.assertEqual(asyncio.run(pick("economy")), "gemini-1")
        self.assertEqual(asyncio.run(pick("balanced")), "gemini-1")  # difficulty "baja": the cost counts

        async def pick_hard() -> str:
            hard = Delegation(instruction="Refactor difícil", area="codigo-complejo", difficulty="alta", writes=False)
            prof = OrchestratorProfile(principal=Participant("claude"), executors=[expensive_best, cheap_good])
            chosen, _, _ = await choose_executor(prof, hard, "/tmp", None, {"claude", "agy"}, set())
            return chosen.id if chosen else ""

        self.assertEqual(asyncio.run(pick_hard()), "claude-1")  # a hard task justifies the expensive one


class McpProfileProposalTests(unittest.TestCase):
    def test_mcp_propose_strips_yes_and_blocks_orchestration_principal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kstore = KnowledgeStore(root / "knowledge.sqlite3")
            kstore.initialize()
            ksvc = KnowledgeService(kstore, root / "skills")
            ostore = OrchestrationStore(root / "orch.sqlite3")
            ostore.initialize()

            async def dummy_read(_e: str, _c: str) -> list[dict[str, Any]]:
                return []

            payload = {
                "name": "Propuesto",
                "summary": "Equipo económico",
                "profile": {
                    "principal": {"engine": "claude", "mode": "plan"},
                    "decision_mode": "economy",
                    "executors": [{
                        "id": "codex-1", "engine": "codex", "cost": "low", "default": True,
                        "capabilities": {"run_commands": {"status": "yes"}},
                    }],
                },
            }

            principal_grant = McpGrant(
                token="t1", engine="claude", workdir=tmp, conversation_id="c1",
                previous=None, turn_id="turn1", grant_path=root / "g1.json",
                claude_config_path=root / "c1.json", opencode_config_path=root / "o1.json",
                role="principal",
            )
            # The principal of an orchestration may propose (only a proposal); an executor may not.
            asyncio.run(run_tool(
                principal_grant, "loro_propose_orchestrator_profile", payload,
                ksvc, dummy_read, (), orchestrations=ostore,
            ))
            executor_grant = McpGrant(
                token="t3", engine="claude", workdir=tmp, conversation_id="c3",
                previous=None, turn_id="turn3", grant_path=root / "g3.json",
                claude_config_path=root / "c3.json", opencode_config_path=root / "o3.json",
                role="executor",
            )
            with self.assertRaises(ToolError):
                asyncio.run(run_tool(
                    executor_grant, "loro_propose_orchestrator_profile", payload,
                    ksvc, dummy_read, (), orchestrations=ostore,
                ))

            chat_grant = McpGrant(
                token="t2", engine="codex", workdir=tmp, conversation_id="c2",
                previous=None, turn_id="turn2", grant_path=root / "g2.json",
                claude_config_path=root / "c2.json", opencode_config_path=root / "o2.json",
                role="",
            )
            msg = asyncio.run(run_tool(
                chat_grant, "loro_propose_orchestrator_profile", payload,
                ksvc, dummy_read, (), orchestrations=ostore,
            ))
            self.assertIn("Propuesta", msg)
            proposals = ostore.list_profile_proposals("pending")
            self.assertEqual(len(proposals), 2)  # the principal's and the normal chat's
            cap = proposals[0]["profile"]["executors"][0]["capabilities"]["run_commands"]
            self.assertEqual(cap["status"], "unknown")


class AgyUsageDbTests(unittest.TestCase):
    def test_reads_parent_and_child_subagent_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            agy_dir = Path(tmp)
            (agy_dir / "conversations").mkdir()
            sum_db = agy_dir / "conversation_summaries.db"
            conn = sqlite3.connect(sum_db)
            conn.execute("CREATE TABLE conversation_summaries (conversation_id TEXT, parent_conversation_id TEXT)")
            conn.execute("CREATE TABLE conversation_parents (conversation_id TEXT, parent_id TEXT)")
            conn.execute("INSERT INTO conversation_summaries VALUES ('child-1', 'root-1')")
            conn.execute("INSERT INTO conversation_parents VALUES ('grand-1', 'child-1')")
            conn.commit()
            conn.close()

            for cid, vals in (
                ("root-1", (100, 20, 1000)),
                ("child-1", (250, 40, 2000)),
                ("grand-1", (50, 10, 500)),
            ):
                cdb = agy_dir / "conversations" / f"{cid}.db"
                c = sqlite3.connect(cdb)
                c.execute("CREATE TABLE gen_metadata (idx INTEGER, data BLOB, size INTEGER)")
                c.execute("INSERT INTO gen_metadata VALUES (0, ?, 0)", (_gen_metadata_blob(*vals),))
                c.commit()
                c.close()

            usage = read_agy_conversation_usage("root-1", agy_dir=agy_dir, include_children=True)
            self.assertEqual(usage["input_tokens"], 400)
            self.assertEqual(usage["output_tokens"], 70)
            self.assertEqual(usage["cache_read_input_tokens"], 3500)
            self.assertEqual(usage["total_tokens"], 470)
            self.assertEqual(usage["subagents"], 2)


class CancellationAndTokenSumTests(unittest.TestCase):
    def test_cancel_between_rounds_and_token_accumulation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = OrchestrationStore(root / "orch.sqlite3")
            store.initialize()
            profile = OrchestratorProfile(
                principal=Participant("claude", mode="plan"),
                executors=[Executor("codex", id="codex-1", default=True)],
                max_rounds=3,
            )
            orch = store.create("Test", tmp, profile)
            cancel_event = asyncio.Event()
            calls = {"principal": 0, "executor": 0}

            async def fake_run_child(turn: Any):
                if turn.role == "principal":
                    calls["principal"] += 1
                    if calls["principal"] == 1:
                        turn.mcp_delegations.append({
                            "instruction": "Haz algo", "area": "codigo-sencillo", "difficulty": "baja", "writes": False,
                        })
                    yield {"type": "done", "conversation_id": "p1", "response": "Encargo",
                           "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}}
                    return
                calls["executor"] += 1
                cancel_event.set()  # cancel right after round 1 executor finishes
                yield {"type": "done", "conversation_id": "e1", "response": "Hecho ronda 1",
                       "usage": {"input_tokens": 30, "output_tokens": 10, "total_tokens": 40}}

            def fake_files(_evs: list[dict[str, Any]]) -> list[str]:
                return []

            async def save_fn(fn: Any, *args: Any, **kwargs: Any) -> Any:
                return fn(*args, **kwargs)

            async def run() -> list[dict[str, Any]]:
                events = []
                async for ev in run_orchestration(
                    orchestration=orch, profile=profile, prompt="Haz algo", store=store,
                    run_child=fake_run_child, files_changed=fake_files, save=save_fn,
                    cancel_event=cancel_event,
                ):
                    events.append(ev)
                return events

            events = asyncio.run(run())
            self.assertEqual(calls["principal"], 1)
            self.assertEqual(calls["executor"], 1)
            self.assertTrue(any(ev.get("type") == "cancelled" for ev in events))
            # Check token accumulation on report message
            report_msgs = [m for m in store.messages(orch["id"]) if m["role"] == "report"]
            self.assertEqual(len(report_msgs), 1)
            self.assertEqual(report_msgs[0]["meta"]["usage"]["total_tokens"], 40)


class FinalUsageTests(unittest.TestCase):
    def test_final_done_sums_principal_and_executor_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "orch.sqlite3")
            store.initialize()
            profile = OrchestratorProfile(
                principal=Participant("claude", mode="plan"), executors=[Executor("codex", id="codex-1", default=True)],
            )
            orch = store.create("Test", tmp, profile)
            turns = {"principal": 0}

            async def fake_run_child(turn: Any):
                if turn.role == "principal":
                    turns["principal"] += 1
                    if turns["principal"] == 1:
                        turn.mcp_delegations.append({"instruction": "Haz algo", "area": "codigo-sencillo",
                                                     "difficulty": "baja", "writes": False})
                        yield {"type": "done", "conversation_id": "p", "response": "Encargo",
                               "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}}
                    else:
                        yield {"type": "done", "conversation_id": "p", "response": "Listo",
                               "usage": {"input_tokens": 7, "output_tokens": 3, "total_tokens": 10}}
                    return
                yield {"type": "done", "conversation_id": "e", "response": "## Informe\nCambios: ninguno",
                       "usage": {"input_tokens": 30, "output_tokens": 10, "total_tokens": 40}}

            async def save_fn(fn: Any, *args: Any, **kwargs: Any) -> Any:
                return fn(*args, **kwargs)

            async def run() -> list[dict[str, Any]]:
                return [ev async for ev in run_orchestration(
                    orchestration=orch, profile=profile, prompt="Haz algo", store=store, run_child=fake_run_child,
                    files_changed=lambda _e: [], save=save_fn)]

            events = asyncio.run(run())
            done = events[-1]
            self.assertEqual(done["type"], "done")
            self.assertEqual(done["usage"]["total_tokens"], 15 + 40 + 10)
            self.assertEqual(done["usage"]["input_tokens"], 10 + 30 + 7)


class ModelPresetTests(unittest.TestCase):
    def test_save_profile_persists_and_keeps_per_model_presets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(Path(tmp) / "orchestrator.json")
            first = OrchestratorProfile(
                name="Principal",
                principal=Participant("claude", mode="plan"),
                executors=[Executor(
                    engine="codex",
                    model="gpt-5",
                    id="codex-1",
                    cost="low",
                    aptitudes={"codigo-complejo": 5},
                    capabilities={"run_commands": {"status": "yes", "reason": ""}},
                    notes="Rápido",
                    min_remaining_percent=15,
                    default=True,
                )],
            )
            store.save_active_profile(first)
            second = OrchestratorProfile(
                name="Principal",
                principal=Participant("claude", mode="plan"),
                executors=[Executor(
                    engine="codex",
                    model="gpt-5-mini",
                    id="codex-1",
                    cost="high",
                    aptitudes={"pruebas": 4},
                    capabilities={"use_browser": {"status": "no", "reason": ""}},
                    notes="Solo pruebas",
                    default=True,
                )],
            )
            store.save_active_profile(second)
            presets = store.load_state()["model_presets"]
            self.assertEqual(presets["codex:gpt-5"]["cost"], "low")
            self.assertEqual(presets["codex:gpt-5"]["aptitudes"]["codigo-complejo"], 5)
            self.assertEqual(presets["codex:gpt-5"]["capabilities"], {"run_commands": {"status": "yes", "reason": ""}})
            self.assertEqual(presets["codex:gpt-5"]["notes"], "Rápido")
            self.assertEqual(presets["codex:gpt-5"]["min_remaining_percent"], 15)
            self.assertEqual(presets["codex:gpt-5-mini"]["cost"], "high")
            self.assertEqual(presets["codex:gpt-5-mini"]["notes"], "Solo pruebas")

    def test_strip_orphan_delegate_markup_removes_unparsed_blocks(self) -> None:
        raw = (
            "Resumen visible.\n\n"
            "[[LORO:delegate turn=deadbeef]]\n"
            "Criterios de aceptación:\n- Archivo informe.md\n"
            "[[/LORO:delegate]]"
        )
        self.assertEqual(_strip_orphan_delegate_markup(raw), "Resumen visible.")
        self.assertEqual(_strip_orphan_delegate_markup("Texto final\n[[/LORO:delegate]]"), "Texto final")

class TeamCeilingTests(unittest.IsolatedAsyncioTestCase):
    def test_a_team_as_the_principal_is_read_only_only_when_the_principal_is(self) -> None:
        for mode, expected in (("plan", True), ("auto", False)):
            profile = OrchestratorProfile(principal=Participant("claude", mode=mode), max_executor_mode="principal")
            self.assertEqual(profile.read_only_team(), expected, mode)

    async def test_ceiling_blocks_auto_executors_when_profile_max_is_plan(self) -> None:
        profile = OrchestratorProfile(
            principal=Participant("claude", mode="plan"),
            executors=[
                Executor(engine="codex", model="gpt-5", id="codex-1", cost="low",
                         aptitudes={"codigo-sencillo": 4},
                         capabilities={"run_commands": {"status": "yes", "reason": ""}}, mode="auto"),
                Executor(engine="codex", model="gpt-5-mini", id="codex-2", cost="low",
                         aptitudes={"codigo-sencillo": 4},
                         capabilities={"run_commands": {"status": "yes", "reason": ""}}, mode="plan"),
            ],
            max_executor_mode="plan",
        )
        req = Delegation(instruction="x", reason="test", writes=True, difficulty="baja", area="codigo-sencillo")
        worker, candidates, reason = await choose_executor(profile, req, "/tmp/x", None, {"codex"}, set())
        self.assertIsNone(worker)  # nobody may write in a read-only team
        self.assertIn("equipo", next(c["rejection"] for c in candidates if c["id"] == "codex-1"))

    async def test_ceiling_allows_both_when_max_is_auto(self) -> None:
        profile = OrchestratorProfile(
            principal=Participant("claude", mode="auto"),
            executors=[
                Executor(engine="codex", model="gpt-5", id="codex-1", cost="low",
                         aptitudes={"codigo-sencillo": 4},
                         capabilities={"run_commands": {"status": "yes", "reason": ""}}, mode="auto"),
                Executor(engine="codex", model="gpt-5-mini", id="codex-2", cost="low",
                         aptitudes={"codigo-sencillo": 2},
                         capabilities={"run_commands": {"status": "yes", "reason": ""}}, mode="plan"),
            ],
            max_executor_mode="auto",
        )
        req = Delegation(instruction="x", reason="test", writes=True, difficulty="baja", area="codigo-sencillo")
        worker, candidates, reason = await choose_executor(profile, req, "/tmp/x", None, {"codex"}, set())
        self.assertIsNotNone(worker)
        self.assertFalse(candidates[0]["rejection"])

    def test_max_executor_mode_defaults_to_auto(self) -> None:
        profile = OrchestratorProfile.from_dict({
            "principal": {"engine": "claude"},
            "executor": {"engine": "codex", "mode": "auto"},
        })
        self.assertEqual(profile.max_executor_mode, "auto")

    def test_max_executor_mode_is_persisted(self) -> None:
        profile = OrchestratorProfile.from_dict({
            "principal": {"engine": "claude", "mode": "plan"},
            "executor": {"engine": "codex", "mode": "plan"},
            "max_executor_mode": "plan",
        })
        self.assertEqual(profile.max_executor_mode, "plan")
        self.assertEqual(profile.principal.mode, "plan")
        self.assertEqual(profile.as_dict()["max_executor_mode"], "plan")


if __name__ == "__main__":
    unittest.main()
