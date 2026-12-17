"""CAP-28: the quota each participant of an orchestrator profile shows, from readings the caller already has."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .models import OrchestratorProfile

Counting = Callable[[str, str], dict[str, Any]]


def participant_quotas(profile: OrchestratorProfile, counting: Counting) -> dict[str, Any]:
    """The principal and each executor with the window that counts for their model.

    `counting(engine, model)` returns `{"available_percent", "limiting"}` (see `quota_errors.counting_quota`).
    `below_reserve` uses the reserve `choose_executor` applies; `falls_to` is the first other executor
    that is not below its own reserve. An unknown percent is never below a reserve.
    """
    def reading(engine: str, model: str, reserve: int) -> dict[str, Any]:
        found = counting(engine, model)
        percent = found["available_percent"]
        limiting = found["limiting"] or {}
        return {"engine": engine, "model": model, "percent": percent,
                "window": limiting.get("window"), "group": limiting.get("group"),
                "reset_at": limiting.get("reset_at"), "reserve": reserve,
                "below_reserve": percent is not None and reserve > 0 and (percent == 0 or percent < reserve)}

    principal = reading(profile.principal.engine, profile.principal.model, profile.min_principal_remaining_percent)
    executors: dict[str, dict[str, Any]] = {}
    for worker in profile.executors:
        reserve = worker.min_remaining_percent
        if reserve is None:
            reserve = profile.min_executor_remaining_percent
        executors[worker.id] = reading(worker.engine, worker.model, reserve)
    for worker_id, item in executors.items():
        if item["below_reserve"]:
            other = next((w for w in profile.executors if w.id != worker_id and not executors[w.id]["below_reserve"]), None)
            item["falls_to"] = other.id if other else None
    return {"principal": principal, "executors": executors}
