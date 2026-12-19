"""Independent delegations run at the same time, each in its own working copy."""

from __future__ import annotations

import asyncio
import inspect
import re
import shlex
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from .. import i18n, task_stops
from ..worktrees import files_outside_scope, rooted
from .chains import DONE, DONE_WITH_PATCH_PENDING, status_text
from .markers import RATING_INSTRUCTION
from .models import ENGINE_NAMES, MAX_REPORT_TO_PRINCIPAL, Delegation, Executor, OrchestratorProfile
from .prompts import executor_prompt, owner_stopped_note
from .reports import checked_note, clip_middle, parse_report, report_status, status_label
from .routing import QuotaBudget, choose_executor, next_fallback_engine
from .store import OrchestrationStore
from .turns import (
    ChildTurn,
    MergeOutcome,
    ParallelTools,
    ProbeCapabilities,
    QuotaRemaining,
    RunChild,
    _ran_model,
)
from .usage import _accumulate_usage, usage_meta


def _patch_command(kept: str, paths: list[str]) -> str:
    # Git treats --include values as patterns. Escape them before quoting the shell arguments.
    patterns = [re.sub(r"([\\*?\[])", r"\\\1", path) for path in paths]
    return shlex.join(["git", "apply", *(f"--include={p}" for p in patterns), "--", kept])


def chain_fields(request: Delegation, *, report: bool = False) -> dict[str, Any]:
    """Task 74: the id of a task in its turn and what it waited for, for its delegation event and message (a report
    only carries the id, so the chain knows how that task ended). ORQ-VISTA-2: also its title, if it has one."""
    fields: dict[str, Any] = {}
    if request.title and not report:
        fields["title"] = request.title  # ORQ-VISTA-2: the title the principal gave it
    if request.local_id:
        fields["local_id"] = request.local_id
    if request.after and not report:
        fields["after"] = list(request.after)
        fields["after_titles"] = list(request.after_titles)
    # C-65: «Done means» reads them from here (the text of a long task is clipped in the live view).
    if request.verification and not report:
        fields["verification"] = request.verification
    if request.constraints and not report:
        fields["constraints"] = request.constraints
    return fields


# Declared scopes of the parallel delegations running right now, per project folder: a change outside
# a delegation's scope is not applied when it falls inside another running one (C-34).
_RUNNING_SCOPES: dict[str, dict[str, list[str]]] = {}
class _QuotaWindow:
    """Uncapped attempts share an engine; a capped attempt needs it to itself."""

    def __init__(self) -> None:
        self.changed = asyncio.Condition()
        self.active = 0
        self.capped = False
        self.waiting_capped = 0

    @asynccontextmanager
    async def attempt(self, *, capped: bool) -> AsyncIterator[None]:
        async with self.changed:
            if capped:
                self.waiting_capped += 1
                try:
                    await self.changed.wait_for(lambda: self.active == 0)
                    self.capped = True
                finally:
                    self.waiting_capped -= 1
                    self.changed.notify_all()
            else:
                await self.changed.wait_for(lambda: not self.capped and self.waiting_capped == 0)
            self.active += 1
        try:
            yield
        finally:
            async with self.changed:
                self.active -= 1
                if capped:
                    self.capped = False
                self.changed.notify_all()


_QUOTA_WINDOWS: WeakValueDictionary[str, _QuotaWindow] = WeakValueDictionary()


