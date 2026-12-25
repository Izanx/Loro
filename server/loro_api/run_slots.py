"""Which turns are working right now (CONV-06): one per project, any number of projects at once.

Each turn has its own run state, lock and copy of the session, so the engines need not know about the
others. What a turn writes into the session only moves the shared one if the user is still in that chat.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .live_run import LiveRun

ORCHESTRATOR = "orchestrator"  # the engine id of an orchestration's turn

# Of the shared session, what a turn moves along; the rest of the state only grows.
SESSION_KEYS = ("model", "mode", "effort", "workdir", "conversation_id", "turns", "total_tokens")


def folder_key(path: str) -> str:
    return str(Path(path).expanduser().resolve()) if path else ""


def same_project(first: str, second: str) -> bool:
    """The same folder, or one inside the other: two agents there would edit the same files.

    The home folder and the disk root hold every project, so they only collide with themselves.
    """
    a, b = Path(folder_key(first) or "/"), Path(folder_key(second) or "/")
    if a == b:
        return True
    outer, inner = (a, b) if a in b.parents else (b, a)
    return outer in inner.parents and outer not in (Path(outer.anchor), Path.home().resolve())


class SessionView:
    """The session as it was when a turn started: what the engine reads and writes while it works."""

    def __init__(
        self, state: dict[str, Any], load: Callable[[], dict[str, Any]], save: Callable[[dict[str, Any]], None],
    ) -> None:
        self.shown_as: dict[str, str] = {}  # folder of a copy -> project the shared session names instead
        self.detached = False  # a turn nobody is watching never moves the shared session
        self.keep_mode = False  # a read-only turn beside another one: its plan mode is not the user's choice
        self._view = copy.deepcopy(state)
        self._load = load
        self._save = save

    def load(self) -> dict[str, Any]:
        return copy.deepcopy(self._view)

    @property
    def model(self) -> str:
        """The model the turn runs with ("" for the engine's default), without copying the whole session."""
        return str(self._view.get("model") or "")

    def save(self, state: dict[str, Any]) -> None:
        """Called with the state lock held, like the shared `save_state` it stands for."""
        shared = self._load()
        mine, state = state, self._as_shared(state)
        before = self._as_shared(self._view)
        still_here = not self.detached and (
            shared.get("engine") == before.get("engine")
            and shared.get("conversation_id") == before.get("conversation_id")
            and folder_key(str(shared.get("workdir") or "")) == folder_key(str(before.get("workdir") or ""))
        )
        if still_here:
            shared.update({key: state[key] for key in SESSION_KEYS if key in state
                           and not (self.keep_mode and key == "mode")})
        titles = shared.setdefault("custom_titles", {})
        for conversation_id, title in (state.get("custom_titles") or {}).items():
            titles.setdefault(conversation_id, title)
        recent = shared.get("recent_workdirs") or []
        new = [p for p in state.get("recent_workdirs") or [] if p not in (before.get("recent_workdirs") or [])]
        shared["recent_workdirs"] = [*new, *(p for p in recent if p not in new)][:12]
        conversation_id = state.get("conversation_id")
        if conversation_id and state.get("workdir"):
            folders = shared.setdefault("conversation_workdirs", {}).setdefault(before.get("engine") or "agy", {})
            folders[conversation_id] = state["workdir"]
        self._save(shared)
        self._view = copy.deepcopy(mine)

    def _as_shared(self, state: dict[str, Any]) -> dict[str, Any]:
        folder = folder_key(str(state.get("workdir") or ""))
        recent = [self.shown_as.get(folder_key(p), p) for p in state.get("recent_workdirs") or []]
        return {**state, "workdir": self.shown_as.get(folder, state.get("workdir")), "recent_workdirs": recent}


def is_working(runtime: dict[str, Any]) -> bool:
    """A turn works from the moment it is launched, before its engine says so (`launching`, see RunService.launch)."""
    return bool(runtime.get("running") or runtime.get("launching"))


class RunSlot:
    def __init__(self, project: str, engine: str, conversation_id: str | None, runtime: dict[str, Any],
                 view: SessionView, direct: bool, read_only: bool = False) -> None:
        self.id = uuid.uuid4().hex
        self.started_at = datetime.now(UTC).isoformat()  # clients show how long the turn has been going
        self.project = folder_key(project)  # the folder it works in
        self.origin = self.project  # the project the user opened; they differ when it works in a copy
        self.copy: Any = None
        self.engine = engine
        self.requested_conversation = conversation_id or None
        self.runtime = runtime
        self.view = view
        self.direct = direct  # a chat turn, whose events a client can follow again after a drop
        self.unattended = False  # Loro started it (a post, a scheduled task, a comparison): never «my new chat»
        # Started beside another turn of a busy project, in the engine's plan mode: it only reads, so it blocks
        # nobody, and nobody blocks it but a turn of its own conversation (C-32).
        self.read_only = read_only
        self.lock = asyncio.Lock()
        self.children: list[dict[str, Any]] = []  # run state of parallel orchestration children
        self.cancel_event = asyncio.Event()
        self.live: LiveRun | None = None

    @property
    def conversation_id(self) -> str | None:
        return self.runtime.get("conversation_id") or self.requested_conversation

    def runtimes(self) -> list[dict[str, Any]]:
        return [self.runtime, *self.children]

    def pending_permission_id(self) -> str | None:
        return next((r["pending_permission_id"] for r in self.runtimes() if r.get("pending_permission_id")), None)

    def stopping(self) -> bool:
        return self.cancel_event.is_set() or bool(self.runtime.get("cancel_requested"))


CURRENT_SLOT: contextvars.ContextVar[RunSlot | None] = contextvars.ContextVar("loro_run_slot", default=None)


class RunSlots:
    def __init__(self, shares: Callable[[str], bool] = lambda _folder: False) -> None:
        self.shares = shares  # whether the owner lets that project's chats work in the same folder
        self.maintenance = asyncio.Lock()  # replacing a CLI, switching branch…: no turn starts meanwhile
        self.record_engine_process: Callable[..., None] | None = None
        self.unread: set[str] = set()
        self._slots: list[RunSlot] = []

    def new_runtime(self) -> dict[str, Any]:
        return {"active_proc": None, "cancel_requested": False, "running": False, "conversation_id": None,
                "prompt": "", "status": "", "pending_permission_id": None, "pending_permission_nonce": None,
                "text": "", "steps": [], "waiting_background": 0, "background_labels": [], "loop_notice": None,
                "task_state_resumed": False,
                "unread_cids": self.unread,
                "record_engine_process": self.record_engine_process}

    def all(self) -> list[RunSlot]:
        return list(self._slots)

    def busy(self) -> bool:
        return bool(self._slots) or self.maintenance.locked()

    def blocker(self, project: str, conversation_id: str | None = None) -> RunSlot | None:
        """The turn that keeps a new one from starting there, if any. A conversation never runs twice."""
        return next(iter(self.blockers(project, conversation_id)), None)

    def blockers(self, project: str, conversation_id: str | None = None) -> list[RunSlot]:
        """Every turn that keeps a new one from starting there: that of its own conversation and those holding
        the folder. Stopping only the first one may leave another in the way (C-32)."""
        found = []
        for slot in self._slots:
            if conversation_id and slot.conversation_id == conversation_id:
                found.append(slot)
                continue
            if slot.read_only:
                continue
            shared = self.shares(project) and self.shares(slot.project)
            if same_project(slot.project, project) and not shared:
                found.append(slot)
        return found

    def project_busy(self, project: str) -> bool:
        return self.maintenance.locked() or any(same_project(slot.project, project) for slot in self._slots)

    def reserve(self, project: str, engine: str, conversation_id: str | None, view: SessionView,
                direct: bool = True, read_only: bool = False) -> RunSlot | None:
        # No await between the check and the append: two requests cannot take the same project.
        if self.maintenance.locked():
            return None
        if read_only:  # beside whatever works there, but a conversation never runs twice
            if conversation_id and self.of_conversation(conversation_id) is not None:
                return None
        elif self.blocker(project, conversation_id):
            return None
        if read_only and conversation_id is None and any(  # a new conversation, twice: no way to tell them apart
                slot.read_only and slot.requested_conversation is None and same_project(slot.project, project)
                for slot in self._slots):
            return None
        slot = RunSlot(project, engine, conversation_id, self.new_runtime(), view, direct, read_only)
        self._slots.append(slot)
        return slot

    def release(self, slot: RunSlot) -> None:
        if slot in self._slots:
            self._slots.remove(slot)

    def of_conversation(self, conversation_id: str) -> RunSlot | None:
        """The turn of that conversation. An orchestration's turn is also found by the orchestration's id: its
        principal reports its own engine session as the conversation, and stopping the orchestration by its id
        found nothing, so «Send now» sent into a turn still working (C-32)."""
        return next((slot for slot in self._slots if conversation_id and (
            slot.conversation_id == conversation_id
            or (slot.engine == ORCHESTRATOR and slot.requested_conversation == conversation_id))), None)

    def new_in(self, project: str, engine: str = "") -> RunSlot | None:
        """The newest turn starting a new conversation (not yet named) in that project, and nothing else.
        With `engine`, only one of that engine: a new Codex chat adopted the Claude turn of a post (N-33)."""
        return next((slot for slot in reversed(self._slots)
                     if not slot.requested_conversation and not slot.unattended
                     and (not engine or slot.engine == engine) and same_project(slot.origin, project)), None)

    def pick(self, conversation_id: str | None, project: str, direct: bool = False) -> RunSlot | None:
        """The turn a client means: that of its conversation; of a new one, the one working in its folder;
        otherwise the newest, so a client can say that something is working elsewhere."""
        slots = [slot for slot in self._slots if slot.direct or not direct]
        if conversation_id:
            found = next((slot for slot in slots if slot.conversation_id == conversation_id), None)
        else:  # a new conversation, not yet named: the newest of those in that project, wherever it works
            here = [slot for slot in slots if same_project(slot.origin, project)]
            found = next((slot for slot in reversed(here) if not slot.requested_conversation), None) or \
                next(iter(here), None)
        return found or (slots[-1] if slots else None)
