"""C-59: a clear «out of quota» notice for the owner, whatever turn ran out (chat, queue, relay, orchestrator).

Every failed turn goes through `UsageService.describe_failure`; when it is a quota failure, one notice is announced
to every connected client (`{"type": "owner_notice", "notice": …}` on the chat WebSocket) and kept for a while, so
`/status` can tell a client that was away (the app's background monitor) how the run ended. The notice is an
`owner_notices.owner_notice` of kind `quota` with the engine, the conversation and, only when it is really known,
the time the quota resets: said in the engine's own error («resets 7pm», «try again in 2 hours») or the reset of
an exhausted window in the last quota reading. Nothing is guessed.
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .owner_notices import owner_notice
from .quota_errors import exhausted_reset

QUOTA = "quota"  # the notice kind
KEEP_SECONDS = 1800  # how long `/status` keeps telling about a notice
REPEAT_SECONDS = 120  # the same engine and conversation are not announced twice within this
MAX_KEPT = 20

_MONTHS = {name: number for number, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
# Claude Code: "Claude AI usage limit reached|1796468830" (the reset as a Unix time).
_EPOCH_RE = re.compile(r"limit reached\|(\d{10})\b", re.IGNORECASE)
# "resets 7pm", "resets 11:50am (Europe/Madrid)", "resets Dec 12, 3pm", "try again at 3:05 PM", "resets at 19:00".
_ABSOLUTE_RE = re.compile(
    r"(?:resets?|try again)\s+(?:at\s+|on\s+)?"
    r"(?:(?P<month>[a-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?:(?P<year>\d{4}),?\s+)?(?:at\s+)?)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?:(?P<half>[ap])\.?m\.?)?(?![\w:])"
    r"(?:\s*\((?P<zone>[^)]+)\))?",
    re.IGNORECASE,
)
# "try again in 2 hours", "try again in 4 days 3 hours 2 minutes", "Your quota will reset after 2h30m4s".
_RELATIVE_RE = re.compile(r"(?:try again|resets?)\s+(?:in|after)\s+(\d[0-9a-z ,]*)", re.IGNORECASE)
_UNIT_RE = re.compile(r"(\d+)\s*(days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)(?![a-z])", re.IGNORECASE)


def _local_zone() -> tzinfo:
    return datetime.now().astimezone().tzinfo or UTC


def _zone(name: str | None) -> tzinfo:
    if name:
        try:
            return ZoneInfo(name.strip())
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return _local_zone()


def _absolute(match: re.Match[str], now: datetime) -> datetime | None:
    minute_text, half = match.group("minute"), (match.group("half") or "").lower()
    if not minute_text and not half:
        return None  # a bare number ("resets 3") says nothing sure
    hour, minute = int(match.group("hour")), int(minute_text or 0)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "p" else 0)
    if hour > 23 or minute > 59:
        return None
    zone = _zone(match.group("zone"))
    here = now.astimezone(zone)
    month_name = (match.group("month") or "").lower()
    if month_name:
        month = _MONTHS.get(month_name)
        if month is None:
            return None
        year = int(match.group("year") or here.year)
        try:
            when = datetime(year, month, int(match.group("day")), hour, minute, tzinfo=zone)
        except ValueError:
            return None
        if not match.group("year") and when < here - timedelta(days=1):
            when = when.replace(year=year + 1)  # "Jan 2" said in late December
        return when
    when = here.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if when < here - timedelta(minutes=5):
        when += timedelta(days=1)  # "resets 7am" said in the evening means tomorrow
    return when


def _relative(text: str, now: datetime) -> datetime | None:
    seconds = 0
    for amount, unit in _UNIT_RE.findall(text):
        letter = unit.lower()[0]
        seconds += int(amount) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[letter]
    return now + timedelta(seconds=seconds) if seconds else None


def reset_from_text(message: str, now: datetime | None = None) -> str:
    """When the engine's own error says the quota comes back, as ISO 8601; "" when it does not say."""
    text = message or ""
    current = now or datetime.now(UTC)
    if epoch := _EPOCH_RE.search(text):
        return datetime.fromtimestamp(int(epoch.group(1)), UTC).isoformat()
    when: datetime | None = None
    if relative := _RELATIVE_RE.search(text):
        when = _relative(relative.group(1), current)
    if when is None:
        for match in _ABSOLUTE_RE.finditer(text):
            when = _absolute(match, current)
            if when is not None:
                break
    return when.isoformat(timespec="seconds") if when is not None else ""


class QuotaNotices:
    """The «out of quota» notices of the last half hour, announced once to every connected client."""

    def __init__(self, announce: Callable[[dict[str, Any]], None] | None = None) -> None:
        self._announce = announce
        self._kept: deque[tuple[float, dict[str, Any]]] = deque(maxlen=MAX_KEPT)

    def publish(
        self, *, engine: str, engine_name: str, model: str, message: str, quotas: Iterable[dict[str, Any]] | None,
        conversation_id: str = "", orchestration_id: str = "", workdir: str = "", now: datetime | None = None,
    ) -> dict[str, Any]:
        """Announce that `engine` ran out of quota (once per engine and conversation in REPEAT_SECONDS)."""
        current = now or datetime.now(UTC)
        reset_at = reset_from_text(message, current) or exhausted_reset(quotas or [], engine, model, current)
        moment = time.monotonic()
        for at, kept in self._kept:
            if (moment - at < REPEAT_SECONDS and kept["engine"] == engine
                    and kept["conversation_id"] == conversation_id and kept["orchestration_id"] == orchestration_id):
                if reset_at and not kept["reset_at"]:
                    kept["reset_at"] = reset_at
                return kept
        notice = {
            **owner_notice(QUOTA, engine_name or engine, conversation_id or orchestration_id),
            "engine": engine, "model": model, "reset_at": reset_at, "conversation_id": conversation_id,
            "orchestration_id": orchestration_id, "workdir": workdir, "at": current.isoformat(timespec="seconds"),
        }
        self._kept.append((moment, notice))
        if self._announce is not None:
            self._announce({"type": "owner_notice", "notice": notice})
        return notice

    def recent(self) -> list[dict[str, Any]]:
        """The notices still worth telling, newest first."""
        moment = time.monotonic()
        return [dict(notice) for at, notice in reversed(self._kept) if moment - at < KEEP_SECONDS]

    def latest(self, engine: str = "", conversation_id: str = "") -> dict[str, Any] | None:
        """The newest recent notice of that engine and/or conversation."""
        return next((n for n in self.recent()
                     if (not engine or n["engine"] == engine)
                     and (not conversation_id or conversation_id in (n["conversation_id"], n["orchestration_id"]))), None)
