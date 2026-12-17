"""Run an agent turn independently of the client connection that started it.

Phones drop their connection all the time (screen off, app in background, Wi-Fi to mobile data).
If the agent's event generator were consumed directly by the WebSocket/SSE response, a dropped
connection would close the generator and kill the agent mid-turn, losing all its work. A LiveRun
drives the generator in its own task and lets any number of listeners follow its events; a
listener going away never stops the run. Cancelling is still possible through the explicit
cancel endpoints, which terminate the agent process.
"""

from __future__ import annotations

import asyncio
import bisect
import contextvars
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from . import i18n
from .keep_awake import keep_awake
from .tool_labels import with_tool_label

logger = logging.getLogger("loro-api")

_running: set[asyncio.Task[None]] = set()
_CURRENT_LIVE_RUN: contextvars.ContextVar[LiveRun | None] = contextvars.ContextVar("loro_live_run", default=None)


def current_live_run() -> LiveRun | None:
    return _CURRENT_LIVE_RUN.get()

# A run nobody is watching that sits on a permission prompt can never continue, but it keeps the
# single execution slot busy (no engine switch, no new prompts) until the engine times out.
ABANDONED_PERMISSION_SECONDS = 180
WATCHDOG_INTERVAL = 15

# Events of one run kept in memory. A turn has no time limit, so without a cap a long one grows for hours.
MAX_RUN_EVENTS = 4000
_MERGEABLE_KEYS = ("text", "seq", "sequence", "_parts")


