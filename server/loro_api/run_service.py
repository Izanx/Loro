"""Reserving, launching, following and stopping turns (REV-068).

Before, these helpers lived in the chat-run and stream route modules and the others looked them up late
(`ctx.later`). The turn core itself is `turn_pipeline`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import (
    audit,
    i18n,
    output_guard,
    outside_content,
    project_changes,
    project_secrets,
    turn_documents,
    worktrees,
)
from .abandoned_runs import AbandonedRuns
from .activity_board import ActivityBoard
from .activity_service import ActivityService
from .adapters import AgentAdapter, AgentRunContext
from .adapters.base import instructions_for_turn
from .artifact_gallery import ArtifactGallery
from .config import ConfigManager
from .conversation_copies import Copy, CopyStore
from .knowledge_context import strip_context
from .live_run import LiveRun, pending_kind
from .loop_watch import LoopSignal, LoopWatch
from .metrics import MetricsStore
from .notify_webhook import notify_event
from .owner_notices import KEY as OWNER_NOTICES
from .prompt_queue import PromptQueue
from .quota_errors import classify_error
from .run_slots import (
    CURRENT_SLOT,
    ORCHESTRATOR,
    RunSlot,
    RunSlots,
    SessionView,
    folder_key,
    is_working,
    same_project,
)
from .server_shared import AUDITED_EVENTS, AUDITED_FIELDS, BUSY_MESSAGE, cancel_runtime_proc
from .session_store import SessionStore
from .tool_labels import with_tool_label
from .turn_copies import TurnCopies, sandbox_refusal
from .turn_pipeline import current_slot
from .usage_service import UsageService

logger = logging.getLogger("loro-api")

ENDED_KEPT = 20  # turns whose end `/status` tells (C-59)
_SLACK = timedelta(seconds=2)


def _with_error_kind(event: dict[str, Any]) -> dict[str, Any]:
    """UX-3: an error that says the login failed carries `error_kind` «auth», for the card to tell how to fix it."""
    if event.get("type") == "error" and not event.get("error_kind") \
            and classify_error(str(event.get("message") or "")) == "auth":
        return {**event, "error_kind": "auth"}
    return event


class _TurnMarks:
    """Seconds from the turn's start to its engine start, first status (thinking or tool) and first text (C-90).

    Splits the wait of a voice turn: engine start (init), thinking or tools, first spoken text."""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.marks: dict[str, float] = {}

    def see(self, event: dict[str, Any]) -> None:
        if event.get("agent_role"):
            return
        kind = {"init": "init", "delta": "first_text", "status": "first_status"}.get(
            str(event.get("type")), "")
        if kind and kind not in self.marks:
            self.marks[kind] = time.monotonic() - self.started

    def summary(self, engine: str) -> str:
        parts = [f"{name}={value:.1f}s" for name, value in self.marks.items()]
        return f"engine={engine} total={time.monotonic() - self.started:.1f}s " + " ".join(parts)


def asked(runtime: dict[str, Any]) -> str:
    """What the owner asked in a running turn, to show it. The engines keep there the whole text they were given, which
    for a post or a scheduled task starts with Loro's own instructions."""
    return strip_context(str(runtime.get("prompt") or ""))


_FINAL = ("done", "error", "cancelled")  # the card never comes after an event that ends the turn


def audit_fields(ev: dict[str, Any]) -> dict[str, Any]:
    """What the log keeps of a run event: its metadata, and only the size of any text (REV-056)."""
    fields = {k: ev[k] for k in AUDITED_FIELDS if ev.get(k) not in (None, "", [], {})}
    for key in ("memory_proposals", "skill_proposals", OWNER_NOTICES):
        if ev.get(key):
            fields[key] = len(ev[key])
    for key in ("message", "instruction", "text", "response"):
        if key in fields:  # the log must not keep what the user or the agents wrote
            fields[key] = f"<{len(str(fields[key]))} chars>"
    return fields


async def sse(run: LiveRun, after_seq: int = 0) -> AsyncIterator[str]:
    """A run's events as Server-Sent Events."""
    async for ev in run.follow(after_seq=after_seq):
        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


