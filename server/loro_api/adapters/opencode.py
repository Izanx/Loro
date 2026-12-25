"""Run the OpenCode CLI and translate its JSON events into Loro events."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import i18n, local_models, project_secrets, subagents, system_limits
from ..config import ServerConfig, env_value, get_default_data_dir
from ..engine_paths import find_program
from ..engine_processes import cmd_script_unsafe, option_value
from ..engines import (
    extract_send_files,
    marked_environment,
    process_group_kwargs,
    read_run_lines,
    strip_title_blocks,
    terminate_process_tree,
)
from .base import AgentCapabilities, AgentRunContext, strip_wrapper
from .stoppable import unless_stopped

logger = logging.getLogger("loro-api")
DEFAULT_MODEL = "default"
_SESSION_COLUMNS = "id, title, directory, time_created as created, time_updated as updated"
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_MODEL_LINE = re.compile(r"^[\w.-]+/[^\s#]+$", re.MULTILINE)
_VARIANT_ID = re.compile(r"[a-zA-Z0-9_-]+")
TOOL_NAMES = {
    "bash": "run_command",
    "shell": "run_command",
    "edit": "edit_file",
    "write": "edit_file",
    "patch": "edit_file",
    "multiedit": "edit_file",
    "read": "view_file",
    "glob": "find_files",
    "grep": "grep_search",
    "webfetch": "read_url",
    "websearch": "search_web",
    "task": "invoke_subagent",
    "todowrite": "update_checklist",
}


def resolve_opencode_bin(cfg: ServerConfig) -> str | None:
    configured = cfg.engine("opencode").bin or env_value("LORO_OPENCODE_BIN")
    if configured:
        found = shutil.which(str(Path(configured).expanduser()))
        return str(Path(found).resolve()) if found else None
    return detect_opencode_bin()


def detect_opencode_bin() -> str | None:
    """Look for OpenCode in PATH and its usual install locations."""
    return (
        find_program("opencode")
        or shutil.which(str(Path.home() / ".opencode/bin/opencode"))
        or shutil.which("/opt/homebrew/bin/opencode")
        or shutil.which("/usr/local/bin/opencode")
        or shutil.which(str(Path.home() / ".local/bin/opencode"))
    )


_RUN_FLAGS: dict[str, frozenset[str]] = {}


def run_flags(binary: str) -> frozenset[str]:
    """The long options `opencode run` accepts, read once from its help (they change between versions).

    Version 2 dropped `--dir` (the folder is the working directory) and `--variant` (it is `--model provider/model#variant`).
    An unreadable help keeps the flags of the older versions.
    """
    try:
        key = f"{binary}:{Path(binary).stat().st_mtime_ns}"
    except OSError:
        key = binary
    if key not in _RUN_FLAGS:
        try:
            out = subprocess.run([binary, "run", "--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15).stdout
            found = frozenset(re.findall(r"--[a-z][a-z-]*", out))
        except (OSError, subprocess.SubprocessError):
            found = frozenset()
        _RUN_FLAGS[key] = found or frozenset({"--dir", "--variant"})
    return _RUN_FLAGS[key]


def _json_object(line: bytes | str) -> dict[str, Any]:
    try:
        value = json.loads(line)
    except ValueError:
        return {}
    return _as_dict(value)



def opencode_step_usage(tokens: dict[str, Any]) -> tuple[int, int, int]:
    """(new input, cache read, output) of one OpenCode step.

    New input = fresh input + cache writes; cache reads are re-read context, so they are kept apart.
    Reasoning tokens count as output.
    """
    raw_cache = tokens.get("cache")
    cache: dict[str, Any] = raw_cache if isinstance(raw_cache, dict) else {}
    return (
        int(tokens.get("input") or 0) + int(cache.get("write") or 0),
        int(cache.get("read") or 0),
        int(tokens.get("output") or 0) + int(tokens.get("reasoning") or 0),
    )

def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _iso_timestamp(timestamp: Any) -> str:
    if not isinstance(timestamp, (int, float)):
        return ""
    return datetime.fromtimestamp(timestamp / 1000, UTC).isoformat()


def _tool_detail(name: str, args: dict[str, Any]) -> str:
    for key in (
        "command",
        "filePath",
        "file_path",
        "path",
        "pattern",
        "query",
        "url",
        "description",
        "title",
    ):
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return name


def _unquote_prompt(text: str) -> str:
    text = text.strip()
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        return text
    try:
        value = json.loads(text)
    except ValueError:
        value = text[1:-1]
    return value.strip() if isinstance(value, str) else text


async def _run_capture(
    binary: str,
    args: list[str],
    cwd: str,
    timeout: float = 40,
) -> tuple[int, str, str]:
    # OpenCode 1.19.6 can exit with a truncated pipe after a large stdout write.
    with tempfile.TemporaryFile() as output:
        proc = await asyncio.create_subprocess_exec(
            binary,
            *args,
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=output,
            stderr=asyncio.subprocess.PIPE,
            **process_group_kwargs(),
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout)
        except (TimeoutError, asyncio.CancelledError):
            await terminate_process_tree(proc)
            raise
        output.seek(0)
        out = await asyncio.to_thread(output.read)
    return (
        proc.returncode or 0,
        out.decode("utf-8", errors="replace"),
        err.decode("utf-8", errors="replace"),
    )


def _v2_session(item: dict[str, Any]) -> dict[str, Any]:
    """A session of OpenCode 2's API in the shape of the older `session` table: directory, created, updated."""
    if "location" not in item and "time" not in item:
        return item
    times = _as_dict(item.get("time"))
    return {**item, "directory": item.get("directory") or _as_dict(item.get("location")).get("directory"),
            "created": item.get("created") or times.get("created"), "updated": item.get("updated") or times.get("updated")}


