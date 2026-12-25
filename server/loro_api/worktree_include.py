"""What a working copy needs to build that Git does not carry (task 63, ORCA-GIT-01).

A fresh `git worktree` has no ignored files: no `.env`, `local.properties`, `node_modules` or `.venv`. The
project lists the ones its copies need in `.worktreeinclude` at its root, one literal path per line (the name
Orca and other tools use). They are cloned into the copy (`cp -c`, an APFS clone that costs no space until
something changes) or copied when cloning is not possible. Heavy folders listed in `copy.shared` of the
project's `.loro.json` are linked instead of copied: off by default, because what an agent installs there
also changes the original.

Rules, all of them checked here:
- Both files are always read from the **original** folder, never from the copy, which the agent can edit.
- Only entries that exist and that Git ignores are taken, so they stay untracked in the copy and never reach a
  baseline, a patch or a commit; after placing them, the copy itself is asked again and anything it would not
  ignore is taken out.
- `..`, absolute paths, `.git`, links that lead out of the project and Loro's protected paths are refused.
- Nothing is run: neither file can name a command.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import i18n
from .protected_paths import is_protected

INCLUDE_FILE = ".worktreeinclude"
RECIPE_FILE = ".loro.json"  # the same file as the project actions (`mcp_config.RECIPE_FILE`)
LEGACY_RECIPE_FILE = ".voxnode.json"  # compat: name of the file before the rename (`mcp_config.LEGACY_RECIPE_FILE`)
# Limits of the list itself (Orca's reader: 256 KiB and 1000 paths).
MAX_FILE_BYTES = 256 * 1024
MAX_PATHS = 1000
# Per copy, decided by the owner on 2026-12-10 (Orca's proposal): 2 GiB and 50 000 entries. A project may change them in `.loro.json`
# (`copy.max_size_mb`, `copy.max_entries`). An entry that would go over is skipped; the copy never fails.
DEFAULT_MAX_BYTES = 2 * 1024 * 1024 * 1024
DEFAULT_MAX_ENTRIES = 50_000
GIT_TIMEOUT = 60
_WILDCARDS = frozenset("*?[")
# macOS: clone with clonefile(2); links inside folders stay links (`-R` without `-L`).
_CLONE = ["/bin/cp", "-c", "-R", "-p"]

# Why an entry did not reach the copy (shown in the copy's notice).
OUTSIDE = "outside"          # `..`, absolute, `.git`, or a link that leads out of the project
PROTECTED = "protected"      # credentials or Loro's own data
MISSING = "missing"          # not in the original folder
NOT_IGNORED = "not_ignored"  # Git would track it: it would end up in the copy's history
TOO_BIG = "too_big"          # over the copy's size or entry limit
FAILED = "failed"            # the file system refused (permissions, disk full)
_REASONS = {
    OUTSIDE: i18n.mark("outside the project"),
    PROTECTED: i18n.mark("protected"),
    MISSING: i18n.mark("does not exist"),
    NOT_IGNORED: i18n.mark("Git does not ignore it"),
    TOO_BIG: i18n.mark("over the size limit"),
    FAILED: i18n.mark("could not be copied"),
}


@dataclass
class Settings:
    """What the project asks for its copies: `.worktreeinclude` plus the `copy` key of `.loro.json`."""

    include: list[str] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)
    max_bytes: int = DEFAULT_MAX_BYTES
    max_entries: int = DEFAULT_MAX_ENTRIES


@dataclass
class Included:
    """What reached a copy: copied (or cloned), linked, and skipped as (path, reason)."""

    copied: list[str] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def reason_text(reason: str) -> str:
    return i18n.t(_REASONS.get(reason, _REASONS[FAILED]))


def _clean(line: str) -> str | None:
    """The literal relative path of a line, or None for a blank line or a comment."""
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    return text.rstrip("/") or text


def read_include(project_root: Path) -> list[str]:
    """The literal paths of the original folder's `.worktreeinclude` (empty when there is none or it is too big)."""
    path = project_root / INCLUDE_FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    paths: list[str] = []
    for line in lines:
        clean = _clean(line)
        if clean is not None and clean not in paths:
            paths.append(clean)
    return paths[:MAX_PATHS]


