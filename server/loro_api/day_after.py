"""The «day after» review: after a large change, a cheaper agent reads it in a copy of the project.

It only reports (read-only mode, in a copy): texts without translation, a change made in one client and not in the
others, paths that break on another system, secrets, missing tests. «No news» leaves nothing but a log line; findings
leave one note in «Waiting for you». It is off by default because it spends quota nobody asked for.

Nothing here runs inside the reviewed turn: the review is launched after that turn released its project, so the
owner's next message is never kept waiting by it. A review never triggers another review (only plain chat turns
count), and a cap per project (one every 30 minutes, six a day) bounds the quota it may spend.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import cross_review as adversary
from . import engine_manifests, i18n, makers
from .case_bank import declared_checks
from .config import AutomationSettings, atomic_write_text
from .json_store import DictFile
from .scheduler import first_line, is_quiet, quiet_request
from .turn_changes import changed, last_turn, numstat, patch

logger = logging.getLogger(__name__)

MIN_FILES, MIN_LINES = 5, 150  # «large»: either one is enough
COOLDOWN_MINUTES, MAX_PER_DAY = 30, 6  # per project
MIN_QUOTA_PERCENT = 20  # the default of «quota_floor»: below it an engine keeps its quota for the owner's own work
RETRY_SECONDS = 120  # the project was busy when the review wanted to start: one more try, then it is dropped
MAX_LISTED, MAX_PATH = 40, 300
MAX_REMEMBERED = 200  # review conversations kept to label them «Automatic review»
REVIEWED_LABELS = ("chat", "queue")  # the owner's own turns; never a scheduled task, a review or an orchestration
ENGINE_ORDER = ("claude", "codex", "agy", "opencode")
# The cheapest model each engine names in a stable way; an engine left out uses its default model.
CHEAP_MODELS = {"claude": "haiku"}


def should_review(*, enabled: bool, outcome: str, label: str, engine: str, files: int, lines: int,
                  is_git: bool, last_review_at: datetime | None, reviews_today: int, now: datetime,
                  min_files: int = MIN_FILES, min_lines: int = MIN_LINES) -> str:
    """"" when a review should start; otherwise why not (kept in the log, never shown as an error)."""
    if not enabled:
        return "off"
    if outcome != "done":
        return "turn did not finish"
    if label not in REVIEWED_LABELS or engine == "orchestrator":
        return "not a plain chat turn"
    if not is_git:
        return "not a git repository"
    if files < min_files and lines < min_lines:
        return "small change"
    if last_review_at is not None and now - last_review_at < timedelta(minutes=COOLDOWN_MINUTES):
        return "reviewed recently"
    if reviews_today >= MAX_PER_DAY:
        return "daily limit"
    return ""


def safe_files(names: Iterable[str]) -> list[str]:
    """File names are data from Git, not words for the agent: one with a line break or too long is left out, so a
    crafted name cannot slip instructions into the request."""
    return [name for name in names if name and len(name) <= MAX_PATH and "\n" not in name and "\r" not in name]


def review_prompt(files: list[str], stat: str, project_hints: str) -> str:
    listed = "\n".join(f"- {name}" for name in files[:MAX_LISTED])
    if len(files) > MAX_LISTED:
        listed += "\n" + i18n.t("and {} more", len(files) - MAX_LISTED)
    return quiet_request() + i18n.t(
        "A change was just made in this project. Review ONLY these files and report problems the author may have "
        "missed. Do not change anything.\n\nFiles:\n{}\n\nSize: {}\n\nCheck, in this order:\n"
        "1. Texts shown to the user that are not translated in every dictionary of the project.\n"
        "2. A change made in one client (web, Android, desktop) and missing in the others.\n"
        "3. Paths, shell commands or file handling that would fail on Windows or Linux.\n"
        "4. Secrets, tokens, personal paths or addresses written in code, tests or docs.\n"
        "5. New behaviour without a test, or a test that no longer checks what its name says.\n"
        "6. Anything that contradicts the project's own rules (AGENTS.md, CONTRIBUTING).\n\n"
        "Report at most 8 findings, most serious first, each as: file:line — what is wrong — how to fix it. "
        "Only report what you verified by reading the code; say «not verified» otherwise.\n{}",
        listed, stat, project_hints)


def project_hints(project: str | Path) -> str:
    """The project's own checks, named so the reviewer knows them; it is read-only, so it does not run them."""
    checks = declared_checks(Path(project))
    if not checks:
        return ""
    return "\n" + i18n.t("The project's checks are: {}", ", ".join(c["name"] for c in checks[:8]))


