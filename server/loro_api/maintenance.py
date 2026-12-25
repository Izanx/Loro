"""What Loro leaves behind, how much it takes, and a report to attach when something fails."""

from __future__ import annotations

import platform
import shutil
from collections.abc import Collection
from pathlib import Path
from typing import Any

from .handoff import redact_secrets

# Never listed here: conversations, projects, knowledge, settings or copies still waiting to be applied.
CATEGORIES = ("attachments", "logs", "removed_copies", "skill_backups")


def _files(category: str, data_dir: Path, temp_dir: Path, upload_prefix: str) -> list[Path]:
    if category == "attachments":
        return [p for p in temp_dir.glob(f"{upload_prefix}*") if p.is_file() and not p.is_symlink()]
    if category == "logs":
        logs = [*data_dir.glob("loro-api.log*"), *data_dir.glob("voxnode-api.log*")]  # compat: logs before Loro
        return [p for p in logs if p.is_file() and not p.is_symlink()]
    folder = data_dir / ("copies-removed" if category == "removed_copies" else "skill_backups")
    return [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()] if folder.is_dir() else []


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:  # it vanished between the listing and now
        return 0


def storage(data_dir: Path, temp_dir: Path, upload_prefix: str) -> list[dict[str, Any]]:
    rows = []
    for category in CATEGORIES:
        files = _files(category, data_dir, temp_dir, upload_prefix)
        rows.append({"id": category, "files": len(files), "bytes": sum(_size(p) for p in files)})
    return rows


def clean(category: str, data_dir: Path, temp_dir: Path, upload_prefix: str, keep: Collection[str] = ()) -> int:
    """Removes one kind of leftover, except the names in `keep`; returns the bytes freed.

    The log in use is emptied elsewhere."""
    freed = 0
    for path in _files(category, data_dir, temp_dir, upload_prefix):
        if path.name in keep:  # a queued message still has to send it
            continue
        try:
            size = path.stat().st_size
            path.unlink()
            freed += size
        except OSError:
            continue
    if category in ("removed_copies", "skill_backups"):
        shutil.rmtree(data_dir / ("copies-removed" if category == "removed_copies" else "skill_backups"),
                      ignore_errors=True)
    return freed


def prune_case_bank(bank: Any) -> int:
    """The retention of the case bank: 300 cases and 180 days per project (with their refs), attempts 90 days and 2000 rows.
    Returns the cases removed. Nothing to do (and nothing created) while the bank has never saved anything."""
    return int(bank.prune())


def prune_task_state(store: Any) -> int:
    """Saved task states: 30 days, and 24 hours after the agent marked the task as finished. Returns how many went."""
    return int(store.prune())


def _engine_line(engine: dict[str, Any]) -> str:
    status = engine.get("status") or {}
    found = "installed" if status.get("installed") else "not found"
    return f"{engine.get('id')}: {found} {status.get('version') or ''}".rstrip()


def diagnostics(version: str, settings: dict[str, Any], engines: list[dict[str, Any]],
                rows: list[dict[str, Any]], log_text: str, known_secrets: tuple[str, ...]) -> str:
    """A plain-text report: versions, settings without keys, engines, sizes and the end of the log."""
    lines = [f"Loro {version}", f"{platform.system()} {platform.release()} · Python {platform.python_version()}",
             "", "[settings]", *(f"{key} = {value}" for key, value in settings.items()),
             "", "[engines]", *(_engine_line(e) for e in engines),
             "", "[storage]", *(f"{row['id']}: {row['files']} files, {row['bytes']} bytes" for row in rows),
             "", "[log]", *log_text.splitlines()[-400:]]
    text = redact_secrets("\n".join(lines), known_secrets=known_secrets)[0]
    return text.replace(str(Path.home()), "~") + "\n"