def _positive(value: Any, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else default


def read_settings(project_root: Path) -> Settings:
    settings = Settings(include=read_include(project_root))
    recipe = project_root / RECIPE_FILE
    if not recipe.exists():
        recipe = project_root / LEGACY_RECIPE_FILE  # compat: the project still has only .voxnode.json
    try:
        data = json.loads(recipe.read_text(encoding="utf-8-sig")) if recipe.is_file() and not recipe.is_symlink() else {}
    except (OSError, ValueError):
        data = {}
    copy = data.get("copy") if isinstance(data, dict) else None
    if isinstance(copy, dict):
        shared = copy.get("shared")
        if isinstance(shared, list):
            settings.shared = [c for c in (_clean(str(s)) for s in shared[:MAX_PATHS] if isinstance(s, str)) if c]
        settings.max_bytes = _positive(copy.get("max_size_mb"), DEFAULT_MAX_BYTES // (1024 * 1024)) * 1024 * 1024
        settings.max_entries = _positive(copy.get("max_entries"), DEFAULT_MAX_ENTRIES)
    return settings


def _inside(relative: str, project_root: Path) -> Path | None:
    """The entry's real path in the original folder, or None when it is not a plain path inside the project."""
    part = PurePosixPath(relative)
    if (part.is_absolute() or ".." in part.parts or any(c in relative for c in _WILDCARDS) or "\\" in relative
            or any(p.casefold() == ".git" for p in part.parts) or str(part) in {"", "."}):
        return None
    root = project_root.resolve()
    resolved = (root / part).resolve()
    return resolved if resolved.is_relative_to(root) and resolved != root else None


def _ignored(cwd: Path, paths: list[str]) -> set[str]:
    """The paths Git ignores in that checkout (a tracked file is never ignored)."""
    if not paths:
        return set()
    result = subprocess.run(
        ["git", "-C", str(cwd), "-c", "core.fsmonitor=false", "check-ignore", "-z", "--stdin"],
        input="\0".join(paths).encode() + b"\0", capture_output=True, timeout=GIT_TIMEOUT)
    if result.returncode not in (0, 1):  # 1 = none of them is ignored
        return set()
    return {p.decode(errors="replace") for p in result.stdout.split(b"\0") if p}


def _measure(source: Path, budget_bytes: int, budget_entries: int) -> tuple[int, int, bool] | None:
    """(bytes, entries, holds something protected) of a file or folder, without following links.

    A link inside the folder counts as protected when what it points to is (`is_protected` follows it).

    None as soon as it goes over the budget, so a huge `node_modules` is not walked to the end.
    """
    if source.is_symlink() or not source.is_dir():
        size = 0 if source.is_symlink() else source.stat().st_size
        return (size, 1, False) if size <= budget_bytes and budget_entries >= 1 else None
    size, entries, protected = 0, 1, False
    for folder, dirs, files in os.walk(source):
        for name in dirs + files:
            entries += 1
            path = Path(folder) / name
            if path.is_symlink():  # copied as a link, never followed; but never one to a protected path
                protected = protected or is_protected(path)
                continue
            if name in files:
                size += path.stat().st_size
            protected = protected or is_protected(path)
        if size > budget_bytes or entries > budget_entries:
            return None
    return size, entries, protected


def _clone(source: Path, target: Path) -> bool:
    """APFS clone on macOS; False when the volume cannot clone (then a plain copy follows)."""
    if sys.platform != "darwin":
        return False
    try:
        done = subprocess.run([*_CLONE, "--", str(source), str(target)], capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        done = None
    if done is not None and done.returncode == 0:
        return True
    _remove(target)  # a half-made clone
    return False


def _link_directory(source: Path, target: Path) -> None:
    """Link `target` to the folder `source`. On Windows a symbolic link needs administrator rights or developer mode
    and fails (WinError 1314) for a normal user: a directory junction (`mklink /J`) needs neither and works the same."""
    try:
        os.symlink(source, target, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(target), str(source)], capture_output=True, text=True, encoding="oem", errors="replace", timeout=30)
        if done.returncode != 0:
            raise


def _copy(source: Path, target: Path) -> None:
    if _clone(source, target):
        return
    if source.is_symlink():
        os.symlink(os.readlink(source), target)
    elif source.is_dir():
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target)


def is_junction(path: str | Path) -> bool:
    """A Windows directory junction: a reparse point that is not a symbolic link (`shutil.rmtree` refuses it and leaves it behind)."""
    if sys.platform != "win32":
        return False
    try:
        attributes = os.lstat(path).st_file_attributes
    except (OSError, AttributeError):
        return False
    return bool(attributes & 0x400) and not os.path.islink(path)  # FILE_ATTRIBUTE_REPARSE_POINT


def release_links(root: Path) -> None:
    """Windows: remove the junctions under `root` (the ones `copy.shared` makes) themselves, never following them, so that deleting
    the copy afterwards cannot touch the original folder they point to and does not leave them behind."""
    if sys.platform != "win32" or is_junction(root):
        return  # a root that is itself a junction would be walked into its target: leave it alone
    pending = [str(root)]
    while pending:
        try:
            entries = list(os.scandir(pending.pop()))
        except OSError:
            continue
        for entry in entries:
            if is_junction(entry.path):
                try:
                    os.rmdir(entry.path)
                except OSError:
                    pass
            elif entry.is_dir(follow_symlinks=False) and entry.name != ".git":
                pending.append(entry.path)


def _remove(target: Path) -> None:
    if is_junction(target):
        try:
            os.rmdir(target)  # the junction itself, not what it points to
        except OSError:
            pass
    elif target.is_symlink() or target.is_file():
        target.unlink(missing_ok=True)
    elif target.is_dir():
        release_links(target)
        shutil.rmtree(target, ignore_errors=True)


def _target(copy_root: Path, relative: str) -> Path | None:
    """Where the entry goes in the copy; None when a folder on the way leads out of the copy."""
    root = copy_root.resolve()
    target = root / PurePosixPath(relative)
    return target if target.parent.resolve().is_relative_to(root) else None


def bring(project_root: Path, copy_root: Path, *, only_missing: bool = False) -> Included:
    """Copy into a fresh copy what `.worktreeinclude` lists and link what `copy.shared` lists.

    `only_missing` (a copy brought up to date): what is already there stays as the agent left it.
    """
    settings = read_settings(project_root)
    done = Included()
    wanted = [(rel, False) for rel in settings.include] + [(rel, True) for rel in settings.shared]
    if not wanted:
        return done
    candidates: list[tuple[str, bool, Path]] = []
    for relative, shared in wanted:
        source = _inside(relative, project_root)
        if source is None:
            done.skipped.append((relative, OUTSIDE))
        elif not source.exists():
            done.skipped.append((relative, MISSING))
        elif is_protected(source):
            done.skipped.append((relative, PROTECTED))
        elif shared and not source.is_dir():
            done.skipped.append((relative, MISSING))
        else:
            candidates.append((relative, shared, source))
    ignored = _ignored(project_root, [relative for relative, _, _ in candidates])
    bytes_left, entries_left = settings.max_bytes, settings.max_entries
    placed: list[tuple[str, bool]] = []
    for relative, shared, source in candidates:
        if relative not in ignored:
            done.skipped.append((relative, NOT_IGNORED))
            continue
        target = _target(copy_root, relative)
        if target is None:
            done.skipped.append((relative, OUTSIDE))
            continue
        if target.exists() or target.is_symlink() or is_junction(target):  # a broken junction does not «exist»
            if not only_missing:
                done.skipped.append((relative, FAILED))
            continue
        try:
            if shared:
                target.parent.mkdir(parents=True, exist_ok=True)
                _link_directory(source, target)
            else:
                measured = _measure(project_root / PurePosixPath(relative), bytes_left, entries_left)
                if measured is None:
                    done.skipped.append((relative, TOO_BIG))
                    continue
                if measured[2]:
                    done.skipped.append((relative, PROTECTED))
                    continue
                bytes_left, entries_left = bytes_left - measured[0], entries_left - measured[1]
                target.parent.mkdir(parents=True, exist_ok=True)
                _copy(project_root / PurePosixPath(relative), target)
        except OSError:
            _remove(target)
            done.skipped.append((relative, FAILED))
            continue
        placed.append((relative, shared))
    # The copy is asked too: what it would not ignore (a link where `.gitignore` says `node_modules/`, which only
    # matches folders) would end up in its history, so it is taken out again.
    still_ignored = _ignored(copy_root, [relative for relative, _ in placed])
    for relative, shared in placed:
        if relative not in still_ignored:
            _remove(copy_root / PurePosixPath(relative))
            done.skipped.append((relative, NOT_IGNORED))
        else:
            (done.shared if shared else done.copied).append(relative)
    return done
