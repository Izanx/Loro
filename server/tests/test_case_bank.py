"""The case bank: every finished task of the owner leaves a record (what was asked, the project before and after, what
it cost, what the owner did with it); the trees are kept alive for Git by one ref per case; nothing of it costs the turn
anything, and with the switch off nothing is read, written or created."""

import asyncio
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from asgi_client import CHAT_END, wait_for_stream
from fakes import ScriptedRegistry
from test_conversation_copies import Writer

from loro_api import case_bank as case_bank_module
from loro_api import maintenance
from loro_api.case_bank import REF_PREFIX, CaseBank, CaseBankError
from loro_api.config import ConfigManager
from loro_api.conversation_copies import CopyStore
from loro_api.knowledge_store import project_key
from loro_api.schemas import TurnRestoreRequest
from loro_api.server import create_app
from loro_api.turn_changes import save, snapshot

# Built at run time, so the scan of interno/publicar.sh does not take it for a real key.
FAKE_GITHUB_TOKEN = "ghp_" + "abcdefghijklmnopqrstuvwxyz0123"

DAY_AFTER_OFF = {"day_after": False, "day_after_engine": "", "day_after_model": "", "cross_review": False, "learn_corrections": False,
                 "engine_canary": False, "helper_engine": "", "helper_model": "", "compare_new_models": False,
                 "big_change_files": 5, "big_change_lines": 150, "quota_floor": 20, "night_from": 2, "night_to": 6}  # what spends quota, off by default


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True)
    return done.stdout


def refs(folder: Path) -> list[str]:
    return git(folder, "for-each-ref", "--format=%(refname)", "refs/loro").split()


def done_event(**extra: Any) -> dict[str, Any]:
    return {"type": "done", "conversation_id": "c1", "response": "ok", "duration_seconds": 2.0,
            "usage": {"new_tokens": 120, "processed_tokens": 900}, **extra}


