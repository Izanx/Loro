"""SUB-1: the team of subagents of an ordinary conversation (the «Worktree» of the chat), read only."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from .. import project_secrets
from ..conversation_team import activity_line, build_team
from ..subagents import ACTIVITY_LIMIT
from .context import ServerContext

HISTORY_LIMIT = 200
_TASK_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,160}$")


def register(app: FastAPI, ctx: ServerContext) -> None:
    adapter_for = ctx.adapter_for
    cfg_mgr = ctx.cfg_mgr
    download_registry = ctx.download_registry
    load_state = ctx.load_state
    slots = ctx.slots
    state_lock = ctx.state_lock
    orchestrations = ctx.orchestrations

    async def principal_of(conversation_id: str, engine: str | None) -> tuple[str | None, str, bool]:
        """(engine, conversation id to read, whether it is an orchestration). In an orchestration the chat is the
        orchestration, but its subagents are those of the principal's own conversation (SUB-1)."""
        if (engine or "").strip().lower() != "orchestrator":
            return engine, conversation_id, False
        orch = await asyncio.to_thread(orchestrations.get, conversation_id)
        if orch is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        return str(orch.get("principal_engine") or "") or None, str(orch.get("principal_conversation_id") or ""), True

    def live_runtime(slot_id: str, *, orchestration: bool = False) -> dict[str, Any] | None:
        """The runtime of the turn working in that conversation. In an orchestration the subagents are in the
        runtime of the principal's own run, one of the slot's children."""
        slot = slots.of_conversation(slot_id)
        if slot is None:
            return None
        if orchestration:
            found = next((r for r in slot.runtimes() if r.get("subagents") is not None), None)
            if found is not None:
                return found
        return slot.runtime if slot.runtime.get("running") else None

    async def gather(conversation_id: str, engine: str | None) -> tuple[Any, list[dict[str, Any]], dict[str, Any] | None, str]:
        """(adapter, history messages, runtime of the turn working in that conversation or None, id read)."""
        engine, read_id, orchestration = await principal_of(conversation_id, engine)
        async with state_lock:
            adapter = adapter_for(load_state(), engine)
        messages: list[dict[str, Any]] = []
        if read_id:  # an orchestration whose principal has not spoken yet has nothing to read
            try:
                messages = await adapter.read_messages(cfg_mgr.config, read_id, download_registry, HISTORY_LIMIT)
            except RuntimeError as exc:
                raise HTTPException(status_code=502, detail="Could not load the conversation history.") from exc
        runtime = live_runtime(conversation_id, orchestration=orchestration)
        return adapter, messages, runtime, read_id

    @app.get("/conversations/{conversation_id}/team")
    async def conversation_team(conversation_id: str, engine: str | None = Query(default=None)) -> dict[str, Any]:
        """The subagents of a conversation, in the shape of `GET /orchestrations/{id}/live` so the client reuses the
        «Worktree» view. Read only; nothing is stored (the history is rebuilt from the engine's own transcript).

        Real time is the `subagent` events of the chat socket (see below); refetch this when a turn ends or the
        conversation is opened. Times are ISO 8601 with zone; states are codes the client words.

        ```
        {
          "source": "conversation",              # not "orchestration": no stop per task, no team talking
          "conversation_id", "orchestration_id" (= conversation_id), "engine", "generated_at",
          "state": "running" (a turn works now) | "background" (a subagent still runs) | "idle",
          "participants": [                       # lane 0 = the principal; then one per subagent (newest 60)
            {"id": "principal", "role": "principal", "engine", "model": "", "lane": 0, "tasks": 0,
             "task_id": null, "task_ids": [], "step": current tool label while a turn runs,
             "state": "working" | "waiting_tasks" | "idle", "quota": null, "reset_at": null},
            {"id": <the Task tool_use id>, "name": <description, show this>, "kind": "subagent", "type_name",
             "role": "executor", "engine", "model": "", "lane": n, "tasks": 1, "task_id" | null, "task_ids",
             "state": "working" | "idle", "step": last action label, "quota": null, "reset_at": null}
          ],
          "tasks": [{                            # oldest first, one per subagent (the newest 60)
            "id" (= executor_id = participant id), "executor_id", "title" (its description), "type_name",
            "engine", "model": "", "batch" = "run" (the turn it belongs to), "parallel" (it overlapped another
            subagent of its turn), "state": "running" | "done" | "failed",
            "created_at" = "started_at", "ended_at" | null, "seconds",
            "now": {"step": last action label, "progress": its detail, "last_signal_at", "recent": [last 5, newest
                    first], "activity": [its last 40 actions, oldest first], "label", "detail", "waiting": false,
                    "stalled": false, "attempt": 1} | null,          # only while it runs, from the live turn
            "last_action": {"label", "detail", "tool_name"} | null, "tool_count", "tokens",
            "report": {"text" (4000 chars max), "truncated", "usage": {"new_tokens"}, ...empty orchestrator keys} | null,
            "cost": {"tokens", ...zeros}, "timeline": [{"kind": "created" | "finished", "at", "detail"?}],
            "instruction": "", "verification": "", "constraints": "", "notes": [], "after": [],  # empty: no meaning
            "stopped_by_owner": false, "stop_reason": ""                    # a lone subagent cannot be stopped
          }],
          "tasks_total": int,
          "summary": {the orchestrator's keys; "stopped"/"pending"/"rounds"/"done_with_problems": 0,
                      "input_tokens"/"output_tokens": 0 (only "tokens" is counted)},
          "cost": {"tokens", "executors": [{"id", "tasks", "tokens", ...}], zeros and empty quota lists},
          "runs": [{"id": turn number (1 = the first message of the user), "title" (that message, clipped),
                    "started_at", "ended_at" | null, "seconds", "state": "running" | "done" | "done_with_problems"
                    | "failed", "tasks": [ids], "participants": ["principal", ids], "cost": {"tokens", ...}}],
                                                 # ONLY turns with subagents, NEWEST FIRST (the orchestrator: oldest)
          "current_runs": [ids of runs running],
          "home": {"running": [ids], "closed": [ids, newest first], "planned": [], "scheduled": [], "plan": null},
          # empty on purpose (no meaning in a conversation): "questions", "messages", "team" (talk, decisions),
          # "background": 0, "title": "", "workdir": "", "summary.cost quota"
        }
        ```

        Real time: the chat socket's `subagent` event, `{"type": "subagent", "id", "role", "type_name", "done",
        "state", "started_at", "ended_at" | null, "last_action": {"label", "detail", "tool_name"} | null,
        "tool_count", "tokens", "report"?, "report_truncated"?, "detail", "step_count"}`: the full state of one
        subagent every time something changes, at most every 0.5 s per subagent.
        """
        safe_id = Path(conversation_id).name
        adapter, messages, runtime, _read = await gather(safe_id, engine)
        view = build_team(
            safe_id, adapter.engine_id, messages,
            live=list((runtime or {}).get("subagents") or []),
            live_activity=dict((runtime or {}).get("subagent_activity") or {}),
            running=runtime is not None,
            principal_step=str((runtime or {}).get("status") or ""),
        )
        return dict(project_secrets.hide(view, project_secrets.every_value()))

    @app.get("/conversations/{conversation_id}/team/tasks/{task_id}/activity")
    async def conversation_team_activity(
        conversation_id: str, task_id: str, engine: str | None = Query(default=None),
    ) -> dict[str, Any]:
        """The timeline of actions of one subagent (its last 60, oldest first) for its detail card.

        `{"conversation_id", "task_id", "state": "running" | "done" | "failed" | "unknown", "live": bool (from the
        turn working now) , "activity": [{"kind": "tool", "label", "icon" (Material), "detail", "tool_name",
        "state": "running" | "done" | "failed", "at"}]}`. Engines that do not record what their subagents do
        (everything but Claude Code) answer an empty `activity`.
        """
        if not _TASK_ID.match(task_id):
            raise HTTPException(status_code=400, detail="Invalid task id")
        safe_id = Path(conversation_id).name
        engine, read_id, orchestration = await principal_of(safe_id, engine)
        async with state_lock:
            adapter = adapter_for(load_state(), engine)
        runtime = live_runtime(safe_id, orchestration=orchestration)
        live = (runtime or {}).get("subagent_activity", {}).get(task_id)
        sub = next((s for s in (runtime or {}).get("subagents") or [] if s.get("id") == task_id), None)
        lines: list[dict[str, Any]] = []
        if live is not None and sub is not None:
            lines = list(live)
        else:
            reader = getattr(adapter, "subagent_activity", None)
            if reader is not None:
                try:
                    lines = await reader(read_id, task_id) if read_id else []
                except RuntimeError as exc:
                    raise HTTPException(status_code=502, detail="Could not load the conversation history.") from exc
        view = {"conversation_id": safe_id, "task_id": task_id, "live": live is not None and sub is not None,
                "state": str((sub or {}).get("state") or ("done" if lines else "unknown")),
                "activity": [activity_line(line) for line in lines[-ACTIVITY_LIMIT:]]}
        return dict(project_secrets.hide(view, project_secrets.every_value()))
