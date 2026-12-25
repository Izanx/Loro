"""«Bots», block 3: a post is held to its mandate by Loro, not by asking the model nicely.

- It works only in a copy, and no engine started there can push (fetch still works).
- What it changes beyond its mandate (any file when it may only read, more files than its limit) is discarded, and
  the owner is told.
- It is stopped at its time limit, and it skips its turn once its runs for the hour or the day are used.
"""

import asyncio
import json
import os
import subprocess
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import arequest, wait_until
from fakes import ScriptedAdapter
from test_turn_shown_from_start import ServerCase, git

from loro_api import project_secrets, system_limits, team_posts
from loro_api.routes import schedules as schedule_routes


class PostAdapter(ScriptedAdapter):
    """Edits `edits` files, tries to push, and keeps the environment it was given, like a real engine would."""

    def __init__(self) -> None:
        super().__init__("ok")
        self.edits = 0
        self.push: subprocess.CompletedProcess[str] | None = None
        self.env: dict[str, str] = {}
        self.hang = False
        self.given = ""
        self.held = False
        self.unsealed_push: subprocess.CompletedProcess[str] | None = None
        self.unsealed_remote = ""

    async def stream_prompt(self, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        workdir = str(kwargs.get("workdir") or ".")
        self.env = project_secrets.environment(workdir)
        yield {"type": "init", "conversation_id": self.conversation_id}
        for index in range(self.edits):
            (Path(workdir) / f"post-{index}.txt").write_text("cambio\n", encoding="utf-8")
        self.push = await asyncio.to_thread(
            subprocess.run, ["git", "-C", workdir, "push", "origin", "HEAD:refs/heads/from-post"],
            capture_output=True, text=True, env=self.env, timeout=30)
        self.held = system_limits.applies(workdir)
        if self.unsealed_remote:  # block 13: an agent that drops the seal's variables, held by the system instead
            cmd, env = system_limits.wrap(["git", "-C", workdir, "push", self.unsealed_remote, "HEAD:refs/heads/escaped"],
                                          workdir, "agy", dict(os.environ))
            self.unsealed_push = await asyncio.to_thread(subprocess.run, cmd, capture_output=True, text=True, env=env,
                                                         timeout=30)
        if self.hang:
            kwargs["ctx"].runtime["prompt"] = kwargs["prompt"]  # as every engine does
            self.given = kwargs["prompt"]
            while not self.release.is_set():
                if kwargs["ctx"].runtime.get("cancel_requested"):
                    yield {"type": "cancelled", "message": "Run cancelled"}
                    return
                await asyncio.sleep(0.02)
        yield {"type": "delta", "text": "Todo revisado."}
        yield {"type": "done", "conversation_id": self.conversation_id, "response": "Todo revisado.",
               "usage": {"input_tokens": 1200, "output_tokens": 300}}


class ContainmentTests(ServerCase):
    scenario = "ok"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.adapter.__class__ = PostAdapter  # the registry already holds this object
        PostAdapter.__init__(self.adapter)  # type: ignore[misc]
        self.remote = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True, capture_output=True)
        git(self.project, "remote", "add", "origin", str(self.remote))
        git(self.project, "push", "-q", "origin", "main")
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)

    async def make_post(self, **mandate: Any) -> dict[str, Any]:
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "revisa la calidad", "project": str(self.project), "engine": "agy", "kind": "daily",
            "time": "03:00", "name": "Guardián", "mandate": mandate})
        self.assertEqual(code, 200, task)
        return task

    async def act_now(self, task: dict[str, Any]) -> None:
        code, body, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
        self.assertEqual(code, 200, body)
        await wait_until(lambda: bool(self.adapter.calls), "the post reaching the engine")
        await self.idle()
        await asyncio.sleep(0.2)

    def notes(self) -> list[dict[str, Any]]:
        listed = self.root / "data" / "schedule-results.json"
        return json.loads(listed.read_text(encoding="utf-8")) if listed.exists() else []

    def remote_branches(self) -> str:
        return subprocess.run(["git", "-C", str(self.remote), "branch", "--list"], capture_output=True, text=True).stdout

    async def test_a_post_works_in_a_copy_is_told_its_mandate_and_cannot_push(self) -> None:
        await self.act_now(await self.make_post())
        call = self.adapter.calls[0]
        self.assertNotEqual(Path(call["workdir"]).resolve(), self.project)
        self.assertIn("Guardián", call["prompt"])
        self.assertEqual(self.adapter.env.get("GIT_CONFIG_KEY_0"), "url.loro-post-may-not-push:.pushInsteadOf")
        self.assertNotEqual(self.adapter.push.returncode, 0, self.adapter.push.stdout)
        self.assertNotIn("from-post", self.remote_branches())
        # Sealed only while it works: the owner's own folder, and the copy afterwards, push as usual.
        self.assertEqual(team_posts.sealed_environment(self.project), {})
        self.assertEqual(team_posts.sealed_environment(call["workdir"]), {})

    @unittest.skipUnless(system_limits.platform_kind() == "macos" and system_limits.check(force=True)[0],
                         "needs sandbox-exec")
    async def test_the_system_holds_a_post_even_without_the_seal(self) -> None:
        outside = Path("/Users/Shared") / f"loro-post-remote-{os.getpid()}.git"  # not a folder the profile lets write
        subprocess.run(["git", "init", "-q", "--bare", str(outside)], check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["rm", "-rf", str(outside)], check=False)
        self.adapter.unsealed_remote = str(outside)
        await self.act_now(await self.make_post())
        self.assertTrue(self.adapter.held)
        assert self.adapter.unsealed_push is not None
        self.assertNotEqual(self.adapter.unsealed_push.returncode, 0)
        self.assertNotIn("escaped", subprocess.run(["git", "-C", str(outside), "branch", "--list"],
                                                   capture_output=True, text=True).stdout)
        self.assertFalse(system_limits.applies(self.project))  # the owner's own turns are not held by default

    async def test_a_post_that_fails_before_launching_gives_its_turn_back(self) -> None:
        """REV10-M3: a failure between the reservation and the launch left a phantom turn until a restart."""
        task = await self.make_post()
        with mock.patch.object(team_posts, "brief", side_effect=RuntimeError("it fell")), \
                self.assertRaises(RuntimeError):
            await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
        code, status, _ = await arequest(self.app, "GET", "/status", token=self.token)
        self.assertEqual(code, 200)
        self.assertFalse((status.get("active_run") or {}).get("running"), status)
        await self.act_now(task)  # the project is free: it reaches the engine
        self.assertTrue(self.adapter.calls)

    async def test_a_plain_task_is_not_sealed(self) -> None:
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "revisa", "project": str(self.project), "engine": "agy", "kind": "daily", "time": "03:00"})
        self.assertEqual(code, 200)
        await self.act_now(task)
        self.assertNotIn("GIT_CONFIG_KEY_0", self.adapter.env)

    async def test_a_read_only_post_that_changes_files_has_them_discarded_and_says_so(self) -> None:
        self.adapter.edits = 2
        await self.act_now(await self.make_post())
        self.assertIsNone(self.copy_of(self.adapter.conversation_id), "nothing is left waiting to be applied")
        self.assertFalse((self.project / "post-0.txt").exists())
        titles = [note["title"] for note in self.notes()]
        self.assertTrue(any("Guardián" in title and ("mandato" in title or "mandate" in title) for title in titles), titles)

    async def test_a_post_that_may_write_keeps_its_changes_within_its_limit(self) -> None:
        self.adapter.edits = 2
        await self.act_now(await self.make_post(write="copy", max_files=2))
        self.assertIsNotNone(self.copy_of(self.adapter.conversation_id), "its changes wait for the owner")
        self.assertEqual(self._store().all()[0]["last_status"], "reported", "«Started» is only the launch")

    async def test_the_team_card_shows_the_face_the_last_runs_and_what_they_spent(self) -> None:
        task = await self.make_post()
        self.assertEqual(task["avatar"], "", "no face chosen: the clients pick one from the name")
        await self.act_now(task)
        code, listed, _ = await arequest(self.app, "GET", "/schedules", token=self.token)
        self.assertEqual(code, 200)
        (card,) = listed["tasks"]
        self.assertFalse(card["working"])
        (run,) = card["recent_results"]
        self.assertEqual((run["outcome"], run["tokens"]), ("reported", 1500))
        body = {"prompt": "revisa", "project": str(self.project), "engine": "agy", "kind": "daily", "time": "03:00",
                "name": "Guardián", "avatar": "detective"}
        code, edited, _ = await arequest(self.app, "PUT", f"/schedules/{task['id']}", token=self.token, body=body)
        self.assertEqual((code, edited["avatar"]), (200, "detective"))
        code, edited, _ = await arequest(self.app, "PUT", f"/schedules/{task['id']}", token=self.token,
                                         body={**body, "avatar": "<script>"})
        self.assertEqual(edited["avatar"], "", "only the known faces")

    async def test_what_waited_in_its_copy_is_neither_counted_nor_thrown_away(self) -> None:
        """ORQ-3: a post that always goes on in the same conversation; the owner asked for something in that chat."""
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "revisa", "project": str(self.project), "engine": "agy", "kind": "daily", "time": "03:00",
            "name": "Guardián", "same_conversation": True, "mandate": {"write": "none"}})
        self.assertEqual(code, 200)
        await self.act_now(task)
        copy = self.copy_of(self.adapter.conversation_id)
        assert copy is not None
        (Path(copy["workdir"]) / "del-dueño.txt").write_text("arreglo\n", encoding="utf-8")
        await self.act_now(task)
        self.assertEqual((Path(copy["workdir"]) / "del-dueño.txt").read_text(encoding="utf-8"), "arreglo\n")
        self.assertFalse(any("mandato" in n["title"] or "mandate" in n["title"] for n in self.notes()), self.notes())
        self.adapter.edits = 1  # now it does go beyond: only its own goes, and a patch of it is kept
        await self.act_now(task)
        self.assertTrue((Path(copy["workdir"]) / "del-dueño.txt").exists())
        self.assertFalse((Path(copy["workdir"]) / "post-0.txt").exists())
        (saved,) = (self.root / "data" / "copies-removed").glob("*.patch")
        self.assertIn(b"post-0.txt", saved.read_bytes())
        self.assertNotIn("dueño", saved.read_text(encoding="utf-8"))

    async def test_what_woke_a_post_waits_while_its_runs_are_used(self) -> None:
        """ORQ-6: with its runs spent, the commits that arrived were never reviewed."""
        task = await self.make_post(max_runs_hour=1, max_runs_day=2)
        self._store().update(task["id"], events=["commit"], recent_runs=[datetime.now().isoformat(timespec="minutes")])
        triggers = self.app.state.team_triggers
        triggers.wake([self._store().get(task["id"])], "commit", "New commit abc", now=0)
        await self.app.state.run_due_tasks()
        self.assertEqual(self.adapter.calls, [])
        self.assertEqual(list(triggers.pending), [task["id"]])
        self.assertEqual(self._store().get(task["id"])["last_status"], "throttled")
        self._store().update(task["id"], recent_runs=[])
        await self.app.state.run_due_tasks()
        await wait_until(lambda: bool(self.adapter.calls), "the post, once it has a free run")
        self.assertIn("New commit abc", self.adapter.calls[0]["prompt"])
        await self.idle()

    async def test_more_files_than_its_limit_are_discarded(self) -> None:
        self.adapter.edits = 3
        await self.act_now(await self.make_post(write="copy", max_files=2))
        self.assertIsNone(self.copy_of(self.adapter.conversation_id))
        self.assertTrue(any("3" in note["detail"] for note in self.notes()), self.notes())

    async def test_a_post_is_stopped_at_its_time_limit(self) -> None:
        self.adapter.hang = True
        stopped = mock.AsyncMock(return_value=True)
        with mock.patch.object(schedule_routes, "SECONDS_PER_MINUTE", 0.05), \
                mock.patch("loro_api.run_service.RunService.cancel_run", stopped):
            task = await self.make_post(max_minutes=1)
            code, _, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
            self.assertEqual(code, 200)
            await wait_until(lambda: stopped.await_count > 0, "the time limit stopping the post")
            await wait_until(lambda: any("tope" in n["title"] or "time limit" in n["title"] for n in self.notes()),
                             "the note about the time limit")
        self.adapter.release.set()
        await self.idle()
        self.assertEqual(self._store().get(task["id"])["last_status"], "stopped")

    async def _working_post(self) -> dict[str, Any]:
        self.adapter.hang = True
        task = await self.make_post()
        code, _, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
        self.assertEqual(code, 200)
        await wait_until(lambda: bool(self.adapter.calls), "the post at work")
        return task

    async def _history(self, task_id: str) -> list[dict[str, Any]]:
        code, body, _ = await arequest(self.app, "GET", "/schedules", token=self.token)
        self.assertEqual(code, 200)
        shown = next(t for t in body["tasks"] if t["id"] == task_id)
        self.assertFalse(shown["working"])
        return list(shown["recent_results"])

    async def test_while_it_works_only_what_it_was_asked_is_shown(self) -> None:
        task = await self._working_post()
        await wait_until(lambda: "Guardián" in self.adapter.given, "its whole prompt, with Loro's instructions")
        code, body, _ = await arequest(self.app, "GET", f"/status?conversation_id={self.adapter.conversation_id}", token=self.token)
        self.assertEqual(code, 200)
        self.assertEqual(body["active_run"]["prompt"], "revisa la calidad")
        self.assertNotIn("every few steps", self.adapter.calls[-1]["ctx"].system_wrapper)  # nobody watches it work
        self.assertNotIn("cada pocos pasos", self.adapter.calls[-1]["ctx"].system_wrapper)
        self.assertEqual([r["prompt"] for r in body["runs"]], ["revisa la calidad"])
        await arequest(self.app, "POST", f"/schedules/{task['id']}/stop", token=self.token)

    async def test_disabling_a_post_stops_what_it_was_doing(self) -> None:
        task = await self._working_post()
        code, _, _ = await arequest(self.app, "PATCH", f"/schedules/{task['id']}", body={"enabled": False}, token=self.token)
        self.assertEqual(code, 200)
        self.assertEqual([r["outcome"] for r in await self._history(task["id"])], ["cancelled"])
        self.assertFalse(self._store().get(task["id"])["enabled"])
        self.assertEqual(self._store().get(task["id"])["last_status"], "cancelled")
        self.assertEqual(self.notes(), [], "the owner did it: nothing to tell")

    async def test_stop_ends_the_run_and_leaves_the_post_enabled(self) -> None:
        task = await self._working_post()
        code, body, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/stop", token=self.token)
        self.assertEqual((code, body), (200, {"stopped": True}))
        self.assertEqual([r["outcome"] for r in await self._history(task["id"])], ["cancelled"])
        self.assertTrue(self._store().get(task["id"])["enabled"])
        code, body, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/stop", token=self.token)
        self.assertEqual((code, body), (200, {"stopped": False}))

    async def test_a_post_skips_its_turn_when_its_runs_are_used(self) -> None:
        task = await self.make_post(max_runs_hour=1, max_runs_day=2)
        now = datetime.now()
        store = self._store()  # the same file the server reads
        store.update(task["id"], recent_runs=[(now - timedelta(minutes=10)).isoformat(timespec="minutes")],
                     next_run=(now - timedelta(minutes=1)).isoformat(timespec="minutes"))
        await self.app.state.run_due_tasks()
        await asyncio.sleep(0.2)
        self.assertEqual(self.adapter.calls, [], "no engine is asked")
        self.assertEqual(store.get(task["id"])["last_status"], "throttled")

    def _store(self) -> Any:
        from loro_api.scheduler import ScheduleStore
        return ScheduleStore(self.root / "data" / "schedules.json")


