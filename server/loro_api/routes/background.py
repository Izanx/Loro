"""Delegations that work in the background while the principal is free, and their reports."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shutil
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from .. import i18n, live_run, project_secrets, team_reviews, worktrees
from ..activity_service import BUSY
from ..engines import generate_smart_title
from ..handoff import redact_secrets
from ..live_run import LiveRun
from ..notify_webhook import notify_event
from ..orchestrator import ENGINE_NAMES, OrchestratorProfile, load_profile
from ..orchestrator.plan import (
    APPROVED,
    PENDING,
    REPLACED,
    approved_note,
    pending_plan,
    replan_note,
)
from ..request_body import json_object
from ..run_slots import RunSlot
from ..schemas import PermissionDecisionRequest
from ..server_shared import (
    BACKGROUND_RETRY_SECONDS,
    REPORT_BUSY_WAIT_SECONDS,
    REPORT_DELIVER_CHECK_SECONDS,
    REPORT_START_ATTEMPTS,
    UPLOAD_PREFIX,
    logger,
    send_permission_decision,
)
from ..turn_pipeline import resolve_attached_files
from .context import ServerContext

# A message to an orchestration still working: the client keeps it in its queue instead of losing it (C-32).
ORCHESTRATION_WORKING = "orchestration_working"
STOP_WAIT_SECONDS = 8  # how long a message to an orchestration that is stopping waits for it to end

CONTEXT_KINDS = ("compact", "new_conversation")  # C-48, see routes/orchestrator_settings.py


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic"}


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    RELAY_SOURCES = ctx.RELAY_SOURCES
    activity = ctx.activity
    runs = ctx.runs
    _sse = runs.sse
    abandon_run = runs.abandon_run
    audit_event = runs.audit_event
    available_engines = ctx.later("available_engines")
    background_jobs = ctx.background_jobs
    board = ctx.board
    cancel_chat = runs.cancel_chat
    cfg_mgr = ctx.cfg_mgr
    every_runtime = activity.every_runtime
    load_state = ctx.load_state
    orchestration_runs = ctx.orchestration_runs
    orchestrations = ctx.orchestrations
    orchestrator_profile_path = ctx.orchestrator_profile_path
    prompt_queue = ctx.prompt_queue
    principal_context_stream = ctx.principal_context_stream
    publish_activity = activity.publish
    run_journal = ctx.run_journal
    slots = ctx.slots
    start_orchestration_turn = ctx.later("start_orchestration_turn")
    state_lock = ctx.state_lock
    task_store = ctx.task_store
    team_board = ctx.team_board

    # ----- Delegations in the background (ORQ-04) -----

    background_tasks_running: set[asyncio.Task[None]] = set()

    def start_background(
        orch: dict[str, Any], profile: OrchestratorProfile, slot: RunSlot, batch: AsyncIterator[dict[str, Any]],
        what: str, previous_round: int, announced: list[dict[str, Any]] | None = None,
    ) -> None:
        # The turn's slot is released when it ends; the job keeps the object, to be stopped and to answer permissions.
        slot.runtime["prompt"] = what
        slot.runtime["background_since"] = datetime.now(UTC).isoformat()  # what the clients' bar counts from
        background_jobs.setdefault(orch["id"], []).append(slot)
        publish_activity()
        # 64: the tasks were announced in the turn that handed them over; from here the board follows their work.
        for ev in announced or []:
            team_board.apply(orch["id"], ev)
        tasks = {str(ev.get("delegation_id")) for ev in announced or [] if ev.get("delegation_id")}
        task = asyncio.create_task(drive_background(orch, profile, slot, batch, what, previous_round, tasks))
        background_tasks_running.add(task)
        task.add_done_callback(background_tasks_running.discard)

    async def abandon_if_unanswered(orch: dict[str, Any], slot: RunSlot, request_id: str) -> None:
        """Like a chat turn nobody follows (LiveRun.abandon_if_stuck): a permission still unanswered after
        ABANDONED_PERMISSION_SECONDS cancels the work, which stays in «Waiting for you» and frees the project."""
        waited = live_run.ABANDONED_PERMISSION_SECONDS
        await asyncio.sleep(waited)
        pending = {r.get("pending_permission_id") for r in slot.runtimes()} - {None, ""}
        if slot.cancel_event.is_set() or not pending or (request_id and request_id not in pending):
            return  # answered (or stopped) in time
        logger.warning("Cancelling background work of %s abandoned on a permission request for %ss", orch["id"], waited)

        async def abandon() -> None:
            await asyncio.to_thread(
                orchestrations.add_message, orch["id"], "error",
                i18n.t("Run cancelled after {} s waiting for an approval nobody answered.", int(waited)),
                {"role": "executor"})
            await abandon_run(slot)

        # The work ends while this runs, and its end cancels the watchers: finish stopping it anyway.
        await asyncio.shield(abandon())

    async def drive_background(
        orch: dict[str, Any], profile: OrchestratorProfile, slot: RunSlot, batch: AsyncIterator[dict[str, Any]],
        what: str, previous_round: int, tasks: set[str] | None = None,
    ) -> None:
        """Run the executors to the end and bring their report to the principal as a new turn."""
        run_id = await asyncio.to_thread(lambda: run_journal.start(
            engine=profile.principal.engine, conversation_id=orch["id"], workdir=slot.origin, prompt=what,
            kind="background"))
        report, state = "", "failed"
        # C-46: what the merge of each copy changed, so the turn that carries the report runs the final review.
        changed: list[str] = []
        writer = ""
        watchers: set[asyncio.Task[None]] = set()  # one per permission request, until it is answered or ends
        tasks = set(tasks or ())  # its delegations, for the live team board (64)
        last_round = previous_round + 1
        try:
            async for ev in batch:
                if ev["type"] in ("delegation", "delegation_waiting") and ev.get("delegation_id"):
                    tasks.add(str(ev["delegation_id"]))
                team_board.apply(orch["id"], ev)
                if ev["type"] == "_principal_prompt":
                    report = ev["text"]
                if ev["type"] == "report":  # 74: each link of a chain is one more round
                    last_round = max(last_round, int(ev.get("round") or 0))
                if ev["type"] == "report" and ev.get("applied") and ev.get("files"):
                    changed.extend(str(f) for f in ev["files"] if str(f) not in changed)
                    writer = str(ev.get("engine") or writer)
                audit_event(f"segundo plano {orch['id']}", ev)
                if ev["type"] in ("permission_request", "permission_resolved"):
                    publish_activity()  # 72: «Waiting for you» gains or loses the executor's request
                if ev["type"] == "permission_request":  # nobody follows this work: say it is waiting
                    notify_event(cfg_mgr.config.notify_webhook_url, ev)
                    if ev.get("agent_role") == "executor":
                        continue  # 72: denied on its own if nobody answers in time (routes/orchestrator.py)
                    watcher = asyncio.create_task(abandon_if_unanswered(orch, slot, str(ev.get("request_id") or "")))
                    watchers.add(watcher)
                    watcher.add_done_callback(watchers.discard)
            state = "cancelled" if slot.cancel_event.is_set() else "finished"
        except Exception:
            logger.exception("A background delegation failed")
            await asyncio.to_thread(orchestrations.add_message, orch["id"], "error",
                                    i18n.t("The background task failed."), {"role": "executor"})
        finally:
            for watcher in list(watchers):
                watcher.cancel()
            team_board.drop(orch["id"], tasks)  # what is left ended without a report (stopped or failed)
            await asyncio.to_thread(run_journal.finish, run_id, state)
            if slot.copy is not None:  # C-21: the delegations may have changed what waits in its copy
                ctx.copies.forget_pending(slot.copy.id)
            jobs = background_jobs.get(orch["id"], [])
            if slot in jobs:
                jobs.remove(slot)
            if not jobs:
                background_jobs.pop(orch["id"], None)
            if state == "failed":
                board.finished(orch["id"], "orchestrator", "error")
            publish_activity()
        announce = {"type": "orchestration_update", "orchestration_id": orch["id"], "title": orch["title"]}
        if not report or slot.cancel_event.is_set():
            prompt_queue.announce(announce)
            return
        # The user may be talking to the principal, or the project may be busy: the report waits its turn,
        # kept on disk so that a restart does not lose it.
        pending = {"id": uuid.uuid4().hex[:12], "text": report, "round": last_round, "reason": "", "error": "",
                   "files": changed, "writer_engine": writer}
        if await asyncio.to_thread(orchestrations.add_pending_report, orch["id"], pending):
            await hand_over_report(orch, profile, pending)

    # ----- Reports that wait for the principal (REV-066) -----

    delivering = activity.delivering  # pending reports a task is trying to hand over right now

    async def start_report_turn(
        orch: dict[str, Any], profile: OrchestratorProfile, pending: dict[str, Any],
    ) -> tuple[LiveRun | None, str]:
        """Try once to start the turn that gives the principal its report: the run, or why not (BUSY or the error)."""
        current = orchestration_runs.get(orch["id"])
        if current is not None and not current.finished:
            return None, BUSY
        try:
            profile.validate(available_engines())
            files = [str(f) for f in pending.get("files") or []]
            run = await start_orchestration_turn(orch, profile, str(pending["text"]), follow_up=True,
                                                 start_round=int(pending.get("round") or 0),
                                                 changed_before=(files, str(pending.get("writer_engine") or "")))
        except Exception as exc:  # an engine that is gone, a place that could not be reserved...
            logger.warning("The principal could not start to take a background report: %s", exc)
            return None, str(exc) or type(exc).__name__
        if run is None:
            return None, BUSY
        prompt_queue.announce({"type": "orchestration_update", "orchestration_id": orch["id"],
                               "title": orch["title"], "running": True})
        return run, ""

    async def last_seq(oid: str) -> int:
        messages = await asyncio.to_thread(orchestrations.messages, oid)
        return int(messages[-1]["seq"]) if messages else 0

    async def report_outcome(oid: str, run: LiveRun, before: int) -> str:
        """Once the report turn has ended: "" if the principal took the report, else why it could not start."""
        await run.wait_finished()
        last = run.last_event or {}
        if last.get("type") != "error":
            return ""  # answered, or stopped by the user
        messages = await asyncio.to_thread(orchestrations.messages, oid)
        if any(m["seq"] > before and m["role"] == "principal" for m in messages):
            return ""  # it did take the report and failed later: sending it again would repeat the work
        return str(last.get("message") or i18n.t("The principal agent did not finish its turn."))

    async def keep_undelivered(oid: str, pending: dict[str, Any], why: str) -> None:
        """Leave the report in «Waiting for you», saying why it could not be delivered."""
        reason = BUSY if why == BUSY else "start_failed"
        await asyncio.to_thread(orchestrations.update_pending_report, oid, pending["id"], reason=reason,
                                error="" if reason == BUSY else why[:300])

    async def hand_over_report(orch: dict[str, Any], profile: OrchestratorProfile, pending: dict[str, Any]) -> None:
        """Give a report to the principal as a new turn. A busy project is waited for up to
        REPORT_BUSY_WAIT_SECONDS and a principal that cannot start is tried REPORT_START_ATTEMPTS times;
        then the report stays in «Waiting for you» to be delivered or discarded by hand."""
        oid, report_id = orch["id"], pending["id"]
        busy_until = time.monotonic() + REPORT_BUSY_WAIT_SECONDS
        failures, why = 0, ""
        delivering.add(report_id)
        try:
            while await asyncio.to_thread(orchestrations.pending_report, oid, report_id) is not None:
                before = await last_seq(oid)
                run, why = await start_report_turn(orch, profile, pending)
                if run is not None:
                    why = await report_outcome(oid, run, before)
                    if not why:
                        await asyncio.to_thread(orchestrations.remove_pending_report, oid, report_id)
                        return
                if why == BUSY:
                    if time.monotonic() >= busy_until:
                        break
                else:
                    failures += 1
                    if failures >= REPORT_START_ATTEMPTS:
                        break
                await asyncio.sleep(BACKGROUND_RETRY_SECONDS)
            else:
                return  # discarded, or the orchestration was deleted
            logger.warning("A background report of %s was not delivered: %s", oid, why)
            await keep_undelivered(oid, pending, why)
        finally:
            delivering.discard(report_id)
            publish_activity()

    async def watch_delivery(oid: str, pending: dict[str, Any], run: LiveRun, before: int) -> None:
        """After «Deliver now» started the turn: forget the report once taken, or say why it was not."""
        try:
            why = await report_outcome(oid, run, before)
            if why:
                await keep_undelivered(oid, pending, why)
            else:
                await asyncio.to_thread(orchestrations.remove_pending_report, oid, pending["id"])
        finally:
            delivering.discard(pending["id"])
            publish_activity()

    @app.post("/orchestrations/{orchestration_id}/reports/{report_id}/deliver")
    async def deliver_pending_report(orchestration_id: str, report_id: str) -> dict[str, Any]:
        """«Deliver now»: try once to give an undelivered report to the principal and, if it fails, say why."""
        orch = await asyncio.to_thread(orchestrations.get, orchestration_id)
        if orch is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        pending = await asyncio.to_thread(orchestrations.pending_report, orchestration_id, report_id)
        if pending is None:
            raise HTTPException(status_code=404, detail="This report is no longer waiting")
        if report_id in delivering:
            raise HTTPException(status_code=409, detail="This report is already being delivered")
        profile = OrchestratorProfile.from_dict(json.loads(orch["profile_json"]))
        delivering.add(report_id)
        handed = False
        try:
            before = await last_seq(orchestration_id)
            run, why = await start_report_turn(orch, profile, pending)
            if run is not None:
                # A principal that cannot start fails at once: wait a moment so the answer can say why.
                try:
                    await asyncio.wait_for(asyncio.shield(run.wait_finished()), REPORT_DELIVER_CHECK_SECONDS)
                except TimeoutError:
                    pass
                if not run.finished:
                    task = asyncio.create_task(watch_delivery(orchestration_id, pending, run, before))
                    background_tasks_running.add(task)
                    task.add_done_callback(background_tasks_running.discard)
                    handed = True
                    return {"ok": True, "running": True}
                why = await report_outcome(orchestration_id, run, before)
                if not why:
                    await asyncio.to_thread(orchestrations.remove_pending_report, orchestration_id, report_id)
                    return {"ok": True, "running": False}
            await keep_undelivered(orchestration_id, pending, why)
            if why == BUSY:
                raise HTTPException(status_code=409, detail="The project is busy with another turn. Try again when it ends.")
            raise HTTPException(status_code=409, detail=i18n.t("The principal could not start: {}", why))
        finally:
            if not handed:
                delivering.discard(report_id)
                publish_activity()

    async def begin_orchestration_turn(body: dict[str, Any], prompt: str, kind: str, plan_action: str) -> LiveRun | JSONResponse:
        """Everything that starts a user's turn of an orchestration (creating it if needed), for the stream and
        for the queue (C-105). It gives back the run, or the answer that asks the user something first."""
        oid = str(body.get("orchestration_id") or "")
        instructions = ""
        # Entering the orchestrator from "Continuar con otro agente": the prompt is the reviewed packet.
        source = body.get("source") if isinstance(body.get("source"), dict) else None
        previous: tuple[str, str] | None = None
        if source and not oid:
            s_engine = str(source.get("engine") or "").strip().lower()
            s_cid = str(source.get("conversation_id") or "").strip()
            if s_engine not in RELAY_SOURCES or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", s_cid):
                raise HTTPException(status_code=400, detail="Invalid source conversation")
            _, secrets_found = redact_secrets(prompt, known_secrets=project_secrets.known_with(cfg_mgr.config.api_token))
            if secrets_found:
                raise HTTPException(status_code=409, detail="The package holds sensitive data; generate and review a new preview")
            previous = (s_engine, s_cid)
        if oid:
            orch = await asyncio.to_thread(orchestrations.get, oid)
            if orch is None:
                raise HTTPException(status_code=404, detail="Orchestration not found")
            profile = OrchestratorProfile.from_dict(json.loads(orch["profile_json"]))
            running = orchestration_runs.get(orch["id"])
            current_profile = await asyncio.to_thread(load_profile, orchestrator_profile_path)
            if current_profile is not None and not kind and (running is None or running.finished) \
                    and current_profile.as_dict() != profile.as_dict():
                # The team and settings are the ones in force now. Only a different principal engine needs a
                # new conversation, and the user decides that.
                principal_changed = current_profile.principal.engine != profile.principal.engine
                if principal_changed and not body.get("confirm_principal_change"):
                    return JSONResponse(status_code=409, content={
                        "detail": "The principal of the profile changed", "code": "principal_changed",
                        "from": profile.principal.engine, "to": current_profile.principal.engine,
                    })
                if principal_changed:
                    history = await asyncio.to_thread(orchestrations.messages, orch["id"])
                    recap = "\n".join(f"- {m['role']}: {str(m['text'])[:500]}" for m in history[-8:]
                                      if m["role"] in ("user", "principal", "report"))
                    instructions = i18n.t(
                        "[Loro: you are the new principal of this orchestration, replacing {}. Last messages:\n{}\nCheck the real state before continuing.]\n\n",
                        ENGINE_NAMES.get(profile.principal.engine, profile.principal.engine), recap)
                await asyncio.to_thread(orchestrations.refresh_profile, orch["id"], current_profile,
                                        reset_principal=principal_changed)
                orch = await asyncio.to_thread(orchestrations.get, orch["id"]) or orch
                profile = current_profile
        else:
            saved = await asyncio.to_thread(load_profile, orchestrator_profile_path)
            if saved is None:
                raise HTTPException(status_code=400, detail="Set up the orchestrator first (principal and executor)")
            workdir = str(body.get("workdir") or "")
            if not workdir:
                async with state_lock:
                    workdir = str(load_state().get("workdir") or cfg_mgr.config.default_workdir)
            if not Path(workdir).expanduser().is_dir():
                raise HTTPException(status_code=400, detail="Working folder not found")
            profile = saved
            goal = str(body.get("goal") or "").strip()
            orch = await asyncio.to_thread(
                orchestrations.create, (goal or generate_smart_title(prompt))[:120],
                str(Path(workdir).expanduser().resolve()), profile,
            )
            if previous is not None:
                try:
                    task = await asyncio.to_thread(
                        lambda: task_store.ensure_task_for_conversation(
                            previous[0], previous[1], (goal or orch["title"])[:120], goal or orch["title"],
                            scope="project", project=orch["workdir"],
                        )
                    )
                    await asyncio.to_thread(task_store.link_conversation, task["id"], "orchestrator", orch["id"], "orchestrator")
                except (ValueError, sqlite3.Error):
                    logger.warning("Could not link the orchestration to its source task")
        versions: dict[str, Any] | None = None  # task 67: «Several versions»
        try:
            profile.validate(available_engines())
            if kind == team_reviews.VERSIONS:
                if worktrees.repo_root(orch["workdir"]) is None:
                    raise ValueError(i18n.t("Several versions need the project to be a Git repository"))
                try:
                    count = int(body.get("count") or team_reviews.DEFAULT_VERSION_COUNT)
                except (TypeError, ValueError):
                    count = 0
                asked, count = team_reviews.prepare_versions(prompt, profile, count)
                versions = {"asked": asked, "instruction": prompt, "count": count,
                            "verification": str(body.get("verification") or "").strip()[:500]}
            elif kind:
                prompt, instructions, profile = team_reviews.prepare(kind, prompt, profile)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        current = orchestration_runs.get(orch["id"])
        stopping = slots.of_conversation(orch["id"])
        if current and not current.finished and stopping is not None and stopping.stopping():
            # «Stop and send» (C-32): it was just told to stop; the message waits for that instead of being refused.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(current.wait_finished(), STOP_WAIT_SECONDS)
        if current and not current.finished:
            raise HTTPException(status_code=409, detail="This orchestration is already working",
                                headers={"X-Loro-Error": ORCHESTRATION_WORKING})
        plan_turn = False
        if not kind:
            # Task 73: «Go ahead» runs the plan; any other message replaces it and, with the profile option, the
            # principal first answers with a new plan in a read-only turn.
            pending = pending_plan(await asyncio.to_thread(orchestrations.messages, orch["id"])) if oid else None
            if plan_action:
                if pending is None or pending.get("id") != str(body.get("plan_id") or "") or not await asyncio.to_thread(
                        lambda: orchestrations.set_plan_status(orch["id"], pending["id"], APPROVED, only_from=PENDING)):
                    raise HTTPException(status_code=409, detail="This plan is no longer waiting for an answer")
                prompt = i18n.t("Go ahead with the plan.")
                instructions = approved_note(pending) + instructions
            else:
                if pending is not None:
                    await asyncio.to_thread(lambda: orchestrations.set_plan_status(orch["id"], pending["id"], REPLACED,
                                                                                   only_from=PENDING))
                    if profile.plan_first:
                        instructions = replan_note() + instructions
                plan_turn = profile.plan_first

        async def save(fn: Any, *args: Any) -> Any:
            return await asyncio.to_thread(fn, *args)

        # Attachments: the principal gets them natively in its first turn (adapters may delete
        # those temp files afterwards); persistent copies in the orchestration folder let the
        # executors open them later by path.
        temp_files, _ = resolve_attached_files([str(i) for i in body.get("image_ids") or []])
        attachment_suffix = ""
        shown: list[dict[str, Any]] = []
        if temp_files:
            keep = cfg_mgr.data_dir / "orchestrations" / orch["id"] / "adjuntos"
            keep.mkdir(parents=True, exist_ok=True)
            kept = []
            for path in temp_files:
                target = keep / path.name.removeprefix(UPLOAD_PREFIX)
                await asyncio.to_thread(shutil.copy2, path, target)
                kept.append(str(target))
                # What the user attached stays in their message, so every client shows it (and after a restart).
                shown.append({"id": f"adj-{orch['id']}-{target.name}", "filename": target.name,
                              "is_image": target.suffix.lower() in IMAGE_SUFFIXES,
                              "url": f"/orchestrations/{orch['id']}/attachments/{target.name}"})
            attachment_suffix = ("\n\n[Archivos adjuntos por el usuario (copias que también pueden abrir los "
                                 f"ejecutores): {', '.join(kept)}]")
        run = await start_orchestration_turn(
            orch, profile, prompt, previous=previous, attachments=(temp_files, attachment_suffix), new=not oid,
            instructions=instructions, plan_turn=plan_turn, versions=versions,
            prompt_meta={"attachments": shown} if shown else None,
        )
        assert isinstance(run, LiveRun)  # only a report can be told to wait
        return run

    @app.post("/orchestrations/stream", response_model=None)
    async def orchestration_stream(request: Request) -> StreamingResponse | JSONResponse:
        """Run one user turn of an orchestration (creating it if needed) and stream its events."""
        body = await json_object(request)
        prompt = str(body.get("prompt") or "").strip()
        kind = str(body.get("kind") or "")  # «second_opinion», «committee» or «versions»
        if kind in CONTEXT_KINDS:  # C-48: the principal's long conversation, for clients that only stream
            if not body.get("orchestration_id"):
                raise HTTPException(status_code=400, detail="Orchestration not found")
            confirm = bool(body.get("confirm") or body.get("confirm_principal_change"))
            return await principal_context_stream(str(body["orchestration_id"]), kind, confirm)
        if kind and kind not in team_reviews.KINDS:
            raise HTTPException(status_code=400, detail="Unknown kind of request")
        plan_action = str(body.get("plan_action") or "")  # task 73: «Go ahead» with the pending plan
        if plan_action and (plan_action != "approve" or kind):
            raise HTTPException(status_code=400, detail="Unknown plan action")
        if not prompt and not kind and not plan_action:
            raise HTTPException(status_code=400, detail="Write a request")
        started = await begin_orchestration_turn(body, prompt, kind, plan_action)
        if isinstance(started, JSONResponse):
            return started
        return StreamingResponse(_sse(started), media_type="text/event-stream")

    @app.get("/orchestrations/{orchestration_id}/attachments/{name}")
    async def orchestration_attachment(orchestration_id: str, name: str) -> FileResponse:
        """A file the owner attached to a message of the orchestration (kept in its own folder)."""
        target = cfg_mgr.data_dir / "orchestrations" / Path(orchestration_id).name / "adjuntos" / Path(name).name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(path=str(target), filename=target.name)

    @app.get("/orchestrations/{orchestration_id}/events")
    async def follow_orchestration(orchestration_id: str, after_seq: int = 0) -> StreamingResponse:
        """Re-attach to a running orchestration turn, optionally resuming after `after_seq`."""
        run = orchestration_runs.get(orchestration_id)
        if run is None:
            raise HTTPException(status_code=410, detail="No turn is running in this orchestration")
        return StreamingResponse(_sse(run, after_seq=max(0, after_seq)), media_type="text/event-stream")

    @app.post("/client/log")
    async def client_log(request: Request) -> dict[str, bool]:
        """Errors seen by the web and Android clients, so they can be reviewed in the server log."""
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):  # `[]` or `null` are not a report, and not an error either
            body = {}

        def one_line(value: object, limit: int) -> str:  # a line break would let a client forge log lines
            return " ".join(str(value or "").split())[:limit]

        source = one_line(body.get("source") or "cliente", 20)
        area = one_line(body.get("area"), 40)
        message = one_line(body.get("message"), 600)
        logger.warning("Cliente %s [%s]: %s", source, area, message)
        return {"ok": True}

    @app.post("/chat/cancel")
    async def chat_cancel(conversation_id: str | None = None, workdir: str | None = None) -> dict[str, bool]:
        # The conversation to stop, or the folder of a new one that has no id yet (REV-062).
        if not conversation_id and not workdir:
            raise HTTPException(status_code=400, detail="Say which conversation to stop.")
        cancelled = await cancel_chat(conversation_id, workdir)
        return {"cancelled": cancelled}

    @app.post("/chat/permission")
    async def chat_permission(req: PermissionDecisionRequest) -> dict[str, bool]:
        ok = await send_permission_decision(every_runtime(), req.approved, req.request_id,
                                            explanation=req.explanation.strip())
        return {"ok": ok}

    return {"start_background": start_background, "begin_orchestration_turn": begin_orchestration_turn}
