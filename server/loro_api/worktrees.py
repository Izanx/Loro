"""Separate Git working copies for executors that work in parallel (design doc §15 F).

Each parallel delegation runs in its own `git worktree`, created from the project's current
state: HEAD plus the uncommitted changes and untracked files. A conversation copy records that
state as a baseline commit inside the worktree; an executor copy (`create(..., branch=…)`) starts
on a temporary branch at the project's real HEAD, keeps the folder's uncommitted work uncommitted
and records the baseline as a tree only, so the executor's own commits sit on top of the real tip.
When the executor finishes, its changes (and only its changes) are taken as a binary patch against
that baseline and brought back (`merge`): its commits as commits when nothing clashes, the rest as
uncommitted changes. A patch that does not apply cleanly is merged file by file with a three-way merge
(C-43); what still clashes is never forced: it is kept in Loro's data folder with the three versions
of each clashing file and reported to the principal. Nothing is pushed. A branch of the user's repository (`loro/…`) is only created when the owner chose to
review a conversation's changes with Git; their current branch and files are never moved.
"""

from __future__ import annotations

import logging
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import i18n, worktree_include
from .git_safe import local_overrides

GIT_TIMEOUT = 60
# Making a copy must never run the repository's own scripts (hooks, file system monitor).
_SAFE = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false"]
# The patch parser reads `a/` and `b/` headers; the owner's own Git settings (`diff.noprefix`, a changed
# prefix) must not change the shape of the diffs Loro reads and applies.
_DIFF_SHAPE = ["-c", "diff.noprefix=false", "-c", "diff.mnemonicPrefix=false", "-c", "diff.srcPrefix=a/",
               "-c", "diff.dstPrefix=b/"]
_IDENTITY = ["-c", "user.name=Loro", "-c", "user.email=loro@localhost", "-c", "commit.gpgsign=false"]


class WorktreeError(RuntimeError):
    pass


def _git(cwd: Path, *args: str, stdin: bytes | None = None, check: bool = True,
         index: str | None = None) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "GIT_INDEX_FILE": index} if index else None
    result = subprocess.run(["git", "-C", str(cwd), *_SAFE, *local_overrides(cwd), *_DIFF_SHAPE, *args], input=stdin, capture_output=True,
                            timeout=GIT_TIMEOUT, env=env)
    if check and result.returncode != 0:
        raise WorktreeError(result.stderr.decode(errors="replace").strip() or i18n.t("git {} failed", ' '.join(args)))
    return result


def repo_root(workdir: str | Path) -> Path | None:
    try:
        out = _git(Path(workdir), "rev-parse", "--show-toplevel").stdout.decode().strip()
    except (WorktreeError, OSError, subprocess.SubprocessError):
        return None
    return Path(out) if out else None


@dataclass
class Worktree:
    root: Path          # the worktree's top folder
    workdir: Path       # same relative folder as the project's workdir
    baseline: str       # commit (or tree, for an executor copy) with the project's state when the work started
    project_root: Path
    base_commit: str = ""   # executor copy: the project's HEAD it started from
    branch: str = ""        # executor copy: its temporary branch, removed with the copy
    started_on: str | None = None  # the project's branch it started from («» = none checked out; None = not known)
    # What `.worktreeinclude` and `copy.shared` brought in (ignored, so never part of the baseline or a patch).
    included: worktree_include.Included = field(default_factory=worktree_include.Included)


def _has_head(project_root: Path) -> bool:
    return _git(project_root, "rev-parse", "--verify", "HEAD", check=False).returncode == 0


def current_branch(project_root: Path) -> str:
    """The branch open in that folder; «» when none is (a commit checked out by itself)."""
    return _git(project_root, "symbolic-ref", "-q", "--short", "HEAD", check=False).stdout.decode(errors="replace").strip()


def moved(tree: Worktree) -> bool:
    """The owner opened another branch since the work started: it must not go in there by itself (ORQ-4)."""
    return tree.started_on is not None and current_branch(tree.project_root) != tree.started_on


def _take_state(project_root: Path, root: Path) -> str:
    """Put the project's uncommitted work into a clean copy and record it as the baseline."""
    _copy_uncommitted(project_root, root)
    return accept_state(root, "estado inicial")


def _nested_files(root: Path, nested: str) -> list[str]:
    """The files of a repository made inside the copy, as paths from the copy's top (its own ignore rules count)."""
    found: list[str] = []
    waiting = [nested.rstrip("/")]
    while waiting:
        folder = waiting.pop()
        listed = _git(root / folder, "ls-files", "--cached", "--others", "--exclude-standard", "-z").stdout
        for name in filter(None, listed.decode(errors="surrogateescape").split("\0")):
            path = f"{folder}/{name.rstrip('/')}"
            if _is_noise(path):
                continue
            place = root / path
            if place.is_dir() and not place.is_symlink():
                if (place / ".git").is_dir():  # one more inside this one
                    waiting.append(path)
            elif place.is_symlink() or place.is_file():
                found.append(path)
    return found


