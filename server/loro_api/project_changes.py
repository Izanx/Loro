"""CAP-3/CAP-4: what a project's folder has changed so far (branch, files, added and removed lines), cheap and cached."""

from __future__ import annotations

import subprocess
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import wait as futures_wait
from pathlib import Path

from . import diffstat
from .git_safe import hardened

CACHE_SECONDS = 20.0
GIT_SECONDS = 5
_cache: dict[str, tuple[float, dict[str, object] | None]] = {}
_lock = threading.Lock()


def _git(root: str, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", root, *hardened(root, args)], capture_output=True, timeout=GIT_SECONDS)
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
        if len(_last) > 200:
            _last.clear()
        _last[workdir] = value
    return value


_reading: dict[str, Future[dict[str, object] | None]] = {}
_last: dict[str, dict[str, object] | None] = {}  # the last value of each folder, kept through `forget`
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="project-changes")


def of_many(folders: list[str], wait: float = 1.0) -> dict[str, dict[str, object] | None]:
    """`of` for several folders at once, waiting a moment at most: a slow one gives what was last known and goes on
    being read, for the next list. Two lists asked together share the reading."""
    now, found, waiting = time.monotonic(), {}, {}
    with _lock:
        for folder in folders:
            hit = _cache.get(folder)
            if hit and now - hit[0] < CACHE_SECONDS:
                found[folder] = hit[1]
                continue
            job = _reading.get(folder)
            if job is None or job.done():
                job = _reading[folder] = _pool.submit(of, folder)
            waiting[folder] = job
    done, _ = futures_wait(waiting.values(), timeout=wait)
    for folder, job in waiting.items():
        found[folder] = job.result() if job in done and job.exception() is None else _last.get(folder)
    return found


def forget() -> None:
    """A turn ended: what the folders changed is not what was read while it ran, so the next list reads it again."""
    with _lock:
        _cache.clear()
