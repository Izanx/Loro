"""Collective memory shared by every engine (design doc, section 4).

Entries are short facts about how things are done ("how to restart Foo", "the user prefers X").
They live in Loro's data folder, never in the repository, and are either general or tied to a
project (the repository root). Agents can only *propose* entries; a proposal stays pending until
the user approves it. Secrets are never stored: a text that looks like one is rejected.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import sqlite3
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n
from .db_backup import backup_before_migration
from .handoff import redact_secrets
from .knowledge_paths import mentioned_paths
from .knowledge_stale import forget as forget_stale
from .knowledge_stale import head_commit

SCHEMA_VERSION = 4
MAX_SKILL_CONTENT = 50_000
_SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
SCOPES = ("general", "project")
CATEGORIES = ("entorno", "trampa", "preferencia", "decision", "ubicacion", "descartado", "otro")
STATUSES = ("active", "pending", "discarded")
MAX_TEXT = 2000
MAX_TITLE = 120
SIMILAR_THRESHOLD = 0.6
# How long a memory the user turned down stays off the agents' proposals (Orca uses the same two weeks).
DISMISSED_MEMORY_DAYS = 14

_WORD = re.compile(r"[a-záéíóúüñ0-9_./-]{3,}", re.IGNORECASE)
_STOP = {
    "the", "and", "for", "with", "que", "los", "las", "del", "con", "para", "por", "una", "uno",
    "este", "esta", "esto", "como", "cuando", "pero", "sus", "hay", "son", "est", "use", "usa",
}


# Most memories one turn considers, before the shared character budget (knowledge_context).
TURN_MEMORY_LIMIT = 12


class KnowledgeError(ValueError):
    """Invalid input; the message is safe to show to the user (Spanish)."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text or "")} - _STOP


SIMILARITY_CHARS = 1500


def similarity(a: str, b: str) -> float:
    """Cheap text similarity (no embeddings in this phase): max of word overlap and char ratio."""
    wa, wb = words(a), words(b)
    jaccard = len(wa & wb) / len(wa | wb) if wa and wb else 0.0
    # The cost grows with the square of the length: what is compared is capped (a memory is short by rule) (ORC-17).
    ratio = difflib.SequenceMatcher(None, a.lower().strip()[:SIMILARITY_CHARS], b.lower().strip()[:SIMILARITY_CHARS]).ratio()
    return max(jaccard, ratio)


