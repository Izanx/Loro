"""Store the structured activity that accompanied a completed chat turn."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


class TurnActivity:
    """What a turn did, plus when: the server measures the times itself, whatever the engine reports."""

    def __init__(self) -> None:
        self.steps: dict[str, dict[str, Any]] = {}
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
            conn.execute(
                "CREATE INDEX IF NOT EXISTS activity_thread ON activity(engine, conversation_id, id)"
            )
            conn.execute(
                "INSERT INTO activity(engine, conversation_id, reply, steps, timing) VALUES (?, ?, ?, ?, ?)",
                (
                    engine,
                    conversation_id,
                    _fingerprint(reply),
                    json.dumps(list(activity.steps.values())),
                    json.dumps(activity.timing()),
                ),
            )

    def enrich(self, engine: str, conversation_id: str, messages: list[dict[str, Any]]) -> None:
        if not messages or not self.path.is_file():
            return
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(
                "SELECT reply, steps, timing FROM activity WHERE engine = ? AND conversation_id = ? ORDER BY id DESC",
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
                activity_index = matches + 1
