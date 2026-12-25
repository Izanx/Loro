"""A conversation that works in its own copy of the project (CONV-06, second phase).

One is born in a copy when its project is already working, or when the sandbox is on. It stays there for
all its turns: Claude Code, Codex and OpenCode tie a conversation to the folder it started in. What it
changes reaches the project only when the user applies it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from . import project_secrets, worktrees
from .config import atomic_write_text
from .json_store import StoreUnreadable, read_store

logger = logging.getLogger("loro-api")

DIFF_PREVIEW_CHARS = 12_000


def digest(patch: bytes) -> str:
    """A fingerprint of a copy's changes, to apply later exactly what was looked at (and nothing added since)."""
    return hashlib.sha256(patch).hexdigest()


@dataclass
class Copy:
    id: str
    project: str  # the folder the user opened
    project_root: str
    root: str  # the copy's top folder
    workdir: str  # the folder in the copy that stands for `project`
    baseline: str  # what the project looked like when the pending work started
    conversation_id: str = ""
    engine: str = ""
    branch: str = ""  # where its changes were left, when the owner reviews them with Git
    started_on: str | None = None  # the project's branch when its pending work started (None: not known)
    # Task 63: the ignored files `.worktreeinclude` brought in, the folders linked by `copy.shared`, and what was
    # skipped as [path, reason] (`worktree_include` reasons).
    copied: list[str] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)
    skipped: list[list[str]] = field(default_factory=list)

    def tree(self) -> worktrees.Worktree:
        return worktrees.Worktree(Path(self.root), Path(self.workdir), self.baseline, Path(self.project_root),
                                  started_on=self.started_on)

    def in_project(self, files: list[str]) -> list[str]:
        """The changed files (paths from the repository's top) as paths from the project the user opened, which may
        be a subfolder of it. One outside the project keeps a leading «../», so no folder granted there matches it
        (REV10-A5)."""
        try:
            prefix = Path(self.workdir).resolve().relative_to(Path(self.root).resolve()).as_posix()
        except ValueError:
            prefix = "."
        if prefix in ("", "."):
            return list(files)
        return [path[len(prefix) + 1:] if path.startswith(prefix + "/") else f"../{path}" for path in files]


# C-21: how long what waits in a copy is trusted without asking Git again.
PENDING_KEEP_SECONDS = 300.0

