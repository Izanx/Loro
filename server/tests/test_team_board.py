"""64: what each executor working in the background is doing, live, for the clients and the principal."""

import asyncio
import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import wait_until
from fakes import ScriptedRegistry
from starlette.requests import Request
from test_background_delegation import Team

from loro_api import i18n, server, team_board
from loro_api.config import ConfigManager
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.orchestrator import OrchestratorProfile, save_profile
from loro_api.team_board import TeamBoard


def delegation(did: str = "d1", executor: str = "codex-1") -> dict[str, Any]:
    return {"type": "delegation", "delegation_id": did, "executor_id": executor, "engine": "codex", "model": "gpt",
            "instruction": "Fix the login\n\nDetails that do not belong in the title"}


class TeamBoardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")
        self.told: list[dict[str, Any]] = []
        self.board = TeamBoard(announce=self.told.append)

    def test_a_task_lives_from_its_delegation_to_its_report(self) -> None:
        self.board.apply("o1", delegation())
        row = self.board.team("o1")[0]
        self.assertEqual((row["executor_id"], row["engine"], row["title"], row["step"], row["waiting"]),
                         ("codex-1", "codex", "Fix the login", "", False))
        i18n.set_language("en")
        self.board.apply("o1", {"type": "status", "state": "tool", "tool_name": "run_command",
                                "agent_role": "executor", "delegation_id": "d1"})
        self.assertEqual(self.board.team("o1")[0]["step"], "Running")
        i18n.set_language("es")
        self.assertEqual(self.board.team("o1")[0]["step"], "Ejecutando")  # built when read, in each language
        self.board.apply("o1", {"type": "permission_request", "agent_role": "executor", "delegation_id": "d1"})
        self.assertTrue(self.board.team("o1")[0]["waiting"])
        self.board.apply("o1", {"type": "permission_resolved", "agent_role": "executor", "delegation_id": "d1"})
        self.assertFalse(self.board.team("o1")[0]["waiting"])
        self.assertTrue(self.board.progress("o1", "d1", "tests half way"))
        self.assertEqual(self.board.team("o1")[0]["progress"], "tests half way")
        self.board.apply("o1", {"type": "report", "delegation_id": "d1"})
        self.assertEqual(self.board.team("o1"), [])

    def test_c77_a_task_stopped_or_cut_by_its_cap_leaves_the_board_at_once(self) -> None:
        self.board.apply("o1", delegation("d1", "codex-1"))
        self.board.apply("o1", delegation("d2", "claude-1"))
        # A failure that may be replaced (quota) keeps the row: a substitute continues the same task.
        self.board.apply("o1", {"type": "executor_error", "error_kind": "quota", "agent_role": "executor", "delegation_id": "d1"})
        self.assertEqual({row["delegation_id"] for row in self.board.team("o1")}, {"d1", "d2"})
        self.board.apply("o1", {"type": "executor_error", "error_kind": "budget", "agent_role": "executor", "delegation_id": "d1"})
        self.assertEqual([row["delegation_id"] for row in self.board.team("o1")], ["d2"])
        self.board.apply("o1", {"type": "executor_error", "stopped_by_owner": True, "agent_role": "executor", "delegation_id": "d2"})
        self.assertEqual(self.board.team("o1"), [])

    def test_events_without_a_task_id_find_it_by_executor_or_as_the_only_one(self) -> None:
        self.board.apply("o1", delegation("d1", "codex-1"))
        self.board.apply("o1", {"type": "status", "state": "tool", "tool_name": "view_file", "agent_role": "executor"})
        self.board.apply("o1", delegation("d2", "claude-1"))
        self.board.apply("o1", {"type": "status", "state": "tool", "tool_name": "edit_file", "agent_role": "executor",
                                "executor_id": "claude-1"})
        steps = {r["delegation_id"]: r["step"] for r in self.board.team("o1")}
        self.assertEqual(steps, {"d1": "Leyendo", "d2": "Editando"})

    def test_other_orchestrations_and_principal_events_do_not_mix(self) -> None:
        self.board.apply("o1", delegation())
        self.assertFalse(self.board.apply("o2", {"type": "status", "state": "tool", "tool_name": "x",
                                                 "agent_role": "executor", "delegation_id": "d1"}))
        self.assertFalse(self.board.apply("o1", {"type": "status", "state": "tool", "tool_name": "x"}))  # principal
        self.assertEqual(self.board.team("o2"), [])

    def test_clients_hear_starts_and_ends_at_once_and_steps_now_and_then(self) -> None:
        with mock.patch.object(team_board.time, "monotonic", return_value=100.0):
            self.board.apply("o1", delegation())
            for tool in ("view_file", "edit_file", "run_command"):
                self.board.apply("o1", {"type": "status", "state": "tool", "tool_name": tool,
                                        "agent_role": "executor", "delegation_id": "d1"})
            self.board.apply("o1", {"type": "permission_request", "agent_role": "executor", "delegation_id": "d1"})
        self.assertEqual(len(self.told), 2)  # the start and the permission; the three steps were too close
        self.assertEqual(self.told[-1]["type"], "team")
        self.assertEqual(self.told[-1]["orchestration_id"], "o1")
        self.board.drop("o1", {"d1"})
        self.assertEqual(self.told[-1]["team"], [])

    def test_the_real_step_and_the_last_actions(self) -> None:
        """C-61: the step says which file or command, or the last thing it said; `recent` the actions before."""
        self.board.apply("o1", delegation())
        for ev in ({"type": "status", "state": "tool", "tool_name": "edit_file", "detail": "/repo/web/app.js",
                    "step_index": 0, "step_state": "RUNNING"},
                   {"type": "status", "state": "tool", "tool_name": "edit_file", "detail": "/repo/web/app.js",
                    "step_index": 0, "step_state": "DONE"},
                   {"type": "delta", "text": "Ahora "}, {"type": "delta", "text": "pruebo.\nLanzo los tests"},
                   {"type": "status", "state": "tool", "tool_name": "run_command", "detail": "make test",
                    "step_index": 1, "step_state": "RUNNING"}):
            self.board.apply("o1", {**ev, "agent_role": "executor", "delegation_id": "d1"})
        row = self.board.team("o1")[0]
        self.assertEqual(row["step"], "Ejecutando make test")
        self.assertEqual([(a["kind"], a.get("label") or a.get("text")) for a in row["recent"]],
                         [("text", "Ahora pruebo.\nLanzo los tests"), ("tool", "Editando")])
        self.assertEqual(row["recent"][1]["state"], "done")  # the same step, now finished: one action
        self.assertNotIn("activity", row)  # only the live view asks for it
        self.assertEqual(len(self.board.team("o1", activity=True)[0]["activity"]), 3)
        self.board.apply("o1", {"type": "delta", "text": " y espero", "agent_role": "executor", "delegation_id": "d1"})
        self.assertEqual(self.board.team("o1")[0]["step"], "y espero")  # a new text after the tool
        self.assertEqual(len(self.board.activity("o1", "d1") or []), 4)
        self.assertIsNone(self.board.activity("o1", "nope"))

    def test_the_principal_step_is_told(self) -> None:
        """C-61: the principal's step changes the live view too (it used to stay at «Running»)."""
        with mock.patch.object(team_board.time, "monotonic", return_value=100.0):
            self.assertEqual(self.board.principal_step("o1", "view_file", "/repo/a.py"), "Leyendo a.py")
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.board.principal_step("o1"), "Leyendo a.py")
        self.assertEqual(len(self.told), 1)  # reading it tells nothing


        self.board.apply("o1", delegation())
        self.board.apply("o1", {"type": "status", "state": "tool", "tool_name": "run_command",
                                "agent_role": "executor", "delegation_id": "d1"})
        later = datetime.now(UTC) + timedelta(minutes=4, seconds=5)
        self.assertEqual(self.board.lines("o1", now=later), ["codex-1 · Fix the login · 4 min · Ejecutando"])
        self.board.progress("o1", "d1", "pruebas a medias")
        self.assertEqual(self.board.lines("o1", now=later), ["codex-1 · Fix the login · 4 min · pruebas a medias"])
        self.board.apply("o1", {"type": "permission_request", "agent_role": "executor", "delegation_id": "d1"})
        self.assertIn("esperando permiso", self.board.lines("o1", now=later)[0])

    def test_a_task_without_signs_for_too_long_is_shown_as_quiet(self) -> None:
        """CAP-27: rows carry the last sign and the (provisional) threshold, and say when the task went quiet."""
        start = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
        with mock.patch.object(team_board, "_now", return_value=start):
            self.board.apply("o1", delegation())
        row = self.board.team("o1", now=start)[0]
        self.assertEqual((row["last_signal_at"], row["stall_seconds"], row["stalled"]),
                         (start.isoformat(timespec="seconds"), team_board.STALL_SECONDS, False))
        self.assertNotIn("_signal_told", row)  # internal bookkeeping stays on the server
        quiet = start + timedelta(seconds=team_board.STALL_SECONDS + 120)
        self.assertTrue(self.board.team("o1", now=quiet)[0]["stalled"])
        minutes = (team_board.STALL_SECONDS + 120) // 60
        self.assertIn(f"sin señales desde hace {minutes} min", self.board.lines("o1", now=quiet)[0])

        # Any sign of the executor wakes it up again, and the clients hear it at once.
        told = len(self.told)
        with mock.patch.object(team_board, "_now", return_value=quiet):
            self.board.apply("o1", {"type": "delta", "text": "…", "agent_role": "executor", "delegation_id": "d1"})
        self.assertEqual(len(self.told), told + 1)
        self.assertFalse(self.told[-1]["team"][0]["stalled"])
        self.assertFalse(self.board.team("o1", now=quiet)[0]["stalled"])

    def test_a_task_waiting_for_a_permission_is_not_quiet(self) -> None:
        start = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
        with mock.patch.object(team_board, "_now", return_value=start):
            self.board.apply("o1", delegation())
            self.board.apply("o1", {"type": "permission_request", "agent_role": "executor", "delegation_id": "d1"})
        later = start + timedelta(seconds=team_board.STALL_SECONDS * 3)
        self.assertFalse(self.board.team("o1", now=later)[0]["stalled"])

    def test_signs_within_a_step_are_told_now_and_then_so_clients_keep_counting_right(self) -> None:
        with mock.patch.object(team_board.time, "monotonic", return_value=100.0):
            self.board.apply("o1", delegation())
            told = len(self.told)
            for _ in range(5):  # streamed text: same step, nothing else shown changes
                self.board.apply("o1", {"type": "delta", "agent_role": "executor", "delegation_id": "d1"})
            self.assertEqual(len(self.told), told)
        with mock.patch.object(team_board.time, "monotonic", return_value=100.0 + team_board.SIGNAL_ANNOUNCE_SECONDS):
            self.board.apply("o1", {"type": "delta", "agent_role": "executor", "delegation_id": "d1"})
            self.assertEqual(len(self.told), told + 1)  # the newer `last_signal_at` reaches the clients
            self.assertTrue(self.board.progress("o1", "d1", "half way"))
            self.assertFalse(self.board.progress("o1", "d1", "half way"))  # the same note again: only a sign


class TeamStatusToolTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        store = KnowledgeStore(self.root / "k.sqlite3")
        store.initialize()
        self.knowledge = KnowledgeService(store, self.root / "skills")
        self.board = TeamBoard()
        self.board.apply("mine", delegation())
        self.board.apply("theirs", delegation("d9", "claude-1"))

    def call(self, role: str | None, orchestration_id: str) -> str:
        grant = McpGrant(token="t", engine="claude", workdir=str(self.root), turn_id="turn1",
                         grant_path=self.root / "g.json", claude_config_path=self.root / "c.json",
                         opencode_config_path=self.root / "o.json", role=role, orchestration_id=orchestration_id)

        async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
            return []

        return asyncio.run(run_tool(grant, "loro_team_status", {}, self.knowledge, no_messages, (),
                                    team_status=self.board.lines))

    def test_the_principal_sees_only_its_own_team(self) -> None:
        text = self.call("principal", "mine")
        self.assertIn("codex-1 · Fix the login", text)
        self.assertNotIn("claude-1", text)

    def test_an_executor_or_another_turn_cannot_look(self) -> None:
        for role, oid in ((None, "mine"), ("principal", "")):
            with self.assertRaises(ToolError):
                self.call(role, oid)


class BackgroundTeamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows: the app still holds its databases open
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.project = root / "repo"
        self.project.mkdir()
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           check=True, capture_output=True)
        cfg = ConfigManager(data_dir=root / "data")
        cfg.config.default_workdir = str(self.project)
        self.engine = Team()
        for patcher in (mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.engine)),
                        mock.patch.object(server, "BACKGROUND_RETRY_SECONDS", 0.05)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=cfg)
        self.told: list[dict[str, Any]] = []
        self.app.state.team_board._announce = self.told.append
        save_profile(cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(
            {"principal": {"engine": "agy"}, "executor": {"engine": "agy"}, "background": True}))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def turn(self, prompt: str, orchestration_id: str = "") -> list[dict[str, Any]]:
        body = json.dumps({"prompt": prompt, "workdir": str(self.project), "orchestration_id": orchestration_id}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)
        return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

    async def test_the_team_is_shown_while_it_works_and_cleared_when_it_ends(self) -> None:
        oid = (await asyncio.wait_for(self.turn("encarga el informe"), 20))[-1]["orchestration_id"]
        detail = await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid)
        self.assertEqual([r["title"] for r in detail["team"]], ["crea el informe"])
        self.assertTrue(any(e["type"] == "team" and e["orchestration_id"] == oid and e["team"] for e in self.told))

        # CAP-2: the task, running, nested under its orchestration in the conversation list.
        listed = next(o for o in (await self.endpoint("/orchestrations", "GET")(limit=5))["orchestrations"]
                      if o["id"] == oid)
        self.assertEqual([(c["title"], c["state"]) for c in listed["children"]], [("crea el informe", "running")])

        activity = (await self.endpoint("/activity", "GET")(limit=40, before=""))["items"]
        background = next(i for i in activity if i.get("source") == "background")
        self.assertEqual([r["title"] for r in background["team"]], ["crea el informe"])  # child rows in «Activity»

        await asyncio.wait_for(self.turn("¿cómo va?", oid), 20)  # the principal gets one line per task
        self.assertRegex(self.engine.principal_prompts[-1], r"segundo plano: [^\]]*crea el informe · \d+ min")

        self.engine.executor_may_finish.set()
        for _ in range(200):
            if not (await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid))["background"]:
                break
            await asyncio.sleep(0.05)
        self.assertEqual((await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid))["team"], [])
        self.assertEqual(self.told[-1]["team"], [])
        listed = next(o for o in (await self.endpoint("/orchestrations", "GET")(limit=5))["orchestrations"]
                      if o["id"] == oid)
        child = listed["children"][0]
        self.assertNotEqual(child["state"], "running")  # finished, still reachable
        self.assertTrue(child["ended_at"])


