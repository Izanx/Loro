"""What Claude Code writes about its subagents, read back for the history (SUB-1, layer 3).

Layout of a session `<id>.jsonl` (checked on real transcripts, structure only):
- The main file has the `Task`/`Agent` tool_use (id, `input.description`, `input.subagent_type`) and, later, its
  tool_result (`tool_use_id`, `is_error`) with `toolUseResult` {status, agentId, totalTokens, totalToolUseCount,
  handbackReport: {text}} (the clean report) in the entry.
- Each subagent has its own `<id>/subagents/agent-<agentId>.jsonl` (entries `isSidechain: true`, with timestamp,
  `assistant` messages with usage and tool_use) and `agent-<agentId>.meta.json` {toolUseId, description, agentType,
  finished}. `toolUseId` links it to the main file.
Nothing is written by Loro: the transcript is enough to rebuild the card of the team.
"""

from __future__ import annotations

import json
import re
import textwrap
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import i18n
from ..subagents import ACTIVITY_LIMIT, action_view, clip_report

Describe = Callable[[str, dict[str, Any]], tuple[str, str]]  # (tool name, input) -> (normalised name, detail)

MAX_FILE_BYTES = 40 * 1024 * 1024
RUNNING_STATUSES = {"async_launched", "launched", "running", "in_progress"}
# A subagent with no end in its transcript counts as cut short when nothing was written for this long.
STALE_SECONDS = 300
# The step that says the CLI is still alive only because subagents it left in the background are working.
WAIT_TOOL = "wait_background_subagents"
# A subagent's final report as the parent session receives it when it is not inside the stream line's `origin`.
_HANDBACK_RE = re.compile(r'<agent-message from="([^"]+)">\s*\[Subagent hand-back\].*?The report follows:\n(.*?)(?:</agent-message>|\Z)',
                          re.DOTALL)


def resumed_agent(result: Any) -> str:
    """The agent id a `SendMessage` woke up (its `toolUseResult` says `resumedAgentId`), or ""."""
    meta = result if isinstance(result, dict) else {}
    return str(meta.get("resumedAgentId") or meta.get("revivedAgentId") or "") if meta.get("success", True) else ""


def handback(entry: dict[str, Any], text: str) -> tuple[str, str] | None:
    """(agent id, report) when a user line of the main session is the final report a subagent handed back."""
    origin = entry.get("origin")
    if isinstance(origin, dict) and origin.get("handback") and origin.get("from"):
        return str(origin["from"]), str(origin.get("handbackReportText") or "").strip()
    found = _HANDBACK_RE.search(text)
    if found is None:
        return None
    return found.group(1), textwrap.dedent(found.group(2)).strip()


def command_label(command: str) -> str:
    """A command as one short line: spaces and line breaks squeezed, then cut (so a long script never fills a row)."""
    return " ".join(command.split())[:60]


class BackgroundTasks:
    """What Claude Code says through its `system` events about the tasks left in the background (checked on real
    streams of 2.1.332): `task_started`, `task_notification` and `background_tasks_changed` (the whole live list,
    which wins). The commands a subagent runs inside itself (`owned_by_subagent`) are not the turn's own."""

    def __init__(self) -> None:
        self._commands: dict[str, str] = {}  # task id of a shell command -> its short label, in launch order
        self._agents: dict[str, str] = {}  # task id of a subagent -> the tool_use id of its Agent call
        self._labels: dict[str, str] = {}  # task id -> the label learnt when it started

    @staticmethod
    def _own(event: dict[str, Any]) -> bool:
        return not event.get("owned_by_subagent")

    def commands(self) -> list[str]:
        return list(self._commands.values())

    def feed(self, event: dict[str, Any], command_of: Callable[[str], str] = lambda _: "") -> list[str]:
        """Take one `system` event in. Returns the tool_use ids of the subagents this event shows ended (they
        left the live list without a notification of their own)."""
        kind = event.get("subtype")
        task_id = str(event.get("task_id") or "")
        if kind == "task_started" and task_id and self._own(event):
            tool_use_id = str(event.get("tool_use_id") or "")
            if event.get("task_type") == "local_agent":
                self._agents[task_id] = tool_use_id
            elif event.get("task_type") == "local_bash":
                label = command_label(command_of(tool_use_id) or str(event.get("description") or ""))
                self._labels[task_id] = label
                if event.get("is_backgrounded"):
                    self._commands[task_id] = label
        elif kind == "task_notification" and task_id and self._own(event):
            self._commands.pop(task_id, None)
            self._agents.pop(task_id, None)
        elif kind == "background_tasks_changed" and isinstance(event.get("tasks"), list):
            live = [t for t in event["tasks"] if isinstance(t, dict) and self._own(t) and t.get("task_id")]
            self._commands = {
                str(t["task_id"]): self._labels.get(str(t["task_id"])) or command_label(str(t.get("description") or ""))
                for t in live if t.get("task_type") == "local_bash"}
            agents = {str(t["task_id"]) for t in live if t.get("task_type") == "local_agent"}
            gone = [tool for task, tool in self._agents.items() if task not in agents and tool]
            self._agents = {task: tool for task, tool in self._agents.items() if task in agents}
            return gone
        return []


