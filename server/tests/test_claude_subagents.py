"""SUB-1: what the subagents of a Claude turn do is shown live (attributed by parent_tool_use_id) and rebuilt from the
transcript when the conversation is reopened."""

import asyncio
import json
import os
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api import subagents
from loro_api.adapters import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter, _read_transcript
from loro_api.config import ConfigManager

SESSION = "01234567-89ab-cdef-0123-456789abcdef"

FAKE_CLAUDE = textwrap.dedent('''
    import json, sys, time
    def send(m): print(json.dumps(m), flush=True)
    def tool(id, name, **args): return {"type": "tool_use", "id": id, "name": name, "input": args}
    def msg(id, parts, usage=None, parent=None):
        return {"type": "assistant", "parent_tool_use_id": parent,
                "message": {"id": id, "content": parts, "usage": usage or {}}}
    send({"type": "system", "subtype": "init", "session_id": "SESSION_ID", "model": "claude-test"})
    send({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}})
    send({"type": "stream_event", "event": {"type": "content_block_delta",
          "delta": {"type": "text_delta", "text": "Lanzo dos."}}})
    send(msg("m1", [tool("T1", "Task", description="Revisar la web", subagent_type="Explore", prompt="p"),
                    tool("T2", "Agent", description="Revisar Android", subagent_type="general-purpose", prompt="p")]))
    # two subagents work at once; their partial text must not reach the answer
    send({"type": "stream_event", "parent_tool_use_id": "T1", "event": {"type": "content_block_delta",
          "delta": {"type": "text_delta", "text": "NO-DEBE-SALIR"}}})
    send(msg("s1", [tool("a1", "Grep", pattern="subagent")], {"input_tokens": 10, "output_tokens": 5}, "T1"))
    send(msg("s2", [tool("b1", "Bash", command="ls -la")], {"input_tokens": 7, "cache_creation_input_tokens": 3}, "T2"))
    send({"type": "user", "parent_tool_use_id": "T1",
          "message": {"content": [{"type": "tool_result", "tool_use_id": "a1", "content": "ok"}]}})
    send(msg("s1", [{"type": "text", "text": "Informe de la web"}], {"input_tokens": 10, "output_tokens": 25}, "T1"))
    send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "completed",
          "handbackReport": {"text": "Informe limpio de la web"}},
          "message": {"content": [{"type": "tool_result", "tool_use_id": "T1", "content": "resumen"}]}})
    time.sleep(0.1)
    send({"type": "user", "parent_tool_use_id": None,
          "message": {"content": [{"type": "tool_result", "tool_use_id": "T2", "is_error": True, "content": "boom"}]}})
    send({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m2"}}})
    send({"type": "stream_event", "event": {"type": "content_block_delta",
          "delta": {"type": "text_delta", "text": "Listo."}}})
    send({"type": "result", "subtype": "success", "is_error": False, "result": "Lanzo dos.Listo.", "usage": {}})
''').replace("SESSION_ID", SESSION)


