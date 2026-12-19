"""Turns cancelled because nobody answered their permission, kept on disk for «Waiting for you» (AVI-08)."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import atomic_write_text
from .json_store import StoreUnreadable, read_store

logger = logging.getLogger("loro-api")

MAX_ABANDONED = 20


class AbandonedRuns:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()  # several turns end at once: read-modify-write must not interleave

    def items(self) -> list[dict[str, Any]]:
        try:
            data = read_store(self.path)
        except StoreUnreadable:  # the broken bytes stay next to it as `.unreadable`; the next note starts a new list
            logger.warning("Could not read %s", self.path.name)
            return []
        return [item for item in data if isinstance(item, dict) and item.get("run_id")] if isinstance(data, list) else []

    def _save(self, items: list[dict[str, Any]]) -> None:
        try:
            atomic_write_text(self.path, json.dumps(items, ensure_ascii=False), mode=0o600)
        except OSError:
            logger.warning("Could not write %s", self.path.name)

    def add(self, *, detail: str, conversation_id: str | None, engine: str | None) -> None:
        item = {"run_id": uuid.uuid4().hex, "detail": detail[:120], "conversation_id": conversation_id,
                "engine": engine, "at": datetime.now(UTC).isoformat()}
        with self._lock:
            self._save([*self.items(), item][-MAX_ABANDONED:])

    def dismiss(self, run_id: str) -> bool:
        with self._lock:
            items = self.items()
            left = [item for item in items if item["run_id"] != run_id]
            if len(left) == len(items):
                return False
            self._save(left)
            return True
