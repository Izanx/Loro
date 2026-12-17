"""Connector for any agent that speaks the Agent Client Protocol (ACP): JSON-RPC, one message per line.

Subclass `AcpAgentAdapter`, set `manifest`, return the command that starts the agent in ACP mode and expose
it as `ADAPTER`. Protocol: https://agentclientprotocol.com. See `docs/conectores/`.

A conversation continues across messages: the agent resumes its session when it can, and otherwise receives what
was said before. Not offered to the agent: file or terminal access through Loro, nor MCP servers.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import __version__, i18n, project_secrets
from ..config import ServerConfig
from ..engines import process_group_kwargs, terminate_process_tree
from .acp_sessions import SessionStore, recap
from .base import AgentCapabilities, AgentRunContext
from .cli import CliAgentAdapter, EngineManifest

__all__ = ["AcpAgentAdapter", "EngineManifest"]

PROTOCOL_VERSION = 1
_TOOL_NAMES = {"read": "view_file", "edit": "replace_file_content", "execute": "run_command",
               "search": "grep_search", "fetch": "read_url_content"}
_STATES = {"completed": "DONE", "failed": "FAILED"}


def _line(message: dict[str, Any]) -> bytes:
    return (json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n").encode("utf-8")


class _Permissions:
    """What the server writes a decision into (`active_stdin`), translated to the agent's protocol."""

    def __init__(self, stdin: asyncio.StreamWriter) -> None:
        self._stdin = stdin
        self.waiting: dict[str, tuple[Any, list[dict[str, Any]]]] = {}

    def answer(self, request_id: str, approved: bool) -> None:
        if request_id not in self.waiting:
            return
        rpc_id, options = self.waiting.pop(request_id)
        # A single yes or no from the owner: "once" first, so nothing is granted for good by accident.
        wanted = ("allow_once", "allow_always") if approved else ("reject_once", "reject_always")
        chosen = next((o for kind in wanted for o in options if o.get("kind") == kind), None)
        outcome = {"outcome": "selected", "optionId": chosen.get("optionId")} if chosen else {"outcome": "cancelled"}
        self._stdin.write(_line({"id": rpc_id, "result": {"outcome": outcome}}))

    def write(self, data: bytes) -> None:
        message = json.loads(data)
        self.answer(str(message.get("request_id") or ""), bool(message.get("approved")))

    async def drain(self) -> None:
        await self._stdin.drain()


