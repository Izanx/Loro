"""Which files a turn touched in the working tree, and a bounded Git summary of them."""

from __future__ import annotations

import subprocess
from pathlib import Path

from ..git_safe import NO_FSMONITOR, hardened


def workdir_snapshot(workdir: str, limit: int = 3000) -> dict[str, tuple[int, int]]:
    """(mtime_ns, size) of every changed or untracked file in a Git working tree.

    Comparing two snapshots tells which files a turn touched, whatever tool it used (an edit
    tool, a shell redirect, a script). Outside Git it returns {} and only tool events count.
    """

    try:
        root = subprocess.run(["git", *NO_FSMONITOR, "-C", workdir, "rev-parse", "--show-toplevel"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=10, check=True).stdout.strip()
        raw = subprocess.run(["git", "-C", root, *hardened(root, ("status", "--porcelain=v1", "-z", "--untracked-files=all"))],
                             capture_output=True, timeout=20, check=True).stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return {}
    out: dict[str, tuple[int, int]] = {}
    fields = iter(raw.split("\0"))
    for entry in fields:
        if len(entry) < 4:
            continue
        if entry[0] in "RC":
            next(fields, "")
        path = Path(root) / entry[3:]
        try:
            st = path.stat()
            out[str(path)] = (st.st_mtime_ns, st.st_size)
        except OSError:
            out[str(path)] = (-1, -1)  # deleted
        if len(out) >= limit:
            break
    return out


def changed_file_context(workdir: str, files: list[str], scope: list[str]) -> tuple[str, list[str]]:
    """Return a bounded Git stat and advisory paths outside the requested repository scope."""

    if not files:
        return "", []
    try:
        root = Path(subprocess.run(
            ["git", *NO_FSMONITOR, "-C", workdir, "rev-parse", "--show-toplevel"], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=3, check=True,
        ).stdout.strip()).resolve()
    except (OSError, subprocess.SubprocessError):
        return "", []
    relative: list[str] = []
    for path in files[:100]:
        try:
            resolved = Path(path).resolve() if Path(path).is_absolute() else (Path(workdir) / path).resolve()
            name = resolved.relative_to(root).as_posix()
        except ValueError:
            continue
        if name not in relative:
            relative.append(name)
    requested = [Path(path).as_posix().rstrip("/") for path in scope]
    outside = [name for name in relative if requested and not any(
        name == folder or name.startswith(folder + "/") for folder in requested
    )]
    try:
        stat = subprocess.run(
            ["git", "-C", str(root), *hardened(root, ("diff", "--stat", "--", *relative[:40]))],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3, check=True,
        ).stdout.strip()[:1000]
    except (OSError, subprocess.SubprocessError):
        stat = ""
    return stat, outside[:20]
