"""The artifact gallery of a project (CAP-23). Reading a file goes through `/fs/artifact`, never through here."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    artifacts = ctx.artifact_gallery
    cfg_mgr = ctx.cfg_mgr
    ensure_registered_project = ctx.ensure_registered_project
    load_state = ctx.load_state
    state_lock = ctx.state_lock

    @app.get("/artifacts")
    async def list_artifacts(workdir: str | None = Query(default=None)) -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        project = await ensure_registered_project(Path(workdir or state.get("workdir") or cfg_mgr.config.default_workdir))
        return {"ok": True, "workdir": str(project), "artifacts": await asyncio.to_thread(artifacts.listing, str(project))}

    @app.delete("/artifacts/{artifact_id}")
    async def remove_artifact(artifact_id: str) -> dict[str, Any]:
        """Off the list only: the file on the disk is never deleted."""
        entry = await asyncio.to_thread(artifacts.get, artifact_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Artifact not found")
        await ensure_registered_project(Path(entry["project"]))
        await asyncio.to_thread(artifacts.remove, artifact_id)
        return {"ok": True, "id": artifact_id}