class Tmp(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.data = self.root / "data"
        self.data.mkdir()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "base.txt").write_text("one\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "first")
        self.on = True
        self.bank = CaseBank(self.data, lambda: self.on, lambda: {"loro_version": "9.9.9", "note": "see /home/someone/work/x"})
        self.project = project_key(str(self.repo)) or ""

    async def turn(self, write: str | None = "a.txt", end: str = "done", *, repo: Path | None = None,
                   prompt: str = "Add a.txt", commands: tuple[tuple[str, bool], ...] = (), message: str = "boom",
                   workdir: Path | None = None, kind: str = "chat", conversation: str = "c1") -> list[dict[str, Any]]:
        folder = repo or self.repo

        async def events() -> Any:
            yield {"type": "init", "conversation_id": conversation}
            for index, (command, ok) in enumerate(commands):
                yield {"type": "status", "state": "tool", "tool_name": "run_command", "command": command,
                       "step_state": "DONE" if ok else "FAILED", "step_index": index}
            if write:
                (folder / write).write_text("hello\nworld\n", encoding="utf-8")
            if end == "done":
                yield done_event(conversation_id=conversation)
            elif end == "error":
                yield {"type": "error", "message": message}
            elif end == "cancelled":
                yield {"type": "cancelled", "message": "Run cancelled"}

        seen = [e async for e in self.bank.observed(
            events(), kind=kind, engine="claude", model="sonnet", prompt=prompt, conversation_id=conversation,
            workdir=workdir or folder, project=folder)]
        await asyncio.gather(*self.bank._tasks)  # the saving goes on after the last event
        return seen

    def cases(self) -> list[dict[str, Any]]:
        return self.bank.rows("cases", self.project)

    def attempts(self) -> list[dict[str, Any]]:
        return self.bank.rows("attempts", self.project)


class CaseTests(Tmp):
    async def test_a_turn_that_changed_files_leaves_a_case_with_its_trees_pinned(self) -> None:
        await self.turn(commands=(("pytest -q", True), ("make deploy", False)))
        (case,) = self.cases()
        self.assertEqual((case["kind"], case["engine"], case["model"], case["conversation_id"]), ("chat", "claude", "sonnet", "c1"))
        self.assertEqual(case["prompt"], "Add a.txt")
        self.assertEqual(json.loads(case["files"]), ["a.txt"])
        self.assertEqual((case["lines_added"], case["lines_removed"]), (2, 0))
        self.assertEqual((case["new_tokens"], case["processed_tokens"], case["seconds"], case["steps"]), (120, 900, 2, 2))
        self.assertEqual([c["command"] for c in json.loads(case["commands"])], ["pytest -q", "make deploy"])
        self.assertEqual([c["ok"] for c in json.loads(case["commands"])], [True, False])
        self.assertEqual(case["head_commit"], git(self.repo, "rev-parse", "HEAD").strip())
        self.assertEqual(refs(self.repo), [f"{REF_PREFIX}{case['id']}"])  # ONE ref per case
        self.assertEqual(git(self.repo, "rev-parse", f"{case['after_commit']}^").strip(), case["before_commit"])
        self.assertEqual(git(self.repo, "show", "--stat", "--format=", case["after_commit"]).split()[0], "a.txt")
        self.assertEqual(case["outcome"], "unknown")
        if os.name == "posix":
            self.assertEqual(self.bank.path.stat().st_mode & 0o777, 0o600)

    async def test_what_is_not_a_case_leaves_an_attempt_and_no_ref(self) -> None:
        await self.turn(write=None)  # asked something, nothing changed
        await self.turn(end="error", message="The engine crashed", conversation="c2")
        await self.turn(end="error", message="You've hit your 5-hour limit · resets 10:30am", conversation="c3")
        await self.turn(end="cancelled", conversation="c4")
        outside = self.root / "plain"
        outside.mkdir()
        await self.turn(repo=outside, conversation="c5")  # not a Git project
        self.assertEqual(self.cases(), [])
        self.assertEqual(refs(self.repo), [])
        results = sorted(a["result"] for a in self.attempts())
        self.assertEqual(results, ["cancelled", "failed", "no_changes", "quota"])
        plain = self.bank.rows("attempts", project_key(str(outside)) or "")
        self.assertEqual([a["result"] for a in plain], ["not_git"])
        self.assertTrue(all(a["loop_suspected"] == 0 for a in self.attempts()))
        quota = next(a for a in self.attempts() if a["result"] == "quota")
        self.assertEqual(quota["prompt"], "Add a.txt")

    async def test_the_trees_survive_the_cleaning_of_git(self) -> None:
        await self.turn()
        (case,) = self.cases()
        git(self.repo, "reflog", "expire", "--expire=now", "--all")
        git(self.repo, "gc", "--prune=now", "-q")
        for commit in (case["before_commit"], case["after_commit"]):
            self.assertEqual(git(self.repo, "cat-file", "-t", commit).strip(), "commit")

    async def test_a_normal_push_does_not_send_the_refs_but_a_mirror_does(self) -> None:
        await self.turn()
        remote = self.root / "remote.git"
        remote.mkdir()
        git(remote, "init", "-q", "--bare")
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "-q", "origin", "main")
        self.assertEqual(refs(remote), [])
        git(self.repo, "push", "-q", "--mirror", "origin")
        self.assertEqual(len(refs(remote)), 1)  # what SECURITY.md warns about

    async def test_secrets_of_the_task_and_of_its_commands_are_stored_hidden(self) -> None:
        with mock.patch.object(case_bank_module.project_secrets, "known_with", return_value=("hunter2hunter2",)):
            await self.turn(prompt="Use the password hunter2hunter2 and token " + FAKE_GITHUB_TOKEN,
                            commands=(("deploy --key hunter2hunter2", True),))
        (case,) = self.cases()
        dumped = json.dumps(case)
        self.assertNotIn("hunter2hunter2", dumped)
        self.assertNotIn(FAKE_GITHUB_TOKEN, dumped)

    async def test_a_very_long_task_is_cut_and_says_so(self) -> None:
        await self.turn(prompt="x " * 25_000)
        (case,) = self.cases()
        self.assertEqual((len(case["prompt"]), case["prompt_cut"]), (20_000, 1))

    async def test_the_commands_the_project_declares_as_checks_are_recognised(self) -> None:
        (self.repo / ".loro.json").write_text(json.dumps({"actions": {"test": {"command": "python -m unittest"}}}),
                                              encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "recipes")
        with mock.patch.object(case_bank_module, "declared_checks",
                               return_value=[{"name": "Tests", "command": "python -m unittest"}]):
            await self.turn(commands=(("python -m unittest discover -q", True), ("ls", True)))
        (case,) = self.cases()
        self.assertEqual([c["declared"] for c in json.loads(case["commands"])], [True, False])
        self.assertEqual(json.loads(case["checks_declared"]), ["Tests"])

    async def test_a_repository_without_commits_makes_a_case_too(self) -> None:
        fresh = self.root / "fresh"
        fresh.mkdir()
        git(fresh, "init", "-q", "-b", "main")
        await self.turn(repo=fresh)
        (case,) = self.bank.rows("cases", project_key(str(fresh)) or "")
        self.assertEqual(case["head_commit"], "")
        self.assertEqual(git(fresh, "rev-parse", f"{case['after_commit']}^").strip(), case["before_commit"])

    async def test_a_turn_in_a_copy_is_kept_against_the_project_it_came_from(self) -> None:
        copy = self.root / "copy"
        git(self.repo, "worktree", "add", "-q", "-b", "side", str(copy))
        await self.turn(workdir=copy, repo=self.repo, write=None)  # the copy's own files are looked at, not the project's
        self.assertEqual(self.cases(), [])

        async def events() -> Any:
            (copy / "c.txt").write_text("in the copy\n", encoding="utf-8")
            yield done_event()

        _ = [e async for e in self.bank.observed(events(), kind="chat", engine="claude", model="", prompt="p",
                                                  conversation_id="c1", workdir=copy, project=self.repo)]
        await asyncio.gather(*self.bank._tasks)
        (case,) = self.cases()
        self.assertEqual(json.loads(case["files"]), ["c.txt"])
        self.assertEqual(refs(self.repo), [f"{REF_PREFIX}{case['id']}"])  # one ref, visible from the project