def _stage_all(root: Path, index: str | None = None) -> None:
    """`git add -A`, with the files of any repository the agent made inside the copy (`git init` in a subfolder, as many
    project generators do). Git alone fails on one without commits, and of one with commits it records only a pointer:
    either way its work was lost with the copy (review 0.9.0, ORQ-2)."""
    others = _git(root, "ls-files", "--others", "--exclude-standard", "-z", index=index).stdout
    nested = [name for name in others.decode(errors="surrogateescape").split("\0")
              if name.endswith("/") and not _is_noise(name.rstrip("/")) and (root / name / ".git").is_dir()]
    # The agent may have added one itself: its pointer gives way to its files. A real submodule has a `.git` file.
    staged = _git(root, "ls-files", "--stage", "-z", index=index).stdout.decode(errors="surrogateescape")
    pointers = [entry.split("\t", 1)[1] for entry in staged.split("\0") if entry.startswith("160000 ")]
    pointers = [name for name in pointers if (root / name / ".git").is_dir()]
    if pointers:
        _git(root, "update-index", "--force-remove", "--", *pointers, index=index)
    files = [path for name in [*nested, *pointers] for path in _nested_files(root, name)]
    if files:
        _git(root, "update-index", "--add", "-z", "--stdin", index=index,
             stdin="\0".join(files).encode(errors="surrogateescape") + b"\0")
    _git(root, "add", "-A", index=index)


def accept_state(root: Path, message: str) -> str:
    _stage_all(root)
    _git(root, *_IDENTITY, "commit", "-q", "--allow-empty", "--no-verify", "-m", f"Loro: {message}")
    return _git(root, "rev-parse", "HEAD").stdout.decode().strip()


def accept(tree: Worktree) -> str:
    """The copy's pending changes were applied: from here on, only newer ones are pending."""
    return accept_state(tree.root, "cambios aplicados")


def reset(tree: Worktree) -> None:
    """Throw away the pending changes (ignored files, like build caches, stay)."""
    _git(tree.root, "reset", "-q", "--hard", tree.baseline)
    _git(tree.root, "clean", "-q", "-ffd")  # twice: a repository made inside the copy goes too


def sync(tree: Worktree) -> str:
    """Bring a copy with nothing pending up to the project's current state; returns the new baseline."""
    head = "HEAD" if not _has_head(tree.project_root) else _git(
        tree.project_root, "rev-parse", "HEAD").stdout.decode().strip()
    _git(tree.root, "reset", "-q", "--hard", head)
    _git(tree.root, "clean", "-q", "-ffd")
    baseline = _take_state(tree.project_root, tree.root)
    _bring_included(tree.project_root, tree.root, only_missing=True)  # a file listed since then arrives too
    return baseline


def _bring_included(project_root: Path, root: Path, *, only_missing: bool = False) -> worktree_include.Included:
    """The ignored files the project lists for its copies (task 63). Never makes the copy fail."""
    try:
        return worktree_include.bring(project_root, root, only_missing=only_missing)
    except (OSError, subprocess.SubprocessError):
        return worktree_include.Included()


def _copy_uncommitted(project_root: Path, root: Path) -> None:
    """Bring the project's uncommitted changes and untracked files into the copy, without committing them."""
    if _has_head(project_root):
        diff = _git(project_root, "diff", "--no-ext-diff", "HEAD", "--binary").stdout
        if diff.strip():
            _git(root, "apply", "--binary", "--whitespace=nowarn", stdin=diff)
    untracked = _git(project_root, "ls-files", "--others", "--exclude-standard", "-z").stdout.decode(errors="replace")
    for rel in filter(None, untracked.split("\0")):
        source, target = project_root / rel, root / rel
        if source.is_symlink():  # the link itself, never what it points to (it may be outside the project)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True)
            os.symlink(os.readlink(source), target)
        elif source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def snapshot(root: Path) -> str:
    """What the copy holds now, to measure later only what came after (`collect` with it as the baseline)."""
    return _snapshot_tree(root)


def back_to(root: Path, tree_id: str) -> None:
    """Leave the copy's files as they were in that snapshot (what was pending then is pending again)."""
    _git(root, "read-tree", "-u", "--reset", tree_id)
    _git(root, "clean", "-q", "-ffd")


def _snapshot_tree(root: Path) -> str:
    """The copy's whole current state (committed or not) as a tree object, leaving its index and HEAD alone."""
    with tempfile.TemporaryDirectory() as folder:
        index = os.path.join(folder, "index")
        _git(root, "read-tree", "HEAD", index=index)
        _stage_all(root, index)
        return _git(root, "write-tree", index=index).stdout.decode().strip()


