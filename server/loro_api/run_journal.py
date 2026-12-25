"""Durable record of agent runs, to recover honestly from a server restart (design doc §5).

Every turn is written down before the CLI starts and closed when it ends. A row still "running"
when the server starts again was cut off: it becomes "interrupted", and its process group is
terminated only if the process still alive is provably the same one (PID *and* start time; a
bare PID may have been reused). Nothing is replayed automatically: the turn may have changed
files, so clients show what is known and let the user decide.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psutil

from . import i18n, project_secrets
from .db_backup import backup_before_migration
from .handoff import redact_secrets
from .quota_errors import had_side_effects

logger = logging.getLogger("loro-api")

SCHEMA_VERSION = 1
TERMINAL_STATES = ("finished", "failed", "cancelled", "interrupted")
PROMPT_PREVIEW_CHARS = 600
START_TIME_TOLERANCE = 1.0  # seconds


RETENTION_DAYS = 60
KILL_GRACE_SECONDS = 3.0  # an orphan that ignores SIGTERM gets SIGKILL after this long


def _now() -> str:
    return datetime.now(UTC).isoformat()


class RunJournal:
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
        try:
            self._initialize()
        except sqlite3.DatabaseError as error:
            # A damaged file must not keep the server from starting: it is kept aside and a new journal begins.
            if "not a database" not in str(error) and "malformed" not in str(error):
                raise
            aside = self.path.with_name(self.path.name + ".unreadable")
            self.path.replace(aside)
            logger.warning("The run journal could not be read; it is kept as %s and a new one starts", aside.name)
            self._initialize()

    def _initialize(self) -> None:
        with self._connection(write=True) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Run journal schema {version} is newer than {SCHEMA_VERSION}")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                conn.execute(
                    """CREATE TABLE runs (
                        id TEXT PRIMARY KEY,
                        kind TEXT NOT NULL,
                        engine TEXT NOT NULL,
                        conversation_id TEXT,
                        task_id TEXT,
                        workdir TEXT,
                        prompt TEXT NOT NULL DEFAULT '',
                        pid INTEGER,
                        process_started REAL,
                        state TEXT NOT NULL,
                        had_effects INTEGER NOT NULL DEFAULT 0,
                        acknowledged INTEGER NOT NULL DEFAULT 0,
                        started_at TEXT NOT NULL,
                        ended_at TEXT
                    )"""
                )
                conn.execute("CREATE INDEX runs_state ON runs(state, acknowledged)")
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def start(
        self, *, engine: str, conversation_id: str | None, workdir: str | None, prompt: str,
        kind: str = "chat", task_id: str | None = None,
    ) -> str:
        run_id = uuid.uuid4().hex
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO runs (id, kind, engine, conversation_id, task_id, workdir, prompt, state, started_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?)""",
                (run_id, kind, engine, conversation_id or None, task_id, workdir,
                 redact_secrets(prompt[:PROMPT_PREVIEW_CHARS], known_secrets=project_secrets.known_with(""))[0], _now()),
            )
        return run_id

    def attach_process(self, run_id: str, pid: int) -> None:
        try:
            started = psutil.Process(pid).create_time()
        except (psutil.Error, OSError):
            return
        with self._connection(write=True) as conn:
            conn.execute("UPDATE runs SET pid = ?, process_started = ? WHERE id = ?", (pid, started, run_id))

    def set_conversation(self, run_id: str, conversation_id: str) -> None:
        with self._connection(write=True) as conn:
            conn.execute("UPDATE runs SET conversation_id = ? WHERE id = ?", (conversation_id, run_id))

    def mark_effects(self, run_id: str) -> None:
        with self._connection(write=True) as conn:
            conn.execute("UPDATE runs SET had_effects = 1 WHERE id = ?", (run_id,))

    def finish(self, run_id: str, state: str) -> None:
        if state not in TERMINAL_STATES:
            raise ValueError(f"Unknown run state: {state}")
        with self._connection(write=True) as conn:
            conn.execute(
                "UPDATE runs SET state = ?, ended_at = ? WHERE id = ? AND state = 'running'",
                (state, _now(), run_id),
            )

    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return dict(row) if row else None

    def interrupted(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT * FROM runs WHERE state = 'interrupted' AND acknowledged = 0
                   ORDER BY started_at DESC LIMIT ?""",
                (limit,),
            )
            return [dict(r) for r in rows]

    def history(self, limit: int, before: str = "") -> list[dict[str, Any]]:
        """Every turn, newest first; `before` (a `started_at`) asks for the page after the one already shown."""
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE (? = '' OR started_at < ?) ORDER BY started_at DESC LIMIT ?",
                (before, before, limit),
            )
            return [dict(r) for r in rows]

    def last_state(self, engine: str, conversation_id: str) -> str | None:
        """How the last turn of a conversation that is no longer running ended (`finished`, `failed`, `cancelled`,
        `interrupted`), or None when the journal has none."""
        with self._connection() as conn:
            row = conn.execute(
                """SELECT state FROM runs WHERE engine = ? AND conversation_id = ? AND state != 'running'
                   ORDER BY started_at DESC LIMIT 1""",
                (engine, conversation_id),
            ).fetchone()
            return str(row["state"]) if row else None

    def acknowledge(self, run_id: str) -> bool:
        with self._connection(write=True) as conn:
            return conn.execute("UPDATE runs SET acknowledged = 1 WHERE id = ?", (run_id,)).rowcount > 0

    def recover(self) -> list[dict[str, Any]]:
        """At startup: close runs the previous server left open and stop their orphans."""
        with self._connection(write=True) as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM runs WHERE state = 'running'")]
            conn.execute("UPDATE runs SET state = 'interrupted', ended_at = ? WHERE state = 'running'", (_now(),))
            # The journal only needs recent turns: finished ones older than this go (and with them the prompt start).
            cutoff = (datetime.now(UTC) - timedelta(days=RETENTION_DAYS)).isoformat()
            conn.execute("DELETE FROM runs WHERE state != 'running' AND ended_at IS NOT NULL AND ended_at < ?", (cutoff,))
        for row in rows:
            if row["pid"] and row["process_started"]:
                terminate_if_same(int(row["pid"]), float(row["process_started"]))
            logger.warning(
                "Turn interrupted by a server restart: %s %s (%s)",
                row["engine"], row["conversation_id"] or i18n.t("new conversation"), row["id"],
            )
        return rows


def _kill_later(pgid: int) -> None:
    """SIGKILL for whatever of the group is still there after the grace period (ORC-15)."""
    def kill() -> None:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    timer = threading.Timer(KILL_GRACE_SECONDS, kill)
    timer.daemon = True
    timer.start()


def terminate_if_same(pid: int, started: float) -> bool:
    """Terminate the run's process group only if `pid` is still the process we launched."""
    try:
        proc = psutil.Process(pid)
        if abs(proc.create_time() - started) > START_TIME_TOLERANCE:
            return False  # the PID now belongs to another process
        if os.name == "posix":
            try:
                if os.getpgid(pid) == pid:  # adapters start the CLI as a group leader
                    os.killpg(pid, signal.SIGTERM)
                    logger.warning("Stopped orphan process group %d", pid)
                    _kill_later(pid)
                    return True
            except (ProcessLookupError, PermissionError):
                return False
        for child in proc.children(recursive=True):
            child.terminate()
        proc.terminate()
        logger.warning("Stopped orphan process %d", pid)
        return True
    except (psutil.Error, OSError):
        return False


class TrackedRun:
    """Follows one turn's events and keeps its journal row up to date."""

    def __init__(self, journal: RunJournal, runtime: dict[str, Any], run_id: str) -> None:
        self.journal = journal
        self.runtime = runtime
        self.run_id = run_id
        self._pid_recorded = False
        self._effects = False
        self._state: str | None = None
        # FAB84-14: the PID goes into the journal when the process starts, not at the first line it writes, so a CLI
        # that is silent when the server dies is still found and stopped by recover().
        runtime["journal_note_process"] = self.note_process

    def note_process(self, proc: Any) -> None:
        pid = getattr(proc, "pid", None)
        if pid and not self._pid_recorded:
            self._pid_recorded = True
            try:
                self.journal.attach_process(self.run_id, int(pid))
            except Exception:
                self._pid_recorded = False

    async def observe(self, ev: dict[str, Any]) -> None:
        try:
            await self._observe(ev)
        except sqlite3.Error:  # a full disk: the engine goes on working, so its answer must go on too
            logger.warning("Could not note the progress of turn %s", self.run_id, exc_info=True)

    async def _observe(self, ev: dict[str, Any]) -> None:
        if not self._pid_recorded:
            proc = self.runtime.get("active_proc")
            pid = getattr(proc, "pid", None)
            if pid:
                self._pid_recorded = True
                await asyncio.to_thread(self.journal.attach_process, self.run_id, int(pid))
        kind = ev.get("type")
        if kind == "init" and ev.get("conversation_id"):
            await asyncio.to_thread(self.journal.set_conversation, self.run_id, str(ev["conversation_id"]))
        elif kind == "status" and not self._effects and had_side_effects([ev]):
            self._effects = True
            await asyncio.to_thread(self.journal.mark_effects, self.run_id)
        elif kind == "done":
            self._state = "finished"
            if ev.get("conversation_id"):
                await asyncio.to_thread(self.journal.set_conversation, self.run_id, str(ev["conversation_id"]))
        elif kind == "error":
            self._state = "failed"
        elif kind == "cancelled":
            self._state = "cancelled"

    def close(self) -> None:
        """A turn that ends without a final event was cut off: say so, never claim it finished."""
        try:
            self.journal.finish(self.run_id, self._state or "interrupted")
        except sqlite3.Error:
            logger.warning("Could not close the record of turn %s", self.run_id)
