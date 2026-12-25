"""Every file a turn changed, however it was changed.

The engines only report the files touched with their editing tools: whatever a shell command or a script
writes is invisible. Comparing the project with Git before and after the turn catches both, committed or not.
Anything else that edits the project during the turn is counted too.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import AsyncIterator, Iterable
from pathlib import Path
from typing import Any

from . import i18n
from .config import atomic_write_text
from .diff_limit import DIFF_LIMIT, truncate_diff
from .git_safe import hardened

MAX_TURNS = 60
# At most one look at the project this often while a turn works (each takes a fraction of a second).
LIVE_LOOK_SECONDS = 2.0
_NOTICE_STEP = 10_000
_SAVE_LOCK = threading.Lock()  # `save` reads the record and writes it back: two threads would lose a turn
_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def _git(root: Path, *args: str, index: str = "", timeout: float = 30) -> str:
    env = {**os.environ, "GIT_INDEX_FILE": index} if index else None
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=false", *hardened(root, args)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=True, env=env,
    )
    return done.stdout


def snapshot(workdir: str | Path) -> tuple[str, str] | None:
    """(repository root, tree of the working copy), or None outside Git. The real index is not touched."""
    try:
        root = Path(_git(Path(workdir).expanduser(), "rev-parse", "--show-toplevel").strip())
        with tempfile.TemporaryDirectory(prefix="loro-tree-") as tmp:
            index = str(Path(tmp) / "index")
            if _seed_from_real_index(root, index):
                try:
                    _git(root, "add", "-A", index=index)
                    return str(root), _git(root, "write-tree", index=index).strip()
                except subprocess.CalledProcessError:
                    Path(index).unlink(missing_ok=True)  # e.g. a merge in progress: start from HEAD instead
            try:
                _git(root, "read-tree", "HEAD", index=index)
            except subprocess.CalledProcessError:
                pass  # a repository without commits yet
            _git(root, "add", "-A", index=index)
            return str(root), _git(root, "write-tree", index=index).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _seed_from_real_index(root: Path, copy: str) -> bool:
    """Start the temporary index as a copy of the real one: it knows each file's size and time, so `add -A` hashes
    only what changed instead of reading the whole project every 2 s (FSG-11). False when there is none to copy."""
    try:
        real = Path(_git(root, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())
        shutil.copyfile(real, copy)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def changed(root: str, before: str, after: str) -> list[tuple[str, str]]:
    """(status, path relative to the root) of what differs between two snapshots."""
    if before == after:
        return []
    try:
        out = _git(Path(root), "diff-tree", "-r", "--no-renames", "--name-status", "-z", before, after)
    except (OSError, subprocess.SubprocessError):
        return []
    parts = [part for part in out.split("\0") if part]
    return list(zip(parts[::2], parts[1::2], strict=False))


def patch(root: str | Path, before: str, after: str, limit: int = 40_000) -> str:
    """The change between two snapshots as a diff, cut at `limit` characters (empty when it cannot be read)."""
    if before == after:
        return ""
    try:
        out = _git(Path(root), "diff-tree", "-r", "-p", "--no-renames", "--no-ext-diff", "--no-textconv", before, after)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out if len(out) <= limit else out[:limit] + "\n[…]"


def numstat(root: str | Path, before: str, after: str) -> tuple[int, int]:
    """(lines added, lines removed) between two snapshots; binary files count nothing."""
    added = removed = 0
    try:
        out = _git(Path(root), "diff-tree", "-r", "--no-renames", "--numstat", before, after)
    except (OSError, subprocess.SubprocessError):
        return 0, 0
    for line in out.splitlines():
        fields = line.split("\t")
        if len(fields) >= 3 and fields[0].isdigit() and fields[1].isdigit():  # a binary file shows «-»
            added += int(fields[0])
            removed += int(fields[1])
    return added, removed


def last_turn(data_dir: Path, conversation_id: str, since: float) -> tuple[str, str, str] | None:
    """(root, tree before, tree after) of the conversation's last saved turn, if it was saved at `since` or later."""
    data = _load(_record(data_dir, conversation_id))
    turns = data.get("turns") or []
    last = turns[-1] if turns and isinstance(turns[-1], list) and len(turns[-1]) >= 3 else None
    if not last or not data.get("root") or not isinstance(last[2], int | float) or last[2] < int(since):
        return None
    return str(data["root"]), str(last[0]), str(last[1])


