"""71: the cost of an orchestration in tokens and quota, and its budget by quota."""

import asyncio
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import test_background_delegation as bg
from fakes import ScriptedRegistry

from loro_api import i18n, orchestration_cost, server
from loro_api.orchestration_cost import (
    brief,
    build_cost,
    drop,
    orchestration_block,
    orchestration_block_text,
    quota_spent,
    reading,
    task_over_cap,
)
from loro_api.orchestration_live import build_live
from loro_api.orchestration_summary import ChildRunLog
from loro_api.orchestrator import (
    Delegation,
    Executor,
    OrchestratorProfile,
    Participant,
    choose_executor,
    save_profile,
)
from loro_api.usage_service import UsageService

T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def at(minutes: float) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


def q(percent: int, window: str = "5h", group: str = "Claude") -> dict[str, Any]:
    return {"percent": percent, "group": group, "window": window, "reset_at": ""}


def run(role: str, start: float, end: float, usage: dict[str, int] | None = None, *, did: str = "",
        engine: str = "claude", before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"role": role, "started_at": at(start), "ended_at": at(end), "usage": usage or {}, "delegation_id": did,
            "engine": engine, "model": "", "quota_before": before, "quota_after": after}


def message(role: str, minutes: float, **meta: Any) -> dict[str, Any]:
    return {"seq": int(minutes * 10), "role": role, "text": role, "created_at": at(minutes), "meta": meta}


MESSAGES = [
    message("user", 0),
    message("delegation", 1, delegation_id="d1", executor_id="claude-1", engine="claude"),
    message("delegation", 1, delegation_id="d2", executor_id="codex-1", engine="codex"),
    message("report", 5, delegation_id="d1", executor_id="claude-1", engine="claude",
            usage={"input_tokens": 999, "output_tokens": 1}),
    message("report", 6, delegation_id="d2", executor_id="codex-1", engine="codex", failed=True,
            error_kind="budget"),
]


class ReadingTests(unittest.TestCase):
    def test_reading_needs_a_percent(self) -> None:
        self.assertIsNone(reading({"available_percent": None, "limiting": None}))
        self.assertIsNone(reading(None))
        self.assertEqual(reading({"available_percent": 40, "limiting": {"group": "Claude", "window": "5h"}}),
                         {"percent": 40, "group": "Claude", "window": "5h", "reset_at": ""})

    def test_drop_only_compares_the_same_window_going_down(self) -> None:
        self.assertEqual(drop(q(80), q(70)), 10)
        self.assertEqual(drop(q(80), q(80)), 0)
        self.assertIsNone(drop(q(10), q(95)))  # it reset meanwhile: unknown
        self.assertIsNone(drop(q(80), q(70, window="7d")))
        self.assertIsNone(drop(None, q(70)))

    def test_task_cap(self) -> None:
        self.assertIsNone(task_over_cap(q(80), q(70), 0))  # off
        self.assertIsNone(task_over_cap(q(80), q(75), 10))
        self.assertEqual(task_over_cap(q(80), q(70), 10), 10)
        self.assertIsNone(task_over_cap(q(80), None, 10))


class QuotaSpentTests(unittest.TestCase):
    def test_overlapping_turns_of_one_window_count_once(self) -> None:
        runs = [run("executor", 0, 10, before=q(90), after=q(80)),
                run("executor", 5, 12, before=q(85), after=q(78)),  # overlaps: one stretch 90 → 78
                run("executor", 20, 25, before=q(70), after=q(65)),  # 78 → 70 is someone else's, not counted
                run("executor", 0, 5, engine="codex", before=q(50, "week", "Codex"), after=q(48, "week", "Codex"))]
        spent = {item["engine"]: item["percent"] for item in quota_spent(runs)}
        self.assertEqual(spent, {"claude": 17, "codex": 2})

    def test_a_reset_or_missing_reading_is_left_out(self) -> None:
        runs = [run("executor", 0, 10, before=q(5), after=q(100)), run("executor", 11, 12, before=q(90))]
        self.assertEqual(quota_spent(runs), [])


