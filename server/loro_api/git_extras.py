"""Git beyond status and commit (COD-09, COD-10): remote sync, stash, single hunks and working copies."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

from . import i18n
from .engines import subprocess_kwargs
from .git_safe import NO_FSMONITOR, safe_args
from .workspace import is_protected

TIMEOUT = 60
# Creating or removing a working copy must never run the repository's own scripts.
_NO_SCRIPTS = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false"]
# A diff the clients can read whatever the owner's Git configuration says (prefixes, colours, external tools, quoted names).
PLAIN_DIFF = ["-c", "diff.noprefix=false", "-c", "diff.mnemonicprefix=false", "-c", "core.quotepath=false", "-c", "color.ui=false",
              "--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv"]
_PLAIN_DIFF = PLAIN_DIFF


class GitError(ValueError):
    pass


class StaleDiff(GitError):
    """The block the user chose is no longer in the file."""


def _git(root: Path, *args: str, stdin: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    try:
        result = subprocess.run(
            ["git", *NO_FSMONITOR, "-C", str(root), *safe_args(args)], input=stdin, capture_output=True, timeout=TIMEOUT,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, **subprocess_kwargs(),
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(i18n.t("Git took too long to answer.")) from exc
    if check and result.returncode != 0:
        message = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise GitError(readable(message) or i18n.t("Git error."))
    return result


_NEEDS_LOGIN = re.compile(
    r"could not read (Username|Password)|terminal prompts disabled|Authentication failed|"
    r"Permission denied \(publickey|Host key verification failed", re.IGNORECASE)


def readable(message: str) -> str:
    """Git's own words, except when the remote wants a login nobody saved: Git cannot ask for it from here."""
    if _NEEDS_LOGIN.search(message or ""):
        return i18n.t(
            "The remote asks for your username and password and none are saved on this computer. "
            "Open Terminal on the computer, go to the project and run «git push» once: enter your user and an "
            "access token, and the system keychain keeps them. After that it works from here.")
    return message


def _text(root: Path, *args: str) -> str:
    return _git(root, *args).stdout.decode("utf-8", errors="replace")


def overview(root: Path, managed: list[Path]) -> dict[str, Any]:
    """Commits to push and pull (as of the last fetch), saved stashes and working copies."""
    counts = _git(root, "rev-list", "--left-right", "--count", "@{upstream}...HEAD", check=False)
    behind, ahead = (int(n) for n in counts.stdout.split()) if counts.returncode == 0 else (None, None)
    listed = _git(root, "stash", "list", "-z", "--format=%gd%x1f%H%x1f%gs", check=False).stdout
    stashes = [
        dict(zip(("ref", "id", "message"), row.split("\x1f", 2), strict=False))
        for row in listed.decode("utf-8", errors="replace").split("\0") if row
    ]
    return {"ahead": ahead, "behind": behind, "stashes": stashes, "worktrees": worktree_list(root, managed)}


def push_args(root: Path) -> list[str]:
    """`git push`, plus `--set-upstream <remote> HEAD` when the branch has never been pushed.

    A plain push fails on any new branch (also the `loro/…` ones Loro creates). The remote is the branch's
    or the repository's push remote, else `origin`, else the only remote; with no clear choice Git's own error stays.
    Never forced: overwriting the remote is not something a push from here may do.
    """
    if _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}", check=False).returncode == 0:
        return ["push"]
    branch = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.decode().strip()
    if not branch:  # detached HEAD: nothing to track
        return ["push"]
    remotes = _git(root, "remote", check=False).stdout.decode().split()

    def config(key: str) -> str:
        return _git(root, "config", "--get", key, check=False).stdout.decode().strip()

    remote = next((r for r in (config(f"branch.{branch}.pushRemote"), config("remote.pushDefault")) if r in remotes), "")
    if not remote:
        remote = "origin" if "origin" in remotes else (remotes[0] if len(remotes) == 1 else "")
    return ["push", "--set-upstream", remote, "HEAD"] if remote else ["push"]


def fetch(root: Path) -> str:
    return _git(root, "fetch", "--prune").stderr.decode("utf-8", errors="replace").strip()


