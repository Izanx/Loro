"""UX-5: while Claude Code retries a request (rate limit, overloaded), the turn says so instead of looking hung."""

import asyncio
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api.adapters import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter, retry_event
from loro_api.config import ConfigManager

SESSION = "01234567-89ab-cdef-0123-456789abcdef"

# A stand-in for `claude -p --output-format stream-json`, with the lines 2.1.332 writes while it retries.
FAKE_CLAUDE = textwrap.dedent('''
    import json, sys
    def send(m): print(json.dumps(m), flush=True)
    send({"type": "system", "subtype": "init", "session_id": "SESSION_ID", "model": "claude-test"})
    send({"type": "system", "subtype": "api_retry", "attempt": 1, "max_retries": 10, "retry_delay_ms": 1200,
          "error_status": 429, "error": "rate_limit", "uuid": "u1", "session_id": "SESSION_ID"})
    send({"type": "system", "subtype": "api_retry", "attempt": 2, "max_retries": 10, "retry_delay_ms": 2400,
          "error_status": 529, "error": "overloaded", "uuid": "u2", "session_id": "SESSION_ID"})
    send({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}})
    send({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hola"}}})
    send({"type": "result", "subtype": "success", "is_error": False, "result": "hola", "usage": {}})
''').replace("SESSION_ID", SESSION)


class RetryEventTests(unittest.TestCase):
    def test_keeps_the_reason_and_the_counters_it_trusts(self) -> None:
        line = {"type": "system", "subtype": "api_retry", "attempt": 3, "max_retries": 10,
                "retry_delay_ms": 5000, "error_status": None, "error": "overloaded"}
        self.assertEqual(retry_event(line), {"type": "retrying", "active": True, "reason": "overloaded",
                                             "attempt": 3, "max_retries": 10, "retry_delay_ms": 5000})

    def test_a_line_without_details_still_says_it_retries(self) -> None:
        self.assertEqual(retry_event({"attempt": "2", "max_retries": True}),
                         {"type": "retrying", "active": True, "reason": "unknown"})


class ClaudeRetryRunTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_retry_is_shown_and_cleared_when_the_answer_comes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            binary = root / "claude"
            binary.write_text(f"#!{sys.executable}\n{FAKE_CLAUDE}", encoding="utf-8")
            binary.chmod(0o755)
            cfg = ConfigManager(root / "data")
            state: dict[str, Any] = {"engine": "claude", "workdir": str(root)}
            ctx = AgentRunContext(
                cfg=cfg.config, runtime={"unread_cids": set()}, download_registry={},
                load_state=lambda: dict(state), save_state=state.update, add_recent_workdir=lambda *_: None,
                exec_lock=asyncio.Lock(), state_lock=asyncio.Lock())
            with mock.patch("loro_api.adapters.claude.resolve_claude_bin", return_value=str(binary)):
                events = [e async for e in ClaudeAdapter(root / "data").stream_prompt(ctx=ctx, prompt="hola")]
        self.assertEqual([e["type"] for e in events],
                         ["init", "retrying", "retrying", "retrying", "delta", "done"], events)
        first, second, cleared = events[1:4]
        self.assertEqual((first["reason"], first["attempt"], first["max_retries"]), ("rate_limit", 1, 10))
        self.assertEqual((second["reason"], second["attempt"], second["error_status"]), ("overloaded", 2, 529))
        self.assertEqual(cleared, {"type": "retrying", "active": False})
        self.assertEqual(events[-1]["response"], "hola")


if __name__ == "__main__":
    unittest.main()