async def _run_parallel_batch(
    plan: list[tuple[Delegation, Executor, str, list[dict[str, Any]]]],
    round_no: int, oid: str, store: OrchestrationStore, save: Callable[..., Awaitable[Any]],
    run_child: RunChild, tools: ParallelTools,
    profile: OrchestratorProfile, skipped: list[str],
    *,
    workdir: str = "",
    quota_remaining: QuotaRemaining | None = None,
    available_engines: set[str] | None = None,
    recent_failure: Callable[..., str | None] | None = None,
    exhausted: set[str] | None = None,
    cancel_event: asyncio.Event | None = None,
    usage_totals: dict[str, int] | None = None,
    probe: ProbeCapabilities | None = None,
    budget: QuotaBudget | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """Run independent delegations at the same time, each in its own working copy, then bring
    their changes back.

    An executor rejected for quota or sign-in is replaced as in the foreground (quota policy «auto»):
    by another executor of the team, else by a fallback engine, also after it ran commands or edited
    files (the replacement is told to check the real state, and the principal is told in the report).
    Every engine that fails this way is left out for the rest of the turn, so attempts end once no engine
    is left. Any other failure goes to the principal."""
    queue: asyncio.Queue[tuple[int, dict[str, Any] | None]] = asyncio.Queue()
    trees: list[Any] = []
    states: list[dict[str, Any]] = []
    tasks: list[asyncio.Task[None]] = []
    stop_watcher: asyncio.Task[None] | None = None
    scope_ids: list[str] = []
    running_key = str(Path(workdir).resolve()) if workdir else f"orchestration:{oid}"
    running_scopes = _RUNNING_SCOPES.setdefault(running_key, {})
    try:
        for request, worker, why, cands in plan:
            delegation_id = request.planned_id or uuid.uuid4().hex[:16]
            scope_ids.append(delegation_id)
            running_scopes[delegation_id] = list(request.scope) or ["."]
            creation = asyncio.ensure_future(tools.create(f"{oid}-{delegation_id}"))
            try:
                tree = await asyncio.shield(creation)
            except asyncio.CancelledError:
                # The Git operation can finish in its thread even after the batch is cancelled.
                trees.append(await creation)
                raise
            trees.append(tree)
            # CLI sessions are tied to their folder, so each task starts with a separate session.
            child_id = f"{worker.id}-p{delegation_id}"
            await save(store.register_worker, oid, child_id, worker)
            meta = {"engine": worker.engine, "model": worker.model, "continues": request.continues,
                    "round": round_no, "executor_id": worker.id, "delegation_id": delegation_id, "attempt": 0,
                    "reason": request.reason, "area": request.area, "difficulty": request.difficulty,
                    "writes": request.writes, "scope": request.scope, "candidates": cands,
                    "selection_reason": why, "parallel": True, **chain_fields(request)}
            await save(store.add_message, oid, "delegation", request.full_instruction(), meta)
            yield {"type": "delegation", "round": round_no, "instruction": request.full_instruction(), "engine": worker.engine,
                   "model": worker.model, "executor_id": worker.id, "reason": request.reason, "scope": request.scope,
                   "selection_reason": why, "delegation_id": delegation_id, "attempt": 0,
                   "parallel": True, **chain_fields(request)}
            states.append({"request": request, "worker": worker, "delegation_id": delegation_id, "child_id": child_id,
                           "report": "", "done": None, "failure": None,
                           "planned": worker.id, "why": why, "attempt": 0})

        out_of_quota = exhausted if exhausted is not None else set()
        quota_lock = asyncio.Lock()
        admission_quota = quota_remaining
        if profile.max_task_quota_percent and tools.fresh_quota_remaining is not None:
            admission_quota = tools.fresh_quota_remaining
        ready = available_engines if available_engines is not None else set(ENGINE_NAMES)

        async def admit(worker: Executor) -> dict[str, Any] | None:
            async with quota_lock:
                if worker.engine not in out_of_quota:
                    threshold = worker.min_remaining_percent
                    if threshold is None:
                        threshold = profile.min_executor_remaining_percent
                    remaining = await admission_quota(worker.engine, worker.model) if admission_quota else None
                    if remaining is not None and (remaining == 0 or remaining < threshold):
                        return {"type": "error", "error_kind": "quota",
                                "message": i18n.t("quota {}% under the {}% threshold", remaining, threshold)}
                    if budget is not None and (reason := await budget(worker)):
                        return {"type": "error", "error_kind": "budget", "message": reason}
                # A concurrent attempt may have failed while admission was reading quota or the run log.
                if worker.engine in out_of_quota:
                    return {"type": "error", "error_kind": "quota",
                            "message": i18n.t("This engine is unavailable after a quota or sign-in failure.")}
                return None

        async def attempt(index: int, turn: ChildTurn) -> dict[str, Any] | None:
            stream = run_child(turn)
            try:
                async for ev in stream:
                    if ev["type"] in {"error", "cancelled"}:
                        if ev["type"] == "error" and ev.get("error_kind") in {"quota", "auth"}:
                            out_of_quota.add(turn.participant.engine)
                        return ev
                    await queue.put((index, ev))
            finally:
                if (close := getattr(stream, "aclose", None)) is not None:
                    await close()
            return None

        async def replacement_for(
            request: Delegation, worker: Executor, rejected: set[str], fallback_rejected: set[str],
        ) -> Executor | None:
            excluded = rejected | {w.id for w in profile.executors if w.engine in out_of_quota}
            replacement, _, _ = await choose_executor(
                profile, request, workdir, quota_remaining, ready, excluded,
                await save(store.messages, oid), recent_failure, probe=probe, budget=budget,
            )
            if replacement is not None:
                return replacement
            fallback = await next_fallback_engine(
                profile, "executor", ready, out_of_quota | fallback_rejected | {profile.principal.engine},
                worker.mode, quota_remaining, recent_failure,
            )
            if fallback is None or (request.writes and fallback.mode == "plan"):
                return None
            return Executor(fallback.engine, fallback.model, fallback.effort, fallback.mode,
                            id=f"fallback-{fallback.engine}-{uuid.uuid4().hex[:8]}")

        async def drive_attempts(index: int) -> None:
            state = states[index]
            request, worker, did = state["request"], state["worker"], state["delegation_id"]
            task = executor_prompt(request.full_instruction(), round_no)
            rejected: set[str] = set()
            fallback_rejected: set[str] = set()
            attempt_no = 0
            while True:
                # A per-task cap measures the drop of a shared window. Hold this engine's window
                # until the attempt has closed, so its work cannot count against a sibling's cap.
                window = _QUOTA_WINDOWS.get(worker.engine)
                if window is None:
                    _QUOTA_WINDOWS[worker.engine] = window = _QuotaWindow()
                async with window.attempt(capped=bool(profile.max_task_quota_percent)):
                    if cancel_event is not None and cancel_event.is_set():
                        raise asyncio.CancelledError
                    admission_failure = await admit(worker)
                    failure = admission_failure
                    if failure is None:
                        turn = ChildTurn("executor", worker, None, task, uuid.uuid4().hex, round_no,
                                         profile=profile, workdir=str(trees[index].workdir), isolated=True,
                                         delegation_id=did)
                        failure = await attempt(index, turn)
                if failure is None:
                    return
                replacement = None
                if profile.quota_policy == "auto" and (
                    admission_failure is not None or failure.get("error_kind") in {"quota", "auth"}
                ):
                    rejected.add(worker.id)
                    fallback_rejected.add(worker.engine)
                    replacement = await replacement_for(request, worker, rejected, fallback_rejected)
                if replacement is None:
                    await queue.put((index, failure))
                    return
                if admission_failure is not None:
                    cause = str(admission_failure["message"])
                else:
                    cause = i18n.t("has run out of quota") if failure.get("error_kind") == "quota" else i18n.t("needs to sign in again")
                    if failure.get("had_effects"):
                        cause += i18n.t(" after running commands or editing files")
                note = i18n.t("{} could not continue ({}). {} takes over.",
                              ENGINE_NAMES.get(worker.engine, worker.engine), cause,
                              ENGINE_NAMES.get(replacement.engine, replacement.engine))
                attempt_no += 1
                swap = {"role": "executor", "agent_role": "executor", "round": round_no, "delegation_id": did,
                        "attempt": attempt_no,
                        "from": worker.engine, "to": replacement.engine, "executor_id": replacement.id,
                        "model": replacement.model}
                await save(store.add_message, oid, "error", note, {"substitution": True, **swap})
                child_id = f"{replacement.id}-p{did}"
                await save(store.register_worker, oid, child_id, replacement)
                await queue.put((index, {"type": "substitution", **swap, "message": note,
                                         "_replacement": replacement, "_child_id": child_id}))
                if failure.get("had_effects"):  # its partial work stays in this copy
                    task = i18n.t("{}\n\nNotice: a previous executor ran out of quota after running commands or editing files. Check the real state first and do not repeat what is already done.", task)
                worker = replacement

        async def drive(index: int) -> None:
            try:
                await drive_attempts(index)
            except asyncio.CancelledError:
                queue.put_nowait((index, {"type": "cancelled", "message": i18n.t("Run cancelled")}))
                raise
            except Exception as exc:  # noqa: BLE001 - one child failing must not stop the others
                queue.put_nowait((index, {"type": "error", "message": str(exc) or i18n.t("The executor failed")}))
            finally:
                queue.put_nowait((index, None))

        async def stop_children(event: asyncio.Event) -> None:
            await event.wait()
            for task in tasks:
                task.cancel()

        tasks = [asyncio.create_task(drive(i)) for i in range(len(states))]
        if cancel_event is not None:
            stop_watcher = asyncio.create_task(stop_children(cancel_event))
        running = len(tasks)
        while running:
            index, ev = await queue.get()
            if ev is None:
                running -= 1
                continue
            state = states[index]
            worker = state["worker"]
            if ev["type"] == "substitution":
                # In queue order: from here on the replacement owns this slot, and the failed attempt's
                # partial output and failure are discarded.
                state.update(worker=ev["_replacement"], child_id=ev["_child_id"], report="", done=None,
                             failure=None, conversation_id=None, ran_model="", attempt=ev["attempt"])
                state.setdefault("substitutions", []).append(str(ev["message"]))
                yield {k: v for k, v in ev.items() if not k.startswith("_")}
                continue
            if ev["type"] == "init":
                if cid := ev.get("conversation_id"):
                    await save(store.set_worker_conversation, oid, state["child_id"], str(cid))
                    state["conversation_id"] = str(cid)
                state["ran_model"] = _ran_model(ev) or state.get("ran_model")
                continue
            if ev["type"] == "delta":
                state["report"] += str(ev.get("text") or "")
            if ev["type"] == "done":
                if (cid := ev.get("conversation_id")) and not state.get("conversation_id"):
                    await save(store.set_worker_conversation, oid, state["child_id"], str(cid))
                    state["conversation_id"] = str(cid)
                state["done"] = ev
                if usage_totals is not None:
                    _accumulate_usage(usage_totals, ev.get("usage"))
                # Its engine is done; the report still waits for the rest of the batch, and clients must not show it working.
                yield {"type": "executor_finished", "agent_role": "executor", "round": round_no, "executor_id": worker.id,
                       "delegation_id": state["delegation_id"], "attempt": state["attempt"]}
                continue
            if ev["type"] in {"error", "cancelled"}:
                state["failure"] = ev
                # Only failures with no replacement reach this queue as errors.
                yield {**ev, "type": "executor_error", "agent_role": "executor", "round": round_no,
                       "executor_id": worker.id, "delegation_id": state["delegation_id"], "attempt": state["attempt"],
                       "terminal": ev["type"] == "error"}
                continue
            yield {**ev, "agent_role": "executor", "round": round_no, "executor_id": worker.id,
                   "delegation_id": state["delegation_id"], "attempt": state["attempt"]}
        await asyncio.gather(*tasks, return_exceptions=True)

        sections = []
        finish_params = inspect.signature(tools.finish).parameters
        merged_files: dict[str, list[str]] = {}
        section_budget = max(MAX_REPORT_TO_PRINCIPAL // max(len(states), 1), 1500)
        for index, state in enumerate(states):
            worker, request = state["worker"], state["request"]
            failure = state["failure"]
            did = state["delegation_id"]
            # Paths another task owns: its declared scope (in this batch or another one running on the same
            # folder) and what the tasks merged before this one changed.
            busy = [path for other, scope in running_scopes.items() if other != did for path in rooted(trees[index], scope)]
            busy += [path for other, files_of in merged_files.items() if other != did for path in files_of]
            kwargs: dict[str, Any] = {}
            if "scope" in finish_params:
                kwargs["scope"] = request.scope
            if "busy" in finish_params:
                kwargs["busy"] = busy
            if "cancel_event" in finish_params:
                kwargs["cancel_event"] = cancel_event
            cancelled = cancel_event is not None and cancel_event.is_set()
            kwargs["apply"] = failure is None and not cancelled
            outcome = await tools.finish(trees[index], did, **kwargs)
            if isinstance(outcome, tuple):
                outcome = MergeOutcome(*outcome)
            cancelled = cancelled or outcome.cancelled
            if outcome.stop_reason is not None:
                failure = task_stops.stopped_event(outcome.stop_reason, had_effects=bool(outcome.files))
            applied, message, files, kept = outcome.applied, outcome.message, outcome.files, outcome.kept
            interrupted = failure is not None or cancelled
            clashes = set(outcome.outside_kept) | set(outcome.conflicts)
            # Older finish callbacks may only return a patch path and the list of all changed files.
            not_applied = (outcome.kept_files or [f for f in files if f in clashes or not applied]) if kept else []
            patch_pending = bool(not_applied and not interrupted)
            conflict_only = patch_pending and clashes.issuperset(not_applied)
            went_in = [f for f in files if f not in not_applied] if applied else []
            applied = applied and (bool(went_in) or not files)
            if applied:
                merged_files[did] = list(went_in)
            running_scopes.pop(did, None)
            stopped = bool((failure or {}).get("stopped_by_owner"))
            if stopped:  # C-64: the owner stopped it from its card; the principal hears why
                text = owner_stopped_note(str((failure or {}).get("stop_reason") or ""))
            elif failure is not None:
                text = i18n.t("The executor failed: {}", failure.get('message') or 'error')
            else:
                text = str((state["done"] or {}).get("response") or state["report"])
            outside = files_outside_scope(files, rooted(trees[index], request.scope))
            if cancelled and failure is None:
                note = (i18n.t("The batch was cancelled before integration. Changes were saved to a patch in {}.", kept)
                        if kept else i18n.t("The batch was cancelled before integration."))
            elif failure is not None:
                note = (i18n.t("Its partial changes were NOT applied because the task failed or was cancelled")
                        + (i18n.t("; patch saved in {}.", kept) if kept else i18n.t("; there were no changes to keep.")))
            elif applied or outcome.outside_kept:
                note = (i18n.t("Changes applied to the project.") if went_in else
                        "" if files else i18n.t("No file changes."))
                if outcome.outside_applied:
                    note += i18n.t(" Outside its scope, applied because they clash with nothing: {}.",
                                   ", ".join(outcome.outside_applied[:20]))
                if outcome.outside_kept:
                    note += i18n.t(" Outside its scope and NOT applied, because they clash with another running task or with uncommitted changes in the folder: {}; patch saved in {}.",
                                   ", ".join(outcome.outside_kept[:20]), kept)
                elif kept and applied:
                    note += i18n.t(" Part of its changes did not apply ({}); patch saved in {}.", message, kept)
                if outcome.commits:
                    note += i18n.t(" Its {} commits reached the branch as commits.", outcome.commits)
            elif kept:
                note = i18n.t("Its changes were NOT applied because of {} ({}); patch saved in {}.", i18n.t("a conflict"), message, kept)
            else:
                note = i18n.t("Changes could not be integrated: {}.", message)
            if outcome.conflicts and failure is None:
                note += i18n.t(" These files clash with the folder's current version and were left as they were: {}. Their three versions (base = where the copy started, executor = the executor's, current = the folder's) are in {}; resolve them or delegate it.",
                               ", ".join(outcome.conflicts[:20]), outcome.conflicts_dir)
            if outcome.commits_note:
                note += i18n.t(" Note: {}.", outcome.commits_note)
            note = note.strip()
            if patch_pending:
                missing = ", ".join(not_applied)
                command = _patch_command(kept, not_applied)
                if went_in:
                    note += "\n" + i18n.t("Partially applied: missing {}; apply the patch with `{}` from the project root before checking.",
                                          missing, command)
                    note += "\n" + i18n.t("Applied files that may depend on the missing changes in this task: {}.",
                                          ", ".join(went_in))
                else:
                    note += "\n" + i18n.t("Pending patch: missing {}; apply it with `{}` from the project root before checking.",
                                          missing, command)
            checked = ""
            if request.verification and not interrupted and (went_in or patch_pending) and tools.check is not None:
                checked = await tools.check(request.verification)
            verification_note = ""
            if patch_pending and checked:
                note += i18n.t("\nLoro ran the requested check with a patch pending. This is a provisional result:\n{}", checked)
            elif checked:
                verification_note = checked_note(checked)
            elif request.verification:
                verification_note = i18n.t("\nCheck requested: {}. If the report does not show its real output, do not take the task as done: ask again.",
                                           request.verification[:300])
            report_usage = usage_meta((state["done"] or {}).get("usage"))
            failed = (interrupted or (not conflict_only and (not outcome.applied or patch_pending))
                      or (patch_pending and state["done"] is None))
            verification = "" if conflict_only and checked else request.verification
            status = report_status(text, verification=verification, failed=failed)
            if status == DONE and conflict_only:
                status = DONE_WITH_PATCH_PENDING
            reported = went_in if applied or patch_pending else files
            meta = {"status": status, "engine": worker.engine, "round": round_no, "files": reported, "executor_id": worker.id,
                    "delegation_id": did, "attempt": state["attempt"], "area": request.area, "parallel": True,
                    "conversation_id": state.get("conversation_id"),
                    "error_kind": str((failure or {}).get("error_kind") or ""),
                    "failed": failed, "applied": applied, "not_applied": not_applied, "patch": kept,
                    "outside_applied": outcome.outside_applied, "outside_kept": outcome.outside_kept,
                    "commits": outcome.commits, "conflicts": outcome.conflicts,
                    "conflicts_dir": outcome.conflicts_dir,
                    "usage": report_usage, "model": state.get("ran_model") or worker.model}
            if stopped:
                meta.update(stopped_by_owner=True, stop_reason=str((failure or {}).get("stop_reason") or ""))
            await save(store.add_message, oid, "report", f"{text}\n\n{note}", meta)
            yield {"type": "report", "round": round_no, "text": f"{text}\n\n{note}", "files": reported,
                   "engine": worker.engine, "executor_id": worker.id, "delegation_id": did, "status": status,
                   "attempt": state["attempt"],
                   "parallel": True, "applied": applied, "commits": outcome.commits, "usage": report_usage,
                   "model": state.get("ran_model") or worker.model, **chain_fields(request, report=True),
                   **({"stopped_by_owner": True} if stopped else {})}
            if outside:
                warning = i18n.t("It touched outside its scope:") + ", ".join(outside)
                await save(store.add_message, oid, "scope_warning", warning,
                           {"delegation_id": did, "executor_id": worker.id, "files": outside})
                yield {"type": "scope_warning", "round": round_no, "message": warning, "executor_id": worker.id,
                       "delegation_id": did, "files": outside}
            assigned = (i18n.t("\nAssignment: {}", state["why"])
                        if request.executor_id and request.executor_id != state["planned"] else "")
            swaps = "".join(f"\n{swap}" for swap in state.get("substitutions", []))
            sections.append("### " + i18n.t("{} (task {})", worker.id, did) + "\n"
                            + i18n.t("Status: {}", status_text(status) if status == DONE_WITH_PATCH_PENDING
                                     else status_label(status)) + "\n"
                            + clip_middle(parse_report(text, did), section_budget, did) + f"\n{note}" + swaps + assigned
                            + (f"\nArchivos: {', '.join(files[:30])}" if files else "")
                            + (f"\nAviso de ámbito: {', '.join(outside)}" if outside else "")
                            + verification_note)
        closing = (i18n.t("Check the results (you can read the files) and answer the user, or delegate another round.")
                   if round_no < profile.max_rounds else
                   i18n.t("That was the last round allowed: check and answer the user with the real state."))
        extra = ("\nNo se lanzaron: " + "; ".join(skipped)) if skipped else ""
        prompt = (i18n.t("[Reports for {} parallel tasks — round {} of {}]\n", len(states), round_no, profile.max_rounds)
                  + "\n\n".join(sections) + extra + f"\n\n{closing}\n{i18n.t(RATING_INSTRUCTION)}")
        yield {"type": "_principal_prompt", "text": prompt}
    finally:
        if stop_watcher is not None:
            stop_watcher.cancel()
            await asyncio.gather(stop_watcher, return_exceptions=True)
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for did in scope_ids:
            running_scopes.pop(did, None)
        if not running_scopes:
            _RUNNING_SCOPES.pop(running_key, None)
        for tree in trees:
            await tools.remove(tree)
