"""What Loro needs to know about each engine without importing its adapter.

The four built-in engines are listed here; a connector dropped in the data folder adds itself (see `plugins.py`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EngineManifest:
    id: str
    name: str
    # Program looked up in the PATH when the owner has not written one in the settings.
    default_bin: str = ""
    # Allowed values of the permission setting; the first one is the default.
    permissions: tuple[str, ...] = ("auto",)
    summary: str = ""
    vendor: str = ""
    icon: str = "extension"


BUILT_IN = (
    EngineManifest("agy", "Antigravity", "agy", ("auto", "ask")),
    EngineManifest("codex", "Codex", "codex", ("workspace-write", "read-only", "danger-full-access")),
    EngineManifest("claude", "Claude Code", "claude", ("acceptEdits", "auto", "bypassPermissions")),
    EngineManifest("opencode", "OpenCode", "opencode", ("auto", "plan")),
)

_manifests: dict[str, EngineManifest] = {manifest.id: manifest for manifest in BUILT_IN}
# Kept up to date in place, so modules can hold on to it.
NAMES: dict[str, str] = {manifest.id: manifest.name for manifest in BUILT_IN}


def register(manifest: EngineManifest) -> None:
    _manifests[manifest.id] = manifest
    NAMES[manifest.id] = manifest.name


def unregister(engine_id: str) -> None:
    if not is_built_in(engine_id):
        _manifests.pop(engine_id, None)
        NAMES.pop(engine_id, None)


def ids() -> tuple[str, ...]:
    return tuple(_manifests)


def is_built_in(engine_id: str) -> bool:
    return any(manifest.id == engine_id for manifest in BUILT_IN)


def get(engine_id: str) -> EngineManifest:
    return _manifests[engine_id]
