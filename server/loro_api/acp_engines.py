"""Engines without an adapter of their own, through ACP (Agent Client Protocol) (block 12).

Claude Code, Codex, Antigravity and OpenCode keep their direct adapters. For the rest, Loro carries a fixed list taken
from the official ACP registry (https://agentclientprotocol.com/registry, snapshot below): the program each agent
installs and the arguments that start it in ACP mode. The owner adds one from the settings once it is installed;
Loro never downloads or installs an agent, and never runs a command a client sends (only the ones of this list, with
the program the owner may point at in the engine's settings).
"""

from __future__ import annotations

import json
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import engine_manifests
from .adapters.acp import AcpAgentAdapter, EngineManifest
from .config import atomic_write_text

REGISTRY_SNAPSHOT = "2026-12-22"
REGISTRY_URL = "https://agentclientprotocol.com/registry"


@dataclass(frozen=True)
class AcpAgent:
    id: str
    name: str
    bin: str  # the program the agent installs
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    site: str = ""
    vendor: str = ""


CATALOG: tuple[AcpAgent, ...] = (
    AcpAgent("gemini", "Gemini CLI", "gemini", ("--acp",), site="https://geminicli.com", vendor="Google"),
    AcpAgent("qwen-code", "Qwen Code", "qwen", ("--acp",), site="https://qwenlm.github.io/qwen-code-docs/", vendor="Alibaba"),
    AcpAgent("copilot", "GitHub Copilot CLI", "copilot", ("--acp",), site="https://github.com/features/copilot/cli/",
             vendor="GitHub"),
    AcpAgent("kiro", "Kiro CLI", "kiro-cli", ("acp",), site="https://kiro.dev/docs/cli/acp/", vendor="AWS"),
    AcpAgent("goose", "goose", "goose", ("acp",), site="https://block.github.io/goose/", vendor="Block"),
    AcpAgent("cursor", "Cursor CLI", "cursor-agent", ("acp",), site="https://cursor.com/docs/cli/acp", vendor="Cursor"),
    AcpAgent("cline", "Cline", "cline", ("--acp",), site="https://cline.bot/cli", vendor="Cline"),
    AcpAgent("kilo", "Kilo", "kilo", ("acp",), site="https://kilo.ai/", vendor="Kilo"),
    AcpAgent("auggie", "Auggie CLI", "auggie", ("--acp",), {"AUGMENT_DISABLE_AUTO_UPDATE": "1"},
             site="https://www.augmentcode.com/", vendor="Augment"),
    AcpAgent("mistral-vibe", "Mistral Vibe", "vibe-acp", (), site="https://mistral.ai/products/vibe", vendor="Mistral"),
    AcpAgent("devin", "Devin CLI", "devin", ("acp",), site="https://docs.devin.ai/cli", vendor="Cognition"),
    AcpAgent("qoder", "Qoder CLI", "qodercli", ("--acp",), site="https://qoder.com", vendor="Qoder"),
    AcpAgent("kimi", "Kimi CLI", "kimi", ("acp",), site="https://moonshotai.github.io/kimi-cli/", vendor="Moonshot"),
)
BY_ID = {agent.id: agent for agent in CATALOG}


def adapter_for(agent: AcpAgent, data_dir: Path) -> AcpAgentAdapter:
    """A connector for `agent`, as if it had been written by hand (docs/conectores/ejemplo_acp.py)."""

    class CatalogAcpAgent(AcpAgentAdapter):
        # "ask" first: every sensitive action the agent asks about waits for the owner.
        manifest = EngineManifest(agent.id, agent.name, default_bin=agent.bin, permissions=("ask", "auto"),
                                  summary="ACP", vendor=agent.vendor)

        def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
            return [binary, *agent.args]

        def extra_environment(self, ask: bool) -> dict[str, str]:
            return dict(agent.env)

    adapter = CatalogAcpAgent()
    adapter.data_dir = data_dir
    return adapter


class AcpEngines:
    """`<data dir>/acp-engines.json`: the ids of the catalogue the owner added."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.path = data_dir / "acp-engines.json"
        self._lock = threading.Lock()

    def added(self) -> list[str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        ids = data.get("added") if isinstance(data, dict) else None
        return [str(i) for i in ids if str(i) in BY_ID] if isinstance(ids, list) else []

    def _write(self, ids: list[str]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, json.dumps({"added": ids}), mode=0o600)

    def add(self, agent_id: str) -> AcpAgentAdapter:
        """Raises ValueError when the id is not in the catalogue or another engine already uses it."""
        agent = BY_ID.get(agent_id)
        if agent is None:
            raise ValueError("That agent is not in the list.")
        if engine_manifests.is_built_in(agent_id):
            raise ValueError("Another engine already uses that name.")
        with self._lock:
            ids = self.added()
            if agent_id not in ids:
                self._write([*ids, agent_id])
        engine_manifests.register(adapter_for(agent, self.data_dir).manifest)
        return adapter_for(agent, self.data_dir)

    def remove(self, agent_id: str) -> bool:
        with self._lock:
            ids = self.added()
            if agent_id not in ids:
                return False
            self._write([i for i in ids if i != agent_id])
        engine_manifests.unregister(agent_id)
        return True

    def adapters(self, taken: set[str]) -> list[AcpAgentAdapter]:
        """The adapters of what was added, leaving out an id a connector of the owner already took."""
        found = []
        for agent_id in self.added():
            if agent_id in taken:
                continue
            adapter = adapter_for(BY_ID[agent_id], self.data_dir)
            engine_manifests.register(adapter.manifest)
            found.append(adapter)
        return found

    def catalog(self, taken: set[str], binary: Any = shutil.which) -> list[dict[str, Any]]:
        """Every agent of the list: whether its program is installed, whether it is added, and what starts it."""
        added = set(self.added())
        return [{"id": a.id, "name": a.name, "vendor": a.vendor, "site": a.site, "bin": a.bin,
                 "command": " ".join([a.bin, *a.args]), "installed": bool(binary(a.bin)),
                 "added": a.id in added, "taken": a.id in taken and a.id not in added} for a in CATALOG]
