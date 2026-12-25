"""Security log (A2): who got in and what sensitive thing changed, with an alert for what the owner must know."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import i18n, notify_webhook

logger = logging.getLogger("loro-api")

MAX_BYTES = 512_000
# Kinds that also go out through the owner's webhook. The text never carries keys or conversation content.
ALERTS = {
    "device_paired": i18n.mark("Loro: a new device was paired."),
    "token_regenerated": i18n.mark("Loro: the access key was changed."),
    "remote_terminal_enabled": i18n.mark("Loro: the remote terminal was turned on."),
    "free_network": i18n.mark("Loro: a post was given a free network."),
    "too_many_failures": i18n.mark("Loro: many failed access attempts."),
    "sensitive_output": i18n.mark("Loro: an agent mentioned sensitive paths you had not asked about."),
}

_lock = threading.Lock()
_path: Path | None = None
_webhook: Callable[[], str] = str  # no address until configured
_pending: set[asyncio.Task[bool]] = set()


def configure(data_dir: Path, webhook: Callable[[], str]) -> None:
    global _path, _webhook
    _path = data_dir / "audit.jsonl"
    _webhook = webhook


def record(kind: str, detail: str = "", ip: str = "") -> None:
    if _path is None:
        return
    entry = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "kind": kind, "detail": detail[:200], "ip": ip,
             "alert": kind in ALERTS}
    try:
        with _lock:
            if _path.is_file() and _path.stat().st_size > MAX_BYTES:
                os.replace(_path, _path.with_suffix(".old.jsonl"))
            fd = os.open(_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        logger.warning("Could not write the security log", exc_info=True)
    url = _webhook()
    if url and kind in ALERTS:
        try:
            task = asyncio.get_running_loop().create_task(notify_webhook.send(url, i18n.t(ALERTS[kind])))
        except RuntimeError:
            return
        _pending.add(task)
        task.add_done_callback(_pending.discard)


def recent(limit: int = 100) -> list[dict[str, Any]]:
    """Newest first; after a rotation, the previous generation fills what the current file does not have."""
    if _path is None:
        return []
    entries: list[dict[str, Any]] = []
    for path in (_path, _path.with_suffix(".old.jsonl")):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
            if len(entries) >= limit:
                return entries
    return entries
