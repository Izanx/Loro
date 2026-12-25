"""Sprint 7, C-34 to C-38: failures seen while using the orchestrator."""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
import threading
import unittest
from collections.abc import AsyncIterator
from functools import partial
from pathlib import Path
from typing import Any
from unittest import mock

import test_c64_stop_task as c64
from fastapi import HTTPException

from loro_api import aptitude, worktrees
from loro_api.config import ConfigManager
from loro_api.orchestrator import (
    MAX_REPORT_TO_PRINCIPAL,
    ChildTurn,
    Delegation,
    Executor,
    MergeOutcome,
    OrchestrationStore,
    OrchestratorProfile,
    ParallelTools,
    choose_executor,
    parse_report,
    report_prompt,
    run_orchestration,
)
from loro_api.orchestrator.parallel import _run_parallel_batch
from loro_api.run_journal import RunJournal
from loro_api.usage_service import UsageService


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def _repo(folder: Path) -> Path:
    root = folder / "repo"
    (root / "web").mkdir(parents=True)
    (root / "server").mkdir()
    (root / "web" / "a.txt").write_text("web base\n", encoding="utf-8")
    (root / "server" / "b.txt").write_text("server base\n", encoding="utf-8")
    (root / "server" / "c.txt").write_text("other base\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


class RepoCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = _repo(Path(self.tmp.name))
        self.trees = Path(self.tmp.name) / "trees"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def executor_copy(self, name: str = "d1") -> worktrees.Worktree:
        tree = worktrees.create(self.repo, self.trees, name, branch=f"loro/encargo-{name}")
        self.addCleanup(worktrees.remove, tree)
        return tree


class C34OutOfScopeTests(RepoCase):
    """C-34: a task that touches a file outside its scope is no longer thrown away whole."""

    def test_inside_and_harmless_outside_changes_are_applied(self) -> None:
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        (tree.root / "server" / "b.txt").write_text("server new\n", encoding="utf-8")
        result = worktrees.merge(tree, ["web"], [])
        self.assertTrue(result.applied)
        self.assertEqual(result.outside_applied, ["server/b.txt"])
        self.assertEqual(result.outside_kept, [])
        self.assertEqual(result.kept_patch, b"")
        self.assertEqual((self.repo / "web" / "a.txt").read_text(encoding="utf-8"), "web new\n")
        self.assertEqual((self.repo / "server" / "b.txt").read_text(encoding="utf-8"), "server new\n")

    def test_outside_changes_that_clash_stay_in_the_patch(self) -> None:
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        (tree.root / "server" / "b.txt").write_text("server new\n", encoding="utf-8")  # the user is editing it
        (tree.root / "server" / "c.txt").write_text("other new\n", encoding="utf-8")  # another running task owns it
        (self.repo / "server" / "b.txt").write_text("user's own work\n", encoding="utf-8")
        result = worktrees.merge(tree, ["web"], ["server/c.txt"])
        self.assertTrue(result.applied)
        self.assertEqual(result.outside_applied, [])
        self.assertEqual(sorted(result.outside_kept), ["server/b.txt", "server/c.txt"])
        self.assertEqual(worktrees.changed_files(result.kept_patch), ["server/b.txt", "server/c.txt"])
        self.assertEqual((self.repo / "web" / "a.txt").read_text(encoding="utf-8"), "web new\n")
        self.assertEqual((self.repo / "server" / "b.txt").read_text(encoding="utf-8"), "user's own work\n")
        self.assertEqual((self.repo / "server" / "c.txt").read_text(encoding="utf-8"), "other base\n")

    def test_a_running_task_without_scope_keeps_every_outside_change_apart(self) -> None:
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        (tree.root / "server" / "b.txt").write_text("server new\n", encoding="utf-8")
        result = worktrees.merge(tree, ["web"], ["."])
        self.assertEqual(result.outside_kept, ["server/b.txt"])
        self.assertEqual((self.repo / "web" / "a.txt").read_text(encoding="utf-8"), "web new\n")
        self.assertEqual((self.repo / "server" / "b.txt").read_text(encoding="utf-8"), "server base\n")

    def test_a_failed_task_touches_nothing_and_keeps_everything(self) -> None:
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        result = worktrees.merge(tree, ["web"], [], apply=False)
        self.assertFalse(result.applied)
        self.assertEqual(worktrees.changed_files(result.kept_patch), ["web/a.txt"])
        self.assertEqual((self.repo / "web" / "a.txt").read_text(encoding="utf-8"), "web base\n")

    def test_the_principal_hears_what_was_applied_and_what_was_kept(self) -> None:
        def work(turn: ChildTurn, root: Path) -> None:
            if "Tarea uno" in turn.prompt:
                (root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
                (root / "server" / "b.txt").write_text("server new\n", encoding="utf-8")
                (root / "server" / "c.txt").write_text("other new\n", encoding="utf-8")
            else:
                (root / "docs").mkdir(exist_ok=True)
                (root / "docs" / "d.txt").write_text("docs\n", encoding="utf-8")
        (self.repo / "server" / "c.txt").write_text("user's own work\n", encoding="utf-8")
        flow = Flow(self.repo, self.trees, work=work)
        events = flow.run([("claude-1", "web", "interfaz", "Tarea uno"), ("claude-2", "docs", "interfaz", "Tarea dos")],
                          team(CLAUDE, CLAUDE2))
        report = next(e for e in events if e["type"] == "report" and e["executor_id"] == "claude-1")
        self.assertTrue((self.repo / "docs" / "d.txt").is_file())
        self.assertTrue(report["applied"])
        self.assertIn("server/b.txt", report["text"])
        self.assertIn("server/c.txt", report["text"])
        self.assertIn("parche guardado", report["text"])
        self.assertNotIn("NO se aplicaron", report["text"])
        self.assertEqual((self.repo / "server" / "b.txt").read_text(encoding="utf-8"), "server new\n")
        principal = flow.principal_prompts[-1]
        self.assertIn("se aplicaron", principal)
        self.assertIn("server/c.txt", principal)


class C35ExecutorCopyTests(RepoCase):
    """C-35: the copy starts from the branch tip, on a branch, and its commits reach the branch as commits."""

    def test_copy_starts_at_the_branch_tip_on_its_own_branch(self) -> None:
        tip = _git(self.repo, "rev-parse", "HEAD")
        tree = self.executor_copy()
        self.assertEqual(_git(tree.root, "rev-parse", "HEAD"), tip)
        self.assertEqual(_git(tree.root, "symbolic-ref", "--short", "HEAD"), "loro/encargo-d1")
        self.assertNotIn("estado inicial", _git(tree.root, "log", "-1", "--format=%s"))

    def test_uncommitted_work_of_the_folder_comes_along_uncommitted(self) -> None:
        (self.repo / "server" / "b.txt").write_text("user's own work\n", encoding="utf-8")
        (self.repo / "web" / "new.txt").write_text("untracked\n", encoding="utf-8")
        tree = self.executor_copy()
        self.assertEqual(_git(tree.root, "rev-parse", "HEAD"), _git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual((tree.root / "server" / "b.txt").read_text(encoding="utf-8"), "user's own work\n")
        self.assertIn("server/b.txt", _git(tree.root, "status", "--porcelain"))
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        self.assertEqual(worktrees.changed_files(worktrees.collect(tree)), ["web/a.txt"])

    def test_executor_commits_reach_the_branch_as_commits(self) -> None:
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        _git(tree.root, "commit", "-q", "-am", "feat: web change")
        (tree.root / "web" / "extra.txt").write_text("not committed\n", encoding="utf-8")
        (self.repo / "server" / "c.txt").write_text("user's own work\n", encoding="utf-8")  # unrelated uncommitted work
        result = worktrees.merge(tree, ["web"], [])
        self.assertTrue(result.applied)
        self.assertEqual(result.commits, 1)
        self.assertEqual(result.commits_note, "")
        self.assertEqual(_git(self.repo, "log", "-1", "--format=%s"), "feat: web change")
        self.assertEqual(_git(self.repo, "symbolic-ref", "--short", "HEAD"), "main")
        status = _git(self.repo, "status", "--porcelain")
        self.assertIn("web/extra.txt", status)
        self.assertIn("server/c.txt", status)
        self.assertNotIn("web/a.txt", status)
        self.assertEqual((self.repo / "server" / "c.txt").read_text(encoding="utf-8"), "user's own work\n")

    def test_commits_on_a_moved_branch_are_cherry_picked(self) -> None:
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("web new\n", encoding="utf-8")
        _git(tree.root, "commit", "-q", "-am", "feat: web change")
        (self.repo / "server" / "b.txt").write_text("moved\n", encoding="utf-8")
        _git(self.repo, "commit", "-q", "-am", "meanwhile")
        result = worktrees.merge(tree, ["web"], [])
        self.assertEqual(result.commits, 1)
        self.assertEqual(_git(self.repo, "log", "-2", "--format=%s").splitlines(), ["feat: web change", "meanwhile"])
        self.assertEqual(_git(self.repo, "status", "--porcelain"), "")

    def test_commits_that_clash_with_uncommitted_work_come_in_uncommitted(self) -> None:
        (self.repo / "web" / "a.txt").write_text("web base\nuser line\n", encoding="utf-8")
        tip = _git(self.repo, "rev-parse", "HEAD")
        tree = self.executor_copy()
        (tree.root / "web" / "a.txt").write_text("executor line\nweb base\nuser line\n", encoding="utf-8")
        _git(tree.root, "commit", "-q", "-am", "feat: web change")
        result = worktrees.merge(tree, ["web"], [])
        self.assertTrue(result.applied)
        self.assertEqual(result.commits, 0)
        self.assertTrue(result.commits_note)
        self.assertEqual(_git(self.repo, "rev-parse", "HEAD"), tip)
        self.assertEqual((self.repo / "web" / "a.txt").read_text(encoding="utf-8"), "executor line\nweb base\nuser line\n")

    def test_the_temporary_branch_goes_away_with_the_copy(self) -> None:
        tree = worktrees.create(self.repo, self.trees, "d2", branch="loro/encargo-d2")
        worktrees.remove(tree)
        self.assertEqual(_git(self.repo, "branch", "--list", "loro/encargo-d2"), "")


CLAUDE = {"id": "claude-1", "engine": "claude", "cost": "high", "aptitudes": {"interfaz": 5}}
CLAUDE2 = {"id": "claude-2", "engine": "claude", "cost": "high", "aptitudes": {"interfaz": 5}}
CODEX = {"id": "codex-1", "engine": "codex", "cost": "low", "aptitudes": {"interfaz": 2}, "default": True}


def team(*workers: dict[str, Any], **extra: Any) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({"principal": {"engine": "agy"}, "max_rounds": 3, "max_parallel": 3,
                                          "executors": list(workers)} | extra)


class Flow:
    """One user turn whose principal asks for the given tasks, run against a real Git repository."""

    def __init__(self, repo: Path, trees: Path, work: Any = None, report: str = "") -> None:
        self.repo, self.trees, self.work, self.report = repo, trees, work, report
        self.principal_prompts: list[str] = []
        self.timeline: list[tuple[str, str, str]] = []

    def run(self, tasks: list[tuple[str, str, str, str]], profile: OrchestratorProfile, *,
            barrier: asyncio.Barrier | None = None, plan_turn: bool = False) -> list[dict[str, Any]]:
        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            yield {"type": "init", "conversation_id": f"{turn.participant.engine}-{turn.turn_id[:6]}"}
            if turn.role == "executor":
                self.timeline.append(("start", turn.participant.engine, turn.prompt))
                if self.work is not None:
                    self.work(turn, Path(turn.workdir or self.repo))
                if barrier is not None:
                    await asyncio.wait_for(barrier.wait(), 2)
                else:
                    await asyncio.sleep(0.02)  # Simulate executor work outside the parallel batch.
                self.timeline.append(("end", turn.participant.engine, turn.prompt))
                text = self.report or "## Informe\nCambios: hecho\nComandos: —\nPendiente: —\nRiesgos: —"
            else:
                self.principal_prompts.append(turn.prompt)
                if len(self.principal_prompts) > 1:
                    text = "Terminado."
                else:
                    blocks = []
                    for executor, scope, area, instruction in tasks:
                        head = f"[[LORO:delegate turn={turn.turn_id}" + (f" executor={executor}" if executor else "") + "]]"
                        blocks.append(f"{head}\nÁrea: {area}\n" + (f"Ámbito: {scope}\n" if scope else "")
                                      + f"{instruction}\n[[/LORO]]")
                    text = "Encargo.\n" + "\n".join(blocks)
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": f"{turn.participant.engine}-{turn.turn_id[:6]}", "response": text}

        async def create(name: str) -> Any:
            return worktrees.create(self.repo, self.trees, name, branch=f"loro/encargo-{name}")

        async def finish(tree: Any, delegation_id: str, apply: bool = True, scope: Any = (), busy: Any = ()) -> MergeOutcome:
            result = worktrees.merge(tree, scope, busy, apply=apply)
            kept = ""
            if result.kept_patch:
                kept = str(self.trees.parent / f"{delegation_id}.patch")
                Path(kept).write_bytes(result.kept_patch)
            return MergeOutcome(result.applied, result.message, result.files, kept, result.outside_applied,
                                result.outside_kept, result.commits, result.commits_note)

        async def remove(tree: Any) -> None:
            worktrees.remove(tree)

        store = OrchestrationStore(self.trees.parent / "o.sqlite3")
        store.initialize()
        orch = store.create("t", str(self.repo), profile)
        self.store, self.orch = store, orch

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="Hazlo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "codex", "claude"},
                parallel=ParallelTools(create, finish, remove), plan_turn=plan_turn,
            )]

        return asyncio.run(go())


class C36SameExecutorTests(RepoCase):
    def test_parallel_limit_counts_tasks_of_the_same_executor(self) -> None:
        tasks = [("claude-1", f"file-{i}", "interfaz", f"Task {i}") for i in range(6)]
        for limit in (2, 5):
            with self.subTest(limit=limit):
                flow = Flow(self.repo, self.trees, report="## Report\nStatus: done")
                profile = team(CLAUDE, max_parallel=limit if limit == 2 else 99)
                self.assertEqual(profile.max_parallel, limit)
                events = flow.run(tasks[:limit + 1], profile, barrier=asyncio.Barrier(limit))
                self.assertEqual([kind for kind, *_ in flow.timeline], ["start"] * limit + ["end"] * limit)
                delegations = [e for e in events if e["type"] == "delegation"]
                self.assertEqual([e["executor_id"] for e in delegations], ["claude-1"] * limit)
                self.assertTrue(all("queued_after" not in e for e in delegations))
                self.assertEqual(sum(e["type"] == "report" and e["status"] == "done" for e in events), limit)
                self.assertIn(f"Informes de {limit} encargos en paralelo", flow.principal_prompts[-1])
                self.assertIn(f"supera el máximo de {limit} a la vez", flow.principal_prompts[-1])

    def test_plan_preview_groups_tasks_of_the_only_executor(self) -> None:
        flow = Flow(self.repo, self.trees)
        events = flow.run([("claude-1", "web", "interfaz", "Task 1"), ("claude-1", "server", "interfaz", "Task 2")],
                          team(CLAUDE, max_parallel=2, plan_first=True), plan_turn=True)
        items = events[-1]["plan"]["items"]
        self.assertEqual([(i["executor_id"], i["step"]) for i in items], [("claude-1", 1), ("claude-1", 1)])
        self.assertEqual(flow.timeline, [])

    def test_second_task_reuses_the_executor_when_the_other_is_weaker(self) -> None:
        flow = Flow(self.repo, self.trees)
        flow.run([("claude-1", "web", "interfaz", "Tarea uno"), ("claude-1", "server", "interfaz", "Tarea dos")],
                 team(CLAUDE, CODEX), barrier=asyncio.Barrier(2))
        self.assertEqual([(kind, engine) for kind, engine, _ in flow.timeline],
                         [("start", "claude"), ("start", "claude"), ("end", "claude"), ("end", "claude")])

    def test_second_task_goes_to_an_executor_with_the_same_skill(self) -> None:
        flow = Flow(self.repo, self.trees)
        events = flow.run([("claude-1", "web", "interfaz", "Tarea uno"), ("claude-1", "server", "interfaz", "Tarea dos")],
                          team(CLAUDE, CLAUDE2))
        delegations = [e for e in events if e["type"] == "delegation"]
        self.assertEqual([d["executor_id"] for d in delegations], ["claude-1", "claude-2"])
        self.assertEqual([kind for kind, *_ in flow.timeline][:2], ["start", "start"])
        self.assertIn("claude-2", flow.principal_prompts[-1])
        self.assertIn("al menos la misma aptitud", flow.principal_prompts[-1])


class ParallelQuotaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = _repo(self.root)
        self.store = OrchestrationStore(self.root / "o.sqlite3")
        self.store.initialize()
        self.exhausted: set[str] = set()
        self.removed: list[str] = []

    def batch(self, profile: OrchestratorProfile, workers: list[Executor], child: Any, *,
              fresh_quota_remaining: Any = None, **kwargs: Any) -> Any:
        oid = self.oid = self.store.create("t", str(self.repo), profile)["id"]
        # The two delegation ids deliberately have the same first six characters.
        plan: list[tuple[Delegation, Executor, str, list[dict[str, Any]]]] = [(Delegation(f"Task {i}", scope=[f"file-{i}"], planned_id=f"abcdef{i:010d}"), worker, "", [])
                for i, worker in enumerate(workers)]

        async def create(name: str) -> worktrees.Worktree:
            return await asyncio.to_thread(worktrees.create, self.repo, self.root / "trees", name,
                                           branch=f"loro/encargo-{name}")

        async def finish(tree: worktrees.Worktree, did: str, apply: bool) -> MergeOutcome:
            result = await asyncio.to_thread(worktrees.merge, tree, [], apply=apply)
            kept = ""
            if result.kept_patch:
                patches = self.root / "orchestrations" / oid / "parches"
                patches.mkdir(parents=True, exist_ok=True)
                path = patches / f"{did}.patch"
                path.write_bytes(result.kept_patch)
                kept = str(path)
            return MergeOutcome(result.applied, result.message, result.files, kept)

        async def remove(tree: worktrees.Worktree) -> None:
            self.removed.append(str(tree.workdir))
            await asyncio.to_thread(worktrees.remove, tree)

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        tools = ParallelTools(create, finish, remove, fresh_quota_remaining=fresh_quota_remaining)
        return _run_parallel_batch(plan, 1, oid, self.store, save, child, tools,
                                   profile, [], workdir=str(self.repo), exhausted=self.exhausted,
                                   available_engines={"claude", "codex"}, **kwargs)

    async def collect(self, batch: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
        async def consume() -> list[dict[str, Any]]:
            return [event async for event in batch]

        return await asyncio.wait_for(consume(), 30)

    async def test_admission_checks_fresh_quota_and_budget_before_each_attempt(self) -> None:
        profile = team(CLAUDE, CLAUDE2, CODEX, quota_policy="offer")
        one, two, three = profile.executors

        async def quota(engine: str, model: str) -> int | None:
            return 0 if model == "empty" else None

        async def budget(worker: Executor) -> str:
            return "Budget spent" if worker.engine == "codex" else ""

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            self.assertEqual(turn.participant, one)
            yield {"type": "done", "response": "## Report\nStatus: done"}

        two.model = "empty"
        events = await self.collect(self.batch(profile, [one, two, three], child,
                                               quota_remaining=quota, budget=budget))
        self.assertEqual([e["error_kind"] for e in events if e["type"] == "executor_error"], ["quota", "budget"])
        self.assertEqual([e["status"] for e in events if e["type"] == "report"], ["done", "not_done", "not_done"])
        self.assertEqual(aptitude.outcomes_from_history(self.store.messages(self.oid)), [])

    async def test_two_quota_failures_replace_tasks_even_with_a_busy_executor(self) -> None:
        profile = team(CLAUDE, CODEX, quota_policy="auto", fallback_auto=False)
        one, two = profile.executors
        failures = asyncio.Barrier(2)
        replacements = asyncio.Barrier(3)
        attempts: list[str] = []

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            attempts.append(turn.participant.engine)
            yield {"type": "status", "state": "tool", "step_index": 0, "tool_name": "run_command"}
            if turn.participant == one:
                await failures.wait()
                yield {"type": "init", "conversation_id": "old-" + turn.delegation_id, "model": "old-model"}
                yield {"type": "error", "error_kind": "quota"}
                return
            await replacements.wait()
            if "Task 0" not in turn.prompt:  # no init on one replacement: it cannot inherit the failed session
                yield {"type": "init", "conversation_id": "new-" + turn.delegation_id, "model": "actual-codex"}
            yield {"type": "done", "response": "## Report\nStatus: done"}

        events = await self.collect(self.batch(profile, [one, one, two], child))
        self.assertCountEqual(attempts, ["claude", "claude", "codex", "codex", "codex"])
        self.assertEqual(self.exhausted, {"claude"})
        swaps = [e for e in events if e["type"] == "substitution"]
        self.assertEqual(len(swaps), 2)
        self.assertTrue(all(e["agent_role"] == "executor" and e["executor_id"] == two.id for e in swaps))
        reports = [m["meta"] for m in self.store.messages(self.oid) if m["role"] == "report"]
        self.assertCountEqual([e["delegation_id"] for e in swaps], [r["delegation_id"] for r in reports[:2]])
        for swap in swaps:
            self.assertEqual(swap["attempt"], 1)
            steps = [e for e in events if e["type"] == "status" and e["delegation_id"] == swap["delegation_id"]]
            self.assertEqual([(e["attempt"], e["step_index"], e["executor_id"]) for e in steps],
                             [(0, 0, one.id), (1, 0, two.id)])
        self.assertEqual([r["attempt"] for r in reports], [1, 1, 0])
        self.assertEqual([r["executor_id"] for r in reports], [two.id] * 3)
        self.assertIsNone(reports[0]["conversation_id"])
        self.assertEqual(reports[0]["model"], two.model)
        self.assertEqual(reports[1]["conversation_id"], "new-" + reports[1]["delegation_id"])
        self.assertEqual(reports[1]["model"], "actual-codex")
        for report, rating in zip(reports[1:], ("bien", "mal"), strict=True):
            self.assertTrue(self.store.rate_delegation(self.oid, report["delegation_id"], rating, "usuario"))
        outcomes = aptitude.outcomes_from_history(self.store.messages(self.oid))
        self.assertEqual([(o.executor_id, o.model, o.rating) for o in outcomes],
                         [(two.id, "actual-codex", "bien"), (two.id, "actual-codex", "mal")])

    async def test_a_failed_replacement_is_never_retried_after_quota_exhaustion(self) -> None:
        profile = team(CLAUDE, CODEX, quota_policy="auto", fallback_auto=False)
        one, two = profile.executors
        failures = asyncio.Barrier(2)
        attempts: list[str] = []

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            engine = turn.participant.engine
            attempts.append(engine)
            if engine == one.engine:
                await failures.wait()
            yield {"type": "error", "error_kind": "quota"}

        events = await self.collect(self.batch(profile, [one, one], child))
        self.assertCountEqual(attempts, [one.engine, one.engine, two.engine])
        self.assertEqual(self.exhausted, {one.engine, two.engine})
        self.assertEqual([e["status"] for e in events if e["type"] == "report"], ["not_done", "not_done"])

    async def test_without_replacement_quota_and_auth_still_exhaust_the_engine(self) -> None:
        profile = team(CLAUDE, CODEX, quota_policy="offer")
        barrier = asyncio.Barrier(2)

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            await barrier.wait()
            yield {"type": "error", "error_kind": "auth" if turn.participant.engine == "claude" else "quota"}

        events = await self.collect(self.batch(profile, profile.executors, child))
        self.assertEqual(self.exhausted, {"claude", "codex"})
        self.assertEqual([e["status"] for e in events if e["type"] == "report"], ["not_done", "not_done"])

    async def test_task_cap_serializes_same_engine_and_rechecks_budget_after_waiting(self) -> None:
        profile = team(CLAUDE, CLAUDE2, CODEX, quota_policy="offer", max_task_quota_percent=8)
        overlap_across_engines = asyncio.Barrier(2)
        finished: set[str] = set()
        attempts: list[str] = []

        async def budget(worker: Executor) -> str:
            return "Budget spent" if worker.engine == "claude" and "claude" in finished else ""

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            engine = turn.participant.engine
            attempts.append(engine)
            await overlap_across_engines.wait()
            finished.add(engine)
            yield {"type": "done", "response": "## Report\nStatus: done"}

        events = await self.collect(self.batch(profile, profile.executors, child, budget=budget))
        self.assertCountEqual(attempts, ["claude", "codex"])
        self.assertEqual([e["error_kind"] for e in events if e["type"] == "executor_error"], ["budget"])

    async def test_cancel_waits_for_children_to_close_before_removing_worktrees(self) -> None:
        profile = team(CLAUDE)
        cancel = asyncio.Event()
        started = asyncio.Barrier(3)
        closed: list[str] = []

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            yield {"type": "init", "conversation_id": turn.delegation_id}
            try:
                await started.wait()
                await asyncio.Future()
            finally:
                await asyncio.sleep(0)
                assert turn.workdir is not None
                self.assertTrue(Path(turn.workdir).is_dir())
                closed.append(turn.workdir)

        batch = self.batch(profile, profile.executors * 2, child, cancel_event=cancel)
        consumer = asyncio.create_task(self.collect(batch))
        await asyncio.wait_for(started.wait(), 4)
        cancel.set()
        events = await consumer
        self.assertCountEqual(closed, self.removed)
        self.assertEqual(len(closed), 2)
        self.assertTrue(all(not Path(folder).exists() for folder in closed))
        self.assertEqual([e["status"] for e in events if e["type"] == "report"], ["not_done", "not_done"])

    async def test_cancel_after_first_report_keeps_the_next_copy_as_a_patch(self) -> None:
        profile = team(CLAUDE)
        cancel = asyncio.Event()

        async def child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            assert turn.workdir is not None
            name = "file-0" if "Task 0" in turn.prompt else "file-1"
            (Path(turn.workdir) / name).write_text("executor change\n", encoding="utf-8")
            yield {"type": "done", "response": "## Report\nStatus: done"}

        reports = []
        async for event in self.batch(profile, profile.executors * 2, child, cancel_event=cancel):
            if event["type"] == "report":
                reports.append(event)
                cancel.set()
        self.assertEqual([r["applied"] for r in reports], [True, False])
        self.assertTrue((self.repo / "file-0").is_file())
        self.assertFalse((self.repo / "file-1").exists())
        saved = [m for m in self.store.messages(self.oid) if m["role"] == "report"][-1]
        patch = Path(saved["meta"]["patch"])
        self.assertEqual(patch.parent.name, "parches")
        self.assertIn("+++ b/file-1", patch.read_text(encoding="utf-8"))
        self.assertIn(str(patch), reports[-1]["text"])

    async def test_capped_batches_share_the_engine_window_and_refresh_its_quota(self) -> None:
        profile = team(CLAUDE, CODEX, quota_policy="offer", max_task_quota_percent=8)
        claude, codex = profile.executors
        first_started, release_first, codex_started = (asyncio.Event() for _ in range(3))
        readings: list[int] = []
        remaining = 100

        async def get_usage(_config: Any) -> list[dict[str, Any]]:
            readings.append(remaining)
            return [{"remaining_percent": remaining}]

        claude_adapter = mock.Mock(get_usage=get_usage)
        codex_adapter = mock.Mock()
        codex_adapter.capabilities.supports_quotas = False
        adapters = mock.Mock()
        adapters.get_adapter.side_effect = {"claude": claude_adapter, "codex": codex_adapter}.__getitem__
        usage = UsageService(ConfigManager(data_dir=self.root / "data"), adapters, mock.Mock(), set())
        fresh = partial(usage.quota_remaining, refresh=True)
        self.assertEqual(await usage.quota_remaining("claude", ""), 100)  # seed a fresh cache

        async def first(_turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            nonlocal remaining
            first_started.set()
            await release_first.wait()
            remaining = 0
            yield {"type": "done"}

        second_engines: list[str] = []

        async def second(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            second_engines.append(turn.participant.engine)
            if turn.participant.engine == "codex":
                codex_started.set()
            yield {"type": "done"}

        async with asyncio.TaskGroup() as jobs:
            jobs.create_task(self.collect(self.batch(profile, [claude], first,
                                                      quota_remaining=usage.quota_remaining, fresh_quota_remaining=fresh)))
            await asyncio.wait_for(first_started.wait(), 4)
            pending = jobs.create_task(self.collect(self.batch(profile, [claude, codex], second,
                                                                quota_remaining=usage.quota_remaining,
                                                                fresh_quota_remaining=fresh)))
            await asyncio.wait_for(codex_started.wait(), 4)
            self.assertEqual(second_engines, ["codex"])
            release_first.set()
        self.assertEqual(second_engines, ["codex"])
        self.assertEqual(readings, [100, 100, 0])
        self.assertEqual([e["error_kind"] for e in pending.result() if e["type"] == "executor_error"], ["quota"])

    async def test_capped_batch_waits_for_uncapped_attempts_in_other_batches(self) -> None:
        uncapped = team(CLAUDE, quota_policy="offer")
        capped = team(CLAUDE, CODEX, quota_policy="offer", max_task_quota_percent=8)
        claude, codex = capped.executors
        uncapped_started = [asyncio.Event(), asyncio.Event()]
        uncapped_release = [asyncio.Event(), asyncio.Event()]
        codex_started, capped_started, capped_release = (asyncio.Event() for _ in range(3))
        claude_reads: list[int] = []
        remaining = 100

        def uncapped_child(index: int) -> Any:
            async def child(_turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
                nonlocal remaining
                uncapped_started[index].set()
                await uncapped_release[index].wait()
                remaining -= 10
                yield {"type": "done"}

            return child

        async def quota(engine: str, _model: str) -> int | None:
            if engine == "claude":
                claude_reads.append(remaining)
                return remaining
            return None

        async def capped_child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            if turn.participant.engine == "claude":
                capped_started.set()
                await capped_release.wait()
            else:
                codex_started.set()
            yield {"type": "done"}

        async with asyncio.TaskGroup() as jobs:
            uncapped_jobs = [
                jobs.create_task(self.collect(self.batch(uncapped, [claude], uncapped_child(index))))
                for index in range(2)
            ]
            for started in uncapped_started:
                await asyncio.wait_for(started.wait(), 4)
            jobs.create_task(self.collect(self.batch(capped, [claude, codex], capped_child, fresh_quota_remaining=quota)))
            await asyncio.wait_for(codex_started.wait(), 4)
            self.assertEqual(claude_reads, [])
            uncapped_release[0].set()
            await uncapped_jobs[0]
            self.assertEqual(claude_reads, [])
            uncapped_release[1].set()
            await asyncio.wait_for(capped_started.wait(), 4)
            self.assertEqual(claude_reads, [80])

            # An uncapped attempt arriving during the measurement must also wait.
            uncapped_started[0].clear()
            codex_started.clear()

            async def late_child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
                started = uncapped_started[0] if turn.participant.engine == "claude" else codex_started
                started.set()
                yield {"type": "done"}

            jobs.create_task(self.collect(self.batch(uncapped, [claude, codex], late_child)))
            await asyncio.wait_for(codex_started.wait(), 4)
            self.assertFalse(uncapped_started[0].is_set())
            capped_release.set()
            await asyncio.wait_for(uncapped_started[0].wait(), 4)


class StopDuringPreparationTests(unittest.IsolatedAsyncioTestCase):
    background = False
    asyncSetUp = c64.StopOneTaskTests.asyncSetUp
    endpoint = c64.StopOneTaskTests.endpoint
    request = staticmethod(c64.StopOneTaskTests.request)
    turn = c64.StopOneTaskTests.turn
    stop = c64.StopOneTaskTests.stop

    async def test_stop_during_executor_preparation_prevents_engine_start(self) -> None:
        preparing, release = threading.Event(), threading.Event()
        start = RunJournal.start
        stream_prompt = self.engine.stream_prompt
        launched = []

        def pause_journal(journal: RunJournal, **kwargs: Any) -> str:
            if kwargs["kind"] == "orchestrator-executor":
                preparing.set()
                if not release.wait(5):
                    raise TimeoutError("executor setup did not resume")
            return start(journal, **kwargs)

        async def detect_launch(**kwargs: Any) -> AsyncIterator[dict[str, Any]]:
            if "crea el informe" in kwargs["prompt"] and "executor=" not in kwargs["ctx"].system_wrapper:
                launched.append(kwargs["prompt"])
                yield {"type": "done"}
                return
            async for event in stream_prompt(**kwargs):
                yield event

        with mock.patch.object(RunJournal, "start", pause_journal), mock.patch.object(self.engine, "stream_prompt", detect_launch):
            runner = asyncio.create_task(self.turn("encarga el informe"))
            try:
                self.assertTrue(await asyncio.to_thread(preparing.wait, 4))
                board = self.app.state.foreground_board
                oid = next(iter(board._teams))
                did = board.team(oid)[0]["delegation_id"]
                self.assertEqual(await self.stop(oid, did, "otro enfoque"), {"ok": True, "stopped": False})
            finally:
                release.set()
                events = await asyncio.wait_for(runner, 5)
        self.assertEqual(launched, [])
        stopped = next(e for e in events if e["type"] == "executor_error")
        self.assertTrue(stopped["stopped_by_owner"])
        self.assertEqual(stopped["stop_reason"], "otro enfoque")

    async def stop_during_patch_check(self, *, whole_batch: bool) -> None:
        c64.save_profile(self.cfg.data_dir / "orchestrator.json", team({"engine": "agy", "id": "agy-1"}, max_parallel=2))
        checked, release = threading.Event(), threading.Event()
        git = worktrees._git
        stream_prompt = self.engine.stream_prompt
        finished = asyncio.Event()

        def pause_after_check(cwd: Path, *args: str, **kwargs: Any) -> Any:
            result = git(cwd, *args, **kwargs)
            if cwd == self.project and args[:2] == ("apply", "--check") and b"informe.txt" in kwargs["stdin"]:
                checked.set()
                if not release.wait(5):
                    raise TimeoutError("patch check did not resume")
            return result

        async def finish_executor(**kwargs: Any) -> AsyncIterator[dict[str, Any]]:
            prompt = kwargs["prompt"]
            if "crea el informe" in prompt and "executor=" not in kwargs["ctx"].system_wrapper:
                (Path(kwargs["workdir"]) / "informe.txt").write_text("executor change", encoding="utf-8")
                yield {"type": "done", "response": "Done"}
                finished.set()
                return
            if "revisa el índice" in prompt and "executor=" not in kwargs["ctx"].system_wrapper:
                (Path(kwargs["workdir"]) / "indice.txt").write_text("other change", encoding="utf-8")
                yield {"type": "done", "response": "Done"}
                return
            async for event in stream_prompt(**kwargs):
                if prompt.endswith("encarga el informe"):
                    field = {"delta": "text", "done": "response"}.get(event["type"])
                    if field is not None:
                        _, _, block = event[field].partition("[[LORO:delegate")
                        event[field] = event[field].replace(
                            "Comprobación: make test\ncrea el informe", "Ámbito: informe.txt\ncrea el informe"
                        )
                        event[field] += "\n[[LORO:delegate" + block.replace(
                            "Comprobación: make test\ncrea el informe", "Ámbito: indice.txt\nrevisa el índice"
                        )
                yield event

        with mock.patch.object(worktrees, "_git", pause_after_check), mock.patch.object(
            self.engine, "stream_prompt", finish_executor,
        ):
            runner = asyncio.create_task(self.turn("encarga el informe"))
            try:
                self.assertTrue(await asyncio.to_thread(checked.wait, 30))  # generous: Git is slow on Windows under load
                self.assertTrue(finished.is_set())
                board = self.app.state.foreground_board
                oid = next(iter(board._teams))
                did = board.team(oid)[0]["delegation_id"]
                if whole_batch:
                    cancel = self.endpoint("/chat/cancel", "POST")
                    self.assertEqual(await cancel(conversation_id=oid), {"cancelled": True})
                else:
                    self.assertEqual(await self.stop(oid, did, "otro enfoque"), {"ok": True, "stopped": False})
            finally:
                release.set()
                events = await asyncio.wait_for(runner, 30)

        report = next(e for e in events if e["type"] == "report" and e["delegation_id"] == did)
        self.assertFalse(report["applied"])
        self.assertEqual(report["status"], "not_done")
        self.assertFalse((self.project / "informe.txt").exists())
        self.assertEqual((self.project / "indice.txt").exists(), not whole_batch)
        patch = self.cfg.data_dir / "orchestrations" / oid / "parches" / f"{did}.patch"
        self.assertIn("+++ b/informe.txt", patch.read_text(encoding="utf-8"))
        self.assertIn(str(patch), report["text"])
        if whole_batch:
            self.assertIn("lote", report["text"])
        else:
            self.assertTrue(report["stopped_by_owner"])
            self.assertIn("otro enfoque", report["text"])
            with self.assertRaises(HTTPException) as stopped:
                await self.stop(oid, did, "again")
            self.assertEqual(stopped.exception.status_code, 409)

    async def test_batch_cancel_after_git_checks_the_patch(self) -> None:
        await self.stop_during_patch_check(whole_batch=True)

    async def test_stop_one_task_after_git_checks_the_patch(self) -> None:
        await self.stop_during_patch_check(whole_batch=False)


class C37MessagesTests(RepoCase):
    def test_overlap_names_the_other_task_and_the_paths(self) -> None:
        flow = Flow(self.repo, self.trees)
        flow.run([("claude-1", "web", "interfaz", "Tarea uno"), ("claude-2", "web/static", "interfaz", "Tarea dos")],
                 team(CLAUDE, CLAUDE2))
        prompt = flow.principal_prompts[-1]
        self.assertIn("«Tarea uno»", prompt)
        self.assertIn("web/static", prompt)
        self.assertEqual(len(flow.timeline), 2)

    def test_overlapping_paths(self) -> None:
        self.assertEqual(worktrees.overlapping_paths(["web", "docs"], ["web/static", "server"]), ["web ↔ web/static"])
        self.assertEqual(worktrees.overlapping_paths(["./web/"], ["web"]), ["web"])
        self.assertEqual(worktrees.overlapping_paths(["web"], ["server"]), [])

    def test_undeclared_scope_says_so(self) -> None:
        flow = Flow(self.repo, self.trees)
        flow.run([("claude-1", "web", "interfaz", "Tarea uno"), ("claude-2", "", "interfaz", "Tarea dos")],
                 team(CLAUDE, CLAUDE2))
        self.assertIn("no declara su ámbito", flow.principal_prompts[-1])
        self.assertEqual(len(flow.timeline), 2)

    def test_missing_capability_names_executor_capability_and_where(self) -> None:
        profile = team(CLAUDE)
        request = Delegation(instruction="x", required_capabilities=["install_and_deploy"])  # never tested (C-55)
        picked, candidates, _ = asyncio.run(choose_executor(profile, request, "/tmp", None, {"claude"}, set()))
        self.assertIsNone(picked)
        rejection = candidates[0]["rejection"]
        self.assertIn("Instalar y desplegar", rejection)
        self.assertIn("sin comprobar", rejection)
        self.assertIn("Ajustes → Equipo → claude-1 → Puede hacer", rejection)
        self.assertEqual(candidates[0]["missing_capabilities"], ["install_and_deploy"])

    def test_the_user_and_principal_read_the_capability_problem(self) -> None:
        profile = team(CLAUDE)

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            if turn.prompt.startswith("Hazlo"):
                text = (f"[[LORO:delegate turn={turn.turn_id} executor=claude-1]]\nCapacidades: deploy\n"
                        "Compila\n[[/LORO]]")
            else:
                text = "Vale."
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": "c", "response": text}
        store = OrchestrationStore(self.trees.parent / "o.sqlite3")
        store.initialize()
        orch = store.create("t", str(self.repo), profile)

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="Hazlo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "claude"})]
        events = asyncio.run(go())
        unavailable = next(e for e in events if e["type"] == "executor_unavailable")
        self.assertIn("Instalar y desplegar", unavailable["message"])
        self.assertIn("Ajustes → Equipo → claude-1 → Puede hacer", unavailable["message"])


class C38ReportTests(unittest.TestCase):
    """C-38: a long report reaches the principal whole or cut in the middle with a clear mark."""

    LONG = "Empieza el informe del ejecutor. " + " ".join(f"palabra{i}" for i in range(3000)) + " y acaba aquí."

    def test_unstructured_report_keeps_its_start_and_end(self) -> None:
        text = parse_report(self.LONG, "abc123")
        self.assertTrue(text.startswith("Empieza el informe"))
        self.assertTrue(text.endswith("y acaba aquí."))
        self.assertIn("loro_read_report", text)
        self.assertIn("abc123", text)
        self.assertLessEqual(len(text), 6500)

    def test_english_report_format_is_understood(self) -> None:
        text = parse_report("chatter\n## Report\nChanges: one file\nCommands: make → ok\nPending: none\nRisks: none")
        self.assertIn("one file", text)
        self.assertNotIn("chatter", text)

    def test_long_sections_are_cut_in_the_middle(self) -> None:
        report = f"## Informe\nCambios: {self.LONG}\nComandos: —\nPendiente: —\nRiesgos: —"
        text = report_prompt(report, 1, 3, [], delegation_id="abc123")
        self.assertIn("Empieza el informe", text)
        self.assertIn("y acaba aquí.", text)
        self.assertIn("loro_read_report", text)

    def test_parallel_reports_are_not_cut_mid_word(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(Path(tmp))
            flow = Flow(repo, Path(tmp) / "trees", report=self.LONG)
            events = flow.run([("claude-1", "web", "interfaz", "Tarea uno"), ("claude-2", "server", "interfaz", "Tarea dos")],
                              team(CLAUDE, CLAUDE2))
            prompt = flow.principal_prompts[-1]
            self.assertEqual(prompt.count("Empieza el informe"), 2)
            self.assertEqual(prompt.count("y acaba aquí."), 2)
            self.assertIn("loro_read_report", prompt)
            self.assertLess(len(prompt), MAX_REPORT_TO_PRINCIPAL + 3000)
            stored = [m for m in flow.store.messages(flow.orch["id"]) if m["role"] == "report"]
            self.assertTrue(all(self.LONG in m["text"] for m in stored))
            self.assertEqual(len([e for e in events if e["type"] == "report"]), 2)


if __name__ == "__main__":
    unittest.main()
