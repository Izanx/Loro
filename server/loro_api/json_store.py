"""Reading a JSON file the server keeps its data in, without ever mistaking a broken file for an empty one.

A store that treats «could not read it» as «nothing there» and then saves what it changed erases everything
that was in it. A missing file is a new store; anything else unreadable is an error the caller must not write over.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class StoreUnreadable(OSError):
    """The file exists but cannot be read or is not valid JSON."""


def read_store(path: Path) -> Any | None:
    """The JSON in `path`, or None when the file does not exist. Raises StoreUnreadable for any other failure."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StoreUnreadable(f"{path.name} could not be read: {exc}") from exc
    try:
        return json.loads(text)
    except ValueError as exc:
        keep_unreadable_copy(path)
        raise StoreUnreadable(f"{path.name} is not valid JSON: {exc}") from exc


def keep_unreadable_copy(path: Path) -> None:
    """The broken bytes next to the file, once, so the owner can recover what is in them."""
    copy = path.with_name(path.name + ".unreadable")
    try:
        if not copy.exists():
            shutil.copy2(path, copy)
            logger.error("%s is not valid JSON: a copy was kept as %s", path.name, copy.name)
    except OSError:
        logger.exception("Could not keep a copy of %s", path.name)


class DictFile:
    """A small JSON object kept in a file, for stores whose loss would not stop anything: one that cannot be read right
    now counts as empty for that reading, but is never written over (what was in it would be lost)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._blocked = False

    def load(self) -> dict[str, Any]:
        self._blocked = False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except OSError:
            self._blocked = True
            logger.warning("%s could not be read now: nothing is written over it", self.path.name)
            return {}
        except ValueError:
            keep_unreadable_copy(self.path)
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, data: dict[str, Any], *, mode: int | None = None, indent: int | None = None) -> bool:
        """False when it was not written, because the last reading failed."""
        from .config import atomic_write_text

        if self._blocked:
            return False
        atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, indent=indent), mode=mode)
        return True
