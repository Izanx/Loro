"""Reading what a CLI writes, one line at a time, without one enormous line ending the turn."""

from __future__ import annotations

import asyncio
import logging

LIMIT = 16 * 1024 * 1024  # what a line may hold: a big file or a screenshot inside a tool's output

logger = logging.getLogger(__name__)


async def read_line(stream: asyncio.StreamReader) -> bytes:
    """The next line, `b""` at the end. A line longer than the stream's limit is dropped and the next one is given."""
    while True:
        try:
            return await stream.readline()
        except ValueError as exc:
            logger.warning("Dropped a line longer than the limit: %s", exc)
            # What did not fit was thrown away; when its end had not arrived yet, the rest is not a line of its own.
            if "found, but" not in str(exc):
                await _drop_rest(stream)


async def _drop_rest(stream: asyncio.StreamReader) -> None:
    while True:
        try:
            await stream.readline()
            return
        except ValueError as exc:
            if "found, but" in str(exc):
                return
