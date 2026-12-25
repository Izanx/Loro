"""Applying or discarding what a conversation changed in its working copy."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import i18n, team_history, team_posts
from ..conversation_copies import Copy
from ..server_shared import BUSY_MESSAGE
from .context import ServerContext

logger = logging.getLogger("loro-api")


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

    async def note_outcome(copy: Copy, outcome: str) -> None:
        """What the owner did with the copy is what happened to its case (it never costs the answer to the owner)."""
        try:
            await asyncio.to_thread(ctx.case_bank.mark_outcome, copy.conversation_id, outcome)
        except Exception:  # noqa: BLE001
            logger.warning("The case bank could not note the outcome of a copy", exc_info=True)

    async def idle_copy(sandbox_id: str) -> Copy:
        copy = await asyncio.to_thread(copies.get, sandbox_id)
        if copy is None:
            raise HTTPException(status_code=404, detail=i18n.t("Draft not found or already resolved"))
        if slots.project_busy(copy.workdir) or copy.conversation_id in background_jobs:
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        return copy

    async def note_post(copy: Copy, applied: bool, files: list[str], reason: str = "") -> None:
        """«Bots»: what the owner did with a post's changes goes to its experience; enough applied runs in a
        folder make a proposal to let it apply there by itself (only a proposal: the owner decides)."""
        try:
            post_id = await asyncio.to_thread(ctx.team_history.post_of_copy, copy.id)
            if not post_id:
                return
            task = await asyncio.to_thread(ctx.schedules.get, post_id) or {}
            granted = team_posts.mandate(task.get("mandate"))["apply_zones"]
            found = await asyncio.to_thread(ctx.team_history.resolved, copy.id, applied, copy.in_project(files),
                                            reason, granted)
            if found and task:
                name = str(task.get("name") or "")
                await asyncio.to_thread(
                    ctx.schedule_results.add, i18n.t("More room for {}?", name),
                    i18n.t("You applied its last {} changes in {} without discarding any. You can let it apply "
                           "there by itself from its card in Bots.", team_history.STREAK, found[1]),
                    None, str(task.get("engine") or ""))
        except Exception:  # noqa: BLE001 - never costs the owner the apply or the discard
            logger.warning("The history of a post could not note what the owner did", exc_info=True)

    @app.post("/sandbox/{sandbox_id}/apply")
    async def sandbox_apply(sandbox_id: str) -> dict[str, Any]:
        """Bring what a conversation changed in its copy into the project; nothing is touched on a conflict."""
        copy = await idle_copy(sandbox_id)
        ok, message, files = await asyncio.to_thread(copies.apply, copy)
        if not ok:
            raise HTTPException(status_code=409, detail=message)
        await note_outcome(copy, "accepted")
        await note_post(copy, True, files)
        announce_resolution(copy)
        return {"applied": True, "message": message, "files": files}

    @app.post("/sandbox/{sandbox_id}/discard")
    async def sandbox_discard(sandbox_id: str, request: Request) -> dict[str, Any]:
        copy = await idle_copy(sandbox_id)
        reason = await optional_reason(request)
        files = await pending_files(copy) if ctx.corrections.enabled() else []
        await asyncio.to_thread(copies.discard, copy)
        await note_outcome(copy, "rejected")
        await note_post(copy, False, files, reason)
        announce_resolution(copy)
        # «Why?» (optional): kept to learn from, apart from the discard, which is done whatever happens to it.
        ctx.learner.corrected(kind="discarded_changes", project=copy.project, engine=copy.engine,
                              conversation_id=copy.conversation_id or None, reason=reason, files=list(files))
        return {"discarded": True}

    async def pending_files(copy: Copy) -> list[str]:
        """The files the discard throws away, to learn from; a failure here must never stop the discard."""
        try:
            return list(await asyncio.to_thread(lambda: copies.pending(copy)[1]))
        except Exception:  # noqa: BLE001 - secondary to the owner's discard
            logger.warning("The files of a discarded copy could not be read", exc_info=True)
            return []

    async def optional_reason(request: Request) -> str:
        """The owner's reason, from a body that may be absent (older clients send none)."""
        try:
            body = await request.json()
        except ValueError:
            return ""
        return str(body.get("reason") or "")[:300] if isinstance(body, dict) else ""