class BackgroundWait:
    """After Claude Code answers, the subagents and shell commands it left in the background keep the CLI running
    (and the turn open) until they end; meanwhile nothing else would show. One step says what is still working."""

    def __init__(self, steps: list[dict[str, Any]], runtime: dict[str, Any] | None = None) -> None:
        self.steps = steps
        self.runtime = runtime if runtime is not None else {}
        self.index: int | None = None  # the open step, if any
        self.count = 0

    @staticmethod
    def _detail(subagents: int, commands: Sequence[str]) -> str:
        if not commands:
            return i18n.t("One subagent still working") if subagents == 1 else i18n.t("{} subagents still working", subagents)
        if not subagents:
            if len(commands) == 1:
                return i18n.t("One command still running in the background: {}", commands[0])
            return i18n.t("{} commands still running in the background", len(commands))
        return i18n.t("{} subagents and {} commands still working in the background", subagents, len(commands))

    def _event(self, state: str) -> dict[str, Any]:
        assert self.index is not None
        step = self.steps[self.index]
        event = {"type": "status", "state": "tool", "tool_name": WAIT_TOOL, "detail": step["detail"],
                 "step_state": state, "step_index": self.index, "started_at": step["started_at"]}
        if state != "RUNNING":
            event["ended_at"] = step["ended_at"]
        return event

    def update(self, subagents: int, commands: Sequence[str] = (), roles: Sequence[str] = ()) -> list[dict[str, Any]]:
        """The answer ended (or something did): open the step, change its text, or close it when nothing is left."""
        total = subagents + len(commands)
        if self.index is None:
            if total <= 0:
                return []
            self.steps.append({"kind": "tool", "tool_name": WAIT_TOOL, "detail": self._detail(subagents, commands),
                               "started_at": datetime.now(UTC).isoformat()})
            self.index = len(self.steps) - 1
            self._publish(total, [*roles, *commands])
            return [self._event("RUNNING")]
        if total <= 0:
            return self.close(False)
        self._publish(total, [*roles, *commands])
        detail = self._detail(subagents, commands)
        if detail == self.steps[self.index]["detail"]:
            return []
        self.steps[self.index]["detail"] = detail
        return [self._event("RUNNING")]

    def _publish(self, total: int, labels: Sequence[str]) -> None:
        """What the clients read (`/status`): how many tasks the turn waits for after its answer, and which."""
        self.count = total
        self.runtime["waiting_background"] = total
        self.runtime["background_labels"] = list(labels)

    def close(self, failed: bool) -> list[dict[str, Any]]:
        """The step ends: with the last task (done) or with the turn when it was cut (failed)."""
        if self.index is None:
            return []
        step = self.steps[self.index]
        step["step_state"] = "FAILED" if failed else "DONE"
        step["ended_at"] = datetime.now(UTC).isoformat()
        event = self._event(step["step_state"])
        self.index = None
        self._publish(0, [])
        return [event]


def _object(line: str) -> dict[str, Any]:
    try:
        value = json.loads(line)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def subagent_files(session_path: Path) -> dict[str, tuple[Path, dict[str, Any]]]:
    """{tool_use id of the Task: (the subagent's transcript, its meta)} for a session file."""
    folder = session_path.with_suffix("") / "subagents"
    found: dict[str, tuple[Path, dict[str, Any]]] = {}
    try:
        metas = sorted(folder.glob("agent-*.meta.json"))
    except OSError:
        return found
    for meta_path in metas:
        meta = _object(meta_path.read_text(encoding="utf-8", errors="replace")) if meta_path.is_file() else {}
        tool_use_id = str(meta.get("toolUseId") or "")
        transcript = meta_path.with_name(meta_path.name.removesuffix(".meta.json") + ".jsonl")
        if tool_use_id and transcript.is_file():
            found[tool_use_id] = (transcript, meta)
    return found


