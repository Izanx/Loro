"""Safe mode asks before acting in Claude Code and Codex, over each CLI's own protocol."""

import asyncio
import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any

from loro_api.adapters import AgentRunContext
from loro_api.adapters.approvals import Approvals
from loro_api.adapters.codex import CodexAdapter
from loro_api.adapters.codex_app import turn_events
from loro_api.config import ConfigManager
from loro_api.server import send_permission_decision

# A stand-in for `codex app-server`: it asks for a command and a file change at once, then reports what it got.
FAKE_CODEX = textwrap.dedent('''
    import json, sys
    def send(m): print(json.dumps(m), flush=True)
    def read(): return json.loads(sys.stdin.readline())
    assert read()["method"] == "initialize"; send({"id": 1, "result": {}})
    assert read()["method"] == "initialized"
    thread = read(); send({"id": 2, "result": {"thread": {"id": "t-1"}}})
    turn = read(); assert turn["params"]["threadId"] == "t-1"; send({"id": 3, "result": {}})
    send({"method": "item/started", "params": {"item": {"type": "fileChange", "id": "f", "changes": [{"path": "a.txt"}]}}})
    send({"id": 10, "method": "item/commandExecution/requestApproval", "params": {"command": "rm -rf x", "itemId": "c"}})
    send({"id": 11, "method": "item/fileChange/requestApproval", "params": {"itemId": "f"}})
    decisions = {m["id"]: m["result"]["decision"] for m in (read(), read())}
    send({"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"last": {"inputTokens": 7, "outputTokens": 2}}}})
    send({"method": "item/completed", "params": {"item": {"type": "agentMessage", "id": "m",
          "text": thread["method"] + " " + decisions[10] + " " + decisions[11]}}})
    send({"method": "turn/completed", "params": {"turn": {"status": "completed"}}})
''')


class CodexAppServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_each_request_is_shown_in_turn_and_answered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "codex.py"
            script.write_text(FAKE_CODEX, encoding="utf-8")
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(script), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
            runtime: dict[str, Any] = {"active_stdin": proc.stdin}
            asked: list[tuple[str, str]] = []
            events: list[dict[str, Any]] = []
            source = turn_events(proc, Approvals(runtime), 20, thread={"cwd": tmp}, turn={"input": []})
            resolved: list[tuple[str, bool]] = []
            async for tag, event in source:
                if tag == "ask" and event["type"] == "permission_resolved":
                    resolved.append((event["request_id"], event["approved"]))  # tells every client it was answered
                elif tag == "ask":
                    asked.append((event["tool_name"], event["detail"]))
                    self.assertEqual(runtime["pending_permission_id"], event["request_id"])
                    approve = event["tool_name"] == "edit_file"
                    # Answered a moment later, as a person would, while the events keep being read.
                    asyncio.get_running_loop().call_later(
                        0.1, lambda i=event["request_id"], a=approve: asyncio.ensure_future(
                            send_permission_decision([runtime], a, i)))
                else:
                    events.append(event)
            await asyncio.wait_for(proc.wait(), 10)
        self.assertEqual(asked, [("run_command", "rm -rf x"), ("edit_file", "a.txt")])
        self.assertEqual([approved for _, approved in resolved], [False, True])
        answer = next(e for e in events if e.get("item", {}).get("type") == "agent_message")
        self.assertEqual(answer["item"]["text"], "thread/start decline accept")
        self.assertEqual(events[0], {"type": "thread.started", "thread_id": "t-1"})
        self.assertEqual((events[-1]["type"], events[-1]["usage"]["input_tokens"]), ("turn.completed", 7))


class ApprovalsTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_request_the_cli_withdraws_gives_way_to_the_next(self) -> None:
        runtime: dict[str, Any] = {}
        approvals = Approvals(runtime)
        first = approvals.ask("1", "run_command", "ls", "Allow", lambda ok: b"")
        self.assertIsNone(approvals.ask("2", "run_command", "pwd", "Allow", lambda ok: b""))
        self.assertEqual(first["request_id"], "1")
        approvals.cancel("1")
        self.assertEqual(approvals.next()["request_id"], "2")

    async def test_waiting_for_the_user_is_not_silence(self) -> None:
        runtime: dict[str, Any] = {}
        approvals = Approvals(runtime)
        approvals.ask("1", "run_command", "ls", "Allow", lambda ok: b"")
        stream = asyncio.StreamReader()
        loop = asyncio.get_running_loop()
        loop.call_later(0.3, stream.feed_data, b"seguido\n")
        loop.call_later(0.35, stream.feed_eof)
        lines = [line async for _tag, line in approvals.lines(stream, 0.05)]
        self.assertEqual(lines, [b"seguido\n"])


class ClaudeControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_reply_is_the_one_claude_expects(self) -> None:
        from loro_api.adapters.claude import _answer_control, _permission_mode

        self.assertEqual(_permission_mode("auto", True, "auto"), "manual")
        self.assertEqual(_permission_mode("plan", True, "auto"), "plan")
        runtime: dict[str, Any] = {}
        approvals = Approvals(runtime)
        request = {"type": "control_request", "request_id": "r1", "request": {
            "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "touch x"}}}
        event = await _answer_control(mock_process(), approvals, request)
        self.assertEqual((event["tool_name"], event["detail"]), ("run_command", "touch x"))
        allowed = json.loads(runtime["permission_reply"](True))["response"]
        self.assertEqual((allowed["request_id"], allowed["response"]["updatedInput"]), ("r1", {"command": "touch x"}))
        self.assertEqual(json.loads(runtime["permission_reply"](False))["response"]["response"]["behavior"], "deny")

    async def test_the_request_carries_the_whole_command_the_reason_and_the_paths(self) -> None:
        """UX-1: the user sees everything before approving, and a rejection can say what to do instead."""
        from loro_api.adapters.claude import _answer_control

        runtime: dict[str, Any] = {}
        long_command = "echo " + "x" * 500
        request = {"type": "control_request", "request_id": "r2", "request": {
            "subtype": "can_use_tool", "tool_name": "Bash", "blocked_path": "/etc/hosts",
            "input": {"command": long_command, "description": "Print a line", "file_path": "/tmp/a"}}}
        event = await _answer_control(mock_process(), Approvals(runtime), request)
        self.assertEqual(len(event["detail"]), 300)  # the short line stays short
        self.assertEqual((event["full"], event["reason"], event["paths"], event["can_explain"]),
                         (long_command, "Print a line", ["/tmp/a", "/etc/hosts"], True))
        denied = json.loads(runtime["permission_reply"](False, "Use rg instead"))["response"]["response"]
        self.assertEqual((denied["behavior"], denied["message"]), ("deny", "Use rg instead"))


class CodexAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_safe_turn_asks_and_is_kept_like_any_other(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            binary = root / "codex"
            thread = "01234567-89ab-cdef-0123-456789abcdef"
            binary.write_text(f"#!{sys.executable}\nimport sys\nassert sys.argv[1] == 'app-server'\n"
                              + FAKE_CODEX.replace('"t-1"', f'"{thread}"'), encoding="utf-8")
            binary.chmod(0o755)
            cfg = ConfigManager(root / "data")
            cfg.config.engine("codex").bin = str(binary)
            state: dict[str, Any] = {"engine": "codex", "safe_mode": True, "workdir": str(root)}
            runtime: dict[str, Any] = {"unread_cids": set()}
            ctx = AgentRunContext(
                cfg=cfg.config, runtime=runtime, download_registry={}, load_state=lambda: dict(state),
                save_state=state.update, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
                state_lock=asyncio.Lock())
            events: list[dict[str, Any]] = []
            async for event in CodexAdapter(root / "data").stream_prompt(ctx=ctx, prompt="haz algo", mode="auto"):
                events.append(event)
                if event["type"] == "permission_request":
                    await send_permission_decision([runtime], True, event["request_id"])
        self.assertEqual([e["type"] for e in events if e["type"] == "permission_request"], ["permission_request"] * 2)
        done = events[-1]
        self.assertEqual((done["type"], done["response"], done["conversation_id"]),
                         ("done", "thread/start accept accept", thread), events)
        self.assertEqual(state["conversation_id"], thread)


def mock_process() -> Any:
    class Process:
        stdin = None

    return Process()


if __name__ == "__main__":
    unittest.main()
