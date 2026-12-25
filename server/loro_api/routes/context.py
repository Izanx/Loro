"""What the route modules share: the services, stores and helpers `create_app` builds once."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fastapi.responses import JSONResponse, StreamingResponse

    from ..activity_service import ActivityService
    from ..adapters import AgentAdapter
    from ..artifact_gallery import ArtifactGallery
    from ..capability_probe import ProbeStore
    from ..case_bank import CaseBank
    from ..config import ConfigManager
    from ..conversation_copies import CopyStore
    from ..conversation_notes import ConversationNotes
    from ..devices import DeviceStore
    from ..helper_engine import HelperEngine
    from ..knowledge_service import KnowledgeService
    from ..knowledge_store import KnowledgeStore
    from ..local_speech import LocalSpeech
    from ..orchestrator.store import OrchestrationStore
    from ..prompt_store import PromptStore
    from ..recency import ProjectUse
    from ..run_service import RunService
    from ..run_slots import RunSlots
    from ..scheduler import ScheduleStore
    from ..session_store import SessionStore
    from ..task_contract import ContractStore
    from ..task_state import TaskStateStore
    from ..team_history import TeamHistory
    from ..team_triggers import Triggers
    from ..turn_copies import TurnCopies
    from ..turn_knowledge import TurnKnowledge
    from ..turn_pipeline import TurnPipeline
    from ..usage_service import UsageService


class ServerContext:
    """The objects `create_app` builds, by the name they have there. A route module takes what it uses."""

    cfg_mgr: ConfigManager
    awake: Any  # keep_awake.AwakeHolder: keeps the computer from idle sleep while the server runs
    device_store: DeviceStore
    schedules: ScheduleStore
    on_restart_requested: Callable[[], None] | None
    ensure_registered_project: Callable[[Path], Awaitable[Path]]
    ensure_agent_folder: Callable[[Path], Awaitable[Path]]
    opened_roots: Callable[[], Awaitable[list[Path]]]
    download_registry: dict[str, Path]
    local_speech: LocalSpeech
    project_use: ProjectUse
    session: SessionStore
    state_lock: asyncio.Lock
    load_state: Callable[[], dict[str, Any]]
    save_state: Callable[[dict[str, Any]], None]
    add_recent_workdir: Callable[[dict[str, Any], str], None]
    workspace_root: Callable[[str], Awaitable[Path]]
    workspace_write_lock: asyncio.Lock
    _resolve_git_workdir: Callable[[str | None], Awaitable[Path]]
    _run_git_cmd: Callable[..., Awaitable[tuple[int, str, str]]]
    _git_toplevel: Callable[[Path], Awaitable[Path]]
    adapter_for: Callable[..., AgentAdapter]
    get_adapter: Callable[..., AgentAdapter]
    patch_adapter: Callable[..., Any]
    slots: RunSlots
    terminals: Any
    previews: Any
    preview_ports: Any
    copies: CopyStore
    orchestrations: OrchestrationStore
    principal_context_stream: Callable[[str, str, bool], Awaitable[StreamingResponse | JSONResponse]]
    team_board: Any  # team_board.TeamBoard: what each background executor is doing (64)
    foreground_board: Any  # team_board.TeamBoard: the executors of a turn in the foreground (ORQ-VISTA)
    team_talk: Any  # team_talk.TeamTalk: what the team says to each other (CAP-13)
    metrics: Any
    task_store: Any
    background_tasks: set[asyncio.Task[None]]
    knowledge: KnowledgeService
    knowledge_store: KnowledgeStore
    prompt_store: PromptStore
    capability_probes: ProbeStore
    # The shared services (REV-068): what used to be looked up late by name (`later`).
    activity: ActivityService  # what is working, the activity notice and «Waiting for you»
    runs: RunService  # reserve, launch, follow and stop turns
    usage: UsageService  # each engine's quota and recent failures
    turns: TurnPipeline  # the core of a chat turn (REV-057)
    turn_copies: TurnCopies
    turn_knowledge: TurnKnowledge
    artifact_gallery: ArtifactGallery  # the artifacts of each project (CAP-23)
    task_state: TaskStateStore  # where the agents write down where a long task stands
    corrections: Any  # corrections.CorrectionStore: the owner's reasons for rejecting a change
    learner: Any  # corrections.Learner: from similar reasons to one pending rule
    contracts: ContractStore  # executable task contracts: criteria the owner approved, checked after each turn
    helper: HelperEngine  # who does Loro's small jobs: none, or an engine and model the owner chose
    team_triggers: Triggers  # «Bots»: what wakes a post besides its time
    team_history: TeamHistory  # «Bots»: experience, performance by model and autonomy of each post
    case_bank: CaseBank  # the record of finished tasks (what was asked, the project before and after, the outcome)
    conversation_notes: ConversationNotes  # notes and summaries kept beside each conversation (54)

    def __init__(self, **values: Any) -> None:
        self.__dict__.update(values)

    def __setattr__(self, name: str, value: Any) -> None:  # helpers a route module hands to the next ones
        self.__dict__[name] = value

    def later(self, name: str) -> Callable[..., Any]:
        """A helper another route module hands over when it registers, looked up when called (it may come later)."""
        def call(*args: Any, **kwargs: Any) -> Any:
            return getattr(self, name)(*args, **kwargs)
        call.__name__ = name
        return call

    def __getattr__(self, name: str) -> Any:  # only called for names that were never given
        raise AttributeError(f"ServerContext has no {name!r}: pass it from create_app")
