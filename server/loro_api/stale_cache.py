"""Cache for slow questions to the engine CLIs ("are you signed in?", "how much quota is left?").

A recent answer is returned at once; an old one is also returned at once while a new one is fetched in the
background, so only the very first question ever waits.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger("loro-api")


class StaleCache:
    def __init__(self, fresh_seconds: float) -> None:
        self.fresh_seconds = fresh_seconds
        self._values: dict[str, tuple[float, Any]] = {}
        self._pending: dict[str, asyncio.Task[Any]] = {}

    def _refresh(self, key: str, fetch: Callable[[], Awaitable[Any]]) -> asyncio.Task[Any]:
        """One question at a time per key, shared by everyone waiting for it."""
        task = self._pending.get(key)
        if task is None or task.done() or task.get_loop() is not asyncio.get_running_loop():
            async def run() -> Any:
                value = await fetch()
                self._values[key] = (time.monotonic(), value)
                return value

            task = asyncio.ensure_future(run())
            task.add_done_callback(self._log_failure)
            self._pending[key] = task
        return task

    @staticmethod
    def _log_failure(task: asyncio.Task[Any]) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.warning("Could not refresh a value in the background: %s", task.exception())

    async def get(self, key: str, fetch: Callable[[], Awaitable[Any]]) -> Any:
        known = self._values.get(key)
        if known is None:
            return await asyncio.shield(self._refresh(key, fetch))
        if time.monotonic() - known[0] >= self.fresh_seconds:
            self._refresh(key, fetch)
        return known[1]

    def put(self, key: str, value: Any) -> None:
        self._values[key] = (time.monotonic(), value)

    def forget(self, prefix: str = "") -> None:
        for key in [k for k in self._values if k.startswith(prefix)]:
            del self._values[key]
