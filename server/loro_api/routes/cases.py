"""The case bank: how many tasks it keeps for a project, and deleting them (the owner's button)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from .. import audit, i18n
from ..knowledge_store import project_key
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    bank = ctx.case_bank

    async def project_of(project: str) -> str:
        key = await asyncio.to_thread(project_key, project)
        if not key:
            raise HTTPException(status_code=400, detail="Missing project")
        return key

    @app.get("/cases/summary")
    async def cases_summary(project: str = Query(default="")) -> dict[str, Any]:
        """What is kept for a project. Reading never creates the database."""
        return await asyncio.to_thread(bank.summary, await project_of(project))

    @app.delete("/cases")
    async def cases_delete(project: str = Query(default="")) -> dict[str, Any]:
        """Every record kept for that project, with its references in the repository. It works with the switch off too:
        turning it off deletes nothing by itself, the owner does it here."""
        key = await project_of(project)
        removed = await asyncio.to_thread(bank.delete, key)
        audit.record("cases_deleted", i18n.t("{} tasks", removed))
        return {"deleted": removed}