# The turns working right now: conversation id -> (repository root, tree before the turn). Only this process
# runs turns, so a restart cannot leave one marked as running.
_RUNNING: dict[str, tuple[str, str]] = {}


def is_running(conversation_id: str) -> bool:
    """Whether a turn of this conversation is working now (its changes so far count as its last turn)."""
    return bool(conversation_id) and conversation_id in _RUNNING


def _record(data_dir: Path, conversation_id: str) -> Path | None:
    return data_dir / "turn_changes" / f"{conversation_id}.json" if _ID.match(conversation_id or "") else None


def _load(path: Path | None) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data_dir: Path, conversation_id: str, root: str, before: str, after: str) -> None:
    path = _record(data_dir, conversation_id)
    if path is None or before == after:
        return
    with _SAVE_LOCK:
        _save_locked(path, root, before, after)


def _save_locked(path: Path, root: str, before: str, after: str) -> None:
    data = _load(path)
    turns = data.get("turns", []) if data.get("root") == root else []
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    atomic_write_text(path, json.dumps({"root": root, "turns": [*turns, [before, after, int(time.time())]][-MAX_TURNS:]}), mode=0o600)


def _changes(data_dir: Path, conversation_id: str, project: Path,
             last_only: bool) -> tuple[Path, list[tuple[str, str, set[str]]], dict[str, tuple[str, str]]] | None:
    """(root, turns with the names each changed, {path relative to the root: (status, tree after its last change)})."""
    data = _load(_record(data_dir, conversation_id))
    running = _RUNNING.get(conversation_id) if conversation_id else None
    if running and data.get("root") not in (None, running[0]):
        data = {}  # the turn now works in another repository: the old record no longer applies
    root = Path(str(data.get("root") or (running[0] if running else "")))
    if not (data or running) or not project.resolve().is_relative_to(root):
        return None
    pairs = [(str(turn[0]), str(turn[1])) for turn in data.get("turns", []) if isinstance(turn, list) and len(turn) >= 2]
    if running:
        # The turn at work: what it changed so far (its record is only written when it ends).
        now = snapshot(root)
        live = [(running[1], now[1])] if now is not None and now[1] != running[1] else []
        pairs = live if last_only else pairs + live
    elif last_only:
        pairs = pairs[-1:]
    turns: list[tuple[str, str, set[str]]] = []
    latest: dict[str, tuple[str, str]] = {}
    for before, after in pairs:
        names = changed(str(root), before, after)
        turns.append((before, after, {name for _, name in names}))
        for status, name in names:
            latest[name] = (status, after)
    return root, turns, latest


def checkpoints(data_dir: Path, conversation_id: str, project: Path) -> list[dict[str, Any]]:
    """52: the turns of a conversation that changed the project, newest first: when, and the files each changed.

    `index` is the position to give `restore`; turns saved before the time was kept say 0.
    """
    data = _load(_record(data_dir, conversation_id))
    root = Path(str(data.get("root") or ""))
    if not data or not project.resolve().is_relative_to(root):
        return []
    rows = []
    for index, turn in enumerate(data.get("turns", [])):
        if not (isinstance(turn, list) and len(turn) >= 2):
            continue
        names = changed(str(root), str(turn[0]), str(turn[1]))
        rows.append({"index": index, "at": int(turn[2]) if len(turn) > 2 else 0,
                     "files": [{"status": status, "path": name} for status, name in names[:12]], "count": len(names)})
    return list(reversed(rows))