class LimitTests(ServerCase):
    def test_runs_per_hour_and_per_day(self) -> None:
        now = datetime(2026, 12, 21, 12, 0)
        post = {"name": "P", "mandate": {"max_runs_hour": 2, "max_runs_day": 3}}
        stamp = lambda minutes: (now - timedelta(minutes=minutes)).isoformat(timespec="minutes")  # noqa: E731
        self.assertTrue(team_posts.may_run({**post, "recent_runs": [stamp(30)]}, now))
        self.assertFalse(team_posts.may_run({**post, "recent_runs": [stamp(30), stamp(5)]}, now))
        self.assertFalse(team_posts.may_run({**post, "recent_runs": [stamp(300), stamp(200), stamp(100)]}, now))
        self.assertTrue(team_posts.may_run({**post, "recent_runs": [stamp(2000), stamp(1900), stamp(30)]}, now))
        self.assertEqual(team_posts.recent_runs({"recent_runs": [stamp(2000), "basura", stamp(10)]}, now), [stamp(10)])

    def test_the_seal_covers_the_copy_and_what_is_inside_it_only(self) -> None:
        copy = self.root / "copy"
        (copy / "sub").mkdir(parents=True)
        team_posts.seal(copy)
        self.addCleanup(team_posts.unseal, copy)
        self.assertEqual(team_posts.sealed_environment(copy / "sub"), team_posts.PUSH_BLOCKED)
        self.assertEqual(team_posts.sealed_environment(self.root / "copy-other"), {})
        self.assertEqual(project_secrets.environment(copy)["GIT_CONFIG_VALUE_0"], "")
