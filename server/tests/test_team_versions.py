"""«Several versions» (task 67): the same task to several engines, each in its own copy, and the owner keeps one."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fakes import JsonBody
from starlette.requests import Request

from loro_api import i18n, server, team_reviews, team_versions, worktrees
from loro_api.config import ConfigManager
from loro_api.orchestrator import (
    ChildTurn,
    OrchestrationStore,
    OrchestratorProfile,
    save_profile,
)


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


def repo(root: Path) -> Path:
    project = root / "repo"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    (project / "app.py").write_text("print('hola')\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "init")
    return project


def profile(*engines: str, read_only: bool = False) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({
        "principal": {"engine": "claude"}, "max_rounds": 2,
        "max_executor_mode": "plan" if read_only else "auto",
        "executors": [{"engine": engine, "id": f"{engine}-{n}", "default": n == 0} for n, engine in enumerate(engines)],
    })


class PrepareTests(unittest.TestCase):
    def setUp(self) -> None:
        # These tests read the Spanish texts: another module may have left the language in English (review 1.0).
        self.addCleanup(i18n.set_language, i18n.language())
        i18n.set_language("es")

    def test_two_engines_are_needed(self) -> None:
        with self.assertRaisesRegex(ValueError, "dos motores"):
            team_reviews.prepare_versions("haz x", profile("codex", "codex"), 2)
        with self.assertRaisesRegex(ValueError, "dos motores"):
            team_reviews.prepare_versions("haz x", profile("codex", "agy", read_only=True), 2)

    def test_the_count_and_the_task_are_checked(self) -> None:
        with self.assertRaisesRegex(ValueError, "2 o 3"):
            team_reviews.prepare_versions("haz x", profile("codex", "agy"), 4)
        with self.assertRaisesRegex(ValueError, "tarea"):
            team_reviews.prepare_versions("  ", profile("codex", "agy"), 2)

    def test_there_are_never_more_versions_than_engines(self) -> None:
        asked, count = team_reviews.prepare_versions("haz x", profile("codex", "agy", "codex"), 3)
        self.assertEqual((asked, count), ("Varias versiones: haz x", 2))
        self.assertEqual(team_reviews.prepare_versions("haz x", profile("codex", "agy", "claude"), 3)[1], 3)

    def test_the_recommendation_is_read_from_the_first_line(self) -> None:
        self.assertEqual(team_versions.recommended("RECOMIENDO: 2\nporque sí", 3), 2)
        self.assertEqual(team_versions.recommended("RECOMIENDO: ninguna", 3), 0)
        self.assertEqual(team_versions.recommended("RECOMIENDO: 7", 3), 0)
        self.assertEqual(team_versions.recommended("sin línea", 3), 0)


class RunTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.addCleanup(i18n.set_language, i18n.language())
        i18n.set_language("es")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = repo(self.root)
        self.store = OrchestrationStore(self.root / "o.sqlite3")
        self.store.initialize()
        self.profile = profile("codex", "agy", "codex")
        self.orch = self.store.create("t", str(self.project), self.profile)
        self.workdirs: dict[str, str] = {}
        self.reviewer: list[ChildTurn] = []

    async def run_child(self, turn: ChildTurn) -> Any:
        if turn.participant.mode == "plan":  # the reviewer only reads
            self.reviewer.append(turn)
            yield {"type": "done", "response": "RECOMIENDO: 2\nLa de agy cambia menos.", "usage": {"total_tokens": 50}}
            return
        engine = turn.participant.engine
        self.workdirs[engine] = str(turn.workdir)
        await asyncio.sleep(0.01)  # both run at once, on the same files
        (Path(str(turn.workdir)) / "app.py").write_text(f"print('{engine}')\n", encoding="utf-8")
        yield {"type": "init", "conversation_id": f"c-{engine}"}
        yield {"type": "done", "response": f"## Report\nChanges: app.py\nStatus: done ({engine})",
               "usage": {"input_tokens": 100, "output_tokens": 20}}

    async def run_set(self, verification: str = "") -> list[dict[str, Any]]:
        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        tools = team_versions.tools_for(str(self.project), self.root / "copies", 30)
        return [ev async for ev in team_versions.run_versions(
            orchestration=self.orch, profile=self.profile, asked="Varias versiones: cambia el saludo",
            instruction="cambia el saludo", count=2, verification=verification, store=self.store,
            run_child=self.run_child, save=save, tools=tools, available=lambda: {"codex", "agy", "claude"})]

    def versions(self) -> dict[str, Any]:
        found = [m["meta"]["versions"] for m in self.store.messages(self.orch["id"]) if "versions" in m["meta"]]
        return found[-1]

    async def test_free_text_check_is_not_run(self) -> None:
        await self.run_set(verification="cat app.py")
        for item in self.versions()["items"]:
            self.assertIn("cat app.py", item["check"])  # only named in the note that says it did not run
            self.assertNotIn(f"print('{item['engine']}')", item["check"])  # its output is not there

    async def test_each_version_runs_in_its_own_copy_and_none_is_merged(self) -> None:
        # The check is the project's own `test` command; here a harmless one that shows which copy it ran in.
        with mock.patch.object(team_versions, "check_command", lambda text, workdir: ("type app.py" if sys.platform == "win32" else "cat app.py") if text == "test" else None):
            events = await self.run_set(verification="test")
        self.assertEqual(set(self.workdirs), {"codex", "agy"})  # two engines, never two of the same one
        self.assertNotEqual(self.workdirs["codex"], self.workdirs["agy"])
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('hola')\n")
        done = events[-1]
        self.assertEqual(done["type"], "done")
        found = done["versions"]
        self.assertEqual((found["status"], found["recommended"]), ("pending", 2))
        self.assertEqual([item["engine"] for item in found["items"]], ["codex", "agy"])
        for item in found["items"]:
            self.assertEqual(item["files"], ["app.py"])
            self.assertEqual(item["stat"], {"files": 1, "added": 1, "removed": 1})
            self.assertIn(f"print('{item['engine']}')", item["check"])  # the check ran in that version's copy
            self.assertEqual(item["usage"]["total_tokens"], 120)
            self.assertTrue(Path(item["copy"]["workdir"]).is_dir())  # the copies wait for the owner
        self.assertIn("Versión 1: Codex", self.reviewer[0].prompt)
        self.assertIn("print('agy')", self.reviewer[0].prompt)
        self.assertEqual(self.versions()["id"], found["id"])

    async def test_applying_one_keeps_the_others_as_patches_and_removes_every_copy(self) -> None:
        await self.run_set()
        found = self.versions()
        patches = self.root / "parches"
        updated = team_versions.resolve(found, 2, patches)
        self.assertEqual((updated["status"], updated["chosen"]), ("applied", 2))
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('agy')\n")
        kept = Path(updated["items"][0]["patch"])
        self.assertIn("print('codex')", kept.read_text(encoding="utf-8"))
        for item in updated["items"]:
            self.assertFalse(Path(item["copy"]["root"]).exists())
        self.assertNotIn("loro/version-", git(self.project, "branch", "--list"))
        self.assertTrue(self.store.set_versions(self.orch["id"], updated))
        with self.assertRaises(team_versions.VersionsError):
            team_versions.resolve(self.versions(), 1, patches)  # resolved once only

    async def test_the_copies_stay_until_the_result_is_recorded(self) -> None:
        await self.run_set()
        updated = team_versions.resolve(self.versions(), 2, self.root / "parches", remove_copies=False)
        self.assertEqual(updated["status"], "applied")
        for item in updated["items"]:
            self.assertTrue(Path(item["copy"]["root"]).exists())  # nothing lost if recording the result fails (SGF-01)
        team_versions.discard_copies(updated)
        for item in updated["items"]:
            self.assertFalse(Path(item["copy"]["root"]).exists())

    async def test_deleting_the_orchestration_keeps_pending_versions_as_patches(self) -> None:
        await self.run_set()
        messages = self.store.messages(self.orch["id"])
        patches = self.root / "borradas" / "parches"
        self.assertEqual(team_versions.keep_pending_as_patches(messages, patches), 1)
        self.assertEqual(len(list(patches.glob("*.patch"))), 2)
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('hola')\n")
        self.assertNotIn("loro/version-", git(self.project, "branch", "--list"))
        self.assertNotIn("versions", git(self.project, "worktree", "list"))

    async def test_discarding_keeps_them_all_and_touches_nothing(self) -> None:
        await self.run_set()
        updated = team_versions.resolve(self.versions(), 0, self.root / "parches")
        self.assertEqual(updated["status"], "discarded")
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('hola')\n")
        self.assertTrue(all(Path(item["patch"]).is_file() for item in updated["items"]))
        self.assertEqual(worktrees.repo_root(self.project), self.project)
        self.assertNotIn("copies", git(self.project, "worktree", "list"))

    async def test_what_the_check_changes_is_in_the_diff_that_is_shown(self) -> None:
        async def check(_text: str, workdir: str) -> str:
            (Path(workdir) / "app.py").write_text("print('updated by check')\n", encoding="utf-8")
            return "ok"

        tools = team_versions.tools_for(str(self.project), self.root / "copies", 30)
        with mock.patch.object(team_versions, "tools_for", lambda *_a: team_versions.VersionTools(
                tools.create, tools.collect, tools.remove, check)):
            await self.run_set(verification="test")
        found = self.versions()
        self.assertIn("updated by check", found["items"][0]["diff"], "the owner sees what will be applied")
        team_versions.resolve(found, 1, self.root / "parches")
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('updated by check')\n")

    async def test_a_version_that_changed_after_it_was_shown_is_not_applied(self) -> None:
        await self.run_set()
        found = self.versions()
        copy = Path(found["items"][0]["copy"]["workdir"])
        (copy / "app.py").write_text("print('never shown')\n", encoding="utf-8")
        with self.assertRaises(team_versions.VersionsError):
            team_versions.resolve(found, 1, self.root / "parches")
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('hola')\n")
        self.assertTrue(copy.is_dir(), "nothing is removed: the owner can look again")

    async def test_a_version_that_no_longer_applies_leaves_everything_as_it_was(self) -> None:
        await self.run_set()
        (self.project / "app.py").write_text("print('otro')\n", encoding="utf-8")
        git(self.project, "commit", "-qam", "otro")
        found = self.versions()
        try:
            team_versions.resolve(found, 1, self.root / "parches")
        except team_versions.VersionsError:
            self.assertTrue(all(Path(item["copy"]["root"]).is_dir() for item in found["items"]))
        else:  # Git may merge it with three ways; then it is applied and the copies are gone
            self.assertFalse(any(Path(item["copy"]["root"]).exists() for item in found["items"]))

    async def test_one_engine_available_is_not_enough_and_leaves_no_copy(self) -> None:
        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        tools = team_versions.tools_for(str(self.project), self.root / "copies", 30)
        events = [ev async for ev in team_versions.run_versions(
            orchestration=self.orch, profile=self.profile, asked="x", instruction="x", count=2, verification="",
            store=self.store, run_child=self.run_child, save=save, tools=tools, available=lambda: {"codex"})]
        self.assertEqual(events[-1]["type"], "error")
        self.assertFalse((self.root / "copies").exists() and any((self.root / "copies").iterdir()))


class Capabilities:
    keeps_workdir = True
    supports_quotas = False


class Engine:
    """A scripted engine per id: an executor writes its name in app.py, the reviewer recommends version 1."""

    display_name = "Scripted"
    capabilities = Capabilities()

    def __init__(self, engine_id: str) -> None:
        self.engine_id = engine_id

    def is_available(self, _config: object) -> bool:
        return True

    async def stream_prompt(self, **kwargs: Any) -> Any:
        ctx = kwargs["ctx"]
        async with ctx.exec_lock:
            if kwargs.get("mode") == "plan":
                answer = "RECOMIENDO: 1\nMás clara."
            else:
                (Path(kwargs["workdir"]) / "app.py").write_text(f"print('{self.engine_id}')\n", encoding="utf-8")
                answer = "## Report\nChanges: app.py\nStatus: done"
            yield {"type": "init", "conversation_id": f"c-{self.engine_id}"}
            yield {"type": "delta", "text": answer}
            yield {"type": "done", "conversation_id": f"c-{self.engine_id}", "response": answer}


class Registry:
    def __init__(self) -> None:
        self.engines = {name: Engine(name) for name in ("claude", "codex", "agy")}
        self.codex, self.claude, self.opencode = self.engines["codex"], self.engines["claude"], self.engines["agy"]

    def get_adapter(self, engine: str | None = None) -> Engine:
        return self.engines.get(engine or "claude", self.engines["claude"])

    def list_adapters(self) -> list[Engine]:
        return list(self.engines.values())


class EndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.addCleanup(i18n.set_language, i18n.language())
        i18n.set_language("es")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = repo(self.root)
        self.cfg = ConfigManager(data_dir=self.root / "data")
        self.cfg.config.default_workdir = str(self.project)
        patcher = mock.patch("loro_api.server.create_registry", return_value=Registry())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = server.create_app(cfg_mgr=self.cfg)
        save_profile(self.cfg.data_dir / "orchestrator.json", profile("codex", "agy"))

    def endpoint(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes
                    if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))

    async def stream(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        raw = json.dumps({"workdir": str(self.project), **body}).encode()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": raw, "more_body": False}

        request = Request({"type": "http", "method": "POST", "path": "/orchestrations/stream", "headers": []}, receive)
        response = await self.endpoint("/orchestrations/stream", "POST")(request)

        async def read() -> list[dict[str, Any]]:
            return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]

        return await asyncio.wait_for(read(), 30)

    async def test_preview_runs_and_apply_through_the_api(self) -> None:
        preview = await self.endpoint("/orchestrator/versions/preview", "GET")(
            count=3, workdir=str(self.project), orchestration_id="")
        self.assertEqual([v["engine"] for v in preview["versions"]], ["codex", "agy"])
        self.assertEqual(preview["counts"], [2, 3])

        events = await self.stream({"prompt": "cambia el saludo", "kind": "versions", "count": 2})
        done = events[-1]
        self.assertEqual(done["type"], "done", events)
        self.assertEqual(done["versions"]["recommended"], 1)
        oid, set_id = done["orchestration_id"], done["versions"]["id"]
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('hola')\n")

        apply = self.endpoint("/orchestrations/{orchestration_id}/versions/{set_id}/apply", "POST")
        result = await apply(oid, set_id, JsonBody({"version": 1}))
        self.assertEqual(result["versions"]["status"], "applied")
        self.assertEqual((self.project / "app.py").read_text(encoding="utf-8"), "print('codex')\n")
        detail = await self.endpoint("/orchestrations/{orchestration_id}", "GET")(oid)
        saved = [m["meta"]["versions"] for m in detail["messages"] if (m.get("meta") or {}).get("versions")]
        self.assertEqual(saved[-1]["status"], "applied")
        discard = self.endpoint("/orchestrations/{orchestration_id}/versions/{set_id}/discard", "POST")
        with self.assertRaises(Exception) as caught:
            await discard(oid, set_id)
        self.assertEqual(getattr(caught.exception, "status_code", 0), 409)

    async def test_a_folder_without_git_is_refused(self) -> None:
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaises(Exception) as caught:
            await self.stream({"prompt": "x", "kind": "versions", "workdir": str(plain)})
        self.assertEqual(getattr(caught.exception, "status_code", 0), 400)


if __name__ == "__main__":
    unittest.main()
