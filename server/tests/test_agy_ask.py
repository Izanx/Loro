"""«Ask» with Antigravity: `agy -p` cannot ask, so that turn goes through `agy acp` (messages as agy 1.6.4 sends them)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

from fakes import python_program
from test_agy_launch import context

from loro_api.adapters.agy import AgyAdapter
from loro_api.config import ConfigManager
from loro_api.server_shared import send_permission_decision

FAKE = r'''
import json, sys
def send(m): print(json.dumps({"jsonrpc": "2.0", **m}), flush=True)
def update(**u): send({"method": "session/update", "params": {"sessionId": "c1", "update": u}})
log = open(SEEN, "w")
def note(x): log.write(json.dumps(x) + "\n"); log.flush()
note(sys.argv[1:])
if "acp" not in sys.argv:
    print(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "leído"}})); sys.exit()
def tool(i, name, state, command):
    return {"toolCallId": i, "name": name, "status": state, "title": command, "rawInput": {"CommandLine": command}}
for line in sys.stdin:
    m = json.loads(line); method = m.get("method"); note([method, m.get("params")])
    if method == "initialize":
        send({"id": 0, "result": {"protocolVersion": 1, "agentCapabilities": {"sessionCapabilities": {"resume": {}}}}})
    elif method in ("session/new", "session/resume"):
        update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "del pasado"})
        send({"id": 1, "result": {"sessionId": "c1"}})
    elif method == "session/set_config_option":
        send({"id": m["id"], "error": {"code": -1, "message": "no effort here"}})
    elif method and method.startswith("session/set_"):
        send({"id": m["id"], "result": {}})
    elif method == "session/prompt":
        text = m["params"]["prompt"][0]["text"]
        if "sin cuota" in text:
            send({"id": 2, "error": {"code": 429, "message": "quota exhausted"}}); continue
        for i, command in (("a", "touch a"), ("b", "touch b" + "b" * 400)):
            update(sessionUpdate="tool_call", **tool(i, "run_command", "in_progress", command))
            update(sessionUpdate="tool_call_update", **tool(i, "run_command", "pending", command))
            send({"id": i, "method": "session/request_permission", "params": {"toolCall": tool(i, "run_command", "pending", command),
                  "options": [{"optionId": "allow", "kind": "allow_once"}, {"optionId": "deny", "kind": "reject_once"}]}})
        got = {}
        while len(got) < 2:
            raw = sys.stdin.readline()
            if not raw: sys.exit()
            answer = json.loads(raw); got[answer["id"]] = answer["result"]["outcome"]["optionId"]
        if "callado" not in text:
            update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": json.dumps(got, sort_keys=True)})
        send({"id": 2, "result": {"stopReason": "end_turn", "usage": {"inputTokens": 5, "outputTokens": 2}}})
'''


class AgyAskTests(unittest.IsolatedAsyncioTestCase):
    async def turn(self, prompt: str = "hola", *, stop: bool = False, extra: dict[str, Any] | None = None,
                   **kwargs: Any) -> tuple[list[dict[str, Any]], list[Any]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seen = root / "seen.jsonl"
            cfg = ConfigManager(root / "data")
            cfg.config.engine("agy").bin = str(python_program(root, "agy", f"SEEN = {str(seen)!r}\n{FAKE}"))
            ctx = context(cfg, {"engine": "agy", "workdir": str(root), "safe_mode": True}, extra or {})
            runtime = ctx.runtime
            events = []
            answers = []
            async with asyncio.timeout(30):
                async for event in AgyAdapter().stream_prompt(ctx=ctx, prompt=prompt, mode="auto", **kwargs):
                    events.append(event)
                    if event["type"] == "permission_request" and stop:
                        runtime["cancel_requested"] = True
                        runtime["active_stdin"].close()
                    elif event["type"] == "permission_request":
                        answers.append(asyncio.ensure_future(send_permission_decision(
                            [runtime], event["detail"] == "touch a", event["request_id"])))
            self.assertTrue(all(await asyncio.gather(*answers)))
            return events, [json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()]

    async def test_each_request_gets_its_own_answer_and_the_turn_ends(self) -> None:
        events, seen = await self.turn(model="gemini-x-low")
        asked = [e for e in events if e["type"] == "permission_request"]
        self.assertEqual([e["tool_name"] for e in asked], ["run_command", "run_command"])
        self.assertNotIn("run_command", asked[0]["title"])  # in words, not the name of the tool
        self.assertNotIn("full", asked[0])
        self.assertEqual(len(asked[1]["full"]), 407)  # a long command is seen whole before saying yes
        self.assertEqual((events[-1]["type"], events[-1]["response"]), ("done", '{"a": "allow", "b": "deny"}'))
        self.assertEqual([e["conversation_id"] for e in events if e["type"] == "init"], ["c1"])
        self.assertEqual(sum(e["type"] == "status" for e in events), 2)  # one per state of each step, not one per message
        self.assertEqual(seen[0], ["acp"])
        said = dict(seen[1:7])
        self.assertEqual(said["session/set_mode"]["modeId"], "default")  # agy's own «auto» decides by itself
        self.assertEqual(said["session/set_model"]["modelId"], "gemini-x-low")
        self.assertNotIn("session/set_config_option", said)  # the effort is in the model's name

    async def test_it_goes_on_in_the_same_conversation(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            chats = Path(home) / ".gemini" / "antigravity-cli" / "conversations"
            chats.mkdir(parents=True)
            (chats / "c1.db").touch()
            with unittest.mock.patch.object(Path, "home", return_value=Path(home)):
                events, seen = await self.turn(model="gemini-x", effort="low", conversation_id="c1")
        said = dict(seen[1:])
        self.assertEqual(said["session/resume"]["sessionId"], "c1")
        self.assertEqual(said["session/set_config_option"]["value"], "low")
        self.assertEqual(events[-1]["type"], "done")  # an effort it does not take is no reason to stop
        self.assertNotIn("del pasado", json.dumps(events, ensure_ascii=False))

    async def test_the_other_ends_of_a_turn(self) -> None:
        events, _ = await self.turn(stop=True)
        self.assertEqual(events[-1]["type"], "cancelled")
        self.assertFalse(any(e["type"] in ("error", "done") for e in events))
        events, _ = await self.turn("sin cuota")
        self.assertEqual((events[-1]["type"], events[-1]["message"]), ("error", "quota exhausted"))
        events, _ = await self.turn("callado")
        self.assertTrue(events[-1]["response"])

    async def test_a_turn_with_nobody_to_ask_only_reads(self) -> None:
        events, seen = await self.turn(extra={"detached": True})
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(seen[0][seen[0].index("--mode") + 1], "plan")
        self.assertNotIn("--dangerously-skip-permissions", seen[0])
        self.assertNotIn("--input-format", seen[0])


if __name__ == "__main__":
    unittest.main()
