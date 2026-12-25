"""The turn loop: principal, then executor and principal again, until it answers or rounds run out."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from functools import partial
from pathlib import Path
from typing import Any

from .. import cross_review as adversary
from .. import i18n, makers
from ..context_hints import long_conversation, measure
from ..engines import extract_send_files
from ..owner_notices import KEY as OWNER_NOTICES
from ..owner_notices import merge_notices
from ..worktrees import overlapping_paths, scopes_overlap
from . import chains
from .context import (
    FRESH,
    context_notice,
    fresh_conversation_prompt,
    fresh_start_pending,
    history_text,
    takeover_prompt,
)
from .markers import (
    LATE_HEADERS_NOTICE,
    MALFORMED_DELEGATION_NOTICE,
    _strip_orphan_delegate_markup,
    clean_principal_answer,
    extract_delegation_requests,
    extract_ratings,
)
from .models import ENGINE_NAMES, Delegation, Executor, OrchestratorProfile, Participant
from .parallel import _run_parallel_batch, chain_fields
from .plan import build_plan
from .prompts import REVIEW_FIX, executor_prompt, owner_stopped_note, review_prompt
from .reports import report_prompt, report_status
from .routing import (
    QuotaBudget,
    choose_executor,
    next_fallback_engine,
    rejections_text,
    requested_blocked,
)
from .store import OrchestrationStore
from .turns import (
    ChildTurn,
    FilesChanged,
    ParallelTools,
    ProbeCapabilities,
    QuotaRemaining,
    RunChild,
    Snapshot,
    _ran_model,
)
from .usage import _accumulate_usage, usage_meta
from .workspace import changed_file_context


async def run_orchestration(
    *,
    orchestration: dict[str, Any],
    profile: OrchestratorProfile,
    prompt: str,
    store: OrchestrationStore,
    run_child: RunChild,
    files_changed: FilesChanged,
    save: Callable[..., Awaitable[Any]],
    snapshot: Snapshot | None = None,
    quota_remaining: QuotaRemaining | None = None,
    available: Callable[[], set[str]] | None = None,
    recent_failure: Callable[..., str | None] | None = None,
    attachments: tuple[list[Path], str] = ([], ""),
    prompt_meta: dict[str, Any] | None = None,
    parallel: ParallelTools | None = None,
    cancel_event: asyncio.Event | None = None,
    hand_off: Callable[[AsyncIterator[dict[str, Any]], str], None] | None = None,
    record_prompt: bool = True,
    start_round: int = 0,
    note: str = "",
    changed_before: tuple[list[str], str] = ([], ""),
    work_running: Callable[[], bool] | None = None,
    probe: ProbeCapabilities | None = None,
    budget: QuotaBudget | None = None,
    plan_turn: bool = False,
    cross_review: bool = False,
) -> AsyncIterator[dict[str, Any]]:
    """One user turn: principal → (executor → principal)* until it answers or rounds run out.

    Quotas (§6.3): a known quota under the profile's threshold keeps an agent from starting; an
    unknown one never blocks. After a real quota rejection, policy "auto" continues with the next
    allowed fallback engine (new conversation, told what happened and to check the real state);
    "offer" leaves the decision to the user. Nothing is ever replayed blindly.

    With `hand_off` and a profile that delegates in the background, the turn ends once the executors
    are chosen: the rest of their work is handed over, to run on its own. The turn that later carries
    their report does not record it as the user's (`record_prompt`) and keeps counting rounds
    (`start_round`), so reports cannot chain delegations forever. `note` is context for the principal.
    `changed_before` (files, engine that wrote them) is what background work merged before this turn: the
    final review covers it too (C-46).
    C-48: each answer carries how full the principal's conversation is (`context_usage`) and, past the
    threshold of `context_hints`, the «long conversation» notice (`compact_hint`); with the profile's
    `compact_after_batch` and nothing working in the background (`work_running`), the next turn of the
    principal starts a new conversation with a summary.
    Task 73: with `plan_turn` the principal only reads and its delegations are not run: they become the plan the
    owner approves (a `plan` event, and the `plan` of the final done and of the saved answer).
    """
    profile = profile.copy()
    oid = orchestration["id"]
    principal_cid = orchestration.get("principal_conversation_id")
    executor_cid = orchestration.get("executor_conversation_id")
    worker_cids = {row["executor_id"]: row["conversation_id"] for row in await save(store.workers, oid)}
    worker_id = ""
    exhausted: set[str] = set()  # engines that rejected for quota/auth during this user turn
    if record_prompt:
        await save(store.add_message, oid, "user", prompt, prompt_meta)
    yield {"type": "orchestration", "orchestration_id": oid, "title": orchestration["title"],
           "workdir": orchestration.get("workdir") or ""}

    async def below_threshold(engine: str, model: str, threshold: int) -> int | None:
        if quota_remaining is None:
            return None
        remaining = await quota_remaining(engine, model)
        if remaining is not None and (remaining == 0 or remaining < threshold):
            return remaining
        return None

    async def next_fallback(role: str) -> Participant | None:
        busy = {profile.principal.engine, *(e for e in [profile.executor.engine if profile.executor else None] if e)}
        current = profile.principal if role == "principal" else profile.executor
        return await next_fallback_engine(
            profile, role, available() if available else set(ENGINE_NAMES), exhausted | busy,
            current.mode if current else "auto", quota_remaining, recent_failure,
        )

    async def substitute(role: str, reason: str, delegation: Delegation | None = None,
                         *, delegation_id: str = "", attempt: int = 0) -> AsyncIterator[dict[str, Any]]:
        """Swap an agent for the next fallback; yields the event (nothing if none is possible)."""
        nonlocal principal_cid, executor_cid, worker_id
        team_worker = None
        if role == "executor" and delegation is not None and profile.quota_policy == "auto":
            team_worker, _, _ = await choose_executor(
                profile, delegation, orchestration["workdir"], quota_remaining,
                available() if available else set(ENGINE_NAMES),
                {w.id for w in profile.executors if w.id == worker_id or w.engine in exhausted},
                await save(store.messages, oid),
                recent_failure, probe=probe, budget=budget
            )
        replacement = (Participant(team_worker.engine, team_worker.model, team_worker.effort, team_worker.mode)
                       if team_worker else await next_fallback(role))
        if replacement is None:
            return
        if role == "executor" and delegation and delegation.writes and replacement.mode == "plan":
            return
        old = profile.principal if role == "principal" else profile.executor
        assert old is not None
        if role == "principal":
            profile.principal = replacement
            principal_cid = None
        else:
            profile.executor = replacement
            worker_id = team_worker.id if team_worker else f"fallback-{replacement.engine}-{uuid.uuid4().hex[:8]}"
            if not team_worker:
                await save(store.register_worker, oid, worker_id, replacement)
            executor_cid = worker_cids.get(worker_id)
        await save(store.replace_participant, oid, role, profile)
        if role == "executor" and team_worker:
            await save(store.activate_worker, oid, team_worker.id)
        note = f"{ENGINE_NAMES.get(old.engine, old.engine)} {reason}; sigue {ENGINE_NAMES.get(replacement.engine, replacement.engine)}."
        identity = {"delegation_id": delegation_id, "agent_role": role, "attempt": attempt,
                    "model": replacement.model} if delegation_id else {}
        await save(store.add_message, oid, "error", note, {"substitution": True, "role": role,
                                                          "from": old.engine, "to": replacement.engine, **identity})
        yield {"type": "substitution", "role": role, "from": old.engine, "to": replacement.engine,
               "executor_id": worker_id if role == "executor" else None, "message": note, **identity}

    async def plan_for(
        requests: list[Delegation], limit: int,
    ) -> tuple[list[tuple[Delegation, Executor, str, list[dict[str, Any]]]], list[str], list[dict[str, Any]]]:
        """Which delegations can run apart at the same time, each with its executor, and why the rest cannot.

        Prefer an unassigned executor with equal or higher skill when the first choice already has a task.
        Returns (plan, reasons for the principal, `executor_unavailable` events for the user).
        """
        plan: list[tuple[Delegation, Executor, str, list[dict[str, Any]]]] = []
        skipped: list[str] = []
        unavailable: list[dict[str, Any]] = []
        ready = available() if available else set(ENGINE_NAMES)
        blocked_engines = {w.id for w in profile.executors if w.engine in exhausted}
        for extra in requests:
            label = extra.instruction[:60]
            clash = next((other for other, *_ in plan if scopes_overlap(extra.scope, other.scope)), None)
            if clash is not None:
                if not extra.scope:
                    skipped.append(i18n.t("«{}»: it does not declare its scope, so it cannot run at the same time as «{}»",
                                          label, clash.instruction[:60]))
                elif not clash.scope:
                    skipped.append(i18n.t("«{}»: «{}» does not declare its scope, so nothing can run at the same time",
                                          label, clash.instruction[:60]))
                else:
                    skipped.append(i18n.t("«{}»: its scope overlaps with that of «{}» ({})", label, clash.instruction[:60],
                                          ", ".join(overlapping_paths(extra.scope, clash.scope))))
                continue
            if len(plan) >= limit:
                skipped.append(i18n.t("«{}»: over the maximum of {} at once", label, limit))
                continue
            history = await save(store.messages, oid)
            picked, cands, why = await choose_executor(
                profile, extra, orchestration["workdir"], quota_remaining, ready, blocked_engines, history, recent_failure, probe=probe, budget=budget
            )
            if picked is not None and (refused := requested_blocked(extra, cands, picked)):
                skipped.append(i18n.t("«{}»: {}", label, refused))
                unavailable.append({"type": "executor_unavailable", "role": "executor", "candidates": cands,
                                    "message": i18n.t("«{}»: {}", label, refused)})
                continue
            if picked is None:
                details = rejections_text(cands)
                reason = why + (i18n.t(" Reasons: {}.", details) if details else "")
                skipped.append(i18n.t("«{}»: {}", label, reason))
                unavailable.append({"type": "executor_unavailable", "role": "executor", "candidates": cands,
                                    "message": i18n.t("«{}»: {}", label, reason)})
                continue
            assigned = {w.id for _, w, *_ in plan}
            if picked.id in assigned:
                skill = picked.aptitudes.get(extra.area, 3)
                weaker = ({w.id for w in profile.executors if w.aptitudes.get(extra.area, 3) < skill}
                          if profile.route_by_skill else set())
                other, other_cands, _ = await choose_executor(
                    profile, extra, orchestration["workdir"], quota_remaining, ready, blocked_engines | assigned | weaker,
                    history, recent_failure, probe=probe, budget=budget,
                )
                if other is not None:
                    plan.append((extra, other, i18n.t("{} already has a task in this batch. {} has at least the same skill and takes this task.",
                                                      picked.id, other.id), other_cands))
                    continue
            plan.append((extra, picked, why, cands))
        return plan, skipped, unavailable

    async def draft_plan(requests: list[Delegation]) -> dict[str, Any]:
        """Task 73: the plan of these delegations, with the executor Loro would choose now for each (no
        capability test runs: nothing runs before «Go ahead»)."""
        ready = available() if available else set(ENGINE_NAMES)
        blocked_ids = {w.id for w in profile.executors if w.engine in exhausted}
        history = await save(store.messages, oid)
        picks: list[tuple[Any, str]] = []
        for wanted in requests:
            worker, cands, why = await choose_executor(profile, wanted, orchestration["workdir"], quota_remaining, ready,
                                                       blocked_ids, history, recent_failure)
            details = rejections_text(cands) if worker is None else ""
            picks.append((worker, why + (i18n.t(" Reasons: {}.", details) if details else "")))
        together = parallel is not None and profile.max_parallel > 1
        return build_plan(requests, picks, profile, together)

    review_files: list[str] = list(dict.fromkeys(changed_before[0]))  # files this user turn changed, for the final review
    writer_engine = changed_before[1]
    writer_model = ""  # the model that wrote the change, when known: its maker decides who reviews it (block 14)
    reviewed = False
    # Adversarial cross review (switch `automation.cross_review`): the verified problems the author was asked to fix,
    # whether the adversary already looked at that fix, and how the review ended (the badge of the answer).
    to_recheck: list[str] = []
    rechecked = False
    review_state = ""

    async def review_final(answer: str, request: Callable[[str], str] | None = None) -> AsyncIterator[dict[str, Any]]:
        """ORQ-D: a read-only reviewer, from another engine when the team has one, reads the change. `request` builds
        what it is asked from the Git summary (the adversarial review and its second look); by default, today's."""
        wanted = Delegation(instruction="review", area="revision", difficulty="media", writes=False)
        ready = available() if available else set(ENGINE_NAMES)
        blocked_ids = {w.id for w in profile.executors if w.engine in exhausted}
        picked = None
        author = (writer_engine, writer_model)
        # Another maker first, then another engine whose maker Loro cannot tell, then anyone (block 14).
        tiers = [{w.id for w in profile.executors if makers.distance(author, (w.engine, w.model)) > limit} | blocked_ids
                 for limit in (0, 1)]
        for excluded in (*tiers, blocked_ids):
            picked, _, _ = await choose_executor(profile, wanted, orchestration["workdir"], quota_remaining, ready,
                                                 excluded, await save(store.messages, oid), recent_failure, probe=probe, budget=budget)
            if picked is not None:
                break
        if picked is None:
            return
        reviewer_id = f"review-{picked.id}"
        participant = Participant(picked.engine, picked.model, picked.effort, "plan")
        if reviewer_id not in worker_cids:
            await save(store.register_worker, oid, reviewer_id, participant)
            worker_cids[reviewer_id] = None
        diff_stat, _ = await save(changed_file_context, orchestration["workdir"], review_files, [])
        asked = request(diff_stat) if request is not None else review_prompt(prompt, answer, review_files, diff_stat)
        turn = ChildTurn("executor", participant, None, asked, uuid.uuid4().hex, round_no, profile=profile)
        text, finished, ran, failure = "", None, "", None
        async for ev in run_child(turn):
            if ev["type"] == "init":
                ran = _ran_model(ev) or ran
                if ev.get("conversation_id"):
                    await save(store.set_worker_conversation, oid, reviewer_id, str(ev["conversation_id"]))
            if ev["type"] == "delta":
                text += str(ev.get("text") or "")
            if ev["type"] == "done":
                finished = ev
                continue
            if ev["type"] in {"error", "cancelled"}:
                failure = ev
                break
            yield {**ev, "agent_role": "executor", "round": round_no, "executor_id": reviewer_id, "review": True,
                   "executor_engine": picked.engine}
        if failure is not None or finished is None:
            return  # a review that could not run never blocks the answer
        _accumulate_usage(usage_totals, finished.get("usage"))
        verdict = str(finished.get("response") or text).strip()
        delegation_id = f"{reviewer_id}-{uuid.uuid4().hex[:6]}"
        await save(store.add_message, oid, "report", verdict,
                   {"engine": picked.engine, "round": round_no, "files": [], "executor_id": reviewer_id,
                    "delegation_id": delegation_id, "area": "revision", "review": True,
                    "usage": usage_meta(finished.get("usage")), "model": ran or picked.model})
        yield {"type": "report", "round": round_no, "text": verdict, "files": [], "engine": picked.engine,
               "executor_id": reviewer_id, "delegation_id": delegation_id, "review": True, "model": ran or picked.model}
        yield {"type": "_review", "verdict": verdict}

    principal_prompt = f"{note}{prompt}"
    initial_prompt = principal_prompt
    pending_files = attachments
    round_no = start_round
    executor_blocked = False
    first_turn = True
    malformed_retry_done = False
    late_headers_told = False
    usage_totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    # Files the principal sent in this request (C-47), from every one of its turns: they go out with the final done.
    sent_files: list[dict[str, Any]] = []
    sent_paths: dict[str, str] = {}

    def with_files(meta: dict[str, Any]) -> dict[str, Any]:
        if sent_files:
            meta["attachments"] = [{**att, "path": sent_paths[att["id"]]} if att.get("id") in sent_paths else dict(att)
                                   for att in sent_files]
        return meta

    # Memory and skill proposals of every principal turn (C-47): the final done carries them, as in the chat.
    # C-54: the owner notices (a proposed profile...) travel the same way.
    proposals: dict[str, list[dict[str, Any]]] = {"memory_proposals": [], "skill_proposals": [], OWNER_NOTICES: []}

    def done_extras() -> dict[str, Any]:
        extra: dict[str, Any] = {key: list(items) for key, items in proposals.items() if items}
        if sent_files:
            extra["attachments"] = list(sent_files)
        return extra

    def context_meta(usage: Any) -> dict[str, Any]:
        """C-48: the meter and the «long conversation» notice of the principal, kept with its answer."""
        meta: dict[str, Any] = {}
        if gauge := measure(profile.principal.model, usage):
            meta["context_usage"] = gauge
        if hint := long_conversation(profile.principal.engine, profile.principal.model, usage):
            meta["compact_hint"] = hint
        return meta

    async def after_batch(meta: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """C-48 «compact only at the end of each batch»: a new conversation once nothing works in the background."""
        hint = meta.get("compact_hint")
        if not hint or not profile.compact_after_batch or (work_running is not None and work_running()):
            return
        await save(store.forget_principal_conversation, oid)
        text = i18n.t("The principal's conversation carried {}% of its memory: its next turn starts a new conversation with a summary.",
                      hint["percent"])
        yield await save(context_notice, store, oid, FRESH, text, True)

    # 74: the tasks of the principal's last answer that wait for others, the next link to start on its own, and
    # whether its ids were already rejected once in this request.
    chain = chains.Chain()
    chain_wave: list[Delegation] = []
    chain_split = False
    chain_retry_done = False
    done: dict[str, Any] | None = None  # the principal's last finished turn

    async def announce_waiting(waiting: list[Delegation], link_round: int) -> AsyncIterator[dict[str, Any]]:
        """Each waiting task is saved and shown («Waits for: …») with the id it will start with."""
        for r in waiting:
            r.planned_id = r.planned_id or uuid.uuid4().hex[:16]
            meta = {"delegation_id": r.planned_id, "round": link_round, "area": r.area, "writes": r.writes,
                    "scope": list(r.scope), **chain_fields(r)}
            await save(store.add_message, oid, chains.WAITING_ROLE, r.full_instruction(), meta)
            yield {"type": "delegation_waiting", "delegation_id": r.planned_id, "instruction": r.full_instruction(),
                   "round": link_round, **chain_fields(r)}

    async def not_started(items: list[tuple[Delegation, str]]) -> AsyncIterator[dict[str, Any]]:
        """Waiting tasks that will not start, saved as a «not started» notice with why."""
        for r, why in items:
            text = chains.not_started_text(r, why)
            await save(store.add_message, oid, "report", text,
                       {"skipped": True, "not_started": True, "waiting_id": r.planned_id, **chain_fields(r)})
            yield {"type": "delegation_not_started", "delegation_id": r.planned_id, "message": text,
                   **chain_fields(r, report=True)}

    async def end_link(launched: list[Delegation], statuses: dict[str, str],
                       link: list[Delegation]) -> AsyncIterator[dict[str, Any]]:
        """After a link: how its tasks ended, and the next link if its prerequisites are complete and rounds are
        left. Otherwise the chain ends at the top of the loop, where the principal gets every report."""
        nonlocal chain_wave
        if not chain.started:
            return
        wave, blocked = chain.close_link(launched, statuses, link)
        async for ev in not_started(blocked):
            yield ev
        if not wave:
            return
        if not profile.delegates or round_no >= profile.max_rounds:
            chain.defer(wave)
            chain.stop_reason = i18n.t("the limit of {} rounds was reached", profile.max_rounds)
            return
        chain.reports.append(principal_prompt)
        chain_wave = wave

    def run_batch(plan: list[tuple[Delegation, Executor, str, list[dict[str, Any]]]], link_round: int,
                  skipped: list[str]) -> AsyncGenerator[dict[str, Any], None]:
        assert parallel is not None
        return _run_parallel_batch(
            plan, link_round, oid, store, save, run_child, parallel, profile, skipped,
            workdir=orchestration["workdir"], quota_remaining=quota_remaining,
            available_engines=available() if available else set(ENGINE_NAMES),
            recent_failure=recent_failure, exhausted=exhausted, cancel_event=cancel_event,
            usage_totals=usage_totals, probe=probe, budget=budget,
        )

    async def background_links(
        batch: AsyncGenerator[dict[str, Any], None], plan: list[tuple[Delegation, Executor, str, list[dict[str, Any]]]],
        link: list[Delegation], link_round: int, work: chains.Chain,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """74, in the background: each link runs when the one before ends, inside the handed-over work, and the
        principal gets every report together in the turn that carries them."""
        while True:
            statuses: dict[str, str] = {}
            last = ""
            async with aclosing(batch) as events:
                async for ev in events:
                    if ev["type"] == "_principal_prompt":
                        last = str(ev["text"])
                        continue
                    if ev["type"] == "report" and ev.get("local_id"):
                        statuses[str(ev["local_id"])] = str(ev.get("status") or "")
                    yield ev
            wave, blocked = work.close_link([d for d, *_ in plan], statuses, link)
            async for ev in not_started(blocked):
                yield ev
            stopped = cancel_event is not None and cancel_event.is_set()
            if wave and not stopped and link_round < profile.max_rounds:
                plan, skipped, unavailable = await plan_for(wave, max(1, profile.max_parallel))
                for ev in unavailable:
                    await save(store.add_message, oid, "report", ev["message"], {"candidates": ev["candidates"], "skipped": True})
                    yield ev
                if plan:
                    work.reports.append(last)
                    link, link_round = wave, link_round + 1
                    batch = run_batch(plan, link_round, skipped)
                    continue
                work.stop_reason = i18n.t("no executor could take it")
            elif wave and not stopped:
                work.stop_reason = i18n.t("the limit of {} rounds was reached", profile.max_rounds)
            work.defer(wave)
            async for ev in not_started(work.give_up(work.stop_reason or i18n.t("the chain stopped before it"))):
                yield ev
            if last:
                yield {"type": "_principal_prompt", "text": work.principal_prompt(last)}
            return

    while True:
        if cancel_event is not None and cancel_event.is_set():
            yield {"type": "cancelled", "message": i18n.t("Run cancelled"), "agent_role": "principal", "orchestration_id": oid}
            await save(store.add_message, oid, "error", "(Cancelled)", {"role": "principal"})  # the mark every client reads as «stopped», not a failure
            return
        if chain.started and not chain_wave:
            # 74: the chain ends: what still waits will not start, and the principal reads every link's report.
            async for ev in not_started(chain.give_up(chain.stop_reason or i18n.t("the chain stopped before it"))):
                yield ev
            principal_prompt = chain.principal_prompt(principal_prompt)
            chain = chains.Chain()
        if first_turn and recent_failure and (blocked := recent_failure(profile.principal.engine, profile.principal.model)):
            previous = profile.principal.engine
            swapped = False
            async for ev in substitute("principal", blocked):
                swapped = True
                yield ev
            if not swapped:
                message = i18n.t("Not started: {} {}. Check the sign-in or change the principal.", ENGINE_NAMES.get(previous, previous), blocked)
                await save(store.add_message, oid, "error", message, {"role": "principal", "preflight": True})
                yield {"type": "error", "message": message, "error_kind": "auth" if getattr(blocked, "kind", "") == "auth" else "quota",
                       "agent_role": "principal", "orchestration_id": oid}
                return
            principal_prompt = takeover_prompt(previous, blocked, history_text(await save(store.messages, oid)), principal_prompt)
        if first_turn and profile.min_principal_remaining_percent:
            remaining = await below_threshold(profile.principal.engine, profile.principal.model, profile.min_principal_remaining_percent)
            if remaining is not None:
                reason = i18n.t("has {}% quota left (profile reserve: {}%)", remaining, profile.min_principal_remaining_percent)
                previous = profile.principal.engine
                exhausted.add(previous)
                swapped = False
                async for ev in substitute("principal", reason):
                    swapped = True
                    yield ev
                if not swapped:
                    message = (i18n.t("Not started: {} has {}% quota left and the profile reserves it below {}%. Change the principal, lower the reserve or continue with another agent.", ENGINE_NAMES.get(previous, previous), remaining, profile.min_principal_remaining_percent))
                    await save(store.add_message, oid, "error", message, {"role": "principal", "quota_guard": True})
                    yield {"type": "quota_guard", "role": "principal", "engine": previous, "remaining_percent": remaining,
                           "threshold_percent": profile.min_principal_remaining_percent, "message": message}
                    yield {"type": "error", "message": message, "error_kind": "quota", "agent_role": "principal",
                           "orchestration_id": oid}
                    return
                principal_prompt = takeover_prompt(previous, reason, history_text(await save(store.messages, oid)), principal_prompt)
        if first_turn and not principal_cid and principal_prompt == initial_prompt:
            history = await save(store.messages, oid)
            if fresh_start_pending(history):
                principal_prompt = fresh_conversation_prompt(history[:-1] if record_prompt else history, principal_prompt)
        first_turn = False
        if chain_wave:
            # 74: the next link of a chain starts on its own; the principal reads every report at the end.
            requests, chain_wave = chain_wave, []
            chain.running = list(requests)
            visible = ""
            assert done is not None  # a link always follows a turn of the principal in this request
        else:
            turn = ChildTurn("principal", profile.principal, principal_cid, principal_prompt, uuid.uuid4().hex, round_no,
                             executor_blocked, read_only=plan_turn, profile=profile)
            if pending_files[0] or pending_files[1]:
                # Only the first principal turn gets the upload natively; later turns see the paths.
                turn.file_paths, turn.file_suffix = pending_files
                pending_files = ([], "")
            answer, done, failure = "", None, None
            # C-46: what the principal changes itself (a patch it applies by hand, an edit) also goes to the final
            # review. The same before/after snapshot of the folder that measures the executors, only when it is on.
            principal_before = await snapshot() if snapshot and profile.final_review else None
            async for ev in run_child(turn):
                if ev["type"] == "init" and ev.get("conversation_id") and not principal_cid:
                    principal_cid = str(ev["conversation_id"])
                    await save(store.set_conversation, oid, "principal", principal_cid or "")
                if ev["type"] == "delta":
                    answer += str(ev.get("text") or "")
                if ev["type"] == "done":
                    done = ev
                    continue
                if ev["type"] in {"error", "cancelled"}:
                    failure = ev
                    break
                yield {**ev, "agent_role": "principal", "round": round_no}
            if failure is not None:
                if failure["type"] == "error" and failure.get("error_kind") in {"quota", "auth"}:
                    previous = profile.principal.engine
                    exhausted.add(previous)
                    swapped = False
                    cause = i18n.t("has run out of quota") if failure.get("error_kind") == "quota" else i18n.t("needs to sign in again")
                    async for ev in substitute("principal", cause):
                        swapped = True
                        yield ev
                    if swapped:
                        effects = i18n.t(" after running commands or editing files") if failure.get("had_effects") else ""
                        principal_prompt = takeover_prompt(
                            previous, f"{cause}{effects}", history_text(await save(store.messages, oid)), principal_prompt,
                        )
                        continue
                yield {**failure, "agent_role": "principal", "orchestration_id": oid}
                await save(store.add_message, oid, "error", str(failure.get("message") or "Turno cancelado"), {"role": "principal"})
                return
            if done is None:
                yield {"type": "error", "message": i18n.t("The principal agent did not finish its turn."), "agent_role": "principal"}
                return
            _accumulate_usage(usage_totals, done.get("usage"))
            if principal_before is not None and snapshot is not None:
                principal_after = await snapshot()
                by_principal = sorted(p for p in principal_before.keys() | principal_after.keys()
                                      if principal_before.get(p) != principal_after.get(p) and p not in review_files)
                if by_principal:
                    review_files.extend(by_principal)
                    if not writer_engine:
                        writer_engine, writer_model = profile.principal.engine, profile.principal.model
            known = {att.get("id") for att in sent_files}
            for att in [*(done.get("attachments") or []), *turn.mcp_attachments]:
                if isinstance(att, dict) and att.get("id") and att["id"] not in known:
                    sent_files.append(att)
                    known.add(att["id"])
            sent_paths.update(turn.attachment_paths)
            for key, items in proposals.items():
                items.extend(p for p in done.get(key) or [] if isinstance(p, dict))
            proposals[OWNER_NOTICES] = merge_notices(proposals[OWNER_NOTICES])
            if "[[SEND_FILE:" in answer:
                # The adapter already registered these files (done["attachments"]); here only the markers go.
                answer = extract_send_files(answer, {})[0]
            answer = clean_principal_answer(answer, turn.turn_id)
            if done.get("conversation_id") and not principal_cid:
                principal_cid = str(done["conversation_id"])
                await save(store.set_conversation, oid, "principal", principal_cid or "")
            rated_text, ratings = extract_ratings(answer or str(done.get("response") or ""))
            for delegation_ref, rating, why in [*ratings, *turn.mcp_ratings]:
                if await save(store.rate_delegation, oid, delegation_ref, rating, "principal", why):
                    yield {"type": "rating", "delegation_id": delegation_ref, "rating": rating, "by": "principal",
                           "reason": why}
            visible, requests = extract_delegation_requests(rated_text, turn.turn_id)
            for raw in turn.mcp_delegations:
                try:
                    candidate = Delegation.from_dict(raw)
                except ValueError:
                    continue
                if all(candidate.instruction != r.instruction for r in requests):
                    requests.append(candidate)
            chain_split = False
            if chains.uses_dependencies(requests) and profile.delegates:
                # 74: unknown ids or a circle reject them all, with the reason, so the principal can fix them.
                if error := chains.dependency_error(requests):
                    principal_prompt = chains.rejection_notice(error, chain_retry_done)
                    executor_blocked = executor_blocked or chain_retry_done
                    chain_retry_done = True
                    message = i18n.t("Tasks not started: {}", error)
                    await save(store.add_message, oid, "report", message, {"skipped": True, "chain_error": True})
                    yield {"type": "executor_unavailable", "role": "executor", "candidates": [], "message": message}
                    continue
                chain_split = not plan_turn
        request = requests[0] if requests else None
        dropped_note = ""
        instruction = request.full_instruction() if request else None
        can_delegate = profile.delegates and round_no < profile.max_rounds and not executor_blocked
        if not requests and can_delegate and not malformed_retry_done and "[[LORO:delegate" in rated_text:
            # The principal tried to delegate but the block is unreadable: say so once instead of ending the
            # turn with raw markup in the answer and nothing done.
            malformed_retry_done = True
            principal_prompt = MALFORMED_DELEGATION_NOTICE
            continue
        late = list(dict.fromkeys(h for r in requests for h in r.late_headers))
        if late and can_delegate and not late_headers_told:
            # C-102: a header after the text is read as text. Say so once; if the principal meant it as text, it runs next time.
            late_headers_told = True
            principal_prompt = i18n.t(LATE_HEADERS_NOTICE, ", ".join(f"«{h}:»" for h in late))
            continue
        if plan_turn and requests and profile.delegates:
            drafted = await draft_plan(requests)
            final = (clean_principal_answer(_strip_orphan_delegate_markup(visible), turn.turn_id)
                     or i18n.t("This is the plan. Nothing runs until you say «Go ahead»."))
            plan_meta: dict[str, Any] = with_files({"engine": profile.principal.engine, "usage": usage_meta(done.get("usage")),
                                                    **context_meta(done.get("usage")), "plan": drafted})
            await save(store.add_message, oid, "principal", final, plan_meta)
            yield {"type": "plan", "plan": drafted, "orchestration_id": oid}
            yield {"type": "done", "response": final, "orchestration_id": oid, "conversation_id": oid, "rounds": round_no,
                   "usage": usage_totals if usage_totals["total_tokens"] > 0 else done.get("usage"), "plan": drafted,
                   **done_extras(), **{key: plan_meta[key] for key in ("context_usage", "compact_hint") if key in plan_meta}}
            return
        if plan_turn:
            can_delegate = False  # a plan turn never delegates: what it asked for is only shown
        if instruction is None or not can_delegate or profile.executor is None:
            cleaned_visible = _strip_orphan_delegate_markup(visible)
            if not cleaned_visible:
                cleaned_visible = (
                    i18n.t("The task could not be delegated because the maximum of rounds was reached.")
                    if (instruction and not can_delegate)
                    else i18n.t("The executor was not available; the task was not completed.")
                    if instruction
                    else _strip_orphan_delegate_markup(str(done.get("response") or ""))
                )
            final = clean_principal_answer(cleaned_visible, turn.turn_id)
            owner_stopped = bool(cancel_event and cancel_event.is_set())
            if cross_review and to_recheck and not rechecked and not owner_stopped:
                # The author answered after the round of fixing: the adversary looks at only that fix, once.
                rechecked = True
                second = ""
                pending_fix = list(to_recheck)
                async for ev in review_final(final, partial(adversary.recheck_prompt, pending_fix, review_files)):
                    if ev["type"] == "_review":
                        second = str(ev["verdict"])
                    else:
                        yield ev
                # A second look that could not run: the fixed answer goes out, marked as not reviewed.
                review_state = (adversary.state_after("fix", adversary.parse_verdict(second), True) if second
                                else adversary.NOT_REVIEWED)
                if review_state == adversary.UNRESOLVED:
                    final += i18n.t("\n\nAdversarial review (still not fixed): {}", (second or "")[:600])
            elif cross_review and profile.final_review and review_files and not reviewed and not plan_turn and not owner_stopped:
                reviewed = True
                verdict = ""
                async for ev in review_final(final, partial(adversary.adversarial_prompt, prompt, final, review_files)):
                    if ev["type"] == "_review":
                        verdict = str(ev["verdict"])
                    else:
                        yield ev
                first = adversary.parse_verdict(verdict) if verdict else ""
                findings = adversary.verified_findings(verdict) if first == "fix" else []
                if not verdict:
                    review_state = adversary.NOT_REVIEWED  # it could not run: the answer goes out as it is
                elif first == "fix" and not findings:
                    review_state = adversary.NOTES  # «fix» with nothing proven is only a note
                elif first == "fix":
                    if profile.delegates and round_no < profile.max_rounds and profile.executor is not None:
                        to_recheck = findings
                        principal_prompt = adversary.fix_request(findings)
                        continue
                    review_state = adversary.UNRESOLVED  # no round left to fix it: the owner is told
                    final += i18n.t("\n\nAdversarial review (not fixed): {}", verdict[:600])
                else:
                    review_state = adversary.state_after(first, None, False)
            elif profile.final_review and review_files and not reviewed and not plan_turn and not owner_stopped:
                reviewed = True
                verdict = ""
                async for ev in review_final(final):
                    if ev["type"] == "_review":
                        verdict = str(ev["verdict"])
                    else:
                        yield ev
                if verdict and REVIEW_FIX.search(verdict):
                    if profile.delegates and round_no < profile.max_rounds and profile.executor is not None:
                        principal_prompt = i18n.t("[Final review of the change, by another agent]\n{}\n\nCheck it. If it is right, delegate the fix or fix it; if it is wrong, answer the user explaining why you keep it.", verdict[:3000])
                        continue
                    final += i18n.t("\n\nFinal review (not fixed): {}", verdict[:600])
            final_meta: dict[str, Any] = with_files({"engine": profile.principal.engine, "usage": usage_meta(done.get("usage")),
                                                     **context_meta(done.get("usage"))})
            if review_state:  # the badge of the adversarial review, also when the conversation is reopened
                final_meta["review_state"] = review_state
            if turn.mcp_questions:  # C-44: the card the principal asked for, also when the conversation is reopened
                final_meta["questions"] = list(turn.mcp_questions)
                yield {"type": "question", "questions": list(turn.mcp_questions), "agent_role": "principal", "round": round_no}
            await save(store.add_message, oid, "principal", final, final_meta)
            measured: dict[str, Any] = {key: final_meta[key] for key in ("context_usage", "compact_hint") if key in final_meta}
            async for ev in after_batch(final_meta):
                yield ev
                measured = {"context_notice": ev}  # the meter starts again with the new conversation
            yield {
                "type": "done", "response": final, "orchestration_id": oid, "conversation_id": oid,
                "rounds": round_no,
                "usage": usage_totals if usage_totals["total_tokens"] > 0 else done.get("usage"),
                **done_extras(), **measured, **({"review_state": review_state} if review_state else {}),
            }
            return
        assert request is not None
        if chain_split:
            # 74: what waits for nothing starts now; the rest is announced and waits in the chain.
            chain_split = False
            requests, chain = chains.Chain.split(requests)
            request = requests[0]
            instruction = request.full_instruction()
            async for ev in announce_waiting(chain.waiting, round_no + 1):
                yield ev
        if profile.background and hand_off is not None and parallel is not None and profile.executors:
            plan, skipped, unavailable = await plan_for(requests, max(1, profile.max_parallel))
            if plan:  # otherwise the foreground path below explains why nobody can take it
                for ev in unavailable:
                    await save(store.add_message, oid, "report", ev["message"], {"candidates": ev["candidates"], "skipped": True})
                    yield ev
                round_no += 1
                batch = run_batch(plan, round_no, skipped)
                if chain.started:  # 74: in the background the next links run inside the handed-over work
                    batch = background_links(batch, plan, requests, round_no, chain)
                    chain = chains.Chain()
                names = ", ".join(dict.fromkeys(ENGINE_NAMES.get(worker.engine, worker.engine) for _, worker, *_ in plan))
                final = visible.strip() or i18n.t("Handed over to {}. I will report when it finishes.", names)
                context = context_meta(done.get("usage"))
                await save(store.add_message, oid, "principal", final,
                           with_files({"engine": profile.principal.engine, "round": round_no, "usage": usage_meta(done.get("usage")),
                                       **context}))
                try:
                    for _ in plan:  # the batch announces each task first; what follows is their work
                        yield await anext(batch)
                    hand_off(batch, " · ".join(delegation.instruction[:80] for delegation, *_ in plan))
                except BaseException:
                    await batch.aclose()
                    raise
                yield {"type": "done", "response": final, "orchestration_id": oid, "conversation_id": oid,
                       "rounds": round_no, "background": len(plan),
                       "usage": usage_totals if usage_totals["total_tokens"] > 0 else done.get("usage"), **done_extras(),
                       **context}
                return
        if len(requests) > 1:
            launched = False
            if parallel is not None and profile.max_parallel > 1 and profile.executors:
                plan, skipped, unavailable = await plan_for(requests, profile.max_parallel)
                if plan:
                    for ev in unavailable:
                        await save(store.add_message, oid, "report", ev["message"], {"candidates": ev["candidates"], "skipped": True})
                        yield ev
                if len(plan) > 1:
                    launched = True
                    round_no += 1
                    if visible.strip():
                        await save(store.add_message, oid, "principal", visible.strip(),
                                   {"engine": profile.principal.engine, "round": round_no})
                        yield {"type": "principal_note", "text": visible.strip(), "round": round_no}
                    link_statuses: dict[str, str] = {}
                    async with aclosing(run_batch(plan, round_no, skipped)) as events:
                        async for ev in events:
                            if ev["type"] == "_principal_prompt":
                                principal_prompt = ev["text"]
                            else:
                                if ev["type"] == "report" and ev.get("files") and ev.get("applied"):
                                    review_files.extend(f for f in ev["files"] if f not in review_files)
                                    writer_engine = str(ev.get("engine") or writer_engine)
                                    writer_model = str(ev.get("model") or "")
                                if ev["type"] == "report" and ev.get("local_id"):
                                    link_statuses[str(ev["local_id"])] = str(ev.get("status") or "")
                                yield ev
                    async for ev in end_link([d for d, *_ in plan], link_statuses, requests):
                        yield ev
                    continue
                if len(plan) == 1 and plan[0][0] is not request:
                    # Only a later request was usable: run that one instead of re-evaluating the first.
                    request = plan[0][0]
                    instruction = request.full_instruction()
                dropped = [i18n.t("«{}»", r.instruction[:60]) for r in requests if r is not request]
                logging.getLogger("loro-api").info(
                    "Orchestration %s: parallel run not started (%d requests): %s", oid, len(requests), "; ".join(skipped) or i18n.t("no reason"))
                dropped_note = ("\nNo se lanzaron en paralelo: " + "; ".join(skipped or dropped)
                                + i18n.t(". Delegate them in later rounds if needed."))
            if not launched and not dropped_note:
                dropped_note = (i18n.t("\nOnly the first task was started (parallel work is off or the folder is not a Git repository). Delegate the others in later rounds if needed."))
            if chain.started:
                dropped_note = ""  # 74: in a chain, the others start in the next link on their own
        chosen, candidates, selection_reason = await choose_executor(
            profile, request, orchestration["workdir"], quota_remaining,
            available() if available else set(ENGINE_NAMES),
            {w.id for w in profile.executors if w.engine in exhausted},
            await save(store.messages, oid),
            recent_failure, probe=probe, budget=budget
        )
        if chosen is not None and (refused := requested_blocked(request, candidates, chosen)):
            await save(store.add_message, oid, "report", refused, {"candidates": candidates, "skipped": True})
            yield {"type": "executor_unavailable", "role": "executor", "message": refused, "candidates": candidates}
            principal_prompt = refused
            executor_blocked = True
            continue
        if chosen is None:
            swapped = False
            if not request.required_capabilities:
                async for ev in substitute("executor", i18n.t("has no suitable executor in the team"), request):
                    swapped = True
                    yield ev
            if not swapped:
                why = rejections_text(candidates)
                hint = (i18n.t(" If it is about unconfirmed capabilities, the user can confirm them in Set up → Team, or you can delegate without asking for that capability.")
                        if any(c.get("missing_capabilities") for c in candidates) else "")
                reason = (selection_reason + (f" Motivos: {why}." if why else "") + hint
                          + i18n.t(" Tell the user the real state; do not delegate in this turn."))
                await save(store.add_message, oid, "report", reason, {"candidates": candidates, "skipped": True})
                # Quota is the reason when every rejection is about quota (clients show it as such).
                quota_only = bool(candidates) and all(c.get("quota_block") for c in candidates)
                yield {"type": "quota_guard" if quota_only else "executor_unavailable", "role": "executor",
                       "message": reason, "candidates": candidates}
                principal_prompt = reason
                executor_blocked = True
                continue
            selection_reason = i18n.t("No suitable executors; {} was used as the backup engine.", profile.executor.engine)
        else:
            worker_id = chosen.id
            profile.executor = Participant(chosen.engine, chosen.model, chosen.effort, chosen.mode)
            executor_cid = worker_cids.get(worker_id)
            await save(store.activate_worker, oid, worker_id)
        remaining = await below_threshold(profile.executor.engine, profile.executor.model, profile.min_executor_remaining_percent)
        if remaining is not None:
            exhausted.add(profile.executor.engine)
            swapped = False
            async for ev in substitute("executor", i18n.t("has {}% quota left (profile threshold: {}%)", remaining, profile.min_executor_remaining_percent), request):
                swapped = True
                yield ev
            if not swapped:
                reason = (
                    i18n.t("Task not started: {} has {}% quota left (profile threshold: {}%). Answer the user yourself with what you know; do not delegate this turn.", ENGINE_NAMES.get(profile.executor.engine, profile.executor.engine), remaining, profile.min_executor_remaining_percent)
                )
                await save(store.add_message, oid, "report", reason, {"engine": profile.executor.engine, "skipped": True})
                yield {"type": "quota_guard", "role": "executor", "engine": profile.executor.engine, "remaining_percent": remaining,
                       "threshold_percent": profile.min_executor_remaining_percent, "message": reason}
                principal_prompt = reason
                executor_blocked = True
                continue
        if cancel_event is not None and cancel_event.is_set():  # FAB84-03: the owner pressed Stop while the principal prepared
            yield {"type": "cancelled", "message": i18n.t("Run cancelled"), "agent_role": "principal", "orchestration_id": oid}
            await save(store.add_message, oid, "error", "(Cancelled)", {"role": "principal"})
            return
        round_no += 1
        delegation_id = request.planned_id or uuid.uuid4().hex[:16]
        if visible.strip():
            await save(store.add_message, oid, "principal", visible.strip(), {"engine": profile.principal.engine, "round": round_no})
            yield {"type": "principal_note", "text": visible.strip(), "round": round_no}
        delegation_meta = {"engine": profile.executor.engine, "round": round_no, "executor_id": worker_id,
                           "delegation_id": delegation_id, "model": profile.executor.model, "attempt": 0,
                           "continues": request.continues,
                           "reason": request.reason, "area": request.area, "difficulty": request.difficulty,
                           "writes": request.writes, "scope": request.scope,
                           "required_capabilities": request.required_capabilities,
                           "candidates": candidates, "selection_reason": selection_reason, **chain_fields(request)}
        await save(store.add_message, oid, "delegation", instruction or "", delegation_meta)
        yield {"type": "delegation", "round": round_no, "instruction": instruction, "engine": profile.executor.engine,
               "model": profile.executor.model, "executor_id": worker_id, "reason": request.reason,
               "scope": request.scope, "selection_reason": selection_reason, "delegation_id": delegation_id, "attempt": 0,
               **chain_fields(request)}
        task = executor_prompt(instruction, round_no)
        report, report_done, tool_events, ran_model = "", None, [], ""
        stopped: dict[str, Any] | None = None  # C-64: the owner stopped this task from its card
        before = await snapshot() if snapshot else {}
        attempt_no = 0
        while True:  # one executor attempt, plus one per quota substitution
            executor = profile.executor
            work = ChildTurn("executor", executor, executor_cid, task, uuid.uuid4().hex, round_no, profile=profile,
                             delegation_id=delegation_id)
            failure = None
            async for ev in run_child(work):
                if ev["type"] == "init":
                    ran_model = _ran_model(ev) or ran_model
                if ev["type"] == "init" and ev.get("conversation_id") and not executor_cid:
                    executor_cid = str(ev["conversation_id"])
                    if worker_id:
                        worker_cids[worker_id] = executor_cid
                        await save(store.set_worker_conversation, oid, worker_id, executor_cid)
                    else:
                        await save(store.set_conversation, oid, "executor", executor_cid)
                if ev["type"] == "delta":
                    report += str(ev.get("text") or "")
                if ev["type"] == "status" and ev.get("state") == "tool":
                    tool_events.append(ev)
                if ev["type"] == "done":
                    report_done = ev
                    continue
                if ev["type"] in {"error", "cancelled"}:
                    failure = ev
                    break
                yield {**ev, "agent_role": "executor", "round": round_no, "delegation_id": delegation_id,
                       "attempt": attempt_no}
            if failure is None:
                break
            message = str(failure.get("message") or i18n.t("The executor was cancelled"))
            yield {**failure, "type": "executor_error", "agent_role": "executor", "round": round_no,
                   "delegation_id": delegation_id, "attempt": attempt_no}
            if failure.get("stopped_by_owner"):
                stopped = failure
                message = owner_stopped_note(str(failure.get("stop_reason") or ""))
            await save(store.add_message, oid, "report", f"Error: {message}" if stopped is None else message,
                       {"engine": executor.engine, "round": round_no, "failed": True, "status": "not_done",
                        "error_kind": str(failure.get("error_kind") or ""), "model": ran_model or executor.model,
                        "executor_id": worker_id, "delegation_id": delegation_id, "attempt": attempt_no, "area": request.area,
                        **({"stopped_by_owner": True, "stop_reason": str(failure.get("stop_reason") or "")}
                           if stopped is not None else {})})
            if stopped is not None:
                report, report_done = message, {}
                break
            if failure["type"] == "error" and failure.get("error_kind") in {"quota", "auth"}:
                exhausted.add(executor.engine)
                swapped = False
                cause = i18n.t("has run out of quota") if failure.get("error_kind") == "quota" else i18n.t("needs to sign in again")
                async for ev in substitute("executor", cause, request, delegation_id=delegation_id, attempt=attempt_no + 1):
                    swapped = True
                    attempt_no = ev["attempt"]
                    yield ev
                if swapped:
                    ran_model = ""
                    if failure.get("had_effects"):
                        task = (i18n.t("{}\n\nNotice: a previous executor ran out of quota after running commands or editing files. Check the real state first and do not repeat what is already done.", task))
                    report = ""
                    continue
            # The principal must hear about it: it decides with the real state, never a blind retry.
            report = i18n.t("The executor failed: {}", message) + (i18n.t(" (it got to run commands or edit files)") if failure.get("had_effects") else "")
            report_done = {}
            break
        if report_done is None:
            report = report or i18n.t("The executor did not finish its turn.")
        if report_done and report_done.get("conversation_id") and not executor_cid:
            executor_cid = str(report_done["conversation_id"])
            if worker_id:
                worker_cids[worker_id] = executor_cid
                await save(store.set_worker_conversation, oid, worker_id, executor_cid)
            else:
                await save(store.set_conversation, oid, "executor", executor_cid)
        report_text = str((report_done or {}).get("response") or report)
        # An empty `report_done` is a failure the principal is told about; None, a turn that never finished.
        status = report_status(report_text, verification=request.verification, failed=not report_done)
        files = files_changed(tool_events)
        if snapshot:
            after = await snapshot()
            files += sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p) and p not in files)
        diff_stat, outside_scope = await save(changed_file_context, orchestration["workdir"], files, request.scope)
        if outside_scope:
            warning = i18n.t("It touched outside its scope:") + ", ".join(outside_scope)
            await save(store.add_message, oid, "scope_warning", warning,
                       {"delegation_id": delegation_id, "executor_id": worker_id, "files": outside_scope})
            yield {"type": "scope_warning", "round": round_no, "message": warning,
                   "executor_id": worker_id, "delegation_id": delegation_id, "files": outside_scope}
        if report_done:
            _accumulate_usage(usage_totals, report_done.get("usage"))
            await save(store.add_message, oid, "report", report_text,
                       {"engine": profile.executor.engine, "round": round_no, "files": files,
                        "conversation_id": executor_cid,
                        "executor_id": worker_id, "delegation_id": delegation_id, "attempt": attempt_no, "area": request.area,
                        "usage": usage_meta(report_done.get("usage")), "model": ran_model or profile.executor.model,
                        "status": status})
            yield {"type": "report", "round": round_no, "text": report_text, "files": files,
                   "engine": profile.executor.engine, "executor_id": worker_id, "delegation_id": delegation_id,
                   "model": ran_model or profile.executor.model, "status": status, "attempt": attempt_no,
                   **chain_fields(request, report=True)}
        if request.writes and files:
            review_files.extend(f for f in files if f not in review_files)
            writer_engine, writer_model = profile.executor.engine, ran_model or profile.executor.model
        checked = ""
        if request.verification and files and report_done and parallel is not None and parallel.check is not None:
            checked = await parallel.check(request.verification)
        principal_prompt = report_prompt(
            report_text, round_no, profile.max_rounds, files, diff_stat=diff_stat,
            scope_warning=", ".join(outside_scope), verification=request.verification, delegation_id=delegation_id,
            checked=checked, status=status,
        ) + f"\nId de este encargo: {delegation_id}." + dropped_note
        if request.executor_id and request.executor_id != worker_id and selection_reason:
            principal_prompt += i18n.t("\nAssignment: {}", selection_reason)
        if stopped is not None:
            # C-64: no report to check: why it stopped and what to do instead. It worked in the folder itself,
            # so what it changed before stopping is there.
            principal_prompt = (f"{owner_stopped_note(str(stopped.get('stop_reason') or ''))}\n"
                                + (i18n.t("Files it touched before stopping: {}.", ", ".join(files[:30])) + "\n" if files else "")
                                + f"Id de este encargo: {delegation_id}." + dropped_note)
        async for ev in end_link([request], {request.local_id: status} if request.local_id else {}, requests):
            yield ev
