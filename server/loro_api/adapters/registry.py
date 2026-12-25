"""Registry for pluggable AI agent CLI adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import plugins
from ..config import ServerConfig
from . import acp, cli  # noqa: F401 - imported so the packaged app carries the base classes of connectors
from .agy import AgyAdapter
from .base import AgentAdapter
from .claude import ClaudeAdapter
from .codex import CodexAdapter
from .opencode import OpenCodeAdapter


class AdapterRegistry:
    """Keep adapter instances scoped to a Loro server data directory."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.codex = CodexAdapter(data_dir)
        self.claude = ClaudeAdapter(data_dir)
        self.opencode = OpenCodeAdapter(data_dir)
        self._adapters: dict[str, AgentAdapter] = {
            "agy": AgyAdapter(),
            self.codex.engine_id: self.codex,
            self.claude.engine_id: self.claude,
            self.opencode.engine_id: self.opencode,
        }

    def register_adapter(self, adapter: AgentAdapter) -> None:
        self._adapters[adapter.engine_id] = adapter

    def unregister_adapter(self, engine_id: str) -> None:
        """Only for engines added at run time (ACP from the catalogue): the built-in ones always stay."""
        if engine_id not in ("agy", "codex", "claude", "opencode"):
            self._adapters.pop(engine_id, None)

    def get_adapter(self, engine_id: str | None = None) -> AgentAdapter:
        key = (engine_id or "agy").strip().lower()
        return self._adapters.get(key) or self._adapters["agy"]

    def list_adapters(self) -> list[AgentAdapter]:
        return list(self._adapters.values())

    def list_engines_info(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for adapter in self.list_adapters():
            items.append(
                {
                    "id": adapter.engine_id,
                    "name": adapter.display_name,
                    "available": adapter.is_available(cfg),
                    "capabilities": {
                        "streaming": adapter.capabilities.supports_streaming,
                        "conversations": adapter.capabilities.supports_conversations,
                        "models": adapter.capabilities.supports_models,
                        "quotas": adapter.capabilities.supports_quotas,
                        "subagents": adapter.capabilities.supports_subagents,
                        "artifacts": adapter.capabilities.supports_artifacts,
                        "diff_revert": adapter.capabilities.supports_diff_revert,
                        "interactive_permissions": adapter.capabilities.supports_interactive_permissions,
                    },
                }
            )
        return items


_default_registry = AdapterRegistry()
get_adapter = _default_registry.get_adapter
list_adapters = _default_registry.list_adapters
list_engines_info = _default_registry.list_engines_info
register_adapter = _default_registry.register_adapter


def create_registry(data_dir: Path) -> AdapterRegistry:
    """Reuse registered extensions and bind the built-in Codex/Claude/OpenCode adapters to this server."""
    registry = AdapterRegistry(data_dir)
    for connector in plugins.loaded():
        registry.register_adapter(connector)
    for adapter in _default_registry.list_adapters():
        if adapter not in (
            _default_registry.codex,
            _default_registry.claude,
            _default_registry.opencode,
        ):
            registry.register_adapter(adapter)
    return registry
