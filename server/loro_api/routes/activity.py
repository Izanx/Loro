"""«Activity»: what waits for the user (inbox), what has happened (history), turns cut off by a restart and tasks."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

from .. import audit, i18n, orchestration_cost, orchestration_summary, project_secrets, spoken
from ..activity_titles import short_title
from ..request_body import json_object
from ..task_export import task_markdown
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    RELAY_SOURCES = ctx.RELAY_SOURCES
    team_board = ctx.team_board
    abandoned_runs = ctx.abandoned_runs
    activity_service = ctx.activity
    board = ctx.board
    cfg_mgr = ctx.cfg_mgr
    copies = ctx.copies
    download_registry = ctx.download_registry
    get_adapter = ctx.get_adapter
    load_state = ctx.load_state
    orchestrations = ctx.orchestrations
    run_journal = ctx.run_journal
    runs = ctx.runs
    schedule_results = ctx.schedule_results
    state_lock = ctx.state_lock
    task_store = ctx.task_store
    store_path = getattr(orchestrations, "path", None)
    child_runs = orchestration_summary.ChildRunLog(store_path) if isinstance(store_path, Path) else None

    # ----- Turns cut off by a server restart (design doc §5) -----

    @app.post("/inbox/dismiss")
    async def dismiss_inbox_item(request: Request) -> dict[str, Any]:
        req = await json_object(request)
        activity_service.forget_count()
        run_id = str(req.get("run_id") or "")
        if run_id.startswith("background:"):  # dismissing work that is running means stopping it
            return {"ok": await runs.cancel_chat(run_id.removeprefix("background:"))}
        if run_id.startswith("undelivered:"):
            return {"ok": await activity_service.dismiss_undelivered(run_id)}
        if run_id.startswith("team:"):  # CAP-13: the owner leaves the team's question for later
            oid, _, question_id = run_id.removeprefix("team:").partition(":")
            return {"ok": await ctx.team_talk.owner_dismiss(oid, question_id)}
        if run_id.startswith("scheduled:"):
            return {"ok": await asyncio.to_thread(schedule_results.dismiss, run_id.removeprefix("scheduled:"))}
        if await asyncio.to_thread(abandoned_runs.dismiss, run_id):
            return {"ok": True}
        return {"ok": await asyncio.to_thread(run_journal.acknowledge, run_id)}

    @app.get("/inbox/count")
    async def inbox_badge() -> dict[str, Any]:
        """The numbers on the badges: «Waiting for you» and the proposals to review (memories, skills, orchestrator).

        The clients ask on every `activity` event, so a proposal decided on another screen or device (the
        orchestrator's settings saved with a capability marked «Yes») drops from the badges without a reload."""
        async with state_lock:
            state = load_state()
        return {"count": await activity_service.inbox_count(),
                "pending_proposals": await activity_service.pending_proposals(state.get("workdir"))}

    @app.get("/inbox")
    async def inbox() -> dict[str, Any]:
        """What is waiting for the user, in one list (UI-01): a pending decision, interrupted turns, knowledge to review."""
        async with state_lock:
            state = load_state()
        items = await activity_service.inbox_items()  # also what the badges count
        counts = await activity_service.pending_proposals(state.get("workdir"))
        waiting = counts.get("memories", 0) + counts.get("skills", 0) + counts.get("orchestrator", 0)
        said = spoken.waiting_summary(items, waiting, [entry["state"] for entry in board.items([])])
        # One row for each place they are reviewed (C-54): memories and skills, and the orchestrator's settings
        # (proposed profiles and adjustment suggestions). `target` says which screen the row opens.
        knowledge = counts.get("memories", 0) + counts.get("skills", 0)
        adjustments = await activity_service.adjustment_items()
        items.extend(adjustments)
        orchestrator = await activity_service.profile_proposal_count()  # the adjustments have their own rows
        if knowledge:
            items.append({"kind": "proposals", "target": "knowledge", "title": i18n.t("{} proposals to review", knowledge),
                          "detail": "", "conversation_id": None})
        if orchestrator:
            items.append({"kind": "proposals", "target": "orchestrator",
                          "title": i18n.t("{} orchestrator proposals to review", orchestrator),
                          "detail": "", "conversation_id": None})
        return {"items": items, "spoken": said}

    activity_sources = {
        "chat": i18n.mark("Conversation turn"), "scheduled": i18n.mark("Scheduled task"),
        "relay": i18n.mark("Handed over to another agent"), "orchestrator-principal": i18n.mark("Orchestrator"),
        "background": i18n.mark("Orchestration in the background"), "review": i18n.mark("Automatic review"),
    }
    activity_states = {
        "running": i18n.mark("Running"), "finished": i18n.mark("Done"), "failed": i18n.mark("Failed"),
        "cancelled": i18n.mark("Cancelled"), "interrupted": i18n.mark("Interrupted"),
    }

    def activity_project(folder: str | None) -> str:
        """The project's folder name; a copy that is already gone says nothing rather than its inner name."""
        project = copies.project_of(folder or "")
        if not project or Path(project).resolve().is_relative_to(cfg_mgr.data_dir.resolve()):
            return ""
        return Path(project).name

    def activity_turn(run: dict[str, Any], titles: dict[str, str] | None = None) -> dict[str, Any]:
        kind = str(run["kind"])
        orchestrated = kind.startswith("orchestrator-") or kind == "background"
        source = activity_sources.get(kind) or i18n.mark("Orchestrator team")
        return {
            "id": run["id"], "kind": "turn", "source": kind, "label": i18n.t(source),
            "state": run["state"], "state_label": i18n.t(activity_states.get(run["state"], run["state"])),
            # A review's request is Loro's own wording, not the owner's: its title is what it is.
            "title": i18n.t(source) if kind == "review" else (
                (titles or {}).get(orchestration_id(run)) or short_title(str(run["prompt"] or ""), i18n.t(source))),
            "project": activity_project(run["workdir"]),
            "engine": run["engine"], "had_effects": bool(run["had_effects"]),
            "at": run["started_at"], "ended_at": run["ended_at"],
            # Where tapping it leads: an orchestrator turn belongs to its orchestration.
            "open_engine": "orchestrator" if orchestrated else run["engine"],
            "open_conversation": (run["task_id"] if kind.startswith("orchestrator-") else run["conversation_id"]) or None,
            # 64: the executors of a background orchestration still working, as child rows.
            "team": team_board.team(str(run["conversation_id"] or ""))
            if kind == "background" and run["state"] == "running" else [],
        }

    def orchestration_of(run: dict[str, Any]) -> str:
        """The orchestration a row of the principal's turn or of background work belongs to ("" otherwise)."""
        kind = str(run["kind"])
        if kind == "orchestrator-principal":
            return str(run["task_id"] or "")
        return str(run["conversation_id"] or "") if kind == "background" else ""

    def orchestration_id(run: dict[str, Any]) -> str:
        """The orchestration any of its rows belongs to: its principal and tasks (`task_id`) or its background work."""
        kind = str(run["kind"])
        if kind.startswith("orchestrator-"):
            return str(run["task_id"] or "")
        return str(run["conversation_id"] or "") if kind == "background" else ""

    def orchestration_titles(ids: set[str]) -> dict[str, str]:
        """The title of each orchestration (its own, not its prompt), clean and short."""
        out: dict[str, str] = {}
        for oid in ids:
            try:
                orch = orchestrations.get(oid)
            except sqlite3.Error:
                continue
            title = short_title(str((orch or {}).get("title") or ""))
            if title and title != i18n.t("Orchestration"):
                out[oid] = title
        return out

    def orchestration_costs(ids: set[str]) -> dict[str, dict[str, Any]]:
        """71: the cost of each orchestration (tokens, executors and approximate quota), for its rows."""
        out: dict[str, dict[str, Any]] = {}
        for oid in ids:
            try:
                orch = orchestrations.get(oid)
                if orch is None:
                    continue
                runs = child_runs.runs(oid) if child_runs is not None else []
                cost = orchestration_cost.build_cost(orchestrations.messages(oid), runs,
                                                     json.loads(orch.get("profile_json") or "{}"))
            except (sqlite3.Error, ValueError, TypeError):  # a row never fails for its cost
                continue
            if cost["tokens"] or cost["quota"]:
                brief = orchestration_cost.brief(cost)
                engines = [str(orch.get("principal_engine") or ""), *(row["engine"] for row in brief["executors"])]
                brief["engines"] = list(dict.fromkeys(engine for engine in engines if engine))
                out[oid] = brief
        return out

    @app.get("/activity")
    async def activity(limit: int = 40, before: str = "") -> dict[str, Any]:
        """What happened, newest first: every turn the server ran plus the security alerts (only their text).

        It reads what is already kept (the turn journal and the security log), so it lasts as long as they do.
        """
        limit = max(1, min(limit, 100))
        before = before.replace(" ", "+")  # an unencoded "+00:00" arrives as a space
        runs = await asyncio.to_thread(run_journal.history, limit + 1, before)
        more = len(runs) > limit
        runs = runs[:limit]
        oldest = runs[-1]["started_at"] if more else ""
        alerts = [
            {"id": f"alert:{entry.get('at')}:{entry.get('kind')}", "kind": "alert", "source": "security",
             "label": i18n.t("Security alert"), "state": "alert", "state_label": "",
             "title": i18n.t(audit.ALERTS[entry["kind"]]), "project": "", "engine": "", "had_effects": False,
             "at": entry.get("at") or "", "ended_at": None, "open_engine": None, "open_conversation": None}
            for entry in await asyncio.to_thread(audit.recent, 500)
            if entry.get("kind") in audit.ALERTS
            and (not before or str(entry.get("at") or "") < before) and str(entry.get("at") or "") >= oldest
        ]
        titles = await asyncio.to_thread(orchestration_titles, {oid for run in runs if (oid := orchestration_id(run))})
        turns = [activity_turn(run, titles) for run in runs]
        costs = await asyncio.to_thread(orchestration_costs, {oid for run in runs if (oid := orchestration_of(run))})
        for run, turn in zip(runs, turns, strict=True):
            turn["cost"] = costs.get(orchestration_of(run))  # 71: the whole orchestration's, on its rows
        items = sorted([*turns, *alerts], key=lambda item: item["at"], reverse=True)
        return {"items": items, "next": oldest or None}

    @app.get("/runs/interrupted")
    async def interrupted_runs() -> dict[str, Any]:
        """Turns the previous server process left unfinished and the user has not dismissed."""
        runs = await asyncio.to_thread(run_journal.interrupted)

        def with_saved_next() -> list[dict[str, Any]]:
            # «It saved where it was: …» (only while the switch is on and the task was not marked as finished).
            if not cfg_mgr.config.automation.task_state:
                return list(runs)
            out = []
            for run in runs:
                state = ctx.task_state.load(str(run["engine"]), str(run["conversation_id"] or ""))
                saved = str(state.get("next") or "") if state and not state.get("finished") else ""
                out.append({**run, "saved_next": saved} if saved else run)
            return out

        return {"runs": await asyncio.to_thread(with_saved_next)}

    @app.post("/runs/{run_id}/acknowledge")
    async def acknowledge_run(run_id: str) -> dict[str, bool]:
        if not await asyncio.to_thread(run_journal.acknowledge, run_id):
            raise HTTPException(status_code=404, detail="Turn not found")
        return {"ok": True}

    @app.get("/tasks/by-conversation")
    async def task_by_conversation(engine: str, conversation_id: str) -> dict[str, Any]:
        if engine not in RELAY_SOURCES or not re.fullmatch(
            r"[A-Za-z0-9._-]{1,128}", conversation_id
        ):
            raise HTTPException(status_code=400, detail="Invalid engine or conversation")
        task = await asyncio.to_thread(task_store.task_for_conversation, engine, conversation_id)
        if task is None:
            # Most conversations have none: an empty answer, not a 404 that every chat opening logs as an error.
            # (Android reads the null task as «no links», like the 404 before.)
            return {"task": None, "conversations": []}
        conversations = await asyncio.to_thread(task_store.list_task_conversations, task["id"])
        return {"task": task, "conversations": conversations}

    @app.get("/tasks/{task_id}/export.md")
    async def export_task(task_id: str) -> Response:
        """Whole task (every linked conversation, orchestrations with their delegations) as Markdown."""
        task = await asyncio.to_thread(task_store.get_task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        sections = []
        for conv in await asyncio.to_thread(task_store.list_task_conversations, task_id):
            section = {**conv}
            try:
                if conv["engine"] == "orchestrator":
                    section["messages"] = await asyncio.to_thread(orchestrations.messages, conv["conversation_id"])
                else:
                    section["messages"] = await get_adapter(conv["engine"]).read_messages(
                        cfg_mgr.config, conv["conversation_id"], download_registry, 500)
            except (RuntimeError, ValueError, OSError, KeyError) as exc:
                section["error"] = str(exc) or "error"
            sections.append(section)
        text = task_markdown(task, sections, known_secrets=project_secrets.known_with(cfg_mgr.config.api_token))
        slug = re.sub(r"[^a-z0-9]+", "-", str(task.get("title") or "tarea").lower()).strip("-")[:50] or "tarea"
        return Response(text, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{slug}.md"'})

    @app.get("/tasks/{task_id}")
    async def task_detail(task_id: str) -> dict[str, Any]:
        task = await asyncio.to_thread(task_store.get_task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        conversations = await asyncio.to_thread(task_store.list_task_conversations, task_id)
        return {"task": task, "conversations": conversations}

