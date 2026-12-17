"""What is new, the storage Loro uses and cleaning it, and the diagnostic report."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse

from .. import __version__, i18n, maintenance, release_notes
from ..config import get_temp_dir
from ..engine_setup import describe_engines
from ..logging_setup import clear_logs, export_logs_text
from ..middleware import is_direct_local_scope
from ..schemas import CleanRequest
from ..server_shared import UPLOAD_PREFIX, _log_buffer
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    prompt_queue = ctx.prompt_queue
    slots = ctx.slots

    # ----- News, storage and the diagnostic report -----

    def storage_rows() -> list[dict[str, Any]]:
        return maintenance.storage(cfg_mgr.data_dir, get_temp_dir(), UPLOAD_PREFIX)

    @app.get("/news")
    async def news() -> dict[str, Any]:
        return release_notes.latest()

    @app.get("/maintenance/storage")
    async def maintenance_storage() -> dict[str, Any]:
        return {"categories": await asyncio.to_thread(storage_rows)}

    @app.post("/maintenance/clean")
    async def maintenance_clean(req: CleanRequest, request: Request) -> dict[str, Any]:
        if req.category not in maintenance.CATEGORIES:
            raise HTTPException(status_code=400, detail="Unknown category")
        auth = request.scope.get("loro_auth") or {}
        if req.category == "logs" and auth.get("scope") != "master" and not is_direct_local_scope(request.scope):
            raise HTTPException(status_code=403, detail="Only the owner can change or clear logs")
        if slots.busy():
            raise HTTPException(status_code=409, detail="Wait for the agent to finish before cleaning.")
        before = next(r["bytes"] for r in await asyncio.to_thread(storage_rows) if r["id"] == req.category)
        if req.category == "logs":
            await asyncio.to_thread(clear_logs, cfg_mgr.log_file, _log_buffer)
        else:
            waiting = {f"{UPLOAD_PREFIX}{a['id']}" for item in prompt_queue.store.items() for a in item["attachments"]}
            await asyncio.to_thread(
                maintenance.clean, req.category, cfg_mgr.data_dir, get_temp_dir(), UPLOAD_PREFIX, waiting)
        rows = await asyncio.to_thread(storage_rows)
        return {"freed": max(0, before - next(r["bytes"] for r in rows if r["id"] == req.category)),
                "categories": rows}

    @app.get("/maintenance/diagnostics")
    async def maintenance_diagnostics() -> PlainTextResponse:
        config = cfg_mgr.config
        settings = {name: getattr(config, name) for name in (
            "port", "tls_mode", "language", "allow_remote_terminal", "sandbox_turns", "copy_changes")}
        engines = await describe_engines(config)
        log_text = await asyncio.to_thread(export_logs_text, cfg_mgr.log_file, _log_buffer)
        report = await asyncio.to_thread(
            maintenance.diagnostics, __version__, settings, engines, storage_rows(), log_text, (config.api_token,))
        return PlainTextResponse(report, headers={
            "Content-Disposition": f'attachment; filename="{i18n.t("loro-diagnostics.txt")}"'})
