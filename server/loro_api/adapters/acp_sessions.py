"""Conversations of ACP connectors. ACP has no common way to read history back, so Loro keeps its own copy."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import i18n

_ID = re.compile(r"[0-9a-f]{32}")  # matched with fullmatch: `$` would also take a trailing newline (ORC-19)
HISTORY_LIMIT = 12_000


class SessionStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _path(self, conversation_id: str) -> Path | None:
        return self.folder / f"{conversation_id}.json" if _ID.fullmatch(conversation_id or "") else None

    def get(self, conversation_id: str) -> dict[str, Any] | None:
        path = self._path(conversation_id)
        if path is None or not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def new(self, workdir: str, title: str) -> dict[str, Any]:
        return {"id": uuid.uuid4().hex, "session": "", "workdir": workdir, "title": " ".join(title.split())[:80],
                "modified": "", "messages": []}

    def save(self, record: dict[str, Any]) -> None:
        path = self._path(record["id"])
        if path is None:
            return
        record["modified"] = datetime.now(UTC).isoformat(timespec="seconds")
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, ensure_ascii=False)
        os.replace(tmp, path)

    def all(self) -> list[dict[str, Any]]:
        """Newest first."""
        records = [r for p in self.folder.glob("*.json") if (r := self.get(p.stem))] if self.folder.is_dir() else []
        return sorted(records, key=lambda r: str(r.get("modified")), reverse=True)

    def delete(self, conversation_id: str) -> bool:
        path = self._path(conversation_id)
        if path is None or not path.is_file():
            return False
        path.unlink()
        return True


def recap(messages: list[dict[str, Any]]) -> str:
    """What was said, for an agent that cannot resume its own session. Keeps the most recent part."""
    if not messages:
        return ""
    you, user = i18n.t("You"), i18n.t("User")
    lines = [f"{user if m.get('role') == 'user' else you}: {m.get('text', '')}" for m in messages]
    text = "\n\n".join(lines)[-HISTORY_LIMIT:]
    return i18n.t("Previous conversation, so you can follow the thread:\n\n{}\n\nNew message:\n", text)
