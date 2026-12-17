"""The session is shared by every device: a client names the engine it is looking at instead of trusting the server's."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fakes import ScriptedRegistry
from fastapi import HTTPException

from loro_api.config import ConfigManager
from loro_api.server import create_app


class Engine:
    engine_id = "fake"
    display_name = "Fake"
    capabilities = SimpleNamespace(supports_quotas=False, native_search=False, keeps_workdir=False)

    def is_available(self, _config: object) -> bool:
        return True

    async def list_conversations(self, *_args: object, **_kw: object) -> list[dict[str, Any]]:
        return [{"id": "c1", "title": "one", "workdir": "/"}]

    async def read_messages(self, *_args: object) -> list[dict[str, str]]:
        return [{"role": "user", "text": "hi"}]

    async def list_models(self, _config: object) -> list[dict[str, Any]]:
        return [{"id": "m1", "name": "M1"}]


def route(app: Any, path: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path and "GET" in getattr(r, "methods", set()))


class EngineParamTests(unittest.TestCase):
    def make_app(self) -> Any:
        temp = Path(tempfile.mkdtemp())
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(Engine())):
            return create_app(ConfigManager(temp / "data"))

    def test_the_engine_a_client_names_is_the_one_answered(self) -> None:
        app = self.make_app()
        listed = asyncio.run(route(app, "/conversations")(limit=20, engine="fake"))
        self.assertEqual((listed["engine"], [c["id"] for c in listed["conversations"]]), ("fake", ["c1"]))
        models = asyncio.run(route(app, "/models")(engine="fake"))
        self.assertEqual((models["engine"], [m["id"] for m in models["models"]]), ("fake", ["m1"]))

    def test_without_an_engine_the_servers_current_one_answers(self) -> None:
        app = self.make_app()
        listed = asyncio.run(route(app, "/conversations")(limit=20))
        self.assertEqual([c["id"] for c in listed["conversations"]], ["c1"])

    def test_an_unknown_engine_is_refused(self) -> None:
        app = self.make_app()
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(route(app, "/conversations/{conversation_id}/messages")("c1", limit=60, engine="nope"))
        self.assertEqual(caught.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
