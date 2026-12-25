"""Asking the user before an agent acts, for CLIs that wait for the answer on their input (safe mode)."""

from __future__ import annotations

import asyncio
import uuid
from collections import deque
from collections.abc import AsyncGenerator, Callable
from typing import Any

from .. import i18n
from ..stream_lines import read_line

# The line the CLI expects for "approved" or "rejected"; the text tells the agent why it was rejected (72).
Reply = Callable[[bool, str], bytes]
PERMISSION_FULL_CHARS = 4000  # of the whole command, for the owner to read before saying yes


class Approvals:
    """One request on screen at a time: an agent may ask several at once, and each answer goes to its own."""

    def __init__(self, runtime: dict[str, Any]) -> None:
        self.runtime = runtime
        self.answered = asyncio.Event()
        self._waiting: deque[tuple[dict[str, Any], Reply]] = deque()
        runtime.update(pending_permission_id=None, permission_reply=None, permission_answered=self.answered.set)

    def ask(self, request_id: str, tool: str, detail: str, title: str, reply: Reply,
            extra: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """The event to show now, or None when it has to wait for the one before it. `extra` is what the engine
        also knows (UX-1): `full` (the whole command), `reason` and `paths`, for the user to see before approving."""
        self._waiting.append(({"type": "permission_request", "request_id": request_id, "tool_name": tool,
                               "detail": detail[:300], "title": title, **(extra or {})}, reply))
        return None if self.runtime.get("pending_permission_id") else self.next()

    def next(self) -> dict[str, Any] | None:
        if self.runtime.get("pending_permission_id") or not self._waiting:
            return None
        event, reply = self._waiting.popleft()
        nonce = uuid.uuid4().hex
        self.runtime.update(pending_permission_id=event["request_id"], pending_permission_nonce=nonce,
                            permission_reply=reply, status=i18n.t("Waiting for approval…"))
        return {**event, "request_nonce": nonce}

    def progress(self) -> list[dict[str, Any]]:
        """What an answer that has just arrived leaves to tell: that it was answered, and the next request in line."""
        if not self.answered.is_set():
            return []
        self.answered.clear()
        return [event for event in (self.runtime.pop("permission_resolution", None), self.next()) if event]

    def cancel(self, request_id: str) -> None:
        """The CLI no longer needs that answer."""
        self._waiting = deque(item for item in self._waiting if item[0]["request_id"] != request_id)
        if self.runtime.get("pending_permission_id") == request_id:
            self.runtime.update(pending_permission_id=None, permission_reply=None)
            self.answered.set()

    async def lines(self, stream: asyncio.StreamReader, silence_seconds: float) -> AsyncGenerator[tuple[str, Any]]:
        """`("line", bytes)` from the CLI and `("ask", event)` when a queued request gets its turn.

        Silence only counts while the CLI is the one working: the user may take as long as they like.
        (A request nobody can see is cancelled by the run's own watch.)
        """
        reading: asyncio.Task[bytes] | None = None
        deciding: asyncio.Task[Any] | None = None
        try:
            while True:
                reading = reading or asyncio.ensure_future(read_line(stream))
                deciding = deciding or asyncio.ensure_future(self.answered.wait())
                limit = None if self.runtime.get("pending_permission_id") else silence_seconds
                done, _ = await asyncio.wait({reading, deciding}, timeout=limit, return_when=asyncio.FIRST_COMPLETED)
                if not done:
                    raise TimeoutError
                if deciding in done:
                    deciding = None
                    for event in self.progress():
                        yield "ask", event
                if reading in done:
                    line = reading.result()
                    reading = None
                    if not line:
                        return
                    yield "line", line
        finally:
            for task in (reading, deciding):
                if task is not None and not task.done():
                    task.cancel()
