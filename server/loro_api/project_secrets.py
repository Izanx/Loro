"""Secrets per project, kept out of the chat: the agent gets them as environment variables.

Values are written once and never sent back to any client; they are also hidden if an agent prints them.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Any

from . import i18n
from .config import atomic_write_text
from .json_store import StoreUnreadable, read_store
from .protected_paths import protect
from .team_posts import sealed_environment

logger = logging.getLogger(__name__)

NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
# Names that would change how the engines or the system load code.
RESERVED_PREFIXES = ("DYLD_", "LD_", "PYTHON", "NODE_OPTIONS", "PATH", "HOME", "SHELL", "LORO_",
                    "VOXNODE_")  # compat: VOXNODE_X is still read when LORO_X is missing
MIN_HIDDEN_LENGTH = 6

_lock = threading.Lock()
_path: Path | None = None


def configure(data_dir: Path) -> None:
    global _path
    _path = data_dir / "project_secrets.json"
    protect(_path)


def _read() -> dict[str, dict[str, str]]:
    """What is stored, for reading; a broken file reads as empty (and is never written over, see `set_secret`)."""
    try:
        return _read_strict()
    except StoreUnreadable:
        logger.exception("project_secrets.json could not be read")
        return {}


def _read_strict() -> dict[str, dict[str, str]]:
    if _path is None:
        return {}
    data = read_store(_path)
    return data if isinstance(data, dict) else {}


def _points_back(admin: Path, marker: Path) -> bool:
    """Whether the checkout named by a `.git` file really lists this folder as its worktree. Git writes that link
    (`<repo>/.git/worktrees/<n>/gitdir`); a hostile repository can only forge the first half, and would otherwise
    be handed the secrets of any other project (ORC-16)."""
    try:
        return Path((admin / "gitdir").read_text(encoding="utf-8").strip()).resolve() == marker.resolve()
    except OSError:
        return False


def _key(project: str | Path) -> Path:
    path = Path(project).expanduser().resolve()
    marker = path / ".git"
    if marker.is_file():  # a temporary worktree: use the secrets of the checkout it came from
        text = marker.read_text(encoding="utf-8", errors="ignore").removeprefix("gitdir:").strip()
        if "/.git/worktrees/" in text and _points_back(Path(text), marker):
            return Path(text.split("/.git/worktrees/")[0]).resolve()
    return path


def set_secret(project: str, name: str, value: str) -> None:
    """Store one value; an empty value removes it."""
    if not NAME_RE.match(name) or name.startswith(RESERVED_PREFIXES):
        raise ValueError(i18n.t("Use an uppercase name, like API_KEY, that is not a system variable."))
    if _path is None:
        raise ValueError(i18n.t("The secret store is not available."))
    if value and len(value) < MIN_HIDDEN_LENGTH:
        # A shorter value could not be hidden when an agent prints it: better not to keep it than to promise it.
        raise ValueError(i18n.t("A secret needs at least 6 characters so it can be hidden if an agent prints it."))
    root = str(_key(project))
    with _lock:
        try:
            data = _read_strict()
        except StoreUnreadable as exc:
            raise ValueError(i18n.t("The saved secrets could not be read, so nothing was changed. Check project_secrets.json in Loro's data folder.")) from exc
        values = data.setdefault(root, {})
        if value:
            values[name] = value
        else:
            values.pop(name, None)
        if not values:
            data.pop(root)
        atomic_write_text(_path, json.dumps(data), mode=0o600)


def names() -> dict[str, list[str]]:
    return {root: sorted(values) for root, values in _read().items()}


_aliases: dict[Path, Path] = {}  # working copy -> the repository it stands for


def alias(copy_root: str | Path, project_root: str | Path) -> None:
    """A conversation's copy of a project gets that project's secrets."""
    _aliases[_key(copy_root)] = _key(project_root)


def values_for(project: str | Path) -> dict[str, str]:
    path = _key(project)
    for copy_root, project_root in _aliases.items():
        if path.is_relative_to(copy_root):
            path = project_root / path.relative_to(copy_root)
    found: dict[str, str] = {}
    # Outer folders first, so the closest project wins.
    for root, values in sorted(_read().items(), key=lambda item: len(item[0])):
        if path.is_relative_to(root):
            found.update(values)
    return found


def every_value() -> dict[str, str]:
    """Every project's secrets, to hide them anywhere. The same name in two projects keeps both values (the second one
    as «NAME (project)»): a dictionary by name alone would forget one of them and leave it in clear."""
    found: dict[str, str] = {}
    for root, values in _read().items():
        for name, value in values.items():
            key = name
            if key in found and found[key] != value:
                key = f"{name} ({Path(root).name})"
                n = 2
                while key in found and found[key] != value:
                    key, n = f"{name} ({Path(root).name} {n})", n + 1
            found[key] = value
    return found


def known_with(token: str) -> tuple[str, ...]:
    """The access key plus every project secret: what an export or a hand-off must never carry in clear."""
    return (token, *every_value().values())


def environment(project: str | Path, base: dict[str, str] | None = None) -> dict[str, str]:
    """Every engine process is started with this: the project's secrets and, in the copy of a post at work, no push."""
    return {**(os.environ if base is None else base), **values_for(project), **sealed_environment(project)}


def hide(value: Any, secrets: dict[str, str]) -> Any:
    """The same event with every secret value replaced, so it never reaches a screen or the voice."""
    if isinstance(value, str):
        for name, secret in secrets.items():
            if len(secret) >= MIN_HIDDEN_LENGTH:
                value = value.replace(secret, f"«{name}»")
        return value
    if isinstance(value, dict):
        return {k: hide(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [hide(v, secrets) for v in value]
    return value


class SplitSecretGuard:
    """Hides secrets that reach the screen split across two or more streamed pieces of text.

    `hide` works piece by piece, so «sk-li» followed by «ve-abc» passes untouched. The guard keeps back only the
    tail of the stream that could still turn into a secret (a prefix of one), so ordinary text is not delayed."""

    def __init__(self, secrets: dict[str, str]) -> None:
        self.secrets = {name: value for name, value in secrets.items() if len(value) >= MIN_HIDDEN_LENGTH}
        self._held: dict[str, str] = {}      # per speaker: text not yet released
        self._template: dict[str, dict[str, Any]] = {}

    def push(self, event: dict[str, Any]) -> list[dict[str, Any]]:
        """The events to pass on for one incoming event (a delta may come out shorter, or empty)."""
        if not self.secrets:
            return [event]
        if event.get("type") != "delta":
            return [*self.flush(), event]
        who = str(event.get("agent_role") or "")
        text = self._held.get(who, "") + str(event.get("text") or "")
        text = hide(text, self.secrets)
        keep = self._partial_tail(text)
        self._held[who] = text[len(text) - keep:] if keep else ""
        self._template[who] = event
        out = text[: len(text) - keep]
        return [{**event, "text": out}] if out else []

    def flush(self) -> list[dict[str, Any]]:
        """Whatever was kept back, once the stream moves on (the tail did not become a secret after all)."""
        released = [{**self._template[who], "text": text} for who, text in self._held.items() if text]
        self._held.clear()
        return released

    def _partial_tail(self, text: str) -> int:
        """Length of the longest end of `text` that is the beginning of some secret."""
        best = 0
        for secret in self.secrets.values():
            for size in range(min(len(secret) - 1, len(text)), best, -1):
                if secret.startswith(text[-size:]):
                    best = size
                    break
        return best
