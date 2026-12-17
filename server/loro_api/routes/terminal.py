"""The remote terminal (interactive consoles, profiles and single commands) and previews of the project's app."""

from __future__ import annotations

import asyncio
import http.client
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response

from .. import i18n, preview
from ..engine_processes import read_limited
from ..engines import agy_env, process_group_kwargs, terminate_process_tree
from ..project_access import workspace_call
from ..project_actions import merged_project_actions
from ..schemas import (
    PortPreviewRequest,
    TerminalExecRequest,
    TerminalInputRequest,
    TerminalProfileRequest,
    TerminalResizeRequest,
    TerminalSessionRequest,
)
from ..terminal_workspace import supported as terminal_supported
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    load_state = ctx.load_state
    preview_ports = ctx.preview_ports
    previews = ctx.previews
    save_state = ctx.save_state
    state_lock = ctx.state_lock
    terminals = ctx.terminals
    workspace_root = ctx.workspace_root

    async def terminal_project(project: str) -> Path:
        if not cfg_mgr.config.allow_remote_terminal:
            raise HTTPException(status_code=403, detail="Turn on the remote terminal in Settings.")
        return await workspace_root(project)

    @app.post("/preview")
    async def create_preview(req: PortPreviewRequest, request: Request) -> dict[str, str]:
        root = await terminal_project(req.project)
        if req.port in {cfg_mgr.config.port, request.url.port}:
            raise HTTPException(status_code=400, detail="Choose your app's port, not Loro's.")
        if req.port in previews.DENIED_PORTS:  # FSG-25: debug and engine services of this machine are not a web app to preview
            raise HTTPException(status_code=400, detail="That port belongs to a service that cannot be previewed.")
        ticket = previews.add(req.port)
        preview_ports.add(str(root), req.port)
        return {"path": f"/preview/{ticket}/"}

    # Not under /preview/, which is open to whoever holds a ticket.
    @app.get("/preview-ports")
    async def previewed_ports(project: str) -> dict[str, list[int]]:
        return {"ports": preview_ports.of(str(await terminal_project(project)))}

    @app.get("/preview/{ticket}/{path:path}")
    async def fetch_preview(ticket: str, path: str, request: Request) -> Response:
        port = previews.port(ticket) if cfg_mgr.config.allow_remote_terminal else None
        if port is None:
            raise HTTPException(status_code=404, detail="The preview expired or was turned off.")
        try:
            code, content, headers = await asyncio.to_thread(
                preview.fetch, port, ticket, path, request.url.query,
            )
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise HTTPException(status_code=502, detail="Could not load the service on that port.") from exc
        return Response(content, status_code=code, headers=headers)

    @app.get("/terminal/profiles")
    async def terminal_profiles(project: str) -> dict[str, Any]:
        root = await terminal_project(project)
        async with state_lock:
            raw = (load_state().get("terminal_profiles") or {}).get(str(root), {})
        return {"profiles": merged_project_actions(root, raw)}

    @app.post("/terminal/profiles")
    async def save_terminal_profile(req: TerminalProfileRequest) -> dict[str, bool]:
        root = await terminal_project(req.project)
        name, command = req.name.strip(), req.command.strip()
        if not name or not command:
            raise HTTPException(status_code=400, detail="Write a name and a command.")
        async with state_lock:
            state = load_state()
            state.setdefault("terminal_profiles", {}).setdefault(str(root), {})[name] = {
                "command": command,
                "confirm": bool(req.confirm),
            }
            save_state(state)
        return {"ok": True}

    @app.delete("/terminal/profiles")
    async def delete_terminal_profile(project: str, name: str) -> dict[str, bool]:
        root = await terminal_project(project)
        async with state_lock:
            state = load_state()
            state.setdefault("terminal_profiles", {}).get(str(root), {}).pop(name, None)
            save_state(state)
        return {"ok": True}

    @app.get("/terminal/sessions")
    async def terminal_sessions(project: str) -> dict[str, Any]:
        root = await terminal_project(project)
        return {
            "supported": terminal_supported(),
            "sessions": await workspace_call(terminals.list, root),
        }

    @app.post("/terminal/sessions")
    async def terminal_start(req: TerminalSessionRequest) -> dict[str, Any]:
        root = await terminal_project(req.project)
        if not terminal_supported():
            raise HTTPException(status_code=501, detail="The interactive console needs a server with PTY support.")
        try:
            started: dict[str, Any] = await workspace_call(terminals.start, root, req.name.strip() or i18n.t("Console"))
            return started
        except ValueError as exc:  # too many consoles open
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/terminal/sessions/{session_id}")
    async def terminal_read(
        session_id: str, project: str, cursor: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        root = await terminal_project(project)
        terminal = await workspace_call(terminals.get, root, session_id)
        page: dict[str, Any] = await workspace_call(terminal.read, cursor)
        return page

    @app.post("/terminal/sessions/{session_id}/input")
    async def terminal_input(session_id: str, req: TerminalInputRequest) -> dict[str, bool]:
        root = await terminal_project(req.project)
        terminal = await workspace_call(terminals.get, root, session_id)
        at_prompt = await workspace_call(terminal.write, req.text)
        return {"ok": True, "at_prompt": at_prompt}

    @app.post("/terminal/sessions/{session_id}/resize")
    async def terminal_resize(session_id: str, req: TerminalResizeRequest) -> dict[str, bool]:
        root = await terminal_project(req.project)
        terminal = await workspace_call(terminals.get, root, session_id)
        await workspace_call(terminal.resize, req.rows, req.columns)
        return {"ok": True}

    @app.delete("/terminal/sessions/{session_id}")
    async def terminal_close(session_id: str, project: str) -> dict[str, bool]:
        root = await terminal_project(project)
        await workspace_call(terminals.close, root, session_id)
        return {"ok": True}

    @app.post("/terminal/exec")
    async def terminal_exec(req: TerminalExecRequest) -> dict[str, Any]:
        if not cfg_mgr.config.allow_remote_terminal:
            raise HTTPException(status_code=403, detail="Remote terminal is disabled in server configuration")
        cmd_str = (req.command or "").strip()
        if not cmd_str:
            raise HTTPException(status_code=400, detail="Empty command")
        async with state_lock:
            state = load_state()
        # Like the interactive consoles: only in an opened project (REV-036).
        target_dir = await terminal_project(str(req.workdir or state.get("workdir") or cfg_mgr.config.default_workdir))
        timeout_s = max(1, min(int(req.timeout or 30), 120))
        proc: asyncio.subprocess.Process | None = None
        try:
            proc = await asyncio.create_subprocess_shell(
                cmd_str,
                cwd=str(target_dir),
                env=agy_env(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **process_group_kwargs(),  # its own group, so a timeout also stops what it started
            )
            assert proc.stdout is not None and proc.stderr is not None
            out_b, err_b, _ = await asyncio.wait_for(
                asyncio.gather(read_limited(proc.stdout, 4 * 40000), read_limited(proc.stderr, 4 * 20000), proc.wait()),
                timeout=timeout_s)
            stdout = out_b.decode("utf-8", errors="replace")[:40000]
            stderr = err_b.decode("utf-8", errors="replace")[:20000]
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": stdout,
                "stderr": stderr,
                "workdir": str(target_dir),
            }
        except TimeoutError:
            if proc is not None:
                await terminate_process_tree(proc, grace_seconds=1.0)
            return {
                "ok": False,
                "returncode": -1,
                "stdout": "",
                "stderr": i18n.t("Timed out ({}s)", timeout_s),
                "workdir": str(target_dir),
            }
        except OSError as exc:
            return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc), "workdir": str(target_dir)}
        except BaseException:  # the client left (cancelled) or something broke: the command goes with it
            if proc is not None:
                await terminate_process_tree(proc, grace_seconds=1.0)
            raise
