"""Run Anthropic Claude Code CLI and translate its stream-json output into Loro events."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import shutil
import tempfile
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from .. import i18n, project_secrets, subagents, system_limits
from ..config import ServerConfig, atomic_write_text, env_value, get_default_data_dir
from ..engine_paths import find_program
from ..engines import (
    extract_send_files,
    generate_smart_title,
    kill_session_leftovers,
    marked_environment,
    process_group_kwargs,
    snapshot_descendants,
    strip_proposal_blocks,
    strip_title_blocks,
    terminate_process_tree,
)
from ..quota_errors import SAFETY_CUT, classify_error
from . import claude_models
from .approvals import PERMISSION_FULL_CHARS, Approvals
from .base import AgentCapabilities, AgentRunContext, strip_wrapper
from .claude_notices import NoticeStream, notice_failed, split_notices
from .claude_subagents import (
    RUNNING_STATUSES,
    BackgroundTasks,
    BackgroundWait,
    activity_of,
    handback,
    resumed_agent,
    subagent_files,
)
from .claude_subagents import enrich as enrich_subagent
from .codex_changes import CodexChanges
from .usage import expire_elapsed_windows, quota_item, read_json, write_json

DEFAULT_MODEL = "default"
# Only when Claude Code cannot say its models: its own short names, as they are (which version they mean is unknown).
MODEL_ALIASES = ("opus", "sonnet", "haiku", "fable")
REASONING_EFFORTS = ("low", "medium", "high", "xhigh", "max")
CLAUDE_WINDOWS = {
    "five_hour": "5h",
    "seven_day": "Semanal",
    "seven_day_opus": "Semanal (Opus)",
    "seven_day_sonnet": "Semanal (Sonnet)",
}
# Windows that only limit one model family: an empty Opus week must not stop Sonnet.
CLAUDE_WINDOW_SCOPES = {"seven_day_opus": "opus", "seven_day_sonnet": "sonnet"}
PERMISSION_MODES = {"acceptEdits", "auto", "bypassPermissions", "dontAsk", "plan"}
EDIT_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit"}
TOOL_NAMES = {
    "Bash": "run_command",
    "PowerShell": "run_command",
    "Read": "view_file",
    "Glob": "find_files",
    "Grep": "grep_search",
    "WebSearch": "search_web",
    "WebFetch": "read_url",
    "Task": "invoke_subagent",
    "Agent": "invoke_subagent",
    **{name: "edit_file" for name in EDIT_TOOLS},
}


READ_ONLY_TOOLS = "Read,Glob,Grep"


def read_only_flags() -> list[str]:
    """Flags of a turn that may look but not touch, without Claude's plan mode (a planning workflow that waits for
    approval and refuses to act, even to delegate).

    A deny list on top of `auto` or `bypassPermissions` leaves everything it forgot allowed (ORC-05), so the
    built-in tools are an allow list, and the user's own MCP servers are not loaded: only Loro's (`--mcp-config`)."""
    return [
        f"--tools={READ_ONLY_TOOLS}",
        "--disallowedTools=Edit,Write,MultiEdit,NotebookEdit,Bash",
        "--strict-mcp-config",
    ]


def _permission_mode(chat_mode: str | None, safe_mode: bool, configured: str) -> str:
    """Map the chat mode selector (Auto / Plan / Accept Edits) to a Claude Code permission mode.

    Plan is read-only; otherwise safe mode wins and Claude asks before acting. "Auto" uses Claude Code's auto mode, or the unrestricted mode when
    the server owner explicitly configured it in setup.
    """
    if chat_mode == "plan":
        return "plan"
    if safe_mode:
        return "manual"
    if chat_mode == "accept-edits":
        return "acceptEdits"
    if chat_mode == "auto":
        return "bypassPermissions" if configured == "bypassPermissions" else "auto"
    return configured if configured in PERMISSION_MODES else "acceptEdits"


def _context_tokens(usage: Any) -> int:
    if not isinstance(usage, dict):
        return 0
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    return sum(int(usage.get(key) or 0) for key in keys)


async def _answer_control(
    proc: asyncio.subprocess.Process, approvals: Approvals, event: dict[str, Any],
) -> dict[str, Any] | None:
    """What Claude asks over its output while it waits: permission to use a tool, shown to the user."""
    request_id = str(event.get("request_id") or "")
    request = event.get("request") or {}
    given: dict[str, Any] = request["input"] if isinstance(request.get("input"), dict) else {}

    def line(response: dict[str, Any], subtype: str = "success") -> bytes:
        body = {"subtype": subtype, "request_id": request_id,
                **({"response": response} if subtype == "success" else {"error": "Not supported by Loro"})}
        return (json.dumps({"type": "control_response", "response": body}) + "\n").encode()

    def reply(approved: bool, explanation: str = "") -> bytes:
        return line({"behavior": "allow", "updatedInput": given} if approved
                    else {"behavior": "deny", "message": explanation or "The user rejected this action."})

    tool = str(request.get("tool_name") or "")
    answer: bytes | None = None
    if request.get("subtype") != "can_use_tool":
        answer = line({}, "error")
    elif tool == "AskUserQuestion":  # its form cannot be shown: the question belongs in the answer
        answer = line({"behavior": "deny", "message": "Ask the question in your reply instead."})
    if answer is not None:
        if proc.stdin is None:  # nothing to answer on: this turn does not listen
            return None
        proc.stdin.write(answer)
        await proc.stdin.drain()
        return None
    detail = str(given.get("command") or given.get("file_path") or given.get("url") or given.get("path") or "")
    return approvals.ask(request_id, TOOL_NAMES.get(tool, tool), detail or json.dumps(given, ensure_ascii=False),
                         i18n.t("Allow {}", str(request.get("display_name") or tool)), reply,
                         extra=_permission_extras(request, given, detail))


def _permission_extras(request: dict[str, Any], given: dict[str, Any], detail: str) -> dict[str, Any]:
    """UX-1: what the user should see before approving: the whole command, why Claude asks, and the paths."""
    full = detail or json.dumps(given, ensure_ascii=False, indent=2)
    reason = str(given.get("description") or request.get("decision_reason") or "").strip()
    paths = [str(p) for p in dict.fromkeys(
        str(value) for value in (given.get("file_path"), given.get("path"), request.get("blocked_path")) if value)]
    extras: dict[str, Any] = {"full": full[:PERMISSION_FULL_CHARS], "can_explain": True}  # Claude hears a rejection note
    if reason:
        extras["reason"] = reason[:500]
    if paths:
        extras["paths"] = paths[:10]
    return extras


async def inject_message(runtime: dict[str, Any], text: str) -> bool:
    """CAP-13: write a user message into a running Claude Code turn that listens (stream-json input); False when
    it does not listen or already said its last word, so the message waits in the executor's inbox instead."""
    stdin = runtime.get("active_stdin")
    if stdin is None or stdin.is_closing() or not text.strip():
        return False
    try:
        stdin.write((json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n").encode())
        await stdin.drain()
    except (OSError, RuntimeError, ConnectionError):
        return False
    return True


def resolve_claude_bin(cfg: ServerConfig) -> str | None:
    configured = cfg.engine("claude").bin or env_value("LORO_CLAUDE_BIN")
    if configured:
        found = shutil.which(str(Path(configured).expanduser()))
        return str(Path(found).resolve()) if found else None
    return detect_claude_bin()


def detect_claude_bin() -> str | None:
    """Look for Claude Code in PATH and the usual install locations, ignoring the configured path."""
    return (
        find_program("claude")
        or shutil.which("/opt/homebrew/bin/claude")
        or shutil.which("/usr/local/bin/claude")
        or shutil.which(str(Path.home() / ".local/bin/claude"))
        or shutil.which(str(Path.home() / ".claude/local/claude"))
    )


def _claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def _json_object(line: bytes | str) -> dict[str, Any]:
    try:
        value = json.loads(line)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


# Claude Code itself retries a failed API request (rate limit, overloaded, 5xx, timeouts) and says so
# with a `{"type": "system", "subtype": "api_retry", ...}` line (checked on 2.1.332). Without passing it
# on, the turn looks hung while the CLI waits.
RETRY_FIELDS = ("attempt", "max_retries", "retry_delay_ms", "error_status")
RETRY_PROGRESS = frozenset({"stream_event", "assistant", "user", "result"})


def retry_event(event: dict[str, Any]) -> dict[str, Any]:
    """The `retrying` activity event for an `api_retry` line: why and, when known, which attempt."""
    out: dict[str, Any] = {"type": "retrying", "active": True, "reason": str(event.get("error") or "unknown")}
    for key in RETRY_FIELDS:
        value = event.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            out[key] = value
    return out


def _with_error_code(text: str, code: Any) -> str:
    """The API error's text, plus its code (`rate_limit`, `authentication_failed`) when the text does not say it:
    a plan limit worded in a way the text patterns miss is still a quota error."""
    name = str(code).replace("_", " ").strip() if isinstance(code, str) else ""
    if not name or name == "true" or name.lower() in text.lower() or classify_error(text) in ("quota", "auth"):
        return text or name
    return f"{text} ({name})" if text else name


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


def _clean_user_text(text: str) -> str:
    return strip_wrapper(text)


def _is_noise(text: str) -> bool:
    """Skip harness-injected user entries (slash commands, caveats, reminders)."""
    stripped = text.lstrip()
    return stripped.startswith(
        ("<command-", "<local-command", "<system-reminder>", "<task-notification>", "Caveat:", "[Request interrupted")
    )


def _notice_end(tracker: subagents.SubagentTracker, notice: dict[str, str]) -> list[dict[str, Any]]:
    """A `<task-notification>` tells how the subagent of its tool-use id ended: its report is the `result`."""
    if not notice["tool_use_id"]:
        return []
    return tracker.finish(notice["tool_use_id"], notice_failed(notice), notice["result"], notice["summary"])


BACKGROUND_EVENTS = frozenset({"task_started", "task_notification", "background_tasks_changed"})


def _background_event(event: dict[str, Any], background: BackgroundTasks, tracker: subagents.SubagentTracker,
                      tool_steps: dict[str, tuple[int, str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """A `system` event about a task left in the background: the live set learns it and a subagent's card closes.
    (A notification of a shell command has no card: the tracker does not know its tool_use id and ignores it.)"""
    def command_of(tool_use_id: str) -> str:
        called = tool_steps.get(tool_use_id)
        return str(called[2].get("command") or "") if called else ""

    events: list[dict[str, Any]] = []
    for tool_use_id in background.feed(event, command_of):  # left the live list without a notification
        events += tracker.finish(tool_use_id, False)
    if event.get("subtype") == "task_notification" and not event.get("owned_by_subagent"):
        summary = str(event.get("summary") or "")
        events += tracker.finish(str(event.get("tool_use_id") or ""), str(event.get("status") or "") != "completed",
                                 summary if event.get("summary_is_report") else "", summary)
    return events


def _record_notices(results: dict[str, dict[str, Any]], launched: set[str], notices: list[dict[str, str]],
                    at: str) -> None:
    """The transcript's way of `_notice_end`: the notice becomes the result of its subagent (a later one wins)."""
    for notice in notices:
        if notice["tool_use_id"] in launched:
            results[notice["tool_use_id"]] = {
                "failed": notice_failed(notice), "status": notice["status"], "report": notice["result"],
                "output": notice["summary"], "at": at}


def _tool_input(part: dict[str, Any]) -> dict[str, Any]:
    value = part.get("input")
    return value if isinstance(value, dict) else {}


MAX_COMMAND = 8000  # how much of a command a step keeps (its shown detail is much shorter)


def _tool_detail(name: str, args: dict[str, Any]) -> str:
    for key in ("command", "file_path", "notebook_path", "pattern", "query", "url", "description"):
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return name


def _describe_tool(name: str, args: dict[str, Any]) -> tuple[str, str]:
    """(Loro's name for the tool, short detail) of a tool call of Claude."""
    return TOOL_NAMES.get(name, name), _tool_detail(name, args)[:220]


def _subagent_report(entry: dict[str, Any], part: dict[str, Any]) -> dict[str, Any]:
    """What the Task's tool_result says about how its subagent ended (`entry` is the whole transcript or stream line)."""
    raw = entry.get("toolUseResult") or entry.get("tool_use_result")
    meta = raw if isinstance(raw, dict) else {}
    handback = meta.get("handbackReport")
    report = str(handback.get("text") or "") if isinstance(handback, dict) else ""
    return {"failed": bool(part.get("is_error")), "status": str(meta.get("status") or ""), "report": report,
            "output": _result_output(part.get("content"))}


def _parts(message: dict[str, Any]) -> list[dict[str, Any]]:
    """The pieces of a message; plain text counts as one, and what is not a piece is left out."""
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [part for part in content if isinstance(part, dict)] if isinstance(content, list) else []


def _feed_subagent(tracker: subagents.SubagentTracker, parent: str, message: dict[str, Any]) -> list[dict[str, Any]]:
    """A message written by the subagent `parent` (its Task's tool_use id): tokens, tools and last words."""
    used = message.get("usage") or {}
    new = sum(int(used.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
    events = tracker.usage(parent, str(message.get("id") or ""), new)
    for part in _parts(message):
        if not isinstance(part, dict):
            continue
        if part.get("type") == "tool_use":
            tool, detail = _describe_tool(str(part.get("name") or ""), _tool_input(part))
            events += tracker.action(parent, tool, detail, str(part.get("id") or ""))
        elif part.get("type") == "text":
            tracker.said(parent, str(part.get("text") or ""))
    return events


def _result_output(content: Any) -> str:
    if isinstance(content, str):
        return content
    return _content_text(content)


def _transcript_files() -> list[Path]:
    root = _claude_home() / "projects"
    if not root.is_dir():
        return []
    return [path for path in root.glob("*/*.jsonl") if _valid_uuid(path.stem)]


def _valid_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _find_transcript(conversation_id: str) -> Path | None:
    if not _valid_uuid(conversation_id):
        return None
    root = _claude_home() / "projects"
    return next(iter(root.glob(f"*/{UUID(conversation_id)}.jsonl")), None) if root.is_dir() else None


def _local_minute(stamp: str) -> str:
    """Claude writes UTC («…Z»); the lists show and compare local time, like the other engines (C-15)."""
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return stamp[:16].replace("T", " ")
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime("%Y-%m-%d %H:%M")


def _read_transcript(path: Path, with_subagents: bool = False) -> dict[str, Any]:
    """Parse a Claude Code session transcript into a Loro session dict. With `with_subagents`, each answer carries
    `subagents` (the team of its turn, see `loro_api/subagents.py`), read from the subagents' own files."""
    title = ""
    first_prompt = ""
    workdir = ""
    updated = ""
    messages: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    # Tokens of the current turn, by API response: one response is split into several transcript lines.
    turn_usage: dict[str, tuple[int, int]] = {}
    answer: dict[str, Any] | None = None
    turn_started = ""
    compacted = False  # CAP-18: the next message is the first after Claude compacted the conversation
    turn_subs: list[dict[str, Any]] = []  # the subagents launched in the current turn
    pieces: list[str] = []  # the texts of the answer being read
    pieces_of: dict[int, list[str]] = {}  # index of an answer -> its texts
    subs_of: dict[int, list[dict[str, Any]]] = {}  # index of an answer -> the subagents of its turn
    results: dict[str, dict[str, Any]] = {}  # Task tool_use id -> how its tool_result (or notice) ended it
    launched: set[str] = set()  # every Task tool_use id so far: its notice may come in a later turn
    tool_steps: dict[str, dict[str, Any]] = {}  # tool_use id -> its step, to time it
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    for line in lines:
        entry = _json_object(line)
        kind = entry.get("type")
        if kind in {"custom-title", "ai-title", "summary"}:
            new_title = entry.get("customTitle") or entry.get("aiTitle") or entry.get("summary")
            if isinstance(new_title, str) and new_title and (kind == "custom-title" or not title):
                title = new_title
            continue
        if kind not in {"user", "assistant"} or entry.get("isSidechain") or entry.get("isMeta"):
            continue
        if kind == "assistant" and (entry.get("isApiErrorMessage") or entry.get("error")):
            continue  # «You've hit your limit», an expired session…: an error of the API, not something Claude answered
        if entry.get("isCompactSummary"):  # the summary Claude writes for itself, not something the user said
            compacted = True
            continue
        workdir = entry.get("cwd") or workdir
        timestamp = entry.get("timestamp") or ""
        updated = max(updated, timestamp)
        message = entry.get("message") or {}
        content = message.get("content")
        if kind == "user":
            if isinstance(content, list) and any(
                isinstance(part, dict) and part.get("type") == "tool_result" for part in content
            ):
                for part in content:
                    if not isinstance(part, dict) or part.get("type") != "tool_result":
                        continue
                    tool_use_id = str(part.get("tool_use_id") or "")
                    if tool_use_id in tool_steps:
                        tool_steps[tool_use_id]["ended_at"] = timestamp
                    if tool_use_id in launched:
                        results[tool_use_id] = {**_subagent_report(entry, part), "at": timestamp}
                continue
            text, notices = split_notices(_clean_user_text(_content_text(content)))
            _record_notices(results, launched, notices, timestamp)  # what a subagent ended with: its card, not the chat
            text = text.strip()
            if not text or _is_noise(text):
                continue
            first_prompt = first_prompt or text
            messages.append({"role": "user", "text": text, "created_at": timestamp,
                             **({"compacted": True} if compacted else {})})
            compacted = False
            turn_started = timestamp
            steps, turn_usage, answer, turn_subs = [], {}, None, []
            continue
        usage = message.get("usage") or {}
        new = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
        processed = new + int(usage.get("cache_read_input_tokens") or 0)
        if processed:
            response_id = str(message.get("id") or entry.get("uuid") or len(turn_usage))
            turn_usage[response_id] = max(turn_usage.get(response_id, (0, 0)), (new, processed), key=lambda t: t[1])
        for part in content if isinstance(content, list) else []:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "thinking" and part.get("thinking"):
                steps.append({"kind": "thought", "text": str(part["thinking"])[:600]})
            elif part.get("type") == "tool_use":
                name = str(part.get("name") or "")
                args = _tool_input(part)
                step = {
                    "kind": "tool",
                    "tool_name": TOOL_NAMES.get(name, name),
                    "detail": _tool_detail(name, args)[:220],
                    "started_at": timestamp,  # with `ended_at`, tells which steps overlapped (tools in parallel)
                }
                steps.append(step)
                if part.get("id"):
                    tool_steps[str(part["id"])] = step
                if TOOL_NAMES.get(name) == "invoke_subagent" and part.get("id"):
                    launched.add(str(part["id"]))
                    turn_subs.append(subagents.new_subagent(
                        str(part["id"]), str(args.get("description") or args.get("subagent_type") or "Subagente"),
                        str(args.get("subagent_type") or ""), timestamp))
        text, notices = split_notices(_content_text(content))
        _record_notices(results, launched, notices, timestamp)
        text = text.strip()
        if text:
            if messages and messages[-1]["role"] == "assistant":
                pieces.append(text)  # joined at the end: adding to the text each time is quadratic in a very long turn
                messages[-1]["created_at"] = timestamp
            else:
                messages.append({
                    "role": "assistant",
                    "text": text,
                    "started_at": turn_started,  # lets clients show how long the turn took
                    "created_at": timestamp,
                    "steps": steps,
                    **({"compacted": True} if compacted else {}),
                })
                compacted = False
                answer = messages[-1]
                pieces = pieces_of[len(messages) - 1] = [text]
                subs_of[len(messages) - 1] = turn_subs
        if answer is not None and turn_usage:
            # Same figures the live turn reports: new = input + cache write + output.
            answer["tokens"] = sum(n for n, _ in turn_usage.values())
            answer["processed_tokens"] = sum(p for _, p in turn_usage.values())
    if not messages:
        return {}
    for index, texts in pieces_of.items():
        messages[index]["text"] = "\n\n".join(texts)
    if with_subagents:
        files = subagent_files(path) if any(subs_of.values()) else {}
        for index, subs in subs_of.items():
            if subs:
                messages[index]["subagents"] = [
                    enrich_subagent(sub, files, _describe_tool, result=results.get(str(sub["id"]))) for sub in subs]
    return {
        "id": path.stem,
        "title": title or generate_smart_title(first_prompt) or i18n.t("Claude conversation"),
        "workdir": workdir,
        "updated_at": updated,
        "messages": messages,
    }


def _hunks_diff(hunks: Any) -> str:
    """Render Claude Code's `structuredPatch` hunks as unified-diff hunks (no file header)."""
    blocks = []
    for hunk in hunks if isinstance(hunks, list) else []:
        if not isinstance(hunk, dict) or not isinstance(hunk.get("lines"), list):
            continue
        header = (
            f"@@ -{hunk.get('oldStart', 0)},{hunk.get('oldLines', 0)} "
            f"+{hunk.get('newStart', 0)},{hunk.get('newLines', 0)} @@"
        )
        blocks.append("\n".join([header, *map(str, hunk["lines"])]))
    return "\n".join(blocks)


def _session_file_changes(path: Path) -> list[dict[str, Any]]:
    """Collect successful file edits of a session as Codex-style `fileChange` items.

    Claude Code stores each successful Edit/Write/MultiEdit result in `toolUseResult`, including
    the exact hunks applied (`structuredPatch`), which lets Loro review and revert them.
    """
    items: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return items
    for line in lines:
        if '"toolUseResult"' not in line or '"filePath"' not in line:
            continue
        entry = _json_object(line)
        result = entry.get("toolUseResult")
        if entry.get("type") != "user" or entry.get("isSidechain") or not isinstance(result, dict):
            continue
        file_path = result.get("filePath")
        if not isinstance(file_path, str) or not file_path:
            continue
        if result.get("type") == "create" and isinstance(result.get("content"), str):
            kind, diff = "add", result["content"]
        else:
            kind, diff = "update", _hunks_diff(result.get("structuredPatch"))
            if not diff:
                continue
        content = (entry.get("message") or {}).get("content")
        parts = content if isinstance(content, list) else []
        tool_use_id = next(
            (str(part["tool_use_id"]) for part in parts if isinstance(part, dict) and part.get("tool_use_id")),
            str(entry.get("uuid") or len(items)),
        )
        items.append({
            "type": "fileChange",
            "status": "completed",
            "id": tool_use_id,
            "changes": [{"path": file_path, "kind": {"type": kind}, "diff": diff}],
        })
    return items


logger = logging.getLogger("loro-api")



class ClaudeAdapter:
    engine_id = "claude"
    display_name = "Claude Code"
    capabilities = AgentCapabilities(
        native_search=True, keeps_workdir=True, supports_interactive_permissions=True,
        supports_subagents=True, supports_quotas=True, supports_diff_revert=True, read_only_mode=True,
        hears_while_running=True,
    )

    def __init__(self, data_dir: Path | None = None) -> None:
        base = data_dir or get_default_data_dir()
        self.state_file = base / "claude-hidden.json"
        # Claude Code only reports plan limits inside a run (`rate_limit_event`), so the
        # latest snapshot is kept on disk and served by get_usage between runs.
        self.limits_file = base / "claude-rate-limits.json"
        self._headers: dict[Path, tuple[tuple[int, int], dict[str, Any]]] = {}  # transcript -> (its version, its header)

    def is_available(self, cfg: ServerConfig) -> bool:
        return resolve_claude_bin(cfg) is not None

    async def hear(self, runtime: dict[str, Any], text: str) -> bool:
        """CAP-13: a team message for this turn while it works (see `inject_message`)."""
        return await inject_message(runtime, text)

    def _hidden(self) -> set[str]:
        try:
            value = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        return {str(item) for item in value} if isinstance(value, list) else set()

    def _hide(self, conversation_id: str) -> None:
        hidden = self._hidden() | {conversation_id}
        self.state_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic_write_text(self.state_file, json.dumps(sorted(hidden)), mode=0o600)

    def _session(self, conversation_id: str, with_subagents: bool = False) -> dict[str, Any]:
        if conversation_id in self._hidden():
            return {}
        path = _find_transcript(conversation_id)
        return _read_transcript(path, with_subagents) if path else {}

    async def subagent_activity(self, conversation_id: str, task_id: str) -> list[dict[str, Any]]:
        """The last actions of one subagent of a conversation, from its own transcript (oldest first)."""
        path = None if conversation_id in self._hidden() else _find_transcript(conversation_id)
        if path is None:
            return []
        return await asyncio.to_thread(activity_of, path, task_id, _describe_tool)

    async def read_session_patches(self, cfg: ServerConfig, conversation_id: str) -> CodexChanges:
        """File changes Claude made in a conversation, reviewable like Codex patches."""
        path = _find_transcript(conversation_id)
        if path is None or conversation_id in self._hidden():
            raise RuntimeError(i18n.t("The Claude Code conversation is not available."))
        session = await asyncio.to_thread(_read_transcript, path)
        workdir = session.get("workdir")
        if not workdir:
            raise RuntimeError(i18n.t("Could not tell the folder of this Claude Code conversation."))
        items = await asyncio.to_thread(_session_file_changes, path)
        return await asyncio.to_thread(CodexChanges, workdir, [{"items": items}])

    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        project = (await asyncio.to_thread(self._session, conversation_id)).get("workdir")
        return project if isinstance(project, str) and project else None

    def _recent_sessions(self, limit: int, whole: bool = False) -> list[dict[str, Any]]:
        """The last conversations; without their messages unless `whole` (then a transcript that did not change since the
        last list is not read again: reading them all was most of what the list took)."""
        hidden = self._hidden()
        files: list[tuple[int, int, Path]] = []
        for path in _transcript_files():
            if path.stem not in hidden:
                with contextlib.suppress(OSError):
                    found = path.stat()
                    files.append((found.st_mtime_ns, found.st_size, path))
        files.sort(key=lambda item: item[0], reverse=True)
        sessions = []
        for modified, size, path in files:
            session = _read_transcript(path) if whole else self._header(path, (modified, size))
            if session:
                sessions.append(session)
                if len(sessions) >= limit:
                    break
        return sessions

    def _header(self, path: Path, version: tuple[int, int]) -> dict[str, Any]:
        kept = self._headers.get(path)
        if kept is None or kept[0] != version:
            read = _read_transcript(path)
            kept = (version, {key: read[key] for key in ("id", "title", "workdir", "updated_at")} if read else {})
            if len(self._headers) > 1000:
                self._headers.clear()
            self._headers[path] = kept
        return kept[1]

    async def list_conversations(
        self,
        cfg: ServerConfig,
        limit: int = 30,
        query: str = "",
        custom_titles: dict[str, str] | None = None,
    ) -> list[dict[str, str]]:
        sessions = await asyncio.to_thread(self._recent_sessions, 200 if query else limit, bool(query))
        titles = custom_titles or {}
        needle = query.casefold()
        if needle:
            sessions = [
                session
                for session in sessions
                if self._search_snippet(needle, {**session, "title": titles.get(session["id"]) or session["title"]})
            ]
        return [
            {
                "id": session["id"],
                "title": session["title"],
                "workdir": session["workdir"],
                "modified": _local_minute(session["updated_at"]),
            }
            for session in sessions[:limit]
        ]

    async def read_messages(
        self,
        cfg: ServerConfig,
        conversation_id: str,
        download_registry: dict[str, Path],
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        session = await asyncio.to_thread(self._session, conversation_id, True)
        messages: list[dict[str, Any]] = session.get("messages", [])
        for message in messages:
            if message["role"] == "assistant":
                message["text"], message["attachments"] = extract_send_files(
                    strip_title_blocks(message["text"]), download_registry
                )
        return messages[-limit:]

    def search_conversations(
        self, query: str, conversations: list[dict[str, Any]], limit: int = 30
    ) -> list[dict[str, Any]]:
        needle = query.casefold()
        matches = []
        for conversation in conversations:
            session = self._session(conversation["id"])
            snippet = self._search_snippet(needle, {**session, "title": conversation["title"]})
            if snippet:
                matches.append({**conversation, "match_snippet": snippet})
        return matches[:limit]

    @staticmethod
    def _search_snippet(query: str, session: dict[str, Any]) -> str:
        for message in reversed(session.get("messages", [])):
            text = strip_proposal_blocks(strip_title_blocks(str(message["text"])))
            if query in text.casefold():
                return text[:240]
        return i18n.t("Match in the title") if query in session.get("title", "").casefold() else ""

    async def list_models(self, cfg: ServerConfig) -> list[dict[str, str]]:
        binary = resolve_claude_bin(cfg)
        found = claude_models.items(await claude_models.catalog(binary), REASONING_EFFORTS) if binary else []
        if found:
            return found
        models = [{"id": DEFAULT_MODEL, "name": i18n.t("Claude Code default")}]
        for alias in MODEL_ALIASES:
            models.append({"id": alias, "name": alias})
            models.extend({"id": f"{alias}@{level}", "name": f"{alias} ({level})"} for level in REASONING_EFFORTS)
        return models

    async def get_usage(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        windows = await asyncio.to_thread(read_json, self.limits_file)
        if not isinstance(windows, dict):
            return []
        quotas = []
        for key, window in windows.items():
            if not isinstance(window, dict) or not isinstance(window.get("utilization"), (int, float)):
                continue
            label = CLAUDE_WINDOWS.get(key, key.replace("_", " "))
            quotas.append(
                quota_item("Claude", label, window["utilization"] * 100, window.get("resetsAt"),
                           CLAUDE_WINDOW_SCOPES.get(key, ""))
            )
        return expire_elapsed_windows(quotas)

    def _save_rate_limits(self, info: dict[str, Any]) -> None:
        windows = info.get("unifiedWindows")
        if isinstance(windows, dict) and windows:
            try:
                write_json(self.limits_file, windows)
            except OSError:
                pass

    async def compact_conversation(
        self, cfg: ServerConfig, conversation_id: str | None = None
    ) -> dict[str, Any]:
        raise RuntimeError(i18n.t("Send /compact as a message to compact a Claude Code conversation."))

    async def delete_conversation(self, cfg: ServerConfig, conversation_id: str) -> dict[str, Any]:
        try:
            await asyncio.to_thread(self._hide, conversation_id)
        except OSError as exc:
            raise RuntimeError(i18n.t("Could not remove the conversation from Loro.")) from exc
        return {"ok": True, "deleted": conversation_id}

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
        async with ctx.exec_lock:
            async for event in self._run(
                ctx, prompt, workdir, conversation_id, attachments, file_suffix, model, effort,
                mode,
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
        entered = time.monotonic()
        binary = resolve_claude_bin(ctx.cfg)
        if not binary:
            yield {"type": "error", "message": i18n.t("Claude Code is not installed on the server.")}
            return

        async with ctx.state_lock:
            state = ctx.load_state()
        cid = conversation_id if conversation_id is not None else state.get("conversation_id")
        session = await asyncio.to_thread(self._session, cid) if isinstance(cid, str) and cid else {}
        session_read = time.monotonic() - entered  # C-90: reading the conversation file is part of the wait
        if cid and not session:
            yield {"type": "error", "message": i18n.t("Conversation not found in Claude Code.")}
            return

        # A conversation made in a working copy that no longer exists goes on in the project it came from.
        recorded = session.get("workdir")
        if recorded and not Path(recorded).expanduser().is_dir():
            recorded = None
        project = (
            Path(recorded or workdir or state.get("workdir") or ctx.cfg.default_workdir)
            .expanduser()
            .resolve()
        )
        if not project.is_dir():
            yield {"type": "error", "message": i18n.t("The working folder does not exist: {}", project)}
            return

        settings = ctx.cfg.engine("claude")
        selected_model = model or state.get("model") or settings.default_model or DEFAULT_MODEL
        slug, _, variant = selected_model.rpartition("@")
        if not slug or variant not in REASONING_EFFORTS:
            slug, variant = selected_model, ""
        selected_effort = variant or effort or state.get("effort") or settings.default_effort

        # Safe mode asks the user. A delegated executor asks the owner through its orchestration (72); any other
        # detached turn (the principal, a capability test) has nobody of its own to ask: it only reads.
        safe = bool(state.get("safe_mode"))
        silent = bool(ctx.extra.get("detached")) and not ctx.extra.get("asks_owner")
        asking = safe and (mode or state.get("mode")) != "plan" and not silent
        permission_mode = _permission_mode(
            "plan" if safe and silent else mode or state.get("mode"), safe,
            ctx.cfg.engine("claude").permission
        )
        cmd = [
            binary,
            "-p",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--permission-mode", permission_mode,
        ]
        # CAP-13: an orchestration's executor also hears the team while it works (`inject_message`).
        listening = asking or bool(ctx.extra.get("team_listens"))
        if listening:  # the prompt goes in as a message and Claude waits there for each answer
            cmd.extend(["--input-format", "stream-json"])
        if asking:
            cmd.extend(["--permission-prompt-tool", "stdio"])
        if cid:
            cmd.extend(["--resume", cid])
        if slug != DEFAULT_MODEL:
            cmd.extend(["--model", slug])
        if selected_effort in REASONING_EFFORTS:
            cmd.extend(["--effort", selected_effort])
        attachment_dirs = sorted({str(path.parent.resolve()) for path in attachments})
        if attachment_dirs:
            cmd.extend(["--add-dir", *attachment_dirs])
        if ctx.extra.get("read_only"):
            cmd.extend(read_only_flags())
        jailed = system_limits.applies(project)
        if jailed:  # block 13: a sandbox cannot hold another one; Loro's is the outer one
            cmd.extend(["--settings", json.dumps({"sandbox": {"enabled": False}})])
        mcp = ctx.extra.get("mcp")
        if mcp is not None:
            # Loro's knowledge tools for this turn only; the user's own MCP servers stay loaded.
            # SEC84-02: the owner's own servers are loaded, but only pre-approved when they did not ask to be asked first.
            approved = ["mcp__loro", *([] if mcp.ask_first else [f"mcp__{ext.id}" for ext in mcp.external])]
            cmd.extend(["--mcp-config", str(mcp.claude_config_path), "--allowedTools=" + ",".join(approved)])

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
            waiting_background=0,
            background_labels=[],
        )
        tracker = subagents.SubagentTracker(runtime)
        started = time.monotonic()
        logger.info("Claude prepare %.1fs (conversation file %.1fs)", started - entered, session_read)
        timeout = ctx.cfg.engine("claude").timeout_seconds
        response = ""
        steps: list[dict[str, Any]] = runtime["steps"]
        tool_steps: dict[str, tuple[int, str, dict[str, Any]]] = {}
        streamed_messages: set[str] = set()
        notice_stream = NoticeStream()  # a `<task-notification>` cut out of the streamed words
        current_message = ""
        result: dict[str, Any] | None = None
        approvals = Approvals(runtime)
        context_tokens = 0  # what the last request carried: how full the conversation is
        retrying = False  # an `api_retry` was shown and nothing has arrived since
        wait = BackgroundWait(steps, runtime)  # the answer ended but tasks left in the background keep the CLI running
        background = BackgroundTasks()  # the commands and subagents the `system` events say are still working
        timed_out_waiting = False  # the silence limit ran out while only background tasks were left to wait for
        agents: dict[str, str] = {}  # agent id -> the tool_use id of its card (launched, or woken by SendMessage)
        api_error = ""  # an API error the CLI wrote as a message (plan limit, expired login…) and nothing after it
        refused = False  # Anthropic's safety checks stopped the message (`stop_reason: refusal`) and nothing came after

        def append_text(text: str, first: bool) -> str:
            nonlocal response
            delta = ("\n\n" if first and response else "") + text
            response += delta
            runtime.update(text=response, status="")
            return delta

        try:
            with tempfile.TemporaryFile() as prompt_input, tempfile.TemporaryFile() as stderr:
                text = f"{ctx.system_wrapper}{prompt}{file_suffix}"
                prompt_input.write(text.encode())
                prompt_input.seek(0)
                environment, mark = marked_environment(project_secrets.environment(project))
                launch, environment = system_limits.wrap(
                    cmd, project, self.engine_id, environment,
                    read_only=bool(ctx.extra.get("read_only")) or permission_mode == "plan",
                    grant=ctx.extra.get("mcp")) if jailed else (cmd, environment)
                if runtime.get("cancel_requested"):  # Stop came in while the turn was being prepared
                    yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                    return
                proc = await asyncio.create_subprocess_exec(
                    *launch,
                    cwd=project,
                    env=environment,
                    stdin=asyncio.subprocess.PIPE if listening else prompt_input,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=stderr,
                    limit=16 * 1024 * 1024,
                    **process_group_kwargs(),
                )
                ctx.set_active_process(proc, self.engine_id, sweep=mark)
                runtime["running"] = True
                try:
                    assert proc.stdout is not None
                    if listening:
                        assert proc.stdin is not None
                        proc.stdin.write((json.dumps({"type": "user", "message": {"role": "user", "content": text}})
                                          + "\n").encode())
                        await proc.stdin.drain()
                        runtime["active_stdin"] = proc.stdin
                    async for tag, line in approvals.lines(proc.stdout, timeout):
                        if tag == "ask":
                            yield line
                            continue
                        event = _json_object(line)
                        kind = event.get("type")
                        for held in tracker.due():  # a change of a subagent that waited for its turn to speak
                            yield held
                        if wait.index is not None:  # something of the background ended: one fewer to wait for
                            for out in wait.update(tracker.running(), background.commands(), tracker.running_roles()):
                                yield out
                        if retrying and kind in RETRY_PROGRESS:
                            retrying = False  # the retried request answered: the clients drop the notice
                            yield {"type": "retrying", "active": False}
                        if kind == "control_request":
                            shown = await _answer_control(proc, approvals, event)
                            if shown is not None:
                                yield shown
                        elif kind == "control_cancel_request":
                            approvals.cancel(str(event.get("request_id") or ""))
                        elif kind == "system" and event.get("subtype") == "init":
                            cid = str(UUID(event["session_id"]))
                            runtime["conversation_id"] = cid
                            yield {
                                "type": "init",
                                "conversation_id": cid,
                                "model": event.get("model") or selected_model,
                                "workdir": str(project),
                            }
                        elif kind == "system" and event.get("subtype") == "api_retry":
                            retrying = True
                            yield retry_event(event)
                        elif kind == "system" and event.get("subtype") in BACKGROUND_EVENTS:
                            for out in _background_event(event, background, tracker, tool_steps):
                                yield out
                            if wait.index is not None:
                                for out in wait.update(tracker.running(), background.commands(), tracker.running_roles()):
                                    yield out
                        elif kind == "stream_event":
                            if event.get("parent_tool_use_id"):
                                continue
                            inner = event.get("event") or {}
                            if inner.get("type") == "message_start":
                                current_message = (inner.get("message") or {}).get("id") or ""
                                refused = False  # another message after a refusal: the turn went on
                            elif inner.get("type") == "content_block_delta":
                                delta = inner.get("delta") or {}
                                if delta.get("type") == "text_delta" and delta.get("text"):
                                    first = current_message not in streamed_messages
                                    visible_text, notices = notice_stream.feed(delta["text"])
                                    for notice in notices:
                                        for out in _notice_end(tracker, notice):
                                            yield out
                                    if visible_text:
                                        streamed_messages.add(current_message)
                                        yield {
                                            "type": "delta",
                                            "text": append_text(visible_text, first),
                                        }
                            elif inner.get("type") == "message_delta" \
                                    and (inner.get("delta") or {}).get("stop_reason") == "refusal":
                                refused = True
                            elif inner.get("type") == "message_delta" \
                                    and (inner.get("delta") or {}).get("stop_reason") == "end_turn":
                                # Since 2.1.35x the CLI holds its `result` until what it left in the background ends:
                                # the answer is over now, so the wait starts here and not at the `result`.
                                for out in wait.update(tracker.running(), background.commands(), tracker.running_roles()):
                                    yield out
                            elif inner.get("type") == "message_stop":
                                # The message ended: what the stream still held was text (or a cut notice).
                                visible_text, notices = notice_stream.flush()
                                for notice in notices:
                                    for out in _notice_end(tracker, notice):
                                        yield out
                                if visible_text:
                                    first = current_message not in streamed_messages
                                    streamed_messages.add(current_message)
                                    yield {"type": "delta", "text": append_text(visible_text, first)}
                        elif kind == "assistant":
                            if parent := str(event.get("parent_tool_use_id") or ""):
                                # What a subagent does is its own card; its words never join the answer.
                                for out in _feed_subagent(tracker, parent, event.get("message") or {}):
                                    yield out
                                continue
                            message = event.get("message") or {}
                            if event.get("is_api_error_message") or event.get("error"):
                                # The request failed (a plan limit, an expired login): Claude Code says it as a
                                # message, even in a turn a background subagent's end started. It is how the turn
                                # ends (unless a later answer comes), never words of the answer.
                                api_error = _with_error_code(_content_text(message.get("content")).strip(), event.get("error"))
                                continue
                            if any(isinstance(part, dict) and part.get("type") in {"text", "tool_use"}
                                   for part in _parts(message)):
                                api_error = ""  # answered after the error: it was overcome
                            context_tokens = _context_tokens(message.get("usage")) or context_tokens
                            message_id = message.get("id") or ""
                            for part in _parts(message):
                                part_type = part.get("type")
                                if part_type == "text" and part.get("text"):
                                    if message_id in streamed_messages:
                                        continue
                                    streamed_messages.add(message_id)
                                    visible_text, notices = split_notices(part["text"])
                                    for notice in notices:
                                        for out in _notice_end(tracker, notice):
                                            yield out
                                    if visible_text:
                                        yield {
                                            "type": "delta",
                                            "text": append_text(visible_text, True),
                                        }
                                elif part_type == "thinking" and part.get("thinking"):
                                    steps.append({"kind": "thought", "text": part["thinking"][:600]})
                                    runtime["status"] = "Pensando…"
                                    yield {
                                        "type": "status",
                                        "state": "thinking",
                                        "detail": part["thinking"],
                                        "step_index": len(steps) - 1,
                                    }
                                elif part_type == "tool_use":
                                    async for out in self._tool_started(runtime, steps, tool_steps, tracker, part):
                                        yield out
                        elif kind == "user":
                            content = (event.get("message") or {}).get("content")
                            parent = str(event.get("parent_tool_use_id") or "")
                            if not parent:  # a subagent ended: the notice says how (it is not a message of the chat)
                                back = handback(event, _content_text(content))
                                if back is not None and back[0] in agents:  # its final report, handed back
                                    for out in tracker.finish(agents[back[0]], False, back[1]):
                                        yield out
                                for notice in split_notices(_content_text(content))[1]:
                                    for out in _notice_end(tracker, notice):
                                        yield out
                            for part in content if isinstance(content, list) else []:
                                if isinstance(part, dict) and part.get("type") == "tool_result":
                                    if parent:  # a tool of a subagent returned
                                        tracker.action_done(parent, str(part.get("tool_use_id") or ""),
                                                            bool(part.get("is_error")))
                                        continue
                                    tool_use_id = str(part.get("tool_use_id") or "")
                                    raw_result = event.get("tool_use_result") or event.get("toolUseResult")
                                    called = tool_steps.get(tool_use_id)
                                    woken = resumed_agent(raw_result) if called and called[1] == "SendMessage" else ""
                                    if isinstance(raw_result, dict) and raw_result.get("agentId") \
                                            and tracker.knows(tool_use_id):
                                        agents[str(raw_result["agentId"])] = tool_use_id
                                    ended = _subagent_report(event, part)
                                    if woken:  # a subagent of an earlier turn works again: its card is this call's
                                        agents[woken] = tool_use_id
                                        for out in tracker.start(tool_use_id, str(called[2].get("summary") or "")
                                                                 if called else ""):
                                            yield out
                                    # A subagent launched in the background answers at once «launched»: it still works.
                                    elif ended["status"] not in RUNNING_STATUSES:
                                        for out in tracker.finish(str(part.get("tool_use_id") or ""), ended["failed"],
                                                                  ended["report"], ended["output"]):
                                            yield out
                                    finished = self._tool_finished(runtime, tool_steps, part)
                                    if finished is not None:
                                        # The snapshot of a run in progress (a phone that opens it midway) must know it ended.
                                        done_step = steps[finished["step_index"]]
                                        done_step["step_state"] = finished["step_state"]
                                        done_step["ended_at"] = finished["ended_at"] = datetime.now(UTC).isoformat()
                                        for key in ("command", "output"):
                                            if key in finished:
                                                done_step[key] = finished[key]
                                        yield finished
                        elif kind == "rate_limit_event":
                            info = event.get("rate_limit_info")
                            if isinstance(info, dict):
                                await asyncio.to_thread(self._save_rate_limits, info)
                        elif kind == "result":
                            result = event
                            if not event.get("is_error"):  # answered, but the CLI waits for what is left in the background
                                for out in wait.update(tracker.running(), background.commands(), tracker.running_roles()):
                                    yield out
                            if listening and proc.stdin is not None:
                                runtime["active_stdin"] = None  # nobody writes to it any more
                                proc.stdin.close()  # nothing else to say: let it end

                    code = await asyncio.wait_for(proc.wait(), timeout)
                    if (refused or (result or {}).get("stop_reason") == "refusal") and not runtime["cancel_requested"]:
                        api_error = api_error or i18n.t(SAFETY_CUT)  # an answer cut halfway is not a finished one
                    # What still ran when the turn ended ends with it; a cut turn leaves its subagents failed.
                    cut = bool(runtime["cancel_requested"] or result is None or result.get("is_error") or api_error)
                    for out in tracker.close(cut):
                        yield out
                    for out in wait.close(cut):
                        yield out
                    if runtime["cancel_requested"]:
                        yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                        return
                    if result is None or result.get("is_error") or not cid or api_error:
                        stderr.seek(max(0, stderr.seek(0, os.SEEK_END) - 2000))
                        detail = stderr.read().decode("utf-8", errors="replace").strip()
                        message = (result or {}).get("result")
                        errors = (result or {}).get("errors")
                        yield {
                            "type": "error",
                            "message": api_error
                            or (message if isinstance(message, str) and message else "")
                            or ("; ".join(map(str, errors)) if isinstance(errors, list) and errors else "")
                            or detail
                            or i18n.t("Claude Code ended without completing the turn ({}).", code),
                        }
                        return
                except TimeoutError:
                    # The agent answered and only background tasks were left: the answer is not lost for their silence.
                    if result is None or result.get("is_error") or wait.index is None or runtime["cancel_requested"]:
                        raise
                    timed_out_waiting = True
                    for out in tracker.close(True):
                        yield out
                    for out in wait.close(True):
                        yield out
                finally:
                    children = await snapshot_descendants(proc.pid) if timed_out_waiting else []
                    await terminate_process_tree(proc)  # SIGTERM first: Claude Code stops its own tasks on it
                    if timed_out_waiting:
                        await kill_session_leftovers(proc.pid, children, mark)  # what it could not reach
                    runtime.update(active_proc=None, running=False, active_stdin=None, pending_permission_id=None,
                                   waiting_background=0, background_labels=[])
        except TimeoutError:
            for out in [*tracker.close(True), *wait.close(True)]:
                yield out
            yield {"type": "error", "message": i18n.t("Claude Code did not answer in {} seconds.", timeout)}
            return
        except (OSError, ValueError, KeyError) as exc:
            for out in [*tracker.close(True), *wait.close(True)]:
                yield out
            yield {"type": "error", "message": i18n.t("Could not run Claude Code: {}", exc)}
            return

        final_text = split_notices(response.strip() or str(result.get("result") or "").strip())[0].strip()
        if not final_text and prompt.split()[:1] == ["/compact"]:
            final_text = i18n.t("Conversation compacted.")
        if timed_out_waiting:
            note = i18n.t("The background commands were still running after {} minutes and were stopped.",
                          max(1, round(timeout / 60)))
            final_text = f"{final_text}\n\n{note}".strip()
        clean_text, downloads = extract_send_files(final_text, ctx.download_registry)
        raw_usage = result.get("usage") or {}
        raw_in = int(raw_usage.get("input_tokens") or 0)
        cache_read = int(raw_usage.get("cache_read_input_tokens") or 0)
        cache_write = int(raw_usage.get("cache_creation_input_tokens") or 0)
        out_tok = int(raw_usage.get("output_tokens") or 0)
        new_tok = raw_in + cache_write + out_tok
        proc_tok = raw_in + cache_read + cache_write + out_tok
        usage: dict[str, Any] = {
            "input_tokens": raw_in + cache_write,
            "output_tokens": out_tok,
            "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_write,
            "new_tokens": new_tok,
            "processed_tokens": proc_tok,
            "total_tokens": new_tok,
        }
        if isinstance(result.get("total_cost_usd"), (int, float)):
            usage["cost_usd"] = result["total_cost_usd"]
        if context_tokens:
            usage["context_tokens"] = context_tokens
            models: dict[str, Any] = result["modelUsage"] if isinstance(result.get("modelUsage"), dict) else {}
            windows = [int(m.get("contextWindow") or 0) for m in models.values() if isinstance(m, dict)]
            if any(windows):
                usage["context_window"] = max(windows)

        async with ctx.state_lock:
            current = ctx.load_state()
            # Detached turns (orchestrator children) never move the user's active session.
            if not ctx.extra.get("detached") and current.get("engine") == self.engine_id and current.get(
                "conversation_id"
            ) == state.get("conversation_id"):
                current["conversation_id"] = cid
                if not session and current.get("workdir") == state.get("workdir"):
                    current["workdir"] = str(project)
                ctx.add_recent_workdir(current, str(project))
                current["turns"] = int(current.get("turns", 0)) + 1
                current["total_tokens"] = int(current.get("total_tokens", 0)) + usage["total_tokens"]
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

    @staticmethod
    async def _tool_started(
        runtime: dict[str, Any],
        steps: list[dict[str, Any]],
        tool_steps: dict[str, tuple[int, str, dict[str, Any]]],
        tracker: subagents.SubagentTracker,
        part: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        name = str(part.get("name") or "")
        args = _tool_input(part)
        if name == "TodoWrite":
            checklist = [
                {"title": str(todo.get("content") or ""), "status": str(todo.get("status") or "pending")}
                for todo in args.get("todos") or []
                if isinstance(todo, dict) and todo.get("content")
            ]
            runtime["checklist"] = checklist
            yield {"type": "checklist", "steps": checklist}
            return
        tool = TOOL_NAMES.get(name, name)
        detail = _tool_detail(name, args)
        steps.append({"kind": "tool", "tool_name": tool, "detail": detail[:220],
                      "started_at": datetime.now(UTC).isoformat()})
        index = len(steps) - 1
        tool_steps[str(part.get("id") or index)] = (index, name, args)
        runtime["status"] = tool
        if tool == "invoke_subagent":
            role = str(args.get("description") or args.get("subagent_type") or "Subagente")
            for out in tracker.start(str(part.get("id") or f"task-{index}"), role, str(args.get("subagent_type") or "")):
                yield out
        event: dict[str, Any] = {
            "type": "status",
            "state": "tool",
            "tool_name": tool,
            "detail": detail[:220],
            "step_state": "RUNNING",
            "step_index": index,
            "started_at": steps[index]["started_at"],
        }
        if name in {"Bash", "PowerShell"}:
            event["command"] = detail[:MAX_COMMAND]
        elif name in EDIT_TOOLS:
            path = args.get("file_path") or args.get("notebook_path")
            if isinstance(path, str):
                event["paths"] = [path]
        yield event

    @staticmethod
    def _tool_finished(
        runtime: dict[str, Any],
        tool_steps: dict[str, tuple[int, str, dict[str, Any]]],
        part: dict[str, Any],
    ) -> dict[str, Any] | None:
        found = tool_steps.get(str(part.get("tool_use_id") or ""))
        if found is None:
            return None
        index, name, args = found
        tool = TOOL_NAMES.get(name, name)
        event: dict[str, Any] = {
            "type": "status",
            "state": "tool",
            "tool_name": tool,
            "detail": _tool_detail(name, args)[:220],
            "step_state": "FAILED" if part.get("is_error") else "DONE",
            "step_index": index,
        }
        if name in {"Bash", "PowerShell"}:
            # The whole command, not the shortened detail: the proof book and the loop watch read what it ran, and a
            # test run after a long first part (a file written in the same command) was cut off and not seen.
            event["command"] = _tool_detail(name, args)[:MAX_COMMAND]
            event["output"] = _result_output(part.get("content"))[-8000:]
        return event
