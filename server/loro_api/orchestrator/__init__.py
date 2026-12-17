"""Initial orchestrator (design doc §6): a principal agent talks to the user and may hand concrete
work to an executor agent, turn by turn, up to a round limit.

Everything runs in the Loro server on top of the existing adapters. The principal asks for
work with a validated decision (MCP tool `loro_delegate`, or a text block as fallback); the
server checks it against the profile and only then runs the executor. Nothing in a transcript
is executed just because it appears there. Child turns are "detached": they never move the
user's active session, and the internal conversations stay out of the normal lists.

The package is split by concern and this module re-exports its public names:
- `models`: limits, areas, capabilities, `Delegation`, the team participants and `OrchestratorProfile`.
- `profiles`: `ProfileStore`: named profiles in orchestrator.json, versions and edits made outside Loro.
- `markers`: delegate blocks and rating lines the principal writes, and its cleaned visible answer.
- `prompts`: the principal's context block, the executor's task and the final reviewer's brief.
- `reports`: executor reports: summary for the principal, task status, Loro's own check.
- `store`: `OrchestrationStore` (SQLite): messages, executor sessions, pending reports, proposals.
- `routing`: `choose_executor`, `next_fallback_engine` and `FailureReason`.
- `turns`: `ChildTurn`, `MergeOutcome`, `ParallelTools` and the callables the server provides.
- `parallel`: independent delegations run at the same time in separate working copies.
- `context`: continuity of the principal's conversation: takeover, fresh start, compaction (C-48).
- `workspace`: files a turn touched in the working tree and their Git summary.
- `usage`: unified token counts.
- `loop`: `run_orchestration`, the turn loop.
"""

from __future__ import annotations

from ..quota_errors import remaining_quota_percent
from .context import (
    COMPACTED,
    FRESH,
    NOTICE_ROLE,
    compact_principal,
    context_notice,
    fresh_conversation_prompt,
    fresh_start_pending,
    history_text,
    principal_context,
    takeover_prompt,
    tasks_text,
)
from .loop import (
    run_orchestration,
)
from .markers import (
    MALFORMED_DELEGATION_NOTICE,
    RATING_INSTRUCTION,
    RATINGS,
    clean_principal_answer,
    extract_delegation,
    extract_delegation_request,
    extract_delegation_requests,
    extract_ratings,
)
from .models import (
    AREAS,
    CAPABILITIES,
    CAPABILITY_LABELS,
    CAPABILITY_SHORT,
    CAPABILITY_STATUSES,
    DECISION_MODES,
    DIFFICULTIES,
    ENGINE_NAMES,
    EXECUTOR_COSTS,
    MAX_EXECUTORS,
    MAX_INSTRUCTION,
    MAX_PARALLEL,
    MAX_PROFILE_VERSIONS,
    MAX_REPORT_TO_PRINCIPAL,
    MAX_ROUNDS_LIMIT,
    PARTICIPANT_MODES,
    QUOTA_POLICIES,
    REPORT_SECTION_LIMIT,
    CapabilitySetting,
    Delegation,
    Executor,
    OrchestratorProfile,
    Participant,
    capability_status,
    capability_still_open,
    missing_capabilities_text,
    strip_proposed_capabilities,
)
from .profiles import (
    ProfileStore,
    load_profile,
    save_profile,
)
from .prompts import (
    ASK_USER_INSTRUCTION,
    REVIEW_FIX,
    executor_prompt,
    executor_time_note,
    principal_instructions,
    review_prompt,
)
from .reports import (
    TASK_STATUSES,
    UNSTRUCTURED_REPORT_LIMIT,
    check_command,
    checked_note,
    clip_middle,
    not_run_note,
    parse_report,
    report_prompt,
    report_status,
    run_check,
    status_label,
)
from .routing import (
    FailureReason,
    choose_executor,
    describe_assignment,
    next_fallback_engine,
    rejections_text,
)
from .store import (
    SCHEMA_VERSION,
    OrchestrationStore,
    offer_sent_files,
)
from .turns import (
    ChildTurn,
    FilesChanged,
    MergeOutcome,
    ParallelTools,
    ProbeCapabilities,
    QuotaRemaining,
    RunChild,
    Snapshot,
)
from .usage import (
    usage_meta,
)
from .workspace import (
    changed_file_context,
    workdir_snapshot,
)

__all__ = [
    "AREAS",
    "ASK_USER_INSTRUCTION",
    "CAPABILITIES",
    "CAPABILITY_LABELS",
    "CAPABILITY_SHORT",
    "CAPABILITY_STATUSES",
    "COMPACTED",
    "CapabilitySetting",
    "ChildTurn",
    "DECISION_MODES",
    "DIFFICULTIES",
    "Delegation",
    "ENGINE_NAMES",
    "EXECUTOR_COSTS",
    "Executor",
    "FRESH",
    "FailureReason",
    "FilesChanged",
    "MALFORMED_DELEGATION_NOTICE",
    "MAX_EXECUTORS",
    "MAX_INSTRUCTION",
    "MAX_PARALLEL",
    "MAX_PROFILE_VERSIONS",
    "MAX_REPORT_TO_PRINCIPAL",
    "MAX_ROUNDS_LIMIT",
    "MergeOutcome",
    "NOTICE_ROLE",
    "OrchestrationStore",
    "OrchestratorProfile",
    "PARTICIPANT_MODES",
    "ParallelTools",
    "Participant",
    "ProbeCapabilities",
    "ProfileStore",
    "QUOTA_POLICIES",
    "QuotaRemaining",
    "RATINGS",
    "RATING_INSTRUCTION",
    "REPORT_SECTION_LIMIT",
    "REVIEW_FIX",
    "RunChild",
    "SCHEMA_VERSION",
    "Snapshot",
    "TASK_STATUSES",
    "UNSTRUCTURED_REPORT_LIMIT",
    "capability_status",
    "capability_still_open",
    "changed_file_context",
    "checked_note",
    "choose_executor",
    "describe_assignment",
    "clean_principal_answer",
    "clip_middle",
    "compact_principal",
    "context_notice",
    "executor_prompt",
    "executor_time_note",
    "extract_delegation",
    "extract_delegation_request",
    "extract_delegation_requests",
    "extract_ratings",
    "fresh_conversation_prompt",
    "fresh_start_pending",
    "history_text",
    "load_profile",
    "missing_capabilities_text",
    "next_fallback_engine",
    "offer_sent_files",
    "parse_report",
    "principal_context",
    "principal_instructions",
    "rejections_text",
    "remaining_quota_percent",
    "report_prompt",
    "report_status",
    "review_prompt",
    "check_command",
    "not_run_note",
    "run_check",
    "run_orchestration",
    "save_profile",
    "status_label",
    "strip_proposed_capabilities",
    "takeover_prompt",
    "tasks_text",
    "usage_meta",
    "workdir_snapshot",
]
