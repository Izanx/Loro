"""Task contract routes (block 10): propose criteria, approve them, read them and remove them."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .. import one_shot, task_contract
from ..case_bank import declared_checks
from ..middleware import is_direct_local_scope
from .context import ServerContext


class ContractDraftRequest(BaseModel):
    request: str = Field(min_length=1, max_length=20_000)
    workdir: str = Field(min_length=1)
    engine: str = Field(min_length=1, max_length=64)


class ContractRequest(BaseModel):
    criteria: list[dict[str, Any]]
    workdir: str = Field(min_length=1)
    engine: str = Field(min_length=1, max_length=64)
    conversation_id: str = Field(default="", max_length=200)


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    contracts: task_contract.ContractStore = ctx.contracts
    load_state = ctx.load_state
    state_lock = ctx.state_lock

    async def checks_of(workdir: str) -> list[dict[str, str]]:
        try:
            return await asyncio.to_thread(declared_checks, Path(workdir))
        except (OSError, ValueError):
            return []

    @app.post("/contracts/draft")
    async def draft_contract(req: ContractDraftRequest) -> dict[str, Any]:
        """Criteria for the owner to edit: worded by the conversation's engine, or the project's own checks."""
        folder = await ctx.ensure_agent_folder(Path(req.workdir))
        declared = await checks_of(str(folder))
        async with state_lock:
            state = load_state()
        # Writing a contract is judging what «done» means: the conversation's own engine and model, never the helper.
        same = req.engine == str(state.get("engine") or "")
        engine, model = one_shot.session_engine_model({**state, "engine": req.engine, **({} if same else {"model": ""})},
                                                      cfg_mgr.config)
        prompt = task_contract.draft_prompt(req.request, declared, one_shot.data_block(req.request))
        reply = await one_shot.ask_without_tools(cfg_mgr.config, engine, model, prompt, timeout=90)
        found = task_contract.parse_draft(reply)
        if found:
            return {"ok": True, "criteria": found, "source": "model"}
        return {"ok": True, "criteria": task_contract.from_project(declared), "source": "project"}

    @app.post("/contracts")
    async def create_contract(req: ContractRequest, request: Request) -> dict[str, Any]:
        """The owner approved these criteria: Loro will run their commands after each turn of the task."""
        # REV10-M9: the criteria are shell commands, like the recipes of /tests: from a device they need the remote
        # terminal turned on at the computer.
        if not cfg_mgr.config.allow_remote_terminal and not is_direct_local_scope(request.scope):
            raise HTTPException(
                status_code=403, detail="Task contracts from a device need the remote terminal turned on at the computer.")
        folder = await ctx.ensure_agent_folder(Path(req.workdir))
        try:
            contract = await asyncio.to_thread(contracts.create, req.criteria, req.engine, str(folder),
                                               Path(req.conversation_id).name if req.conversation_id else "")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "contract": contract}

    @app.get("/conversations/{conversation_id}/contract")
    async def conversation_contract(conversation_id: str) -> dict[str, Any]:
        contract = await asyncio.to_thread(contracts.of_conversation, Path(conversation_id).name)
        return {"ok": True, "contract": contract,
                "shown": task_contract.labelled(contract) if contract and contract.get("results") else None}

    @app.post("/contracts/{contract_id}/cancel")
    async def cancel_contract(contract_id: str) -> dict[str, Any]:
        contract = await asyncio.to_thread(contracts.cancel, Path(contract_id).name)
        if contract is None:
            raise HTTPException(status_code=404, detail="Contract not found")
        return {"ok": True, "contract": contract}