def count_findings(answer: str) -> int:
    """How many findings a report lists (lines that start like an item); at least one when it says anything."""
    items = sum(1 for line in answer.splitlines()
                if line.lstrip()[:1] in ("-", "*", "•") or line.lstrip()[:2].rstrip(".)").isdigit())
    return max(1, min(items, 8))


def pick_engine(*, chosen: str, changed_by: str, available: set[str], model: str = "") -> str:
    """The owner's engine when it is there; else the available one most independent from the author (another maker
    first, then another engine), in Loro's order among equals (block 14)."""
    if chosen:
        return chosen if chosen in available else ""
    ordered = [engine for engine in ENGINE_ORDER if engine in available]
    ordered += sorted(available - set(ordered))  # engines added by ACP, after Loro's own
    found = makers.pick((changed_by, model), [(engine, pick_model(engine, "")) for engine in ordered])
    return found[0] if found else ""


def independent(changed_by: str, model: str, reviewer: str) -> bool:
    """The reviewer is certainly another maker than the author. When Loro cannot tell the makers apart (distance 1:
    another engine, maker unknown) it does not claim independence (REV10-B3)."""
    return makers.distance((changed_by, model), (reviewer, pick_model(reviewer, ""))) == 0


def pick_model(engine: str, chosen: str) -> str:
    return chosen or CHEAP_MODELS.get(engine, "")


class CrossReviewRefused(Exception):
    """Why a cross review cannot start now (English; the route translates it)."""


