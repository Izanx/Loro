"""Slash commands, saved prompts, collective memory, skills and the usage metrics."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request

from .. import audit, commands, external_mcp, i18n, mcp_discovery, skill_discovery
from ..knowledge_stale import head_commit
from ..knowledge_store import CATEGORIES, KnowledgeError
from ..middleware import is_direct_local_scope
from ..prompt_store import PromptError
from ..request_body import json_object
from ..schemas import (
    KnowledgeImportRequest,
    McpCandidate,
    McpEnableRequest,
    McpInstallRequest,
    McpKeysRequest,
    MemoryCreateRequest,
    MemoryUpdateRequest,
    SkillCandidate,
    SkillInstallRequest,
    SkillProposalRequest,
    SkillProposalUpdate,
    SkillSourceRequest,
    SkillToggleRequest,
)
from ..server_shared import logger
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> dict[str, Any]:
    cfg_mgr = ctx.cfg_mgr
    ensure_registered_project = ctx.ensure_registered_project
    knowledge = ctx.knowledge
    knowledge_store = ctx.knowledge_store
    load_state = ctx.load_state
    metrics = ctx.metrics
    prompt_store = ctx.prompt_store
    save_state = ctx.save_state
    state_lock = ctx.state_lock

    # ----- Knowledge: collective memory and skills (design doc, section 4) -----

    def skill_fetch(url: str) -> str:
        return skill_discovery.default_fetch(url)  # looked up on each call, so tests can replace it

    def _knowledge_error(exc: KnowledgeError) -> HTTPException:
        return HTTPException(status_code=400, detail=str(exc))

    def _existing_or_default(project: str) -> str:
        """C-79: a folder that is gone (the copy of an old task, a deleted project) lists nothing; the
        default project does. Only the Knowledge reads use it (they return the folder they resolved, so the
        client writes where it reads); writes, prompts, commands and tools keep the folder as it is, and
        the saved state is left as it is."""
        try:
            if Path(project).expanduser().is_dir():
                return project
        except (OSError, ValueError):
            pass
        return cfg_mgr.config.default_workdir

    async def _current_workdir() -> str:
        async with state_lock:
            return str(load_state().get("workdir") or cfg_mgr.config.default_workdir)

    async def _knowledge_read_project(project: str | None) -> str:
        """The project a Knowledge read lists: the one asked for (or the session's), or the default if gone."""
        return await asyncio.to_thread(_existing_or_default, project or await _current_workdir())

    @app.get("/commands")
    async def get_commands(engine: str | None = None, project: str | None = None) -> dict[str, Any]:
        async with state_lock:
            st = load_state()
            eng = (engine or str(st.get("engine") or "agy")).strip().lower()
            proj = project if project is not None else str(st.get("workdir") or cfg_mgr.config.default_workdir)
        prompts = await asyncio.to_thread(prompt_store.list, project=proj)
        return {"engine": eng, "commands": commands.list_commands_for_engine(eng, prompts)}

    local_commands: set[asyncio.Task[dict[str, Any]]] = set()

    @app.post("/commands/cancel")
    async def cancel_slash_commands() -> dict[str, Any]:
        running = [task for task in local_commands if not task.done()]
        for task in running:
            task.cancel()  # the shell and everything it started are killed
        return {"cancelled": len(running)}

    @app.post("/commands/run")
    async def run_slash_command(request: Request) -> dict[str, Any]:
        req = await json_object(request)
        raw_cmd = str(req.get("command") or "").strip()
        if not raw_cmd:
            raise HTTPException(status_code=400, detail="Empty command")
        async with state_lock:
            st = load_state()
            eng = str(req.get("engine") or st.get("engine") or "agy").strip().lower()
            workdir = str(req.get("workdir") or st.get("workdir") or cfg_mgr.config.default_workdir)
            profiles = st.get("terminal_profiles") or {}
            project = str(Path(workdir).expanduser().resolve())
            saved = profiles.get(project)
            trusted = dict((st.get("trusted_recipes") or {}).get(project) or {})
        # REV-045: /tests and /lint run shell recipes: from a device they need the remote terminal turned on.
        if raw_cmd.split()[0].lower() in ("/tests", "/lint", "/run") and not cfg_mgr.config.allow_remote_terminal \
                and not is_direct_local_scope(request.scope):
            raise HTTPException(
                status_code=403, detail="Running tests and lint from a device needs the remote terminal turned on at the computer.")
        if raw_cmd.split()[0].lower() in ("/estado", "/tests", "/lint", "/run"):
            await ensure_registered_project(Path(workdir))
        task = asyncio.create_task(
            commands.execute_local_command(raw_cmd, eng, workdir, cfg_mgr.config, saved, trusted)
        )
        local_commands.add(task)
        try:
            await asyncio.wait([task])
        finally:
            local_commands.discard(task)
            task.cancel()  # no-op when finished; if the request itself is dropped, the command goes with it
        if task.cancelled():
            return {"handled": True, "kind": "local", "title": i18n.t("Cancelled"), "text": i18n.t("Command cancelled.")}
        result = task.result()
        shown = result.pop("trust", None)
        if shown:
            async with state_lock:
                st = load_state()
                known = st.get("trusted_recipes") or {}
                known[project] = {**(known.get(project) or {}), **shown}
                st["trusted_recipes"] = known
                save_state(st)
        return result

    @app.get("/prompts")
    async def list_prompts(project: str | None = None) -> dict[str, Any]:
        proj = project if project is not None else await _current_workdir()
        items = await asyncio.to_thread(prompt_store.list, project=proj)
        return {"prompts": items, "project": proj}

    @app.post("/prompts")
    async def create_prompt(request: Request) -> dict[str, Any]:
        req = await json_object(request)
        try:
            item = await asyncio.to_thread(
                prompt_store.create,
                str(req.get("title") or ""),
                str(req.get("content") or ""),
                str(req.get("project") or ""),
            )
        except PromptError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"prompt": item}

    @app.put("/prompts/{prompt_id}")
    async def update_prompt(prompt_id: str, request: Request) -> dict[str, Any]:
        req = await json_object(request)
        proj = str(req["project"]) if "project" in req and req["project"] is not None else None
        try:
            item = await asyncio.to_thread(
                prompt_store.update,
                prompt_id,
                str(req.get("title") or ""),
                str(req.get("content") or ""),
                proj,
            )
        except PromptError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if item is None:
            raise HTTPException(status_code=404, detail="Prompt not found")
        return {"prompt": item}

    @app.delete("/prompts/{prompt_id}")
    async def delete_prompt(prompt_id: str) -> dict[str, Any]:
        deleted = await asyncio.to_thread(prompt_store.delete, prompt_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Prompt not found")
        return {"ok": True}

    @app.get("/knowledge")
    async def knowledge_overview(project: str | None = None) -> dict[str, Any]:
        project = await _knowledge_read_project(project)
        entries = await asyncio.to_thread(knowledge_store.entries, project=project)
        skills = await asyncio.to_thread(knowledge.skills, project)
        active = [e for e in entries if e["status"] == "active"]
        outdated = await asyncio.to_thread(knowledge.stale, active, project)  # one Git question per distinct commit
        return {
            "project": project,
            "categories": list(CATEGORIES),
            "memories": [{**e, "stale": e["id"] in outdated, "stale_paths": outdated.get(e["id"], [])} for e in active],
            "proposals": await _with_origin([{**e, "stale": False, "stale_paths": []} for e in entries if e["status"] == "pending"]),
            "skills": [s.as_dict() for s in skills],
            "skill_proposals": await asyncio.to_thread(knowledge_store.skill_proposals, project),
            "skill_sources": await asyncio.to_thread(knowledge_store.skill_sources),
            "memory_budget": await asyncio.to_thread(knowledge.memory_budget, project),
        }

    async def _with_origin(proposals: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A rule Loro proposed from the owner's corrections carries the reasons it came from («From your corrections»)."""
        learned = [p["id"] for p in proposals if p.get("origin") == "learned"]
        if not learned:
            return proposals
        try:
            origin = await asyncio.to_thread(ctx.corrections.origin_of, learned)
        except Exception:  # noqa: BLE001 - the list of proposals must show even if the corrections cannot be read
            logger.warning("The origin of the learned proposals could not be read", exc_info=True)
            origin = {}
        return [{**p, "learned_from": origin.get(p["id"], [])} if p.get("origin") == "learned" else p for p in proposals]

    async def _checked_project(project: str | None) -> str | None:
        """A project named by the client must be one the owner opened: skills written into any other folder would end
        up in the context of the agents that work there (ORC-11)."""
        if not project:
            return None
        return str(await ensure_registered_project(Path(project)))

    @app.get("/knowledge/export")
    async def export_knowledge(project: str | None = None) -> dict[str, Any]:
        """Memories and skills of a project (and the general ones) as one file, with secrets blanked."""
        project = project or await _current_workdir()
        return await asyncio.to_thread(knowledge.export, project)

    @app.post("/knowledge/import")
    async def import_knowledge(req: KnowledgeImportRequest) -> dict[str, int]:
        project = await _checked_project(req.project) or await _current_workdir()
        return await asyncio.to_thread(knowledge.import_file, req.memories, req.skills, project)

    @app.post("/knowledge/memories")
    async def create_memory(req: MemoryCreateRequest) -> dict[str, Any]:
        project = await _checked_project(req.project) or (await _current_workdir() if req.scope == "project" else None)
        if not req.force:
            similar = await asyncio.to_thread(knowledge_store.similar, req.text, project=project)
            if similar:
                # The client offers to update the existing one instead of creating a duplicate.
                return {"created": False, "similar": similar[:3]}
        try:
            entry = await asyncio.to_thread(
                lambda: knowledge_store.add(
                    req.text, scope=req.scope, project=project, category=req.category, title=req.title,
                )
            )
        except KnowledgeError as exc:
            raise _knowledge_error(exc) from exc
        return {"created": True, "entry": entry}

    @app.patch("/knowledge/memories/{entry_id}")
    async def update_memory(entry_id: str, req: MemoryUpdateRequest) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(lambda: knowledge_store.update(entry_id, **req.model_dump()))
        except KnowledgeError as exc:
            raise _knowledge_error(exc) from exc

    @app.post("/knowledge/memories/{entry_id}/approve")
    async def approve_memory(entry_id: str, req: MemoryUpdateRequest | None = None) -> dict[str, Any]:
        changes = {k: v for k, v in (req.model_dump() if req else {}).items() if v is not None}
        keep_both = bool(changes.pop("keep_both", False))
        try:
            approved = await asyncio.to_thread(lambda: knowledge_store.approve(entry_id, keep_both=keep_both, **changes))
        except KnowledgeError as exc:
            raise _knowledge_error(exc) from exc
        metrics.record("memoria_aprobada", "", i18n.t("keep both") if keep_both else "")
        return approved

    @app.post("/knowledge/memories/{entry_id}/confirm")
    async def confirm_memory(entry_id: str) -> dict[str, Any]:
        """«Still valid»: the memory is compared with the project as it is now, not as it was when it was written."""
        entry = await asyncio.to_thread(knowledge_store.get, entry_id)
        if entry is None or entry["status"] == "discarded":
            raise HTTPException(status_code=404, detail=i18n.t("The memory does not exist."))
        if entry["scope"] != "project" or not entry["project"]:
            raise HTTPException(status_code=409, detail=i18n.t("Only a project memory can be confirmed."))
        commit = await asyncio.to_thread(head_commit, Path(entry["project"]))
        confirmed = await asyncio.to_thread(knowledge_store.confirm, entry_id, commit)
        return {**confirmed, "stale": False, "stale_paths": []}

    @app.delete("/knowledge/memories/{entry_id}")
    async def discard_memory(entry_id: str) -> dict[str, bool]:
        entry = await asyncio.to_thread(knowledge_store.get, entry_id)
        try:
            await asyncio.to_thread(knowledge_store.discard, entry_id)
        except KnowledgeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if entry and entry["status"] == "pending":
            metrics.record("memoria_descartada", str(entry.get("source_engine") or ""))
        return {"ok": True}

    @app.get("/metrics")
    async def metrics_summary(days: int = Query(default=30, ge=1, le=365)) -> dict[str, Any]:
        """Counts of relays, quota rejections, delegations and proposals (no content is stored)."""
        summary: dict[str, Any] = await asyncio.to_thread(metrics.summary, days)
        return summary

    @app.get("/knowledge/discover")
    async def discover_skills(q: str = Query(min_length=2, max_length=100)) -> dict[str, Any]:
        """Skills made by others, from several public sources at once (C-99). Nothing is installed."""
        try:
            return await asyncio.to_thread(skill_discovery.search, q, skill_fetch)
        except skill_discovery.DiscoveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/knowledge/discover/detail")
    async def discover_detail(req: SkillCandidate) -> dict[str, Any]:
        """The whole SKILL.md of a result with what it does to the computer, read from its text."""
        try:
            return await asyncio.to_thread(skill_discovery.detail, req.model_dump(), skill_fetch)
        except skill_discovery.DiscoveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/knowledge/mcp/discover")
    async def discover_mcp(q: str = Query(min_length=2, max_length=100)) -> dict[str, Any]:
        """MCP servers from the official registry (C-100). Read only: Loro installs and runs nothing."""
        try:
            return await asyncio.to_thread(mcp_discovery.search, q, skill_fetch)
        except skill_discovery.DiscoveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/knowledge/mcp/detail")
    async def discover_mcp_detail(req: McpCandidate) -> dict[str, Any]:
        """The card of one server: what it runs, which keys it asks for and the health of its repository."""
        try:
            return await asyncio.to_thread(mcp_discovery.detail, req.model_dump(), skill_fetch)
        except skill_discovery.DiscoveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _external_store() -> external_mcp.ExternalMcpStore:
        store: external_mcp.ExternalMcpStore = ctx.mcp_grants.external
        return store

    def _may_install(request: Request) -> None:
        """A server of others runs code on this computer: from a device it needs the same switch as the remote terminal."""
        if not (is_direct_local_scope(request.scope) or cfg_mgr.config.allow_remote_terminal):
            raise HTTPException(
                status_code=403,
                detail=i18n.t("Installing MCP servers from a device needs the remote terminal turned on at the computer."))

    def _external_error(exc: Exception) -> HTTPException:
        return HTTPException(status_code=400, detail=str(exc))

    @app.get("/knowledge/mcp/installed")
    async def installed_mcp() -> dict[str, Any]:
        """The servers of others installed in Loro, with which keys are filled in (never their values)."""
        return {"items": await asyncio.to_thread(_external_store().listing)}

    @app.post("/knowledge/mcp/install")
    async def install_mcp(req: McpInstallRequest, request: Request) -> dict[str, Any]:
        """Install a registry server **switched off**. It runs code on this computer, so the owner must confirm; the keys go
        to a private file. Only the owner's own computer or a device with full control may do it."""
        _may_install(request)
        try:
            entry = await asyncio.to_thread(mcp_discovery.fetch_server, req.ref, skill_fetch)
            item = await asyncio.to_thread(
                _external_store().install, entry.get("server") or {}, req.values,
                package_index=req.package, remote_index=req.remote, confirmed=req.confirmed)
        except (skill_discovery.DiscoveryError, external_mcp.ExternalMcpError) as exc:
            raise _external_error(exc) from exc
        audit.record("mcp_install", item["name"], request.client.host if request.client else "")
        return item

    @app.post("/knowledge/mcp/{server_id}/enable")
    async def enable_mcp(server_id: str, req: McpEnableRequest, request: Request) -> dict[str, Any]:
        """Switch a server on or off for one project or for all of them."""
        _may_install(request)
        project = None if req.everywhere else (await _checked_project(req.project) or await _current_workdir())
        try:
            await asyncio.to_thread(_external_store().set_enabled, server_id, on=req.on, folder=project, everywhere=req.everywhere)
        except external_mcp.ExternalMcpError as exc:
            raise _external_error(exc) from exc
        audit.record("mcp_enable" if req.on else "mcp_disable", server_id, request.client.host if request.client else "")
        return {"items": await asyncio.to_thread(_external_store().listing)}

    @app.post("/knowledge/mcp/{server_id}/keys")
    async def mcp_keys(server_id: str, req: McpKeysRequest, request: Request) -> dict[str, Any]:
        _may_install(request)
        try:
            await asyncio.to_thread(_external_store().set_keys, server_id, req.values)
        except external_mcp.ExternalMcpError as exc:
            raise _external_error(exc) from exc
        return {"items": await asyncio.to_thread(_external_store().listing)}

    @app.delete("/knowledge/mcp/{server_id}")
    async def remove_mcp(server_id: str, request: Request) -> dict[str, Any]:
        _may_install(request)
        try:
            await asyncio.to_thread(_external_store().remove, server_id)
        except external_mcp.ExternalMcpError as exc:
            raise _external_error(exc) from exc
        audit.record("mcp_remove", server_id, request.client.host if request.client else "")
        return {"items": await asyncio.to_thread(_external_store().listing)}

    @app.post("/knowledge/discover/install")
    async def discover_install(req: SkillInstallRequest) -> dict[str, Any]:
        """Download the skill again from its source and leave it as a proposal: the owner approves it afterwards."""
        project = await _checked_project(req.project) or (await _current_workdir() if req.scope == "project" else None)
        try:
            found = await asyncio.to_thread(skill_discovery.detail, req.model_dump(), skill_fetch)
            meta = skill_discovery.install_proposal(req.model_dump(), found["content"])
            return await asyncio.to_thread(
                lambda: knowledge_store.propose_skill(
                    name=meta["name"], description=meta["description"], content=found["content"], scope=req.scope,
                    project=project, origin=meta["origin"],
                )
            )
        except skill_discovery.DiscoveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KnowledgeError as exc:
            raise _knowledge_error(exc) from exc

    @app.post("/knowledge/skill-proposals")
    async def propose_skill(req: SkillProposalRequest) -> dict[str, Any]:
        """The user turns a memory (or anything) into a skill draft to review before creating it."""
        project = await _checked_project(req.project) or (await _current_workdir() if req.scope == "project" else None)
        try:
            return await asyncio.to_thread(
                lambda: knowledge_store.propose_skill(
                    name=req.name, description=req.description, content=req.content, scope=req.scope,
                    project=project, source_memory_id=req.source_memory_id,
                    source_memory_ids=req.source_memory_ids, overwrite=req.overwrite,
                )
            )
        except KnowledgeError as exc:
            raise _knowledge_error(exc) from exc

    @app.post("/knowledge/skill-proposals/{proposal_id}/approve")
    async def approve_skill(proposal_id: str, req: SkillProposalUpdate | None = None) -> dict[str, Any]:
        changes = {k: v for k, v in (req.model_dump() if req else {}).items() if v is not None}
        try:
            created = await asyncio.to_thread(
                lambda: knowledge_store.approve_skill_proposal(proposal_id, cfg_mgr.data_dir / "skills", **changes)
            )
        except KnowledgeError as exc:
            raise _knowledge_error(exc) from exc
        metrics.record("skill_creada", "", str(created.get("scope") or ""))
        return created

    @app.delete("/knowledge/skill-proposals/{proposal_id}")
    async def discard_skill(proposal_id: str) -> dict[str, bool]:
        try:
            await asyncio.to_thread(knowledge_store.discard_skill_proposal, proposal_id)
        except KnowledgeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"ok": True}

    @app.get("/knowledge/skills/{skill_id}")
    async def read_skill(skill_id: str, project: str | None = None) -> dict[str, Any]:
        project = await _knowledge_read_project(project)
        skill = await asyncio.to_thread(knowledge.find_skill, skill_id, project)
        if skill is None:
            raise HTTPException(status_code=404, detail="Skill not found")
        try:
            content = await asyncio.to_thread(Path(skill.path).read_text, encoding="utf-8", errors="replace")
        except OSError as exc:
            raise HTTPException(status_code=404, detail="Could not read the skill") from exc
        return {**skill.as_dict(), "content": content}

    @app.put("/knowledge/skills/{skill_id}")
    async def toggle_skill(skill_id: str, req: SkillToggleRequest) -> dict[str, bool]:
        await asyncio.to_thread(knowledge_store.set_skill_enabled, skill_id, req.enabled)
        return {"ok": True}

    @app.post("/knowledge/skill-sources")
    async def add_skill_source(req: SkillSourceRequest) -> dict[str, bool]:
        path = Path(req.path).expanduser()
        if not path.is_dir():
            raise HTTPException(status_code=400, detail="The folder does not exist")
        await asyncio.to_thread(knowledge_store.add_skill_source, str(path.resolve()))
        return {"ok": True}

    @app.delete("/knowledge/skill-sources")
    async def remove_skill_source(path: str) -> dict[str, bool]:
        await asyncio.to_thread(knowledge_store.remove_skill_source, path)
        return {"ok": True}

    return {"_current_workdir": _current_workdir}