def _same_stream(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Two pieces of the same reply: both are text deltas that differ only in their text and numbering."""
    if first.get("type") != "delta" or second.get("type") != "delta":
        return False
    return ({k: v for k, v in first.items() if k not in _MERGEABLE_KEYS}
            == {k: v for k, v in second.items() if k not in _MERGEABLE_KEYS})


def compact_events(events: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Fewer events with the same reply: join consecutive text deltas, then drop the oldest activity steps.

    A joined delta remembers where each original piece ended (`_parts`), so a follower that already has
    some of them receives only the rest. Text, permissions and the final event are never dropped.
    """
    groups: list[list[dict[str, Any]]] = []
    for event in events:
        if groups and _same_stream(groups[-1][0], event):
            groups[-1].append(event)
        else:
            groups.append([event])
    joined: list[dict[str, Any]] = []
    for group in groups:
        if len(group) == 1:
            joined.append(group[0])
            continue
        parts: list[tuple[int, int]] = []
        length = 0
        for event in group:
            parts.extend((seq, length + end) for seq, end in event.get("_parts")
                         or [(event["seq"], len(str(event.get("text") or "")))])
            length += len(str(event.get("text") or ""))
        joined.append({**group[-1], "text": "".join(str(e.get("text") or "") for e in group), "_parts": parts})
    excess = len(joined) - limit * 3 // 4  # leave room, so this does not run again at the next event
    kept: list[dict[str, Any]] = []
    for event in joined:
        if excess > 0 and event.get("type") == "status":
            excess -= 1
            continue
        kept.append(event)
    return kept


def _unseen(event: dict[str, Any], after_seq: int) -> dict[str, Any]:
    """The event as a follower at `after_seq` needs it: without the text pieces it already has."""
    parts = event.get("_parts")
    if parts is None:
        return event
    start = max((end for seq, end in parts if seq <= after_seq), default=0)
    clean = {k: v for k, v in event.items() if k != "_parts"}
    return {**clean, "text": str(event.get("text") or "")[start:]} if start else clean


def pending_kind(permission_id: object, questions: object) -> str:
    """What the user must answer before the run can go on: a permission, a question, or nothing."""
    if permission_id:
        return "permission"
    if questions:
        return "question"
    return "none"


class LiveRun:
    def __init__(
        self,
        events: AsyncIterator[dict[str, Any]],
        on_abandoned: Callable[[], Awaitable[Any]] | None = None,
    ) -> None:
        self._events: list[dict[str, Any]] = []
        self._seq = 0
        self._changed = asyncio.Condition()
        self._finished = False
        self._listeners = 0
        self._last_event_at = time.monotonic()
        self._on_abandoned = on_abandoned
        self._compact_at = MAX_RUN_EVENTS
        for task in (asyncio.create_task(self._drive(events)), asyncio.create_task(self._watch())):
            # Keep a strong reference so the run survives every listener disconnecting.
            _running.add(task)
            task.add_done_callback(_running.discard)

    async def _watch(self) -> None:
        """Log orphaned runs and cancel the ones stuck on a permission nobody can answer."""
        reported = False
        while not self._finished:
            await asyncio.sleep(WATCHDOG_INTERVAL)
            if self._finished or self._listeners:
                reported = False
                continue
            idle = time.monotonic() - self._last_event_at
            last = self._events[-1]["type"] if self._events else "none"
            if not reported:
                logger.warning("Agent run has no listeners (last event: %s, idle %.0fs)", last, idle)
                reported = True
            if await self.abandon_if_stuck(idle):
                return

    async def abandon_if_stuck(self, idle: float) -> bool:
        """Cancel a run waiting on a permission nobody answers. Says why first, so the user sees it later (AVI-08)."""
        last = self._events[-1]["type"] if self._events else "none"
        if self._finished or self._listeners or last != "permission_request" or not self._on_abandoned:
            return False
        if self._events[-1].get("agent_role") == "executor":
            return False  # 72: an executor's request is denied on its own after this time; the turn goes on
        if idle <= ABANDONED_PERMISSION_SECONDS:
            return False
        logger.warning("Cancelling agent run abandoned on a permission request for %.0fs", idle)
        await self.push({
            "type": "error",
            "code": "abandoned_permission",
            "message": i18n.t("Run cancelled after {} s waiting for an approval nobody answered.", int(idle)),
        })
        await self._on_abandoned()
        return True

    async def _drive(self, events: AsyncIterator[dict[str, Any]]) -> None:
        token = _CURRENT_LIVE_RUN.set(self)
        try:
            with keep_awake():
                async for event in events:
                    async with self._changed:
                        self._append(event)
        except Exception as exc:
            logger.exception("Agent run failed")
            async with self._changed:
                self._append({"type": "error", "message": str(exc) or i18n.t("The run failed.")})
        finally:
            _CURRENT_LIVE_RUN.reset(token)
            async with self._changed:
                self._finished = True
                self._changed.notify_all()

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def last_event(self) -> dict[str, Any] | None:
        """The latest event, to tell how a finished run ended."""
        return self._events[-1] if self._events else None

    async def push(self, event: dict[str, Any]) -> None:
        """Append an out-of-band event (e.g. MCP progress_voice) while the run is active."""
        async with self._changed:
            if not self._finished:
                self._append(event)

    def _append(self, event: dict[str, Any]) -> None:
        """Number and keep an event. The caller holds `_changed`."""
        self._seq += 1
        self._events.append({**event, "seq": self._seq})
        if len(self._events) > self._compact_at:
            self._events = compact_events(self._events, MAX_RUN_EVENTS)
            # Events that cannot be dropped may fill the cap: wait for more before trying again.
            self._compact_at = max(MAX_RUN_EVENTS, len(self._events) + MAX_RUN_EVENTS // 4)
        self._last_event_at = time.monotonic()
        self._changed.notify_all()

    async def wait_finished(self) -> None:
        async with self._changed:
            await self._changed.wait_for(lambda: self._finished)

    async def follow(self, after_seq: int = 0) -> AsyncIterator[dict[str, Any]]:
        """Yield events of the run with `seq > after_seq` until it finishes."""
        self._listeners += 1
        try:
            async for event in self._follow(after_seq=after_seq):
                yield with_tool_label(event)
        finally:
            self._listeners -= 1

    async def _follow(self, after_seq: int = 0) -> AsyncIterator[dict[str, Any]]:
        cursor = max(0, after_seq)  # a sequence number, not a position: compaction moves positions
        while True:
            async with self._changed:
                seen = cursor

                def ready() -> bool:
                    return self._seq > seen or self._finished  # noqa: B023 - used immediately

                await self._changed.wait_for(ready)
                start = bisect.bisect_right(self._events, seen, key=lambda ev: int(ev["seq"]))
                batch = [_unseen(ev, seen) for ev in self._events[start:]]
                finished = self._finished
                cursor = max(cursor, self._seq)
            for event in batch:
                yield event
            if finished and cursor >= self._seq:
                return
