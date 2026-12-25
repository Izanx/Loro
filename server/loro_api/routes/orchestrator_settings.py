"""The orchestrator's settings: aptitude suggestions, profiles, versions, proposals and the orchestration history."""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .. import (
    aptitude,
    capability_probe,
    i18n,
    orchestration_cost,
    orchestration_summary,
    project_secrets,
    spoken,
    team_versions,
)
from ..adapters.base import list_models_in
from ..context_hints import CAN_COMPACT
from ..live_run import LiveRun
from ..orchestrator import (
    AREAS,
    CAPABILITIES,
    CAPABILITY_LABELS,
    DECISION_MODES,
    FRESH,
    CapabilitySetting,
    Executor,
    OrchestratorProfile,
    ProfileStore,
    capability_still_open,
    compact_principal,
    context_notice,
    load_profile,
    offer_sent_files,
    principal_context,
    run_orchestration,
    save_profile,
    workdir_snapshot,
)
from ..orchestrator.plan import CANCELLED, PENDING, pending_plan
from ..orchestrator.quota_view import participant_quotas
from ..orchestrator.reports import VERIFICATION_TIMEOUT_SECONDS
from ..orchestrator.routing import QuotaBudget
from ..orchestrator.simple_setup import auto_fallbacks, simple_settings
from ..owner_notices import KEY as OWNER_NOTICES
from ..owner_notices import merge_notices
from ..request_body import json_object
from ..server_shared import logger
from ..team_board import children as team_children
from ..tool_labels import label_messages
from ..turn_copies import read_only_notice
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    _sse = ctx.runs.sse
    available_engines = ctx.later("available_engines")
    background_jobs = ctx.background_jobs
    board = ctx.board
    cancel_run = ctx.runs.cancel_run
    cfg_mgr = ctx.cfg_mgr
    orch_suggestions_cache = ctx.orch_suggestions_cache
    copies = ctx.copies
    copy_notice = ctx.turn_copies.copy_notice
    capability_prober = ctx.later("capability_prober")
    take_probe_notices = ctx.later("take_probe_notices")

    capability_probes = ctx.capability_probes
    download_registry = ctx.download_registry
    get_adapter = ctx.get_adapter
    launch = ctx.runs.launch
    metrics = ctx.metrics
    orchestration_child_runner = ctx.later("orchestration_child_runner")
    orchestration_quota_remaining = ctx.usage.quota_remaining
    orchestration_runs = ctx.orchestration_runs
    orchestrations = ctx.orchestrations
    team_board = ctx.team_board
    foreground_board = ctx.foreground_board
    announce = ctx.prompt_queue.announce
    store_path = getattr(orchestrations, "path", None)
    child_runs = orchestration_summary.ChildRunLog(store_path) if isinstance(store_path, Path) else None

    def child_runs_of(oid: str) -> list[dict[str, Any]]:
        return child_runs.runs(oid) if child_runs is not None else []

    def quota_budget(oid: str, profile: OrchestratorProfile) -> QuotaBudget | None:
        """71: with an orchestration cap, an executor whose engine this orchestration already used that much of
        takes no new task (the run log keeps the quota reading before and after each turn)."""
        cap = profile.max_orchestration_quota_percent
        if cap <= 0 or child_runs is None:
            return None

        async def check(worker: Executor) -> str:
            runs = await asyncio.to_thread(child_runs_of, oid)
            item = orchestration_cost.orchestration_block(runs, cap, worker.engine)
            return orchestration_cost.orchestration_block_text(item, cap) if item else ""

        return check
    orchestrator_profile_path = ctx.orchestrator_profile_path
    parallel_tools_for = ctx.later("parallel_tools_for")
    publish_activity = ctx.activity.publish
    recent_engine_failure = ctx.usage.recent_failure
    reserve_slot = ctx.runs.reserve_slot
    start_background = ctx.later("start_background")
    touched_files = ctx.later("touched_files")
    with_draft = ctx.turn_copies.with_draft

    # ----- Aptitude suggestions (design doc §16): Loro proposes, the user decides -----

    # Two approvals at once (two clients, or two taps) each read the profile and saved it: the second erased the first.
    profile_lock = asyncio.Lock()

    async def refuse_other_team(body: dict[str, Any]) -> None:
        """A suggestion was made for the team that was active then: if another team is active now, it is not applied."""
        sent = str(body.get("profile_id") or "")
        if sent and sent != (await asyncio.to_thread(ProfileStore(orchestrator_profile_path).load_state))["active_id"]:
            raise HTTPException(status_code=409, detail="The team changed since this suggestion. Reload and review it again.")

    async def aptitude_data() -> tuple[OrchestratorProfile | None, list[Any]]:
        profile = await asyncio.to_thread(load_profile, orchestrator_profile_path)
        since = (datetime.now(UTC) - timedelta(days=90)).isoformat()
        history = await asyncio.to_thread(orchestrations.all_messages_since, since)
        return profile, aptitude.outcomes_from_history(history)

    @app.get("/orchestrator/suggestions")
    async def aptitude_suggestions() -> dict[str, Any]:
        profile, outcomes = await aptitude_data()
        if profile is None:
            return {"suggestions": [], "performance": {}}
        dismissed = await asyncio.to_thread(orchestrations.dismissals)
        return {
            "suggestions": [s.as_dict() for s in aptitude.suggestions(outcomes, profile.executors, dismissed)],
            "performance": aptitude.performance(outcomes, profile.executors),
            "capabilities": await asyncio.to_thread(capability_suggestions, profile),
        }

    def capability_suggestions(profile: OrchestratorProfile) -> list[dict[str, Any]]:
        """C-55: capabilities that passed Loro's test and are still neither «Yes» nor «No»."""
        return [{**entry, "label": i18n.t(CAPABILITY_LABELS.get(entry["capability"], entry["capability"]))}
                for entry in capability_probes.suggestions(lambda e: capability_still_open(profile, e))]

    def capability_target(body: dict[str, Any]) -> tuple[str, str, str]:
        executor_id, project, capability = (str(body.get(k) or "") for k in ("executor_id", "project", "capability"))
        if capability not in CAPABILITIES or capability in capability_probe.OWNER_ONLY or not executor_id:
            raise HTTPException(status_code=400, detail="Invalid executor or capability")
        return executor_id, project, capability

    @app.post("/orchestrator/suggestions/capability/apply")
    async def apply_capability(request: Request) -> dict[str, Any]:
        """The owner accepts a capability that passed its test: «Yes» for this executor (this project only when
        the test depended on its files, as compiling does)."""
        body = await json_object(request)
        executor_id, project, capability = capability_target(body)
        async with profile_lock:
            await refuse_other_team(body)
            return await apply_capability_locked(executor_id, project, capability)

    async def apply_capability_locked(executor_id: str, project: str, capability: str) -> dict[str, Any]:
        profile = await asyncio.to_thread(load_profile, orchestrator_profile_path)
        worker = next((w for w in (profile.executors if profile else []) if w.id == executor_id), None)
        if profile is None or worker is None:
            raise HTTPException(status_code=400, detail="Invalid executor or capability")
        # Only a test that passed and is still open (not dismissed, not decided, same engine and model).
        open_ones = await asyncio.to_thread(capability_suggestions, profile)
        if not any((e["executor_id"], e["project"], e["capability"]) == (executor_id, project, capability)
                   for e in open_ones):
            raise HTTPException(status_code=404, detail="Suggestion not found")
        setting = CapabilitySetting("yes", i18n.t("passed Loro's test"))
        if capability == "build_and_test" and project:
            # The profile only keeps absolute, resolved folders (a /var/… path is /private/var/… on macOS).
            worker.project_capabilities.setdefault(str(Path(project).resolve()), {})[capability] = setting
        else:
            worker.capabilities[capability] = setting
        await asyncio.to_thread(save_profile, orchestrator_profile_path, profile)
        await asyncio.to_thread(capability_probes.forget, executor_id, project, capability)
        orch_suggestions_cache.clear()
        metrics.record("capacidad_confirmada", worker.engine, f"{worker.id}:{capability}")
        return {"profile": profile.as_dict()}

    @app.post("/orchestrator/suggestions/capability/dismiss")
    async def dismiss_capability(request: Request) -> dict[str, bool]:
        executor_id, project, capability = capability_target(await json_object(request))
        if not await asyncio.to_thread(capability_probes.dismiss, executor_id, project, capability):
            raise HTTPException(status_code=404, detail="Suggestion not found")
        orch_suggestions_cache.clear()
        return {"ok": True}

    @app.post("/orchestrator/suggestions/apply")
    async def apply_aptitude(request: Request) -> dict[str, Any]:
        body = await json_object(request)
        async with profile_lock:
            await refuse_other_team(body)
            profile = await asyncio.to_thread(load_profile, orchestrator_profile_path)
            worker = next((w for w in (profile.executors if profile else []) if w.id == body.get("executor_id")), None)
            area, value = str(body.get("area") or ""), body.get("value")
            if profile is None or worker is None or area not in AREAS or type(value) is not int or not 1 <= value <= 5:
                raise HTTPException(status_code=400, detail="Invalid executor, area or value")
            worker.aptitudes[area] = value
            await asyncio.to_thread(save_profile, orchestrator_profile_path, profile)
            orch_suggestions_cache.clear()
            metrics.record("ajuste_aptitud", worker.engine, f"{worker.id}:{area}:{value}")
            return {"profile": profile.as_dict()}

    @app.post("/orchestrator/suggestions/dismiss")
    async def dismiss_aptitude(request: Request) -> dict[str, bool]:
        body = await json_object(request)
        profile, outcomes = await aptitude_data()
        worker = next((w for w in (profile.executors if profile else []) if w.id == body.get("executor_id")), None)
        area = str(body.get("area") or "")
        if worker is None or area not in AREAS:
            raise HTTPException(status_code=400, detail="Invalid executor or area")
        count = sum(1 for o in outcomes if o.executor_id == worker.id and o.model == (worker.model or "") and o.area == area)
        await asyncio.to_thread(orchestrations.dismiss, worker.id, worker.model or "", area, count)
        orch_suggestions_cache.clear()
        return {"ok": True}

    @app.post("/orchestrations/{orchestration_id}/rating")
    async def rate_orchestration(orchestration_id: str, request: Request) -> dict[str, Any]:
        """The user's thumbs on the final answer: counts double for every delegation of that request."""
        body = await json_object(request)
        positive = bool(body.get("positive"))
        if await asyncio.to_thread(orchestrations.get, orchestration_id) is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        rated = await asyncio.to_thread(orchestrations.rate_last_request, orchestration_id, positive)
        metrics.record("valoracion_encargo", "", f"usuario:{'bien' if positive else 'mal'}")
        return {"rated": rated}

    @app.get("/orchestrator")
    async def orchestrator_settings() -> dict[str, Any]:
        store = ProfileStore(orchestrator_profile_path)
        state = await asyncio.to_thread(store.load_state)
        profile = await asyncio.to_thread(store.active_profile)
        proposals = await asyncio.to_thread(orchestrations.list_profile_proposals, "pending")
        ready = available_engines()
        preflight = {}
        if profile:
            # The principal is read too, so its bar has data (the executors' readings fill the same cache).
            _principal, *remaining = await asyncio.gather(
                orchestration_quota_remaining(profile.principal.engine, profile.principal.model),
                *(orchestration_quota_remaining(worker.engine, worker.model) for worker in profile.executors),
            )
            preflight = {worker.id: {"available": worker.engine in ready,
                                     "recent_failure": recent_engine_failure(worker.engine),
                                     "remaining_percent": percent}
                         for worker, percent in zip(profile.executors, remaining, strict=False)}
        return {"profile": profile.as_dict() if profile else None,
                "participant_quotas": participant_quotas(profile, ctx.usage.cached_counting) if profile else None,
                "active_profile_id": state["active_id"],
                "profiles": state["profiles"],
                "decision_mode": profile.decision_mode if profile else "balanced",
                "decision_modes": list(DECISION_MODES),
                "external_change": state["external_change"],
                "versions": state["versions"],
                "model_presets": state["model_presets"],
                "pending_proposals": proposals,
                "available_engines": sorted(ready),
                "areas": list(AREAS), "capabilities": list(CAPABILITIES),
                "preflight": preflight,
                # CAP-29: roles, reserve levels, deduced capabilities and templates of the simple screen.
                "simple": simple_settings(sorted(ready)),
                "auto_fallbacks": auto_fallbacks(profile, set(ready)) if profile else []}

    @app.post("/orchestrator/profiles")
    async def create_orchestrator_profile(request: Request) -> dict[str, Any]:
        body = await json_object(request)
        try:
            sent_profile = body.get("profile")
            raw_profile: dict[str, Any] = sent_profile if isinstance(sent_profile, dict) else body
            profile = OrchestratorProfile.from_dict(raw_profile)
            profile.validate(available_engines())
            name = str(body.get("name") or profile.name or "Nuevo perfil").strip()
            created = await asyncio.to_thread(
                lambda: ProfileStore(orchestrator_profile_path).create_profile(
                    name, profile, activate=bool(body.get("activate", True)),
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return created

    @app.put("/orchestrator/profiles/{profile_id}")
    async def rename_or_update_orchestrator_profile(profile_id: str, request: Request) -> dict[str, Any]:
        body = await json_object(request)
        try:
            raw_profile = body.get("profile") if isinstance(body.get("profile"), dict) else None
            profile = OrchestratorProfile.from_dict(raw_profile) if raw_profile else None
            if profile is not None:
                profile.validate(available_engines())
            name = str(body["name"]) if "name" in body else None
            updated = await asyncio.to_thread(
                lambda: ProfileStore(orchestrator_profile_path).update_profile(profile_id, name=name, profile=profile)
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return updated

    @app.post("/orchestrator/profiles/{profile_id}/activate")
    async def activate_orchestrator_profile(profile_id: str) -> dict[str, Any]:
        try:
            active = await asyncio.to_thread(ProfileStore(orchestrator_profile_path).activate_profile, profile_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return active

    @app.delete("/orchestrator/profiles/{profile_id}")
    async def delete_orchestrator_profile(profile_id: str) -> dict[str, Any]:
        try:
            active_id = await asyncio.to_thread(ProfileStore(orchestrator_profile_path).delete_profile, profile_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"active_id": active_id}

    @app.post("/orchestrator/decision-mode")
    async def set_orchestrator_decision_mode(request: Request) -> dict[str, Any]:
        body = await json_object(request)
        try:
            profile = await asyncio.to_thread(
                ProfileStore(orchestrator_profile_path).set_decision_mode, str(body.get("mode") or ""),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"decision_mode": profile.decision_mode, "profile": profile.as_dict()}

    @app.post("/orchestrator/versions/{version_id}/restore")
    async def restore_orchestrator_version(version_id: str) -> dict[str, Any]:
        try:
            state = await asyncio.to_thread(ProfileStore(orchestrator_profile_path).restore_version, version_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return state

    @app.post("/orchestrator/external-change/ack")
    async def ack_orchestrator_external_change() -> dict[str, Any]:
        await asyncio.to_thread(ProfileStore(orchestrator_profile_path).acknowledge_external_change)
        return {"ok": True}

    @app.post("/orchestrator/proposals/{proposal_id}/accept")
    async def accept_orchestrator_proposal(proposal_id: str, request: Request) -> dict[str, Any]:
        proposal = await asyncio.to_thread(orchestrations.get_profile_proposal, proposal_id)
        if proposal is None or proposal["status"] != "pending":
            raise HTTPException(status_code=404, detail="Proposal not found")
        body = await json_object(request) if (await request.body()) else {}
        try:
            sent = body.get("profile")
            raw_profile: dict[str, Any] = sent if isinstance(sent, dict) else proposal["profile"]
            profile = OrchestratorProfile.from_dict(raw_profile)
            profile.validate(available_engines())
            name = str(body.get("name") or proposal["name"]).strip()
            created = await asyncio.to_thread(
                lambda: ProfileStore(orchestrator_profile_path).create_profile(
                    name, profile, activate=bool(body.get("activate", False)),
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await asyncio.to_thread(orchestrations.resolve_profile_proposal, proposal_id, "accepted")
        return created

    @app.post("/orchestrator/proposals/{proposal_id}/dismiss")
    async def dismiss_orchestrator_proposal(proposal_id: str) -> dict[str, Any]:
        ok = await asyncio.to_thread(orchestrations.resolve_profile_proposal, proposal_id, "dismissed")
        if not ok:
            raise HTTPException(status_code=404, detail="Proposal not found")
        return {"ok": True}

    @app.get("/orchestrator/models/{engine}")
    async def orchestrator_models(engine: str, workdir: str = "") -> dict[str, Any]:
        """List one participant's models without changing the direct chat's active engine."""
        if engine not in available_engines():
            raise HTTPException(status_code=404, detail="Engine not available")
        if not workdir:
            async with ctx.state_lock:
                workdir = str(ctx.load_state().get("workdir") or "")
        try:
            models = await asyncio.wait_for(list_models_in(get_adapter(engine), cfg_mgr.config, workdir), timeout=12)
        except (RuntimeError, TimeoutError, OSError) as exc:
            logger.warning("Orchestrator models unavailable for %s: %s", engine, exc)
            models = []
        return {"engine": engine, "models": models}

    @app.put("/orchestrator/profile")
    async def update_orchestrator_profile(request: Request) -> dict[str, Any]:
        try:
            profile = OrchestratorProfile.from_dict(await json_object(request))
            profile.validate(available_engines())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await asyncio.to_thread(save_profile, orchestrator_profile_path, profile)
        # A capability marked «Yes» or an aptitude changed by hand closes its suggestion: recount and tell the pages.
        orch_suggestions_cache.clear()
        publish_activity()
        return {"profile": profile.as_dict()}

    @app.get("/orchestrations")
    async def list_orchestrations(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        rows = await asyncio.to_thread(orchestrations.recent, limit)
        running = {oid for oid, run in orchestration_runs.items() if not run.finished} | set(background_jobs)
        tasks = await asyncio.to_thread(orchestrations.delegation_messages, [r["id"] for r in rows])
        return {"orchestrations": [
            {k: r[k] for k in ("id", "title", "workdir", "principal_engine", "executor_engine", "updated_at")}
            | {"running": r["id"] in running,
               "executors": [{"id": worker.id, "engine": worker.engine} for worker in
                             OrchestratorProfile.from_dict(json.loads(r["profile_json"])).executors],
               # CAP-2: its executors' tasks, nested under it in the conversation list.
               "children": team_children(tasks[r["id"]], r["id"] in running, team_board.team(r["id"]))}
            for r in rows
        ]}

    @app.get("/orchestrations/{orchestration_id}")
    async def get_orchestration(orchestration_id: str) -> dict[str, Any]:
        orch = await asyncio.to_thread(orchestrations.get, orchestration_id)
        if orch is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        run = orchestration_runs.get(orchestration_id)
        board.seen(orchestration_id)
        publish_activity()
        copy = await asyncio.to_thread(copies.of_conversation, orchestration_id)
        messages = await asyncio.to_thread(lambda: offer_sent_files(orchestrations.messages(orchestration_id), download_registry))
        context_usage, compact_hint = principal_context(messages)
        runs = await asyncio.to_thread(child_runs_of, orchestration_id)
        return {
            "orchestration": {**{k: v for k, v in orch.items() if k not in ("profile_json", "pending_report_json")},
                              "profile": json.loads(orch["profile_json"])},
            "workers": await asyncio.to_thread(orchestrations.workers, orchestration_id),
            "messages": messages,
            # C-48: how full the principal's conversation is, and the «long conversation» notice of its last answer.
            "context_usage": context_usage,
            "compact_hint": compact_hint,
            # C-51: time, tokens, tasks, retries and parallel work of each batch that delegated something.
            "batches": orchestration_summary.batches(messages, runs),
            "running": bool(run and not run.finished),
            "background": len(background_jobs.get(orchestration_id, [])),
            # 64: what each executor working in the background is doing now (the `team` socket event keeps it fresh).
            "team": team_board.team(orchestration_id),
            # When the oldest of them started: clients count from here, not from when the page was opened.
            "background_since": min((str(slot.runtime.get("background_since") or slot.started_at)
                                     for slot in background_jobs.get(orchestration_id, [])), default=None),
            # What waits to be applied, when it works in its own copy.
            "sandbox": await asyncio.to_thread(lambda: copies.draft(copy) or copies.in_branch(copy))
            if copy and not (run and not run.finished) else None,
        }

    @app.get("/orchestrations/{orchestration_id}/delegations/{delegation_id}")
    async def delegation_detail(orchestration_id: str, delegation_id: str) -> dict[str, Any]:
        """An executor's full report and conversation, to read them (ORQ-10, ORQ-03).

        C-65: `activity` is what a task still working said and did so far (also in the background), oldest first,
        like `now.activity` of the live view; null once it ended (then its conversation is in `messages`)."""
        messages = await asyncio.to_thread(orchestrations.messages, orchestration_id)
        mine = [m for m in messages if (m.get("meta") or {}).get("delegation_id") == delegation_id]
        if not mine:
            raise HTTPException(status_code=404, detail="Task not found")
        task = next((m for m in mine if m["role"] == "delegation"), None)
        report = next((m for m in reversed(mine) if m["role"] == "report"), None)
        meta = (report or task or mine[0]).get("meta") or {}
        engine, conversation = str(meta.get("engine") or ""), str(meta.get("conversation_id") or "")
        transcript: list[dict[str, Any]] = []
        if engine and conversation:
            try:
                transcript = await get_adapter(engine).read_messages(cfg_mgr.config, conversation, download_registry, 200)
            except Exception:  # a history that cannot be read still leaves the report
                logger.warning("Could not read the executor conversation", exc_info=True)
        live = None if report is not None else (
            team_board.activity(orchestration_id, delegation_id)
            if team_board.activity(orchestration_id, delegation_id) is not None
            else foreground_board.activity(orchestration_id, delegation_id))
        return dict(project_secrets.hide({
            "engine": engine,
            "instruction": str((task or {}).get("text") or ""),
            "report": str((report or {}).get("text") or ""),
            "messages": label_messages(transcript),
            "activity": live,
        }, project_secrets.every_value()))

    # ----- The principal's long conversation (C-48) -----
    # Two ways in: their own routes (web) and `kind` = «compact» / «new_conversation» in /orchestrations/stream
    # (clients that only stream). Work in the background needs `confirm`: its report will reach the principal
    # in the shortened (or new) conversation.

    async def context_target(orchestration_id: str, confirm: bool) -> tuple[dict[str, Any], JSONResponse | None]:
        """The orchestration, or why its principal's conversation cannot be touched now."""
        orch = await asyncio.to_thread(orchestrations.get, orchestration_id)
        if orch is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        run = orchestration_runs.get(orchestration_id)
        if run and not run.finished:
            raise HTTPException(status_code=409, detail="This orchestration is already working")
        working = len(background_jobs.get(orchestration_id, []))
        if working and not confirm:
            return orch, JSONResponse(status_code=409, content={
                "detail": "Tasks are still working in the background", "code": "work_running", "background": working,
            })
        return orch, None

    async def confirmed(request: Request) -> bool:
        body = await json_object(request) if await request.body() else {}
        return bool(body.get("confirm"))

    async def compact_stream(orchestration_id: str, confirm: bool) -> StreamingResponse | JSONResponse:
        orch, refused = await context_target(orchestration_id, confirm)
        if refused is not None:
            return refused
        profile = OrchestratorProfile.from_dict(json.loads(orch["profile_json"]))
        if profile.principal.engine not in CAN_COMPACT:
            raise HTTPException(status_code=400, detail="This engine cannot compact; continue in a new conversation")
        if not orch.get("principal_conversation_id"):
            raise HTTPException(status_code=409, detail="The principal has no conversation to compact yet")
        run = await start_orchestration_turn(orch, profile, "/compact", action="compact")
        assert run is not None
        return StreamingResponse(_sse(run), media_type="text/event-stream")

    async def start_fresh(orchestration_id: str, confirm: bool) -> dict[str, Any] | JSONResponse:
        _, refused = await context_target(orchestration_id, confirm)
        if refused is not None:
            return refused
        await asyncio.to_thread(orchestrations.forget_principal_conversation, orchestration_id)
        notice = await asyncio.to_thread(
            context_notice, orchestrations, orchestration_id, FRESH,
            i18n.t("The principal continues in a new conversation: its next turn starts with a summary of this one."))
        publish_activity()
        return {"ok": True, "notice": notice}

    async def principal_context_stream(orchestration_id: str, kind: str, confirm: bool) -> StreamingResponse | JSONResponse:
        """The same two actions for /orchestrations/stream: compacting streams its turn, a new conversation
        answers at once with its notice and a `done`."""
        if kind == "compact":
            return await compact_stream(orchestration_id, confirm)
        answer = await start_fresh(orchestration_id, confirm)
        if isinstance(answer, JSONResponse):
            return answer
        notice = answer["notice"]
        events = [notice, {"type": "done", "response": notice["message"], "orchestration_id": orchestration_id,
                           "conversation_id": orchestration_id, "rounds": 0, "context_notice": notice}]

        async def sse() -> AsyncIterator[str]:
            for ev in events:
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    @app.post("/orchestrations/{orchestration_id}/compact", response_model=None)
    async def compact_orchestration(orchestration_id: str, request: Request) -> StreamingResponse | JSONResponse:
        """«Compact»: the principal's engine shortens its own conversation (`/compact`), streamed like a turn."""
        return await compact_stream(orchestration_id, await confirmed(request))

    @app.post("/orchestrations/{orchestration_id}/new-conversation", response_model=None)
    async def new_principal_conversation(orchestration_id: str, request: Request) -> dict[str, Any] | JSONResponse:
        """«Continue in a new conversation»: the principal's next turn starts one, with a summary of this one."""
        return await start_fresh(orchestration_id, await confirmed(request))

    @app.post("/orchestrations/{orchestration_id}/plans/{plan_id}/cancel")
    async def cancel_plan(orchestration_id: str, plan_id: str) -> dict[str, Any]:
        """Task 73, «Cancel»: the plan waiting for an answer is dropped; nothing of it runs."""
        if await asyncio.to_thread(orchestrations.get, orchestration_id) is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        pending = pending_plan(await asyncio.to_thread(orchestrations.messages, orchestration_id))
        if pending is None or pending.get("id") != plan_id or not await asyncio.to_thread(
                lambda: orchestrations.set_plan_status(orchestration_id, plan_id, CANCELLED, only_from=PENDING)):
            raise HTTPException(status_code=409, detail="This plan is no longer waiting for an answer")
        announce({"type": "orchestration_live", "orchestration_id": orchestration_id})
        return {"ok": True, "plan_id": plan_id, "status": CANCELLED}

    @app.delete("/orchestrations/{orchestration_id}")
    async def delete_orchestration(orchestration_id: str) -> dict[str, bool]:
        run = orchestration_runs.get(orchestration_id)
        if run and not run.finished:
            raise HTTPException(status_code=409, detail="The orchestration is running")
        for job in list(background_jobs.get(orchestration_id, [])):
            await cancel_run(job)
        # Versions waiting for the owner live only in this orchestration's messages: keep them as patches first.
        saved = cfg_mgr.data_dir / "deleted-orchestrations" / orchestration_id / "parches"
        await asyncio.to_thread(
            lambda: team_versions.keep_pending_as_patches(orchestrations.messages(orchestration_id), saved))
        if not await asyncio.to_thread(orchestrations.delete, orchestration_id):
            raise HTTPException(status_code=404, detail="Orchestration not found")
        await asyncio.to_thread(shutil.rmtree, cfg_mgr.data_dir / "orchestrations" / orchestration_id, True)
        copy = await asyncio.to_thread(copies.of_conversation, orchestration_id)
        if copy:
            await asyncio.to_thread(copies.drop, copy)
        return {"ok": True}

    async def start_orchestration_turn(
        orch: dict[str, Any], profile: OrchestratorProfile, prompt: str, *, previous: tuple[str, str] | None = None,
        attachments: tuple[list[Path], str] = ([], ""), new: bool = False, follow_up: bool = False,
        start_round: int = 0, instructions: str = "", changed_before: tuple[list[str], str] = ([], ""),
        action: str = "", plan_turn: bool = False, versions: dict[str, Any] | None = None,
        prompt_meta: dict[str, Any] | None = None,
    ) -> LiveRun | None:
        """One turn of an orchestration: the user's, the one that brings it a background report, or (C-48)
        `action="compact"`, the principal compacting its conversation."""
        async def save(fn: Any, *args: Any) -> Any:
            return await asyncio.to_thread(fn, *args)

        # A new one in a busy project works in its own copy; a later turn goes back to where it started.
        # Busy with something else (C-53): compacting and a later message do not wait or fail; the principal
        # only reads and delegates (executors work in their own copies). A report still waits.
        principal_reads = bool(getattr(getattr(get_adapter(profile.principal.engine), "capabilities", None),
                                       "read_only_mode", False))
        slot = await reserve_slot(project=orch["workdir"], key=orch["id"], engine="orchestrator", direct=False,
                                  allow_copy=new and action != "compact" and versions is None,
                                  read_only_when_busy=principal_reads and not follow_up)
        if slot is None and follow_up:
            return None  # the report waits for the project to be free
        orch_cancel_event = slot.cancel_event if slot else asyncio.Event()
        copy = slot.copy if slot else None
        work = {**orch, "workdir": copy.workdir} if copy else orch
        pending = background_jobs.get(orch["id"], [])
        # 64: one short line per task (executor · task · minutes · what it does now), to spend little context;
        # loro_team_status gives the same on demand.
        team_lines = team_board.lines(orch["id"])
        note = "" if follow_up or not pending else i18n.t(
            "[Loro: still working in the background: {}]\n\n",
            " | ".join(team_lines) if team_lines else " · ".join(j.runtime["prompt"] for j in pending))
        if slot is not None and slot.read_only:
            note = i18n.t("[Loro: the project is busy with other work, so this turn only reads: you can read files "
                          "and delegate (executors work in their own copies), but not edit files or run commands.]\n\n") + note
        if not follow_up and not action:  # C-51: how the batch of the previous message went, in one line
            try:
                history = await asyncio.to_thread(orchestrations.messages, orch["id"])
                note = orchestration_summary.principal_note(history, await asyncio.to_thread(child_runs_of, orch["id"])) + note
            except Exception:
                if slot is not None:
                    ctx.runs.slots.release(slot)  # nothing was launched: the project must not stay taken until a restart
                raise

        announced: list[dict[str, Any]] = []  # the tasks this turn announced, before any goes to the background

        def hand_off(batch: AsyncIterator[dict[str, Any]], what: str) -> None:
            assert slot is not None
            start_background(orch, profile, slot, batch, what, start_round, announced=list(announced))

        oid = str(orch["id"])

        def follow_live(ev: dict[str, Any]) -> None:
            """ORQ-VISTA: the «Live» tab hears what moved in this turn (the board announces executor changes)."""
            kind = ev.get("type")
            if ev.get("agent_role") == "principal" and kind == "status" and ev.get("state") == "tool":
                foreground_board.principal_step(oid, str(ev.get("tool_name") or ""), str(ev.get("detail") or ""))
            elif ev.get("agent_role") == "principal" and kind == "delta" and ev.get("text"):
                foreground_board.principal_step(oid, "agent_response")  # C-61: it writes, no longer on a tool
            if kind == "delegation":
                foreground_board.principal_step(oid, "")
            if not foreground_board.apply(oid, ev) and kind in ("question", "scope_warning", "executor_error",
                                                                 "substitution", "principal_note", "plan",
                                                                 "delegation_not_started"):
                announce({"type": "orchestration_live", "orchestration_id": oid})

        async def _events() -> AsyncIterator[dict[str, Any]]:
            # C-60: the turn starts (the owner answered a card, a report arrived): «Waiting for your answer» is
            # now «working». Without this the «Live» view kept the old state until the turn ended.
            announce({"type": "orchestration_live", "orchestration_id": oid})
            try:
                async for ev in _turn_events():
                    follow_live(ev)
                    yield ev
            finally:
                foreground_board.principal_step(oid, "")
                foreground_board.drop(oid)
                announce({"type": "orchestration_live", "orchestration_id": oid})

        async def _turn_events() -> AsyncIterator[dict[str, Any]]:
            if copy is not None:
                yield copy_notice(copy)
            elif slot is not None and slot.read_only:
                yield read_only_notice()
            if action == "compact":
                async for ev in compact_principal(
                    orchestration=work, profile=profile, store=orchestrations,
                    run_child=orchestration_child_runner(work, profile, None, slot), save=save,
                ):
                    yield ev
                return
            if versions is not None:  # task 67: each version in its own copy of the real project, never merged
                async for ev in team_versions.run_versions(
                    orchestration=orch, profile=profile, asked=str(versions["asked"]),
                    instruction=str(versions["instruction"]), count=int(versions["count"]),
                    verification=str(versions.get("verification") or ""), store=orchestrations,
                    run_child=orchestration_child_runner(work, profile, None, slot), save=save,
                    tools=team_versions.tools_for(orch["workdir"], cfg_mgr.data_dir / "worktrees",
                                                  VERIFICATION_TIMEOUT_SECONDS),
                    quota_remaining=orchestration_quota_remaining, available=available_engines,
                    recent_failure=recent_engine_failure, budget=quota_budget(oid, profile),
                    cancel_event=orch_cancel_event,
                ):
                    yield ev
                return
            reports: list[str] = []
            async for ev in run_orchestration(
                orchestration=work, profile=profile, prompt=prompt, store=orchestrations,
                attachments=attachments, prompt_meta=prompt_meta,
                run_child=orchestration_child_runner(work, profile, previous, slot), files_changed=touched_files, save=save,
                snapshot=lambda: asyncio.to_thread(workdir_snapshot, work["workdir"]),
                quota_remaining=orchestration_quota_remaining, available=available_engines,
                recent_failure=recent_engine_failure,
                parallel=parallel_tools_for(work, profile, may_check=not (slot is not None and slot.read_only)),
                cancel_event=orch_cancel_event,
                hand_off=hand_off if slot else None,
                record_prompt=not follow_up,
                start_round=start_round,
                note=instructions + note,
                cross_review=cfg_mgr.config.automation.cross_review,
                changed_before=changed_before,
                work_running=lambda: bool(background_jobs.get(orch["id"])),
                probe=capability_prober(work, slot),
                budget=quota_budget(str(work["id"]), profile),
                plan_turn=plan_turn,
            ):
                if ev["type"] == "report":
                    reports.append(str(ev.get("text") or ""))
                if ev["type"] in ("delegation", "delegation_waiting"):  # 74: the waiting ones go on the board too
                    announced.append(ev)
                if ev["type"] == "done" and not ev.get("agent_role"):
                    # C-55: capabilities that passed their test, for the owner to mark «Yes».
                    if tested := take_probe_notices(str(orch["id"])):
                        ev = {**ev, OWNER_NOTICES: merge_notices(ev.get(OWNER_NOTICES), tested)}
                    # How the checks of the task went, to be said aloud (IDEA-12).
                    if checks := spoken.report_checks(reports):
                        ev = {**ev, "spoken_checks": checks}
                    if copy is not None:
                        ev = await with_draft(ev, copy)
                yield ev

        if slot is not None:
            slot.runtime["prompt"] = prompt
        run = launch(slot, _events(), f"orquestacion {orch['id']}")
        orchestration_runs[orch["id"]] = run
        # Keep only the latest finished runs in memory (their event lists are not needed any more).
        for stale in [oid for oid, old in orchestration_runs.items() if old.finished][:-20]:
            orchestration_runs.pop(stale, None)
        return run

    return {"start_orchestration_turn": start_orchestration_turn, "principal_context_stream": principal_context_stream}
