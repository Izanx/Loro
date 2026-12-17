"""When to suggest turning a conversation into a task (design doc §2, user-approved rule).

Suggest only — never create a task automatically. Rule: three or more turns in the conversation,
or a file edit the adapter itself confirmed (a completed edit step). `git status` changes are not
proof of authorship and don't count.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Literal

SUGGEST_AFTER_TURNS = 3
EDIT_TOOLS = {"edit_file", "write_file", "write_to_file", "replace_file_content"}

SuggestionReason = Literal["turns", "edits"]


def confirmed_edit(events: Iterable[dict[str, Any]]) -> bool:
    return any(
        ev.get("type") == "status"
        and ev.get("state") == "tool"
        and ev.get("tool_name") in EDIT_TOOLS
        and str(ev.get("step_state") or "").upper() == "DONE"
        for ev in events
    )


def task_suggestion_reason(turns: int, events: Iterable[dict[str, Any]], has_task: bool) -> SuggestionReason | None:
    if has_task:
        return None
    if confirmed_edit(events):
        return "edits"
    if turns >= SUGGEST_AFTER_TURNS:
        return "turns"
    return None
