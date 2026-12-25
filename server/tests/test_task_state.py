"""The saved state of a long task (block 5): what the agent writes down, when it is given back and how it ends."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

from loro_api import i18n
from loro_api.config import ConfigManager
from loro_api.context_options import ContextOptions
from loro_api.engine_messages import strip_title_blocks
from loro_api.knowledge_context import CONTEXT_OPEN, extract_state, state_request, strip_context
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore
from loro_api.mcp_config import TOOL_TITLES, TOOL_TITLES_EN
from loro_api.mcp_grants import McpGrant
from loro_api.mcp_server import TOOLS, handle
from loro_api.mcp_tools import ToolError, run_tool
from loro_api.server import create_app
from loro_api.task_state import TaskStateError, TaskStateStore, render, valid_conversation_id
from loro_api.turn_knowledge import TurnKnowledge

# Built at run time, so the scan of interno/publicar.sh does not take it for a real key.
FAKE_API_KEY = "sk-" + "abcdefghijklmnopqrstuvwxyz123456"

SAMPLE: dict[str, Any] = {
    "goal": "Move the settings page to the new layout",
    "done_when": ["tests pass"],
    "done": ["header moved"],
    "failed": ["the grid broke on narrow screens"],
    "next": "fix the grid",
    "notes": "keep the old CSS until the end",
}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _grant(folder: Path, cid: str | None = "conv-1", model: str = "m1") -> McpGrant:
    return McpGrant(
        token="t", engine="claude", workdir=str(folder), turn_id="turn1", grant_path=folder / "g.json",
        claude_config_path=folder / "c.json", opencode_config_path=folder / "o.json", conversation_id=cid, model=model)


async def _no_messages(_engine: str, _cid: str) -> list[dict[str, Any]]:
    return []


class TaskStateBase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.clock = Clock()
        self.store = TaskStateStore(self.dir, clock=self.clock)


class SavingTests(TaskStateBase):
    def test_saves_reads_replaces_and_tells_what_it_trimmed(self) -> None:
        result = self.store.save("claude", "conv-1", SAMPLE, model="m1", commit="abc123")
        assert result is not None
        self.assertEqual(result.trimmed, [])
        state = self.store.load("claude", "conv-1")
        assert state is not None
        self.assertEqual((state["goal"], state["next"], state["version"], state["commit"]), (SAMPLE["goal"], "fix the grid", 1, "abc123"))
        path = self.store.path("claude", "conv-1")
        self.assertEqual(path.parent, self.dir / "task_state" / "claude")
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.clock.now += 40
        self.store.save("claude", "conv-1", {"goal": "Other goal", "next": "step"})
        again = self.store.load("claude", "conv-1")
        assert again is not None
        self.assertEqual((again["goal"], again["done"]), ("Other goal", []))  # replaced, not added to
        self.clock.now += 40
        big = {"goal": "g" * 400, "next": "n", "done": [f"item {i}" for i in range(12)], "notes": "x" * 900}
        trimmed = self.store.save("claude", "conv-1", big)
        assert trimmed is not None
        self.assertEqual(sorted(trimmed.trimmed), ["done", "goal", "notes"])
        self.assertEqual((len(trimmed.state["goal"]), len(trimmed.state["done"]), len(trimmed.state["notes"])), (300, 8, 600))

    def test_goal_and_next_are_required_and_lists_must_be_lists(self) -> None:
        for bad in ({}, {"goal": "x"}, {"next": "x"}, {"goal": " ", "next": "x"}, {"goal": 3, "next": "x"},
                    {"goal": "x", "next": "y", "done": "not a list"}):
            with self.subTest(bad=bad), self.assertRaises(TaskStateError):
                self.store.save("claude", "conv-1", bad)
        self.assertIsNone(self.store.load("claude", "conv-1"))

    def test_a_second_save_within_thirty_seconds_is_not_repeated(self) -> None:
        self.assertIsNotNone(self.store.save("claude", "conv-1", SAMPLE))
        self.clock.now += 10
        self.assertIsNone(self.store.save("claude", "conv-1", {**SAMPLE, "goal": "changed"}))
        loaded = self.store.load("claude", "conv-1")
        assert loaded is not None
        self.assertEqual(loaded["goal"], SAMPLE["goal"])
        self.assertIsNotNone(self.store.save("claude", "conv-2", SAMPLE))  # another conversation has its own clock
        self.clock.now += 25
        self.assertIsNotNone(self.store.save("claude", "conv-1", {**SAMPLE, "goal": "changed"}))

    def test_secrets_are_hidden_before_anything_is_written(self) -> None:
        notes = "use token " + FAKE_API_KEY + " and the key hunter2-project-key"
        self.store.save("claude", "conv-1", {**SAMPLE, "notes": notes, "next": "call hunter2-project-key"},
                        known_secrets=("hunter2-project-key",))
        text = self.store.path("claude", "conv-1").read_text(encoding="utf-8")
        self.assertNotIn(FAKE_API_KEY, text)
        self.assertNotIn("hunter2-project-key", text)
        self.assertIn("[SECRETO OCULTO]", text)


class PathTests(TaskStateBase):
    def test_an_id_that_is_not_an_id_never_makes_a_path(self) -> None:
        for bad in ("../x", "a/b", "a\\b", "..", ".", "", "a" * 129, "x\x00y", "/etc/passwd", "a..b"):
            with self.subTest(bad=bad):
                self.assertFalse(valid_conversation_id(bad))
                with self.assertRaises(TaskStateError):
                    self.store.save("claude", bad, SAMPLE)
                self.assertIsNone(self.store.load("claude", bad))
        with self.assertRaises(TaskStateError):
            self.store.path("../claude", "conv-1")
        self.assertFalse((self.dir / "x").exists() or (self.dir.parent / "x.json").exists())
        self.assertFalse((self.dir / "task_state").exists())  # nothing was created at all

    def test_the_routes_refuse_a_bad_id_with_400(self) -> None:
        manager = ConfigManager(self.dir / "cfg")
        app = create_app(cfg_mgr=manager)
        read = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/conversations/{conversation_id}/task-state" and "GET" in r.methods)
        forget = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/conversations/{conversation_id}/task-state" and "DELETE" in r.methods)

        async def scenario() -> None:
            for call in (read, forget):
                for bad in ("../x", "a/b", ".."):
                    with self.assertRaises(HTTPException) as caught:
                        await call(bad, "claude")
                    self.assertEqual(caught.exception.status_code, 400)
                with self.assertRaises(HTTPException) as caught:
                    await call("conv-1", "../claude")
                self.assertEqual(caught.exception.status_code, 400)
                with self.assertRaises(HTTPException) as missing:
                    await call("conv-1", "claude")
                self.assertEqual(missing.exception.status_code, 404)
            app.state  # noqa: B018 - the app exists for the whole scenario
        asyncio.run(scenario())

    def test_the_routes_read_and_forget_a_saved_state(self) -> None:
        manager = ConfigManager(self.dir / "cfg")
        app = create_app(cfg_mgr=manager)
        read = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/conversations/{conversation_id}/task-state" and "GET" in r.methods)
        forget = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/conversations/{conversation_id}/task-state" and "DELETE" in r.methods)
        store = TaskStateStore(manager.data_dir)
        store.save("claude", "conv-1", SAMPLE, workdir="/some/private/project")

        async def scenario() -> None:
            shown = await read("conv-1", "claude")
            self.assertEqual(shown["next"], "fix the grid")
            self.assertNotIn("workdir", shown)  # the project's folder does not travel to the clients
            self.assertEqual(await forget("conv-1", "claude"), {"ok": True})
            with self.assertRaises(HTTPException):
                await read("conv-1", "claude")
        asyncio.run(scenario())


class ToolTests(TaskStateBase):
    def run_save(self, grant: McpGrant, args: dict[str, Any], store: TaskStateStore | None = None) -> str:
        ks = KnowledgeService(KnowledgeStore(self.dir / "k.sqlite3"), self.dir)
        return asyncio.run(run_tool(grant, "loro_save_state", args, ks, _no_messages, (), task_state=store or self.store))

    def test_the_tool_saves_under_the_conversation_of_whoever_calls(self) -> None:
        text = self.run_save(_grant(self.dir, "executor-7", "m9"), SAMPLE)
        self.assertEqual(text, i18n.t("Saved."))
        state = self.store.load("claude", "executor-7")
        assert state is not None
        self.assertEqual(state["model"], "m9")
        self.assertIsNone(self.store.load("claude", "conv-1"))
        self.assertEqual(self.run_save(_grant(self.dir, "executor-7"), SAMPLE), i18n.t("Saved a moment ago; not repeated"))  # not an error
        with self.assertRaises(ToolError):
            self.run_save(_grant(self.dir, None), SAMPLE)  # a conversation the engine has not named yet
        with self.assertRaises(ToolError):
            self.run_save(_grant(self.dir, "conv-3"), {"goal": "only a goal"})

    def test_with_the_switch_off_the_tool_says_so_and_touches_nothing(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE)
        before = self.store.path("claude", "conv-1").read_text(encoding="utf-8")
        self.store.enabled = lambda: False
        self.clock.now += 100
        self.assertEqual(self.run_save(_grant(self.dir), {"goal": "new", "next": "x"}), i18n.t("Turned off in Settings"))
        self.assertEqual(self.store.path("claude", "conv-1").read_text(encoding="utf-8"), before)

    def test_the_tool_is_in_the_three_places_and_can_be_turned_off(self) -> None:
        self.assertIn("loro_save_state", [tool["name"] for tool in TOOLS])
        self.assertIn("loro_save_state", TOOL_TITLES)
        self.assertIn("loro_save_state", TOOL_TITLES_EN)
        listed = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"disabled": []})
        assert listed is not None
        self.assertIn("loro_save_state", [t["name"] for t in listed["result"]["tools"]])
        hidden = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"disabled": ["loro_save_state"]})
        assert hidden is not None
        self.assertNotIn("loro_save_state", [t["name"] for t in hidden["result"]["tools"]])


class DeliveryTests(TaskStateBase):
    """When the saved state goes back to the agent: only after a cut, a change of model or a compaction."""

    def knowledge(self, last: str | None, *, enabled: bool = True) -> TurnKnowledge:
        knowledge = MagicMock()
        knowledge.context_for_turn.return_value = ("", "key")
        cfg = MagicMock()
        cfg.config.mcp_disabled_tools = []
        cfg.config.engine.return_value.knowledge_mcp = False  # no MCP here: the text block
        copies = MagicMock()
        copies.project_of.return_value = None
        turn = TurnKnowledge(cfg, MagicMock(), knowledge, MagicMock(), copies, None)
        turn.mcp_grants.open.return_value = None
        turn.task_state = self.store
        turn.run_journal = MagicMock()
        turn.run_journal.last_state.return_value = last
        self.store.enabled = lambda: enabled
        return turn

    def prepare(self, turn: TurnKnowledge, *, model: str = "m1", cid: str | None = "conv-1", query: str = "hi",
                workdir: str | None = None) -> MagicMock:
        ctx = MagicMock(system_wrapper="", runtime={}, extra={})
        options = ContextOptions(title=False, progress=False)
        with patch.object(TurnKnowledge, "turn_context", AsyncMock(return_value=options)):
            asyncio.run(turn.prepare(ctx, "claude", cid, workdir or str(self.dir), query, "turn1", model=model))
        return ctx

    def test_after_a_quota_error_an_interruption_or_a_stop_yes_after_a_normal_end_no(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE, model="m1")
        for last in ("failed", "interrupted", "cancelled"):
            ctx = self.prepare(self.knowledge(last))
            self.assertIn("fix the grid", ctx.system_wrapper, last)
            self.assertIn(i18n.t("Check it against the code before trusting it: it may have changed since then."), ctx.system_wrapper)
            self.assertTrue(ctx.extra["task_state_resumed"]["next"] == "fix the grid")
            self.assertTrue(ctx.runtime["task_state_resumed"])
            self.assertEqual(strip_context(ctx.system_wrapper + "hi"), "hi")  # history shows no trace of it
        for last in ("finished", None):
            ctx = self.prepare(self.knowledge(last))
            self.assertNotIn("fix the grid", ctx.system_wrapper)
            self.assertNotIn("task_state_resumed", ctx.extra)

    def test_a_change_of_model_and_a_compaction_deliver_it(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE, model="m1")
        self.assertIn("fix the grid", self.prepare(self.knowledge("finished"), model="m2").system_wrapper)
        self.assertNotIn("fix the grid", self.prepare(self.knowledge("finished"), model="m1").system_wrapper)
        self.assertNotIn("fix the grid", self.prepare(self.knowledge("finished"), model="").system_wrapper)  # unknown: no change
        turn = self.knowledge("finished")
        self.prepare(turn, query="/compact")
        self.assertIn(("claude", "conv-1"), turn.compacted)
        self.assertIn("fix the grid", self.prepare(turn).system_wrapper)
        self.assertNotIn("fix the grid", self.prepare(turn).system_wrapper)  # once

    def test_with_the_switch_off_nothing_is_ever_delivered_or_asked_and_the_file_stays(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE, model="m1")
        before = self.store.path("claude", "conv-1").read_bytes()
        ctx = self.prepare(self.knowledge("failed", enabled=False), model="m2")
        self.assertEqual(ctx.system_wrapper, "")
        self.assertEqual(self.store.path("claude", "conv-1").read_bytes(), before)

    def test_the_invitation_is_short_and_only_with_the_switch_on(self) -> None:
        on = self.prepare(self.knowledge("finished"), cid="conv-9")
        self.assertIn(CONTEXT_OPEN, on.system_wrapper)
        self.assertIn("[[LORO:state turn=turn1]]", on.system_wrapper)  # no MCP in this test: the text block
        self.assertIn("loro_save_state", state_request("t", mcp=True))
        self.assertLess(len(state_request("t", mcp=True)), 200)
        off = self.prepare(self.knowledge("finished", enabled=False), cid="conv-9")
        self.assertNotIn("LORO:state", off.system_wrapper)

    def test_a_finished_task_is_not_given_back(self) -> None:
        self.store.save("claude", "conv-1", {"goal": "g", "next": "", "done_when": ["a"], "done": ["a"]})
        loaded = self.store.load("claude", "conv-1")
        assert loaded is not None
        self.assertTrue(loaded["finished"])
        self.assertNotIn("Goal", self.prepare(self.knowledge("failed")).system_wrapper)

    def test_the_block_never_passes_1500_characters(self) -> None:
        full = {"goal": "g" * 300, "done": ["d" * 200] * 8, "failed": ["f" * 200] * 8, "next": "n" * 300, "notes": "x" * 600}
        self.store.save("claude", "conv-1", full)
        loaded = self.store.load("claude", "conv-1")
        assert loaded is not None
        self.assertLessEqual(len(render(loaded, changed_files=12)), 1500)


class CommitTests(DeliveryTests):
    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True,
                              env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                                   "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()

    def test_another_commit_says_how_many_files_changed_and_no_git_says_nothing(self) -> None:
        self.repo = self.dir / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "a.txt").write_text("a", encoding="utf-8")
        (self.repo / "b.txt").write_text("b", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "first")
        first = self.git("rev-parse", "HEAD")
        self.store.save("claude", "conv-1", SAMPLE, model="m1", commit=first[:12])
        same = self.prepare(self.knowledge("failed"), workdir=str(self.repo)).system_wrapper
        self.assertNotIn(i18n.t("{} files changed since that commit.", 1), same)
        (self.repo / "a.txt").write_text("changed", encoding="utf-8")
        (self.repo / "b.txt").write_text("changed", encoding="utf-8")
        self.git("commit", "-q", "-a", "-m", "second")
        text = self.prepare(self.knowledge("failed"), workdir=str(self.repo)).system_wrapper
        self.assertIn(i18n.t("{} files changed since that commit.", 2), text)
        plain = self.dir / "no-git"
        plain.mkdir()
        self.store.save("claude", "conv-2", SAMPLE, model="m1", commit="abc123456789")
        without = self.prepare(self.knowledge("failed"), cid="conv-2", workdir=str(plain)).system_wrapper
        self.assertIn("fix the grid", without)
        self.assertNotIn("files changed since", without)

    def test_the_slow_git_never_holds_the_turn(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE, model="m1", commit="abc123456789")
        started = time.monotonic()
        with patch("loro_api.turn_knowledge.head_commit", return_value="ffffffffffff"), \
                patch("loro_api.turn_knowledge.files_changed_since", return_value=None):
            text = self.prepare(self.knowledge("failed")).system_wrapper
        self.assertIn("fix the grid", text)
        self.assertLess(time.monotonic() - started, 2.0)


class TextBlockTests(TaskStateBase):
    ANSWER = "Done with this part.\n[[LORO:state turn=abc12345]]\n" + json.dumps(SAMPLE) + "\n[[/LORO]]"

    def test_the_block_is_taken_out_of_the_answer_and_saved(self) -> None:
        clean, payload = extract_state(self.ANSWER, "abc12345")
        self.assertEqual(clean, "Done with this part.")
        self.assertEqual((payload or {}).get("next"), "fix the grid")
        turn = TurnKnowledge(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), None)
        turn.task_state = self.store
        ev, raw = asyncio.run(turn.take_state({"type": "done", "response": self.ANSWER}, self.ANSWER, "agy", "conv-1",
                                              str(self.dir), "m1", "abc12345"))
        self.assertEqual((ev["response"], raw), ("Done with this part.", "Done with this part."))
        saved = self.store.load("agy", "conv-1")
        assert saved is not None
        self.assertEqual(saved["goal"], SAMPLE["goal"])

    def test_a_block_of_another_turn_is_ignored_and_stays_where_it_was(self) -> None:
        clean, payload = extract_state(self.ANSWER, "other-turn-9")
        self.assertEqual((clean, payload), (self.ANSWER, None))
        turn = TurnKnowledge(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), None)
        turn.task_state = self.store
        ev, _ = asyncio.run(turn.take_state({"type": "done", "response": self.ANSWER}, self.ANSWER, "agy", "conv-1",
                                            str(self.dir), "m1", "other-turn-9"))
        self.assertEqual(ev["response"], self.ANSWER)
        self.assertIsNone(self.store.load("agy", "conv-1"))

    def test_a_broken_block_saves_nothing_and_the_switch_off_saves_nothing(self) -> None:
        broken = "ok\n[[LORO:state turn=abc12345]]\n{not json\n[[/LORO]]"
        self.assertEqual(extract_state(broken, "abc12345"), ("ok", None))
        self.store.enabled = lambda: False
        turn = TurnKnowledge(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), None)
        turn.task_state = self.store
        asyncio.run(turn.take_state({"type": "done"}, self.ANSWER, "agy", "conv-1", str(self.dir), "m1", "abc12345"))
        self.assertIsNone(self.store.load("agy", "conv-1"))

    def test_history_read_again_does_not_show_the_block(self) -> None:
        self.assertEqual(strip_title_blocks(self.ANSWER), "Done with this part.")


class LifeTests(TaskStateBase):
    def test_deleting_a_conversation_deletes_its_state_in_every_engine(self) -> None:
        for engine in ("claude", "codex"):
            self.store.save(engine, "conv-1", SAMPLE)
        self.store.save("claude", "conv-2", SAMPLE)
        self.assertEqual(self.store.delete_conversation("conv-1"), 2)
        self.assertIsNone(self.store.load("codex", "conv-1"))
        self.assertIsNotNone(self.store.load("claude", "conv-2"))
        self.assertEqual(self.store.delete_conversation("../conv-2"), 0)

    def test_the_conversation_route_removes_the_state(self) -> None:
        source = (Path(__file__).parent.parent / "loro_api" / "routes" / "conversations.py").read_text(encoding="utf-8")
        self.assertIn("ctx.task_state.delete_conversation, safe_id", source)

    def test_thirty_days_and_a_finished_task_after_a_day(self) -> None:
        self.store.save("claude", "old", SAMPLE)
        self.store.save("claude", "recent", SAMPLE)
        self.store.save("claude", "done-long-ago", {"goal": "g", "next": ""})
        self.store.save("claude", "done-now", {"goal": "g", "next": ""})
        now = time.time()

        def age(name: str, days: float) -> None:
            path = self.store.path("claude", name)
            os.utime(path, (now - days * 86400, now - days * 86400))

        age("old", 31)
        age("recent", 29)
        age("done-long-ago", 2)
        age("done-now", 0.2)
        self.assertEqual(self.store.prune(datetime.now(UTC)), 2)
        self.assertIsNone(self.store.load("claude", "old"))
        self.assertIsNone(self.store.load("claude", "done-long-ago"))
        self.assertIsNotNone(self.store.load("claude", "recent"))
        self.assertIsNotNone(self.store.load("claude", "done-now"))


class HandoffTests(TaskStateBase):
    def test_the_handover_package_carries_the_state_in_its_own_section(self) -> None:
        from loro_api.handoff import build_handoff_package

        self.store.save("claude", "conv-1", SAMPLE, model="m1")
        saved = self.store.load("claude", "conv-1")
        assert saved is not None
        packet = build_handoff_package(goal="g", source_engine="claude", source_conversation_id="conv-1",
                                       user_messages=[], assistant_messages=["hi"], task_state=render(saved))
        self.assertIn("fix the grid", packet.text)
        self.assertIn(i18n.t("Saved state of the task, written by the previous agent (check it against the code)"), packet.text)
        plain = build_handoff_package(goal="g", source_engine="claude", source_conversation_id="conv-1",
                                      user_messages=[], assistant_messages=["hi"])
        self.assertNotIn("fix the grid", plain.text)


class CorruptTests(TaskStateBase):
    def test_a_half_written_file_is_no_state_and_is_set_aside(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE)
        path = self.store.path("claude", "conv-1")
        path.write_text('{"version": 1, "goal": "cut in the mid', encoding="utf-8")
        self.assertIsNone(self.store.load("claude", "conv-1"))
        self.assertFalse(path.exists())
        self.assertTrue(path.with_name(path.name + ".unreadable").exists())
        self.assertIsNone(self.store.load("claude", "conv-1"))  # and it keeps working
        self.clock.now += 40
        self.assertIsNotNone(self.store.save("claude", "conv-1", SAMPLE))

    def test_a_turn_with_a_corrupt_state_goes_on_without_it(self) -> None:
        self.store.save("claude", "conv-1", SAMPLE)
        self.store.path("claude", "conv-1").write_text("[1, 2", encoding="utf-8")
        delivery = DeliveryTests()
        delivery.store = self.store
        delivery.dir = self.dir
        ctx = delivery.prepare(delivery.knowledge("failed"))
        self.assertNotIn("Goal", ctx.system_wrapper)


class SwitchTests(unittest.TestCase):
    def test_it_is_on_by_default_and_a_patch_can_turn_it_off(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            manager = ConfigManager(Path(tmp))
            self.assertTrue(manager.config.automation.task_state)
            manager.update({"automation": {"task_state": False}})
            self.assertFalse(ConfigManager(Path(tmp)).config.automation.task_state)
            manager.update({"automation": {"task_state": "no"}})  # not a boolean: it stays
            self.assertFalse(manager.config.automation.task_state)


if __name__ == "__main__":
    unittest.main()
