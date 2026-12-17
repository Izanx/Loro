"""Load connectors from `<data folder>/connectors/*.py`.

A connector is code that runs inside the server with the owner's permissions: only files that nobody else
can write are loaded, and a broken one is skipped with a warning instead of stopping the server.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import re
import stat
from pathlib import Path
from typing import Any

from . import engine_manifests, i18n, legacy_imports

logger = logging.getLogger("loro-api")

FOLDER = "connectors"
_ID = re.compile(r"^[a-z][a-z0-9_-]{1,30}$")
_loaded: dict[str, Any] = {}


def _writable_by_others(path: Path) -> bool:
    """Not safe to run: someone else may write it, it belongs to another user, or it is a link to somewhere else (SVR-16)."""
    if os.name != "posix":
        return False
    info = path.lstat()
    return bool(info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)) or info.st_uid != os.getuid() or stat.S_ISLNK(info.st_mode)


def _load(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"loro_connector_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(i18n.t("it is not a Python module"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    adapter = module.ADAPTER()
    engine_id = str(adapter.engine_id)
    if not _ID.match(engine_id) or engine_manifests.is_built_in(engine_id):
        raise ValueError(i18n.t("invalid or already used id: {}", f'{engine_id!r}'))
    manifest = adapter.manifest
    if manifest.id != engine_id or not manifest.permissions:
        raise ValueError(i18n.t("the manifest does not match the connector"))
    engine_manifests.register(manifest)
    return adapter


def load(data_dir: Path) -> None:
    folder = data_dir / FOLDER
    if not folder.is_dir() or _writable_by_others(folder):
        return
    legacy_imports.install()  # connectors written before the rename import the package by its old name
    for path in sorted(folder.glob("*.py")):
        if path.name.startswith("_") or _writable_by_others(path):
            continue
        try:
            adapter = _load(path)
            adapter.data_dir = data_dir
        except Exception:  # third party code: any failure only discards that connector
            logger.warning("Could not load connector %s", path.name, exc_info=True)
            continue
        _loaded[adapter.engine_id] = adapter
        logger.info("Connector loaded: %s (%s)", adapter.engine_id, path.name)


def loaded() -> list[Any]:
    return list(_loaded.values())


def reset() -> None:
    for engine_id in _loaded:
        engine_manifests.unregister(engine_id)
    _loaded.clear()
