"""«Several versions» (task 67, ORCA-ORQ-05): the same task to 2 or 3 executors of different engines.

Each version runs in its own executor copy (`worktrees.create(..., branch=…)`) and is never merged on its own: the
overlapping scope rule does not apply here, because the versions never meet. When they end, a read-only reviewer
(the ORQ-D final reviewer, from an engine that did not write one if the team has it) reads every diff against the
goal and recommends one; the owner decides. The set waits in the meta of the answer (`versions`) with its status:

- "pending": the copies are still there; the owner may apply one or discard them all.
- "applied": the chosen one went in with the executor copies' merge (`worktrees.merge`); the others were kept as
  patches in the orchestration's folder and every copy was removed.
- "discarded": all were kept as patches and every copy was removed.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import subprocess
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import diffstat, i18n, project_secrets, worktrees
from .orchestrator.models import (
    ENGINE_NAMES,
    Delegation,
    Executor,
    OrchestratorProfile,
    Participant,
)
from .orchestrator.prompts import executor_prompt
from .orchestrator.reports import check_command, clip_middle, not_run_note, report_status, run_check
from .orchestrator.routing import QuotaBudget, choose_executor
from .orchestrator.store import OrchestrationStore
from .orchestrator.turns import ChildTurn, QuotaRemaining, RunChild, _ran_model
from .orchestrator.usage import _accumulate_usage, usage_meta

PENDING = "pending"
APPLIED = "applied"
DISCARDED = "discarded"
KEY = "versions"  # where the set lives in the meta of the answer

DIFF_LIMIT = 12_000  # what each version keeps of its diff for the clients
REVIEW_DIFF_LIMIT = 6_000  # what the reviewer gets of each diff in its brief (it can read the copy)
REPORT_LIMIT = 3_000
CHECK_LIMIT = 3_000
SUMMARY_FILES = 30

_RECOMMEND = re.compile(r"RECOMIENDO:\s*(\d+|ninguna|none)", re.IGNORECASE)


class VersionsError(RuntimeError):
    """The set cannot be resolved as asked (not found, already resolved, the version does not apply)."""


@dataclass
class VersionTools:
    """What the server provides: a copy per version, its changes, its check and its removal."""

    create: Callable[[str], Awaitable[Any]]  # name -> tree with `.workdir`
    collect: Callable[[Any], Awaitable[bytes]]  # tree -> its changes as a binary patch
    remove: Callable[[Any], Awaitable[None]]
    check: Callable[[str, str], Awaitable[str]] | None = None  # (command, folder of the copy) -> its output


def tools_for(workdir: str, base: Path, timeout: int) -> VersionTools:
    """Executor copies of the project at `workdir`, each on its own temporary branch (so it can commit)."""

    async def create(name: str) -> Any:
        return await asyncio.to_thread(worktrees.create, workdir, base, name, branch=f"loro/version-{name}")

    async def collect(tree: Any) -> bytes:
        try:
            return await asyncio.to_thread(worktrees.collect, tree)
        except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
            return b""

    async def remove(tree: Any) -> None:
        await asyncio.to_thread(worktrees.remove, tree)

    async def check(command: str, folder: str) -> str:
        secrets = project_secrets.values_for(workdir)
        runnable = check_command(command, workdir)
        if runnable is None:
            return not_run_note(command)
        output = await asyncio.to_thread(run_check, runnable, folder, timeout, project_secrets.environment(workdir))
        return str(project_secrets.hide(output, secrets))

    return VersionTools(create, collect, remove, check)


def tree_data(tree: Any) -> dict[str, str]:
    """What is needed to find a copy again when the owner chooses (it outlives the turn and a restart)."""
    return {key: str(getattr(tree, key, "") or "") for key in
            ("root", "workdir", "baseline", "project_root", "base_commit", "branch")}


def tree_of(data: dict[str, Any]) -> worktrees.Worktree:
    return worktrees.Worktree(Path(data["root"]), Path(data["workdir"]), str(data["baseline"]),
                              Path(data["project_root"]), str(data.get("base_commit") or ""),
                              str(data.get("branch") or ""))


def git_summary(patch: bytes) -> tuple[list[str], dict[str, int], str]:
    """(files, totals, one line per file «path +added −removed») of a version's changes."""
    files = [f for f in worktrees.changed_files(patch) if not worktrees._is_noise(f)]
    stats = diffstat.parse(patch.decode("utf-8", errors="replace"))
    added = sum(a for a, _ in stats.values())
    removed = sum(r for _, r in stats.values())
    lines = [f"{path} +{stats.get(path, (0, 0))[0]} −{stats.get(path, (0, 0))[1]}" for path in files[:SUMMARY_FILES]]
    if len(files) > SUMMARY_FILES:
        lines.append(i18n.t("… and {} more files", len(files) - SUMMARY_FILES))
    return files, {"files": len(files), "added": added, "removed": removed}, "\n".join(lines)


