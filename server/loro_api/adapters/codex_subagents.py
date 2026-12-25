"""Codex's subagents in the common contract (`subagents.py`), from the items Codex writes about them.

- `collab_tool_call`: the parent's own calls (`spawn_agent`, `wait`, `close_agent`…), with the threads they touch
  (`receiver_thread_ids`) and, once answered, how each one is (`agents_states`: `{thread: {status, message}}`, status
  `pending_init`, `running`, `completed`, `errored`, `interrupted`, `shutdown` or `not_found`).
- `sub_agent_activity`: a subagent started or finished (`kind`, `agent_thread_id`, `agent_path` such as `/root/turns`).

Both name a subagent by its thread id, which is its id here from start to end. `codex exec` does not say what a
subagent does inside, so its card has no last action; its report is the message its state carries when it ends.
"""

from __future__ import annotations

from typing import Any

from ..subagents import SubagentTracker

_RUNNING = {"pendinginit", "running"}
_FAILED = {"errored", "interrupted", "shutdown", "notfound", "failed"}


def _status(value: Any) -> str:
    return str(value or "").replace("_", "").replace("-", "").lower()


def _role(prompt: Any, path: Any, thread: str) -> str:
    first = next((line.strip() for line in str(prompt or "").splitlines() if line.strip()), "")
    if first:
        return first if len(first) <= 80 else first[:79].rstrip() + "…"
    return str(path or "").rstrip("/").rsplit("/", 1)[-1] or thread[:8]


def subagent_events(tracker: SubagentTracker, kind: str, item: dict[str, Any]) -> list[dict[str, Any]]:
    """The `subagent` events one Codex item brings (none for items about something else)."""
    events: list[dict[str, Any]] = []
    if item.get("type") == "sub_agent_activity":
        thread = str(item.get("agent_thread_id") or "")
        if not thread:
            return []
        events += tracker.start(thread, _role("", item.get("agent_path"), thread))
        state = _status(item.get("kind"))
        if state in ("completed", "done"):
            events += tracker.finish(thread, False)
        elif state in _FAILED:
            events += tracker.finish(thread, True)
        return events
    if item.get("type") != "collab_tool_call":
        return []
    spawning = str(item.get("tool") or "") == "spawn_agent"
    if spawning and kind == "item.completed" and item.get("status") != "failed":
        for thread in item.get("receiver_thread_ids") or []:
            events += tracker.start(str(thread), _role(item.get("prompt"), "", str(thread)))
    states = item.get("agents_states")
    for thread, state in (states.items() if isinstance(states, dict) else []):
        if not isinstance(state, dict):
            continue
        status, message = _status(state.get("status")), str(state.get("message") or "")
        if status in _RUNNING and spawning:
            events += tracker.start(str(thread), _role(item.get("prompt"), "", str(thread)))
        elif status == "completed":
            events += tracker.finish(str(thread), False, message)
        elif status in _FAILED:
            events += tracker.finish(str(thread), True, message)
    return events
