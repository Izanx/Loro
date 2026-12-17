"""Task 67, «Several versions»: what it would cost before it runs, and applying or discarding the versions."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import i18n, team_reviews, team_versions
from ..orchestrator import Delegation, load_profile
from ..request_body import json_object
from ..server_shared import BUSY_MESSAGE
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    available_engines = ctx.later("available_engines")
    cfg_mgr = ctx.cfg_mgr
    orchestrations = ctx.orchestrations
    orchestration_runs = ctx.orchestration_runs
    quota_remaining = ctx.usage.quota_remaining
    recent_failure = ctx.usage.recent_failure
    slots = ctx.slots
    announce = ctx.prompt_queue.announce
    publish_activity = ctx.activity.publish
    resolving: set[str] = set()  # sets being applied or discarded right now: a second click waits for nothing

    @app.get("/orchestrator/versions/preview")
    async def versions_preview(count: int = team_reviews.DEFAULT_VERSION_COUNT, workdir: str = "",
                               orchestration_id: str = "") -> dict[str, Any]:
        """Who would make each version now and how much quota each engine has left, for the confirmation."""
        profile = await asyncio.to_thread(load_profile, ctx.orchestrator_profile_path)
        if profile is None:
            raise HTTPException(status_code=400, detail="Set up the orchestrator first (principal and executor)")
        history: list[dict[str, Any]] = []
        if orchestration_id:
            orch = await asyncio.to_thread(orchestrations.get, orchestration_id)
            if orch is None:
                raise HTTPException(status_code=404, detail="Orchestration not found")
            workdir = str(orch["workdir"])
            history = await asyncio.to_thread(orchestrations.messages, orchestration_id)
        engines = team_reviews.version_engines(profile)
        result: dict[str, Any] = {"counts": list(team_reviews.VERSION_COUNTS),
                                  "default": team_reviews.DEFAULT_VERSION_COUNT,
                                  "engines": len(engines), "versions": [], "reason": ""}
        if len(engines) < 2:
            result["reason"] = i18n.t("Several versions need executors of at least two different engines that may edit files")
            return result
        wanted = min(max(count, min(team_reviews.VERSION_COUNTS)), max(team_reviews.VERSION_COUNTS), len(engines))
        request = Delegation(instruction="versions", writes=True)
        workers, reasons = await team_versions.pick_versions(
            profile, request, workdir or str(cfg_mgr.config.default_workdir), wanted, quota_remaining,
            available_engines(), history, recent_failure)
        for worker in workers:
            remaining = await quota_remaining(worker.engine, worker.model)
            result["versions"].append({"executor_id": worker.id, "engine": worker.engine, "model": worker.model,
                                       "remaining_percent": remaining})
        if len(workers) < 2:
            result["reason"] = i18n.t("Several versions need two executors of different engines available now.") + (
                " " + i18n.t("Reasons: {}.", "; ".join(reasons)) if reasons else "")
        return result

    async def settle(orchestration_id: str, set_id: str, chosen: int) -> dict[str, Any]:
        orch = await asyncio.to_thread(orchestrations.get, orchestration_id)
        if orch is None:
            raise HTTPException(status_code=404, detail="Orchestration not found")
        run = orchestration_runs.get(orchestration_id)
        if (run is not None and not run.finished) or slots.project_busy(str(orch["workdir"])):
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        if set_id in resolving:
            raise HTTPException(status_code=409, detail=i18n.t("These versions are being resolved already"))
        resolving.add(set_id)
        try:
            found = team_versions.find(await asyncio.to_thread(orchestrations.messages, orchestration_id), set_id)
            if found is None:
                raise HTTPException(status_code=404, detail=i18n.t("Versions not found"))
            patches = orchestrations.patch_folder(orchestration_id)
            try:
                updated = await asyncio.to_thread(
                    lambda: team_versions.resolve(found, chosen, patches, remove_copies=False))
            except team_versions.VersionsError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            # The result is recorded first; the copies go only after that (SGF-01).
            if not await asyncio.to_thread(orchestrations.set_versions, orchestration_id, updated):
                raise HTTPException(status_code=409, detail=i18n.t("Versions not found"))
            await asyncio.to_thread(team_versions.discard_copies, updated)
        finally:
            resolving.discard(set_id)
        announce({"type": "orchestration_live", "orchestration_id": orchestration_id})
        publish_activity()
        return {"ok": True, "versions": updated}

    @app.post("/orchestrations/{orchestration_id}/versions/{set_id}/apply")
    async def versions_apply(orchestration_id: str, set_id: str, request: Request) -> dict[str, Any]:
        """«Apply this one»: that version goes into the project; the others stay as patches; every copy goes."""
        body = await json_object(request)
        try:
            chosen = int(body.get("version") or 0)
        except (TypeError, ValueError):
            chosen = 0
        if chosen < 1:
            raise HTTPException(status_code=400, detail=i18n.t("Say which version to apply"))
        return await settle(orchestration_id, set_id, chosen)

    @app.post("/orchestrations/{orchestration_id}/versions/{set_id}/discard")
    async def versions_discard(orchestration_id: str, set_id: str) -> dict[str, Any]:
        """«Discard all»: none goes in; all stay as patches and every copy goes."""
        return await settle(orchestration_id, set_id, 0)