def last_step(runtimes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The newest step that is not a thought, of any of the runtimes of a task, in a few fields (None before the first)."""
    newest: dict[str, Any] | None = None
    for runtime in runtimes:
        step = next((s for s in reversed(runtime.get("steps") or []) if s.get("kind") != "thought"), None)
        if step is not None and (newest is None or str(step.get("started_at") or "") >= str(newest.get("started_at") or "")):
            newest = step
    if newest is None:
        return None
    labelled = with_tool_label(newest)
    # Claude's steps keep what a terminal tool runs only as their detail: say it is a command so clients can tidy it.
    command = newest.get("command") or (newest.get("detail") if labelled.get("icon") == "terminal" else "")
    return {"label": str(labelled.get("label") or ""), "tool_name": str(newest.get("tool_name") or ""),
            "command": str(command or "")[:200], "detail": str(newest.get("detail") or "")[:200],
            "paths": [str(p)[:300] for p in list(newest.get("paths") or [])[:3]]}


class RunService:
    def __init__(
        self, *, cfg_mgr: ConfigManager, session: SessionStore, session_update_lock: asyncio.Lock, slots: RunSlots,
        background_jobs: dict[str, list[RunSlot]], board: ActivityBoard, prompt_queue: PromptQueue,
        copies: CopyStore, turn_copies: TurnCopies, get_adapter: Callable[[str | None], AgentAdapter],
        abandoned_runs: AbandonedRuns, metrics: MetricsStore, download_registry: dict[str, Path],
        activity: ActivityService, usage: UsageService, artifacts: ArtifactGallery | None = None,
    ) -> None:
        self.artifacts = artifacts
        self.cfg_mgr = cfg_mgr
        self.session = session
        self.session_update_lock = session_update_lock
        self.slots = slots
        self.background_jobs = background_jobs
        self.board = board
        self.prompt_queue = prompt_queue
        self.copies = copies
        self.turn_copies = turn_copies
        self.get_adapter = get_adapter
        self.abandoned_runs = abandoned_runs
        self.metrics = metrics
        self.download_registry = download_registry
        self.activity = activity
        self.usage = usage
        # C-59: how the last turns ended, so a client that was away (the app's background monitor) can tell a
        # turn that ran out of quota from one that finished.
        self.ended: deque[dict[str, Any]] = deque(maxlen=ENDED_KEPT)
        self.day_after: Any = None  # the «day after» review (`day_after.DayAfter`), set once the routes exist

    # ----- the context of a turn -----

    current_slot = staticmethod(current_slot)

    def agent_run_context(self, slot: RunSlot | None = None) -> AgentRunContext:
        slot = slot or current_slot()
        return AgentRunContext(
            cfg=self.cfg_mgr.config,
            runtime=slot.runtime,
            download_registry=self.download_registry,
            load_state=slot.view.load,
            save_state=slot.view.save,
            add_recent_workdir=self.session.add_recent_workdir,
            exec_lock=slot.lock,
            state_lock=self.session.lock,
            system_wrapper=instructions_for_turn(),
        )

    def audit_event(self, label: str, ev: dict[str, Any]) -> None:
        """One log line per meaningful run event, to review manual tests afterwards."""
        kind = ev.get("type")
        if kind not in AUDITED_EVENTS and not (kind == "done" and any(ev.get(k) for k in ("memory_proposals", "skill_proposals", OWNER_NOTICES))):
            return
        logger.info("Event %s %s %s", label, kind, json.dumps(audit_fields(ev), ensure_ascii=False))
        metrics = self.metrics
        if kind == "delegation":
            metrics.record("encargo_paralelo" if ev.get("parallel") else "encargo", str(ev.get("engine") or ""),
                           str(ev.get("executor_id") or ""))
        elif kind == "rating":
            metrics.record("valoracion_encargo", "", f"{ev.get('by') or 'principal'}:{ev.get('rating') or ''}")
        elif kind == "substitution":
            metrics.record("sustitucion", str(ev.get("to") or ""), f"desde {ev.get('from') or ''}")
        elif kind == "done":
            for proposal in ev.get("memory_proposals") or []:
                metrics.record("propuesta_memoria", str(proposal.get("source_engine") or ""))
            for proposal in ev.get("skill_proposals") or []:
                metrics.record("propuesta_skill", str(proposal.get("origin") or "").removeprefix("agent:"))

    def _keep_artifact(self, slot: RunSlot, event: dict[str, Any]) -> None:
        """CAP-23: an artifact an agent names goes to its project's gallery (the reference only)."""
        path = str(event.get("path") or "")
        if self.artifacts is None or not path or not slot.origin:
            return
        try:
            self.artifacts.record(slot.origin, path, str(event.get("name") or ""), slot.conversation_id, slot.engine)
        except OSError:
            logger.warning("Could not save an artifact in the gallery")

    async def _documents_before(self, slot: RunSlot) -> dict[str, int] | None:
        """The documents of the folder the turn works in, to see which ones it creates (any engine)."""
        if self.artifacts is None or slot.read_only:
            return None
        return await asyncio.to_thread(turn_documents.snapshot, slot.project, self._artifact_suffixes())

    def _artifact_suffixes(self) -> frozenset[str]:
        return turn_documents.suffixes_for(self.cfg_mgr.config.artifact_kinds)

    async def _keep_new_documents(self, slot: RunSlot, before: dict[str, int] | None) -> None:
        """The documents the turn created go to the project's gallery, whichever engine wrote them."""
        if self.artifacts is None or before is None:
            return
        try:
            after = await asyncio.to_thread(turn_documents.snapshot, slot.project, self._artifact_suffixes())
            for path in turn_documents.created(before, after, slot.project):
                self.artifacts.record(slot.origin, path, "", slot.conversation_id, slot.engine)
        except OSError:
            logger.warning("Could not list the documents of the turn")

    # ----- reserving -----

    async def reserve_slot(
        self, *, project: str = "", engine: str = "", workdir: str = "", conversation_id: str | None = None,
        key: str | None = None, switch_engine: bool = False, direct: bool = True, mode: str = "",
        allow_copy: bool = False, isolate: bool = False, read_only_when_busy: bool = False, detached: bool = False,
        unattended: bool = False,
    ) -> RunSlot | None:
        """A place for one more turn, with the session as it will see it; None while its project is busy.

        `workdir` and `conversation_id` (empty: a new one) are what the client asked for; `None` keeps the session's.
        With `read_only_when_busy`, a chat whose project works on something else starts at once in the engine's
        plan mode instead of waiting (C-32); engines that cannot enforce it still wait. `detached` keeps the owner's
        session out of it without making a copy (an auditor reading a post's copy as it is, block 14).
        `unattended`: Loro starts it by itself, so no client takes it for its own new chat.
        """
        cfg_mgr, copies, slots = self.cfg_mgr, self.copies, self.slots
        load_state, save_state = self.session.load, self.session.save
        new_copy = self.turn_copies.new_copy
        async with self.session_update_lock, self.session.lock:  # never copy a session halfway through a change
            state = load_state()
        if switch_engine and engine and engine != state.get("engine"):  # queued before the user moved on
            settings = cfg_mgr.config.engine(engine)
            state.update(engine=engine, conversation_id=None, turns=0, total_tokens=0,
                         model=state.get("engine_models", {}).get(engine) or settings.default_model
                         or self.usage.default_model_for(engine))
        if workdir:
            state["workdir"] = str(Path(workdir).expanduser())
        if conversation_id is not None:
            state["conversation_id"] = conversation_id or None
        place = project or str(state.get("workdir") or cfg_mgr.config.default_workdir)
        mine = key or state.get("conversation_id")
        engine_id = engine or str(state.get("engine"))
        chat = direct and not project
        # A chat is known by the session's conversation; an orchestration by its id; a handover has none yet.
        conversation = str(state.get("conversation_id") or "") if chat else str(key or "")
        fresh = not conversation if chat else True  # for the others, `allow_copy` says they are only starting
        copy = await asyncio.to_thread(copies.of_conversation, conversation) if conversation else None
        if isolate:
            copy = await new_copy(place)
            if copy is None:
                return None
        if copy is not None:
            place = copy.project
        elif (chat and allow_copy and cfg_mgr.config.sandbox_turns and (mode or state.get("mode")) != "plan"
              # A new conversation, or one whose engine can go on in another folder.
              and (not conversation or not self.get_adapter(engine_id).capabilities.keeps_workdir)):
            copy = await new_copy(place)

        async def take(isolated: Copy | None) -> RunSlot | None:
            folder = isolated.workdir if isolated else place
            seen = {**state, "workdir": folder} if isolated else state
            view = SessionView(seen, load_state, save_state)
            view.detached = isolate or detached
            for _ in range(40):
                slot = slots.reserve(folder, engine_id, mine, view, direct)
                if slot is not None:
                    slot.unattended = unattended
                    if isolated is not None:
                        view.shown_as[slot.project] = isolated.project
                        slot.copy, slot.origin = isolated, folder_key(isolated.project)
                    return slot
                blocker = slots.blocker(folder, mine)
                if blocker is None or not blocker.stopping():  # sent right after Stop: wait for it to end
                    return None
                await asyncio.sleep(0.05)
            return None

        slot = await take(copy)
        # Whatever starts in a project that is working gets its own copy instead of waiting (CONV-06).
        if slot is None and copy is None and allow_copy and fresh and slots.blocker(place):
            copy = await new_copy(place)
            slot = await take(copy) if copy else None
        if slot is None and copy is not None and not copy.conversation_id:
            await asyncio.to_thread(copies.drop, copy)
        # Without an id it may be the follow-up of a chat still unnamed working there: that one waits, as in the queue.
        unnamed = not mine and any(s.direct and not s.conversation_id and same_project(s.origin, place)
                                   for s in slots.all())
        # An orchestration (C-53) says itself whether its principal can only read: its engine id is not an adapter.
        can_only_read = (not chat if engine_id == "orchestrator" else
                         getattr(getattr(self.get_adapter(engine_id), "capabilities", None), "read_only_mode", False))
        if (slot is None and copy is None and (chat or engine_id == "orchestrator") and read_only_when_busy
                and not unnamed and can_only_read):
            view = SessionView(state, load_state, save_state)
            view.keep_mode = True
            slot = slots.reserve(place, engine_id, mine, view, direct, read_only=True)
        if slot is not None and copy is not None:
            try:
                if not copy.conversation_id and conversation:
                    copy.conversation_id, copy.engine = conversation, engine_id
                    await asyncio.to_thread(copies.save, copy)
                elif copy.conversation_id:
                    try:
                        await asyncio.to_thread(copies.refresh, copy)
                    except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
                        logger.warning("Could not bring the copy of a conversation up to date", exc_info=True)
            except BaseException:  # the caller left (a dropped HTTP stream): the project must not stay reserved
                slots.release(slot)
                raise
        return slot

    async def refusal_of(self, engine: str, workdir: str, conversation: str | None, mode: str) -> dict[str, Any]:
        """Why a message to a conversation that already exists cannot go, when it could go on in a copy instead."""
        async with self.session.lock:
            state = self.session.load()
        cid = str(state.get("conversation_id") or "") if conversation is None else conversation
        if (not cid or self.slots.of_conversation(cid) is not None
                or await asyncio.to_thread(self.copies.of_conversation, cid) is not None):
            return {}
        folder = workdir or str(state.get("workdir") or self.cfg_mgr.config.default_workdir)
        if not self.slots.blocker(folder, cid) or await asyncio.to_thread(worktrees.repo_root, folder) is None:
            return {}
        adapter = self.get_adapter(engine or str(state.get("engine")))
        if self.cfg_mgr.config.sandbox_turns and mode != "plan" and adapter.capabilities.keeps_workdir:
            return sandbox_refusal()  # waiting would not help
        return {"can_copy": True, "message": i18n.t(
            "This project is working on another conversation, and this one works in the project folder: two agents "
            "writing there would overwrite each other, and a conversation already started cannot move to a copy. "
            "You can wait, or continue in a new conversation that works in a copy and gets this history.")}

    def folder_of(self, item: dict[str, Any]) -> str:
        """Where a queued message would work: its conversation's copy, if it has one."""
        copy = self.copies.of_conversation(str(item.get("conversation_id") or ""))
        return copy.workdir if copy else str(item["workdir"])

    def queue_blockers(self, item: dict[str, Any]) -> list[RunSlot]:
        """What keeps a queued item from starting. A message for an orchestration only waits for that
        orchestration's own turn: the principal reads and delegates, so it does not wait for the project (C-105)."""
        if item["engine"] == ORCHESTRATOR:
            own = self.slots.of_conversation(item["conversation_id"] or "")
            return [own] if own is not None else []
        return self.slots.blockers(self.folder_of(item), item["conversation_id"])

    async def reserve_queued(self, item: dict[str, Any]) -> RunSlot | bool | None:
        slots = self.slots
        if item["engine"] == ORCHESTRATOR:  # the turn reserves its own slot when it starts (start_orchestration_turn)
            return None if slots.maintenance.locked() or self.queue_blockers(item) else True
        # A follow-up of a conversation that has no id yet must not start another one beside it.
        unnamed = not item["conversation_id"] and any(
            slot.conversation_id is None and slot.origin == folder_key(item["workdir"]) for slot in slots.all())
        if unnamed or (not slots.maintenance.locked() and slots.blocker(self.folder_of(item), item["conversation_id"])):
            return None  # without waiting: the queue is dispatched again when that turn ends
        return await self.reserve_slot(engine=item["engine"], workdir=item["workdir"], switch_engine=True,
                                       conversation_id=item["conversation_id"] or "", mode=item["mode"] or "")

    def is_orchestration(self, slot: RunSlot) -> bool:
        """An orchestration's turn, or one of its delegations working in the background."""
        return slot.engine == "orchestrator" or any(slot in jobs for jobs in self.background_jobs.values())

    def blocker_kind(self, item: dict[str, Any]) -> str:
        """«orchestration» when one is among what keeps a queued item from starting, even behind a turn of the
        item's own conversation (a read-only one, C-32): «Send now» would stop it."""
        blockers = self.queue_blockers(item)
        return "orchestration" if any(self.is_orchestration(blocker) for blocker in blockers) else ""

    def blocker_reason(self, item: dict[str, Any]) -> str:
        """UX-12: what keeps a queued item from starting, for the client to tell: «maintenance», «orchestration»,
        «own_turn» (a turn of its own conversation), «background_work» (the turn in the way already answered and only
        waits for tasks it left in the background) or «other_conversation»; empty when nothing does."""
        if self.slots.maintenance.locked():
            return "maintenance"
        blockers = self.queue_blockers(item)
        if not blockers:
            return ""
        if item["engine"] == ORCHESTRATOR:
            return "own_turn"
        if any(self.is_orchestration(blocker) for blocker in blockers):
            return "orchestration"
        if any(blocker.runtime.get("waiting_background") for blocker in blockers):
            return "background_work"
        own = item["conversation_id"]
        return "own_turn" if own and any(blocker.conversation_id == own for blocker in blockers) else "other_conversation"

    async def cancel_blocker(self, item: dict[str, Any]) -> bool:
        """Stop everything that keeps a queued item from starting: stopping only the first may leave an
        orchestration holding the folder, and the message would keep waiting (C-32)."""
        stopped = [await self.cancel_run(blocker)
                   for blocker in self.queue_blockers(item)]
        return any(stopped)

    # ----- launching -----

    def launch(self, slot: RunSlot | None, events: AsyncIterator[dict[str, Any]], label: str,
               refusal: dict[str, Any] | None = None, prompt: str | None = None) -> LiveRun:
        """`prompt`: what the owner asked, shown by `/status` from this moment on. Until the engine starts (preparing
        the conversation, a copy, the knowledge) the turn is «launching»: clients that look then must see it working
        with its message, or they reload the chat over it and lose both (a queued message vanished, 21-dic)."""
        if slot is not None:
            slot.runtime["launching"] = True
            if prompt is not None:
                slot.runtime["prompt"] = prompt

        async def abandon() -> None:
            if slot is not None:
                await self.abandon_run(slot)

        run = LiveRun(on_abandoned=abandon, events=self._slot_events(slot, events, label, refusal or {}))
        if slot is not None:
            slot.live = run
        return run

    @staticmethod
    async def _without_split_secrets(
        events: AsyncIterator[dict[str, Any]], secrets: dict[str, str],
    ) -> AsyncIterator[dict[str, Any]]:
        """The same events, with a project secret hidden even when the stream cut it in two (SVR-02)."""
        guard = project_secrets.SplitSecretGuard(secrets)
        async for event in events:
            for out in guard.push(event):
                yield out
        for out in guard.flush():
            yield out

    async def _slot_events(
        self, slot: RunSlot | None, events: AsyncIterator[dict[str, Any]], label: str, refusal: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        """A turn's events, with its slot in place while it works and released at the end."""
        if slot is None:
            logger.info("Event %s rejected: the project is already working", label)
            yield {"type": "error", "message": i18n.translate_error(BUSY_MESSAGE), "error_kind": "busy", **refusal}
            return
        CURRENT_SLOT.set(slot)
        self.activity.publish()
        changes = False
        logger.info("Event %s start", label)
        marks = _TurnMarks()
        automation = self.cfg_mgr.config.automation
        watch = LoopWatch(automation.loop_attempts) if automation.loop_watch else None  # D4: it informs, never stops
        answer: list[str] = []
        secrets_now = project_secrets.every_value()
        events = self._without_split_secrets(events, secrets_now)
        outcome, error_kind = "", ""
        quota_engine = ""  # an engine of this turn that ran out of quota, even one the orchestrator replaced
        documents_before = await self._documents_before(slot)
        try:
            async for event in events:
                if slot.runtime.get("running"):  # the engine says it works by itself from now on
                    slot.runtime.pop("launching", None)
                marks.see(event)
                outside_content.see(event, slot.runtime)
                event = _with_error_kind(event)
                if event.get("type") in ("init", "done") and event.get("conversation_id") and not event.get("agent_role") \
                        and slot.engine != ORCHESTRATOR:
                    # C-97: an engine may name its conversation only when it ends, or with another id than at `init`.
                    # The board and the list must name it the same way, or the mark that the turn ended is kept
                    # under an id the list does not show (or dropped, when no id was known while it worked).
                    slot.runtime["conversation_id"] = str(event["conversation_id"])
                if event.get("type") == "init" and event.get("conversation_id") and slot.direct \
                        and not slot.view.detached and slot.engine != ORCHESTRATOR:
                    await self._remember_started(slot, str(event["conversation_id"]))
                if event.get("type") in ("done", "error", "cancelled") and not event.get("agent_role"):
                    outcome, error_kind = str(event["type"]), str(event.get("error_kind") or "")
                if event.get("type") == "error" and event.get("error_kind") == "quota":
                    quota_engine = str(event.get("engine") or slot.engine)
                if secrets_now:
                    event = project_secrets.hide(event, secrets_now)
                if event.get("type") == "delta" and not event.get("agent_role"):
                    answer.append(str(event.get("text") or ""))
                elif event.get("type") == "done" and not event.get("agent_role"):
                    full = str(event.get("response") or "") or "".join(answer)
                    risky = output_guard.unasked_sensitive(str(slot.runtime.get("prompt") or ""), full)
                    if risky:
                        audit.record("sensitive_output", ", ".join(risky))
                        note = output_guard.warning(risky)
                        event = {**event, "response": full + note}
                        yield {"type": "delta", "text": note}
                if event.get("type") == "artifact":
                    self._keep_artifact(slot, event)
                self.audit_event(label, event)
                # A scheduled task says by itself whether it has something to tell: not every finished turn.
                if not (label == "schedule" and event.get("type") == "done"):
                    notify_event(self.cfg_mgr.config.notify_webhook_url, event)
                changes = changes or (event.get("type") == "done" and bool(event.get("sandbox"))
                                      and not event["sandbox"].get("branch"))
                if event.get("type") in ("done", "error", "cancelled") and not event.get("agent_role"):
                    # Before the client hears the turn is over, so its gallery already lists what the turn wrote.
                    await self._keep_new_documents(slot, documents_before)
                    documents_before = None
                    project_changes.forget()  # the chip of changes must not keep the figure of mid-turn
                yield event
                signal = watch.see(event) if watch is not None and event.get("type") not in _FINAL else None
                if signal is not None:
                    yield self._loop_notice(slot, signal, secrets_now)
                # The engine has recorded what it waits for by the time we are asked for the next event.
                if event.get("type") in ("init", "permission_request", "permission_resolved", "question", "questions"):
                    self.activity.publish()
            await self._keep_new_documents(slot, documents_before)
        finally:
            slot.runtime.pop("launching", None)
            slot.runtime.pop("loop_notice", None)  # a card that waits for an answer does not outlive its turn
            slot.runtime.pop("loop_tail", None)
            logger.info("Event %s timing %s", label, marks.summary(slot.engine))
            self.slots.release(slot)
            if slot.copy is not None:  # C-21: the turn may have changed what waits in its copy
                self.copies.forget_pending(slot.copy.id)
            self.board.finished(slot.conversation_id, slot.engine, outcome or "error", changes)
            self.activity.publish()
            self.prompt_queue.turn_ended(slot.project, outcome or "error", error_kind)
            self._remember_end(slot, outcome or "error", error_kind, quota_engine)
            if self.day_after is not None:  # only now: the project is free again, the owner's next turn never waits
                self.day_after.turn_ended(
                    project=slot.origin, conversation_id=str(slot.conversation_id or ""), engine=slot.engine,
                    label=label, outcome=outcome or "error", started_at=slot.started_at, in_copy=slot.copy is not None,
                    model=slot.view.model)

    async def _remember_started(self, slot: RunSlot, cid: str) -> None:
        """Leaving a working chat for another engine and coming back must find it (N-32)."""
        async with self.session_update_lock, self.session.lock:
            state = self.session.load()
            if self.session.note_started_conversation(state, slot.engine, slot.origin, cid):
                self.session.save(state)

    @staticmethod
    def _loop_notice(slot: RunSlot, signal: LoopSignal, secrets: dict[str, str]) -> dict[str, Any]:
        """The turn repeats the same failure: the client is told (the turn goes on), and the card also travels in the
        snapshot of the turn (`active_run.loop_notice`) for a client that opens the chat later."""
        notice: dict[str, Any] = {"type": "loop_suspected", "command": signal.command, "count": signal.count}
        tail = signal.tail
        if secrets:
            notice = project_secrets.hide(notice, secrets)
            tail = project_secrets.hide(tail, secrets)
        slot.runtime["loop_notice"] = notice
        slot.runtime["loop_tail"] = tail  # for the note a dead end leaves; never sent to a client
        slot.runtime["loop_suspected"] = True  # for the record of the attempt (case bank), kept after the card is answered
        audit.record("loop_suspected", str(notice["command"])[:80])
        return notice

    def _remember_end(self, slot: RunSlot, outcome: str, error_kind: str, quota_engine: str) -> None:
        notice = self.usage.notices.latest(conversation_id=str(slot.conversation_id)) if slot.conversation_id else None
        if notice is not None and datetime.fromisoformat(str(notice["at"])) < datetime.fromisoformat(slot.started_at) - _SLACK:
            notice = None  # from an earlier turn of the conversation
        if quota_engine and notice is None:
            notice = self.usage.notices.latest(engine=quota_engine)
        quota = error_kind == "quota" or (outcome == "error" and bool(quota_engine or notice))
        self.ended.append({
            "conversation_id": slot.conversation_id or (str(notice["conversation_id"]) or None if notice else None), "engine": slot.engine, "workdir": slot.origin,
            "outcome": outcome, "error_kind": "quota" if quota else error_kind,
            "ended_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "quota_engine": (str(notice["engine"]) if notice else quota_engine) if quota else "",
            "quota_engine_name": str(notice["title"]) if quota and notice else "",
            "reset_at": str(notice["reset_at"]) if quota and notice else "",
        })

    def recent_ended(self) -> list[dict[str, Any]]:
        """How the last turns ended, newest first."""
        return list(reversed(self.ended))

    # ----- following -----

    sse = staticmethod(sse)

    async def followed_run(self, conversation_id: str | None) -> LiveRun | None:
        """The working chat turn of a conversation; without one, of the session's."""
        async with self.session.lock:
            state = self.session.load()
        slot = self.slots.pick(conversation_id or state.get("conversation_id"),
                               str(state.get("workdir") or self.cfg_mgr.config.default_workdir), direct=True)
        if slot is None or (conversation_id and slot.conversation_id != conversation_id):
            return None
        return slot.live

    def run_summary(self, slot: RunSlot) -> dict[str, Any]:
        return {
            "conversation_id": slot.conversation_id, "engine": slot.engine, "workdir": slot.project,
            "prompt": asked(slot.runtime)[:120],
            "pending_kind": pending_kind(slot.pending_permission_id(), slot.runtime.get("questions")),
            # The agent already answered: how many tasks it left in the background the turn waits for, and which.
            "waiting_background": int(slot.runtime.get("waiting_background") or 0),
            "background_labels": list(slot.runtime.get("background_labels") or []),
            # What the phone's ongoing notice shows for each task (several may work at once): when it began, its model,
            # the project the owner opened (not the copy's folder), the last thing it did and, for an orchestration,
            # how many executors work in parallel and with which engines.
            "started_at": slot.started_at,
            "model": slot.view.model,
            "project": slot.origin,
            "running": is_working(slot.runtime) or any(c.get("running") for c in slot.children),
            "pending_permission_id": slot.pending_permission_id(),
            "step": last_step(slot.runtimes()),
            "working": sum(1 for c in slot.children if c.get("running")),
            "working_engines": sorted({str(c["engine"]) for c in slot.children if c.get("running") and c.get("engine")}),
        }

    # ----- stopping -----

    async def record_abandoned(self, prompt: str, conversation_id: str | None, engine: str | None) -> None:
        # The live run (and the reason it holds) is gone once cancelled: keep it in the inbox and tell the webhook.
        await asyncio.to_thread(
            lambda: self.abandoned_runs.add(detail=prompt, conversation_id=conversation_id, engine=engine))
        notify_event(self.cfg_mgr.config.notify_webhook_url, {"type": "error"})

    async def abandon_run(self, slot: RunSlot) -> None:
        # Work in the background is reached through its orchestration (C-40).
        orchestration = next((oid for oid, jobs in self.background_jobs.items() if slot in jobs), None)
        where: str | None
        engine: str | None
        if orchestration:
            where, engine = orchestration, "orchestrator"
        else:
            where, engine = (slot.conversation_id, slot.engine) if slot.direct else (None, None)
        await self.record_abandoned(asked(slot.runtime), where, engine)
        await self.cancel_run(slot)

    async def cancel_run(self, slot: RunSlot) -> bool:
        first = not slot.cancel_event.is_set()
        slot.cancel_event.set()  # an orchestration stops delegating
        cancelled = first and not slot.direct
        for state in slot.runtimes():  # parallel delegations stop too
            # SRV84-01: a turn that is still being prepared has no process yet. The order stays pending and the adapter
            # reads it before it starts the engine (it used to run the whole turn, and say it had stopped).
            state["cancel_requested"] = True
            if await cancel_runtime_proc(state) or first:
                cancelled = True
        return cancelled

    async def cancel_chat(self, conversation_id: str | None = None, workdir: str | None = None) -> bool:
        """Stop the turn of that conversation; for a new one not yet named, the new turn in its folder.

        Without either nothing is stopped: guessing from the shared session could stop the chat another
        device has open (REV-062)."""
        slot: RunSlot | None
        if conversation_id:
            slot = self.slots.of_conversation(conversation_id)
            if slot is None:  # what works in the background of that orchestration
                stopped = [await self.cancel_run(job) for job in list(self.background_jobs.get(conversation_id, []))]
                return bool(stopped)
        elif workdir:
            slot = self.slots.new_in(workdir)
        else:
            return False
        return await self.cancel_run(slot) if slot else False