def restore(data_dir: Path, conversation_id: str, project: Path, index: int) -> dict[str, Any]:
    """52: puts the project back as it was before turn `index` (and so undoes every later turn too).

    What the project holds right now is kept as a turn of its own first, so the restore can be undone from the list.
    Only the files that differ are touched; the real Git index and the commits are left alone.
    """
    if is_running(conversation_id):
        raise ValueError(i18n.t("A turn of this conversation is working: wait for it or stop it first."))
    data = _load(_record(data_dir, conversation_id))
    turns = data.get("turns", [])
    root = Path(str(data.get("root") or ""))
    if not data or not project.resolve().is_relative_to(root) or not 0 <= index < len(turns):
        raise ValueError(i18n.t("That checkpoint no longer exists."))
    target = str(turns[index][0])
    now = snapshot(root)
    if now is None:
        raise ValueError(i18n.t("The project is no longer a Git repository."))
    names = changed(str(root), now[1], target)
    if not names:
        return {"restored": 0, "files": []}
    with tempfile.TemporaryDirectory(prefix="loro-restore-") as tmp:
        scratch = str(Path(tmp) / "index")
        _git(root, "read-tree", target, index=scratch)
        writes = [name for status, name in names if status != "D"]
        for start in range(0, len(writes), 200):
            _git(root, "checkout-index", "-f", "-q", "--", *writes[start:start + 200], index=scratch)
    for status, name in names:
        if status == "D":
            # FSG-13: remove the entry itself (a deleted link is a link), never what it points to.
            entry = root / name
            if entry.parent.resolve().is_relative_to(root.resolve()):
                (entry.parent.resolve() / entry.name).unlink(missing_ok=True)
    after = snapshot(root)
    if after is not None:
        save(data_dir, conversation_id, str(root), now[1], after[1])  # the restore is a turn: it can be undone
    return {"restored": len(names), "files": [name for _, name in names[:20]]}


def approval_key(path: str | Path, after: str) -> str:
    """A file approved as it was after one turn (the key of approvals saved before content keys)."""
    return f"{Path(path)}#turn:{after}"


def content_key(path: str | Path, blob: str) -> str:
    """A file approved with this content ("-" when deleted): a later change to it asks again, other files don't."""
    return f"{Path(path)}#blob:{blob or '-'}"


def _contents(root: Path, latest: dict[str, tuple[str, str]]) -> dict[str, str]:
    """{path relative to the root: its blob in the tree after its last change}, one `ls-tree` per tree."""
    wanted: dict[str, set[str]] = {}
    for name, (_, after) in latest.items():
        wanted.setdefault(after, set()).add(name)
    blobs: dict[str, str] = {}
    for tree, names in wanted.items():
        try:
            out = _git(root, "ls-tree", "-r", "-z", "--full-tree", tree, "--", *sorted(names))
        except (OSError, subprocess.SubprocessError):
            continue
        for entry in out.split("\0"):
            meta, _, name = entry.partition("\t")
            if name in names and len(meta.split()) == 3:
                blobs[name] = meta.split()[2]
    return blobs


def _is_approved(root: Path, name: str, after: str, blob: str, approved: set[str]) -> bool:
    return approval_key(root / name, after) in approved or content_key(root / name, blob) in approved


def approval_keys(data_dir: Path, conversation_id: str, project: Path, target: str | None = None) -> list[str]:
    """The keys that approve what the turns changed (one file, or all of them), even mid-turn."""
    found = _changes(data_dir, conversation_id, project, False)
    if found is None:
        return []
    root, _, latest = found
    wanted = _wanted(root, target)
    chosen = {name: value for name, value in latest.items() if wanted is None or wanted == root / name}
    blobs = _contents(root, chosen)
    return [content_key(root / name, blobs.get(name, "")) for name in chosen]


def _wanted(root: Path, target: str | None) -> Path | None:
    wanted = Path(target).expanduser() if target else None
    if wanted is not None and not wanted.is_absolute():
        wanted = root / wanted
    return wanted


def review(data_dir: Path, conversation_id: str, project: Path, target: str | None = None,
           approved: set[str] | None = None, last_only: bool = False) -> dict[str, Any]:
    """The files of every turn of a conversation (or only its last turn with changes), shaped like the session review of `/diff`.

    Approved files stay listed, marked, and leave the diff of the whole set.
    """
    found = _changes(data_dir, conversation_id, project, last_only)
    if found is None:
        return {"files": [], "diff": ""}
    root, turns, latest = found
    approved = approved or set()
    wanted = _wanted(root, target)
    blobs = _contents(root, latest) if approved else {}
    is_approved = {name: _is_approved(root, name, after, blobs.get(name, ""), approved) for name, (_, after) in latest.items()}
    diffs: list[str] = []
    size = 0
    for name in latest:
        if size >= DIFF_LIMIT or (wanted is None and is_approved[name]) or (wanted is not None and wanted != root / name):
            continue
        # From before the first turn that touched it to after the last one.
        touched = [(before, after) for before, after, names in turns if name in names]
        try:
            diffs.append(_git(root, "diff", "--no-ext-diff", "--no-textconv", touched[0][0], touched[-1][1], "--", name))
            size += len(diffs[-1])
        except (OSError, subprocess.SubprocessError, IndexError):
            continue
    files = [{"path": str(root / name), "display_path": name, "status": status, "source": "session",
              "approved": is_approved[name], "can_reject": False} for name, (status, _) in latest.items()]
    diff = "\n".join(diffs)
    return {"files": files, "diff": truncate_diff(diff)}


