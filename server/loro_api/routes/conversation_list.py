"""Models of an engine and the list of its conversations, with what Loro adds (titles, pins, archive, unread)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, HTTPException, Query

from .. import model_names, project_changes
from ..adapters.base import list_models_in
from ..recency import is_old, parse_time
from .context import ServerContext

MAX_PROJECTS_SUMMARIZED = 8


PROBE_FOLDER_PREFIX = "loro-prueba-"  # the folder a capability probe works in (routes/orchestrator.py)


def is_probe_conversation(conversation: dict) -> bool:
    """A capability probe leaves its conversation in the engine's own history; it is Loro's, not the owner's."""
    folder = str(conversation.get("workdir") or "").rstrip("/")
    return folder.rsplit("/", 1)[-1].startswith(PROBE_FOLDER_PREFIX)


def instant_of(conversation: dict[str, Any]) -> int:
    """Epoch seconds of a conversation's last change, comparable across engines.

    Engines write «modified» in different ways: OpenCode in UTC with an offset, Claude, Codex and
    Antigravity in naive local time. Comparing those strings mixes zones, so order by the instant.
    """
    known = conversation.get("last_used")
    if isinstance(known, int) and known > 0:
        return known
    return parse_time(conversation.get("modified") or conversation.get("updated_at"))


def newest_first(conversations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Conversations of several engines, most recently changed first (C-15)."""
    return sorted(conversations, key=instant_of, reverse=True)


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    adapter_for = ctx.adapter_for
    cfg_mgr = ctx.cfg_mgr
    copies = ctx.copies
    get_adapter = ctx.get_adapter
    load_state = ctx.load_state
    orchestrations = ctx.orchestrations
    slots = ctx.slots
    state_lock = ctx.state_lock

    @app.get("/models")
    async def models(engine: str | None = Query(default=None), workdir: str = Query(default="")) -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        adapter = adapter_for(state, engine)
        place = str(state.get("workdir") or "")
        if isinstance(workdir, str) and workdir:  # an engine lists its models in that folder, loading what the folder brings: only an opened project
            try:
                place = str(await ctx.ensure_agent_folder(Path(workdir)))
            except HTTPException:
                pass  # not one: the models of the folder already open
        try:
            parsed = await list_models_in(adapter, cfg_mgr.config, place)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc  # the engine failed, not the server (REV-039)
        # The model of another engine than the server's current one is the one it remembers for it.
        active = state["model"] if adapter.engine_id == state.get("engine") else (state.get("engine_models") or {}).get(adapter.engine_id, "")
        # Saved with an alias («opus»): the exact model it stands for today, which is the one in the list.
        active = next((str(m["id"]) for m in parsed if m.get("alias") and m["alias"] == active), active)
        return {"active_model": active, "models": parsed, "engine": adapter.engine_id}

    @app.get("/models/names")
    async def names_of_models() -> dict[str, dict[str, str]]:
        """The name each engine gave its models, by id, for what shows a model without its engine's list at hand."""
        return model_names.known()

    async def _add_changes(rows: list[dict[str, Any]]) -> None:
        """CAP-3: the project's changes on the rows that work now and on the newest row of each project."""
        wanted: dict[str, list[dict[str, Any]]] = {}
        newest: dict[str, dict[str, Any]] = {}
        for row in rows:
            folder = str(row.get("workdir") or "")
            if not folder:
                continue
            if row.get("running"):
                wanted.setdefault(folder, []).append(row)
            if folder not in newest or instant_of(row) > instant_of(newest[folder]):
                newest[folder] = row
        for folder, row in newest.items():
            if row not in wanted.setdefault(folder, []):
                wanted[folder].append(row)
        known = await asyncio.to_thread(project_changes.of_many, list(wanted)[:MAX_PROJECTS_SUMMARIZED])
        for folder, summary in known.items():
            if summary and (summary["files"] or summary["branch"]):
                for row in wanted[folder]:
                    row["changes"] = summary

    async def _list_enriched_conversations(
        limit: int, query: str = "", engine: str | None = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        async with state_lock:
            state = load_state()
        adapter = get_adapter(engine or state.get("engine"))
        custom_titles = state.get("custom_titles") or {}
        if query and adapter.capabilities.native_search:
            convs = await cast(Any, adapter).list_conversations(
                cfg_mgr.config, limit=limit, query=query, custom_titles=custom_titles
            )
        else:
            convs = await adapter.list_conversations(cfg_mgr.config, limit=limit)
        # Conversations used inside orchestrations belong to the orchestrator's own history.
        internal = await asyncio.to_thread(orchestrations.internal_conversations)
        convs = [c for c in convs if c["id"] not in internal and not is_probe_conversation(c)]
        pinned_set = set(state.get("pinned_conversations") or [])
        archived_set = set(state.get("archived_conversations") or [])
        kept_set = set(state.get("kept_conversations") or [])
        kept_notes = await asyncio.to_thread(ctx.conversation_notes.brief)
        working = {slot.conversation_id for slot in slots.all() if slot.conversation_id}
        enriched = []
        projects = await asyncio.to_thread(copies.projects_of, {str(c["workdir"]) for c in convs if c.get("workdir")})
        for c in convs:
            cid = c["id"]
            if c.get("workdir"):  # one that works in a copy belongs to its project
                c = {**c, "workdir": projects[str(c["workdir"])]}
            last_used = parse_time(c.get("modified") or c.get("updated_at"))
            enriched.append({
                **c,
                "title": custom_titles.get(cid) or c["title"],
                "pinned": cid in pinned_set,
                "last_used": last_used,
                "archived": cid in archived_set or (is_old(last_used) and cid not in kept_set and cid not in working),
                "has_notes": bool(kept_notes.get(cid, {}).get("has_notes")),
                "summary": kept_notes.get(cid, {}).get("summary") or "",
                "running": cid in working,
                "has_unread": cid in slots.unread,
            })
        enriched.sort(key=lambda x: (0 if x["pinned"] else 1))
        await _add_changes(enriched)
        return state, enriched

    @app.get("/conversations")
    async def conversations(
        limit: int = Query(default=20, ge=1, le=100), engine: str | None = Query(default=None),
    ) -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        wanted = adapter_for(state, engine).engine_id
        state, enriched = await _list_enriched_conversations(limit, engine=wanted)
        return {
            "active_conversation_id": state.get("conversation_id"),
            "engine": wanted,
            "conversations": enriched,
        }

    return {"_list_enriched_conversations": _list_enriched_conversations}
