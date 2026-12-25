"""Engines, their quota (kept by `UsageService`), the server status and sharing a project folder."""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

import psutil
from fastapi import FastAPI, HTTPException, Request

from .. import engine_manifests, project_secrets
from ..engines import get_docker_containers
from ..live_run import pending_kind
from ..quota_errors import counting_quota
from ..request_body import json_object
from ..run_service import asked
from ..run_slots import ORCHESTRATOR, folder_key, is_working
from ..server_shared import (
    API_LEVEL,
    SERVER_FEATURES,
    TtlCache,
)
from ..tool_labels import with_tool_label
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    activity = ctx.activity
    adapters = ctx.adapters
    background_jobs = ctx.background_jobs
    cfg_mgr = ctx.cfg_mgr
    ensure_registered_project = ctx.ensure_registered_project
    get_adapter = ctx.get_adapter
    load_state = ctx.load_state
    prompt_queue = ctx.prompt_queue
    runs = ctx.runs
    slots = ctx.slots
    state_lock = ctx.state_lock
    usage_service = ctx.usage

    @app.get("/engines")
    async def engines() -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        items = adapters.list_engines_info(cfg_mgr.config)
        return {"active_engine": state.get("engine", "agy"), "engines": items}

    @app.get("/usage")
    async def usage(engine: str | None = None, refresh: bool = False, model: str | None = None) -> dict[str, Any]:
        if engine is not None and engine not in engine_manifests.ids():
            raise HTTPException(status_code=404, detail="Unknown engine")
        if engine is None:
            async with state_lock:
                engine = load_state().get("engine")
        adapter = get_adapter(engine)
        def answer(quotas: list[dict[str, Any]]) -> dict[str, Any]:
            # `available_percent` and `limiting`: the number that counts for the model and its window (the server's rule).
            counted = counting_quota(quotas, adapter.engine_id, model or usage_service.default_model_for(adapter.engine_id))
            return {"engine": adapter.engine_id, "quotas": quotas, **counted}

        known = None if refresh else usage_service.cached(adapter)
        if known is not None:
            return answer(known)
        try:
            quotas = await usage_service.read(adapter)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return answer(quotas)

    @app.get("/usage/all")
    async def usage_all(refresh: bool = False) -> dict[str, Any]:
        """Quota windows of every installed engine, so clients can show them side by side."""
        return await usage_service.all(refresh)

    psutil.cpu_percent(interval=None)  # prime non-blocking CPU counter at startup
    docker_cache = TtlCache[list[dict[str, Any]]](15.0)
    docker_last: list[dict[str, Any]] | None = None
    docker_refresh: asyncio.Task[list[dict[str, Any]]] | None = None

    async def refresh_docker() -> list[dict[str, Any]]:
        nonlocal docker_last
        containers = await get_docker_containers()
        docker_cache.set(time.monotonic(), containers)
        docker_last = containers
        return containers

    async def docker_containers() -> list[dict[str, Any]]:
        """C-19: the running containers without making /status wait for `docker ps` (up to 4 s) every 15 s. Only
        the first call waits; after that an old list is answered at once while one refresh runs in the background."""
        nonlocal docker_refresh
        fresh = docker_cache.get(time.monotonic())
        if fresh is not None:
            return fresh
        if docker_refresh is None or docker_refresh.done():
            docker_refresh = asyncio.create_task(refresh_docker())
        if docker_last is None:  # the first time, every request waits for the same `docker ps`
            return await asyncio.shield(docker_refresh)
        return docker_last

    def busy_kind(project: str, conversation_id: str | None) -> str:
        """What keeps that project busy for a chat: «orchestration» (stopping it needs a confirmation, C-32),
        «turn», or nothing."""
        blocker = slots.blocker(project, conversation_id)
        if blocker is None:
            return ""
        if blocker.engine == "orchestrator" or any(blocker in jobs for jobs in background_jobs.values()):
            return "orchestration"
        return "turn"

    def _new_devices(request: Request | None) -> list[dict[str, Any]]:
        auth = (request.scope if request is not None else {}).get("loro_auth") or {}
        if str(auth.get("scope") or "") == "readonly":
            return []
        return ctx.device_store.new_devices(exclude=str(auth.get("device_id") or ""))

    @app.get("/status")
    async def status(request: Request = None, conversation_id: str | None = None,  # type: ignore[assignment]
                     workdir: str | None = None, engine: str | None = None) -> dict[str, Any]:
        """`conversation_id`: whose turn `active_run` describes (without it, the chat the session is on).
        `workdir` without `conversation_id`: a client's new chat, still without an id; `active_run` is then only the
        new conversation working in that folder (with `engine`, of that engine), never the session's chat, which may
        be another client's."""
        vm = psutil.virtual_memory()
        if hasattr(os, "getloadavg"):
            load1, load5, load15 = os.getloadavg()
        else:
            load1, load5, load15 = (0.0, 0.0, 0.0)
        cpu_pct = psutil.cpu_percent(interval=None)
        docker = await docker_containers()
        async with state_lock:
            state = load_state()
        pending_proposals = await activity.pending_proposals(state.get("workdir"))
        if workdir and not conversation_id:
            shown = slots.new_in(workdir, engine or "")
        else:
            shown = slots.pick(conversation_id or state.get("conversation_id"),
                               str(state.get("workdir") or cfg_mgr.config.default_workdir))
        runtime = shown.runtime if shown else slots.new_runtime()
        pending_permission = shown.pending_permission_id() if shown else None
        secrets = project_secrets.every_value()  # read once: it is a file on disk (C-19)
        return {
            "server_version": app.version,
            # What this device may do ("readonly" cannot send, change or open sockets): clients adapt their screens.
            "device_scope": str(((request.scope if request is not None else {}).get("loro_auth") or {}).get("scope") or ""),
            # Devices paired and not yet confirmed as the owner's (a read-only device is not told).
            "new_devices": _new_devices(request),
            # CAL-05: what this server can do, so a client can tell an old server from a missing feature.
            "api_level": API_LEVEL,
            "features": list(SERVER_FEATURES),
            "ram": {
                "total_mb": round(vm.total / (1024 * 1024)),
                "available_mb": round(vm.available / (1024 * 1024)),
                "used_percent": vm.percent,
            },
            "cpu": {
                "percent": cpu_pct,
                "load_1m": round(load1, 2),
                "load_5m": round(load5, 2),
                "load_15m": round(load15, 2),
            },
            "session": {
                "engine": state.get("engine", "agy"),
                "safe_mode": state.get("safe_mode", False),
                "model": state["model"],
                "mode": state.get("mode", "auto"),
                "effort": state.get("effort", "medium"),
                "workdir": state["workdir"],
                "conversation_id": state.get("conversation_id"),
                "turns": state.get("turns", 0),
                "total_tokens": state.get("total_tokens", 0),
            },
            "busy": slots.project_busy(str(state["workdir"])),
            "busy_kind": busy_kind(str(state["workdir"]), conversation_id or state.get("conversation_id")),
            "language": cfg_mgr.config.language,  # the choice every client follows
            "runs": project_secrets.hide({"runs": [runs.run_summary(slot) for slot in slots.all()]},
                                         secrets)["runs"],
            "active_run": project_secrets.hide({
                "running": is_working(runtime),
                "pending_kind": pending_kind(pending_permission, runtime.get("questions")),
                "conversation_id": shown.conversation_id if shown else None,
                # Whose conversation it is, so «Follow» opens it with its own engine (None for an orchestration).
                "engine": shown.engine if shown and shown.engine != ORCHESTRATOR else None,
                "started_at": shown.started_at if shown else None,
                "prompt": asked(runtime),
                "status": runtime.get("status", ""),
                "pending_permission_id": pending_permission,
                "pending_permission_nonce": runtime.get("pending_permission_nonce"),
                "text": runtime.get("text", ""),
                "steps": [{**with_tool_label(s), "step_index": max(0, len(runtime.get("steps") or []) - 40) + i}
                          for i, s in enumerate(list(runtime.get("steps") or [])[-40:])],
                "checklist": list(runtime.get("checklist") or []),
                "questions": list(runtime.get("questions") or []),
                "subagents": list(runtime.get("subagents") or []),
                "artifacts": list(runtime.get("artifacts") or []),
                "task_state_resumed": bool(runtime.get("task_state_resumed")),  # the turn started with the saved state
                "loop_notice": runtime.get("loop_notice"),  # the card «it seems to repeat itself» waiting for the owner
                "waiting_background": int(runtime.get("waiting_background") or 0),
                "background_labels": list(runtime.get("background_labels") or []),
            }, secrets),
            # Orchestrations whose delegations still work on their own after the principal answered: a client that
            # watches the turn must not announce «finished» while they do.
            "background": [oid for oid, jobs in activity.background_jobs.items() if jobs],
            "pending_proposals": pending_proposals,
            "inbox_count": await activity.inbox_count(),
            "docker": docker,
            # C-59: how the last turns ended (a background monitor tells «out of quota» from «finished») and the
            # «out of quota» notices of the last half hour, for a client that was away when they were announced.
            "recent_runs": runs.recent_ended(),
            "quota_notices": usage_service.notices.recent(),
        }

    async def sharing_of(path: str) -> dict[str, Any]:
        if not path:
            async with state_lock:
                path = str(load_state().get("workdir") or cfg_mgr.config.default_workdir)
        folder = folder_key(path)
        return {"path": folder, "name": Path(folder).name, "shared": folder in cfg_mgr.config.shared_folders,
                "sandbox": bool(cfg_mgr.config.sandbox_turns)}

    @app.get("/projects/sharing")
    async def project_sharing(path: str = "") -> dict[str, Any]:
        """Whether a project's conversations may work in its folder at once; without a path, the open one."""
        return await sharing_of(path)

    @app.put("/projects/sharing")
    async def set_project_sharing(request: Request) -> dict[str, Any]:
        req = await json_object(request)
        path = str(req.get("path") or "")
        folder = (await sharing_of(path))["path"]
        if path:
            await ensure_registered_project(Path(folder))
        others = [p for p in cfg_mgr.config.shared_folders if p != folder]
        cfg_mgr.update({"shared_folders": [*others, folder] if req.get("shared") else others})
        prompt_queue.kick()  # what waited for the folder may go now
        return await sharing_of(folder)

