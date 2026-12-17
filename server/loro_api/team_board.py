"""What each executor of an orchestration working in the background is doing right now (64).

Kept in memory only, fed by the same events that go to the audit log: when the work ends, its report is what stays.
Texts are built when they are read, so each client gets them in its own language.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from . import i18n
from .delegation_title import title_of
from .tool_labels import describe_tool

TITLE_LIMIT = 80
# A new tool step is told to the clients at most this often; a task that starts, ends or waits, at once.
STEP_ANNOUNCE_SECONDS = 2.0
# CAP-27: a task that has given no sign (no step, text or progress note) for this long is shown as quiet, with the
# offer to stop it. 10 minutes, decided by the owner on 2026-12-10.
STALL_SECONDS = 600
# Clients count the quiet time from `last_signal_at`; while signs keep coming it is told again this often, so a
# client never sees as quiet a task that is busy (signs within a step are not announced on their own).
SIGNAL_ANNOUNCE_SECONDS = 60.0
# ORQ-VISTA: the progress notes each orchestration's executors sent, oldest dropped first (memory only).
NOTES_KEPT = 200
# C-61/C-65: what each executor said and did while it works (its live «Activity»), newest kept; texts clipped.
ACTIVITY_KEPT = 120
ACTIVITY_TEXT_LIMIT = 4000
# C-61: «Right now» of a task lists its last few actions under the current one.
RECENT_SHOWN = 5
# C-65: the live view carries this many of a task's last actions (the task card's «Activity»).
ACTIVITY_SHOWN = 40
ACTIVITY_SHOWN_TEXT = 1500


def _now() -> datetime:
    return datetime.now(UTC)


def _title(instruction: str, explicit: str = "") -> str:
    """ORQ-VISTA-2: the title the principal gave the task, or one deduced from its instruction."""
    return title_of(instruction, explicit, TITLE_LIMIT)


def _short_detail(detail: str) -> str:
    """A tool's detail for one line: the file name of a path, else the start of a command or query."""
    detail = " ".join(str(detail or "").split())
    if not detail:
        return ""
    if "/" in detail and " " not in detail:
        detail = detail.rstrip("/").rsplit("/", 1)[-1] or detail
    return detail if len(detail) <= 80 else detail[:79].rstrip() + "…"


def _last_line(text: str, limit: int = 140) -> str:
    """The last thing an agent said, in one short line."""
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    line = lines[-1] if lines else ""
    return line if len(line) <= limit else "…" + line[-(limit - 1):].lstrip()


def describe_action(item: dict[str, Any], text_limit: int = 140) -> dict[str, Any]:
    """C-61/C-65: one action of an executor for the clients, worded in the request's language.

    `{"kind": "tool", "label", "icon", "detail", "state": "running" | "done" | "failed", "at"}` or
    `{"kind": "text", "text", "at"}`."""
    if item.get("kind") == "text":
        text = str(item.get("text") or "").strip()
        if len(text) > text_limit:
            text = "…" + text[-(text_limit - 1):].lstrip()
        return {"kind": "text", "text": text, "at": item.get("at")}
    label, glyph = describe_tool(str(item.get("tool") or ""))
    return {"kind": "tool", "label": label, "icon": glyph, "detail": str(item.get("detail") or ""),
            "state": str(item.get("state") or "running"), "at": item.get("at"),
            "attempt": item.get("attempt", 0), "index": item.get("index")}


def action_line(item: dict[str, Any]) -> str:
    """«Editing orchestrator-live.js», «Running: npm test» or the last line it said: the step of «Right now»."""
    if item.get("kind") == "text":
        return _last_line(str(item.get("text") or ""))
    label = describe_tool(str(item.get("tool") or ""))[0]
    detail = _short_detail(str(item.get("detail") or ""))
    return f"{label} {detail}" if detail and detail != item.get("tool") else label


CHILDREN_LIMIT = 20


