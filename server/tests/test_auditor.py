"""Block 14: the one who reviews a change is of another maker than its author, and a post may have an auditor that
tries to break its changes before they reach the owner."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import arequest, wait_until
from fakes import ScriptedAdapter
from test_orchestrator import FakeRequest, OrchestraAdapter, ScriptedRegistry, _events, _route
from test_turn_shown_from_start import ServerCase

from loro_api import i18n, makers, team_posts
from loro_api.config import ConfigManager
from loro_api.day_after import independent, pick_engine
from loro_api.server import create_app
from loro_api.team_history import TeamHistory


class MakersTest(unittest.TestCase):
    def test_the_model_says_the_maker_before_the_engine(self) -> None:
        self.assertEqual(makers.maker_of("claude"), "anthropic")
        self.assertEqual(makers.maker_of("codex", "gpt-5.5"), "openai")
        self.assertEqual(makers.maker_of("agy", "gemini-4-hydrogen-medium"), "google")
        self.assertEqual(makers.maker_of("agy", "claude-sonnet-5"), "anthropic")  # Antigravity also offers Claude
        self.assertEqual(makers.maker_of("opencode", "anthropic/claude-sonnet-5"), "anthropic")
        self.assertEqual(makers.maker_of("opencode", "opencode/gpt-5-nano"), "openai")
        self.assertEqual(makers.maker_of("opencode", "ollama/llama3.3"), "meta")
        self.assertEqual(makers.maker_of("opencode", "google/some-new-model"), "google")
        self.assertEqual(makers.maker_of("codex", "o3-mini"), "openai")
        self.assertEqual(makers.maker_of("gemini"), "google")  # an ACP agent of the catalogue

    def test_an_engine_that_runs_anything_with_its_default_says_nothing(self) -> None:
        self.assertEqual(makers.maker_of("opencode"), "")
        self.assertEqual(makers.maker_of("goose", ""), "")
        self.assertEqual(makers.maker_of("opencode", "ollama/some-model"), "")

    def test_distance_and_pick_prefer_another_maker_for_sure(self) -> None:
        self.assertEqual(makers.distance(("claude", ""), ("codex", "")), 0)
        self.assertEqual(makers.distance(("claude", ""), ("opencode", "")), 1)  # cannot tell: another engine only
        self.assertEqual(makers.distance(("claude", ""), ("opencode", "anthropic/claude-haiku")), 2)
        self.assertEqual(makers.distance(("opencode", ""), ("opencode", "")), 2)
        author = ("opencode", "anthropic/claude-sonnet-5")
        self.assertEqual(makers.pick(author, [("claude", ""), ("opencode", ""), ("codex", "")]), ("codex", ""))
        self.assertEqual(makers.pick(("claude", ""), [("claude", ""), ("opencode", "")]), ("opencode", ""))
        self.assertIsNone(makers.pick(("claude", ""), []))


class PickEngineTest(unittest.TestCase):
    def test_the_reviewer_is_of_another_maker_not_only_another_engine(self) -> None:
        # OpenCode running Claude wrote it: Claude is not «another» reviewer, Codex is.
        got = pick_engine(chosen="", changed_by="opencode", available={"claude", "codex", "opencode"},
                          model="anthropic/claude-sonnet-5")
        self.assertEqual(got, "codex")
        self.assertEqual(pick_engine(chosen="", changed_by="claude", available={"claude", "opencode"}), "opencode")
        self.assertEqual(pick_engine(chosen="", changed_by="claude", available={"claude", "gemini"}), "gemini")
        self.assertEqual(pick_engine(chosen="", changed_by="claude", available={"claude"}), "claude")

    def test_independent_tells_the_same_maker(self) -> None:
        self.assertTrue(independent("claude", "", "codex"))
        self.assertFalse(independent("claude", "", "claude"))
        self.assertFalse(independent("claude", "", "kiro"), "Kiro runs Claude by default: it is not another maker")
        self.assertFalse(independent("agy", "claude-sonnet-5", "claude"))


class OrchestratorReviewTest(unittest.TestCase):
    def test_the_final_review_goes_to_another_maker_even_on_the_same_engine(self) -> None:
        i18n.set_language("es")
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        adapter = OrchestraAdapter()
        with mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        # Both of the same engine: only the model tells the maker. The one that wrote is Claude's.
        profile = {"principal": {"engine": "fake", "model": "m1"}, "max_rounds": 3, "final_review": True,
                   "executors": [{"id": "escritor", "engine": "fake", "model": "claude-sonnet-5"},
                                 {"id": "otro", "engine": "fake", "model": "claude-haiku-5"},
                                 {"id": "auditor", "engine": "fake", "model": "gpt-5.5"}]}
        work = temp / "proj"
        work.mkdir()

        async def run() -> list[dict[str, Any]]:
            await _route(app, "/orchestrator/profile", "PUT")(FakeRequest(profile))
            response = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({"prompt": "Crea hecho.txt", "workdir": str(work)}))
            return _events([c async for c in response.body_iterator])

        events = asyncio.run(run())
        wrote = [e for e in events if e["type"] == "report" and e.get("files") and not e.get("review")]
        reviews = [e for e in events if e["type"] == "report" and e.get("review")]
        self.assertEqual(len(reviews), 1, events)
        self.assertNotEqual(makers.maker_of("fake", wrote[0]["model"]), "openai")
        self.assertEqual(reviews[0]["executor_id"], "review-auditor")


class MandateTest(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("en")

    def test_only_a_post_that_may_change_files_has_an_auditor(self) -> None:
        self.assertTrue(team_posts.mandate({"write": "copy", "audit": True})["audit"])
        self.assertFalse(team_posts.mandate({"write": "none", "audit": True})["audit"])
        self.assertFalse(team_posts.mandate({"write": "copy"})["audit"])
        secretary = team_posts.post_fields({"name": "Parte", "template": "secretary",
                                            "mandate": {"write": "copy", "audit": True}})
        self.assertFalse(secretary["mandate"]["audit"])

    def test_a_client_older_than_the_auditor_keeps_it(self) -> None:
        current = team_posts.post_fields({"name": "Guardián", "mandate": {"write": "copy", "audit": True}})
        again = team_posts.post_fields({"name": "Guardián", "mandate": {"write": "copy", "max_files": 5}}, current)
        self.assertTrue(again["mandate"]["audit"])
        off = team_posts.post_fields({"name": "Guardián", "mandate": {"write": "copy", "audit": False}}, current)
        self.assertFalse(off["mandate"]["audit"])

    def test_the_post_is_told_it_will_be_audited(self) -> None:
        task = {"name": "Guardián", "mandate": {"write": "copy", "audit": True}}
        self.assertIn("another maker", team_posts.brief(task))

    def test_the_history_keeps_the_audit_of_the_run_that_waits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = TeamHistory(Path(tmp) / "team-history.json")
            history.ran("p1", model="", outcome="waiting", copy_id="c1", files=["docs/a.md"])
            history.audited("c1", "unresolved", "codex", "OpenAI", False, "audit-1")
            history.audited("nope", "passed", "codex", "OpenAI", False, "")  # no run waits there: nothing
            run = history.of("p1")["experience"][0]
            self.assertEqual(run["audit"], {"state": "unresolved", "engine": "codex", "maker": "OpenAI",
                                            "same_maker": False, "conversation": "audit-1"})


class AuditAdapter(ScriptedAdapter):
    """A post's run changes `files`; a run in plan mode is the auditor's and answers `verdict` without writing."""

    def __init__(self) -> None:
        super().__init__("ok")
        self.files: list[str] = ["docs/guia.md"]
        self.verdict = "Nothing breaks.\nVERDICT: PASS"
        self.runs = 0
        self.audits: list[dict[str, Any]] = []
        self.during_audit: Any = None  # async callable(kwargs): what happens while the auditor looks

    async def list_models(self, _cfg: Any) -> list[dict[str, str]]:
        return []

    async def stream_prompt(self, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        self.runs += 1
        self.conversation_id = f"thread-{self.runs}"
        yield {"type": "init", "conversation_id": self.conversation_id}
        if kwargs.get("mode") == "plan":
            self.audits.append(kwargs)
            if self.during_audit is not None:
                await self.during_audit(kwargs)
            yield {"type": "done", "conversation_id": self.conversation_id, "response": self.verdict}
            return
        workdir = Path(str(kwargs.get("workdir") or "."))
        for name in self.files:
            target = workdir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"cambio {self.runs}\n", encoding="utf-8")
        yield {"type": "done", "conversation_id": self.conversation_id, "response": "Hecho."}


class AuditRoutesTest(ServerCase):
    scenario = "ok"

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.adapter.__class__ = AuditAdapter
        AuditAdapter.__init__(self.adapter)  # type: ignore[misc]
        self.adapter.engine_id = "agy"  # the posts run on it, so the auditor is found among the available engines
        code, _, _ = await arequest(self.app, "POST", "/projects/add", token=self.token, body={"path": str(self.project)})
        self.assertEqual(code, 200)

    async def make_post(self, **mandate: Any) -> dict[str, Any]:
        code, task, _ = await arequest(self.app, "POST", "/schedules", token=self.token, body={
            "prompt": "mantén la documentación", "project": str(self.project), "engine": "agy", "kind": "daily",
            "time": "03:00", "name": "Documentación",
            "mandate": {"write": "copy", "max_runs_hour": 12, "max_runs_day": 48, **mandate}})
        self.assertEqual(code, 200, task)
        return task

    async def act(self, task: dict[str, Any]) -> None:
        before = self.adapter.runs
        code, body, _ = await arequest(self.app, "POST", f"/schedules/{task['id']}/run", token=self.token)
        self.assertEqual(code, 200, body)
        await wait_until(lambda: self.adapter.runs > before, "the post reaching the engine")
        await self.idle()

    async def last_run(self, task: dict[str, Any]) -> dict[str, Any]:
        code, body, _ = await arequest(self.app, "GET", f"/team/posts/{task['id']}/history", token=self.token)
        self.assertEqual(code, 200, body)
        return body["experience"][0]

    def notes(self) -> list[dict[str, Any]]:
        listed = self.root / "data" / "schedule-results.json"
        return json.loads(listed.read_text(encoding="utf-8")) if listed.exists() else []

    async def audited(self, task: dict[str, Any]) -> dict[str, Any]:
        found: dict[str, Any] = {}

        async def check() -> bool:
            found.update(await self.last_run(task))
            return "audit" in found

        for _ in range(100):
            if await check():
                return found
            await asyncio.sleep(0.1)
        self.fail(f"the audit never ended: {found}")

    async def test_a_clean_audit_lets_the_post_apply_by_itself(self) -> None:
        task = await self.make_post(audit=True, apply_zones=["docs"])
        await self.act(task)
        run = await self.audited(task)
        self.assertEqual(run["audit"]["state"], "passed")
        self.assertTrue(run["audit"]["same_maker"], "only one engine: the same maker audited it, and it says so")
        audit = self.adapter.audits[0]
        self.assertNotEqual(Path(audit["workdir"]).resolve(), self.project.resolve(), "it reads the post's copy")
        self.assertIn("mantén la documentación", audit["prompt"])
        await wait_until(lambda: (self.project / "docs" / "guia.md").exists(), "the post applying after the audit")
        self.assertTrue(any("auditor" in n["title"] for n in self.notes()), self.notes())

    async def test_a_post_removed_during_its_audit_does_not_apply(self) -> None:
        task = await self.make_post(audit=True, apply_zones=["docs"])

        async def remove(_kwargs: dict[str, Any]) -> None:
            code, body, _ = await arequest(self.app, "DELETE", f"/schedules/{task['id']}", token=self.token)
            self.assertEqual(code, 200, body)

        self.adapter.during_audit = remove
        await self.act(task)
        await asyncio.sleep(1)
        self.assertFalse((self.project / "docs" / "guia.md").exists(), "a removed post never applies by itself")

    async def test_a_paused_post_does_not_apply_after_its_audit(self) -> None:
        task = await self.make_post(audit=True, apply_zones=["docs"])

        async def pause(_kwargs: dict[str, Any]) -> None:
            code, body, _ = await arequest(self.app, "PATCH", f"/schedules/{task['id']}", token=self.token,
                                           body={"enabled": False})
            self.assertEqual(code, 200, body)

        self.adapter.during_audit = pause
        await self.act(task)
        self.assertEqual((await self.audited(task))["audit"]["state"], "passed")
        await asyncio.sleep(1)
        self.assertFalse((self.project / "docs" / "guia.md").exists(), "a paused post never applies by itself")

    async def test_only_what_the_auditor_saw_applies(self) -> None:
        task = await self.make_post(audit=True, apply_zones=["docs"])

        async def sneak(kwargs: dict[str, Any]) -> None:
            (Path(kwargs["workdir"]) / "docs" / "extra.md").write_text("never reviewed\n", encoding="utf-8")

        self.adapter.during_audit = sneak
        await self.act(task)
        self.assertEqual((await self.audited(task))["audit"]["state"], "passed")
        await asyncio.sleep(1)
        self.assertFalse((self.project / "docs" / "extra.md").exists(), "a change added after the audit waits")
        self.assertFalse((self.project / "docs" / "guia.md").exists(), "the changes wait for the owner as a whole")

    async def test_an_audit_that_proves_a_problem_keeps_the_changes_waiting(self) -> None:
        self.adapter.verdict = "- docs/guia.md:1 an empty line breaks it VERIFIED\nVERDICT: FIX"
        task = await self.make_post(audit=True, apply_zones=["docs"])
        await self.act(task)
        run = await self.audited(task)
        self.assertEqual(run["audit"]["state"], "unresolved")
        self.assertEqual(run["outcome"], "waiting")
        await asyncio.sleep(0.5)
        self.assertFalse((self.project / "docs" / "guia.md").exists(), "never applied after a proven problem")
        self.assertEqual(len(self.adapter.audits), 1, "the auditor never fixes: one look and the owner decides")

    async def test_a_fix_without_a_proven_problem_is_only_a_note(self) -> None:
        self.adapter.verdict = "- docs/guia.md:1 this might break SUSPECTED\nVERDICT: FIX"
        task = await self.make_post(audit=True)
        await self.act(task)
        self.assertEqual((await self.audited(task))["audit"]["state"], "notes")

    async def test_without_the_auditor_nobody_reviews(self) -> None:
        task = await self.make_post()
        await self.act(task)
        await asyncio.sleep(0.5)
        self.assertEqual(self.adapter.audits, [])
        self.assertNotIn("audit", await self.last_run(task))

    async def test_an_audit_that_cannot_start_leaves_the_changes_waiting(self) -> None:
        self.adapter.engine_id = "fake"  # the only engine Loro finds has no settings: starting the auditor fails
        task = await self.make_post(audit=True, apply_zones=["docs"])
        await self.act(task)
        run = await self.audited(task)
        self.assertEqual((run["audit"]["state"], run["outcome"]), ("not_reviewed", "waiting"))
        await asyncio.sleep(0.5)
        self.assertFalse((self.project / "docs" / "guia.md").exists(), "never applied without an audit")

    async def test_a_post_that_changed_nothing_is_not_audited(self) -> None:
        self.adapter.files = []
        task = await self.make_post(audit=True)
        await self.act(task)
        await asyncio.sleep(0.5)
        self.assertEqual(self.adapter.audits, [])


if __name__ == "__main__":
    unittest.main()
