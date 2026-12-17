"""ORQ-VISTA: everything the «Live» tab of an orchestration shows, assembled from the stores that already exist.

Nothing here is stored: the orchestration's messages (delegations, reports, warnings, questions), the run log
(`ChildRunLog`, time and tokens of every agent turn), the two team boards (background work, 64, and the tasks of
a turn in the foreground) with their progress notes, the recent «out of quota» notices (C-59) and the cached quota
of each participant (CAP-28). The shape is documented in `GET /orchestrations/{id}/live` (routes/orchestration_live.py).

Every state and kind is a code: clients word them in their own language. Texts the agents wrote stay as written.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from . import orchestration_cost, orchestration_summary, team_talk
from .delegation_title import clip as clip_title
from .delegation_title import title_of
from .orchestrator.chains import WAITING_ROLE
from .orchestrator.plan import pending_plan
from .orchestrator.usage import usage_meta

# What one live view carries at most: the newest tasks and team messages (an orchestration can last weeks).
MAX_TASKS = 60
MAX_MESSAGES = 200
# ORQ-VISTA-2: the newest runs (requests of the owner) the view describes.
MAX_RUNS = 30
# Texts of the team conversation and task cards are clipped here; the whole report is in the task detail endpoint.
TEXT_LIMIT = 1200
INSTRUCTION_LIMIT = 4000

TASK_STATES = ("queued", "running", "waiting_answer", "waiting_quota", "done", "done_with_problems", "failed",
               "stopped", "done_waiting")
OPEN_STATES = {"queued", "running", "waiting_answer", "waiting_quota"}


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _iso(value: Any) -> str | None:
    parsed = _time(value)
    return parsed.isoformat(timespec="seconds") if parsed else None


def _clip(text: str, limit: int = TEXT_LIMIT) -> tuple[str, bool]:
    text = str(text or "").strip()
    return (text, False) if len(text) <= limit else (text[:limit - 1].rstrip() + "…", True)


# The labelled lines `Delegation.full_instruction` adds at the end of a task, in this order.
_LABELS = ("Comprobación", "Restricciones")


def _labelled(text: str, label: str) -> str:
    """The value of the last «Label: value» block `Delegation.full_instruction` added (verification, constraints).
    C-65: a value may take several lines; it runs until the next label or the end."""
    lines = str(text or "").splitlines()
    start = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].startswith(f"{label}:")), None)
    if start is None:
        return ""
    value = [lines[start].split(":", 1)[1]]
    for line in lines[start + 1:]:
        if any(line.startswith(f"{other}:") for other in _LABELS):
            break
        value.append(line)
    return "\n".join(value).strip()


def _quota_waiting(notices: Iterable[dict[str, Any]], engine: str, now: datetime) -> dict[str, Any] | None:
    """The newest «out of quota» notice of `engine` whose reset is still ahead (or unknown)."""
    for notice in notices:
        if notice.get("engine") != engine:
            continue
        reset = _time(notice.get("reset_at"))
        if reset is None or reset > now:
            return notice
    return None


def _report_state(meta: dict[str, Any]) -> str:
    if meta.get("failed") or meta.get("status") == "not_done":
        return "failed"
    if meta.get("status") == "done_with_problems":
        return "done_with_problems"
    return "done"


def _plan_view(plan: dict[str, Any] | None) -> dict[str, Any] | None:
    if plan is None:
        return None
    items = [{key: item.get(key) for key in ("n", "step", "title", "executor_id", "engine", "model")}
             | ({"after": list(item["after"])} if item.get("after") else {})  # 74: the numbers it waits for
             for item in plan.get("items") or [] if isinstance(item, dict)]
    return {"id": plan.get("id"), "rounds": plan.get("rounds"), "max_rounds": plan.get("max_rounds"), "items": items}


def build_live(
    orch: dict[str, Any],
    profile: dict[str, Any],
    messages: list[dict[str, Any]],
    *,
    runs: list[dict[str, Any]] | None = None,
    background_rows: list[dict[str, Any]] | None = None,
    foreground_rows: list[dict[str, Any]] | None = None,
    notes: list[dict[str, Any]] | None = None,
    running: bool = False,
    background: int = 0,
    principal_step: str = "",
    quota_notices: list[dict[str, Any]] | None = None,
    quotas: dict[str, Any] | None = None,
    scheduled: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
    max_tasks: int = MAX_TASKS,
    max_messages: int = MAX_MESSAGES,
) -> dict[str, Any]:
    """The live view of one orchestration (see the endpoint's docstring for the shape). The export (58) asks for
    every task and message with larger limits."""
    now = now or datetime.now(UTC)
    oid = str(orch["id"])
    notices = [n for n in quota_notices or [] if oid in (n.get("orchestration_id"), n.get("conversation_id"))]
    rows = {str(r.get("delegation_id")): r for r in foreground_rows or []}
    rows.update({str(r.get("delegation_id")): r for r in background_rows or []})  # background wins

    # ----- tasks, from the delegation messages and their reports -----
    batch = 0
    tasks: dict[str, dict[str, Any]] = {}
    reports: dict[str, list[dict[str, Any]]] = {}
    warnings: dict[str, list[dict[str, Any]]] = {}
    waiting_tasks: set[str] = set()  # 74: announced, waiting for others of their turn, not started yet
    not_started: dict[str, dict[str, Any]] = {}
    for m in messages:
        meta = m.get("meta") or {}
        role = m.get("role")
        if role == "user":
            batch += 1
        did = str(meta.get("delegation_id") or "")
        if role in ("delegation", WAITING_ROLE):
            did = did or f"seq-{m.get('seq')}"
            full = str(m.get("text") or "")
            text, _ = _clip(full, INSTRUCTION_LIMIT)
            if role == WAITING_ROLE:
                waiting_tasks.add(did)
            else:
                waiting_tasks.discard(did)  # it started: from here it is a task like any other
            tasks[did] = {
                "id": did, "executor_id": str(meta.get("executor_id") or meta.get("engine") or ""),
                "engine": str(meta.get("engine") or ""), "model": str(meta.get("model") or ""),
                "title": title_of(text, str(meta.get("title") or "")), "instruction": text,
                # CAP-9 «Done means»: the check the executor must run and paste, and what it must not touch.
                # C-65: from the delegation's meta (MCP `verification`), else from the whole text (a long task
                # clipped here lost its last lines, and with them the check).
                "verification": str(meta.get("verification") or "") or _labelled(full, "Comprobación"),
                "constraints": str(meta.get("constraints") or "") or _labelled(full, "Restricciones"),
                "round": int(meta.get("round") or 0), "batch": batch,
                "parallel": bool(meta.get("parallel")), "queued_after": str(meta.get("queued_after") or ""),
                "area": str(meta.get("area") or ""), "scope": list(meta.get("scope") or []),
                "writes": bool(meta.get("writes", True)), "reason": str(meta.get("selection_reason") or ""),
                "created_at": _iso(m.get("created_at")),
                # 74: the titles of the tasks of its turn it waits (or waited) for, «Waits for: …».
                "after": [str(t) for t in meta.get("after_titles") or []],
            }
        elif role == "report" and meta.get("not_started") and meta.get("waiting_id"):
            not_started[str(meta["waiting_id"])] = m
        elif role == "report" and did and not meta.get("review"):
            reports.setdefault(did, []).append(m)
        elif role == "scope_warning" and did:
            warnings.setdefault(did, []).append(m)

    task_notes: dict[str, list[dict[str, Any]]] = {}
    for note in notes or []:
        task_notes.setdefault(str(note.get("delegation_id") or ""), []).append(note)

    for did, task in tasks.items():
        done = reports.get(did, [])
        final = done[-1] if done else None
        meta = (final or {}).get("meta") or {}
        row = rows.get(did)
        current = task["batch"] == batch  # it belongs to the latest request of the owner
        timeline = [{"kind": "created", "at": task["created_at"]}]
        started = task["created_at"]
        waited_for = tasks.get(task["queued_after"])
        if waited_for and not task["after"]:
            task["after"] = [waited_for["title"]]  # C-36: «Waits for: …», the earlier task of its executor
        # FALLA 7a: a task queued behind its executor has a board row before it starts; the row says so.
        queued_row = final is None and row is not None and bool(row.get("pending"))
        if waited_for and reports.get(task["queued_after"]):
            started = _iso(reports[task["queued_after"]][-1].get("created_at"))
        if row and row.get("started_at"):
            started = _iso(row["started_at"]) or started
        if started and not queued_row and (started != task["created_at"] or task["queued_after"]):
            timeline.append({"kind": "started", "at": started})
        for attempt in done[:-1]:
            timeline.append({"kind": "attempt_failed", "at": _iso(attempt.get("created_at")),
                             "detail": str((attempt.get("meta") or {}).get("error_kind") or "")})
        if did in waiting_tasks:
            # 74: it waits for others of its turn; once it is clear it will not start, it is stopped, with why.
            skipped = not_started.get(did)
            if skipped is not None:
                state, ended = "stopped", _iso(skipped.get("created_at"))
                text, clipped = _clip(str(skipped.get("text") or ""))
                task["report"] = {"text": text, "truncated": clipped, "files": [], "applied": None, "patch": "",
                                  "commits": 0, "conflicts": [], "outside_kept": [], "error_kind": "not_started",
                                  "usage": {}, "conversation_id": ""}
                timeline.append({"kind": "finished", "at": ended, "detail": "not_started"})
            else:
                state, ended = ("queued" if running or background else "stopped"), None
            started = None
        elif final is not None:
            state = "stopped" if meta.get("stopped_by_owner") else _report_state(meta)
            if state == "failed" and meta.get("error_kind") == "quota" and (
                    waiting := _quota_waiting(notices, task["engine"], now)):
                state = "waiting_quota"
                task["reset_at"] = waiting.get("reset_at") or None
            files = [str(f) for f in meta.get("files") or []]
            text, clipped = _clip(str(final.get("text") or ""))
            task["report"] = {
                "text": text, "truncated": clipped, "files": files, "applied": meta.get("applied"),
                "patch": str(meta.get("patch") or ""), "commits": int(meta.get("commits") or 0),
                "conflicts": list(meta.get("conflicts") or []), "outside_kept": list(meta.get("outside_kept") or []),
                "error_kind": str(meta.get("error_kind") or ""), "usage": usage_meta(meta.get("usage")),
                "conversation_id": str(meta.get("conversation_id") or ""),
            }
            task["model"] = str(meta.get("model", task["model"]) or "")
            task["engine"] = str(meta.get("engine") or task["engine"])
            task["executor_id"] = str(meta.get("executor_id") or task["executor_id"])
            ended = _iso(final.get("created_at"))
            if meta.get("stopped_by_owner"):
                # C-64: «Stopped by you», with the owner's reason, in the timeline and on the task.
                task["stopped_by_owner"] = True
                task["stop_reason"] = str(meta.get("stop_reason") or "")
                timeline.append({"kind": "stopped_by_owner", "at": ended, "detail": task["stop_reason"]})
            else:
                timeline.append({"kind": "finished", "at": ended, "detail": str(meta.get("status") or state)})
            if files and meta.get("applied"):
                timeline.append({"kind": "applied", "at": ended, "detail": str(len(files))})
            elif files and meta.get("patch"):
                timeline.append({"kind": "patch_kept", "at": ended, "detail": str(meta.get("patch"))})
            if meta.get("commits"):
                timeline.append({"kind": "commits", "at": ended, "detail": str(meta["commits"])})
        elif queued_row:
            state, ended, started = "queued", None, None
        elif row is not None:
            # Its engine ended and only the report waits for the rest of the batch: not «running», not stoppable.
            if row.get("failed"):
                state, ended = "failed", _iso(row.get("last_signal_at"))
            else:
                state, ended = ("done_waiting" if row.get("finished") else "waiting_answer" if row.get("waiting")
                                else "running"), None
            # C-61: the real step and the last actions before it; C-65: what it said and did (its «Activity»).
            task["now"] = {k: row.get(k) for k in ("step", "progress", "waiting", "permission", "last_signal_at", "stalled")}
            task["now"]["attempt"] = row.get("attempt", 0)
            task["now"]["recent"] = list(row.get("recent") or [])
            task["now"]["activity"] = list(row.get("activity") or [])
            task["engine"] = str(row.get("engine") or task["engine"])
            task["model"] = str(row.get("model", task["model"]) or "")
            task["executor_id"] = str(row.get("executor_id") or task["executor_id"])
        elif not current:
            # An older request's task with no report and nothing on the boards was cut short (a restart): it is
            # not the one working now, even while the orchestration has something else running.
            state, ended = "stopped", None
        elif task["queued_after"] and task["queued_after"] in tasks and not reports.get(task["queued_after"]) \
                and (running or background):
            state, ended = "queued", None
        elif running or background:
            state, ended = "running", None
        else:
            state, ended = "stopped", None
        for warning in warnings.get(did, []):
            timeline.append({"kind": "scope_warning", "at": _iso(warning.get("created_at")),
                             "detail": ", ".join(str(f) for f in (warning.get("meta") or {}).get("files") or [])})
        task.update({
            "state": state, "status": str(meta.get("status") or "") if final else "",
            "started_at": started, "ended_at": ended, "attempts": len(done),
            "notes": [{"text": n["text"], "at": n["at"]} for n in task_notes.get(did, [])],
            "timeline": sorted((t for t in timeline if t.get("at")), key=lambda t: _time(t["at"]) or now),
        })
        task.setdefault("report", None)
        task.setdefault("now", None)
        task.setdefault("stopped_by_owner", False)
        task.setdefault("stop_reason", "")
        begin, end = _time(started), _time(ended) if ended else now
        task["seconds"] = int(max(0.0, (end - begin).total_seconds())) if begin and end else 0

    ordered = sorted(tasks.values(), key=lambda t: _time(t["created_at"]) or now)
    shown = ordered[-max_tasks:]

    # ----- the owner's questions and their answers -----
    questions: list[dict[str, Any]] = []
    for index, m in enumerate(messages):
        asked = (m.get("meta") or {}).get("questions")
        if m.get("role") != "principal" or not asked:
            continue
        answer = next((a for a in messages[index + 1:] if a.get("role") == "user"), None)
        questions.append({"seq": m.get("seq"), "at": _iso(m.get("created_at")), "questions": list(asked),
                          "answer": {"text": _clip(str(answer.get("text") or ""))[0], "at": _iso(answer.get("created_at"))}
                          if answer else None})
    waiting_owner = bool(questions) and questions[-1]["answer"] is None and not running

    # ----- participants: one lane each, the principal first -----
    principal = profile.get("principal") or {}
    executors = [w for w in profile.get("executors") or [] if w.get("id")]
    lanes: list[dict[str, Any]] = [{"id": "principal", "role": "principal", "engine": str(principal.get("engine") or ""),
                                    "model": str(principal.get("model") or ""), "listed": True}]
    lanes += [{"id": str(w["id"]), "role": "executor", "engine": str(w.get("engine") or ""),
               "model": str(w.get("model") or ""), "listed": True} for w in executors]
    known = {lane["id"] for lane in lanes}
    for task in ordered:  # an executor no longer in the profile still has its lane
        if task["executor_id"] and task["executor_id"] not in known:
            known.add(task["executor_id"])
            lanes.append({"id": task["executor_id"], "role": "executor", "engine": task["engine"], "model": task["model"],
                          "removed": True, "listed": False})
    quota_of = quotas or {}
    any_open = any(t["state"] in {"running", "waiting_answer"} for t in ordered)
    for index, lane in enumerate(lanes):
        lane["lane"] = index
        mine = [t for t in ordered if t["executor_id"] == lane["id"]]
        lane["tasks"] = len(mine)
        current = next((t for t in reversed(mine) if t["state"] in {"running", "waiting_answer"}), None)
        lane["task_id"] = current["id"] if current else None
        # C-63: every task it works on now (several at once in parallel), newest first.
        lane["task_ids"] = [t["id"] for t in reversed(mine) if t["state"] in {"running", "waiting_answer"}]
        waiting = _quota_waiting(notices, lane["engine"], now)
        if lane["role"] == "principal":
            lane["quota"] = quota_of.get("principal")
            lane["step"] = principal_step if running else ""
            if running:
                lane["state"] = "waiting_tasks" if any_open and not principal_step else "working"
            elif waiting_owner:
                lane["state"] = "waiting_answer"
            elif waiting:
                lane["state"] = "waiting_quota"
            else:
                lane["state"] = "idle"
        else:
            lane["quota"] = (quota_of.get("executors") or {}).get(lane["id"])
            lane["state"] = ("waiting_answer" if current and current["state"] == "waiting_answer" else
                             "working" if current else "waiting_quota" if waiting else "idle")
        if lane.get("removed"):  # «Team» lists a retired executor only while a task of it is still open
            lane["listed"] = lane["state"] in {"working", "waiting_answer"} or bool(lane["task_ids"])
        lane["reset_at"] = (waiting or {}).get("reset_at") or None if lane["state"] == "waiting_quota" else None

    # ----- the team conversation, in order -----
    talk = team_talk.fold(messages)  # CAP-13: questions, answers, decisions and board notes of the team
    said: list[dict[str, Any]] = []
    window = 0  # ORQ-VISTA-2: the run (request of the owner) each message belongs to
    for m in messages:
        meta = m.get("meta") or {}
        role = str(m.get("role") or "")
        if role == "user":
            window += 1
        did = str(meta.get("delegation_id") or "")
        executor = str(meta.get("executor_id") or (tasks.get(did) or {}).get("executor_id") or meta.get("engine") or "")
        item: dict[str, Any]
        if role == team_talk.TEAM_ROLE:
            item = _team_item(meta, executor, talk)
        elif role == "user":
            item = {"kind": "owner", "from": "owner", "to": "principal"}
        elif role == "principal":
            item = {"kind": "question" if meta.get("questions") else "principal", "from": "principal", "to": "owner"}
            if meta.get("questions"):
                item["questions"] = list(meta["questions"])
        elif role == "delegation":
            item = {"kind": "instruction", "from": "principal", "to": executor}
            did = did or f"seq-{m.get('seq')}"
        elif role == WAITING_ROLE:  # 74: delegated, waiting for others of its turn; nobody has it yet
            item = {"kind": "instruction", "from": "principal", "to": "team"}
        elif role == "report" and meta.get("not_started"):
            item = {"kind": "not_launched", "from": "loro", "to": "principal"}
            did = str(meta.get("waiting_id") or "")
        elif role == "report" and meta.get("review"):
            item = {"kind": "review", "from": executor or "reviewer", "to": "principal"}
        elif role == "report" and meta.get("skipped"):
            item = {"kind": "not_launched", "from": "loro", "to": "principal"}
        elif role == "report":
            item = {"kind": "failure" if meta.get("failed") else "report", "from": executor, "to": "principal",
                    "status": str(meta.get("status") or "")}
        elif role == "scope_warning":
            item = {"kind": "warning", "from": "loro", "to": "principal", "about": executor}
        elif role == "error":
            item = {"kind": "substitution" if meta.get("substitution") else "error", "from": "loro",
                    "to": str(meta.get("role") or "principal")}
            if meta.get("substitution") and did:
                item["attempt"] = meta.get("attempt", 0)
        else:
            item = {"kind": "notice", "from": "loro", "to": "principal"}
        text, clipped = _clip(str(m.get("text") or ""))
        run_of = (tasks.get(did) or {}).get("batch", window) if did else window
        said.append({**item, "seq": m.get("seq"), "at": _iso(m.get("created_at")), "text": text, "truncated": clipped,
                     "task_id": did or None, "run": run_of})
    for note in notes or []:
        did = str(note.get("delegation_id") or "")
        text, clipped = _clip(str(note.get("text") or ""))
        said.append({"kind": "note", "from": (tasks.get(did) or {}).get("executor_id") or "", "to": "team",
                     "seq": None, "at": _iso(note.get("at")), "text": text, "truncated": clipped, "task_id": did or None,
                     "run": (tasks.get(did) or {}).get("batch", window)})
    said.sort(key=lambda s: _time(s["at"]) or now)

    # ----- CAP-13: what the team said, per task, and what waits for a review or for the owner -----
    decisions = [_decision_view(d) for d in talk.decisions.values()]
    for task in ordered:
        counts_of = talk.per_task.get(task["id"], {})
        mine = [d for d in decisions if d["task_id"] == task["id"]]
        task["team"] = {"questions": int(counts_of.get("questions", 0)), "writes": int(counts_of.get("writes", 0)),
                        "notes": int(counts_of.get("notes", 0)), "decisions": mine,
                        "pending_review": sum(1 for d in mine if d["status"] == "pending_review")}
    owner_questions = [{"id": q["id"], "task_id": q["delegation_id"], "executor_id": q["executor_id"],
                        "question": q["owner_question"] or q["text"], "asked": q["text"],
                        "options": list(q["owner_options"]), "at": _iso(q.get("asked_owner_at")),
                        "stopped": bool(q["stopped"])}
                       for q in talk.questions.values() if q["status"] == "with_owner"]
    team = {
        "decisions": decisions,
        "pending_review": sum(1 for d in decisions if d["status"] == "pending_review"),
        "owner_questions": owner_questions,
        "open_questions": sum(1 for q in talk.questions.values() if q["status"] == "open"),
        "rounds": [{"round": r, "messages": n, "closed": r in talk.closed_rounds} for r, n in sorted(talk.per_round.items())],
        "limits": {"questions": team_talk.MAX_QUESTIONS_PER_TASK, "writes": team_talk.MAX_PRINCIPAL_WRITES_PER_TASK,
                   "notes": team_talk.MAX_NOTES_PER_TASK, "round_messages": team_talk.MAX_MESSAGES_PER_ROUND,
                   "answer_wait_seconds": team_talk.ANSWER_WAIT_SECONDS,
                   "owner_wait_seconds": team_talk.OWNER_WAIT_SECONDS},
    }

    # ----- summary and the orchestrator's home (CAP-8) -----
    counts = dict.fromkeys(TASK_STATES, 0)
    for task in ordered:
        counts[task["state"]] += 1
    batches = orchestration_summary.batches(messages, runs)
    tokens = dict.fromkeys(orchestration_summary.TOKEN_KEYS, 0)
    for run in runs or []:
        norm = usage_meta(run.get("usage"))
        for key in tokens:
            tokens[key] += int(norm.get(key, 0))
    if not runs:
        for m in messages:
            norm = usage_meta((m.get("meta") or {}).get("usage"))
            for key in tokens:
                tokens[key] += int(norm.get(key, 0))
    first = _time(messages[0].get("created_at")) if messages else None
    last = max((t for t in (_time(m.get("created_at")) for m in messages) if t), default=None)
    summary = {
        "tasks": len(ordered), "done": counts["done"], "done_with_problems": counts["done_with_problems"],
        "failed": counts["failed"], "stopped": counts["stopped"],
        "running": counts["running"] + counts["waiting_answer"] + counts["done_waiting"], "pending": counts["queued"] + counts["waiting_quota"],
        "rounds": max((t["round"] for t in ordered), default=0), "batches": len(batches),
        "started_at": first.isoformat(timespec="seconds") if first else None,
        "last_activity_at": last.isoformat(timespec="seconds") if last else None,
        "seconds": sum(int(b["seconds"]) for b in batches),
        "busy_seconds": sum(int(b["busy_seconds"]) for b in batches),
        "tokens": tokens["new_tokens"], "input_tokens": tokens["input_tokens"],
        "output_tokens": tokens["output_tokens"],
    }
    # 71: what it cost, in tokens and (approximately) in quota; each task carries its own part.
    cost = orchestration_cost.build_cost(messages, runs, profile)
    task_costs = cost.pop("tasks")
    for task in ordered:
        task["cost"] = task_costs.get(task["id"])
    owner_runs = build_runs(messages, ordered, runs, profile, running=running, now=now)[-MAX_RUNS:]
    home = {
        "running": [t["id"] for t in ordered if t["state"] in {"running", "waiting_answer"}],
        "planned": [t["id"] for t in ordered if t["state"] in {"queued", "waiting_quota"}],
        "closed": [t["id"] for t in reversed(ordered) if t["state"] not in OPEN_STATES],
        "scheduled": list(scheduled or []),
        # Task 73: the tasks of the plan that waits for the owner's «Go ahead» (nothing of it has run).
        "plan": _plan_view(pending_plan(messages)),
    }
    return {
        "orchestration_id": oid, "title": str(orch.get("title") or ""), "workdir": str(orch.get("workdir") or ""),
        "generated_at": now.isoformat(timespec="seconds"),
        "state": "running" if running else "background" if background or any_open else "waiting_answer" if waiting_owner else "idle",
        "background": background,
        "participants": lanes,
        "tasks": shown, "tasks_total": len(ordered),
        "summary": summary,
        "cost": cost,
        "questions": questions,
        "messages": said[-max_messages:], "messages_total": len(said),
        "home": home,
        "team": team,
        "runs": owner_runs,
        "current_runs": [r["id"] for r in owner_runs if r["state"] == "running"],
    }


def _run_state(tasks: list[dict[str, Any]]) -> str:
    """How a finished run ended, from its tasks (a run that delegated nothing is done)."""
    states = {t["state"] for t in tasks}
    for single in ("done", "stopped", "failed"):
        if states <= {single}:
            return single if states else "done"
    return "done_with_problems"


def build_runs(
    messages: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    child_runs: list[dict[str, Any]] | None,
    profile: dict[str, Any],
    *,
    running: bool = False,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """ORQ-VISTA-2: one run per message of the owner, oldest first, with everything it set off: the principal's
    turn, its tasks (also those that worked in the background and reported later) and the final review.

    `{"id": batch (the task's `batch`), "title", "started_at", "ended_at" | null, "seconds",
      "state": "running" | "done" | "done_with_problems" | "failed" | "stopped", "tasks": [task ids],
      "participants": ["principal", executor ids…], "cost": like the view's `cost`}`
    """
    now = now or datetime.now(UTC)
    windows: list[dict[str, Any]] = []
    for m in messages:
        if m.get("role") == "user":
            windows.append({"user": m, "messages": []})
        elif windows:
            windows[-1]["messages"].append(m)
    out: list[dict[str, Any]] = []
    for index, window in enumerate(windows):
        batch = index + 1
        user = window["user"]
        mine = [t for t in tasks if t.get("batch") == batch]
        ids = {t["id"] for t in mine}
        start = _time(user.get("created_at"))
        until = _time(windows[index + 1]["user"].get("created_at")) if index + 1 < len(windows) else None
        open_now = any(t["state"] in OPEN_STATES for t in mine) or (running and index == len(windows) - 1)
        inside = {id(m) for m in window["messages"]}
        late = [m for m in messages if str((m.get("meta") or {}).get("delegation_id") or "") in ids
                and id(m) not in inside]  # reports of background tasks after the next request
        own = window["messages"] + late
        ends = [t for t in (_time(m.get("created_at")) for m in own) if t]
        ends += [t for t in (_time(task.get("ended_at")) for task in mine) if t]
        ended = None if open_now else max(ends, default=start)
        own_runs = [r for r in child_runs or [] if str(r.get("delegation_id") or "") in ids or (
            not r.get("delegation_id") and start and (when := _time(r.get("started_at")))
            and when >= start and (until is None or when < until))]
        cost = orchestration_cost.build_cost(own, own_runs, profile)
        cost.pop("tasks", None)
        first = next((line.strip() for line in str(user.get("text") or "").splitlines() if line.strip()), "")
        executors = list(dict.fromkeys(t["executor_id"] for t in mine if t.get("executor_id")))
        out.append({
            "id": batch, "title": clip_title(first),
            "started_at": start.isoformat(timespec="seconds") if start else None,
            "ended_at": ended.isoformat(timespec="seconds") if ended else None,
            "seconds": int(max(0.0, ((ended or now) - start).total_seconds())) if start else 0,
            "state": "running" if open_now else _run_state(mine),
            "tasks": [t["id"] for t in mine], "participants": ["principal", *executors], "cost": cost,
        })
    return out


def _decision_view(d: dict[str, Any]) -> dict[str, Any]:
    return {"id": d["id"], "task_id": d["delegation_id"], "executor_id": d["executor_id"],
            "question_id": d["question_id"], "question": _clip(d["question"])[0], "chosen": _clip(d["chosen"])[0],
            "stated": bool(d.get("stated", True)), "files": [str(f) for f in d["files"]], "at": _iso(d["at"]),
            "status": d["status"], "note": _clip(d.get("note") or "")[0], "closed_at": _iso(d.get("closed_at"))}


def _team_item(meta: dict[str, Any], executor: str, talk: team_talk.TeamState) -> dict[str, Any]:
    """CAP-13: one team message as a line of the conversation (`kind`, who talks to whom, and its ids)."""
    kind = str(meta.get("kind") or "")
    who = executor or "team"
    ids = {k: str(meta[k]) for k in ("question_id", "decision_id") if meta.get(k)}
    if kind == "note":
        return {"kind": "board_note", "from": who, "to": "team"}
    if kind == "question":
        return {"kind": "team_question", "from": who, "to": "principal", "question_id": str(meta.get("id") or ""),
                "options": list(meta.get("options") or []), "why": str(meta.get("why") or "")}
    if kind == "answer" and meta.get("by") == "owner":
        return {"kind": "owner_answer", "from": "owner", "to": who, "to_owner": True, **ids}
    if kind == "answer":
        return {"kind": "team_answer", "from": "principal", "to": who, "delivered": str(meta.get("delivered") or ""),
                **ids}
    if kind == "message":
        return {"kind": "team_message", "from": "principal", "to": who, "delivered": str(meta.get("delivered") or "")}
    if kind == "owner_question":
        return {"kind": "owner_card", "from": "principal", "to": "owner", "to_owner": True,
                "options": list(meta.get("options") or []), **ids}
    if kind == "decision":
        decision = talk.decisions.get(str(meta.get("id") or "")) or {}
        return {"kind": "decision", "from": who, "to": "principal", "decision_id": str(meta.get("id") or ""),
                "question": str(meta.get("question") or ""), "files": [str(f) for f in meta.get("files") or []],
                "stated": bool(meta.get("stated", True)), "status": str(decision.get("status") or "pending_review")}
    if kind == "decision_closed":
        return {"kind": "decision_closed", "from": "principal", "to": who, **ids}
    # timeout | owner_timeout | owner_dismissed | board_closed: worded by the clients from `detail`
    return {"kind": "team_notice", "from": "loro", "to": who if kind != "board_closed" else "team",
            "detail": kind, **ids}
