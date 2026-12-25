"""The server's shared session (`state.json`): engine, model, mode, open project and conversation, recent folders.

Every device and tab reads the same one, under `lock`, so a change made by one request is seen by the next.
C-19 (REV-018): the parsed file is kept in memory and only read again when `os.stat` says it changed (another
process or a hand edit); `save` refreshes that copy. Each `load` still hands out its own deep copy, so a caller
that changes the dict and does not save leaves the next reader untouched.
"""

from __future__ import annotations

import asyncio
import json
import logging
import marshal
import os
from pathlib import Path
from typing import Any, NamedTuple

from .config import ConfigManager, atomic_write_text
from .json_store import keep_unreadable_copy
from .recency import ProjectUse

logger = logging.getLogger("loro-api")


class _Cached(NamedTuple):
    """What `state.json` held when it last had this identity: `blob` is the parsed object in `marshal` form
    (decoding it is a cheap deep copy), None when the file was not a valid JSON object."""

    path: Path
    signature: tuple[int, int, int]
    blob: bytes | None


def _signature(stat: os.stat_result) -> tuple[int, int, int]:
    # The inode catches the atomic replace every save does; mtime and size catch an edit in place.
    return (stat.st_ino, stat.st_mtime_ns, stat.st_size)


def project_key(workdir: str) -> str:
    """The same project whether its path was written with a trailing slash, through a symbolic link, or neither."""
    return os.path.realpath(workdir) if workdir else ""


def forget_conversation(state: dict[str, Any], cid: str) -> None:
    """Drops what the session keeps of a deleted conversation (title, approved and rejected changes, options, choices,
    folders, pin, archive), so `state.json` does not grow with conversations that no longer exist (REV-034)."""
    for key in ("custom_titles", "approved_session_changes", "rejected_codex_changes", "context_options"):
        if isinstance(state.get(key), dict):
            state[key].pop(cid, None)
    for key in ("conversation_workdirs", "conversation_choices"):
        for per_engine in (state.get(key) or {}).values():
            if isinstance(per_engine, dict):
                per_engine.pop(cid, None)
    for per_engine in (state.get("project_conversations") or {}).values():
        if isinstance(per_engine, dict):
            for key in [k for k, v in per_engine.items() if isinstance(v, dict) and v.get("conversation_id") == cid]:
                per_engine.pop(key)
    for key in ("pinned_conversations", "archived_conversations", "kept_conversations"):
        if isinstance(state.get(key), list):
            state[key] = [c for c in state[key] if c != cid]


