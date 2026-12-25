"""Loro's own MCP server (stdio), launched by an engine for one agent turn (section 4.7).

Run as `Loro --mcp-stdio <grant.json>`. The grant file (mode 0600, deleted when the turn
ends) holds the local API URL and a token limited to that turn; the token never appears on a
command line. This process holds no data and writes nothing: every tool call is forwarded to
`POST /mcp/call`, where the server checks the grant and logs the call.

Dependency-free on purpose: newline-delimited JSON-RPC 2.0 over stdin/stdout, as MCP specifies
for the stdio transport. Nothing else may be written to stdout.
"""

from __future__ import annotations

import json
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import i18n

PROTOCOL_VERSION = "2025-06-18"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "loro_list_knowledge",
        "description": (
            i18n.mark("Searches Loro's shared memory and the available skills. Use it only if the context you already got this turn does not cover what you need.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Palabras clave (opcional)."}},
        },
    },
    {
        "name": "loro_read_memory",
        "description": i18n.mark("Reads a whole Loro memory by its id."),
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    },
    {
        "name": "loro_read_skill",
        "description": i18n.mark("Reads the whole content of a Loro skill (procedure) by its id."),
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    },
    {
        "name": "loro_propose_memory",
        "description": (
            i18n.mark("Proposes saving something useful for the future (how something is done here, a pitfall, a user preference, a decision and why, where something is, or a dead end: what was tried and failed). For a dead end use the category «descartado» and write it as «Tried: … · Failed because: … · Instead: …». It stays pending until the user approves it. Never include secrets or passing state.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "maxLength": 2000},
                "scope": {"type": "string", "enum": ["project", "general"]},
                "category": {
                    "type": "string",
                    "enum": ["entorno", "trampa", "preferencia", "decision", "ubicacion", "descartado", "otro"],
                },
                "replaces_id": {"type": "string", "description": i18n.mark("id of the memory this text updates, when the user asks to change one")},
            },
            "required": ["text", "scope", "category"],
        },
    },
    {
        "name": "loro_propose_skill",
        "description": (
            i18n.mark("Proposes creating a skill (a reusable procedure, e.g. how to build and deploy this project) when something is too long for a memory. Nothing is created: the user reviews content, scope and path before approving. Never include secrets.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": i18n.mark("lowercase and hyphens, e.g. build-deploy")},
                "description": {"type": "string", "description": i18n.mark("when it should be used")},
                "content": {"type": "string", "description": i18n.mark("the procedure in Markdown")},
                "scope": {"type": "string", "enum": ["project", "general"]},
                "memory_ids": {"type": "array", "items": {"type": "string"}, "description": i18n.mark("ids of the memories gathered into this skill; they are retired when the user creates it")},
                "update_existing": {"type": "boolean", "description": i18n.mark("true to replace the skill with this name, when the user asks to update it")},
            },
            "required": ["name", "description", "content", "scope"],
        },
    },
    {
        "name": "loro_propose_orchestrator_profile",
        "description": (
            i18n.mark("Proposes a new orchestrator profile with name, principal, executor team, decision mode (quality/balanced/economy) and reserves; in a normal chat or as the principal of an orchestration (not as an executor). It never overwrites the active profile or confirms capabilities ('yes'): the user reviews it before saving.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": i18n.mark("Profile name, e.g. Fast and cheap")},
                "summary": {"type": "string", "description": i18n.mark("Short summary of what this profile is for")},
                "profile": {"type": "object", "description": i18n.mark("Object with the structure of OrchestratorProfile. Simplest form: principal {engine, model, effort}; executors [{id, engine, model, effort, role: simple, all or complex, mode: auto or plan}]; decision_mode; quota_reserve (none, some or plenty); max_parallel; final_review; background. Loro fills in the aptitudes, the cost, the reserves and the backup engines.")},
            },
            "required": ["name", "profile"],
        },
    },
    {
        "name": "loro_read_report",
        "description": (
            i18n.mark("Only for the principal agent of an orchestration: read an executor's full report when the summary you got is not enough. Long ones come in parts: ask for the next with `from`.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"delegation_id": {"type": "string"}, "from": {"type": "integer", "minimum": 0}},
            "required": ["delegation_id"],
        },
    },
    {
        "name": "loro_team_status",
        "description": (
            i18n.mark("Only for the principal agent of an orchestration: what each executor working in the background is doing now (task, minutes, current step, last progress note, whether it waits for a permission), plus the team's open questions, notes and decisions to review. Read only.")
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "loro_team_message",
        "description": (
            i18n.mark("Only for the principal agent of an orchestration: write a short message to an executor that is working now (its task id from loro_team_status). Claude Code hears it at once; other engines read it from their inbox. Only for what changes its work; at most 5 per task.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"delegation_id": {"type": "string"}, "text": {"type": "string", "maxLength": 300}},
            "required": ["delegation_id", "text"],
        },
    },
    {
        "name": "loro_close_decision",
        "description": (
            i18n.mark("Only for the principal agent of an orchestration: close a decision an executor took without an answer, once you checked it against the code (or delegated a fix), with a short note.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"decision_id": {"type": "string"}, "note": {"type": "string", "maxLength": 300}},
            "required": ["decision_id"],
        },
    },
    {
        "name": "loro_ask_principal",
        "description": (
            i18n.mark("Only for an executor of an orchestration, and only for a blocking decision: leaving your scope, choosing between two designs that matter, something destructive or hard to undo, or an ambiguous task. It does not wait: go on with another part and read the answer with loro_team_inbox. At most 5 per task.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "maxLength": 500},
                "options": {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": 4},
                "why": {"type": "string", "enum": ["scope", "design", "destructive", "ambiguous"]},
            },
            "required": ["question", "why"],
        },
    },
    {
        "name": "loro_team_note",
        "description": (
            i18n.mark("Only for an executor of an orchestration: leave a short note on the team board when it affects the others (a changed signature, a file not to touch). At most 5 per task.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "maxLength": 300}},
            "required": ["text"],
        },
    },
    {
        "name": "loro_team_inbox",
        "description": (
            i18n.mark("Only for an executor of an orchestration: what reached you since you last looked (answers to your questions, messages from the principal, notes of the others). It never waits.")
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "loro_team_decision",
        "description": (
            i18n.mark("Only for an executor of an orchestration: record what you chose for a question nobody answered in time (the most prudent option, the easiest to undo), with the files and lines it touched (path:10-20). The principal reviews it.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question_id": {"type": "string"},
                "chosen": {"type": "string", "maxLength": 300},
                "files": {"type": "array", "items": {"type": "string"}, "maxItems": 10},
            },
            "required": ["question_id", "chosen"],
        },
    },
    {
        "name": "loro_rate_delegation",
        "description": (
            i18n.mark("Only for the principal agent of an orchestration: rate a task you just reviewed (bien, regular or mal) with a short reason. It helps adjust the team; do not mention it to the user.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "delegation_id": {"type": "string"},
                "rating": {"type": "string", "enum": ["bien", "regular", "mal"]},
                "reason": {"type": "string", "maxLength": 200},
            },
            "required": ["delegation_id", "rating"],
        },
    },
    {
        "name": "loro_delegate",
        "description": (
            i18n.mark("Only in Loro orchestrations and only for the principal agent: gives concrete work to the executor. The executor does not see your conversation, so the instruction must be self-contained. Loro starts it when you finish your answer.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "instruction": {"type": "string", "maxLength": 8000},
                "title": {"type": "string", "maxLength": 80, "description": i18n.mark("Short title of the task for the team views, with the task code first if there is one, e.g. «C-56 · states that do not refresh»")},
                "executor": {"type": "string", "description": i18n.mark("Id of the preferred executor; empty = default")},
                "reason": {"type": "string", "maxLength": 300},
                "area": {"type": "string", "enum": ["interfaz", "codigo-complejo", "codigo-sencillo", "comandos", "revision", "pruebas", "documentacion", "investigacion", "refactor"]},
                "difficulty": {"type": "string", "enum": ["baja", "media", "alta"]},
                "writes": {"type": "boolean"},
                "required_capabilities": {"type": "array", "items": {"type": "string"}},
                "scope": {"type": "array", "items": {"type": "string"}, "description": i18n.mark("Relative folders or files it will touch; essential to run several tasks at once")},
                "continues": {"type": "string"},
                "verification": {"type": "string", "maxLength": 600, "description": i18n.mark("Command the executor must run to prove it works; its real output goes in the report")},
                "constraints": {"type": "string", "maxLength": 600, "description": i18n.mark("What the executor must not touch")},
                "id": {"type": "string", "maxLength": 32, "description": i18n.mark("Short id of this task in this turn (lowercase letters, digits, - or _), so that another task can wait for it")},
                "after": {"type": "array", "items": {"type": "string"}, "maxItems": 10,
                          "description": i18n.mark("Ids of tasks you already delegated in this turn that must end as done before this one starts; Loro starts it on its own")},
            },
            "required": ["instruction"],
        },
    },
    {
        "name": "loro_ask_user",
        "description": (
            i18n.mark("Only for the principal agent of an orchestration: asks the user a question shown as a card with options (web, phone and Live). Use it instead of asking in your text when you need a decision. Mark the option you recommend. After calling it, end your turn; the answer arrives as the user's next message.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "maxLength": 300},
                "options": {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": 8,
                            "description": i18n.mark("Possible answers; empty = free answer only")},
                "multi_select": {"type": "boolean", "description": i18n.mark("The user may pick several options")},
                "recommended": {"type": "string", "description": i18n.mark("The option you recommend (exactly as written in options)")},
                "allow_free_text": {"type": "boolean", "description": i18n.mark("The user may also write their own answer (default true)")},
            },
            "required": ["question"],
        },
    },
    {
        "name": "loro_previous_conversation",
        "description": (
            i18n.mark("In a handover, reads fragments of the previous conversation of the task (already cleaned). Use it only if the summary you got is not enough. Ask for more with the returned cursor.")
        ),
        "inputSchema": {"type": "object", "properties": {"cursor": {"type": "integer", "minimum": 0}}},
    },
    {
        "name": "loro_git",
        "description": (
            i18n.mark("Safe Git operations in the turn's repository (checks branch and worktree, blocks secrets and temporary files). merge and push require confirm_risky=true.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "diff", "commit", "branch", "merge", "push"]},
                "message": {"type": "string", "description": i18n.mark("Commit message (action=commit only)")},
                "files": {"type": "array", "items": {"type": "string"}, "description": "Rutas relativas opcionales (diff/commit)"},
                "branch": {"type": "string", "description": i18n.mark("Branch name (branch/merge)")},
                "confirm_risky": {"type": "boolean", "description": i18n.mark("Explicit confirmation for merge or push")},
            },
            "required": ["action"],
        },
    },
    {
        "name": "loro_project_action",
        "description": (
            i18n.mark("Runs the official project action (lint, test, build or deploy) from .loro.json or autodetection, and returns a short summary. deploy requires confirm_risky=true.")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lint", "test", "build", "deploy"]},
                "confirm_risky": {"type": "boolean", "description": i18n.mark("Explicit confirmation for deploy")},
            },
            "required": ["action"],
        },
    },
    {
        "name": "loro_send_file",
        "description": i18n.mark("Attaches a server file to the turn result so it can be downloaded on the phone or web."),
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": i18n.mark("Path to the file")}},
            "required": ["path"],
        },
    },
    {
        "name": "loro_search_conversations",
        "description": i18n.mark("Searches previous conversations of this project by keyword."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "loro_server_status",
        "description": i18n.mark("Checks available engines and remaining quotas before delegating or proposing handovers."),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "loro_report_progress",
        "description": (
            i18n.mark("Sends a short milestone in plain language meant to be read aloud in Live during long tasks (only when changing phase, no paths or code).")
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "maxLength": 180},
                "level": {"type": "string", "enum": ["milestone", "warning"]},
            },
            "required": ["message"],
        },
    },
    {
        "name": "loro_save_state",
        "description": i18n.mark(
            "Saves where a long task stands (goal, what is done, what failed, next step) so it can go on after a cut. "
            "Call it when a phase ends or before a risky step; it replaces the previous state of this conversation."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string", "maxLength": 300},
                "done_when": {"type": "array", "items": {"type": "string", "maxLength": 200}, "maxItems": 8},
                "done": {"type": "array", "items": {"type": "string", "maxLength": 200}, "maxItems": 8},
                "failed": {"type": "array", "items": {"type": "string", "maxLength": 200}, "maxItems": 8},
                "next": {"type": "string", "maxLength": 300},
                "notes": {"type": "string", "maxLength": 600},
            },
            "required": ["goal", "next"],
        },
    },
]


class GrantError(RuntimeError):
    pass


def load_grant(path: str) -> dict[str, Any]:
    try:
        grant = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GrantError(i18n.t("Could not read Loro's authorisation: {}", exc)) from exc
    if not isinstance(grant, dict) or not grant.get("url") or not grant.get("token"):
        raise GrantError(i18n.t("Incomplete Loro authorisation"))
    return {"url": str(grant["url"]), "token": str(grant["token"]), "disabled": list(grant.get("disabled") or [])}


def call_server(grant: dict[str, Any], tool: str, arguments: dict[str, Any]) -> tuple[str, bool]:
    request = urllib.request.Request(
        grant["url"].rstrip("/") + "/mcp/call",
        data=json.dumps({"tool": tool, "arguments": arguments}).encode(),
        headers={"Content-Type": "application/json", "X-Loro-Run": grant["token"]},
        method="POST",
    )
    # Loopback only; a self-signed local certificate is expected in native HTTPS mode.
    context = ssl._create_unverified_context() if grant["url"].startswith("https") else None
    # Project actions (lint, tests, builds) take minutes; the server enforces the configured limit.
    wait = 920 if tool == "loro_project_action" else 20
    try:
        with urllib.request.urlopen(request, timeout=wait, context=context) as response:
            body = json.loads(response.read().decode())
            return str(body.get("text", "")), bool(body.get("is_error"))
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode()).get("detail", "")
        except ValueError:
            detail = ""
        return i18n.t("Loro rejected the call ({}): {}", exc.code, detail), True
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return i18n.t("Loro is not answering: {}", exc), True


def handle(message: dict[str, Any], grant: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    msg_id = message.get("id")
    if msg_id is None:  # notification (e.g. notifications/initialized): no reply
        return None
    if method == "initialize":
        requested = (message.get("params") or {}).get("protocolVersion") or PROTOCOL_VERSION
        result: dict[str, Any] = {
            "protocolVersion": requested,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "loro", "version": "1"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        i18n.set_language(str(grant.get("language") or "es"))  # this process has no request to take it from
        result = {"tools": i18n.localize([t for t in TOOLS if t["name"] not in grant.get("disabled", [])])}
    elif method == "tools/call":
        params = message.get("params") or {}
        name = str(params.get("name") or "")
        if name not in {t["name"] for t in TOOLS}:
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32602, "message": i18n.t("Unknown tool: {}", name)}}
        text, is_error = call_server(grant, name, params.get("arguments") or {})
        result = {"content": [{"type": "text", "text": text}], "isError": is_error}
    else:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": i18n.t("Unsupported method: {}", method)}}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _utf8(stream: Any, **options: Any) -> Any:
    """`stream` as UTF-8 text whatever the system default is (Windows gives cp1252: a «→» in a reply would kill the
    process and the engine would see «Connection closed», though the server had done the work)."""
    import io

    try:
        stream.reconfigure(encoding="utf-8", errors="replace", **options)
        return stream
    except (AttributeError, ValueError, OSError):
        buffer = getattr(stream, "buffer", None)
        if buffer is None:
            return stream
        return io.TextIOWrapper(buffer, encoding="utf-8", errors="replace", **options)


def _stdio() -> tuple[Any, Any]:
    """stdin/stdout as UTF-8 text, also in windowed builds (PyInstaller console=False on Windows
    sets sys.stdin/sys.stdout to None even when the engine connected pipes to fds 0 and 1)."""
    import io
    import os

    stdin = sys.stdin if sys.stdin is not None else io.TextIOWrapper(os.fdopen(0, "rb"), encoding="utf-8")
    stdout = sys.stdout if sys.stdout is not None else io.TextIOWrapper(os.fdopen(1, "wb"), encoding="utf-8")
    # `\n` and not `\r\n` on Windows: one JSON message per line.
    return _utf8(stdin), _utf8(stdout, newline="\n")


def serve(grant_path: str) -> int:
    try:
        grant = load_grant(grant_path)
    except GrantError as exc:
        if sys.stderr is not None:
            print(str(exc), file=sys.stderr)
        return 1
    stdin, stdout = _stdio()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply: dict[str, Any] | None = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": i18n.t("Invalid JSON")}}
        else:
            try:
                reply = handle(message, grant) if isinstance(message, dict) else None
            except Exception as exc:  # one failing call must not end the bridge: the engine would lose every tool
                msg_id = message.get("id") if isinstance(message, dict) else None
                reply = {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"}} \
                    if msg_id is not None else None
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
