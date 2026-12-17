"""C-49: Loro runs a delegation's check in the project once its work is merged and tells the principal."""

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
    principal_instructions,
    run_check,
    run_orchestration,
)

PROFILE = {"principal": {"engine": "agy"}, "max_rounds": 3, "background": True,
           "executors": [{"id": "codex-1", "engine": "codex", "default": True}]}


class MergeCheckTests(unittest.TestCase):
    def background(self, merged: list[str], check: bool = True) -> tuple[str, list[str]]:
        """The principal prompt the background batch ends with, and the checks Loro ran."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        store = OrchestrationStore(root / "o.sqlite3")
        store.initialize()
        prof = OrchestratorProfile.from_dict(PROFILE)
        orch = store.create("t", str(root), prof)
        ran: list[str] = []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            yield {"type": "init", "conversation_id": f"{turn.role}-1"}
            text = ("hecho" if turn.role == "executor" else
                    f"Encargo.\n[[LORO:delegate turn={turn.turn_id}]]\nComprobación: make test\nHaz la tarea\n[[/LORO]]")
            yield {"type": "done", "conversation_id": f"{turn.role}-1", "response": text}

        async def create(name: str) -> Any:
            (root / name).mkdir()
            return SimpleNamespace(workdir=root / name)

        async def finish(_tree: Any, _id: str, apply: bool = True, **_kw: Any) -> MergeOutcome:
            return MergeOutcome(apply, "", merged)

        async def remove(_tree: Any) -> None:
            pass

        async def run(command: str) -> str:
            ran.append(command)
            return f"`{command}`: OK\n12 tests passed"

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        handed: list[Any] = []

        async def go() -> str:
            [ev async for ev in run_orchestration(
                orchestration=orch, profile=prof, prompt="Haz algo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "codex"},
                parallel=ParallelTools(create, finish, remove, run if check else None),
                hand_off=lambda batch, _what: handed.append(batch),
            )]
            events = [ev async for ev in handed[0]]
            return next(str(ev["text"]) for ev in events if ev["type"] == "_principal_prompt")

        return asyncio.run(go()), ran

    def test_the_check_runs_after_a_merge_and_its_result_reaches_the_principal(self) -> None:
        prompt, ran = self.background(["a.py"])
        self.assertEqual(ran, ["make test"])
        self.assertIn("12 tests passed", prompt)

    def test_no_check_without_merged_changes_or_when_not_allowed(self) -> None:
        prompt, ran = self.background([])
        self.assertEqual(ran, [])
        self.assertIn("make test", prompt)  # the principal is still told to look for its real output
        self.assertEqual(self.background(["a.py"], check=False)[1], [])

    def test_run_check_reports_status_and_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("OK\nhola", run_check("echo hola", tmp, 10))
            failed = run_check("echo mal >&2; exit 3", tmp, 10)
            self.assertIn("3", failed.split("\n")[0])
            self.assertIn("mal", failed)

    def test_the_principal_is_told_not_to_repeat_the_whole_suite(self) -> None:
        text = principal_instructions(OrchestratorProfile.from_dict(PROFILE), "turn1", mcp=True, round_no=1)
        self.assertTrue("end of the batch" in text or "final de la tanda" in text)


if __name__ == "__main__":
    unittest.main()
