"""Prompts that run on their own (AUT-01): once, daily, weekly or every few hours, in the computer's time.

Each run works in a copy of the project, so what it changes waits for the user. A run missed while the
computer slept happens once on waking, not once per missed time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar, cast

from . import i18n, team_posts
from .config import atomic_write_text
from .git_safe import hardened
from .json_store import StoreUnreadable, read_store
from .knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN

logger = logging.getLogger(__name__)

KINDS = ("once", "daily", "weekly", "hours", "event")  # «event»: a post that acts only when something happens
MAX_TASKS = 50


def next_run(task: dict[str, Any], now: datetime) -> datetime | None:
    """The next time after `now` the task is due; None when a one-off is already past or it has no time at all."""
    kind = task["kind"]
    if kind == "event":
        return None
    if kind == "hours":
        if now.tzinfo is not None:
            return now + timedelta(hours=int(task["every"]))
        # Real hours: the night the clock changes, local time without a zone would be one hour off (ORQ-12).
        return (now.astimezone() + timedelta(hours=int(task["every"]))).astimezone().replace(tzinfo=None)
    if kind == "once":
        at = datetime.fromisoformat(str(task["at"]))
        return at if at > now else None
    hour, minute = (int(part) for part in str(task["time"]).split(":"))
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if kind == "weekly":
        due += timedelta(days=(int(task["weekday"]) - due.weekday()) % 7)
        return due if due > now else due + timedelta(days=7)
    return due if due > now else due + timedelta(days=1)


def _untracked_marks(project: str) -> list[bytes]:
    try:
        listed = subprocess.run(["git", "-C", project, "ls-files", "--others", "--exclude-standard", "-z"],
                                capture_output=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    marks = []
    for name in filter(None, listed.split(b"\0")):
        try:
            found = os.stat(os.path.join(os.fsencode(project), name), follow_symlinks=False)
        except OSError:
            continue
        marks.append(b"%s %d %d" % (name, found.st_size, found.st_mtime_ns))
    return marks


def project_fingerprint(project: str) -> str:
    """66: what the project's folder holds right now (the commit and every uncommitted change), as a short hash.

    Reading only, a few Git calls: it costs no quota. Empty when Git cannot tell.
    """
    parts = []
    for args in (("rev-parse", "HEAD"), ("status", "--porcelain=v1", "-uall"), ("diff", "HEAD")):
        try:
            done = subprocess.run(["git", "-C", project, *hardened(project, args)],
                                  capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return ""
        if done.returncode != 0 and args[0] != "diff":  # a repository without commits has no diff against HEAD
            return ""
        parts.append(done.stdout)
        if args[0] == "status" and b"?? " in done.stdout:  # Git names a new file but does not say it was edited since
            parts += _untracked_marks(project)
    return hashlib.sha256(b"\0".join(parts)).hexdigest()[:16]


def validate(task: dict[str, Any], now: datetime) -> None:
    kind = task.get("kind")
    if kind not in KINDS or not str(task.get("prompt") or "").strip():
        raise ValueError(i18n.t("A task needs something to ask and when to run."))
    if kind == "event":  # only a post, and only with something that wakes it
        if not str(task.get("name") or "").strip() or not team_posts.events_of(task.get("events")):
            raise ValueError(i18n.t("Choose what wakes the post."))
        return
    try:
        if kind in ("daily", "weekly") and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(task.get("time"))):
            raise ValueError
        if kind == "weekly" and int(task.get("weekday", -1)) not in range(7):
            raise ValueError
        if kind == "hours" and int(task.get("every") or 0) not in range(1, 24 * 31):
            raise ValueError
        if next_run(task, now) is None:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError(i18n.t("Check the date, time or interval of the task.")) from exc


_F = TypeVar("_F", bound=Callable[..., Any])


def _locked(method: _F) -> _F:
    """A read-modify-write of the whole list: one thread at a time, or the last writer erases the others (ORC-08)."""
    @wraps(method)
    def wrapper(self: ScheduleStore, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return method(self, *args, **kwargs)
    return cast(_F, wrapper)


class ScheduleStore:
    def __init__(self, path: Path) -> None:
        self._lock = threading.RLock()
        self.path = path
        self.unreadable = False

    def all(self) -> list[dict[str, Any]]:
        try:
            data = read_store(self.path)
        except StoreUnreadable:
            self.unreadable = True  # nothing may be written over it: the next write would erase every task
            return []
        self.unreadable = False
        if data is None:
            return []
        return [task for task in data if isinstance(task, dict) and task.get("id")] if isinstance(data, list) else []

    def _write(self, tasks: list[dict[str, Any]]) -> None:
        if self.unreadable:
            raise StoreUnreadable(f"{self.path.name} could not be read; a copy was kept and it is not overwritten")
        atomic_write_text(self.path, json.dumps(tasks, ensure_ascii=False, indent=1), mode=0o600)

    def get(self, task_id: str) -> dict[str, Any] | None:
        return next((task for task in self.all() if task["id"] == task_id), None)

    @_locked
    def add(self, fields: dict[str, Any], now: datetime) -> dict[str, Any]:
        validate(fields, now)
        tasks = self.all()
        if len(tasks) >= MAX_TASKS:
            raise ValueError(i18n.t("There are too many scheduled tasks."))
        due = next_run(fields, now)
        fields = {**fields, **team_posts.post_fields(fields)}
        task = {**fields, "id": uuid.uuid4().hex[:12], "enabled": fields.get("enabled") is not False,
                "next_run": due.isoformat(timespec="minutes") if due else "", "last_run": "", "last_status": ""}
        self._write([*tasks, task])
        return task

    @_locked
    def update(self, task_id: str, **changes: Any) -> dict[str, Any]:
        tasks = self.all()
        task = next((t for t in tasks if t["id"] == task_id), None)
        if task is None:
            raise KeyError(task_id)
        task.update(changes)
        self._write(tasks)
        return task

    @_locked
    def replace(self, task_id: str, fields: dict[str, Any], now: datetime) -> dict[str, Any]:
        """Edits a task: what it asks and when it runs. Its history and whether it is paused stay."""
        current = self.get(task_id)
        if current is None:
            raise KeyError(task_id)
        validate(fields, now)
        kept: dict[str, Any] = {key: current[key] for key in ("id", "enabled", "last_run", "last_status", "device", "last_fingerprint", "resume", "recent_runs", "last_report", "report_seen") if key in current}
        task: dict[str, Any] = {**fields, **team_posts.post_fields(fields, current), **kept}
        # The conversation a task keeps only makes sense while it asks the same engine in the same project.
        same_place = (fields.get("engine"), fields.get("project")) == (current.get("engine"), current.get("project"))
        if fields.get("same_conversation") and same_place and current.get("conversation_id"):
            task["conversation_id"] = current["conversation_id"]
        due = next_run(task, now)
        if task["enabled"] and due is None and task["kind"] != "event":
            raise ValueError(i18n.t("That date has already passed."))
        task["next_run"] = due.isoformat(timespec="minutes") if due else ("" if task["kind"] == "event" else current["next_run"])
        self._write([task if item["id"] == task_id else item for item in self.all()])
        return task

    @_locked
    def delete(self, task_id: str) -> None:
        self._write([task for task in self.all() if task["id"] != task_id])

    @_locked
    def disable_of(self, device: str | None) -> None:
        """Stops the tasks a device created (every paired one when None); the owner's stay."""
        tasks = self.all()
        for task in tasks:
            creator = task.get("device") or "master"
            if creator != "master" and (device is None or creator == device):
                task["enabled"] = False
        self._write(tasks)

    @_locked
    def set_enabled(self, task_id: str, enabled: bool, now: datetime) -> dict[str, Any]:
        task = self.get(task_id)
        if task is None:
            raise KeyError(task_id)
        due = next_run(task, now) if enabled else None
        if enabled and due is None and task["kind"] != "event":
            raise ValueError(i18n.t("That date has already passed."))
        return self.update(task_id, enabled=enabled,
                           next_run=due.isoformat(timespec="minutes") if due else task["next_run"])

    def due(self, now: datetime) -> list[dict[str, Any]]:
        due: list[dict[str, Any]] = []
        for task in self.all():
            if task.get("kind") == "event":
                continue  # woken by what happens (`team_triggers`), never by the clock
            try:
                if task.get("enabled") and datetime.fromisoformat(task["next_run"]) <= now:
                    due.append(task)
            except (KeyError, TypeError, ValueError):
                logger.warning("The scheduled task %s has no valid next run and is skipped", task.get("id"))
        return due

    @_locked
    def ran(self, task_id: str, status: str, now: datetime) -> None:
        """Moves on to the next time; a one-off is done."""
        task = self.get(task_id)
        if task is None:
            return
        if task["kind"] == "event":
            self.woke(task_id, status, now)
            return
        due = None if task["kind"] == "once" else next_run(task, now)
        self.update(task_id, last_run=now.isoformat(timespec="minutes"), last_status=status,
                    enabled=bool(task["enabled"]) and due is not None,
                    next_run=due.isoformat(timespec="minutes") if due else task["next_run"])


    @_locked
    def cut_short(self) -> list[dict[str, Any]]:
        """At start: what was at work when Loro stopped did not finish. Returns those tasks."""
        tasks = self.all()
        cut = [task for task in tasks if task.get("last_status") == "started"]
        for task in cut:
            task["last_status"] = "failed"
        if cut:
            self._write(tasks)
        return cut

    @_locked
    def woke(self, task_id: str, status: str, now: datetime) -> None:
        """A run something woke: its time stays where it was."""
        if self.get(task_id) is not None:
            self.update(task_id, last_run=now.isoformat(timespec="minutes"), last_status=status)