class NoBody:
    """A request without a body, as an older client sends to discard."""

    async def json(self) -> object:
        raise ValueError("no body")


class OutcomeTests(Tmp):
    async def test_the_most_recent_case_of_the_conversation_gets_what_the_owner_did(self) -> None:
        await self.turn(write="a.txt")
        await self.turn(write="b.txt")
        old, recent = self.cases()
        self.assertTrue(self.bank.mark_outcome("c1", "accepted"))
        self.assertEqual([c["outcome"] for c in self.cases()], ["unknown", "accepted"])
        self.assertEqual(old["id"], self.cases()[0]["id"])
        self.assertNotEqual(recent["id"], old["id"])
        self.assertTrue(self.bank.mark_outcome("c1", "rejected"))  # same strength: the later wins
        self.assertEqual(self.cases()[1]["outcome"], "rejected")

    async def test_a_weaker_signal_does_not_overwrite_a_stronger_one(self) -> None:
        await self.turn()
        self.bank.mark_outcome("c1", "accepted")
        self.assertFalse(self.bank.mark_outcome("c1", "redone"))
        self.assertFalse(self.bank.mark_outcome("c1", "reverted"))
        self.assertFalse(self.bank.mark_outcome("c1", "unknown"))
        self.assertEqual(self.cases()[0]["outcome"], "accepted")
        self.assertFalse(self.bank.mark_outcome("c1", "nonsense"))
        self.assertFalse(self.bank.mark_outcome("other", "accepted"))

    async def test_applying_discarding_and_restoring_are_the_signals(self) -> None:
        await self.turn(conversation="applied")
        await self.turn(write="b.txt", conversation="discarded")
        await self.turn(write="c.txt", conversation="restored")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            manager = ConfigManager(Path(tmp))
            manager.update({"projects_dirs": [str(self.root)]})  # the project counts as opened
            app = create_app(cfg_mgr=manager)
            # The routes read the same database file the bank above wrote.
            shutil_copy = Path(tmp) / "cases.sqlite3"
            shutil_copy.write_bytes(self.bank.path.read_bytes())
            fake = SimpleNamespace(workdir=str(self.repo), conversation_id="applied", id="s1", project=str(self.repo), engine="claude")
            apply_route = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/sandbox/{sandbox_id}/apply")
            discard_route = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/sandbox/{sandbox_id}/discard")
            restore_route = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/turns/restore")
            with mock.patch.object(CopyStore, "get", return_value=fake), \
                    mock.patch.object(CopyStore, "apply", return_value=(True, "ok", [])), \
                    mock.patch.object(CopyStore, "discard", return_value=None):
                await apply_route("s1")
                fake.conversation_id = "discarded"
                await discard_route("s1", NoBody())  # an older client sends no reason
            before = snapshot(self.repo) or ("", "")
            (self.repo / "d.txt").write_text("later\n", encoding="utf-8")
            later = snapshot(self.repo) or ("", "")
            save(manager.data_dir, "restored", str(self.repo), before[1], later[1])
            await restore_route(TurnRestoreRequest(conversation_id="restored", workdir=str(self.repo), index=0))
            result = CaseBank(manager.data_dir, lambda: True).rows("cases", self.project)
        self.assertEqual({c["conversation_id"]: c["outcome"] for c in result},
                         {"applied": "accepted", "discarded": "rejected", "restored": "reverted"})


