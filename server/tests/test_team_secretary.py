"""«Bots», block 4: the secretary and the daily report.

- What the report says is gathered by code; a quiet day is written by code and no engine is asked anything.
- Only when something is new since the last report is a model woken, read only and with the cheapest model.
- A report replaces the previous one in «Waiting for you», stays on the post's card, and is not news the next day.
"""

import asyncio
import json
import unittest
from datetime import datetime
from typing import Any
from unittest import mock

from asgi_client import arequest, wait_until
from test_turn_shown_from_start import ServerCase

from loro_api import secretary, team_posts
from loro_api.scheduler import ResultStore

SECRETARY = {"id": "sec", "name": "Secretario", "template": "secretary"}


class GatherTests(unittest.TestCase):
    def test_news_counts_what_was_not_told_and_the_posts_that_worked(self) -> None:
        inbox = [{"kind": "changes", "title": "Cambios esperando", "detail": "proj · a.py"},
                 {"kind": "background", "title": "Trabajando", "detail": "x"},
                 {"kind": "scheduled", "title": "Secretario ha dado su parte", "detail": "", "source": "sec"}]
        tasks = [SECRETARY, {"id": "g", "name": "Guardián", "recent_runs": ["2026-12-21T03:00"], "last_status": "started"},
                 {"id": "t", "name": "", "recent_runs": ["2026-12-21T03:00"]}]
        facts = secretary.gather(SECRETARY, inbox, tasks, {"claude": 12, "agy": 80, "codex": None}, {"claude": "Claude"})
        self.assertEqual([item["title"] for item in facts["waiting"]], ["Cambios esperando"])  # not its own, not work
        self.assertEqual(facts["posts"], [{"name": "Guardián", "runs": 1, "status": "started"}])
        self.assertEqual(facts["low_quota"], [{"engine": "Claude", "percent": 12}])
        self.assertEqual(facts["new"], 2)
        text = secretary.facts_text(facts)
        self.assertIn("Cambios esperando", text)
        self.assertIn("Guardián", text)
        self.assertIn("Claude", text)

    def test_what_was_told_and_runs_before_the_last_report_are_not_news(self) -> None:
        inbox = [{"kind": "changes", "title": "Cambios esperando", "detail": "proj · a.py"}]
        first = secretary.gather(SECRETARY, inbox, [], {}, {})
        told = {**SECRETARY, **secretary.remembered("parte", first, datetime(2026, 12, 21, 8, 0))}
        tasks = [told, {"id": "g", "name": "Guardián", "recent_runs": ["2026-12-21T03:00"]}]
        again = secretary.gather(told, inbox, tasks, {}, {})
        self.assertEqual(again["new"], 0)
        self.assertIn("Cambios esperando", secretary.quiet_report(again))

    def test_a_long_list_is_cut_and_counted(self) -> None:
        inbox = [{"kind": "scheduled", "title": f"Nota {n}", "detail": ""} for n in range(9)]
        text = secretary.facts_text(secretary.gather(SECRETARY, inbox, [], {}, {}))
        self.assertIn("Nota 5", text)
        self.assertNotIn("Nota 6", text)
        self.assertIn("3", text.splitlines()[-1])

    def test_the_model_is_given_only_the_facts_and_the_owner_note(self) -> None:
        facts = secretary.gather(SECRETARY, [{"kind": "x", "title": "Algo", "detail": ""}], [], {}, {})
        prompt = secretary.model_prompt(facts, "sé breve")
        self.assertIn("Algo", prompt)
        self.assertIn("sé breve", prompt)
        self.assertIn("→", prompt)

    def test_the_secretary_only_reads(self) -> None:
        fields = team_posts.post_fields({"name": "Secretario", "template": "secretary", "mandate": {"write": "copy"}})
        self.assertEqual(fields["mandate"]["write"], "none")

    def test_a_report_replaces_the_previous_one_of_its_post(self) -> None:
        with mock.patch("loro_api.scheduler.atomic_write_text") as write, \
                mock.patch("loro_api.scheduler.read_store") as read:
            stored: list[Any] = []
            read.side_effect = lambda _: list(stored)
            write.side_effect = lambda _, text, **__: stored.__init__(json.loads(text))  # type: ignore[misc]
            notes = ResultStore(mock.MagicMock())
            notes.add("ayer", "", None, "agy", source="sec")
            notes.add("otra", "", None, "agy")
            notes.add("hoy", "", None, "agy", source="sec")
        self.assertEqual([note["title"] for note in stored], ["otra", "hoy"])


