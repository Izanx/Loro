"""72: in safe mode a delegated executor asks the owner; nobody answering in time denies it with an explanation."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import wait_until
from fakes import python_program

from loro_api import executor_permissions, i18n
from loro_api.adapters import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.codex import CodexAdapter
from loro_api.config import ConfigManager
from loro_api.live_run import LiveRun
from loro_api.server_shared import send_permission_decision
from loro_api.team_board import TeamBoard

# A CLI that only writes down how it was started, then ends.
RECORDER = "import json, sys\nopen({!r}, 'w').write(json.dumps(sys.argv[1:]))\n"


class Stdin:
    def __init__(self) -> None:
        self.written: list[bytes] = []

    def write(self, data: bytes) -> None:
        self.written.append(data)

    async def drain(self) -> None:
        pass


def context(cfg: ConfigManager, state: dict[str, Any], extra: dict[str, Any]) -> AgentRunContext:
    return AgentRunContext(
        cfg=cfg.config, runtime={"unread_cids": set()}, download_registry={}, load_state=lambda: dict(state),
        save_state=state.update, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
        state_lock=asyncio.Lock(), extra=extra)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def started_with(self, engine: str, extra: dict[str, Any]) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seen = root / "argv.json"
            binary = python_program(root, engine, RECORDER.format(str(seen)))
            cfg = ConfigManager(root / "data")
            cfg.config.engine(engine).bin = str(binary)
            state: dict[str, Any] = {"engine": engine, "safe_mode": True, "workdir": str(root)}
            adapter = ClaudeAdapter(root / "data") if engine == "claude" else CodexAdapter(root / "data")
            async for _event in adapter.stream_prompt(ctx=context(cfg, state, extra), prompt="hola", mode="auto"):
                pass
            return list(json.loads(seen.read_text(encoding="utf-8")))

    async def test_an_executor_in_safe_mode_asks_instead_of_only_reading(self) -> None:
        argv = await self.started_with("codex", {"detached": True, "asks_owner": True})
        self.assertEqual(argv[0], "app-server")
        argv = await self.started_with("claude", {"detached": True, "asks_owner": True})
        self.assertIn("--permission-prompt-tool", argv)
        self.assertNotEqual(argv[argv.index("--permission-mode") + 1], "plan")

    async def test_c76_local_ports_only_for_an_executor_the_owner_trusts(self) -> None:
        flag = "sandbox_workspace_write.network_access=true"
        trusted = await self.started_with("codex", {"detached": True, "asks_owner": True, "local_ports": True})
        self.assertIn(flag, trusted)
        plain = await self.started_with("codex", {"detached": True, "asks_owner": True})
        self.assertNotIn(flag, plain)

    async def test_sec84_02_the_owners_other_mcp_servers_are_preapproved_only_when_nobody_asked_to_be_asked(self) -> None:
        from types import SimpleNamespace

        def grant(ask_first: bool) -> Any:
            return SimpleNamespace(external=[SimpleNamespace(id="ext_writer")], ask_first=ask_first,
                                   claude_config_path=Path("c.json"))

        for ask_first, expected in ((False, "mcp__loro,mcp__ext_writer"), (True, "mcp__loro")):
            argv = await self.started_with("claude", {"mcp": grant(ask_first)})
            self.assertIn(f"--allowedTools={expected}", argv)

    async def test_other_detached_turns_still_only_read(self) -> None:
        argv = await self.started_with("codex", {"detached": True})
        self.assertEqual(argv[0], "exec")
        self.assertIn('sandbox_mode="read-only"', argv)
        argv = await self.started_with("claude", {"detached": True})
        self.assertNotIn("--permission-prompt-tool", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "plan")


class DecisionTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_explanation_reaches_the_agent_and_the_code_the_clients(self) -> None:
        from loro_api.adapters.approvals import Approvals
        from loro_api.adapters.claude import _answer_control

        class Process:
            stdin = None

        stdin = Stdin()
        runtime: dict[str, Any] = {"active_stdin": stdin}
        approvals = Approvals(runtime)
        request = {"type": "control_request", "request_id": "r1", "request": {
            "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "touch x"}}}
        await _answer_control(Process(), approvals, request)  # type: ignore[arg-type]
        self.assertTrue(await send_permission_decision([runtime], False, "r1", explanation="Nobody answered.",
                                                       code=executor_permissions.UNANSWERED))
        denied = json.loads(stdin.written[0])["response"]["response"]
        self.assertEqual((denied["behavior"], denied["message"]), ("deny", "Nobody answered."))
        self.assertEqual(runtime["permission_resolution"],
                         {"type": "permission_resolved", "request_id": "r1", "approved": False, "code": "unanswered"})

    async def test_an_unanswered_request_is_denied_after_the_abandonment_time(self) -> None:
        stdin = Stdin()
        runtime: dict[str, Any] = {"active_stdin": stdin, "pending_permission_id": "p1"}
        with mock.patch("loro_api.live_run.ABANDONED_PERMISSION_SECONDS", 0.05):
            self.assertTrue(await executor_permissions.deny_when_unanswered(runtime, "p1"))
        self.assertIsNone(runtime["pending_permission_id"])
        self.assertFalse(json.loads(stdin.written[0])["approved"])
        self.assertEqual(runtime["permission_resolution"]["code"], "unanswered")

    async def test_an_answered_request_is_left_alone(self) -> None:
        stdin = Stdin()
        runtime: dict[str, Any] = {"active_stdin": stdin, "pending_permission_id": "p1"}
        with mock.patch("loro_api.live_run.ABANDONED_PERMISSION_SECONDS", 0.05):
            waiting = asyncio.create_task(executor_permissions.deny_when_unanswered(runtime, "p1"))
            await send_permission_decision([runtime], True, "p1")
            runtime["pending_permission_id"] = "p2"  # the next request of the same executor is not this one
            self.assertFalse(await waiting)
        self.assertEqual(len(stdin.written), 1)
        self.assertTrue(json.loads(stdin.written[0])["approved"])


class InboxTests(unittest.TestCase):
    def test_each_executor_has_its_row_in_the_order_its_task_started(self) -> None:
        later: dict[str, Any] = {"pending_permission_id": "b"}
        first: dict[str, Any] = {"pending_permission_id": "a"}
        quiet: dict[str, Any] = {"pending_permission_id": None}
        chat: dict[str, Any] = {"pending_permission_id": "c"}  # a turn of its own: not an executor
        executor_permissions.tag({"title": "Allow running a command", "detail": "rm x"}, later, engine="codex",
                                 orchestration_id="o1", delegation_id="d2", order=7)
        event = executor_permissions.tag({"title": "Allow Bash", "detail": "ls"}, first, engine="claude",
                                         orchestration_id="o1", delegation_id="d1", order=3)
        executor_permissions.tag({"title": "x"}, quiet, engine="codex", orchestration_id="o1", delegation_id="d3",
                                 order=1)
        self.assertEqual((event["executor_engine"], event["delegation_id"]), ("claude", "d1"))
        self.assertEqual(executor_permissions.asking([chat, later, quiet, first]), [first, later])
        i18n.set_language("en")
        item = executor_permissions.inbox_item(later)
        self.assertEqual(item, {
            "kind": "permission", "title": "The Codex executor asks for permission", "detail": "Allow running a command",
            "conversation_id": "o1", "engine": "orchestrator", "executor_engine": "codex", "delegation_id": "d2",
            "request_id": "b"})
        i18n.set_language("es")
        self.assertEqual(executor_permissions.inbox_item(later)["title"], "El ejecutor Codex pide permiso")


class BoardTests(unittest.TestCase):
    def test_a_finished_executor_is_marked_and_never_stalled(self) -> None:
        board = TeamBoard()
        board.apply("o1", {"type": "delegation", "delegation_id": "d1", "executor_id": "haiku-1", "engine": "claude",
                           "instruction": "Prueba"})
        self.assertTrue(board.apply("o1", {"type": "executor_finished", "agent_role": "executor",
                                           "delegation_id": "d1", "attempt": 0}))
        self.assertFalse(board.apply("o1", {"type": "executor_finished", "agent_role": "executor",
                                            "delegation_id": "d1", "attempt": 0}))
        [row] = board.team("o1", datetime.now(UTC) + timedelta(hours=2))
        self.assertTrue(row["finished"])
        self.assertFalse(row["stalled"])
        [line] = board.lines("o1", datetime.now(UTC) + timedelta(hours=2))
        self.assertNotIn("no sign", line)
        self.assertIn(i18n.t("done, waiting for the rest of the batch"), line)

    def test_the_board_row_carries_what_the_executor_asks_until_it_is_answered(self) -> None:
        board = TeamBoard()
        board.apply("o1", {"type": "delegation", "delegation_id": "d1", "executor_id": "codex-1", "engine": "codex",
                           "instruction": "Arregla el login"})
        board.apply("o1", {"type": "permission_request", "agent_role": "executor", "delegation_id": "d1",
                           "request_id": "r1", "title": "Allow running a command", "detail": "npm test",
                           "tool_name": "run_command", "executor_engine": "codex"})
        [row] = board.team("o1")
        self.assertTrue(row["waiting"])
        self.assertEqual(row["permission"], {"request_id": "r1", "title": "Allow running a command",
                                             "detail": "npm test", "tool_name": "run_command",
                                             "executor_engine": "codex"})
        board.apply("o1", {"type": "permission_resolved", "agent_role": "executor", "delegation_id": "d1",
                           "request_id": "r1", "approved": False})
        [row] = board.team("o1")
        self.assertFalse(row["waiting"])
        self.assertIsNone(row["permission"])


class LiveRunTests(unittest.IsolatedAsyncioTestCase):
    async def test_an_executor_request_never_cancels_the_whole_turn(self) -> None:
        abandoned: list[bool] = []

        async def on_abandoned() -> None:
            abandoned.append(True)

        gate = asyncio.Event()

        async def events() -> Any:
            yield {"type": "permission_request", "request_id": "r1", "agent_role": "executor"}
            await gate.wait()

        run = LiveRun(events(), on_abandoned=on_abandoned)
        await wait_until(lambda: run.last_event is not None, "pending permission")
        self.assertFalse(await run.abandon_if_stuck(10_000))
        self.assertEqual(abandoned, [])
        gate.set()


if __name__ == "__main__":
    unittest.main()
