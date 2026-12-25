"""A Codex turn through its app-server, the only way it asks before acting (safe mode).

`codex exec` cannot ask: it runs with approvals off. Here the app-server's notifications are translated
into the same events `exec --json` writes, so the adapter reads both alike.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from .. import i18n
from .approvals import Approvals

_ITEM_TYPES = {
    "agentMessage": "agent_message", "reasoning": "reasoning", "commandExecution": "command_execution",
    "fileChange": "file_change", "mcpToolCall": "mcp_tool_call", "webSearch": "web_search",
    "collabAgentToolCall": "collab_tool_call", "plan": "todo_list", "subAgentActivity": "sub_agent_activity", "toolCall": "tool_call",
}
_USAGE = {"input_tokens": "inputTokens", "cached_input_tokens": "cachedInputTokens", "output_tokens": "outputTokens"}


def exec_item(item: dict[str, Any]) -> dict[str, Any] | None:
    """An app-server item shaped like the ones of `exec --json`; None for what Loro does not show."""
    kind = _ITEM_TYPES.get(str(item.get("type")))
    if kind is None:
        return None
    shaped = {**item, "type": kind}
    if kind == "reasoning":
        shaped["text"] = "\n".join(str(part) for part in item.get("summary") or item.get("content") or [])
    elif kind == "command_execution":
        shaped["aggregated_output"] = item.get("aggregatedOutput") or ""
        shaped["exit_code"] = item.get("exitCode")
    elif kind == "todo_list":
        shaped["text"] = item.get("text") or ""
    elif kind == "collab_tool_call":
        shaped["receiver_thread_ids"] = item.get("receiverThreadIds") or item.get("receiver_thread_ids") or []
        shaped["agents_states"] = item.get("agentsStates") or item.get("agents_states") or {}
    elif kind == "sub_agent_activity":
        shaped["agent_thread_id"] = item.get("agentThreadId") or item.get("agent_thread_id") or ""
        shaped["agent_path"] = item.get("agentPath") or item.get("agent_path") or ""
    if item.get("status") == "declined":
        shaped["status"] = "failed"
    return shaped


def _reply(message_id: Any) -> Any:
    def encode(approved: bool, explanation: str = "") -> bytes:  # the app-server's answer carries no text
        return (json.dumps({"id": message_id, "result": {"decision": "accept" if approved else "decline"}})
                + "\n").encode()
    return encode


async def turn_events(
    proc: asyncio.subprocess.Process, approvals: Approvals, silence_seconds: float, *,
    thread: dict[str, Any], turn: dict[str, Any], resume: str = "",
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """`("event", exec-shaped event)` and `("ask", permission request)` until the turn ends."""
    assert proc.stdin is not None and proc.stdout is not None
    stdin = proc.stdin

    async def send(message: dict[str, Any]) -> None:
        stdin.write((json.dumps(message) + "\n").encode())
        await stdin.drain()

    usage = dict.fromkeys(_USAGE, 0)
    changes: dict[str, list[str]] = {}  # item -> the files it wants to change, to name them when asking
    mcp_calls: dict[str, dict[str, Any]] = {}  # item -> its MCP call, to show the progress Codex 0.180 sends
    await send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "loro", "version": "1.0"}}})
    async for tag, payload in approvals.lines(proc.stdout, silence_seconds):
        if tag == "ask":
            yield "ask", payload
            continue
        try:
            message = json.loads(payload)
        except ValueError:
            continue
        method, params = message.get("method"), message.get("params") or {}
        if method is None:  # an answer to one of our three requests
            if message.get("error"):
                yield "event", {"type": "turn.failed", "error": {"message": str(message["error"].get("message") or "")}}
                return
            if message.get("id") == 1:
                await send({"method": "initialized"})
                await send({"id": 2, "method": "thread/resume" if resume else "thread/start",
                            "params": {**thread, **({"threadId": resume} if resume else {})}})
            elif message.get("id") == 2:
                thread_id = str(((message.get("result") or {}).get("thread") or {}).get("id") or resume)
                yield "event", {"type": "thread.started", "thread_id": thread_id}
                await send({"id": 3, "method": "turn/start", "params": {**turn, "threadId": thread_id}})
        elif "id" in message:  # the app-server asks us
            request_id = f"codex-{message['id']}"
            if method == "item/commandExecution/requestApproval":
                event = approvals.ask(request_id, "run_command", str(params.get("command") or params.get("reason") or ""),
                                      i18n.t("Allow running a command"), _reply(message["id"]))
            elif method == "item/fileChange/requestApproval":
                files = ", ".join(changes.get(str(params.get("itemId")), []))
                event = approvals.ask(request_id, "edit_file", files or str(params.get("reason") or ""),
                                      i18n.t("Allow changing files"), _reply(message["id"]))
            else:
                await send({"id": message["id"], "error": {"code": -32601, "message": "Not supported by Loro"}})
                continue
            if event is not None:
                yield "ask", event
        elif method in ("item/started", "item/completed"):
            item = params.get("item") or {}
            if item.get("type") == "fileChange":
                changes[str(item.get("id"))] = [str(c.get("path")) for c in item.get("changes") or [] if c.get("path")]
            shaped = exec_item(item)
            if shaped is not None and shaped["type"] == "mcp_tool_call":
                mcp_calls[str(item.get("id"))] = shaped
            if shaped is not None:
                yield "event", {"type": method.replace("/", "."), "item": shaped}
        elif method == "item/mcpToolCall/progress":  # Codex 0.180: a long MCP task tells how it goes
            call = mcp_calls.get(str(params.get("itemId")))
            if call is not None and params.get("message"):
                yield "event", {"type": "item.updated", "item": {**call, "progress": str(params["message"])}}
        elif method == "thread/tokenUsage/updated":
            reported = params.get("tokenUsage") or {}
            last = reported.get("last") or {}
            for key, source in _USAGE.items():
                usage[key] += int(last.get(source) or 0)
            usage["context_tokens"] = int(last.get("inputTokens") or 0) + int(last.get("outputTokens") or 0)
            usage["context_window"] = int(reported.get("modelContextWindow") or 0)
        elif method == "error" and not params.get("willRetry"):
            yield "event", {"type": "error", "message": str((params.get("error") or {}).get("message") or "")}
        elif method == "turn/completed":
            outcome = params.get("turn") or {}
            if outcome.get("status") == "completed":
                yield "event", {"type": "turn.completed", "usage": usage}
            else:
                error = (outcome.get("error") or {}).get("message") or ""
                yield "event", {"type": "turn.failed", "error": {"message": str(error)}}
            return
