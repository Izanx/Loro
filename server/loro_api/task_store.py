"""Durable task lineage and idempotent relay requests.

This store shares the activity database but never changes ActivityStore's table.
It owns durable relay transitions; the server launches agents after claiming a request.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .db_backup import backup_before_migration

SCHEMA_VERSION = 3


def _now() -> str:
    return datetime.now(UTC).isoformat()


class TaskStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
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
                raise RuntimeError(f"Task database schema {version} is newer than {SCHEMA_VERSION}")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                conn.executescript(
                    """
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS tasks (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        goal TEXT NOT NULL,
                        scope TEXT NOT NULL CHECK(scope IN ('general', 'project')),
                        project TEXT,
                        status TEXT NOT NULL DEFAULT 'active',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS task_conversations (
                        task_id TEXT NOT NULL REFERENCES tasks(id),
                        engine TEXT NOT NULL,
                        conversation_id TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('origin', 'relay', 'orchestrator')),
                        created_at TEXT NOT NULL,
                        PRIMARY KEY(engine, conversation_id)
                    );
                    CREATE INDEX IF NOT EXISTS task_conversations_task
                        ON task_conversations(task_id, created_at);
                    CREATE TABLE IF NOT EXISTS task_events (
                        event_id TEXT PRIMARY KEY,
                        task_id TEXT NOT NULL REFERENCES tasks(id),
                        seq INTEGER NOT NULL,
                        idempotency_key TEXT,
                        type TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        UNIQUE(task_id, seq),
                        UNIQUE(task_id, idempotency_key)
                    );
                    CREATE TABLE IF NOT EXISTS relay_requests (
                        request_id TEXT PRIMARY KEY,
                        task_id TEXT NOT NULL REFERENCES tasks(id),
                        source_engine TEXT NOT NULL,
                        source_conversation_id TEXT NOT NULL,
                        target_engine TEXT NOT NULL,
                        state TEXT NOT NULL DEFAULT 'pending',
                        target_conversation_id TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    PRAGMA user_version = 1;
                    COMMIT;
                    """
                )
                version = 1
            if version == 1:
                # executescript committed v1; reopen a transaction so all v2 columns
                # and the version bump succeed or roll back together.
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                conn.execute("ALTER TABLE relay_requests ADD COLUMN approved_packet TEXT")
                conn.execute("ALTER TABLE relay_requests ADD COLUMN packet_sha256 TEXT")
                conn.execute("ALTER TABLE relay_requests ADD COLUMN target_model TEXT")
                conn.execute("ALTER TABLE relay_requests ADD COLUMN target_effort TEXT")
                conn.execute("ALTER TABLE relay_requests ADD COLUMN target_workdir TEXT")
                conn.execute(
                    """UPDATE relay_requests SET state = 'interrupted'
                       WHERE approved_packet IS NULL AND state IN ('pending', 'running')"""
                )
                conn.execute("PRAGMA user_version = 2")
                version = 2
            if version == 2:
                conn.execute("ALTER TABLE relay_requests ADD COLUMN title TEXT")
                conn.execute("ALTER TABLE relay_requests ADD COLUMN goal TEXT")
                conn.execute(
                    """UPDATE relay_requests SET state = 'interrupted'
                       WHERE title IS NULL AND state IN ('pending', 'running')"""
                )
                conn.execute("PRAGMA user_version = 3")

    def create_task(
        self, title: str, goal: str, *, scope: str = "general", project: str | None = None
    ) -> dict[str, Any]:
        if scope not in {"general", "project"} or (scope == "project" and not project):
            raise ValueError("Project tasks require a project path")
        if not title.strip() or not goal.strip():
            raise ValueError("Task title and goal are required")
        task_id = uuid.uuid4().hex
        stamp = _now()
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO tasks(id, title, goal, scope, project, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'active', ?, ?)""",
                (task_id, title.strip(), goal.strip(), scope, project, stamp, stamp),
            )
        result = self.get_task(task_id)
        assert result is not None
        return result

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            return dict(row) if row is not None else None

    def task_for_conversation(self, engine: str, conversation_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """SELECT tasks.* FROM tasks JOIN task_conversations AS tc ON tc.task_id = tasks.id
                   WHERE tc.engine = ? AND tc.conversation_id = ?""",
                (engine, conversation_id),
            ).fetchone()
            return dict(row) if row is not None else None

    def list_task_conversations(self, task_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT engine, conversation_id, role, created_at
                   FROM task_conversations WHERE task_id = ? ORDER BY created_at, rowid""",
                (task_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def ensure_task_for_conversation(
        self, engine: str, conversation_id: str, title: str, goal: str, *,
        scope: str = "general", project: str | None = None,
    ) -> dict[str, Any]:
        """Create and link once, including when two clients retry the same request."""
        if not engine or not conversation_id or not title.strip() or not goal.strip():
            raise ValueError("Conversation, title and goal are required")
        if scope not in {"general", "project"} or (scope == "project" and not project):
            raise ValueError("Project tasks require a project path")
        with self._connection(write=True) as conn:
            existing = conn.execute(
                """SELECT tasks.* FROM tasks JOIN task_conversations AS tc ON tc.task_id = tasks.id
                   WHERE tc.engine = ? AND tc.conversation_id = ?""",
                (engine, conversation_id),
            ).fetchone()
            if existing is not None:
                return dict(existing)
            task_id = uuid.uuid4().hex
            stamp = _now()
            conn.execute(
                """INSERT INTO tasks(id, title, goal, scope, project, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'active', ?, ?)""",
                (task_id, title.strip(), goal.strip(), scope, project, stamp, stamp),
            )
            conn.execute(
                """INSERT INTO task_conversations
                   (task_id, engine, conversation_id, role, created_at)
                   VALUES (?, ?, ?, 'origin', ?)""",
                (task_id, engine, conversation_id, stamp),
            )
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            assert row is not None
            return dict(row)

    def link_conversation(
        self, task_id: str, engine: str, conversation_id: str, role: str
    ) -> None:
        if role not in {"origin", "relay", "orchestrator"}:
            raise ValueError("Invalid conversation role")
        if not engine or not conversation_id:
            raise ValueError("Engine and conversation ID are required")
        with self._connection(write=True) as conn:
            current = conn.execute(
                """SELECT task_id, role FROM task_conversations
                   WHERE engine = ? AND conversation_id = ?""",
                (engine, conversation_id),
            ).fetchone()
            if current is not None:
                if current["task_id"] != task_id or current["role"] != role:
                    raise ValueError("Conversation is already linked to a different task or role")
                return
            conn.execute(
                """INSERT INTO task_conversations
                   (task_id, engine, conversation_id, role, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (task_id, engine, conversation_id, role, _now()),
            )

    def prune_events(self, task_id: str, event_type: str, keep: int) -> None:
        """Keeps only the newest `keep` events of one type in a task (an event for every tool call would grow for ever)."""
        with self._connection(write=True) as conn:
            conn.execute(
                """DELETE FROM task_events WHERE task_id = ? AND type = ? AND seq NOT IN (
                       SELECT seq FROM task_events WHERE task_id = ? AND type = ? ORDER BY seq DESC LIMIT ?)""",
                (task_id, event_type, task_id, event_type, keep),
            )

    def append_event(
        self, task_id: str, event_type: str, payload: dict[str, Any], *,
        idempotency_key: str | None = None, event_id: str | None = None,
    ) -> dict[str, Any]:
        if not event_type:
            raise ValueError("Event type is required")
        if idempotency_key is None and event_id is None:
            raise ValueError("An idempotency key or stable event ID is required")
        stable_id = event_id or uuid.uuid4().hex
        with self._connection(write=True) as conn:
            existing = conn.execute(
                """SELECT * FROM task_events WHERE event_id = ? OR
                   (task_id = ? AND idempotency_key = ?)""",
                (stable_id, task_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                if existing["task_id"] != task_id or existing["type"] != event_type or (
                    json.loads(existing["payload_json"]) != payload
                ):
                    raise ValueError("Idempotency key reused for a different event")
                return dict(existing)
            seq = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM task_events WHERE task_id = ?", (task_id,)
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO task_events
                   (event_id, task_id, seq, idempotency_key, type, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (stable_id, task_id, seq, idempotency_key, event_type,
                 json.dumps(payload, ensure_ascii=False), _now()),
            )
            row = conn.execute(
                "SELECT * FROM task_events WHERE event_id = ?", (stable_id,)
            ).fetchone()
            assert row is not None
            return dict(row)

    @staticmethod
    def _record_relay_event(
        conn: sqlite3.Connection, task_id: str, request_id: str,
        state: str, payload: dict[str, Any],
    ) -> None:
        """Append a transition in the same transaction as its relay state change."""
        key = f"relay:{request_id}:{state}"
        seq = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM task_events WHERE task_id = ?",
            (task_id,),
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO task_events
               (event_id, task_id, seq, idempotency_key, type, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uuid.uuid4().hex, task_id, seq, key, f"relay_{state}",
             json.dumps(payload, ensure_ascii=False), _now()),
        )

    def begin_relay(
        self, request_id: str, task_id: str, source_engine: str,
        source_conversation_id: str, target_engine: str, *, approved_packet: str,
        target_model: str | None = None, target_effort: str | None = None,
        target_workdir: str | None = None, title: str | None = None,
        goal: str | None = None,
    ) -> dict[str, Any]:
        if not all((request_id, task_id, source_engine, source_conversation_id, target_engine)):
            raise ValueError("Relay identifiers are required")
        if not approved_packet.strip() or len(approved_packet) > 50_000:
            raise ValueError("Approved relay packet must contain at most 50,000 characters")
        digest = hashlib.sha256(approved_packet.encode("utf-8")).hexdigest()
        with self._connection(write=True) as conn:
            row = conn.execute(
                "SELECT * FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            if row is not None:
                if (row["task_id"], row["source_engine"], row["source_conversation_id"],
                    row["target_engine"], row["packet_sha256"], row["target_model"],
                    row["target_effort"], row["target_workdir"], row["title"],
                    row["goal"]) != (
                    task_id, source_engine, source_conversation_id, target_engine,
                    digest, target_model, target_effort, target_workdir, title, goal
                ):
                    raise ValueError("Request ID reused for a different relay")
                return dict(row)
            stamp = _now()
            conn.execute(
                """INSERT INTO relay_requests
                   (request_id, task_id, source_engine, source_conversation_id,
                    target_engine, approved_packet, packet_sha256, target_model,
                    target_effort, target_workdir, title, goal, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (request_id, task_id, source_engine, source_conversation_id,
                 target_engine, approved_packet, digest, target_model, target_effort,
                 target_workdir, title, goal, stamp, stamp),
            )
            self._record_relay_event(
                conn, task_id, request_id, "pending",
                {"source_engine": source_engine, "source_conversation_id": source_conversation_id,
                 "target_engine": target_engine},
            )
            row = conn.execute(
                "SELECT * FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            assert row is not None
            return dict(row)

    def get_relay(self, request_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            return dict(row) if row is not None else None

    def claim_relay(self, request_id: str) -> bool:
        """Only one caller may launch the target; a retry must not run it twice."""
        with self._connection(write=True) as conn:
            changed = conn.execute(
                """UPDATE relay_requests SET state = 'running', updated_at = ?
                   WHERE request_id = ? AND state = 'pending'""",
                (_now(), request_id),
            ).rowcount
            if changed:
                row = conn.execute(
                    "SELECT task_id FROM relay_requests WHERE request_id = ?", (request_id,)
                ).fetchone()
                assert row is not None
                self._record_relay_event(conn, row["task_id"], request_id, "running", {})
            if not changed and conn.execute(
                "SELECT 1 FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone() is None:
                raise ValueError("Unknown relay request")
            return bool(changed)

    def fail_relay(self, request_id: str) -> dict[str, Any]:
        """Record a failed launch without permitting an implicit replay."""
        with self._connection(write=True) as conn:
            changed = conn.execute(
                """UPDATE relay_requests SET state = 'failed', updated_at = ?
                   WHERE request_id = ? AND state = 'running'""",
                (_now(), request_id),
            ).rowcount
            row = conn.execute(
                "SELECT * FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown relay request")
            if changed:
                self._record_relay_event(
                    conn, row["task_id"], request_id, "failed", {}
                )
            return dict(row)

    def note_relay_conversation(self, request_id: str, conversation_id: str) -> None:
        """Keep the partial target ID so an interrupted run can be inspected."""
        if not conversation_id:
            return
        with self._connection(write=True) as conn:
            changed = conn.execute(
                """UPDATE relay_requests SET target_conversation_id = ?, updated_at = ?
                   WHERE request_id = ? AND state = 'running'""",
                (conversation_id, _now(), request_id),
            ).rowcount
            if not changed and conn.execute(
                "SELECT 1 FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone() is None:
                raise ValueError("Unknown relay request")

    def complete_relay(self, request_id: str, conversation_id: str) -> dict[str, Any]:
        if not conversation_id:
            raise ValueError("Target conversation ID is required")
        with self._connection(write=True) as conn:
            row = conn.execute(
                "SELECT * FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown relay request")
            if row["state"] == "completed" and row["target_conversation_id"] == conversation_id:
                return dict(row)
            if row["state"] != "running":
                raise ValueError(f"Cannot complete relay in state {row['state']}")
            linked = conn.execute(
                """SELECT task_id, role FROM task_conversations
                   WHERE engine = ? AND conversation_id = ?""",
                (row["target_engine"], conversation_id),
            ).fetchone()
            if linked is not None and (
                linked["task_id"] != row["task_id"] or linked["role"] != "relay"
            ):
                raise ValueError("Target conversation is already linked elsewhere")
            if linked is None:
                conn.execute(
                    """INSERT INTO task_conversations
                       (task_id, engine, conversation_id, role, created_at)
                       VALUES (?, ?, ?, 'relay', ?)""",
                    (row["task_id"], row["target_engine"], conversation_id, _now()),
                )
            conn.execute(
                """UPDATE relay_requests SET state = 'completed',
                   target_conversation_id = ?, updated_at = ? WHERE request_id = ?""",
                (conversation_id, _now(), request_id),
            )
            self._record_relay_event(
                conn, row["task_id"], request_id, "completed",
                {"target_conversation_id": conversation_id},
            )
            result = conn.execute(
                "SELECT * FROM relay_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            assert result is not None
            return dict(result)

    def interrupt_running_relays(self) -> int:
        """Mark work with unknown external effects; never auto-replay after restart."""
        with self._connection(write=True) as conn:
            running = conn.execute(
                "SELECT request_id, task_id FROM relay_requests WHERE state = 'running'"
            ).fetchall()
            changed = conn.execute(
                """UPDATE relay_requests SET state = 'interrupted', updated_at = ?
                   WHERE state = 'running'""",
                (_now(),),
            ).rowcount
            for row in running:
                self._record_relay_event(
                    conn, row["task_id"], row["request_id"], "interrupted", {}
                )
            return changed