class BuildCostTests(unittest.TestCase):
    def test_tokens_per_executor_principal_task_and_review(self) -> None:
        runs = [run("principal", 0, 1, {"input_tokens": 100, "output_tokens": 10}, before=q(90), after=q(89)),
                run("executor", 1, 5, {"input_tokens": 50, "output_tokens": 5}, did="d1", before=q(89), after=q(80)),
                run("executor", 1, 6, {"input_tokens": 30, "output_tokens": 3}, did="d2", engine="codex"),
                run("executor", 7, 8, {"input_tokens": 7, "output_tokens": 0})]  # the final review
        cost = build_cost(MESSAGES, runs, {"max_orchestration_quota_percent": 5, "max_task_quota_percent": 8})
        self.assertEqual((cost["tokens"], cost["principal"]["tokens"], cost["other_tokens"]), (205, 110, 7))
        executors = {row["id"]: row for row in cost["executors"]}
        self.assertEqual((executors["claude-1"]["tokens"], executors["codex-1"]["tokens"]), (55, 33))
        self.assertEqual(executors["claude-1"]["quota"][0]["percent"], 9)
        self.assertEqual(cost["tasks"]["d1"]["tokens"], 55)  # the run log wins over the report's usage
        self.assertTrue(cost["tasks"]["d2"]["stopped_by_budget"])
        self.assertEqual(cost["quota"], [{"engine": "claude", "group": "Claude", "window": "5h", "percent": 10}])
        self.assertEqual(cost["budget"]["reached"][0]["percent"], 10)
        self.assertEqual(cost["budget"]["task_cap_percent"], 8)
        self.assertTrue(cost["approximate"])
        row = brief(cost)
        self.assertEqual((row["tokens"], row["principal_tokens"]), (205, 110))
        self.assertNotIn("tasks", row)

    def test_older_orchestrations_use_what_the_messages_kept(self) -> None:
        cost = build_cost(MESSAGES, [])
        self.assertEqual(cost["tokens"], 1000)
        self.assertEqual(cost["tasks"]["d1"]["tokens"], 1000)
        self.assertEqual(cost["principal"]["tokens"], 0)
        self.assertEqual(cost["quota"], [])
        self.assertEqual(cost["budget"], {"task_cap_percent": 0, "orchestration_cap_percent": 0, "reached": []})


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    def test_orchestration_block(self) -> None:
        runs = [run("executor", 0, 5, did="d1", before=q(90), after=q(70))]
        self.assertIsNone(orchestration_block(runs, 0, "claude"))
        self.assertIsNone(orchestration_block(runs, 25, "claude"))
        self.assertIsNone(orchestration_block(runs, 10, "codex"))
        item = orchestration_block(runs, 20, "claude")
        assert item is not None
        i18n.set_language("es")
        self.assertIn("20%", orchestration_block_text(item, 20))

    async def test_an_executor_over_its_budget_is_a_quota_block(self) -> None:
        profile = OrchestratorProfile(principal=Participant("claude", mode="auto"), executors=[
            Executor(engine="claude", model="sonnet", id="claude-1", aptitudes={"backend": 4}, mode="auto"),
            Executor(engine="codex", model="gpt-5", id="codex-1", aptitudes={"backend": 4}, mode="auto")])
        request = Delegation(instruction="x", reason="t", writes=True, difficulty="baja", area="backend",
                             executor_id="claude-1")

        async def budget(worker: Executor) -> str:
            return "spent" if worker.engine == "claude" else ""

        worker, candidates, _ = await choose_executor(profile, request, "/tmp/x", None, {"claude", "codex"}, set(),
                                                      budget=budget)
        assert worker is not None
        self.assertEqual(worker.id, "codex-1")
        blocked = next(c for c in candidates if c["id"] == "claude-1")
        self.assertEqual((blocked["rejection"], blocked["quota_block"]), ("spent", True))

    def test_profile_caps_default_to_off_and_are_validated(self) -> None:
        profile = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}})
        self.assertEqual((profile.max_task_quota_percent, profile.max_orchestration_quota_percent), (0, 0))
        off = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "max_task_quota_percent": 0,
                                             "max_orchestration_quota_percent": 0})
        self.assertEqual((off.max_task_quota_percent, off.max_orchestration_quota_percent), (0, 0))
        again = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "max_task_quota_percent": 15,
                                               "max_orchestration_quota_percent": 40})
        self.assertEqual(OrchestratorProfile.from_dict(again.as_dict()).max_orchestration_quota_percent, 40)
        with self.assertRaises(ValueError):
            OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "max_task_quota_percent": 120})


class RunLogTests(unittest.TestCase):
    def test_an_old_table_gets_the_new_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "orchestrations.sqlite3"
            conn = sqlite3.connect(path)
            conn.execute("""CREATE TABLE orchestration_child_runs (orchestration_id TEXT NOT NULL, role TEXT NOT NULL,
                            started_at TEXT NOT NULL, ended_at TEXT NOT NULL, usage_json TEXT NOT NULL DEFAULT '{}')""")
            conn.execute("INSERT INTO orchestration_child_runs VALUES ('o1', 'principal', ?, ?, '{}')", (at(0), at(1)))
            conn.commit()
            conn.close()
            log = ChildRunLog(path)
            row = log.record("o1", "executor", at(2), {"input_tokens": 3}, at(3), delegation_id="d1", engine="codex",
                             model="gpt-5", quota_before=q(50))
            log.set_quota_after(row, q(45))
            old, new = log.runs("o1")
            self.assertEqual((old["delegation_id"], old["quota_before"], old["quota_after"]), ("", None, None))
            self.assertEqual((new["delegation_id"], new["engine"], new["quota_after"]["percent"]), ("d1", "codex", 45))
            self.assertEqual(ChildRunLog(path).runs("o1")[1]["quota_before"]["percent"], 50)  # a second log is fine


