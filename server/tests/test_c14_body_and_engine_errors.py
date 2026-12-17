"""C-14 (REV-012, 016, 020, 046, 048, 051, 060, 067): a body that is not a JSON object answers 400, and an engine that fails answers 502."""

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from asgi_client import request

from loro_api.adapters.registry import AdapterRegistry
from loro_api.config import ConfigManager
from loro_api.mcp_grants import McpGrants
from loro_api.server import create_app

# (method, path): every route that used to read its body as a free dict or with request.json() without a check
BODY_ROUTES = [
    ("PUT", "/projects/sharing"), ("POST", "/api/setup/secrets"), ("POST", "/commands/run"),
    ("POST", "/prompts"), ("PUT", "/prompts/abc"), ("POST", "/inbox/dismiss"), ("PUT", "/context-options"),
    ("PUT", "/mcp/config"), ("PUT", "/updates"), ("POST", "/orchestrations/stream"),
    ("POST", "/orchestrator/suggestions/apply"), ("POST", "/orchestrator/suggestions/dismiss"),
    ("POST", "/orchestrations/abc/rating"), ("POST", "/orchestrator/profiles"), ("PUT", "/orchestrator/profiles/abc"),
    ("POST", "/orchestrator/decision-mode"), ("PUT", "/orchestrator/profile"),
]


class FailingEngine:
    """Stands in for an engine whose CLI cannot give its quota, its models or delete a conversation."""

    engine_id = "claude"

    async def get_usage(self, cfg: Any) -> list[dict[str, Any]]:
        raise RuntimeError("El motor no responde al pedir la cuota")

    async def delete_conversation(self, cfg: Any, conversation_id: str) -> dict[str, Any]:
        raise RuntimeError("El motor no pudo borrar la conversación")

    async def list_models(self, cfg: Any) -> list[dict[str, Any]]:
        raise RuntimeError("El motor no pudo listar sus modelos")


class BodyTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_a_broken_body_is_400_on_every_route_that_takes_one(self) -> None:
        for method, path in BODY_ROUTES:
            status, _, _ = request(self.app, method, path, token=self.key, body=b"{roto")
            self.assertEqual(status, 400, f"{method} {path}")

    def test_a_list_instead_of_an_object_is_400_with_a_clear_message(self) -> None:
        for method, path in BODY_ROUTES:
            status, data, _ = request(self.app, method, path, token=self.key, body=["x"])
            self.assertEqual((status, data), (400, {"detail": "Se esperaba un objeto JSON"}), f"{method} {path}")

    def test_the_client_log_takes_anything_without_failing_and_one_line_at_a_time(self) -> None:
        for body in ([], None, "x", 3, b"{roto"):
            self.assertEqual(request(self.app, "POST", "/client/log", token=self.key, body=body)[0], 200, repr(body))
        with self.assertLogs(level="WARNING") as logs:
            request(self.app, "POST", "/client/log", token=self.key,
                    body={"source": "web\nCliente falso [x]: hecho", "area": "a\r\nb", "message": "m\nn"})
        self.assertTrue(all("\n" not in record.getMessage() for record in logs.records))

    def test_the_mcp_call_body_is_checked_once_the_turn_is_authorised(self) -> None:
        with mock.patch.object(McpGrants, "get", return_value=mock.MagicMock()):
            # only Loro's own MCP process (this computer) reaches it, with the turn's grant in a header
            local = {"x-loro-run": "t", "host": "127.0.0.1:8765"}
            self.assertEqual(request(self.app, "POST", "/mcp/call", body=b"{roto", headers=local, ip="127.0.0.1")[0], 400)
            status, data, _ = request(self.app, "POST", "/mcp/call", body=[1], headers=local, ip="127.0.0.1")
            self.assertEqual((status, data["detail"]), (400, "Se esperaba un objeto JSON"))

    def test_a_tool_hidden_for_the_turn_is_refused_by_the_server_too(self) -> None:
        grant = mock.MagicMock()
        grant.disabled_tools = ("loro_git",)
        with mock.patch.object(McpGrants, "get", return_value=grant):
            local = {"x-loro-run": "t", "host": "127.0.0.1:8765"}
            status, data, _ = request(self.app, "POST", "/mcp/call", body={"tool": "loro_git", "arguments": {}},
                                      headers=local, ip="127.0.0.1")
            self.assertEqual(status, 200)
            self.assertTrue(data["is_error"])

    def test_a_valid_object_still_reaches_the_route(self) -> None:
        self.assertEqual(request(self.app, "PUT", "/context-options", token=self.key, body={"scope": "general", "options": {}})[0], 200)
        self.assertEqual(request(self.app, "PUT", "/projects/sharing", token=self.key, body={"path": "", "shared": False})[0], 200)


class EngineFailureTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        # every engine request goes to the failing stand-in
        patcher = mock.patch.object(AdapterRegistry, "get_adapter", return_value=FailingEngine())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_a_quota_the_engine_cannot_give_is_502_with_its_text(self) -> None:
        status, data, _ = request(self.app, "GET", "/usage?engine=claude&refresh=true", token=self.key)
        self.assertEqual(status, 502)
        self.assertEqual(data, {"detail": "El motor no responde al pedir la cuota"})

    def test_deleting_a_conversation_the_engine_fails_on_is_502_with_its_text(self) -> None:
        status, data, _ = request(self.app, "DELETE", "/conversations/abc?engine=claude", token=self.key)
        self.assertEqual(status, 502)
        self.assertEqual(data, {"detail": "El motor no pudo borrar la conversación"})

    def test_models_the_engine_cannot_list_is_502_with_its_text(self) -> None:
        status, data, _ = request(self.app, "GET", "/models?engine=claude", token=self.key)
        self.assertEqual(status, 502)
        self.assertEqual(data, {"detail": "El motor no pudo listar sus modelos"})


if __name__ == "__main__":
    unittest.main()
