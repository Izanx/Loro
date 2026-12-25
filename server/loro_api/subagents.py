"""Subagents of a turn: ONE contract for every engine (live `subagent` events, `/status`, history, `/team`).

A subagent is the helper an agent launches (Claude's `Task`/`Agent` tool, Antigravity's `invoke_subagent`,
OpenCode's `task`). Its public shape is a plain dict; a field an engine cannot know is left out:

    {"id": str,                      # stable key: the tool_use id (Claude), the child conversation id (agy)
     "role": str,                    # what it was asked to do (the description given to it)
     "type_name": str,               # kind of subagent ("general-purpose", "Explore"…), may be ""
     "done": bool,                   # finished, whether it went well or not (kept for old clients)
     "state": "running" | "done" | "failed",
     "started_at": ISO 8601 | None, "ended_at": ISO 8601 | None,
     "last_action": {"label", "detail", "tool_name"} | None,   # label already in the server language
     "tool_count": int, "tokens": int,                         # tools it used, new tokens (input+cache write+output)
     "report": str, "report_truncated": bool,                  # only once finished; clipped to REPORT_LIMIT
     "detail": str, "step_count": int}                         # old names of last_action.detail / tool_count

`SubagentTracker` keeps the live ones of a turn in `runtime["subagents"]` and their last actions in
`runtime["subagent_activity"]`, and decides when a change is worth an event (at most one every EMIT_INTERVAL
seconds per subagent; start and end always go out).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .tool_labels import describe_tool

REPORT_LIMIT = 4000
ACTIVITY_LIMIT = 60
EMIT_INTERVAL = 0.5
DETAIL_LIMIT = 220
STATES = ("running", "done", "failed")


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def clip_report(text: Any) -> tuple[str, bool]:
    text = str(text or "").strip()
    return (text, False) if len(text) <= REPORT_LIMIT else (text[:REPORT_LIMIT - 1].rstrip() + "…", True)


def action_view(tool_name: str, detail: str) -> dict[str, str]:
    """The last action of a subagent as clients draw it: label in the server's language, short detail, raw tool."""
    label, _icon = describe_tool(tool_name)
    return {"label": label, "detail": str(detail or "")[:DETAIL_LIMIT], "tool_name": tool_name}


def new_subagent(sub_id: str, role: str, type_name: str = "", started_at: str | None = None) -> dict[str, Any]:
    sub: dict[str, Any] = {
        "id": sub_id, "role": role or "Subagente", "type_name": type_name, "done": False, "state": "running",
        "started_at": started_at or now_iso(), "ended_at": None, "last_action": None, "tool_count": 0, "tokens": 0,
    }
    return refresh_compat(sub)


def refresh_compat(sub: dict[str, Any]) -> dict[str, Any]:
    """Keep the old fields (`done`, `detail`, `step_count`) in step with the new ones."""
    last = sub.get("last_action") or {}
    sub["done"] = sub.get("state", "running") != "running"
    sub["detail"] = str(last.get("detail") or last.get("label") or "")
    if "tool_count" in sub:
        sub["step_count"] = int(sub["tool_count"] or 0)
    return sub


def finish(sub: dict[str, Any], failed: bool, report: str = "", ended_at: str | None = None) -> dict[str, Any]:
    sub["state"] = "failed" if failed else "done"
    sub["ended_at"] = sub.get("ended_at") or ended_at or now_iso()
    text, clipped = clip_report(report)
    if text:
        sub["report"], sub["report_truncated"] = text, clipped
        if not clipped:
            sub.pop("report_truncated")
    return refresh_compat(sub)


def normalise_legacy(sub: dict[str, Any], *, failed: bool = False) -> dict[str, Any]:
    """Bring a subagent of an engine that only knew `role`, `type_name`, `done` (and `detail`, `step_count`) to the
    contract, in place: state, times (first seen, finished now) and `last_action` from what it had. Its own
    `detail` and `step_count` are left as they are."""
    sub.setdefault("started_at", now_iso())
    sub.setdefault("ended_at", None)
    if sub.get("done"):
        sub["state"] = "failed" if failed or sub.get("state") == "failed" else "done"
        sub["ended_at"] = sub["ended_at"] or now_iso()
    else:
        sub["state"] = "running"
        sub["ended_at"] = None
    if sub.get("step_count") is not None:
        sub["tool_count"] = int(sub.get("step_count") or 0)
    detail = str(sub.get("detail") or "")
    if detail and not sub["done"]:
        sub["last_action"] = {"label": detail[:DETAIL_LIMIT], "detail": "", "tool_name": ""}
    sub.setdefault("last_action", None)
    return sub


