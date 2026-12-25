"""What the owner says when they reject an agent's change, and the short rule Loro may propose from it.

Part A: discarding the changes of a copy, or going back to an earlier point of a conversation, may carry a reason
(optional, 300 characters). It is kept on this computer, secrets hidden, for 90 days.

Part B: when three or more recent reasons of a project look alike (or name the same files), one short request goes to
a cheap engine, read only and without tools, with only those reasons between data markers, to word one rule. The rule
is a PENDING memory like any other proposal: nothing is active until the owner approves it. At most one learned
proposal per project and day; reasons used for a proposal are not used again; what the owner turned down lately is not
proposed again (the knowledge store already refuses it).

Everything here is secondary to what the owner did: a failure is logged and the discard or the restore goes on.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n
from .db_backup import backup_before_migration
from .handoff import redact_secrets
from .knowledge_store import KnowledgeError, KnowledgeStore, project_key, similarity
from .one_shot import data_block

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
KINDS = ("discarded_changes", "restored")
MAX_REASON = 300
KEEP_DAYS = 90
WINDOW_DAYS = 30  # only recent corrections count for a proposal
MIN_GROUP = 3  # a single correction is noise
SIMILAR = 0.5
MAX_RULE = 300
ORIGIN = "learned"

_SCHEMA = (
    """CREATE TABLE corrections (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        project TEXT NOT NULL,
        engine TEXT NOT NULL,
        conversation_id TEXT,
        reason TEXT NOT NULL,
        files TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        used INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX corrections_project ON corrections (project, created_at)",
    """CREATE TABLE learned (
        entry_id TEXT NOT NULL,
        correction_id TEXT NOT NULL,
        project TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (entry_id, correction_id)
    )""",
)


class CorrectionsError(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def clean_reason(text: object) -> str:
    """One line, at most 300 characters, secrets hidden."""
    reason = " ".join(str(text or "").split())[:MAX_REASON]
    return redact_secrets(reason)[0]


class CorrectionStore:
    def __init__(self, data_dir: Path, enabled: Callable[[], bool]) -> None:
        self.path = data_dir / "corrections.sqlite3"
        self._enabled = enabled

    def enabled(self) -> bool:
        return bool(self._enabled())

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.commit()
        except BaseException:
            if write:
                conn.rollback()
            raise
        finally:
            conn.close()

    def _ready(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not self.path.exists()
        with self._connection(write=True) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise CorrectionsError(f"Corrections schema {version} is newer than {SCHEMA_VERSION}: update Loro")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                for statement in _SCHEMA:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if fresh:
            with suppress(OSError):
                os.chmod(self.path, 0o600)

    def add(self, *, kind: str, project: str, engine: str, conversation_id: str | None, reason: str,
            files: list[str]) -> str | None:
        """The correction's id; None with the switch off (nothing is created, not even the database)."""
        if not self.enabled() or kind not in KINDS:
            return None
        self._ready()
        correction_id = uuid.uuid4().hex
        with self._connection(write=True) as conn:
            conn.execute(
                "INSERT INTO corrections (id, kind, project, engine, conversation_id, reason, files, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (correction_id, kind, project_key(project) or project, engine, conversation_id or None,
                 clean_reason(reason), json.dumps([str(f)[:300] for f in files[:40]]), _now().isoformat()))
        return correction_id

    def recent_unused(self, project: str, days: int = WINDOW_DAYS) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        since = (_now() - timedelta(days=days)).isoformat()
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM corrections WHERE project = ? AND used = 0 AND reason != '' AND created_at >= ?"
                " ORDER BY created_at", (project_key(project) or project, since)).fetchall()
        return [{**dict(row), "files": json.loads(row["files"] or "[]")} for row in rows]

    def learned_today(self, project: str) -> bool:
        if not self.path.exists():
            return False
        day = _now().date().isoformat()
        with self._connection() as conn:
            row = conn.execute("SELECT 1 FROM learned WHERE project = ? AND substr(created_at, 1, 10) = ? LIMIT 1",
                               (project_key(project) or project, day)).fetchone()
        return row is not None

    def link(self, entry_id: str, project: str, correction_ids: list[str]) -> None:
        """The proposal was created: its corrections are marked used and remembered as its origin."""
        now = _now().isoformat()
        with self._connection(write=True) as conn:
            for correction_id in correction_ids:
                conn.execute("INSERT OR IGNORE INTO learned (entry_id, correction_id, project, created_at) VALUES (?, ?, ?, ?)",
                             (entry_id, correction_id, project_key(project) or project, now))
                conn.execute("UPDATE corrections SET used = 1 WHERE id = ?", (correction_id,))

    def origin_of(self, entry_ids: list[str]) -> dict[str, list[dict[str, str]]]:
        """entry id → the reasons it was proposed from, with their dates (for «From your corrections»)."""
        if not entry_ids or not self.path.exists():
            return {}
        marks = ",".join("?" for _ in entry_ids)
        with self._connection() as conn:
            rows = conn.execute(
                f"SELECT l.entry_id, c.reason, c.created_at FROM learned l JOIN corrections c ON c.id = l.correction_id"  # noqa: S608 - marks only
                f" WHERE l.entry_id IN ({marks}) ORDER BY c.created_at", entry_ids).fetchall()
        found: dict[str, list[dict[str, str]]] = {}
        for row in rows:
            found.setdefault(row["entry_id"], []).append({"reason": row["reason"], "at": row["created_at"]})
        return found

    def prune(self, days: int = KEEP_DAYS) -> int:
        if not self.path.exists():
            return 0
        cutoff = (_now() - timedelta(days=days)).isoformat()
        with self._connection(write=True) as conn:
            gone = conn.execute("DELETE FROM corrections WHERE created_at < ?", (cutoff,)).rowcount
            conn.execute("DELETE FROM learned WHERE correction_id NOT IN (SELECT id FROM corrections)")
        return int(gone or 0)

    def delete_project(self, project: str) -> int:
        if not self.path.exists():
            return 0
        key = project_key(project) or project
        with self._connection(write=True) as conn:
            gone = conn.execute("DELETE FROM corrections WHERE project = ?", (key,)).rowcount
            conn.execute("DELETE FROM learned WHERE project = ?", (key,))
        return int(gone or 0)