def default_title(text: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else ""
    first = re.sub(r"\s+", " ", first).strip(" .:-")
    return first if len(first) <= 80 else first[:77].rstrip() + "…"


def project_key(path: str | None) -> str | None:
    """Normalize a project to its repository root (or the folder itself) so subfolders match."""
    if not path:
        return None
    p = Path(path).expanduser()
    try:
        p = p.resolve()
    except OSError:
        pass
    for candidate in (p, *p.parents):
        if (candidate / ".git").exists():
            return str(candidate)
    return str(p)


def _refuse_links(path: Path, boundary: Path) -> None:
    """A skill is written inside `boundary` and never through a link.

    The folder is one an agent can edit: a `SKILL.md` that is a link to `~/.zshrc` (even a dangling one) would
    make approving a «skill» overwrite that file.
    """
    for part in (path, path.parent):
        if part.is_symlink():
            raise KnowledgeError(i18n.t("The skill folder holds a link, so nothing was written: {}", part))
    if not path.resolve().is_relative_to(boundary.resolve()):
        raise KnowledgeError(i18n.t("The skill would be written outside its folder, so nothing was written: {}", path))


class KnowledgeStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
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

    def initialize(self) -> None:
        with self._connection(write=True) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Knowledge database schema {version} is newer than {SCHEMA_VERSION}")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                conn.execute(
                    """CREATE TABLE entries (
                        id TEXT PRIMARY KEY,
                        scope TEXT NOT NULL CHECK(scope IN ('general', 'project')),
                        project TEXT,
                        category TEXT NOT NULL,
                        title TEXT NOT NULL,
                        text TEXT NOT NULL,
                        status TEXT NOT NULL CHECK(status IN ('active', 'pending', 'discarded')),
                        origin TEXT NOT NULL,
                        source_engine TEXT,
                        source_conversation_id TEXT,
                        replaces_id TEXT,
                        version INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                conn.execute("CREATE INDEX entries_scope ON entries(status, scope, project)")
                conn.execute(
                    """CREATE TABLE skill_settings (
                        skill_id TEXT PRIMARY KEY,
                        enabled INTEGER NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                conn.execute(
                    """CREATE TABLE skill_sources (
                        path TEXT PRIMARY KEY,
                        created_at TEXT NOT NULL
                    )"""
                )
                conn.execute("PRAGMA user_version = 1")
                version = 1
            if version == 1:
                # Skills are never created on their own: an agent (or the user, from a memory)
                # proposes one and the user reviews content, scope and path before it is written.
                conn.execute(
                    """CREATE TABLE skill_proposals (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        description TEXT NOT NULL,
                        content TEXT NOT NULL,
                        scope TEXT NOT NULL CHECK(scope IN ('general', 'project')),
                        project TEXT,
                        origin TEXT NOT NULL,
                        source_memory_id TEXT,
                        status TEXT NOT NULL CHECK(status IN ('pending', 'created', 'discarded')),
                        path TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                conn.execute("PRAGMA user_version = 2")
                version = 2
            if version == 2:
                # A skill may gather several memories (retired when it is created) or update one that exists.
                conn.execute("ALTER TABLE skill_proposals ADD COLUMN retire_ids TEXT NOT NULL DEFAULT ''")
                conn.execute("ALTER TABLE skill_proposals ADD COLUMN overwrite INTEGER NOT NULL DEFAULT 0")
                conn.execute("PRAGMA user_version = 3")
                version = 3
            if version == 3:
                # Where a memory came from and what it talks about, to tell when the code it describes has changed.
                # Whether it is outdated is never stored: it depends on the repository as it is now.
                columns = {row["name"] for row in conn.execute("PRAGMA table_info(entries)")}
                for name, ddl in (
                    ("source_commit", "TEXT NOT NULL DEFAULT ''"),
                    ("paths", "TEXT NOT NULL DEFAULT '[]'"),  # JSON list, relative to the project
                    ("verified_at", "TEXT NOT NULL DEFAULT ''"),  # «still valid», said by the owner
                    ("verified_commit", "TEXT NOT NULL DEFAULT ''"),
                ):
                    if name not in columns:  # a copy of the database made halfway may have some already
                        conn.execute(f"ALTER TABLE entries ADD COLUMN {name} {ddl}")
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    # ----- validation -------------------------------------------------------------------------

    @staticmethod
    def _validate(text: str, scope: str, project: str | None, category: str, title: str) -> tuple[str, str]:
        text = (text or "").strip()
        if not text:
            raise KnowledgeError(i18n.t("The memory is empty."))
        if len(text) > MAX_TEXT:
            raise KnowledgeError(i18n.t("The memory is too long (maximum {} characters). If it is a procedure, turn it into a skill.", MAX_TEXT))
        if scope not in SCOPES:
            raise KnowledgeError(i18n.t("Invalid scope."))
        if scope == "project" and not project:
            raise KnowledgeError(i18n.t("The project is missing for a project memory."))
        if category not in CATEGORIES:
            raise KnowledgeError(i18n.t("Invalid category."))
        _, secrets = redact_secrets(text + "\n" + (title or ""))
        if secrets:
            raise KnowledgeError(i18n.t("It looks like a secret. Save only where it is, never its value."))
        title = (title or "").strip()[:MAX_TITLE] or default_title(text)
        return text, title

    @staticmethod
    def _entry(row: sqlite3.Row) -> dict[str, Any]:
        """A row as the rest of Loro reads it: `paths` is a list of project-relative files, never the stored JSON."""
        entry = dict(row)
        try:
            listed = json.loads(entry.get("paths") or "[]")
        except ValueError:
            listed = []
        entry["paths"] = [p for p in listed if isinstance(p, str)] if isinstance(listed, list) else []
        return entry

    @classmethod
    def _row(cls, row: sqlite3.Row | None) -> dict[str, Any] | None:
        return cls._entry(row) if row else None

    # ----- queries ------------------------------------------------------------------------------

    def get(self, entry_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            return self._row(conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone())

    def entries(self, *, status: str | None = None, project: str | None = None) -> list[dict[str, Any]]:
        """Entries visible for a project: general ones plus that project's (or all when None)."""
        sql = "SELECT * FROM entries WHERE status != 'discarded'"
        args: list[Any] = []
        if status:
            sql += " AND status = ?"
            args.append(status)
        if project is not None:
            sql += " AND (scope = 'general' OR project = ?)"
            args.append(project_key(project))
        sql += " ORDER BY updated_at DESC"
        with self._connection() as conn:
            return [self._entry(r) for r in conn.execute(sql, args)]

    def pending_counts(self, project: str | None = None) -> tuple[int, int]:
        """C-71: how many memories and skills wait for review for a project (general ones plus its own), counted by
        SQLite without reading the rows."""
        where = ""
        args: list[Any] = []
        if project is not None:
            where = " AND (scope = 'general' OR project = ?)"
            args.append(project_key(project))
        with self._connection() as conn:
            memories = conn.execute(f"SELECT COUNT(*) FROM entries WHERE status = 'pending'{where}", args).fetchone()[0]
            skills = conn.execute(f"SELECT COUNT(*) FROM skill_proposals WHERE status = 'pending'{where}", args).fetchone()[0]
        return int(memories), int(skills)

    def similar(self, text: str, *, project: str | None, exclude: str | None = None) -> list[dict[str, Any]]:
        out = []
        for entry in self.entries(status="active", project=project):
            if entry["id"] == exclude:
                continue
            score = similarity(text, entry["text"])
            if score >= SIMILAR_THRESHOLD:
                out.append({**entry, "similarity": round(score, 2)})
        return sorted(out, key=lambda e: -e["similarity"])

    def applicable(self, project: str | None, query: str = "", limit: int = TURN_MEMORY_LIMIT) -> list[dict[str, Any]]:
        """Active entries for this turn, most relevant to the query first, then most recent."""
        entries = self.entries(status="active", project=project or "")
        q = words(query)

        def score(entry: dict[str, Any]) -> tuple[int, int, str]:
            overlap = len(q & words(entry["title"] + " " + entry["text"])) if q else 0
            return (overlap, 1 if entry["scope"] == "project" else 0, entry["updated_at"])

        return sorted(entries, key=score, reverse=True)[:limit]

    # ----- writes -------------------------------------------------------------------------------

    def add(
        self,
        text: str,
        *,
        scope: str,
        project: str | None = None,
        category: str = "otro",
        title: str = "",
        origin: str = "user",
        pending: bool = False,
        source_engine: str | None = None,
        source_conversation_id: str | None = None,
        replaces_id: str | None = None,
    ) -> dict[str, Any]:
        project = project_key(project) if scope == "project" else None
        text, title = self._validate(text, scope, project, category, title)
        if pending:
            self._check_not_repeated(text, project)
        now = _now()
        entry_id = uuid.uuid4().hex[:12]
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO entries (id, scope, project, category, title, text, status, origin,
                   source_engine, source_conversation_id, replaces_id, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (entry_id, scope, project, category, title, text, "pending" if pending else "active",
                 origin, source_engine, source_conversation_id, replaces_id, now, now),
            )
        if not pending:
            self._stamp(entry_id)
        entry = self.get(entry_id)
        assert entry is not None
        return entry

    def _stamp(self, entry_id: str) -> None:
        """The origin of an active project memory: the commit the project is at and the files its text names (only the
        ones that exist, relative to the project). Done when the owner gives it as good, not when it is proposed, and
        again when its text changes; a confirmation made before no longer counts."""
        entry = self.get(entry_id)
        if entry is None or entry["scope"] != "project" or not entry["project"] or entry["status"] != "active":
            return
        root = Path(entry["project"])
        commit = head_commit(root) if root.is_dir() else ""
        paths = mentioned_paths(entry["text"], root)
        with self._connection(write=True) as conn:
            conn.execute(
                "UPDATE entries SET source_commit = ?, paths = ?, verified_at = '', verified_commit = '' WHERE id = ?",
                (commit, json.dumps(paths), entry_id),
            )
        forget_stale()

    def _check_not_repeated(self, text: str, project: str | None) -> None:
        """An agent may not propose again what is already waiting, or what the user turned down lately."""
        since = (datetime.now(UTC) - timedelta(days=DISMISSED_MEMORY_DAYS)).isoformat()
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT status, text FROM entries
                   WHERE (status = 'pending' OR (status = 'discarded' AND updated_at >= ?))
                   AND (scope = 'general' OR project IS ?)""",
                (since, project),
            ).fetchall()
        for row in rows:
            if similarity(text, row["text"]) >= SIMILAR_THRESHOLD:
                if row["status"] == "pending":
                    raise KnowledgeError(i18n.t("A similar proposal is already waiting for the user's review."))
                raise KnowledgeError(i18n.t("The user already dismissed a similar memory recently; do not propose it again."))

    def update(self, entry_id: str, **changes: Any) -> dict[str, Any]:
        entry = self.get(entry_id)
        if not entry or entry["status"] == "discarded":
            raise KnowledgeError(i18n.t("The memory does not exist."))
        merged = {k: entry[k] for k in ("text", "scope", "project", "category", "title")}
        merged.update({k: v for k, v in changes.items() if v is not None and k in merged})
        if merged["scope"] == "general":
            merged["project"] = None
        else:
            merged["project"] = project_key(merged["project"])
        if "text" in changes and "title" not in changes and entry["title"] == default_title(entry["text"]):
            merged["title"] = ""  # the title was automatic: follow the new text
        text, title = self._validate(merged["text"], merged["scope"], merged["project"], merged["category"], merged["title"])
        with self._connection(write=True) as conn:
            conn.execute(
                """UPDATE entries SET text = ?, title = ?, scope = ?, project = ?, category = ?,
                   version = version + 1, updated_at = ? WHERE id = ?""",
                (text, title, merged["scope"], merged["project"], merged["category"], _now(), entry_id),
            )
        self._stamp(entry_id)
        updated = self.get(entry_id)
        assert updated is not None
        return updated

    def confirm(self, entry_id: str, commit: str) -> dict[str, Any]:
        """The owner says a project memory still holds: from here on it is compared with `commit` (the project's HEAD)."""
        entry = self.get(entry_id)
        if not entry or entry["status"] == "discarded":
            raise KnowledgeError(i18n.t("The memory does not exist."))
        with self._connection(write=True) as conn:
            conn.execute("UPDATE entries SET verified_at = ?, verified_commit = ? WHERE id = ?", (_now(), commit, entry_id))
        forget_stale()
        confirmed = self.get(entry_id)
        assert confirmed is not None
        return confirmed

    def approve(self, entry_id: str, *, keep_both: bool = False, **changes: Any) -> dict[str, Any]:
        """Activate a proposal (optionally edited). If it replaces another entry, that one is
        updated in place instead, so there is never a silent duplicate; with `keep_both` the user
        decided they are different (or both valid) and the proposal becomes a new entry."""
        entry = self.get(entry_id)
        if not entry or entry["status"] != "pending":
            raise KnowledgeError(i18n.t("The proposal is no longer pending."))
        if changes:
            entry = self.update(entry_id, **changes)
        target = self.get(entry["replaces_id"]) if entry.get("replaces_id") and not keep_both else None
        if target and target["status"] == "active":
            result = self.update(target["id"], text=entry["text"], title=entry["title"], category=entry["category"])
            self._set_status(entry_id, "discarded")
            return result
        self._set_status(entry_id, "active")
        self._stamp(entry_id)
        approved = self.get(entry_id)
        assert approved is not None
        return approved

    def discard(self, entry_id: str) -> None:
        if not self.get(entry_id):
            raise KnowledgeError(i18n.t("The memory does not exist."))
        self._set_status(entry_id, "discarded")

    def _set_status(self, entry_id: str, status: str) -> None:
        with self._connection(write=True) as conn:
            conn.execute("UPDATE entries SET status = ?, updated_at = ? WHERE id = ?", (status, _now(), entry_id))

    # ----- skills settings ----------------------------------------------------------------------

    def skill_enabled(self) -> dict[str, bool]:
        with self._connection() as conn:
            return {r["skill_id"]: bool(r["enabled"]) for r in conn.execute("SELECT * FROM skill_settings")}

    def set_skill_enabled(self, skill_id: str, enabled: bool) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO skill_settings (skill_id, enabled, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(skill_id) DO UPDATE SET enabled = excluded.enabled, updated_at = excluded.updated_at""",
                (skill_id, int(enabled), _now()),
            )

    def skill_sources(self) -> list[str]:
        with self._connection() as conn:
            return [r["path"] for r in conn.execute("SELECT path FROM skill_sources ORDER BY created_at")]

    def add_skill_source(self, path: str) -> None:
        with self._connection(write=True) as conn:
            conn.execute("INSERT OR IGNORE INTO skill_sources (path, created_at) VALUES (?, ?)", (path, _now()))

    def remove_skill_source(self, path: str) -> None:
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM skill_sources WHERE path = ?", (path,))

    # ----- skill proposals ------------------------------------------------------------------------

    @staticmethod
    def _validate_skill(name: str, description: str, content: str, scope: str, project: str | None) -> None:
        if not _SKILL_NAME.match(name or ""):
            raise KnowledgeError(i18n.t("Invalid skill name: lowercase, numbers and hyphens (2-64 characters)."))
        if not (description or "").strip():
            raise KnowledgeError(i18n.t("Describe when the skill is used."))
        if not (content or "").strip() or len(content) > MAX_SKILL_CONTENT:
            raise KnowledgeError(i18n.t("The skill content is empty or over {} characters.", MAX_SKILL_CONTENT))
        if scope not in SCOPES or (scope == "project" and not project):
            raise KnowledgeError(i18n.t("Invalid scope for the skill."))
        _, secrets = redact_secrets("\n".join((name, description, content)))
        if secrets:
            raise KnowledgeError(i18n.t("It looks like a secret. A skill explains how to do something, it never keeps keys."))

    def propose_skill(
        self, *, name: str, description: str, content: str, scope: str, project: str | None = None,
        origin: str = "user", source_memory_id: str | None = None,
        source_memory_ids: Sequence[str] = (), overwrite: bool = False,
    ) -> dict[str, Any]:
        project = project_key(project) if scope == "project" else None
        retire = [entry["id"] for entry in (self.get(i) for i in source_memory_ids)
                  if entry and entry["status"] == "active"]
        name = (name or "").strip().lower()
        self._validate_skill(name, description, content, scope, project)
        now = _now()
        proposal_id = uuid.uuid4().hex[:12]
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO skill_proposals (id, name, description, content, scope, project, origin,
                   source_memory_id, retire_ids, overwrite, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                (proposal_id, name, description.strip(), content.strip(), scope, project, origin, source_memory_id,
                 ",".join(retire), int(overwrite), now, now),
            )
        got = self.get_skill_proposal(proposal_id)
        assert got is not None
        return got

    def get_skill_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM skill_proposals WHERE id = ?", (proposal_id,)).fetchone()
            return dict(row) if row else None

    def skill_proposals(self, project: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM skill_proposals WHERE status = 'pending'"
        args: list[Any] = []
        if project is not None:
            sql += " AND (scope = 'general' OR project = ?)"
            args.append(project_key(project))
        with self._connection() as conn:
            return [dict(r) for r in conn.execute(sql + " ORDER BY created_at DESC", args)]

    def discard_skill_proposal(self, proposal_id: str) -> None:
        with self._connection(write=True) as conn:
            if conn.execute("UPDATE skill_proposals SET status = 'discarded', updated_at = ? WHERE id = ? AND status = 'pending'",
                            (_now(), proposal_id)).rowcount == 0:
                raise KnowledgeError(i18n.t("The skill proposal is no longer pending."))

    def skill_path(self, name: str, scope: str, project: str | None, general_dir: Path) -> Path:
        root = Path(project_key(project) or "") / ".agents" / "skills" if scope == "project" else general_dir
        return root / name / "SKILL.md"

    def approve_skill_proposal(self, proposal_id: str, general_dir: Path, **changes: Any) -> dict[str, Any]:
        """Write the reviewed SKILL.md. It only overwrites one when the proposal says it updates it, keeping a
        copy of the previous text; the memories it gathers are retired unless `keep_memories`."""
        proposal = self.get_skill_proposal(proposal_id)
        if not proposal or proposal["status"] != "pending":
            raise KnowledgeError(i18n.t("The skill proposal is no longer pending."))
        merged = {k: proposal[k] for k in ("name", "description", "content", "scope", "project")}
        merged.update({k: v for k, v in changes.items() if v is not None and k in merged})
        merged["name"] = str(merged["name"]).strip().lower()
        merged["project"] = project_key(merged["project"]) if merged["scope"] == "project" else None
        self._validate_skill(merged["name"], merged["description"], merged["content"], merged["scope"], merged["project"])
        path = self.skill_path(merged["name"], merged["scope"], merged["project"], general_dir)
        boundary = Path(merged["project"]) if merged["scope"] == "project" and merged["project"] else general_dir
        _refuse_links(path, boundary)
        if path.exists():
            if not proposal["overwrite"]:
                raise KnowledgeError(i18n.t("A skill with that name already exists: {}", path))
            backups = self.path.parent / "skill_backups"
            backups.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backups / f"{merged['name']}-{uuid.uuid4().hex[:8]}.md")
        description = " ".join(str(merged["description"]).split()).replace('"', "'")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'---\nname: {merged["name"]}\ndescription: "{description}"\n---\n\n{merged["content"].strip()}\n', encoding="utf-8")
        with self._connection(write=True) as conn:
            conn.execute(
                """UPDATE skill_proposals SET name = ?, description = ?, content = ?, scope = ?, project = ?,
                   status = 'created', path = ?, updated_at = ? WHERE id = ?""",
                (merged["name"], description, merged["content"], merged["scope"], merged["project"], str(path), _now(), proposal_id),
            )
        if not changes.get("keep_memories"):
            for memory_id in filter(None, str(proposal["retire_ids"]).split(",")):
                if self.get(memory_id):
                    self._set_status(memory_id, "discarded")
        done = self.get_skill_proposal(proposal_id)
        assert done is not None
        return done

    # ----- export and import -----------------------------------------------------------------

    def import_memories(self, memories: Sequence[dict[str, Any]], project: str | None) -> tuple[int, int]:
        """Adds the ones not already there; returns how many were added and how many left out."""
        added = skipped = 0
        known = {entry["text"] for entry in self.entries(status="active", project=project)}
        for memory in memories:
            text = str(memory.get("text") or "").strip()
            scope = "general" if memory.get("scope") == "general" else "project"
            if text in known or (scope == "project" and not project):
                skipped += 1
                continue
            try:
                self.add(text, scope=scope, project=project, category=str(memory.get("category") or "otro"),
                         title=str(memory.get("title") or ""), origin="import")
            except KnowledgeError:
                skipped += 1
                continue
            known.add(text)
            added += 1
        return added, skipped
