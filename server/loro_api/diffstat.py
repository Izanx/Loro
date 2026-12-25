"""How many lines each file of a unified diff adds and removes, for the file lists of the clients."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .worktrees import _header_path, _unquote

TOTAL_BYTES = 32_000_000
_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def _name(header: str) -> str:
    """The file a «--- a/x» / «+++ b/x» line names, without the a/ or b/ prefix."""
    name = header[4:].split("\t", 1)[0].strip()
    if name.startswith('"') and name.endswith('"'):
        decoded = _unquote(name.encode())
        name = decoded[0].decode("utf-8", errors="replace") if decoded else name[1:-1]
    return name[2:] if name[:2] in {"a/", "b/"} else name


def parse(diff: str) -> dict[str, tuple[int, int]]:
    """File name -> (added, removed). Works for `git diff` and for difflib output (no «diff --git» lines)."""
    stats: dict[str, list[int]] = {}
    current: list[int] | None = None
    old_name = ""
    old_left = new_left = 0  # lines still to come in the open hunk: a header-looking line inside it is content
    for line in diff.splitlines():
        if old_left or new_left:
            if line.startswith("+"):
                new_left -= 1
                if current is not None:
                    current[0] += 1
            elif line.startswith("-"):
                old_left -= 1
                if current is not None:
                    current[1] += 1
            elif line.startswith("\\"):
                pass
            else:
                old_left -= 1
                new_left -= 1
            old_left, new_left = max(0, old_left), max(0, new_left)
            continue
        if line.startswith("diff --git "):
            tail = line[len("diff --git "):]
            guess = _header_path(line.encode()) or (tail.split(" b/")[-1] if " b/" in tail else tail.split(" ")[-1])
            current = stats.setdefault(guess, [0, 0])
        elif line.startswith("--- "):
            old_name = _name(line)
        elif line.startswith("+++ "):
            new_name = _name(line)
            current = stats.setdefault(old_name if new_name == "/dev/null" else new_name, [0, 0])
        elif (match := _HUNK.match(line)):
            old_left = int(match.group(1) if match.group(1) is not None else 1)
            new_left = int(match.group(2) if match.group(2) is not None else 1)
    return {name: (added, removed) for name, (added, removed) in stats.items()}


def annotate(files: list[dict[str, Any]], diff: str) -> list[dict[str, Any]]:
    """Each file that the diff covers gets `additions` and `deletions`; the others are left as they are."""
    if not files or not diff:
        return files
    stats = parse(diff)
    out = []
    for item in files:
        keys = [str(item.get("display_path") or ""), str(item.get("path") or "")]
        found = next((stats[k] for k in keys if k and k in stats), None)
        if found is None:
            path = keys[1]
            found = next((value for name, value in stats.items() if path.endswith("/" + name)), None)
        out.append({**item, "additions": found[0], "deletions": found[1]} if found else item)
    return out


def count_untracked(files: list[dict[str, Any]], root: str | Path, limit: int = 1_000_000) -> list[dict[str, Any]]:
    """`git diff` leaves untracked files out: their lines all count as added (a binary or huge file is left unmeasured)."""
    out = []
    left = TOTAL_BYTES  # a folder with thousands of new files is not read whole each time
    for item in files:
        if not item.get("untracked") or "additions" in item:
            out.append(item)
            continue
        target = Path(root) / str(item.get("path") or "")
        try:
            if left > 0 and target.is_file() and not target.is_symlink() and target.stat().st_size <= limit:  # FSG-26: a link may lead outside the project
                data = target.read_bytes()
                left -= max(len(data), 4096)  # opening each one costs too
                if b"\0" not in data:
                    lines = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
                    out.append({**item, "additions": lines, "deletions": 0})
                    continue
        except OSError:
            pass
        out.append(item)
    return out
