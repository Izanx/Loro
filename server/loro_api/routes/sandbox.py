"""Applying or discarding what a conversation changed in its working copy."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException

from .. import i18n
from ..conversation_copies import Copy
from ..server_shared import BUSY_MESSAGE
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    background_jobs = ctx.background_jobs
    board = ctx.board
    copies = ctx.copies
    publish_activity = ctx.activity.publish
    slots = ctx.slots

    def announce_resolution(copy: Copy) -> None:
        board.resolved(copy.conversation_id)
        ctx.activity.forget_count()
        publish_activity()
        ctx.prompt_queue.announce({"type": "inbox_update"})

    async def idle_copy(sandbox_id: str) -> Copy:
        copy = await asyncio.to_thread(copies.get, sandbox_id)
        if copy is None:
            raise HTTPException(status_code=404, detail=i18n.t("Draft not found or already resolved"))
        if slots.project_busy(copy.workdir) or copy.conversation_id in background_jobs:
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        return copy

    @app.post("/sandbox/{sandbox_id}/apply")
    async def sandbox_apply(sandbox_id: str) -> dict[str, Any]:
        """Bring what a conversation changed in its copy into the project; nothing is touched on a conflict."""
        copy = await idle_copy(sandbox_id)
        ok, message, files = await asyncio.to_thread(copies.apply, copy)
        if not ok:
            raise HTTPException(status_code=409, detail=message)
        announce_resolution(copy)
        return {"applied": True, "message": message, "files": files}

    @app.post("/sandbox/{sandbox_id}/discard")
    async def sandbox_discard(sandbox_id: str) -> dict[str, Any]:
        copy = await idle_copy(sandbox_id)
        await asyncio.to_thread(copies.discard, copy)
        announce_resolution(copy)
        return {"discarded": True}
