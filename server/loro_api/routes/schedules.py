"""Scheduled tasks: running them when due and their CRUD."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import engine_manifests, i18n, worktrees
from ..adapters.base import set_voice_mode
from ..notify_webhook import send as send_notice
from ..scheduler import first_line, is_quiet, project_fingerprint, quiet_request
from ..schemas import QuotaResumeRequest, ScheduleRequest, ScheduleToggle
from ..server_shared import logger
from .context import ServerContext

NOT_STARTED_ROUNDS = 20  # rounds of 30 seconds a due task may be refused before it moves on and says so


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    copies = ctx.copies
    ensure_registered_project = ctx.ensure_registered_project
    launch = ctx.runs.launch
    reserve_slot = ctx.runs.reserve_slot
    schedule_results = ctx.schedule_results
    schedules = ctx.schedules
    stream_turn_events = ctx.turns.stream_turn_events

    starting: set[str] = set()  # tasks being started right now: «run now» and the due loop must not both launch one

    async def run_scheduled(task: dict[str, Any], *, check: bool = True) -> bool:
        if task["id"] in starting:
            return False
        starting.add(task["id"])
        try:
            return await _run_scheduled(task, check=check)
        finally:
            starting.discard(task["id"])

    async def _run_scheduled(task: dict[str, Any], *, check: bool = True) -> bool:
        """Starts the task in a copy of its project; False when it could not start now.

        66: a task that runs only if the project changed is skipped, without asking the engine, while the
        project is as it was at its last run (`check` is off when the user asks to run it now).
        """
        i18n.set_language(task.get("language") or cfg_mgr.config.language)
        set_voice_mode(False)
        resume = bool(task.get("resume"))  # 65: goes on in a chat, in its own folder, not in a copy
        if not resume and await asyncio.to_thread(worktrees.repo_root, task["project"]) is None:
            await asyncio.to_thread(schedules.ran, task["id"], "no_git", datetime.now())
            return False
        fingerprint = ""
        if task.get("only_if_changed"):
            fingerprint = await asyncio.to_thread(project_fingerprint, task["project"])
            if check and fingerprint and fingerprint == task.get("last_fingerprint"):
                await asyncio.to_thread(schedules.ran, task["id"], "unchanged", datetime.now())
                return True
        # A task that keeps one conversation goes on in it, and in the copy that conversation lives in.
        same = bool(task.get("same_conversation"))
        cid = str(task.get("conversation_id") or "") if same else ""
        if cid and not resume and not await asyncio.to_thread(copies.of_conversation, cid):
            cid = ""  # its copy is gone (applied or discarded): it starts the conversation again
        slot = await reserve_slot(engine=task["engine"], workdir=task["project"], switch_engine=True,
                                  conversation_id=cid, mode=task.get("mode") or "", isolate=not cid)
        if slot is None:
            return False  # tried again on the next round

        label = first_line(str(task["prompt"]), 70)

        async def follow_task(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
            """Remembers the task's conversation and leaves a note in «Waiting for you» when it ends."""
            known = cid
            async for event in events:
                found = str(event.get("conversation_id") or "")
                if found and found != known:
                    known = found
                    if same:
                        await asyncio.to_thread(schedules.update, task["id"], conversation_id=found)
                if not event.get("agent_role"):
                    if event.get("type") == "done" and not is_quiet(str(event.get("response") or "")):
                        title = i18n.t("Scheduled task finished: {}", label)
                        await asyncio.to_thread(
                            schedule_results.add, title,
                            first_line(str(event.get("response") or "")), known or None, task["engine"])
                        # Phone notice: only that it finished, never what the report says.
                        if cfg_mgr.config.notify_webhook_url:
                            await send_notice(cfg_mgr.config.notify_webhook_url, title)
                    elif event.get("type") == "error":
                        await asyncio.to_thread(
                            schedule_results.add, i18n.t("Scheduled task failed: {}", label),
                            first_line(str(event.get("message") or "")), known or None, task["engine"])
                yield event

        events = stream_turn_events(
            prompt=task["prompt"] if resume else quiet_request() + task["prompt"], model_override=task.get("model") or None, mode_override=task.get("mode"),
            effort_override=task.get("effort") or None, workdir_override=task["project"], conversation_id_override=cid,
            image_ids=[], engine_override=task["engine"], journal_kind="scheduled", journal_task=task["id"],
        )
        launch(slot, follow_task(events), "schedule")
        await asyncio.to_thread(schedules.ran, task["id"], "started", datetime.now())
        if fingerprint:  # remembered only once it really started
            await asyncio.to_thread(schedules.update, task["id"], last_fingerprint=fingerprint)
        return True

    app.state.run_due_tasks = None

    not_started: dict[str, int] = {}  # rounds a due task has been refused: busy is waited out, a lasting refusal is told

    async def run_due_tasks() -> None:
        for task in await asyncio.to_thread(schedules.due, datetime.now()):
            try:
                if await run_scheduled(task):
                    not_started.pop(task["id"], None)
                elif (not_started.get(task["id"], 0) + 1) < NOT_STARTED_ROUNDS:
                    not_started[task["id"]] = not_started.get(task["id"], 0) + 1
                else:  # about ten minutes of "cannot start": move on to the next time and say so
                    not_started.pop(task["id"], None)
                    await asyncio.to_thread(schedules.ran, task["id"], "not_started", datetime.now())
                    await asyncio.to_thread(
                        schedule_results.add, i18n.t("Scheduled task could not start: {}", first_line(str(task["prompt"]), 70)),
                        i18n.t("The project was busy or a copy of it could not be made."), None, task["engine"])
            except Exception:
                logger.warning("A scheduled task could not start", exc_info=True)
                await asyncio.to_thread(schedules.ran, task["id"], "error", datetime.now())

    app.state.run_due_tasks = run_due_tasks

    @app.get("/schedules")
    async def list_schedules() -> dict[str, Any]:
        return {"tasks": await asyncio.to_thread(schedules.all)}

    @app.post("/schedules")
    async def create_schedule(req: ScheduleRequest, request: Request) -> dict[str, Any]:
        root = await ensure_registered_project(Path(req.project).expanduser().resolve())
        if req.engine not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid engine")
        if await asyncio.to_thread(worktrees.repo_root, str(root)) is None:
            raise HTTPException(status_code=400, detail=
                "Scheduled tasks need a project with Git, so that what they change waits for your approval.")
        device = str((request.scope.get("loro_auth") or {}).get("device_id") or "")
        fields = {**req.model_dump(), "project": str(root), "language": i18n.language(), "device": device}
        try:
            return await asyncio.to_thread(schedules.add, fields, datetime.now())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/schedules/{task_id}")
    async def edit_schedule(task_id: str, req: ScheduleRequest) -> dict[str, Any]:
        root = await ensure_registered_project(Path(req.project).expanduser().resolve())
        if req.engine not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid engine")
        if await asyncio.to_thread(worktrees.repo_root, str(root)) is None:
            raise HTTPException(status_code=400, detail=
                "Scheduled tasks need a project with Git, so that what they change waits for your approval.")
        fields = {**req.model_dump(), "project": str(root), "language": i18n.language()}
        try:
            return await asyncio.to_thread(schedules.replace, task_id, fields, datetime.now())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="That task no longer exists") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/schedules/{task_id}")
    async def toggle_schedule(task_id: str, req: ScheduleToggle) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(schedules.set_enabled, task_id, req.enabled, datetime.now())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="That task no longer exists") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/schedules/{task_id}")
    async def delete_schedule(task_id: str) -> dict[str, bool]:
        await asyncio.to_thread(schedules.delete, task_id)
        return {"ok": True}

    @app.post("/schedules/resume")
    async def resume_after_quota(req: QuotaResumeRequest, request: Request) -> dict[str, Any]:
        """65: one run in that conversation a minute after its quota comes back (it shows in the task list, so it can be cancelled)."""
        root = await ensure_registered_project(Path(req.project).expanduser().resolve())
        if req.engine not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid engine")
        try:
            reset = datetime.fromisoformat(req.reset_at.replace("Z", "+00:00"))
        except (ValueError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail="Invalid reset time") from exc
        now = datetime.now(reset.tzinfo)
        if not now - timedelta(days=1) < reset < now + timedelta(days=30):  # SVR-04: a past date would run at once, a far one never
            raise HTTPException(status_code=400, detail="Invalid reset time")
        local = (reset.astimezone() if reset.tzinfo else reset).replace(tzinfo=None) + timedelta(minutes=1)
        fields = {
            "prompt": i18n.t("The quota is back. Carry on where you left off."), "project": str(root), "engine": req.engine,
            "kind": "once", "at": local.isoformat(timespec="minutes"), "same_conversation": True, "resume": True,
            "conversation_id": req.conversation_id, "language": i18n.language(),
            "device": str((request.scope.get("loro_auth") or {}).get("device_id") or ""),
        }
        try:
            return await asyncio.to_thread(schedules.add, fields, datetime.now())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/schedules/{task_id}/run")
    async def run_schedule_now(task_id: str) -> dict[str, bool]:
        task = await asyncio.to_thread(schedules.get, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="That task no longer exists")
        if not await run_scheduled(task, check=False):
            raise HTTPException(status_code=409, detail="The task could not start now. Try again later.")
        return {"ok": True}
