"""When a conversation or a project was last used, and when an old conversation goes to the archive on its own."""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from .config import atomic_write_text

AUTO_ARCHIVE_SECONDS = 365 * 86400  # a conversation untouched for twelve months is archived


def parse_time(value: object) -> int:
    """Epoch seconds of what an engine calls «modified» (text or number); 0 when it cannot be read."""
    if isinstance(value, (int, float)):
        number = float(value)
        return int(number / 1000 if number > 1e11 else number)
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()  # the engines write local time
    return int(parsed.astimezone(UTC).timestamp())


def is_old(last_used: int, now: float | None = None) -> bool:
    return bool(last_used) and (now or time.time()) - last_used > AUTO_ARCHIVE_SECONDS


class ProjectUse:
    """The last time each project was worked on, kept in one small file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def _read(self) -> dict[str, int]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): int(v) for k, v in data.items() if isinstance(v, (int, float))} if isinstance(data, dict) else {}

    def touch(self, project: str) -> None:
        if not project:
            return
        with self._lock:
            data = self._read()
            data[project] = int(time.time())
            atomic_write_text(self._path, json.dumps(data))

    def all(self) -> dict[str, int]:
        with self._lock:
            return self._read()