class RetentionTests(Tmp):
    def age(self, case_id: str, days: int) -> None:
        stamp = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with sqlite3.connect(self.bank.path) as conn:
            conn.execute("UPDATE cases SET created_at = ? WHERE id = ?", (stamp, case_id))

    async def test_case_301_removes_the_oldest_with_its_ref_and_old_ones_go_too(self) -> None:
        with mock.patch.object(case_bank_module, "MAX_CASES", 20), \
                mock.patch.object(case_bank_module, "declared_checks", return_value=[]):
            await self.over_the_limit(20)

    async def over_the_limit(self, limit: int) -> None:
        await self.turn(write="a.txt")
        (first,) = self.cases()
        self.age(first["id"], 1)
        for number in range(limit):
            self.bank.save_case(
                project=self.project, pin_root=self.project, kind="chat", engine="claude", model="", conversation_id="",
                prompt=f"case {number}", before_tree=git(self.repo, "write-tree").strip(),
                after_tree=git(self.repo, "write-tree").strip(), commands=[], usage={}, seconds=1, steps=0)
        rows = self.cases()
        self.assertEqual(len(rows), limit)
        self.assertNotIn(first["id"], [r["id"] for r in rows])
        self.assertNotIn(f"{REF_PREFIX}{first['id']}", refs(self.repo))
        self.assertEqual(len(refs(self.repo)), limit)
        oldest = self.cases()[0]
        self.age(oldest["id"], 181)
        self.assertEqual(maintenance.prune_case_bank(self.bank), 1)
        self.assertNotIn(oldest["id"], [r["id"] for r in self.cases()])
        self.assertNotIn(f"{REF_PREFIX}{oldest['id']}", refs(self.repo))

    async def test_a_project_folder_that_is_gone_loses_its_rows_without_errors(self) -> None:
        await self.turn()
        (case,) = self.cases()
        self.age(case["id"], 200)
        moved = self.repo.with_name("gone")
        self.repo.rename(moved)
        self.assertEqual(self.bank.prune(), 1)
        self.assertEqual(self.cases(), [])

    async def test_attempts_are_kept_90_days_and_2000_rows(self) -> None:
        with mock.patch.object(case_bank_module, "MAX_ATTEMPTS", 30):
            self.fill_attempts()
        self.assertEqual(len(self.attempts()), 30)
        stamp = (datetime.now(UTC) - timedelta(days=91)).isoformat()
        with sqlite3.connect(self.bank.path) as conn:
            conn.execute("UPDATE attempts SET created_at = ?", (stamp,))
        self.bank.prune()
        self.assertEqual(self.attempts(), [])

    def fill_attempts(self) -> None:
        for number in range(35):
            self.bank.save_attempt(project=self.project, kind="chat", engine="claude", model="", conversation_id="",
                                   result="failed", error_kind="", prompt=f"a{number}", new_tokens=0, seconds=1, steps=0)