def children(messages: list[dict[str, Any]], running: bool, team: list[dict[str, Any]],
             limit: int = CHILDREN_LIMIT) -> list[dict[str, Any]]:
    """The tasks of an orchestration as children of its row in the conversation list (CAP-2), newest first.

    `messages` are its delegations and reports in order (`OrchestrationStore.delegation_messages`); `team`, the
    board's rows, which say which ones wait for a permission. A task without a report is running while the
    orchestration works, else it was stopped. The last report of a task decides how it ended (a failed attempt
    may be followed by another engine's)."""
    found: dict[str, dict[str, Any]] = {}
    for m in messages:
        meta = m.get("meta") or {}
        did = str(meta.get("delegation_id") or "")
        if not did:
            continue  # a task that was never started
        child = found.setdefault(did, {
            "delegation_id": did, "executor_id": str(meta.get("executor_id") or ""),
            "engine": str(meta.get("engine") or ""), "title": "", "started_at": m["created_at"], "ended_at": None,
            "state": "running", "review": False, "files": 0,
        })
        if m["role"] == "delegation":
            child["title"] = _title(str(m.get("text") or ""), str(meta.get("title") or ""))
            child["queued_after"] = str(meta.get("queued_after") or "")
            continue
        child["engine"] = str(meta.get("engine") or child["engine"])
        child["ended_at"] = m["created_at"]
        child["review"] = bool(meta.get("review"))
        child["files"] = len(meta.get("files") or [])
        status = str(meta.get("status") or "")
        child["state"] = "failed" if meta.get("failed") else status if status in (
            "done", "done_with_problems", "not_done") else "done"
    waiting = {str(row.get("delegation_id")) for row in team if row.get("waiting")}
    pending = {str(row.get("delegation_id")) for row in team if row.get("pending")}
    failures = {str(row.get("delegation_id")): row for row in team if row.get("failed")}
    for child in found.values():
        after = found.get(child.pop("queued_after", ""))
        if child["ended_at"] is None:
            # Waiting for an earlier task of its executor (or for others, 74): queued, not working yet.
            queued = child["delegation_id"] in pending or (after is not None and after["ended_at"] is None)
            child["state"] = ("waiting" if child["delegation_id"] in waiting else "queued" if queued else "running") \
                if running else "stopped"
            if failure := failures.get(child["delegation_id"]):
                child.update(state="failed", ended_at=failure["last_signal_at"])
    return list(reversed(list(found.values())))[:limit]


