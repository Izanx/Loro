"""The «Repository» tab (REPO-2): history with its lane graph, one commit in detail, and the repository at a glance.

The lanes are worked out here, once, so the web (SVG) and Android (Canvas) only draw what each row says.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import git_extras, i18n
from .diff_limit import truncate_diff

MAX_COMMITS = 1000
# How many colours the clients cycle through; a lane keeps its colour from top to bottom.
COLORS = 8
_SHA = re.compile(r"[0-9a-fA-F]{7,64}")
_FIELD = "\x1f"
_RECORD = "\x1e"


def _text(root: Path, *args: str) -> str:
    return git_extras._git(root, "-c", "core.quotepath=false", *args).stdout.decode("utf-8", errors="replace")


def _maybe(root: Path, *args: str) -> str:
    result = git_extras._git(root, "-c", "core.quotepath=false", *args, check=False)
    return result.stdout.decode("utf-8", errors="replace") if result.returncode == 0 else ""


def check_sha(commit: str) -> str:
    if not _SHA.fullmatch(commit or ""):
        raise git_extras.GitError(i18n.t("Invalid commit id."))
    return commit


def parse_refs(decoration: str) -> list[dict[str, str]]:
    """`%D` («HEAD -> main, origin/main, tag: v1») as labels: head, branch, remote or tag."""
    refs: list[dict[str, str]] = []
    for part in (piece.strip() for piece in decoration.split(",")):
        if not part:
            continue
        if part.startswith("HEAD -> "):
            refs.append({"name": part.removeprefix("HEAD -> "), "kind": "head"})
        elif part == "HEAD":
            refs.append({"name": "HEAD", "kind": "head"})
        elif part.startswith("tag: "):
            refs.append({"name": part.removeprefix("tag: "), "kind": "tag"})
        elif part.endswith("/HEAD"):
            continue  # «origin/HEAD» only repeats the remote's default branch
        else:
            refs.append({"name": part, "kind": "remote" if "/" in part and not part.startswith("refs/") else "branch"})
    return refs


def lanes(commits: list[dict[str, Any]]) -> int:
    """Gives every commit (newest first) its lane, colour and the lines above and below its dot; returns the width.

    `up` holds [from, to, colour] from the top edge of the row to its middle, `down` from the middle to the bottom
    edge. Free lanes are reused so the graph stays narrow, as a phone needs.
    """
    active: list[str | None] = []
    colors: list[int] = []
    next_color = 0
    width = 1

    def new_color() -> int:
        nonlocal next_color
        next_color += 1
        return (next_color - 1) % COLORS

    def free_slot(avoid: int = -1) -> int:
        for index, value in enumerate(active):
            if value is None and index != avoid:
                return index
        active.append(None)
        colors.append(0)
        return len(active) - 1

    for commit in commits:
        sha, parents = commit["id"], commit["parents"]
        mine = [index for index, value in enumerate(active) if value == sha]
        if mine:
            node = mine[0]
        else:
            node = free_slot()
            colors[node] = new_color()
        commit["lane"], commit["color"] = node, colors[node]
        commit["up"] = [[index, node if value == sha else index, colors[index]]
                        for index, value in enumerate(active) if value is not None]
        for index in mine:
            active[index] = None
        active[node] = parents[0] if parents else None
        targets = [node] if parents else []
        fresh: set[int] = set()
        for parent in parents[1:]:
            if parent in active:
                targets.append(active.index(parent))
                continue
            slot = free_slot(avoid=node)
            active[slot], colors[slot] = parent, new_color()
            targets.append(slot)
            fresh.add(slot)
        down = [[node, index, colors[index]] for index in dict.fromkeys(targets)]
        # The other lanes go straight on; a lane opened here for a merged parent starts at the dot.
        down += [[index, index, colors[index]] for index, value in enumerate(active)
                 if value is not None and index != node and index not in fresh]
        commit["down"] = down
        while active and active[-1] is None:
            active.pop()
            colors.pop()
        width = max(width, len(active), node + 1)
    return width


def history(root: Path, limit: int = 200, every_branch: bool = True) -> dict[str, Any]:
    limit = max(1, min(limit, MAX_COMMITS))
    which = ["--exclude=refs/stash", "--exclude=refs/loro/*", "--all"] if every_branch else ["HEAD"]
    raw = _maybe(root, "log", "--date-order", f"-n{limit + 1}",
                 f"--format=%H{_FIELD}%P{_FIELD}%an{_FIELD}%aI{_FIELD}%s{_FIELD}%D{_RECORD}", *which)
    commits: list[dict[str, Any]] = []
    for record in raw.split(_RECORD):
        fields = record.strip("\n").split(_FIELD)
        if len(fields) < 6:
            continue
        sha, parents, author, date, subject, decoration = fields[:6]
        commits.append({
            "id": sha, "short": sha[:7], "parents": parents.split(), "author": author, "date": date,
            "subject": subject, "refs": parse_refs(decoration),
        })
    more = len(commits) > limit
    commits = commits[:limit]
    width = lanes(commits)
    return {"commits": commits, "width": width, "more": more, "colors": COLORS}


def _numstat(raw: str) -> dict[str, tuple[int | None, int | None]]:
    """`--numstat -z`: lines added and removed per path (None for binary files); renames count under the new name."""
    stats: dict[str, tuple[int | None, int | None]] = {}
    parts = raw.split("\0")
    index = 0
    while index < len(parts):
        head = parts[index]
        if head.count("\t") < 2:
            index += 1
            continue
        added, removed, name = head.split("\t", 2)
        if name == "":  # a rename: the old and the new name follow
            name = parts[index + 2] if index + 2 < len(parts) else ""
            index += 3
        else:
            index += 1
        stats[name] = (int(added) if added.isdigit() else None, int(removed) if removed.isdigit() else None)
    return stats


def _name_status(raw: str) -> list[dict[str, str]]:
    parts = raw.split("\0")
    rows: list[dict[str, str]] = []
    index = 0
    while index < len(parts):
        status = parts[index]
        if not status:
            index += 1
            continue
        if status[0] in "RC" and index + 2 < len(parts):
            rows.append({"status": status[0], "previous_path": parts[index + 1], "path": parts[index + 2]})
            index += 3
        elif index + 1 < len(parts):
            rows.append({"status": status[0], "previous_path": "", "path": parts[index + 1]})
            index += 2
        else:
            break
    return rows


def _range(commit: str, parents: list[str]) -> list[str]:
    """What a commit changed: against its first parent, or everything for the first commit."""
    return [parents[0], commit] if parents else ["--root", commit]


def commit_detail(root: Path, commit: str) -> dict[str, Any]:
    check_sha(commit)
    raw = _text(root, "show", "-s", f"--format=%H{_FIELD}%P{_FIELD}%an{_FIELD}%aI{_FIELD}%cn{_FIELD}%cI{_FIELD}%D{_FIELD}%B",
                commit)
    fields = raw.split(_FIELD, 7)
    if len(fields) < 8:
        raise git_extras.GitError(i18n.t("Commit not found."))
    sha, parents_raw, author, date, committer, committed, decoration, body = fields
    parents = parents_raw.split()
    where = _range(sha, parents)
    names = _name_status(_text(root, "diff-tree", "--no-commit-id", "-r", "-M", "-z", "--name-status", *where))
    stats = _numstat(_text(root, "diff-tree", "--no-commit-id", "-r", "-M", "-z", "--numstat", *where))
    files = []
    for row in names:
        added, removed = stats.get(row["path"], (None, None))
        files.append({**row, "additions": added, "deletions": removed})
    message = body.strip()
    subject, _, rest = message.partition("\n")
    return {
        "id": sha, "short": sha[:7], "parents": parents, "author": author, "date": date,
        "committer": committer, "committed_at": committed, "refs": parse_refs(decoration),
        "subject": subject.strip(), "body": rest.strip(), "files": files,
    }


def commit_diff(root: Path, commit: str, path: str = "") -> str:
    """The diff of one commit (one file of it, or the whole commit), cut at a size the clients can draw."""
    check_sha(commit)
    parents = _text(root, "show", "-s", "--format=%P", commit).split()
    where = _range(commit, parents)
    target = ["--", path] if path else []
    text = _text(root, "-c", "diff.noprefix=false", "--literal-pathspecs", "diff-tree", "--no-commit-id", "-p", "-r", "-M", "--no-color", "--no-ext-diff",
                 "--no-textconv", *where, *target)
    return truncate_diff(text)


def _track(text: str) -> tuple[int, int, bool]:
    """`%(upstream:track,nobracket)`: («ahead 2, behind 1» → 2, 1); «gone» when the remote branch was deleted."""
    ahead = re.search(r"ahead (\d+)", text)
    behind = re.search(r"behind (\d+)", text)
    return int(ahead.group(1)) if ahead else 0, int(behind.group(1)) if behind else 0, text.strip() == "gone"


def overview(root: Path, managed: list[Path]) -> dict[str, Any]:
    """Everything the side list shows: branches, remotes, tags, stashes and working copies."""
    current = _maybe(root, "branch", "--show-current").strip()
    branches = []
    listed = _maybe(root, "for-each-ref", "--sort=-committerdate",
                    f"--format=%(refname:short){_FIELD}%(upstream:short){_FIELD}%(upstream:track,nobracket)"
                    f"{_FIELD}%(committerdate:iso-strict){_FIELD}%(objectname:short){_FIELD}%(subject){_FIELD}%(authorname)",
                    "refs/heads")
    for line in listed.splitlines():
        name, upstream, track, date, short, subject, author = (line.split(_FIELD) + [""] * 7)[:7]
        ahead, behind, gone = _track(track)
        branches.append({"name": name, "upstream": upstream, "ahead": ahead, "behind": behind, "gone": gone,
                         "date": date, "commit": short, "subject": subject, "author": author, "current": name == current})
    local = {b["name"]: b for b in branches}
    remotes: dict[str, list[dict[str, Any]]] = {}
    listed = _maybe(root, "for-each-ref", "--sort=-committerdate",
                    f"--format=%(refname:short){_FIELD}%(committerdate:iso-strict){_FIELD}%(objectname:short)"
                    f"{_FIELD}%(subject){_FIELD}%(authorname)", "refs/remotes")
    for line in listed.splitlines():
        ref, date, short, subject, author = (line.split(_FIELD) + [""] * 5)[:5]
        remote, _, branch = ref.partition("/")
        if not branch or branch == "HEAD":
            continue
        row: dict[str, Any] = {"name": branch, "date": date, "commit": short, "subject": subject, "author": author,
                               "local": branch in local, "ahead": 0, "behind": 0}
        if branch in local:
            # How the local branch of the same name compares: commits only it has (to push), only the remote has (to pull).
            counts = _maybe(root, "rev-list", "--left-right", "--count", f"refs/heads/{branch}...refs/remotes/{ref}").split()
            if len(counts) == 2:
                row["ahead"], row["behind"] = int(counts[0]), int(counts[1])
        remotes.setdefault(remote, []).append(row)
    fetched = ""
    common = _maybe(root, "rev-parse", "--git-common-dir").strip()
    if common:
        fetch_head = (root / common if not Path(common).is_absolute() else Path(common)) / "FETCH_HEAD"
        if fetch_head.is_file():
            fetched = datetime.fromtimestamp(fetch_head.stat().st_mtime, UTC).isoformat()
    tags = [dict(zip(("name", "commit"), line.split(_FIELD), strict=False)) for line in _maybe(
        root, "for-each-ref", "--sort=-creatordate", "--count=100",
        f"--format=%(refname:short){_FIELD}%(objectname:short)", "refs/tags").splitlines() if line]
    extras = git_extras.overview(root, managed)
    changes = len([line for line in _maybe(root, "status", "--porcelain=v1").splitlines() if line.strip()])
    return {
        "branch": current, "detached": not current, "branches": branches,
        "remotes": [{
            "name": name, "branches": [row["name"] for row in rows], "details": rows,
            # Never the credentials some remotes keep in their address.
            "url": re.sub(r"//[^/@]+@", "//", _maybe(root, "remote", "get-url", name).strip()),
        } for name, rows in sorted(remotes.items())],
        "fetched_at": fetched,
        "tags": tags, "changes": changes, **extras,
    }


def create_branch(root: Path, name: str, commit: str, switch: bool) -> None:
    """A new branch at a commit of the history; switching to it moves the files, so the caller guards that."""
    name = name.strip()
    if not name or name.startswith("-") or git_extras._git(root, "check-ref-format", "--branch", name, check=False).returncode:
        raise git_extras.GitError(i18n.t("That is not a valid branch name."))
    check_sha(commit)
    if switch:
        git_extras._git(root, "switch", "-c", name, commit)
    else:
        git_extras._git(root, "branch", name, commit)


def delete_branch(root: Path, name: str) -> None:
    """Only a branch already merged (`-d`): Git refuses one whose commits would be lost."""
    if not name or name.startswith("-") or name == _maybe(root, "branch", "--show-current").strip():
        raise git_extras.GitError(i18n.t("The current branch cannot be deleted."))
    git_extras._git(root, "branch", "-d", name)
