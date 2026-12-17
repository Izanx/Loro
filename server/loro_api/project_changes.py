"""CAP-3/CAP-4: what a project's folder has changed so far (branch, files, added and removed lines), cheap and cached."""

from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

from . import diffstat
from .git_safe import safe_args

CACHE_SECONDS = 20.0
GIT_SECONDS = 5
_cache: dict[str, tuple[float, dict[str, object] | None]] = {}
_lock = threading.Lock()


def _git(root: str, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", root, "-c", "core.fsmonitor=false", *safe_args(args)], capture_output=True, timeout=GIT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else None


def parse_numstat(text: str) -> tuple[int, int, int]:
    """(files, added, removed) of `git diff --numstat`; a binary file («-») counts as a file with no lines."""
    files = added = removed = 0
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        files += 1
        added += int(parts[0]) if parts[0].isdigit() else 0
        removed += int(parts[1]) if parts[1].isdigit() else 0
    return files, added, removed


def compute(workdir: str) -> dict[str, object] | None:
    """None when the folder is not a repository."""
    root = str(Path(workdir).expanduser())
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is None:
        return None
    numstat = _git(root, "diff", "HEAD", "--numstat") or _git(root, "diff", "--numstat") or ""
    files, added, removed = parse_numstat(numstat)
    untracked = [name for name in (_git(root, "ls-files", "-z", "--others", "--exclude-standard") or "").split("\0") if name]
    # The Repository panel (/diff) counts an untracked file's lines the same way: same function, same limits.
    measured = diffstat.count_untracked([{"path": name, "untracked": True} for name in untracked], root)
    added += sum(int(item.get("additions", 0)) for item in measured)
    return {"branch": branch.strip(), "files": files + len(untracked), "additions": added, "deletions": removed}


def of(workdir: str) -> dict[str, object] | None:
    """`compute` kept for a few seconds: the conversation list asks for every project on each refresh."""
    now = time.monotonic()
    with _lock:
        hit = _cache.get(workdir)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    value = compute(workdir)
    with _lock:
        _cache[workdir] = (now, value)
    return value


def forget() -> None:
    """A turn ended: what the folders changed is not what was read while it ran, so the next list reads it again."""
    with _lock:
        _cache.clear()
