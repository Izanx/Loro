"""The names the engines give their models, remembered by id.

Whatever shows a model shows the name its engine gave it, never one made up by Loro. The lists are asked for while
a picker is open; a card, a history or a notice only holds the id, so the last names seen are kept on disk.
An alias (Claude's «opus») is kept apart: it names whatever the engine points it at today, so it is right for a
setting still in force and wrong for something that already ran.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from .config import atomic_write_text

MAX_NAMES = 4000
_lock = threading.Lock()
_path: Path | None = None
_names: dict[str, str] = {}
_aliases: dict[str, str] = {}


def configure(path: Path) -> None:
    global _path
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    with _lock:
        _path = path
        for kept, key in ((_names, "names"), (_aliases, "aliases")):
            kept.clear()
            found = data.get(key)
            if isinstance(found, dict):
                kept.update({str(k): str(v) for k, v in found.items()})


def remember(models: list[dict[str, Any]]) -> None:
    """Learn a list an engine just gave. «default» is no model: each engine has its own."""
    names = {str(m["id"]): str(m["name"]) for m in models
             if m.get("id") and m.get("name") and m["id"] not in ("default", m["name"])}
    aliases = {str(m["alias"]): str(m["id"]) for m in models if m.get("alias") and m.get("id")}
    with _lock:
        if all(_names.get(k) == v for k, v in names.items()) and all(_aliases.get(k) == v for k, v in aliases.items()):
            return
        _names.update(names)
        _aliases.update(aliases)
        for old in list(_names)[:max(0, len(_names) - MAX_NAMES)]:
            del _names[old]
        if _path is not None:
            try:
                atomic_write_text(_path, json.dumps({"names": _names, "aliases": _aliases}, ensure_ascii=False))
            except OSError:
                pass  # only a label: it is learnt again with the next list


def name(model: str) -> str:
    """The engine's own name for that id; the id itself when no list ever named it."""
    with _lock:
        return _names.get(model, model)


def exact(model: str) -> str:
    """The model an alias names today («opus@high» → «claude-opus-…@high»); any other id as it is."""
    slug, at, effort = model.partition("@")
    with _lock:
        return _aliases.get(model) or (f"{_aliases[slug]}{at}{effort}" if slug in _aliases else model)


def known() -> dict[str, dict[str, str]]:
    with _lock:
        return {"names": dict(_names), "aliases": dict(_aliases)}
