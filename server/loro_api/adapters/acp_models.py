"""The models an ACP agent offers, with the names it gives them, and how to choose one.

The agent tells them when a session starts: as a configuration option of category «model» (what the protocol
recommends) or in the older `models` field. An agent that tells nothing keeps its own model and Loro offers none.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import i18n


@dataclass
class Offer:
    models: list[dict[str, str]] = field(default_factory=list)  # {"id", "name"} as the agent gives them
    current: str = ""
    option: str = ""  # id of the configuration option; empty: the older `session/set_model`

    def has(self, model: str) -> bool:
        return any(m["id"] == model for m in self.models)

    def listed(self) -> list[dict[str, str]]:
        """Loro's list: the agent's own choice first, saying which one it is, and then every model."""
        if not self.models:
            return []
        name = next((m["name"] for m in self.models if m["id"] == self.current), self.current)
        default = i18n.t("Agent default")
        return [{"id": "default", "name": f"{default} · {name}" if name else default}, *self.models]

    def request(self, session: str, model: str) -> dict[str, Any]:
        if self.option:
            return {"method": "session/set_config_option",
                    "params": {"sessionId": session, "configId": self.option, "value": model}}
        return {"method": "session/set_model", "params": {"sessionId": session, "modelId": model}}


def _choices(rows: Any, key: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        if isinstance(row.get("options"), list):  # options may come in groups
            found.extend(_choices(row["options"], key))
        elif row.get(key):
            found.append({"id": str(row[key]), "name": str(row.get("name") or row[key])})
    return found


def offer_of(session: Any) -> Offer:
    """What the answer to `session/new`, `session/load` or `session/resume` offers."""
    session = session if isinstance(session, dict) else {}
    for option in session.get("configOptions") or []:
        if isinstance(option, dict) and option.get("id") and option.get("type", "select") == "select" \
                and (option.get("category") == "model" or (not option.get("category") and option["id"] == "model")):
            models = _choices(option.get("options"), "value")
            if models:
                return Offer(models, str(option.get("currentValue") or ""), str(option["id"]))
    older = session.get("models")
    older = older if isinstance(older, dict) else {}
    return Offer(_choices(older.get("availableModels"), "modelId"), str(older.get("currentModelId") or ""))
