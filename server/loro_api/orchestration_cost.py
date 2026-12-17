"""71: what an orchestration cost, in tokens and in quota, and its budget by quota.

Tokens are the ones already kept: each agent turn in the run log (`orchestration_summary.ChildRunLog`) and each
report's `usage` (orchestrations recorded before the run log kept the task of each turn). No prices: with a
subscription they mean nothing.

Quota is approximate. Each agent turn keeps the reading of its engine's counting window (CAP-28) before and after
it, and the cost is how much that window went down meanwhile. Readings come in steps (the cache is refreshed
every minute at most and some engines round), the window is shared with anything else the account does at the same
time, and a window that resets in the middle tells nothing (that stretch is left out). Turns of the same engine
that overlap are counted once, as one stretch.

Budget (recommended together with the cost): besides the reserve each profile already has (below it an agent is not
started), two caps, off (0) by default (`orchestrator.models.DEFAULT_*_QUOTA_CAP_PERCENT`):
- `max_task_quota_percent`: a task that has used this much of its engine's quota is stopped (checked while it
  works, every `BUDGET_CHECK_SECONDS`, when the engine says something).
- `max_orchestration_quota_percent`: once the orchestration has used this much of an engine's quota, no new task
  goes to an executor of that engine (the principal is told, like with the reserve).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from . import i18n
from .orchestrator.usage import usage_meta

# How often a working task's quota is looked at for its cap: the quota cache is refreshed once a minute at most.
BUDGET_CHECK_SECONDS = 60

TOKEN_KEYS = ("new_tokens", "input_tokens", "output_tokens")


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def reading(counting: dict[str, Any] | None) -> dict[str, Any] | None:
    """A quota reading worth keeping from `UsageService.cached_counting`: None when the percent is unknown."""
    if not counting or counting.get("available_percent") is None:
        return None
    limiting = counting.get("limiting") or {}
    return {"percent": int(counting["available_percent"]), "group": str(limiting.get("group") or ""),
            "window": str(limiting.get("window") or ""), "reset_at": str(limiting.get("reset_at") or "")}


def _key(item: dict[str, Any]) -> tuple[str, str]:
    return str(item.get("group") or ""), str(item.get("window") or "")


def drop(before: dict[str, Any] | None, after: dict[str, Any] | None) -> int | None:
    """How many points the window went down between two readings; None when they are not comparable (unknown,
    another window, or it went up: it reset meanwhile)."""
    if not before or not after or _key(before) != _key(after):
        return None
    try:
        went = int(before["percent"]) - int(after["percent"])
    except (KeyError, TypeError, ValueError):
        return None
    return went if went >= 0 else None


def quota_spent(runs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Approximate quota used by `runs`, one item per engine window: `{"engine", "group", "window", "percent"}`.

    Overlapping turns of the same window are one stretch (from the first reading before to the reading after the
    one that ended last), so two executors of the same engine working at once are not counted twice."""
    stretches: dict[tuple[str, str, str], list[tuple[datetime, datetime, dict[str, Any], dict[str, Any]]]] = {}
    for run in runs:
        before, after = run.get("quota_before"), run.get("quota_after")
        began, ended = _time(run.get("started_at")), _time(run.get("ended_at"))
        engine = str(run.get("engine") or "")
        if not engine or not before or not after or began is None or ended is None or _key(before) != _key(after):
            continue
        stretches.setdefault((engine, *_key(before)), []).append((began, ended, before, after))
    out: list[dict[str, Any]] = []
    for (engine, group, window), items in stretches.items():
        items.sort(key=lambda item: item[0])
        total, known = 0, False
        start = items[0]
        last = items[0]
        for item in items[1:]:
            if item[0] < last[1]:  # overlaps the current stretch
                if item[1] > last[1]:
                    last = item
                continue
            if (went := drop(start[2], last[3])) is not None:
                total, known = total + went, True
            start = last = item
        if (went := drop(start[2], last[3])) is not None:
            total, known = total + went, True
        if known:
            out.append({"engine": engine, "group": group, "window": window, "percent": total})
    out.sort(key=lambda item: (-item["percent"], item["engine"]))
    return out


def _tokens(usage: Any) -> dict[str, int]:
    norm = usage_meta(usage)
    return {"tokens": int(norm.get("new_tokens", 0)), "input_tokens": int(norm.get("input_tokens", 0)),
            "output_tokens": int(norm.get("output_tokens", 0))}


def _add(totals: dict[str, int], more: dict[str, int]) -> None:
    for key, value in more.items():
        totals[key] = totals.get(key, 0) + value


def _empty() -> dict[str, int]:
    return {"tokens": 0, "input_tokens": 0, "output_tokens": 0}


