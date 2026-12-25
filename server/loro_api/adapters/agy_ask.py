"""Antigravity asking the owner before it acts.

`agy -p` never asks: what it is not allowed to do, it refuses by itself and says nothing. Only `agy acp` asks. It is
the same engine with the same conversations, so its turn is told here in the words of `agy -p --output-format
stream-json`, and the adapter reads both alike."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from .. import __version__, i18n
from ..engines import terminate_process_tree
from ..stream_lines import read_line
from .acp import PROTOCOL_VERSION, _line, _permission_reply
from .approvals import Reply

CLOSE_SECONDS = 10  # what agy gets to write the conversation down once the turn is over
_NOTHING = b"{}"  # a message with nothing to tell: it still counts as agy being alive
# Loro's «auto» means «go on with the work»; whether to ask is what this turn is about, so agy's own «auto» (it decides
# what is safe) is not used.
_MODES = {"plan": "plan", "accept-edits": "accept-edits"}
_STATES = {"completed": "DONE", "failed": "FAILED"}


class AskingAgy:
    """One turn of `agy acp`."""

    def __init__(self, proc: asyncio.subprocess.Process, prompt: str, *, workdir: str, conversation: str | None,
                 model: str, effort: str | None, mode: str) -> None:
        assert proc.stdin is not None and proc.stdout is not None
        self.proc, self.stdin, self.stdout = proc, proc.stdin, proc.stdout
        self.prompt, self.workdir, self.model, self.effort = prompt, workdir, model, effort
        self.mode = _MODES.get(mode, "default")
        self.session = conversation or ""
        self.resuming = bool(conversation)
        self.text = ""
        self.working = False  # until the message is sent, any update is agy replaying the past
        self.over = False
        self.setup: list[tuple[str, dict[str, Any]]] = []  # what is left to set before the message goes
        self.told: dict[str, str] = {}  # state last told of each tool call
        self.replies: dict[str, Reply] = {}
        self._send(0, "initialize", {"protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {},
                                     "clientInfo": {"name": "loro", "version": __version__}})

    def _send(self, rpc_id: int, method: str, params: dict[str, Any]) -> None:
        self.stdin.write(_line({"id": rpc_id, "method": method, "params": params}))

    def reply(self, request_id: str) -> Reply:
        return self.replies.pop(request_id)

    async def read_line(self) -> bytes:
        """The next line, in the words of `agy -p`; empty when it is over."""
        if self.over:
            await self._close()
            return b""
        raw = await read_line(self.stdout)
        if not raw:
            return b""
        try:
            message = json.loads(raw)
        except ValueError:
            return _NOTHING
        event = self._told(message) if isinstance(message, dict) else None
        return json.dumps(event, ensure_ascii=False).encode() if event else _NOTHING

    async def _close(self) -> None:
        """It serves until its input closes; then it saves the conversation and leaves."""
        self.stdin.close()
        try:
            await asyncio.wait_for(self.proc.wait(), CLOSE_SECONDS)
        except TimeoutError:
            await terminate_process_tree(self.proc)

    def _result(self, status: str, error: str = "", usage: dict[str, Any] | None = None) -> dict[str, Any]:
        self.over = True
        used = usage or {}
        read, wrote = int(used.get("inputTokens") or 0), int(used.get("outputTokens") or 0)
        return {"event": "result", "result": {
            "conversation_id": self.session, "status": status, "response": self.text, "error": error,
            "usage": {"input_tokens": read, "output_tokens": wrote, "total_tokens": read + wrote,
                      "thinking_tokens": int(used.get("thoughtTokens") or 0),
                      "cache_read_input_tokens": int(used.get("cachedReadTokens") or 0)} if used else {}}}

    def _told(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method, rpc_id = message.get("method"), message.get("id")
        params = message.get("params") or {}
        if method == "session/update":
            return self._update(params.get("update") or {}) if self.working else None
        if method == "session/request_permission" and rpc_id is not None:
            return self._permission(rpc_id, params)
        if method:
            if rpc_id is not None:
                self.stdin.write(_line({"id": rpc_id, "error": {"code": -32601, "message": "Method not found"}}))
            return None
        if "error" in message and rpc_id != 4:  # 4 is the effort: without it the turn goes on with agy's own
            error = message.get("error") or {}
            return self._result("ERROR", str(error.get("message") or i18n.t("unknown error"))[:600])
        return self._answered(rpc_id, message.get("result") or {})

    def _answered(self, rpc_id: Any, result: dict[str, Any]) -> dict[str, Any] | None:
        if rpc_id == 0:
            where = {"cwd": self.workdir, "mcpServers": []}
            if not self.resuming:
                self._send(1, "session/new", where)
                return None
            abilities = (result.get("agentCapabilities") or {}).get("sessionCapabilities") or {}
            self._send(1, "session/resume" if abilities.get("resume") is not None else "session/load",
                       {"sessionId": self.session, **where})
            return None
        if rpc_id == 1:
            self.session = str(result.get("sessionId") or self.session)
            self.setup = [("session/set_mode", {"modeId": self.mode}), ("session/set_model", {"modelId": self.model})]
            if self.effort:
                self.setup.append(("session/set_config_option", {"configId": "thought_level", "value": self.effort}))
            self._next_setup()
            return {"event": "init", "conversation_id": self.session}
        if rpc_id in (3, 4):
            self._next_setup()
            return None
        if rpc_id == 2:
            self.text = self.text or i18n.t("The agent finished without writing an answer.")  # e.g. after a «no»
            return self._result("SUCCESS", usage=result.get("usage"))
        return None

    def _next_setup(self) -> None:
        """One thing at a time: the message goes when the mode and the model are the ones asked for, never before."""
        if self.setup:
            method, params = self.setup.pop(0)
            self._send(4 if method == "session/set_config_option" else 3, method, {"sessionId": self.session, **params})
            return
        self.working = True
        self._send(2, "session/prompt", {"sessionId": self.session, "prompt": [{"type": "text", "text": self.prompt}]})

    def _update(self, update: dict[str, Any]) -> dict[str, Any] | None:
        kind = update.get("sessionUpdate")
        if kind in ("agent_message_chunk", "agent_thought_chunk"):
            text = str((update.get("content") or {}).get("text") or "")
            if not text:
                return None
            if kind == "agent_message_chunk":
                self.text += text
            step = "agent_response" if kind == "agent_message_chunk" else "thinking"
            return {"event": "step_update", "step_update": {"step_type": step, "text_delta": text}}
        if kind not in ("tool_call", "tool_call_update"):
            return None
        call = str(update.get("toolCallId") or "")
        state = _STATES.get(str(update.get("status")), "ACTIVE")
        if self.told.get(call) == state:
            return None
        self.told[call] = state
        output = update.get("rawOutput")
        output = output if isinstance(output, dict) else {}
        return {"event": "step_update", "step_update": {
            "step_type": "tool", "state": state, "step_index": list(self.told).index(call),
            "tool_name": str(update.get("name") or ""), "tool_info": {
                "name": str(update.get("name") or ""), "parameters": update.get("rawInput") or update.get("args") or {},
                "output": str(output.get("output") or ""), "exit_code": output.get("exit_code")}}}

    def _permission(self, rpc_id: Any, params: dict[str, Any]) -> dict[str, Any] | None:
        call = params.get("toolCall") or {}
        reply = _permission_reply(rpc_id, list(params.get("options") or []))
        tool = str(call.get("name") or "tool")
        if tool == "ask_question":  # its questions are already on screen: they are answered with the next message
            self.stdin.write(_line({"id": rpc_id, "result": {"outcome": {"outcome": "cancelled"}}}))
            return None
        given = call.get("rawInput") or call.get("args") or {}
        request_id = uuid.uuid4().hex
        self.replies[request_id] = reply
        return {"event": "permission_request", "request_id": request_id, "tool_name": tool,
                "detail": str(given.get("CommandLine") or given.get("Path") or call.get("title") or "")}