def create(workdir: str | Path, base_dir: Path, name: str, *, branch: str | None = None) -> Worktree:
    """Worktree of the project at `workdir` with its current state (committed or not).

    With `branch` (executor copies), the copy is checked out on that new branch at the project's HEAD,
    so the executor can commit and its commits stay on the real history. The folder's uncommitted work
    is copied in uncommitted, and the baseline is a tree: the executor's patch still leaves it out.
    """
    project_root = repo_root(workdir)
    if project_root is None:
        raise WorktreeError(i18n.t("The folder is not a Git repository"))
    base_dir.mkdir(parents=True, exist_ok=True)
    root = base_dir / name
    if root.exists():
        worktree_include.release_links(root)
        shutil.rmtree(root, ignore_errors=True)
    relative = Path(workdir).resolve().relative_to(project_root.resolve())
    started_on = current_branch(project_root)
    if branch and _has_head(project_root):
        base_commit = _git(project_root, "rev-parse", "HEAD").stdout.decode().strip()
        _git(project_root, "branch", "-D", branch, check=False)  # a leftover of a copy that was not removed
        _git(project_root, "worktree", "add", "-b", branch, str(root), base_commit)
        _copy_uncommitted(project_root, root)
        baseline = _snapshot_tree(root)
    else:
        base_commit, branch = "", ""
        if _has_head(project_root):
            _git(project_root, "worktree", "add", "--detach", str(root), "HEAD")
        else:  # repository without commits yet: start from an empty orphan worktree
            _git(project_root, "worktree", "add", "--detach", "--orphan", str(root), check=False)
            if not root.exists():
                raise WorktreeError(i18n.t("Could not create the working copy (repository without commits)"))
        baseline = _take_state(project_root, root)
    included = _bring_included(project_root, root)  # after the baseline, which must never hold them
    (root / relative).mkdir(parents=True, exist_ok=True)  # an ignored or empty folder is not in the copy
    return Worktree(root=root, workdir=root / relative, baseline=baseline, project_root=project_root,
                    base_commit=base_commit, branch=branch, started_on=started_on, included=included)


def collect(tree: Worktree) -> bytes:
    """The executor's changes as a binary patch (empty when it changed nothing).

    Tool leftovers (`__pycache__`, `node_modules`, `.DS_Store`…) are left out of the patch itself, so they are
    neither checked against the scope nor applied to the real project.
    """
    shape = ["--binary", "--no-renames", "--no-ext-diff", "--no-textconv"]
    if _git(tree.root, "add", "-A", check=False).returncode == 0:
        patch = _git(tree.root, "diff", "--cached", *shape, tree.baseline, "--", ".", *_NOISE_PATHSPECS).stdout
        if b"\nnew file mode 160000\n" not in patch:  # the usual case: two calls (C-21 counts them)
            return patch
    try:
        _stage_all(tree.root)
    except WorktreeError:
        # The copy's index cannot be written (a Git killed halfway leaves its `index.lock`): read it through another.
        return _git(tree.root, "diff", *shape, tree.baseline, _snapshot_tree(tree.root), "--", ".", *_NOISE_PATHSPECS).stdout
    return _git(tree.root, "diff", "--cached", *shape, tree.baseline, "--", ".", *_NOISE_PATHSPECS).stdout


_DIFF_HEADER = b"diff --git "
_C_ESCAPES = {ord("a"): 7, ord("b"): 8, ord("t"): 9, ord("n"): 10, ord("v"): 11, ord("f"): 12, ord("r"): 13,
              ord('"'): ord('"'), ord("\\"): ord("\\")}


def _unquote(text: bytes) -> tuple[bytes, bytes] | None:
    """A C-style quoted Git path at the start of `text` (`"a/canci\\303\\263n.txt"`): (path, what follows)."""
    out = bytearray()
    i = 1
    while i < len(text):
        char = text[i]
        if char == ord('"'):
            return bytes(out), text[i + 1:]
        if char == ord("\\") and i + 1 < len(text):
            following = text[i + 1]
            if 48 <= following <= 55:  # \ooo: one byte in octal
                digits = text[i + 1:i + 4]
                if len(digits) < 3 or not all(48 <= d <= 55 for d in digits):
                    return None
                out.append(int(digits, 8) & 0xFF)
                i += 4
                continue
            if following not in _C_ESCAPES:
                return None
            out.append(_C_ESCAPES[following])
            i += 2
            continue
        out.append(char)
        i += 1
    return None


def _header_path(line: bytes) -> str | None:
    """The file a `diff --git` header line is about, or None if `line` is not one.

    Git quotes paths with non-ASCII bytes (`core.quotepath`), quotes, backslashes or control characters:
    `diff --git "a/canci\\303\\263n.txt" "b/canci\\303\\263n.txt"`. Unquoted, the name may hold spaces or
    even ` b/`; with `--no-renames` both sides are the same path, so the line is split in its middle.
    """
    if not line.startswith(_DIFF_HEADER):
        return None
    rest = line[len(_DIFF_HEADER):].rstrip(b"\r\n")
    if rest.startswith(b'"'):
        first = _unquote(rest)
        if first is None:
            return None
        path, after = first
        after = after.lstrip(b" ")
        if after.startswith(b'"'):
            second = _unquote(after)
            if second is not None:
                path = second[0]
        elif after:
            path = after
    else:
        if len(rest) % 2 == 0:
            return None
        middle = len(rest) // 2
        if rest[middle:middle + 1] != b" ":
            return None
        path = rest[middle + 1:]
    if path[1:2] != b"/":  # the side prefix (`b/`, or `w/`, `i/`… with diff.mnemonicPrefix)
        return None
    return path[2:].decode("utf-8", errors="replace")


def _sections(patch: bytes) -> list[tuple[str | None, bytes]]:
    """(path, its part of the patch) per file; a leading part before any header comes with path None.

    Needs a patch made with `--no-renames`. The only place that reads `diff --git` headers.
    """
    sections: list[tuple[str | None, list[bytes]]] = []
    for line in patch.splitlines(keepends=True):
        path = _header_path(line)
        if path is not None or not sections:
            sections.append((path, []))
        sections[-1][1].append(line)
    return [(path, b"".join(lines)) for path, lines in sections]


