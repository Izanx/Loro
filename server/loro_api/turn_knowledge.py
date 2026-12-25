"""What a turn gets and leaves in Loro's knowledge: its context options, MCP grant, memories, title and proposals.

One of the steps of a turn (REV-057). Chat turns, handovers and orchestrator turns all go through here.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Any

from . import commands, system_limits, team_posts
from .adapters import AgentRunContext
from .config import ConfigManager
from .context_options import WRITING_TOOLS, ContextOptions, resolve
from .conversation_copies import CopyStore
from .conversation_notes import ConversationNotes, notes_block
from .knowledge_context import (
    CONTEXT_CLOSE,
    CONTEXT_OPEN,
    extract_state,
    extract_title,
    progress_request,
    state_request,
    title_request,
)
from .knowledge_service import KnowledgeService
from .knowledge_stale import head_commit
from .live_run import current_live_run
from .mcp_grants import McpGrant, McpGrants, asks_first, mode_permissions
from .owner_notices import KEY as OWNER_NOTICES
from .owner_notices import merge_notices
from .session_store import SessionStore
from .task_state import TaskStateError, TaskStateStore, render, valid_conversation_id
from .tls import resolve_tls_materials
from .turn_changes import _git

logger = logging.getLogger("loro-api")

MCP_ENGINES = {"claude", "codex", "opencode"}  # agy has no MCP in the mode Loro uses
CUT_ENDS = ("failed", "interrupted", "cancelled")  # how a turn ended when the next one gets the saved task state
STATE_GIT_SECONDS = 2.0


def files_changed_since(workdir: Path, base: str) -> int | None:
    """How many files differ from `base` now, or None when Git cannot say (no repository, unknown commit, too slow)."""
    try:
        out = _git(workdir, "diff", "--name-only", "-z", "--no-renames", base, timeout=STATE_GIT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return len([part for part in out.split("\0") if part])


class TurnKnowledge:
    def __init__(self, cfg_mgr: ConfigManager, session: SessionStore, knowledge: KnowledgeService,
                 mcp_grants: McpGrants, copies: CopyStore, notes: ConversationNotes | None = None) -> None:
        self.cfg_mgr = cfg_mgr
        self.session = session
        self.knowledge = knowledge
        self.mcp_grants = mcp_grants
        self.copies = copies
        self.notes = notes
        self._local_api = ""
        # The task state (wired by the server): where it is kept, how the last turn of a conversation ended, and the
        # conversations the engine has just compacted (their next turn gets the state back).
        self.task_state: TaskStateStore | None = None
        self.run_journal: Any = None
        self.compacted: set[tuple[str, str]] = set()
        # Options picked for the next new conversation, kept until its first turn gives it an id.
        self.context_for_new: dict[str, dict[str, Any]] = {}

    def local_api_url(self) -> str:
        if not self._local_api:
            cfg = self.cfg_mgr.config
            certfile, keyfile, _ = resolve_tls_materials(
                tls_mode=cfg.tls_mode, data_dir=self.cfg_mgr.data_dir, public_url=cfg.public_url,
                tls_cert_path=cfg.tls_cert_path, tls_key_path=cfg.tls_key_path,
            )
            self._local_api = f"{'https' if certfile and keyfile else 'http'}://127.0.0.1:{cfg.port}"
        return self._local_api

    async def turn_context(self, conversation_id: str | None, override: dict[str, Any] | None, turn_id: str,
                           consume_next: bool = False) -> ContextOptions:
        """What this turn gets: the general defaults, then the profile's, then the conversation's own choice."""
        own = None
        async with self.session.lock:
            state = self.session.load()
            if conversation_id:
                own = (state.get("context_options") or {}).get(conversation_id)
            elif consume_next:  # only the user's own chat takes what was picked for the next new conversation
                own = state.pop("next_context", None)
                if own:
                    self.session.save(state)
                    self.context_for_new[turn_id] = own  # saved under the new conversation when its id is known
        return resolve(self.cfg_mgr.config.context_defaults, override, own)

    async def prepare(
        self, ctx: AgentRunContext, engine: str, conversation_id: str | None, workdir: str, query: str, turn_id: str,
        *, task_id: str | None = None, previous: tuple[str, str] | None = None, override: dict[str, Any] | None = None,
        consume_next: bool = False, mode: str | None = None, safe_mode: bool = False, model: str = "",
        narrate: bool = True,
    ) -> tuple[McpGrant | None, str]:
        """Open the turn's MCP grant (when the engine supports it) and add the knowledge context.

        `mode` is the turn's permission mode: it decides whether Loro's own tools may write or publish. Without it
        the grant is the strictest one that still writes nothing to the remote (never «auto» by default).
        `narrate` is off when nobody watches the turn (a post, a scheduled task): its report must not start with its steps.
        """
        cfg = self.cfg_mgr.config
        read_only, allow_publish = mode_permissions(mode, safe_mode)
        if allow_publish and team_posts.is_sealed(workdir):
            allow_publish = False  # a post's copy: its seal holds for Loro's own push and deploy too (REV10-A1)
        ask_first = asks_first(mode, safe_mode)
        if ask_first and (current_live_run() is None or ctx.runtime is None):
            read_only = True  # nobody to ask (a turn without a run of its own): it only reads
            ask_first = False
        options = await self.turn_context(conversation_id, override, turn_id, consume_next)
        grant = None
        if engine in MCP_ENGINES and cfg.engine(engine).knowledge_mcp and options.tools != "none":
            try:
                grant = self.mcp_grants.open(
                    engine=engine, workdir=workdir, turn_id=turn_id, api_url=self.local_api_url(),
                    task_id=task_id, previous=previous,
                    read_only=read_only,
                    allow_publish=allow_publish,
                    disabled_tools=tuple(cfg.mcp_disabled_tools)
                    + (WRITING_TOOLS if options.tools == "read" else ()),
                    turn_seconds=cfg.engine(engine).timeout_seconds,
                    with_external=options.tools != "read",  # SEC84-02: Loro cannot tell which of their tools write
                )
                grant.conversation_id = conversation_id
                grant.model = model
                grant.live_run = current_live_run()
                grant.ask_first = ask_first
                # Codex in «workspace-write» cannot leave its folder; `loro_project_action` runs in Loro's process, outside.
                grant.sandboxed = (engine == "codex" and mode != "plan" and cfg.engine("codex").permission != "danger-full-access") \
                    or system_limits.applies(workdir)  # block 13: what Loro runs for a held engine is its way out
                grant.runtime = ctx.runtime
                ctx.extra["mcp"] = grant
            except OSError:
                logger.exception("Could not prepare Loro's MCP; the turn continues without it")
        if commands.is_engine_command(engine, query):
            ctx.system_wrapper = ""
            if conversation_id and query.split()[0].lower() == "/compact":
                self.knowledge.forget(engine, conversation_id)  # the summary may drop it: send it again next turn
                self.compacted.add((engine, conversation_id))  # …and so may the saved state of the task
            return grant, ""
        block, key = await asyncio.to_thread(
            self.knowledge.context_for_turn, engine, conversation_id, self.copies.project_of(workdir), query, turn_id,
            grant is not None, options.knowledge, options.proposals,
        )
        ctx.system_wrapper += block
        # The owner's notes, only when they asked for them at the start of every turn.
        notes = await asyncio.to_thread(self.notes.notes_for_turn, conversation_id) if conversation_id and self.notes else ""
        if notes:
            ctx.system_wrapper += notes_block(notes)
        if options.progress and narrate:
            ctx.system_wrapper += progress_request()
        ctx.system_wrapper += await self._task_state_blocks(ctx, grant, engine, conversation_id, workdir, model, turn_id)
        if not conversation_id and task_id is None and options.title:
            ctx.system_wrapper += title_request(turn_id)
        return grant, key

    async def _task_state_blocks(
        self, ctx: AgentRunContext, grant: McpGrant | None, engine: str, conversation_id: str | None, workdir: str,
        model: str, turn_id: str,
    ) -> str:
        """The invitation to save the state (only with the switch on) and, after a cut, the saved state itself."""
        store = self.task_state
        if store is None or not store.enabled():
            return ""
        disabled = grant is not None and "loro_save_state" in (*grant.disabled_tools, *self.cfg_mgr.config.mcp_disabled_tools)
        text = "" if disabled else state_request(turn_id, mcp=grant is not None)
        if not conversation_id or not valid_conversation_id(conversation_id):
            return text
        state = await asyncio.to_thread(store.load, engine, conversation_id)
        if state is None or state.get("finished") or not await self._was_cut(engine, conversation_id, state, model):
            return text
        saved = str(state.get("commit") or "")
        head = await asyncio.to_thread(head_commit, Path(workdir)) if saved else ""
        changed = None
        if saved and head and not head.startswith(saved):
            changed = await asyncio.to_thread(files_changed_since, Path(workdir), saved)
        ctx.runtime["task_state_resumed"] = True
        ctx.extra["task_state_resumed"] = {"updated_at": state.get("updated_at"), "next": state.get("next", "")}
        return f"{CONTEXT_OPEN}\n{render(state, changed_files=changed)}\n{CONTEXT_CLOSE}\n\n{text}"

    async def _was_cut(self, engine: str, conversation_id: str, state: dict[str, Any], model: str) -> bool:
        """The saved state is delivered only when the engine's own conversation may have lost the thread: the last turn
        was cut (quota or another error, a restart, a stop; this also covers «Continue» of the interrupted card), the
        model changed, or the engine has just compacted."""
        if (engine, conversation_id) in self.compacted:
            self.compacted.discard((engine, conversation_id))
            return True
        saved_model = str(state.get("model") or "")
        if model and saved_model and model != saved_model:
            return True
        if self.run_journal is None:
            return False
        last = await asyncio.to_thread(self.run_journal.last_state, engine, conversation_id)
        return last in CUT_ENDS

    def close(self, grant: McpGrant | None) -> None:
        self.mcp_grants.close(grant)

    async def take_state(
        self, ev: dict[str, Any], answer: str, engine: str, cid: str, workdir: str, model: str, turn_id: str,
        known_secrets: tuple[str, ...] = (),
    ) -> tuple[dict[str, Any], str]:
        """The state an agent without MCP ended its answer with: saved, and out of the answer the owner reads.
        Returns (event without it, raw answer without it). A block of another turn is ignored and left in place."""
        raw_answer, payload = extract_state(answer, turn_id)
        if ev.get("response"):
            ev = {**ev, "response": extract_state(str(ev["response"]), turn_id)[0]}
        store = self.task_state
        if payload is None or store is None or not store.enabled() or not valid_conversation_id(cid):
            return ev, raw_answer
        commit = await asyncio.to_thread(head_commit, Path(workdir))
        try:
            await asyncio.to_thread(lambda: store.save(
                engine, cid, payload, model=model, workdir=workdir, commit=commit[:12], known_secrets=known_secrets,
                enforce_rate=False))
        except (TaskStateError, OSError) as exc:
            logger.warning("The task state an agent wrote could not be saved: %s", exc)
        return ev, raw_answer

    @staticmethod
    def take_title(ev: dict[str, Any], answer: str, turn_id: str) -> tuple[dict[str, Any], str, str | None]:
        """The title the agent proposed, out of the answer: (event without it, raw answer without it, title)."""
        raw_answer, agent_title = extract_title(answer or str(ev.get("response") or ""), turn_id)
        if ev.get("response"):
            ev = {**ev, "response": extract_title(str(ev["response"]), turn_id)[0]}
        return ev, raw_answer, agent_title

    def wants_session(self, turn_id: str, title: str | None) -> bool:
        """Whether `settle` has anything to write in the session."""
        return bool(title) or turn_id in self.context_for_new

    def settle(self, state: dict[str, Any], cid: str, turn_id: str, title: str | None) -> tuple[bool, bool]:
        """Keep, in an already loaded session, the context options picked for a new conversation and the agent's
        title (a name the user chose always wins). Returns (changed, titled)."""
        changed = titled = False
        chosen_for_new = self.context_for_new.pop(turn_id, None)
        if chosen_for_new:
            stored = dict(state.get("context_options") or {})
            stored.setdefault(cid, chosen_for_new)
            state["context_options"] = stored
            changed = True
        if title:
            titles = dict(state.get("custom_titles") or {})
            if cid not in titles:
                titles[cid] = title
                state["custom_titles"] = titles
                changed = titled = True
        return changed, titled

    async def finish(
        self, ev: dict[str, Any], engine: str, workdir: str, key: str, answer: str, turn_id: str,
        grant: McpGrant | None,
    ) -> dict[str, Any]:
        """Confirm the context delivery and collect the turn's memory proposals (marker or MCP)."""
        cid = str(ev["conversation_id"])
        ev, raw_answer, title = self.take_title(ev, answer, turn_id)
        if self.wants_session(turn_id, title):
            async with self.session.lock:
                state = self.session.load()
                changed, titled = self.settle(state, cid, turn_id, title)
                if changed:
                    self.session.save(state)
            if titled:
                ev = {**ev, "conversation_title": title}
        return await self.collect(ev, engine, cid, workdir, key, raw_answer, turn_id, grant)

    async def collect(
        self, ev: dict[str, Any], engine: str, cid: str, workdir: str, key: str, raw_answer: str, turn_id: str,
        grant: McpGrant | None,
    ) -> dict[str, Any]:
        """Mark the knowledge as delivered and add to the event what the agent proposed or left for the owner."""
        self.knowledge.delivered(engine, cid, key)
        proposals = await asyncio.to_thread(
            self.knowledge.take_proposals, engine, cid, workdir, raw_answer, turn_id,
        )
        skill_proposals = await asyncio.to_thread(
            self.knowledge.take_skill_proposals, engine, workdir, raw_answer, turn_id,
        )
        if grant is not None:
            proposals = [*grant.proposals, *proposals]
            skill_proposals = [*grant.skill_proposals, *skill_proposals]
        if proposals:
            ev = {**ev, "memory_proposals": proposals}
        if skill_proposals:
            ev = {**ev, "skill_proposals": skill_proposals}
        if grant is not None and grant.notices:  # C-54: what else the agent left for the owner, e.g. a profile
            ev = {**ev, OWNER_NOTICES: merge_notices(ev.get(OWNER_NOTICES), grant.notices)}
        if grant is not None and grant.attachments:
            merged = list(ev.get("attachments") or [])
            seen = {a.get("id") for a in merged}
            for att in grant.attachments:
                if att.get("id") not in seen:
                    merged.append(att)
                    seen.add(att.get("id"))
            ev = {**ev, "attachments": merged}
        return ev
