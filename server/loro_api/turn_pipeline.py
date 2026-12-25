"""The core of a chat turn (REV-057): the engine's events go through small steps, one per concern.

Before, `stream_agy_events` did everything in one loop and read the session up to three times when a turn ended.
Now `TurnPipeline.stream_turn_events` prepares the turn and hands each event to its steps:

- what happened (`_observe`): the turn diary in memory and in the journal, the answer and the tools it used;
- the start (`_started`): the MCP grant and the queue learn the new conversation's id;
- a failure (`_failed`): why it failed, and the quota or sign-in it ran out of;
- the end (`_finished`): usage, the session (model and effort chosen, context options, title) in one write,
  knowledge, the turn diary, the context gauge, the task suggestion, the copy's draft and the read-only outcome;
- what follows the start (`_start_notices`): the read-only and working-copy notices.

Each concern lives in its own module (`turn_knowledge`, `turn_copies`, `context_hints`, `task_hints`…).
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import (
    i18n,
    project_secrets,
    proof_book,
    spoken,
    system_limits,
    task_contract,
    turn_changes,
    worktrees,
)
from .activity import ActivityStore, TurnActivity
from .adapters import AgentAdapter
from .case_bank import CaseBank, declared_checks
from .config import ConfigManager, get_temp_dir
from .context_hints import ContextHints
from .context_hints import measure as measure_context
from .conversation_copies import Copy, CopyStore
from .knowledge_context import read_only_request, strip_context
from .mcp_grants import McpGrant
from .prompt_queue import PromptQueue, QueueRequest
from .quota_errors import safety_explained
from .recency import ProjectUse
from .run_journal import RunJournal, TrackedRun
from .run_slots import CURRENT_SLOT, RunSlot
from .server_shared import UPLOAD_PREFIX
from .session_store import SessionStore
from .task_hints import task_suggestion_reason
from .task_store import TaskStore
from .team_triggers import Triggers
from .turn_copies import TurnCopies, read_only_notice, read_only_outcome, sandbox_refusal
from .turn_knowledge import TurnKnowledge

if TYPE_CHECKING:
    from .run_service import RunService
    from .usage_service import UsageService

logger = logging.getLogger("loro-api")


def current_slot() -> RunSlot:
    slot = CURRENT_SLOT.get()
    if slot is None:
        raise RuntimeError("Not inside a run")
    return slot


def resolve_attached_files(file_ids: list[str]) -> tuple[list[Path], str]:
    """The uploads a message names, and the line that tells the agent where they are."""
    paths: list[Path] = []
    tmp_dir = get_temp_dir()
    for fid in file_ids:
        safe_id = Path(fid).name
        p = tmp_dir / f"{UPLOAD_PREFIX}{safe_id}"
        if p.is_file():
            paths.append(p)
    if not paths:
        return [], ""
    joined = ", ".join(str(p) for p in paths)
    label = i18n.tr("Archivos/imágenes adjuntos en el servidor para inspeccionar", "Files/images attached on the server to inspect")
    suffix = f"\n\n[{label}: {joined}]"
    return paths, suffix


@dataclass
class Turn:
    """What one chat turn carries from one event to the next."""

    slot: RunSlot
    engine: str
    model: str  # the one asked for, or the session's: what usage, failures and the context gauge are measured on
    effort: str
    conversation_id: str | None  # the one the turn continues; None or "" for a new one
    workdir: str  # the project (never its copy)
    copy: Copy | None
    turn_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    grant: McpGrant | None = None
    knowledge_key: str = ""
    tracked: TrackedRun | None = None
    activity: TurnActivity = field(default_factory=TurnActivity)
    answer: list[str] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    sequence: int = 0
    named: str = ""  # the conversation the engine named, when the turn started a new one
    contract: str = ""  # the active task contract the turn works under (task_contract), checked when it ends

    def stamped(self, ev: dict[str, Any]) -> dict[str, Any]:
        return {**ev, "turn_id": self.turn_id, "sequence": self.sequence}


async def task_suggestion(task_store: TaskStore, engine: str, conversation_id: str,
                          tool_events: list[dict[str, Any]], turns: int) -> str | None:
    """Hint for clients: "this looks like sustained work, keep it as a task?" (never automatic)."""
    try:
        task = await asyncio.to_thread(task_store.task_for_conversation, engine, conversation_id)
    except sqlite3.Error:
        return None
    return task_suggestion_reason(turns, tool_events, has_task=task is not None)


class TurnPipeline:
    def __init__(
        self, *, cfg_mgr: ConfigManager, session: SessionStore, copies: CopyStore, turn_copies: TurnCopies,
        knowledge: TurnKnowledge, get_adapter: Callable[[str | None], AgentAdapter], run_journal: RunJournal,
        project_use: ProjectUse, prompt_queue: PromptQueue, turn_history: ActivityStore, context_hints: ContextHints,
        task_store: TaskStore, runs: RunService, usage: UsageService, case_bank: CaseBank | None = None,
        team_triggers: Triggers | None = None, contracts: task_contract.ContractStore | None = None,
    ) -> None:
        self.contracts = contracts
        self.cfg_mgr = cfg_mgr
        self.session = session
        self.copies = copies
        self.turn_copies = turn_copies
        self.knowledge = knowledge
        self.get_adapter = get_adapter
        self.run_journal = run_journal
        self.project_use = project_use
        self.prompt_queue = prompt_queue
        self.turn_history = turn_history
        self.context_hints = context_hints
        self.task_store = task_store
        self.runs = runs
        self.usage = usage
        self.case_bank = case_bank
        self.team_triggers = team_triggers

    async def stream_turn_events(
        self,
        prompt: str,
        model_override: str | None = None,
        mode_override: str | None = None,
        effort_override: str | None = None,
        workdir_override: str | None = None,
        conversation_id_override: str | None = None,
        image_ids: list[str] | None = None,
        engine_override: str | None = None,
        journal_kind: str = "chat",
        journal_task: str | None = None,
        contract_id: str = "",
    ) -> AsyncIterator[dict[str, Any]]:
        """The events of one chat turn, run in the slot it was launched with (`RunService.launch`)."""
        file_paths, file_suffix = resolve_attached_files(image_ids or [])
        slot = current_slot()
        st = slot.view.load()
        engine_id = st.get("engine", "agy")
        if engine_override and engine_override != engine_id:
            yield {"type": "error", "message": i18n.t("The active engine changed. Refresh the session.")}
            return
        adapter = self.get_adapter(engine_id)
        ctx = self.runs.agent_run_context()
        turn = Turn(
            slot=slot, engine=engine_id, model=model_override or str(st.get("model") or ""),
            effort=effort_override or str(st.get("effort") or ""),
            conversation_id=conversation_id_override if conversation_id_override is not None else st.get("conversation_id"),
            workdir=self.copies.project_of(workdir_override or st.get("workdir") or self.cfg_mgr.config.default_workdir),
            copy=slot.copy,
        )
        await asyncio.to_thread(self.project_use.touch, turn.workdir)
        if slot.read_only:  # beside another turn of the project: the engine enforces that it only reads (C-32)
            mode_override = "plan"
            ctx.extra["read_only"] = True
        effective_workdir = turn.copy.workdir if turn.copy else workdir_override
        if (turn.copy is None and self.cfg_mgr.config.sandbox_turns and mode_override != "plan" and turn.conversation_id
                and adapter.capabilities.keeps_workdir
                and await asyncio.to_thread(worktrees.repo_root, turn.workdir) is not None):
            yield {"type": "error", **sandbox_refusal()}
            return
        turn.grant, turn.knowledge_key = await self.knowledge.prepare(
            ctx, engine_id, turn.conversation_id or None, effective_workdir or turn.workdir, prompt, turn.turn_id,
            consume_next=True, mode=mode_override or str(st.get("mode") or ""),
            safe_mode=bool(st.get("safe_mode")), model=turn.model, narrate=journal_kind == "chat",
        )
        resumed = ctx.extra.get("task_state_resumed")
        if slot.read_only:
            ctx.system_wrapper += read_only_request(turn.turn_id)
        elif self.contracts is not None and journal_kind == "chat" and (mode_override or st.get("mode")) != "plan":
            contract = await asyncio.to_thread(self.contracts.for_turn, contract_id, turn.conversation_id, turn.workdir)
            if contract is not None:  # the criteria the owner approved: the agent knows Loro will run them
                turn.contract = str(contract["id"])
                ctx.system_wrapper += task_contract.brief(contract)
        tracked = turn.tracked = TrackedRun(self.run_journal, slot.runtime, await asyncio.to_thread(
            lambda: self.run_journal.start(
                engine=engine_id, conversation_id=turn.conversation_id or None, workdir=turn.workdir,
                prompt=strip_context(prompt),  # its preview is shown: without what Loro added
                kind=journal_kind, task_id=journal_task,
            )
        ))
        try:
            stream = turn_changes.watched(adapter.stream_prompt(
                ctx=ctx,
                prompt=prompt,
                model=model_override,
                mode=mode_override,
                effort=effort_override,
                workdir=effective_workdir,
                conversation_id=conversation_id_override,
                file_paths=file_paths,
                file_suffix=file_suffix,
            ), self.cfg_mgr.data_dir, None if turn.copy else turn.workdir,  # a copy has its own review
                    conversation_id=str(turn.conversation_id or ""))
            if self.case_bank is not None and journal_kind == "chat":  # not a scheduled task, a review or a hand-over
                stream = self.case_bank.observed(
                    stream, kind="chat", engine=engine_id, model=turn.model, prompt=prompt,
                    conversation_id=str(turn.conversation_id or ""), workdir=effective_workdir or turn.workdir,
                    project=turn.workdir, runtime=slot.runtime)
            if self.team_triggers is not None and journal_kind == "chat":  # only the owner's turns wake a post
                stream = self.team_triggers.observed(stream, project=str(turn.workdir))
            async for ev in stream:
                ev = await self._observe(turn, ev)
                if resumed and ev["type"] in ("init", "done"):
                    ev = {**ev, "task_state_resumed": True}  # the chip «Resumed from the saved state»
                if ev["type"] == "init":
                    self._started(turn, ev)
                elif ev["type"] == "error":
                    ev = self._failed(turn, ev)
                elif ev["type"] == "done":
                    ev = await self._finished(turn, ev)
                yield turn.stamped(ev)
                if ev["type"] == "init":
                    for notice in await self._start_notices(turn, ev):
                        yield turn.stamped(notice)
        finally:
            await asyncio.to_thread(system_limits.sweep, effective_workdir or turn.workdir)
            if turn.copy is not None:
                await self.turn_copies.drop_unused(turn.copy)
            self.knowledge.close(turn.grant)
            await asyncio.to_thread(tracked.close)

    # ----- the steps -----

    async def _observe(self, turn: Turn, ev: dict[str, Any]) -> dict[str, Any]:
        """Turn diary: what happened and when, the answer so far and the tools used."""
        turn.sequence += 1
        turn.activity.record(ev)
        if ev["type"] == "done" and not ev.get("duration_seconds"):
            ev = {**ev, "duration_seconds": turn.activity.timing()["duration_seconds"]}  # engines may not measure
        if ev["type"] == "done" and (sentence := spoken.took(float(ev.get("duration_seconds") or 0))):
            ev = {**ev, "spoken_took": sentence}
        if turn.tracked is not None:
            await turn.tracked.observe(ev)
        if ev["type"] == "delta":
            turn.answer.append(str(ev.get("text") or ""))
        elif ev["type"] == "status" and ev.get("state") == "tool":
            turn.tool_events.append(ev)
        return ev

    def _started(self, turn: Turn, ev: dict[str, Any]) -> None:
        """The engine named the conversation: Loro's tools and the queue learn it."""
        if not ev.get("conversation_id"):
            return
        turn.named = str(ev["conversation_id"])
        if turn.contract and self.contracts is not None:
            self.contracts.bind(turn.contract, turn.named)
        if turn.grant is not None:
            turn.grant.conversation_id = str(ev["conversation_id"])
        if not turn.conversation_id:
            self.prompt_queue.conversation_started(turn.engine, turn.workdir, str(ev["conversation_id"]))

    def _failed(self, turn: Turn, ev: dict[str, Any]) -> dict[str, Any]:
        """Quota: why it failed (an exhausted quota or sign-in is remembered) and whether it changed files."""
        ev = {**ev, "message": safety_explained(str(ev.get("message") or ""))}  # a safety cut says so, for every engine
        return {**ev, **self.usage.describe_failure(turn.engine, str(ev.get("message") or ""), turn.tool_events, turn.model,
                                                    conversation_id=turn.conversation_id or turn.named)}

    async def _finished(self, turn: Turn, ev: dict[str, Any]) -> dict[str, Any]:
        self.usage.record_turn_usage(turn.engine, turn.model, ev.get("usage"))
        if ev.get("conversation_id"):
            ev = await self._conversation_finished(turn, ev, str(ev["conversation_id"]))
        if turn.copy is not None:
            ev = await self.turn_copies.with_draft(ev, turn.copy)
        if turn.slot.read_only:
            ev = await read_only_outcome(ev, "".join(turn.answer), turn.turn_id, turn.workdir)
        return ev

    async def _conversation_finished(self, turn: Turn, ev: dict[str, Any], cid: str) -> dict[str, Any]:
        answer = "".join(turn.answer)
        ev, raw_answer, title = self.knowledge.take_title(ev, answer, turn.turn_id)
        ev, raw_answer = await self.knowledge.take_state(
            ev, raw_answer, turn.engine, cid, turn.workdir, turn.model, turn.turn_id,
            (self.cfg_mgr.config.api_token, *project_secrets.every_value().values()))
        titled, turns = await self._settle_session(turn, cid, title)
        if titled:
            ev = {**ev, "conversation_title": title}
        ev = await self.knowledge.collect(ev, turn.engine, cid, turn.workdir, turn.knowledge_key, raw_answer,
                                          turn.turn_id, turn.grant)
        ev = await self._proof(turn, ev)
        ev = await self._contract(turn, ev, cid)
        await self._save_diary(turn, cid, str(ev.get("response") or ""))
        ev = self._context(turn, ev, cid)
        reason = await task_suggestion(self.task_store, turn.engine, cid, turn.tool_events, turns)
        return {**ev, "task_suggestion": reason} if reason else ev

    async def _settle_session(self, turn: Turn, cid: str, title: str | None) -> tuple[bool, int]:
        """Session: the model and effort the conversation used, the context options picked for it and the agent's
        title, read and written once (it was three times). Returns whether the title was kept and how many turns
        the session's conversation has, for the task suggestion."""
        async with self.session.lock:
            live = self.session.load()
            self.session.remember_conversation_choice(live, turn.engine, cid, turn.model, turn.effort)
            _, titled = self.knowledge.settle(live, cid, turn.turn_id, title)
            turns = int(live.get("turns") or 0) if live.get("conversation_id") == cid else 0
            self.session.save(live)
        return titled, turns

    async def _proof(self, turn: Turn, ev: dict[str, Any]) -> dict[str, Any]:
        """Proof book: each check the answer claims, beside the step of this turn that proves it (or not)."""
        try:
            declared = await asyncio.to_thread(declared_checks, Path(turn.workdir)) if turn.workdir else []
        except (OSError, ValueError):
            declared = []
        turn.activity.proof = proof_book.read(str(ev.get("response") or ""), list(turn.activity.steps.values()), declared,
                                             turn.workdir)
        shown = proof_book.labelled(turn.activity.proof)
        return {**ev, "proof": shown} if shown else ev

    async def _contract(self, turn: Turn, ev: dict[str, Any], cid: str) -> dict[str, Any]:
        """Task contract: Loro runs the approved commands where the turn worked; red with rounds left queues a fix."""
        if not turn.contract or self.contracts is None:
            return ev
        contract = await asyncio.to_thread(self.contracts.get, turn.contract)
        if contract is None or contract.get("status") != task_contract.ACTIVE:
            return ev
        folder = str(turn.copy.workdir) if turn.copy is not None else turn.workdir
        try:
            results = await task_contract.check(contract, folder)
        except OSError:
            logger.warning("The task contract could not be checked", exc_info=True)
            return ev
        updated = await asyncio.to_thread(self.contracts.record, turn.contract, results)
        if updated is None:  # removed by the owner while it was being checked
            return ev
        turn.activity.contract = updated
        if updated["status"] == task_contract.ACTIVE:
            try:
                self.prompt_queue.add(QueueRequest(
                    prompt=task_contract.fix_request(updated, results), engine=turn.engine, workdir=turn.workdir,
                    conversation_id=cid, model=turn.model or None, effort=turn.effort or None))
            except Exception:  # noqa: BLE001 - a full queue: the card still says what fails
                logger.warning("The contract fix could not be queued", exc_info=True)
        return {**ev, "contract": task_contract.labelled(updated)}

    async def _save_diary(self, turn: Turn, cid: str, reply: str) -> None:
        """Turn diary: the steps of this answer, kept beside the conversation."""
        try:
            await asyncio.to_thread(self.turn_history.save, turn.engine, cid, reply, turn.activity)
        except (sqlite3.Error, OSError):
            logger.warning("Could not save the conversation activity.")

    def _context(self, turn: Turn, ev: dict[str, Any], cid: str) -> dict[str, Any]:
        """Context: whether the conversation is getting long, and how full its window is."""
        hint = self.context_hints.check(turn.engine, cid, turn.model, ev.get("usage"))
        if hint:
            ev = {**ev, "compact_hint": hint}
        if gauge := measure_context(turn.model, ev.get("usage")):
            ev = {**ev, "context_usage": gauge}
        return ev

    async def _start_notices(self, turn: Turn, ev: dict[str, Any]) -> list[dict[str, Any]]:
        """Copies: the steps that say the answer only reads, or works in a copy (bound to the new conversation)."""
        notices = []
        if turn.slot.read_only:
            notices.append(read_only_notice())
        if turn.copy is not None:
            if ev.get("conversation_id") and not turn.copy.conversation_id:
                await self.turn_copies.bind_copy(turn.copy, str(ev["conversation_id"]), turn.engine)
            notices.append(self.turn_copies.copy_notice(turn.copy))
        for notice in notices:
            turn.activity.record(notice)
        return notices
