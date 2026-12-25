"""«Bots», block 8: autonomy by hand, the three histories of a post, the proposal of more room (never raised by
Loro alone) and a post whose model is gone."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import arequest, wait_until
from fakes import ScriptedAdapter
from test_turn_shown_from_start import ServerCase, git

from loro_api import i18n, team_posts
from loro_api.team_history import STREAK, TeamHistory


class ZonesTest(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")

    def test_a_zone_is_a_folder_inside_the_project(self) -> None:
        self.assertEqual(team_posts.zone("./docs/"), "docs")
        self.assertEqual(team_posts.zone("app\\src\\main"), "app/src/main")
        for bad in ("", ".", "/", "../x", "docs/../..", "C:/Windows"):
            self.assertEqual(team_posts.zone(bad), "", bad)
        self.assertEqual(team_posts.zones("docs, app/res, docs"), ["docs", "app/res"])
        with self.assertRaises(ValueError):
            team_posts.zones([f"z{i}" for i in range(team_posts.MAX_ZONES + 1)])

    def test_files_are_inside_the_granted_folders_or_not(self) -> None:
        self.assertTrue(team_posts.in_zones(["docs/a.md", "docs/sub/b.md"], ["docs"]))
        self.assertFalse(team_posts.in_zones(["docs/a.md", "src/x.py"], ["docs"]))
        self.assertFalse(team_posts.in_zones(["docsy/a.md"], ["docs"]))
        self.assertFalse(team_posts.in_zones([], ["docs"]))
        self.assertFalse(team_posts.in_zones(["docs/a.md"], []))

    def test_only_a_post_that_writes_may_apply_and_it_is_granted_to_its_model(self) -> None:
        fields = team_posts.post_fields({"name": "Docs", "model": "m1",
                                         "mandate": {"write": "copy", "apply_zones": ["docs"]}})
        self.assertEqual((fields["mandate"]["apply_zones"], fields["mandate"]["apply_model"]), (["docs"], "m1"))
        reader = team_posts.post_fields({"name": "R", "mandate": {"write": "none", "apply_zones": ["docs"]}})
        self.assertEqual(reader["mandate"]["apply_zones"], [])
        secretary = team_posts.post_fields({"name": "S", "template": "secretary",
                                            "mandate": {"write": "copy", "apply_zones": ["docs"]}})
        self.assertEqual(secretary["mandate"]["apply_zones"], [])

    def test_a_client_that_does_not_know_autonomy_keeps_it(self) -> None:
        current = {"name": "Docs", "model": "m1", "mandate": {"write": "copy", "apply_zones": ["docs"], "apply_model": "m1"}}
        fields = team_posts.post_fields({"name": "Docs", "model": "m2", "mandate": {"write": "copy", "max_files": 5}},
                                        current)
        self.assertEqual((fields["mandate"]["apply_zones"], fields["mandate"]["apply_model"]), (["docs"], "m1"))

    def test_the_post_is_told_where_it_applies_only_with_the_model_it_was_granted_to(self) -> None:
        task = {"name": "Docs", "model": "m1", "mandate": {"write": "copy", "apply_zones": ["docs"], "apply_model": "m1"}}
        self.assertIn("applied without waiting", team_posts.brief(task))
        self.assertNotIn("applied without waiting", team_posts.brief({**task, "model": "m2"}))


class HistoryTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.history = TeamHistory(Path(folder.name) / "team-history.json")

    def run_and_resolve(self, copy: str, applied: bool, files: list[str], model: str = "m1",
                        granted: list[str] | None = None) -> tuple[str, str] | None:
        self.history.ran("p1", model=model, outcome="waiting", copy_id=copy, files=files, summary=f"run {copy}")
        return self.history.resolved(copy, applied, files, "no me gusta" if not applied else "", granted)

    def test_the_fifth_applied_run_in_a_folder_proposes_more_room_once(self) -> None:
        for index in range(STREAK - 1):
            self.assertIsNone(self.run_and_resolve(f"c{index}", True, ["docs/a.md"]))
        self.assertEqual(self.run_and_resolve("c9", True, ["docs/a.md"]), ("p1", "docs"))
        self.assertEqual(self.history.of("p1")["proposal"]["zone"], "docs")
        self.assertIsNone(self.run_and_resolve("c10", True, ["docs/a.md"]), "one proposal waits at a time")

    def test_a_discard_in_the_folder_starts_the_count_again(self) -> None:
        for index in range(STREAK - 1):
            self.run_and_resolve(f"c{index}", True, ["docs/a.md"])
        self.run_and_resolve("bad", False, ["docs/a.md"])
        self.assertIsNone(self.run_and_resolve("c8", True, ["docs/a.md"]))

    def test_a_granted_folder_is_not_proposed_and_a_declined_one_waits_another_streak(self) -> None:
        for index in range(STREAK):
            self.assertIsNone(self.run_and_resolve(f"g{index}", True, ["docs/a.md"], granted=["docs"]))
        for index in range(STREAK):
            self.run_and_resolve(f"c{index}", True, ["res/a.txt"])
        self.assertEqual(self.history.answered("p1", False)["zone"], "res")
        self.assertIsNone(self.run_and_resolve("d1", True, ["res/a.txt"]))
        for index in range(STREAK - 1):
            self.run_and_resolve(f"e{index}", True, ["res/a.txt"])
        self.assertEqual(self.history.of("p1")["proposal"]["zone"], "res")

    def test_the_three_histories(self) -> None:
        self.run_and_resolve("c1", True, ["docs/a.md"], model="m1")
        self.run_and_resolve("c2", False, ["docs/a.md"], model="m2")
        self.history.ran("p1", model="m2", outcome="failed", summary="boom")
        self.history.ran("p1", model="m1", outcome="waiting", copy_id="c3", files=["docs/b.md"],
                         proof={"claims": [{"state": "verified"}], "warnings": []})
        self.history.applied_alone("c3", ["docs/b.md"])
        self.history.autonomy_changed("p1", [], ["docs"], "m1", "proposal")
        got = self.history.of("p1")
        self.assertEqual([r["outcome"] for r in got["experience"]], ["applied_alone", "failed", "discarded", "applied"])
        self.assertEqual(got["experience"][2]["reason"], "no me gusta")
        self.assertEqual(got["models"]["m1"], {"runs": 2, "applied": 2, "discarded": 0, "failed": 0, "verified": 1,
                                               "minutes": 0.0, "tokens": 0})
        self.assertEqual(got["models"]["m2"]["discarded"], 1)
        self.assertEqual(got["models"]["m2"]["failed"], 1)
        self.assertEqual(got["autonomy"][0]["added"], ["docs"])
        self.assertEqual(got["autonomy"][0]["by"], "proposal")
        # What the post is reminded of: only what the owner did, whatever the model.
        self.assertEqual([o for o, _, _ in self.history.brief("p1")], ["applied", "discarded", "applied_alone"])

    def test_a_broken_history_is_kept_aside_and_the_new_one_goes_on(self) -> None:
        self.history.path.write_text("{roto", encoding="utf-8")
        self.history.ran("p1", model="", outcome="reported")
        self.assertEqual(self.history.path.with_name("team-history.json.unreadable").read_text(encoding="utf-8"), "{roto")
        self.assertEqual(len(self.history.of("p1")["experience"]), 1)

    def test_one_failed_reading_writes_nothing_and_the_next_one_goes_on(self) -> None:
        self.history.ran("p1", model="", outcome="reported")
        with mock.patch.object(Path, "read_text", side_effect=PermissionError):
            self.history.ran("p1", model="", outcome="reported")
        self.history.ran("p1", model="", outcome="reported")
        self.assertEqual(len(self.history.of("p1")["experience"]), 2)


class FolderAdapter(ScriptedAdapter):
    """Changes `files` (paths inside the project) and ends; a new conversation each run, like a post."""

    def __init__(self) -> None:
        super().__init__("ok")
        self.on_work: Any = None
        self.files: list[str] = ["docs/guia.md"]
        self.models: list[dict[str, str]] = []
        self.runs = 0

    async def list_models(self, _cfg: Any) -> list[dict[str, str]]:
        return self.models

    async def stream_prompt(self, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        self.runs += 1
        self.conversation_id = f"post-thread-{self.runs}"
        workdir = Path(str(kwargs.get("workdir") or "."))
        yield {"type": "init", "conversation_id": self.conversation_id}
        for name in self.files:
            target = workdir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"cambio {self.runs}\n", encoding="utf-8")
        if self.on_work is not None:
            self.on_work()
        yield {"type": "delta", "text": "Hecho."}
        yield {"type": "done", "conversation_id": self.conversation_id, "response": "Hecho."}


class AutonomyRoutesTest(ServerCase):
    scenario = "ok"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.adapter.__class__ = FolderAdapter
        FolderAdapter.__init__(self.adapter)  # type: ignore[misc]
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)

    async def make_post(self, **mandate: Any) -> dict[str, Any]:
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "mantén la documentación", "project": str(self.project), "engine": "agy", "kind": "daily",
            "time": "03:00", "name": "Documentación", "model": "modelo-1",
            "mandate": {"write": "copy", "max_runs_hour": 12, "max_runs_day": 48, **mandate}})
        self.assertEqual(code, 200, task)
        return task

    async def act(self, task: dict[str, Any]) -> str:
        before = self.adapter.runs
        code, body, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
        self.assertEqual(code, 200, body)
        await wait_until(lambda: self.adapter.runs > before, "the post reaching the engine")
        await self.idle()
        await asyncio.sleep(0.3)
        return self.adapter.conversation_id

    async def history(self, task: dict[str, Any]) -> dict[str, Any]:
        code, body, _ = await arequest(self.app, "GET", f"/team/posts/{task['id']}/history", token=self.token)
        self.assertEqual(code, 200, body)
        return body

    def notes(self) -> list[dict[str, Any]]:
        listed = self.root / "data" / "schedule-results.json"
        return json.loads(listed.read_text(encoding="utf-8")) if listed.exists() else []

    async def test_applied_runs_lead_to_a_proposal_that_only_the_owner_turns_into_autonomy(self) -> None:
        task = await self.make_post()
        for _ in range(STREAK):
            copy = self.copy_of(await self.act(task))
            assert copy is not None
            code, body, _ = await arequest(self.app, "POST", f"/sandbox/{copy['id']}/apply", token=self.token)
            self.assertEqual(code, 200, body)
        got = await self.history(task)
        self.assertEqual(got["proposal"]["zone"], "docs")
        self.assertEqual([r["outcome"] for r in got["experience"]], ["applied"] * STREAK)
        self.assertTrue(any("docs" in n["detail"] for n in self.notes()), self.notes())
        code, _, _ = await arequest(self.app, "GET", "/schedules", token=self.token)
        stored = next(t for t in (await arequest(self.app, "GET", "/schedules", token=self.token))[1]["tasks"]
                      if t["id"] == task["id"])
        self.assertEqual(stored["mandate"]["apply_zones"], [], "a proposal raises nothing by itself")
        code, body, _ = await arequest(self.app, "POST", f"/team/posts/{task['id']}/proposal", token=self.token,
                                       body={"accept": True})
        self.assertEqual(code, 200, body)
        self.assertEqual((body["task"]["mandate"]["apply_zones"], body["task"]["mandate"]["apply_model"]),
                         (["docs"], "modelo-1"))
        got = await self.history(task)
        self.assertIsNone(got["proposal"])
        self.assertEqual(got["autonomy"][0]["by"], "proposal")
        code, _, _ = await arequest(self.app, "POST", f"/team/posts/{task['id']}/proposal", token=self.token,
                                    body={"accept": True})
        self.assertEqual(code, 409)

    async def test_a_post_applies_by_itself_only_inside_its_folders(self) -> None:
        task = await self.make_post(apply_zones=["docs"])
        await self.act(task)
        await wait_until(lambda: (self.project / "docs" / "guia.md").exists(), "the post applying by itself")
        await wait_until(lambda: any("solo" in n["title"] or "by itself" in n["title"] for n in self.notes()),
                         "the note that it applied by itself")
        got = await self.history(task)
        self.assertEqual(got["experience"][0]["outcome"], "applied_alone")
        self.adapter.files = ["docs/otra.md", "src/codigo.py"]
        cid = await self.act(task)
        await asyncio.sleep(0.5)
        self.assertFalse((self.project / "src" / "codigo.py").exists(), "a file outside its folders waits")
        self.assertIsNotNone(self.copy_of(cid))
        self.assertEqual((await self.history(task))["experience"][0]["outcome"], "waiting")

    async def test_it_never_applies_by_itself_on_another_branch_than_the_one_it_started_from(self) -> None:
        """ORQ-4: the owner opened `produccion` while it worked."""
        task = await self.make_post(apply_zones=["docs"])
        self.adapter.on_work = lambda: git(self.project, "checkout", "-qb", "produccion")
        cid = await self.act(task)
        await asyncio.sleep(1)
        self.assertFalse((self.project / "docs" / "guia.md").exists())
        self.assertIsNotNone(self.copy_of(cid), "they wait for the owner")

    async def test_with_changes_left_in_a_branch_it_still_applies_and_says_the_truth(self) -> None:
        """ORQ-5: they went to the branch before being judged, so «applied» was said with nothing in the project."""
        code, _, _ = await arequest(self.app, "PUT", "/config", token=self.token, body={"copy_changes": "branch"})
        self.assertEqual(code, 200)
        await self.act(await self.make_post(apply_zones=["docs"]))
        await wait_until(lambda: (self.project / "docs" / "guia.md").exists(), "the post applying its changes")
        self.adapter.files = ["otro/a.txt"]
        await self.act(await self.make_post(apply_zones=["docs"]))
        await wait_until(lambda: "loro/" in git(self.project, "branch", "--list"), "what it may not apply, in a branch")
        self.assertFalse((self.project / "otro").exists())

    async def test_a_discard_and_its_reason_go_to_the_experience_the_post_is_given(self) -> None:
        task = await self.make_post()
        copy = self.copy_of(await self.act(task))
        assert copy is not None
        code, _, _ = await arequest(self.app, "POST", f"/sandbox/{copy['id']}/discard", token=self.token,
                                    body={"reason": "rompe el índice"})
        self.assertEqual(code, 200)
        got = await self.history(task)
        self.assertEqual((got["experience"][0]["outcome"], got["experience"][0]["reason"]),
                         ("discarded", "rompe el índice"))
        await self.act(task)
        self.assertIn("rompe el índice", self.adapter.calls[-1]["prompt"])

    async def test_a_post_whose_model_is_gone_uses_the_default_and_says_so(self) -> None:
        task = await self.make_post(apply_zones=["docs"])
        self.adapter.models = [{"id": "default", "name": "Default"}, {"id": "modelo-2", "name": "Nuevo"}]
        await self.act(task)
        stored = next(t for t in (await arequest(self.app, "GET", "/schedules", token=self.token))[1]["tasks"]
                      if t["id"] == task["id"])
        self.assertEqual(stored["model"], "")
        self.assertFalse(self.adapter.calls[-1].get("model"), "it ran with the engine's default")
        self.assertTrue(any("modelo-1" in n["detail"] for n in self.notes()), self.notes())
        got = await self.history(task)
        self.assertEqual(got["autonomy"][0]["by"], "model_gone")
        await asyncio.sleep(0.5)
        self.assertFalse((self.project / "docs" / "guia.md").exists(), "its autonomy was for the old model: it asks")

    async def test_a_model_list_that_cannot_be_read_says_nothing(self) -> None:
        task = await self.make_post()
        self.adapter.models = [{"id": "default", "name": "Default"}]
        await self.act(task)
        stored = next(t for t in (await arequest(self.app, "GET", "/schedules", token=self.token))[1]["tasks"]
                      if t["id"] == task["id"])
        self.assertEqual(stored["model"], "modelo-1")


if __name__ == "__main__":
    unittest.main()
