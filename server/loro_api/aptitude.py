"""Suggested aptitude adjustments for the executor team (design doc §16).

Loro looks at how each executor's delegations actually went and *proposes* raising or
lowering an aptitude, with the evidence. It never changes the profile on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import i18n, model_names

MIN_RATED = 5
HISTORY_WINDOW = 30   # the principal sees the last 30 rated delegations of the project (task 70)
RAISE_AT = 0.85
LOWER_AT = 0.50
SCORES = {"bien": 1.0, "regular": 0.5, "mal": 0.0}
ENVIRONMENT_ERRORS = {"quota", "auth", "budget"}  # not the executor's aptitude


@dataclass
class Outcome:
    delegation_id: str
    orchestration_id: str
    executor_id: str
    model: str
    area: str
    difficulty: str
    rating: str          # bien | regular | mal
    source: str          # usuario | principal | fallo | arreglo
    reason: str
    created_at: str
    workdir: str = ""


@dataclass
class Suggestion:
    executor_id: str
    model: str
    area: str
    current: int
    proposed: int
    success: float
    rated: int
    outcomes: list[Outcome] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "executor_id": self.executor_id, "model": self.model, "area": self.area, "current": self.current,
            "proposed": self.proposed, "success": round(self.success, 2), "rated": self.rated,
            "recent": [{"rating": o.rating, "source": o.source, "reason": o.reason, "difficulty": o.difficulty,
                        "orchestration_id": o.orchestration_id, "created_at": o.created_at}
                       for o in self.outcomes[-5:]],
        }


def outcomes_from_history(messages: list[dict[str, Any]]) -> list[Outcome]:
    """One outcome per rated delegation. Priority of signals: user > principal > failure > fix."""
    delegations: dict[str, dict[str, Any]] = {}
    reports: dict[str, dict[str, Any]] = {}
    continued: set[str] = set()
    for m in messages:
        meta = m.get("meta") or {}
        did = str(meta.get("delegation_id") or "")
        if not did:
            continue
        if m["role"] == "delegation":
            delegations[did] = {**meta, "orchestration_id": m.get("orchestration_id", ""), "created_at": m.get("created_at", ""),
                                "workdir": m.get("workdir", "")}
            if meta.get("continues"):
                continued.add(str(meta["continues"]))
        elif m["role"] == "report":
            reports[did] = meta
    out: list[Outcome] = []
    for did, d in delegations.items():
        r = reports.get(did, {})
        if r.get("error_kind") in ENVIRONMENT_ERRORS:
            continue  # quota, budget and sign-in failures say nothing about aptitude
        if r.get("rating") in SCORES:
            rating, source, reason = r["rating"], "usuario" if r.get("rating_by") == "usuario" else "principal", r.get("rating_reason", "")
        elif r.get("failed"):
            rating, source, reason = "mal", "fallo", i18n.t("the executor failed")
        elif r.get("status") in ("done_with_problems", "not_done"):
            # How the executor itself said it ended (task 68): with problems is fair, not finished is bad.
            not_done = r["status"] == "not_done"
            rating, source = ("mal", "estado") if not_done else ("regular", "estado")
            reason = i18n.t("not done") if not_done else i18n.t("done with problems")
        elif did in continued:
            rating, source, reason = "regular", "arreglo", i18n.t("it needed a fix task")
        else:
            continue  # no signal: neither good nor bad
        initial_executor = str(d.get("executor_id") or "")
        executor = str(r.get("executor_id") or initial_executor)
        configured_model = d.get("model") if executor == initial_executor else ""
        model = str(r.get("model", configured_model) or "")
        out.append(Outcome(did, d["orchestration_id"], executor, model,
                           str(d.get("area") or ""), str(d.get("difficulty") or "media"), rating, source, reason,
                           d["created_at"], str(d.get("workdir") or "")))
    return sorted(out, key=lambda o: o.created_at)


def _weighted_success(items: list[Outcome], raising: bool | None = None) -> float:
    """Share of success, the owner's ratings counting double; `raising` adds the difficulty bonus (None: none)."""
    total = weight_sum = 0.0
    for o in items:
        weight = 2.0 if o.source == "usuario" else 1.0
        if raising and o.difficulty == "alta" and o.rating == "bien":
            weight *= 1.5   # succeeding at hard tasks says more when raising
        if raising is False and o.difficulty == "baja" and o.rating == "mal":
            weight *= 1.5   # failing at easy tasks says more when lowering
        total += weight * SCORES[o.rating]
        weight_sum += weight
    return total / weight_sum if weight_sum else 0.0


