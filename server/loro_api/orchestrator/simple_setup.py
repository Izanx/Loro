"""CAP-29: the simple orchestrator settings: templates to start from, the automatic backup engines and what the
clients need to show what Loro fills in by itself (see `roles.py` for the fixed tables)."""

from __future__ import annotations

from typing import Any

from .. import i18n
from .models import CAPABILITIES, MAX_PARALLEL, OrchestratorProfile
from .roles import (
    COST_RANK,
    PARALLEL_WHEN_ON,
    QUOTA_RESERVE_PERCENT,
    ROLE_APTITUDES,
    ROLE_COSTS,
    ROLES,
    deduced_capability,
)

# Preferred principal when it is installed, in this order; otherwise the first installed engine.
PRINCIPAL_ORDER = ("claude", "codex", "agy", "opencode")
TEMPLATE_IDS = ("fast_cheap", "only_claude", "mixed", "max_quality", "free")


def auto_fallbacks(profile: OrchestratorProfile, ready: set[str]) -> list[str]:
    """The installed engines, cheapest first (an engine costs what its cheapest executor in the team costs; one
    outside the team counts as normal). Quota and recent failures are checked when a backup is picked."""
    team_order = {worker.engine: i for i, worker in reversed(list(enumerate(profile.executors)))}
    cost: dict[str, int] = {}
    for worker in profile.executors:
        cost[worker.engine] = min(cost.get(worker.engine, 2), COST_RANK.get(worker.cost, 1))
    return sorted(ready, key=lambda engine: (cost.get(engine, COST_RANK["normal"]),
                                             team_order.get(engine, len(profile.executors)), engine))


def fallback_engines(profile: OrchestratorProfile, ready: set[str]) -> list[str]:
    return auto_fallbacks(profile, ready) if profile.fallback_auto else list(profile.fallback_engines)


def _principal_engine(available: list[str]) -> str:
    return next((engine for engine in PRINCIPAL_ORDER if engine in available), available[0] if available else "")


def _executor(engine: str, n: int, role: str, effort: str = "") -> dict[str, Any]:
    return {"id": f"{engine}-{n}", "engine": engine, "model": "", "effort": effort, "mode": "auto",
            "role": role, "cost": ROLE_COSTS.get(role, "normal"), "aptitudes": {}, "capabilities": {}, "tags": [], "notes": "", "default": False}


def _numbered(executors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Unique ids per engine (claude-1, claude-2…) and the first one as the default."""
    seen: dict[str, int] = {}
    for i, worker in enumerate(executors):
        seen[worker["engine"]] = seen.get(worker["engine"], 0) + 1
        worker["id"] = f"{worker['engine']}-{seen[worker['engine']]}"
        worker["default"] = i == 0
    return executors


def _profile(name: str, principal: str, effort: str, executors: list[dict[str, Any]], decision: str, *,
             parallel: bool = False, review: bool = False, reserve: str = "none", free: bool = False) -> dict[str, Any]:
    return {"name": name, "principal": {"engine": principal, "model": "", "effort": effort, "mode": "auto"},
            "executors": _numbered(executors), "decision_mode": decision,
            "max_parallel": PARALLEL_WHEN_ON if parallel else 1, "final_review": review, "background": False,
            "quota_reserve": reserve, "fallback_auto": True, "fallback_engines": [],
            "route_by_skill": not free, "check_capabilities": not free}


# What each template carries (engines, efforts, roles, switches) is provisional. (decidir)
def templates(available: list[str]) -> list[dict[str, Any]]:
    """The templates to start from, built with the installed engines. «Solo Claude» only with Claude."""
    if not available:
        return []
    principal = _principal_engine(available)
    out = [
        {"id": "fast_cheap", "name": i18n.t("Quick and cheap"),
         "summary": i18n.t("One light executor for simple tasks; low effort and savings first."),
         "profile": _profile(i18n.t("Quick and cheap"), principal, "low",
                             [_executor(principal, 1, "simple", "low")], "economy")},
    ]
    if "claude" in available:
        out.append({"id": "only_claude", "name": i18n.t("Only Claude"),
                    "summary": i18n.t("Claude as principal and two Claude executors: one for simple tasks, one for complex ones."),
                    "profile": _profile(i18n.t("Only Claude"), "claude", "",
                                        [_executor("claude", 1, "simple", "low"), _executor("claude", 2, "complex", "high")],
                                        "balanced", parallel=True)})
    mixed = [_executor(engine, 1, "complex" if engine == principal else "all") for engine in available[:6]]
    out.append({"id": "mixed", "name": i18n.t("Mix of engines"),
                "summary": i18n.t("One executor per installed engine, working in parallel."),
                "profile": _profile(i18n.t("Mix of engines"), principal, "", mixed, "balanced", parallel=len(mixed) > 1)})
    out.append({"id": "max_quality", "name": i18n.t("Highest quality"),
                "summary": i18n.t("High effort everywhere, executors for complex work and a review at the end."),
                "profile": _profile(i18n.t("Highest quality"), principal, "high",
                                    [_executor(engine, 1, "complex", "high") for engine in available[:6]], "quality",
                                    review=True)})
    free = [_executor(engine, 1, "all") for engine in available[:6]]
    out.append({"id": "free", "name": i18n.t("Free"),
                "summary": i18n.t("The principal chooses who takes each task: no aptitudes and no permission checks."),
                "profile": _profile(i18n.t("Free"), principal, "", free, "balanced", parallel=len(free) > 1, free=True)})
    return out


def simple_settings(available: list[str]) -> dict[str, Any]:
    """What the clients need to fill the simple screen: roles with their starting aptitudes, the reserve levels,
    the parallel value, the capabilities Loro deduces per mode and the templates."""
    return {
        "roles": list(ROLES), "role_aptitudes": ROLE_APTITUDES, "role_costs": ROLE_COSTS,
        "quota_reserves": QUOTA_RESERVE_PERCENT, "parallel_when_on": PARALLEL_WHEN_ON, "max_parallel": MAX_PARALLEL,
        "deduced_capabilities": {mode: {name: deduced_capability(mode, name) for name in CAPABILITIES}
                                 for mode in ("auto", "plan")},
        "templates": templates(available),
    }
