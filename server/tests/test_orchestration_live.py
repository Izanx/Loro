"""ORQ-VISTA: the «Live» tab of an orchestration (CAP-26 map, CAP-8 home, CAP-9 task cards, team talk)."""

from __future__ import annotations

import asyncio
import re
import unittest
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from unittest import mock

import test_background_delegation as bg
from fastapi import FastAPI

from loro_api import prompt_queue, server
from loro_api.config import ConfigManager
from loro_api.orchestration_live import build_live
from loro_api.orchestrator import OrchestratorProfile, save_profile
from loro_api.team_board import TeamBoard

T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def at(minutes: float) -> str:
    return (T0 + timedelta(minutes=minutes)).isoformat()


def message(seq: int, role: str, text: str, minutes: float, **meta: Any) -> dict[str, Any]:
    return {"seq": seq, "role": role, "text": text, "created_at": at(minutes), "meta": meta}


PROFILE = {"principal": {"engine": "claude", "model": "opus"},
           "executors": [{"id": "codex-1", "engine": "codex", "model": "gpt-5"},
                         {"id": "claude-1", "engine": "claude", "model": "sonnet"}]}
ORCH = {"id": "o1", "title": "Login", "workdir": "/tmp/p"}


def history() -> list[dict[str, Any]]:
    return [
        message(1, "user", "Arregla el login", 0),
        message(2, "delegation", "Fix the login\nComprobación: make test", 1, delegation_id="d1", executor_id="codex-1",
                engine="codex", model="gpt-5", round=1, parallel=True, area="backend", scope=["src/"]),
        message(3, "delegation", "Write the docs", 1, delegation_id="d2", executor_id="claude-1", engine="claude",
                model="sonnet", round=1, parallel=True),
        message(4, "delegation", "Second task for codex", 1, delegation_id="d3", executor_id="codex-1",
                engine="codex", round=1, parallel=True, queued_after="d1"),
        message(5, "report", "Error: out of quota", 3, delegation_id="d2", executor_id="claude-1", engine="claude",
                failed=True, error_kind="quota", status="not_done"),
        message(6, "report", "Done.\nEstado: hecho", 5, delegation_id="d1", executor_id="codex-1", engine="codex",
                status="done", files=["src/a.py"], applied=True, commits=2, model="gpt-5.1",
                usage={"input_tokens": 100, "output_tokens": 20}),
        message(7, "scope_warning", "It touched outside its scope: b.py", 5, delegation_id="d1", executor_id="codex-1",
                files=["b.py"]),
        message(8, "principal", "¿Sigo con la documentación?", 6,
                questions=[{"question": "¿Sigo?", "options": ["Sí", "No"]}]),
    ]


