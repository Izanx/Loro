"""C-94: pending patches, dependent tasks and Android SDK configuration."""

from __future__ import annotations

import asyncio
import shlex
import subprocess
import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from loro_api import i18n, worktrees
from loro_api.orchestrator import (
    ChildTurn,
    OrchestrationStore,
    OrchestratorProfile,
    ParallelTools,
    run_orchestration,
)
from loro_api.orchestrator.reports import run_check
from loro_api.orchestrator.turns import MergeOutcome


class PatchPendingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(i18n.set_language, i18n.language())
        i18n.set_language("es")
        self.root = Path(folder.name)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / ".gitignore").write_text("local.properties\nother.properties\n", encoding="utf-8")
        self.module = "sdk [v1].py"
        (self.repo / self.module).write_text("READY = False\n" + "\n" * 10, encoding="utf-8")
        self.git("add", ".")
        self.git("-c", "user.name=Tester", "-c", "user.email=test@example.com", "commit", "-qm", "Initial state")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def create_tree(self, name: str, *, branch: str | None = None) -> worktrees.Worktree:
        tree = worktrees.create(self.repo, self.root / "copies", name, branch=branch)
        self.addCleanup(worktrees.remove, tree)
        return tree

    async def run_chain(self, executor_status: str, *, all_held: bool = False) -> tuple[
        list[dict[str, Any]], list[dict[str, Any]], list[str], list[str]
    ]:
        # A dirty file outside the executor's scope stays in the patch. Its dirty line is far
        # from the executor's change, so the exact command in the report can apply it later.
        with (self.repo / self.module).open("a") as source:
            source.write("# local work\n")
        verification = f"grep -q 'READY = True' {shlex.quote(self.module)}"
        checks: list[str] = []
        launched: list[str] = []
        handed: list[AsyncIterator[dict[str, Any]]] = []
        store = OrchestrationStore(self.root / "orchestrations.sqlite3")
        store.initialize()
        profile = OrchestratorProfile.from_dict({
            "principal": {"engine": "claude"}, "executors": [{"engine": "codex", "id": "codex-1"}], "background": True,
            "max_rounds": 2,
        })
        orch = store.create("t", str(self.repo), profile)

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            if turn.role == "principal":
                turn.mcp_delegations.extend([
                    {"instruction": "Implement API", "id": "api", "scope": [self.module if all_held else "api.py"],
                     "verification": verification},
                    {"instruction": "Test API", "id": "test", "after": ["api"]},
                ])
                yield {"type": "done", "response": "Delegating API and tests."}
                return
            if "Implement API" in turn.prompt:
                launched.append("api")
                assert turn.workdir is not None
                copy = Path(turn.workdir)
                if all_held:  # an in-scope edit to the same line after the copy was created
                    current = self.repo / self.module
                    current.write_text(current.read_text(encoding="utf-8").replace("False", "'local'"), encoding="utf-8")
                else:
                    (copy / "api.py").write_text(f"SDK_MODULE = {self.module!r}\n", encoding="utf-8")
                module = copy / self.module
                module.write_text(module.read_text(encoding="utf-8").replace("False", "True"), encoding="utf-8")
                if executor_status == "error":
                    yield {"type": "error", "message": "Executor crashed"}
                    return
                yield {"type": "done", "response": f"## Report\nStatus: {executor_status}"}
            else:
                launched.append("test")
                yield {"type": "done", "response": "## Report\nStatus: done"}

        async def create(name: str) -> worktrees.Worktree:
            return await asyncio.to_thread(worktrees.create, self.repo, self.root / "copies", name, branch=f"loro/{name}")

        async def finish(tree: worktrees.Worktree, did: str, *, scope: list[str], apply: bool) -> MergeOutcome:
            result = await asyncio.to_thread(worktrees.merge, tree, scope, apply=apply)
            kept = ""
            if result.kept_patch:
                path = self.root / "saved patches" / f"{did}.patch"
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(result.kept_patch)
                kept = str(path)
            return MergeOutcome(result.applied, result.message, result.files, kept,
                                outside_applied=result.outside_applied, outside_kept=result.outside_kept,
                                conflicts=[conflict.path for conflict in result.conflicts],
                                kept_files=worktrees.changed_files(result.kept_patch))

        async def remove(tree: worktrees.Worktree) -> None:
            await asyncio.to_thread(worktrees.remove, tree)

        async def check(command: str) -> str:
            checks.append(command)
            return await asyncio.to_thread(run_check, command, str(self.repo), 5)

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        async for _ in run_orchestration(
            orchestration=orch, profile=profile, prompt="Implement and test the API.", store=store,
            run_child=child, files_changed=lambda _: [], save=save, available=lambda: {"claude", "codex"},
            parallel=ParallelTools(create, finish, remove, check=check), hand_off=lambda batch, _: handed.append(batch),
        ):
            pass
        events = [event async for event in handed[0]]
        reports = [message for message in store.messages(orch["id"]) if message["role"] == "report"]
        return events, reports, launched, checks

    async def test_partial_merge_check_is_provisional_and_the_dependent_starts(self) -> None:
        events, reports, launched, checks = await self.run_chain("done")
        self.assertEqual(launched, ["api", "test"])
        self.assertEqual(len(checks), 1)
        report = next(event for event in events if event["type"] == "report")
        self.assertEqual(report["status"], "done_with_patch_pending")
        self.assertEqual(report["files"], ["api.py"])
        meta = reports[0]["meta"]
        self.assertFalse(meta["failed"])
        self.assertEqual(meta["not_applied"], [self.module])
        self.assertIn(f"Aplicado a medias: faltan {self.module};", report["text"])
        self.assertIn("depender de los cambios pendientes de este encargo: api.py", report["text"])
        self.assertIn("comprobación pedida con parche pendiente. El resultado es provisional", report["text"])
        self.assertIn("FALLÓ (código 1)", report["text"])
        prompt = next(event["text"] for event in events if event["type"] == "_principal_prompt")
        self.assertIn("Estado: terminado con parche pendiente", prompt)
        self.assertIn("Aplicado a medias", prompt)
        self.assertIn(self.module, (self.repo / "api.py").read_text(encoding="utf-8"))
        self.assertIn("READY = False", (self.repo / self.module).read_text(encoding="utf-8"))
        command = report["text"].split("aplica el parche con `", 1)[1].split("`", 1)[0]
        args = shlex.split(command)
        self.assertEqual(args[:2], ["git", "apply"])
        self.assertTrue(args[2].startswith("--include="))
        subprocess.run(args, cwd=self.repo, check=True, capture_output=True)
        self.assertIn("READY = True", (self.repo / self.module).read_text(encoding="utf-8"))
        self.assertIn("# local work", (self.repo / self.module).read_text(encoding="utf-8"))

    async def test_check_runs_even_if_the_entire_change_stays_in_the_patch(self) -> None:
        events, reports, launched, checks = await self.run_chain("done", all_held=True)
        report = next(event for event in events if event["type"] == "report")
        self.assertEqual(report["status"], "done_with_patch_pending")
        self.assertEqual(report["files"], [])
        self.assertFalse(report["applied"])
        self.assertTrue(reports[0]["meta"]["patch"])
        self.assertEqual(reports[0]["meta"]["conflicts"], [self.module])
        self.assertEqual(launched, ["api", "test"])
        self.assertEqual(len(checks), 1)

    async def test_executor_crash_saves_a_patch_but_blocks_the_dependent(self) -> None:
        events, reports, launched, checks = await self.run_chain("error")
        report = next(event for event in events if event["type"] == "report")
        self.assertEqual(report["status"], "not_done")
        self.assertTrue(reports[0]["meta"]["patch"])
        self.assertEqual(launched, ["api"])
        self.assertEqual(checks, [])
        self.assertTrue(any(event["type"] == "delegation_not_started" for event in events))

    async def test_executor_report_with_real_problems_blocks_even_with_a_conflict_patch(self) -> None:
        events, _, launched, checks = await self.run_chain("done with problems")
        report = next(event for event in events if event["type"] == "report")
        self.assertEqual(report["status"], "done_with_problems")
        self.assertEqual(launched, ["api"])
        self.assertEqual(len(checks), 1)
        self.assertTrue(any(event["type"] == "delegation_not_started" for event in events))
