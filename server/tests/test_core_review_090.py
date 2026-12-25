"""Fixes of the 0.9.0 review in the server's core: what is kept, what is forgotten and what does not wait."""

import asyncio
import json
import os
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import (
    app_update,
    diffstat,
    model_compare,
    project_changes,
    scheduler,
    task_contract,
    worktrees,
)
from loro_api.activity import ActivityStore, TurnActivity
from loro_api.adapters import claude
from loro_api.config import ConfigManager
from loro_api.json_store import StoreUnreadable
from loro_api.run_journal import RunJournal, TrackedRun
from loro_api.server import create_app


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                          capture_output=True, text=True).stdout


class Case(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def repo(self) -> Path:
        project = self.root / "p"
        project.mkdir()
        git(project, "init", "-qb", "main")
        (project / "a.txt").write_text("uno\n")
        git(project, "add", "-A")
        git(project, "commit", "-qm", "uno")
        return project


class ActivityTests(Case):
    def test_a_deleted_conversation_leaves_nothing_and_old_turns_make_room(self) -> None:
        store = ActivityStore(self.root / "turn-activity.sqlite3")
        store.forget("claude", "c1")  # no file yet
        self.assertEqual(store.prune(), 0)
        for index in range(6):
            turn = TurnActivity()
            turn.record({"type": "status", "tool_name": "run", "command": f"secreto-{index}", "output": "x" * 5000})
            store.save("claude", f"c{index % 2}", f"respuesta {index}", turn)
        store.forget("claude", "c1")
        self.assertNotIn(b"secreto-1", store.path.read_bytes())
        self.assertIn(b"secreto-4", store.path.read_bytes())
        self.assertEqual(store.prune(keep_bytes=6000), 2)
        with sqlite3.connect(store.path) as conn:
            self.assertEqual(conn.execute("SELECT conversation_id FROM activity").fetchall(), [("c0",)])
        conn.close()

    def test_a_full_disk_does_not_cut_the_answer(self) -> None:
        journal = RunJournal(self.root / "runs.sqlite3")
        journal.initialize()
        run = TrackedRun(journal, {}, "r1")
        with mock.patch.object(journal, "set_conversation", side_effect=sqlite3.OperationalError("disk full")):
            asyncio.run(run.observe({"type": "init", "conversation_id": "c1"}))


class ListTests(Case):
    def test_a_transcript_that_did_not_change_is_read_once(self) -> None:
        folder = self.root / ".claude" / "projects" / "p"
        folder.mkdir(parents=True)
        path = folder / f"{uuid.uuid4()}.jsonl"
        lines = [{"type": "user", "timestamp": "2026-12-24T10:00:00Z", "cwd": "/p", "message": {"role": "user", "content": "hola"}},
                 *({"type": "assistant", "timestamp": "2026-12-24T10:00:01Z",
                    "message": {"id": "m", "role": "assistant", "content": [{"type": "text", "text": f"parte {n}"}]}}
                   for n in range(3))]
        path.write_text("\n".join(json.dumps(line) for line in lines))
        adapter = claude.ClaudeAdapter(self.root)
        with mock.patch.object(claude, "_claude_home", return_value=self.root / ".claude"), \
                mock.patch.object(claude, "_read_transcript", wraps=claude._read_transcript) as read:
            first = adapter._recent_sessions(20)
            self.assertEqual(adapter._recent_sessions(20), first)
            self.assertEqual(read.call_count, 1)
            self.assertNotIn("messages", first[0])
            (whole,) = adapter._recent_sessions(20, whole=True)
            self.assertEqual(whole["messages"][1]["text"], "parte 0\n\nparte 1\n\nparte 2")
            os.utime(path, (1, 1))
            adapter._recent_sessions(20)
            self.assertEqual(read.call_count, 3)

    def test_a_slow_project_does_not_hold_the_list_and_is_read_once(self) -> None:
        self.addCleanup(project_changes.forget)
        go, calls = threading.Event(), []

        def slow(folder: str) -> dict[str, object]:
            calls.append(folder)
            if folder == "/lento":
                go.wait(10)
            return {"branch": folder, "files": 1}
        with mock.patch.object(project_changes, "compute", side_effect=slow):
            started = time.monotonic()
            found = project_changes.of_many(["/lento", "/rapido"], wait=0.2)
            project_changes.of_many(["/lento"], wait=0.05)
            self.assertLess(time.monotonic() - started, 5)
            self.assertIsNone(found["/lento"])
            self.assertEqual(found["/rapido"], {"branch": "/rapido", "files": 1})
            go.set()
            self.assertEqual(project_changes.of_many(["/lento"], wait=5)["/lento"], {"branch": "/lento", "files": 1})
            self.assertEqual(calls.count("/lento"), 1)

    def test_a_folder_full_of_new_files_is_not_read_whole(self) -> None:
        for index in range(4):
            (self.root / f"{index}.txt").write_bytes(b"a\n" * 5000)
        items = [{"path": f"{index}.txt", "untracked": True} for index in range(4)]
        with mock.patch.object(diffstat, "TOTAL_BYTES", 15_000):
            measured = [item.get("additions") for item in diffstat.count_untracked(items, self.root)]
        self.assertEqual(measured, [5000, 5000, None, None])


class StoreTests(Case):
    def test_contracts_that_cannot_be_read_now_are_not_written_over(self) -> None:
        store = task_contract.ContractStore(self.root / "contracts.json")
        store._save({"viejo": {"id": "viejo"}})
        with mock.patch.object(Path, "read_text", side_effect=PermissionError), self.assertRaises(StoreUnreadable):
            store._save({**store._load(), "nuevo": {"id": "nuevo"}})
        self.assertEqual(list(store._load()), ["viejo"])

    def test_a_comparison_and_a_task_cut_by_a_restart_are_over(self) -> None:
        store = model_compare.ComparisonStore(self.root / "c.json")
        side = {"key": "a", "engine": "agy", "model": "", "label": "A"}
        store.save({"id": "r", "started": "2026-12-24T01:00", "ended": "", "sides": [side, {**side, "key": "b"}], "runs": [],
                    "cases": [], "stopped": "", "verdict": {}, "calibration": False, "repetitions": 2})
        store.close_interrupted()
        report = store.get("r") or {}
        self.assertTrue(report["ended"] and report["stopped"] and report["verdict"])
        tasks = scheduler.ScheduleStore(self.root / "s.json")
        made = tasks.add({"kind": "daily", "time": "03:00", "prompt": "x", "name": "P"}, datetime.now())
        tasks.update(made["id"], last_status="started")
        self.assertEqual([task["id"] for task in tasks.cut_short()], [made["id"]])
        self.assertEqual(tasks.cut_short(), [])

    def test_hand_edited_settings_do_not_stop_the_start_and_unreadable_ones_keep_the_key(self) -> None:
        ConfigManager(self.root)
        path = self.root / "config.json"
        raw = json.loads(path.read_text())
        path.write_text(json.dumps({**raw, "port": "abc", "backup_every_hours": None, "mcp_action_timeout": "x"}))
        config = ConfigManager(self.root).config
        self.assertEqual((config.port, config.backup_every_hours, config.mcp_action_timeout), (8765, 24, 240))
        self.assertEqual(config.api_token, raw["api_token"])
        before = path.read_bytes()
        with mock.patch("loro_api.config.time.sleep"), mock.patch.object(Path, "read_text", side_effect=PermissionError), \
                self.assertRaises(PermissionError):
            ConfigManager(self.root)
        self.assertEqual(path.read_bytes(), before)
        if os.name == "posix":
            self.assertEqual(self.root.stat().st_mode & 0o077, 0)


class CopyTests(Case):
    def test_a_delegation_does_not_go_into_another_branch(self) -> None:
        project = self.repo()
        tree = worktrees.create(project, self.root / "w", "t1", branch="loro/t1")
        (tree.root / "b.txt").write_text("dos\n")
        git(project, "checkout", "-qb", "otra")
        result = worktrees.merge(tree, ["."])
        self.assertFalse(result.applied)
        self.assertIn("main", result.message)
        self.assertIn(b"b.txt", result.kept_patch)
        git(project, "checkout", "-q", "main")
        self.assertTrue(worktrees.merge(tree, ["."]).applied)

    def test_the_fingerprint_sees_inside_a_new_file(self) -> None:
        project = self.repo()
        (project / "nuevo.py").write_text("a")
        before = scheduler.project_fingerprint(str(project))
        (project / "nuevo.py").write_text("ab")
        self.assertNotEqual(scheduler.project_fingerprint(str(project)), before)


class ClockTests(unittest.TestCase):
    @unittest.skipUnless(hasattr(time, "tzset"), "needs tzset")
    def test_every_some_hours_counts_real_hours_the_night_the_clock_changes(self) -> None:
        with mock.patch.dict(os.environ, {"TZ": "Europe/Madrid"}):
            time.tzset()
            try:
                due = scheduler.next_run({"kind": "hours", "every": 4}, datetime(2026, 10, 25, 0, 0))
            finally:
                os.environ.pop("TZ")
                time.tzset()
        time.tzset()
        self.assertEqual(due, datetime(2026, 10, 25, 3, 0))


class SwapTests(Case):
    def test_the_old_program_goes_back_when_the_new_one_cannot_start(self) -> None:
        target, new = self.root / "Loro", self.root / "n"
        target.write_text("viejo")
        new.write_text("nuevo")
        app_update.swap(new, target)
        app_update.pending_marker(target).write_text("0.9.1")
        self.assertEqual(target.read_text(), "nuevo")
        app_update.undo_swap(target)
        self.assertEqual(target.read_text(), "viejo")
        self.assertEqual([p.name for p in self.root.iterdir()], ["Loro"])

    def test_a_copy_cut_halfway_leaves_the_program_in_place(self) -> None:
        target, new = self.root / "Loro", self.root / "n"
        target.write_text("viejo")
        new.write_text("nuevo")
        with mock.patch.object(app_update.shutil, "move", side_effect=OSError("disk full")), \
                self.assertRaises(app_update.UpdateError):
            app_update.swap(new, target)
        self.assertEqual(target.read_text(), "viejo")
        self.assertFalse(target.with_name("Loro.previous").exists())


class RouteTests(Case):
    def test_an_impossible_path_is_a_bad_request(self) -> None:
        manager = ConfigManager(self.root)
        app = create_app(cfg_mgr=manager)
        for path in ("/a%00b", "/" + "x" * 5000):
            status, _, _ = request(app, "GET", f"/git/status?workdir={path}", token=manager.config.api_token)
            self.assertIn(status, (400, 403, 404), path[:10])
        status, _, _ = request(app, "POST", "/projects/add", token=manager.config.api_token, body={"path": "/a\0b"})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
