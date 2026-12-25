"""Searching, importing, renaming, reading and deleting conversations, the shared session and branching."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request

from .. import engine_manifests, i18n, one_shot
from ..adapters.claude import DEFAULT_MODEL as CLAUDE_DEFAULT_MODEL
from ..adapters.codex import DEFAULT_MODEL as CODEX_DEFAULT_MODEL
from ..adapters.opencode import DEFAULT_MODEL as OPENCODE_DEFAULT_MODEL
from ..branching import branch_context
from ..compressed import accepts_gzip, gzip_json
from ..config import get_temp_dir
from ..engines import (
    agy_env,
    get_desktop_conversation_meta,
    list_desktop_conversations,
    read_conversation_messages,
    strip_title_blocks,
    subprocess_kwargs,
    with_user_attachments,
)
from ..protected_paths import is_home_or_above, is_protected
from ..schemas import (
    BranchRequest,
    CompactRequest,
    ConversationMetaRequest,
    ImportConversationRequest,
    SessionUpdateRequest,
)
from ..server_shared import (
    BUSY_MESSAGE,
    UPLOAD_PREFIX,
    VALID_EFFORTS,
    VALID_MODES,
    logger,
    preferred_conversation_workdir,
)
from ..session_store import SessionStore, forget_conversation
from ..task_state import public_view as task_state_view
from ..task_state import valid_conversation_id, valid_engine_id
from ..tool_labels import label_messages
from .context import ServerContext
from .conversation_list import newest_first


def register(app: FastAPI, ctx: ServerContext) -> None:
    _list_enriched_conversations = ctx.later("_list_enriched_conversations")
    adapter_for = ctx.adapter_for
    adapters = ctx.adapters
    add_recent_workdir = ctx.add_recent_workdir
    board = ctx.board
    cfg_mgr = ctx.cfg_mgr
    copies = ctx.copies
    download_registry = ctx.download_registry
    get_adapter = ctx.get_adapter
    load_state = ctx.load_state
    prompt_queue = ctx.prompt_queue
    publish_activity = ctx.activity.publish
    remember_conversation_choice = ctx.remember_conversation_choice
    remember_engine_conversation = ctx.remember_engine_conversation
    remembered_in_project = SessionStore.remembered_in_project
    forget_remembered = SessionStore.forget_remembered
    save_state = ctx.save_state
    schedule_results = ctx.schedule_results
    session_update_lock = ctx.session_update_lock
    slots = ctx.slots
    state_lock = ctx.state_lock
    turn_history = ctx.turn_history

    @app.get("/conversations/search")
    async def search_conversations(
        q: str = Query(default=""),
        limit: int = Query(default=25, ge=1, le=100),
        all_engines: bool = Query(default=False),
        engine: str | None = Query(default=None),
    ) -> dict[str, Any]:
        async def search_engine(engine_id: str | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
            state, enriched = await _list_enriched_conversations(
                limit=max(60, limit), query=q, engine=engine_id
            )
            adapter = get_adapter(engine_id or state.get("engine"))
            if adapter.engine_id == "opencode":
                found = await adapters.opencode.search_native_conversations(
                    cfg_mgr.config, q, enriched, limit
                )
            else:
                found = await asyncio.to_thread(adapter.search_conversations, q, enriched, limit=limit)
            return state, [{**c, "engine": adapter.engine_id} for c in found]

        if not all_engines:
            state, matched = await search_engine(adapter_for(await asyncio.to_thread(load_state), engine).engine_id)
        else:
            state = await asyncio.to_thread(load_state)
            matched = []
            for engine_id in engine_manifests.ids():
                try:
                    _, found = await search_engine(engine_id)
                except Exception:  # one engine failing (not installed, locked) must not hide the others
                    logger.warning("Search failed on engine %s", engine_id, exc_info=True)
                    continue
                matched.extend(found)
            matched = newest_first(matched)[:limit]  # by instant: engines mix UTC and local times (C-15)
        return {
            "active_conversation_id": state.get("conversation_id"),
            "active_engine": state.get("engine"),
            "conversations": matched,
            "query": q,
        }

    @app.get("/conversations/desktop")
    async def desktop_conversations(limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
        try:
            convs = await asyncio.wait_for(asyncio.to_thread(list_desktop_conversations, limit), timeout=4.0)
        except TimeoutError:
            convs = []
        return {"conversations": convs}

    @app.post("/conversations/import")
    async def import_desktop_conversation(req: ImportConversationRequest) -> dict[str, Any]:
        safe_cid = Path(req.conversation_id).name
        hist = await asyncio.to_thread(read_conversation_messages, safe_cid, download_registry, 8)
        if not hist:
            raise HTTPException(status_code=404, detail="No history found in that Desktop conversation")

        meta = await asyncio.to_thread(get_desktop_conversation_meta, safe_cid)
        title = meta.get("title") or i18n.t("Imported ({})", safe_cid[:8])
        cfg = cfg_mgr.config
        async with state_lock:
            state = load_state()
        if state["engine"] != "agy":
            raise HTTPException(status_code=409, detail="Select Antigravity to import this conversation")
        workdir = meta.get("workdir") or state.get("workdir") or cfg.default_workdir
        if not Path(workdir).is_dir():
            workdir = cfg.default_workdir
        model = state.get("model") or cfg.engine("agy").default_model

        lines_ctx = []
        for m in hist:
            who = i18n.t("User") if m.get("role") == "user" else i18n.t("Assistant")
            snippet = (m.get("text") or "").strip()[:350]
            if snippet:
                lines_ctx.append(f"{who}: {snippet}")

        # The imported text is data, and agy runs in plan mode without --dangerously-skip-permissions (REV-049).
        import_prompt = (
            i18n.t("Context imported from a previous Antigravity Desktop conversation. Do not run tools or change files. Answer only: Context imported.\n\n")
            + one_shot.data_block("\n".join(lines_ctx))
        )

        if slots.busy():
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        async with slots.maintenance:
            proc = await asyncio.create_subprocess_exec(
                *one_shot.agy_read_only_command(cfg.engine("agy").bin, import_prompt, model, "45s"),
                cwd=workdir,
                env=agy_env(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **subprocess_kwargs(),
            )
            new_cid: str | None = None
            try:
                stdout = proc.stdout
                assert stdout is not None
                async def _read_until_result() -> None:
                    nonlocal new_cid
                    while True:
                        raw = await stdout.readline()
                        if not raw:
                            break
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            ev = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if ev.get("conversation_id"):
                            new_cid = ev["conversation_id"]
                        elif isinstance(ev.get("result"), dict) and ev["result"].get("conversation_id"):
                            new_cid = ev["result"]["conversation_id"]
                        if ev.get("event") == "result":
                            break

                await asyncio.wait_for(_read_until_result(), timeout=50)
            except TimeoutError:
                try:
                    proc.kill()
                except Exception:
                    pass
                raise HTTPException(status_code=504, detail="Timed out importing into agy") from None
            finally:
                if proc.returncode is None:
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=2)
                    except TimeoutError:
                        try:
                            proc.kill()
                        except Exception:
                            pass

        if not new_cid:
            err_txt = ""
            if proc.stderr is not None:
                try:
                    err_txt = (await asyncio.wait_for(proc.stderr.read(), timeout=1)).decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
            raise HTTPException(status_code=500, detail=err_txt or i18n.t("Could not create the conversation in the agy CLI"))

        async with state_lock:
            st = load_state()
            if st["engine"] != "agy":
                raise HTTPException(status_code=409, detail="The active engine changed")
            st["conversation_id"] = new_cid
            st["workdir"] = workdir
            add_recent_workdir(st, workdir)
            custom_titles = st.get("custom_titles") or {}
            custom_titles[new_cid] = title
            st["custom_titles"] = custom_titles
            save_state(st)

        return {"ok": True, "conversation_id": new_cid, "title": title, "workdir": workdir}

    @app.patch("/conversations/{conversation_id}")
    async def update_conversation_meta(conversation_id: str, req: ConversationMetaRequest) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        async with state_lock:
            state = load_state()
            custom_titles = dict(state.get("custom_titles") or {})
            pinned = list(state.get("pinned_conversations") or [])
            if req.title is not None:
                clean_title = req.title.strip()
                if clean_title:
                    custom_titles[safe_id] = clean_title
                else:
                    custom_titles.pop(safe_id, None)
            if req.pinned is not None:
                if req.pinned and safe_id not in pinned:
                    pinned.insert(0, safe_id)
                elif not req.pinned and safe_id in pinned:
                    pinned.remove(safe_id)
            archived = list(state.get("archived_conversations") or [])
            kept = list(state.get("kept_conversations") or [])
            if req.archived is not None:
                if req.archived and safe_id not in archived:
                    archived.append(safe_id)
                elif not req.archived and safe_id in archived:
                    archived.remove(safe_id)
                # One that went to the archive for being old stays out once the user takes it out.
                if req.archived and safe_id in kept:
                    kept.remove(safe_id)
                elif not req.archived and safe_id not in kept:
                    kept.append(safe_id)
            state["kept_conversations"] = kept
            state["custom_titles"] = custom_titles
            state["pinned_conversations"] = pinned
            state["archived_conversations"] = archived
            save_state(state)
        return {
            "ok": True, "id": safe_id, "title": custom_titles.get(safe_id),
            "pinned": safe_id in pinned, "archived": safe_id in archived,
        }

    @app.get("/conversations/{conversation_id}/messages")
    async def conversation_messages(
        conversation_id: str,
        limit: int = Query(default=60, ge=1, le=200),
        engine: str | None = Query(default=None),
        request: Request = None,  # type: ignore[assignment]
    ) -> Any:
        safe_id = Path(conversation_id).name
        async with state_lock:
            adapter = adapter_for(load_state(), engine)
        try:
            msgs = await adapter.read_messages(cfg_mgr.config, safe_id, download_registry, limit)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=502, detail="Could not load the conversation history."
            ) from exc
        for message in msgs:  # the name an agent proposed for the conversation was applied when it answered
            if message.get("role") == "assistant" and isinstance(message.get("text"), str):
                message["text"] = strip_title_blocks(message["text"])
        auth = (request.scope.get("loro_auth") if request is not None else None) or {}
        if auth.get("scope") != "readonly":  # a device that only looks leaves the owner's unread marks
            slots.unread.discard(safe_id)
            board.seen(safe_id)
            await asyncio.to_thread(schedule_results.dismiss_conversation, safe_id)
            publish_activity()
        try:
            await asyncio.to_thread(turn_history.enrich, adapter.engine_id, safe_id, msgs)
        except (sqlite3.Error, ValueError):
            logger.warning("Could not read the activity of conversation %s", safe_id)
        messages = label_messages(with_user_attachments(msgs, download_registry))
        # What still waits to be applied stays offered after reopening the conversation.
        copy = await asyncio.to_thread(copies.of_conversation, safe_id)
        if copy and messages and messages[-1].get("role") == "assistant":
            draft = await asyncio.to_thread(copies.offered, copy)
            if draft:
                messages[-1] = {**messages[-1], "sandbox": draft}
        # A conversation Loro started by itself to review a change: clients label it «Automatic review».
        day_after = getattr(request.app.state, "day_after", None) if request is not None else None
        label = await asyncio.to_thread(day_after.log.label_of, safe_id) if day_after is not None else ""
        # It works in a copy of the project apart (a scheduled task, a review, a turn beside another): what it changes
        # waits there to be applied. Clients say so, or answering it would take the owner there without a word.
        answer = {"conversation_id": safe_id, "messages": messages, "automatic_review": bool(label),
                  "review_label": label, "in_copy": copy is not None}
        # A long conversation with its steps weighs megabytes: compressed, a phone on mobile data opens it in seconds.
        if request is not None and accepts_gzip(request.headers.get("accept-encoding", "")):
            return await asyncio.to_thread(gzip_json, answer)
        return answer

    @app.post("/conversations/{conversation_id}/seen")
    async def mark_conversation_seen(conversation_id: str) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        slots.unread.discard(safe_id)
        board.seen(safe_id)
        await asyncio.to_thread(schedule_results.dismiss_conversation, safe_id)
        publish_activity()
        return {"ok": True}

    @app.delete("/conversations/{conversation_id}")
    async def delete_conversation(conversation_id: str, engine: str | None = Query(default=None)) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        if slots.of_conversation(safe_id):
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        async with state_lock:
            state = load_state()
        adapter = adapter_for(state, engine)
        try:
            result = await adapter.delete_conversation(cfg_mgr.config, safe_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        copy = await asyncio.to_thread(copies.of_conversation, safe_id)
        if copy:
            await asyncio.to_thread(copies.drop, copy)
        board.resolved(safe_id)
        publish_activity()
        async with state_lock:
            state = load_state()
            remembered = state.get("engine_conversations", {})
            if remembered.get(adapter.engine_id, {}).get("conversation_id") == safe_id:
                remembered.pop(adapter.engine_id)
            if state["engine"] == adapter.engine_id and state.get("conversation_id") == safe_id:
                state["conversation_id"] = None
                state["turns"] = 0
                state["total_tokens"] = 0
            forget_conversation(state, safe_id)  # title, changes, options, choices, pin and archive (REV-034)
            save_state(state)
        await asyncio.to_thread(ctx.conversation_notes.forget, safe_id)
        await asyncio.to_thread(ctx.task_state.delete_conversation, safe_id)
        await asyncio.to_thread(turn_history.forget, adapter.engine_id, safe_id)  # what its turns ran goes with it
        return result

    async def _state_target(conversation_id: str, engine: str | None) -> tuple[str, str]:
        """(engine, conversation) of a saved task state; ids that are not ids are refused before any path is made."""
        if not valid_conversation_id(conversation_id):
            raise HTTPException(status_code=400, detail="Invalid conversation")
        if engine is not None and not valid_engine_id(engine):
            raise HTTPException(status_code=400, detail="Invalid engine")
        if engine is None:
            async with state_lock:
                engine = adapter_for(load_state(), None).engine_id
        return engine, conversation_id

    @app.get("/conversations/{conversation_id}/task-state")
    async def get_task_state(conversation_id: str, engine: str | None = Query(default=None)) -> dict[str, Any]:
        """Where the agent said its task stands (for the sheet of the chip «Resumed from the saved state»)."""
        engine_id, cid = await _state_target(conversation_id, engine)
        state = await asyncio.to_thread(ctx.task_state.load, engine_id, cid)
        if state is None:
            raise HTTPException(status_code=404, detail="No saved state")
        return task_state_view(state)

    @app.delete("/conversations/{conversation_id}/task-state")
    async def forget_task_state(conversation_id: str, engine: str | None = Query(default=None)) -> dict[str, bool]:
        """«Forget this state»: the agent will not get it back."""
        engine_id, cid = await _state_target(conversation_id, engine)
        if not await asyncio.to_thread(ctx.task_state.delete, engine_id, cid):
            raise HTTPException(status_code=404, detail="No saved state")
        return {"ok": True}

    @app.post("/session")
    async def update_session(req: SessionUpdateRequest) -> dict[str, Any]:
        # Serialize selections while native CLI lookups run outside the shared state lock.
        # Working turns have their own copy of the session, so it can change under them.
        async with session_update_lock:
            result = await apply_session_update(req)
        prompt_queue.kick()
        return result

    async def owns_conversation(engine_id: str, cid: str) -> tuple[bool, str | None]:
        """(whether `cid` is a conversation of this engine, the folder it worked in when the engine keeps one).

        Every engine that can tell is asked: opening a Claude conversation as an Antigravity one used to be
        accepted and remembered, and every later switch to Antigravity opened it again, empty."""
        native = get_adapter(engine_id)
        working = slots.of_conversation(cid)
        works_here = working is not None and working.engine == engine_id
        if native.capabilities.keeps_workdir:
            folder = await native.conversation_workdir(cfg_mgr.config, cid)
            # A first turn still working may not have written its conversation yet: it is this engine's all the same.
            return folder is not None or works_here, folder
        check = getattr(native, "has_conversation", None)
        if check is None or works_here:
            return True, None
        return bool(await check(cfg_mgr.config, cid)), None

    async def apply_session_update(req: SessionUpdateRequest) -> dict[str, Any]:
        requested_engine = (req.engine or "").strip().lower()
        conversation_workdir: str | None = None
        not_its_own: str | None = None  # what the new engine would bring back, but is not one of its conversations
        if req.conversation_id and not req.new_session:
            async with state_lock:
                lookup_engine = requested_engine or load_state()["engine"]
            owned, found = await owns_conversation(lookup_engine, req.conversation_id)
            if not owned:
                raise HTTPException(status_code=404, detail="Conversation not found")
            if found is not None:
                async with state_lock:
                    conversation_workdir = copies.project_of(preferred_conversation_workdir(
                        load_state(), lookup_engine, req.conversation_id, found
                    ))
        elif requested_engine and not req.new_session:
            async with state_lock:
                before = load_state()
            if requested_engine != before["engine"]:
                project = str(Path(req.workdir).expanduser().resolve()) if req.workdir else str(before.get("workdir") or "")
                candidate = remembered_in_project(before, requested_engine, project)
                if candidate and not (await owns_conversation(requested_engine, candidate["conversation_id"]))[0]:
                    not_its_own = candidate["conversation_id"]

        async with state_lock:
            state = load_state()
            remember_engine_conversation(state)
            if req.new_session:
                state["conversation_id"] = None
                state["turns"] = 0
                state["total_tokens"] = 0
            if req.workdir is not None:
                wp = Path(req.workdir).expanduser()
                if not wp.is_dir():
                    raise HTTPException(status_code=400, detail=i18n.t("Directory not found: {}", req.workdir))
                resolved = str(wp.resolve())
                # Opening a folder makes it a project agents may work in: never credentials or the disk root.
                if is_protected(wp.resolve()):
                    raise HTTPException(status_code=403, detail="This folder holds credentials and cannot be used.")
                default = Path(cfg_mgr.config.default_workdir).expanduser().resolve()
                if is_home_or_above(wp) and wp.resolve() != default:
                    raise HTTPException(status_code=403, detail="Open a project: the home folder and disk root are not browsed.")
                state["workdir"] = resolved
                add_recent_workdir(state, resolved)
            if requested_engine:
                engine_id = requested_engine
                engine = get_adapter(engine_id)
                if engine.engine_id != engine_id:
                    raise HTTPException(status_code=400, detail="Unknown engine")
                if engine_id != state["engine"]:
                    if not engine.is_available(cfg_mgr.config):
                        raise HTTPException(status_code=400, detail="Engine not installed")
                    state["engine_models"] = {
                        **state.get("engine_models", {}), state["engine"]: state["model"]
                    }
                    settings = cfg_mgr.config.engine(engine_id)
                    model = settings.default_model or {
                        "codex": CODEX_DEFAULT_MODEL,
                        "claude": CLAUDE_DEFAULT_MODEL,
                        "opencode": OPENCODE_DEFAULT_MODEL,
                    }.get(engine_id, "")
                    if settings.default_effort:
                        state["effort"] = settings.default_effort
                    state.update(
                        engine=engine_id,
                        model=state["engine_models"].get(engine_id, model),
                        conversation_id=None, turns=0, total_tokens=0,
                    )
                    if not_its_own:
                        forget_remembered(state, engine_id, not_its_own)
                    # The project stays: the engine's last conversation here comes back, or a new one starts.
                    remembered = None if req.new_session else remembered_in_project(state, engine_id, state["workdir"])
                    if remembered:
                        state.update(remembered)
            # After the engine switch: a model sent together with a new engine belongs to that engine,
            # not to the one being left (it used to be remembered as the previous engine's model).
            if req.model is not None and req.model.strip():
                state["model"] = req.model.strip()
            if req.mode is not None and req.mode.strip() in VALID_MODES:
                state["mode"] = req.mode.strip()
            if req.effort is not None and req.effort.strip() in VALID_EFFORTS:
                state["effort"] = req.effort.strip()
            if state["engine"] == "opencode" and state["mode"] == "accept-edits":
                if req.mode and req.mode.strip() == "accept-edits":
                    raise HTTPException(status_code=400, detail=i18n.t("OpenCode supports the Auto and Plan modes."))
                state["mode"] = "plan"
            if req.safe_mode is not None:
                state["safe_mode"] = bool(req.safe_mode)
            if "conversation_id" in req.model_fields_set and not req.new_session:
                if conversation_workdir is not None:
                    state["workdir"] = conversation_workdir
                state["conversation_id"] = req.conversation_id
                # Each conversation keeps the model and effort it last used; a value sent along wins.
                chosen = (state.get("conversation_choices") or {}).get(state["engine"], {}).get(req.conversation_id or "")
                if chosen:
                    if not (req.model and req.model.strip()):
                        state["model"] = chosen["model"]
                    if not (req.effort and req.effort.strip()) and chosen.get("effort") in VALID_EFFORTS:
                        state["effort"] = chosen["effort"]
            if state.get("conversation_id") and ((req.model and req.model.strip()) or (req.effort and req.effort.strip())):
                remember_conversation_choice(state, state["engine"], state["conversation_id"],
                                             state["model"], str(state.get("effort") or ""))
            save_state(state)
        return {"session": state}

    @app.post("/session/compact")
    async def compact_session(req: CompactRequest | None = None) -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        cid = (req.conversation_id if req else None) or state.get("conversation_id")
        if cid and slots.of_conversation(cid):
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        adapter = adapter_for(state, req.engine if req else None)
        try:
            return await adapter.compact_conversation(cfg_mgr.config, cid)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/conversations/branch")
    async def branch_conversation(req: BranchRequest) -> dict[str, Any]:
        """The history up to a message, ready to be attached to a new conversation."""
        text = branch_context([(m.role, m.text) for m in req.messages], (cfg_mgr.config.api_token,))
        file_id = f"{uuid.uuid4().hex}.md"
        dest = get_temp_dir() / f"{UPLOAD_PREFIX}{file_id}"
        await asyncio.to_thread(dest.write_text, text, encoding="utf-8")
        download_registry[file_id] = dest
        return {"id": file_id, "filename": i18n.t("branched-conversation.md"), "path": str(dest),
                "is_image": False, "url": f"/files/{file_id}"}
