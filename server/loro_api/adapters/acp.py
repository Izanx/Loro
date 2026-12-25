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
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import __version__, i18n, project_secrets, system_limits
from ..config import ServerConfig
from ..engines import marked_environment, process_group_kwargs, terminate_process_tree
from ..stream_lines import LIMIT, read_line
from .acp_models import Offer, offer_of
from .acp_sessions import SessionStore, recap
from .approvals import Approvals, Reply
from .base import AgentCapabilities, AgentRunContext
from .cli import CliAgentAdapter, EngineManifest

__all__ = ["AcpAgentAdapter", "EngineManifest"]

PROTOCOL_VERSION = 1
LIST_SECONDS = 10  # an agent that takes longer to start gives its models with the first message
KEEP_SECONDS = 600
KEEP_FAILURE_SECONDS = 90
_TOOL_NAMES = {"read": "view_file", "edit": "replace_file_content", "execute": "run_command",
               "search": "grep_search", "fetch": "read_url_content"}
_STATES = {"completed": "DONE", "failed": "FAILED"}


def _line(message: dict[str, Any]) -> bytes:
    return (json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n").encode("utf-8")


def _permission_reply(rpc_id: Any, options: list[dict[str, Any]]) -> Reply:
    """The owner's yes or no in the agent's protocol, for that request."""
    def reply(approved: bool, _explanation: str) -> bytes:
        # A single yes or no from the owner: "once" first, so nothing is granted for good by accident.
        wanted = ("allow_once", "allow_always") if approved else ("reject_once", "reject_always")
        chosen = next((o for kind in wanted for o in options if o.get("kind") == kind), None)
        outcome = {"outcome": "selected", "optionId": chosen.get("optionId")} if chosen else {"outcome": "cancelled"}
        return _line({"id": rpc_id, "result": {"outcome": outcome}})
    return reply


class AcpAgentAdapter(CliAgentAdapter):
    capabilities = AgentCapabilities(supports_models=True, keeps_workdir=True, supports_interactive_permissions=True)

    def store(self) -> SessionStore:
        if self.data_dir is None:
            raise RuntimeError(i18n.t("The connector was not loaded from the data folder."))
        return SessionStore(self.data_dir / "acp_sessions" / self.engine_id)

    _offer: tuple[float, Offer] | None = None  # when the agent last said its models, and which
    _failed_at: float | None = None  # when it last could not say them: it is not asked again at each page load
    _asking: asyncio.Lock | None = None

    async def list_models(self, cfg: ServerConfig) -> list[dict[str, str]]:
        """The models the agent says it has, with its own names; none when it says nothing."""
        self._asking = self._asking or asyncio.Lock()
        async with self._asking:  # one question at a time: who waited takes the answer of the one before
            now = time.monotonic()
            old = self._offer is None or now - self._offer[0] > KEEP_SECONDS
            if old and (self._failed_at is None or now - self._failed_at > KEEP_FAILURE_SECONDS):
                binary = self.binary(cfg)
                if not binary:
                    return []
                try:
                    async with asyncio.timeout(LIST_SECONDS):
                        self._offer = (time.monotonic(), await self._ask_models(cfg, binary))
                    self._failed_at = None
                except (OSError, TimeoutError, ValueError):
                    self._failed_at = time.monotonic()  # the last list known, if any
        return self._offer[1].listed() if self._offer else []

    async def _ask_models(self, cfg: ServerConfig, binary: str) -> Offer:
        """Start a session only to read its models: nothing is sent to it, so no model answers."""
        folder = str(Path(cfg.default_workdir).expanduser().resolve())
        launch, environment = system_limits.wrap(
            self.command(binary, "", "", "plan"), folder, self.engine_id,
            {**project_secrets.environment(folder), **self.extra_environment(True)}, read_only=True)
        proc = await asyncio.create_subprocess_exec(
            *launch, cwd=folder, env=environment, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=4 * 1024 * 1024, **process_group_kwargs())
        try:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(_line({"id": 0, "method": "initialize", "params": {
                "protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {},
                "clientInfo": {"name": "loro", "version": __version__}}}))
            while raw := await read_line(proc.stdout):
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(message, dict) or message.get("method"):
                    continue
                if "error" in message:
                    raise ValueError("the agent did not open a session")
                if message.get("id") == 0:
                    proc.stdin.write(_line({"id": 1, "method": "session/new", "params": {"cwd": folder, "mcpServers": []}}))
                elif message.get("id") == 1:
                    return offer_of(message.get("result"))
            raise ValueError("the agent closed before opening a session")
        finally:
            if proc.returncode is None:
                await terminate_process_tree(proc)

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
            if ctx.runtime.get("cancel_requested"):  # Stop came in while the turn was being prepared (REV10-A6)
                yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                return
            runtime = ctx.runtime
            runtime.update(active_proc=None, active_stdin=None, pending_permission_id=None,
                           pending_permission_nonce=None, cancel_requested=False, running=True, conversation_id=cid,
                           prompt=prompt, status="Pensando…", text="", steps=[], checklist=[], questions=[],
                           subagents=[], artifacts=[])
            started = time.monotonic()
            proc: asyncio.subprocess.Process | None = None
            incoming: AsyncGenerator[tuple[str, Any]] | None = None
            response = ""
            steps: dict[str, tuple[int, dict[str, Any]]] = {}
            # Until the message is sent, any update is the agent replaying the past: it is not shown again.
            prompting = False
            abilities: dict[str, Any] = {}
            resuming = False
            named = model is not None  # chosen for this message; otherwise the session's, then the engine's own setting
            inherited = str((state.get("engine_models") or {}).get(self.engine_id) or
                            (state.get("model") if state.get("engine") == self.engine_id else "") or
                            (settings.default_model if settings else "") or "")
            chosen_model = (model if named else inherited) or "default"
            wanted_model = "" if chosen_model == "default" else str(chosen_model)
            waiting_prompt: tuple[str, str] | None = None  # (session, history) while the agent changes its model
            previous = list(record["messages"])

            def new_session() -> bytes:
                return _line({"id": 1, "method": "session/new", "params": {"cwd": folder, "mcpServers": []}})

            def send_prompt(session: str, history: str) -> bytes:
                record["session"] = session
                text = f"{ctx.system_wrapper}{history}{prompt}{file_suffix}"
                return _line({"id": 2, "method": "session/prompt", "params": {
                    "sessionId": session, "prompt": [{"type": "text", "text": text}]}})

            remembered = False

            async def remember() -> None:
                """Keep the exchange and leave this conversation as the open one."""
                nonlocal remembered
                remembered = True
                now = datetime.now(UTC).isoformat(timespec="seconds")
                answer = [{"role": "assistant", "text": response.strip(), "created_at": now}] if response.strip() else []
                record["messages"] = [*previous, {"role": "user", "text": prompt, "created_at": now}, *answer]
                store.save(record)
                if ctx.extra.get("detached"):
                    return
                async with ctx.state_lock:
                    current = ctx.load_state()
                    current["conversation_id"] = cid
                    current["turns"] = int(current.get("turns", 0)) + 1
                    ctx.save_state(current)

            yield {"type": "init", "conversation_id": cid, "model": wanted_model, "workdir": folder}
            try:
                if runtime.get("cancel_requested"):  # Stop came in while the conversation was being recorded
                    yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                    return
                marked, mark = marked_environment(
                    {**project_secrets.environment(folder), **self.extra_environment(ask or chosen_mode == "plan")})
                launch, environment = system_limits.wrap(
                    self.command(binary, "", wanted_model, chosen_mode), folder, self.engine_id, marked)
                proc = await asyncio.create_subprocess_exec(
                    *launch, cwd=folder, env=environment,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    limit=LIMIT, **process_group_kwargs(),
                )
                assert proc.stdin is not None and proc.stdout is not None
                approvals = Approvals(runtime)
                ctx.set_active_process(proc, self.engine_id, sweep=mark)
                runtime["active_stdin"] = proc.stdin
                proc.stdin.write(_line({"id": 0, "method": "initialize", "params": {
                    "protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {},
                    "clientInfo": {"name": "loro", "version": __version__}}}))
                silence = settings.timeout_seconds if settings else 900  # per message, not for the whole turn
                incoming = approvals.lines(proc.stdout, silence)
                async for what, raw in incoming:
                    if what == "ask":  # an answer that arrived, or the next request that was waiting for it
                        yield raw
                        continue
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
                        reply = _permission_reply(message["id"], list(params.get("options") or []))
                        if chosen_mode == "plan" or not ask:
                            proc.stdin.write(reply(chosen_mode != "plan", ""))
                        else:
                            shown = approvals.ask(request_id, _TOOL_NAMES.get(str(call.get("kind") or ""), "tool"),
                                                  title, i18n.t("Allow: {}", title[:80]), reply)
                            if shown is not None:
                                yield shown
                    elif method and "id" in message:
                        proc.stdin.write(_line({"id": message["id"],
                                                "error": {"code": -32601, "message": "Method not found"}}))
                    elif "error" in message and message.get("id") == 1 and resuming:
                        resuming = False  # the agent no longer has that session: start one and tell it the past
                        proc.stdin.write(new_session())
                    elif "error" in message and message.get("id") == 3:
                        yield {"type": "error", "message": i18n.t("{} could not use the model {}. Choose another one.",
                                                                  self.display_name, wanted_model)}
                        return
                    elif runtime.get("cancel_requested") and (message.get("id") == 2 or "error" in message):
                        break  # the agent's own way of ending after Stop: it is told below as cancelled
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
                        offer = offer_of(message.get("result"))
                        if wanted_model and not named and not offer.has(wanted_model):
                            wanted_model = ""  # not chosen for this message: the agent's own model does
                        # Back to the agent's own model: a resumed session keeps the one it was given before.
                        own = str(record.get("own_model") or (self._offer[1].current if self._offer else ""))
                        target = wanted_model or (own if resuming else "")
                        if offer.models and not resuming:
                            self._offer = (time.monotonic(), offer)
                            record["own_model"] = offer.current
                        if wanted_model and offer.models and not offer.has(wanted_model):
                            yield {"type": "error", "message": i18n.t("{} could not use the model {}. Choose another one.",
                                                                      self.display_name, wanted_model)}
                            return
                        waiting_prompt = ((str(record["session"]), "") if resuming else
                                          (str((message.get("result") or {}).get("sessionId") or ""), recap(previous)))
                        if target and target != offer.current and offer.has(target):
                            proc.stdin.write(_line({"id": 3, **offer.request(waiting_prompt[0], target)}))
                        else:
                            prompting = True
                            proc.stdin.write(send_prompt(*waiting_prompt))
                    elif message.get("id") == 3 and waiting_prompt:
                        prompting = True
                        proc.stdin.write(send_prompt(*waiting_prompt))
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
                if incoming is not None:
                    await incoming.aclose()
                if prompting and not remembered:  # it failed half way: what was asked and answered stays in the conversation
                    await remember()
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