def changed_files(patch: bytes) -> list[str]:
    return [path for path, _ in _sections(patch) if path is not None]


def apply(project_root: Path, patch: bytes, *, before_write: Callable[[], None] | None = None) -> tuple[bool, str]:
    """Apply to the real project only if it applies cleanly; otherwise nothing is touched.

    No three-way merge here (`merge` tries it next with `_merge_three_way`, which never leaves markers).
    """
    if not patch.strip():
        return True, i18n.t("no changes")
    flags = ["--binary", "--whitespace=nowarn"]
    check = _git(project_root, "apply", "--check", *flags, stdin=patch, check=False)
    if check.returncode != 0:
        return False, check.stderr.decode(errors="replace").strip()[:500] or i18n.t("conflict")
    if before_write is not None:
        before_write()
    _git(project_root, "apply", *flags, stdin=patch)
    return True, i18n.t("applied")


_apply_patch = apply  # `merge` takes an `apply` flag


@dataclass
class Conflict:
    """A file the three-way merge could not join: its three versions (None = the file does not exist there)."""

    path: str
    base: bytes | None       # where the executor's copy started
    executor: bytes | None   # what the executor left
    current: bytes | None    # what the project folder has now (left untouched)


def _patch_sections(patch: bytes) -> list[tuple[str, bytes]]:
    """(path, its part of the patch) per file. Needs a patch made with `--no-renames`."""
    return [(path, section) for path, section in _sections(patch) if path is not None]


def _blob(cwd: Path, blob_id: str, path: str) -> bytes | None:
    if not blob_id or not blob_id.strip("0"):
        return None
    # `--filters` gives the file as the folder has it (CRLF with core.autocrlf), so the three versions line up (FAB84-17).
    shown = _git(cwd, "cat-file", "--filters", f"--path={path}", blob_id, check=False)
    return shown.stdout if shown.returncode == 0 else None


def _conflict(project_root: Path, path: str, section: bytes) -> Conflict:
    old = new = ""
    for line in section.decode(errors="replace").splitlines():
        if line.startswith("index "):
            old, _, new = line.split()[1].partition("..")
            break
    target = project_root / path
    current = (os.readlink(target).encode() if target.is_symlink()
               else target.read_bytes() if target.is_file() else None)
    return Conflict(path, _blob(project_root, old, path), _blob(project_root, new, path), current)


def _merge_three_way(
    project_root: Path, patch: bytes, before_write: Callable[[], None],
) -> tuple[list[str], list[Conflict]]:
    """Join each file of a patch that did not apply cleanly with the folder's current version (C-43).

    Git does the three-way merge (`apply --3way`, which honours `.gitattributes`, e.g. `merge=union`) in a
    temporary index holding the folder's current files, so the user's index is never touched; only the files
    that merged cleanly are written to the folder. A file that clashes is left exactly as it was and comes
    back as a `Conflict`. Returns (files merged, conflicts).
    """
    sections = _patch_sections(patch)
    merged: list[str] = []
    conflicts: list[Conflict] = []
    with tempfile.TemporaryDirectory() as folder:
        index = os.path.join(folder, "index")
        if _has_head(project_root):
            _git(project_root, "read-tree", "HEAD", index=index)
        paths = [path for path, _ in sections]
        _git(project_root, "update-index", "--add", "--remove", "--", *paths, index=index)
        for path, section in sections:
            done = _git(project_root, "apply", "--3way", "--cached", "--binary", "--whitespace=nowarn",
                        stdin=section, index=index, check=False)
            if done.returncode == 0:
                merged.append(path)
            else:
                conflicts.append(_conflict(project_root, path, section))
                _git(project_root, "update-index", "--force-remove", "--", path, index=index)
        if merged:
            listed = _git(project_root, "ls-files", "-z", "--", *merged, index=index).stdout.decode(errors="replace")
            present = set(filter(None, listed.split("\0")))
            before_write()
            for path in merged:
                if path not in present:
                    (project_root / path).unlink(missing_ok=True)
            if present:
                _git(project_root, "checkout-index", "-f", "--", *sorted(present), index=index)
    return merged, conflicts


def save_conflicts(conflicts: Sequence[Conflict], folder: Path) -> None:
    """Write each clashing file's three versions under `folder/base`, `folder/executor` and `folder/current`."""
    for conflict in conflicts:
        for kind, content in (("base", conflict.base), ("executor", conflict.executor), ("current", conflict.current)):
            target = (folder / kind / conflict.path).resolve()
            if content is None or not target.is_relative_to(folder.resolve()):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


@dataclass
class MergeResult:
    """What came of bringing an executor copy back to the project."""

    applied: bool                 # its changes went in (or there were none); False = nothing was touched
    message: str
    files: list[str]              # every file it changed
    kept_patch: bytes = b""       # what did not go in (kept for review)
    outside_applied: list[str] = field(default_factory=list)  # outside its scope, applied (they clash with nothing)
    outside_kept: list[str] = field(default_factory=list)     # outside its scope, left in the kept patch
    commits: int = 0              # its commits that reached the project's branch as commits
    commits_note: str = ""        # why its commits came in as uncommitted changes instead
    conflicts: list[Conflict] = field(default_factory=list)  # files the three-way merge could not join (kept apart)