def compare_prompt(goal: str, items: list[dict[str, Any]]) -> str:
    blocks = []
    for item in items:
        tokens = int((item.get("usage") or {}).get("total_tokens") or 0)
        blocks.append("### " + i18n.t(
            "Version {}: {} ({})\nIt ended: {}\nIts copy: {}\nGit summary:\n{}\nCheck: {}\nTokens: {}\nIts report:\n{}\nIts diff:\n{}",
            item["n"], ENGINE_NAMES.get(item["engine"], item["engine"]), item["executor_id"],
            item.get("error") or item.get("status") or "—", (item.get("copy") or {}).get("workdir") or "—",
            item.get("summary") or "—", item.get("check") or "—", tokens or "—",
            clip_middle(str(item.get("report") or ""), REPORT_LIMIT) or "—",
            clip_middle(str(item.get("diff") or ""), REVIEW_DIFF_LIMIT) or "—"))
    return i18n.t(
        "You compare {} versions of the same task, each made by a different engine in its own copy of the project. "
        "Read only: change nothing. The goal:\n{}\n\n{}\n\nRead the diffs (and the files in each copy if you need "
        "to); do not trust the reports. Judge which one best does what was asked, with the least risk and with real "
        "evidence of its checks. The user decides; you only recommend. Answer in under 200 words. The first line must "
        "be exactly «RECOMIENDO: N» with the number of the version, or «RECOMIENDO: ninguna» if none is acceptable; "
        "then why, and what the others miss.",
        len(items), goal[:3000], "\n\n".join(blocks))


def recommended(text: str, count: int) -> int:
    """The version the reviewer recommends (1-based), 0 for none or an answer without the line."""
    found = _RECOMMEND.search(text or "")
    if not found or not found.group(1).isdigit():
        return 0
    n = int(found.group(1))
    return n if 1 <= n <= count else 0


async def pick_versions(
    profile: OrchestratorProfile, request: Delegation, workdir: str, count: int,
    quota_remaining: QuotaRemaining | None, available: set[str], history: list[dict[str, Any]],
    recent_failure: Callable[..., str | None] | None = None, budget: QuotaBudget | None = None,
) -> tuple[list[Executor], list[str]]:
    """Up to `count` executors of different engines, chosen like any task (quota reserves, sign-in, aptitude):
    after each pick, every executor of that engine is left out. Also says why the rest could not run."""
    picked: list[Executor] = []
    excluded: set[str] = set()
    reasons: list[str] = []
    for _ in range(count):
        worker, _cands, why = await choose_executor(profile, request, workdir, quota_remaining, available, excluded,
                                                    history, recent_failure, budget=budget)
        if worker is None:
            if why:
                reasons.append(why)
            break
        picked.append(worker)
        excluded |= {w.id for w in profile.executors if w.engine == worker.engine}
    return picked, reasons