class TrackerTests(unittest.TestCase):
    def tracker(self, interval: float = 0.5) -> tuple[subagents.SubagentTracker, list[float], dict[str, Any]]:
        clock = [100.0]
        runtime: dict[str, Any] = {"subagents": []}
        return subagents.SubagentTracker(runtime, interval=interval, clock=lambda: clock[0]), clock, runtime

    def test_start_and_end_always_go_out_but_changes_wait_for_the_interval(self) -> None:
        tracker, clock, runtime = self.tracker()
        self.assertEqual([e["state"] for e in tracker.start("T1", "Revisar", "Explore")], ["running"])
        self.assertEqual(tracker.action("T1", "grep_search", "a"), [])  # 0 s after the start: held back
        self.assertEqual(tracker.action("T1", "grep_search", "b"), [])
        self.assertEqual(tracker.due(), [])
        clock[0] += 0.6
        held = tracker.due()
        self.assertEqual(len(held), 1)  # one event with the newest state, not one per action
        self.assertEqual((held[0]["tool_count"], held[0]["last_action"]["detail"]), (2, "b"))
        self.assertEqual(tracker.due(), [])
        tracker.action("T1", "grep_search", "c")
        ended = tracker.finish("T1", False, "informe")
        self.assertEqual((ended[0]["state"], ended[0]["done"], ended[0]["report"]), ("done", True, "informe"))
        self.assertEqual(tracker.due(), [])  # the end already carried the held-back change
        self.assertEqual(runtime["subagents"][0]["tool_count"], 3)

    def test_the_report_is_clipped_and_falls_back_to_the_last_words(self) -> None:
        tracker, _, _ = self.tracker()
        tracker.start("T1", "x")
        tracker.said("T1", "mis últimas palabras")
        self.assertEqual(tracker.finish("T1", False)[0]["report"], "mis últimas palabras")
        tracker.start("T2", "y")
        long = tracker.finish("T2", True, "z" * 5000)[0]
        self.assertEqual((len(long["report"]), long["report_truncated"], long["state"]), (subagents.REPORT_LIMIT, True, "failed"))

    def test_tokens_count_each_response_once(self) -> None:
        tracker, clock, _ = self.tracker()
        tracker.start("T1", "x")
        clock[0] += 1
        tracker.usage("T1", "m1", 10)
        tracker.usage("T1", "m1", 30)  # the same response again, now complete
        tracker.usage("T1", "m2", 5)
        clock[0] += 1
        self.assertEqual(tracker.due()[0]["tokens"], 35)
        self.assertEqual(tracker.finish("T1", False)[0]["tokens"], 35)

    def test_close_fails_what_was_cut_and_flushes_what_waited(self) -> None:
        tracker, _, _ = self.tracker()
        tracker.start("T1", "x")
        tracker.start("T2", "y")
        tracker.finish("T2", False)
        tracker.action("T1", "view_file", "a.py")
        events = tracker.close(True)
        self.assertEqual([(e["id"], e["state"]) for e in events], [("T1", "failed")])
        self.assertEqual(tracker.close(True), [])

    def test_actions_of_unknown_or_finished_subagents_are_ignored(self) -> None:
        tracker, _, _ = self.tracker()
        self.assertEqual(tracker.action("nope", "x", "y"), [])
        tracker.start("T1", "x")
        tracker.finish("T1", False)
        self.assertEqual(tracker.action("T1", "x", "y"), [])
        self.assertEqual(tracker.finish("T1", True), [])

    def test_activity_keeps_the_last_sixty_with_their_ending(self) -> None:
        tracker, _, runtime = self.tracker(interval=0)
        tracker.start("T1", "x")
        for n in range(70):
            tracker.action("T1", "run_command", f"cmd {n}", f"id{n}")
        tracker.action_done("T1", "id69", True)
        log = runtime["subagent_activity"]["T1"]
        self.assertEqual((len(log), log[0]["detail"], log[-1]["state"]), (subagents.ACTIVITY_LIMIT, "cmd 10", "failed"))

    def test_old_engines_are_brought_to_the_contract(self) -> None:
        running = subagents.normalise_legacy({"id": "c1", "role": "r", "type_name": "", "done": False,
                                              "detail": "Leyendo", "step_count": 3})
        self.assertEqual((running["state"], running["tool_count"], running["last_action"]["label"], running["ended_at"]),
                         ("running", 3, "Leyendo", None))
        done = subagents.normalise_legacy({"id": "c1", "role": "r", "type_name": "", "done": True, "detail": "x"})
        self.assertEqual((done["state"], bool(done["ended_at"]), done["last_action"]), ("done", True, None))
        self.assertEqual(subagents.normalise_legacy({"id": "c", "role": "r", "done": True}, failed=True)["state"], "failed")