def split_patch(patch: bytes, keep: Sequence[str]) -> tuple[bytes, bytes]:
    """(the patch without the files in `keep`, the patch with only them). Needs a patch made with `--no-renames`."""
    wanted = set(keep)
    rest: list[bytes] = []
    held: list[bytes] = []
    for path, section in _sections(patch):
        (held if path is not None and path in wanted else rest).append(section)
    return b"".join(rest), b"".join(held)


def uncommitted_paths(project_root: Path) -> set[str]:
    """Paths with uncommitted changes or untracked files in the project folder."""
    raw = _git(project_root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames").stdout
    return {entry[3:].decode(errors="replace") for entry in raw.split(b"\0") if len(entry) > 3}


def _under(path: str, prefixes: Sequence[str]) -> bool:
    clean = [posixpath.normpath(p.strip()).strip("/") for p in prefixes if p.strip()]
    return any(c in {"", "."} or path == c or path.startswith(c + "/") for c in clean)


def _names(cwd: Path, *diff_args: str) -> set[str]:
    out = _git(cwd, "diff", "--name-only", "--no-renames", "-z", *diff_args).stdout.decode(errors="replace")
    return set(filter(None, out.split("\0")))


# What Git leaves in its folder while the owner has something half done.
_HALF_DONE = ("CHERRY_PICK_HEAD", "REVERT_HEAD", "MERGE_HEAD", "sequencer", "rebase-merge", "rebase-apply")


def half_done(project_root: Path) -> bool:
    """The owner is in the middle of a merge, a rebase, a cherry-pick or a revert in that folder."""
    git_dir = Path(_git(project_root, "rev-parse", "--absolute-git-dir").stdout.decode(errors="replace").strip())
    return any((git_dir / name).exists() for name in _HALF_DONE)


def _adds_pointers(root: Path, start: str, end: str) -> bool:
    """Those commits add a repository as a pointer (`git add` of a folder with its own `.git`), which brings no files."""
    raw = _git(root, "diff", "--raw", "--no-renames", "--no-ext-diff", start, end).stdout.decode(errors="replace")
    return any(line.split()[1] == "160000" and line.split()[0] != ":160000" and
               (root / line.split("\t", 1)[1] / ".git").is_dir() for line in raw.splitlines() if "\t" in line)


def _bring_commits(
    tree: Worktree, kept_files: Sequence[str], before_write: Callable[[], None],
) -> tuple[int, str, bytes | None]:
    """Bring the executor's commits to the project's branch as commits.

    Returns (commits brought, why not, the uncommitted rest to apply on top). The rest is None when the
    commits could not be brought: then the whole patch goes in as uncommitted changes, as before.
    """
    if not tree.base_commit:
        return 0, "", None
    commits = _git(tree.root, "rev-list", "--reverse", f"{tree.base_commit}..HEAD").stdout.decode().split()
    if not commits:
        return 0, "", None
    head = commits[-1]
    if kept_files:
        return 0, i18n.t("its commits came in as uncommitted changes because part of them stays in the patch"), None
    if _adds_pointers(tree.root, tree.base_commit, head):
        return 0, i18n.t("its commits came in as uncommitted changes because they hold a repository inside another"), None
    committed = _names(tree.root, tree.base_commit, head)
    users = _names(tree.root, tree.base_commit, tree.baseline)  # the folder's uncommitted work when it started
    dirty = uncommitted_paths(tree.project_root)
    clash = sorted((committed & users) | (committed & dirty))
    if clash:
        return 0, i18n.t("its commits came in as uncommitted changes because they touch files with uncommitted changes in the folder: {}",
                         ", ".join(clash[:5])), None
    # What is left after the commits: its uncommitted work, measured from «the folder's state plus its commits».
    with tempfile.TemporaryDirectory() as folder:
        index = os.path.join(folder, "index")
        _git(tree.root, "read-tree", tree.baseline, index=index)
        delta = _git(tree.root, "diff", "--binary", "--no-renames", "--no-ext-diff", tree.base_commit, head).stdout
        if delta.strip():
            _git(tree.root, "apply", "--cached", "--binary", "--whitespace=nowarn", stdin=delta, index=index)
        after_commits = _git(tree.root, "write-tree", index=index).stdout.decode().strip()
    rest = _git(tree.root, "diff", "--cached", "--binary", "--no-renames", "--no-ext-diff", after_commits, "--", ".",
                *_NOISE_PATHSPECS).stdout
    project_head = _git(tree.project_root, "rev-parse", "HEAD").stdout.decode().strip()
    before_write()
    if project_head == tree.base_commit:
        moved = _git(tree.project_root, "merge", "--ff-only", "-q", head, check=False)
    else:
        try:
            moved = _git(tree.project_root, "cherry-pick", "--allow-empty", *commits, check=False)
        except subprocess.TimeoutExpired as exc:  # e.g. a signature waiting for its password: this one is Loro's to undo
            _git(tree.project_root, "cherry-pick", "--abort", check=False)
            raise WorktreeError(i18n.t("git {} failed", "cherry-pick")) from exc
        if moved.returncode != 0:  # nothing of the owner's was under way (`merge` looked): what is undone is Loro's
            _git(tree.project_root, "cherry-pick", "--abort", check=False)
    if moved.returncode != 0:
        reason = moved.stderr.decode(errors="replace").strip().splitlines()
        return 0, i18n.t("its commits came in as uncommitted changes because Git could not add them to the branch ({})",
                         (reason[0] if reason else i18n.t("conflict"))[:200]), None
    return len(commits), "", rest


class _MergeStopped(Exception):
    """Integration was stopped before the first write."""


def merge(
    tree: Worktree, scope: Sequence[str], busy: Sequence[str] = (), *, apply: bool = True,
    begin: Callable[[], bool] | None = None,
) -> MergeResult:
    """Bring an executor copy's work back to the project.

    Changes inside the scope are applied; those outside it too, unless they clash with another running
    task (`busy`: its scope or files) or with uncommitted changes in the folder, which stay in the kept
    patch. The executor's commits reach the project's branch as commits when nothing clashes; otherwise
    they come in as uncommitted changes and `commits_note` says why. Nothing is ever forced.
    With `apply=False` (a failed or cancelled task) nothing is touched and the whole patch is kept.
    `begin` rechecks permission after Git prepares the changes, before writing to the project.
    """
    patch = collect(tree)
    files = changed_files(patch)
    if not apply:
        return MergeResult(False, i18n.t("not applied"), files, patch)

    started = False

    def before_write() -> None:
        nonlocal started
        if not started:
            if begin is not None and not begin():
                raise _MergeStopped
            # Once the first write starts, finish the operation as a unit (commits and patch).
            started = True

    try:
        result = (_merge_patch(tree, scope, busy, patch, files, before_write) if patch.strip()
                  else MergeResult(True, i18n.t("no changes"), files))
        before_write()  # Finalize the decision even when all changes were held or there were none.
        return result
    except _MergeStopped:
        return MergeResult(False, i18n.t("not applied"), files, patch)


def _merge_patch(
    tree: Worktree, scope: Sequence[str], busy: Sequence[str], patch: bytes, files: list[str],
    before_write: Callable[[], None],
) -> MergeResult:
    if patch.strip() and not files:  # a patch whose files cannot be read must never count as applied
        return MergeResult(False, i18n.t("the changes could not be read"), files, patch)
    if half_done(tree.project_root):  # undoing a failed cherry-pick would undo the owner's (review 0.9.0, ORQ-1)
        return MergeResult(False, i18n.t("you have a merge, rebase, cherry-pick or revert half done in the project: "
                                         "finish it and apply the saved patch"), files, patch)
    if moved(tree):
        return MergeResult(False, i18n.t("the project is on another branch now and this work started on {}: go back to it "
                                         "and apply the saved patch", tree.started_on or i18n.t("a commit without a branch")),
                           files, patch)
    outside = files_outside_scope(files, rooted(tree, scope))
    dirty = uncommitted_paths(tree.project_root) if outside else set()
    kept_files = [f for f in outside if f in dirty or _under(f, busy)]
    to_apply, held = split_patch(patch, kept_files)
    commits, commits_note, rest = 0, "", None
    try:
        commits, commits_note, rest = _bring_commits(tree, kept_files, before_write)
    except WorktreeError as exc:
        commits_note = i18n.t("its commits came in as uncommitted changes because Git could not add them to the branch ({})",
                              str(exc)[:200])
    if rest is not None:
        to_apply = rest
    ok, message = _apply_patch(tree.project_root, to_apply, before_write=before_write)
    merged: list[str] = []
    conflicts: list[Conflict] = []
    clashed: list[str] = []
    if not ok:  # three-way merge, file by file; what still clashes stays apart with its three versions (C-43)
        try:
            merged, conflicts = _merge_three_way(tree.project_root, to_apply, before_write)
            clashed = [conflict.path for conflict in conflicts]
            ok = not clashed
            message = (i18n.t("applied with a three-way merge") if ok
                       else i18n.t("they clash with the folder's current version: {}", ", ".join(clashed[:10])))
        except (WorktreeError, OSError) as exc:  # Git could not merge: the plain apply's reason stands
            clashed = changed_files(to_apply)
            message = f"{message}; {exc}"[:500]
    if not ok and commits == 0 and not merged:
        return MergeResult(False, message, files, patch, outside_kept=kept_files,
                           commits_note=commits_note, conflicts=conflicts)
    if not ok:  # what clashed (all of it if Git could not merge) stays apart; what merged and the commits are in
        held = split_patch(to_apply, clashed)[1] + held
        if commits:
            message = i18n.t("its uncommitted rest did not apply ({})", message)
    return MergeResult(True, message, files, held,
                       outside_applied=[f for f in outside if f not in kept_files and f not in clashed],
                       outside_kept=[f for f in outside if f in kept_files],
                       commits=commits, commits_note=commits_note, conflicts=conflicts)


def unmerged(project_root: Path, branch: str) -> bool:
    """The branch exists and has work the project's current commit does not."""
    if _git(project_root, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).returncode != 0:
        return False
    return _git(project_root, "merge-base", "--is-ancestor", branch, "HEAD", check=False).returncode != 0


def commit_to_branch(project_root: Path, patch: bytes, branch: str, message: str) -> bool:
    """Record the patch as a commit of `branch`, without touching the user's files, index or current branch.

    False when it cannot be done: no commits yet, the branch is checked out somewhere, or the patch leans
    on work the project has not committed.
    """
    ref = f"refs/heads/{branch}"
    listed = _git(project_root, "worktree", "list", "--porcelain").stdout.decode(errors="replace").splitlines()
    if not _has_head(project_root) or f"branch {ref}" in listed:
        return False
    old = _git(project_root, "rev-parse", "--verify", "-q", ref, check=False).stdout.decode().strip()
    parent = old if unmerged(project_root, branch) else _git(project_root, "rev-parse", "HEAD").stdout.decode().strip()
    with tempfile.TemporaryDirectory() as folder:
        index = os.path.join(folder, "index")
        _git(project_root, "read-tree", parent, index=index)
        applied = _git(project_root, "apply", "--cached", "--binary", "--whitespace=nowarn", stdin=patch,
                       index=index, check=False)
        if applied.returncode != 0:
            return False
        tree = _git(project_root, "write-tree", index=index).stdout.decode().strip()
    commit = _git(project_root, *_IDENTITY, "commit-tree", tree, "-p", parent, "-m", message).stdout.decode().strip()
    _git(project_root, "update-ref", ref, commit, old or "0" * len(commit))
    return True


def branch_diff(project_root: Path, branch: str) -> bytes:
    return _git(project_root, "diff", "--binary", "--no-ext-diff", "--no-textconv", f"HEAD...{branch}").stdout


def remove(tree: Worktree) -> None:
    worktree_include.release_links(tree.root)  # before Git or rmtree walk the copy: a junction is removed, never entered
    _git(tree.project_root, "worktree", "remove", "--force", str(tree.root), check=False)
    shutil.rmtree(tree.root, ignore_errors=True)
    _git(tree.project_root, "worktree", "prune", check=False)
    if tree.branch:  # its commits, if any, were already brought to the project's branch
        _git(tree.project_root, "branch", "-D", tree.branch, check=False)


def set_aside(root: Path, project_root: Path | None, dest_dir: Path) -> Path | None:
    """Move a copy whose changes could not be read out of the way, whole, instead of deleting it. Returns where it is
    (its own place when it could not be moved), or None when there was nothing there."""
    if not root.is_dir():
        return None
    worktree_include.release_links(root)
    target = dest_dir / root.name
    number = 2
    while target.exists():
        target = dest_dir / f"{root.name}-{number}"
        number += 1
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(root), str(target))
    except OSError:
        logging.getLogger("loro-api").warning("Could not move the copy %s; it stays where it is", root, exc_info=True)
        return root
    if project_root is not None:
        try:
            _git(project_root, "worktree", "repair", str(target), check=False)  # it goes on being a working copy
        except (OSError, subprocess.SubprocessError):
            pass
    return target


