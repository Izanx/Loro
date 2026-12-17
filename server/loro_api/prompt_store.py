"""SQLite store for reusable user prompts shared across web and Android clients."""

from __future__ import annotations

import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import i18n

MAX_TITLE = 120
MAX_CONTENT = 20_000
MAX_PROJECT = 300


class PromptError(ValueError):
    """Invalid input; safe to expose to the user."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _default_title(content: str) -> str:
    first = content.strip().splitlines()[0] if content.strip() else ""
    first = re.sub(r"\s+", " ", first).strip(" .:-")
    return first if len(first) <= 80 else first[:77].rstrip() + "…"


class PromptStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS prompts (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    project TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_prompts_updated ON prompts(updated_at DESC)")

    @staticmethod
    def _validate(title: str, content: str, project: str) -> tuple[str, str, str]:
        clean_content = (content or "").strip()
        if not clean_content:
            raise PromptError(i18n.t("The prompt content cannot be empty."))
        if len(clean_content) > MAX_CONTENT:
            raise PromptError(i18n.t("The prompt is over the maximum of {} characters.", MAX_CONTENT))
        clean_title = (title or "").strip() or _default_title(clean_content)
        if len(clean_title) > MAX_TITLE:
            clean_title = clean_title[:MAX_TITLE].rstrip()
        clean_project = (project or "").strip()[:MAX_PROJECT]
        return clean_title, clean_content, clean_project

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "content": row["content"],
            "project": row["project"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list(self, project: str | None = None) -> list[dict[str, Any]]:
        self.initialize()
        proj = (project or "").strip()
        with self._conn() as conn:
            if proj:
                rows = conn.execute(
                    """SELECT * FROM prompts
                       WHERE project = '' OR project = ?
                       ORDER BY CASE WHEN project = ? THEN 0 ELSE 1 END, updated_at DESC""",
                    (proj, proj),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM prompts ORDER BY updated_at DESC").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def create(self, title: str, content: str, project: str = "") -> dict[str, Any]:
        clean_title, clean_content, clean_project = self._validate(title, content, project)
        self.initialize()
        now = _now()
        item = {
            "id": uuid.uuid4().hex[:16],
            "title": clean_title,
            "content": clean_content,
            "project": clean_project,
            "created_at": now,
            "updated_at": now,
        }
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO prompts (id, title, content, project, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (item["id"], item["title"], item["content"], item["project"], item["created_at"], item["updated_at"]),
            )
        return item

    def update(self, prompt_id: str, title: str, content: str, project: str | None = None) -> dict[str, Any] | None:
        self.initialize()
        with self._conn() as conn:
            existing = conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone()
            if existing is None:
                return None
            next_project = existing["project"] if project is None else project
            clean_title, clean_content, clean_project = self._validate(title, content, next_project)
            now = _now()
            conn.execute(
                "UPDATE prompts SET title = ?, content = ?, project = ?, updated_at = ? WHERE id = ?",
                (clean_title, clean_content, clean_project, now, prompt_id),
            )
            row = conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def delete(self, prompt_id: str) -> bool:
        self.initialize()
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM prompts WHERE id = ?", (prompt_id,))
        return cur.rowcount > 0
