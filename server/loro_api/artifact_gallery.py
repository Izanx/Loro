"""The gallery of a project's artifacts (CAP-23): the files its agents named with an `artifact` event.

Only the reference is kept (path, name, project, conversation, engine, date), never the content: reading goes
through `/fs/artifact`, which decides what may be served. One JSON file of Loro's data folder, owner-only.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

from .config import atomic_write_text

MAX_PER_PROJECT = 200  # the most recent ones stay


def _id(project: str, path: str) -> str:
    return hashlib.sha256(f"{project}\0{path}".encode()).hexdigest()[:16]


class ArtifactGallery:
    """`artifact_gallery.json`: a list of {id, path, name, project, conversation_id, engine, at}."""

    def __init__(self, path: Path, limit: int = MAX_PER_PROJECT) -> None:
        self.path = path
        self.limit = limit
        self._lock = threading.Lock()

    def _all(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [e for e in data if isinstance(e, dict) and e.get("id") and e.get("path") and e.get("project")]

    def _write(self, entries: list[dict[str, Any]]) -> None:
        atomic_write_text(self.path, json.dumps(entries, ensure_ascii=False), mode=0o600)

    def record(self, project: str, path: str, name: str = "", conversation_id: str | None = None,
               engine: str = "", at: int | None = None) -> None:
        """Remember an artifact; the same path in the same project only moves to the top with the new date."""
        if not project or not path:
            return
        entry = {
            "id": _id(project, path), "path": path, "name": name or Path(path).name, "project": project,
            "conversation_id": conversation_id or "", "engine": engine, "at": int(at or time.time()),
        }
        with self._lock:
            entries = [e for e in self._all() if e["id"] != entry["id"]]
            entries.append(entry)
            mine = [e for e in entries if e["project"] == project]
            if len(mine) > self.limit:
                drop = {e["id"] for e in sorted(mine, key=lambda e: int(e.get("at") or 0))[: len(mine) - self.limit]}
                entries = [e for e in entries if e["id"] not in drop]
            self._write(entries)

    def get(self, artifact_id: str) -> dict[str, Any] | None:
        with self._lock:
            return next((e for e in self._all() if e["id"] == artifact_id), None)

    def listing(self, project: str) -> list[dict[str, Any]]:
        """The project's artifacts, newest first, with whether each file still exists and its size."""
        with self._lock:
            mine = [e for e in self._all() if e["project"] == project]
        rows = []
        for entry in sorted(mine, key=lambda e: int(e.get("at") or 0), reverse=True):
            try:
                size = Path(entry["path"]).stat().st_size
                exists = Path(entry["path"]).is_file()
            except OSError:
                size, exists = 0, False
            rows.append({
                "id": entry["id"], "name": entry.get("name") or Path(entry["path"]).name, "path": entry["path"],
                "conversation_id": entry.get("conversation_id") or "", "engine": entry.get("engine") or "",
                "updated_at": int(entry.get("at") or 0), "size": size if exists else 0, "exists": exists,
            })
        return rows

    def remove(self, artifact_id: str) -> bool:
        """Take it off the list; the file stays where it is."""
        with self._lock:
            entries = self._all()
            kept = [e for e in entries if e["id"] != artifact_id]
            if len(kept) == len(entries):
                return False
            self._write(kept)
        return True
