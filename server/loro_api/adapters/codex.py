"""Run OpenAI Codex CLI and translate its JSONL output into Loro events."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from .. import i18n, project_secrets, system_limits
from ..config import ServerConfig, env_value, get_default_data_dir
from ..engine_paths import find_program
from ..engines import (
    extract_send_files,
    generate_smart_title,
    marked_environment,
    process_group_kwargs,
    read_run_lines,
    terminate_process_tree,
)
from ..mcp_grants import ENGINE_TOOL_WAIT_SECONDS, McpGrants
from ..stream_lines import LIMIT, read_line
from ..subagents import SubagentTracker
from .approvals import Approvals
from .base import AgentCapabilities, AgentRunContext, strip_wrapper
from .codex_app import turn_events
from .codex_changes import CodexChanges, read_rollout_patches
from .codex_subagents import subagent_events
from .stoppable import unless_stopped
from .usage import expire_elapsed_windows, quota_item, window_label

DEFAULT_MODEL = "default"
REASONING_EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
APP_SERVER_ERRORS = (OSError, RuntimeError, TimeoutError, ValueError)
AppServerRequest = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


def resolve_codex_bin(cfg: ServerConfig) -> str | None:
    configured = cfg.engine("codex").bin or env_value("LORO_CODEX_BIN")
    if configured:
        found = shutil.which(str(Path(configured).expanduser()))
        return str(Path(found).resolve()) if found else None
    return detect_codex_bin()


def detect_codex_bin() -> str | None:
    """Look for Codex in PATH and the usual install locations, ignoring the configured path."""
    return (
        find_program("codex")
        or shutil.which("/opt/homebrew/bin/codex")
        or shutil.which("/usr/local/bin/codex")
        or shutil.which(str(Path.home() / ".local/bin/codex"))
    )


def _json_object(line: bytes | str) -> dict[str, Any]:
    try:
        value = json.loads(line)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


@asynccontextmanager
async def _app_server(binary: str, workdir: str) -> AsyncIterator[AppServerRequest]:
    """Open a Codex app-server connection over stdio."""
    proc = await asyncio.create_subprocess_exec(
        binary,
        "app-server",
        "--listen",
        "stdio://",
        cwd=workdir,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=4 * 1024 * 1024,
        **process_group_kwargs(),
    )

    async def send(message: dict[str, Any]) -> None:
        assert proc.stdin is not None
        proc.stdin.write(json.dumps(message).encode() + b"\n")
        await proc.stdin.drain()

    request_id = 0

    async def request(method: str, params: dict[str, Any]) -> dict[str, Any]:
        nonlocal request_id
        request_id += 1
        await send({"id": request_id, "method": method, "params": params})
        assert proc.stdout is not None
        while line := await read_line(proc.stdout):
            reply = _json_object(line)
            if reply.get("id") == request_id:
                result = reply.get("result")
                if isinstance(result, dict):
                    return result
                break
        raise RuntimeError(f"Codex app-server could not answer {method}")

    try:
        async with asyncio.timeout(6):
            await request("initialize", {"clientInfo": {"name": "loro", "version": "1.0"}})
            await send({"method": "initialized"})
            yield request
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        await terminate_process_tree(proc)


async def _compact_thread(binary: str, workdir: str, thread_id: str) -> None:
    """Ask Codex to summarise a conversation (`thread/compact/start`) and wait until its turn ends."""
    proc = await asyncio.create_subprocess_exec(
        binary, "app-server", "--listen", "stdio://", cwd=workdir,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        limit=4 * 1024 * 1024, **process_group_kwargs(),
    )

    async def send(message: dict[str, Any]) -> None:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(json.dumps(message).encode() + b"\n")
        await proc.stdin.drain()

    async def reply(request_id: int) -> dict[str, Any]:
        assert proc.stdout is not None
        while line := await read_line(proc.stdout):
            message = _json_object(line)
            if message.get("id") == request_id:
                if message.get("error"):
                    raise RuntimeError(str(_as_error(message["error"])))
                return message
        raise RuntimeError(i18n.t("Codex could not compact the conversation."))

    try:
        async with asyncio.timeout(300):
            await send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "loro", "version": "1.0"}}})
            await reply(1)
            await send({"method": "initialized"})
            await send({"id": 2, "method": "thread/resume", "params": {"threadId": thread_id, "cwd": workdir}})
            await reply(2)
            await send({"id": 3, "method": "thread/compact/start", "params": {"threadId": thread_id}})
            await reply(3)
            assert proc.stdout is not None
            while line := await read_line(proc.stdout):
                if _json_object(line).get("method") == "turn/completed":
                    return
            raise RuntimeError(i18n.t("Codex could not compact the conversation."))
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        await terminate_process_tree(proc)


def _as_error(error: Any) -> Any:
    return error.get("message") if isinstance(error, dict) and error.get("message") else error


async def _model_catalog(binary: str, workdir: str) -> list[dict[str, Any]]:
    async with _app_server(binary, workdir) as request:
        catalog: list[dict[str, Any]] = []
        cursor = None
        while True:
            result = await request("model/list", {"limit": 100, "cursor": cursor})
            catalog.extend(item for item in result.get("data", []) if isinstance(item, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                break
        # Which one «default» is: the owner's own in Codex's settings, or else the one Codex recommends.
        try:
            chosen = str(((await request("config/read", {"includeLayers": False})).get("config") or {}).get("model") or "")
        except (RuntimeError, TimeoutError):  # an older Codex without that request, or slow: the list read is still good
            chosen = ""
        for item in catalog:
            item["loroDefault"] = item.get("model") == chosen if chosen else bool(item.get("isDefault"))
        return catalog



def codex_usage_totals(usage: dict[str, Any]) -> tuple[int, int]:
    """(new tokens, processed tokens) of a Codex turn.

    Codex reports `input_tokens` INCLUDING the cached part (`cached_input_tokens`), so what was really
    new is input minus cached plus output, and everything processed is input plus output.
    """
    inp = int(usage.get("input_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    cached = min(inp, int(usage.get("cached_input_tokens") or usage.get("cache_read_input_tokens") or 0))
    return inp - cached + out, inp + out

def _rate_limit_quotas(limits: Any, logged_at: str = "") -> list[dict[str, Any]]:
    """Convert Codex `primary`/`secondary` windows (camelCase RPC or snake_case log) to quotas."""
    if not isinstance(limits, dict):
        return []
    quotas = []
    for key in ("primary", "secondary"):
        window = limits.get(key)
        if not isinstance(window, dict):
            continue
        used = window.get("usedPercent", window.get("used_percent"))
        if not isinstance(used, (int, float)):
            continue
        minutes = window.get("windowDurationMins", window.get("window_minutes"))
        resets_at = window.get("resetsAt", window.get("resets_at"))
        delay = window.get("resets_in_seconds")
        if resets_at is None and isinstance(delay, (int, float)) and logged_at:
            try:
                resets_at = datetime.fromisoformat(logged_at.replace("Z", "+00:00")).timestamp() + delay
            except ValueError:
                resets_at = None
        quotas.append(quota_item("Codex", window_label(minutes), used, resets_at))
    return quotas


def _latest_rollout_quotas() -> list[dict[str, Any]]:
    sessions = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    rollouts = sorted(sessions.glob("*/*/*/rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for rollout in rollouts[:5]:
        try:
            lines = rollout.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            entry = _json_object(line)
            payload = entry.get("payload") or {}
            quotas = _rate_limit_quotas(payload.get("rate_limits"), entry.get("timestamp") or "")
            if quotas:
                return quotas
    return []


def _iso_timestamp(timestamp: int | None) -> str:
    return datetime.fromtimestamp(timestamp, UTC).isoformat() if timestamp is not None else ""


def _thread_session(thread: dict[str, Any]) -> dict[str, Any]:
    preview = strip_wrapper(thread.get("preview") or "")
    title = thread.get("name") or (
        generate_smart_title(preview) if preview else i18n.t("Codex conversation")
    )
    return {
        "id": str(UUID(thread["id"])),
        "title": title,
        "workdir": thread["cwd"],
        "updated_at": _iso_timestamp(thread.get("updatedAt")),
        "external": True,
        "messages": [],
    }


def _turn_messages(turn: dict[str, Any]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for item in turn.get("items", []):
        if item["type"] == "userMessage":
            role = "user"
            text = strip_wrapper("\n".join(
                part["text"] for part in item["content"] if part["type"] == "text"
            ))
        elif item["type"] == "agentMessage":
            role = "assistant"
            text = item["text"]
        else:
            continue
        if text:
            started = _iso_timestamp(turn.get("startedAt"))
            finished = _iso_timestamp(turn.get("completedAt") or turn.get("updatedAt")) or started
            message = {"role": role, "text": text, "created_at": finished if role == "assistant" else started}
            if role == "assistant":
                message["started_at"] = started  # lets clients show how long the turn took
                if messages and messages[-1]["role"] == "assistant":
                    # Codex writes a text item per step of the turn; show them as one answer, like Claude.
                    messages[-1]["text"] += "\n\n" + text
                    continue
            messages.append(message)
    return messages


def _rollout_context(conversation_id: str, home: Path | None = None) -> dict[str, int]:
    """Size of the last request and of the model's window, from the session file Codex keeps."""
    root = (home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")) / "sessions"
    for path in root.glob(f"*/*/*/rollout-*{conversation_id}.jsonl"):
        try:
            with path.open("rb") as handle:
                handle.seek(max(0, path.stat().st_size - 200_000))
                lines = handle.read().splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            info = (_json_object(line).get("payload") or {}).get("info") if b"token_count" in line else None
            if isinstance(info, dict):
                last = info.get("last_token_usage") or {}
                return {"context_tokens": int(last.get("input_tokens") or 0) + int(last.get("output_tokens") or 0),
                        "context_window": int(info.get("model_context_window") or 0)}
    return {}


async def _exec_events(stream: asyncio.StreamReader, silence_seconds: float) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """The events of `codex exec --json`, tagged like those of the app-server."""
    async for line in read_run_lines(stream, silence_seconds):
        yield "event", _json_object(line)


def _plan_steps(item: dict[str, Any]) -> list[dict[str, str]]:
    """Codex's plan (`todo_list`) as the checklist the clients show."""
    if item.get("type") != "todo_list":
        return []
    return [
        {"title": str(entry.get("text") or ""), "status": "done" if entry.get("completed") else "pending"}
        for entry in item.get("items") or []
        if isinstance(entry, dict) and entry.get("text")
    ]


# Codex 0.180 wraps these tools in a `tool_call` item and also sends their richer item (`exec` → `command_execution`).
_TOOL_CALLS_WITH_ITEM = frozenset({"exec"})


def _status_event(kind: str, item: dict[str, Any]) -> dict[str, Any] | None:
    item_type = item.get("type")
    if item_type == "reasoning":
        return {"type": "status", "state": "thinking", "detail": item.get("text") or ""}
    if item_type == "command_execution":
        tool, detail = "run_command", item.get("command", "")
    elif item_type == "file_change":
        tool = "edit_file"
        detail = ", ".join(
            change["path"] for change in item.get("changes", []) if change.get("path")
        )
    elif item_type == "mcp_tool_call":
        tool, detail = (
            "call_mcp_tool",
            " / ".join(filter(None, (item.get("server"), item.get("tool")))),
        )
        if item.get("progress") and kind != "item.completed":  # Codex 0.180: how a long MCP task goes
            detail = f"{detail} · {item['progress']}"
    elif item_type == "web_search":
        tool, detail = "search_web", item.get("query", "")
    elif item_type == "collab_tool_call":  # Codex's subagents
        tool, detail = str(item.get("tool") or "spawn_agent"), str(item.get("prompt") or "")
    elif item_type == "todo_list":
        tool, detail = "update_plan", ""
    elif item_type == "tool_call":  # Codex 0.180: a built-in tool, only its name (never its input)
        if item.get("tool") in _TOOL_CALLS_WITH_ITEM:
            return None  # its `command_execution` comes too, with the command and the output: one step, not two
        tool, detail = str(item.get("tool") or "tool"), ""
    else:
        return None
    phase = "DONE" if kind == "item.completed" else "RUNNING"
    event = {
        "type": "status",
        "state": "tool",
        "tool_name": tool,
        "detail": detail[:220],
        "step_state": "FAILED" if item.get("status") == "failed" else phase,
    }
    if item_type == "command_execution":
        event["command"] = detail
        event["output"] = (item.get("aggregated_output") or "")[-8000:]
        if item.get("exit_code") is not None:
            event["exit_code"] = item["exit_code"]
    elif item_type == "file_change":
        event["paths"] = [
            change["path"] for change in item.get("changes", []) if change.get("path")
        ]
    return event


class CodexAdapter:
    engine_id = "codex"
    display_name = "Codex CLI"
    capabilities = AgentCapabilities(native_search=True, keeps_workdir=True, supports_diff_revert=True, supports_quotas=True,
                                     supports_interactive_permissions=True, read_only_mode=True, supports_subagents=True)

    def __init__(self, data_dir: Path | None = None) -> None:
        self.sessions_dir = (data_dir or get_default_data_dir()) / "codex-sessions"

    def is_available(self, cfg: ServerConfig) -> bool:
        return resolve_codex_bin(cfg) is not None

    def _session_path(self, conversation_id: str) -> Path:
        return self.sessions_dir / f"{UUID(conversation_id)}.json"

    def _read_session(self, conversation_id: str) -> dict[str, Any]:
        try:
            session: dict[str, Any] = json.loads(
                self._session_path(conversation_id).read_text(encoding="utf-8")
            )
            return session if isinstance(session, dict) else {}
        except (OSError, ValueError):
            return {}

    async def _resolve_session(self, cfg: ServerConfig, conversation_id: str) -> dict[str, Any]:
        session = self._read_session(conversation_id)
        if session:
            return {} if session.get("hidden") else session
        binary = resolve_codex_bin(cfg)
        if not binary:
            return {}
        try:
            thread_id = str(UUID(conversation_id))
            async with _app_server(binary, cfg.default_workdir) as request:
                result = await request("thread/read", {"threadId": thread_id})
                return _thread_session(result["thread"])
        except (*APP_SERVER_ERRORS, KeyError):
            return {}

    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        project = (await self._resolve_session(cfg, conversation_id)).get("workdir")
        return project if isinstance(project, str) else None

    def _save_session(self, session: dict[str, Any]) -> None:
        self.sessions_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self._session_path(session["id"])
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.sessions_dir, delete=False
        ) as file:
            temp = Path(file.name)
            try:
                json.dump(session, file, ensure_ascii=False)
                file.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)

    async def list_conversations(
        self,
        cfg: ServerConfig,
        limit: int = 30,
        query: str = "",
        custom_titles: dict[str, str] | None = None,
    ) -> list[dict[str, str]]:
        local = await asyncio.to_thread(self._local_sessions)
        titles = custom_titles or {}
        query = query.casefold()

        def matches(session: dict[str, Any]) -> bool:
            if not query:
                return True
            title = titles.get(session["id"]) or session["title"]
            return bool(self._search_snippet(query, {**session, "title": title}))

        sessions = {
            cid: session
            for cid, session in local.items()
            if not session.get("hidden") and matches(session)
        }
        binary = resolve_codex_bin(cfg)
        if binary:
            try:
                async with _app_server(binary, cfg.default_workdir) as request:
                    cursor = None
                    visible = 0
                    while visible < limit:
                        result = await request(
                            "thread/list",
                            {
                                "limit": 100 if query else limit,
                                "cursor": cursor,
                                "sortKey": "updated_at",
                                "modelProviders": [],
                                "sourceKinds": ["cli", "vscode", "exec", "appServer"],
                            },
                        )
                        for thread in result["data"]:
                            try:
                                native = _thread_session(thread)
                            except (KeyError, ValueError):
                                continue
                            cid = native["id"]
                            saved = local.get(cid, {})
                            if saved.get("hidden"):
                                continue
                            if saved and not saved.get("external"):
                                native["title"] = saved["title"]
                            if saved:
                                native["messages"] = saved["messages"]
                                native["updated_at"] = max(
                                    native["updated_at"], saved["updated_at"]
                                )
                            if not matches(native):
                                continue
                            visible += 1
                            sessions[cid] = native
                        cursor = result.get("nextCursor")
                        if not cursor:
                            break
            except (*APP_SERVER_ERRORS, KeyError):
                pass
        recent = sorted(sessions.values(), key=lambda session: session["updated_at"], reverse=True)
        return [
            {
                "id": session["id"],
                "title": session["title"],
                "workdir": session["workdir"],
                "modified": session["updated_at"],
            }
            for session in recent[:limit]
        ]

    def _local_sessions(self) -> dict[str, dict[str, Any]]:
        return {
            path.stem: session
            for path in self.sessions_dir.glob("*.json")
            if (session := self._read_session(path.stem))
        }

    async def read_messages(
        self,
        cfg: ServerConfig,
        conversation_id: str,
        download_registry: dict[str, Path],
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        session = self._read_session(conversation_id)
        if session.get("hidden"):
            return []
        cached: list[dict[str, Any]] = session.get("messages", [])
        binary = resolve_codex_bin(cfg)
        if not binary or (session and not session.get("external")):
            return cached[-limit:]
        try:
            thread_id = str(UUID(conversation_id))
            async with _app_server(binary, cfg.default_workdir) as request:
                try:
                    newest_turns = []
                    cursor = None
                    message_count = 0
                    while message_count < limit:
                        result = await request(
                            "thread/turns/list",
                            {
                                "threadId": thread_id,
                                "cursor": cursor,
                                "limit": min(limit, 30),
                                "itemsView": "full",
                            },
                        )
                        for turn in result["data"]:
                            messages = _turn_messages(turn)
                            newest_turns.append(messages)
                            message_count += len(messages)
                        cursor = result.get("nextCursor")
                        if not cursor:
                            break
                    return [message for turn in reversed(newest_turns) for message in turn][-limit:]
                except RuntimeError:
                    result = await request(
                        "thread/read", {"threadId": thread_id, "includeTurns": True}
                    )
                    return [
                        message
                        for turn in result["thread"]["turns"]
                        for message in _turn_messages(turn)
                    ][-limit:]
        except (*APP_SERVER_ERRORS, KeyError):
            return cached[-limit:]

    def search_conversations(
        self, query: str, conversations: list[dict[str, Any]], limit: int = 30
    ) -> list[dict[str, Any]]:
        query = query.casefold()
        matches = []
        for conversation in conversations:
            session = self._read_session(conversation["id"])
            snippet = self._search_snippet(query, {**session, "title": conversation["title"]})
            if snippet:
                matches.append({**conversation, "match_snippet": snippet})
        return matches[:limit]

    @staticmethod
    def _search_snippet(query: str, session: dict[str, Any]) -> str:
        for message in reversed(session.get("messages", [])):
            if query in message["text"].casefold():
                return str(message["text"])[:240]
        return i18n.t("Match in the title") if query in session["title"].casefold() else ""

    async def list_models(self, cfg: ServerConfig) -> list[dict[str, str]]:
        models = [{"id": DEFAULT_MODEL, "name": i18n.t("Codex default")}]
        binary = resolve_codex_bin(cfg)
        if not binary:
            return models
        try:
            catalog = await _model_catalog(binary, cfg.default_workdir)
        except (OSError, RuntimeError, TimeoutError, ValueError):
            return models
        for item in catalog:
            slug = item.get("model")
            if not isinstance(slug, str) or not slug or item.get("hidden"):
                continue
            name = item.get("displayName") or slug
            if item.get("loroDefault"):
                models[0]["name"] = f"{i18n.t('Codex default')} · {name}"
            efforts = [
                option["reasoningEffort"]
                for option in item.get("supportedReasoningEfforts", [])
                if option.get("reasoningEffort") in REASONING_EFFORTS
            ]
            if efforts:
                models.extend(
                    {"id": f"{slug}@{level}", "name": f"{name} ({level})"} for level in efforts
                )
            else:
                models.append({"id": slug, "name": name})
        return models

    async def get_usage(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        binary = resolve_codex_bin(cfg)
        if not binary:
            return []
        try:
            async with _app_server(binary, cfg.default_workdir) as request:
                result = await request("account/rateLimits/read", {})
            quotas = _rate_limit_quotas(result.get("rateLimits") or result)
            if quotas:
                return quotas
        except APP_SERVER_ERRORS:
            pass
        # Older Codex builds lack the RPC; every turn also logs its limits in the rollout.
        return expire_elapsed_windows(await asyncio.to_thread(_latest_rollout_quotas))

    async def compact_conversation(
        self, cfg: ServerConfig, conversation_id: str | None = None
    ) -> dict[str, Any]:
        binary = resolve_codex_bin(cfg)
        if not binary or not conversation_id:
            raise RuntimeError(i18n.t("There is no Codex conversation to compact yet."))
        try:
            await _compact_thread(binary, cfg.default_workdir, conversation_id)
        except (OSError, TimeoutError, RuntimeError) as exc:
            raise RuntimeError(i18n.t("Codex could not compact the conversation.")) from exc
        return {"ok": True, "output": i18n.t("Conversation compacted.")}

    async def delete_conversation(self, cfg: ServerConfig, conversation_id: str) -> dict[str, Any]:
        try:
            await asyncio.to_thread(self._save_session, {"id": conversation_id, "hidden": True})
        except (OSError, ValueError) as exc:
            raise RuntimeError(i18n.t("Could not remove the conversation from Loro.")) from exc
        return {"ok": True, "deleted": conversation_id}

    async def read_session_patches(self, cfg: ServerConfig, conversation_id: str) -> CodexChanges:
        binary = resolve_codex_bin(cfg)
        if not binary or self._read_session(conversation_id).get("hidden"):
            raise RuntimeError(i18n.t("The Codex conversation is not available."))
        try:
            thread_id = str(UUID(conversation_id))
            async with _app_server(binary, cfg.default_workdir) as request:
                params = {"threadId": thread_id}
                result = await request("thread/read", params)
                thread = result["thread"]
                workdir = thread["cwd"]
                rollout_path = thread.get("path")
                if rollout_path:
                    codex_home = Path(
                        os.environ.get("CODEX_HOME") or Path.home() / ".codex"
                    ).resolve()
                    rollout = Path(rollout_path).resolve()
                    allowed_roots = [codex_home / "sessions", codex_home / "archived_sessions"]
                    if (
                        rollout.suffix == ".jsonl"
                        and any(rollout.is_relative_to(root) for root in allowed_roots)
                        and rollout.is_file()
                    ):
                        items = await asyncio.to_thread(read_rollout_patches, rollout)
                        if items:
                            return CodexChanges(workdir, [{"items": items}])
                newest_turns = []
                cursor = None
                try:
                    while True:
                        result = await request(
                            "thread/turns/list",
                            {
                                **params,
                                "cursor": cursor,
                                "limit": 10,
                                "itemsView": "full",
                            },
                        )
                        newest_turns.extend(result["data"])
                        cursor = result.get("nextCursor")
                        if not cursor:
                            turns = list(reversed(newest_turns))
                            break
                except RuntimeError:
                    result = await request("thread/read", {**params, "includeTurns": True})
                    turns = result["thread"]["turns"]
            return await asyncio.to_thread(CodexChanges, workdir, turns)
        except (*APP_SERVER_ERRORS, KeyError) as exc:
            raise RuntimeError(i18n.t("Could not read the changes recorded by Codex.")) from exc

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
        attachments = file_paths or []
        if prompt.strip().lower() == "/compact" and conversation_id:
            async with ctx.exec_lock:
                started = time.monotonic()
                yield {"type": "init", "conversation_id": conversation_id, "model": model or "", "workdir": workdir or ""}
                try:
                    cfg = ctx.cfg
                    binary = resolve_codex_bin(cfg)
                    if not binary:
                        raise RuntimeError(i18n.t("Codex could not compact the conversation."))
                    finished = await unless_stopped(
                        ctx.runtime, _compact_thread(binary, workdir or cfg.default_workdir, conversation_id))
                except (OSError, TimeoutError, RuntimeError):
                    yield {"type": "error", "message": i18n.t("Codex could not compact the conversation.")}
                    return
                if not finished:
                    yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                    return
                text = i18n.t("Conversation compacted.")
                yield {"type": "delta", "text": text}
                yield {"type": "done", "conversation_id": conversation_id, "response": text, "usage": {},
                       "attachments": [], "duration_seconds": round(time.monotonic() - started, 1)}
            return
        async with ctx.exec_lock:
            async for event in self._run(
                ctx, prompt, workdir, conversation_id, attachments, file_suffix, model, effort, mode=mode
            ):
                yield event

    async def _run(
        self,
        ctx: AgentRunContext,
        prompt: str,
        workdir: str | None,
        conversation_id: str | None,
        attachments: list[Path],
        file_suffix: str,
        model: str | None,
        effort: str | None,
        mode: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        binary = resolve_codex_bin(ctx.cfg)
        if not binary:
            yield {"type": "error", "message": i18n.t("Codex CLI is not installed on the server.")}
            return

        async with ctx.state_lock:
            state = ctx.load_state()
        cid = conversation_id if conversation_id is not None else state.get("conversation_id")
        session = await self._resolve_session(ctx.cfg, cid) if isinstance(cid, str) and cid else {}
        session_was_resumed = bool(session)
        if cid and not session:
            yield {"type": "error", "message": i18n.t("Conversation not found in Codex.")}
            return

        # A conversation made in a working copy that no longer exists goes on in the project it came from.
        recorded = session.get("workdir")
        if recorded and not Path(recorded).expanduser().is_dir():
            recorded = None
        project = (
            Path(
                recorded or workdir or state.get("workdir") or ctx.cfg.default_workdir
            )
            .expanduser()
            .resolve()
        )
        if not project.is_dir():
            yield {"type": "error", "message": i18n.t("The working folder does not exist: {}", project)}
            return

        settings = ctx.cfg.engine("codex")
        selected_model = model or state.get("model") or settings.default_model or DEFAULT_MODEL
        slug, _, variant = selected_model.rpartition("@")
        if not slug or variant not in REASONING_EFFORTS:
            slug, variant = selected_model, ""
        selected_effort = variant or effort or state.get("effort") or settings.default_effort

        # Plan mode means read-only, as in the other engines. Safe mode asks the user, which only the app-server
        # can do. A delegated executor asks the owner through its orchestration (72); any other detached turn
        # (the principal, a capability test) has nobody of its own to ask, so it only reads.
        safe = bool(state.get("safe_mode"))
        silent = bool(ctx.extra.get("detached")) and not ctx.extra.get("asks_owner")
        asking = safe and mode != "plan" and not silent
        sandbox = "read-only" if safe or mode == "plan" else settings.permission
        held = system_limits.applies(project)
        held_read_only = held and sandbox == "read-only" and not asking
        if held:  # block 13: Codex's own sandbox cannot run inside Loro's; Loro's holds it (read-only included)
            sandbox = "danger-full-access"
        images = [path for path in attachments if path.suffix.lower() in IMAGE_EXTENSIONS]
        if asking:
            cmd = [binary, "app-server"]
        else:
            cmd = [binary, "exec", "-c", 'approval_policy="never"', "-c", f'sandbox_mode="{sandbox}"']
            if cid:
                cmd.append("resume")
            cmd.extend(["--json", "--skip-git-repo-check"])
            if slug != DEFAULT_MODEL:
                cmd.append(f"--model={slug}")
        if selected_effort in REASONING_EFFORTS:
            cmd.extend(["-c", f'model_reasoning_effort="{selected_effort}"'])
        if ctx.extra.get("local_ports") and (asking or sandbox == "workspace-write"):
            # C-76: an executor the owner trusts with the network may open local ports (test server, Chrome,
            # emulator); the default workspace-write sandbox answers «operation not permitted».
            cmd.extend(["-c", "sandbox_workspace_write.network_access=true"])
        for path in images if not asking else []:
            cmd.extend(["--image", str(path)])
        mcp = ctx.extra.get("mcp")
        if mcp is not None:
            # Per-run registration of Loro's knowledge tools; nothing is written to ~/.codex.
            command = mcp.command
            cmd.extend([
                "-c", f"mcp_servers.loro.command={json.dumps(command[0])}",
                "-c", f"mcp_servers.loro.args={json.dumps(command[1:])}",
                "-c", "mcp_servers.loro.startup_timeout_sec=20",
                "-c", f"mcp_servers.loro.tool_timeout_sec={ENGINE_TOOL_WAIT_SECONDS}",
                # With approval_policy="never" Codex refuses MCP calls unless the server's tools are
                # pre-approved. Ours only read knowledge or create pending proposals.
                "-c", 'mcp_servers.loro.default_tools_approval_mode="approve"',
                *McpGrants.codex_arguments(mcp),
            ])
        if not asking:
            if cid:
                cmd.append(cid)
            cmd.append("-")

        if ctx.runtime.get("cancel_requested"):  # SRV84-01: Stop came in while the turn was still being prepared
            yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
            return
        runtime = ctx.runtime
        runtime.update(
            active_stdin=None,
            cancel_requested=False,
            conversation_id=cid,
            prompt=prompt,
            status="Pensando…",
            text="",
            steps=[],
            checklist=[],
            questions=[],
            subagents=[],
            artifacts=[],
        )
        team = SubagentTracker(runtime)  # its subagents, by thread id
        started = time.monotonic()
        started_at = datetime.now(UTC).isoformat()
        timeout = ctx.cfg.engine("codex").timeout_seconds
        response = ""
        steps: list[dict[str, Any]] = runtime["steps"]
        step_indexes: dict[str, int] = {}
        reasoning: dict[str, str] = {}
        error = ""
        usage: dict[str, int] | None = None
        approvals = Approvals(runtime)
        try:
            with tempfile.TemporaryFile() as prompt_input, tempfile.TemporaryFile() as stderr:
                prompt_input.write(f"{ctx.system_wrapper}{prompt}{file_suffix}".encode())
                prompt_input.seek(0)
                marked, mark = marked_environment(project_secrets.environment(
                    project, {**os.environ, **(McpGrants.external_environment(mcp) if mcp is not None else {})}))
                launch, environment = system_limits.wrap(
                    cmd, project, self.engine_id, marked,
                    read_only=held_read_only, grant=mcp)
                if runtime.get("cancel_requested"):  # Stop came in while the turn was being prepared
                    yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                    return
                proc = await asyncio.create_subprocess_exec(
                    *launch,
                    cwd=project,
                    env=environment,
                    stdin=asyncio.subprocess.PIPE if asking else prompt_input,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=stderr,
                    limit=LIMIT,
                    **process_group_kwargs(),
                )
                ctx.set_active_process(proc, self.engine_id, sweep=mark)
                runtime["running"] = True
                try:
                    assert proc.stdout is not None
                    if asking:
                        runtime["active_stdin"] = proc.stdin
                        source = turn_events(
                            proc, approvals, timeout, resume=str(cid or ""),
                            thread={"cwd": str(project), "approvalPolicy": "untrusted",
                                    "sandbox": "danger-full-access" if held else "workspace-write",
                                    **({"model": slug} if slug != DEFAULT_MODEL else {})},
                            turn={"input": [{"type": "text", "text": f"{ctx.system_wrapper}{prompt}{file_suffix}"},
                                            *({"type": "localImage", "path": str(path)} for path in images)]},
                        )
                    else:
                        source = _exec_events(proc.stdout, timeout)
                    async for tag, event in source:
                        if tag == "ask":
                            yield event
                            continue
                        kind = event.get("type")
                        if kind == "thread.started":
                            cid = str(UUID(event["thread_id"]))
                            runtime["conversation_id"] = cid
                            yield {
                                "type": "init",
                                "conversation_id": cid,
                                "model": selected_model,
                                "workdir": str(project),
                            }
                        elif kind == "item.completed" and event["item"]["type"] == "agent_message":
                            message = event["item"]["text"]
                            delta = ("\n\n" if response else "") + message
                            response += delta
                            runtime.update(text=response, status="")
                            yield {"type": "delta", "text": delta}
                        elif kind in {"item.started", "item.updated", "item.completed"}:
                            item = event["item"]
                            for sub_event in subagent_events(team, kind, item) + team.due():
                                yield sub_event
                            plan = _plan_steps(item)
                            if plan:
                                runtime["checklist"] = plan
                                yield {"type": "checklist", "steps": plan}
                            status_event = _status_event(kind, item)
                            if status_event is not None:
                                item_id = item["id"]
                                index = step_indexes.setdefault(item_id, len(steps))
                                detail = status_event["detail"]
                                if status_event["state"] == "thinking":
                                    previous = reasoning.get(item_id, "")
                                    summary = (
                                        detail if detail.startswith(previous) else previous + detail
                                    )
                                    reasoning[item_id] = summary
                                    status_event["detail"] = summary[len(previous) :]
                                    step = {"kind": "thought", "text": summary[:600]}
                                    runtime["status"] = "Pensando…"
                                else:
                                    step = {
                                        "kind": "tool",
                                        "tool_name": status_event["tool_name"],
                                        "detail": detail,
                                    }
                                    runtime["status"] = status_event["tool_name"]
                                if index == len(steps):
                                    steps.append(step)
                                else:
                                    steps[index] = step
                                yield {**status_event, "step_index": index}
                        elif kind == "turn.completed":
                            usage = event.get("usage", {})
                        elif kind in {"error", "turn.failed"}:
                            error = (
                                event.get("message")
                                or event.get("error", {}).get("message")
                                or error
                            )

                    # The app-server stays up after a turn: it is stopped below, once the events said how it went.
                    code = 0 if asking else await asyncio.wait_for(proc.wait(), timeout)
                    for sub_event in team.close(bool(runtime["cancel_requested"] or code or error)):
                        yield sub_event
                    if runtime["cancel_requested"]:
                        yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                        return
                    if code or usage is None or not cid:
                        stderr.seek(max(0, stderr.seek(0, os.SEEK_END) - 2000))
                        detail = stderr.read().decode("utf-8", errors="replace").strip()
                        yield {
                            "type": "error",
                            "message": error
                            or detail
                            or i18n.t("Codex ended without completing the turn ({}).", code),
                        }
                        return
                finally:
                    await terminate_process_tree(proc)
                    runtime.update(active_proc=None, running=False, active_stdin=None, pending_permission_id=None)
        except TimeoutError:
            yield {"type": "error", "message": i18n.t("Codex did not answer in {} seconds.", timeout)}
            return
        except (OSError, ValueError, KeyError) as exc:
            yield {"type": "error", "message": i18n.t("Could not run Codex: {}", exc)}
            return

        clean_text, downloads = extract_send_files(response.strip(), ctx.download_registry)
        new_tok, processed_tok = codex_usage_totals(usage)
        usage["new_tokens"] = new_tok
        usage["processed_tokens"] = processed_tok
        usage["total_tokens"] = new_tok
        if not usage.get("context_tokens"):  # `exec` only gives sums: Codex's own record has the last request
            usage.update(await asyncio.to_thread(_rollout_context, str(cid)))
        now = datetime.now(UTC).isoformat()
        session = session or {
            "id": cid,
            "workdir": str(project),
            "title": generate_smart_title(prompt),
            "messages": [],
        }
        session["updated_at"] = now
        session["messages"].extend(
            [
                {"role": "user", "text": prompt, "created_at": started_at},
                {
                    "role": "assistant",
                    "text": clean_text,
                    "started_at": started_at,
                    "created_at": now,
                    "tokens": usage["total_tokens"],
                    "steps": steps,
                    **({"subagents": list(runtime["subagents"])} if runtime["subagents"] else {}),
                },
            ]
        )
        try:
            self._save_session(session)
        except OSError as exc:
            yield {
                "type": "error",
                "message": i18n.t("Could not save the Codex conversation: {}", exc),
            }
            return
        async with ctx.state_lock:
            current = ctx.load_state()
            # Detached turns (orchestrator children) never move the user's active session.
            if not ctx.extra.get("detached") and current.get("engine") == self.engine_id and current.get(
                "conversation_id"
            ) == state.get("conversation_id"):
                current["conversation_id"] = cid
                if not session_was_resumed and current.get("workdir") == state.get("workdir"):
                    current["workdir"] = str(project)
                ctx.add_recent_workdir(current, str(project))
                current["turns"] = int(current.get("turns", 0)) + 1
                current["total_tokens"] = (
                    int(current.get("total_tokens", 0)) + usage["total_tokens"]
                )
                ctx.save_state(current)
        runtime["unread_cids"].add(cid)
        yield {
            "type": "done",
            "conversation_id": cid,
            "response": clean_text,
            "usage": usage,
            "attachments": downloads,
            "duration_seconds": round(time.monotonic() - started, 1),
        }
