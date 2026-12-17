"""/compact in Codex and OpenCode: the adapters run the engine's own compaction."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import commands
from loro_api.adapters import codex, opencode
from loro_api.adapters.base import AgentRunContext
from loro_api.config import ConfigManager
from loro_api.context_hints import CAN_COMPACT


def _ctx(folder: str) -> AgentRunContext:
    cfg = ConfigManager(data_dir=Path(folder) / "data").config
    return AgentRunContext(cfg=cfg, runtime={}, download_registry={}, load_state=lambda: {"conversation_id": "ses_1"},
                           save_state=lambda _s: None, add_recent_workdir=lambda _s, _w: None,
                           exec_lock=asyncio.Lock(), state_lock=asyncio.Lock())


class CompactTest(unittest.IsolatedAsyncioTestCase):
    def test_both_engines_offer_it(self) -> None:
        self.assertTrue({"codex", "opencode"} <= CAN_COMPACT)
        for engine in ("codex", "opencode"):
            self.assertTrue(commands.is_engine_command(engine, "/compact"))

    async def test_codex_compacts_its_thread(self) -> None:
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(codex, "resolve_codex_bin", return_value="/x/codex"), \
                mock.patch.object(codex, "_compact_thread", new=mock.AsyncMock()) as compact:
            events = [e async for e in codex.CodexAdapter().stream_prompt(_ctx(folder), "/compact", conversation_id="t1")]
        compact.assert_awaited_once()
        self.assertEqual(compact.await_args.args[2], "t1")
        self.assertEqual([e["type"] for e in events], ["init", "delta", "done"])

    async def test_codex_failure_is_an_error_event(self) -> None:
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(codex, "resolve_codex_bin", return_value="/x/codex"), \
                mock.patch.object(codex, "_compact_thread", new=mock.AsyncMock(side_effect=RuntimeError("x"))):
            events = [e async for e in codex.CodexAdapter().stream_prompt(_ctx(folder), "/compact", conversation_id="t1")]
        self.assertEqual(events[-1]["type"], "error")

    async def test_opencode_posts_the_compaction(self) -> None:
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(opencode, "resolve_opencode_bin", return_value="/x/opencode"), \
                mock.patch.object(opencode, "_run_capture", new=mock.AsyncMock(return_value=(0, "{}", ""))) as run:
            events = [e async for e in opencode.OpenCodeAdapter().stream_prompt(_ctx(folder), "/compact")]
        self.assertEqual(run.await_args.args[1][:3], ["api", "POST", "/api/session/ses_1/compact"])
        self.assertEqual([e["type"] for e in events], ["init", "delta", "done"])

    async def test_opencode_rejects_an_id_that_is_a_path(self) -> None:
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(opencode, "resolve_opencode_bin", return_value="/x/opencode"), \
                self.assertRaises(RuntimeError):
            await opencode.OpenCodeAdapter().compact_conversation(_ctx(folder).cfg, "../x")


if __name__ == "__main__":
    unittest.main()