class CopyStore:
    def __init__(self, path: Path, folder: Path) -> None:
        self.path = path
        self.folder = folder
        # C-21: what waits to be applied in each copy, as last seen, so «Waiting for you» does not run Git for
        # every copy each time it counts. Only in memory: after a restart each copy is looked at once again, so a
        # turn cut by a crash cannot leave a stale answer behind. A copy's entry is forgotten whenever its files may
        # have changed (a turn or a background task ended there); the generation keeps a look that started before
        # that from writing its outdated result afterwards.
        self._seen: dict[str, tuple[list[str], float]] = {}
        self._generation: dict[str, int] = {}
        self._seen_lock = threading.Lock()
        self._unreadable = False
        self._file_lock = threading.Lock()  # read-modify-write of the copies list, from several threads
        for copy in self.all():
            project_secrets.alias(copy.root, copy.project_root)

    def all(self) -> list[Copy]:
        try:
            data = read_store(self.path)  # a broken file is kept as `.unreadable` once
            self._unreadable = False
            if data is None:
                return []
            return [Copy(**item) for item in data if Path(item["workdir"]).is_dir()]
        except StoreUnreadable:
            self._unreadable = True
            logger.warning("Could not read %s", self.path.name)
            return []
        except (TypeError, KeyError):
            self._unreadable = True
            logger.warning("Could not read %s", self.path.name)
            return []

    def _write(self, copies: list[Copy]) -> None:
        if self._unreadable:  # the last read failed: this list is empty by accident, and saving it would lose every copy
            raise StoreUnreadable(f"{self.path.name} could not be read; nothing was saved so as not to lose the copies")
        atomic_write_text(self.path, json.dumps([asdict(c) for c in copies], ensure_ascii=False))

    def save(self, copy: Copy) -> None:
        with self._file_lock:
            self._write([*(c for c in self.all() if c.id != copy.id), copy])

    def get(self, copy_id: str) -> Copy | None:
        return next((c for c in self.all() if c.id == copy_id), None)

    def of_conversation(self, conversation_id: str) -> Copy | None:
        return next((c for c in self.all() if conversation_id and c.conversation_id == conversation_id), None)

    def project_of(self, folder: str) -> str:
        """The project a folder stands for: itself, unless it is inside a copy."""
        for copy in self.all() if folder else []:
            if Path(folder).is_relative_to(copy.root) or Path(folder).resolve().is_relative_to(Path(copy.root).resolve()):
                return copy.project
        return folder

    def projects_of(self, folders: set[str]) -> dict[str, str]:
        """`project_of` for a whole list, reading the copies once."""
        roots = [(path, copy.project) for copy in self.all() for path in {Path(copy.root), Path(copy.root).resolve()}]
        return {folder: next((project for root, project in roots
                              if Path(folder).is_relative_to(root) or Path(folder).resolve().is_relative_to(root)), folder)
                for folder in folders}

    def create(self, workdir: str) -> Copy:
        copy_id = uuid.uuid4().hex[:12]
        tree = worktrees.create(workdir, self.folder, copy_id)
        copy = Copy(copy_id, str(Path(workdir).expanduser().resolve()), str(tree.project_root), str(tree.root),
                    str(tree.workdir), tree.baseline, started_on=tree.started_on, copied=tree.included.copied, shared=tree.included.shared,
                    skipped=[list(item) for item in tree.included.skipped])
        project_secrets.alias(copy.root, copy.project_root)
        self.forget_pending(copy.id)
        self.save(copy)
        return copy

    def pending(self, copy: Copy) -> tuple[bytes, list[str]]:
        with self._seen_lock:
            generation = self._generation.get(copy.id, 0)
        patch = worktrees.collect(copy.tree())
        files = [f for f in worktrees.changed_files(patch) if not worktrees._is_noise(f)]
        # A look made with a copy read before its changes were applied (old baseline) must not be kept.
        stored = self.get(copy.id)
        with self._seen_lock:
            if self._generation.get(copy.id, 0) == generation and (stored is None or stored.baseline == copy.baseline):
                self._seen[copy.id] = (list(files), time.monotonic())
        return patch, files

    def known_pending(self, copy_id: str) -> list[str] | None:
        """The files waiting in that copy as last seen, or None when they have to be looked at (C-21)."""
        with self._seen_lock:
            seen = self._seen.get(copy_id)
        # Kept a few minutes only: a hand edit in the copy (terminal, editor) shows up without a turn.
        if seen is None or time.monotonic() - seen[1] > PENDING_KEEP_SECONDS:
            return None
        return list(seen[0])

    def forget_pending(self, copy_id: str) -> None:
        """Its files may have changed: the next look asks Git again."""
        with self._seen_lock:
            self._seen.pop(copy_id, None)
            self._generation[copy_id] = self._generation.get(copy_id, 0) + 1

    def _nothing_pending(self, copy_id: str) -> None:
        """Its changes were applied, left in a branch or discarded: nothing waits there now."""
        with self._seen_lock:
            self._generation[copy_id] = self._generation.get(copy_id, 0) + 1
            self._seen[copy_id] = ([], time.monotonic())

    def draft(self, copy: Copy) -> dict[str, Any] | None:
        """What the clients show to apply or discard, or None when there is nothing."""
        patch, files = self.pending(copy)
        if not files:
            return None
        return {"id": copy.id, "files": files, "diff": patch.decode("utf-8", errors="replace")[:DIFF_PREVIEW_CHARS]}

    def refresh(self, copy: Copy) -> None:
        """With nothing waiting to be applied, bring the copy up to date with the project."""
        if copy.branch and worktrees.unmerged(Path(copy.project_root), copy.branch):
            return  # syncing now would take from the conversation what it already did
        if not self.pending(copy)[1]:
            copy.branch = ""
            copy.started_on = worktrees.current_branch(Path(copy.project_root))
            copy.baseline = worktrees.sync(copy.tree())
            self.save(copy)

    def mark(self, copy: Copy) -> str:
        """What the copy holds before a run, when something already waits in it; empty when nothing does (then what the
        run changes is all that waits)."""
        return worktrees.snapshot(Path(copy.root)) if self.pending(copy)[1] else ""

    def since(self, copy: Copy, before: str) -> tuple[bytes, list[str]]:
        """What changed in the copy after `mark`: what waited there from before is not this run's."""
        if not before:
            return self.pending(copy)
        patch = worktrees.collect(replace(copy.tree(), baseline=before))
        return patch, [f for f in worktrees.changed_files(patch) if not worktrees._is_noise(f)]

    def undo(self, copy: Copy, before: str, patch: bytes) -> Path:
        """Takes out of the copy what a run changed (`since`) and keeps it as a patch: the owner may want it."""
        aside = self.folder.parent / "copies-removed"
        aside.mkdir(parents=True, exist_ok=True)
        saved = aside / f"{copy.id}-{uuid.uuid4().hex[:6]}.patch"
        saved.write_bytes(patch)
        if before:
            self.forget_pending(copy.id)
            worktrees.back_to(Path(copy.root), before)
        else:
            self.discard(copy)
        return saved

    def to_branch(self, copy: Copy) -> str:
        """Leave the pending changes as a commit of the conversation's branch; empty when it cannot be done."""
        patch, files = self.pending(copy)
        branch = copy.branch or f"loro/{copy.id}"
        message = f"Loro: {', '.join(files[:3])}{'…' if len(files) > 3 else ''}"
        try:
            if not files or not worktrees.commit_to_branch(Path(copy.project_root), patch, branch, message):
                return ""
        except (worktrees.WorktreeError, OSError):
            logger.warning("Could not leave the changes of a copy in a branch", exc_info=True)
            return ""
        copy.baseline, copy.branch = worktrees.accept(copy.tree()), branch
        self.save(copy)
        self._nothing_pending(copy.id)  # after the save: a look that reads the copy from now on has the new baseline
        return branch

    def offered(self, copy: Copy) -> dict[str, Any] | None:
        """What a reopened conversation offers to apply. Git being busy (the agent is working in that very copy)
        must not stop the conversation from opening: it is simply not offered this time."""
        try:
            return self.draft(copy) or self.in_branch(copy)
        except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
            logger.warning("Could not look at the changes waiting in copy %s", copy.id)
            return None

    def in_branch(self, copy: Copy) -> dict[str, Any] | None:
        """What waits in the conversation's branch to be merged."""
        root = Path(copy.project_root)
        if not copy.branch or not worktrees.unmerged(root, copy.branch):
            return None
        patch = worktrees.branch_diff(root, copy.branch)
        return {"id": copy.id, "files": worktrees.changed_files(patch), "branch": copy.branch,
                "diff": patch.decode("utf-8", errors="replace")[:DIFF_PREVIEW_CHARS]}

    def apply(self, copy: Copy, expected: str = "") -> tuple[bool, str, list[str]]:
        """Brings the copy's changes into the project. With `expected` (a `digest` taken when they were looked at),
        only those very changes: anything that changed in the copy since then is left for the owner."""
        patch, files = self.pending(copy)
        if expected and digest(patch) != expected:
            return False, "The changes in the copy are not the ones that were reviewed.", files
        ok, message = worktrees.apply(Path(copy.project_root), patch)
        if ok:
            copy.baseline = worktrees.accept(copy.tree())
            self.save(copy)
            self._nothing_pending(copy.id)  # after the save, as in to_branch
        return ok, message, files

    def discard(self, copy: Copy) -> None:
        self.forget_pending(copy.id)  # should the reset fail halfway, the next look asks Git
        worktrees.reset(copy.tree())
        self._nothing_pending(copy.id)

    def drop(self, copy: Copy) -> Path | None:
        """Remove a copy. Changes nobody applied or discarded are kept as a patch, never just lost; when they cannot be
        read or saved, the whole copy is moved aside instead. Returns where they are, if there were any."""
        saved: Path | None = None
        aside = self.folder.parent / "copies-removed"
        try:
            patch, files = self.pending(copy)
            if files:
                aside.mkdir(parents=True, exist_ok=True)
                saved = aside / f"{copy.id}.patch"
                saved.write_bytes(patch)
                logger.warning("Kept the unapplied changes of a removed copy in %s", saved)
        except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
            saved = worktrees.set_aside(Path(copy.root), Path(copy.project_root), aside)
            logger.warning("Could not save the changes of a copy being removed: it is kept whole in %s", saved, exc_info=True)
        if saved != Path(copy.root):
            worktrees.remove(copy.tree())
        with self._file_lock:
            try:
                self._write([c for c in self.all() if c.id != copy.id])
            except StoreUnreadable:
                logger.warning("The list of copies is unreadable: %s stays in it until it is fixed", copy.id)
        self.forget_pending(copy.id)
        return saved
