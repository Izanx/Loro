"""«Bots», block 5: what wakes a post besides its time, watched by code (no model, no quota).

- The start of the owner's day, a new commit or branch, a declared check that failed in the owner's turn, the disk
  almost full and an engine's quota under 20 %.
- What arrives within a few minutes wakes a post once, with every reason; a post can act only on events.
- Low disk and quota are told when they cross, not every round; a post's own work never wakes another post.
"""

import asyncio
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import arequest, wait_until
from test_turn_shown_from_start import ServerCase, git

from loro_api import i18n, team_triggers
from loro_api.scheduler import ScheduleStore
from loro_api.team_triggers import GROUP_SECONDS, Triggers

NOW = datetime(2026, 12, 22, 9, 0)


def post(post_id: str, events: list[str], project: str = "/p", **extra: Any) -> dict[str, Any]:
    return {"id": post_id, "name": f"Puesto {post_id}", "enabled": True, "project": project, "events": events,
            "engine": "agy", **extra}


class TriggerCase(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.triggers = Triggers(self.root / "team-triggers.json")


class EventsTests(TriggerCase):
    def test_only_known_events_each_once_in_order(self) -> None:
        self.assertEqual(team_triggers.events_of(["commit", "nope", "day_start", "commit"]), ["day_start", "commit"])
        self.assertEqual(team_triggers.events_of("commit"), [])

    def test_the_day_starts_with_the_first_turn_after_six_hours_and_not_with_the_very_first(self) -> None:
        tasks = [post("a", ["day_start"]), post("b", ["commit"]), post("c", ["day_start"], enabled=False),
                 {**post("d", ["day_start"]), "name": ""}]
        self.assertFalse(self.triggers.owner_turn(tasks, NOW))
        self.assertFalse(self.triggers.owner_turn(tasks, NOW + timedelta(hours=5)))
        again = Triggers(self.root / "team-triggers.json")  # a restart remembers when the owner was last seen
        self.assertTrue(again.owner_turn(tasks, NOW + timedelta(hours=11, minutes=1)))
        self.assertEqual(list(again.pending), ["a"])  # paused posts, other events and plain tasks are not woken

    def test_what_arrives_within_the_grouping_time_wakes_a_post_once_with_every_reason(self) -> None:
        tasks = [post("a", ["commit", "check_failed"])]
        self.triggers.wake(tasks, "commit", "uno", "/p", now=100)
        self.triggers.wake(tasks, "check_failed", "dos", "/p", now=150)
        self.triggers.wake(tasks, "commit", "uno", "/p", now=160)
        self.assertEqual(self.triggers.due(now=100 + GROUP_SECONDS - 1), [])
        self.assertEqual(self.triggers.due(now=100 + GROUP_SECONDS), [("a", ["uno", "dos"])])
        self.triggers.started("a")
        self.assertEqual(self.triggers.due(now=10_000), [])

    def test_the_events_of_a_project_wake_only_the_posts_of_that_project(self) -> None:
        tasks = [post("a", ["commit"], "/p"), post("b", ["commit"], "/otro")]
        self.assertEqual(self.triggers.wake(tasks, "commit", "x", "/p"), ["a"])

    def test_a_post_that_could_not_start_tries_again_and_at_last_gives_up(self) -> None:
        self.triggers.wake([post("a", ["commit"])], "commit", "x", "/p")
        for _ in range(team_triggers.GIVE_UP_ROUNDS - 1):
            self.assertFalse(self.triggers.refused("a"))
        self.assertTrue(self.triggers.refused("a"))
        self.assertEqual(self.triggers.pending, {})

    def test_a_restart_within_the_grouping_time_keeps_the_woken_posts_and_their_reasons(self) -> None:
        tasks = [post("a", ["commit"]), post("b", ["commit"])]
        self.triggers.wake(tasks, "commit", "uno", "/p", now=1000)
        self.triggers.started("b")  # «b» already acted: it must not come back
        later = Triggers(self.root / "team-triggers.json")
        self.assertEqual(later.due(now=1000 + GROUP_SECONDS - 1), [])  # the window is still counted from the event
        self.assertEqual(later.due(now=1000 + GROUP_SECONDS), [("a", ["uno"])])
        later.started("a")
        self.assertEqual(Triggers(self.root / "team-triggers.json").pending, {})

    def test_the_owners_activity_and_the_repositories_seen_do_not_drop_the_woken_posts(self) -> None:
        self.triggers.wake([post("a", ["day_start"])], "day_start", "día", now=1000)
        self.triggers.owner_turn([], NOW)  # another write of the same file
        self.assertEqual(list(Triggers(self.root / "team-triggers.json").pending), ["a"])

    def test_a_damaged_entry_is_dropped_and_the_rest_kept(self) -> None:
        (self.root / "team-triggers.json").write_text(json.dumps({"pending": {
            "a": {"since": 5, "reasons": ["x"]}, "b": {"reasons": "nope"}, "c": "nope"}}), encoding="utf-8")
        self.assertEqual(list(Triggers(self.root / "team-triggers.json").pending), ["a"])

    def test_a_post_deleted_or_paused_meanwhile_is_forgotten(self) -> None:
        self.triggers.wake([post("a", ["commit"]), post("b", ["commit"])], "commit", "x", "/p")
        self.triggers.forget(["b"])
        self.assertEqual(list(self.triggers.pending), ["b"])


class RepositoryTests(TriggerCase):
    def setUp(self) -> None:
        super().setUp()
        self.project = self.root / "repo"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "t@example.com")
        git(self.project, "config", "user.name", "T")
        (self.project / "a.txt").write_text("a\n", encoding="utf-8")
        git(self.project, "add", ".")
        git(self.project, "commit", "-qm", "primero")
        self.tasks = [post("c", ["commit"], str(self.project)), post("r", ["branch"], str(self.project))]

    def commit(self, message: str) -> None:
        (self.project / "a.txt").write_text(message, encoding="utf-8")
        git(self.project, "commit", "-qam", message)

    def test_the_first_look_learns_and_a_new_commit_wakes_with_its_subject(self) -> None:
        self.triggers.watch_repos(self.tasks)
        self.assertEqual(self.triggers.pending, {})
        self.commit("arregla el login")
        self.triggers.watch_repos(self.tasks)
        self.assertEqual(list(self.triggers.pending), ["c"])
        self.assertIn("arregla el login", self.triggers.pending["c"]["reasons"][0])
        self.triggers.started("c")
        self.triggers.watch_repos(self.tasks)  # nothing new: nothing woken
        self.assertEqual(self.triggers.pending, {})

    def test_several_commits_wake_with_the_exact_range_to_review(self) -> None:
        self.triggers.watch_repos(self.tasks)
        before = subprocess.run(["git", "-C", str(self.project), "rev-parse", "--short=8", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.commit("uno")
        self.commit("dos")
        self.commit("tres")
        head = subprocess.run(["git", "-C", str(self.project), "rev-parse", "--short=8", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.triggers.watch_repos(self.tasks)
        reason = self.triggers.pending["c"]["reasons"][0]
        self.assertIn(f"{before}..{head}", reason)
        self.assertIn("tres", reason)
        self.assertIn("3", reason)

    def test_a_commit_made_while_loro_was_off_is_seen_on_the_next_start(self) -> None:
        self.triggers.watch_repos(self.tasks)
        self.commit("mientras tanto")
        later = Triggers(self.root / "team-triggers.json")
        later.watch_repos(self.tasks)
        self.assertEqual(list(later.pending), ["c"])

    def test_commits_of_several_rounds_grow_one_range(self) -> None:
        self.triggers.watch_repos(self.tasks)
        first = git(self.project, "rev-parse", "HEAD").strip()
        for name in ("uno", "dos", "tres"):
            git(self.project, "commit", "-q", "--allow-empty", "-m", name)
            self.triggers.watch_repos(self.tasks)
        again = Triggers(self.triggers.path)  # and a restart in between keeps where the range begins
        git(self.project, "commit", "-q", "--allow-empty", "-m", "cuatro")
        again.watch_repos(self.tasks)
        (reason,) = again.pending["c"]["reasons"]
        self.assertIn("4 new commits", reason)
        self.assertIn(first[:8] + "..", reason)

    def test_another_branch_and_a_commit_between_two_looks_wake_both(self) -> None:
        self.triggers.watch_repos(self.tasks)
        git(self.project, "checkout", "-qb", "feature")
        self.triggers.looked_at -= 5
        git(self.project, "commit", "-q", "--allow-empty", "-m", "nuevo")
        self.triggers.watch_repos(self.tasks)
        self.assertEqual(sorted(self.triggers.pending), ["c", "r"])

    def test_another_branch_wakes_the_branch_posts_not_the_commit_ones(self) -> None:
        self.triggers.watch_repos(self.tasks)
        git(self.project, "checkout", "-qb", "feature")
        self.triggers.watch_repos(self.tasks)
        self.assertEqual(list(self.triggers.pending), ["r"])
        self.assertIn("feature", self.triggers.pending["r"]["reasons"][0])


class ResourceTests(TriggerCase):
    def test_a_full_disk_is_told_once_and_again_only_after_it_recovered(self) -> None:
        tasks = [post("d", ["disk_low"], str(self.root))]
        with mock.patch.object(team_triggers, "disk_low", return_value=3):
            self.triggers.watch_disk(tasks, self.root)
            self.triggers.started("d")
            self.triggers.watch_disk(tasks, self.root)
            self.assertEqual(self.triggers.pending, {})
        with mock.patch.object(team_triggers, "disk_low", return_value=None):
            self.triggers.watch_disk(tasks, self.root)
        with mock.patch.object(team_triggers, "disk_low", return_value=2):
            self.triggers.watch_disk(tasks, self.root)
        self.assertIn("2 GB", self.triggers.pending["d"]["reasons"][0])

    def test_nobody_listening_reads_no_disk_and_no_quota(self) -> None:
        asked: list[str] = []

        async def remaining(engine: str, model: str) -> int:
            asked.append(engine)
            return 5

        with mock.patch.object(team_triggers, "disk_low", side_effect=AssertionError("read")):
            self.triggers.watch_disk([post("a", ["commit"])], self.root)
        asyncio.run(self.triggers.watch_quotas([post("a", ["commit"])], ["claude"], {}, remaining))
        self.assertEqual(asked, [])

    def test_a_quota_under_twenty_percent_is_told_when_it_crosses_and_read_at_most_every_ten_minutes(self) -> None:
        values = {"claude": 12, "codex": 80}
        asked: list[str] = []

        async def remaining(engine: str, model: str) -> int:
            asked.append(engine)
            return values[engine]

        tasks = [post("q", ["quota_low"])]
        asyncio.run(self.triggers.watch_quotas(tasks, ["claude", "codex"], {"claude": "Claude"}, remaining))
        self.assertEqual(self.triggers.pending["q"]["reasons"], ["Claude has 12 % of its quota left"])
        asyncio.run(self.triggers.watch_quotas(tasks, ["claude", "codex"], {}, remaining))
        self.assertEqual(len(asked), 2)  # not read again so soon
        self.triggers.started("q")
        self.triggers.quota_read_at = float("-inf")
        asyncio.run(self.triggers.watch_quotas(tasks, ["claude", "codex"], {}, remaining))
        self.assertEqual(self.triggers.pending, {})  # still low: already told

    def test_the_first_quota_read_happens_even_when_the_machine_just_booted(self) -> None:
        """`monotonic()` counts from boot: a fresh Linux machine (4 minutes up) skipped the first read for ten minutes."""
        async def remaining(engine: str, model: str) -> int:
            return 5

        with mock.patch.object(team_triggers.time, "monotonic", return_value=240.0):
            asyncio.run(self.triggers.watch_quotas([post("q", ["quota_low"])], ["claude"], {}, remaining))
        self.assertIn("q", self.triggers.pending)


class OwnerTurnTests(TriggerCase):
    def run_turn(self, events: list[dict[str, Any]], tasks: list[dict[str, Any]], checks: list[dict[str, str]]) -> None:
        self.triggers.tasks = lambda: tasks

        async def stream():  # type: ignore[no-untyped-def]
            for event in events:
                yield event

        async def consume() -> list[dict[str, Any]]:
            return [event async for event in self.triggers.observed(stream(), project="/p")]

        with mock.patch("loro_api.case_bank.declared_checks", return_value=checks):
            self.assertEqual(asyncio.run(consume()), events)  # the owner's turn passes unchanged

    def test_a_declared_check_that_failed_in_the_owners_turn_wakes_the_posts_of_the_project(self) -> None:
        events = [{"type": "status", "state": "tool", "command": "npm test -- --watch=false", "step_state": "FAILED"},
                  {"type": "status", "state": "tool", "command": "ls", "step_state": "FAILED"},
                  {"type": "status", "state": "tool", "command": "npm run lint", "step_state": "DONE", "exit_code": 0},
                  {"type": "done", "response": "ok"}]
        checks = [{"name": "test", "command": "npm test"}, {"name": "lint", "command": "npm run lint"}]
        self.run_turn(events, [post("g", ["check_failed"]), post("o", ["check_failed"], "/otro")], checks)
        self.assertEqual(self.triggers.pending["g"]["reasons"], ["A check failed: test"])
        self.assertNotIn("o", self.triggers.pending)

    def test_a_failed_command_the_project_does_not_declare_wakes_nobody(self) -> None:
        events = [{"type": "status", "command": "ls nope", "step_state": "FAILED"}, {"type": "done"}]
        self.run_turn(events, [post("g", ["check_failed"])], [{"name": "test", "command": "npm test"}])
        self.assertEqual(self.triggers.pending, {})


class EventPostStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = ScheduleStore(Path(folder.name) / "schedules.json")

    def fields(self, **extra: Any) -> dict[str, Any]:
        return {"prompt": "revisa", "project": "/p", "engine": "agy", "kind": "event", "name": "Guardián",
                "events": ["commit"], **extra}

    def test_a_post_may_act_only_on_events_and_the_clock_never_runs_it(self) -> None:
        task = self.store.add(self.fields(), NOW)
        self.assertEqual((task["next_run"], task["events"]), ("", ["commit"]))
        self.assertEqual(self.store.due(NOW + timedelta(days=30)), [])
        self.store.ran(task["id"], "started", NOW)
        self.assertTrue(self.store.get(task["id"])["enabled"])  # unlike a one-off, it is not done after a run
        self.store.set_enabled(task["id"], False, NOW)
        self.assertTrue(self.store.set_enabled(task["id"], True, NOW)["enabled"])
        edited = self.store.replace(task["id"], self.fields(events=["commit", "branch"]), NOW)
        self.assertEqual((edited["next_run"], edited["events"]), ("", ["commit", "branch"]))

    def test_only_a_post_with_something_to_wake_it_may_have_no_time(self) -> None:
        for wrong in (self.fields(events=[]), self.fields(name=""), self.fields(events=["nope"])):
            with self.assertRaises(ValueError):
                self.store.add(wrong, NOW)

    def test_a_scheduled_post_woken_by_an_event_keeps_its_time(self) -> None:
        task = self.store.add(self.fields(kind="daily", time="08:30"), NOW)
        self.store.woke(task["id"], "started", NOW + timedelta(hours=1))
        again = self.store.get(task["id"])
        self.assertEqual((again["next_run"], again["last_status"]), (task["next_run"], "started"))

    def test_a_plain_task_never_listens_to_events(self) -> None:
        task = self.store.add({**self.fields(kind="daily", time="08:30"), "name": ""}, NOW)
        self.assertEqual(task["events"], [])


class WokenPostTests(ServerCase):
    scenario = "ok"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)

    async def test_a_commit_wakes_a_post_that_acts_only_on_events_and_it_is_told_why(self) -> None:
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "revisa el último commit", "project": str(self.project), "engine": "agy", "kind": "event",
            "name": "Revisor", "events": ["commit", "nope"]})
        self.assertEqual(code, 200, task)
        self.assertEqual((task["events"], task["next_run"]), (["commit"], ""))
        with mock.patch.object(team_triggers, "GROUP_SECONDS", 0):
            await self.app.state.run_due_tasks()  # the first look only learns where the project stands
            self.assertEqual(self.adapter.calls, [])
            (self.project / "nuevo.txt").write_text("x\n", encoding="utf-8")
            git(self.project, "add", ".")
            git(self.project, "commit", "-qm", "añade nuevo")
            head = subprocess.run(["git", "-C", str(self.project), "rev-parse", "--short=8", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()
            await self.app.state.run_due_tasks()
        await wait_until(lambda: bool(self.adapter.calls), "the woken post reaching the engine")
        await self.idle()
        prompt = self.adapter.calls[0]["prompt"]
        self.assertIn(head, prompt)
        self.assertIn("añade nuevo", prompt)
        listed = json.loads((self.root / "data" / "schedules.json").read_text(encoding="utf-8"))
        self.assertEqual(listed[0]["last_status"], "reported")  # it finished: «Started» was only the launch
        self.assertTrue(listed[0]["enabled"])


if __name__ == "__main__":
    unittest.main()
