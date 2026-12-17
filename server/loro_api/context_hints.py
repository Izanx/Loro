"""When to suggest compacting a conversation: it fills much of the model's memory, so each turn costs more.

Adapters report `context_tokens` (what the last request carried) and, when they know it, `context_window`.
"""

from __future__ import annotations

from typing import Any

RECOMMEND_PERCENT = 70
# Even in a very large window, resending this much on every turn is expensive.
RECOMMEND_TOKENS = 200_000
REMIND_AFTER_PERCENT = 15  # said again only when it has grown this much since
CAN_COMPACT = {"agy", "claude", "codex", "opencode"}


def window_of(model: str) -> int:
    """A prudent guess for engines that do not say how big the model's window is."""
    name = model.lower()
    if "gemini" in name:
        return 1_000_000
    return 128_000 if "gpt-oss" in name else 200_000


def measure(model: str, usage: Any) -> dict[str, int] | None:
    """How full the conversation's window is after a turn, for the meter in the clients."""
    if not isinstance(usage, dict):
        return None
    tokens = int(usage.get("context_tokens") or 0)
    if not tokens:
        return None
    window = int(usage.get("context_window") or 0) or window_of(model)
    return {"tokens": tokens, "window": window, "percent": min(100, round(tokens * 100 / window))}


def long_conversation(engine: str, model: str, usage: Any) -> dict[str, Any] | None:
    """The «long conversation» notice when the last turn passed the threshold; None while it is small."""
    gauge = measure(model, usage)
    if gauge is None or (gauge["percent"] < RECOMMEND_PERCENT and gauge["tokens"] < RECOMMEND_TOKENS):
        return None
    return {"percent": gauge["percent"], "tokens": gauge["tokens"], "can_compact": engine in CAN_COMPACT,
            "engine": engine}


class ContextHints:
    def __init__(self) -> None:
        self._told: dict[str, int] = {}  # conversation -> percent when last suggested

    def check(self, engine: str, conversation_id: str, model: str, usage: Any) -> dict[str, Any] | None:
        if not conversation_id or measure(model, usage) is None:
            return None
        hint = long_conversation(engine, model, usage)
        if hint is None:
            self._told.pop(conversation_id, None)  # compacted, or still small
            return None
        told = self._told.get(conversation_id)
        if told is not None and hint["percent"] < told + REMIND_AFTER_PERCENT:
            return None
        self._told[conversation_id] = hint["percent"]
        return hint