class AcpAgentAdapter(CliAgentAdapter):
    capabilities = AgentCapabilities(supports_models=False, keeps_workdir=True, supports_interactive_permissions=True)

    def store(self) -> SessionStore:
        if self.data_dir is None:
            raise RuntimeError(i18n.t("The connector was not loaded from the data folder."))
        return SessionStore(self.data_dir / "acp_sessions" / self.engine_id)

    def extra_environment(self, ask: bool) -> dict[str, str]:
        """For an agent with its own permission settings: make it ask when `ask` is true. Loro can only
        decide about what the agent asks; whatever it does on its own never reaches this client."""
        return {}

    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        record = self.store().get(conversation_id)
        return str(record["workdir"]) if record else None

    async def list_conversations(self, cfg: ServerConfig, limit: int = 30) -> list[dict[str, str]]:
        return [{"id": r["id"], "title": r["title"], "modified": r["modified"][:16].replace("T", " "),
                 "workdir": r["workdir"]} for r in self.store().all()[:limit]]

    async def read_messages(
        self, cfg: ServerConfig, conversation_id: str, download_registry: dict[str, Path], limit: int = 120,
    ) -> list[dict[str, Any]]:
        record = self.store().get(conversation_id)
        return list(record["messages"])[-limit:] if record else []

    def search_conversations(
        self, query: str, conversations: list[dict[str, Any]], limit: int = 30,
    ) -> list[dict[str, Any]]:
        wanted = query.casefold()
        store = self.store()
        return [c for c in conversations
                if wanted in str(c.get("title", "")).casefold()
                or any(wanted in str(m.get("text", "")).casefold()
                       for m in (store.get(str(c.get("id"))) or {}).get("messages", []))][:limit]

    async def delete_conversation(self, cfg: ServerConfig, conversation_id: str) -> dict[str, Any]:
        if not self.store().delete(conversation_id):
            raise RuntimeError(i18n.t("Conversation not found."))
        return {"ok": True, "deleted": conversation_id}

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        """How to start the agent speaking ACP, for example `[binary, "--acp"]`. The prompt goes by protocol."""
        raise NotImplementedError

    async def stream_prompt(
        self,
        ctx: AgentRunContext,
        prompt: str,
        model: str | None = None,
        mode: str | None = None,
        effort: str | None = None,
        workdir: str | None = None,
        conversation_id: str | None = None,
        file_paths: list[Path] | None = None,
        file_suffix: str = "",
    ) -> AsyncIterator[dict[str, Any]]:
        binary = self.binary(ctx.cfg)
        if not binary:
            yield {"type": "error", "message": i18n.t("{} is not installed on the server.", self.display_name)}
            return
        async with ctx.exec_lock:
            async with ctx.state_lock:
                state = ctx.load_state()
            store = self.store()
            wanted = conversation_id if conversation_id is not None else state.get("conversation_id")
            record = store.get(str(wanted or ""))
            # A conversation stays in its folder: agents only resume a session where it started.
            chosen = (record or {}).get("workdir") or workdir or state.get("workdir") or ctx.cfg.default_workdir
            folder = str(Path(chosen).expanduser().resolve())
            record = record or store.new(folder, prompt)
            cid = record["id"]
            chosen_mode = mode or state.get("mode") or "auto"
            settings = ctx.cfg.engines.get(self.engine_id)
            ask = bool(state.get("safe_mode")) or (settings.permission if settings else "ask") != "auto"
            runtime = ctx.runtime
            runtime.update(active_proc=None, active_stdin=None, pending_permission_id=None,
                           pending_permission_nonce=None, cancel_requested=False, running=True, conversation_id=cid,
                           prompt=prompt, status="Pensando…", text="", steps=[], checklist=[], questions=[],
                           subagents=[], artifacts=[])
            started = time.monotonic()
            proc: asyncio.subprocess.Process | None = None
            response = ""
            steps: dict[str, tuple[int, dict[str, Any]]] = {}
            # Until the message is sent, any update is the agent replaying the past: it is not shown again.
            prompting = False
            abilities: dict[str, Any] = {}
            resuming = False
            previous = list(record["messages"])

            def new_session() -> bytes:
                return _line({"id": 1, "method": "session/new", "params": {"cwd": folder, "mcpServers": []}})

            def send_prompt(session: str, history: str) -> bytes:
                record["session"] = session
                text = f"{ctx.system_wrapper}{history}{prompt}{file_suffix}"
                return _line({"id": 2, "method": "session/prompt", "params": {
                    "sessionId": session, "prompt": [{"type": "text", "text": text}]}})

            async def remember() -> None:
                """Keep the exchange and leave this conversation as the open one."""
                now = datetime.now(UTC).isoformat(timespec="seconds")
                record["messages"] = [*previous, {"role": "user", "text": prompt, "created_at": now},
                                      {"role": "assistant", "text": response.strip(), "created_at": now}]
                store.save(record)
                if ctx.extra.get("detached"):
                    return
                async with ctx.state_lock:
                    current = ctx.load_state()
                    current["conversation_id"] = cid
                    current["turns"] = int(current.get("turns", 0)) + 1
                    ctx.save_state(current)

            yield {"type": "init", "conversation_id": cid, "model": "", "workdir": folder}
            try:
                proc = await asyncio.create_subprocess_exec(
                    *self.command(binary, "", model or "", chosen_mode), cwd=folder,
                    env={**project_secrets.environment(folder),
                         **self.extra_environment(ask or chosen_mode == "plan")},
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    limit=4 * 1024 * 1024, **process_group_kwargs(),
                )
                assert proc.stdin is not None and proc.stdout is not None
                permissions = _Permissions(proc.stdin)
                ctx.set_active_process(proc, self.engine_id)
                runtime["active_stdin"] = permissions
                proc.stdin.write(_line({"id": 0, "method": "initialize", "params": {
                    "protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {},
                    "clientInfo": {"name": "loro", "version": __version__}}}))
                silence = settings.timeout_seconds if settings else 900  # per message, not for the whole turn
                while raw := await asyncio.wait_for(proc.stdout.readline(), silence):
                    try:
                        message = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(message, dict):
                        continue
                    method = message.get("method")
                    params = message.get("params") or {}
                    if method == "session/update" and prompting:
                        update = params.get("update") or {}
                        kind = update.get("sessionUpdate")
                        if kind == "agent_message_chunk":
                            text = str((update.get("content") or {}).get("text") or "")
                            if text:
                                response += text
                                runtime.update(text=response, status="")
                                yield {"type": "delta", "text": text}
                        elif kind in ("tool_call", "tool_call_update"):
                            yield _tool_event(update, steps, runtime)
                        elif kind == "plan":
                            checklist = [{"title": str(e.get("content") or ""), "status": str(e.get("status") or "pending")}
                                         for e in update.get("entries") or [] if isinstance(e, dict)]
                            runtime["checklist"] = checklist
                            yield {"type": "checklist", "steps": checklist}
                    elif method == "session/update":
                        continue
                    elif method == "session/request_permission" and "id" in message:
                        request_id = uuid.uuid4().hex
                        call = params.get("toolCall") or {}
                        known = steps.get(str(call.get("toolCallId") or ""), (0, {}))[1]
                        title = str(call.get("title") or known.get("detail") or i18n.t("an action"))
                        permissions.waiting[request_id] = (message["id"], list(params.get("options") or []))
                        if chosen_mode == "plan" or not ask:
                            permissions.answer(request_id, chosen_mode != "plan")
                        else:
                            nonce = uuid.uuid4().hex
                            runtime.update(status=i18n.t("Waiting for approval…"), pending_permission_id=request_id,
                                           pending_permission_nonce=nonce)
                            yield {"type": "permission_request", "request_id": request_id, "request_nonce": nonce,
                                   "tool_name": _TOOL_NAMES.get(str(call.get("kind") or ""), "tool"),
                                   "detail": title[:300], "title": i18n.t("Allow: {}", title[:80])}
                    elif method and "id" in message:
                        proc.stdin.write(_line({"id": message["id"],
                                                "error": {"code": -32601, "message": "Method not found"}}))
                    elif "error" in message and message.get("id") == 1 and resuming:
                        resuming = False  # the agent no longer has that session: start one and tell it the past
                        proc.stdin.write(new_session())
                    elif "error" in message:
                        detail = str((message.get("error") or {}).get("message") or i18n.t("unknown error"))
                        yield {"type": "error", "message": f"{self.display_name}: {detail[:200]}"}
                        return
                    elif message.get("id") == 0:
                        if (message.get("result") or {}).get("protocolVersion") != PROTOCOL_VERSION:
                            yield {"type": "error", "message": i18n.t("{} speaks another ACP version.", self.display_name)}
                            return
                        abilities = (message.get("result") or {}).get("agentCapabilities") or {}
                        session = str(record.get("session") or "")
                        can_resume = (abilities.get("sessionCapabilities") or {}).get("resume") is not None
                        method_name = "session/resume" if can_resume else "session/load" if abilities.get("loadSession") else ""
                        if session and method_name:
                            resuming = True
                            proc.stdin.write(_line({"id": 1, "method": method_name, "params": {
                                "sessionId": session, "cwd": folder, "mcpServers": []}}))
                        else:
                            proc.stdin.write(new_session())
                    elif message.get("id") == 1:
                        prompting = True
                        if resuming:
                            proc.stdin.write(send_prompt(str(record["session"]), ""))
                        else:
                            session = str((message.get("result") or {}).get("sessionId") or "")
                            proc.stdin.write(send_prompt(session, recap(previous)))
                    elif message.get("id") == 2:
                        if not response.strip():  # e.g. it stopped after a refused permission
                            response = i18n.t("The agent finished without writing an answer.")
                            yield {"type": "delta", "text": response}
                        await remember()
                        if (message.get("result") or {}).get("stopReason") == "cancelled":
                            yield {"type": "cancelled", "response": response}
                        else:
                            yield {"type": "done", "conversation_id": cid, "response": response.strip(),
                                   "attachments": [], "duration_seconds": round(time.monotonic() - started, 1)}
                        return
                if runtime.get("cancel_requested"):
                    await remember()
                    yield {"type": "cancelled", "response": response}
                else:
                    yield {"type": "error", "message": i18n.t("{} closed without finishing the answer.", self.display_name)}
            except TimeoutError:
                yield {"type": "error", "message": i18n.t("{} exceeded the time limit.", self.display_name)}
            except (OSError, ValueError):
                yield {"type": "error", "message": i18n.t("Could not talk to {}.", self.display_name)}
            finally:
                if proc is not None and proc.returncode is None:
                    await terminate_process_tree(proc)
                runtime.update(running=False, active_proc=None, active_stdin=None, status="",
                               pending_permission_id=None, pending_permission_nonce=None)


