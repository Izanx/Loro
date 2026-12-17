"""Task 73: the plan the owner approves before anything is delegated (profile option `plan_first`).

With the option on, every new request of the owner first gets a read-only turn of the principal. Its delegations
(the `loro_delegate` calls or the text blocks it writes) are not run: they become the plan, saved in the meta
of the principal's answer as `plan`, with the executor and engine Loro would choose for each, the order
(`step`: tasks of the same step may run at the same time) and the estimated rounds. The owner answers «Go ahead»
(`plan_action: "approve"` in /orchestrations/stream), «Change» (a normal message: the principal redoes the plan)
or «Cancel» (`POST /orchestrations/{id}/plans/{plan_id}/cancel`).

A plan's `status`: "pending" (waits for the owner), "approved", "replaced" (the owner asked for changes or wrote
something else) or "cancelled".
"""

from __future__ import annotations

import uuid
from typing import Any

from .. import i18n
from ..delegation_title import title_of
from ..worktrees import scopes_overlap
from . import chains
from .models import Delegation, OrchestratorProfile

PENDING = "pending"
APPROVED = "approved"
REPLACED = "replaced"
CANCELLED = "cancelled"
STATUSES = (PENDING, APPROVED, REPLACED, CANCELLED)

# What the plan keeps of each instruction (the full text goes to the executor only after «Go ahead»).
INSTRUCTION_LIMIT = 4000
TITLE_LIMIT = 120


def plan_turn_instruction() -> str:
    """What the principal is told in a plan turn (added to its context block)."""
    return i18n.t(
        "\nPLAN FIRST: the user wants to approve the plan before anything is delegated. This turn is read only: read "
        "what you need, but change nothing. Delegate exactly as you would (loro_delegate or the blocks), one task "
        "per delegation in the order they should run: Loro does NOT run them now, it shows them to the user as "
        "the plan, with the executor and engine of each. In your text, explain the plan in a few lines (what each "
        "task does, why in that order). If the request needs no delegation, simply answer it.")


def replan_note() -> str:
    return i18n.t("[Loro: the user wants changes to the plan you proposed. Nothing has run yet. Redo the plan "
                  "with their changes.]\n\n")


def first_line(text: str, limit: int = TITLE_LIMIT) -> str:
    line = next((row.strip() for row in str(text or "").splitlines() if row.strip()), "")
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "…"


def steps_for(requests: list[Delegation], max_parallel: int) -> list[int]:
    """The step of each task, in order: a task joins the step of the previous ones when it may run at the same
    time as all of them (declared scopes that do not overlap, under `max_parallel`); otherwise a new step.
    Task 74: a task that waits for others (`after`) always goes in a later step than all of them."""
    step_of: dict[int, int] = {}
    by_local = {r.local_id: r for r in requests if r.local_id}
    current: list[Delegation] = []
    step = 0
    for request in chains.order(requests):
        after_step = max((step_of[id(by_local[a])] for a in request.after if a in by_local and id(by_local[a]) in step_of),
                         default=0)
        joins = (max_parallel > 1 and bool(current) and len(current) < max_parallel and step > after_step
                 and all(not scopes_overlap(request.scope, other.scope) for other in current))
        if not joins:
            step += 1
            current = []
        current.append(request)
        step_of[id(request)] = step
    return [step_of[id(r)] for r in requests]


def build_plan(requests: list[Delegation], picks: list[tuple[Any, str]], profile: OrchestratorProfile,
               parallel: bool) -> dict[str, Any]:
    """The plan to show. `picks` holds, for each request, the executor Loro would choose now (or None) and why
    nobody can take it; `parallel` says whether tasks may run at the same time in this orchestration."""
    steps = steps_for(requests, profile.max_parallel if parallel else 1)
    number_of = {r.local_id: index + 1 for index, r in enumerate(requests) if r.local_id}
    items = []
    for index, (request, (worker, why), step) in enumerate(zip(requests, picks, steps, strict=True)):
        items.append({
            # Task 74: its id in the turn and the numbers of the tasks it waits for.
            "id": request.local_id, "after": [number_of[a] for a in request.after if a in number_of],
            "n": index + 1, "step": step, "title": title_of(request.instruction, request.title, TITLE_LIMIT),
            "instruction": request.full_instruction()[:INSTRUCTION_LIMIT],
            "executor_id": worker.id if worker else request.executor_id,
            "engine": worker.engine if worker else "", "model": worker.model if worker else "",
            "area": request.area, "writes": request.writes, "scope": list(request.scope),
            "reason": request.reason, "unavailable": "" if worker else why,
        })
    return {"id": uuid.uuid4().hex[:12], "status": PENDING, "items": items,
            "rounds": max(steps, default=0), "max_rounds": profile.max_rounds}


def pending_plan(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The plan waiting for the owner: the last one the principal proposed, still pending, with no message of
    the owner after it."""
    for m in reversed(messages):
        if m.get("role") == "user":
            return None
        plan = (m.get("meta") or {}).get("plan")
        if m.get("role") == "principal" and isinstance(plan, dict):
            return plan if plan.get("status") == PENDING else None
    return None


def approved_note(plan: dict[str, Any]) -> str:
    """What the principal is told when the owner says «Go ahead»."""
    lines = []
    chained = False
    for item in plan.get("items") or []:
        who = item.get("executor_id") or "—"
        line = i18n.t("{}. Step {}, executor {}: {}", item.get("n"), item.get("step"), who,
                      str(item.get("instruction") or ""))
        if item.get("after"):  # task 74
            chained = True
            line += "\n" + i18n.t("(id {}; waits for tasks {})", item.get("id") or "—",
                                  ", ".join(str(n) for n in item["after"]))
        lines.append(line)
    how = (i18n.t("delegate every task now, each with its id and its after as in the plan: Loro starts each "
                  "waiting task when the ones it waits for end as done")
           if chained else
           i18n.t("delegate the tasks of step 1 now (all of them, if there are several) and the next steps after "
                  "their reports"))
    return i18n.t(
        "[Loro: the user approved your plan. Carry it out now as planned: {}. Do not add or drop tasks; if the "
        "real state forces a change, tell the user.\nPlan:\n{}]\n\n", how, "\n".join(lines))