class SubagentTracker:
    """Live state of the subagents of one turn. Methods return the `subagent` events to send (possibly none)."""

    def __init__(self, runtime: dict[str, Any], *, interval: float = EMIT_INTERVAL,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.runtime = runtime
        self.interval = interval
        self.clock = clock
        self._subs: dict[str, dict[str, Any]] = {}
        self._messages: dict[str, dict[str, int]] = {}  # subagent -> message id -> new tokens (one per API response)
        self._text: dict[str, str] = {}  # the last thing each one said: its report if nothing better comes
        self._sent: dict[str, float] = {}
        self._dirty: set[str] = set()
        runtime["subagent_activity"] = {}

    @property
    def activity(self) -> dict[str, list[dict[str, Any]]]:
        activity: dict[str, list[dict[str, Any]]] = self.runtime["subagent_activity"]
        return activity

    def knows(self, sub_id: str) -> bool:
        return sub_id in self._subs

    def running(self) -> int:
        """How many subagents of the turn are still working."""
        return sum(1 for sub in self._subs.values() if sub["state"] == "running")

    def running_roles(self) -> list[str]:
        """What each subagent still working was asked to do, in launch order."""
        return [str(sub["role"]) for sub in self._subs.values() if sub["state"] == "running"]

    def _event(self, sub_id: str) -> dict[str, Any]:
        self._sent[sub_id] = self.clock()
        self._dirty.discard(sub_id)
        return {"type": "subagent", **self._subs[sub_id]}

    def _changed(self, sub_id: str) -> list[dict[str, Any]]:
        """An event now if this one has not spoken for a while; otherwise it waits for `due()`."""
        if self.clock() - self._sent.get(sub_id, -1e9) >= self.interval:
            return [self._event(sub_id)]
        self._dirty.add(sub_id)
        return []

    def start(self, sub_id: str, role: str, type_name: str = "") -> list[dict[str, Any]]:
        if sub_id in self._subs:
            return []
        sub = new_subagent(sub_id, role, type_name)
        self._subs[sub_id] = sub
        self.runtime["subagents"] = [*self.runtime.get("subagents", []), sub]
        self.activity[sub_id] = []
        return [self._event(sub_id)]

    def action(self, sub_id: str, tool_name: str, detail: str, tool_use_id: str = "") -> list[dict[str, Any]]:
        sub = self._subs.get(sub_id)
        if sub is None or sub["state"] != "running":
            return []
        sub["tool_count"] += 1
        sub["last_action"] = action_view(tool_name, detail)
        refresh_compat(sub)
        log = self.activity[sub_id]
        log.append({"kind": "tool", **sub["last_action"], "id": tool_use_id, "state": "running", "at": now_iso()})
        del log[:-ACTIVITY_LIMIT]
        return self._changed(sub_id)

    def action_done(self, sub_id: str, tool_use_id: str, failed: bool) -> None:
        """A tool of the subagent returned: its line in the activity log shows how it ended (no event: not news)."""
        for line in reversed(self.activity.get(sub_id, [])):
            if line.get("id") == tool_use_id and line.get("state") == "running":
                line["state"] = "failed" if failed else "done"
                break

    def usage(self, sub_id: str, message_id: str, new_tokens: int) -> list[dict[str, Any]]:
        sub = self._subs.get(sub_id)
        if sub is None or not new_tokens:
            return []
        seen = self._messages.setdefault(sub_id, {})
        seen[message_id] = max(seen.get(message_id, 0), new_tokens)
        total = sum(seen.values())
        if total == sub["tokens"]:
            return []
        sub["tokens"] = total
        return self._changed(sub_id)

    def said(self, sub_id: str, text: str) -> None:
        if sub_id in self._subs and text.strip():
            self._text[sub_id] = text.strip()

    def finish(self, sub_id: str, failed: bool, report: str = "", fallback: str = "") -> list[dict[str, Any]]:
        """It ended. Its report is, in this order: the one given, the last thing it said, the fallback."""
        sub = self._subs.get(sub_id)
        if sub is None or sub["state"] != "running":
            return []
        finish(sub, failed, report or self._text.get(sub_id, "") or fallback)
        for line in self.activity.get(sub_id, []):
            if line.get("state") == "running":
                line["state"] = "failed" if failed else "done"
        return [self._event(sub_id)]

    def due(self) -> list[dict[str, Any]]:
        """Events held back by the rate limit whose time has come."""
        now = self.clock()
        return [self._event(i) for i in sorted(self._dirty) if now - self._sent.get(i, -1e9) >= self.interval]

    def close(self, failed: bool) -> list[dict[str, Any]]:
        """The turn ended: what still runs ends with it (failed if it was cut), and held-back changes go out."""
        events = [event for sub_id, sub in self._subs.items() if sub["state"] == "running"
                  for event in self.finish(sub_id, failed)]
        return events + [self._event(i) for i in sorted(self._dirty)]
