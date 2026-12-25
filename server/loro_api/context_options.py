"""What Loro adds to an agent's turn, and how the user trims it (general, per profile, per conversation).

Every layer is a partial dict; the last layer that names a key wins. With nothing set, everything is sent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

KNOWLEDGE_LEVELS = ("all", "memories", "titles", "none")  # memories and skills / only memories / only titles / nothing
TOOL_LEVELS = ("all", "read", "none")  # every Loro tool / only the ones that read / no MCP tools
# What the "read" level takes away: tools that write, run commands or hand over files.
WRITING_TOOLS = (
    "loro_propose_memory", "loro_propose_skill", "loro_propose_orchestrator_profile",
    "loro_send_file", "loro_git", "loro_project_action", "loro_save_state",
)


@dataclass(frozen=True)
class ContextOptions:
    knowledge: str = "all"
    tools: str = "all"
    title: bool = True  # ask for a name on a new conversation
    proposals: bool = True  # let the agent propose memories and skills
    progress: bool = True  # ask for a short line of progress every few steps on long tasks

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def clean_override(raw: Any) -> dict[str, Any]:
    """Only valid keys with valid values; anything else is dropped instead of stored."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    if raw.get("knowledge") in KNOWLEDGE_LEVELS:
        out["knowledge"] = raw["knowledge"]
    if raw.get("tools") in TOOL_LEVELS:
        out["tools"] = raw["tools"]
    for key in ("title", "proposals", "progress"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    return out


def resolve(*layers: Any) -> ContextOptions:
    merged: dict[str, Any] = {}
    for layer in layers:
        merged.update(clean_override(layer))
    return ContextOptions(**merged)