def suggestions(outcomes: list[Outcome], executors: list[Any],
                dismissed: dict[tuple[str, str, str], int] | None = None) -> list[Suggestion]:
    """`executors`: the profile's team (id, model, aptitudes). History of another model is ignored."""
    dismissed = dismissed or {}
    out: list[Suggestion] = []
    for worker in executors:
        mine = [o for o in outcomes if o.executor_id == worker.id and model_names.exact(o.model) == model_names.exact(worker.model or "")]
        for area in sorted({o.area for o in mine}):
            items = [o for o in mine if o.area == area]
            if len(items) < MIN_RATED:
                continue
            key = (worker.id, worker.model or "", area)
            if key in dismissed and len(items) < dismissed[key] + MIN_RATED:
                continue  # ignored: comes back only after 5 new delegations
            current = int(worker.aptitudes.get(area, 3))
            up, down = _weighted_success(items, True), _weighted_success(items, False)
            recent_bad = any(o.rating == "mal" for o in items[-3:])
            if up >= RAISE_AT and not recent_bad and current < 5:
                out.append(Suggestion(worker.id, worker.model or "", area, current, current + 1, up, len(items), items))
            elif down <= LOWER_AT and current > 1:
                out.append(Suggestion(worker.id, worker.model or "", area, current, current - 1, down, len(items), items))
    return out


def performance(outcomes: list[Outcome], executors: list[Any]) -> dict[str, dict[str, Any]]:
    """Per executor: rated delegations and share rated «bien» (for the team cards)."""
    result: dict[str, dict[str, Any]] = {}
    for worker in executors:
        mine = [o for o in outcomes if o.executor_id == worker.id and model_names.exact(o.model) == model_names.exact(worker.model or "")]
        good = sum(1 for o in mine if o.rating == "bien")
        result[worker.id] = {"rated": len(mine), "good_percent": round(100 * good / len(mine)) if mine else None,
                             "summary": history_line(_counts(mine)) if mine else ""}
    return result


def _counts(items: list[Outcome]) -> dict[str, Any]:
    failed_areas: list[str] = []
    for o in reversed(items):
        if o.rating == "mal" and o.area and o.area not in failed_areas:
            failed_areas.append(o.area)
    return {
        "rated": len(items),
        "good": sum(1 for o in items if o.rating == "bien"),
        "fair": sum(1 for o in items if o.rating == "regular"),
        "bad": sum(1 for o in items if o.rating == "mal"),
        "score": round(100 * _weighted_success(items)),
        "failed_areas": failed_areas[:2],
    }


def team_history(outcomes: list[Outcome], executors: list[Any], workdir: str) -> dict[str, dict[str, Any]]:
    """Per executor, how its last rated delegations in `workdir` went (task 70), for the principal's team block.

    Only executors with at least `MIN_RATED` rated delegations appear: with fewer the history would bias more than
    it tells. `score` weighs the owner's ratings double, like the aptitude suggestions.
    """
    result: dict[str, dict[str, Any]] = {}
    for worker in executors:
        mine = [o for o in outcomes if o.executor_id == worker.id and model_names.exact(o.model) == model_names.exact(worker.model or "")
                and o.workdir == workdir][-HISTORY_WINDOW:]
        if len(mine) >= MIN_RATED:
            result[worker.id] = _counts(mine)
    return result


def history_line(entry: dict[str, Any]) -> str:
    """«8 good, 1 fair, 2 bad; last failures in interfaz», in the language of the request."""
    line = i18n.t("{} good, {} fair, {} bad", entry["good"], entry["fair"], entry["bad"])
    if entry.get("failed_areas"):
        line += i18n.t("; last failures in {}", ", ".join(entry["failed_areas"]))
    return line
