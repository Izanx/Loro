"""Antigravity's subagents: one id each from launch to end, state from what agy writes down (not from the launch step)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api import i18n
from loro_api.adapters.agy import CHILD_NOTICE_GRACE, _AgySubagents
from loro_api.agy_subagents import LaunchLog

ROOT = "root-1"


def planner(step: int, *roles: str) -> dict[str, Any]:
    return {"step_index": step, "type": "PLANNER_RESPONSE", "created_at": "2026-12-23T07:16:37Z",
            "tool_calls": [{"name": "invoke_subagent", "args": {"Role": role, "TypeName": "self", "Prompt": "…"}}
                           for role in roles]}


def created(step: int, child: str) -> dict[str, Any]:
    return {"step_index": step, "type": "GENERIC", "status": "DONE",
            "content": f'Created the following subagent:\n{{\n  "conversationId": "{child}"\n}}\nThe subagent will…'}


def notice(step: int, sender: str, content: str) -> dict[str, Any]:
    return {"step_index": step, "type": "SYSTEM_MESSAGE", "created_at": "2026-12-23T07:20:43Z",
            "content": "The following is a <SYSTEM_MESSAGE> not actually sent by the user.\n\n<SYSTEM_MESSAGE>\n"
                       f"[Message] timestamp=2026-12-23T07:20:43Z sender={sender} priority=MESSAGE_PRIORITY_HIGH "
                       f"content={content}\n</SYSTEM_MESSAGE>"}


def failure(step: int, child: str) -> dict[str, Any]:
    return notice(step, "system", f'The subagent Zone 1 (self) with id "{child}" encountered an error and has either '
                                  "stopped or failed to start execution: RESOURCE_EXHAUSTED (code 429): exhausted.")


class Agy:
    """A fake ~/.gemini/antigravity-cli: the parent's transcript and the children's summaries and transcripts."""

    def __init__(self, tmp: str) -> None:
        self.dir = Path(tmp)
        self.transcript = self.dir / "brain" / ROOT / ".system_generated" / "logs" / "transcript.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.transcript.write_text(json.dumps(planner(1, "From an earlier turn")) + "\n")
        conn = sqlite3.connect(self.dir / "conversation_summaries.db")
        conn.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, status TEXT, "
                     "step_count INTEGER, not_fully_idle NUMERIC, killed NUMERIC)")
        conn.commit()
        conn.close()

    def write(self, *entries: dict[str, Any]) -> None:
        with self.transcript.open("a") as fh:
            fh.writelines(json.dumps(e) + "\n" for e in entries)

    def child(self, cid: str, *, running: bool, steps: int = 0, killed: bool = False, last: str = "") -> None:
        conn = sqlite3.connect(self.dir / "conversation_summaries.db")
        conn.execute("INSERT OR REPLACE INTO conversation_summaries VALUES (?, ?, ?, ?, ?)",
                     (cid, "CASCADE_RUN_STATUS_RUNNING" if running else "CASCADE_RUN_STATUS_IDLE", steps,
                      int(running), int(killed)))
        conn.commit()
        conn.close()
        if last:
            log = self.dir / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(json.dumps({"tool_calls": [{"name": "read_file", "args": {"Path": last}}]}) + "\n")


class LiveTurnTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.agy = Agy(self.tmp.name)
        self.now = 0.0
        self.runtime: dict[str, Any] = {}
        self.team = _AgySubagents(self.runtime, self.agy.transcript, agy_dir=self.agy.dir, clock=lambda: self.now)
        self.events: list[dict[str, Any]] = []

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def poll(self) -> str | None:
        events, summary = self.team.poll()
        self.events += events
        return summary

    def test_a_subagent_keeps_one_id_and_is_not_finished_by_its_launch(self) -> None:
        self.agy.write(planner(5, "Revisor"))
        self.poll()
        self.agy.write(created(6, "child-1"))
        self.agy.child("child-1", running=True, steps=3, last="/repo/agy.py")
        self.assertEqual(self.poll(), i18n.t("One subagent still working"))
        self.agy.write(notice(9, "child-1", "Dos fallos encontrados."))
        self.agy.child("child-1", running=False, steps=8)
        self.poll()
        self.assertEqual({e["id"] for e in self.events}, {"agy:5:0"})  # the earlier turn's launch is not read
        self.assertEqual([e["state"] for e in self.events], ["running", "running", "done"])
        self.assertEqual(self.events[1]["last_action"]["detail"], "agy.py")
        self.assertEqual((self.events[2]["report"], self.events[2]["tool_count"]), ("Dos fallos encontrados.", 8))
        self.assertEqual(len(self.runtime["subagents"]), 1)

    def test_parallel_children_match_their_own_launch(self) -> None:
        self.agy.write(planner(5, "Zona 1", "Zona 2"), created(6, "c1"), created(7, "c2"))
        self.agy.child("c1", running=True)
        self.agy.child("c2", running=True)
        self.poll()
        self.agy.write(failure(9, "c2"), notice(10, "c1", "Hecho."))
        self.poll()
        subs = {s["role"]: s for s in self.runtime["subagents"]}
        self.assertEqual((subs["Zona 1"]["state"], subs["Zona 1"]["report"]), ("done", "Hecho."))
        self.assertEqual(subs["Zona 2"]["state"], "failed")
        self.assertIn("RESOURCE_EXHAUSTED", subs["Zona 2"]["report"])

    def test_an_idle_child_without_notice_ends_after_a_grace(self) -> None:
        self.agy.write(planner(5, "Revisor"), created(6, "c1"))
        self.agy.child("c1", running=False)
        self.poll()
        self.assertEqual(self.runtime["subagents"][0]["state"], "running")
        self.now += CHILD_NOTICE_GRACE
        self.poll()
        self.assertEqual(self.runtime["subagents"][0]["state"], "done")

    def test_a_half_written_line_waits_for_the_rest(self) -> None:
        line = json.dumps(planner(5, "Revisor"))
        with self.agy.transcript.open("a") as fh:
            fh.write(line[:20])
        self.poll()
        with self.agy.transcript.open("a") as fh:
            fh.write(line[20:] + "\n")
        self.poll()
        self.assertEqual([s["id"] for s in self.runtime["subagents"]], ["agy:5:0"])

    def test_a_cut_turn_fails_what_still_runs(self) -> None:
        self.agy.write(planner(5, "Revisor"))
        self.poll()
        [ended] = self.team.close(True)
        self.assertEqual((ended["id"], ended["state"]), ("agy:5:0", "failed"))
        self.assertEqual(self.team.close(True), [])


class LaunchLogTests(unittest.TestCase):
    def test_a_restart_stops_them_all_and_generic_roles_get_a_name(self) -> None:
        log = LaunchLog()
        [sub] = log.feed(planner(3, "self"))
        self.assertEqual(sub["role"], i18n.t("Subagent"))
        log.feed(notice(4, "system", "[Notice] All your subagents and background tasks have been stopped due to …"))
        self.assertEqual(sub["state"], "failed")


if __name__ == "__main__":
    unittest.main()
