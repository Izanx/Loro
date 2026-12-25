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
    elif method == "session/prompt" and "dos permisos" in msg["params"]["prompt"][0]["text"]:
        ask = {"sessionId": "s1", "options": [{"optionId": "una", "kind": "allow_once"}, {"optionId": "no", "kind": "reject_once"}]}
        send({"id": 71, "method": "session/request_permission", "params": {**ask, "toolCall": {"toolCallId": "a", "title": "A"}}})
        send({"id": 72, "method": "session/request_permission", "params": {**ask, "toolCall": {"toolCallId": "b", "title": "B"}}})
        got = [json.loads(sys.stdin.readline())["id"] for _ in range(2)]
        say("contestados: " + str(got))
        send({"id": msg["id"], "result": {"stopReason": "end_turn"}})
    elif method == "session/prompt" and "parar" in msg["params"]["prompt"][0]["text"]:
        send({"id": 79, "method": "session/request_permission", "params": {"sessionId": "s1", "toolCall": {"toolCallId": "a", "title": "A"}}})
        sys.stdin.read()
        send({"id": msg["id"], "result": {"stopReason": "end_turn"}} if "bien" in msg["params"]["prompt"][0]["text"]
             else {"id": msg["id"], "error": {"code": -1, "message": "interrupted"}})
    elif method == "session/prompt" and "falla" in msg["params"]["prompt"][0]["text"]:
        say("media respuesta")
        send({"id": msg["id"], "error": {"code": -1, "message": "Rate limit reached"}})
    elif method == "session/prompt" and "enorme" in msg["params"]["prompt"][0]["text"]:
        say("x" * (17 * 1024 * 1024))
        say("sigue")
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
                       prompt: str = "hola", conversation: str = "", silence: int = 30,
                       thinks: float = 0) -> list[dict[str, Any]]:
        self.cfg.engines["falso"] = EngineSettings(permission=permission, timeout_seconds=silence)
        runtime: dict[str, Any] = {}
        ctx = AgentRunContext(
            cfg=self.cfg, runtime=runtime, download_registry={}, load_state=lambda: {"workdir": str(self.root)},
            save_state=lambda _: None, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
            state_lock=asyncio.Lock(),
        )
        events = []
        answers: list[asyncio.Future[None]] = []
        async for event in self.adapter.stream_prompt(ctx, prompt, mode=mode, conversation_id=conversation):
            events.append(event)
            if event["type"] == "permission_request":
                async def decide(request_id: str = event["request_id"]) -> None:
                    await asyncio.sleep(thinks)  # the owner takes their time, while the turn goes on waiting
                    self.assertTrue(await send_permission_decision([runtime], bool(approve), request_id))
                answers.append(asyncio.ensure_future(decide()))
        await asyncio.gather(*answers)
        self.assertFalse(runtime["running"])
        return events

    async def stopped_turn(self, *, while_recording: bool) -> tuple[list[str], dict[str, Any]]:
        self.cfg.engines["falso"] = EngineSettings(permission="auto", timeout_seconds=30)
        runtime: dict[str, Any] = {} if while_recording else {"cancel_requested": True}
        ctx = AgentRunContext(
            cfg=self.cfg, runtime=runtime, download_registry={}, load_state=lambda: {"workdir": str(self.root)},
            save_state=lambda _: None, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
            state_lock=asyncio.Lock(),
        )
        events = []
        async for event in self.adapter.stream_prompt(ctx, "eco", mode="auto"):
            events.append(event["type"])
            if while_recording and event["type"] == "init":  # Stop comes in once the turn said it started
                runtime["cancel_requested"] = True
        return events, runtime

    async def test_stop_while_preparing_never_starts_the_agent(self) -> None:
        """REV10-A6: the adapter cleared the pending Stop and ran the whole turn."""
        events, runtime = await self.stopped_turn(while_recording=False)
        self.assertEqual(events, ["cancelled"])
        events, runtime = await self.stopped_turn(while_recording=True)
        self.assertEqual(events, ["init", "cancelled"])
        self.assertFalse(runtime["running"])
        self.assertIsNone(runtime["active_proc"])

    async def test_a_stop_with_a_permission_waiting_ends_as_cancelled(self) -> None:
        """Seen with a real agent: on Stop it says that it finished (or failed), and the turn looked complete."""
        self.cfg.engines["falso"] = EngineSettings(permission="ask", timeout_seconds=30)
        for prompt in ("parar bien", "parar mal"):
            runtime: dict[str, Any] = {}
            ctx = AgentRunContext(
                cfg=self.cfg, runtime=runtime, download_registry={}, load_state=lambda: {"workdir": str(self.root)},
                save_state=lambda _: None, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
                state_lock=asyncio.Lock(),
            )
            events = []
            async for event in self.adapter.stream_prompt(ctx, prompt, mode="auto"):
                events.append(event["type"])
                if event["type"] == "permission_request":
                    runtime["cancel_requested"] = True
                    runtime["active_stdin"].close()
            self.assertEqual(events, ["init", "permission_request", "cancelled"])

    async def test_the_owner_decides_and_nothing_is_granted_for_good(self) -> None:
        for approve, chosen in ((True, "una"), (False, "no")):
            events = await self.run_turn(approve=approve)
            self.assertEqual(events[-1]["type"], "done", events)
            self.assertEqual(events[-1]["response"], f"elegido: {chosen}")
        kinds = [e["type"] for e in events]
        self.assertEqual(kinds, ["init", "checklist", "status", "permission_request", "permission_resolved", "status", "delta", "done"])
        self.assertEqual((events[5]["tool_name"], events[5]["step_state"]), ("run_command", "DONE"))

    async def test_the_owner_may_take_longer_than_the_silence_limit_to_answer(self) -> None:
        """REV10-M10: the turn died by silence while the owner was still deciding."""
        events = await self.run_turn(approve=True, silence=1, thinks=2.5)
        self.assertEqual(events[-1]["type"], "done", events)

    async def test_two_requests_at_once_are_answered_one_after_the_other(self) -> None:
        events = await self.run_turn(approve=True, prompt="dos permisos", silence=5)
        self.assertEqual(events[-1]["response"], "contestados: [71, 72]", events)
        self.assertEqual([e["type"] for e in events if e["type"].startswith("permission")],
                         ["permission_request", "permission_resolved"] * 2)

    async def test_a_turn_that_fails_keeps_what_was_asked_and_answered(self) -> None:
        events = await self.run_turn(prompt="falla")
        self.assertEqual(events[-1]["type"], "error")
        cid = events[0]["conversation_id"]
        messages = await self.adapter.read_messages(self.cfg, cid, {})
        self.assertEqual([m["text"] for m in messages], ["falla", "media respuesta"])

    async def test_a_line_longer_than_the_limit_is_dropped_and_the_turn_goes_on(self) -> None:
        events = await self.run_turn(prompt="enorme")
        self.assertEqual((events[-1]["type"], events[-1]["response"]), ("done", "sigue"))

    async def test_an_agent_that_cannot_list_its_models_is_not_asked_at_every_page_load(self) -> None:
        asked: list[int] = []

        async def slow(*_: Any) -> Any:
            asked.append(1)
            raise ValueError
        self.adapter._ask_models = slow
        await asyncio.gather(*(self.adapter.list_models(self.cfg) for _ in range(3)))
        self.assertEqual(len(asked), 1)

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
