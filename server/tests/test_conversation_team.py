"""SUB-1: `GET /conversations/{id}/team` and its activity endpoint, and the other engines' subagents in the same contract."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from asgi_client import request
from test_claude_subagents import SESSION, at, side, write_session, write_subagent

from loro_api import subagents
from loro_api.adapters.agy import _sync_subagents
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.opencode import _activity_events
from loro_api.config import ConfigManager
from loro_api.conversation_team import build_team
from loro_api.orchestrator import OrchestratorProfile, Participant
from loro_api.orchestrator.store import OrchestrationStore
from loro_api.server import create_app
from loro_api.tool_labels import describe_tool


def sub(sub_id: str, state: str = "done", started: str = at(1), ended: str | None = at(3), **extra: Any) -> dict[str, Any]:
    out = subagents.new_subagent(sub_id, f"Tarea {sub_id}", "Explore", started)
    out.update(state=state, ended_at=ended, tokens=100, tool_count=2,
               last_action={"label": "Buscando en el código", "detail": "foo", "tool_name": "grep_search"}, **extra)
    return subagents.refresh_compat(out)


HISTORY = [
    {"role": "user", "text": "primera", "created_at": at(0)},
    {"role": "assistant", "text": "ok", "created_at": at(5), "subagents": [
        sub("T1", started=at(1), ended=at(3)), sub("T2", started=at(2), ended=at(4), report="informe")]},
    {"role": "user", "text": "segunda\nlínea", "created_at": at(10)},
    {"role": "assistant", "text": "listo", "created_at": at(12), "subagents": [
        sub("T3", "failed", started=at(10, 5), ended=at(11))]},
]


class TeamViewTests(unittest.TestCase):
    def test_the_shape_follows_the_orchestrator_live_view(self) -> None:
        view = build_team("c1", "claude", HISTORY)
        self.assertEqual((view["source"], view["engine"], view["state"]), ("conversation", "claude", "idle"))
        self.assertEqual([p["id"] for p in view["participants"]], ["principal", "T1", "T2", "T3"])
        self.assertEqual([p["lane"] for p in view["participants"]], [0, 1, 2, 3])
        self.assertEqual([(p["role"], p["state"]) for p in view["participants"]],
                         [("principal", "idle")] + [("executor", "idle")] * 3)
        self.assertEqual([(t["id"], t["state"], t["batch"]) for t in view["tasks"]],
                         [("T1", "done", 1), ("T2", "done", 1), ("T3", "failed", 2)])
        self.assertTrue(view["tasks"][0]["parallel"] and view["tasks"][1]["parallel"])  # they overlapped
        self.assertFalse(view["tasks"][2]["parallel"])
        task = view["tasks"][1]
        self.assertEqual((task["title"], task["seconds"], task["tokens"], task["report"]["text"]),
                         ("Tarea T2", 120, 100, "informe"))
        # newest run first, only the runs with subagents
        self.assertEqual([(r["id"], r["state"], r["title"]) for r in view["runs"]],
                         [(2, "failed", "segunda"), (1, "done", "primera")])
        self.assertEqual(view["current_runs"], [])
        self.assertEqual((view["summary"]["tasks"], view["summary"]["done"], view["summary"]["failed"]), (3, 2, 1))
        self.assertEqual((view["messages"], view["questions"], view["team"]["decisions"]), ([], [], []))
        # every key the orchestrator's client reads from a task exists
        for key in ("instruction", "now", "report", "cost", "timeline", "team", "stopped_by_owner", "after", "notes"):
            self.assertIn(key, task)

    def test_the_turn_working_now_wins_over_the_history(self) -> None:
        live = [sub("T3", "running", ended=None), sub("T9", "running", started=at(11), ended=None)]
        log = {"T9": [{"tool_name": "run_command", "detail": "ls", "state": "running", "at": at(11, 30)}]}
        view = build_team("c1", "claude", HISTORY[:3], live=live, live_activity=log, running=True, principal_step="Reading")
        self.assertEqual(view["state"], "running")
        self.assertEqual(view["participants"][0]["state"], "working")
        by_id = {t["id"]: t for t in view["tasks"]}
        self.assertEqual((by_id["T9"]["state"], by_id["T9"]["batch"]), ("running", 2))
        self.assertEqual(by_id["T9"]["now"]["activity"][0]["detail"], "ls")
        self.assertEqual(by_id["T9"]["now"]["activity"][0]["icon"], "terminal")
        self.assertIsNone(by_id["T1"]["now"])
        self.assertEqual(view["current_runs"], [2])
        self.assertEqual(view["home"]["running"], ["T3", "T9"])
        working = [p["id"] for p in view["participants"] if p["state"] == "working" and p["role"] == "executor"]
        self.assertEqual(working, ["T3", "T9"])

    def test_the_principal_waits_for_its_subagents_when_it_does_nothing_else(self) -> None:
        view = build_team("c1", "claude", [], live=[sub("T1", "running", ended=None)], running=True)
        self.assertEqual(view["participants"][0]["state"], "waiting_tasks")
        self.assertEqual(view["runs"][0]["state"], "running")

    def test_a_conversation_without_subagents_is_empty(self) -> None:
        view = build_team("c1", "codex", [{"role": "user", "text": "x"}, {"role": "assistant", "text": "y"}])
        self.assertEqual((view["tasks"], view["runs"], len(view["participants"])), ([], [], 1))


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        for patcher in (patch("pathlib.Path.home", return_value=self.home),
                        patch.object(ClaudeAdapter, "read_messages", AsyncMock(return_value=HISTORY))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def call(self, method: str, url: str, token: str | None = None) -> tuple[int, Any]:
        status, payload, _ = request(self.app, method, url, token=self.token if token is None else token)
        return status, payload

    def test_the_team_of_a_conversation(self) -> None:
        status, view = self.call("GET", "/conversations/c1/team?engine=claude")
        self.assertEqual(status, 200)
        self.assertEqual((view["source"], view["conversation_id"], len(view["tasks"])), ("conversation", "c1", 3))

    def test_the_team_in_an_orchestration_is_the_principals(self) -> None:
        # The chat of an orchestration is the orchestration; its subagents are those of the principal's conversation.
        store = OrchestrationStore(self.cfg.data_dir / "orchestrations.sqlite3")
        orch = store.create("Prueba", str(self.home), OrchestratorProfile(principal=Participant("claude")))
        store.set_conversation(orch["id"], "principal", "c1")
        status, view = self.call("GET", f"/conversations/{orch['id']}/team?engine=orchestrator")
        self.assertEqual((status, view["engine"], len(view["tasks"])), (200, "claude", 3))
        self.assertEqual(self.call("GET", "/conversations/no-existe/team?engine=orchestrator")[0], 404)
        # The principal has not spoken yet: an empty team, not an error.
        empty = store.create("Vacía", str(self.home), OrchestratorProfile(principal=Participant("claude")))
        status, view = self.call("GET", f"/conversations/{empty['id']}/team?engine=orchestrator")
        self.assertEqual((status, len(view["tasks"])), (200, 0))

    def test_it_needs_the_token_and_a_read_only_device_may_read(self) -> None:
        self.assertIn(self.call("GET", "/conversations/c1/team?engine=claude", token="wrong")[0], (401, 403))
        self.assertIn(request(self.app, "GET", "/conversations/c1/team?engine=claude")[0], (401, 403))
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.token, body={"scope": "readonly"})
        _, issued, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": "tablet"})
        self.assertEqual(self.call("GET", "/conversations/c1/team?engine=claude", token=issued["token"])[0], 200)
        self.assertEqual(self.call("GET", "/conversations/c1/team/tasks/T1/activity?engine=claude", token=issued["token"])[0], 200)
        self.assertEqual(self.call("POST", "/conversations/c1/team?engine=claude", token=issued["token"])[0], 403)

    def test_the_live_turn_is_merged(self) -> None:
        runtime = {"running": True, "status": "Reading", "subagents": [sub("T9", "running", started=at(11), ended=None)],
                   "subagent_activity": {"T9": [{"tool_name": "view_file", "detail": "a.py", "state": "running",
                                                 "at": at(11, 5)}]}}
        with patch("loro_api.run_slots.RunSlots.of_conversation", return_value=SimpleNamespace(runtime=runtime)):
            _, view = self.call("GET", "/conversations/c1/team?engine=claude")
            status, activity = self.call("GET", "/conversations/c1/team/tasks/T9/activity?engine=claude")
        self.assertEqual(view["state"], "running")
        self.assertIn("T9", [t["id"] for t in view["tasks"]])
        self.assertEqual((status, activity["live"], activity["state"]), (200, True, "running"))
        line = activity["activity"][0]
        self.assertEqual((line["label"], line["icon"], line["tool_name"], line["state"]),
                         (describe_tool("view_file")[0], "description", "view_file", "running"))
        self.assertEqual(activity["activity"][0]["detail"], "a.py")

    def test_activity_of_a_finished_subagent_comes_from_its_transcript(self) -> None:
        root = self.home / "claude"
        root.mkdir()
        path = write_session(root, [{"type": "user", "message": {"content": "x"}}])
        write_subagent(root, "a1", "T1", [
            side("assistant", [{"type": "tool_use", "id": f"x{n}", "name": "Bash", "input": {"command": f"c{n}"}}],
                 at(1, n % 60), f"s{n}") for n in range(70)])
        with patch("loro_api.adapters.claude._find_transcript", return_value=path):
            status, out = self.call("GET", f"/conversations/{SESSION}/team/tasks/T1/activity?engine=claude")
            empty = self.call("GET", f"/conversations/{SESSION}/team/tasks/nope/activity?engine=claude")[1]
            bad = self.call("GET", f"/conversations/{SESSION}/team/tasks/a%20b/activity?engine=claude")[0]
        self.assertEqual((status, out["live"], len(out["activity"])), (200, False, 60))
        self.assertEqual((out["activity"][-1]["detail"], out["activity"][-1]["tool_name"]), ("c69", "run_command"))
        self.assertEqual((empty["activity"], empty["state"]), ([], "unknown"))
        self.assertEqual(bad, 400)

    def test_a_conversation_the_engine_cannot_read_is_a_bad_gateway(self) -> None:
        with patch.object(ClaudeAdapter, "read_messages", AsyncMock(side_effect=RuntimeError("x"))):
            self.assertEqual(self.call("GET", "/conversations/c1/team?engine=claude")[0], 502)


class OtherEnginesTests(unittest.TestCase):
    def test_agy_subagents_gain_the_contract(self) -> None:
        runtime: dict[str, Any] = {"subagents": []}
        found = [{"id": "child-1", "role": "Revisar", "type_name": "x", "done": False, "detail": "Leyendo a.py", "step_count": 4},
                 {"id": "child-2", "role": "Otro", "type_name": "y", "done": True, "detail": "Completado", "step_count": 9,
                  "state": "failed"}]
        changed, _ = _sync_subagents(runtime, found)
        first, second = changed
        self.assertEqual((first["state"], first["tool_count"], first["last_action"]["label"], first["ended_at"]),
                         ("running", 4, "Leyendo a.py", None))
        self.assertTrue(first["started_at"])
        self.assertEqual((second["state"], second["done"], bool(second["ended_at"])), ("failed", True, True))
        self.assertEqual((first["detail"], first["step_count"]), ("Leyendo a.py", 4))  # the old names are untouched

    def test_opencode_task_gives_id_state_and_report(self) -> None:
        runtime: dict[str, Any] = {"subagents": []}
        seen: dict[str, dict[str, Any]] = {}
        part = {"state": {"input": {"description": "Buscar bugs", "subagent_type": "explore"}, "output": "Dos bugs."}}
        step = {"tool_name": "invoke_subagent", "step_state": "RUNNING"}
        (started,) = _activity_events(part, step, "call-1", runtime, seen)
        self.assertEqual((started["id"], started["state"], started["role"], started["done"]),
                         ("call-1", "running", "Buscar bugs", False))
        (ended,) = _activity_events(part, {**step, "step_state": "DONE"}, "call-1", runtime, seen)
        self.assertEqual((ended["state"], ended["report"], ended["done"]), ("done", "Dos bugs.", True))
        (failed,) = _activity_events(part, {**step, "step_state": "FAILED"}, "call-2", runtime, seen)
        self.assertEqual(failed["state"], "failed")


if __name__ == "__main__":
    unittest.main()