def pull(root: Path) -> str:
    """Fast-forward only: a pull from here must never start a merge the user would have to untangle."""
    return _text(root, "pull", "--ff-only").strip()


def stash(root: Path, action: str, ref: str = "", commit: str = "") -> str:
    if action == "push":
        return _text(root, "stash", "push", "--include-untracked").strip()
    # The numbers shift when stashes come and go: the commit says it is still the one the user saw.
    if not re.fullmatch(r"stash@\{\d+\}", ref) or _git(root, "rev-parse", ref, check=False).stdout.decode().strip() != commit:
        raise StaleDiff(i18n.t("The saved changes are different now. Reload and try again."))
    return _text(root, "stash", action, ref).strip()


def split_hunks(diff: bytes) -> tuple[bytes, list[bytes]]:
    """The header of a one-file diff, and each of its blocks."""
    header: list[bytes] = []
    hunks: list[list[bytes]] = []
    for line in diff.splitlines(keepends=True):
        if line.startswith(b"@@ "):
            hunks.append([line])
        elif hunks:
            hunks[-1].append(line)
        else:
            header.append(line)
    return b"".join(header), [b"".join(hunk) for hunk in hunks]


def _comparable(hunk: str) -> str:
    return hunk.replace("\r", "").rstrip("\n")


def apply_hunk(root: Path, path: str, hunk: str, action: str) -> None:
    """Stage, unstage or discard one block, only if it is still exactly what the user was looking at."""
    staged = ["--cached"] if action == "unstage" else []
    header, hunks = split_hunks(_git(root, *_PLAIN_DIFF, *staged, "--", path).stdout)
    chosen = next((h for h in hunks if _comparable(h.decode("utf-8", errors="replace")) == _comparable(hunk)), None)
    if chosen is None:
        raise StaleDiff(i18n.t("That block changed since it was shown. Reload the changes."))
    where = {"stage": ["--cached"], "unstage": ["--cached", "--reverse"], "discard": ["--reverse"]}[action]
    _git(root, "apply", *where, "--whitespace=nowarn", stdin=header + chosen)


def worktree_list(root: Path, managed: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    listed = _git(root, "worktree", "list", "--porcelain", "-z", check=False).stdout.decode("utf-8", errors="replace")
    for block in listed.split("\0\0"):
        fields = dict(line.partition(" ")[::2] for line in block.split("\0") if line)
        if "worktree" not in fields:
            continue
        path = Path(fields["worktree"]).resolve()
        rows.append({
            "path": str(path),
            "branch": fields.get("branch", "").removeprefix("refs/heads/"),
            "main": not rows,  # Git lists the repository's own folder first
            "current": path == root.resolve(),
            "managed": any(path.is_relative_to(folder.resolve()) for folder in managed),
        })
    return rows


def add_worktree(root: Path, branch: str) -> str:
    """A copy of the repository on its own branch, in a folder next to the project's."""
    name = branch.strip()
    if not name or name.startswith("-") or _git(root, "check-ref-format", "--branch", name, check=False).returncode:
        raise GitError(i18n.t("That is not a valid branch name."))
    main = Path(worktree_list(root, [])[0]["path"])
    target = main.parent / f"{main.name}-{name.replace('/', '-')}"
    if target.exists() or is_protected(target.parent):
        raise GitError(i18n.t("There is already a folder called {}.", target.name))
    exists = _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}", check=False).returncode == 0
    args = [str(target), name] if exists else ["-b", name, str(target)]
    _git(root, *_NO_SCRIPTS, "worktree", "add", *args)
    return str(target)


def remove_worktree(root: Path, path: str, managed: list[Path]) -> None:
    """Never forced: Git refuses one with changes not committed, and its branch keeps the commits."""
    wanted = str(Path(path).resolve())
    row = next((w for w in worktree_list(root, managed) if w["path"] == wanted), None)
    if row is None or row["main"] or row["current"] or row["managed"]:
        raise GitError(i18n.t("That copy cannot be removed from here."))
    _git(root, *_NO_SCRIPTS, "worktree", "remove", wanted)
