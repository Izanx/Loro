"""Parse machine-readable Git workspace output."""

from __future__ import annotations

from typing import Any


def status_files(raw: str) -> list[dict[str, Any]]:
    fields = iter(raw.split("\0"))
    files = []
    for field in fields:
        if len(field) < 4:
            continue
        index, worktree = field[0], field[1]
        path = field[3:]
        previous_path = next(fields, "") if index in "RC" or worktree in "RC" else ""
        files.append(
            {
                "path": path,
                "previous_path": previous_path,
                "status": field[:2].strip(),
                "source": "git",
                "staged": index not in (" ", "?", "!"),
                "unstaged": worktree not in (" ", "?", "!"),
                "untracked": index == "?" and worktree == "?",
            }
        )
    return files


def commit_rows(raw: str) -> list[dict[str, str]]:
    # Every commit ends with a NUL, and its subject may be empty: drop only the last terminator.
    fields = raw.removesuffix("\0").split("\0")
    rows = []
    for start in range(0, len(fields) - 3, 4):
        commit, author, timestamp, subject = fields[start : start + 4]
        rows.append(
            {"id": commit.strip(), "author": author, "created_at": timestamp, "subject": subject}
        )
    return rows
