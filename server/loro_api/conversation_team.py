"""SUB-1: the team of subagents of an ordinary conversation, in the shape of the orchestrator's live view.

`build_team` assembles what `GET /conversations/{id}/team` returns from the messages of the conversation (their
`subagents`, rebuilt from the engine's history) and from the subagents of the turn working now (`runtime`).
Nothing is stored. The keys are those of `GET /orchestrations/{id}/live` (orchestration_live.py) so the web client can
reuse `orchestrator-live.js`; what has no meaning here is left empty (see the endpoint's docstring).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .delegation_title import clip as clip_title
from .subagents import REPORT_LIMIT
from .tool_labels import describe_tool

MAX_TASKS = 60
LIVE_ACTIVITY = 40  # the actions of a running task that travel inside the view
RECENT_ACTIONS = 5


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _iso(value: Any) -> str | None:
    parsed = _time(value)
    return parsed.isoformat(timespec="seconds") if parsed else None


def activity_line(line: dict[str, Any]) -> dict[str, Any]:
    """A line of a subagent's activity as the orchestrator's cards draw it: kind, label, icon, detail, state, at."""
    label, icon = describe_tool(str(line.get("tool_name") or ""))
    return {"kind": "tool", "label": str(line.get("label") or label), "icon": icon,
            "detail": str(line.get("detail") or ""), "tool_name": str(line.get("tool_name") or ""),
            "state": str(line.get("state") or "done"), "at": _iso(line.get("at"))}


def _task_state(sub: dict[str, Any]) -> str:
    state = str(sub.get("state") or ("done" if sub.get("done") else "running"))
    return state if state in ("running", "done", "failed") else "running"


def _run_state(states: set[str]) -> str:
    if "running" in states:
        return "running"
    if states <= {"done"}:
        return "done"
    return "failed" if states <= {"failed"} else "done_with_problems"


def _task(sub: dict[str, Any], run: int, engine: str, now: datetime,
          live_activity: list[dict[str, Any]] | None) -> dict[str, Any]:
    state = _task_state(sub)
    started, ended = _iso(sub.get("started_at")), _iso(sub.get("ended_at"))
    begin, end = _time(started), _time(ended) if ended else now
    last = sub.get("last_action") if isinstance(sub.get("last_action"), dict) else None
    tokens = int(sub.get("tokens") or 0)
    report = None
    if sub.get("report"):
        report = {"text": str(sub["report"])[:REPORT_LIMIT], "truncated": bool(sub.get("report_truncated")),
                  "files": [], "applied": None, "patch": "", "commits": 0, "conflicts": [], "outside_kept": [],
                  "error_kind": "", "usage": {"new_tokens": tokens}, "conversation_id": ""}
    timeline = [{"kind": "created", "at": started}]
    if ended:
        timeline.append({"kind": "finished", "at": ended, "detail": state})
    now_view = None
    if state == "running":
        activity = [activity_line(line) for line in (live_activity or [])[-LIVE_ACTIVITY:]]
        step = str(last.get("label") or "") if last else ""
        detail = str(last.get("detail") or "") if last else ""
        now_view = {"step": step, "progress": detail, "waiting": False, "last_signal_at": activity[-1]["at"] if activity else started,
                    "stalled": False, "attempt": 1, "recent": list(reversed(activity))[:RECENT_ACTIONS],
                    "activity": activity, "label": step, "detail": detail}
    return {
        "id": str(sub["id"]), "executor_id": str(sub["id"]), "engine": engine, "model": "",
        "title": str(sub.get("role") or "Subagente"), "type_name": str(sub.get("type_name") or ""),
        "instruction": "", "round": 0, "batch": run, "run": run, "parallel": False, "queued_after": "", "area": "",
        "scope": [], "writes": True, "reason": "", "verification": "", "constraints": "", "after": [],
        "state": state, "status": "", "created_at": started, "started_at": started, "ended_at": ended,
        "seconds": int(max(0.0, (end - begin).total_seconds())) if begin and end else 0, "attempts": 1,
        "now": now_view, "last_action": last, "tool_count": int(sub.get("tool_count") or 0), "tokens": tokens,
        "stopped_by_owner": False, "stop_reason": "", "report": report,
        "cost": {"tokens": tokens, "input_tokens": 0, "output_tokens": 0, "quota": [], "stopped_by_budget": False},
        "notes": [], "timeline": timeline,
        "team": {"questions": 0, "writes": 0, "notes": 0, "decisions": [], "pending_review": 0},
    }


def _mark_parallel(tasks: list[dict[str, Any]]) -> None:
    """`parallel`: it worked at the same time as another subagent of its run."""
    for task in tasks:
        begin = _time(task["started_at"])
        end = _time(task["ended_at"]) or datetime.max.replace(tzinfo=UTC)
        for other in tasks:
            if other is task or other["run"] != task["run"]:
                continue
            other_begin = _time(other["started_at"])
            other_end = _time(other["ended_at"]) or datetime.max.replace(tzinfo=UTC)
            if begin and other_begin and begin < other_end and other_begin < end:
                task["parallel"] = True
                break


def build_team(
    conversation_id: str,
    engine: str,
    messages: list[dict[str, Any]],
    *,
    live: list[dict[str, Any]] | None = None,
    live_activity: dict[str, list[dict[str, Any]]] | None = None,
    running: bool = False,
    principal_step: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """The team view of a conversation (shape documented in routes/conversation_team.py).

    `messages` are the history messages (assistant ones may carry `subagents`); `live` the subagents of the turn
    working now with their activity logs, which win over what the history says about the same id.
    """
    now = now or datetime.now(UTC)
    turn = 0
    runs: dict[int, dict[str, Any]] = {}
    found: dict[str, tuple[int, dict[str, Any]]] = {}
    for message in messages:
        if message.get("role") == "user":
            turn += 1
            runs[turn] = {"title": clip_title(next((ln.strip() for ln in str(message.get("text") or "").splitlines()
                                                     if ln.strip()), "")),
                          "started_at": _iso(message.get("created_at")), "answered_at": None}
        elif message.get("role") == "assistant":
            here = max(turn, 1)
            runs.setdefault(here, {"title": "", "started_at": _iso(message.get("started_at")), "answered_at": None})
            runs[here]["answered_at"] = _iso(message.get("created_at"))
            for sub in message.get("subagents") or []:
                if isinstance(sub, dict) and sub.get("id"):
                    found[str(sub["id"])] = (here, sub)
    live_run = max(turn, 1)
    if running:
        runs.setdefault(live_run, {"title": "", "started_at": None, "answered_at": None})
    for sub in live or []:
        if isinstance(sub, dict) and sub.get("id"):
            found[str(sub["id"])] = (found[str(sub["id"])][0] if str(sub["id"]) in found else live_run, sub)
    activity = live_activity or {}

    ordered = sorted(found.values(), key=lambda pair: (pair[0], str(pair[1].get("started_at") or "")))
    tasks = [_task(sub, run, engine, now, activity.get(str(sub["id"]))) for run, sub in ordered][-MAX_TASKS:]
    _mark_parallel(tasks)
    active = [t for t in tasks if t["state"] == "running"]

    principal = {"id": "principal", "role": "principal", "engine": engine, "model": "", "lane": 0, "tasks": 0,
                 "task_id": None, "task_ids": [], "quota": None, "reset_at": None,
                 "step": principal_step if running else "",
                 "state": ("waiting_tasks" if active and not principal_step else "working") if running else "idle"}
    lanes = [principal]
    for index, task in enumerate(tasks, start=1):
        working = task["state"] == "running"
        lanes.append({
            "id": task["id"], "name": task["title"], "kind": "subagent", "type_name": task["type_name"],
            "role": "executor", "engine": engine, "model": "", "lane": index, "tasks": 1,
            "task_id": task["id"] if working else None, "task_ids": [task["id"]] if working else [],
            "state": "working" if working else "idle", "step": str((task["last_action"] or {}).get("label") or ""),
            "quota": None, "reset_at": None,
        })

    owner_runs = []
    for number in sorted(runs, reverse=True):
        mine = [t for t in tasks if t["run"] == number]
        if not mine:
            continue
        info = runs[number]
        states = {t["state"] for t in mine}
        open_now = "running" in states or (running and number == live_run)
        ends = [t for t in (_time(task["ended_at"]) for task in mine) if t]
        answered = _time(info["answered_at"])
        ended = None if open_now else max([*ends, *([answered] if answered else [])], default=None)
        begin = _time(info["started_at"]) or min((t for t in (_time(task["started_at"]) for task in mine) if t), default=None)
        tokens = sum(t["tokens"] for t in mine)
        owner_runs.append({
            "id": number, "title": info["title"], "started_at": begin.isoformat(timespec="seconds") if begin else None,
            "ended_at": ended.isoformat(timespec="seconds") if ended else None,
            "seconds": int(max(0.0, ((ended or now) - begin).total_seconds())) if begin else 0,
            "state": "running" if open_now else _run_state(states), "tasks": [t["id"] for t in mine],
            "participants": ["principal", *[t["id"] for t in mine]],
            "cost": {"tokens": tokens, "input_tokens": 0, "output_tokens": 0, "quota": []},
        })

    counts = {state: sum(1 for t in tasks if t["state"] == state) for state in ("running", "done", "failed")}
    begins = [t for t in (_time(task["started_at"]) for task in tasks) if t]
    ends = [t for t in (_time(task["ended_at"]) for task in tasks) if t]
    tokens = sum(t["tokens"] for t in tasks)
    first = min(begins, default=None)
    last = max([*ends, *begins], default=None)
    summary = {
        "tasks": len(tasks), "done": counts["done"], "done_with_problems": 0, "failed": counts["failed"], "stopped": 0,
        "running": counts["running"], "pending": 0, "rounds": 0, "batches": len(owner_runs),
        "started_at": first.isoformat(timespec="seconds") if first else None,
        "last_activity_at": last.isoformat(timespec="seconds") if last else None,
        "seconds": sum(r["seconds"] for r in owner_runs), "busy_seconds": sum(t["seconds"] for t in tasks),
        "tokens": tokens, "input_tokens": 0, "output_tokens": 0,
    }
    return {
        "source": "conversation", "conversation_id": conversation_id, "orchestration_id": conversation_id,
        "engine": engine, "title": "", "workdir": "", "generated_at": now.isoformat(timespec="seconds"),
        "state": "running" if running else "background" if active else "idle", "background": 0,
        "participants": lanes, "tasks": tasks, "tasks_total": len(found), "summary": summary,
        "cost": {"tokens": tokens, "input_tokens": 0, "output_tokens": 0, "other_tokens": 0,
                 "principal": {"tokens": 0, "input_tokens": 0, "output_tokens": 0, "quota": []},
                 "executors": [{"id": t["id"], "engine": engine, "tasks": 1, "tokens": t["tokens"], "input_tokens": 0,
                                "output_tokens": 0, "quota": []} for t in tasks],
                 "quota": [], "approximate": True,
                 "budget": {"task_cap_percent": 0, "orchestration_cap_percent": 0, "reached": []}},
        "questions": [], "messages": [], "messages_total": 0,
        "home": {"running": [t["id"] for t in active], "planned": [],
                 "closed": [t["id"] for t in reversed(tasks) if t["state"] != "running"], "scheduled": [], "plan": None},
        "team": {"decisions": [], "pending_review": 0, "open_questions": 0, "owner_questions": [], "rounds": [],
                 "limits": {}},
        "runs": owner_runs, "current_runs": [r["id"] for r in owner_runs if r["state"] == "running"],
    }
