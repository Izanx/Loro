"""ACP engines from the catalogue (block 12): list them, add one that is installed, remove it."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from .. import i18n
from ..acp_engines import REGISTRY_SNAPSHOT, REGISTRY_URL, AcpEngines
from .context import ServerContext

BUILT_IN = ("agy", "codex", "claude", "opencode")


def register(app: FastAPI, ctx: ServerContext, store: AcpEngines) -> None:
    def taken() -> set[str]:
        return {a.engine_id for a in ctx.adapters.list_adapters()}

    @app.get("/engines/acp")
    async def acp_catalog() -> dict[str, Any]:
        return {"agents": store.catalog(taken()), "snapshot": REGISTRY_SNAPSHOT, "registry": REGISTRY_URL}

    @app.post("/engines/acp/{agent_id}")
    async def add_acp_engine(agent_id: str) -> dict[str, Any]:
        if agent_id in taken() and agent_id not in store.added():
            raise HTTPException(status_code=409, detail=i18n.t("Another engine already uses that name."))
        try:
            adapter = store.add(agent_id)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=i18n.t(str(error))) from error
        ctx.adapters.register_adapter(adapter)
        return {"added": agent_id, "available": adapter.is_available(ctx.cfg_mgr.config)}

    @app.delete("/engines/acp/{agent_id}")
    async def remove_acp_engine(agent_id: str) -> dict[str, bool]:
        if agent_id in BUILT_IN or not store.remove(agent_id):
            raise HTTPException(status_code=404, detail=i18n.t("That agent is not in the list."))
        ctx.adapters.unregister_adapter(agent_id)
        return {"removed": True}