def read_subagent_file(path: Path, describe: Describe) -> dict[str, Any]:
    """{"started_at", "ended_at", "tool_count", "tokens", "last_action", "text", "actions": [...], "modified"}.

    `actions` are the last ACTIVITY_LIMIT tool calls, oldest first: {kind, label, detail, tool_name, state, at, id}.
    """
    info: dict[str, Any] = {"started_at": None, "ended_at": None, "tool_count": 0, "tokens": 0, "last_action": None,
                            "text": "", "actions": [], "modified": 0.0}
    try:
        stat = path.stat()
        if stat.st_size > MAX_FILE_BYTES:
            return info
        info["modified"] = stat.st_mtime
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return info
    by_id: dict[str, dict[str, Any]] = {}
    actions: list[dict[str, Any]] = []
    usage: dict[str, int] = {}
    for line in lines:
        if '"timestamp"' not in line:
            continue
        entry = _object(line)
        kind = entry.get("type")
        if kind not in {"assistant", "user"}:
            continue
        stamp = str(entry.get("timestamp") or "")
        if stamp:
            info["started_at"] = info["started_at"] or stamp
            info["ended_at"] = stamp
        message = entry.get("message") or {}
        content = message.get("content")
        parts = content if isinstance(content, list) else []
        if kind == "user":
            for part in parts:
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    found = by_id.get(str(part.get("tool_use_id") or ""))
                    if found is not None:
                        found["state"] = "failed" if part.get("is_error") else "done"
            continue
        used = message.get("usage") or {}
        new = sum(int(used.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
        key = str(message.get("id") or entry.get("uuid") or len(usage))
        usage[key] = max(usage.get(key, 0), new)
        for part in parts:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "tool_use":
                raw_args = part.get("input")
                args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
                tool, detail = describe(str(part.get("name") or ""), args)
                line_view = {"kind": "tool", **action_view(tool, detail), "state": "running", "at": stamp,
                             "id": str(part.get("id") or "")}
                by_id[line_view["id"]] = line_view
                actions.append(line_view)
            elif part.get("type") == "text" and str(part.get("text") or "").strip():
                info["text"] = str(part["text"]).strip()
    info["tokens"] = sum(usage.values())
    info["tool_count"] = len(actions)
    for line_view in actions:
        if line_view["state"] == "running":
            line_view["state"] = "done"  # the transcript ends: nothing is still running in it
    info["actions"] = actions[-ACTIVITY_LIMIT:]
    if actions:
        last = actions[-1]
        info["last_action"] = {k: last[k] for k in ("label", "detail", "tool_name")}
    return info


def enrich(sub: dict[str, Any], files: dict[str, tuple[Path, dict[str, Any]]], describe: Describe,
           *, result: dict[str, Any] | None = None) -> dict[str, Any]:
    """Complete a subagent found in the main transcript (id, role, type, start) with what its own file says and
    with `result` = {"at", "failed", "status", "report", "output"} of the Task's tool_result, when it arrived."""
    found = files.get(str(sub["id"]))
    info = read_subagent_file(found[0], describe) if found else {}
    meta = found[1] if found else {}
    sub["tool_count"] = int(info.get("tool_count") or 0)
    sub["tokens"] = int(info.get("tokens") or 0)
    if info.get("last_action"):
        sub["last_action"] = info["last_action"]
    status = str((result or {}).get("status") or "")
    ended_by_result = result is not None and status not in RUNNING_STATUSES
    finished = ended_by_result or bool(meta.get("finished"))
    if finished:
        failed = bool(result and (result.get("failed") or status in {"failed", "error"}))
        sub["state"] = "failed" if failed else "done"
        sub["ended_at"] = (result or {}).get("at") if ended_by_result else None
        sub["ended_at"] = sub["ended_at"] or info.get("ended_at") or sub.get("started_at")
        text, clipped = clip_report(
            (result or {}).get("report") or info.get("text") or (result or {}).get("output") or "")
        if text:
            sub["report"] = text
            if clipped:
                sub["report_truncated"] = True
    elif found and time.time() - float(info.get("modified") or 0) < STALE_SECONDS:
        sub["state"] = "running"  # still writing: the live turn (or a very recent one)
    else:
        sub["state"] = "failed"  # nobody wrote its end: the turn was cut
        sub["ended_at"] = info.get("ended_at") or sub.get("started_at")
    sub["done"] = sub["state"] != "running"
    last = sub.get("last_action") or {}
    sub["detail"] = str(last.get("detail") or last.get("label") or "")
    sub["step_count"] = sub["tool_count"]
    return sub


def activity_of(session_path: Path, task_id: str, describe: Describe) -> list[dict[str, Any]]:
    """The last actions of one subagent of a session, oldest first; [] if there is no file for it."""
    found = subagent_files(session_path).get(task_id)
    if found is None:
        return []
    return [{k: v for k, v in line.items() if k != "id"} for line in read_subagent_file(found[0], describe)["actions"]]
