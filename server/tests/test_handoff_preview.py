"""Exercise the preview route with a deterministic adapter, without network or CLI quota."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from loro_api.config import ConfigManager
from loro_api.schemas import HandoffPreviewRequest
from loro_api.server import create_app


class FakeAdapter:
    async def read_messages(self, *_args: object) -> list[dict[str, str]]:
        return [
            {"role": "user", "text": "Arregla el fallo"},
            {"role": "assistant", "text": "Revisé el código"},
            {"role": "user", "text": "No publiques el token ghp_" + "a" * 36},
        ]


class FakeRegistry:
    def __init__(self) -> None:
        self.codex = FakeAdapter()
        self.claude = FakeAdapter()

    def get_adapter(self, _engine: str) -> FakeAdapter:
        return FakeAdapter()


class HandoffPreviewTests(unittest.TestCase):
    def test_preview_reads_history_without_creating_task(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            cfg = ConfigManager(Path(temp))
            with patch("loro_api.server.create_registry", return_value=FakeRegistry()):
                app = create_app(cfg)
            endpoint = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/tasks/handoff-preview"
            )
            response = asyncio.run(endpoint(HandoffPreviewRequest(
                engine="agy", conversation_id="conversation-1"
            )))
            self.assertEqual(response["goal_source"], "inferred")
            self.assertIsNone(response["task_id"])
            self.assertTrue(response["requires_review"])
            self.assertIn("Arregla el fallo", response["packet"])
            self.assertNotIn("ghp_" + "a" * 36, response["packet"])


if __name__ == "__main__":
    unittest.main()
