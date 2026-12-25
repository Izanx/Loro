"""Where a long task stands, written down by the agent itself so it can go on after a cut.

One small JSON file per conversation: `<data_dir>/task_state/<engine>/<conversation_id>.json`. Only the agent writes it
(the MCP tool `loro_save_state`, or a text block for engines without MCP): it is never made from the transcript nor
by asking another model, which would spend quota and may invent things. It is delivered back to the agent only after
a cut (see `turn_knowledge`), always with «check it against the code».
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n
from .config import atomic_write_text
from .handoff import redact_secrets

logger = logging.getLogger("loro-api")

VERSION = 1
FOLDER = "task_state"
RETENTION_DAYS = 30
FINISHED_HOURS = 24  # a task marked as finished is kept this long in case it is reopened
MIN_SECONDS_BETWEEN_SAVES = 30.0
MAX_INJECTED_CHARS = 1500
LIMITS = {"goal": 300, "item": 200, "items": 8, "next": 300, "notes": 600}
LISTS = ("done_when", "done", "failed")
# The ids a conversation or an engine may have: checked BEFORE a path is made out of them.
_CONVERSATION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_ENGINE_ID = re.compile(r"[a-z][a-z0-9_-]{0,31}")


class TaskStateError(ValueError):
    """The request cannot be saved (a field of the wrong kind, an id that is not an id)."""


def valid_conversation_id(value: object) -> bool:
    return isinstance(value, str) and _CONVERSATION_ID.fullmatch(value) is not None and ".." not in value


def valid_engine_id(value: object) -> bool:
    return isinstance(value, str) and _ENGINE_ID.fullmatch(value) is not None


@dataclass
class SaveResult:
    state: dict[str, Any]
    trimmed: list[str] = field(default_factory=list)  # what was cut to fit the limits, to tell the agent


def _one_line(value: Any) -> str:
    return " ".join(str(value).split())


class TaskStateStore:
    def __init__(self, data_dir: Path, clock: Any = time.monotonic) -> None:
        self.root = data_dir / FOLDER
        self._clock = clock
        self._last_saved: dict[tuple[str, str], float] = {}
        self.enabled: Callable[[], bool] = lambda: True  # the server wires Settings → Automation → task_state

    # ----- paths -----

    def path(self, engine: str, conversation_id: str) -> Path:
        """The file of a conversation. The ids are validated first: nothing outside the folder can be named."""
        if not valid_engine_id(engine):
            raise TaskStateError(i18n.t("Not a valid engine."))
        if not valid_conversation_id(conversation_id):
            raise TaskStateError(i18n.t("Not a valid conversation."))
        return self.root / engine / f"{conversation_id}.json"

    # ----- reading -----

    def load(self, engine: str, conversation_id: str) -> dict[str, Any] | None:
        """The saved state, or None when there is none, it cannot be read (it is kept aside as `.unreadable`) or its
        ids are not valid. Never raises: a damaged file must not stop a turn."""
        try:
            path = self.path(engine, conversation_id)
        except TaskStateError:
            return None
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError:
            logger.warning("The saved state of a conversation could not be read.")
            return None
        try:
            state = json.loads(raw)
        except ValueError:
            state = None
        if not isinstance(state, dict) or not isinstance(state.get("goal"), str):
            self._set_aside(path)
            return None
        return state

    @staticmethod
    def _set_aside(path: Path) -> None:
        try:
            path.replace(path.with_name(path.name + ".unreadable"))
            logger.warning("A saved task state could not be read; it is kept as %s.unreadable", path.name)
        except OSError:
            logger.warning("A saved task state could not be read nor set aside.")

    # ----- writing -----

    def save(
        self, engine: str, conversation_id: str, args: dict[str, Any], *, model: str = "", workdir: str = "",
        commit: str = "", known_secrets: tuple[str, ...] = (), enforce_rate: bool = True,
    ) -> SaveResult | None:
        """Replace the state of the conversation with what the agent says. Returns None when it was saved a moment ago
        (not an error: the agent keeps working). Raises TaskStateError for a request that cannot be saved."""
        path = self.path(engine, conversation_id)
        key = (engine, conversation_id)
        now = self._clock()
        last = self._last_saved.get(key)
        if enforce_rate and last is not None and now - last < MIN_SECONDS_BETWEEN_SAVES:
            return None
        trimmed: list[str] = []

        def clean(value: Any, limit: int, name: str, *, keep_lines: bool = False) -> str:
            text = str(value).strip() if keep_lines else _one_line(value)
            text = redact_secrets(text, known_secrets=known_secrets)[0]
            if len(text) > limit:
                trimmed.append(name)
                text = text[:limit].rstrip()
            return text

        goal = args.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            raise TaskStateError(i18n.t("Say the goal of the task."))
        if not isinstance(args.get("next"), str):
            raise TaskStateError(i18n.t("Say the next step (empty when the task is finished)."))
        state: dict[str, Any] = {
            "version": VERSION, "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "engine": engine, "model": _one_line(model)[:80], "workdir": workdir, "commit": commit,
            "goal": clean(goal, LIMITS["goal"], "goal"),
        }
        for name in LISTS:
            raw = args.get(name, [])
            if not isinstance(raw, list):
                raise TaskStateError(i18n.t("«{}» must be a list.", name))
            items = [clean(item, LIMITS["item"], name) for item in raw if isinstance(item, str) and item.strip()]
            if len(items) > LIMITS["items"]:
                trimmed.append(name)
                items = items[:LIMITS["items"]]
            state[name] = items
        state["next"] = clean(args["next"], LIMITS["next"], "next")
        notes = args.get("notes", "")
        state["notes"] = clean(notes, LIMITS["notes"], "notes", keep_lines=True) if isinstance(notes, str) else ""
        state["finished"] = is_finished(state)
        atomic_write_text(path, json.dumps(state, ensure_ascii=False, indent=1) + "\n", mode=0o600)
        self._last_saved[key] = now
        return SaveResult(state, list(dict.fromkeys(trimmed)))

    # ----- deleting -----

    def delete(self, engine: str, conversation_id: str) -> bool:
        path = self.path(engine, conversation_id)
        found = path.exists()
        path.unlink(missing_ok=True)
        path.with_name(path.name + ".unreadable").unlink(missing_ok=True)
        self._last_saved.pop((engine, conversation_id), None)
        return found

    def delete_conversation(self, conversation_id: str) -> int:
        """The owner deleted the conversation: its state goes, whatever the engine. Returns how many files went."""
        if not valid_conversation_id(conversation_id) or not self.root.is_dir():
            return 0
        removed = 0
        for folder in self.root.iterdir():
            if folder.is_dir() and valid_engine_id(folder.name):
                try:
                    removed += int(self.delete(folder.name, conversation_id))
                except OSError:
                    logger.warning("A saved task state could not be removed.")
        return removed

    def prune(self, now: datetime | None = None) -> int:
        """Remove what is older than 30 days, and what was marked finished more than 24 hours ago. Returns how many."""
        if not self.root.is_dir():
            return 0
        now = now or datetime.now(UTC)
        removed = 0
        for path in self.root.glob("*/*.json*"):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                age = now - datetime.fromtimestamp(path.stat().st_mtime, UTC)
                limit = timedelta(days=RETENTION_DAYS)
                if path.suffix == ".json" and _finished_flag(path):
                    limit = timedelta(hours=FINISHED_HOURS)
                if age > limit:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        return removed


def _finished_flag(path: Path) -> bool:
    try:
        return bool(json.loads(path.read_text(encoding="utf-8")).get("finished"))
    except (OSError, ValueError, AttributeError):
        return False


def is_finished(state: dict[str, Any]) -> bool:
    """The agent said the task is over: nothing left to do and every criterion met."""
    done = set(state.get("done") or [])
    return not state.get("next") and all(item in done for item in state.get("done_when") or [])


def public_view(state: dict[str, Any]) -> dict[str, Any]:
    """What the clients get: the saved state without the project's folder."""
    return {key: value for key, value in state.items() if key != "workdir"}


def render(state: dict[str, Any], *, changed_files: int | None = None) -> str:
    """The block of the context: short (at most 1500 characters in all) and always asking to check it."""
    commit = str(state.get("commit") or "")
    header = i18n.t("Saved state of this task (from {}{}):", str(state.get("updated_at") or "")[:10],
                    i18n.t(", commit {}", commit[:8]) if commit else "")
    lines = [header, i18n.t("Goal: {}", state.get("goal", ""))]
    for label, key in ((i18n.t("Done"), "done"), (i18n.t("Failed"), "failed")):
        items = state.get(key) or []
        if items:
            lines.append(f"{label}: " + " · ".join(items))
    if state.get("next"):
        lines.append(i18n.t("Next: {}", state["next"]))
    if state.get("notes"):
        lines.append(i18n.t("Notes: {}", " ".join(str(state["notes"]).split())))
    check = i18n.t("Check it against the code before trusting it: it may have changed since then.")
    if changed_files is not None:
        check += " " + i18n.t("{} files changed since that commit.", changed_files)
    body = "\n".join(lines)
    room = MAX_INJECTED_CHARS - len(check) - 1
    if len(body) > room:
        body = body[:max(0, room - 1)].rstrip() + "…"
    return f"{body}\n{check}"