class ClaudeLiveTests(unittest.IsolatedAsyncioTestCase):
    async def run_turn(self, script: str = FAKE_CLAUDE) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            binary = root / "claude"
            binary.write_text(f"#!{sys.executable}\n{script}", encoding="utf-8")
            binary.chmod(0o755)
            cfg = ConfigManager(root / "data")
            state: dict[str, Any] = {"engine": "claude", "workdir": str(root)}
            runtime: dict[str, Any] = {"unread_cids": set()}
            ctx = AgentRunContext(
                cfg=cfg.config, runtime=runtime, download_registry={},
                load_state=lambda: dict(state), save_state=state.update, add_recent_workdir=lambda *_: None,
                exec_lock=asyncio.Lock(), state_lock=asyncio.Lock())
            with mock.patch("loro_api.adapters.claude.resolve_claude_bin", return_value=str(binary)):
                events = [e async for e in ClaudeAdapter(root / "data").stream_prompt(ctx=ctx, prompt="hola")]
        return events, runtime

    async def test_two_subagents_at_once_are_told_apart_and_the_answer_stays_intact(self) -> None:
        events, runtime = await self.run_turn()
        self.assertEqual("".join(e["text"] for e in events if e["type"] == "delta"), "Lanzo dos.\n\nListo.")
        self.assertNotIn("NO-DEBE-SALIR", json.dumps(events))
        self.assertEqual(events[-1]["response"], "Lanzo dos.\n\nListo.")
        sub_events = [e for e in events if e["type"] == "subagent"]
        last = {}
        for e in sub_events:
            last[e["id"]] = e
        self.assertEqual(set(last), {"T1", "T2"})
        web, android = last["T1"], last["T2"]
        # compatible fields stay
        self.assertEqual((web["role"], web["type_name"], web["done"]), ("Revisar la web", "Explore", True))
        self.assertEqual((android["role"], android["type_name"], android["done"]),
                         ("Revisar Android", "general-purpose", True))
        # the new ones, attributed by parent_tool_use_id
        self.assertEqual((web["state"], android["state"]), ("done", "failed"))
        self.assertEqual((web["tool_count"], android["tool_count"]), (1, 1))
        self.assertEqual((web["tokens"], android["tokens"]), (35, 10))
        self.assertEqual(web["last_action"]["tool_name"], "grep_search")
        self.assertEqual(web["last_action"]["detail"], "subagent")
        self.assertEqual(android["last_action"], {"label": mock.ANY, "detail": "ls -la", "tool_name": "run_command"})
        self.assertEqual(web["report"], "Informe limpio de la web")  # the clean report of the harness
        self.assertEqual(android["report"], "boom")  # nothing else: the tool_result
        self.assertTrue(web["started_at"] and web["ended_at"] and web["ended_at"] >= web["started_at"])
        # /status keeps the same list and the activity log
        self.assertEqual([s["id"] for s in runtime["subagents"]], ["T1", "T2"])
        self.assertEqual(runtime["subagent_activity"]["T1"][0]["state"], "done")

    async def test_a_subagent_launched_in_the_background_keeps_running_until_the_turn_ends(self) -> None:
        script = FAKE_CLAUDE.split("# two subagents")[0] + textwrap.dedent('''
            send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "T1", "content": "launched"}]}})
            time.sleep(0.1)
            send(msg("s1", [tool("a1", "Grep", pattern="x")], {"output_tokens": 5}, "T1"))
            send({"type": "result", "subtype": "success", "is_error": False, "result": "ok", "usage": {}})
        ''')
        events, _ = await self.run_turn(script)
        mine = [e for e in events if e["type"] == "subagent" and e["id"] == "T1"]
        # the «launched» answer did not end it: it ended only with the turn, after its own tool was counted
        first_end = next(e for e in mine if e["state"] != "running")
        self.assertEqual((first_end["state"], first_end["tool_count"]), ("done", 1))
        self.assertEqual(mine[-1]["state"], "done")

    async def test_a_cut_turn_leaves_its_subagents_failed(self) -> None:
        script = FAKE_CLAUDE.split("# two subagents")[0] + textwrap.dedent('''
            send({"type": "result", "subtype": "error", "is_error": True, "result": "cortado"})
        ''')
        events, _ = await self.run_turn(script)
        ended = {e["id"]: e for e in events if e["type"] == "subagent"}
        self.assertEqual({e["state"] for e in ended.values()}, {"failed"})
        self.assertEqual(events[-1]["type"], "error")

    async def test_events_are_rate_limited_per_subagent(self) -> None:
        many = "\n".join(f'send(msg("x{n}", [tool("t{n}", "Bash", command="c{n}")], parent="T1"))' for n in range(40))
        script = FAKE_CLAUDE.split("# two subagents")[0] + many + textwrap.dedent('''
            send({"type": "result", "subtype": "success", "is_error": False, "result": "ok", "usage": {}})
        ''')
        events, runtime = await self.run_turn(script)
        mine = [e for e in events if e["type"] == "subagent" and e["id"] == "T1"]
        self.assertLess(len(mine), 10)  # 40 actions in a few milliseconds: start, a few updates and the end
        self.assertEqual((mine[-1]["state"], mine[-1]["tool_count"]), ("done", 40))
        self.assertEqual(len(runtime["subagent_activity"]["T1"]), 40)

    async def test_tools_in_parallel_carry_start_and_end_times(self) -> None:
        script = textwrap.dedent('''
            import json
            def send(m): print(json.dumps(m), flush=True)
            send({"type": "system", "subtype": "init", "session_id": "SESSION_ID", "model": "m"})
            send({"type": "assistant", "message": {"id": "m1", "content": [
                {"type": "tool_use", "id": "p1", "name": "Bash", "input": {"command": "a"}},
                {"type": "tool_use", "id": "p2", "name": "Bash", "input": {"command": "b"}}]}})
            send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "p2", "content": "x"}]}})
            send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "p1", "content": "y"}]}})
            send({"type": "result", "subtype": "success", "is_error": False, "result": "ok", "usage": {}})
        ''').replace("SESSION_ID", SESSION)
        events, runtime = await self.run_turn(script)
        statuses = [e for e in events if e["type"] == "status"]
        started = [e for e in statuses if e["step_state"] == "RUNNING"]
        ended = [e for e in statuses if e["step_state"] == "DONE"]
        self.assertEqual(len(started), 2)
        self.assertTrue(all(e["started_at"] for e in started) and all(e["ended_at"] for e in ended))
        first, second = runtime["steps"]
        self.assertLess(second["started_at"], first["ended_at"])  # they overlapped