def build_cost(messages: list[dict[str, Any]], runs: list[dict[str, Any]] | None = None,
               profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """The cost of one orchestration: totals, the principal, each executor and each task.

    ```
    {"tokens", "input_tokens", "output_tokens",              # everything the orchestration's agents used
     "principal": {"tokens", "input_tokens", "output_tokens", "quota": [...]},
     "executors": [{"id", "engine", "tasks", "tokens", "input_tokens", "output_tokens", "quota": [...]}],
     "other_tokens": int,                                    # turns of no task: the final review
     "team_tokens": int,                                     # CAP-13: the principal's consultations, apart
     "quota": [{"engine", "group", "window", "percent"}],    # approximate; empty when the readings say nothing
     "approximate": true,
     "tasks": {task id: {"tokens", "input_tokens", "output_tokens", "quota": [...], "stopped_by_budget": bool}},
     "budget": {"task_cap_percent", "orchestration_cap_percent", "reached": [quota items at or over the cap]}}
    ```
    """
    runs = runs or []
    executor_of: dict[str, dict[str, str]] = {}
    report_usage: dict[str, dict[str, int]] = {}
    stopped: set[str] = set()
    for m in messages:
        meta = m.get("meta") or {}
        did = str(meta.get("delegation_id") or "")
        if not did:
            continue
        if m.get("role") == "delegation":
            executor_of[did] = {"id": str(meta.get("executor_id") or meta.get("engine") or ""),
                                "engine": str(meta.get("engine") or "")}
        elif m.get("role") == "report" and not meta.get("review"):
            _add(report_usage.setdefault(did, _empty()), _tokens(meta.get("usage")))
            if meta.get("error_kind") == "budget":
                stopped.add(did)

    total, principal, other, team = _empty(), _empty(), _empty(), _empty()
    task_tokens: dict[str, dict[str, int]] = {}
    for run in runs:
        used = _tokens(run.get("usage"))
        _add(total, used)
        did = str(run.get("delegation_id") or "")
        if run.get("role") == "principal":
            _add(principal, used)
        elif run.get("role") == "consult":  # CAP-13: counted apart from the task that asked
            _add(team, used)
        elif did:
            _add(task_tokens.setdefault(did, _empty()), used)
        elif run.get("engine") or run.get("role") != "executor":
            _add(other, used)  # the final review (older rows of a task kept no engine: their report has it)
    if not runs:  # recorded before the run log existed: what the messages kept
        for m in messages:
            _add(total, _tokens((m.get("meta") or {}).get("usage")))
    # Tasks whose turns did not keep their id (older log rows) take their reports' usage.
    for did, used in report_usage.items():
        task_tokens.setdefault(did, used)
    if not runs or not any(run.get("role") == "principal" for run in runs):
        known = sum(t["tokens"] for t in task_tokens.values()) + other["tokens"] + team["tokens"]
        principal = {"tokens": max(0, total["tokens"] - known), "input_tokens": 0, "output_tokens": 0}

    tasks: dict[str, dict[str, Any]] = {}
    executors: dict[str, dict[str, Any]] = {}
    for did, who in executor_of.items():
        used = task_tokens.get(did, _empty())
        mine = [run for run in runs if run.get("delegation_id") == did]
        tasks[did] = {**used, "quota": quota_spent(mine), "stopped_by_budget": did in stopped}
        row = executors.setdefault(who["id"], {"id": who["id"], "engine": who["engine"], "tasks": 0, **_empty(),
                                               "_dids": set()})
        row["tasks"] += 1
        row["_dids"].add(did)
        _add_counts(row, used)
    for row in executors.values():
        dids = row.pop("_dids")
        row["quota"] = quota_spent(run for run in runs if run.get("delegation_id") in dids)

    spent = quota_spent(runs)
    profile = profile or {}
    task_cap = _percent(profile.get("max_task_quota_percent"))
    orch_cap = _percent(profile.get("max_orchestration_quota_percent"))
    return {
        **total,
        "principal": {**principal, "quota": quota_spent(r for r in runs if r.get("role") == "principal")},
        "executors": sorted(executors.values(), key=lambda row: -int(row["tokens"])),
        "other_tokens": other["tokens"],
        "team_tokens": team["tokens"],
        "quota": spent,
        "approximate": True,
        "tasks": tasks,
        "budget": {"task_cap_percent": task_cap, "orchestration_cap_percent": orch_cap,
                   "reached": [item for item in spent if orch_cap and item["percent"] >= orch_cap]},
    }


def _add_counts(row: dict[str, Any], used: dict[str, int]) -> None:
    for key, value in used.items():
        row[key] = int(row.get(key, 0)) + value


def _percent(value: Any) -> int:
    try:
        return max(0, min(100, int(value or 0)))
    except (TypeError, ValueError):
        return 0


def brief(cost: dict[str, Any]) -> dict[str, Any]:
    """What a row of «Activity» carries: the totals, each executor's tokens and the quota, without the tasks."""
    return {
        "tokens": cost["tokens"], "principal_tokens": cost["principal"]["tokens"],
        "executors": [{"id": row["id"], "engine": row["engine"], "tokens": row["tokens"], "tasks": row["tasks"]}
                      for row in cost["executors"]],
        "task_count": len(cost["tasks"]),
        "quota": cost["quota"], "approximate": True,
    }


def orchestration_block(runs: list[dict[str, Any]], cap: int, engine: str) -> dict[str, Any] | None:
    """The quota window of `engine` this orchestration has already used `cap` percent of (or more), if any."""
    if cap <= 0:
        return None
    return next((item for item in quota_spent(runs) if item["engine"] == engine and item["percent"] >= cap), None)


def orchestration_block_text(item: dict[str, Any], cap: int) -> str:
    return i18n.t("this orchestration already used about {}% of its quota (cap: {}%)", item["percent"], cap)


def task_over_cap(before: dict[str, Any] | None, now: dict[str, Any] | None, cap: int) -> int | None:
    """Points a working task has used of its window when they reach `cap`; None while under it or unknown."""
    if cap <= 0:
        return None
    went = drop(before, now)
    return went if went is not None and went >= cap else None
