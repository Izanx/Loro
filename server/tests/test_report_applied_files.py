"""A report's `files`/`applied` say only what really went into the project; what stayed out goes in `not_applied`."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from loro_api.orchestrator import (
    ChildTurn,
    MergeOutcome,
    OrchestrationStore,
    OrchestratorProfile,
    ParallelTools,
    run_orchestration,
)

PROFILE = {"principal": {"engine": "agy"}, "max_rounds": 3, "background": True,
           "executors": [{"id": "codex-1", "engine": "codex", "default": True}]}


class ReportAppliedFilesTests(unittest.TestCase):
    def report(self, outcome: MergeOutcome) -> tuple[dict[str, Any], dict[str, Any], str]:
        """(the stored report's meta, the report event, the stored report text) of a one-task batch."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        store = OrchestrationStore(root / "o.sqlite3")
        store.initialize()
        prof = OrchestratorProfile.from_dict(PROFILE)
        orch = store.create("t", str(root), prof)

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            yield {"type": "init", "conversation_id": f"{turn.role}-1"}
            text = ("hecho" if turn.role == "executor" else
                    f"Encargo.\n[[LORO:delegate turn={turn.turn_id}]]\nÁmbito: src/\nHaz la tarea\n[[/LORO]]")
            yield {"type": "done", "conversation_id": f"{turn.role}-1", "response": text}

        async def create(name: str) -> Any:
            (root / name).mkdir()
            return SimpleNamespace(workdir=root / name)

        async def finish(_tree: Any, _id: str, apply: bool = True, **_kw: Any) -> MergeOutcome:
            return outcome

        async def remove(_tree: Any) -> None:
            pass

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        handed: list[Any] = []

        async def go() -> list[dict[str, Any]]:
            [ev async for ev in run_orchestration(
                orchestration=orch, profile=prof, prompt="Haz algo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "codex"},
                parallel=ParallelTools(create, finish, remove),
                hand_off=lambda batch, _what: handed.append(batch),
            )]
            return [ev async for ev in handed[0]]

        events = asyncio.run(go())
        event = next(ev for ev in events if ev["type"] == "report")
        stored = next(m for m in store.messages(orch["id"]) if m["role"] == "report")
        return stored["meta"], event, stored["text"]

    def test_files_kept_outside_the_scope_are_not_marked_as_applied(self) -> None:
        meta, event, text = self.report(MergeOutcome(True, "", ["app.py"], "/p/x.patch", outside_kept=["app.py"]))
        self.assertFalse(meta["applied"])
        self.assertEqual(meta["files"], [])
        self.assertEqual(meta["not_applied"], ["app.py"])
        self.assertFalse(event["applied"])
        self.assertEqual(event["files"], [])
        self.assertNotIn("Changes applied to the project", text)
        self.assertNotIn("Cambios aplicados al proyecto", text)

    def test_only_what_went_in_is_listed_as_applied(self) -> None:
        meta, event, _ = self.report(MergeOutcome(True, "", ["src/a.py", "app.py", "src/b.py"], "/p/x.patch",
                                                  outside_kept=["app.py"], conflicts=["src/b.py"]))
        self.assertTrue(meta["applied"])
        self.assertEqual(meta["files"], ["src/a.py"])
        self.assertEqual(meta["not_applied"], ["app.py", "src/b.py"])
        self.assertEqual(event["files"], ["src/a.py"])

    def test_a_clean_merge_keeps_every_file(self) -> None:
        meta, _, _ = self.report(MergeOutcome(True, "", ["src/a.py"]))
        self.assertTrue(meta["applied"])
        self.assertEqual(meta["files"], ["src/a.py"])
        self.assertEqual(meta["not_applied"], [])


if __name__ == "__main__":
    unittest.main()
