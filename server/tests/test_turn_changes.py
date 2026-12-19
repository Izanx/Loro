"""Files written by commands show up in the chat and in the session review, committed or not."""

import asyncio
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import request

from loro_api import turn_changes
from loro_api.config import ConfigManager
from loro_api.server import create_app

CID = "22222222-2222-2222-2222-222222222222"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.email=a@b.c", "-c", "user.name=t", *args],
                   check=True, capture_output=True)


class TurnChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        folders = [tempfile.TemporaryDirectory() for _ in range(2)]
        for folder in folders:
            self.addCleanup(folder.cleanup)
        data, home = (Path(f.name).resolve() for f in folders)
        patcher = mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.project = home / "proj"
        self.project.mkdir()
        git(self.project, "init", "-q")
        (self.project / "old.txt").write_text("a\n", encoding="utf-8")
        (self.project / "mine.txt").write_text("before the turn\n", encoding="utf-8")
        git(self.project, "add", "old.txt")
        git(self.project, "commit", "-qm", "start")
        self.cfg = ConfigManager(data)
        self.cfg.config.projects_dirs = [str(self.project)]
        self.cfg.config.default_workdir = str(self.project)
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_a_turn_that_writes_with_commands_and_commits(self) -> None:
        project = self.project

        async def agent(_self: Any, ctx: Any, **_: Any) -> Any:
            (project / "old.txt").write_text("changed by a script\n", encoding="utf-8")
            (project / "new.txt").write_text("new\n", encoding="utf-8")
            git(project, "add", "old.txt", "new.txt")
            git(project, "commit", "-qm", "by the agent")
            yield {"type": "done", "conversation_id": CID, "response": "hecho"}

        request(self.app, "POST", "/session", token=self.key, body={"workdir": str(project)})
        with mock.patch("loro_api.adapters.agy.AgyAdapter.stream_prompt", new=agent):
            _, stream, _ = request(self.app, "POST", "/chat/stream", token=self.key, body={"prompt": "hazlo"})
        events = [json.loads(line[6:]) for line in stream.decode().splitlines() if line.startswith("data: ")]
        step = next(e for e in events if e["type"] == "status")
        self.assertEqual(sorted(Path(p).name for p in step["paths"]), ["new.txt", "old.txt"])
        _, body, _ = request(self.app, "GET", f"/diff?workdir={project}&conversation_id={CID}&source=session",
                             token=self.key)
        self.assertEqual(sorted(f["display_path"] for f in body["files"]), ["new.txt", "old.txt"])
        self.assertIn("changed by a script", body["diff"])
        self.assertNotIn("mine.txt", json.dumps(body["files"]))  # untouched, although not committed

    def test_the_files_appear_while_the_agent_is_still_working(self) -> None:
        project = self.project
        command = {"type": "status", "state": "tool", "tool_name": "run_command", "step_state": "DONE"}

        async def agent(_self: Any, ctx: Any, **_: Any) -> Any:
            (project / "one.txt").write_text("1\n", encoding="utf-8")
            yield {**command, "step_index": 0}
            yield {**command, "step_index": 1}  # nothing new: no second notice
            (project / "two.txt").write_text("2\n", encoding="utf-8")
            yield {**command, "step_index": 2}
            yield {"type": "done", "conversation_id": CID, "response": "hecho"}

        request(self.app, "POST", "/session", token=self.key, body={"workdir": str(project)})
        with mock.patch("loro_api.adapters.agy.AgyAdapter.stream_prompt", new=agent), \
                mock.patch("loro_api.turn_changes.LIVE_LOOK_SECONDS", 0):
            _, stream, _ = request(self.app, "POST", "/chat/stream", token=self.key, body={"prompt": "hazlo"})
        events = [json.loads(line[6:]) for line in stream.decode().splitlines() if line.startswith("data: ")]
        notices = [(i, sorted(Path(p).name for p in e["paths"])) for i, e in enumerate(events) if e.get("paths")]
        self.assertEqual([names for _, names in notices], [["one.txt"], ["one.txt", "two.txt"]])
        done = next(i for i, e in enumerate(events) if e["type"] == "done")
        self.assertLess(notices[-1][0], done)  # shown before the answer ends

    def test_any_turn_orchestrator_relay_or_basic_connector(self) -> None:
        project, data = self.project, self.cfg.data_dir

        async def connector() -> Any:
            (project / "printed.txt").write_text("x\n", encoding="utf-8")
            yield {"type": "delta", "text": "hecho"}
            yield {"type": "done", "conversation_id": "", "response": "hecho"}

        async def main() -> list[dict[str, Any]]:
            return [e async for e in turn_changes.watched(connector(), data, project, also=["orquesta-1"])]

        with mock.patch("loro_api.turn_changes.LIVE_LOOK_SECONDS", 0):
            events = asyncio.run(main())
        self.assertEqual([e["type"] for e in events], ["delta", "status", "done"])
        files = turn_changes.review(data, "orquesta-1", project)["files"]
        self.assertEqual([f["display_path"] for f in files], ["printed.txt"])

    def test_a_turn_stopped_halfway_still_keeps_its_changes(self) -> None:
        project, data = self.project, self.cfg.data_dir

        async def stopped() -> Any:
            (project / "half.txt").write_text("x\n", encoding="utf-8")
            yield {"type": "delta", "text": "…"}

        async def main() -> None:
            async for _ in turn_changes.watched(stopped(), data, project, conversation_id=CID):
                pass

        asyncio.run(main())
        self.assertEqual([f["display_path"] for f in turn_changes.review(data, CID, project)["files"]], ["half.txt"])

    def test_approved_files_stay_approved_until_a_later_turn_changes_them(self) -> None:
        data, project = self.cfg.data_dir, self.project

        def turn(name: str, text: str) -> None:
            before = turn_changes.snapshot(project)
            (project / name).write_text(text, encoding="utf-8")
            after = turn_changes.snapshot(project)
            assert before is not None and after is not None
            turn_changes.save(data, CID, before[0], before[1], after[1])

        turn("a.txt", "one\n")
        turn("b.txt", "two\n")
        approved = set(turn_changes.approval_keys(data, CID, project, str(project / "a.txt")))
        review = turn_changes.review(data, CID, project, approved=approved)
        self.assertEqual({f["display_path"]: f["approved"] for f in review["files"]}, {"a.txt": True, "b.txt": False})
        self.assertNotIn("a.txt", review["diff"])
        last = turn_changes.review(data, CID, project, approved=approved, last_only=True)
        self.assertEqual([f["display_path"] for f in last["files"]], ["b.txt"])
        turn("a.txt", "one more\n")
        again = turn_changes.review(data, CID, project, approved=approved)
        self.assertFalse(next(f for f in again["files"] if f["display_path"] == "a.txt")["approved"])

    def test_the_turn_at_work_is_the_last_turn_and_counts_in_the_whole_conversation(self) -> None:
        data, project = self.cfg.data_dir, self.project
        before = turn_changes.snapshot(project)
        (project / "first.txt").write_text("earlier turn\n", encoding="utf-8")
        after = turn_changes.snapshot(project)
        assert before is not None and after is not None
        turn_changes.save(data, CID, before[0], before[1], after[1])
        seen: dict[str, Any] = {}

        async def working() -> Any:
            yield {"type": "status", "state": "thinking", "conversation_id": CID}
            seen["empty"] = turn_changes.review(data, CID, project, last_only=True)["files"]
            (project / "now.txt").write_text("this turn\n", encoding="utf-8")
            seen["running"] = turn_changes.is_running(CID)
            seen["last"] = [f["display_path"] for f in turn_changes.review(data, CID, project, last_only=True)["files"]]
            seen["all"] = sorted(f["display_path"] for f in turn_changes.review(data, CID, project)["files"])
            # Approved halfway: a later change to another file must not undo it.
            seen["keys"] = set(turn_changes.approval_keys(data, CID, project, str(project / "now.txt")))
            (project / "later.txt").write_text("still the same turn\n", encoding="utf-8")
            yield {"type": "done", "conversation_id": CID}

        async def main() -> None:
            async for _ in turn_changes.watched(working(), data, project, conversation_id=CID):
                pass

        asyncio.run(main())
        self.assertEqual(seen["empty"], [])
        self.assertTrue(seen["running"])
        self.assertEqual(seen["last"], ["now.txt"])
        self.assertEqual(seen["all"], ["first.txt", "now.txt"])
        self.assertFalse(turn_changes.is_running(CID))
        done = turn_changes.review(data, CID, project, approved=seen["keys"], last_only=True)
        self.assertEqual({f["display_path"]: f["approved"] for f in done["files"]}, {"later.txt": False, "now.txt": True})

    def test_diff_says_when_the_last_turn_is_the_one_at_work(self) -> None:
        project = self.project
        request(self.app, "POST", "/session", token=self.key, body={"workdir": str(project)})
        before = turn_changes.snapshot(project)
        assert before is not None
        query = f"/diff?workdir={project}&conversation_id={CID}&source=session&session_scope=last"
        with mock.patch.dict(turn_changes._RUNNING, {CID: before}):
            (project / "live.txt").write_text("being written\n", encoding="utf-8")
            status, body, _ = request(self.app, "GET", query, token=self.key)
            self.assertEqual(status, 200)
            self.assertTrue(body["turn_running"])
            self.assertEqual([f["display_path"] for f in body["files"]], ["live.txt"])
        _, body, _ = request(self.app, "GET", query, token=self.key)
        self.assertFalse(body["turn_running"])

    def test_the_real_index_is_left_alone_and_other_folders_see_nothing(self) -> None:
        before = turn_changes.snapshot(self.project)
        status = subprocess.run(["git", "-C", str(self.project), "status", "--porcelain"], capture_output=True, text=True)
        self.assertIn("?? mine.txt", status.stdout)
        assert before is not None
        (self.project / "mine.txt").write_text("edited\n", encoding="utf-8")
        after = turn_changes.snapshot(self.project)
        assert after is not None
        turn_changes.save(self.cfg.data_dir, CID, before[0], before[1], after[1])
        self.assertEqual(turn_changes.review(self.cfg.data_dir, CID, self.cfg.data_dir)["files"], [])
        self.assertEqual(turn_changes.review(self.cfg.data_dir, "../config", self.project)["files"], [])

    def test_checkpoints_list_turns_and_restore_goes_back_and_can_be_undone(self) -> None:
        project, data = self.project, self.cfg.data_dir
        zero = turn_changes.snapshot(project)
        assert zero is not None
        (project / "mine.txt").write_text("turn one\n", encoding="utf-8")
        (project / "new.txt").write_text("added by turn one\n", encoding="utf-8")
        one = turn_changes.snapshot(project)
        assert one is not None
        turn_changes.save(data, CID, zero[0], zero[1], one[1])
        (project / "mine.txt").write_text("turn two\n", encoding="utf-8")
        (project / "new.txt").unlink()
        two = turn_changes.snapshot(project)
        assert two is not None
        turn_changes.save(data, CID, zero[0], one[1], two[1])

        listed = turn_changes.checkpoints(data, CID, project)
        self.assertEqual([row["index"] for row in listed], [1, 0])  # newest first
        self.assertGreater(listed[0]["at"], 0)
        self.assertEqual(sorted(f["path"] for f in listed[1]["files"]), ["mine.txt", "new.txt"])

        # Back to before turn one: mine.txt as it was, new.txt gone.
        result = turn_changes.restore(data, CID, project, 0)
        self.assertEqual(result["restored"], 1)  # new.txt was already deleted by turn two; only mine.txt differed
        self.assertEqual((project / "mine.txt").read_text(encoding="utf-8"), "before the turn\n")
        self.assertFalse((project / "new.txt").exists())
        # The real index is untouched: mine.txt is still untracked, old.txt tracked.
        status = subprocess.run(["git", "-C", str(project), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertIn("?? mine.txt", status)
        # The restore is a turn of its own, and undoing it brings turn two back.
        undo = turn_changes.checkpoints(data, CID, project)[0]
        self.assertEqual(undo["index"], 2)
        turn_changes.restore(data, CID, project, undo["index"])
        self.assertEqual((project / "mine.txt").read_text(encoding="utf-8"), "turn two\n")

    def test_restore_refuses_while_a_turn_works_and_for_a_missing_checkpoint(self) -> None:
        before = turn_changes.snapshot(self.project)
        assert before is not None
        with mock.patch.dict(turn_changes._RUNNING, {CID: before}), self.assertRaises(ValueError):
            turn_changes.restore(self.cfg.data_dir, CID, self.project, 0)
        with self.assertRaises(ValueError):
            turn_changes.restore(self.cfg.data_dir, CID, self.project, 5)


if __name__ == "__main__":
    unittest.main()
