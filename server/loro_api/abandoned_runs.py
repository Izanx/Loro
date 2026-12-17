"""Turns cancelled because nobody answered their permission, kept on disk for «Waiting for you» (AVI-08)."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import atomic_write_text

logger = logging.getLogger("loro-api")

MAX_ABANDONED = 20


class AbandonedRuns:
    def __init__(self, path: Path) -> None:
        self.path = path

    def items(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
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
        self._save([*self.items(), item][-MAX_ABANDONED:])

    def dismiss(self, run_id: str) -> bool:
        items = self.items()
        left = [item for item in items if item["run_id"] != run_id]
        if len(left) == len(items):
            return False
        self._save(left)
        return True