def _rescue(folder: Path, project_root: Path, dest_dir: Path) -> Path | None:
    """SRV84-02: save what a copy changed without committing before it is thrown away, as `<name>.patch` in `dest_dir`.

    The branch of a copy keeps its commits, but the work still in the folder was lost with a restart or an update.
    When it cannot be read or written the whole copy is kept there instead (review 0.9.0). None: nothing to save."""
    try:
        state = _snapshot_tree(folder)  # through its own index: a Git killed halfway leaves the copy's one locked
        patch = _git(folder, "diff", "--binary", "--no-renames", "--no-ext-diff", "--no-textconv", "HEAD", state, "--", ".",
                     *_NOISE_PATHSPECS).stdout
        if not patch.strip():
            return None
        dest_dir.mkdir(parents=True, exist_ok=True)
        saved = dest_dir / f"{folder.name}.patch"
        saved.write_bytes(patch)
        return saved
    except (OSError, subprocess.SubprocessError, WorktreeError):
        return set_aside(folder, project_root, dest_dir)


def discard_orphans(base_dir: Path, keep: Iterable[str | Path] = (), rescue_dir: Path | None = None) -> int:
    """Remove the copies in `base_dir` nobody can come back for (a restart ends the runs that used them).

    A copy in `keep` (the ones of versions still waiting for the owner to choose) stays untouched. The others
    go through Git (`worktree remove` and `prune`, then the branch if it holds nothing unmerged), so no record
    or branch of Loro is left behind in the owner's repositories. Returns how many were removed.
    """
    if not base_dir.is_dir():
        return 0
    kept = {Path(path).resolve() for path in keep}
    removed = 0
    for folder in sorted(base_dir.iterdir()):
        if folder.resolve() in kept:
            continue
        if folder.is_symlink() or worktree_include.is_junction(folder):
            worktree_include._remove(folder)  # only the link: never what it points to
            removed += 1
            continue
        project_root, branch = _owner_of(folder) if folder.is_dir() else (None, "")
        if folder.is_dir():
            worktree_include.release_links(folder)  # first: the patch must not follow a link into the owner's folders
            if rescue_dir is not None and project_root is not None:
                saved = _rescue(folder, project_root, rescue_dir)
                if saved is not None:
                    logging.getLogger("loro-api").warning(
                        "A restart left work without committing in %s: saved as %s", folder.name, saved)
                if saved == folder:  # neither read nor moved: better there than lost
                    continue
        if project_root is not None:
            _git(project_root, "worktree", "remove", "--force", str(folder), check=False)
        if folder.is_dir() and not folder.is_symlink():
            shutil.rmtree(folder, ignore_errors=True)
        else:
            folder.unlink(missing_ok=True)
        if project_root is not None:
            _git(project_root, "worktree", "prune", check=False)
            if branch.startswith(("loro/encargo-", "loro/version-")):
                _git(project_root, "branch", "-d", branch, check=False)  # -d: never throws away unmerged commits
        removed += 1
    return removed