def write_session(root: Path, entries: list[dict[str, Any]]) -> Path:
    path = root / f"{SESSION}.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    return path


def at(minute: int, second: int = 0) -> str:
    return f"2026-12-12T10:{minute:02d}:{second:02d}.000Z"


def write_subagent(root: Path, agent_id: str, tool_use_id: str, entries: list[dict[str, Any]], finished: bool = True) -> None:
    folder = root / SESSION / "subagents"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"agent-{agent_id}.meta.json").write_text(json.dumps(
        {"agentType": "Explore", "description": "x", "toolUseId": tool_use_id, "finished": finished}), encoding="utf-8")
    (folder / f"agent-{agent_id}.jsonl").write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")


def side(kind: str, parts: list[dict[str, Any]], stamp: str, msg_id: str = "", usage: dict | None = None) -> dict:
    return {"type": kind, "isSidechain": True, "agentId": "a1", "timestamp": stamp,
            "message": {"id": msg_id, "role": kind, "content": parts, "usage": usage or {}}}


class TranscriptTests(unittest.TestCase):
    def main_entries(self, result_extra: dict[str, Any] | None = None, is_error: bool = False) -> list[dict[str, Any]]:
        launch = {"type": "assistant", "timestamp": at(1), "message": {"id": "r1", "usage": {}, "content": [
            {"type": "text", "text": "Voy con dos."},
            {"type": "tool_use", "id": "T1", "name": "Task",
             "input": {"description": "Revisar la web", "subagent_type": "Explore", "prompt": "p"}},
            {"type": "tool_use", "id": "T2", "name": "Agent",
             "input": {"description": "Revisar Android", "subagent_type": "general-purpose", "prompt": "p"}}]}}
        result = {"type": "user", "timestamp": at(3), "toolUseResult": {"status": "completed", "agentId": "a1",
                  "handbackReport": {"text": "Informe de la web"}, **(result_extra or {})},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "T1", "content": "stub"}]}}
        failed = {"type": "user", "timestamp": at(4), "toolUseResult": "Error: boom",
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "T2", "is_error": True,
                                           "content": "boom"}]}}
        return [{"type": "user", "timestamp": at(0), "cwd": "/p", "message": {"content": "haz esto"}}, launch, result,
                *([failed] if is_error else []),
                {"type": "assistant", "timestamp": at(5), "message": {"id": "r2", "content": [
                    {"type": "text", "text": "Hecho."}], "usage": {}}}]

    def read(self, entries: list[dict[str, Any]], files: bool = True) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = write_session(root, entries)
            if files:
                write_subagent(root, "a1", "T1", [
                    side("user", [{"type": "text", "text": "p"}], at(1, 1)),
                    side("assistant", [{"type": "tool_use", "id": "x1", "name": "Grep", "input": {"pattern": "foo"}}],
                         at(1, 5), "s1", {"input_tokens": 4, "output_tokens": 6}),
                    side("user", [{"type": "tool_result", "tool_use_id": "x1", "content": "ok"}], at(1, 6)),
                    side("assistant", [{"type": "tool_use", "id": "x2", "name": "Bash", "input": {"command": "ls"}}],
                         at(2, 0), "s2", {"input_tokens": 5}),
                    side("user", [{"type": "tool_result", "tool_use_id": "x2", "is_error": True, "content": "no"}], at(2, 1)),
                    side("assistant", [{"type": "text", "text": "Mi informe final"}], at(2, 30), "s3", {"output_tokens": 9}),
                ])
            session = _read_transcript(path, True)
            plain = _read_transcript(path)
        self.assertNotIn("subagents", plain["messages"][1])  # the list of conversations does not read them
        return session

    def test_the_team_is_rebuilt_from_the_main_transcript_and_the_subagent_files(self) -> None:
        answer = self.read(self.main_entries(), files=True)["messages"][1]
        web, android = answer["subagents"]
        self.assertEqual((web["id"], web["role"], web["type_name"]), ("T1", "Revisar la web", "Explore"))
        self.assertEqual((web["state"], web["done"], web["started_at"], web["ended_at"]), ("done", True, at(1), at(3)))
        self.assertEqual((web["tool_count"], web["tokens"]), (2, 15 + 9))
        self.assertEqual(web["last_action"]["tool_name"], "run_command")
        self.assertEqual(web["report"], "Informe de la web")
        # the second one has no file of its own and no end: the turn was cut
        self.assertEqual((android["id"], android["state"], android["tool_count"]), ("T2", "failed", 0))

    def test_a_failed_tool_result_marks_the_subagent_failed_and_the_report_falls_back(self) -> None:
        answer = self.read(self.main_entries(is_error=True))["messages"][1]
        self.assertEqual(answer["subagents"][1]["state"], "failed")
        self.assertEqual(answer["subagents"][1]["report"], "boom")
        entries = self.main_entries()
        entries[2]["toolUseResult"]["handbackReport"] = {}
        self.assertEqual(self.read(entries)["messages"][1]["subagents"][0]["report"], "Mi informe final")

    def test_a_subagent_still_running_when_it_was_launched_in_the_background(self) -> None:
        entries = self.main_entries({"status": "async_launched"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = write_session(root, entries)
            write_subagent(root, "a1", "T1", [side("assistant", [{"type": "text", "text": "sigo"}], at(2))], finished=False)
            web = _read_transcript(path, True)["messages"][1]["subagents"][0]
            self.assertEqual((web["state"], web["done"], "ended_at" in web and web["ended_at"]), ("running", False, None))
            old = time.time() - 3600
            os.utime(root / SESSION / "subagents" / "agent-a1.jsonl", (old, old))
            web = _read_transcript(path, True)["messages"][1]["subagents"][0]
        self.assertEqual(web["state"], "failed")  # nobody writes to its file any more: the turn was cut

    def test_steps_carry_times_to_group_the_tools_in_parallel(self) -> None:
        answer = self.read(self.main_entries(), files=False)["messages"][1]
        task = answer["steps"][0]
        self.assertEqual((task["started_at"], task["ended_at"]), (at(1), at(3)))

    def test_a_turn_without_subagents_has_no_key(self) -> None:
        entries = [{"type": "user", "timestamp": at(0), "message": {"content": "hola"}},
                   {"type": "assistant", "timestamp": at(1), "message": {"id": "r", "usage": {}, "content": [
                       {"type": "text", "text": "hola"}]}}]
        self.assertNotIn("subagents", self.read(entries, files=False)["messages"][1])


if __name__ == "__main__":
    unittest.main()