class SwitchAndSafetyTests(Tmp):
    async def test_with_the_switch_off_nothing_is_created_and_the_turn_is_untouched(self) -> None:
        self.on = False
        seen = await self.turn()
        self.assertEqual(seen[-1]["type"], "done")
        self.assertFalse(self.bank.path.exists())
        self.assertFalse((self.data / "baseline").exists())
        self.assertEqual(refs(self.repo), [])
        self.assertEqual(self.bank.summary(self.project), {"count": 0, "oldest": "", "by_outcome": {}, "disk_refs": 0})

    async def test_a_failure_of_git_while_pinning_means_no_case_and_the_turn_ends_as_usual(self) -> None:
        with mock.patch.object(case_bank_module, "pin", side_effect=subprocess.CalledProcessError(1, "git")):
            seen = await self.turn()
        self.assertEqual([e["type"] for e in seen], ["init", "done"])
        self.assertEqual(self.cases(), [])
        self.assertEqual(refs(self.repo), [])

    async def test_a_failure_of_the_disk_never_reaches_the_turn(self) -> None:
        with mock.patch.object(CaseBank, "_ready", side_effect=OSError("disk full")):
            seen = await self.turn()
        self.assertEqual(seen[-1]["type"], "done")
        self.assertEqual(refs(self.repo), [])  # the trees were not kept for a row that could not be written

    async def test_saving_happens_after_the_done_has_gone_out(self) -> None:
        def slow(self_: CaseBank, job: dict[str, Any]) -> None:
            time.sleep(4.0)  # long enough that a slow machine does not blur «held the stream» with «was just slow»

        with mock.patch.object(CaseBank, "_save_turn", slow):
            started = time.monotonic()
            arrived = 0.0

            async def events() -> Any:
                (self.repo / "a.txt").write_text("x\n", encoding="utf-8")
                yield done_event()

            async for event in self.bank.observed(events(), kind="chat", engine="claude", model="", prompt="p",
                                                   conversation_id="c1", workdir=self.repo):
                if event["type"] == "done":
                    arrived = time.monotonic() - started
            consumed = time.monotonic() - started
            await asyncio.gather(*self.bank._tasks)
        self.assertLess(consumed, 2.5)  # the slow saving did not hold the stream
        self.assertLess(arrived, 2.5)

    async def test_a_database_of_a_newer_version_gives_a_clear_error(self) -> None:
        with sqlite3.connect(self.bank.path) as conn:
            conn.execute("PRAGMA user_version = 99")
        with self.assertRaisesRegex(CaseBankError, "newer than"):
            self.bank.save_attempt(project=self.project, kind="chat", engine="claude", model="", conversation_id="",
                                   result="failed", error_kind="", prompt="", new_tokens=0, seconds=0, steps=0)

    async def test_an_older_database_is_copied_before_it_is_migrated(self) -> None:
        with sqlite3.connect(self.bank.path) as conn:
            conn.execute("CREATE TABLE old (x)")  # a database that is not empty and has an older version (0)
        with mock.patch.object(case_bank_module, "SCHEMA_VERSION", 1), \
                mock.patch.object(case_bank_module, "backup_before_migration") as backup:
            self.bank._ready()
        backup.assert_called_once()


class ApiTests(Tmp):
    async def test_summary_counts_and_delete_removes_only_the_project_asked(self) -> None:
        other = self.root / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        await self.turn()
        await self.turn(write="o.txt", repo=other, conversation="o1")
        summary = self.bank.summary(self.project)
        self.assertEqual((summary["count"], summary["disk_refs"], summary["by_outcome"]), (1, 1, {"unknown": 1}))
        self.assertTrue(summary["oldest"])
        other_key = project_key(str(other)) or ""
        self.assertEqual(self.bank.delete(self.project), 1)
        self.assertEqual((self.cases(), refs(self.repo)), ([], []))
        self.assertEqual(len(self.bank.rows("cases", other_key)), 1)
        self.assertEqual(len(refs(other)), 1)

    async def test_the_routes_ask_the_same_questions_and_delete_with_the_switch_off(self) -> None:
        await self.turn()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            manager = ConfigManager(Path(tmp))
            (Path(tmp) / "cases.sqlite3").write_bytes(self.bank.path.read_bytes())
            manager.update({"automation": {"case_bank": False}})
            app = create_app(cfg_mgr=manager)
            summary = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/cases/summary"
                           and "GET" in getattr(r, "methods", ()))
            delete = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/cases"
                          and "DELETE" in getattr(r, "methods", ()))
            self.assertEqual((await summary(project=str(self.repo)))["count"], 1)
            self.assertEqual(await delete(project=str(self.repo)), {"deleted": 1})
            self.assertEqual((await summary(project=str(self.repo)))["count"], 0)


