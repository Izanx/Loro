"""Where a cached environment lives: ~/.cache/loro-NAME or, while it does not exist, the one made before
the rename to Loro (the same rule as `cache_dir.sh`)."""

from __future__ import annotations

from pathlib import Path


def cache_dir(name: str, home: Path | None = None) -> Path:
    base = (home or Path.home()) / ".cache"
    new, old = base / f"loro-{name}", base / f"voxnode-{name}"  # compat: old name
    return old if not new.exists() and old.exists() else new


def server_python(home: Path | None = None) -> Path:
    """The Python with the server's dependencies."""
    return cache_dir("server-venv", home) / "bin" / "python"
