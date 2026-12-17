"""Who takes a task: executor choice for a delegation (hard filter on permissions, capabilities and
quota, then scoring) and the fallback engine that takes over a role."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from .. import i18n
from ..capability_probe import OWNER_ONLY
from .models import (
    Delegation,
    Executor,
    OrchestratorProfile,
    Participant,
    capability_status,
    missing_capabilities_text,
)
from .simple_setup import fallback_engines
from .turns import ProbeCapabilities, QuotaRemaining

# 71: why an executor may not take more work in this orchestration by its quota budget ("" = it may).
QuotaBudget = Callable[[Executor], Awaitable[str]]


class FailureReason(str):
    """A recent failure of an engine: the sentence to show, plus `kind` ("auth" or "quota") for the logic."""

    kind: str

    def __new__(cls, text: str, kind: str) -> FailureReason:
        reason = super().__new__(cls, text)
        reason.kind = kind
        return reason


def rejections_text(candidates: list[dict[str, Any]]) -> str:
    """Why each executor could not take a task, one per executor."""
    return "; ".join(f"{c['id']}: {c['rejection']}" for c in candidates if c.get("rejection"))


def requested_blocked(request: Delegation, candidates: list[dict[str, Any]], chosen: Executor | None) -> str:
    """C-75: why the executor the principal asked for cannot take the task, when Loro would hand it to another.

    Empty when there was no request, it is not blocked or nobody else is chosen. The principal then decides
    (ask for another executor, wait or do it itself) instead of the task silently going elsewhere.
    """
    if not request.executor_id or chosen is None or chosen.id == request.executor_id:
        return ""
    row = next((c for c in candidates if c["id"] == request.executor_id), None)
    if row is None or not row.get("rejection"):
        return ""
    others = [c["id"] for c in candidates if not c.get("rejection") and c["id"] != request.executor_id]
    return i18n.t("{} cannot take the task ({}). {} would be free; the task was not given to anyone. Ask the user or choose another executor yourself.",
                  request.executor_id, row["rejection"], ", ".join(others) or chosen.id)


def describe_assignment(request: Delegation, chosen: Executor | None, candidates: list[dict[str, Any]], reason: str) -> str:
    """C-107: what the principal is told when it delegates, from the same choice and the same refusal as the launch:
    who would get the task, and why when it is not who it asked for; or that it would not start."""
    if chosen is None:
        return i18n.t(" Right now no executor could take it: {}", reason)
    if refused := requested_blocked(request, candidates, chosen):
        return i18n.t(" Right now it would not start: {}", refused)
    if request.executor_id and chosen.id != request.executor_id:
        return i18n.t(" Loro will give it to {}, not to {}: {}", chosen.id, request.executor_id, reason)
    return i18n.t(" Loro will give it to {}.", chosen.id)


async def choose_executor(
    profile: OrchestratorProfile, request: Delegation, workdir: str,
    quota_remaining: QuotaRemaining | None, available: set[str], excluded: set[str],
    history: list[dict[str, Any]] | None = None,
    recent_failure: Callable[..., str | None] | None = None,
    probe: ProbeCapabilities | None = None,
    budget: QuotaBudget | None = None,
) -> tuple[Executor | None, list[dict[str, Any]], str]:
    """Deterministic hard filter followed by B2 scoring; never relax permissions/capabilities.

    Only a capability marked «No» rules an executor out. One not confirmed yet is tested first with `probe`
    (C-55); if it fails, the task goes to the next executor. `budget` (71) rules out an executor whose engine
    this orchestration has used up to its cap; like the reserve, it counts as a quota block.
    """
    candidates: list[dict[str, Any]] = []
    minimum = {"baja": 2, "media": 3, "alta": 4}[request.difficulty]
    history = history or []
    current_request = history[max((i for i, item in enumerate(history) if item.get("role") == "user"), default=-1) + 1:]
    continued_by = next((str(item.get("meta", {}).get("executor_id") or "") for item in history
                         if item.get("role") == "report" and item.get("meta", {}).get("delegation_id") == request.continues
                         and not item.get("meta", {}).get("failed")), "") if request.continues else ""
    failed_in_area = {str(item.get("meta", {}).get("executor_id") or "") for item in current_request
                      if item.get("role") == "report" and item.get("meta", {}).get("failed")
                      and item.get("meta", {}).get("area") == request.area}
    # Quotas of every executor are read at once: a slow probe must not add up per candidate.
    quota_by_worker: dict[str, int | None] = {}
    if quota_remaining:
        readings = await asyncio.gather(*(quota_remaining(w.engine, w.model) for w in profile.executors), return_exceptions=True)
        quota_by_worker = {w.id: (r if isinstance(r, int) else None) for w, r in zip(profile.executors, readings, strict=True)}
    for worker in profile.executors:
        rejection = ""
        blocked: list[str] = []
        if worker.id in excluded or worker.engine not in available:
            rejection = i18n.t("not available")
        elif recent_failure and (failure := recent_failure(worker.engine, worker.model)):
            rejection = str(failure)
        elif request.writes and worker.mode == "plan":
            rejection = i18n.t("read only")
        elif request.writes and profile.read_only_team():
            rejection = i18n.t("the team is read only")
        else:
            # Without the capability check only what cannot be undone (deploy, publish) still needs the owner's «yes».
            blocked = [name for name in request.required_capabilities
                       if (profile.check_capabilities and capability_status(worker, workdir, name) == "no")
                       or (name in OWNER_ONLY and capability_status(worker, workdir, name) != "yes")]
            if blocked:
                rejection = missing_capabilities_text(worker, workdir, blocked)
        remaining = quota_by_worker.get(worker.id) if not rejection else None
        threshold = worker.min_remaining_percent
        if threshold is None:
            threshold = profile.min_executor_remaining_percent
        quota_block = not rejection and remaining is not None and (remaining == 0 or remaining < threshold)
        if quota_block:
            rejection = i18n.t("quota {}% under the {}% threshold", remaining, threshold)
        elif not rejection and budget is not None and (over := await budget(worker)):
            rejection, quota_block = over, True
        skill = worker.aptitudes.get(request.area, 3)
        cost_weight = {"low": 1, "normal": 2, "high": 3}[worker.cost]
        diff_weight = {"baja": 3, "media": 1.5, "alta": 0.5}[request.difficulty]
        score: float
        if not profile.route_by_skill:
            score = 0.0  # no skill, no cost: the principal's pick decides, then the default one
        elif profile.decision_mode == "quality":
            score = 3 * skill
        elif profile.decision_mode == "economy":
            score = 3 * skill - 2 * cost_weight * diff_weight
        else:
            score = 3 * skill - cost_weight * diff_weight
        if worker.id == continued_by:
            score += 4
        if worker.id in failed_in_area:
            score -= 3
        if remaining is not None:
            score += 1 if remaining >= 50 else (-2 if remaining < 25 else 0)
        candidates.append({"id": worker.id, "engine": worker.engine, "score": score,
                           "skill": skill, "remaining_percent": remaining, "rejection": rejection,
                           "quota_block": quota_block,
                           "missing_capabilities": blocked if rejection and not quota_block and blocked else []})
    usable = [row for row in candidates if not row["rejection"] and (not profile.route_by_skill or row["skill"] >= minimum)]
    relaxed = False
    if not usable:
        usable = [row for row in candidates if not row["rejection"]]
        relaxed = bool(usable)
    if not usable:
        return None, candidates, i18n.t("There is no executor available with confirmed permissions and capabilities.")
    usable.sort(key=lambda row: (-row["score"], -(row["remaining_percent"] or -1),
                                 not next(w.default for w in profile.executors if w.id == row["id"])))
    best = usable[0]
    preferred = next((row for row in usable if row["id"] == request.executor_id), None)
    default = next((row for row in usable if next(w.default for w in profile.executors if w.id == row["id"])), None)
    unknown_preference = bool(request.executor_id and all(worker.id != request.executor_id for worker in profile.executors))
    selected = ((default or best) if unknown_preference else
                (preferred if preferred and (not profile.route_by_skill or best["score"] - preferred["score"] <= 2)
                 else (default or best) if not profile.route_by_skill else best)) if request.executor_id else (default or best)
    worker = next(w for w in profile.executors if w.id == selected["id"])
    reason = i18n.t("The minimum skill was relaxed.") + " " if relaxed else ""
    if unknown_preference:
        reason += i18n.t("Executor {} does not exist; {} was used.", request.executor_id, worker.id)
    elif not request.executor_id:
        reason += i18n.t("{} was used as the default executor.", worker.id) if default else i18n.t("{} was chosen by skill, cost and quota.", worker.id)
    elif worker.id != request.executor_id:
        requested = next(row for row in candidates if row["id"] == request.executor_id)
        if requested["rejection"]:
            reason += i18n.t("{} was chosen because {} is blocked ({}).",
                             worker.id, request.executor_id, requested["rejection"])
        elif requested["skill"] < minimum and not relaxed:
            reason += i18n.t("{} was chosen because {} has skill {} in {} and difficulty {} requires at least {}.",
                             worker.id, request.executor_id, requested["skill"], request.area, request.difficulty, minimum)
        else:
            reason += i18n.t("{} was chosen because {} scored {} and the best score is {}. The preferred executor must be within 2 points.",
                             worker.id, request.executor_id, requested["score"], best["score"])
    unconfirmed = [name for name in request.required_capabilities
                   if profile.check_capabilities and name not in OWNER_ONLY
                   and capability_status(worker, workdir, name) == "unknown"]
    if unconfirmed and probe is not None and (failed := await probe(worker, workdir, unconfirmed)):
        again, again_candidates, again_reason = await choose_executor(
            profile, request, workdir, quota_remaining, available, excluded | {worker.id}, history, recent_failure, probe,
            budget)
        for row in again_candidates:
            if row["id"] == worker.id:
                row["rejection"] = failed
        return again, again_candidates, again_reason
    return worker, candidates, reason.strip()


async def next_fallback_engine(
    profile: OrchestratorProfile, role: str, ready: set[str], excluded: set[str], mode: str,
    quota_remaining: QuotaRemaining | None, recent_failure: Callable[..., str | None] | None,
) -> Participant | None:
    """The first fallback engine of the profile that may take over a role (only with quota policy «auto»):
    not excluded (busy or already out of quota this turn), installed, not failing lately and with quota left.
    With `fallback_auto` (CAP-29) the list is the installed engines, cheapest first."""
    if profile.quota_policy != "auto":
        return None
    threshold = profile.min_principal_remaining_percent if role == "principal" else profile.min_executor_remaining_percent
    for engine in fallback_engines(profile, ready):
        if engine in excluded or engine not in ready:
            continue
        if recent_failure and recent_failure(engine):
            continue
        remaining = await quota_remaining(engine, "") if quota_remaining else None
        if remaining is not None and (remaining == 0 or remaining < threshold):
            continue
        return Participant(engine, "", "", mode)
    return None
