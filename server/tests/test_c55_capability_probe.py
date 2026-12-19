"""C-55: only «No» blocks; a capability nobody confirmed is tested first, and a pass is proposed to the owner."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from loro_api import capability_probe, worktree_include
from loro_api.capability_probe import (
    BUILD_TOOLS,
    ProbeResult,
    ProbeStore,
    build_commands,
    passed,
    probe_prompt,
)
from loro_api.orchestrator import (
    Delegation,
    Executor,
    OrchestratorProfile,
    capability_still_open,
    choose_executor,
)

TEAM = {"principal": {"engine": "agy"}, "executors": [
    {"id": "haiku-1", "engine": "claude", "model": "haiku", "default": True},
    {"id": "sonnet", "engine": "claude", "model": "sonnet"},
]}


class ChooseTests(unittest.TestCase):
    def choose(self, profile: OrchestratorProfile, needs: list[str], probe=None):  # type: ignore[no-untyped-def]
        request = Delegation(instruction="x", required_capabilities=needs)
        return asyncio.run(choose_executor(profile, request, "/tmp", None, {"claude"}, set(), probe=probe))

    def test_unconfirmed_does_not_block_but_no_does(self) -> None:
        picked, _, _ = self.choose(OrchestratorProfile.from_dict(TEAM), ["run_commands"])
        self.assertEqual(picked.id if picked else None, "haiku-1")
        said_no = {**TEAM, "executors": [
            {**TEAM["executors"][0], "capabilities": {"run_commands": {"status": "no", "reason": "sin shell"}}},
            TEAM["executors"][1]]}
        picked, _, _ = self.choose(OrchestratorProfile.from_dict(said_no), ["run_commands"])
        self.assertEqual(picked.id if picked else None, "sonnet")

    def test_install_and_publish_still_need_the_owners_yes(self) -> None:
        picked, _, _ = self.choose(OrchestratorProfile.from_dict(TEAM), ["install_and_deploy"])
        self.assertIsNone(picked)

    def test_a_failed_test_sends_the_task_to_the_next_executor(self) -> None:
        tested: list[tuple[str, list[str]]] = []

        async def probe(worker: Executor, _workdir: str, caps: list[str]) -> str:
            tested.append((worker.id, caps))
            return "no pasó la prueba" if worker.id == "haiku-1" else ""

        picked, candidates, _ = self.choose(OrchestratorProfile.from_dict(TEAM), ["run_commands"], probe)
        self.assertEqual(picked.id if picked else None, "sonnet")
        self.assertEqual(tested, [("haiku-1", ["run_commands"]), ("sonnet", ["run_commands"])])
        self.assertEqual(next(c for c in candidates if c["id"] == "haiku-1")["rejection"], "no pasó la prueba")

    def test_a_confirmed_capability_is_not_tested(self) -> None:
        confirmed = {**TEAM, "executors": [
            {**TEAM["executors"][0], "capabilities": {"run_commands": {"status": "yes", "reason": ""}}}]}

        async def probe(_w: Executor, _d: str, _c: list[str]) -> str:
            raise AssertionError("tested a confirmed capability")

        picked, _, _ = self.choose(OrchestratorProfile.from_dict(confirmed), ["run_commands"], probe)
        self.assertEqual(picked.id if picked else None, "haiku-1")


class ProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_build_tests_only_run_system_tools(self) -> None:
        for _, command in BUILD_TOOLS:
            for part in command.split("&&"):
                program = part.split()[0]
                self.assertNotIn("/", program, command)  # a bare tool from PATH, never a script of the project
                self.assertNotIn(program, {"sh", "bash", "zsh"}, command)

    def test_build_tools_come_from_the_project_files(self) -> None:
        (self.root / "package.json").write_text("{}", encoding="utf-8")
        (self.root / "gradlew").write_text("", encoding="utf-8")
        (self.root / "App.xcodeproj").mkdir()
        # The project's own wrapper is never run before the owner trusts the capability: Java is asked instead.
        self.assertEqual(build_commands(self.root),
                         ["node --version && npm --version", "java -version", "xcodebuild -version"])
        self.assertNotIn("gradlew", probe_prompt("build_and_test", self.root) or "")
        self.assertIn("node --version", probe_prompt("build_and_test", self.root) or "")
        empty = self.root / "vacio"
        empty.mkdir()
        self.assertIn("git --version", probe_prompt("build_and_test", empty) or "")
        self.assertIn("curl -sI https://example.com", probe_prompt("network_access", empty) or "")
        self.assertIsNone(probe_prompt("install_and_deploy", empty))

    def test_only_a_clear_ok_passes(self) -> None:
        self.assertTrue(passed("OK"))
        self.assertTrue(passed("ok."))
        self.assertFalse(passed("FAIL"))
        self.assertFalse(passed("Not OK: FAIL"))
        self.assertFalse(passed("bash: git: command not found"))

    def test_results_last_a_day_and_a_pass_is_proposed_once(self) -> None:
        store = ProbeStore(self.root / "p.json")
        where = ("haiku-1", "/p", "run_commands", "claude", "haiku", "auto")
        now = datetime.now(UTC)
        self.assertTrue(store.record(*where, ProbeResult("passed"), now=now))
        self.assertFalse(store.record(*where, ProbeResult("passed"), now=now))  # already proposed
        self.assertEqual(store.recent(*where, now=now + timedelta(hours=23)), ProbeResult("passed"))
        self.assertIsNone(store.recent(*where, now=now + timedelta(days=1)))
        self.assertIsNone(store.recent("haiku-1", "/p", "run_commands", "claude", "sonnet", "auto", now=now))
        # A failure of an old, broken test does not stick for a day once the test itself changes.
        build = ("haiku-1", "/p", "build_and_test", "claude", "haiku", "auto")
        store.record(*build, ProbeResult("failed", "FAIL"), now=now, command="java -version")
        self.assertEqual(store.recent(*build, now=now, command="java -version"), ProbeResult("failed", "FAIL"))
        self.assertIsNone(store.recent(*build, now=now, command="gradle --version"))

        profile = OrchestratorProfile.from_dict(TEAM)
        self.assertEqual(len(store.suggestions(lambda e: capability_still_open(profile, e))), 1)
        store.dismiss("haiku-1", "/p", "run_commands")
        self.assertEqual(store.suggestions(lambda e: capability_still_open(profile, e)), [])

    def test_a_suggestion_closes_when_the_owner_decides_or_the_model_changes(self) -> None:
        entry = {"executor_id": "haiku-1", "project": "/p", "capability": "run_commands",
                 "engine": "claude", "model": "haiku"}
        self.assertTrue(capability_still_open(OrchestratorProfile.from_dict(TEAM), entry))
        self.assertFalse(capability_still_open(OrchestratorProfile.from_dict(TEAM), {**entry, "model": "sonnet"}))
        decided = {**TEAM, "executors": [
            {**TEAM["executors"][0], "capabilities": {"run_commands": {"status": "yes", "reason": ""}}}]}
        self.assertFalse(capability_still_open(OrchestratorProfile.from_dict(decided), entry))
        self.assertEqual(capability_probe.OWNER_ONLY, ("install_and_deploy", "publish_changes"))


class RouteTests(unittest.TestCase):
    def test_the_owner_accepts_or_dismisses_a_passed_test(self) -> None:
        from asgi_client import request

        from loro_api.config import ConfigManager
        from loro_api.orchestrator import load_profile, save_profile
        from loro_api.server import create_app

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "data")
            path = cfg.data_dir / "orchestrator.json"
            save_profile(path, OrchestratorProfile.from_dict(TEAM))
            app = create_app(cfg_mgr=cfg)
            store = ProbeStore(cfg.data_dir / "capability_probes.json")
            for worker, model in (("haiku-1", "haiku"), ("sonnet", "sonnet")):
                store.record(worker, "/p", "build_and_test", "claude", model, "auto", ProbeResult("passed"))
            token = cfg.config.api_token
            _, body, _ = request(app, "GET", "/orchestrator/suggestions", token=token)
            self.assertEqual([c["executor_id"] for c in body["capabilities"]], ["haiku-1", "sonnet"])
            target = {"executor_id": "haiku-1", "project": "/p", "capability": "build_and_test"}
            self.assertEqual(request(app, "POST", "/orchestrator/suggestions/capability/apply", token=token,
                                     body=target)[0], 200)
            worker = next(w for w in load_profile(path).executors if w.id == "haiku-1")  # type: ignore[union-attr]
            self.assertEqual(worker.project_capabilities[str(Path("/p").resolve())]["build_and_test"].status, "yes")  # the profile keeps resolved folders
            self.assertEqual(request(app, "POST", "/orchestrator/suggestions/capability/dismiss", token=token,
                                     body={**target, "executor_id": "sonnet"})[0], 200)
            _, body, _ = request(app, "GET", "/orchestrator/suggestions", token=token)
            self.assertEqual(body["capabilities"], [])
            self.assertEqual(request(app, "POST", "/orchestrator/suggestions/capability/apply", token=token,
                                     body={**target, "capability": "publish_changes"})[0], 400)

            # A folder reached through a link (macOS /var → /private/var) is saved resolved, not refused.
            real = Path(tmp).resolve() / "proyecto"
            real.mkdir()
            worktree_include._link_directory(real, Path(tmp) / "enlace")  # a junction on Windows (no symlink privilege)
            linked = str(Path(tmp) / "enlace")
            store.record("haiku-1", linked, "build_and_test", "claude", "haiku", "auto", ProbeResult("passed"))
            self.assertEqual(request(app, "POST", "/orchestrator/suggestions/capability/apply", token=token,
                                     body={**target, "project": linked})[0], 200)
            worker = next(w for w in load_profile(path).executors if w.id == "haiku-1")  # type: ignore[union-attr]
            self.assertEqual(worker.project_capabilities[str(real)]["build_and_test"].status, "yes")


    def test_the_activity_list_has_a_row_to_decide_each_passed_test(self) -> None:
        from asgi_client import request

        from loro_api.config import ConfigManager
        from loro_api.orchestrator import save_profile
        from loro_api.server import create_app

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "data")
            save_profile(cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(TEAM))
            app = create_app(cfg_mgr=cfg)
            ProbeStore(cfg.data_dir / "capability_probes.json").record(
                "haiku-1", "/p", "build_and_test", "claude", "haiku", "auto", ProbeResult("passed"))
            token = cfg.config.api_token
            _, inbox, _ = request(app, "GET", "/inbox", token=token, headers={"X-Loro-Lang": "es"})
            rows = [r for r in inbox["items"] if r["kind"] == "proposals"]
            self.assertEqual([r["target"] for r in rows], ["adjustment"])  # no aggregate row besides it
            self.assertEqual(rows[0]["action"], {"type": "capability", "executor_id": "haiku-1", "project": "/p",
                                                 "capability": "build_and_test", "profile_id": "default"})
            self.assertIn("haiku-1", rows[0]["title"])
            self.assertEqual(request(app, "POST", "/orchestrator/suggestions/capability/apply", token=token,
                                     body=rows[0]["action"])[0], 200)
            _, inbox, _ = request(app, "GET", "/inbox", token=token)
            self.assertEqual([r for r in inbox["items"] if r["kind"] == "proposals"], [])

    def test_two_approvals_at_once_both_stay_and_an_old_team_is_refused(self) -> None:
        import asyncio

        from asgi_client import arequest, request

        from loro_api.config import ConfigManager
        from loro_api.orchestrator import load_profile, save_profile
        from loro_api.server import create_app

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "data")
            path = cfg.data_dir / "orchestrator.json"
            save_profile(path, OrchestratorProfile.from_dict(TEAM))
            app = create_app(cfg_mgr=cfg)
            store = ProbeStore(cfg.data_dir / "capability_probes.json")
            for worker, model in (("haiku-1", "haiku"), ("sonnet", "sonnet")):
                store.record(worker, "/p", "build_and_test", "claude", model, "auto", ProbeResult("passed"))
            token = cfg.config.api_token
            _, inbox, _ = request(app, "GET", "/inbox", token=token)
            rows = [r for r in inbox["items"] if r["kind"] == "proposals"]
            self.assertEqual(len(rows), 2)
            self.assertIn("p", rows[0]["detail"])  # a build proposal says which project it is for

            async def both() -> list[int]:
                answers = await asyncio.gather(*(arequest(
                    app, "POST", "/orchestrator/suggestions/capability/apply", token=token, body=row["action"]) for row in rows))
                return [answer[0] for answer in answers]

            self.assertEqual(asyncio.run(both()), [200, 200])
            saved = load_profile(path)
            done = [w.id for w in saved.executors if w.project_capabilities.get(str(Path("/p").resolve()))]  # type: ignore[union-attr]  # the server keys by the resolved path
            self.assertEqual(sorted(done), ["haiku-1", "sonnet"])
            stale = {**rows[0]["action"], "profile_id": "another-team"}
            self.assertEqual(request(app, "POST", "/orchestrator/suggestions/capability/apply", token=token, body=stale)[0], 409)

    def test_accepting_needs_an_open_passed_test(self) -> None:
        from asgi_client import request

        from loro_api.config import ConfigManager
        from loro_api.orchestrator import load_profile, save_profile
        from loro_api.server import create_app

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "data")
            path = cfg.data_dir / "orchestrator.json"
            save_profile(path, OrchestratorProfile.from_dict(TEAM))
            app = create_app(cfg_mgr=cfg)
            store = ProbeStore(cfg.data_dir / "capability_probes.json")
            token = cfg.config.api_token
            target = {"executor_id": "haiku-1", "project": "/p", "capability": "run_commands"}

            def apply(body: dict[str, str]) -> int:
                return request(app, "POST", "/orchestrator/suggestions/capability/apply", token=token, body=body)[0]

            self.assertEqual(apply(target), 404)  # never tested
            store.record("haiku-1", "/p", "run_commands", "claude", "haiku", "auto", ProbeResult("failed", "FAIL"))
            self.assertEqual(apply(target), 404)  # tested, did not pass
            store.record("haiku-1", "/p", "run_commands", "claude", "sonnet", "auto", ProbeResult("passed"))
            self.assertEqual(apply(target), 404)  # passed with another model
            store.record("haiku-1", "/p", "run_commands", "claude", "haiku", "auto", ProbeResult("passed"))
            self.assertEqual(apply({**target, "project": "/otro"}), 404)  # another project
            store.dismiss("haiku-1", "/p", "run_commands")
            self.assertEqual(apply(target), 404)  # the owner dismissed it
            worker = next(w for w in load_profile(path).executors if w.id == "haiku-1")  # type: ignore[union-attr]
            self.assertNotIn("run_commands", worker.capabilities)
            store.record("haiku-1", "/p", "run_commands", "claude", "haiku", "auto", ProbeResult("passed"))
            self.assertEqual(apply(target), 200)
            self.assertEqual(apply(target), 404)  # already decided

    def test_saving_the_profile_with_the_capability_marked_clears_the_badge(self) -> None:
        # Seen by the owner on 2026-12-11: he marked «Yes» and saved, and the orchestrator badge still said 4.
        # The team is validated against the engines that are available, and a clean machine (CI) has none installed.
        from unittest import mock

        from loro_api.adapters.agy import AgyAdapter
        from loro_api.adapters.claude import ClaudeAdapter
        for adapter in (AgyAdapter, ClaudeAdapter):
            patcher = mock.patch.object(adapter, "is_available", return_value=True)
            patcher.start()
            self.addCleanup(patcher.stop)
        from asgi_client import request

        from loro_api.config import ConfigManager
        from loro_api.orchestrator import save_profile
        from loro_api.server import create_app

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "data")
            save_profile(cfg.data_dir / "orchestrator.json", OrchestratorProfile.from_dict(TEAM))
            app = create_app(cfg_mgr=cfg)
            ProbeStore(cfg.data_dir / "capability_probes.json").record(
                "haiku-1", "/p", "run_commands", "claude", "haiku", "auto", ProbeResult("passed"))
            token = cfg.config.api_token
            _, badge, _ = request(app, "GET", "/inbox/count", token=token)
            self.assertEqual(badge["pending_proposals"]["orchestrator"], 1)
            decided = {**TEAM, "executors": [
                {**TEAM["executors"][0], "capabilities": {"run_commands": {"status": "yes", "reason": ""}}},
                *TEAM["executors"][1:]]}
            put = request(app, "PUT", "/orchestrator/profile", token=token, body=decided)
            self.assertEqual(put[0], 200, put[1])
            _, badge, _ = request(app, "GET", "/inbox/count", token=token)  # no 15 s of stale count
            self.assertEqual(badge["pending_proposals"]["orchestrator"], 0)


if __name__ == "__main__":
    unittest.main()