class TeamBoard:
    """`event` is the socket event it announces with: «team» for the background board (64); the board that
    follows the tasks of a turn in the foreground (ORQ-VISTA) uses «orchestration_live». `keep_notes` keeps the
    history of progress notes (only one board needs to)."""

    def __init__(self, announce: Callable[[dict[str, Any]], None] | None = None, *, event: str = "team",
                 keep_notes: bool = True) -> None:
        self._teams: dict[str, dict[str, dict[str, Any]]] = {}  # orchestration -> delegation -> entry
        self._announce = announce
        self._event = event
        self._keep_notes = keep_notes
        self._notes: dict[str, deque[dict[str, Any]]] = {}
        self._principal_steps: dict[str, dict[str, str]] = {}
        self._told: dict[str, float] = {}
        self._later: dict[str, asyncio.TimerHandle] = {}

    def _tell(self, oid: str, minor: bool = False) -> None:
        """Every connected client hears the new rows (the `team` event); a step change only now and then.

        C-61: a minor change inside the window is not lost: it is told once the window ends (one announcement
        per STEP_ANNOUNCE_SECONDS at most), so the step on screen is always the last one."""
        if self._announce is None:
            return
        now = time.monotonic()
        wait = STEP_ANNOUNCE_SECONDS - (now - self._told.get(oid, 0.0))
        if minor and wait > 0:
            self._tell_later(oid, wait)
            return
        handle = self._later.pop(oid, None)
        if handle is not None:
            handle.cancel()
        self._told[oid] = now
        self._announce({"type": self._event, "orchestration_id": oid, "team": self.team(oid)})

    def _tell_later(self, oid: str, wait: float) -> None:
        if oid in self._later:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # no loop (a plain test): the next change tells it
            return
        self._later[oid] = loop.call_later(wait, self._flush, oid)

    def _flush(self, oid: str) -> None:
        self._later.pop(oid, None)
        self._tell(oid)

    def _find(self, oid: str, ev: dict[str, Any]) -> dict[str, Any] | None:
        """Match an event by delegation id, or use the legacy fields when they identify a single task."""
        team = self._teams.get(oid, {})
        did = str(ev.get("delegation_id") or "")
        if did:
            return team.get(did)
        executor = str(ev.get("executor_id") or "")
        matches = [row for row in team.values() if not executor or row["executor_id"] == executor]
        return matches[0] if len(matches) == 1 else None

    def apply(self, oid: str, ev: dict[str, Any]) -> bool:
        """Update the board with an event of the orchestration's background work; True when it changed."""
        kind = ev.get("type")
        if kind == "delegation_waiting":
            # 74: a task that waits for others of its turn; it becomes a working row when it starts.
            did = str(ev.get("delegation_id") or "")
            if not did:
                return False
            self._teams.setdefault(oid, {})[did] = {
                "delegation_id": did, "executor_id": "", "engine": "", "model": "",
                "title": _title(str(ev.get("instruction") or ""), str(ev.get("title") or "")), "started_at": _now().isoformat(timespec="seconds"),
                "tool": "", "progress": "", "waiting": False, "permission": None, "pending": True,
                "after": [str(t) for t in ev.get("after_titles") or []], "_signal_told": time.monotonic(),
            }
            self._signal(self._teams[oid][did])
            self._tell(oid)
            return True
        if kind == "delegation_not_started":
            if self._teams.get(oid, {}).pop(str(ev.get("delegation_id") or ""), None) is None:
                return False
            self._tell(oid)
            return True
        if kind == "delegation":
            did = str(ev.get("delegation_id") or "")
            if not did:
                return False
            team = self._teams.setdefault(oid, {})
            row: dict[str, Any] = {
                "delegation_id": did, "executor_id": str(ev.get("executor_id") or ""),
                "attempt": ev.get("attempt", 0),
                "engine": str(ev.get("engine") or ""), "model": str(ev.get("model") or ""),
                "title": _title(str(ev.get("instruction") or ""), str(ev.get("title") or "")),
                "started_at": _now().isoformat(timespec="seconds"),
                "tool": "", "progress": "", "waiting": False, "permission": None, "_signal_told": time.monotonic(),
            }
            if ev.get("queued_after"):
                # C-36: its executor is busy with an earlier task of the turn; it waits until `delegation_started`.
                earlier = team.get(str(ev["queued_after"]))
                row.update(pending=True, after=[earlier["title"]] if earlier else [])
            team[did] = row
            self._signal(row)
            self._tell(oid)
            return True
        if kind == "delegation_started":
            queued = self._teams.get(oid, {}).get(str(ev.get("delegation_id") or ""))
            if queued is None or not queued.pop("pending", False):
                return False
            queued.pop("after", None)
            queued["started_at"] = _now().isoformat(timespec="seconds")
            self._signal(queued)
            self._tell(oid)
            return True
        if kind == "report":
            did = str(ev.get("delegation_id") or "")
            if self._teams.get(oid, {}).pop(did, None) is None:
                return False
            self._tell(oid)
            return True
        if kind == "executor_error" and (ev.get("stopped_by_owner") or ev.get("error_kind") == "budget"):
            # C-77: the owner stopped it or its quota cap cut it: no substitute follows, so it is not working any
            # more, even if its report waits for the rest of the batch.
            entry = self._find(oid, ev)
            if entry is None or self._teams.get(oid, {}).pop(str(entry["delegation_id"]), None) is None:
                return False
            self._tell(oid)
            return True
        if kind == "executor_finished" or (kind == "executor_error" and ev.get("terminal")):
            # Its report waits for the rest of the batch. Keep the row without treating the engine as active.
            entry = self._find(oid, ev)
            if entry is None or entry.get("finished"):
                return False
            entry.update(finished=True, waiting=False, permission=None)
            if kind == "executor_error":
                entry["failed"] = True
            self._signal(entry)
            self._tell(oid)
            return True
        if ev.get("agent_role") != "executor" and kind not in ("permission_request", "permission_resolved"):
            return False
        entry = self._find(oid, ev)
        if entry is None:
            return False
        quiet = self._quiet(entry)
        before = dict(entry)
        self._signal(entry)
        acted = self._record(entry, ev)
        if kind == "status" and ev.get("state") == "tool" and ev.get("tool_name"):
            entry["tool"] = str(ev["tool_name"])
            entry["tool_detail"] = str(ev.get("detail") or "")
        elif kind == "permission_request":
            entry["waiting"] = True
            if ev.get("agent_role") == "executor":  # 72: what it asks, for the card the owner answers
                entry["permission"] = {key: str(ev.get(key) or "") for key in (
                    "request_id", "title", "detail", "tool_name", "executor_engine")}
        elif kind in ("permission_resolved", "executor_error"):
            entry["waiting"] = False
            entry["permission"] = None
        elif kind == "substitution" and ev.get("to"):
            entry["engine"], entry["model"] = str(ev["to"]), str(ev.get("model") or "")
            entry["executor_id"] = str(ev.get("executor_id") or entry["executor_id"])
            entry["attempt"] = ev.get("attempt", 0)
            entry["waiting"] = False
            entry["permission"] = None
        if self._same(entry, before) and not acted:
            return self._signal_told(oid, entry, quiet)
        self._tell(oid, minor=entry["waiting"] == before["waiting"] and entry["engine"] == before["engine"]
                   and entry["executor_id"] == before["executor_id"] and not quiet)
        return True

    @staticmethod
    def _record(entry: dict[str, Any], ev: dict[str, Any]) -> bool:
        """C-61/C-65: keep what the executor says (its text, joined) and does (each tool, with its detail and
        state); True when the record changed."""
        log: deque[dict[str, Any]] = entry.setdefault("_activity", deque(maxlen=ACTIVITY_KEPT))
        at = _now().isoformat(timespec="seconds")
        kind = ev.get("type")
        attempt = ev.get("attempt", 0)
        if kind == "delta" and ev.get("text"):
            last = log[-1] if log else None
            if last is not None and last["kind"] == "text" and last.get("attempt", 0) == attempt:
                last["text"] = (last["text"] + str(ev["text"]))[-ACTIVITY_TEXT_LIMIT:]
            else:
                log.append({"kind": "text", "text": str(ev["text"])[-ACTIVITY_TEXT_LIMIT:], "at": at,
                            "attempt": attempt})
            return True
        if kind == "status" and ev.get("state") == "tool" and ev.get("tool_name"):
            state = {"DONE": "done", "FAILED": "failed"}.get(str(ev.get("step_state") or "").upper(), "running")
            index = ev.get("step_index")
            same = next((item for item in reversed(log) if item["kind"] == "tool" and index is not None
                         and item.get("attempt", 0) == attempt and item.get("index") == index), None)
            if same is not None:
                same["state"] = state
                same["detail"] = str(ev.get("detail") or same["detail"])
                return True
            log.append({"kind": "tool", "tool": str(ev["tool_name"]), "detail": str(ev.get("detail") or ""),
                        "state": state, "index": index, "at": at, "attempt": attempt})
            return True
        return False

    @staticmethod
    def _signal(entry: dict[str, Any]) -> None:
        entry["last_signal_at"] = _now().isoformat(timespec="seconds")

    @staticmethod
    def _same(entry: dict[str, Any], before: dict[str, Any]) -> bool:
        """Equal but for the time of the last sign."""
        return {k: v for k, v in entry.items() if k != "last_signal_at"} == {
            k: v for k, v in before.items() if k != "last_signal_at"}

    @staticmethod
    def _quiet_seconds(entry: dict[str, Any], now: datetime | None = None) -> float:
        since = datetime.fromisoformat(str(entry.get("last_signal_at") or entry["started_at"]))
        return max(0.0, ((now or _now()) - since).total_seconds())

    def _quiet(self, entry: dict[str, Any], now: datetime | None = None) -> bool:
        """It gave no sign for STALL_SECONDS (a task waiting for a permission waits for the user, not quiet)."""
        return not entry["waiting"] and not entry.get("pending") and self._quiet_seconds(entry, now) >= STALL_SECONDS

    def _signal_told(self, oid: str, entry: dict[str, Any], was_quiet: bool) -> bool:
        """A sign that changed nothing shown: told when the task was quiet, else at most every SIGNAL_ANNOUNCE_SECONDS."""
        now = time.monotonic()
        if not was_quiet and now - float(entry.get("_signal_told", 0.0)) < SIGNAL_ANNOUNCE_SECONDS:
            return False
        entry["_signal_told"] = now
        self._tell(oid)
        return True

    def progress(self, oid: str, delegation_id: str, text: str) -> bool:
        """A note the executor sent with loro_report_progress (kept in the notes history either way)."""
        if self._keep_notes and text.strip():
            self._notes.setdefault(oid, deque(maxlen=NOTES_KEPT)).append(
                {"delegation_id": delegation_id, "text": text.strip(), "at": _now().isoformat(timespec="seconds")})
        entry = self._teams.get(oid, {}).get(delegation_id)
        if entry is None:
            return False
        quiet = self._quiet(entry)
        self._signal(entry)
        if entry["progress"] == text:
            return self._signal_told(oid, entry, quiet)
        entry["progress"] = text
        self._tell(oid)
        return True

    def notes(self, oid: str) -> list[dict[str, Any]]:
        """The progress notes of the orchestration's executors, oldest first: `{delegation_id, text, at}`."""
        return [dict(note) for note in self._notes.get(oid, ())]

    def principal_step(self, oid: str, tool: str | None = None, detail: str = "") -> str:
        """The principal's current tool, as a short line («Reading orchestrator.js»); `tool` sets it ("" clears
        it). C-61: a change is told to the clients (at most every STEP_ANNOUNCE_SECONDS)."""
        if tool is not None:
            before = self._principal_steps.get(oid)
            if tool:
                self._principal_steps[oid] = {"kind": "tool", "tool": tool, "detail": detail}
            else:
                self._principal_steps.pop(oid, None)
            if self._principal_steps.get(oid) != before:
                self._tell(oid, minor=True)
        current = self._principal_steps.get(oid)
        return action_line(current) if current else ""

    def drop(self, oid: str, delegation_ids: set[str] | None = None) -> None:
        """Forget tasks whose background work ended (all of the orchestration's when None)."""
        team = self._teams.get(oid, {})
        gone = [did for did in (list(team) if delegation_ids is None else delegation_ids) if team.pop(did, None)]
        if not team:
            self._teams.pop(oid, None)
        if gone:
            self._tell(oid)

    def team(self, oid: str, now: datetime | None = None, *, activity: bool = False) -> list[dict[str, Any]]:
        """The rows for the clients, oldest first, with the step in the language of the request.

        `stalled` is true when the row is read; clients keep it live with `last_signal_at` and `stall_seconds`.
        C-61: `step` is the real step (the last tool with its file or command, or the last thing it said) and
        `recent` its last actions before it, newest first; C-65: `activity` (only when asked, for the live view)
        what it said and did, oldest first."""
        rows = []
        for entry in sorted(self._teams.get(oid, {}).values(), key=lambda e: e["started_at"]):
            log = list(entry.get("_activity") or ())
            step = action_line(log[-1]) if log else describe_tool(entry["tool"])[0] if entry["tool"] else ""
            row = {k: v for k, v in entry.items() if k not in ("tool", "tool_detail") and not k.startswith("_")} | {
                "step": step, "stall_seconds": 0 if entry.get("finished") else STALL_SECONDS, "stalled": not entry.get("finished") and self._quiet(entry, now),
                "recent": [describe_action(item) for item in reversed(log[-RECENT_SHOWN - 1:-1])]}
            if activity:
                row["activity"] = [describe_action(item, ACTIVITY_SHOWN_TEXT) for item in log[-ACTIVITY_SHOWN:]]
            rows.append(row)
        return rows

    def activity(self, oid: str, delegation_id: str) -> list[dict[str, Any]] | None:
        """C-65: everything kept of what a working task said and did, oldest first; None if it is not working."""
        entry = self._teams.get(oid, {}).get(delegation_id)
        if entry is None:
            return None
        return [describe_action(item, ACTIVITY_TEXT_LIMIT) for item in entry.get("_activity") or ()]

    def lines(self, oid: str, now: datetime | None = None) -> list[str]:
        """One short line per task, for the principal: «codex-1 · Fix login · 4 min · Running»."""
        now = now or datetime.now(UTC)
        out = []
        for row in self.team(oid, now):
            minutes = max(0, int((now - datetime.fromisoformat(row["started_at"])).total_seconds() // 60))
            parts = [row["executor_id"] or row["engine"], row["title"], i18n.t("{} min", minutes)]
            if row.get("failed"):
                parts.append(i18n.t("Failed"))
            elif row.get("finished"):
                parts.append(i18n.t("done, waiting for the rest of the batch"))
            elif row["stalled"]:
                parts.append(i18n.t("no sign for {} min", int(self._quiet_seconds(row, now) // 60)))
            elif row.get("pending"):  # 74
                parts.append(i18n.t("Waits for: {}", ", ".join(row.get("after") or [])))
            elif row["waiting"]:
                parts.append(i18n.t("waiting for permission"))
            elif row["progress"]:
                parts.append(row["progress"])
            elif row["step"]:
                parts.append(row["step"])
            out.append(" · ".join(p for p in parts if p))
        return out