class BaselineTests(Tmp):
    async def test_the_baseline_is_written_once_never_overwritten_and_holds_no_secrets_or_paths(self) -> None:
        self.bank = CaseBank(self.data, lambda: True, lambda: {
            "loro_version": "1.0", "memories": [{"title": "Deploy to /home/someone/work/app with " + FAKE_GITHUB_TOKEN}]})
        await self.turn()
        target = self.data / "baseline" / "baseline.json"
        self.assertTrue(target.is_file())
        first = target.read_text(encoding="utf-8")
        data = json.loads(first)
        self.assertEqual(data["loro_version"], "1.0")
        self.assertNotIn("/home/", first)
        self.assertNotIn(FAKE_GITHUB_TOKEN, first)
        self.bank = CaseBank(self.data, lambda: True, lambda: {"loro_version": "2.0"})
        await self.turn(write="b.txt")
        self.assertEqual(target.read_text(encoding="utf-8"), first)  # a later turn does not overwrite it

    def test_build_baseline_keeps_titles_and_fingerprints_not_the_texts(self) -> None:
        cfg = ConfigManager(self.data / "cfg").config
        built = case_bank_module.build_baseline(
            cfg, version="1.2.3", engines=["claude"], profile=None,
            entries=[{"title": "Rule", "scope": "general", "text": "the secret text"}],
            skills=[{"name": "skill-x", "scope": "general", "enabled": True}])
        dumped = json.dumps(built)
        self.assertNotIn("the secret text", dumped)
        self.assertEqual(built["memories"][0]["title"], "Rule")
        self.assertEqual(len(built["memories"][0]["fingerprint"]), 12)
        self.assertEqual(built["automation"], {"case_bank": True, "stale_memories": True, "loop_watch": True, "loop_attempts": 3, "task_state": True, **DAY_AFTER_OFF})
        self.assertTrue(built["engines"]["claude"]["available"])
        self.assertNotIn("bin", built["engines"]["claude"])


class WholeTurnTests(unittest.IsolatedAsyncioTestCase):
    """A chat turn of the real server, through the socket, leaves its case; the switch off leaves nothing."""

    async def chat(self, enabled: bool) -> tuple[Path, ConfigManager]:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        project = root / "repo"
        project.mkdir()
        git(project, "init", "-q", "-b", "main")
        (project / "base.txt").write_text("v1", encoding="utf-8")
        git(project, "add", "-A")
        git(project, "commit", "-q", "-m", "init")
        cfg = ConfigManager(data_dir=root / "data")
        cfg.config.default_workdir = str(project)
        cfg.update({"automation": {"case_bank": enabled}})
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(Writer()))
        patcher.start()
        self.addCleanup(patcher.stop)
        app = create_app(cfg_mgr=cfg)
        incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        received: list[dict[str, Any]] = []
        incoming.put_nowait({"type": "websocket.connect"})

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "websocket.send":
                received.append(json.loads(message["text"]))

        headers = [(b"host", b"loro.local"), (b"authorization", f"Bearer {cfg.config.api_token}".encode())]
        scope = {"type": "websocket", "path": "/ws/chat", "raw_path": b"/ws/chat", "query_string": b"", "root_path": "",
                 "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000),
                 "server": ("loro.local", 80), "subprotocols": []}
        socket = asyncio.create_task(app(scope, incoming.get, send))
        message = {"type": "chat", "prompt": "Write it", "client_message_id": "Write it", "workdir": str(project)}
        incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})
        await wait_for_stream(received, "Write it", *CHAT_END)
        if enabled:  # the case is saved after the done: wait for it (a fixed pause is too short on a slow machine)
            key = project_key(str(project)) or ""
            for _ in range(100):
                with suppress(sqlite3.OperationalError):  # the table does not exist until the first save
                    if CaseBank(cfg.data_dir, lambda: True).rows("cases", key):
                        break
                await asyncio.sleep(0.2)
        else:
            await asyncio.sleep(0.5)
        incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(socket, 5)
        return project, cfg

    async def test_a_chat_turn_leaves_its_case(self) -> None:
        project, cfg = await self.chat(True)
        cases = CaseBank(cfg.data_dir, lambda: True).rows("cases", project_key(str(project)) or "")
        self.assertEqual([c["prompt"] for c in cases], ["Write it"])
        self.assertEqual(json.loads(cases[0]["files"]), ["Write it.txt"])
        self.assertEqual(len(refs(project)), 1)

    async def test_with_the_switch_off_the_same_turn_leaves_nothing(self) -> None:
        project, cfg = await self.chat(False)
        self.assertFalse((cfg.data_dir / "cases.sqlite3").exists())
        self.assertEqual(refs(project), [])



class OwnerRequestTest(unittest.TestCase):
    def test_loro_instruction_and_context_blocks_are_not_the_request(self) -> None:
        wrapped = ("Instrucción: Responde de forma directa, concisa y sin relleno.\n\n"
                   "[[LORO:contexto]]\nmemories\n[[/LORO:contexto]]\n\n"
                   "[[LORO:contexto]]\nteam\n[[/LORO:contexto]]\n\nfix the login bug")
        self.assertEqual(case_bank_module.owner_request(wrapped), "fix the login bug")
        self.assertEqual(case_bank_module.owner_request("plain request"), "plain request")


if __name__ == "__main__":
    unittest.main()
