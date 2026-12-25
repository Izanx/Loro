"""«Bots»: what wakes a post besides its time. Code watches, never a model (no quota is spent watching).

- `day_start`: the owner's first turn after at least six hours without one.
- `commit` / `branch`: a new commit, or another branch, in the post's project (two Git readings, as cheap as the
  fingerprint of «only if the project changed»).
- `check_failed`: a check the project declares (tests, lint, build) failed in one of the owner's turns.
- `disk_low` / `quota_low`: the disk almost full, an engine's quota under 20 %. Told when it crosses, not while it stays.

What arrives for a post within a few minutes wakes it once (the reasons go together), and its mandate's limits still
hold. Only the owner's own turns count: what a post does never wakes another post.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n
from .config import atomic_write_text
from .git_safe import hardened
from .json_store import StoreUnreadable, read_store

logger = logging.getLogger(__name__)

EVENTS = ("day_start", "commit", "branch", "check_failed", "disk_low", "quota_low")
REPO_EVENTS = frozenset({"commit", "branch", "check_failed"})  # about the post's own project
GROUP_SECONDS = 300  # what arrives within this time after the first event wakes the post once
IDLE_HOURS = 6  # without a turn of the owner's for this long, the next one starts the day
DISK_LOW_BYTES = 5 * 1024**3
DISK_LOW_SHARE = 0.05
QUOTA_LOW = 20
QUOTA_EVERY = 600  # seconds between quota readings, only while a post listens for it
MAX_REASONS = 6
GIVE_UP_ROUNDS = 20  # rounds a woken post may fail to start before the wake is dropped and told


def events_of(raw: Any) -> list[str]:
    """The events a post listens to, as stored: known ones, each once, in the order of `EVENTS`."""
    given = {str(item) for item in raw} if isinstance(raw, (list, tuple)) else set()
    return [event for event in EVENTS if event in given]


def listening(tasks: Iterable[dict[str, Any]], event: str) -> list[dict[str, Any]]:
    return [task for task in tasks if task.get("enabled") and str(task.get("name") or "").strip()
            and event in events_of(task.get("events"))]


def git_place(project: str) -> tuple[str, str] | None:
    """(commit, branch) of the project's folder; None when Git cannot tell. The branch is empty when detached."""
    found = []
    for args in (("rev-parse", "HEAD"), ("rev-parse", "--abbrev-ref", "HEAD")):
        try:
            done = subprocess.run(["git", "-C", project, *hardened(project, args)], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=10, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        if done.returncode != 0:
            return None
        found.append(done.stdout.strip())
    head, branch = found
    return head, "" if branch == "HEAD" else branch


def commit_subject(project: str, head: str) -> str:
    try:
        done = subprocess.run(["git", "-C", project, *hardened(project, ("log", "-1", "--format=%s", head))],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()[:80] if done.returncode == 0 else ""


def commits_between(project: str, before: str, head: str) -> int:
    """How many commits `before..head` holds; 0 when Git cannot tell (a rebase left `before` out of the history)."""
    try:
        done = subprocess.run(["git", "-C", project, *hardened(project, ("rev-list", "--count", f"{before}..{head}"))],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 0
    try:
        return int(done.stdout.strip()) if done.returncode == 0 else 0
    except ValueError:
        return 0


def commit_time(project: str, head: str) -> float:
    """When that commit was made (0 when Git cannot tell)."""
    try:
        done = subprocess.run(["git", "-C", project, *hardened(project, ("log", "-1", "--format=%ct", head))],
                              capture_output=True, timeout=10, check=False)
        return float(done.stdout.decode().strip() or 0)
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0.0


def disk_low(folder: str | Path) -> int | None:
    """The free gigabytes when the disk of `folder` is almost full; None when it is not (or cannot be read)."""
    try:
        usage = shutil.disk_usage(folder)
    except OSError:
        return None
    if usage.free < DISK_LOW_BYTES or usage.free < usage.total * DISK_LOW_SHARE:
        return int(usage.free // 1024**3)
    return None


class Triggers:
    """The events seen and the posts they woke, until each post runs. Remembers on disk what must survive a restart:
    when the owner was last active, where each watched project stood and the posts woken that have not acted yet
    (a restart within the grouping time must not lose them: the events that woke them are already marked as seen)."""

    def __init__(self, path: Path, tasks: Callable[[], list[dict[str, Any]]] = list) -> None:
        self.path = path
        self.tasks = tasks  # every task and post, read when one of the owner's turns starts or ends
        self._lock = threading.RLock()
        # post id -> {"since": wall-clock seconds, "reasons": [...], "tries": n}; wall clock, so it means the same
        # after a restart.
        self.pending: dict[str, dict[str, Any]] = self._saved_pending()
        self.looked_at = 0.0  # when `watch_repos` last looked (0: not since Loro started)
        self.low: set[str] = set()  # what is low right now («disk», an engine id): told once, again after it recovers
        self.quota_read_at = float("-inf")  # never read: `monotonic()` counts from boot, so 0 would skip it on a fresh machine

    # ----- what survives a restart -----

    def _state(self) -> dict[str, Any]:
        try:
            data = read_store(self.path)
        except StoreUnreadable:
            return {}
        return data if isinstance(data, dict) else {}

    def _saved_pending(self) -> dict[str, dict[str, Any]]:
        saved = self._state().get("pending")
        pending: dict[str, dict[str, Any]] = {}
        for post, entry in (saved.items() if isinstance(saved, dict) else []):
            try:
                reasons = [str(r) for r in entry["reasons"]][:MAX_REASONS]
                pending[str(post)] = {"since": float(entry["since"]), "reasons": reasons, "tries": 0}
                if entry.get("commit"):  # the first commit not reviewed yet, and the reason that says so
                    pending[str(post)] |= {"commit": str(entry["commit"]), "commit_reason": str(entry["commit_reason"])}
            except (KeyError, TypeError, ValueError):
                continue  # a damaged entry is dropped, not the rest
        return pending

    def _persist(self) -> None:
        """The posts woken, on disk (called when they change)."""
        with self._lock:
            self._save(self._state())

    def _save(self, state: dict[str, Any]) -> None:
        state["pending"] = self.pending  # every write carries them, so no other write can drop them
        try:
            atomic_write_text(self.path, json.dumps(state, ensure_ascii=False, indent=1), mode=0o600)
        except OSError:
            logger.warning("What woke the posts could not be saved", exc_info=True)

    # ----- events -----

    def wake(self, tasks: Iterable[dict[str, Any]], event: str, reason: str, project: str = "",
             now: float | None = None, commits: tuple[str, str] | None = None) -> list[str]:
        """Every enabled post listening to `event` (in `project`, for the events of a project) is woken with
        `reason`. The ids of the posts woken. `commits` (before, now) grows the range a post still has to review: one
        waiting with commits from an earlier round must not lose them (ORQ-6)."""
        now = time.time() if now is None else now
        woken = []
        with self._lock:
            for task in listening(tasks, event):
                if event in REPO_EVENTS and project and not same_folder(str(task.get("project") or ""), project):
                    continue
                entry = self.pending.setdefault(str(task["id"]), {"since": now, "reasons": [], "tries": 0})
                if commits:
                    first = entry.setdefault("commit", commits[0])
                    said = reason if first == commits[0] else commit_reason(project, first, commits[1])
                    old = entry.get("commit_reason")
                    entry["reasons"] = [r for r in entry["reasons"] if r != old][:MAX_REASONS - 1] + [said]
                    entry["commit_reason"] = said
                elif reason not in entry["reasons"] and len(entry["reasons"]) < MAX_REASONS:
                    entry["reasons"].append(reason)
                woken.append(str(task["id"]))
            if woken:
                self._persist()
        return woken

    def owner_turn(self, tasks: Iterable[dict[str, Any]], now: datetime | None = None) -> bool:
        """A turn of the owner's started. True when it starts the day (and the posts that wait for that are woken)."""
        now = now or datetime.now()
        with self._lock:
            state = self._state()
            try:
                last = datetime.fromisoformat(str(state.get("last_activity") or ""))
            except ValueError:
                last = None
            state["last_activity"] = now.isoformat(timespec="seconds")
            self._save(state)
        if last is None or now - last < timedelta(hours=IDLE_HOURS):
            return False  # the very first turn ever has no day to start
        self.wake(tasks, "day_start", i18n.t("The day started"))
        return True

    def failed_checks(self, tasks: Iterable[dict[str, Any]], project: str, names: list[str]) -> None:
        if names:
            self.wake(tasks, "check_failed", i18n.t("A check failed: {}", ", ".join(names[:3])), project)

    def watch_repos(self, tasks: list[dict[str, Any]]) -> None:
        """A new commit or another branch in a project a post watches. The first look at a project only learns it."""
        projects = sorted({str(t.get("project") or "") for t in [*listening(tasks, "commit"), *listening(tasks, "branch")]})
        if not projects:
            return
        with self._lock:
            known = dict(self._state().get("heads") or {})
        looked, self.looked_at = self.looked_at, time.time()
        seen: dict[str, list[str]] = {}
        # Git is asked without the lock: one of the owner's turns waits for it before starting, and a project on a disk
        # that does not answer would hold that turn (ORQ-15).
        for project in projects:
            place = git_place(project)
            if place is None:
                continue
            head, branch = place
            seen[project] = [head, branch]
            before = known.get(project)
            if not isinstance(before, list) or len(before) != 2:
                continue
            if branch != before[1]:
                self.wake(tasks, "branch", i18n.t("Branch changed to {}", branch or head[:8]), project)
                if head != before[0] and looked and commit_time(project, head) >= looked:  # and a commit there since
                    self.wake(tasks, "commit", commit_reason(project, head, head), project)
            elif head != before[0]:
                self.wake(tasks, "commit", commit_reason(project, before[0], head), project, commits=(before[0], head))
        heads = {project: seen.get(project, known.get(project)) for project in projects if project in seen or project in known}
        if heads != known:
            with self._lock:
                self._save({**self._state(), "heads": heads})

    def _crossed(self, what: str, low: bool) -> bool:
        """True only when `what` has just become low."""
        with self._lock:
            if not low:
                self.low.discard(what)
                return False
            if what in self.low:
                return False
            self.low.add(what)
            return True

    def watch_disk(self, tasks: list[dict[str, Any]], data_dir: Path) -> None:
        posts = listening(tasks, "disk_low")
        if not posts:
            return
        free = None
        for folder in {str(data_dir), *(str(t.get("project") or "") for t in posts)}:
            if folder and (found := disk_low(folder)) is not None:
                free = found if free is None else min(free, found)
        if self._crossed("disk", free is not None):
            self.wake(tasks, "disk_low", i18n.t("The disk is almost full: {} GB free", free))

    async def watch_quotas(self, tasks: list[dict[str, Any]], engines: Iterable[str], names: dict[str, str],
                           remaining: Callable[[str, str], Any]) -> None:
        if not listening(tasks, "quota_low") or time.monotonic() - self.quota_read_at < QUOTA_EVERY:
            return
        self.quota_read_at = time.monotonic()
        for engine in sorted(engines):
            try:
                value = await remaining(engine, "")
            except Exception:  # noqa: BLE001 - an unknown quota is not a low one
                continue
            if isinstance(value, int) and self._crossed(engine, value < QUOTA_LOW):
                self.wake(tasks, "quota_low", i18n.t("{} has {} % of its quota left", names.get(engine, engine), value))

    # ----- the posts woken -----

    def due(self, now: float | None = None) -> list[tuple[str, list[str]]]:
        """The posts whose grouping time is over, with their reasons. They stay pending until `started` or `drop`."""
        now = time.time() if now is None else now
        with self._lock:
            return [(post, list(entry["reasons"])) for post, entry in self.pending.items()
                    if now - entry["since"] >= GROUP_SECONDS]

    def started(self, post_id: str) -> None:
        with self._lock:
            if self.pending.pop(post_id, None) is not None:
                self._persist()

    def refused(self, post_id: str) -> bool:
        """It could not start this round. True when it has tried long enough and the wake is dropped."""
        with self._lock:
            entry = self.pending.get(post_id)
            if entry is None:
                return True
            entry["tries"] += 1
            if entry["tries"] < GIVE_UP_ROUNDS:
                return False
            del self.pending[post_id]
            self._persist()
            return True

    def forget(self, alive: Iterable[str]) -> None:
        """Wakes of posts that were deleted or paused meanwhile go."""
        keep = set(alive)
        with self._lock:
            gone = [p for p in self.pending if p not in keep]
            for post in gone:
                del self.pending[post]
            if gone:
                self._persist()

    # ----- the owner's turns -----

    async def observed(self, events: AsyncIterator[dict[str, Any]], *, project: str) -> AsyncIterator[dict[str, Any]]:
        """The events of one of the owner's turns, unchanged. Its start may start the day; when it ends, a declared
        check that failed in it wakes the posts of its project."""
        failed: list[str] = []
        try:
            await asyncio.to_thread(lambda: self.owner_turn(self.tasks()))
        except Exception:  # noqa: BLE001 - watching must never touch the owner's turn
            logger.warning("The start of a turn could not be told to the team", exc_info=True)
        try:
            async for event in events:
                if event.get("type") == "status" and event.get("command") and (
                        event.get("step_state") == "FAILED" or (event.get("step_state") == "DONE" and event.get("exit_code"))):
                    failed.append(str(event["command"]))
                yield event
        finally:
            if failed:
                try:
                    # Heavy imports: only when a command failed.
                    from .case_bank import declared_checks

                    declared = await asyncio.to_thread(declared_checks, Path(project))
                    names = sorted({check["name"] for check in declared for command in failed
                                    if _same_command(command, check["command"])})
                    self.failed_checks(await asyncio.to_thread(self.tasks), project, names)
                except Exception:  # noqa: BLE001
                    logger.warning("A failed check could not be told to the team", exc_info=True)


def _same_command(shown: str, declared: str) -> bool:
    shown, declared = " ".join(shown.split()), " ".join(declared.split())
    return bool(declared) and (declared in shown or shown in declared)


def same_folder(a: str, b: str) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except (OSError, ValueError):
        return a == b


def commit_reason(project: str, before: str, head: str) -> str:
    """Why a post wakes on commits, with the exact range since the last reading: the post reviews those commits and
    no others (without it, «the latest commits» was a guess, and a cheap model looked at one and said «No news»)."""
    subject = commit_subject(project, head)
    count = commits_between(project, before, head)
    if count > 1:
        return i18n.t("{} new commits, {}..{} (review them with git log -p {}..{}); the last: {}",
                      count, before[:8], head[:8], before[:8], head[:8], subject or head[:8])
    if count == 1:
        return i18n.t("New commit {} (review it with git show {}): {}", head[:8], head[:8], subject or head[:8])
    return i18n.t("New commit {}: {}", head[:8], subject) if subject else i18n.t("New commit {}", head[:8])


def woken_brief(reasons: list[str]) -> str:
    """Hidden lines that tell the post why it acts now."""
    return i18n.t("You were woken by: {}.", "; ".join(reasons))
