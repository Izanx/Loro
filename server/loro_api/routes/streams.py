"""Following and stopping a turn: the chat stream, relays as they run, re-attaching after a drop, cancelling and the message queue."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from .. import i18n, turn_changes
from ..activity import TurnActivity
from ..adapters.base import set_voice_mode
from ..live_run import LiveRun
from ..run_journal import TrackedRun
from ..run_slots import RunSlot
from ..schemas import ChatRequest
from ..server_shared import BUSY_MESSAGE, RELAY_RUN_RETENTION_SECONDS, logger
from .context import ServerContext

# Events only an engine that got the message sends.
ENGINE_WORKED = frozenset({"init", "delta", "status", "permission_request", "question", "checklist", "subagent",
                           "artifact"})


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    cfg_mgr = ctx.cfg_mgr
    ensure_agent_folder = ctx.ensure_agent_folder
    get_adapter = ctx.get_adapter
    mcp_grants = ctx.mcp_grants
    prompt_queue = ctx.prompt_queue
    run_journal = ctx.run_journal
    runs = ctx.runs
    slots = ctx.slots
    task_store = ctx.task_store
    turn_copies = ctx.turn_copies
    turn_history = ctx.turn_history
    turn_knowledge = ctx.turn_knowledge
    turns = ctx.turns
    usage = ctx.usage
    _sse = runs.sse

    # Live relay runs by request_id, so clients can re-attach after losing the connection.
    relay_runs: dict[str, LiveRun] = {}
    relay_cleanup: set[asyncio.Task[None]] = set()


    @app.post("/tasks/relays/{request_id}/stream")
    async def stream_relay(request_id: str, copy: bool = False) -> StreamingResponse:
        """`copy`: the owner chose «Continue in a copy», so it goes in one even if the project is free by now (WEB-FU-01)."""
        relay = await asyncio.to_thread(task_store.get_relay, request_id)
        if relay is None:
            raise HTTPException(status_code=404, detail="Handover not found")
        if relay["state"] != "pending":
            raise HTTPException(status_code=409, detail="This handover already started")
        target = relay["target_engine"]
        adapter = get_adapter(target)
        if not adapter.is_available(cfg_mgr.config):
            raise HTTPException(status_code=400, detail="Target engine not installed")
        if not relay["target_workdir"] or not Path(relay["target_workdir"]).is_dir():
            raise HTTPException(status_code=400, detail="Target folder not found")
        async def relay_events() -> AsyncIterator[dict[str, Any]]:
            claimed = await asyncio.to_thread(task_store.claim_relay, request_id)
            if not claimed:
                yield {"type": "error", "message": i18n.translate_error("This handover already started")}
                return
            finished = False
            activity = TurnActivity()
            turn_id = uuid.uuid4().hex
            sequence = 0
            relay_tools: list[dict[str, Any]] = []
            relay_answer: list[str] = []
            relay_ctx = runs.agent_run_context()
            copy = runs.current_slot().copy
            folder = copy.workdir if copy else relay["target_workdir"]
            # In a copy, the paths the package names must lead there, not to the busy folder.
            packet = relay["approved_packet"].replace(relay["target_workdir"], folder)
            relay_grant, relay_key = await turn_knowledge.prepare(
                relay_ctx, target, None, folder, packet, turn_id,
                task_id=relay["task_id"],
                previous=(relay["source_engine"], relay["source_conversation_id"]),
                mode="auto",  # the mode the handover runs in (below)
            )
            relay_tracked = TrackedRun(run_journal, runs.current_slot().runtime, await asyncio.to_thread(
                lambda: run_journal.start(
                    engine=target, conversation_id=None, workdir=relay["target_workdir"],
                    prompt=relay["goal"] or relay["approved_packet"], kind="relay", task_id=relay["task_id"],
                )
            ))
            try:
                async for ev in turn_changes.watched(adapter.stream_prompt(
                    ctx=relay_ctx,
                    prompt=packet,
                    model=relay["target_model"],
                    mode="auto",
                    effort=relay["target_effort"],
                    workdir=folder,
                    conversation_id="",
                    file_paths=[],
                    file_suffix="",
                ), cfg_mgr.data_dir, None if copy else relay["target_workdir"]):
                    sequence += 1
                    activity.record(ev)
                    if ev["type"] == "done" and not ev.get("duration_seconds"):
                        ev = {**ev, "duration_seconds": activity.timing()["duration_seconds"]}
                    await relay_tracked.observe(ev)
                    if ev["type"] == "delta":
                        relay_answer.append(str(ev.get("text") or ""))
                    if ev["type"] == "status" and ev.get("state") == "tool":
                        relay_tools.append(ev)
                    if ev["type"] == "error":
                        ev = {**ev, **usage.describe_failure(
                            target, str(ev.get("message") or ""), relay_tools, str(relay["target_model"] or ""),
                        )}
                    if ev["type"] == "init" and ev.get("conversation_id"):
                        if relay_grant is not None:
                            relay_grant.conversation_id = str(ev["conversation_id"])
                        await asyncio.to_thread(
                            task_store.note_relay_conversation,
                            request_id, str(ev["conversation_id"]),
                        )
                    if ev["type"] == "done" and not ev.get("conversation_id"):
                        ev = {"type": "error", "message": i18n.t("The engine did not return the new conversation")}
                    if ev["type"] == "done" and ev.get("conversation_id"):
                        cid = str(ev["conversation_id"])
                        await asyncio.to_thread(task_store.complete_relay, request_id, cid)
                        finished = True
                        ev = await turn_knowledge.finish(
                            ev, target, relay["target_workdir"], relay_key, "".join(relay_answer), turn_id,
                            relay_grant,
                        )
                        try:
                            await asyncio.to_thread(
                                turn_history.save, target, cid, ev.get("response") or "", activity,
                            )
                        except (sqlite3.Error, OSError):
                            logger.warning("Could not save the handover activity.")
                    if ev["type"] == "done" and copy is not None:
                        ev = await turn_copies.with_draft(ev, copy)
                    yield {**ev, "turn_id": turn_id, "sequence": sequence,
                           "relay_request_id": request_id}
                    if ev["type"] == "init" and copy is not None:
                        if ev.get("conversation_id"):
                            await turn_copies.bind_copy(copy, str(ev["conversation_id"]), target)
                        notice = turn_copies.copy_notice(copy)
                        activity.record(notice)
                        yield {**notice, "turn_id": turn_id, "sequence": sequence, "relay_request_id": request_id}
            finally:
                if copy is not None:
                    await turn_copies.drop_unused(copy)
                mcp_grants.close(relay_grant)
                await asyncio.to_thread(relay_tracked.close)
                if not finished:
                    await asyncio.to_thread(task_store.fail_relay, request_id)

        slot = await runs.reserve_slot(project=relay["target_workdir"], engine=target, direct=False, allow_copy=True, isolate=copy)
        if slot is None:
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        run = runs.launch(slot, relay_events(), f"relevo {target}")
        relay_runs[request_id] = run

        async def forget_when_done() -> None:
            # Keep finished runs briefly so a client that reconnects late still gets the outcome.
            await run.wait_finished()
            await asyncio.sleep(RELAY_RUN_RETENTION_SECONDS)
            if relay_runs.get(request_id) is run:
                relay_runs.pop(request_id, None)

        relay_cleanup.add(asyncio.create_task(forget_when_done()))
        relay_cleanup.difference_update({t for t in relay_cleanup if t.done()})
        return StreamingResponse(_sse(run), media_type="text/event-stream")

    @app.get("/tasks/relays/{request_id}/events")
    async def follow_relay(request_id: str, after_seq: int = 0) -> StreamingResponse:
        """Re-attach to a relay after a disconnect, optionally resuming after `after_seq`."""
        run = relay_runs.get(request_id)
        if run is None:
            relay = await asyncio.to_thread(task_store.get_relay, request_id)
            if relay is None:
                raise HTTPException(status_code=404, detail="Handover not found")
            # Not live anymore: the persisted state (GET /tasks/relays/{id}) is the source of truth.
            raise HTTPException(status_code=410, detail=i18n.t("The handover is no longer running ({})", relay['state']))
        return StreamingResponse(_sse(run, after_seq=max(0, after_seq)), media_type="text/event-stream")

    @app.get("/runs/current/events")
    async def follow_current_run(after_seq: int = 0, conversation_id: str | None = None) -> StreamingResponse:
        """Re-attach to a working chat turn, resuming from `after_seq`."""
        live = await runs.followed_run(conversation_id)
        if live is None or live.finished:
            raise HTTPException(status_code=410, detail="No direct turn is running")
        return StreamingResponse(_sse(live, after_seq=max(0, after_seq)), media_type="text/event-stream")

    @app.post("/chat/stream")
    async def chat_stream_sse(req: ChatRequest) -> StreamingResponse:
        if req.workdir:  # an agent only works in an opened project (REV-061)
            await ensure_agent_folder(Path(req.workdir))
        async def event_gen() -> AsyncIterator[str]:
            # The run lives on even if this HTTP stream is dropped.
            slot = await runs.reserve_slot(engine=req.engine or "", workdir=req.workdir or "",
                                      conversation_id=req.conversation_id, mode=req.mode or "", allow_copy=True,
                                      read_only_when_busy=True)
            refusal = {}
            if slot is not None:
                prompt_queue.sent_directly(slot.project)
            else:
                refusal = await runs.refusal_of(req.engine or "", req.workdir or "", req.conversation_id, req.mode or "")
            run = runs.launch(slot, turns.stream_turn_events(
                prompt=req.prompt,
                model_override=req.model,
                mode_override=req.mode,
                effort_override=req.effort,
                workdir_override=req.workdir,
                conversation_id_override=req.conversation_id,
                image_ids=req.image_ids,
                engine_override=req.engine,
                contract_id=req.contract_id,
            ), "chat", refusal, prompt=req.prompt)
            async for ev in run.follow():
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

        return StreamingResponse(event_gen(), media_type="text/event-stream")

    # ----- Queued messages (CONV-02): kept and sent by the server -----

    async def start_queued(item: dict[str, Any], slot: RunSlot) -> LiveRun:
        try:
            # Whoever triggered the dispatch, the turn speaks as the client that queued it.
            i18n.set_language(item["language"])
            set_voice_mode(bool(item["voice_mode"]))
            return runs.launch(slot, kept_if_not_started(item, turns.stream_turn_events(
                prompt=item["prompt"],
                model_override=item["model"],
                mode_override=item["mode"],
                effort_override=item["effort"],
                workdir_override=item["workdir"],
                conversation_id_override=item["conversation_id"] or "",
                image_ids=[a["id"] for a in item["attachments"]],
                engine_override=item["engine"],
            )), "queue", prompt=item["prompt"])
        except Exception:
            slots.release(slot)  # the queue puts the message back; the project must not stay taken
            raise

    async def kept_if_not_started(
        item: dict[str, Any], events: AsyncIterator[dict[str, Any]],
    ) -> AsyncIterator[dict[str, Any]]:
        """A queued turn that fails before its engine takes the message (no `init`) left it nowhere: it goes
        back to the queue, before the turn's end pauses it, and the error says so (C-32). Anything the engine
        said or did also means it got the message: then it never goes back (it would run twice, REV10-A7)."""
        started = False
        try:
            async for event in events:
                kind = event.get("type")
                if kind in ENGINE_WORKED:
                    started = True
                elif kind == "error" and not started and not event.get("agent_role"):
                    prompt_queue.requeue(item)
                    started = True  # once is enough
                    event = {**event, "requeued": True}
                yield event
        except Exception:
            if not started:
                prompt_queue.requeue(item)
            raise

    return {"start_queued": start_queued}