async def run_versions(
    *,
    orchestration: dict[str, Any],
    profile: OrchestratorProfile,
    asked: str,
    instruction: str,
    count: int,
    verification: str,
    store: OrchestrationStore,
    run_child: RunChild,
    save: Callable[..., Awaitable[Any]],
    tools: VersionTools,
    quota_remaining: QuotaRemaining | None = None,
    available: Callable[[], set[str]] | None = None,
    recent_failure: Callable[..., str | None] | None = None,
    budget: QuotaBudget | None = None,
    cancel_event: asyncio.Event | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run the versions at the same time, compare them and leave the set waiting for the owner."""
    oid = str(orchestration["id"])
    await save(store.add_message, oid, "user", asked)
    yield {"type": "orchestration", "orchestration_id": oid, "title": orchestration["title"],
           "workdir": orchestration.get("workdir") or ""}
    ready = available() if available else set(ENGINE_NAMES)
    request = Delegation(instruction=instruction, reason=i18n.t("Several versions"), writes=True,
                         verification=verification)
    workers, reasons = await pick_versions(profile, request, orchestration["workdir"], count, quota_remaining, ready,
                                           await save(store.messages, oid), recent_failure, budget)
    if len(workers) < 2:
        message = i18n.t("Several versions need two executors of different engines available now.")
        if reasons:
            message += " " + i18n.t("Reasons: {}.", "; ".join(reasons))
        await save(store.add_message, oid, "error", message, {"role": "principal", KEY: True})
        yield {"type": "error", "message": message, "agent_role": "principal", "orchestration_id": oid}
        return

    set_id = uuid.uuid4().hex[:12]
    states: list[dict[str, Any]] = []
    keep = False  # the copies stay only when the set waits for the owner
    tasks: list[asyncio.Task[None]] = []
    usage_totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    try:
        for n, worker in enumerate(workers, 1):
            delegation_id = uuid.uuid4().hex[:16]
            tree = await tools.create(f"{oid}-{set_id}-{n}")
            child_id = f"{worker.id}-v{delegation_id[:6]}"
            await save(store.register_worker, oid, child_id, worker)
            meta = {"engine": worker.engine, "model": worker.model, "round": 1, "executor_id": worker.id,
                    "delegation_id": delegation_id, "reason": request.reason, "area": request.area,
                    "difficulty": request.difficulty, "writes": True, "scope": [], "parallel": True,
                    "version": n, "versions_id": set_id, **({"title": request.title} if request.title else {})}
            await save(store.add_message, oid, "delegation", request.full_instruction(), meta)
            yield {"type": "delegation", "round": 1, "instruction": request.full_instruction(), "engine": worker.engine,
                   "model": worker.model, "executor_id": worker.id, "reason": request.reason, "scope": [],
                   "delegation_id": delegation_id, "parallel": True, "version": n, "versions_id": set_id}
            states.append({"n": n, "worker": worker, "tree": tree, "delegation_id": delegation_id,
                           "child_id": child_id, "report": "", "done": None, "failure": None})

        queue: asyncio.Queue[tuple[int, dict[str, Any] | None]] = asyncio.Queue()

        async def drive(index: int) -> None:
            state = states[index]
            turn = ChildTurn("executor", state["worker"], None, executor_prompt(request.full_instruction(), 1),
                             uuid.uuid4().hex, 1, profile=profile, workdir=str(state["tree"].workdir), isolated=True,
                             delegation_id=state["delegation_id"])
            try:
                async for ev in run_child(turn):
                    await queue.put((index, ev))
                    if ev["type"] in {"error", "cancelled"}:
                        break
            except Exception as exc:  # noqa: BLE001 - one version failing must not stop the others
                await queue.put((index, {"type": "error", "message": str(exc) or i18n.t("The executor failed")}))
            finally:
                await queue.put((index, None))

        tasks = [asyncio.create_task(drive(i)) for i in range(len(states))]
        running = len(tasks)
        while running:
            index, ev = await queue.get()
            if ev is None:
                running -= 1
                continue
            state = states[index]
            if state["failure"] is not None:
                continue
            if ev["type"] == "init" and ev.get("conversation_id"):
                await save(store.set_worker_conversation, oid, state["child_id"], str(ev["conversation_id"]))
                state["ran_model"] = _ran_model(ev)
                continue
            if ev["type"] == "delta":
                state["report"] += str(ev.get("text") or "")
            if ev["type"] == "done":
                state["done"] = ev
                _accumulate_usage(usage_totals, ev.get("usage"))
                continue
            if ev["type"] in {"error", "cancelled"}:
                state["failure"] = ev
                yield {**ev, "type": "executor_error", "agent_role": "executor", "round": 1,
                       "executor_id": state["worker"].id, "delegation_id": state["delegation_id"]}
                continue
            yield {**ev, "agent_role": "executor", "round": 1, "executor_id": state["worker"].id,
                   "delegation_id": state["delegation_id"]}
        await asyncio.gather(*tasks, return_exceptions=True)
        if cancel_event is not None and cancel_event.is_set():
            await save(store.add_message, oid, "error", "(Cancelled)", {"role": "principal"})  # the mark every client reads as «stopped», not a failure
            yield {"type": "cancelled", "message": i18n.t("Run cancelled"), "agent_role": "principal",
                   "orchestration_id": oid}
            return

        items: list[dict[str, Any]] = []
        for state in states:
            worker, failure, done = state["worker"], state["failure"], state["done"] or {}
            text = (i18n.t("The executor failed: {}", failure.get("message") or "error") if failure is not None
                    else str(done.get("response") or state["report"]))
            check = ""
            if verification and failure is None and tools.check is not None:
                check = (await tools.check(verification, str(state["tree"].workdir)))[-CHECK_LIMIT:]
            # After the check: whatever it touched is part of what the owner sees, and of what may be applied.
            patch = await tools.collect(state["tree"])
            files, totals, summary = git_summary(patch)
            status = report_status(text, verification=verification, failed=failure is not None)
            report_usage = usage_meta(done.get("usage"))
            model = state.get("ran_model") or worker.model
            item = {"n": state["n"], "executor_id": worker.id, "engine": worker.engine, "model": model,
                    "delegation_id": state["delegation_id"], "status": status, "failed": failure is not None,
                    "error": str((failure or {}).get("message") or ""), "files": files, "stat": totals,
                    "summary": summary, "check": check, "usage": report_usage,
                    "report": clip_middle(text, REPORT_LIMIT, state["delegation_id"]),
                    "diff": patch.decode("utf-8", errors="replace")[:DIFF_LIMIT],
                    "diff_clipped": len(patch) > DIFF_LIMIT, "copy": tree_data(state["tree"]), "patch": "",
                    "digest": hashlib.sha256(patch).hexdigest()}
            items.append(item)
            note = i18n.t("Version {} of {}: kept in its copy until you choose.", state["n"], len(states))
            meta = {"status": status, "engine": worker.engine, "round": 1, "files": files, "executor_id": worker.id,
                    "delegation_id": state["delegation_id"], "area": request.area, "parallel": True,
                    "conversation_id": None, "failed": failure is not None, "applied": False,
                    "error_kind": str((failure or {}).get("error_kind") or ""), "usage": report_usage, "model": model,
                    "version": state["n"], "versions_id": set_id}
            await save(store.add_message, oid, "report", f"{text}\n\n{note}", meta)
            yield {"type": "report", "round": 1, "text": f"{text}\n\n{note}", "files": files, "engine": worker.engine,
                   "executor_id": worker.id, "delegation_id": state["delegation_id"], "status": status,
                   "parallel": True, "applied": False, "usage": report_usage, "model": model,
                   "version": state["n"], "versions_id": set_id}

        verdict, reviewer = "", {}
        async for ev in _compare(orchestration, profile, instruction, items, store, run_child, save, ready,
                                 quota_remaining, recent_failure, budget, usage_totals):
            if ev["type"] == "_verdict":
                verdict, reviewer = str(ev["text"]), dict(ev["reviewer"])
                continue
            yield ev
        best = recommended(verdict, len(items))
        versions = {"id": set_id, "status": PENDING, "goal": instruction, "verification": verification,
                    "recommended": best, "recommendation": verdict, "reviewer": reviewer, "chosen": 0, "message": "",
                    "items": items}
        if verdict:
            answer = verdict
        else:
            answer = i18n.t("Nobody could compare the versions. Look at them and choose one.")
        answer += "\n\n" + i18n.t("The versions wait in their copies. Nothing is applied until you choose one.")
        await save(store.add_message, oid, "principal", answer,
                   {"engine": reviewer.get("engine") or profile.principal.engine, KEY: versions,
                    "usage": usage_meta(usage_totals)})
        keep = True
        yield {"type": KEY, KEY: versions, "orchestration_id": oid}
        yield {"type": "done", "response": answer, "orchestration_id": oid, "conversation_id": oid, "rounds": 1,
               "usage": usage_totals if usage_totals["total_tokens"] > 0 else None, KEY: versions}
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if not keep:  # failed, cancelled or the client went away before the set was saved: nothing is left behind
            for state in states:
                await tools.remove(state["tree"])


async def _compare(
    orchestration: dict[str, Any], profile: OrchestratorProfile, goal: str, items: list[dict[str, Any]],
    store: OrchestrationStore, run_child: RunChild, save: Callable[..., Awaitable[Any]], ready: set[str],
    quota_remaining: QuotaRemaining | None, recent_failure: Callable[..., str | None] | None,
    budget: QuotaBudget | None, usage_totals: dict[str, int],
) -> AsyncIterator[dict[str, Any]]:
    """ORQ-D's read-only reviewer reads every version and recommends one (`_verdict`; nothing if it cannot run)."""
    if not any(item["files"] for item in items):
        return  # nothing to compare: no version changed a file
    oid = str(orchestration["id"])
    wanted = Delegation(instruction="review", area="revision", difficulty="media", writes=False)
    writers = {item["engine"] for item in items}
    history = await save(store.messages, oid)
    picked = None
    for excluded in ({w.id for w in profile.executors if w.engine in writers}, set()):
        picked, _, _ = await choose_executor(profile, wanted, orchestration["workdir"], quota_remaining, ready,
                                             excluded, history, recent_failure, budget=budget)
        if picked is not None:
            break
    if picked is None:
        return
    reviewer_id = f"review-{picked.id}"
    participant = Participant(picked.engine, picked.model, picked.effort, "plan")
    await save(store.register_worker, oid, reviewer_id, participant)
    turn = ChildTurn("executor", participant, None, compare_prompt(goal, items), uuid.uuid4().hex, 1, profile=profile)
    text, finished, ran = "", None, ""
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
            return  # a reviewer that could not run never blocks the versions: the owner still chooses
        yield {**ev, "agent_role": "executor", "round": 1, "executor_id": reviewer_id}
    if finished is None:
        return
    _accumulate_usage(usage_totals, finished.get("usage"))
    verdict = str(finished.get("response") or text).strip()
    delegation_id = f"{reviewer_id}-{uuid.uuid4().hex[:6]}"
    await save(store.add_message, oid, "report", verdict,
               {"engine": picked.engine, "round": 1, "files": [], "executor_id": reviewer_id,
                "delegation_id": delegation_id, "area": "revision", "review": True,
                "usage": usage_meta(finished.get("usage")), "model": ran or picked.model})
    yield {"type": "report", "round": 1, "text": verdict, "files": [], "engine": picked.engine,
           "executor_id": reviewer_id, "delegation_id": delegation_id, "review": True, "model": ran or picked.model}
    yield {"type": "_verdict", "text": verdict,
           "reviewer": {"engine": picked.engine, "executor_id": picked.id, "model": ran or picked.model}}


def find(messages: list[dict[str, Any]], set_id: str) -> dict[str, Any] | None:
    """The set `set_id` among the messages of an orchestration."""
    for message in reversed(messages):
        found = (message.get("meta") or {}).get(KEY)
        if isinstance(found, dict) and found.get("id") == set_id:
            return found
    return None


logger = logging.getLogger(__name__)


def pending_sets(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sets still waiting for the owner (the latest state of each)."""
    latest: dict[str, dict[str, Any]] = {}
    for message in messages:
        found = (message.get("meta") or {}).get(KEY)
        if isinstance(found, dict) and found.get("id"):
            latest[str(found["id"])] = found
    return [found for found in latest.values() if found.get("status") == PENDING]


def keep_pending_as_patches(messages: list[dict[str, Any]], patches: Path) -> int:
    """Before an orchestration is deleted: its pending versions become patch files and their copies go (SGF-02).

    Returns how many sets were kept. The patches are the only trace of the work, so they go outside the folder that
    is about to be removed."""
    kept = 0
    for found in pending_sets(messages):
        try:
            discard_copies(resolve(found, 0, patches, remove_copies=False))
            kept += 1
        except (VersionsError, worktrees.WorktreeError, OSError):
            logger.warning("Pending versions could not be kept before deleting the orchestration", exc_info=True)
    return kept


def discard_copies(versions: dict[str, Any]) -> None:
    """Remove every copy of a set that is already resolved and recorded."""
    for item in versions.get("items") or []:
        try:
            worktrees.remove(tree_of(item["copy"]))
        except (worktrees.WorktreeError, OSError, KeyError):
            logger.warning("A version copy could not be removed; it is cleaned at the next start", exc_info=True)


def resolve(versions: dict[str, Any], chosen: int, patches: Path, *, remove_copies: bool = True) -> dict[str, Any]:
    """Apply version `chosen` (0 = none: discard them all), keep the others as patches and remove every copy.

    The chosen one goes in with the executor copies' merge: its commits as commits when nothing clashes, what
    clashes with the folder kept apart (patch and three versions per file). If it does not apply at all, nothing
    is touched or removed and VersionsError says why, so the owner can choose another. Returns the updated set.

    With `remove_copies=False` the copies stay until the caller has recorded the result (`discard_copies`): a failure
    in between must not leave the work applied or the copies gone while the set still reads as pending (SGF-01).
    """
    if versions.get("status") != PENDING:
        raise VersionsError(i18n.t("These versions were already resolved"))
    items = list(versions.get("items") or [])
    if chosen and not any(item.get("n") == chosen for item in items):
        raise VersionsError(i18n.t("That version does not exist"))
    message = ""
    for item in items:
        if item.get("n") != chosen:
            continue
        tree = tree_of(item["copy"])
        if not tree.root.is_dir():
            raise VersionsError(i18n.t("The copy of this version is no longer there"))
        # Only what was shown to choose: a copy that changed since (by hand, a tool) is not applied blind.
        if item.get("digest") and hashlib.sha256(worktrees.collect(tree)).hexdigest() != item["digest"]:
            raise VersionsError(i18n.t("This version changed after it was shown to you. Look at it again before applying it."))
        result = worktrees.merge(tree, (), (), apply=True)
        if not result.applied:
            raise VersionsError(i18n.t("This version does not apply to the folder as it is now: {}", result.message))
        message = (i18n.t("Version {} applied.", chosen) if result.files else i18n.t("Version {} changed no files.", chosen))
        if result.commits:
            message += " " + i18n.t("Its {} commits reached the branch as commits.", result.commits)
        if result.kept_patch.strip():
            patches.mkdir(parents=True, exist_ok=True)
            rest = patches / f"{versions['id']}-v{chosen}-resto.patch"
            rest.write_bytes(result.kept_patch)
            item["patch"] = str(rest)
            message += " " + i18n.t("Part of it did not apply ({}); patch saved in {}.", result.message, rest)
        if result.conflicts:
            folder = patches / f"{versions['id']}-v{chosen}-conflictos"
            worktrees.save_conflicts(result.conflicts, folder)
            message += " " + i18n.t("Files that clash, with their three versions, in {}.", folder)
        if result.commits_note:
            message += " " + i18n.t("Note: {}.", result.commits_note)
    whole: list[str] = []
    for item in items:
        tree = tree_of(item["copy"])
        if item.get("n") != chosen and tree.root.is_dir():
            try:
                patch = worktrees.collect(tree)
            except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
                patch = b""  # not «no changes»: the whole copy is kept instead (review 0.9.0)
                kept_copy = worktrees.set_aside(tree.root, tree.project_root, patches)
                if kept_copy is not None:
                    whole.append(str(kept_copy))
            if patch.strip():
                patches.mkdir(parents=True, exist_ok=True)
                kept = patches / f"{versions['id']}-v{item['n']}.patch"
                kept.write_bytes(patch)
                item["patch"] = str(kept)
        if remove_copies and str(tree.root) not in whole:
            worktrees.remove(tree)
    kept_count = sum(1 for item in items if item.get("patch") and item.get("n") != chosen)
    if chosen and kept_count:
        message += " " + i18n.t("The other versions were kept as patches in {}.", patches)
    elif not chosen:
        message = (i18n.t("Discarded. The versions were kept as patches in {}.", patches) if kept_count
                   else i18n.t("Discarded. None of the versions had changes to keep.") if not whole else i18n.t("Discarded."))
    if whole:
        message += " " + i18n.t("These copies could not be read and are kept whole: {}.", ", ".join(whole))
    return {**versions, "items": items, "status": APPLIED if chosen else DISCARDED, "chosen": chosen,
            "message": message.strip()}
