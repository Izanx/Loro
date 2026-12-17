"""What the owner keeps beside a conversation (54): free-text notes, the summary and the automatic-title helpers.

Notes and summaries are private: they live in one JSON file of Loro's data folder (owner-only permissions), never in
the logs, the security log or the webhook, and are sent to an engine only when the owner turned that on for the
conversation. The summary is built on demand and costs nothing unless the owner asks for the engine-written one.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import i18n
from .config import atomic_write_text
from .json_store import StoreUnreadable, read_store
from .knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN

logger = logging.getLogger(__name__)

MAX_NOTES = 4_000
MAX_SUMMARY = 1_200
MAX_TITLE = 60
MAX_CONVERSATIONS = 5_000  # a sane ceiling for the file: the oldest entries without notes go first

_MARKDOWN = re.compile(r"[*_`#>~|]+|^\s*(?:[-+]|\d+[.)])\s+|\[([^\]]*)\]\([^)]*\)")


def significant_line(text: str) -> str:
    """The first line of `text` that says something, without Markdown marks (empty when there is none)."""
    in_fence = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        line = _MARKDOWN.sub(lambda found: found.group(1) or "", raw).strip()
        line = re.sub(r"https?://\S+", "", line)
        line = " ".join(line.split())
        if len(line) >= 3:
            return line
    return ""


def heuristic_title(first_message: str) -> str:
    """A short title from the user's first message: its first meaningful line, cut at ~60 characters on a word."""
    line = significant_line(first_message).strip(" \t.,;:!?¡¿\"'")
    if len(line) <= MAX_TITLE:
        return line
    cut = line[:MAX_TITLE].rsplit(" ", 1)[0] if " " in line[:MAX_TITLE] else line[:MAX_TITLE]
    return cut.rstrip(" ,;:.") + "…"


def local_summary(messages: list[dict[str, Any]]) -> str:
    """A summary without asking any model: what was asked first and where the conversation ended."""
    turns = [m for m in messages if isinstance(m.get("text"), str) and m["text"].strip()]
    users = [m for m in turns if m.get("role") == "user"]
    replies = [m for m in turns if m.get("role") == "assistant"]
    lines: list[str] = []
    if users:
        lines.append(i18n.t("Started with: {}", _clip(significant_line(users[0]["text"]), 220)))
        if len(users) > 1:
            lines.append(i18n.t("Latest request: {}", _clip(significant_line(users[-1]["text"]), 220)))
    if replies:
        last = _clip(significant_line(replies[-1]["text"]), 280)
        if last:
            lines.append(i18n.t("Last answer: {}", last))
    lines.append(i18n.t("{} messages in total.", len(turns)))
    return "\n".join(lines)[:MAX_SUMMARY]


def summary_request(messages: list[dict[str, Any]]) -> tuple[str, str]:
    """(instruction, transcript) for the model: the caller wraps the transcript as untrusted data."""
    transcript = "\n\n".join(
        f"{'User' if m.get('role') == 'user' else 'Assistant'}: {str(m.get('text') or '')[:1_500]}"
        for m in messages[-24:] if str(m.get("text") or "").strip()
    )[-14_000:]
    instruction = i18n.t(
        "Summarise this conversation in two to four short lines: what was discussed and what was decided or "
        "left pending. Answer only with the summary, in {}, without headings.",
        i18n.tr("Spanish", "English"),
    )
    return instruction, transcript


def notes_block(notes: str) -> str:
    """The hidden context block that puts the owner's notes at the start of a turn."""
    return (f"{CONTEXT_OPEN}\n"
            + i18n.t("The user keeps these notes for this conversation; take them into account:")
            + f"\n{notes.strip()}\n{CONTEXT_CLOSE}\n\n")


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class ConversationNotes:
    """`conversation_notes.json`: {conversation id: {notes, include, summary, summary_source, summary_at}}."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _all(self, *, strict: bool = False) -> dict[str, dict[str, Any]]:
        """Every entry. A file that cannot be read reads as empty, except with `strict` (before saving), which raises."""
        try:
            data = read_store(self.path)
        except StoreUnreadable:
            if strict:
                raise
            logger.exception("conversation_notes.json could not be read")
            return {}
        if not isinstance(data, dict):
            return {}
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}

    def _write(self, data: dict[str, dict[str, Any]]) -> None:
        if len(data) > MAX_CONVERSATIONS:
            for key in [k for k, v in data.items() if not v.get("notes")][: len(data) - MAX_CONVERSATIONS]:
                data.pop(key)
        atomic_write_text(self.path, json.dumps(data, ensure_ascii=False), mode=0o600)

    def get(self, cid: str) -> dict[str, Any]:
        with self._lock:
            entry = self._all().get(cid, {})
        return {
            "notes": str(entry.get("notes") or ""),
            "include_notes": bool(entry.get("include")),
            "summary": str(entry.get("summary") or ""),
            "summary_source": str(entry.get("summary_source") or ""),
            "summary_at": str(entry.get("summary_at") or ""),
        }

    def brief(self) -> dict[str, dict[str, Any]]:
        """For the list: whether each conversation has notes and its summary (never the notes themselves)."""
        with self._lock:
            return {
                cid: {"has_notes": bool(e.get("notes")), "summary": str(e.get("summary") or "")}
                for cid, e in self._all().items() if e.get("notes") or e.get("summary")
            }

    def notes_for_turn(self, cid: str) -> str:
        """The notes to put at the start of a turn: empty unless the owner turned that on."""
        entry = self.get(cid)
        return entry["notes"] if entry["include_notes"] else ""

    def _update(self, cid: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            data = self._all(strict=True)
            entry = {**data.get(cid, {}), **fields}
            if entry.get("notes") or entry.get("summary"):
                data[cid] = entry
            else:
                data.pop(cid, None)
            self._write(data)
        return self.get(cid)

    def set_notes(self, cid: str, notes: str | None, include: bool | None) -> dict[str, Any]:
        fields: dict[str, Any] = {}
        if notes is not None:
            fields["notes"] = notes.strip()
        if include is not None:
            fields["include"] = include
        return self._update(cid, **fields) if fields else self.get(cid)

    def set_summary(self, cid: str, summary: str, source: str) -> dict[str, Any]:
        return self._update(
            cid, summary=summary.strip()[:MAX_SUMMARY], summary_source=source,
            summary_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )

    def forget(self, cid: str) -> None:
        with self._lock:
            data = self._all(strict=True)
            if data.pop(cid, None) is not None:
                self._write(data)