class SecretaryRouteTests(ServerCase):
    scenario = "ok"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)
        code, self.task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "Parte diario", "project": str(self.project), "engine": "agy", "kind": "daily", "time": "08:30",
            "name": "Secretario", "template": "secretary"})
        self.assertEqual(code, 200, self.task)

    def notes(self) -> list[dict[str, Any]]:
        listed = self.root / "data" / "schedule-results.json"
        return json.loads(listed.read_text(encoding="utf-8")) if listed.exists() else []

    async def task_now(self) -> dict[str, Any]:
        code, body, _ = await arequest(self.app, "GET", "/schedules", token=self.token)
        self.assertEqual(code, 200)
        return next(task for task in body["tasks"] if task["id"] == self.task["id"])

    async def act_now(self) -> None:
        code, body, _ = await arequest(self.app, "POST", f"/schedules/{self.task['id']}/run", token=self.token)
        self.assertEqual(code, 200, body)

    async def test_a_quiet_day_is_written_by_code_without_asking_any_engine(self) -> None:
        await self.act_now()
        await wait_until(lambda: any(note.get("source") == self.task["id"] for note in self.notes()), "the report note")
        self.assertEqual(self.adapter.calls, [], "no engine was asked")
        task = await self.task_now()
        self.assertIn("\n", task["last_report"]["text"])
        self.assertEqual(task["last_status"], "reported")
        await self.act_now()  # the second report replaces the first
        await asyncio.sleep(0.1)
        self.assertEqual(len([note for note in self.notes() if note.get("source") == self.task["id"]]), 1)

    async def test_with_news_the_cheapest_model_writes_it_read_only(self) -> None:
        # A note the owner has not been told about in a report yet.
        notes = self.root / "data" / "schedule-results.json"
        notes.write_text(json.dumps([{"id": "n1", "title": "Revisión del día después", "detail": "dos fallos",
                                      "conversation_id": None, "engine": "agy", "kind": "review"}]), encoding="utf-8")
        await self.act_now()
        await wait_until(lambda: bool(self.adapter.calls), "the model being asked")
        call = self.adapter.calls[0]
        self.assertIn("Revisión del día después", call["prompt"])
        self.assertEqual(call.get("mode"), "plan")
        await self.idle()
        await wait_until(lambda: any(note.get("source") == self.task["id"] for note in self.notes()), "the report note")
        task = await self.task_now()
        self.assertTrue(task["last_report"]["text"])
        self.assertTrue(task["report_seen"])

    async def test_a_post_that_reads_aloud_leaves_the_text_to_read(self) -> None:
        code, task, _ = await arequest(self.app, "PUT", f"/schedules/{self.task['id']}", token=self.token, body={
            **{key: self.task[key] for key in ("prompt", "project", "engine", "kind", "time")},
            "report": {"notify": True, "voice": True}})
        self.assertEqual(code, 200, task)
        self.assertEqual(task["template"], "secretary")  # an edit that leaves the template out keeps it
        await self.act_now()
        await wait_until(lambda: any(note.get("speech") for note in self.notes()), "the text to read aloud")
        code, inbox, _ = await arequest(self.app, "GET", "/inbox", token=self.token)
        self.assertEqual(code, 200)
        self.assertTrue(any(item.get("speech", "").startswith("Secretario") for item in inbox["items"]), inbox)