class ResultStore:
    """What finished tasks left for the user: shown in «Waiting for you» until the conversation is seen or dismissed."""

    MAX = 30

    def __init__(self, path: Path) -> None:
        self.path = path
        self.unreadable = False
        self._lock = threading.RLock()  # the routes call from several threads: read-modify-write must not interleave

    def items(self) -> list[dict[str, Any]]:
        try:
            data = read_store(self.path)
        except StoreUnreadable:
            self.unreadable = True
            return []
        self.unreadable = False
        if data is None:
            return []
        return [item for item in data if isinstance(item, dict) and item.get("id")] if isinstance(data, list) else []

    def _write(self, items: list[dict[str, Any]]) -> None:
        if self.unreadable:
            raise StoreUnreadable(f"{self.path.name} could not be read; a copy was kept and it is not overwritten")
        atomic_write_text(self.path, json.dumps(items[-self.MAX:], ensure_ascii=False, indent=1), mode=0o600)

    def add(self, title: str, detail: str, conversation_id: str | None, engine: str, kind: str = "scheduled",
            source: str = "", speech: str = "") -> None:
        # A task that keeps one conversation leaves one note, the latest, not one per day; so does a post that
        # reports without a conversation (`source` is its id: yesterday's report gives way to today's).
        with self._lock:
            kept = [item for item in self.items()
                    if not (conversation_id and item.get("conversation_id") == conversation_id)
                    and not (source and item.get("source") == source)]
            note: dict[str, Any] = {"id": uuid.uuid4().hex[:12], "title": title, "detail": detail,
                    "conversation_id": conversation_id, "engine": engine, "kind": kind}
            if source:
                note["source"] = source
            if speech:  # a post that reads its report aloud: what the clients read, once, when it is opened
                note["speech"] = speech
            self._write([*kept, note])

    def dismiss(self, result_id: str) -> bool:
        with self._lock:
            items = self.items()
            kept = [item for item in items if item["id"] != result_id]
            if len(kept) != len(items):
                self._write(kept)
            return len(kept) != len(items)

    def dismiss_conversation(self, conversation_id: str) -> None:
        with self._lock:
            items = self.items()
            kept = [item for item in items if item.get("conversation_id") != conversation_id]
            if len(kept) != len(items):
                self._write(kept)


