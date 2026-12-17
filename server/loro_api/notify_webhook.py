"""Outgoing notice when a run needs the user (AVI-12): one webhook, e.g. ntfy, Telegram or Home Assistant.

The notice never carries the conversation: only that something needs a decision. It goes in the background
with a short timeout, so a slow or dead receiver never holds the agent's turn.
"""

from __future__ import annotations

import asyncio
import logging
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from . import i18n

logger = logging.getLogger("loro-api")

NOTICES: dict[str, str] = {
    "permission_request": i18n.mark("Loro needs your approval: an agent is waiting for your decision."),
    "question": i18n.mark("Loro has a question: an agent is waiting for your answer."),
    "error": i18n.mark("Loro: a task ended with an error. Open Loro to see it."),
    "done": i18n.mark("Loro has finished the task."),
    "terminal": i18n.mark("Loro: a terminal command has finished."),
    "changes": i18n.mark("Loro: changes are waiting for your approval. Open Loro to review them."),
}
TIMEOUT_SECONDS = 5
_pending: set[asyncio.Task[bool]] = set()


def valid_webhook(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc) and len(url) <= 300


def notice_for(event: dict[str, Any]) -> str | None:
    kind = str(event.get("type") or "")
    notice = NOTICES.get("changes" if kind == "done" and event.get("sandbox") and not event["sandbox"].get("branch") else kind)
    return i18n.t(notice) if notice else None


def _post(url: str, message: str) -> int:
    request = urllib.request.Request(
        url,
        data=message.encode("utf-8"),
        headers={"Content-Type": "text/plain; charset=utf-8", "X-Title": "Loro"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - owner-set URL
        return int(response.status)


async def send(url: str, message: str) -> bool:
    try:
        await asyncio.wait_for(asyncio.to_thread(_post, url, message), timeout=TIMEOUT_SECONDS + 1)
        return True
    except Exception:
        logger.warning("Could not send the notice to the configured webhook")
        return False


def notify_event(url: str, event: dict[str, Any]) -> None:
    """Fire and forget: the caller keeps streaming while the notice goes out."""
    message = notice_for(event)
    if not url or not message:
        return
    task = asyncio.create_task(send(url, message))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