class ChildrenTests(unittest.TestCase):
    """CAP-2: an orchestration's tasks as children of its row in the conversation list."""

    @staticmethod
    def msg(role: str, did: str, at: str, text: str = "", **meta: Any) -> dict[str, Any]:
        return {"role": role, "text": text, "created_at": at,
                "meta": {"delegation_id": did, "engine": "codex", "executor_id": "codex-1", **meta}}

    def test_each_task_says_how_it_ended_newest_first(self) -> None:
        messages = [
            self.msg("delegation", "d1", "t1", "Fix the login\nmore"),
            self.msg("report", "d1", "t2", status="done_with_problems", files=["a", "b"]),
            self.msg("delegation", "d2", "t3", "Write tests"),
            self.msg("report", "d2", "t4", failed=True, status="not_done"),
            self.msg("delegation", "d3", "t5", "Run it"),
            {"role": "report", "text": "", "created_at": "t6", "meta": {"skipped": True}},  # never started
        ]
        rows = team_board.children(messages, running=True, team=[{"delegation_id": "d3", "waiting": True}])
        self.assertEqual([(c["delegation_id"], c["title"], c["state"]) for c in rows],
                         [("d3", "Run it", "waiting"), ("d2", "Write tests", "failed"),
                          ("d1", "Fix the login", "done_with_problems")])
        self.assertEqual((rows[2]["files"], rows[2]["started_at"], rows[2]["ended_at"]), (2, "t1", "t2"))
        self.assertEqual(team_board.children(messages, running=True, team=[])[0]["state"], "running")

    def test_a_task_waiting_for_an_earlier_one_of_its_executor_is_queued(self) -> None:
        # Seen in the Chrome tests on 2026-12-11: the second task of the same executor said «Working» in the list.
        messages = [self.msg("delegation", "d1", "t1", "First"),
                    self.msg("delegation", "d2", "t2", "Second", queued_after="d1"),
                    self.msg("delegation", "d3", "t3", "Chained")]
        rows = {c["delegation_id"]: c["state"] for c in team_board.children(
            messages, running=True, team=[{"delegation_id": "d3", "pending": True}])}
        self.assertEqual(rows, {"d1": "running", "d2": "queued", "d3": "queued"})
        done = [*messages[:1], self.msg("report", "d1", "t4", status="done"), *messages[1:2]]
        self.assertEqual(team_board.children(done, running=True, team=[])[0]["state"], "running")
        self.assertNotIn("queued_after", team_board.children(messages, running=True, team=[])[0])

    def test_a_task_without_report_was_stopped_when_nothing_works(self) -> None:
        rows = team_board.children([self.msg("delegation", "d1", "t1", "Fix")], running=False, team=[])
        self.assertEqual(rows[0]["state"], "stopped")

    def test_a_later_attempt_decides_and_a_review_is_a_child_too(self) -> None:
        messages = [self.msg("delegation", "d1", "t1", "Fix"), self.msg("report", "d1", "t2", failed=True),
                    self.msg("report", "d1", "t3", status="done"),
                    self.msg("report", "review-1", "t4", review=True, executor_id="reviewer")]
        rows = team_board.children(messages, running=False, team=[])
        self.assertEqual([(c["delegation_id"], c["state"], c["review"]) for c in rows],
                         [("review-1", "done", True), ("d1", "done", False)])

    def test_only_the_newest_are_listed(self) -> None:
        messages = [self.msg("delegation", f"d{i}", f"t{i:02}", "x") for i in range(30)]
        rows = team_board.children(messages, running=True, team=[], limit=5)
        self.assertEqual([c["delegation_id"] for c in rows], ["d29", "d28", "d27", "d26", "d25"])


if __name__ == "__main__":
    unittest.main()


class TeamBoardAnnounceTests(unittest.IsolatedAsyncioTestCase):
    async def test_steps_within_the_window_are_told_once_when_it_ends(self) -> None:
        """C-61: at most one announcement per window, and the last step is never lost (it used to be dropped)."""
        told: list[dict[str, Any]] = []
        board = TeamBoard(announce=told.append)
        with mock.patch.object(team_board, "STEP_ANNOUNCE_SECONDS", 0.2):
            board.apply("o1", delegation())
            for tool in ("view_file", "edit_file", "run_command"):
                board.apply("o1", {"type": "status", "state": "tool", "tool_name": tool, "agent_role": "executor",
                                   "delegation_id": "d1"})
            self.assertEqual(len(told), 1)  # the start, at once
            await wait_until(lambda: len(told) >= 2, "batched step announcement")
        self.assertEqual(len(told), 2)  # the three steps, once, with the last one
        self.assertEqual(told[-1]["team"][0]["step"], "Ejecutando")
