"""The ACP client against a small fake agent that follows the protocol."""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest
from loro_api.adapters.base import AgentRunContext
from loro_api.config import ConfigManager, EngineSettings
from loro_api.server import send_permission_decision

FAKE = '''
import json, sys

def send(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)

def update(**data):
    send({"method": "session/update", "params": {"sessionId": "s1", "update": data}})

def say(text):
    update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": text})

abilities = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
how = "nueva"

for line in sys.stdin:
    msg = json.loads(line)
    method = msg.get("method")
    if method == "initialize":
        send({"id": msg["id"], "result": {"protocolVersion": 1, "agentCapabilities": abilities}})
    elif method == "session/new":
        send({"id": msg["id"], "result": {"sessionId": "s1"}})
    elif method in ("session/load", "session/resume"):
        how = method
        if method == "session/load":
            say("historial repetido")
        send({"id": msg["id"], "result": {}})
    elif method == "session/prompt" and "eco" in msg["params"]["prompt"][0]["text"]:
        say(how + " | " + msg["params"]["prompt"][0]["text"])
        send({"id": msg["id"], "result": {"stopReason": "end_turn"}})
    elif method == "session/prompt":
        prompt_id = msg["id"]
        update(sessionUpdate="plan", entries=[{"content": "Probar", "priority": "low", "status": "pending"}])
        update(sessionUpdate="tool_call", toolCallId="t1", title="Borrar notas", kind="execute")
        send({"id": 77, "method": "fs/read_text_file", "params": {}})
        assert json.loads(sys.stdin.readline())["error"]["code"] == -32601
        send({"id": 78, "method": "session/request_permission", "params": {
            "sessionId": "s1", "toolCall": {"toolCallId": "t1"}, "options": [
                {"optionId": "siempre", "name": "Siempre", "kind": "allow_always"},
                {"optionId": "una", "name": "Una vez", "kind": "allow_once"},
                {"optionId": "no", "name": "No", "kind": "reject_once"}]}})
        answer = json.loads(sys.stdin.readline())["result"]["outcome"]
        update(sessionUpdate="tool_call_update", toolCallId="t1", status="completed")
        say("elegido: " + answer.get("optionId", answer["outcome"]))
        send({"id": prompt_id, "result": {"stopReason": "end_turn"}})
'''


class AcpConnectorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        script = self.root / "agente.py"
        script.write_text(FAKE, encoding="utf-8")

        class Fake(AcpAgentAdapter):
            manifest = EngineManifest("falso", "Falso", default_bin=sys.executable, permissions=("ask", "auto"))

            def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
                return [binary, str(script), json.dumps(self.abilities)]

        self.adapter = Fake()
        self.adapter.abilities = {}
        self.adapter.data_dir = self.root / "data"
        self.cfg = ConfigManager(self.root / "data").config

    async def run_turn(self, permission: str = "ask", mode: str = "auto", approve: bool | None = None,
                       prompt: str = "hola", conversation: str = "") -> list[dict[str, Any]]:
        self.cfg.engines["falso"] = EngineSettings(permission=permission, timeout_seconds=30)
        runtime: dict[str, Any] = {}
        ctx = AgentRunContext(
            cfg=self.cfg, runtime=runtime, download_registry={}, load_state=lambda: {"workdir": str(self.root)},
            save_state=lambda _: None, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
            state_lock=asyncio.Lock(),
        )
        events = []
        async for event in self.adapter.stream_prompt(ctx, prompt, mode=mode, conversation_id=conversation):
            events.append(event)
            if event["type"] == "permission_request":
                self.assertTrue(await send_permission_decision([runtime], bool(approve), event["request_id"]))
        self.assertFalse(runtime["running"])
        return events

    async def test_the_owner_decides_and_nothing_is_granted_for_good(self) -> None:
        for approve, chosen in ((True, "una"), (False, "no")):
            events = await self.run_turn(approve=approve)
            self.assertEqual(events[-1]["type"], "done", events)
            self.assertEqual(events[-1]["response"], f"elegido: {chosen}")
        kinds = [e["type"] for e in events]
        self.assertEqual(kinds, ["init", "checklist", "status", "permission_request", "status", "delta", "done"])
        self.assertEqual((events[4]["tool_name"], events[4]["step_state"]), ("run_command", "DONE"))

    async def test_a_conversation_continues_however_the_agent_allows(self) -> None:
        for abilities, how in (({"sessionCapabilities": {"resume": {}}, "loadSession": True}, "session/resume"),
                               ({"loadSession": True}, "session/load"), ({}, "nueva")):
            self.adapter.abilities = abilities
            first = (await self.run_turn(prompt="eco: mi color es azul"))[-1]
            second = (await self.run_turn(prompt="eco: ¿cuál era?", conversation=first["conversation_id"]))[-1]
            self.assertEqual(second["conversation_id"], first["conversation_id"])
            self.assertTrue(second["response"].startswith(how), second["response"])
            self.assertNotIn("historial repetido", second["response"])
            # Only an agent that cannot resume is told the past again.
            self.assertEqual("mi color es azul" in second["response"], how == "nueva", second["response"])
            messages = await self.adapter.read_messages(self.cfg, first["conversation_id"], {})
            self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user", "assistant"])
        self.assertEqual(len(await self.adapter.list_conversations(self.cfg)), 3)
        await self.adapter.delete_conversation(self.cfg, first["conversation_id"])
        self.assertIsNone(await self.adapter.conversation_workdir(self.cfg, first["conversation_id"]))
        self.assertIsNone(self.adapter.store().get("../../config"))

    async def test_automatic_allows_and_plan_mode_refuses_without_asking(self) -> None:
        for permission, mode, chosen in (("auto", "auto", "una"), ("auto", "plan", "no")):
            events = await self.run_turn(permission=permission, mode=mode)
            self.assertNotIn("permission_request", [e["type"] for e in events])
            self.assertEqual(events[-1]["response"], f"elegido: {chosen}")


if __name__ == "__main__":
    unittest.main()