QUIET_ANSWERS = ("sin novedades", "no news", "nothing new")


# Words that turn "nothing new" into "nothing new, except…": such an answer has something to say.
_CONTRAST = re.compile(r"\b(pero|aunque|excepto|salvo|sin embargo|but|although|except|however)\b", re.IGNORECASE)


def is_quiet(answer: str) -> bool:
    """A report that says there is nothing to report does not need the user's attention.

    Only an answer that is just the marker counts (a word or two after it, like «hoy», is fine). One that goes on
    («Sin novedades, pero el build falla») or has more lines is a real report and must reach the user.
    """
    text = re.sub(r"[*_`#>«»\"“”.,;:!¡?¿()\[\]-]+", " ", answer).strip().lower()
    if "\n" in text or not text.startswith(QUIET_ANSWERS) or _CONTRAST.search(text):
        return False
    rest = text
    for marker in QUIET_ANSWERS:
        if rest.startswith(marker):
            rest = rest[len(marker):]
            break
    return len(rest.split()) <= 2


def quiet_request() -> str:
    """Hidden block sent with every scheduled task: how to say there is nothing to report."""
    return (f"{CONTEXT_OPEN}\n"
            + i18n.t("This is a scheduled task. If there is nothing to report, answer exactly «No news» and nothing else; "
                     "if there is anything at all to report, do not start with those words.")
            + f"\n{CONTEXT_CLOSE}\n\n")


def first_line(text: str, limit: int = 120) -> str:
    """The first line of text that says something, without Markdown marks."""
    for raw in text.splitlines():
        line = re.sub(r"[*_`#>]+", "", raw).strip()
        if line:
            return line[:limit]
    return ""
