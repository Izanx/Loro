"""Per-turn knowledge delivery and proposal intake, used by the chat and relay runs.

The full context block goes to a conversation only when it is new or when what it would receive
changed since the last delivery; otherwise only a one-line marker with the current turn id is sent
(proposals must quote it). Deliveries are tracked in memory: after a server restart every
conversation gets the full block once more, which is the safe side.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import i18n
from .handoff import redact_secrets
from .knowledge_context import (
    CONTEXT_CLOSE,
    CONTEXT_OPEN,
    DEFAULT_BUDGET,
    build_context,
    extract_all_proposals,
    fit_memories,
    memory_text,
)
from .knowledge_stale import stale_paths
from .knowledge_store import TURN_MEMORY_LIMIT, KnowledgeError, KnowledgeStore, project_key
from .skills import Skill, discover

logger = logging.getLogger("loro-api")
_PLACEHOLDER_TURN = "0" * 16


class KnowledgeService:
    def __init__(self, store: KnowledgeStore, data_dir: Path) -> None:
        self.store = store
        self.data_dir = data_dir
        self._delivered: dict[tuple[str, str], str] = {}
        # Whether memories whose files changed are flagged (Automation → stale_memories); the server wires the setting.
        self.stale_enabled: Callable[[], bool] = lambda: True

    def stale(self, entries: list[dict[str, Any]], project: str | None) -> dict[str, list[str]]:
        """entry id -> the files that changed since it was written, for the project memories in `entries`. Nothing when
        the switch is off, the project is not a folder, or Git does not answer (it never costs a turn)."""
        root = Path(project_key(project) or "") if project else None
        if root is None or not self.stale_enabled() or not root.is_dir():
            return {}
        try:
            return stale_paths(root, [e for e in entries if e.get("scope") == "project"])
        except Exception:  # noqa: BLE001 - this is a hint: it must never break a turn
            logger.exception("Could not tell which memories are outdated")
            return {}

    def stale_summary(self, project: str | None) -> dict[str, Any] | None:
        """The single «Waiting for you» row: how many active memories of the project may be outdated, or None."""
        key = project_key(project)
        if not key:
            return None
        found = self.stale(self.store.entries(status="active", project=key), key)
        titles = [e["title"] for e in self.store.entries(status="active", project=key) if e["id"] in found]
        if not found:
            return None
        return {"kind": "memories", "count": len(found), "project": key,
                "title": i18n.t("{} memories may be outdated", len(found)), "detail": "; ".join(titles)[:120],
                "conversation_id": None, "engine": None}

    def general_skill_dirs(self) -> list[Path]:
        return [self.data_dir / "skills", *(Path(p) for p in self.store.skill_sources())]

    def skills(self, project: str | None) -> list[Skill]:
        return discover(project_key(project), self.general_skill_dirs(), self.store.skill_enabled())

    def find_skill(self, skill_id: str, project: str | None) -> Skill | None:
        return next((s for s in self.skills(project) if s.id == skill_id), None)

    def memory_budget(self, project: str | None) -> dict[str, Any]:
        """How much of the shared memory budget the memories of a project take (C-45).

        Uses the same choice as a turn: the most relevant memories (no question yet, so the default order), at most
        `TURN_MEMORY_LIMIT` of them, then `fit_memories` against the budget. `total` counts every active memory
        the project sees; `used` what fits; `left` lists the ones an agent would not receive."""
        ranked = self.store.applicable(project, "", limit=10**6)
        in_turn, beyond_limit = ranked[:TURN_MEMORY_LIMIT], ranked[TURN_MEMORY_LIMIT:]
        fit, left, used = fit_memories(in_turn, DEFAULT_BUDGET)
        left = [*left, *beyond_limit]
        return {
            "budget": DEFAULT_BUDGET,
            "total": sum(len(memory_text(e)) for e in ranked),
            "used": used,
            "fits": len(fit),
            "left": [{"id": e["id"], "title": e["title"], "scope": e["scope"], "chars": len(memory_text(e))} for e in left],
        }

    def context_for_turn(
        self, engine: str, conversation_id: str | None, workdir: str | None, query: str, turn_id: str,
        mcp: bool = False, knowledge: str = "all", proposals: bool = True,
    ) -> tuple[str, str]:
        """Return (block to prepend, delivery key to confirm with `delivered()` on success)."""
        try:
            entries = self.store.applicable(workdir, query)
            outdated = self.stale(entries, workdir)
            skills = [s.as_dict() for s in self.skills(workdir)]
        except Exception:  # knowledge must never break a turn
            logger.exception("Could not prepare the memory for the turn")
            return "", ""
        template = build_context(entries, skills, turn_id=_PLACEHOLDER_TURN, mcp=mcp, knowledge=knowledge, proposals=proposals,
                                 stale=outdated)
        if not template:
            return "", ""
        key = hashlib.sha256(template.encode()).hexdigest()
        if conversation_id and self._delivered.get((engine, conversation_id)) == key:
            reminder = (
                i18n.t("{}\nTurn {}: the Loro context has not changed; use this id in memory proposals.\n{}\n\n", CONTEXT_OPEN, turn_id, CONTEXT_CLOSE)
            )
            return reminder, key
        return build_context(entries, skills, turn_id=turn_id, mcp=mcp, knowledge=knowledge, proposals=proposals,
                             stale=outdated), key

    def delivered(self, engine: str, conversation_id: str, key: str) -> None:
        if key:
            self._delivered[(engine, conversation_id)] = key

    def forget(self, engine: str, conversation_id: str) -> None:
        self._delivered.pop((engine, conversation_id), None)

    def take_proposals(
        self, engine: str, conversation_id: str, workdir: str | None, response: str, turn_id: str,
    ) -> list[dict[str, Any]]:
        """Store the agent's valid proposals as pending entries; return them for the client."""
        _, proposals, _ = extract_all_proposals(response, turn_id)
        stored = []
        for p in proposals:
            try:
                similar = self.store.similar(p.text, project=workdir)
                entry = self.store.add(
                    p.text, scope=p.scope, project=workdir if p.scope == "project" else None,
                    category=p.category, origin=f"agent:{engine}", pending=True,
                    source_engine=engine, source_conversation_id=conversation_id,
                    replaces_id=similar[0]["id"] if similar else None,
                )
            except KnowledgeError as exc:
                logger.info("Memory proposal discarded (%s): %s", engine, exc)
                continue
            stored.append({**entry, "similar": similar[:3]})
        if stored:
            logger.info("%d memory proposal(s) from %s", len(stored), engine)
        return stored

    def export(self, project: str | None) -> dict[str, Any]:
        memories = [
            {key: entry[key] for key in ("text", "title", "category", "scope")}
            for entry in self.store.entries(status="active", project=project)
        ]
        skills = []
        for skill in self.skills(project):
            try:
                text = Path(skill.path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            body = re.sub(r"\A---\n.*?\n---\n+", "", text, flags=re.DOTALL)
            skills.append({"name": skill.name, "description": skill.description, "scope": skill.scope,
                           "content": redact_secrets(body)[0].strip()})
        return {"loro_knowledge": 1, "memories": memories, "skills": skills}

    def import_file(
        self, memories: list[dict[str, Any]], skills: list[dict[str, Any]], project: str | None,
    ) -> dict[str, int]:
        """Memories are added; skills arrive as proposals, since agents follow what a skill says."""
        added, skipped = self.store.import_memories(memories, project)
        existing = {skill.name.lower() for skill in self.skills(project)}
        proposed = 0
        for skill in skills:
            name = str(skill.get("name") or "").strip().lower()
            scope = "general" if skill.get("scope") == "general" else "project"
            if name in existing:
                skipped += 1
                continue
            try:
                self.store.propose_skill(
                    name=name, description=str(skill.get("description") or ""),
                    content=str(skill.get("content") or ""), scope=scope,
                    project=project if scope == "project" else None, origin="import",
                )
            except KnowledgeError:
                skipped += 1
                continue
            existing.add(name)
            proposed += 1
        return {"memories": added, "skills": proposed, "skipped": skipped}

    def take_skill_proposals(
        self, engine: str, workdir: str | None, response: str, turn_id: str,
    ) -> list[dict[str, Any]]:
        """Store valid trailing skill proposal markers as pending skill proposals."""
        _, _, proposals = extract_all_proposals(response, turn_id)
        stored = []
        for p in proposals:
            try:
                entry = self.store.propose_skill(
                    name=p.name, description=p.description, content=p.content,
                    scope=p.scope, project=workdir if p.scope == "project" else None,
                    origin=f"agent:{engine}",
                )
            except KnowledgeError as exc:
                logger.info("Skill proposal discarded (%s): %s", engine, exc)
                continue
            stored.append(entry)
        if stored:
            logger.info("%d skill proposal(s) from %s", len(stored), engine)
        return stored
