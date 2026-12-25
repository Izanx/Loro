"""The orchestrator's turns: quota of each engine, running a principal or executor turn and the orchestration stream."""

from __future__ import annotations

import asyncio
import itertools
import json
import sqlite3
import subprocess
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Event
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import (
    aptitude,
    capability_probe,
    commands,
    executor_permissions,
    i18n,
    orchestration_cost,
    orchestration_summary,
    project_secrets,
    task_stops,
    turn_changes,
    worktrees,
)
from ..adapters.base import AgentRunContext
from ..live_run import LiveRun
from ..orchestrator import (
    CAPABILITY_LABELS,
    ChildTurn,
    Executor,
    MergeOutcome,
    OrchestratorProfile,
    ParallelTools,
    ProbeCapabilities,
    capability_status,
    check_command,
    choose_executor,
    describe_assignment,
    executor_time_note,
    not_run_note,
    principal_instructions,
    run_check,
)
from ..orchestrator.reports import VERIFICATION_TIMEOUT_SECONDS
from ..owner_notices import owner_notice
from ..request_body import json_object
from ..run_journal import TrackedRun
from ..run_slots import RunSlot
from ..server_shared import (
    cancel_runtime_proc,
    logger,
)
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    adapters = ctx.adapters
    agent_run_context = ctx.runs.agent_run_context
    cfg_mgr = ctx.cfg_mgr
    usage = ctx.usage
    default_model_for = usage.default_model_for
    describe_failure = usage.describe_failure
    download_registry = ctx.download_registry
    finish_knowledge_turn = ctx.turn_knowledge.finish
    get_adapter = ctx.get_adapter
    mcp_grants = ctx.mcp_grants
    team_board = ctx.team_board
    foreground_board = ctx.foreground_board
    team_talk = ctx.team_talk
    prepare_knowledge = ctx.turn_knowledge.prepare
    recent_engine_failure = usage.recent_failure
    record_turn_usage = usage.record_turn_usage
    run_journal = ctx.run_journal
    case_bank = ctx.case_bank
    slots = ctx.slots
    publish_activity = ctx.activity.publish
    orchestration_quota_remaining = usage.quota_remaining
    # C-51: when each agent turn ran and what it used, for the summary of each batch.
    orchestrations = ctx.orchestrations
    store_path = getattr(orchestrations, "path", None)
    child_runs = orchestration_summary.ChildRunLog(store_path) if isinstance(store_path, Path) else None

    # ----- Orchestrator (design doc §6): principal + executor, turn by turn -----

    orchestration_runs: dict[str, LiveRun] = {}
    stops = task_stops.TaskStops()  # C-64: one running task stopped by the owner
    ask_orders = itertools.count()  # 72: the order executor tasks started in, for their permissions

    def available_engines() -> set[str]:
        return {a.engine_id for a in adapters.list_adapters() if a.is_available(cfg_mgr.config)}

    async def quota_after(row_id: int, engine: str, model: str) -> None:
        """71: the reading after a turn, read apart so the turn does not wait for the engine's usage command."""
        if child_runs is None:
            return
        try:
            await orchestration_quota_remaining(engine, model)  # reads again when the cached one is old
            reading = orchestration_cost.reading(usage.cached_counting(engine, model))
            await asyncio.to_thread(child_runs.set_quota_after, row_id, reading)
        except (sqlite3.Error, RuntimeError, OSError) as exc:
            logger.info("Could not keep the quota reading after an orchestration turn: %s", exc)

    def _may_test_locally(turn: ChildTurn, profile: OrchestratorProfile, workdir: str) -> bool:
        """C-76: the owner confirmed that this executor may use the network or a browser, so its sandbox may open
        local ports (test server, Chrome, emulator). Without that confirmation the sandbox stays closed."""
        worker = turn.participant if isinstance(turn.participant, Executor) else next(
            (w for w in profile.executors if w.engine == turn.participant.engine and w.model == turn.participant.model), None)
        return worker is not None and any(
            capability_status(worker, workdir, name) == "yes" for name in ("network_access", "use_browser"))

    def orchestration_child_runner(
        orch: dict[str, Any], profile: OrchestratorProfile, previous: tuple[str, str] | None = None, slot: RunSlot | None = None,
    ) -> Callable[[ChildTurn], AsyncIterator[dict[str, Any]]]:
        workdir = orch["workdir"]

        async def run_child(turn: ChildTurn) -> AsyncIterator[dict[str, Any]]:
            engine = turn.participant.engine
            # The executor is told its exact time limit (ORQ-05); the turn itself stays the same object.
            task_prompt = turn.prompt
            if turn.role == "executor":
                configured = cfg_mgr.config.engines.get(engine)
                task_prompt += "\n\n" + executor_time_note(configured.timeout_seconds if configured else 900)
            adapter = get_adapter(engine)
            ctx = agent_run_context(slot)
            ctx.extra["detached"] = True  # never move the user's active session
            run_workdir = turn.workdir or workdir
            stop_key = (str(orch["id"]), turn.delegation_id) if turn.role == "executor" and turn.delegation_id else None
            if stop_key is not None and (reason := stops.requested(*stop_key)) is not None:
                # C-64: the owner stopped the task before its attempt started.
                stops.untrack(*stop_key, keep_reason=turn.isolated)
                yield task_stops.stopped_event(reason, had_effects=False)
                return
            if turn.isolated:
                # Parallel delegations: own run state and lock, so several CLIs run at once. The
                # orchestration still holds its project (no direct chat there meanwhile).
                ctx.runtime = slots.new_runtime()
                ctx.runtime["engine"] = engine  # the phone's notice names the engines working in parallel (and their quota)
                ctx.exec_lock = asyncio.Lock()
                if slot is not None:
                    slot.children.append(ctx.runtime)
            if stop_key is not None:
                stops.track(*stop_key, ctx.runtime)
            # The ceiling also covers reserve and substitute executors, which skip the choice by aptitude (ORQ-01).
            mode = "plan" if turn.role != "principal" and profile.read_only_team() else turn.participant.mode
            if turn.role == "principal" and slot is not None and slot.read_only:
                mode = "plan"  # its project works on something else: it reads and delegates, never writes (C-53)
            if turn.read_only:
                # Task 73: the plan turn only reads. An engine that cannot enforce that does not run it.
                if not getattr(getattr(adapter, "capabilities", None), "read_only_mode", False):
                    yield {"type": "error", "message": i18n.t(
                        "The principal's engine cannot work read only, so it cannot show the plan first. Turn off «Show the plan before delegating» or choose another principal.")}
                    return
                mode = "plan"
            if mode == "plan" and engine == "claude":
                ctx.extra["read_only"] = True
                mode = "auto"
            # 72: in safe mode an executor that may act asks the owner (never the principal) instead of only reading.
            asks_owner = turn.role == "executor" and mode != "plan" and not ctx.extra.get("read_only")
            ctx.extra["asks_owner"] = asks_owner
            if turn.role == "executor" and mode != "plan":
                ctx.extra["local_ports"] = _may_test_locally(turn, profile, workdir)  # C-76
            ask_order = next(ask_orders)
            joined = ""
            tracked: TrackedRun | None = None
            stream: AsyncIterator[dict[str, Any]] | None = None
            denials: set[asyncio.Task[bool]] = set()  # 72: one per request of the executor, until it ends
            stopped_by_owner = False
            started_at, used = None, None
            quota_before, run_model = None, ""
            try:
                grant, key = await prepare_knowledge(
                    ctx, engine, turn.conversation_id, workdir, task_prompt, turn.turn_id,
                    previous=previous if turn.role == "principal" else None,
                    override=(turn.profile or profile).principal_context if turn.role == "principal"
                    else (turn.profile or profile).executor_context,
                    mode="plan" if ctx.extra.get("read_only") else mode,
                )
                if turn.role == "executor" and grant is not None and turn.delegation_id:
                    oid, did = str(orch["id"]), turn.delegation_id

                    def team_progress(text: str, oid: str = oid, did: str = did) -> bool:
                        # Background board (keeps the notes) and, for a task of a turn in the foreground, its own.
                        told = team_board.progress(oid, did, text)
                        return bool(foreground_board.progress(oid, did, text)) or bool(told)

                    grant.on_team_progress = team_progress
                    mcp_grants.make_executor(grant, oid, did)
                    inject = None
                    if getattr(getattr(adapter, "capabilities", None), "hears_while_running", False) and hasattr(adapter, "hear"):
                        ctx.extra["team_listens"] = True
                        hear_runtime = ctx.runtime

                        async def inject(text: str, runtime: dict[str, Any] = hear_runtime) -> bool:
                            return bool(await adapter.hear(runtime, text))

                    joined = did
                    task_prompt += "\n\n" + await team_talk.join(oid, did, getattr(turn.participant, "id", "") or engine,
                                                                 turn.round_no, inject)
                if turn.role == "principal":
                    if grant is not None:
                        mcp_grants.make_principal(grant)
                        grant.delegations = turn.mcp_delegations
                        grant.ratings = turn.mcp_ratings
                        grant.questions = turn.mcp_questions
                        grant.attachments = turn.mcp_attachments  # loro_send_file (C-47)
                        grant.executor_ids = [worker.id for worker in (turn.profile or profile).executors]
                        grant.orchestration_id = str(orch["id"])
                        grant.plan_only = turn.read_only
                        grant.preview_assignment = partial(preview_assignment, orch, turn.profile or profile)
                    current_profile = turn.profile or profile
                    ready = available_engines()
                    readings = await asyncio.gather(*(orchestration_quota_remaining(w.engine, w.model)
                                                      for w in current_profile.executors), return_exceptions=True)
                    statuses = {}
                    for worker, remaining in zip(current_profile.executors, readings, strict=True):
                        remaining = remaining if isinstance(remaining, int) else None
                        statuses[worker.id] = (
                            i18n.t("engine not available") if worker.engine not in ready else
                            recent_engine_failure(worker.engine, worker.model) or
                            (f"cuota {remaining}%" if remaining is not None else i18n.t("available; no quota data"))
                        )
                    past = await asyncio.to_thread(orchestrations.project_delegations, workdir)
                    history = {worker_id: aptitude.history_line(entry) for worker_id, entry in aptitude.team_history(
                        aptitude.outcomes_from_history(past), current_profile.executors, workdir).items()}
                    if not commands.is_engine_command(engine, task_prompt):
                        # CAP-13: team decisions taken without an answer wait for its review.
                        ctx.system_wrapper += await team_talk.principal_reminder(str(orch["id"]))
                        ctx.system_wrapper += principal_instructions(
                            current_profile, turn.turn_id, mcp=grant is not None, round_no=turn.round_no,
                            executor_blocked=turn.executor_blocked, workdir=workdir, team_status=statuses,
                            team_history=history, plan_turn=turn.read_only,
                        )
                journal_start = asyncio.create_task(asyncio.to_thread(
                    run_journal.start, engine=engine, conversation_id=turn.conversation_id, workdir=run_workdir,
                    prompt=task_prompt, kind=f"orchestrator-{turn.role}", task_id=str(orch["id"]),
                ))
                try:
                    journal_id = await asyncio.shield(journal_start)
                except asyncio.CancelledError:
                    # The journal insert can finish in its thread even if the child has been cancelled.
                    tracked = TrackedRun(run_journal, ctx.runtime, await journal_start)
                    raise
                tracked = TrackedRun(run_journal, ctx.runtime, journal_id)
                answer: list[str] = []
                tools: list[dict[str, Any]] = []
                run_model = turn.participant.model or default_model_for(engine)
                # 71: the quota reading before the turn (the executor's was just read to choose it) and the task cap.
                quota_before = orchestration_cost.reading(usage.cached_counting(engine, run_model))
                task_cap = (turn.profile or profile).max_task_quota_percent if turn.role == "executor" and turn.delegation_id else 0
                budget_checked = time.monotonic()
                async def engine_events() -> AsyncIterator[dict[str, Any]]:
                    nonlocal started_at
                    # Check after preparation, including the working folder snapshot in watched().
                    if stop_key is not None and stops.requested(*stop_key) is not None:
                        return
                    started_at = datetime.now(UTC).isoformat()
                    events = adapter.stream_prompt(
                        ctx=ctx, prompt=task_prompt, model=run_model,
                        mode=mode, effort=turn.participant.effort or None, workdir=run_workdir,
                        conversation_id=turn.conversation_id or "", file_paths=turn.file_paths, file_suffix=turn.file_suffix,
                    )
                    try:
                        async for event in events:
                            yield event
                    finally:
                        if (close := getattr(events, "aclose", None)) is not None:
                            await close()

                stream = turn_changes.watched(engine_events(), cfg_mgr.data_dir, None if turn.isolated else run_workdir,
                                              conversation_id=turn.conversation_id or "", also=[str(orch["id"])])
                if turn.role == "principal" and not turn.isolated:  # the owner's task, not the pieces the team makes of it
                    stream = case_bank.observed(
                        stream, kind="orchestrator", engine=engine, model=run_model, prompt=task_prompt,
                        conversation_id=turn.conversation_id or "", workdir=run_workdir, project=workdir,
                        runtime=ctx.runtime)
                # A parallel delegation works in its own copy and reports its files when it is merged.
                async for ev in stream:
                    if stop_key is not None and (reason := stops.requested(*stop_key)) is not None:
                        # C-64: whatever comes after the owner stopped it (the end of the killed process too).
                        stopped_by_owner = True
                        if (close := getattr(stream, "aclose", None)) is not None:
                            await close()
                        yield task_stops.stopped_event(reason, had_effects=bool(tools))
                        return
                    if task_cap and quota_before and time.monotonic() - budget_checked >= orchestration_cost.BUDGET_CHECK_SECONDS:
                        budget_checked = time.monotonic()
                        usage.cached(adapter)  # refreshes an old reading in the background
                        now_reading = orchestration_cost.reading(usage.cached_counting(engine, run_model))
                        if (went := orchestration_cost.task_over_cap(quota_before, now_reading, task_cap)) is not None:
                            if (close := getattr(stream, "aclose", None)) is not None:
                                await close()  # stops the engine process
                            logger.info("Orchestration %s: task %s stopped by its quota cap (%s%% used, cap %s%%)",
                                        orch["id"], turn.delegation_id, went, task_cap)
                            yield {"type": "error", "error_kind": "budget", "had_effects": bool(tools),
                                   "message": i18n.t("Stopped by the quota budget: this task used about {}% of the "
                                                     "quota of {} (cap per task: {}%).", went, adapter.display_name, task_cap)}
                            return
                    await tracked.observe(ev)
                    if ev["type"] == "delta":
                        answer.append(str(ev.get("text") or ""))
                    if ev["type"] == "status" and ev.get("state") == "tool":
                        tools.append(ev)
                    if ev["type"] == "error":
                        ev = {**ev, **describe_failure(
                            engine, str(ev.get("message") or ""), tools, turn.participant.model or default_model_for(engine),
                            orchestration_id=str(orch["id"]),
                        )}
                    if ev["type"] == "done":
                        record_turn_usage(engine, run_model, ev.get("usage"))
                        used = ev.get("usage")
                    if ev["type"] == "done" and joined:
                        # CAP-13: decisions taken without an answer go at the top of the report, for the principal.
                        header = await team_talk.leave(str(orch["id"]), joined)
                        joined = ""
                        if header:
                            ev = {**ev, "response": header + str(ev.get("response") or "".join(answer))}
                    if ev["type"] == "done" and ev.get("conversation_id"):
                        ev = await finish_knowledge_turn(ev, engine, workdir, key, "".join(answer), turn.turn_id, grant)
                    if ev["type"] == "done" and turn.role == "principal":
                        for att in [*(ev.get("attachments") or []), *turn.mcp_attachments]:
                            path = download_registry.get(str(att.get("id") or ""))
                            if path is not None:
                                turn.attachment_paths[str(att["id"])] = str(path)
                    if ev["type"] == "permission_request" and asks_owner:
                        ev = executor_permissions.tag(ev, ctx.runtime, engine=engine, orchestration_id=str(orch["id"]),
                                                      delegation_id=turn.delegation_id, order=ask_order)
                        denial = asyncio.create_task(executor_permissions.deny_when_unanswered(
                            ctx.runtime, str(ev.get("request_id") or "")))
                        denials.add(denial)
                        denial.add_done_callback(denials.discard)
                    yield ev
                if stop_key is not None and (reason := stops.requested(*stop_key)) is not None:
                    stopped_by_owner = True  # the killed process ended without another event
                    yield task_stops.stopped_event(reason, had_effects=bool(tools))
            finally:
                if (close := getattr(stream, "aclose", None)) is not None:
                    await close()
                if stop_key is not None:
                    stops.untrack(*stop_key, keep_reason=turn.isolated)
                if stopped_by_owner and not turn.isolated:
                    # Only this executor stopped: the turn's shared run state goes on (the principal comes next).
                    ctx.runtime["cancel_requested"] = False
                for denial in list(denials):
                    denial.cancel()
                if joined:
                    await team_talk.leave(str(orch["id"]), joined)
                ctx.runtime.pop(executor_permissions.ASKER, None)
                mcp_grants.close(ctx.extra.get("mcp"))
                if turn.isolated and slot is not None and ctx.runtime in slot.children:
                    slot.children.remove(ctx.runtime)
                if tracked is not None:
                    await asyncio.to_thread(tracked.close)
                if child_runs is not None and started_at is not None:
                    try:
                        row_id = await asyncio.to_thread(
                            child_runs.record, str(orch["id"]), turn.role, started_at, used,
                            delegation_id=turn.delegation_id or "", engine=engine, model=run_model,
                            quota_before=quota_before)
                        if quota_before is not None:
                            read_after = asyncio.create_task(quota_after(row_id, engine, run_model))
                            usage.background_tasks.add(read_after)
                            read_after.add_done_callback(usage.background_tasks.discard)
                    except sqlite3.Error as exc:  # the summary never breaks a turn
                        logger.info("Could not log the orchestration turn: %s", exc)

        return run_child

    async def consult_principal(oid: str, delegation_id: str, prompt: str) -> str:
        """CAP-13: a short, separate turn of the principal's engine that answers an executor's question. It does
        not touch the principal's conversation (which may be busy with the user), only reads, and its use is logged
        with the role «consult», counted apart from the task."""
        orch = await asyncio.to_thread(orchestrations.get, oid)
        if orch is None:
            return ""
        principal = OrchestratorProfile.from_dict(json.loads(orch["profile_json"])).principal
        if principal.engine not in available_engines():
            return ""
        adapter = get_adapter(principal.engine)
        run_ctx = AgentRunContext(
            cfg=cfg_mgr.config, runtime=slots.new_runtime(), download_registry=download_registry,
            load_state=ctx.load_state, save_state=ctx.save_state, add_recent_workdir=ctx.add_recent_workdir,
            exec_lock=asyncio.Lock(), state_lock=ctx.state_lock, system_wrapper="",
        )
        run_ctx.extra["detached"] = True
        mode = "plan"
        if principal.engine == "claude":
            run_ctx.extra["read_only"] = True
            mode = "auto"
        reads = bool(getattr(getattr(adapter, "capabilities", None), "read_only_mode", False))
        model = principal.model or default_model_for(principal.engine)
        answer: list[str] = []
        used = None
        started_at = datetime.now(UTC).isoformat()
        try:
            with tempfile.TemporaryDirectory(prefix="loro-consulta-") as empty:
                # An engine that cannot keep to reading works in an empty folder: it answers from what it is told.
                async for ev in adapter.stream_prompt(
                    ctx=run_ctx, prompt=prompt, model=model, mode=mode, effort=principal.effort or None,
                    workdir=orch["workdir"] if reads else empty, conversation_id="", file_paths=[], file_suffix="",
                ):
                    if ev["type"] == "delta":
                        answer.append(str(ev.get("text") or ""))
                    elif ev["type"] == "done":
                        answer = [str(ev.get("response") or "".join(answer))]
                        used = ev.get("usage")
                        record_turn_usage(principal.engine, model, used)
                    elif ev["type"] == "error":
                        logger.info("Team consultation of %s failed: %s", oid, ev.get("message"))
        finally:
            if child_runs is not None:
                try:
                    await asyncio.to_thread(child_runs.record, oid, "consult", started_at, used,
                                            engine=principal.engine, model=model)
                except sqlite3.Error as exc:
                    logger.info("Could not log the team consultation: %s", exc)
        return "".join(answer)

    async def team_push(oid: str, ev: dict[str, Any]) -> None:
        """CAP-13: a team message as a short line in the chat of the orchestration's turn, while one runs."""
        run = orchestration_runs.get(oid)
        if run is not None and not run.finished:
            await run.push(ev)

    team_talk.consult = consult_principal
    team_talk.push = team_push

    async def preview_assignment(orch: dict[str, Any], profile: OrchestratorProfile, request: Any) -> str:
        """C-107: who Loro would give a delegated task to right now, and why when it is not who the principal
        proposed. The real choice is made when the task launches, so it can still change."""
        chosen, candidates, reason = await choose_executor(
            profile, request, orch["workdir"], orchestration_quota_remaining, available_engines(), set(),
            await asyncio.to_thread(orchestrations.messages, orch["id"]), recent_engine_failure)
        return describe_assignment(request, chosen, candidates, reason)

    def parallel_tools_for(orch: dict[str, Any], profile: OrchestratorProfile, *, may_check: bool = True) -> ParallelTools | None:
        """Working copies for parallel delegations: only in a Git repository and when enabled.

        `may_check`: Loro may run each task's check in the project after merging it (C-49); never for a
        read-only team or principal, which must not run commands there.
        """
        if (profile.max_parallel < 2 and not profile.background) or worktrees.repo_root(orch["workdir"]) is None:
            return None
        base = cfg_mgr.data_dir / "worktrees"
        oid = str(orch["id"])
        patches = orchestrations.patch_folder(oid)
        unmoved: set[Path] = set()  # copies that could be neither read nor moved aside: they stay where they are

        async def create(name: str) -> worktrees.Worktree:
            # On its own branch at the folder's HEAD, so the executor can commit (C-35).
            return await asyncio.to_thread(worktrees.create, orch["workdir"], base, name, branch=f"loro/encargo-{name}")

        def finish_sync(
            tree: worktrees.Worktree, delegation_id: str, apply: bool, scope: tuple[str, ...] | list[str],
            busy: tuple[str, ...] | list[str], is_cancelled: Callable[[], bool],
        ) -> MergeOutcome:
            cancelled = is_cancelled()
            stop_reason = stops.requested(oid, delegation_id)

            def begin() -> bool:
                nonlocal cancelled, stop_reason
                cancelled, stop_reason = stops.begin_integration(oid, delegation_id, is_cancelled)
                return not cancelled and stop_reason is None

            apply = apply and not cancelled and stop_reason is None
            result = worktrees.merge(tree, scope, busy, apply=apply, begin=begin)
            if not apply:
                begin()  # A stop can arrive while a failed task's patch is being collected too.
            kept = ""
            if result.kept_patch.strip():
                patches.mkdir(parents=True, exist_ok=True)
                kept_path = patches / f"{delegation_id}.patch"
                kept_path.write_bytes(result.kept_patch)
                kept = str(kept_path)
            conflicts_dir = ""
            if result.conflicts:  # C-43: the three versions of each clashing file, next to the kept patch
                folder = patches / f"{delegation_id}-conflictos"
                worktrees.save_conflicts(result.conflicts, folder)
                conflicts_dir = str(folder)
            return MergeOutcome(result.applied, result.message, result.files, kept, result.outside_applied,
                                result.outside_kept, result.commits, result.commits_note,
                                [c.path for c in result.conflicts], conflicts_dir,
                                cancelled=cancelled, stop_reason=stop_reason,
                                kept_files=worktrees.changed_files(result.kept_patch))

        async def finish(
            tree: worktrees.Worktree, delegation_id: str, apply: bool = True, scope: tuple[str, ...] | list[str] = (),
            busy: tuple[str, ...] | list[str] = (), cancel_event: asyncio.Event | None = None,
        ) -> MergeOutcome:
            interrupted = Event()

            def is_cancelled() -> bool:
                return interrupted.is_set() or (cancel_event is not None and cancel_event.is_set())

            async def collect_changes() -> MergeOutcome:
                try:
                    return await asyncio.to_thread(finish_sync, tree, delegation_id, apply, scope, busy, is_cancelled)
                except (worktrees.WorktreeError, OSError, subprocess.SubprocessError) as exc:
                    logger.warning("Could not collect the changes of a parallel task: %s", exc)
                    # Its copy is about to be removed: what could not be read is moved aside, never deleted (ORQ-2).
                    kept = await asyncio.to_thread(worktrees.set_aside, tree.root, tree.project_root,
                                                   cfg_mgr.data_dir / "interrupted-tasks")
                    if kept == tree.root:
                        unmoved.add(kept)
                    where = " " + i18n.t("Its whole working copy is kept in {}", kept) if kept else ""
                    return MergeOutcome(False, f"{str(exc)[:500]}{where}", [], "")

            merging = asyncio.create_task(collect_changes())
            try:
                return await asyncio.shield(merging)
            except asyncio.CancelledError:
                interrupted.set()
                await merging  # Keep the copy until the Git thread has finished saving or applying its patch.
                raise

        async def remove(tree: worktrees.Worktree) -> None:
            try:
                if tree.root not in unmoved:
                    await asyncio.to_thread(worktrees.remove, tree)
            finally:
                stops.forget(oid, tree.root.name.removeprefix(f"{oid}-"))

        async def check(command: str) -> str:
            secrets = project_secrets.values_for(orch["workdir"])
            runnable = check_command(command, orch["workdir"])
            if runnable is None:
                return not_run_note(command)
            result = await asyncio.to_thread(run_check, runnable, orch["workdir"], VERIFICATION_TIMEOUT_SECONDS,
                                             project_secrets.environment(orch["workdir"]))
            return str(project_secrets.hide(result, secrets))

        reads_only = profile.read_only_team() or profile.principal.mode == "plan"
        return ParallelTools(create=create, finish=finish, remove=remove,
                             check=check if may_check and not reads_only else None,
                             fresh_quota_remaining=partial(orchestration_quota_remaining, refresh=True))

    # ----- C-55: a capability nobody confirmed is tested before the task instead of blocking -----

    capability_probes = ctx.capability_probes
    probe_notices: dict[str, list[dict[str, Any]]] = {}  # orchestration id -> notices for its next `done`

    async def run_probe(worker: Executor, capability: str, slot: RunSlot) -> capability_probe.ProbeResult:
        """One turn of the executor in an empty temporary folder, without memories or skills."""
        prompt = capability_probe.probe_prompt(capability, slot.project)
        if prompt is None:
            return capability_probe.ProbeResult("untestable")
        if worker.engine not in available_engines():
            return capability_probe.ProbeResult("untestable", i18n.t("not available"))
        ctx = agent_run_context(slot)
        ctx.runtime, ctx.exec_lock = slots.new_runtime(), asyncio.Lock()
        ctx.extra["detached"] = True
        ctx.system_wrapper = ""
        slot.children.append(ctx.runtime)
        answer: list[str] = []
        failure = ""
        try:
            with tempfile.TemporaryDirectory(prefix="loro-prueba-") as folder:
                async with asyncio.timeout(cfg_mgr.config.mcp_action_timeout):
                    async for ev in get_adapter(worker.engine).stream_prompt(
                        ctx=ctx, prompt=prompt, model=worker.model or default_model_for(worker.engine),
                        mode=worker.mode, effort=worker.effort or None, workdir=folder, conversation_id="",
                        file_paths=[], file_suffix="",
                    ):
                        if ev["type"] == "delta":
                            answer.append(str(ev.get("text") or ""))
                        elif ev["type"] == "done":
                            answer = [str(ev.get("response") or "".join(answer))]
                        elif ev["type"] == "error":
                            failure = str(ev.get("message") or "error")
        except TimeoutError:
            failure = i18n.t("no answer in {} s", cfg_mgr.config.mcp_action_timeout)
        finally:
            if ctx.runtime in slot.children:
                slot.children.remove(ctx.runtime)
        text = " ".join("".join(answer).split())
        if not failure and capability_probe.passed(text):
            return capability_probe.ProbeResult("passed")
        return capability_probe.ProbeResult("failed", (failure or text)[:200])

    def capability_prober(orch: dict[str, Any], slot: RunSlot | None) -> ProbeCapabilities | None:
        """Tests for the executors of this orchestration; None without a slot of its own to run them in."""
        if slot is None:
            return None

        async def probe(worker: Executor, workdir: str, capabilities: list[str]) -> str:
            project = str(Path(workdir).resolve())
            for capability in capabilities:
                label = i18n.t(CAPABILITY_LABELS.get(capability, capability))
                where = (worker.id, project, capability, worker.engine, worker.model, worker.mode)
                test = capability_probe.probe_prompt(capability, project) or ""
                result = await asyncio.to_thread(capability_probes.recent, *where, None, test)
                if result is None:
                    result = await run_probe(worker, capability, slot)
                    logger.info("Capability test %s %s: %s %s", worker.id, capability, result.status, result.reason)
                    if await asyncio.to_thread(capability_probes.record, *where, result, None, test):
                        probe_notices.setdefault(str(orch["id"]), []).append(
                            owner_notice(capability_probe.CAPABILITY, f"{worker.id}: {label}", f"{worker.id}|{capability}"))
                        ctx.orch_suggestions_cache.clear()
                        publish_activity()
                if result.status == "failed":
                    return capability_probe.failure_text(label, result.reason)
            return ""

        return probe

    def take_probe_notices(oid: str) -> list[dict[str, Any]]:
        return probe_notices.pop(oid, [])

    def touched_files(tool_events: list[dict[str, Any]]) -> list[str]:
        seen: list[str] = []
        for ev in tool_events:
            if ev.get("tool_name") in {"edit_file", "write_file", "write_to_file", "replace_file_content"}:
                for path in ev.get("paths") or ([ev["detail"]] if ev.get("detail") else []):
                    if path not in seen:
                        seen.append(str(path))
        return seen

    @app.post("/orchestrations/{orchestration_id}/delegations/{delegation_id}/stop")
    async def stop_task(orchestration_id: str, delegation_id: str, request: Request) -> dict[str, Any]:
        """C-64: the owner stops ONE running task, with an optional reason. Body: {"reason": text} (may be empty).

        Only that executor stops; the rest of the turn or of the background work goes on. A parallel task's work
        is kept as a patch, not applied; the principal gets the report «The owner stopped this task: <reason>»
        and is told not to launch it again as it was. A task waiting for its executor stops when it would start.
        Answers `{"ok": true, "stopped": bool (its engine was working and was ended now)}`; 409 if it already
        ended."""
        body = await json_object(request) if await request.body() else {}
        reason = task_stops.clean_reason(body.get("reason"))
        if await asyncio.to_thread(orchestrations.get, orchestration_id) is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        messages = await asyncio.to_thread(orchestrations.messages, orchestration_id)
        mine = [m for m in messages if str((m.get("meta") or {}).get("delegation_id") or "") == delegation_id]
        if not mine:
            raise HTTPException(status_code=404, detail="Task not found")
        tracked = stops.running(orchestration_id, delegation_id)
        run = orchestration_runs.get(orchestration_id)
        working = bool(run and not run.finished) or bool(ctx.background_jobs.get(orchestration_id))
        reported = any(m["role"] == "report" and not (m.get("meta") or {}).get("review") for m in mine)
        if not tracked and (reported or not working):
            raise HTTPException(status_code=409, detail="This task is no longer running")
        try:
            runtime = stops.request(orchestration_id, delegation_id, reason)
        except task_stops.IntegrationStarted:
            raise HTTPException(status_code=409, detail="This task is no longer running") from None
        ended = bool(runtime is not None and await cancel_runtime_proc(runtime))
        logger.info("Orchestration %s: the owner stopped task %s (%s)", orchestration_id, delegation_id,
                    "with a reason" if reason else "no reason")
        ctx.prompt_queue.announce({"type": "orchestration_live", "orchestration_id": orchestration_id})
        return {"ok": True, "stopped": ended}

    return {"capability_prober": capability_prober, "take_probe_notices": take_probe_notices,
            "available_engines": available_engines, "orchestration_child_runner": orchestration_child_runner,
            "orchestration_runs": orchestration_runs, "parallel_tools_for": parallel_tools_for,
            "touched_files": touched_files}
