"""Which memories talk about files that changed after the memory was written (or last confirmed).

Nothing is stored about it: it depends on the repository as it is now. One Git question per distinct commit (not per
memory), remembered for a few seconds, never longer than two seconds in all, and any failure means «nothing is
outdated»: a rebase, a shallow clone or a project without Git must never mark a memory nor stop a turn.
"""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from typing import Any

from .timed_value import TimedValue
from .turn_changes import _git

logger = logging.getLogger("loro-api")

GIT_SECONDS = 2.0  # the limit for everything one look at a project asks Git
CACHE_SECONDS = 5.0
_CACHE: dict[tuple[str, str, str], TimedValue[frozenset[str] | None]] = {}


def forget() -> None:
    """A memory was approved, edited or confirmed: the next look asks Git again."""
    _CACHE.clear()


def head_commit(root: Path) -> str:
    """HEAD of the project, or "" when it is not a repository, has no commits yet, or Git does not answer."""
    try:
        return _git(root, "rev-parse", "-q", "--verify", "HEAD", timeout=GIT_SECONDS).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _changed_since(root: Path, base: str, head: str, deadline: float) -> frozenset[str] | None:
    """Files that differ between `base` and the working tree (uncommitted changes count), or None if Git cannot say.
    Raises TimeoutError when the shared time ran out."""
    key = (str(root), head, base)
    cached = _CACHE.get(key)
    if cached is not None and (known := cached.get(time.monotonic())) is not None:
        return known
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    try:
        out = _git(root, "diff", "--name-only", "-z", "--no-renames", base, timeout=left)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError from exc
    except (OSError, subprocess.SubprocessError):
        return None  # an unknown commit (rebased away), not a repository…
    names = frozenset(part for part in out.split("\0") if part)
    holder: TimedValue[frozenset[str] | None] = TimedValue(CACHE_SECONDS)
    holder.set(time.monotonic(), names)
    _CACHE[key] = holder
    return names


def stale_paths(root: Path, entries: list[dict[str, Any]]) -> dict[str, list[str]]:
    """entry id -> the files it names that changed since it was written (or last confirmed).

    Only memories of a project that know their commit are looked at; the rest (general ones, those made before
    this existed) are never marked, there is nothing to compare them with."""
    by_commit: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        base = str(entry.get("verified_commit") or entry.get("source_commit") or "")
        if entry.get("scope") == "project" and base and entry.get("paths"):
            by_commit.setdefault(base, []).append(entry)
    if not by_commit:
        return {}
    deadline = time.monotonic() + GIT_SECONDS
    head = head_commit(root)
    result: dict[str, list[str]] = {}
    try:
        for base, group in by_commit.items():
            changed = _changed_since(root, base, head, deadline)
            if changed is None:
                continue  # unknown commit: say nothing
            for entry in group:
                hit = [p for p in entry["paths"] if p in changed or not (root / p).exists()]
                if hit:
                    result[entry["id"]] = hit
    except TimeoutError:
        logger.info("Git took too long to tell which memories are outdated; none is marked")
        return {}
    return result
