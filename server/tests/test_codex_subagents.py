"""Codex's subagents get a card each: started by `spawn_agent`, ended by the state `wait` reports (or their activity)."""

from __future__ import annotations

import unittest
from typing import Any

from loro_api.adapters.codex_app import exec_item
from loro_api.adapters.codex_subagents import subagent_events
from loro_api.subagents import SubagentTracker


def spawn(*threads: str, prompt: str = "Revisa los turnos\nSolo lectura.") -> dict[str, Any]:
    return {"type": "collab_tool_call", "tool": "spawn_agent", "receiver_thread_ids": list(threads), "prompt": prompt,
            "agents_states": {t: {"status": "pending_init", "message": None} for t in threads}, "status": "completed"}


def wait(**states: tuple[str, str]) -> dict[str, Any]:
    return {"type": "collab_tool_call", "tool": "wait", "receiver_thread_ids": list(states), "status": "completed",
            "agents_states": {t: {"status": s, "message": m} for t, (s, m) in states.items()}}


class CodexSubagentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime: dict[str, Any] = {"subagents": []}
        self.team = SubagentTracker(self.runtime, interval=0)

    def test_spawn_then_wait_gives_one_card_with_its_report(self) -> None:
        self.assertEqual(subagent_events(self.team, "item.started", {**spawn(), "status": "in_progress"}), [])
        [started] = subagent_events(self.team, "item.completed", spawn("t1"))
        self.assertEqual(subagent_events(self.team, "item.completed", spawn("t1")), [])  # once
        self.assertEqual((started["id"], started["role"], started["state"]), ("t1", "Revisa los turnos", "running"))
        [ended] = subagent_events(self.team, "item.completed", wait(t1=("completed", "Dos fallos.")))
        self.assertEqual((ended["id"], ended["state"], ended["report"]), ("t1", "done", "Dos fallos."))
        self.assertEqual(len(self.runtime["subagents"]), 1)

    def test_an_errored_subagent_fails_and_a_finished_one_does_not_end_twice(self) -> None:
        subagent_events(self.team, "item.completed", spawn("t1", "t2"))
        events = subagent_events(self.team, "item.completed", wait(t1=("errored", "quota"), t2=("running", "")))
        self.assertEqual([(e["id"], e["state"]) for e in events], [("t1", "failed")])
        self.assertEqual(subagent_events(self.team, "item.completed", wait(t1=("shutdown", ""))), [])

    def test_activity_items_start_and_end_by_thread(self) -> None:
        start = {"type": "sub_agent_activity", "kind": "started", "agent_thread_id": "t9", "agent_path": "/root/turns"}
        [started] = subagent_events(self.team, "item.completed", start)
        self.assertEqual(started["role"], "turns")
        [ended] = subagent_events(self.team, "item.completed", {**start, "kind": "completed"})
        self.assertEqual(ended["state"], "done")

    def test_the_app_server_shape_is_read_too(self) -> None:
        item = exec_item({"type": "collabAgentToolCall", "id": "c1", "tool": "spawn_agent", "status": "completed",
                          "receiverThreadIds": ["t1"], "prompt": "Mira", "agentsStates": {"t1": {"status": "running"}}})
        assert item is not None
        [started] = subagent_events(self.team, "item.completed", item)
        self.assertEqual(started["id"], "t1")
        activity = exec_item({"type": "subAgentActivity", "id": "a", "kind": "completed", "agentThreadId": "t1"})
        assert activity is not None
        self.assertEqual(subagent_events(self.team, "item.completed", activity)[0]["state"], "done")


if __name__ == "__main__":
    unittest.main()
