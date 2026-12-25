"""Store the structured activity that accompanied a completed chat turn."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import proof_book, task_contract

logger = logging.getLogger("loro-api")

KEEP_BYTES = 200_000_000  # of steps: years of normal use
COMPACT_BYTES = 20_000_000  # free space inside the file worth rewriting it for


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


class TurnActivity:
    """What a turn did, plus when: the server measures the times itself, whatever the engine reports."""

    def __init__(self) -> None:
        self.steps: dict[str, dict[str, Any]] = {}
        self.proof: dict[str, Any] | None = None  # the proof book of the answer (proof_book.read)
        self.contract: dict[str, Any] | None = None  # the task contract as this turn left it (task_contract)
        self.started_at = _now()
        self._started_mono = time.monotonic()

    def timing(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "ended_at": _now(),
            "duration_seconds": round(max(0.1, time.monotonic() - self._started_mono), 1),
        }

    def record(self, event: dict[str, Any]) -> None:
        if event.get("type") != "status" or not event.get("tool_name"):
            return
        index = event.get("step_index")
        key = str(index) if index is not None else f"event-{len(self.steps)}"
        step = self.steps.setdefault(
            key, {"kind": "tool", "tool_name": event["tool_name"], "started_at": _now()},
        )
        step["ended_at"] = _now()
        for field in ("detail", "output", "paths", "command", "exit_code", "step_state"):
            value = event.get(field)
            if value is not None and value != "" and value != []:
                step[field] = value


class ActivityStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def save(self, engine: str, conversation_id: str, reply: str, activity: TurnActivity) -> None:
        if not reply:
            return
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY,
                    engine TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    reply TEXT NOT NULL,
                    steps TEXT NOT NULL
                )"""
            )
            if not any(row[1] == "timing" for row in conn.execute("PRAGMA table_info(activity)")):
                conn.execute("ALTER TABLE activity ADD COLUMN timing TEXT NOT NULL DEFAULT ''")
            if not any(row[1] == "proof" for row in conn.execute("PRAGMA table_info(activity)")):
                conn.execute("ALTER TABLE activity ADD COLUMN proof TEXT NOT NULL DEFAULT ''")
            if not any(row[1] == "contract" for row in conn.execute("PRAGMA table_info(activity)")):
                conn.execute("ALTER TABLE activity ADD COLUMN contract TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS activity_thread ON activity(engine, conversation_id, id)"
            )
            conn.execute(
                "INSERT INTO activity(engine, conversation_id, reply, steps, timing, proof, contract) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    engine,
                    conversation_id,
                    _fingerprint(reply),
                    json.dumps(list(activity.steps.values())),
                    json.dumps(activity.timing()),
                    json.dumps(activity.proof) if activity.proof else "",
                    json.dumps(activity.contract) if activity.contract else "",
                ),
            )

    def forget(self, engine: str, conversation_id: str) -> None:
        """The conversation was deleted: the commands and outputs of its turns go too, also from the file."""
        if not self.path.is_file():
            return
        try:
            with closing(sqlite3.connect(self.path)) as conn, conn:
                conn.execute("PRAGMA secure_delete = ON")
                conn.execute("DELETE FROM activity WHERE engine = ? AND conversation_id = ?", (engine, conversation_id))
        except sqlite3.Error:
            logger.warning("Could not delete the activity of a conversation", exc_info=True)

    def prune(self, keep_bytes: int = KEEP_BYTES) -> int:
        """Keeps the newest turns that fit in `keep_bytes` and gives the space back. How many turns went."""
        if not self.path.is_file():
            return 0
        with closing(sqlite3.connect(self.path)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'activity'").fetchone():
                return 0
            with conn:
                gone = conn.execute(
                    """DELETE FROM activity WHERE id IN (SELECT id FROM (
                           SELECT id, SUM(LENGTH(steps) + LENGTH(reply)) OVER (ORDER BY id DESC) AS total FROM activity
                       ) WHERE total > ?)""", (keep_bytes,)).rowcount
            free = conn.execute("PRAGMA freelist_count").fetchone()[0] * conn.execute("PRAGMA page_size").fetchone()[0]
            if free > COMPACT_BYTES:
                conn.execute("VACUUM")
        return max(0, gone)

    def enrich(self, engine: str, conversation_id: str, messages: list[dict[str, Any]]) -> None:
        if not messages or not self.path.is_file():
            return
        with closing(sqlite3.connect(self.path)) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(activity)")}
            proof = "proof" if "proof" in columns else "''"
            contract = "contract" if "contract" in columns else "''"
            rows = conn.execute(
                f"SELECT reply, steps, timing, {proof}, {contract} FROM activity WHERE engine = ? AND conversation_id = ? ORDER BY id DESC",
                (engine, conversation_id),
            ).fetchall()
        activity_index = 0
        for position in range(len(messages) - 1, -1, -1):
            message = messages[position]
            if message.get("role") != "assistant":
                continue
            fingerprint = _fingerprint(message.get("text", ""))
            matches = next(
                (
                    index
                    for index in range(activity_index, len(rows))
                    if rows[index][0] == fingerprint
                ),
                None,
            )
            if matches is not None:
                steps = json.loads(rows[matches][1])
                thoughts = [
                    step for step in message.get("steps", []) if step.get("kind") == "thought"
                ]
                if steps:
                    message["steps"] = thoughts + steps
                timing = json.loads(rows[matches][2] or "{}")
                for field in ("started_at", "duration_seconds"):
                    if timing.get(field) and not message.get(field):
                        message[field] = timing[field]
                if timing.get("ended_at") and not message.get("created_at"):
                    message["created_at"] = timing["ended_at"]
                asked = messages[position - 1] if position > 0 else None
                if asked and asked.get("role") == "user" and timing.get("started_at") and not asked.get("created_at"):
                    asked["created_at"] = timing["started_at"]
                if rows[matches][3] and not message.get("proof"):
                    message["proof"] = proof_book.labelled(json.loads(rows[matches][3]))
                if rows[matches][4] and not message.get("contract"):
                    message["contract"] = task_contract.labelled(json.loads(rows[matches][4]))
                activity_index = matches + 1
