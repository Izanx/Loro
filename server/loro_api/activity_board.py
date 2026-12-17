"""What each conversation is doing, for the marks next to conversations and engines.

Working and waiting come from the turns themselves; here is kept what a finished turn left unseen.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

# From the one that needs the user most to the one that needs them least.
STATES = ("waiting", "running", "changes", "failed", "done")


class ActivityBoard:
    def __init__(self) -> None:
        self._left: dict[str, tuple[str, str]] = {}  # conversation -> (engine, state)

    def finished(self, conversation_id: str | None, engine: str, outcome: str, changes: bool = False) -> None:
        """A turn ended. Stopping one is the user's own doing: it leaves no mark."""
        if not conversation_id:
            return
        state = "changes" if changes else {"done": "done", "error": "failed"}.get(outcome)
        if state:
            self._left[conversation_id] = (engine, state)
        else:
            self._left.pop(conversation_id, None)

    def seen(self, conversation_id: str) -> None:
        """Looking at it clears the news; changes still waiting to be applied stay marked."""
        if self._left.get(conversation_id, ("", ""))[1] != "changes":
            self._left.pop(conversation_id, None)

    def resolved(self, conversation_id: str) -> None:
        self._left.pop(conversation_id, None)

    def items(self, working: Iterable[tuple[str | None, str, bool]]) -> list[dict[str, Any]]:
        """`working`: (conversation, engine, waiting for the user) of every turn and background task."""
        states: dict[str, dict[str, Any]] = {
            cid: {"conversation_id": cid, "engine": engine, "state": state}
            for cid, (engine, state) in self._left.items()}
        for cid, engine, waiting in working:
            key = cid or f"new:{engine}"  # a conversation without an id yet still marks its engine
            state = "waiting" if waiting else "running"
            if states.get(key, {}).get("state") != "waiting":
                states[key] = {"conversation_id": cid, "engine": engine, "state": state}
        return list(states.values())