def _tool_event(
    update: dict[str, Any], steps: dict[str, tuple[int, dict[str, Any]]], runtime: dict[str, Any],
) -> dict[str, Any]:
    """One activity step per tool call; later updates only carry what changed."""
    call_id = str(update.get("toolCallId") or "")
    index, step = steps.get(call_id) or (len(steps), {"kind": "tool", "tool_name": "tool", "detail": "",
                                                      "step_state": "RUNNING", "paths": []})
    if update.get("kind"):
        step["tool_name"] = _TOOL_NAMES.get(str(update["kind"]), str(update["kind"]))
    if update.get("title"):
        step["detail"] = str(update["title"])[:220]
    if update.get("status"):
        step["step_state"] = _STATES.get(str(update["status"]), "RUNNING")
    if update.get("locations"):
        step["paths"] = [str(item["path"]) for item in update["locations"] if isinstance(item, dict) and item.get("path")]
    steps[call_id] = (index, step)
    runtime["steps"] = [item for _, item in sorted(steps.values(), key=lambda pair: pair[0])]
    event = {"type": "status", "state": "tool", "step_index": index, "tool_name": step["tool_name"],
             "detail": step["detail"], "step_state": step["step_state"]}
    if step["paths"]:
        event["paths"] = step["paths"]
    return event