class BuildLiveTests(unittest.TestCase):
    def test_done_means_reads_the_check_of_a_long_task_and_of_its_meta(self) -> None:
        """C-65: «Done means» said «No check was asked» when the check came through MCP: a long task was clipped
        before its «Comprobación:» line was read. Now it reads the delegation's meta, else the whole text."""
        long = "x" * 5000 + "\n\nComprobación: make test\nand make lint\nRestricciones: no tocar docs/"
        live = build_live(ORCH, PROFILE, [
            message(1, "user", "Haz cosas", 0),
            message(2, "delegation", long, 1, delegation_id="d1", executor_id="codex-1", engine="codex"),
            message(3, "delegation", "Short task", 1, delegation_id="d2", executor_id="claude-1", engine="claude",
                    verification="pytest -q", constraints="nada de main"),
        ], now=T0 + timedelta(minutes=2))
        tasks = {t["id"]: t for t in live["tasks"]}
        self.assertEqual((tasks["d1"]["verification"], tasks["d1"]["constraints"]),
                         ("make test\nand make lint", "no tocar docs/"))
        self.assertEqual((tasks["d2"]["verification"], tasks["d2"]["constraints"]), ("pytest -q", "nada de main"))

    def test_a_task_stopped_by_the_owner_says_so_with_its_reason(self) -> None:
        """C-64: «Stopped by you» with the reason in the timeline; its patch is kept."""
        live = build_live(ORCH, PROFILE, [
            message(1, "user", "Haz cosas", 0),
            message(2, "delegation", "Fix it", 1, delegation_id="d1", executor_id="codex-1", engine="codex"),
            message(3, "report", "El dueño detuvo este encargo: otro enfoque.", 4, delegation_id="d1",
                    executor_id="codex-1", engine="codex", failed=True, status="not_done", files=["a.py"],
                    patch="/tmp/d1.patch", stopped_by_owner=True, stop_reason="otro enfoque"),
        ], now=T0 + timedelta(minutes=5))
        task = live["tasks"][0]
        self.assertEqual((task["state"], task["stopped_by_owner"], task["stop_reason"]), ("stopped", True, "otro enfoque"))
        self.assertEqual([(e["kind"], e.get("detail")) for e in task["timeline"]],
                         [("created", None), ("stopped_by_owner", "otro enfoque"), ("patch_kept", "/tmp/d1.patch")])

    def test_a_task_whose_engine_ended_is_done_waiting_and_not_open(self) -> None:
        """Its report waits for the rest of the batch: it is not «running» (no stop button, no «no sign for»)."""
        rows = [{"delegation_id": "d1", "engine": "codex", "started_at": at(1), "step": "", "waiting": False,
                 "finished": True},
                {"delegation_id": "d2", "engine": "codex", "started_at": at(1), "step": "", "waiting": False}]
        live = build_live(ORCH, PROFILE, [
            message(1, "user", "Haz cosas", 0),
            message(2, "delegation", "One", 1, delegation_id="d1", executor_id="codex-1", engine="codex"),
            message(3, "delegation", "Two", 2, delegation_id="d2", executor_id="codex-1", engine="codex"),
        ], background=1, background_rows=rows, now=T0 + timedelta(minutes=3))
        self.assertEqual({t["id"]: t["state"] for t in live["tasks"]}, {"d1": "done_waiting", "d2": "running"})
        codex = next(p for p in live["participants"] if p["id"] == "codex-1")
        self.assertEqual(codex["task_ids"], ["d2"])

    def test_a_retired_executor_is_listed_only_while_it_has_an_open_task(self) -> None:
        done = build_live(ORCH, PROFILE, [
            message(1, "user", "x", 0),
            message(2, "delegation", "Old", 1, delegation_id="d9", executor_id="agy-1", engine="agy"),
            message(3, "report", "ok", 2, delegation_id="d9", executor_id="agy-1", engine="agy")],
            now=T0 + timedelta(minutes=3))
        self.assertEqual([(p["id"], p["listed"]) for p in done["participants"]][-1], ("agy-1", False))
        self.assertTrue(all(p["listed"] for p in done["participants"][:-1]))
        rows = [{"delegation_id": "d9", "engine": "agy", "started_at": at(1), "step": "", "waiting": False}]
        open_ = build_live(ORCH, PROFILE, [
            message(1, "user", "x", 0),
            message(2, "delegation", "Old", 1, delegation_id="d9", executor_id="agy-1", engine="agy")],
            background=1, background_rows=rows, now=T0 + timedelta(minutes=3))
        self.assertEqual(open_["participants"][-1]["listed"], True)

    def test_a_participant_with_several_running_tasks_lists_them_all(self) -> None:
        """C-63: «Right now» of an executor with several tasks at once lists every one, newest first."""
        rows = [{"delegation_id": did, "engine": "codex", "started_at": at(1), "step": "", "waiting": False}
                for did in ("d1", "d2")]
        live = build_live(ORCH, PROFILE, [
            message(1, "user", "Haz cosas", 0),
            message(2, "delegation", "One", 1, delegation_id="d1", executor_id="codex-1", engine="codex"),
            message(3, "delegation", "Two", 2, delegation_id="d2", executor_id="codex-1", engine="codex"),
        ], background=1, background_rows=rows, now=T0 + timedelta(minutes=3))
        codex = next(p for p in live["participants"] if p["id"] == "codex-1")
        self.assertEqual((codex["task_id"], codex["task_ids"]), ("d2", ["d2", "d1"]))

    def test_a_task_that_failed_is_already_failed_while_its_report_waits(self) -> None:
        rows = [{"delegation_id": "d1", "engine": "codex", "started_at": at(1), "last_signal_at": at(2),
                 "waiting": False, "finished": True, "failed": True},
                {"delegation_id": "d2", "engine": "claude", "started_at": at(1), "waiting": False}]
        live = build_live(ORCH, PROFILE, history()[:3], background=1, background_rows=rows,
                          now=T0 + timedelta(minutes=3))
        tasks = {t["id"]: t for t in live["tasks"]}
        self.assertEqual((tasks["d1"]["state"], tasks["d1"]["seconds"], tasks["d1"]["report"]), ("failed", 60, None))
        self.assertEqual(tasks["d2"]["state"], "running")

    def test_tasks_lanes_summary_and_home(self) -> None:
        live = build_live(ORCH, PROFILE, history(), background=1,
                          background_rows=[{"delegation_id": "d3", "engine": "codex", "started_at": at(5),
                                            "step": "Editando", "progress": "half way", "waiting": False,
                                            "last_signal_at": at(6), "stalled": False}],
                          notes=[{"delegation_id": "d3", "text": "half way", "at": at(5.5)}],
                          now=T0 + timedelta(minutes=7))
        tasks = {t["id"]: t for t in live["tasks"]}
        self.assertEqual({k: t["state"] for k, t in tasks.items()},
                         {"d1": "done", "d2": "failed", "d3": "running"})
        d1 = tasks["d1"]
        self.assertEqual((d1["title"], d1["model"], d1["report"]["files"], d1["report"]["commits"]),
                         ("Fix the login", "gpt-5.1", ["src/a.py"], 2))
        self.assertEqual([e["kind"] for e in d1["timeline"]],
                         ["created", "finished", "applied", "commits", "scope_warning"])
        self.assertEqual(d1["seconds"], 240)
        self.assertEqual((d1["verification"], tasks["d2"]["verification"]), ("make test", ""))
        d3 = tasks["d3"]
        self.assertEqual(d3["now"]["progress"], "half way")
        self.assertEqual(d3["notes"], [{"text": "half way", "at": T0.replace(minute=5, second=30).isoformat()}])
        self.assertEqual([e["kind"] for e in d3["timeline"]], ["created", "started"])  # it waited for d1

        lanes = {p["id"]: p for p in live["participants"]}
        self.assertEqual([p["id"] for p in live["participants"]], ["principal", "codex-1", "claude-1"])
        self.assertEqual([p["lane"] for p in live["participants"]], [0, 1, 2])
        self.assertEqual((lanes["codex-1"]["state"], lanes["codex-1"]["task_id"]), ("working", "d3"))
        self.assertEqual(lanes["claude-1"]["state"], "idle")
        self.assertEqual(lanes["principal"]["state"], "waiting_answer")  # its question is not answered

        summary = live["summary"]
        self.assertEqual((summary["tasks"], summary["done"], summary["failed"], summary["running"]), (3, 1, 1, 1))
        self.assertEqual(live["home"]["running"], ["d3"])
        self.assertEqual(live["home"]["closed"], ["d2", "d1"])
        self.assertEqual(live["state"], "background")
        self.assertEqual(live["questions"][0]["answer"], None)

        kinds = [(m["kind"], m["from"], m["to"]) for m in live["messages"]]
        self.assertEqual(kinds[:4], [("owner", "owner", "principal"), ("instruction", "principal", "codex-1"),
                                     ("instruction", "principal", "claude-1"), ("instruction", "principal", "codex-1")])
        self.assertIn(("failure", "claude-1", "principal"), kinds)
        self.assertIn(("note", "codex-1", "team"), kinds)
        self.assertEqual(kinds[-1], ("question", "principal", "owner"))
        note_at = [m["kind"] for m in live["messages"]].index("note")
        self.assertGreater(note_at, [m["kind"] for m in live["messages"]].index("report"))  # ordered by time

    def test_a_quota_failure_waits_while_its_reset_is_ahead_and_answers_close_questions(self) -> None:
        messages = [*history(), message(9, "user", "Sí", 8)]
        notice = {"engine": "claude", "orchestration_id": "o1", "conversation_id": "", "reset_at": at(60)}
        live = build_live(ORCH, PROFILE, messages, quota_notices=[notice], now=T0 + timedelta(minutes=9))
        tasks = {t["id"]: t for t in live["tasks"]}
        self.assertEqual((tasks["d2"]["state"], tasks["d2"]["reset_at"]), ("waiting_quota", at(60)))
        self.assertEqual(tasks["d3"]["state"], "stopped")  # nothing works on it any more and it never reported
        self.assertEqual(live["questions"][0]["answer"]["text"], "Sí")
        lanes = {p["id"]: p for p in live["participants"]}
        self.assertEqual(lanes["claude-1"]["state"], "waiting_quota")
        self.assertEqual(lanes["principal"]["state"], "waiting_quota")  # same engine, also out of quota
        self.assertEqual(live["home"]["planned"], ["d2"])
        late = build_live(ORCH, PROFILE, messages, quota_notices=[notice], now=T0 + timedelta(hours=2))
        self.assertEqual({t["id"]: t["state"] for t in late["tasks"]}["d2"], "failed")

    def test_an_executor_no_longer_in_the_profile_keeps_its_lane_and_long_texts_are_clipped(self) -> None:
        messages = [message(1, "user", "x", 0),
                    message(2, "delegation", "Old", 1, delegation_id="d9", executor_id="agy-1", engine="agy"),
                    message(3, "report", "y" * 5000, 2, delegation_id="d9", executor_id="agy-1", engine="agy")]
        live = build_live(ORCH, PROFILE, messages, now=T0 + timedelta(minutes=3))
        lane = live["participants"][-1]
        self.assertEqual((lane["id"], lane["removed"], lane["lane"]), ("agy-1", True, 3))
        report = live["tasks"][0]["report"]
        self.assertTrue(report["truncated"])
        self.assertLessEqual(len(report["text"]), 1200)

    def test_the_principal_waits_for_its_tasks_while_a_turn_runs(self) -> None:
        live = build_live(ORCH, PROFILE, history()[:2], running=True,
                          foreground_rows=[{"delegation_id": "d1", "engine": "codex", "started_at": at(1),
                                            "waiting": True}], now=T0 + timedelta(minutes=2))
        lanes = {p["id"]: p for p in live["participants"]}
        self.assertEqual(lanes["principal"]["state"], "waiting_tasks")
        self.assertEqual(lanes["codex-1"]["state"], "waiting_answer")
        self.assertEqual(live["tasks"][0]["state"], "waiting_answer")
        working = build_live(ORCH, PROFILE, history()[:1], running=True, principal_step="Leyendo", now=T0)
        self.assertEqual((working["participants"][0]["state"], working["participants"][0]["step"]),
                         ("working", "Leyendo"))

    def test_a_task_of_an_older_request_cut_short_is_not_working_now(self) -> None:
        # Seen by the owner on 2026-12-11: yesterday's task with no report showed «At work» while another ran.
        messages = [message(1, "user", "Ayer", 0),
                    message(2, "delegation", "Review Happy", 1, delegation_id="old", executor_id="claude-1",
                            engine="claude"),
                    message(3, "user", "Hoy", 60),
                    message(4, "delegation", "Fix the states", 61, delegation_id="new", executor_id="codex-1",
                            engine="codex")]
        live = build_live(ORCH, PROFILE, messages, background=1, now=T0 + timedelta(minutes=62))
        states = {t["id"]: t["state"] for t in live["tasks"]}
        self.assertEqual(states, {"old": "stopped", "new": "running"})
        lanes = {p["id"]: p["state"] for p in live["participants"]}
        self.assertNotEqual(lanes["claude-1"], "working")


    def test_a_task_queued_behind_its_executor_is_queued_until_it_starts(self) -> None:
        """FALLA 7a (pruebas web 2): the second task for the same executor has a board row from the start, and it
        showed «Running · 0 min» with «Stop» while it waited. The row is pending until `delegation_started`."""
        board = TeamBoard()
        board.apply("o1", {"type": "delegation", "delegation_id": "d1", "executor_id": "codex-1",
                           "instruction": "Fix the login"})
        board.apply("o1", {"type": "delegation", "delegation_id": "d3", "executor_id": "codex-1",
                           "instruction": "Second task for codex", "queued_after": "d1"})
        messages = [message(1, "user", "Arregla el login", 0), *history()[1:2], history()[3]]

        def live() -> dict[str, Any]:
            return build_live(ORCH, PROFILE, messages, background=1, background_rows=board.team("o1"),
                              now=T0 + timedelta(minutes=3))

        queued = {t["id"]: t for t in live()["tasks"]}
        self.assertEqual((queued["d1"]["state"], queued["d3"]["state"]), ("running", "queued"))
        self.assertEqual((queued["d3"]["after"], queued["d3"]["started_at"], queued["d3"]["seconds"]),
                         (["Fix the login"], None, 0))
        self.assertEqual([e["kind"] for e in queued["d3"]["timeline"]], ["created"])
        view = live()
        self.assertEqual((view["home"]["running"], view["home"]["planned"]), (["d1"], ["d3"]))
        self.assertEqual(board.team("o1")[1]["after"], ["Fix the login"])  # the chat card: «Waits for: …»

        self.assertTrue(board.apply("o1", {"type": "delegation_started", "agent_role": "executor",
                                           "executor_id": "codex-1", "delegation_id": "d3"}))
        self.assertFalse(board.team("o1")[1].get("pending"))
        self.assertEqual({t["id"]: t["state"] for t in live()["tasks"]}, {"d1": "running", "d3": "running"})