class LiveViewTests(unittest.TestCase):
    def test_the_live_view_carries_the_cost_and_each_task_its_part(self) -> None:
        profile = {"principal": {"engine": "claude"},
                   "executors": [{"id": "claude-1", "engine": "claude"}, {"id": "codex-1", "engine": "codex"}]}
        live = build_live({"id": "o1", "title": "t", "workdir": "/tmp"}, profile, MESSAGES,
                          runs=[run("executor", 1, 5, {"input_tokens": 50}, did="d1", before=q(80), after=q(75))],
                          now=T0 + timedelta(minutes=10))
        self.assertEqual(live["cost"]["tokens"], 50)
        self.assertNotIn("tasks", live["cost"])
        tasks = {task["id"]: task for task in live["tasks"]}
        self.assertEqual(tasks["d1"]["cost"]["quota"][0]["percent"], 5)
        self.assertTrue(tasks["d2"]["cost"]["stopped_by_budget"])


class SpendingTeam(bg.Team):
    """The executor spends quota as it works: the reading drops 20 points after its first step."""

    def __init__(self) -> None:
        super().__init__()
        self.percent = 90
        self.executor_closed = False

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx, prompt = kwargs["ctx"], kwargs["prompt"]
        if not ("crea el informe" in prompt and "executor=" not in ctx.system_wrapper):
            async for ev in super().stream_prompt(**kwargs):
                yield ev
            return
        try:
            yield {"type": "init", "conversation_id": "c-exec"}
            for step in range(20):
                self.percent = 70 if step else 90
                yield {"type": "status", "state": "tool", "tool_name": "view_file", "step_state": "DONE"}
                await asyncio.sleep(0.01)  # Simulate time passing while the executor spends quota.
            yield {"type": "done", "conversation_id": "c-exec", "response": "Hecho"}
        finally:
            self.executor_closed = True


class TaskCapEndToEndTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = bg.BackgroundDelegationTests.asyncSetUp
    until = bg.BackgroundDelegationTests.until
    endpoint = bg.BackgroundDelegationTests.endpoint
    turn = bg.BackgroundDelegationTests.turn

    async def test_a_task_over_its_cap_is_stopped_and_the_cost_says_so(self) -> None:
        self.engine = SpendingTeam()
        engine = self.engine
        with mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(engine)):
            self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}, "max_task_quota_percent": 10}))

        def counting(_self: Any, _engine: str, _model: str) -> dict[str, Any]:
            return {"available_percent": engine.percent, "limiting": {"group": "Gemini", "window": "5h"}}

        with mock.patch.object(UsageService, "cached_counting", counting), \
                mock.patch.object(orchestration_cost, "BUDGET_CHECK_SECONDS", 0), \
                mock.patch.object(UsageService, "quota_remaining", mock.AsyncMock(return_value=None)):
            events = await asyncio.wait_for(self.turn("encarga el informe"), 20)
            oid = events[-1]["orchestration_id"]
            log = ChildRunLog(self.cfg.data_dir / "orchestrations.sqlite3")

            async def executor_quota_saved() -> bool:
                runs = await asyncio.to_thread(log.runs, oid)
                return any(run["role"] == "executor" and run["quota_after"] for run in runs)

            async with asyncio.timeout(1):
                await self.until(executor_quota_saved)
        failed = next(e for e in events if e["type"] == "executor_error")
        self.assertEqual(failed["error_kind"], "budget")
        self.assertTrue(engine.executor_closed)
        live = await self.endpoint("/orchestrations/{orchestration_id}/live", "GET")(oid)
        [task] = live["tasks"]
        self.assertTrue(task["cost"]["stopped_by_budget"])
        self.assertEqual(task["cost"]["quota"][0]["percent"], 20)
        self.assertEqual(live["cost"]["budget"]["task_cap_percent"], 10)
        activity = await self.endpoint("/activity", "GET")()
        rows = [row for row in activity["items"] if row.get("cost")]
        self.assertTrue(rows)
        self.assertEqual(rows[0]["cost"]["quota"][0]["engine"], "agy")


if __name__ == "__main__":
    unittest.main()
