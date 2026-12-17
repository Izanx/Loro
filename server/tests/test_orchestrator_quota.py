"""Quota policy of the orchestrator: reserves, fallback substitution, and the "offer" default."""

from __future__ import annotations

import asyncio
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.orchestrator import (
    ChildTurn,
    OrchestrationStore,
    OrchestratorProfile,
    run_orchestration,
)


class Script:
    """Engines answer by name; `quota` lists engines that reject for quota."""

    def __init__(self, quota: set[str], effects: bool = False) -> None:
        self.quota = quota
        self.effects = effects
        self.turns: list[ChildTurn] = []

    async def run_child(self, turn: ChildTurn):  # type: ignore[no-untyped-def]
        self.turns.append(turn)
        engine = turn.participant.engine
        yield {"type": "init", "conversation_id": f"{engine}-{turn.role}"}
        if engine in self.quota:
            yield {"type": "error", "message": "usage limit", "error_kind": "quota", "had_effects": self.effects}
            return
        if turn.role == "executor":
            text = f"hecho por {engine}"
        elif turn.prompt.startswith("[Informe del ejecutor"):
            text = "Listo."
        else:
            turn_id = turn.turn_id
            text = f"Encargo.\n[[LORO:delegate turn={turn_id}]]\nHaz la tarea\n[[/LORO]]"
        yield {"type": "delta", "text": text}
        yield {"type": "done", "conversation_id": f"{engine}-{turn.role}", "response": text}


class QuotaPolicyTests(unittest.TestCase):
    def run_turn(self, profile: dict[str, Any], script: Script, quotas: dict[str, int] | None = None):  # type: ignore[no-untyped-def]
        tmp = tempfile.mkdtemp()
        store = OrchestrationStore(Path(tmp) / "o.sqlite3")
        store.initialize()
        prof = OrchestratorProfile.from_dict(profile)
        orch = store.create("t", tmp, prof)

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        async def remaining(engine: str, _model: str) -> int | None:
            return (quotas or {}).get(engine)

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=prof, prompt="Haz algo", store=store, run_child=script.run_child,
                files_changed=lambda _e: [], save=save, quota_remaining=remaining,
                available=lambda: {"claude", "codex", "opencode", "agy"},
            )]

        return asyncio.run(go()), store, orch["id"]

    base = {"principal": {"engine": "claude"}, "executor": {"engine": "codex"}, "max_rounds": 2}

    def test_executor_quota_rejection_switches_to_fallback(self) -> None:
        script = Script({"codex"}, effects=True)
        events, store, oid = self.run_turn({**self.base, "quota_policy": "auto", "fallback_engines": ["opencode"]}, script)
        sub = next(e for e in events if e["type"] == "substitution")
        self.assertEqual((sub["role"], sub["from"], sub["to"]), ("executor", "codex", "opencode"))
        retry = [t for t in script.turns if t.role == "executor"][-1]
        self.assertEqual(retry.participant.engine, "opencode")
        self.assertIsNone(retry.conversation_id)
        self.assertIn("estado real", retry.prompt)  # the first attempt had effects
        self.assertEqual(next(e for e in events if e["type"] == "report")["text"], "hecho por opencode")
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(store.get(oid)["executor_engine"], "opencode")

    def test_offer_policy_keeps_the_principal_in_charge(self) -> None:
        script = Script({"codex"})
        events, _store, _oid = self.run_turn({**self.base, "fallback_engines": ["opencode"]}, script)
        self.assertFalse(any(e["type"] == "substitution" for e in events))
        self.assertIn("El ejecutor falló", script.turns[-1].prompt)
        self.assertEqual(events[-1]["type"], "done")

    def test_principal_quota_rejection_hands_over_with_history(self) -> None:
        script = Script({"claude"})
        events, store, oid = self.run_turn({**self.base, "quota_policy": "auto", "fallback_engines": ["claude", "agy"]}, script)
        sub = next(e for e in events if e["type"] == "substitution")
        self.assertEqual((sub["from"], sub["to"]), ("claude", "agy"))
        takeover = next(t for t in script.turns if t.role == "principal" and t.participant.engine == "agy")
        self.assertIn("Continúas como agente principal", takeover.prompt)
        self.assertIn("Haz algo", takeover.prompt)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(store.get(oid)["principal_engine"], "agy")

    def test_principal_reserve_blocks_without_fallback(self) -> None:
        script = Script(set())
        events, _store, _oid = self.run_turn({**self.base, "min_principal_remaining_percent": 20}, script, {"claude": 5})
        self.assertEqual([e["type"] for e in events][-2:], ["quota_guard", "error"])
        self.assertEqual(events[-1]["error_kind"], "quota")
        self.assertEqual(script.turns, [])

    def test_unknown_quota_never_blocks(self) -> None:
        events, _store, _oid = self.run_turn({**self.base, "min_principal_remaining_percent": 50,
                                              "min_executor_remaining_percent": 50}, Script(set()), {})
        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue(any(e["type"] == "report" for e in events))

    def test_profile_modes_and_policy_validation(self) -> None:
        prof = OrchestratorProfile.from_dict({**self.base, "executor": {"engine": "codex", "mode": "plan"}})
        self.assertEqual(prof.executor.mode, "plan")
        for bad in ({**self.base, "quota_policy": "x"}, {**self.base, "executor": {"engine": "codex", "mode": "root"}}):
            with self.assertRaises(ValueError):
                OrchestratorProfile.from_dict(bad)
        with self.assertRaises(ValueError):
            OrchestratorProfile.from_dict({**self.base, "fallback_engines": ["nope"]}).validate({"claude", "codex"})
        self.assertTrue(re.search("opencode", str(OrchestratorProfile.from_dict(
            {**self.base, "fallback_engines": ["opencode", "opencode"]}).fallback_engines)))


if __name__ == "__main__":
    unittest.main()