class TeamBoardNotesTests(unittest.TestCase):
    def test_notes_are_kept_even_without_a_row_and_the_event_name_is_chosen(self) -> None:
        told: list[dict[str, Any]] = []
        board = TeamBoard(announce=told.append, event="orchestration_live")
        self.assertFalse(board.progress("o1", "d1", "first note"))
        self.assertEqual([n["text"] for n in board.notes("o1")], ["first note"])
        board.apply("o1", {"type": "delegation", "delegation_id": "d1", "executor_id": "codex-1",
                           "instruction": "x"})
        self.assertEqual(told[-1]["type"], "orchestration_live")
        quiet = TeamBoard(keep_notes=False)
        quiet.progress("o1", "d1", "note")
        self.assertEqual(quiet.notes("o1"), [])

    def test_substitution_updates_only_the_matching_task_of_a_shared_executor(self) -> None:
        board = TeamBoard()
        for did in ("d1", "d2"):
            board.apply("o1", {"type": "delegation", "delegation_id": did, "executor_id": "codex-1",
                               "engine": "codex", "instruction": did})
        self.assertFalse(board.apply("o1", {"type": "delta", "executor_id": "codex-1",
                                           "agent_role": "executor", "text": "ambiguous"}))
        self.assertTrue(board.apply("o1", {"type": "substitution", "delegation_id": "d2", "agent_role": "executor",
                                          "executor_id": "claude-1", "to": "claude", "model": "sonnet"}))
        rows = {r["delegation_id"]: r for r in board.team("o1")}
        self.assertEqual((rows["d1"]["executor_id"], rows["d1"]["engine"]), ("codex-1", "codex"))
        self.assertEqual((rows["d2"]["executor_id"], rows["d2"]["engine"], rows["d2"]["model"]),
                         ("claude-1", "claude", "sonnet"))

    def test_substitution_keeps_steps_with_the_same_index_in_separate_attempts(self) -> None:
        board = TeamBoard()
        board.apply("o1", {"type": "delegation", "delegation_id": "d1", "executor_id": "codex-1", "engine": "codex"})
        step = {"type": "status", "state": "tool", "tool_name": "run_command", "step_index": 0,
                "agent_role": "executor", "delegation_id": "d1"}
        board.apply("o1", {**step, "step_state": "FAILED", "detail": "first"})
        swap = {"type": "substitution", "delegation_id": "d1", "agent_role": "executor",
                "executor_id": "claude-1", "to": "claude", "attempt": 1}
        board.apply("o1", swap)
        board.apply("o1", {**step, "attempt": 1, "detail": "second"})
        board.apply("o1", {**step, "attempt": 1, "step_state": "DONE"})
        messages = [message(1, "delegation", "Fix login", 0, delegation_id="d1"),
                    message(2, "error", "Switch executor", 1, **{**swap, "substitution": True})]
        live = build_live(ORCH, PROFILE, messages, foreground_rows=board.team("o1", activity=True), running=True)
        now = live["tasks"][0]["now"]
        self.assertEqual(now["attempt"], 1)
        self.assertEqual([(a["attempt"], a["index"], a["state"], a["detail"]) for a in now["activity"]],
                         [(0, 0, "failed", "first"), (1, 0, "done", "second")])

    def test_the_principal_step_is_a_label(self) -> None:
        board = TeamBoard()
        self.assertEqual(board.principal_step("o1"), "")
        self.assertTrue(board.principal_step("o1", "view_file"))
        board.principal_step("o1", "")
        self.assertEqual(board.principal_step("o1"), "")


