"""The two WebSockets: the chat (turns, queue, permissions, re-attaching) and the interactive terminal."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from .. import i18n
from ..adapters.base import set_voice_mode
from ..engines import agy_env, process_group_kwargs, terminate_process_tree
from ..live_run import LiveRun
from ..run_slots import folder_key
from ..server_shared import logger, send_permission_decision
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    activity_message = ctx.activity.message
    cancel_chat = ctx.runs.cancel_chat
    cfg_mgr = ctx.cfg_mgr
    ensure_agent_folder = ctx.ensure_agent_folder
    every_runtime = ctx.activity.every_runtime
    followed_run = ctx.runs.followed_run
    launch = ctx.runs.launch
    load_state = ctx.load_state
    prompt_queue = ctx.prompt_queue
    refusal_of = ctx.runs.refusal_of
    reserve_slot = ctx.runs.reserve_slot
    send_ledger = ctx.send_ledger
    state_lock = ctx.state_lock
    stream_turn_events = ctx.turns.stream_turn_events
    workspace_root = ctx.workspace_root

    @app.websocket("/ws/chat")
    async def ws_chat(websocket: WebSocket) -> None:
        await websocket.accept()
        followers: set[asyncio.Task[None]] = set()  # one per turn this socket is being told about
        latest: dict[str, asyncio.Task[None]] = {}  # the last one of each project
        listener = prompt_queue.listen()

        async def follow(run: LiveRun, stream_id: str) -> None:
            """Send a turn's events, marked so the client can tell turns of different chats apart."""
            try:
                async for ev in run.follow():
                    await websocket.send_json({**ev, "stream_id": stream_id} if stream_id else ev)
            except (WebSocketDisconnect, RuntimeError):  # the socket closed under us
                pass
            except Exception as exc:
                logger.exception("Error in ws_chat stream")
                try:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                except Exception:
                    pass

        def start_following(run: LiveRun, stream_id: str, project: str) -> None:
            task = asyncio.create_task(follow(run, stream_id))
            followers.add(task)  # kept: a task nobody references can be collected mid-stream
            task.add_done_callback(followers.discard)
            latest[folder_key(project)] = task

        async def queue_updates() -> None:
            """The queue as it changes, and the turns the server starts from it."""
            try:
                while True:
                    message = await listener.get()
                    run = message.get("_run")
                    if run is None:
                        await websocket.send_json(message)
                        continue
                    item = message["item"]
                    if item["engine"] == "orchestrator":  # C-105: the clients follow it by the orchestration's events
                        await websocket.send_json({"type": "queue_started", "item": item})
                        continue
                    previous = latest.get(folder_key(item["workdir"]))
                    if previous and not previous.done():
                        await asyncio.wait([previous])  # the previous answer of that project ends first
                    await websocket.send_json({"type": "queue_started", "item": item})
                    start_following(run, item["id"], item["workdir"])
            except (WebSocketDisconnect, RuntimeError):
                pass

        listener.put_nowait(activity_message())
        queue_task = asyncio.create_task(queue_updates())

        async def run_chat(payload: dict[str, Any], send_id: str) -> None:
            # The run lives on even if this socket disconnects; the app re-attaches on reconnect.
            if payload.get("workdir"):  # an agent only works in an opened project (REV-061)
                try:
                    await ensure_agent_folder(Path(str(payload["workdir"])))
                except HTTPException as exc:
                    await websocket.send_json({"type": "error", "message": i18n.translate_error(str(exc.detail))})
                    return
            set_voice_mode(bool(payload.get("voice_mode")))  # copied into the run's tasks below
            conversation = payload.get("conversation_id")
            if conversation is None and "conversation_id" in payload:
                conversation = ""  # a new conversation, whatever another client has open
            slot = await reserve_slot(engine=str(payload.get("engine") or ""),
                                      workdir=str(payload.get("workdir") or ""), conversation_id=conversation,
                                      mode=str(payload.get("mode") or ""), allow_copy=True,
                                      read_only_when_busy=True)
            if slot is not None:
                prompt_queue.sent_directly(slot.project)
                if send_id:  # claimed only now: a refused send can be sent again
                    send_ledger.claim(send_id)
                    try:
                        await websocket.send_json({"type": "accepted", "client_message_id": send_id, "duplicate": False})
                    except Exception:  # the phone dropped right now: the run still starts, or its slot would stay taken
                        logger.info("The client left before «accepted» was sent; the run goes on")
            refusal = {} if slot is not None else await refusal_of(
                str(payload.get("engine") or ""), str(payload.get("workdir") or ""), conversation,
                str(payload.get("mode") or ""))
            run = launch(slot, stream_turn_events(
                prompt=str(payload.get("prompt") or ""),
                model_override=payload.get("model"),
                mode_override=payload.get("mode"),
                effort_override=payload.get("effort"),
                workdir_override=payload.get("workdir"),
                conversation_id_override=conversation,
                image_ids=payload.get("image_ids") or [],
                engine_override=payload.get("engine"),
                contract_id=str(payload.get("contract_id") or "")[:64],
            ), "chat", refusal, prompt=str(payload.get("prompt") or ""))
            start_following(run, send_id, slot.origin if slot else "")

        async def attach_direct_stream(after_seq: int, conversation_id: str | None) -> None:
            live = await followed_run(conversation_id)
            if live is None:
                return
            try:
                async for ev in live.follow(after_seq=after_seq):
                    await websocket.send_json(ev)
            except (WebSocketDisconnect, RuntimeError):  # the socket closed under us
                pass

        attach_task: asyncio.Task[None] | None = None
        try:
            while True:
                data = await websocket.receive_json()
                msg_type = data.get("type", "chat")
                if msg_type == "cancel":
                    await cancel_chat(str(data.get("conversation_id") or "") or None, str(data.get("workdir") or "") or None)
                elif msg_type == "attach":
                    try:
                        after_seq = max(0, int(data.get("after_seq") or 0))
                    except (TypeError, ValueError):
                        after_seq = 0
                    # One follower per socket: a second «attach» replaces the first instead of sending every event twice.
                    if attach_task is not None and not attach_task.done():
                        attach_task.cancel()
                    attach_task = asyncio.create_task(
                        attach_direct_stream(after_seq, str(data.get("conversation_id") or "") or None))
                elif msg_type == "permission_response":
                    request_id = str(data.get("request_id") or "")
                    ok = await send_permission_decision(every_runtime(), bool(data.get("approved")), request_id or None)
                    # The client waits for this before it takes the decision as given.
                    await websocket.send_json({"type": "permission_result", "request_id": request_id, "ok": ok})
                elif msg_type == "ping":
                    await websocket.send_json({"type": "pong"})
                elif msg_type == "chat":
                    prompt = str(data.get("prompt") or "").strip()
                    if not prompt:
                        await websocket.send_json({"type": "error", "message": i18n.t("Empty prompt")})
                        continue
                    send_id = str(data.get("client_message_id") or "").strip()[:64]
                    # CONV-03: the same send, sent again (after a drop), is acknowledged and not run twice.
                    if send_id and send_ledger.seen(send_id):
                        await websocket.send_json({"type": "accepted", "client_message_id": send_id, "duplicate": True})
                        continue
                    if send_id and not send_ledger.reserving(send_id):  # another socket is reserving it right now
                        await websocket.send_json({"type": "accepted", "client_message_id": send_id, "duplicate": True})
                        continue
                    try:
                        await run_chat({**data, "prompt": prompt}, send_id)
                    finally:
                        if send_id:
                            send_ledger.done_reserving(send_id)
        except WebSocketDisconnect:
            pass
        finally:
            prompt_queue.forget(listener)
            # Stop following (the runs go on): a follower of a closed socket would count as someone watching,
            # and a permission nobody can answer would never be cancelled.
            for task in (queue_task, attach_task, *followers):
                if task is not None and not task.done():
                    task.cancel()

    @app.websocket("/ws/terminal")
    async def ws_terminal(websocket: WebSocket) -> None:
        if not cfg_mgr.config.allow_remote_terminal:
            await websocket.close(code=4403, reason="Remote terminal disabled")
            return
        await websocket.accept()
        # The command runs in its own task so this loop keeps reading the client: a "cancel" is acted on at once.
        active_term_proc: asyncio.subprocess.Process | None = None
        running: asyncio.Task[None] | None = None

        async def _pump(stream: asyncio.StreamReader | None, kind: str) -> None:
            if stream is None:
                return
            while True:
                try:
                    line = await stream.readline()
                except ValueError:  # SEC-06: a line over the reader's limit (64 KiB) is dropped, not left blocking the pipe
                    line = i18n.t("[a line was too long and was left out]\n").encode()
                if not line:
                    break
                await websocket.send_json({
                    "type": kind,
                    "text": line.decode("utf-8", errors="replace"),
                })

        async def _run(proc: asyncio.subprocess.Process) -> None:
            try:
                await asyncio.gather(_pump(proc.stdout, "stdout"), _pump(proc.stderr, "stderr"))
                rc = await proc.wait()
                await websocket.send_json({"type": "done", "returncode": rc})
            except (WebSocketDisconnect, RuntimeError):  # the socket closed under us; the finally below kills it
                await terminate_process_tree(proc, grace_seconds=1.0)

        async def _start(data: dict[str, Any]) -> asyncio.subprocess.Process | None:
            """The command's process, or None after telling the client why it cannot run."""
            if not cfg_mgr.config.allow_remote_terminal:  # it can be turned off while the socket is open
                await websocket.send_json({"type": "error", "text": i18n.translate_error("Turn on the remote terminal in Settings.")})
                return None
            cmd_str = str(data.get("command") or "").strip()
            if not cmd_str:
                await websocket.send_json({"type": "error", "text": i18n.translate_error("Empty command")})
                return None
            async with state_lock:
                state = load_state()
            try:  # the same rule as /terminal/exec and the consoles: only in an opened project (REV-036)
                target_dir = await workspace_root(str(data.get("workdir") or state.get("workdir") or cfg_mgr.config.default_workdir))
            except HTTPException as exc:
                await websocket.send_json({"type": "error", "text": i18n.translate_error(str(exc.detail))})
                return None
            return await asyncio.create_subprocess_shell(
                cmd_str,
                cwd=str(target_dir),
                env=agy_env(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **process_group_kwargs(),  # its own group, so cancelling also stops what it started
            )

        try:
            while True:
                data = await websocket.receive_json()
                msg_type = data.get("type", "exec")
                if msg_type == "cancel":
                    if active_term_proc is not None:
                        await terminate_process_tree(active_term_proc, grace_seconds=1.0)
                elif msg_type == "exec":
                    if running is not None and not running.done():
                        await websocket.send_json({"type": "error", "text": i18n.translate_error("A command is already running. Wait for it or cancel it.")})
                        continue
                    active_term_proc = await _start(data)
                    if active_term_proc is not None:
                        running = asyncio.create_task(_run(active_term_proc))
        except WebSocketDisconnect:
            pass
        finally:
            if active_term_proc is not None:
                await terminate_process_tree(active_term_proc, grace_seconds=1.0)
            if running is not None and not running.done():
                running.cancel()
