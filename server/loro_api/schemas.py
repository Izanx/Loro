"""Pydantic request schemas for Loro HTTP endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WorkspaceEntryRequest(BaseModel):
    project: str
    path: str


class WorkspaceOpenRequest(WorkspaceEntryRequest):
    how: Literal["reveal", "edit"] = "reveal"


class WorkspaceSaveRequest(WorkspaceEntryRequest):
    content: str
    revision: str


class WorkspaceCreateRequest(WorkspaceEntryRequest):
    directory: bool = False


class WorkspaceMoveRequest(WorkspaceEntryRequest):
    destination: str


class FolderCreateRequest(BaseModel):
    parent: str = Field(min_length=1, max_length=4096)
    name: str = Field(min_length=1, max_length=255)
    git: bool = False


class WorkspaceArchiveRequest(BaseModel):
    project: str
    paths: list[str] = Field(min_length=1, max_length=100)


class SessionUpdateRequest(BaseModel):
    workdir: str | None = None
    conversation_id: str | None = None
    model: str | None = None
    mode: str | None = None
    effort: str | None = None
    engine: str | None = None
    safe_mode: bool | None = None
    new_session: bool = False


class CompactRequest(BaseModel):
    conversation_id: str | None = None
    engine: str | None = None


class TerminalExecRequest(BaseModel):
    command: str
    workdir: str | None = None
    timeout: int = 30


class ConversationMetaRequest(BaseModel):
    title: str | None = None
    pinned: bool | None = None
    archived: bool | None = None


class ConversationNotesRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=4_000)
    include_notes: bool | None = None


class ConversationAssistRequest(BaseModel):
    """Summarise or retitle a conversation: `use_model` spends one small turn of its engine, otherwise it is local."""
    use_model: bool = False


class HandoffPreviewRequest(BaseModel):
    engine: str
    conversation_id: str
    goal: str | None = None
    max_chars: int = Field(default=12_000, ge=1_000, le=50_000)


class ScheduleRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20_000)
    project: str = Field(min_length=1)
    engine: str = Field(max_length=64)
    model: str | None = None
    effort: str | None = None
    mode: str | None = None
    kind: str = Field(max_length=10)
    at: str = Field(default="", max_length=32)
    time: str = Field(default="", max_length=8)
    weekday: int = 0
    every: int = 1
    same_conversation: bool = False  # every run goes on in the conversation the first one started
    only_if_changed: bool = False  # 66: skipped (no quota) while the project is as it was at the last run
    # «Bots»: a name makes the task a post. None keeps what the task had (an older client editing it).
    name: str | None = Field(default=None, max_length=200)
    template: str | None = Field(default=None, max_length=32)
    mandate: dict[str, Any] | None = None
    report: dict[str, Any] | None = None
    events: list[str] | None = Field(default=None, max_length=12)  # what wakes the post besides its time
    avatar: str | None = Field(default=None, max_length=32)  # its face in «Bots» (team_posts.AVATARS)
    enabled: bool | None = None  # False creates it paused (a template); ignored when editing


class QuotaResumeRequest(BaseModel):
    """65: carry on in this conversation on its own when its engine's quota comes back."""
    conversation_id: str = Field(min_length=1, max_length=128)
    engine: str = Field(max_length=64)
    project: str = Field(min_length=1)
    reset_at: str = Field(min_length=10, max_length=40)  # ISO 8601, as the quota notice says it


class ScheduleToggle(BaseModel):
    enabled: bool


class CleanRequest(BaseModel):
    category: str = Field(max_length=32)


class BranchMessage(BaseModel):
    role: str = Field(max_length=20)
    text: str = Field(max_length=200_000)


class BranchRequest(BaseModel):
    messages: list[BranchMessage] = Field(min_length=1, max_length=1000)


class RelayPrepareRequest(BaseModel):
    request_id: str = Field(min_length=8, max_length=128)
    source_engine: str
    source_conversation_id: str
    target_engine: str
    title: str = Field(min_length=1, max_length=200)
    goal: str = Field(min_length=1, max_length=4_000)
    approved_packet: str = Field(min_length=1, max_length=50_000)
    target_model: str | None = None
    target_effort: str | None = None
    target_workdir: str = Field(min_length=1)


class ChatRequest(BaseModel):
    prompt: str
    model: str | None = None
    mode: str | None = None
    effort: str | None = None
    workdir: str | None = None
    conversation_id: str | None = None
    image_ids: list[str] = []
    engine: str | None = None
    contract_id: str = Field(default="", max_length=64)  # the task contract the owner approved for this request


class TtsRequest(BaseModel):
    text: str
    voice: str = "es-ES-AlvaroNeural"
    rate: str = "+10%"
    pitch: str = "+0Hz"


class SetupConfigRequest(BaseModel):
    backup_every_hours: int | None = None
    language: str | None = None
    host: str | None = None
    port: int | None = None
    public_url: str | None = None
    notify_webhook_url: str | None = None
    # Partial per-engine settings, e.g. {"claude": {"permission": "auto"}}.
    engines: dict[str, dict[str, Any]] | None = None
    default_workdir: str | None = None
    projects_dirs: list[str] | str | None = None
    allow_remote_terminal: bool | None = None
    behind_proxy: bool | None = None
    allow_cloud_voice: bool | None = None
    keep_awake: bool | None = None
    sandbox_turns: bool | None = None
    artifact_kinds: list[str] | None = None
    copy_changes: Literal["approve", "branch"] | None = None
    onboarding_completed: bool | None = None
    tls_mode: str | None = None
    tls_cert_path: str | None = None
    tls_key_path: str | None = None


class AutostartRequest(BaseModel):
    enabled: bool


class ImportConversationRequest(BaseModel):
    conversation_id: str


