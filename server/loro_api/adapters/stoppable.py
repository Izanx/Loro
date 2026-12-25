"""Work that has no process of the turn to kill (a compaction) still ends when the owner presses «Stop» (REV10-B6)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Any

POLL_SECONDS = 0.3


async def unless_stopped(runtime: dict[str, Any], work: Awaitable[Any]) -> bool:
    """Waits for `work`; True when it ended, False when Stop came first (`work` is cancelled, and cleans up as it
    does when it times out). What `work` raises is raised."""
    task = asyncio.ensure_future(work)
    try:
        while not task.done():
            if runtime.get("cancel_requested"):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return False
            await asyncio.wait({task}, timeout=POLL_SECONDS)
        task.result()
        return True
    finally:
        if not task.done():
            task.cancel()
