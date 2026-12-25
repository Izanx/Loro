"""Per-turn grants for Loro's MCP server (section 4.7).

A grant ties every MCP call to the engine, conversation, project and (for relays) task of one
agent turn. Its random token lives in a 0600 file inside Loro's data folder, never on a
command line, and both the grant and its files disappear when the turn ends.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import i18n
from .launch import server_command
from .secret_compare import same_secret

GRANT_TTL_SECONDS = 6 * 3600  # safety net if a turn never reports its end

# How long each engine is told to wait for one of our tools. Longer than the longest project action
# (900 s), so Loro's own limit is the one that applies. Codex and OpenCode give up at 60 s otherwise.
ENGINE_TOOL_WAIT_SECONDS = 930
# Time left for the agent to read a tool's result and answer before its turn is cut.
TURN_MARGIN_SECONDS = 60
# Tools listed only to the principal of an orchestration: everyone else does not even see them
# (the server refuses them anyway, `mcp_tools.py`; listing them only wastes a turn on the error).
PRINCIPAL_ONLY_TOOLS = ("loro_ask_user", "loro_team_message", "loro_close_decision", "loro_delegate",
                        "loro_rate_delegation", "loro_read_report", "loro_team_status")
# Tools hidden from executors only: a chat may still propose an orchestrator profile, an executor may not.
NOT_FOR_EXECUTORS = ("loro_propose_orchestrator_profile",)
# CAP-13: the team's tools of an executor of an orchestration; nobody else sees them.
EXECUTOR_ONLY_TOOLS = ("loro_ask_principal", "loro_team_note", "loro_team_inbox", "loro_team_decision")


def mode_permissions(mode: str | None, safe_mode: bool = False) -> tuple[bool, bool]:
    """(read_only, allow_publish) of an MCP grant for the turn's permission mode.

    Plan is read-only. Publishing (push, deploy) is only for full-permission turns outside safe mode.
    """
    return mode == "plan", mode == "auto" and not safe_mode


def asks_first(mode: str | None, safe_mode: bool = False) -> bool:
    """The owner chose to be asked before the agent runs commands («accept-edits» and safe mode).

    Loro's tools are pre-approved in the engine, so in these modes they ask for themselves (`owner_permission`):
    they must not be the way around that question.
    """
    return mode != "plan" and (safe_mode or mode == "accept-edits")


def mcp_command() -> list[str]:
    """How an engine starts Loro's MCP server: the app binary, `main.py` from source or `-m loro_api` when installed."""
    return [*server_command(), "--mcp-stdio"]


@dataclass
class McpGrant:
    token: str
    engine: str
    workdir: str
    turn_id: str
    grant_path: Path
    claude_config_path: Path
    opencode_config_path: Path
    task_id: str | None = None
    previous: tuple[str, str] | None = None  # (engine, conversation_id) a relay continues from
    conversation_id: str | None = None
    model: str = ""  # the model the turn runs with: a saved task state remembers it to notice a change of model
    proposals: list[dict[str, Any]] = field(default_factory=list)
    skill_proposals: list[dict[str, Any]] = field(default_factory=list)
    notices: list[dict[str, Any]] = field(default_factory=list)  # owner_notices.owner_notice, shown with the done (C-54)
    # Orchestrator: only the principal of an orchestration may delegate; requests land here.
    role: str | None = None
    delegations: list[dict[str, Any]] = field(default_factory=list)
    ratings: list[tuple[str, str, str]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)  # loro_ask_user, shown when the turn ends
    executor_ids: list[str] = field(default_factory=list)
    preview_assignment: Any = None  # C-107: async (Delegation) -> who Loro would give a task to now, and why
    orchestration_id: str = ""  # whose reports the principal may read in full; the executor's own orchestration
    delegation_id: str = ""  # CAP-13: the task an executor works on (its team tools speak for it only)
    plan_only: bool = False  # task 73: a plan turn; its delegations are shown to the user, not run
    attachments: list[dict[str, Any]] = field(default_factory=list)
    last_progress_at: float = 0.0
    live_run: Any = None
    # 64: an executor of an orchestration has no run of its own to show progress: it goes to the team board.
    on_team_progress: Any = None
    read_only: bool = False
    allow_publish: bool = False
    ask_first: bool = False  # the owner is asked (a card) before a tool that writes or runs commands
    sandboxed: bool = False  # SEC84-01: the engine runs inside a sandbox: what Loro runs for it must be approved, it is the way out
    runtime: Any = None  # the turn's runtime, where the card waits for its answer
    deadline: float = 0.0
    disabled_tools: tuple[str, ...] = ()
    api_url: str = ""
    external: list[Any] = field(default_factory=list)  # C-100: servers of others switched on for this project
    created: float = field(default_factory=time.monotonic)

    @property
    def command(self) -> list[str]:
        return [*mcp_command(), str(self.grant_path)]


def _write_private(path: Path, data: dict[str, Any]) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


