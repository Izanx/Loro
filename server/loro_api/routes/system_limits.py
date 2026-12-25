"""Settings › Security › «Limits of the system» (block 13): what the system holds, and the hosts engines may reach."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import audit, i18n, system_limits
from ..egress_proxy import DEFAULT_HOSTS, EgressProxy, normalize_host
from ..middleware import is_direct_local_scope
from .context import ServerContext

_STRENGTH = {"off": 0, "team": 1, "all": 2}


def register(app: FastAPI, ctx: ServerContext, egress: EgressProxy) -> None:
    cfg_mgr = ctx.cfg_mgr

    async def described() -> dict[str, Any]:
        status = await asyncio.to_thread(system_limits.status)
        return {**status, "allowed_hosts": list(cfg_mgr.config.allowed_hosts), "default_hosts": list(DEFAULT_HOSTS),
                "blocked": egress.recent_blocked()}

    @app.get("/security/limits")
    async def limits() -> dict[str, Any]:
        return await described()

    @app.put("/security/limits")
    async def update_limits(req: dict[str, Any], request: Request) -> dict[str, Any]:
        config = cfg_mgr.config
        patch: dict[str, Any] = {}
        weaker = False
        if "mode" in req:
            if req["mode"] not in system_limits.MODES:
                raise HTTPException(status_code=400, detail=i18n.t("Unknown value"))
            weaker |= _STRENGTH[req["mode"]] < _STRENGTH.get(config.system_limits, 1)
            patch["system_limits"] = req["mode"]
        if "network" in req:
            if not isinstance(req["network"], bool):
                raise HTTPException(status_code=400, detail=i18n.t("Unknown value"))
            weaker |= config.limit_network and not req["network"]
            patch["limit_network"] = req["network"]
        if "allow_host" in req or "remove_host" in req:
            hosts = list(config.allowed_hosts)
            added = normalize_host(str(req.get("allow_host") or ""))
            if "allow_host" in req and not added:
                raise HTTPException(status_code=400, detail=i18n.t("That is not a host name."))
            if added and added not in hosts:
                hosts.append(added)
                weaker = True
            removed = normalize_host(str(req.get("remove_host") or ""))
            hosts = [host for host in hosts if host != removed]
            patch["allowed_hosts"] = hosts
        if weaker and not is_direct_local_scope(request.scope):
            # As with the isolated copies (REV-011): lowering a protection is done from the computer itself.
            raise HTTPException(status_code=403,
                                detail=i18n.t("Loosening the system limits can only be done from the computer itself."))
        if patch:
            cfg_mgr.update(patch)
            audit.record("settings_changed", ", ".join(patch))
        return await described()