def _owner_of(folder: Path) -> tuple[Path | None, str]:
    """The repository a copy was made from and the branch it is on (None when Git cannot tell)."""
    try:
        common = _git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False)
        head = _git(folder, "rev-parse", "--abbrev-ref", "HEAD", check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    git_dir = Path(common.stdout.decode().strip()) if common.returncode == 0 else None
    if git_dir is None or git_dir.name != ".git" or not git_dir.parent.is_dir():
        return None, ""
    return git_dir.parent, head.stdout.decode().strip() if head.returncode == 0 else ""


def scopes_overlap(a: list[str], b: list[str]) -> bool:
    """Two delegations may run in parallel only with declared, disjoint scopes."""
    if not a or not b:
        return True  # an undeclared scope may touch anything
    norm = [[posixpath.normpath(p.strip()).strip("/") for p in group] for group in (a, b)]  # always «/»: Windows turns Path into «\»
    return any(x == y or x.startswith(y + "/") or y.startswith(x + "/") or x in {"", "."} or y in {"", "."}
               for x in norm[0] for y in norm[1])


def overlapping_paths(a: list[str], b: list[str]) -> list[str]:
    """The pairs of paths that make two declared scopes overlap, for telling the principal («web ↔ web/static»)."""
    norm = [[posixpath.normpath(p.strip()).strip("/") or "." for p in group if p.strip()] for group in (a, b)]
    pairs = []
    for x in norm[0]:
        for y in norm[1]:
            if x == y or x == "." or y == "." or x.startswith(y + "/") or y.startswith(x + "/"):
                pairs.append(x if x == y else f"{x} ↔ {y}")
    return pairs


# Files any tool run leaves behind: they are not work the executor was asked to do, so they never
# make a patch "out of scope" (a test run in the working copy writes `__pycache__`).
_NOISE_PARTS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".DS_Store", "node_modules"})


