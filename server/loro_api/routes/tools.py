"""What each turn is sent (context options), external MCP servers, engine updates and Loro's own MCP endpoint."""

from __future__ import annotations

import asyncio
import platform
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import __version__, app_update, engine_manifests, i18n, self_restart
from ..context_options import clean_override, resolve
from ..engine_setup import catalog_entry, resolve_engine_bin
from ..mcp_config import (
    TOOL_TITLES,
    TOOL_TITLES_EN,
    clamp_timeout,
    describe_project,
    project_root,
    write_recipes,
)
from ..mcp_server import TOOLS as MCP_TOOLS
from ..mcp_tools import ToolError, conversations_for_project, run_tool
from ..middleware import is_direct_local_scope
from ..request_body import json_object
from ..server_shared import SPEECH_LABELS, logger
from ..setup_help import repository_help, step
from ..updates import (
    DEFAULT_REPOSITORY,
    can_self_update,
    engine_status,
    github_archive_url,
    installed_version,
    is_major_jump,
    is_newer,
    latest_engine_version,
    major_blocked,
    read_releases,
    run_engine_update,
    run_server_update,
    valid_repository,
)
from .context import ServerContext

MCP_EVENTS_KEPT = 300  # per task: the log of tool calls is a trace, not an archive


def register(app: FastAPI, ctx: ServerContext) -> None:
    _current_workdir = ctx.later("_current_workdir")
    _list_enriched_conversations = ctx.later("_list_enriched_conversations")
    adapters = ctx.adapters
    team_board = ctx.team_board
    cfg_mgr = ctx.cfg_mgr
    download_registry = ctx.download_registry
    get_adapter = ctx.get_adapter
    knowledge = ctx.knowledge
    load_state = ctx.load_state
    local_speech = ctx.local_speech
    mcp_grants = ctx.mcp_grants
    orchestration_quota_remaining = ctx.usage.quota_remaining
    orchestrations = ctx.orchestrations
    read_source_messages = ctx.later("read_source_messages")
    save_state = ctx.save_state
    slots = ctx.slots
    state_lock = ctx.state_lock
    task_store = ctx.task_store

    @app.get("/context-options")
    async def get_context_options(conversation_id: str = "") -> dict[str, Any]:
        """What Loro adds to a turn: the general defaults, the conversation's own choice and what applies."""
        async with state_lock:
            state = load_state()
        own = (state.get("context_options") or {}).get(conversation_id) if conversation_id else state.get("next_context")
        return {"defaults": resolve(cfg_mgr.config.context_defaults).as_dict(),
                "own": clean_override(own),
                "effective": resolve(cfg_mgr.config.context_defaults, own).as_dict()}

    @app.put("/context-options")
    async def put_context_options(request: Request) -> dict[str, Any]:
        """scope «general» (defaults), «conversation» (needs conversation_id) or «new» (the next new conversation).
        An empty `options` clears the choice."""
        body = await json_object(request)
        scope = str(body.get("scope") or "")
        options = clean_override(body.get("options"))
        if scope == "general":
            await asyncio.to_thread(cfg_mgr.update, {"context_defaults": options})
        elif scope in ("conversation", "new"):
            cid = str(body.get("conversation_id") or "")
            if scope == "conversation" and not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", cid):
                raise HTTPException(status_code=400, detail="Invalid conversation")
            async with state_lock:
                state = load_state()
                if scope == "new":
                    state.pop("next_context", None)
                    if options:
                        state["next_context"] = options
                else:
                    stored = dict(state.get("context_options") or {})
                    stored.pop(cid, None)
                    if options:
                        stored[cid] = options
                    state["context_options"] = stored
                save_state(state)
        else:
            raise HTTPException(status_code=400, detail="Unknown scope")
        return {"ok": True}

    async def mcp_config_view() -> dict[str, Any]:
        workdir = Path(await _current_workdir())
        disabled = set(cfg_mgr.config.mcp_disabled_tools)
        return {
            "tools": [
                {"name": t["name"], "title": i18n.tr(TOOL_TITLES.get(t["name"], t["name"]), TOOL_TITLES_EN.get(t["name"], t["name"])),
                 "description": i18n.localize(t["description"]), "enabled": t["name"] not in disabled}
                for t in MCP_TOOLS
            ],
            "action_timeout": clamp_timeout(cfg_mgr.config.mcp_action_timeout),
            "project": await asyncio.to_thread(describe_project, workdir),
        }

    @app.get("/mcp/config")
    async def get_mcp_config() -> dict[str, Any]:
        return await mcp_config_view()

    @app.put("/mcp/config")
    async def put_mcp_config(request: Request) -> dict[str, Any]:
        """Tool switches, action time limit and the open project's recipes (read-only devices are blocked)."""
        body = await json_object(request)
        patch: dict[str, Any] = {}
        if isinstance(body.get("disabled_tools"), list):
            known = {t["name"] for t in MCP_TOOLS}
            patch["mcp_disabled_tools"] = [t for t in body["disabled_tools"] if t in known]
        if "action_timeout" in body:
            patch["mcp_action_timeout"] = clamp_timeout(body["action_timeout"])
        actions = body.get("actions")
        if isinstance(actions, dict) and actions:
            # REV-058: the recipes are shell commands that /tests and /lint run: only from the computer itself.
            if not is_direct_local_scope(request.scope):
                raise HTTPException(status_code=403, detail="Project recipes can only be written from the computer itself.")
            root = project_root(Path(await _current_workdir()))
            # The recipes are written in the open project: refuse if it changed since the screen was loaded.
            if str(body.get("root") or "") != str(root):
                raise HTTPException(status_code=409, detail="The open project changed; reload.")
            try:
                await asyncio.to_thread(write_recipes, root, {str(k): str(v or "") for k, v in actions.items()})
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if patch:
            cfg_mgr.update(patch)
        return await mcp_config_view()

    def update_repository() -> str:
        return cfg_mgr.config.update_repository.strip() or DEFAULT_REPOSITORY

    def queue_waiting() -> bool:
        queue = getattr(app.state, "prompt_queue", None)
        return bool(queue is not None and queue.store.items())

    async def install_server_update() -> dict[str, Any]:
        """Downloads the newest version into Loro's own environment and restarts. The caller has checked who asks."""
        repository = update_repository()
        releases, error, _ = await asyncio.to_thread(read_releases, repository)
        latest, tag = releases.get("server", ""), releases.get("server_tag", "")
        if not is_newer(latest, __version__):
            raise HTTPException(status_code=409, detail=error or "Loro is up to date.")
        url = github_archive_url(repository, tag)
        if not can_self_update() or not url:
            raise HTTPException(status_code=409, detail="This installation cannot update itself: run the installer again.")
        if slots.busy() or queue_waiting():
            raise HTTPException(status_code=409, detail="A task is running; update when it finishes.")
        if app_update.is_packaged():  # the packaged app: the zip of the release, swapped in place (`app_update`)
            # Held until this process ends: a turn started once the databases are copied would die halfway, and what it wrote
            # would be lost if the new program does not start.
            await slots.maintenance.acquire()
            program: Path | None = None
            try:
                program = await asyncio.to_thread(app_update.stage_and_swap, repository, tag, latest, cfg_mgr.data_dir / "updates",
                                                  before_swap=lambda: app_update.snapshot_databases(cfg_mgr.data_dir))
                await asyncio.to_thread(app_update.record_attempt, cfg_mgr.data_dir, latest)
            except BaseException as exc:
                if program is not None:
                    await asyncio.to_thread(app_update.undo_swap, program)
                slots.maintenance.release()
                if isinstance(exc, (app_update.UpdateError, OSError)):
                    return {"ok": False, "output": str(exc), "version": latest, "restarting": False}
                raise
            logger.info("Loro %s put in place; starting it", latest)

            def leave(placed: Path = program) -> None:
                try:
                    app_update.relaunch_and_exit(placed, cfg_mgr.data_dir)
                except Exception:  # noqa: BLE001 - it could not leave: it goes on as it was, with its own program
                    logger.exception("Loro could not restart into the new version")
                    app_update.undo_swap(placed)
                    slots.maintenance.release()
            asyncio.get_running_loop().call_later(1.5, leave)
            return {"ok": True, "output": "", "version": latest, "restarting": True}
        async with slots.maintenance:  # no agent turn may start while the code is being replaced
            ok, output = await asyncio.to_thread(run_server_update, url)
        if ok:
            logger.info("Loro %s installed; restarting", latest)
            asyncio.get_running_loop().call_later(1.5, lambda: self_restart.restart_process())
        return {"ok": ok, "output": output, "version": latest, "restarting": ok}

    async def auto_update_once() -> bool:
        """The daily check of the automatic update: it only goes ahead when the server is idle."""
        if not cfg_mgr.config.auto_update or not can_self_update() or slots.busy() or queue_waiting():
            return False
        failed = await asyncio.to_thread(app_update.failed_update, cfg_mgr.data_dir)
        if failed:  # that version did not start here: only the owner may try it again, by hand
            releases, _, _ = await asyncio.to_thread(read_releases, update_repository())
            if releases.get("server", "") == failed:
                return False
        try:
            return bool((await install_server_update())["ok"])
        except HTTPException:
            return False  # up to date, or busy again: the next round tries again

    app.state.auto_update_once = auto_update_once

    async def updates_view() -> dict[str, Any]:
        engines = await asyncio.gather(*(
            asyncio.to_thread(engine_status, engine_id, resolve_engine_bin(engine_id, cfg_mgr.config))
            for engine_id in engine_manifests.ids()
        ))
        repository = update_repository()
        releases, error, error_kind = await asyncio.to_thread(read_releases, repository)
        for engine in engines:
            info = catalog_entry(engine["id"])  # the command of this computer's system
            if not engine["available"]:
                install = info.get("install", {})
                engine["help"] = [step(install.get("explain", ""), install.get("command", ""))]
                login = info.get("login", {})
                engine["help"].append(step(login.get("explain", ""), login.get("command", "")))
        return {
            "server": {
                "version": __version__, "latest": releases.get("server", ""), "platform": platform.system(),
                "update_available": is_newer(releases.get("server", ""), __version__),
                "can_self_update": can_self_update() and bool(github_archive_url(repository, releases.get("server_tag", ""))),
                "auto_update": cfg_mgr.config.auto_update,
            },
            "app": {"latest": releases.get("app", "")},
            "repository": repository,
            "repository_error": error,
            "repository_help": repository_help(repository, error_kind, platform.system()),
            "engines": list(engines),
            "speech_available": local_speech.can_download(),
            "speech": [{**model, "name": i18n.t(SPEECH_LABELS[model["id"]])}
                       for model in await asyncio.to_thread(local_speech.updates)],
        }

    @app.get("/updates")
    async def get_updates() -> dict[str, Any]:
        return await updates_view()

    @app.put("/updates")
    async def put_updates(request: Request) -> dict[str, Any]:
        body = await json_object(request)
        patch: dict[str, Any] = {}
        if "repository" in body:
            repository = str(body.get("repository") or "").strip()
            if repository and not valid_repository(repository):
                raise HTTPException(status_code=400, detail="Use an https:// or git@server:path address.")
            patch["update_repository"] = "" if repository == DEFAULT_REPOSITORY else repository
        if "auto_update" in body:
            patch["auto_update"] = bool(body["auto_update"])
        cfg_mgr.update(patch)
        return await updates_view()

    @app.post("/updates/server")
    async def update_server() -> dict[str, Any]:
        return await install_server_update()

    @app.post("/updates/engines/{engine_id}")
    async def update_engine(engine_id: str) -> dict[str, Any]:
        if engine_id not in engine_manifests.ids():
            raise HTTPException(status_code=404, detail="Unknown engine")
        binary = resolve_engine_bin(engine_id, cfg_mgr.config)
        if not binary:
            raise HTTPException(status_code=404, detail="That engine is not installed")
        if slots.busy():
            raise HTTPException(status_code=409, detail="A task is running; update when it finishes.")
        async with slots.maintenance:  # no agent turn may start while its CLI is being replaced
            target = await asyncio.to_thread(latest_engine_version, engine_id, binary)
            installed = await asyncio.to_thread(installed_version, binary)
            if not target or not installed:  # SVR-07: without both versions the major-version check cannot say no
                raise HTTPException(status_code=409, detail="The version could not be checked. Try again later.")
            if major_blocked(engine_id, target, installed):
                raise HTTPException(status_code=409, detail="Loro has not tested that major version yet: it stays blocked.")
            ok, output = await asyncio.to_thread(run_engine_update, engine_id, binary, target, is_major_jump(target, installed))
        binary = resolve_engine_bin(engine_id, cfg_mgr.config)
        return {"ok": ok, "output": output, "engine": await asyncio.to_thread(engine_status, engine_id, binary)}

    @app.post("/mcp/call")
    async def mcp_call(request: Request) -> dict[str, Any]:
        """Called only by Loro's own MCP process; authenticated by the turn's grant token."""
        grant = mcp_grants.get(request.headers.get("x-loro-run", ""))
        if grant is None:
            raise HTTPException(status_code=403, detail="Invalid or expired turn authorisation")
        body = await json_object(request)
        tool = str(body.get("tool") or "")
        arguments = body.get("arguments")
        args: dict[str, Any] = arguments if isinstance(arguments, dict) else {}
        # Hidden is not forbidden: the turn's own list (read-only context) is enforced here, not only in `tools/list`.
        if tool in cfg_mgr.config.mcp_disabled_tools or tool in grant.disabled_tools:
            return {"text": i18n.t("This tool is turned off in Loro's MCP settings."), "is_error": True}

        async def read_messages(engine: str, cid: str) -> list[dict[str, Any]]:
            return list(await read_source_messages(engine, cid, 500))

        async def _search_convs(workdir_path: str, query: str, limit: int) -> list[dict[str, Any]]:
            adapter = get_adapter(grant.engine)
            _, convs = await _list_enriched_conversations(40, query=query, engine=adapter.engine_id)
            mine = conversations_for_project(convs, workdir_path, limit)
            if adapter.engine_id == "opencode":
                found = await adapters.opencode.search_native_conversations(cfg_mgr.config, query, mine, limit)
            else:
                found = await asyncio.to_thread(adapter.search_conversations, query, mine, limit=limit)  # SVR-12: reads whole transcripts
            return [
                {"id": c.get("id"), "title": c.get("title"), "engine": adapter.engine_id,
                 "snippet": c.get("match_snippet") or ""}
                for c in (found or mine)
            ]

        async def _server_status() -> str:
            enabled = [ad for ad in adapters.list_adapters() if ad.is_available(cfg_mgr.config)]
            engines = ", ".join(ad.engine_id for ad in enabled) or i18n.t("none")
            lines = [i18n.t("Available engines: {}", engines)]
            for ad in enabled:
                if ad.capabilities.supports_quotas:
                    rem = await orchestration_quota_remaining(ad.engine_id, "")
                    left = i18n.t("{}% left", rem) if rem is not None else i18n.t("no quota data")
                    lines.append(f"- {ad.engine_id}: {left}")
            return "\n".join(lines)

        async def _on_progress(ev: dict[str, Any]) -> None:
            if grant.live_run is not None:
                await grant.live_run.push({**ev, "turn_id": grant.turn_id})
            elif grant.on_team_progress is not None:
                grant.on_team_progress(str(ev.get("text") or ""))

        try:
            text = await run_tool(
                grant, tool, args, knowledge, read_messages, (cfg_mgr.config.api_token,),
                orchestrations=orchestrations,
                download_registry=download_registry,
                task_state=ctx.task_state,
                search_conversations=_search_convs,
                server_status=_server_status,
                on_progress=_on_progress,
                action_timeout=clamp_timeout(cfg_mgr.config.mcp_action_timeout),
                team_status=team_board.lines,
                team_talk=ctx.team_talk,
            )
            failed = False
        except ToolError as exc:
            text, failed = str(exc), True
        except (RuntimeError, ValueError, OSError):
            logger.exception("MCP tool %s failed", tool)
            text, failed = i18n.t("Loro could not complete the tool."), True
        logger.info("MCP %s desde %s (%s)", tool, grant.engine, "error" if failed else "ok")
        if grant.task_id:
            try:
                await asyncio.to_thread(
                    task_store.append_event, grant.task_id, "mcp_call",
                    {"tool": tool, "engine": grant.engine, "ok": not failed}, event_id=uuid.uuid4().hex,
                )
                await asyncio.to_thread(task_store.prune_events, grant.task_id, "mcp_call", MCP_EVENTS_KEPT)
            except (sqlite3.Error, ValueError):
                logger.warning("Could not record the MCP call in the task")
        return {"text": text, "is_error": failed}

