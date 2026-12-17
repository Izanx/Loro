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