_NOISE_PATHSPECS = (
    *(f":(exclude,glob)**/{name}/**" for name in sorted(_NOISE_PARTS - {".DS_Store"})),
    ":(exclude,glob)**/.DS_Store", ":(exclude,glob)**/*.pyc",
)


def _is_noise(path: str) -> bool:
    parts = path.split("/")
    return any(part in _NOISE_PARTS for part in parts) or path.endswith(".pyc")


def rooted(tree: Worktree, paths: Sequence[str]) -> list[str]:
    """Paths relative to the project's folder, as paths relative to the repository root (FAB84-04).

    A project opened on a subfolder of its repository (`repo/server`) declares scopes like `src`, while the
    patch names `server/src/k.py`: without this every change of an executor would count as outside its scope.
    """
    try:
        prefix = Path(tree.workdir).relative_to(tree.root).as_posix()
    except (ValueError, TypeError, AttributeError):  # not a real copy (a test double): nothing to add
        prefix = ""
    if prefix in ("", "."):
        return [p for p in paths]
    return [posixpath.normpath(posixpath.join(prefix, p.strip())) if p.strip() else p for p in paths]


def files_outside_scope(files: Sequence[str], scope: Sequence[str]) -> list[str]:
    """Return changed relative paths that fall outside every declared scope prefix (noise files excepted)."""
    clean_scope = [posixpath.normpath(s.strip()).strip("/") for s in scope if s.strip()]
    if not clean_scope:
        return []
    if any(s in {"", "."} for s in clean_scope):
        return []
    return [
        f for f in files
        if not _is_noise(f) and not any(f == s or f.startswith(s + "/") for s in clean_scope)
    ]


def broad_scope(workdir: str | Path, scope: Sequence[str], instruction: str) -> list[tuple[str, list[str]]]:
    """The entries of a declared scope that take a whole tree of folders (C-52), each with the tracked files
    under it that the instruction names, as concrete paths to propose instead.

    An entry is broad when it is the project itself or a folder that holds other folders; a folder of plain
    files, or a file, is concrete enough. Paths are relative to `workdir`.
    """
    base = Path(workdir)
    words = {w for w in re.findall(r"[\w.-]+", instruction.lower()) if len(w) > 2}
    broad: list[tuple[str, list[str]]] = []
    for entry in scope:
        clean = posixpath.normpath(entry.strip()).strip("/") or "."
        folder = base / clean
        if not folder.is_dir():
            continue
        if clean != "." and not any(child.is_dir() and not _is_noise(child.name) and not child.name.startswith(".")
                                    for child in folder.iterdir()):
            continue
        try:
            listed = _git(base, "ls-files", "--", clean, check=False).stdout.decode(errors="replace").splitlines()
        except (OSError, subprocess.SubprocessError):
            listed = []
        named = [path for path in listed
                 if Path(path).name.lower() in words or Path(path).stem.lower() in words]
        broad.append((clean, named[:10]))
    return broad
