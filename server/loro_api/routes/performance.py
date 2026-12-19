"""Authenticated performance diagnostics and owner-only engine stop."""

from __future__ import annotations

import asyncio
from typing import Any

import psutil
from fastapi import FastAPI, HTTPException, Request

from .. import i18n
from ..performance import EngineProcesses
from ..run_slots import RunSlots


def register(app: FastAPI, processes: EngineProcesses, slots: RunSlots) -> None:
    def owner(request: Request) -> bool:
        return (request.scope.get("loro_auth") or {}).get("scope") == "master"

    @app.get("/performance")
    async def performance(request: Request) -> dict[str, Any]:
        return processes.snapshot(owner(request), slots.busy())

    @app.post("/performance/restart-engine/{pid}")
    async def restart_engine(request: Request, pid: int, started_at: float | None = None) -> dict[str, bool]:
        if not owner(request):
            raise HTTPException(403, i18n.t("Only the owner can restart engines."))
        if slots.maintenance.locked():
            raise HTTPException(409, i18n.t("Wait for active turns to finish before restarting an engine."))
        async with slots.maintenance:
            processes.refresh()
            row = processes.roots.get(pid)
            if row is None or (started_at is not None and row.process.create_time() != started_at):
                raise HTTPException(404, i18n.t("That engine process is no longer available."))
            if slots.all() or processes.busy():
                raise HTTPException(409, i18n.t("Wait for active turns to finish before restarting an engine."))
            try:
                # psutil rechecks identity before signalling. No await between the busy check and the signal.
                children = row.process.children(recursive=True)
                row.process.terminate()
                # A Windows .cmd engine is cmd.exe plus node: ending only the root leaves the engine running.
                for child in children:
                    try:
                        child.terminate()
                    except psutil.Error:
                        pass
            except psutil.NoSuchProcess as error:
                raise HTTPException(404, i18n.t("That engine process is no longer available.")) from error
            except (psutil.Error, OSError) as error:
                raise HTTPException(409, i18n.t("The engine process did not stop.")) from error
            try:
                async with asyncio.timeout(3):
                    while row.live():
                        await asyncio.sleep(0.05)
            except psutil.NoSuchProcess:
                pass
            except (psutil.Error, OSError) as error:
                raise HTTPException(409, i18n.t("The engine process did not stop.")) from error
        return {"ok": True}