class LiveEndpointTests(unittest.IsolatedAsyncioTestCase):
    """The endpoint over a real orchestration (the scripted team engine of the background tests)."""

    cfg: ConfigManager
    engine: bg.Team
    app: FastAPI

    asyncSetUp = cast("Callable[[LiveEndpointTests], Coroutine[Any, Any, None]]", bg.BackgroundDelegationTests.asyncSetUp)
    endpoint = cast("Callable[[LiveEndpointTests, str, str], Any]", bg.BackgroundDelegationTests.endpoint)
    turn = cast("Callable[[LiveEndpointTests, str], Awaitable[list[dict[str, Any]]]]", bg.BackgroundDelegationTests.turn)
    until = cast("Callable[[LiveEndpointTests, Callable[[], Awaitable[bool]]], Awaitable[None]]",
                 bg.BackgroundDelegationTests.until)

    async def live(self, oid: str) -> dict[str, Any]:
        return cast(dict[str, Any], await self.endpoint("/orchestrations/{orchestration_id}/live", "GET")(oid))

    async def test_a_background_task_runs_then_reports(self) -> None:
        done = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]
        oid = done["orchestration_id"]
        live = await self.live(oid)
        self.assertEqual(live["state"], "background")
        self.assertEqual([t["state"] for t in live["tasks"]], ["running"])
        self.assertEqual(live["participants"][1]["state"], "working")
        self.assertIn("instruction", [m["kind"] for m in live["messages"]])

        self.engine.executor_may_finish.set()

        async def reported() -> bool:
            view = await self.live(oid)
            return not view["background"] and view["state"] == "idle" and view["tasks"][0]["state"] == "done"

        await self.until(reported)
        view = await self.live(oid)
        self.assertEqual(view["summary"]["done"], 1)
        self.assertIn("report", [m["kind"] for m in view["messages"]])
        self.assertEqual(view["home"]["closed"], [view["tasks"][0]["id"]])

    async def test_a_foreground_turn_tells_the_live_tab(self) -> None:
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}}))
        self.engine.executor_may_finish.set()
        with mock.patch.object(prompt_queue.PromptQueue, "announce") as told:
            # The socket announcer was bound when the app was built: rebuild it with the patched one.
            self.app = server.create_app(cfg_mgr=self.cfg)
            events = await asyncio.wait_for(self.turn("encarga el informe"), 20)
        oid = events[-1]["orchestration_id"]
        kinds = [call.args[0].get("type") for call in told.call_args_list]
        self.assertIn("orchestration_live", kinds)
        view = await self.live(oid)
        self.assertEqual([t["state"] for t in view["tasks"]], ["done"])
        self.assertEqual(view["state"], "idle")
        self.assertEqual(self.app.state.foreground_board.team(oid), [])  # forgotten when the turn ends

    async def test_two_live_tasks_of_one_executor_overlap_and_the_third_stays_out(self) -> None:
        save_profile(self.cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"},
             "background": True, "max_parallel": 2}))
        engine = self.engine
        original = engine.stream_prompt
        started = asyncio.Barrier(3)
        executor_calls: list[str] = []
        self.addCleanup(engine.executor_may_finish.set)

        async def scripted_batch(**kwargs: Any) -> Any:
            prompt = kwargs["prompt"]
            turn = re.search(r"turn=([0-9a-f]{8,64})", kwargs["ctx"].system_wrapper)
            if prompt.endswith("encarga varios informes") and turn:
                head = f"[[LORO:delegate turn={turn.group(1)}]]"
                answer = "Los encargo.\n" + "\n".join(
                    f"{head}\nambito: {name}/\ncrea el informe {name}\n[[/LORO]]" for name in "abc"
                )
                yield {"type": "done", "conversation_id": "c-team", "response": answer}
                return
            if "crea el informe" in prompt:
                executor_calls.append(kwargs["workdir"])
                await started.wait()
                await engine.executor_may_finish.wait()
                yield {"type": "done", "response": "## Report\nStatus: done"}
                return
            async for ev in original(**kwargs):
                yield ev

        engine.stream_prompt = scripted_batch  # type: ignore[method-assign]
        done = (await asyncio.wait_for(self.turn("encarga varios informes"), 20))[-1]
        oid = done["orchestration_id"]
        await asyncio.wait_for(started.wait(), 10)
        live = await self.live(oid)
        self.assertEqual([task["state"] for task in live["tasks"]], ["running", "running"])
        self.assertEqual(len({task["executor_id"] for task in live["tasks"]}), 1)
        self.assertEqual((live["summary"]["running"], live["home"]["planned"]), (2, []))
        rows = self.app.state.team_board.team(oid)
        self.assertEqual([bool(r.get("pending")) for r in rows], [False, False])
        # While the two run, the third has not started: this is the moment to count (afterwards it may take a free slot).
        self.assertEqual(len(set(executor_calls)), 2)
        self.assertEqual(len(executor_calls), 2)

        engine.executor_may_finish.set()

        async def finished() -> bool:
            view = await self.live(oid)
            return not view["background"] and all(t["state"] == "done" for t in view["tasks"])

        await self.until(finished)

    async def test_an_unknown_orchestration_is_404(self) -> None:
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as caught:
            await self.live("nope")
        self.assertEqual(caught.exception.status_code, 404)

    async def test_a_clipped_line_of_the_team_reads_whole(self) -> None:
        """C-67: «Show more» of a line the live view clipped reads its whole text by `seq`."""
        from fastapi import HTTPException
        self.engine.executor_may_finish.set()
        oid = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]["orchestration_id"]
        from loro_api.orchestrator import OrchestrationStore
        store = OrchestrationStore(self.cfg.data_dir / "orchestrations.sqlite3")
        await asyncio.to_thread(store.add_message, oid, "report", "**Hecho.**\n" + "x" * 3000, {"delegation_id": "dz"})
        view = await self.live(oid)
        clipped = next(m for m in view["messages"] if m["truncated"])
        whole = await self.endpoint("/orchestrations/{orchestration_id}/messages/{seq}", "GET")(oid, clipped["seq"])
        self.assertEqual(whole["seq"], clipped["seq"])
        self.assertTrue(whole["text"].startswith("**Hecho.**"))
        self.assertEqual(len(whole["text"]), len("**Hecho.**\n") + 3000)
        with self.assertRaises(HTTPException) as caught:
            await self.endpoint("/orchestrations/{orchestration_id}/messages/{seq}", "GET")(oid, 99999)
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
