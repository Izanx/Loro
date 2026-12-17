"""Task 74: tasks that wait for others of the same turn (`after`). Loro starts a waiting task when everything it
waits for ends as «done»; anything else leaves it not started and the principal decides with every report."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from loro_api import i18n
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.orchestration_live import build_live
from loro_api.orchestrator import (
    ChildTurn,
    Delegation,
    OrchestrationStore,
    OrchestratorProfile,
    ParallelTools,
    chains,
    principal_instructions,
    run_orchestration,
)
from loro_api.orchestrator.markers import extract_delegation_requests
from loro_api.orchestrator.plan import approved_note, build_plan, steps_for
from loro_api.team_board import TeamBoard


def setUpModule() -> None:
    i18n.set_language("en")  # the texts checked here are the English ones


def tearDownModule() -> None:
    i18n.set_language("es")


async def _save(fn: Any, *args: Any) -> Any:
    return fn(*args)


def _profile(**raw: Any) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({
        "principal": {"engine": "claude"},
        "executors": [{"engine": "codex", "id": "c1", "default": True}, {"engine": "agy", "id": "a1"}],
        **raw,
    })


def _d(instruction: str, local_id: str = "", after: list[str] | None = None, scope: list[str] | None = None) -> Delegation:
    return Delegation(instruction, local_id=local_id, after=list(after or []), scope=list(scope or []))


class ValidationTests(unittest.TestCase):
    def test_the_fields_are_read_and_checked(self) -> None:
        d = Delegation.from_dict({"instruction": "Pruebas", "id": "Tests", "after": ["api", " ui ", "api"]})
        self.assertEqual((d.local_id, d.after), ("tests", ["api", "ui"]))
        self.assertEqual(Delegation.from_dict({"instruction": "x", "after": "a, b"}).after, ["a", "b"])
        for bad in ({"id": "con espacio"}, {"id": "-x"}, {"after": ["ok", "no vale"]}, {"after": [str(i) for i in range(11)]},
                    {"after": {"a": 1}}):
            with self.assertRaises(ValueError):
                Delegation.from_dict({"instruction": "x", **bad})

    def test_unknown_repeated_self_and_circular_ids_are_rejected(self) -> None:
        self.assertEqual(chains.dependency_error([_d("a", "a"), _d("b", "b", ["a"])]), "")
        self.assertIn("zzz", chains.dependency_error([_d("a", "a"), _d("b", "b", ["zzz"])]))
        self.assertIn("a", chains.dependency_error([_d("a", "a"), _d("b", "a")]))
        self.assertIn("b", chains.dependency_error([_d("a", "a"), _d("b", "b", ["b"])]))
        cycle = chains.dependency_error([_d("a", "a", ["c"]), _d("b", "b", ["a"]), _d("c", "c", ["b"]), _d("d", "d")])
        self.assertIn("→", cycle)
        self.assertTrue(all(name in cycle for name in "abc"))

    def test_order_puts_each_task_after_what_it_waits_for(self) -> None:
        tests, code = _d("tests", "t", ["c"]), _d("code", "c")
        self.assertEqual(chains.order([tests, code]), [code, tests])

    def test_the_text_block_reads_id_and_espera(self) -> None:
        text = ("Hago dos cosas.\n[[LORO:delegate turn=abcdef12]]\nId: api\nÁmbito: server/\nCambia la API\n[[/LORO]]\n"
                "[[LORO:delegate turn=abcdef12]]\nid: tests\nEspera a: api\nPrueba la API\n[[/LORO]]")
        visible, requests = extract_delegation_requests(text, "abcdef12")
        self.assertEqual(visible, "Hago dos cosas.")
        self.assertEqual([(r.local_id, r.after, r.instruction) for r in requests],
                         [("api", [], "Cambia la API"), ("tests", ["api"], "Prueba la API")])

    def test_the_principal_learns_the_syntax(self) -> None:
        text = principal_instructions(_profile(), "t1", mcp=True, round_no=0)
        self.assertIn("after", text)
        self.assertIn("Espera:", text)
        self.assertNotIn("Espera:", principal_instructions(_profile(), "t1", mcp=True, round_no=3))  # no rounds left


class ChainTests(unittest.TestCase):
    def test_only_done_starts_the_next_link_and_not_started_cascades(self) -> None:
        a, b, c, d = _d("A", "a"), _d("B", "b", ["a"]), _d("C", "c", ["b"]), _d("D", "d", ["a"])
        ready, chain = chains.Chain.split([a, b, c, d])
        self.assertEqual(ready, [a])
        self.assertTrue(chain.started)
        self.assertEqual(b.after_titles, ["A"])
        wave, blocked = chain.close_link([a], {"a": "done"}, [a])
        self.assertEqual((wave, blocked), ([b, d], []))
        wave, blocked = chain.close_link([b, d], {"b": "done_with_problems", "d": "done"}, [b, d])
        self.assertEqual(wave, [])
        self.assertEqual([r for r, _ in blocked], [c])
        self.assertIn("B", blocked[0][1])
        prompt = chain.principal_prompt("last report")
        self.assertIn("last report", prompt)
        self.assertIn("NOT started", prompt)

    def test_a_task_of_a_link_that_could_not_start_goes_in_the_next(self) -> None:
        a, b, c = _d("A", "a"), _d("B", "b"), _d("C", "c", ["a"])
        _, chain = chains.Chain.split([a, b, c])
        wave, _ = chain.close_link([a], {"a": "done"}, [a, b])
        self.assertEqual(wave, [b, c])

    def test_giving_up_names_every_waiting_task(self) -> None:
        a, b = _d("A", "a"), _d("B", "b", ["a"])
        _, chain = chains.Chain.split([a, b])
        self.assertEqual(chain.give_up("limit"), [(b, "limit")])  # «A» started from the owner's turn: not listed
        self.assertFalse(chain.waiting)

    def test_a_chain_without_after_is_no_chain(self) -> None:
        ready, chain = chains.Chain.split([_d("A", "a"), _d("B")])
        self.assertEqual(len(ready), 2)
        self.assertFalse(chain.started)


class PlanTests(unittest.TestCase):
    def test_after_orders_the_steps(self) -> None:
        code = _d("code", "code", scope=["server/"])
        ui = _d("ui", "ui", scope=["app/"])
        tests = _d("tests", "tests", ["code"], scope=["tests/"])
        self.assertEqual(steps_for([code, ui, tests], 3), [1, 1, 2])
        # Written before what it waits for: still a later step.
        self.assertEqual(steps_for([tests, code], 3), [2, 1])

    def test_the_plan_shows_and_passes_on_what_each_task_waits_for(self) -> None:
        profile = _profile(max_parallel=2)
        code, tests = _d("code", "code", scope=["server/"]), _d("tests", "tests", ["code"], scope=["tests/"])
        plan = build_plan([code, tests], [(None, ""), (None, "")], profile, True)
        self.assertEqual([(i["step"], i["after"]) for i in plan["items"]], [(1, []), (2, [1])])
        note = approved_note(plan)
        self.assertIn("after", note)
        self.assertIn("(id tests; waits for tasks 1)", note)


class McpTests(unittest.TestCase):
    def test_after_names_only_tasks_already_delegated_in_the_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            grant = McpGrant(token="t", engine="claude", workdir=tmp, turn_id="turn1", grant_path=root / "g.json",
                             claude_config_path=root / "c.json", opencode_config_path=root / "o.json", role="principal")

            async def no_messages(_e: str, _c: str) -> list[dict[str, Any]]:
                return []

            def call(args: dict[str, Any]) -> str:
                return asyncio.run(run_tool(grant, "loro_delegate", args, mock.Mock(), no_messages, ()))

            with self.assertRaises(ToolError):
                call({"instruction": "Pruebas", "id": "tests", "after": ["code"]})
            self.assertEqual(grant.delegations, [])
            call({"instruction": "Código", "id": "code"})
            self.assertIn("code", call({"instruction": "Pruebas", "id": "tests", "after": ["code"]}))
            with self.assertRaises(ToolError):
                call({"instruction": "Otra", "id": "code"})
            self.assertEqual(len(grant.delegations), 2)


def _fake_parallel(tmp: str) -> ParallelTools:
    async def create(name: str) -> Any:
        folder = Path(tmp) / name
        folder.mkdir(parents=True, exist_ok=True)
        return SimpleNamespace(workdir=folder)

    async def finish(_tree: Any, _id: str, apply: bool = True) -> Any:
        return apply, "", [], ""

    async def remove(_tree: Any) -> None:
        return None

    return ParallelTools(create, finish, remove)


class LoopTests(unittest.TestCase):
    """Scripted principal and executors: each executor answers by the first word of its task."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = folder.name
        self.store = OrchestrationStore(Path(folder.name) / "orch.sqlite3")
        self.store.initialize()
        self.principal_prompts: list[str] = []
        self.executor_tasks: list[tuple[int, str]] = []

    def run_turn(self, profile: OrchestratorProfile, delegations: list[list[dict[str, Any]]],
                 answers: dict[str, str] | None = None, *, parallel: bool = False,
                 background: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """`delegations[i]`: what the principal delegates in its i-th turn (none after the list ends); `answers`, the
        status each executor reports by its word ("FAIL" fails, "" reports no status). With `background`, the work
        handed over is then run to its end in the same loop and its events saved in `self.later`."""
        orch = self.store.create("t", self.tmp, profile)
        answers = answers or {}
        turns = iter(delegations)
        handed: list[Any] = []
        self.later: list[dict[str, Any]] = []

        async def run_child(turn: ChildTurn) -> Any:
            if turn.role == "executor":
                word = next((w for w in ("Alfa", "Beta", "Gamma", "Delta") if w in turn.prompt), "")
                self.executor_tasks.append((turn.round_no, word))
                status = answers.get(word, "done")
                if status == "FAIL":
                    yield {"type": "error", "message": "boom"}
                    return
                text = f"## Report\nChanges: {word} work\n" + (f"Status: {status}" if status else "")
                yield {"type": "delta", "text": text}
                yield {"type": "done", "conversation_id": f"e-{word}", "response": text}
                return
            self.principal_prompts.append(turn.prompt)
            for raw in next(turns, []):
                turn.mcp_delegations.append(raw)
            yield {"type": "delta", "text": "Vale."}
            yield {"type": "done", "conversation_id": "p1", "response": "Vale."}

        async def go() -> list[dict[str, Any]]:
            events = [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="Hazlo", store=self.store, run_child=run_child,
                files_changed=lambda _e: [], save=_save, parallel=_fake_parallel(self.tmp) if parallel else None,
                hand_off=(lambda batch, _what: handed.append(batch)) if background else None)]
            for batch in handed:
                self.later.extend([ev async for ev in batch])
            return events

        return orch, asyncio.run(go())

    def test_a_waiting_task_starts_on_its_own_when_the_first_is_done(self) -> None:
        orch, events = self.run_turn(_profile(), [[
            {"instruction": "Alfa: cambia la API", "id": "api"},
            {"instruction": "Beta: prueba la API", "id": "tests", "after": ["api"]},
        ]])
        self.assertEqual(self.executor_tasks, [(1, "Alfa"), (2, "Beta")])
        self.assertEqual(len(self.principal_prompts), 2)  # it asked, then it read both reports at once
        final_prompt = self.principal_prompts[1]
        self.assertIn("Alfa", final_prompt)
        self.assertIn("Beta", final_prompt)
        waiting = next(ev for ev in events if ev["type"] == "delegation_waiting")
        self.assertEqual((waiting["local_id"], waiting["after"], waiting["after_titles"]),
                         ("tests", ["api"], ["Alfa: cambia la API"]))
        kinds = [ev["type"] for ev in events if ev["type"] in ("delegation_waiting", "delegation")]
        self.assertEqual(kinds, ["delegation_waiting", "delegation", "delegation"])
        started = [ev for ev in events if ev["type"] == "delegation"][1]
        self.assertEqual(started["delegation_id"], waiting["delegation_id"])
        self.assertEqual(started["after_titles"], ["Alfa: cambia la API"])
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["rounds"], 2)
        saved = self.store.messages(orch["id"])
        self.assertEqual([m["role"] for m in saved if m["role"] in ("waiting", "delegation")],
                         ["waiting", "delegation", "delegation"])

    def test_three_links_run_one_after_another(self) -> None:
        self.run_turn(_profile(max_rounds=3), [[
            {"instruction": "Gamma", "id": "c", "after": ["b"]},
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]])
        self.assertEqual(self.executor_tasks, [(1, "Alfa"), (2, "Beta"), (3, "Gamma")])
        self.assertEqual(len(self.principal_prompts), 2)

    def test_done_with_problems_leaves_the_waiting_task_for_the_principal(self) -> None:
        orch, events = self.run_turn(_profile(), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], {"Alfa": "done with problems"})
        self.assertEqual(self.executor_tasks, [(1, "Alfa")])
        skipped = next(ev for ev in events if ev["type"] == "delegation_not_started")
        self.assertIn("done with problems", skipped["message"])
        self.assertIn("NOT started", self.principal_prompts[1])
        report = [m for m in self.store.messages(orch["id"]) if (m.get("meta") or {}).get("not_started")]
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["meta"]["waiting_id"], skipped["delegation_id"])

    def test_a_failed_task_does_not_start_what_waits_for_it(self) -> None:
        _, events = self.run_turn(_profile(), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], {"Alfa": "FAIL"})
        self.assertEqual(self.executor_tasks, [(1, "Alfa")])
        self.assertIn("not done", next(ev for ev in events if ev["type"] == "delegation_not_started")["message"])

    def test_a_report_without_status_does_not_count_as_done(self) -> None:
        self.run_turn(_profile(), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], {"Alfa": ""})
        self.assertEqual(self.executor_tasks, [(1, "Alfa")])

    def test_each_link_is_a_round_and_the_limit_stops_the_chain(self) -> None:
        _, events = self.run_turn(_profile(max_rounds=1), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]])
        self.assertEqual(self.executor_tasks, [(1, "Alfa")])
        skipped = next(ev for ev in events if ev["type"] == "delegation_not_started")
        self.assertIn("limit of 1 rounds", skipped["message"])
        self.assertIn("NOT started", self.principal_prompts[1])

    def test_a_circle_is_rejected_with_its_reason_and_nothing_runs(self) -> None:
        circle = [{"instruction": "Alfa", "id": "a", "after": ["b"]}, {"instruction": "Beta", "id": "b", "after": ["a"]}]
        _, events = self.run_turn(_profile(), [circle, circle])
        self.assertEqual(self.executor_tasks, [])
        self.assertEqual(len(self.principal_prompts), 3)
        self.assertIn("circle", self.principal_prompts[1])
        self.assertIn("again", self.principal_prompts[2])  # the second time it must answer without delegating
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual([ev["type"] for ev in events].count("executor_unavailable"), 2)

    def test_an_unknown_id_is_rejected_then_fixed(self) -> None:
        self.run_turn(_profile(), [
            [{"instruction": "Alfa", "id": "a"}, {"instruction": "Beta", "after": ["zzz"]}],
            [{"instruction": "Alfa", "id": "a"}, {"instruction": "Beta", "after": ["a"]}],
        ])
        self.assertIn("zzz", self.principal_prompts[1])
        self.assertEqual(self.executor_tasks, [(1, "Alfa"), (2, "Beta")])

    def test_parallel_tasks_then_the_one_that_waits_for_both(self) -> None:
        profile = _profile(max_parallel=2)
        _, events = self.run_turn(profile, [[
            {"instruction": "Alfa", "id": "a", "scope": ["server/"]},
            {"instruction": "Beta", "id": "b", "scope": ["app/"]},
            {"instruction": "Gamma", "id": "c", "after": ["a", "b"], "scope": ["tests/"]},
        ]], parallel=True)
        self.assertEqual(sorted(self.executor_tasks), [(1, "Alfa"), (1, "Beta"), (2, "Gamma")])
        self.assertEqual(len(self.principal_prompts), 2)
        self.assertIn("Gamma", self.principal_prompts[1])
        self.assertIn("Alfa", self.principal_prompts[1])
        gamma = [ev for ev in events if ev["type"] == "delegation" and "Gamma" in ev["instruction"]][0]
        self.assertEqual(gamma["round"], 2)

    def test_a_link_that_does_not_fit_runs_in_the_next_one(self) -> None:
        # max_parallel 1: no copies, the two ready tasks go one per link before the one that waits for both.
        self.run_turn(_profile(max_rounds=3), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b"},
            {"instruction": "Gamma", "id": "c", "after": ["a", "b"]},
        ]])
        self.assertEqual(self.executor_tasks, [(1, "Alfa"), (2, "Beta"), (3, "Gamma")])

    def test_background_work_runs_the_links_itself(self) -> None:
        _, events = self.run_turn(_profile(background=True), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], parallel=True, background=True)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["background"], 1)
        self.assertIn("delegation_waiting", [ev["type"] for ev in events])  # announced in the turn that handed it over
        self.assertEqual(self.executor_tasks, [(1, "Alfa"), (2, "Beta")])
        self.assertEqual(len(self.principal_prompts), 1)  # the report goes to the principal in a later turn
        prompts = [ev["text"] for ev in self.later if ev["type"] == "_principal_prompt"]
        self.assertEqual(len(prompts), 1)
        self.assertIn("Alfa work", prompts[0])
        self.assertIn("Beta work", prompts[0])
        self.assertEqual(max(ev["round"] for ev in self.later if ev["type"] == "report"), 2)

    def test_background_problems_stop_the_chain_too(self) -> None:
        self.run_turn(_profile(background=True), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], {"Alfa": "not done"}, parallel=True, background=True)
        self.assertEqual(self.executor_tasks, [(1, "Alfa")])
        self.assertIn("delegation_not_started", [ev["type"] for ev in self.later])
        self.assertIn("NOT started", next(ev["text"] for ev in self.later if ev["type"] == "_principal_prompt"))

    def test_background_chain_respects_the_round_limit(self) -> None:
        self.run_turn(_profile(background=True, max_rounds=1), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], parallel=True, background=True)
        self.assertEqual(self.executor_tasks, [(1, "Alfa")])
        self.assertIn("limit of 1 rounds", next(ev["text"] for ev in self.later if ev["type"] == "_principal_prompt"))

    def test_the_live_view_shows_waiting_and_not_started_tasks(self) -> None:
        orch, events = self.run_turn(_profile(), [[
            {"instruction": "Alfa", "id": "a"},
            {"instruction": "Beta", "id": "b", "after": ["a"]},
        ]], {"Alfa": "done with problems"})
        waiting_id = next(ev["delegation_id"] for ev in events if ev["type"] == "delegation_waiting")
        messages = self.store.messages(orch["id"])
        # While the turn runs and before «Alfa» reports, «Beta» is planned and says what it waits for.
        before = [m for m in messages if not (m["role"] == "report" or (m.get("meta") or {}).get("not_started"))]
        live = build_live(orch, _profile().as_dict(), before, running=True)
        task = next(t for t in live["tasks"] if t["id"] == waiting_id)
        self.assertEqual((task["state"], task["after"]), ("queued", ["Alfa"]))
        self.assertIn(waiting_id, live["home"]["planned"])
        after = build_live(orch, _profile().as_dict(), messages)
        task = next(t for t in after["tasks"] if t["id"] == waiting_id)
        self.assertEqual(task["state"], "stopped")
        self.assertEqual(task["report"]["error_kind"], "not_started")
        self.assertIn("not_launched", [m["kind"] for m in after["messages"]])


class BoardTests(unittest.TestCase):
    def test_a_waiting_row_until_it_starts_or_never_will(self) -> None:
        board = TeamBoard()
        board.apply("o", {"type": "delegation_waiting", "delegation_id": "d1", "instruction": "Beta\nmás",
                          "after_titles": ["Alfa"]})
        row = board.team("o")[0]
        self.assertEqual((row["pending"], row["after"], row["title"], row["stalled"]), (True, ["Alfa"], "Beta", False))
        self.assertIn("Waits for: Alfa", board.lines("o")[0])
        board.apply("o", {"type": "delegation", "delegation_id": "d1", "executor_id": "c1", "instruction": "Beta"})
        self.assertNotIn("pending", board.team("o")[0])
        board.apply("o", {"type": "delegation_waiting", "delegation_id": "d2", "instruction": "Gamma"})
        board.apply("o", {"type": "delegation_not_started", "delegation_id": "d2"})
        self.assertEqual([r["delegation_id"] for r in board.team("o")], ["d1"])


if __name__ == "__main__":
    unittest.main()