async def watched(
    events: AsyncIterator[dict[str, Any]], data_dir: Path, workdir: str | Path | None, *,
    conversation_id: str = "", also: Iterable[str] = (),
) -> AsyncIterator[dict[str, Any]]:
    """The events of a turn of any engine, plus a step naming the files no editing tool reported.

    The step appears while the turn works (when a command or subagent finishes) and again before it ends;
    the change is kept for the session review of the conversation and of every id in `also`.
    """
    before = await asyncio.to_thread(snapshot, workdir) if workdir else None
    cid, looked, uses_tools, kept = conversation_id, 0.0, False, False
    marked: set[str] = set()

    def mark(*keys: str) -> None:
        """The conversations (and `also` ids) this turn counts for are shown as running from now on."""
        for key in keys:
            if key and before is not None and key not in marked:
                _RUNNING[key] = before
                marked.add(key)

    mark(cid, *also)
    reported: set[str] = set()
    shown: set[str] = set()

    def unmark() -> None:
        # The record is saved by now: the review goes back to the saved turns.
        for key in marked:
            if _RUNNING.get(key) is before:
                _RUNNING.pop(key, None)
        marked.clear()

    async def look(final: bool) -> dict[str, Any] | None:
        nonlocal kept, shown
        assert before is not None
        root, tree = before
        if final:
            kept = True  # one closing look is enough, even when nothing changed
        after = await asyncio.to_thread(snapshot, root)
        if after is None or after[1] == tree:
            return None
        if final:
            for key in (cid, *also):
                try:
                    await asyncio.to_thread(save, data_dir, key, root, tree, after[1])
                except OSError:  # a full or read-only data folder must never cost the turn its answer
                    pass
        names = await asyncio.to_thread(changed, root, tree, after[1])
        known = {str((Path(root) / p).resolve()) for p in reported}
        missing = [path for _, name in names if (path := str((Path(root) / name).resolve())) not in known]
        if not missing or set(missing) <= shown:
            return None
        shown = set(missing)
        return {"type": "status", "state": "tool", "tool_name": "replace_file_content", "step_state": "DONE",
                "step_index": _NOTICE_STEP, "paths": missing,
                "detail": i18n.t("{} files changed by commands", len(missing))}

    try:
        async for event in events:
            if before is None:
                yield event
                continue
            cid = str(event.get("conversation_id") or cid)
            mark(cid)  # a new conversation learns its id from the first events
            tool = event.get("type") == "status" and event.get("state") == "tool"
            if tool:
                uses_tools = True
                reported.update(str(p) for p in event.get("paths") or [])
            ended = event.get("type") in ("done", "error", "cancelled")
            if ended:
                notice = await look(final=True)
                unmark()
                if notice:
                    yield notice
            yield event
            # An engine that never reports tools (a basic connector) is looked at as it writes.
            finished = tool and event.get("step_state") in ("DONE", "FAILED") and not event.get("paths")
            if not ended and (finished or (not uses_tools and event.get("type") == "delta")) \
                    and time.monotonic() - looked >= LIVE_LOOK_SECONDS:
                looked = time.monotonic()
                if notice := await look(final=False):
                    yield notice
    finally:
        close = getattr(events, "aclose", None)
        if close is not None:
            await close()
        if before is not None and not kept:  # stopped without a closing event
            try:
                await look(final=True)
            except Exception:  # noqa: BLE001 - never replace the reason the turn stopped
                pass
        unmark()
