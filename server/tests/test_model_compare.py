"""Block 11: comparing models with the owner's own tasks."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any

from loro_api import model_compare
from loro_api.config import AutomationSettings
from loro_api.model_compare import ComparisonStore, ModelComparer, Replay, Side
from loro_api.team_history import TeamHistory

CHECKS = [{"name": "test", "command": "pytest -q"}, {"name": "lint", "command": "ruff check ."}]


def case(case_id: str, *, ran: list[tuple[str, bool]] | None = None, outcome: str = "unknown",
         at: str = "2026-12-20T10:00", engine: str = "codex", model: str = "") -> dict[str, Any]:
    records = [{"command": cmd, "ok": ok, "declared": True} for cmd, ok in (ran or [])]
    return {"id": case_id, "prompt": f"do {case_id}", "commands": json.dumps(records), "outcome": outcome,
            "created_at": at, "before_commit": "b" + case_id, "after_commit": "a" + case_id, "engine": engine,
            "model": model}


def run(side: str, case_id: str, ok: bool, rep: int = 1) -> dict[str, Any]:
    return {"side": side, "case": case_id, "ok": ok, "repetition": rep, "seconds": 60, "tokens": 100}


SIDES = [{"key": "codex:new", "engine": "codex", "model": "new", "label": "Codex · new"},
         {"key": "codex:", "engine": "codex", "model": "", "label": "Codex · default"}]


class ChoosingCases(unittest.TestCase):
    def test_the_acceptance_check_is_what_the_original_ran_and_passed(self) -> None:
        found = model_compare.acceptance(case("1", ran=[("cd x && pytest -q", True), ("ruff check .", False)]), CHECKS)
        self.assertEqual([c["name"] for c in found], ["test"])

    def test_cases_without_a_check_or_thrown_away_are_left_out_and_counted(self) -> None:
        cases = [case("1", ran=[("pytest -q", True)], at="2026-12-21"), case("2", at="2026-12-22"),
                 case("3", ran=[("pytest -q", True)], outcome="rejected", at="2026-12-23"),
                 case("4", ran=[("pytest -q", True)], at="2026-12-19")]
        chosen, left_out = model_compare.choose(cases, CHECKS, 1)
        self.assertEqual([c["id"] for c in chosen], ["1"])  # the newest one with a check
        self.assertEqual(left_out, 2)

    def test_the_rehearsal_says_not_to_commit(self) -> None:
        text = model_compare.replay_prompt(case("1"))
        self.assertIn("do 1", text)
        self.assertIn("push", text)


class Verdict(unittest.TestCase):
    def report(self, runs: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
        return {"sides": SIDES, "runs": runs, "calibration": False, "stopped": "", "cases": [{"id": "1"}], **extra}

    def test_a_clean_win(self) -> None:
        v = model_compare.verdict(self.report([run("codex:new", "1", True), run("codex:", "1", False),
                                               run("codex:new", "1", True, 2), run("codex:", "1", False, 2)]))
        self.assertEqual((v["conclusion"], v["winner"], v["stable"]), ("wins", "codex:new", True))
        self.assertEqual(v["figures"]["codex:new"]["passed"], 2)
        self.assertEqual(v["figures"]["codex:new"]["minutes_each"], 1.0)

    def test_repetitions_that_disagree_make_it_only_orientative(self) -> None:
        v = model_compare.verdict(self.report([run("codex:new", "1", True), run("codex:", "1", False),
                                               run("codex:new", "1", False, 2), run("codex:", "1", False, 2)]))
        self.assertEqual((v["conclusion"], v["winner"]), ("orientative", ""))

    def test_calibration_concludes_nothing(self) -> None:
        v = model_compare.verdict(self.report([run("codex:new", "1", True), run("codex:", "1", False)], calibration=True))
        self.assertEqual(v["conclusion"], "calibration")
        self.assertIn("1.0", model_compare.headline({**self.report([]), "verdict": v}))

    def test_tie_stopped_and_nothing(self) -> None:
        tie = model_compare.verdict(self.report([run("codex:new", "1", True), run("codex:", "1", True)]))
        self.assertEqual(tie["conclusion"], "tie")
        stopped = model_compare.verdict(self.report([run("codex:new", "1", True)], stopped="quota"))
        self.assertEqual(stopped["conclusion"], "stopped")
        self.assertEqual(model_compare.verdict(self.report([]))["conclusion"], "nothing")

    def test_the_proposal_names_the_posts_with_the_losing_model(self) -> None:
        report = self.report([run("codex:new", "1", True), run("codex:", "1", False)])
        report["verdict"] = model_compare.verdict(report)
        posts = [{"id": "p1", "name": "Guard", "engine": "codex", "model": ""},
                 {"id": "p2", "name": "Other", "engine": "codex", "model": "o3"},
                 {"id": "t1", "name": "", "engine": "codex", "model": ""}]  # a plain task is not a post
        proposal = model_compare.proposal_for(report, posts)
        assert proposal is not None
        self.assertEqual(([p["id"] for p in proposal["posts"]], proposal["model"]), (["p1"], "new"))
        report["verdict"]["conclusion"] = "orientative"
        self.assertIsNone(model_compare.proposal_for(report, posts))


class Store(unittest.TestCase):
    def test_new_models_only_after_the_first_reading(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = ComparisonStore(Path(folder) / "c.json")
            self.assertEqual(store.learn("codex", {"a", "b"}), [])
            self.assertEqual(store.learn("codex", {"a", "b", "c"}), ["c"])
            self.assertEqual(store.learn("codex", {"a", "b", "c"}), [])
            self.assertEqual(store.take_pending()["model"], "c")  # type: ignore[index]
            self.assertIsNone(store.take_pending())

    def test_the_history_counts_what_was_measured(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            history = TeamHistory(Path(folder) / "h.json")
            history.measured("p1", "new", 3, 4)
            history.measured("p1", "new", 1, 2)
            stats = history.of("p1")["models"]["new"]
            self.assertEqual((stats["compared"], stats["compared_passed"], stats["runs"]), (6, 4, 0))


class Comparer(unittest.IsolatedAsyncioTestCase):
    def make(self, folder: str, *, outcomes: dict[str, bool] | None = None, quota: int | None = 90,
             reference_ok: bool = True, enabled: bool = True) -> tuple[ModelComparer, list[dict[str, Any]]]:
        rows = [case(str(i), ran=[("pytest -q", True)], at=f"2026-12-2{i}") for i in range(1, 6)]
        rows.append(case("9"))  # no check
        told: list[dict[str, Any]] = []
        outcomes = outcomes or {}

        async def replay(c: dict[str, Any], side: Side, project: str, checks: list[dict[str, str]]) -> Replay:
            self.assertEqual([x["name"] for x in checks], ["test"])
            return Replay(ok=outcomes.get(side.key(), True), files=1, seconds=30)

        async def reference(c: dict[str, Any], project: str, checks: list[dict[str, str]]) -> bool:
            return reference_ok

        async def quota_remaining(engine: str, model: str) -> int | None:
            return quota

        async def finished(report: dict[str, Any]) -> None:
            told.append(report)

        async def list_models(engine: str) -> set[str]:
            return {"default", "new"}

        comparer = ModelComparer(
            store=ComparisonStore(Path(folder) / "c.json"), cases=lambda p: rows, projects=lambda: ["/p"],
            checks=lambda p: CHECKS, replay=replay, reference=reference, quota_remaining=quota_remaining,
            label=lambda s: s.key(), finished=finished, enabled=lambda: enabled, settings=AutomationSettings,
            list_models=list_models,
            live_engines=lambda: ["codex"], model_in_use=lambda e: "")
        return comparer, told

    async def finish(self, comparer: ModelComparer) -> None:
        assert comparer._task is not None
        await comparer._task

    async def test_the_first_one_is_a_calibration_and_the_second_compares(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            comparer, told = self.make(folder, outcomes={"codex:old": False})
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 4)
            await self.finish(comparer)
            first = told[-1]
            self.assertTrue(first["calibration"])
            self.assertEqual(len(first["cases"]), model_compare.CALIBRATION_CASES)
            self.assertEqual(len(first["runs"]), model_compare.CALIBRATION_CASES * 2 * model_compare.REPETITIONS)
            self.assertEqual(first["left_out"], 1)
            self.assertEqual(first["verdict"]["conclusion"], "calibration")
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 3)
            await self.finish(comparer)
            second = told[-1]
            self.assertEqual((second["verdict"]["conclusion"], second["verdict"]["winner"]), ("wins", "codex:new"))
            self.assertEqual(len(second["cases"]), 3)
            self.assertEqual(len(comparer.store.reports()), 2)
            self.assertIsNone(comparer.running)

    async def test_cases_that_do_not_pass_on_the_original_are_counted_apart(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            comparer, told = self.make(folder, reference_ok=False)
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 2)
            await self.finish(comparer)
            self.assertEqual((told[-1]["not_reproducible"], told[-1]["runs"]), (5, []))
            self.assertEqual(told[-1]["verdict"]["conclusion"], "nothing")
            self.assertFalse(comparer.store.calibrated())  # nothing ran: the next one calibrates again

    async def test_little_quota_stops_it_and_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            comparer, told = self.make(folder, quota=10)
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 2)
            await self.finish(comparer)
            self.assertIn("codex:new", told[-1]["stopped"])
            self.assertEqual(told[-1]["verdict"]["conclusion"], "stopped")

    async def test_one_at_a_time_and_two_different_models(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            comparer, _ = self.make(folder)
            with self.assertRaises(ValueError):
                comparer.start("/p", Side("codex", "x"), Side("codex", "x"), 2)
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 2)
            with self.assertRaises(ValueError):
                comparer.start("/p", Side("codex", "a"), Side("codex", "b"), 2)
            self.assertTrue(comparer.stop())
            await self.finish(comparer)

    async def test_stop_during_the_last_replay_ends_it_and_names_no_winner(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            comparer, told = self.make(folder)
            comparer.store.set_calibrated()
            aborted: list[bool] = []
            gate = asyncio.Event()
            total = 2 * 2 * model_compare.REPETITIONS
            calls = {"n": 0}
            plain = comparer.replay

            async def replay(c: dict[str, Any], side: Side, project: str, checks: list[dict[str, str]]) -> Replay:
                calls["n"] += 1
                if calls["n"] == total:  # the very last one: «Stop» comes while it runs
                    comparer.stop()
                    await gate.wait()  # until `abort` ends its engine turn
                return await plain(c, side, project, checks)

            async def abort() -> None:
                aborted.append(True)
                gate.set()

            comparer.replay, comparer.abort = replay, abort
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 2)
            await self.finish(comparer)
            self.assertEqual(aborted, [True], "the running replay is told to stop")
            self.assertEqual(told[-1]["verdict"]["conclusion"], "stopped")
            self.assertEqual(len(told[-1]["runs"]), total - 1, "the replay stopped halfway does not count")

    async def test_a_report_that_cannot_be_saved_does_not_leave_it_taken(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            comparer, told = self.make(folder)
            comparer.store.set_calibrated()
            saves = {"n": 0}
            real = comparer.store.save

            def save(report: dict[str, Any]) -> None:
                saves["n"] += 1
                if report.get("ended"):
                    raise OSError(28, "No space left on device")
                real(report)

            comparer.store.save = save  # type: ignore[method-assign]
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 2)
            await self.finish(comparer)
            self.assertIsNone(comparer.running, "the next comparison may start")
            self.assertTrue(told, "the end is still told")
            comparer.start("/p", Side("codex", "new"), Side("codex", "old"), 2)
            await self.finish(comparer)

    async def test_a_new_model_is_compared_at_night_only_when_switched_on(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            off, _ = self.make(folder, enabled=False)
            await off.watch(10**6, datetime(2026, 12, 22, 3))
            self.assertEqual(off.store.known(), {})  # off: not even the lists are read
        with tempfile.TemporaryDirectory() as folder:
            comparer, told = self.make(folder)
            comparer.store.learn("codex", {"default"})  # it knew only the default
            await comparer.watch(10**6, datetime(2026, 12, 22, 14))  # day: found, waits for the night
            self.assertEqual([p["model"] for p in comparer.store.pending()], ["new"])
            self.assertIsNone(comparer.running)
            await comparer.watch(10**6 + 60, datetime(2026, 12, 22, 3))
            await self.finish(comparer)
            self.assertEqual(told[-1]["origin"], "new_model")
            self.assertEqual(told[-1]["sides"][0]["key"], "codex:new")
            self.assertEqual(comparer.store.pending(), [])


if __name__ == "__main__":
    unittest.main()