def _session_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [_v2_session(item) for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [_v2_session(item) for item in data if isinstance(item, dict)]
    return []


def _model_items(output: str, details: dict[str, dict[str, Any]] | None = None) -> list[dict[str, str]]:
    """The models of `opencode models`, with the name OpenCode gives each one and one entry per variant.

    `details` (by id) is what version 2 says apart; version 1 prints it under each id with `--verbose`.
    """
    models: list[dict[str, str]] = []
    decoder = json.JSONDecoder()
    output = _ANSI_RE.sub("", output).replace("\r\n", "\n")
    for match in _MODEL_LINE.finditer(output):
        model_id = match.group()
        metadata: Any = (details or {}).get(model_id) or {}
        start = match.end()
        while start < len(output) and output[start].isspace():
            start += 1
        if output[start:start + 1] == "{":
            try:
                metadata, _ = decoder.raw_decode(output, start)
            except ValueError:
                pass
        metadata = _as_dict(metadata)
        name = str(metadata.get("name") or model_id)
        models.append({"id": model_id, "name": name})
        found = metadata.get("variants")  # by name in version 1, a list in version 2
        variants = list(found) if isinstance(found, dict) else [str(_as_dict(v).get("id") or "") for v in _as_list(found)]
        models.extend({"id": f"{model_id}#{variant}", "name": f"{name} ({variant.capitalize()})"}
                      for variant in variants if _VARIANT_ID.fullmatch(variant))
    # Two providers may give their model the same name: then each says whose it is.
    owners: dict[str, set[str]] = {}
    for item in models:
        owners.setdefault(item["name"], set()).add(item["id"].split("#")[0])
    shared = {base for bases in owners.values() if len(bases) > 1 for base in bases}
    for item in models:
        base = item["id"].split("#")[0]
        if base in shared:
            item["name"] = f"{base.split('/')[0]} · {item['name']}"
    return models


def _api_models(output: str) -> dict[str, dict[str, Any]]:
    """`opencode api GET /api/model` (or `/default`, a single one) by the id `opencode models` prints."""
    try:
        data = _as_dict(json.loads(output)).get("data")
    except ValueError:
        return {}
    rows = [_as_dict(row) for row in (data if isinstance(data, list) else [data])]
    return {f"{row['providerID']}/{row['id']}": row for row in rows if row.get("providerID") and row.get("id")}


def _session_to_conversation(session: dict[str, Any]) -> dict[str, str]:
    return {
        "id": str(session.get("id") or ""),
        "title": str(session.get("title") or i18n.t("OpenCode conversation")),
        "workdir": str(session.get("directory") or ""),
        "modified": _iso_timestamp(session.get("updated")),
    }


def _tool_step(part: dict[str, Any]) -> dict[str, Any] | None:
    state = _as_dict(part.get("state"))
    tool = str(part.get("tool") or part.get("name") or "tool")
    status = str(state.get("status") or "")
    failed = bool(state.get("error")) or status in {"error", "failed"}
    done = status in {"completed", "success", "done"}
    args = _as_dict(state.get("input"))
    metadata = _as_dict(state.get("metadata"))
    output = state.get("output") or metadata.get("output") or ""
    if not output:  # version 2 gives the result as a list of content blocks
        output = "\n".join(
            str(block.get("text") or "") for block in _as_list(state.get("content")) if isinstance(block, dict)
        ).strip()
    return {
        "kind": "tool",
        "tool_name": TOOL_NAMES.get(tool.casefold(), tool),
        "detail": _tool_detail(tool, args)[:220],
        "step_state": "FAILED" if failed else "DONE" if done else "RUNNING",
        "command": _tool_detail(tool, args) if tool.casefold() in {"bash", "shell"} else "",
        "output": str(output)[-8000:],
        "paths": [
            value
            for key in ("filePath", "file_path", "path", "notebook_path")
            if isinstance((value := args.get(key)), str) and value
        ],
        "exit_code": metadata.get("exit"),
    }


def _activity_events(
    part: dict[str, Any],
    step: dict[str, Any],
    step_id: str,
    runtime: dict[str, Any],
    subagent_steps: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Checklist and subagent events of one tool step. A step may arrive only once, already finished."""
    args = _as_dict(_as_dict(part.get("state")).get("input"))
    if step["tool_name"] == "update_checklist":
        todos = args.get("todos")
        if not isinstance(todos, list):
            return []
        checklist = [
            {"title": str(todo.get("content") or ""), "status": str(todo.get("status") or "pending")}
            for todo in todos
            if isinstance(todo, dict) and todo.get("content")
        ]
        runtime["checklist"] = checklist
        return [{"type": "checklist", "steps": checklist}]
    if step["tool_name"] != "invoke_subagent":
        return []
    role = str(args.get("description") or args.get("subagent_type") or "Subagente")
    finished = step["step_state"] in ("DONE", "FAILED")
    subagent = subagent_steps.get(step_id or role)
    if subagent is None:
        subagent = {"id": step_id or f"task-{len(subagent_steps)}", "role": role,
                    "type_name": str(args.get("subagent_type") or ""), "done": finished}
        subagent_steps[step_id or role] = subagent
        runtime["subagents"] = [*runtime.get("subagents", []), subagent]
    elif finished and not subagent["done"]:
        subagent["done"] = True
    else:
        return []
    subagents.normalise_legacy(subagent, failed=step["step_state"] == "FAILED")
    if finished:  # OpenCode gives the subagent's answer as the output of the task
        subagents.finish(subagent, step["step_state"] == "FAILED",
                         str(_as_dict(part.get("state")).get("output") or ""))
    return [{"type": "subagent", **subagent}]


def _v2_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """A message of OpenCode 2's export in the shape of the older one: `info` (role, time) and `parts`."""
    role = str(entry.get("type"))
    if role == "user":
        parts: list[Any] = [{"type": "text", "text": str(entry.get("text") or "")}]
    else:
        parts = _as_list(entry.get("content"))
    return {"info": {"role": role, "time": entry.get("time")}, "parts": parts}


def _export_messages(
    export: dict[str, Any],
    limit: int,
    download_registry: dict[str, Path] | None = None,
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for entry in _as_list(export.get("messages")):
        if not isinstance(entry, dict):
            continue
        if "info" not in entry and entry.get("type") in {"user", "assistant"}:
            entry = _v2_entry(entry)  # OpenCode 2 exports flat messages
        info = _as_dict(entry.get("info"))
        role = str(info.get("role") or "")
        parts = _as_list(entry.get("parts"))
        created = _iso_timestamp(_as_dict(info.get("time")).get("created"))
        if role == "user":
            text = _unquote_prompt(
                "\n".join(
                    str(part.get("text") or "")
                    for part in parts
                    if isinstance(part, dict)
                    and part.get("type") == "text"
                    and not part.get("synthetic")
                ).strip()
            )
            text = strip_wrapper(text)
            if text:
                messages.append({"role": "user", "text": text, "created_at": created})
            continue
        if role != "assistant":
            continue
        texts: list[str] = []
        steps: list[dict[str, Any]] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            kind = part.get("type")
            if kind == "text" and not part.get("synthetic"):
                text = str(part.get("text") or "").strip()
                if text:
                    texts.append(text)
            elif kind == "reasoning":
                text = str(part.get("text") or "").strip()
                if text:
                    steps.append({"kind": "thought", "text": text[:600]})
            elif kind == "tool":
                step = _tool_step(part)
                if step is not None:
                    steps.append(step)
        text = "\n\n".join(texts).strip()
        if not text and not steps:
            continue
        if download_registry is not None:
            text, attachments = extract_send_files(strip_title_blocks(text), download_registry)
        else:
            attachments = []
        message: dict[str, Any] = {
            "role": "assistant",
            "text": text,
            "created_at": created,
        }
        if steps:
            message["steps"] = steps
        # Same figures as the live turn: what is new, and everything processed (with cache re-reads).
        tokens = _as_dict(info.get("tokens"))
        fresh, cache_read, output = opencode_step_usage(tokens)
        new = fresh + output
        total = tokens.get("total")
        if not new and isinstance(total, (int, float)):
            new = int(total)
        if new:
            message["tokens"] = new
            message["processed_tokens"] = new + cache_read
        if attachments:
            message["attachments"] = attachments
        messages.append(message)
    return messages[-limit:]


class OpenCodeAdapter:
    engine_id = "opencode"
    display_name = "OpenCode"
    capabilities = AgentCapabilities(native_search=True, keeps_workdir=True, supports_diff_revert=False, supports_quotas=True,
                                     read_only_mode=True)

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or get_default_data_dir()

    def is_available(self, cfg: ServerConfig) -> bool:
        return resolve_opencode_bin(cfg) is not None

    async def _sessions(self, binary: str, cfg: ServerConfig) -> list[dict[str, Any]]:
        query = (
            f"select {_SESSION_COLUMNS} from session "
            "where time_archived is null and parent_id is null "
            "order by time_updated desc limit 500"
        )
        # Version 2: every folder's sessions through its local API (`session list` only gives the current project).
        code, out, err = await _run_capture(
            binary, ["api", "GET", "/api/session", "--param", "limit=500"], cwd=cfg.default_workdir, timeout=30
        )
        if code == 0 and out.lstrip().startswith("{"):
            try:
                return [item for item in _session_items(json.loads(out)) if not item.get("parentID")]
            except ValueError:
                pass
        code, out, err = await _run_capture(
            binary,
            ["db", query, "--format", "json"],
            cwd=cfg.default_workdir,
            timeout=30,
        )
        if code == 0:
            try:
                return _session_items(json.loads(out or "[]"))
            except ValueError:
                pass

        code, out, err = await _run_capture(
            binary,
            ["session", "list", "--format", "json"],
            cwd=cfg.default_workdir,
            timeout=30,
        )
        if code != 0:
            raise RuntimeError(err.strip() or "OpenCode no pudo listar sus sesiones.")
        try:
            return _session_items(json.loads(out or "[]"))
        except ValueError as exc:
            raise RuntimeError(i18n.t("OpenCode returned an invalid session list.")) from exc

    async def _export(self, binary: str, conversation_id: str, cfg: ServerConfig) -> dict[str, Any]:
        # `opencode export` can produce very large JSON; when stdout is a pipe
        # (asyncio.PIPE / shell pipe) OpenCode truncates at ~192KB. Redirect to a file.
        # Version 2 moved it under `session`; older ones have it at the top level.
        for args in (["session", "export", conversation_id], ["export", conversation_id]):
            code, output, _ = await _run_capture(binary, args, cwd=cfg.default_workdir, timeout=90)
            if code == 0 and output.lstrip().startswith("{"):
                break
        else:
            code = 1
        if code != 0:
            logger.warning("OpenCode export exited with code %d", code)
            raise RuntimeError(i18n.t("Could not read the OpenCode conversation."))
        try:
            payload = await asyncio.to_thread(json.loads, output)
        except ValueError as exc:
            raise RuntimeError(i18n.t("OpenCode returned an invalid conversation.")) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
            raise RuntimeError(i18n.t("OpenCode returned an invalid conversation."))
        return payload

    async def _session_info(
        self, binary: str, conversation_id: str, cfg: ServerConfig
    ) -> dict[str, Any]:
        if not conversation_id or "\x00" in conversation_id:
            return {}
        # The SQL goes as text on the `opencode db` command line: doubling each quote is what keeps the id
        # inside its literal. Without this escape an id with a quote would inject SQL. Keep it when editing.
        escaped = conversation_id.replace("'", "''")
        query = f"select {_SESSION_COLUMNS} from session where id = '{escaped}'"
        code, output, _ = await _run_capture(
            binary, ["db", query, "--format", "json"], cwd=cfg.default_workdir, timeout=10
        )
        if code == 0:
            try:
                payload = json.loads(output)
            except ValueError:
                pass
            else:
                if isinstance(payload, list) or isinstance(_as_dict(payload).get("data"), list):
                    sessions = _session_items(payload)
                    return sessions[0] if sessions else {}
        export = await self._export(binary, conversation_id, cfg)
        info = dict(_as_dict(export.get("info")))
        directory = _as_dict(info.get("location")).get("directory")  # version 2 nests it
        if directory and not info.get("directory"):
            info["directory"] = directory
        return info

    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        binary = resolve_opencode_bin(cfg)
        if not binary:
            return None
        try:
            session = await self._session_info(binary, conversation_id, cfg)
        except (OSError, RuntimeError) as exc:
            logger.warning("OpenCode could not resolve the session (%s)", type(exc).__name__)
            return None
        directory = session.get("directory")
        return directory if isinstance(directory, str) and directory else None

    async def list_conversations(
        self,
        cfg: ServerConfig,
        limit: int = 30,
        query: str = "",
        custom_titles: dict[str, str] | None = None,
    ) -> list[dict[str, str]]:
        binary = resolve_opencode_bin(cfg)
        if not binary:
            return []
        try:
            sessions = await self._sessions(binary, cfg)
        except (OSError, RuntimeError) as exc:
            logger.warning("OpenCode could not list sessions (%s)", type(exc).__name__)
            return []
        sessions.sort(key=lambda session: session.get("updated") or 0, reverse=True)
        titles = custom_titles or {}
        items = []
        for session in sessions[: limit * (4 if query else 1)]:
            conversation = _session_to_conversation(session)
            if not conversation["id"]:
                continue
            conversation["title"] = titles.get(conversation["id"]) or conversation["title"]
            items.append(conversation)
            if not query and len(items) >= limit:
                break
        return items[:limit] if not query else items

    async def read_messages(
        self,
        cfg: ServerConfig,
        conversation_id: str,
        download_registry: dict[str, Path],
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        binary = resolve_opencode_bin(cfg)
        if not binary:
            raise RuntimeError(i18n.t("OpenCode is not installed on the server."))
        started = time.monotonic()
        try:
            export = await self._export(binary, conversation_id, cfg)
        except (OSError, RuntimeError) as exc:
            logger.warning(
                "OpenCode history failed after %.1fs (%s)",
                time.monotonic() - started,
                type(exc).__name__,
            )
            raise RuntimeError(i18n.t("Could not load the OpenCode history.")) from exc
        downloads: dict[str, Path] = {}
        messages = await asyncio.to_thread(_export_messages, export, limit, downloads)
        download_registry.update(downloads)
        logger.info("OpenCode loaded %d history messages in %.1fs", len(messages), time.monotonic() - started)
        return messages

    def search_conversations(
        self, query: str, conversations: list[dict[str, Any]], limit: int = 30,
        *, snippets: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        needle = query.casefold()
        snippets = snippets or {}
        matches = []
        for conversation in conversations:
            snippet = snippets.get(conversation["id"], "")
            if not snippet and needle in conversation["title"].casefold():
                snippet = i18n.t("Match in the title")
            if snippet:
                matches.append({**conversation, "match_snippet": snippet})
                if len(matches) >= limit:
                    break
        return matches

    async def search_native_conversations(
        self, cfg: ServerConfig, query: str, conversations: list[dict[str, Any]], limit: int
    ) -> list[dict[str, Any]]:
        binary = resolve_opencode_bin(cfg)
        if not binary or not conversations or not query.strip() or "\0" in query:
            return self.search_conversations(query, conversations, limit)

        # The SQL goes as text on the `opencode db` command line: doubling each quote is what keeps the search
        # and the ids inside their literals. Without this escape a quote in the search would inject SQL.
        escaped = query.replace("'", "''")
        session_ids = json.dumps([item["id"] for item in conversations]).replace("'", "''")
        sql = (
            "with messages as (select session_id, id, time_created, "
            "json_extract(data, '$.text') as text from part "
            f"where session_id in (select value from json_each('{session_ids}')) "
            "and json_extract(data, '$.type') = 'text'), "
            "matches as (select *, "
            "row_number() over (partition by session_id order by time_created desc, id desc) as rank "
            f"from messages where instr(lower(text), lower('{escaped}')) > 0) "
            f"select session_id, substr(text, max(1, instr(lower(text), lower('{escaped}')) - 80), 240) as text "
            "from matches where rank = 1"
        )
        try:
            code, out, _ = await _run_capture(
                binary, ["db", sql, "--format", "json"], cwd=cfg.default_workdir, timeout=5
            )
            rows = _session_items(json.loads(out)) if code == 0 else []
        except (OSError, ValueError, TimeoutError):
            rows = []
        snippets = {
            str(row["session_id"]): _unquote_prompt(str(row["text"]))
            for row in rows
            if row.get("session_id") and row.get("text")
        }
        return self.search_conversations(query, conversations, limit, snippets=snippets)

    async def _api_models(self, binary: str, folder: str, path: str) -> dict[str, dict[str, Any]]:
        try:
            code, out, _ = await _run_capture(binary, ["api", "GET", path], cwd=folder, timeout=10)
        except (OSError, TimeoutError):
            return {}  # without them the ids are shown
        return _api_models(out) if code == 0 else {}

    async def list_models(self, cfg: ServerConfig, workdir: str = "") -> list[dict[str, str]]:
        """The models OpenCode offers in that project (its own `opencode.json` may add providers), else the default one."""
        models = [{"id": DEFAULT_MODEL, "name": i18n.t("OpenCode default")}]
        binary = resolve_opencode_bin(cfg)
        if not binary:
            return models
        folder = workdir if workdir and Path(workdir).expanduser().is_dir() else cfg.default_workdir
        try:
            code, out, _ = await _run_capture(
                binary, ["models", "--verbose"], cwd=folder, timeout=30
            )
            details: dict[str, dict[str, Any]] = {}
            if code:  # version 2: only ids there, the names come from its API
                (code, out, _), details, chosen = await asyncio.gather(
                    _run_capture(binary, ["models"], cwd=folder, timeout=30),
                    self._api_models(binary, folder, "/api/model"),
                    self._api_models(binary, folder, "/api/model/default"),
                )
                for row in chosen.values():
                    models[0]["name"] += f" · {row.get('name') or row['id']}"
        except (OSError, TimeoutError):
            return models
        if code != 0:
            return models
        # Block 12: the models that run on this computer (Ollama, LM Studio…) say so, and no quota is expected of them.
        return models + local_models.mark(_model_items(out, details), local_models.local_providers(folder))

    async def get_usage(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        key = _read_openrouter_key()
        if not key:
            return []
        return await asyncio.to_thread(_fetch_openrouter_usage, key)

    async def compact_conversation(
        self, cfg: ServerConfig, conversation_id: str | None = None
    ) -> dict[str, Any]:
        binary = resolve_opencode_bin(cfg)
        if not binary or not conversation_id or "/" in conversation_id or "\x00" in conversation_id:
            raise RuntimeError(i18n.t("There is no OpenCode conversation to compact yet."))
        code, _out, _err = await _run_capture(
            binary,
            ["api", "POST", f"/api/session/{conversation_id}/compact", "-d", "{}", "-H", "content-type:application/json"],
            cwd=cfg.default_workdir, timeout=300,
        )
        if code != 0:
            raise RuntimeError(i18n.t("OpenCode could not compact the conversation."))
        return {"ok": True, "output": i18n.t("Conversation compacted.")}

    async def delete_conversation(self, cfg: ServerConfig, conversation_id: str) -> dict[str, Any]:
        binary = resolve_opencode_bin(cfg)
        if not binary:
            raise RuntimeError(i18n.t("OpenCode is not installed on the server."))
        session = await self._session_info(binary, conversation_id, cfg)
        workdir = str(session.get("directory") or cfg.default_workdir)
        try:
            code, _, err = await _run_capture(
                binary, ["session", "delete", conversation_id], cwd=workdir, timeout=30
            )
        except (OSError, TimeoutError) as exc:
            raise RuntimeError(i18n.t("Could not remove the OpenCode conversation.")) from exc
        if code != 0:
            raise RuntimeError(err.strip() or i18n.t("Could not remove the OpenCode conversation."))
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
        if prompt.strip().lower() == "/compact":
            cid = conversation_id if conversation_id is not None else ctx.load_state().get("conversation_id")
            if cid:
                async with ctx.exec_lock:
                    started = time.monotonic()
                    yield {"type": "init", "conversation_id": cid, "model": model or "", "workdir": workdir or ""}
                    try:
                        finished = await unless_stopped(ctx.runtime, self.compact_conversation(ctx.cfg, str(cid)))
                    except (OSError, RuntimeError):
                        yield {"type": "error", "message": i18n.t("OpenCode could not compact the conversation.")}
                        return
                    if not finished:
                        yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                        return
                    text = i18n.t("Conversation compacted.")
                    yield {"type": "delta", "text": text}
                    yield {"type": "done", "conversation_id": cid, "response": text, "usage": {},
                           "attachments": [], "duration_seconds": round(time.monotonic() - started, 1)}
                return
        async with ctx.exec_lock:
            run = self._run(
                ctx,
                prompt,
                model,
                mode,
                workdir,
                conversation_id,
                attachments,
                file_suffix,
            )
            try:
                async with aclosing(run):
                    async for event in run:
                        yield event
            finally:
                ctx.runtime.update(active_proc=None, running=False)

    async def _run(
        self,
        ctx: AgentRunContext,
        prompt: str,
        model: str | None,
        mode: str | None,
        workdir: str | None,
        conversation_id: str | None,
        attachments: list[Path],
        file_suffix: str,
    ) -> AsyncGenerator[dict[str, Any], None]:
        binary = resolve_opencode_bin(ctx.cfg)
        if not binary:
            yield {"type": "error", "message": i18n.t("OpenCode is not installed on the server.")}
            return

        async with ctx.state_lock:
            state = ctx.load_state()
        selected_mode = mode or state.get("mode") or "auto"
        if selected_mode not in ("auto", "plan"):
            yield {
                "type": "error",
                "message": i18n.t("OpenCode supports the Auto and Plan modes. Pick one to continue."),
            }
            return
        cid = conversation_id if conversation_id is not None else state.get("conversation_id")
        cid = str(cid) if isinstance(cid, str) and cid else None
        if ctx.runtime.get("cancel_requested"):  # SRV84-01: Stop came in while the turn was still being prepared
            yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
            return
        runtime = ctx.runtime
        runtime.update(
            active_proc=None,
            active_stdin=None,
            cancel_requested=False,
            running=True,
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
        session: dict[str, Any] = {}
        if cid:
            try:
                session = await self._session_info(binary, cid, ctx.cfg)
            except (OSError, RuntimeError) as exc:
                logger.warning("OpenCode could not resume a session (%s)", type(exc).__name__)
                yield {"type": "error", "message": i18n.t("Could not look up the conversation in OpenCode.")}
                return
            if not session:
                yield {"type": "error", "message": i18n.t("Conversation not found in OpenCode.")}
                return

        # A conversation made in a working copy that no longer exists goes on in the project it came from.
        recorded = session.get("directory")
        if recorded and not Path(recorded).expanduser().is_dir():
            recorded = None
        project = Path(
            recorded
            or workdir
            or state.get("workdir")
            or ctx.cfg.default_workdir
        ).expanduser().resolve()
        if not project.is_dir():
            yield {"type": "error", "message": i18n.t("The working folder does not exist: {}", project)}
            return

        settings = ctx.cfg.engine("opencode")
        selected_model = model or state.get("model") or settings.default_model or DEFAULT_MODEL
        safe = (
            bool(state.get("safe_mode"))
            or selected_mode == "plan"
            or settings.permission == "plan"
        )

        flags = await asyncio.to_thread(run_flags, binary)
        cmd = [binary, "run", "--format", "json", "--thinking"]
        if "--dir" in flags:
            cmd.extend(["--dir", str(project)])
        if cid:
            cmd.extend(["--session", cid])
        if selected_model != DEFAULT_MODEL:
            model_id, _, variant = selected_model.partition("#")
            if option_value(model_id):  # one that starts with «-» would be taken as an option
                if "--variant" in flags or not option_value(variant):
                    cmd.extend(["--model", model_id])
                    if option_value(variant):
                        cmd.extend(["--variant", variant])
                else:
                    cmd.extend(["--model", f"{model_id}#{variant}"])
        if safe:
            cmd.extend(["--agent", "plan"])
        else:
            cmd.extend(["--agent", "build", "--auto"])
        for path in attachments:
            cmd.extend(["-f", str(path)])

        if cmd_script_unsafe(cmd):  # a path with `&` or `%` given to `opencode.cmd` would run as a command (MP84-05)
            yield {"type": "error", "message": i18n.t("OpenCode is a .cmd launcher and an attachment name could run as a command. Rename the file.")}
            return

        started = time.monotonic()
        timeout = settings.timeout_seconds
        response = ""
        steps: list[dict[str, Any]] = runtime["steps"]
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cost_usd": 0.0}
        error = ""
        last_message_id = ""
        malformed_events = 0
        announced = False
        tool_step_indexes: dict[str, int] = {}
        subagent_steps: dict[str, dict[str, Any]] = {}
        logger.info("Starting OpenCode turn (resume=%s, attachments=%d)", bool(cid), len(attachments))

        try:
            with tempfile.TemporaryFile() as stdin, tempfile.TemporaryFile() as stderr:
                # The CLI consumes positional arguments after -f as attachment paths.
                stdin.write(f"{ctx.system_wrapper}{prompt}{file_suffix}".encode())
                stdin.seek(0)
                mcp = ctx.extra.get("mcp")
                # OPENCODE_CONFIG is merged over the user's config: adds Loro's tools for this run only.
                env = project_secrets.environment(project)
                if mcp is not None:
                    env["OPENCODE_CONFIG"] = str(mcp.opencode_config_path)
                env, mark = marked_environment(env)
                launch, env = system_limits.wrap(cmd, project, self.engine_id, env, grant=ctx.extra.get("mcp"))
                if runtime.get("cancel_requested"):  # Stop came in while the options were being read
                    yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                    return
                proc = await asyncio.create_subprocess_exec(
                    *launch,
                    cwd=project,
                    stdin=stdin,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=stderr,
                    env=env,
                    limit=16 * 1024 * 1024,
                    **process_group_kwargs(),
                )
                ctx.set_active_process(proc, self.engine_id, sweep=mark)
                try:
                    assert proc.stdout is not None
                    async for line in read_run_lines(proc.stdout, timeout):
                        event = _json_object(line)
                        if not event:
                            if line.lstrip().startswith(b"{"):
                                malformed_events += 1
                            continue
                        sid = event.get("sessionID")
                        # The first word of the engine says the turn started, also when it resumes a conversation:
                        # without it a failure later looked like a message the engine never got (REV10-A7).
                        if isinstance(sid, str) and sid and not announced:
                            announced = True
                            cid = cid or sid
                            runtime["conversation_id"] = cid
                            yield {
                                "type": "init",
                                "conversation_id": cid,
                                "model": selected_model,
                                "workdir": str(project),
                            }
                        part = _as_dict(event.get("part"))
                        kind = event.get("type")
                        if kind == "text":
                            text = str(part.get("text") or "")
                            if not text or part.get("synthetic"):
                                continue
                            message_id = str(part.get("messageID") or "")
                            delta = ("\n\n" if response and message_id != last_message_id else "") + text
                            response += delta
                            last_message_id = message_id
                            runtime.update(text=response, status="")
                            yield {"type": "delta", "text": delta}
                        elif kind == "reasoning":
                            text = str(part.get("text") or "").strip()
                            if text:
                                steps.append({"kind": "thought", "text": text[:600]})
                                runtime["status"] = "Pensando…"
                                yield {
                                    "type": "status",
                                    "state": "thinking",
                                    "detail": text,
                                    "step_index": len(steps) - 1,
                                }
                        elif kind == "tool_use":
                            step = _tool_step(part)
                            if step is None:
                                continue
                            step_id = str(part.get("id") or part.get("callID") or "")
                            if step_id and step_id in tool_step_indexes:
                                step_index = tool_step_indexes[step_id]
                                steps[step_index] = step
                            else:
                                steps.append(step)
                                step_index = len(steps) - 1
                                if step_id:
                                    tool_step_indexes[step_id] = step_index
                            runtime["status"] = step["tool_name"]
                            for extra in _activity_events(part, step, step_id, runtime, subagent_steps):
                                yield extra
                            status_event: dict[str, Any] = {
                                "type": "status",
                                "state": "tool",
                                "tool_name": step["tool_name"],
                                "detail": step["detail"],
                                "step_state": step["step_state"],
                                "step_index": step_index,
                            }
                            if step["command"]:
                                status_event["command"] = step["command"]
                            if step["output"]:
                                status_event["output"] = step["output"]
                            if step["paths"]:
                                status_event["paths"] = step["paths"]
                            if isinstance(step["exit_code"], int):
                                status_event["exit_code"] = step["exit_code"]
                            yield status_event
                        elif kind == "step_finish":
                            tokens = _as_dict(part.get("tokens"))
                            fresh_in, cache_read, step_out = opencode_step_usage(tokens)
                            if fresh_in + cache_read:  # of the last step: what the conversation carries now
                                usage["context_tokens"] = fresh_in + cache_read + step_out
                            usage["input_tokens"] += fresh_in
                            usage["cache_read_input_tokens"] += cache_read
                            usage["output_tokens"] += step_out
                            cost = part.get("cost")
                            if isinstance(cost, (int, float)):
                                usage["cost_usd"] += float(cost)
                        elif kind == "error":
                            raw = event.get("error")
                            if isinstance(raw, dict):
                                data = _as_dict(raw.get("data"))
                                error = str(
                                    data.get("message")
                                    or raw.get("message")
                                    or raw.get("name")
                                    or ""
                                )
                            else:
                                error = str(raw or event.get("message") or "")
                            if error:
                                break

                    code = proc.returncode if error else await asyncio.wait_for(proc.wait(), timeout)
                    if runtime["cancel_requested"]:
                        yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                        return
                    if code or error or not cid:
                        logger.warning(
                            "OpenCode turn failed after %.1fs (exit=%s, error_event=%s, session=%s)",
                            time.monotonic() - started, code, bool(error), bool(cid),
                        )
                        stderr.seek(max(0, stderr.seek(0, os.SEEK_END) - 2000))
                        detail = stderr.read().decode("utf-8", errors="replace").strip()
                        yield {
                            "type": "error",
                            "message": error
                            or detail
                            or i18n.t("OpenCode ended without completing the turn ({}).", code),
                        }
                        return
                    if malformed_events:
                        logger.warning("OpenCode emitted %d invalid JSON events", malformed_events)
                        yield {"type": "error", "message": i18n.t("OpenCode returned an incomplete answer.")}
                        return
                    if not response.strip():
                        logger.warning("OpenCode finished without response text (steps=%d)", len(steps))
                        yield {"type": "error", "message": i18n.t("OpenCode ended without returning an answer.")}
                        return
                finally:
                    await terminate_process_tree(proc)
                    runtime["active_proc"] = None
        except TimeoutError:
            logger.warning("OpenCode turn timed out after %.1fs", time.monotonic() - started)
            yield {"type": "error", "message": i18n.t("OpenCode did not answer in {} seconds.", timeout)}
            return
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("OpenCode turn failed (%s)", type(exc).__name__)
            yield {"type": "error", "message": i18n.t("Could not run OpenCode: {}", exc)}
            return

        clean_text, downloads = extract_send_files(response.strip(), ctx.download_registry)
        cached = int(usage.get("cache_read_input_tokens") or 0)
        new_tok = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
        usage["new_tokens"] = new_tok
        usage["processed_tokens"] = max(new_tok, new_tok + cached)
        usage["total_tokens"] = new_tok
        if not usage["cost_usd"]:
            usage.pop("cost_usd")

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
        logger.info("OpenCode turn completed in %.1fs", time.monotonic() - started)
        yield {
            "type": "done",
            "conversation_id": cid,
            "response": clean_text,
            "usage": usage,
            "attachments": downloads,
            "duration_seconds": round(time.monotonic() - started, 1),
        }


def _read_openrouter_key() -> str:
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    data_home = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    auth_path = data_home / "opencode" / "auth.json"
    if auth_path.is_file():
        try:
            data = json.loads(auth_path.read_text(encoding="utf-8"))
            entry = data.get("openrouter")
            if isinstance(entry, dict) and str(entry.get("key") or "").strip():
                return str(entry["key"]).strip()
        except (OSError, ValueError):
            pass
    return os.environ.get("OPENROUTER_API_KEY", "").strip()


def _parse_openrouter_usage(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    raw = payload.get("data")
    if not isinstance(raw, dict):
        return []
    data: dict[str, Any] = raw
    limit = data.get("limit")
    remaining = data.get("limit_remaining")
    usage_usd = float(data.get("usage") or 0.0)
    eff_budget = data.get("effective_budget")
    budget: dict[str, Any] = eff_budget if isinstance(eff_budget, dict) else {}
    reset_at = str(budget.get("resets_at") or "")
    reset_kind = str(data.get("limit_reset") or "").strip().lower()
    window = {"daily": "1d", "weekly": "Semanal", "monthly": "30d"}.get(reset_kind, i18n.t("Limit"))
    if isinstance(limit, (int, float)) and limit > 0 and isinstance(remaining, (int, float)):
        pct = max(0, min(100, round(100.0 * float(remaining) / float(limit))))
        return [{
            "group": f"OpenRouter (${float(remaining):.2f} rest.)",
            "window": window,
            "remaining_percent": pct,
            "reset_at": reset_at,
        }]
    return [{
        "group": f"OpenRouter (gasto ${usage_usd:.2f})",
        "window": i18n.t("No limit"),
        "remaining_percent": 100,
        "reset_at": "",
    }]


def _fetch_openrouter_usage(key: str) -> list[dict[str, Any]]:
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return _parse_openrouter_usage(payload)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        logger.debug("Could not check OpenRouter usage: %s", exc)
        return []
