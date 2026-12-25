"""Notes, summary and regenerated title of a conversation (54). Nothing here spends quota unless asked to."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from .. import i18n, one_shot
from ..conversation_notes import heuristic_title, local_summary, summary_request
from ..knowledge_context import strip_context
from ..schemas import ConversationAssistRequest, ConversationNotesRequest
from .context import ServerContext

HISTORY_LIMIT = 200
MODEL_TITLE_WORDS = 8


def register(app: FastAPI, ctx: ServerContext) -> None:
    adapter_for = ctx.adapter_for
    cfg_mgr = ctx.cfg_mgr
    download_registry = ctx.download_registry
    load_state = ctx.load_state
    notes = ctx.conversation_notes
    save_state = ctx.save_state
    state_lock = ctx.state_lock
    helper = getattr(ctx, "helper", None)

    async def history(safe_id: str, engine: str | None) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
        """(state, engine used, messages) of the conversation, without Loro's hidden blocks."""
        async with state_lock:
            state = load_state()
        adapter = adapter_for(state, engine)
        try:
            messages = await adapter.read_messages(cfg_mgr.config, safe_id, download_registry, HISTORY_LIMIT)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail="Could not load the conversation history.") from exc
        clean = [{**m, "text": strip_context(str(m.get("text") or ""))} for m in messages]
        if not any(m["text"].strip() for m in clean):
            raise HTTPException(status_code=400, detail="This conversation has no messages yet.")
        return state, adapter.engine_id, clean

    async def ask_model(state: dict[str, Any], engine: str, instruction: str, text: str) -> str:
        """One small read-only turn of the helper engine or else the conversation's own; "" if it cannot run that way."""
        _, model = one_shot.session_engine_model({**state, "engine": engine, "model": ""}, cfg_mgr.config)
        if helper is not None:  # the helper engine, when the owner set one and it can work now
            engine, model = await helper.pick(engine, model)
        return await one_shot.ask_without_tools(
            cfg_mgr.config, engine, model, instruction + "\n\n" + one_shot.data_block(text), timeout=60,
        )

    @app.get("/conversations/{conversation_id}/notes")
    async def read_notes(conversation_id: str) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        return {"ok": True, "id": safe_id, **await asyncio.to_thread(notes.get, safe_id)}

    @app.put("/conversations/{conversation_id}/notes")
    async def write_notes(conversation_id: str, req: ConversationNotesRequest) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        return {"ok": True, "id": safe_id,
                **await asyncio.to_thread(notes.set_notes, safe_id, req.notes, req.include_notes)}

    @app.post("/conversations/{conversation_id}/summary")
    async def summarise(
        conversation_id: str, req: ConversationAssistRequest, engine: str | None = Query(default=None),
    ) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        state, engine_id, messages = await history(safe_id, engine)
        summary, source = "", "local"
        if req.use_model:
            instruction, transcript = summary_request(messages)
            summary = (await ask_model(state, engine_id, instruction, transcript)).strip()
            source = "model"
        if not summary:
            summary, source = local_summary(messages), "local"
        return {"ok": True, "id": safe_id, **await asyncio.to_thread(notes.set_summary, safe_id, summary, source)}

    @app.post("/conversations/{conversation_id}/title/regenerate")
    async def regenerate_title(
        conversation_id: str, req: ConversationAssistRequest, engine: str | None = Query(default=None),
    ) -> dict[str, Any]:
        """The owner asked for a new name: it replaces the current one (an automatic title never replaces theirs)."""
        safe_id = Path(conversation_id).name
        state, engine_id, messages = await history(safe_id, engine)
        first_user = next((m["text"] for m in messages if m.get("role") == "user" and m["text"].strip()), "")
        title, source = "", "local"
        if req.use_model:
            instruction = i18n.t(
                "Write a name of at most {} words for this conversation, in its language. Answer only with the name.",
                MODEL_TITLE_WORDS,
            )
            _, transcript = summary_request(messages[:6])
            title = " ".join((await ask_model(state, engine_id, instruction, transcript)).split()).strip(" \"'«»")[:80]
            source = "model"
        if not title:
            title, source = heuristic_title(first_user), "local"
        if not title:
            raise HTTPException(status_code=400, detail="This conversation has no messages yet.")
        async with state_lock:
            fresh = load_state()
            titles = dict(fresh.get("custom_titles") or {})
            titles[safe_id] = title
            fresh["custom_titles"] = titles
            save_state(fresh)
        return {"ok": True, "id": safe_id, "title": title, "source": source}
