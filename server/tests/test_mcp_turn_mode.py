"""REV-055: Loro's own MCP tools follow the turn's permission mode (plan reads only, only «auto» publishes)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fakes import ScriptedAdapter, ScriptedRegistry
from test_relay_scenarios import _events, _route

from loro_api.config import ConfigManager
from loro_api.schemas import ChatRequest
from loro_api.server import create_app


class TurnModeGrantTests(unittest.TestCase):
    def grant_for(self, mode: str) -> Any:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        cfg.config.projects_dirs = [str(temp)]
        cfg.state_file.write_text(json.dumps({"engine": "codex", "model": "gpt-5", "mode": "auto"}), encoding="utf-8")
        adapter = ScriptedAdapter("ok")
        seen: list[Any] = []
        original = adapter.stream_prompt

        async def spy(**kwargs: Any):  # type: ignore[no-untyped-def]
            seen.append(kwargs["ctx"].extra.get("mcp"))
            async for ev in original(**kwargs):
                yield ev

        adapter.stream_prompt = spy  # type: ignore[method-assign]
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        chat = _route(app, "/chat/stream")

        async def run() -> None:
            response = await chat(ChatRequest(prompt="Mira esto", workdir=str(temp), mode=mode))
            _events([chunk async for chunk in response.body_iterator])

        asyncio.run(run())
        self.assertTrue(seen and seen[0] is not None, "the turn should get Loro's MCP")
        return seen[0]

    def test_plan_reads_only_and_never_publishes(self) -> None:
        grant = self.grant_for("plan")
        self.assertEqual((grant.read_only, grant.allow_publish), (True, False))

    def test_edits_asks_the_owner_before_loro_tools_write_and_never_publishes(self) -> None:
        # The owner is asked before commands there; Loro's tools are pre-approved in the engine and ask for themselves.
        grant = self.grant_for("accept-edits")
        self.assertEqual((grant.read_only, grant.allow_publish), (False, False))
        self.assertTrue(grant.ask_first)

    def test_auto_may_publish(self) -> None:
        grant = self.grant_for("auto")
        self.assertFalse(grant.ask_first)
        self.assertEqual((grant.read_only, grant.allow_publish), (False, True))


if __name__ == "__main__":
    unittest.main()