class ReviewLog:
    """`<data_dir>/day-after.json`: per project, when it was last reviewed and how many reviews it had today; and the
    review conversations, so clients can label them. Written only when a review starts."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = DictFile(path)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        return self._file.load()

    def state(self, project: str, now: datetime) -> tuple[datetime | None, int]:
        """(last review, reviews today) of a project."""
        row = (self._load().get("projects") or {}).get(project)
        if not isinstance(row, dict):
            return None, 0
        try:
            last = datetime.fromisoformat(str(row.get("last")))
        except ValueError:
            last = None
        today = int(row.get("count") or 0) if row.get("day") == now.date().isoformat() else 0
        return last, today

    def today(self, now: datetime) -> int:
        """Reviews started today, in every project."""
        day = now.date().isoformat()
        rows = (self._load().get("projects") or {}).values()
        return sum(int(row.get("count") or 0) for row in rows if isinstance(row, dict) and row.get("day") == day)

    def started(self, project: str, now: datetime) -> None:
        with self._lock:
            data = self._load()
            projects = data.setdefault("projects", {})
            _, today = self.state(project, now)
            projects[project] = {"last": now.isoformat(timespec="seconds"), "day": now.date().isoformat(),
                                 "count": today + 1}
            self._write(data)

    def remember(self, conversation_id: str, kind: str = "conversations") -> None:
        """`kind`: "conversations" for the reviews Loro started by itself, "cross" for the ones the owner asked for."""
        with self._lock:
            data = self._load()
            kept = [c for c in data.get(kind) or [] if c != conversation_id]
            data[kind] = [*kept, conversation_id][-MAX_REMEMBERED:]
            self._write(data)

    def conversations(self, kind: str = "conversations") -> set[str]:
        return {str(c) for c in self._load().get(kind) or []}

    def label_of(self, conversation_id: str) -> str:
        """What the clients write on a review conversation; "" for any other one."""
        if conversation_id in self.conversations("cross"):
            return i18n.t("Cross review")
        if conversation_id in self.conversations():
            return i18n.t("Automatic review")
        return ""

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, json.dumps(data, ensure_ascii=False), mode=0o600)


class DayAfter:
    """Decides after each turn whether to review it, and starts the review on its own."""

    def __init__(
        self, *, data_dir: Path, settings: Callable[[], AutomationSettings],
        reserve: Callable[[str, str], Awaitable[Any]],
        stream: Callable[[str, str, str, str], AsyncIterator[dict[str, Any]]],
        launch: Callable[[Any, AsyncIterator[dict[str, Any]], str], Any],
        add_result: Callable[[str, str, str | None, str], None],
        notify: Callable[[str], Awaitable[None]],
        available: Callable[[], set[str]],
        quota_remaining: Callable[[str, str], Awaitable[int | None]],
        discard: Callable[[str, str], Awaitable[None]] | None = None,
        retry_seconds: float = RETRY_SECONDS,
    ) -> None:
        self.data_dir = data_dir
        self.log = ReviewLog(data_dir / "day-after.json")
        self.settings, self.reserve, self.stream, self.launch = settings, reserve, stream, launch
        self.add_result, self.notify, self.available, self.quota_remaining = add_result, notify, available, quota_remaining
        self.discard = discard  # forgets a review that found nothing: its conversation and its copy
        self.retry_seconds = retry_seconds
        self._tasks: set[asyncio.Task[None]] = set()  # held, or the loop may drop a task still running

    def turn_ended(self, *, project: str, conversation_id: str, engine: str, label: str, outcome: str,
                   started_at: str, in_copy: bool, model: str = "") -> None:
        """Called once the turn released its project. Cheap when off: nothing is read and nothing is written."""
        if not self.settings().day_after or outcome != "done" or label not in REVIEWED_LABELS or in_copy:
            return
        try:
            task = asyncio.create_task(self._consider(project, conversation_id, engine, label, outcome, started_at, model))
        except RuntimeError:  # a turn closed with no loop running (garbage-collected stream): nothing to review then
            return
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def status(self, now: datetime | None = None) -> dict[str, Any]:
        """For the settings: reviews today, the cap per project, and the engines a review may use (for the picker)."""
        available = self.available()
        return {"day_after_today": self.log.today(now or datetime.now()), "day_after_max": MAX_PER_DAY,
                "day_after_engines": [{"id": engine, "name": engine_manifests.NAMES.get(engine, engine)}
                                      for engine in ENGINE_ORDER if engine in available]}

    async def _consider(self, project: str, conversation_id: str, engine: str, label: str, outcome: str,
                        started_at: str, model: str = "") -> None:
        try:
            await self._review(project, conversation_id, engine, label, outcome, started_at, model)
        except Exception:  # noqa: BLE001 - the owner did not ask for this: it must never surface as an error
            logger.warning("The day-after review could not start", exc_info=True)

    async def _review(self, project: str, conversation_id: str, engine: str, label: str, outcome: str,
                      started_at: str, model: str = "") -> None:
        since = datetime.fromisoformat(started_at).timestamp()
        turn = await asyncio.to_thread(last_turn, self.data_dir, conversation_id, since) if conversation_id else None
        files: list[str] = []
        added = removed = 0
        if turn is not None:
            root, before, after = turn
            files = safe_files(name for _, name in await asyncio.to_thread(changed, root, before, after))
            added, removed = await asyncio.to_thread(numstat, root, before, after)
        now = datetime.now()
        last, today = self.log.state(project, now)
        owner = self.settings()
        why = should_review(enabled=owner.day_after, outcome=outcome, label=label, engine=engine,
                            files=len(files), lines=added + removed, is_git=turn is not None,
                            last_review_at=last, reviews_today=today, now=now,
                            min_files=owner.big_change_files, min_lines=owner.big_change_lines)
        if why:
            logger.info("Day-after review skipped: %s", why)
            return
        settings = self.settings()
        reviewer = pick_engine(chosen=settings.day_after_engine, changed_by=engine, available=self.available(), model=model)
        model = pick_model(reviewer, settings.day_after_model)
        if not reviewer:
            logger.info("Day-after review skipped: no engine available")
            return
        remaining = await self.quota_remaining(reviewer, model)
        if remaining is not None and remaining < settings.quota_floor:
            logger.info("Day-after review skipped: no quota")
            return
        slot = await self.reserve(reviewer, project)
        if slot is None:  # the owner already sent something else: one more try, then it is let go
            await asyncio.sleep(self.retry_seconds)
            slot = await self.reserve(reviewer, project)
            if slot is None:
                logger.info("Day-after review skipped: the project stayed busy")
                return
        self.log.started(project, datetime.now())
        stat = i18n.t("{} files, +{} −{} lines", len(files), added, removed)
        prompt = review_prompt(files, stat, await asyncio.to_thread(project_hints, project))
        events = self.stream(prompt, reviewer, model, project)
        self.launch(slot, self._follow(events, reviewer), "review")

    async def cross(self, conversation_id: str, engine: str, model: str = "") -> dict[str, Any]:
        """«Ask another engine to try to break it»: the owner asks for an adversarial review of the last change of a
        conversation. Read only, in a copy; no automatic fix (the owner reads the report and decides). Raises
        CrossReviewRefused with the reason a client shows."""
        turn = await asyncio.to_thread(last_turn, self.data_dir, conversation_id, 0)
        if turn is None:
            raise CrossReviewRefused("This conversation has no change to review.")
        root, before, after = turn
        files = safe_files(name for _, name in await asyncio.to_thread(changed, root, before, after))
        if not files:
            raise CrossReviewRefused("This conversation has no change to review.")
        available = self.available()
        reviewer = pick_engine(chosen="", changed_by=engine, available=available, model=model)
        if not reviewer:
            raise CrossReviewRefused("No engine is available to review it.")
        slot = await self.reserve(reviewer, root)
        if slot is None:
            raise CrossReviewRefused("The project is busy: try again when it finishes.")
        added, removed = await asyncio.to_thread(numstat, root, before, after)
        stat = i18n.t("{} files, +{} −{} lines", len(files), added, removed)
        prompt = adversary.adversarial_prompt(i18n.t("A change made in a chat turn: these files."), "—", files, stat)
        # The very change that was asked about: the folder may have changed since (an edit, a revert, another turn).
        diff = await asyncio.to_thread(patch, root, before, after)
        if diff:
            prompt += "\n\n" + i18n.t("Review this exact change; the files in the folder may have changed since:") \
                + f"\n```diff\n{diff}\n```"
        events = self.stream(prompt, reviewer, pick_model(reviewer, ""), root)
        self.launch(slot, self._follow_cross(events, reviewer), "review")
        alone = not independent(engine, model, reviewer)
        # `same_engine` stays for clients older than block 14: they read it as «only one could review».
        return {"started": True, "engine": reviewer, "maker": makers.name(reviewer, pick_model(reviewer, "")),
                "same_maker": alone, "same_engine": alone}

    async def _follow_cross(self, events: AsyncIterator[dict[str, Any]], engine: str) -> AsyncIterator[dict[str, Any]]:
        """The owner asked for it, so it always leaves a note, whatever the verdict."""
        known = ""
        async for event in events:
            found = str(event.get("conversation_id") or "")
            if found and found != known and not event.get("agent_role"):
                known = found
                await asyncio.to_thread(self.log.remember, found, "cross")
            if not event.get("agent_role") and event.get("type") in ("done", "error"):
                answer = str(event.get("response") or "") if event["type"] == "done" else ""
                verdict = adversary.parse_verdict(answer) if answer else ""
                title = {"pass": i18n.t("Cross review: no problems found"), "fix": i18n.t("Cross review: problems found"),
                         "note": i18n.t("Cross review: notes")}.get(verdict, i18n.t("Cross review could not finish"))
                detail = first_line(answer) if answer else first_line(str(event.get("message") or ""))
                await asyncio.to_thread(self.add_result, title, detail, known or None, engine)
                await self.notify(title)
            yield event

    async def _discard(self, conversation_id: str, engine: str) -> None:
        try:
            assert self.discard is not None
            await self.discard(conversation_id, engine)
        except Exception:  # noqa: BLE001 - a review nobody asked for never surfaces as an error
            logger.warning("The conversation of a quiet review could not be removed", exc_info=True)

    async def _follow(self, events: AsyncIterator[dict[str, Any]], engine: str) -> AsyncIterator[dict[str, Any]]:
        """Remembers the review's conversation and, when it found something, leaves one note for the owner."""
        known = ""
        async for event in events:
            found = str(event.get("conversation_id") or "")
            if found and found != known and not event.get("agent_role"):
                known = found
                await asyncio.to_thread(self.log.remember, found)
            if not event.get("agent_role"):
                answer = str(event.get("response") or "")
                if event.get("type") == "done" and answer and not is_quiet(answer):
                    title = i18n.t("Review of your last change: {} findings", count_findings(answer))
                    await asyncio.to_thread(self.add_result, title, first_line(answer), known or None, engine)
                    await self.notify(i18n.t("Loro reviewed your last change"))
                elif event.get("type") == "done":
                    logger.info("Day-after review: no news")
                    if known and self.discard is not None:  # nobody will look for it: it must not pile up
                        task = asyncio.create_task(self._discard(known, engine))
                        self._tasks.add(task)
                        task.add_done_callback(self._tasks.discard)
                elif event.get("type") == "error":
                    logger.info("Day-after review failed: %s", first_line(str(event.get("message") or ""), 80))
            yield event