def groups(corrections: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Corrections that belong together, without any model: reasons that look alike, or that name a common file.
    Only groups of three or more; each correction in one group at most (the first that takes it)."""
    taken: set[str] = set()
    found: list[list[dict[str, Any]]] = []
    for seed in corrections:
        if seed["id"] in taken:
            continue
        group = [seed]
        for other in corrections:
            if other["id"] == seed["id"] or other["id"] in taken:
                continue
            alike = similarity(seed["reason"], other["reason"]) >= SIMILAR
            shared = bool(set(seed.get("files") or []) & set(other.get("files") or []))
            if alike or shared:
                group.append(other)
        if len(group) >= MIN_GROUP:
            taken.update(item["id"] for item in group)
            found.append(group)
    return found


def rule_request(reasons: list[str]) -> str:
    return i18n.t(
        "Below are notes a developer wrote when rejecting an assistant's changes. Write ONE short rule (at most 200 "
        "characters, imperative, in the language of the notes) that would have avoided all of them. If they do not "
        "share a cause, answer exactly: NONE\n\n{}", data_block("\n".join(f"- {reason}" for reason in reasons)))


def valid_rule(answer: str) -> str:
    """The rule, or "" when the answer is NONE, empty, too long or spans lines."""
    text = answer.strip().strip("«»\"'").strip()
    if not text or text.upper().rstrip(".") == "NONE" or len(text) > MAX_RULE or "\n" in text:
        return ""
    return text


class Learner:
    """Turns a group of similar corrections into one pending memory, when it can."""

    def __init__(self, *, store: CorrectionStore, knowledge: KnowledgeStore,
                 ask: Callable[[str, str, str], Awaitable[str]], engine: Callable[[], tuple[str, str]],
                 quota_ok: Callable[[str, str], Awaitable[bool]]) -> None:
        self.store, self.knowledge, self.ask, self.engine, self.quota_ok = store, knowledge, ask, engine, quota_ok
        self._tasks: set[asyncio.Task[None]] = set()
        self._one_at_a_time = asyncio.Lock()  # two rejections in a row must not both find that there is no rule today

    def corrected(self, *, kind: str, project: str, engine: str, conversation_id: str | None, reason: str,
                  files: list[str]) -> None:
        """Called after a discard or a restore. Saves the reason and maybe proposes, apart from the owner's request."""
        if not self.store.enabled():
            return
        task = asyncio.create_task(self._handle(kind, project, engine, conversation_id, reason, files))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, kind: str, project: str, engine: str, conversation_id: str | None, reason: str,
                      files: list[str]) -> None:
        try:
            saved = await asyncio.to_thread(self.store.add, kind=kind, project=project, engine=engine,
                                            conversation_id=conversation_id, reason=reason, files=files)
            if saved and clean_reason(reason):
                await self.propose(project)
        except Exception:  # noqa: BLE001 - the owner's discard or restore already happened: this must not surface
            logger.warning("A correction could not be kept or learned from", exc_info=True)

    async def propose(self, project: str) -> dict[str, Any] | None:
        """The pending memory created, or None (not enough alike, already one today, no engine, NONE…)."""
        async with self._one_at_a_time:
            return await self._propose(project)

    async def _propose(self, project: str) -> dict[str, Any] | None:
        if await asyncio.to_thread(self.store.learned_today, project):
            return None
        candidates = groups(await asyncio.to_thread(self.store.recent_unused, project))
        if not candidates:
            return None
        group = candidates[0]
        engine, model = self.engine()
        if not engine or not await self.quota_ok(engine, model):
            return None
        rule = valid_rule(await self.ask(engine, model, rule_request([item["reason"] for item in group])))
        if not rule:
            return None
        try:
            entry = await asyncio.to_thread(lambda: self.knowledge.add(
                rule, scope="project", project=project, category="preferencia", origin=ORIGIN, pending=True,
                source_engine=engine))
        except KnowledgeError as exc:  # already waiting, turned down lately, or it looks like a secret
            logger.info("A learned rule was not proposed: %s", exc)
            return None
        await asyncio.to_thread(self.store.link, str(entry["id"]), project, [item["id"] for item in group])
        return entry