class McpGrants:
    def __init__(self, directory: Path, external: Any = None) -> None:
        self.directory = directory
        self.external = external  # ExternalMcpStore, or None in tests that do not use it
        self._grants: dict[str, McpGrant] = {}

    def clean_stale_files(self) -> None:
        """Grants do not survive a restart: remove files left by a previous process."""
        if self.directory.is_dir():
            for path in self.directory.glob("run-*.json"):
                path.unlink(missing_ok=True)

    def open(
        self, *, engine: str, workdir: str, turn_id: str, api_url: str,
        task_id: str | None = None, previous: tuple[str, str] | None = None,
        read_only: bool = False, allow_publish: bool = False, disabled_tools: tuple[str, ...] = (),
        turn_seconds: int = 0, with_external: bool = True,
    ) -> McpGrant:
        self._expire()
        self.directory.mkdir(parents=True, exist_ok=True)
        os.chmod(self.directory, 0o700)
        token = secrets.token_urlsafe(32)
        name = f"run-{turn_id[:12]}"
        grant = McpGrant(
            token=token, engine=engine, workdir=workdir, turn_id=turn_id, task_id=task_id, previous=previous,
            grant_path=self.directory / f"{name}.json",
            claude_config_path=self.directory / f"{name}-claude.json",
            opencode_config_path=self.directory / f"{name}-opencode.json",
            read_only=read_only,
            allow_publish=allow_publish,
            # The engine cuts the whole turn at its time limit: tools must finish before that.
            deadline=time.monotonic() + turn_seconds - TURN_MARGIN_SECONDS if turn_seconds else 0.0,
            disabled_tools=tuple(disabled_tools),
            api_url=api_url,
        )
        if self.external is not None and not read_only and with_external:
            # A turn that only reads gets none of them: Loro cannot tell which of their tools write.
            grant.external = self.external.for_workdir(workdir)
        self._write_grant(grant)
        server = {"command": grant.command[0], "args": grant.command[1:]}
        wait_ms = ENGINE_TOOL_WAIT_SECONDS * 1000
        claude: dict[str, Any] = {"loro": {"type": "stdio", "timeout": wait_ms, **server}}
        opencode: dict[str, Any] = {"loro": {"type": "local", "command": grant.command, "enabled": True, "timeout": wait_ms}}
        for ext in grant.external:
            if ext.kind == "remote":
                claude[ext.id] = {"type": "http", "url": ext.url, **({"headers": ext.headers} if ext.headers else {})}
                opencode[ext.id] = {"type": "remote", "url": ext.url, "enabled": True,
                                    **({"headers": ext.headers} if ext.headers else {})}
            else:
                claude[ext.id] = {"type": "stdio", "command": ext.command, "args": ext.args,
                                  **({"env": ext.env} if ext.env else {})}
                opencode[ext.id] = {"type": "local", "command": [ext.command, *ext.args], "enabled": True,
                                    **({"environment": ext.env} if ext.env else {})}
        _write_private(grant.claude_config_path, {"mcpServers": claude})
        _write_private(grant.opencode_config_path, {"$schema": "https://opencode.ai/config.json", "mcp": opencode})
        self._grants[token] = grant
        return grant

    @staticmethod
    def _write_grant(grant: McpGrant) -> None:
        hidden = (*(() if grant.role == "principal" else PRINCIPAL_ONLY_TOOLS),
                  *(() if grant.role == "executor" else EXECUTOR_ONLY_TOOLS),
                  *(NOT_FOR_EXECUTORS if grant.role == "executor" else ()))
        _write_private(grant.grant_path, {"url": grant.api_url, "token": grant.token,
                                       "disabled": list(dict.fromkeys((*grant.disabled_tools, *hidden))),
                                       "language": i18n.language()})

    @staticmethod
    def codex_arguments(grant: McpGrant) -> list[str]:
        """`-c` options that register the external servers for one Codex run. Their keys are NOT here: a command line can be
        read by any process, so Codex is told only the names (`env_vars`) and gets the values in its environment
        (`external_environment`). A remote server with headers cannot be given this way and is left out."""
        out: list[str] = []
        for ext in grant.external:
            if ext.kind == "remote":
                if not ext.headers:
                    out += ["-c", f"mcp_servers.{ext.id}.url={json.dumps(ext.url)}"]
                continue
            out += ["-c", f"mcp_servers.{ext.id}.command={json.dumps(ext.command)}",
                    "-c", f"mcp_servers.{ext.id}.args={json.dumps(ext.args)}"]
            if ext.env:
                out += ["-c", f"mcp_servers.{ext.id}.env_vars={json.dumps(sorted(ext.env))}"]
            out += ["-c", f"mcp_servers.{ext.id}.startup_timeout_sec=30",
                    "-c", f"mcp_servers.{ext.id}.tool_timeout_sec={ENGINE_TOOL_WAIT_SECONDS}"]
            if not grant.ask_first:  # SEC84-02: with «ask me first» the engine asks before each tool of these servers
                out += ["-c", f'mcp_servers.{ext.id}.default_tools_approval_mode="approve"']
        return out

    @staticmethod
    def external_environment(grant: McpGrant) -> dict[str, str]:
        return {name: value for ext in grant.external if ext.kind == "stdio" for name, value in ext.env.items()}

    def make_principal(self, grant: McpGrant) -> None:
        """The grant belongs to the principal of an orchestration: its own tools are listed too.

        Called before the engine starts, which is when Loro's MCP process reads the file.
        """
        grant.role = "principal"
        self._write_grant(grant)

    def make_executor(self, grant: McpGrant, orchestration_id: str, delegation_id: str) -> None:
        """CAP-13: the grant belongs to an executor working on `delegation_id`: the team's tools are listed, and
        they only ever speak for that task of that orchestration. Called before the engine starts."""
        grant.role = "executor"
        grant.orchestration_id = orchestration_id
        grant.delegation_id = delegation_id
        self._write_grant(grant)

    def get(self, token: str) -> McpGrant | None:
        if not token:
            return None
        for known, grant in self._grants.items():
            if same_secret(known, token):
                return grant
        return None

    def close(self, grant: McpGrant | None) -> None:
        if grant is None:
            return
        self._grants.pop(grant.token, None)
        for path in (grant.grant_path, grant.claude_config_path, grant.opencode_config_path):
            path.unlink(missing_ok=True)

    def _expire(self) -> None:
        now = time.monotonic()
        for grant in [g for g in self._grants.values() if now - g.created > GRANT_TTL_SECONDS]:
            self.close(grant)