class GitWorkdirRequest(BaseModel):
    workdir: str | None = None


class TurnRestoreRequest(GitWorkdirRequest):
    conversation_id: str = Field(min_length=1, max_length=128)
    index: int = Field(ge=0)
    reason: str = Field(default="", max_length=300)  # «Why?» (optional): kept only with «Propose rules from my corrections»


class PullRequestCreate(GitWorkdirRequest):
    title: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=20_000)


class PullRequestMerge(GitWorkdirRequest):
    method: Literal["squash", "merge", "rebase"] = "squash"


class GitCommitRequest(BaseModel):
    workdir: str | None = None
    title: str
    description: str | None = None
    push: bool = False


class GitRevertRequest(BaseModel):
    workdir: str | None = None
    path: str


class SessionDiffActionRequest(BaseModel):
    conversation_id: str | None = None
    engine: str | None = None
    workdir: str | None = None
    path: str | None = None


class AuthSessionReq(BaseModel):
    token: str = Field(max_length=512)


def _none_as_empty(value: Any) -> Any:
    return "" if value is None else value


class PairRequest(BaseModel):
    """The body of POST /pair; a missing or empty field simply fails the pairing (401), as before."""

    model_config = ConfigDict(coerce_numbers_to_str=True)
    code: str = Field(default="", max_length=64)
    name: str = Field(default="", max_length=200)

    _clean = field_validator("code", "name", mode="before")(_none_as_empty)


class RenameDeviceRequest(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    name: str = ""

    _clean = field_validator("name", mode="before")(_none_as_empty)


class PermissionDecisionRequest(BaseModel):
    approved: bool
    request_id: str | None = None
    remember: bool = False
    # UX-1: when rejecting, what the agent should do instead; it reaches the agent where its CLI can hear it.
    explanation: str = Field(default="", max_length=1000)


class GitStageRequest(GitRevertRequest):
    staged: bool


class GitRemoteRequest(GitWorkdirRequest):
    action: Literal["fetch", "pull"]


class GitStashRequest(GitWorkdirRequest):
    action: Literal["push", "pop", "drop"]
    ref: str = ""
    id: str = ""


class GitHunkRequest(GitWorkdirRequest):
    path: str
    hunk: str
    action: Literal["stage", "unstage", "discard"]


class GitWorktreeRequest(GitWorkdirRequest):
    action: Literal["add", "remove"]
    branch: str = ""
    path: str = ""


class GitBranchRequest(GitWorkdirRequest):
    branch: str
    create: bool = False


class GitBranchAtRequest(GitWorkdirRequest):
    """REPO-2: a new branch at a commit of the history, optionally switching to it."""
    name: str = Field(min_length=1, max_length=200)
    commit: str = Field(min_length=7, max_length=64)
    switch: bool = False


class GitBranchDeleteRequest(GitWorkdirRequest):
    name: str = Field(min_length=1, max_length=200)


class TerminalSessionRequest(BaseModel):
    project: str
    name: str = Field(default="", max_length=80)  # empty: the route names it «Console» in the request's language


class TerminalInputRequest(BaseModel):
    project: str
    text: str = Field(max_length=8192)


class TerminalResizeRequest(BaseModel):
    project: str
    rows: int = Field(ge=8, le=300)
    columns: int = Field(ge=20, le=500)


class TerminalProfileRequest(BaseModel):
    project: str
    name: str = Field(min_length=1, max_length=80)
    command: str = Field(min_length=1, max_length=2000)
    confirm: bool = False


class PortPreviewRequest(BaseModel):
    project: str
    port: int = Field(ge=1, le=65535)


class MemoryCreateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    scope: str = "general"
    project: str | None = None
    category: str = "otro"
    title: str = Field(default="", max_length=120)
    # Save even if a similar memory exists (the client already showed it to the user).
    force: bool = False


class MemoryUpdateRequest(BaseModel):
    text: str | None = Field(default=None, max_length=2000)
    scope: str | None = None
    project: str | None = None
    category: str | None = None
    title: str | None = Field(default=None, max_length=120)
    # When approving a proposal similar to (or contradicting) an existing memory: keep both.
    keep_both: bool = False


class SkillProposalRequest(BaseModel):
    name: str = Field(min_length=2, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=50_000)
    scope: str = "project"
    project: str | None = None
    source_memory_id: str | None = None
    source_memory_ids: list[str] = Field(default_factory=list, max_length=100)
    overwrite: bool = False


class SkillCandidate(BaseModel):
    """A result of the skill search, as the client got it: only the address is used, and it is checked."""
    source: str = Field(max_length=40)
    ref: str = Field(max_length=300)
    name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=2000)
    raw_url: str = Field(default="", max_length=600)


class McpCandidate(BaseModel):
    """An MCP server of the search: only its registry name is used, and the entry is read again from the registry."""
    ref: str = Field(max_length=300)


class McpInstallRequest(McpCandidate):
    """C-100: install a registry server, switched off. `confirmed` is the owner accepting that it runs code."""
    package: int = Field(default=0, ge=0, le=20)
    remote: int | None = Field(default=None, ge=0, le=20)
    values: dict[str, str] = Field(default_factory=dict)
    confirmed: bool = False


class McpEnableRequest(BaseModel):
    on: bool = True
    everywhere: bool = False
    project: str | None = None


class McpKeysRequest(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)


class SkillInstallRequest(SkillCandidate):
    scope: str = "project"
    project: str | None = None


class KnowledgeImportRequest(BaseModel):
    project: str | None = None
    memories: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)
    skills: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


class SkillProposalUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, max_length=50_000)
    scope: str | None = None
    project: str | None = None
    keep_memories: bool | None = None


class SkillToggleRequest(BaseModel):
    enabled: bool


class SkillSourceRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