class SessionStore:
    def __init__(self, cfg_mgr: ConfigManager, project_use: ProjectUse) -> None:
        self.cfg_mgr = cfg_mgr
        self.project_use = project_use
        self.lock = asyncio.Lock()
        # Replaced as a whole (one attribute store), so a reader in another thread never sees half an update.
        self._cached: _Cached | None = None

    def _stored(self) -> dict[str, Any] | None:
        """A fresh deep copy of what `state.json` holds, or None when it is missing or not a JSON object."""
        path = self.cfg_mgr.state_file
        try:
            signature = _signature(os.stat(path))
        except OSError:
            self._cached = None
            return None
        cached = self._cached
        if cached is None or cached.path != path or cached.signature != signature:
            blob: bytes | None = None
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    blob = marshal.dumps(data)
            except Exception as exc:
                logger.warning("Failed to read state.json, resetting: %s", exc)
                keep_unreadable_copy(path)  # the next save writes defaults over it: keep what the owner had
            cached = _Cached(path, signature, blob)
            self._cached = cached
        if cached.blob is None:
            return None
        value = marshal.loads(cached.blob)
        return value if isinstance(value, dict) else None

    def load(self) -> dict[str, Any]:
        cfg = self.cfg_mgr.config
        defaults: dict[str, Any] = {
            "engine": "agy",
            "model": cfg.engine("agy").default_model,
            "mode": "auto",
            "effort": "medium",
            "safe_mode": False,
            "workdir": cfg.default_workdir,
            "conversation_id": None,
            "turns": 0,
            "total_tokens": 0,
            "recent_workdirs": [],
            "custom_titles": {},
            "pinned_conversations": [],
            "archived_conversations": [],
            "kept_conversations": [],  # old ones the user took out of the archive: they are not archived again
        }
        data = self._stored()
        if data is None:
            return defaults
        state = {**defaults, **data}
        if state["engine"] == "opencode" and state["mode"] == "accept-edits":
            state["mode"] = "plan"
        return state

    @staticmethod
    def remember_engine_conversation(state: dict[str, Any]) -> None:
        if state.get("conversation_id"):
            state.setdefault("conversation_workdirs", {}).setdefault(state["engine"], {})[
                state["conversation_id"]
            ] = state["workdir"]
            state.setdefault("engine_conversations", {})[state["engine"]] = {
                key: state[key]
                for key in ("conversation_id", "workdir", "turns", "total_tokens")
            }
            # And per project: switching engine stays in the project and brings back that engine's last conversation
            # there (it used to bring back its last one anywhere, moving the session to another project).
            if state.get("workdir"):
                state.setdefault("project_conversations", {}).setdefault(state["engine"], {})[
                    project_key(state["workdir"])
                ] = {key: state[key] for key in ("conversation_id", "turns", "total_tokens")}

    @staticmethod
    def note_started_conversation(state: dict[str, Any], engine: str, workdir: str, cid: str) -> bool:
        """A turn working in a conversation: switching engine and coming back finds it, not the welcome screen.

        A new conversation only enters the session when its turn ends, and not even then if the user moved to another
        engine meanwhile, so while it works nothing remembered it. Not when the user already sits in another
        conversation of that engine: the session itself remembers that one."""
        if not (cid and workdir):
            return False
        if state.get("engine") == engine and state.get("conversation_id") not in (None, "", cid):
            return False
        per_project = state.setdefault("project_conversations", {}).setdefault(engine, {})
        key = project_key(workdir)
        known = per_project.get(key)
        if isinstance(known, dict) and known.get("conversation_id") == cid:
            return False
        per_project[key] = {"conversation_id": cid, "turns": 0, "total_tokens": 0}
        return True

    @staticmethod
    def remembered_in_project(state: dict[str, Any], engine: str, workdir: str) -> dict[str, Any] | None:
        """The conversation `engine` last had open in this project, or None."""
        found = ((state.get("project_conversations") or {}).get(engine) or {}).get(project_key(workdir))
        if isinstance(found, dict) and found.get("conversation_id"):
            return found
        # Sessions saved before the per-project memory: the engine's last conversation, if it was in this project.
        last = (state.get("engine_conversations") or {}).get(engine)
        if isinstance(last, dict) and last.get("conversation_id") and project_key(str(last.get("workdir") or "")) == project_key(workdir):
            return {key: last.get(key) for key in ("conversation_id", "turns", "total_tokens")}
        return None

    @staticmethod
    def forget_remembered(state: dict[str, Any], engine: str, cid: str) -> None:
        """Drops `cid` from what `engine` brings back on a switch (it is not that engine's, or it was deleted)."""
        last = (state.get("engine_conversations") or {}).get(engine)
        if isinstance(last, dict) and last.get("conversation_id") == cid:
            state["engine_conversations"].pop(engine)
        per_project = (state.get("project_conversations") or {}).get(engine)
        if isinstance(per_project, dict):
            for key in [k for k, v in per_project.items() if isinstance(v, dict) and v.get("conversation_id") == cid]:
                per_project.pop(key)

    @staticmethod
    def remember_conversation_choice(state: dict[str, Any], engine: str, cid: str, model: str, effort: str) -> None:
        """The model and effort a conversation last used, so opening it again brings them back."""
        if cid and model:
            state.setdefault("conversation_choices", {}).setdefault(engine, {})[cid] = {"model": model, "effort": effort}

    def save(self, state: dict[str, Any]) -> None:
        self.remember_engine_conversation(state)
        # The next load reads the file once again: pairing this text with a later `os.stat` could tie it to a file
        # another process wrote in between. Saves are far fewer than loads.
        self._cached = None
        atomic_write_text(self.cfg_mgr.state_file, json.dumps(state, indent=2, ensure_ascii=False))

    def add_recent_workdir(self, state: dict[str, Any], path: str) -> None:
        self.project_use.touch(path)
        recent = [p for p in state.get("recent_workdirs", []) if p != path]
        recent.insert(0, path)
        state["recent_workdirs"] = recent[:12]
