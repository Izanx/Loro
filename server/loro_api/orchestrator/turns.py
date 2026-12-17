"""Types shared by the turn loop and the parallel batch: a child turn, the outcome of a merge and
the callables the server provides."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import Executor, OrchestratorProfile, Participant


@dataclass
class ChildTurn:
    """What the server needs to run one child turn."""

    role: str  # "principal" | "executor"
    participant: Participant
    conversation_id: str | None
    prompt: str
    turn_id: str
    round_no: int
    executor_blocked: bool = False
    # Task 73: the principal's plan turn. The engine only reads and its delegations become the plan.
    read_only: bool = False
    # Filled by the server's runner: delegation requested through MCP during the turn.
    mcp_delegations: list[dict[str, Any]] = field(default_factory=list)
    # Ratings of reviewed delegations sent through MCP during the turn: (id, rating, reason).
    mcp_ratings: list[tuple[str, str, str]] = field(default_factory=list)
    # Questions for the user sent through loro_ask_user: shown as a card when the turn ends (C-44).
    mcp_questions: list[dict[str, Any]] = field(default_factory=list)
    # Files sent through loro_send_file during the turn (C-47): they join the done's attachments.
    mcp_attachments: list[dict[str, Any]] = field(default_factory=list)
    # Where each sent file lives (attachment id → path), so a reopened orchestration can offer it again.
    attachment_paths: dict[str, str] = field(default_factory=dict)
    # The profile in force for this turn (it changes after a substitution).
    profile: OrchestratorProfile | None = None
    # Where the child works (a separate copy for parallel delegations) and whether it gets its
    # own run state instead of the server's single one.
    workdir: str | None = None
    isolated: bool = False
    # The task an executor works on (64: its progress notes reach the live team board).
    delegation_id: str = ""
    # Files attached by the user: given natively to the first principal turn of a request.
    file_paths: list[Path] = field(default_factory=list)
    file_suffix: str = ""


RunChild = Callable[[ChildTurn], AsyncIterator[dict[str, Any]]]
QuotaRemaining = Callable[[str, str], Awaitable[int | None]]


@dataclass
class MergeOutcome:
    """What came of bringing a parallel delegation's copy back (server: `worktrees.merge`)."""

    applied: bool
    message: str
    files: list[str]
    kept: str = ""  # path of the patch with what did not go in
    outside_applied: list[str] = field(default_factory=list)
    outside_kept: list[str] = field(default_factory=list)
    commits: int = 0
    commits_note: str = ""
    conflicts: list[str] = field(default_factory=list)  # files the three-way merge could not join (C-43)
    conflicts_dir: str = ""  # folder with their three versions: base/, executor/ and current/
    cancelled: bool = False
    stop_reason: str | None = None  # None when the owner did not stop this individual task
    kept_files: list[str] = field(default_factory=list)  # every file in the saved patch


@dataclass
class ParallelTools:
    """Separate working copies for parallel delegations (server: `worktrees.py`)."""

    create: Callable[[str], Awaitable[Any]]  # name -> tree with a `.workdir`
    # (tree, delegation id, apply=, scope=, busy=, cancel_event=) -> MergeOutcome (or the older 4-tuple
    # (applied, message, changed files, kept patch path)). `apply=False` (a failed or cancelled child)
    # only keeps its patch for review, never touches the project.
    finish: Callable[..., Awaitable[Any]]
    remove: Callable[[Any], Awaitable[None]]
    # C-49: runs a delegation's «Comprobación» in the project folder once its work is merged; None = never.
    check: Callable[[str], Awaitable[str]] | None = None
    fresh_quota_remaining: QuotaRemaining | None = None
FilesChanged = Callable[[list[dict[str, Any]]], list[str]]
Snapshot = Callable[[], Awaitable[dict[str, tuple[int, int]]]]
# C-55: (executor, project, capabilities not confirmed yet) -> why it failed the minimal test, "" if it passed
# or could not be tested (only «No» blocks).
ProbeCapabilities = Callable[["Executor", str, list[str]], Awaitable[str]]


def _ran_model(init_event: dict[str, Any]) -> str:
    """The model an engine says it started with; empty when it only says «default»."""
    model = str(init_event.get("model") or "").strip()
    return "" if model.lower() in {"default", ""} else model
