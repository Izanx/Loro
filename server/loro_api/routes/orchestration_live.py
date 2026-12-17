"""ORQ-VISTA: the «Live» tab of an orchestration (live map CAP-26, home CAP-8, task cards CAP-9, team talk)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response

from .. import i18n, orchestration_export, orchestration_summary, project_secrets, team_talk
from ..orchestration_live import MAX_MESSAGES, MAX_TASKS, build_live
from ..orchestrator import OrchestratorProfile
from ..orchestrator.quota_view import participant_quotas
from ..request_body import json_object
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    orchestrations = ctx.orchestrations
    team_board = ctx.team_board
    foreground_board = ctx.foreground_board
    background_jobs = ctx.background_jobs
    orchestration_runs = ctx.orchestration_runs
    usage = ctx.usage
    schedules = ctx.schedules
    store_path = getattr(orchestrations, "path", None)
    child_runs = orchestration_summary.ChildRunLog(store_path) if isinstance(store_path, Path) else None

    Gathered = tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], dict[str, Any]]

    async def gather(orchestration_id: str, *, export: bool = False) -> Gathered:
        """The orchestration, its profile, its messages and its live view (every task and message for an export)."""
        max_tasks = orchestration_export.MAX_TASKS if export else MAX_TASKS
        max_messages = orchestration_export.MAX_MESSAGES if export else MAX_MESSAGES
        orch = await asyncio.to_thread(orchestrations.get, orchestration_id)
        if orch is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        messages = await asyncio.to_thread(orchestrations.messages, orchestration_id)
        runs = await asyncio.to_thread(child_runs.runs, orchestration_id) if child_runs is not None else []
        profile_data = json.loads(orch["profile_json"])
        try:
            quotas = participant_quotas(OrchestratorProfile.from_dict(profile_data), usage.cached_counting)
        except (ValueError, KeyError, TypeError):
            quotas = None
        run = orchestration_runs.get(orchestration_id)
        scheduled = [{k: task.get(k) for k in ("id", "prompt", "kind", "next_run", "enabled", "last_run", "last_status")}
                     for task in await asyncio.to_thread(schedules.all)
                     if task.get("conversation_id") == orchestration_id]
        view = build_live(
            orch, profile_data, messages, runs=runs, max_tasks=max_tasks, max_messages=max_messages,
            background_rows=team_board.team(orchestration_id, activity=True),
            foreground_rows=foreground_board.team(orchestration_id, activity=True),
            notes=team_board.notes(orchestration_id),
            running=bool(run and not run.finished),
            background=len(background_jobs.get(orchestration_id, [])),
            principal_step=foreground_board.principal_step(orchestration_id),
            quota_notices=usage.notices.recent(), quotas=quotas, scheduled=scheduled,
        )
        return orch, profile_data, messages, view

    @app.get("/orchestrations/{orchestration_id}/live")
    async def orchestration_live(orchestration_id: str) -> dict[str, Any]:
        """Everything the «Live» tab shows, built from the stores that already exist (nothing new is stored).

        Clients refetch it when the socket says something moved for this orchestration: `team` (background
        executors, 64), `orchestration_live` (a task of a turn in the foreground started, moved, reported, or a
        progress note arrived; C-61: also each step of the principal and of the executors, at most one every
        2 s per orchestration) and `orchestration_update` (background work ended). There is no polling.

        States and kinds are codes; clients word them. Times are ISO 8601 with zone. Texts written by agents are
        given as written (clipped to 1200 characters with `truncated: true`; the whole report is in
        `GET /orchestrations/{id}/delegations/{task_id}`).

        ```
        {
          "orchestration_id", "title", "workdir", "generated_at",
          "state": "running" (a turn of the principal) | "background" (tasks still working) | "waiting_answer" | "idle",
          "background": int,                       # background jobs working now
          "participants": [{                       # one graph lane each; lane 0 is the principal
            "id": "principal" | executor id, "role": "principal" | "executor", "engine", "model", "lane": int,
            "state": "working" | "waiting_tasks" (principal only) | "waiting_answer" | "waiting_quota" | "idle",
            "task_id": current task id | null, "tasks": int, "step": str (principal's current tool, label),
            "task_ids": [every task it works on now, newest first] (C-63),
            "reset_at": ISO | null (when waiting for quota), "removed": true (executor no longer in the profile),
            "quota": CAP-28 reading {"percent", "window", "group", "reset_at", "reserve", "below_reserve",
                     "falls_to"?} | null
          }],
          "tasks": [{                              # oldest first, the newest 60 (`tasks_total` says how many)
            "id", "executor_id", "engine", "model", "title", "instruction", "round", "batch", "parallel",
            "queued_after", "area", "scope": [], "writes", "reason",
            "verification", "constraints",          # CAP-9 «Done means»: its check and what it must not touch
            "after": [titles],                      # 74: the tasks of its turn it waits (or waited) for; a task
                                                    # still waiting is "queued", one that will not start is "stopped"
                                                    # with the reason as its report (error_kind "not_started")
            "state": "queued" | "running" | "waiting_answer" | "waiting_quota" | "done" | "done_with_problems"
                     | "failed" | "stopped",
            "status": "done" | "done_with_problems" | "not_done" | "" (68, as the executor reported it),
            "created_at", "started_at", "ended_at" | null, "seconds", "attempts", "reset_at"? (waiting_quota),
            "now": {"step", "progress", "waiting", "last_signal_at", "stalled",          # while it works
                    "recent": [actions before the step, newest first, at most 5],         # C-61
                    "activity": [its last 40 actions, oldest first]} | null,             # C-65
                    # an action: {"kind": "tool", "label", "icon", "detail", "state": "running" | "done" | "failed",
                    #             "at"} | {"kind": "text", "text", "at"}
            "stopped_by_owner": bool, "stop_reason": str,   # C-64: stopped from its card, with the owner's reason
            "report": {"text", "truncated", "files": [], "applied", "patch", "commits", "conflicts": [],
                       "outside_kept": [], "error_kind", "usage": {...}, "conversation_id"} | null,
            "cost": {"tokens", "input_tokens", "output_tokens", "quota": [quota items],   # 71
                     "stopped_by_budget"} | null,
            "notes": [{"text", "at"}],             # its progress notes
            "timeline": [{"kind": "created" | "started" | "attempt_failed" | "finished" | "applied"
                          | "patch_kept" | "commits" | "scope_warning" | "stopped_by_owner" (C-64, the reason as
                          detail), "at", "detail"?}]
          }],
          "tasks_total": int,
          "summary": {"tasks", "done", "done_with_problems", "failed", "stopped", "running", "pending", "rounds",
                      "batches", "started_at", "last_activity_at", "seconds", "busy_seconds", "tokens",
                      "input_tokens", "output_tokens"},
          "cost": {                                # 71: tokens and approximate quota (orchestration_cost.build_cost)
            "tokens", "input_tokens", "output_tokens", "other_tokens" (final review),
            "principal": {"tokens", "input_tokens", "output_tokens", "quota": [...]},
            "executors": [{"id", "engine", "tasks", "tokens", "input_tokens", "output_tokens", "quota": [...]}],
            "quota": [{"engine", "group", "window", "percent"}],   # points of the window used, approximate
            "approximate": true,
            "budget": {"task_cap_percent", "orchestration_cap_percent", "reached": [quota items]}
          },
          "questions": [{"seq", "at", "questions": [card questions], "answer": {"text", "at"} | null}],
          "messages": [{                           # the team conversation, in order (newest 200)
            "kind": "owner" | "principal" | "question" | "instruction" | "report" | "failure" | "review"
                    | "not_launched" | "note" | "warning" | "substitution" | "error" | "notice",
            "from": "owner" | "principal" | "loro" | executor id, "to": same | "team",
            "seq" | null, "at", "text", "truncated", "task_id" | null, "status"? , "questions"?, "about"?
            # CAP-13 team talk: "board_note" | "team_question" | "team_answer" | "team_message" | "owner_card"
            # | "owner_answer" | "decision" | "decision_closed" | "team_notice" (with "detail": "timeout" |
            # "owner_timeout" | "owner_dismissed" | "board_closed"); they may carry "question_id", "decision_id",
            # "options", "why", "delivered" ("injected" | "inbox"), "to_owner" (it reached the owner as a card),
            # "files" and "status" ("pending_review" | "closed") for a decision.
          }],
          "messages_total": int,
          "home": {"running": [task ids], "planned": [task ids], "closed": [task ids, newest first],
                   "scheduled": [scheduled tasks that continue this orchestration],
                   "plan": {"id", "rounds", "max_rounds", "items": [{"n", "step", "title", "executor_id", "engine",
                            "model", "after": [n of the items it waits for] (74)]} | null}
                                             # task 73: the plan waiting for «Go ahead»; none of it ran yet
          "team": {                                # CAP-13: what the team said and what waits for someone
            "decisions": [{"id", "task_id", "executor_id", "question_id", "question", "chosen", "stated", "files",
                           "at", "status": "pending_review" | "closed", "note", "closed_at"}],
            "pending_review": int, "open_questions": int,
            "owner_questions": [{"id", "task_id", "executor_id", "question", "asked", "options", "at", "stopped"}],
            "rounds": [{"round", "messages", "closed"}],
            "limits": {"questions", "writes", "notes", "round_messages", "answer_wait_seconds", "owner_wait_seconds"}
          }
        }
        Each task also carries "team": {"questions", "writes", "notes", "decisions": [as above], "pending_review"}.
        ORQ-VISTA-2: a task's "title" is the one the principal gave it (`title`, «Título:») or one deduced from its
        instruction (`delegation_title.deduce`); each message carries "run", the run it belongs to, and the view adds
          "runs": [{"id" (= a task's "batch"), "title" (start of the owner's message), "started_at", "ended_at" | null,
                    "seconds", "state": "running" | "done" | "done_with_problems" | "failed" | "stopped",
                    "tasks": [task ids], "participants": ["principal", executor ids], "cost": like "cost"}],
                                             # one per message of the owner, oldest first (the newest 30)
          "current_runs": [run ids still running]
        ```
        """
        _, _, _, view = await gather(orchestration_id)
        return dict(project_secrets.hide(view, project_secrets.every_value()))

    @app.get("/orchestrations/{orchestration_id}/messages/{seq}")
    async def orchestration_message(orchestration_id: str, seq: int) -> dict[str, Any]:
        """C-67: the whole text of one line of the team conversation that the live view clipped (`truncated`),
        for «Show more». `{"seq", "text"}`, with secrets hidden like the live view."""
        messages = await asyncio.to_thread(orchestrations.messages, orchestration_id)
        found = next((m for m in messages if m.get("seq") == seq), None)
        if found is None:
            raise HTTPException(status_code=404, detail="Message not found")
        return dict(project_secrets.hide({"seq": seq, "text": str(found.get("text") or "")}, project_secrets.every_value()))

    @app.post("/orchestrations/{orchestration_id}/team/questions/{question_id}/answer")
    async def answer_team_question(orchestration_id: str, question_id: str, request: Request) -> dict[str, Any]:
        """CAP-13: the owner answers a question of the team that reached them as a card. Body: {"answer": text}."""
        if not team_talk.valid_entry_id(question_id):
            raise HTTPException(status_code=400, detail="Invalid question id")
        body = await json_object(request)
        answer = str(body.get("answer") or "").strip()
        if not answer:
            raise HTTPException(status_code=400, detail="Write the answer")
        if await asyncio.to_thread(orchestrations.get, orchestration_id) is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        if not await ctx.team_talk.owner_answer(orchestration_id, question_id, answer):
            raise HTTPException(status_code=409, detail="That question no longer waits for an answer")
        return {"ok": True}

    @app.get("/orchestrations/{orchestration_id}/export")
    async def orchestration_export_file(orchestration_id: str, kind: str = Query("html", alias="format")) -> Response:
        """58: the orchestration as a self-contained HTML report (`format=html`, printable to PDF) or its execution
        diagram alone (`format=svg`). Labels follow the request's language; agents' texts are escaped and given as
        written, with secrets, the API token and the home folder hidden. Downloaded as an attachment."""
        if kind not in ("html", "svg"):
            raise HTTPException(status_code=400, detail="Unknown export format")
        orch, profile_data, messages, view = await gather(orchestration_id, export=True)
        secrets, known = project_secrets.every_value(), (ctx.cfg_mgr.config.api_token,)
        if kind == "svg":
            body = orchestration_export.diagram_file(view, messages, secrets=secrets, known=known)
            media, extension = "image/svg+xml; charset=utf-8", "svg"
        else:
            body = orchestration_export.build_report(orch, profile_data, messages, view, secrets=secrets, known=known)
            media, extension = "text/html; charset=utf-8", "html"
        name = f"{orchestration_export.slug(str(orch.get('title') or ''))}.{extension}"
        return Response(body, media_type=media, headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Content-Security-Policy": orchestration_export.CSP,
            "Content-Language": i18n.language(),
        })
