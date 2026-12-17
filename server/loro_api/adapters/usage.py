"""Normalize engine rate-limit windows into Loro quota items.

Every item uses the schema shared with the Antigravity adapter and the clients:
``{"group", "window", "remaining_percent", "reset_at"}`` where ``reset_at`` is ISO 8601.
"""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import i18n


def window_label(minutes: float | None) -> str:
    """Human label for a rate-limit window length."""
    if not minutes:
        return i18n.t("Limit")
    if minutes >= 7 * 24 * 60 - 60:
        return "Semanal"
    if minutes >= 24 * 60:
        return f"{round(minutes / (24 * 60))}d"
    return f"{round(minutes / 60)}h"


def reset_iso(epoch_seconds: Any) -> str:
    if not isinstance(epoch_seconds, (int, float)) or epoch_seconds <= 0:
        return ""
    return datetime.fromtimestamp(epoch_seconds, UTC).isoformat()


def expire_elapsed_windows(quotas: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    """Windows whose reset time has already passed start again from zero.

    Claude and the Codex log fallback only report the limits while a turn runs, so a snapshot keeps saying
    "0 % left" long after the window reset. Once its `reset_at` is in the past the window is shown as fully
    available, with no reset time (the next one is unknown until the next turn reports it). Anything used
    since the reset arrives with the next turn, which refreshes the snapshot.
    """
    current = now or datetime.now(UTC)
    result = []
    for quota in quotas:
        try:
            reset = datetime.fromisoformat(str(quota.get("reset_at") or "")) if quota.get("reset_at") else None
        except ValueError:
            reset = None
        if reset is not None and reset <= current:
            quota = {**quota, "remaining_percent": 100, "reset_at": ""}
        result.append(quota)
    return result


def quota_item(group: str, window: str, used_percent: float, resets_at: Any, model_scope: str = "") -> dict[str, Any]:
    """`model_scope` names the only model family a window limits ("opus"); empty = the whole engine."""
    remaining = max(0, min(100, round(100 - used_percent)))
    item = {"group": group, "window": window, "remaining_percent": remaining, "reset_at": reset_iso(resets_at)}
    if model_scope:
        item["model_scope"] = model_scope
    return item


def write_json(path: Path, value: Any) -> None:
    """Atomically persist a small JSON snapshot next to the other Loro state files."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temp = Path(file.name)
    try:
        temp.write_text(json.dumps(value), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
