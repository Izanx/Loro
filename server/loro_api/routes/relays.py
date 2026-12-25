"""Handing a task over to another engine: the reviewed package, the relay record and its state."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from .. import engine_manifests, i18n, project_secrets
from ..adapters.claude import DEFAULT_MODEL as CLAUDE_DEFAULT_MODEL
from ..adapters.codex import DEFAULT_MODEL as CODEX_DEFAULT_MODEL
from ..adapters.opencode import DEFAULT_MODEL as OPENCODE_DEFAULT_MODEL
from ..handoff import build_handoff_package, redact_secrets
from ..schemas import HandoffPreviewRequest, RelayPrepareRequest
from ..server_shared import VALID_EFFORTS
from ..task_state import render as render_state
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    cfg_mgr = ctx.cfg_mgr
    ensure_agent_folder = ctx.ensure_agent_folder
    download_registry = ctx.download_registry
    get_adapter = ctx.get_adapter
    metrics = ctx.metrics
    orchestrations = ctx.orchestrations
    patch_adapter = ctx.patch_adapter
    task_store = ctx.task_store
    task_state = ctx.task_state

    RELAY_SOURCES = {*engine_manifests.ids(), "orchestrator"}  # an orchestration can be continued elsewhere too

    async def read_source_messages(engine: str, cid: str, limit: int) -> list[dict[str, Any]]:
        """Messages of a relay source: an engine conversation or an orchestration's own history."""
        if engine == "orchestrator":
            rows = await asyncio.to_thread(orchestrations.messages, cid)
            out = [{"role": "user" if m["role"] == "user" else "assistant",
                    "text": (f"{i18n.t('[Executor report]')} {m['text']}" if m["role"] == "report" else m["text"])}
                   for m in rows if m["role"] in {"user", "principal", "report"}]
            return out[-limit:]
        return await get_adapter(engine).read_messages(cfg_mgr.config, cid, download_registry, limit)

    @app.post("/tasks/handoff-preview")
    async def handoff_preview(req: HandoffPreviewRequest) -> dict[str, Any]:
        """Prepare a redacted preview; this endpoint never creates a task or sends a turn."""
        engine = req.engine.strip().lower()
        cid = req.conversation_id.strip()
        if engine not in RELAY_SOURCES or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", cid) or cid in {".", ".."}:
            raise HTTPException(status_code=400, detail="Invalid source engine or conversation")
        try:
            messages = await read_source_messages(engine, cid, 500)
        except (RuntimeError, ValueError, OSError) as exc:
            raise HTTPException(status_code=502, detail="Could not read the source conversation") from exc
        if not messages:
            raise HTTPException(status_code=404, detail="Source conversation not found")

        task = await asyncio.to_thread(task_store.task_for_conversation, engine, cid)
        users = [str(m.get("text") or "") for m in messages if m.get("role") == "user"]
        assistants = [str(m.get("text") or "") for m in messages if m.get("role") == "assistant"]
        goal = (req.goal or (task or {}).get("goal") or (users[0] if users else "")).strip()
        if not goal:
            raise HTTPException(status_code=400, detail="State the goal of the task")

        attributed_files: list[str] = []
        warnings: list[str] = []
        source_patch_adapter = patch_adapter(engine)
        if source_patch_adapter is not None:
            try:
                patches = await source_patch_adapter.read_session_patches(cfg_mgr.config, cid)
                attributed_files = [str(row["display_path"]) for row in
                                    patches.review(set(), set(), None)["files"]]
            except (RuntimeError, ValueError, OSError):
                warnings.append(i18n.t("Could not read the changes attributed to this session."))
        if task is None and req.goal is None:
            warnings.append(i18n.t("The goal was inferred from the history; check it before continuing."))

        saved = await asyncio.to_thread(task_state.load, engine, cid) if task_state.enabled() else None
        packet = build_handoff_package(
            goal=goal,
            source_engine=engine,
            source_conversation_id=cid,
            user_messages=users[1:] if users else [],
            assistant_messages=assistants[-4:],
            attributed_files=attributed_files,
            task_state=render_state(saved) if saved and not saved.get("finished") else "",
            known_secrets=project_secrets.known_with(cfg_mgr.config.api_token),
            max_chars=req.max_chars,
        )
        return {
            "task_id": (task or {}).get("id"),
            "goal": goal,
            "goal_source": "provided" if req.goal else "task" if task else "inferred",
            "packet": packet.text,
            "redacted_count": packet.redacted_count,
            "omitted_user_messages": packet.omitted_user_messages,
            "omitted_assistant_messages": packet.omitted_assistant_messages,
            "requires_review": packet.requires_review or bool(warnings),
            "warnings": warnings,
        }

    @app.post("/tasks/relays")
    async def prepare_relay(req: RelayPrepareRequest) -> dict[str, Any]:
        """Persist a reviewed handoff; execution is a separate, idempotent step."""
        source = req.source_engine.strip().lower()
        target = req.target_engine.strip().lower()
        cid = req.source_conversation_id.strip()
        if source not in RELAY_SOURCES or target not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid source or target engine")
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", cid) or cid in {".", ".."}:
            raise HTTPException(status_code=400, detail="Invalid source conversation")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", req.request_id):
            raise HTTPException(status_code=400, detail="Invalid handover id")
        if req.target_effort is not None and req.target_effort not in VALID_EFFORTS:
            raise HTTPException(status_code=400, detail="Invalid effort")
        title, goal = req.title.strip(), req.goal.strip()
        if not title or not goal or not req.approved_packet.strip():
            raise HTTPException(status_code=400, detail="Title, goal and package are required")
        existing = await asyncio.to_thread(task_store.get_relay, req.request_id)
        if existing is None and not get_adapter(target).is_available(cfg_mgr.config):
            raise HTTPException(status_code=400, detail="Target engine not installed")
        clean, count = redact_secrets(
            req.approved_packet, known_secrets=project_secrets.known_with(cfg_mgr.config.api_token)
        )
        if count:
            raise HTTPException(
                status_code=409,
                detail="The package holds sensitive data; generate and review a new preview",
            )
        _, metadata_secret_count = redact_secrets(
            title + "\n" + goal, known_secrets=project_secrets.known_with(cfg_mgr.config.api_token)
        )
        if metadata_secret_count:
            raise HTTPException(status_code=409, detail="The title or goal holds sensitive data")
        path = Path(req.target_workdir).expanduser()
        if existing is None and not path.is_dir():
            raise HTTPException(status_code=400, detail="Target folder not found")
        # The relay launches an agent there: only an opened project, like any other turn (REV-041).
        workdir = str(await ensure_agent_folder(path))
        default_model = cfg_mgr.config.engine(target).default_model or {
            "codex": CODEX_DEFAULT_MODEL,
            "claude": CLAUDE_DEFAULT_MODEL,
            "opencode": OPENCODE_DEFAULT_MODEL,
        }.get(target, "")
        selected_model = (req.target_model or (existing or {}).get("target_model")
                          or default_model).strip()
        if not selected_model:
            raise HTTPException(status_code=400, detail="Target model unavailable")
        selected_effort = (req.target_effort or (existing or {}).get("target_effort")
                           or cfg_mgr.config.engine(target).default_effort or "medium")
        if existing is None:
            try:
                messages = await read_source_messages(source, cid, 1)
            except (RuntimeError, ValueError, OSError) as exc:
                raise HTTPException(
                    status_code=502, detail="Could not check the source conversation"
                ) from exc
            if not messages:
                raise HTTPException(status_code=404, detail="Source conversation not found")
            task = await asyncio.to_thread(
                task_store.ensure_task_for_conversation,
                source, cid, title, goal,
                scope="project", project=workdir,
            )
        else:
            task = {"id": existing["task_id"]}
        try:
            relay = await asyncio.to_thread(
                task_store.begin_relay,
                req.request_id, task["id"], source, cid, target,
                approved_packet=clean, target_model=selected_model,
                target_effort=selected_effort, target_workdir=workdir,
                title=title, goal=goal,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if existing is None:
            metrics.record("relevo", target, f"desde {source}")
        return {
            "request_id": relay["request_id"], "task_id": relay["task_id"],
            "state": relay["state"], "target_engine": relay["target_engine"],
            "target_conversation_id": relay["target_conversation_id"],
        }

    @app.get("/tasks/relays/{request_id}")
    async def relay_status(request_id: str) -> dict[str, Any]:
        relay = await asyncio.to_thread(task_store.get_relay, request_id)
        if relay is None:
            raise HTTPException(status_code=404, detail="Handover not found")
        return {
            "request_id": relay["request_id"], "task_id": relay["task_id"],
            "state": relay["state"], "target_engine": relay["target_engine"],
            "target_conversation_id": relay["target_conversation_id"],
        }

    return {"RELAY_SOURCES": RELAY_SOURCES, "read_source_messages": read_source_messages}
