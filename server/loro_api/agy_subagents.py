"""Antigravity's subagents, read from what agy writes down in the parent conversation's transcript.

agy says everything about them there, in order:

- the planner calls `invoke_subagent` (`Role`, `TypeName`): one subagent per call;
- each call's result says "Created the following subagent: {"conversationId": …}": the child, in call order;
- when a child ends, a system message: sent by the child itself (`sender=<child id>`, its report) when it finished,
  or by the system ("The subagent … with id "<child id>" encountered an error …: <reason>") when it failed; a server
  restart stops them all ("[Notice] All your subagents and background tasks have been stopped").

The child's own conversation (summaries DB, transcript) tells what it is doing while it works; `adapters/agy.py`
reads that. Each subagent keeps ONE id from its launch to its end, `agy:<planner step>:<call>`, so clients never see
it twice (they merge by id) and the live turn and the history name it the same; the child's id only links it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import i18n, subagents

_CHILD_ID = re.compile(r'"conversationId"\s*:\s*"([^"]+)"')
_SENDER = re.compile(r"\[Message\][^\n]*?\bsender=(\S+)[^\n]*?\bcontent=")
_FAILED = re.compile(r'The subagent .*? with id "([^"]+)" encountered an error[^:]*:\s*', re.S)
_STOPPED = "All your subagents and background tasks have been stopped"
_CLOSE = "</SYSTEM_MESSAGE>"
_GENERIC_ROLES = ("", "self", "subagent", "subagente")


def _text(value: Any) -> str:
    return str(value or "").strip().strip('"').strip()


def _args(call: dict[str, Any]) -> dict[str, Any]:
    raw = call.get("args")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    return raw if isinstance(raw, dict) else {}


def _message_body(content: str, start: int) -> str:
    body = content[start:]
    end = body.find(_CLOSE)
    return (body[:end] if end >= 0 else body).strip()


class LaunchLog:
    """The subagents of a stretch of transcript, fed one entry at a time. Each one is a dict of the common contract
    (`subagents.py`) that this log changes in place as the transcript goes on."""

    def __init__(self) -> None:
        self.launches: list[dict[str, Any]] = []
        self.child_of: dict[str, str] = {}  # subagent id -> child conversation id
        self._by_child: dict[str, dict[str, Any]] = {}
        self._unlinked: list[dict[str, Any]] = []

    def running(self) -> list[dict[str, Any]]:
        return [sub for sub in self.launches if sub["state"] == "running"]

    def feed(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """Read one transcript entry; returns the subagents it launched (the others change in place)."""
        etype = entry.get("type")
        raw_content = entry.get("content")
        content = raw_content if isinstance(raw_content, str) else ""
        created_at = str(entry.get("created_at") or "") or None
        if etype == "PLANNER_RESPONSE":
            new = []
            calls = [c for c in entry.get("tool_calls") or [] if isinstance(c, dict)]
            for position, call in enumerate(calls):
                if str(call.get("name") or "").strip() != "invoke_subagent":
                    continue
                args = _args(call)
                type_name = _text(args.get("TypeName") or args.get("type_name"))
                role = _text(args.get("Role") or args.get("role"))
                if role.lower() in _GENERIC_ROLES:
                    role = i18n.t("Subagent") if not type_name or type_name.lower() in _GENERIC_ROLES else type_name
                sub = subagents.new_subagent(f"agy:{entry.get('step_index', 0)}:{position}", role, type_name,
                                             started_at=created_at)
                self.launches.append(sub)
                self._unlinked.append(sub)
                new.append(sub)
            return new
        if etype == "GENERIC" and "Created the following subagent" in content:
            found = _CHILD_ID.search(content)
            if found and self._unlinked and found.group(1) not in self._by_child:
                sub = self._unlinked.pop(0)
                self._by_child[found.group(1)] = sub
                self.child_of[sub["id"]] = found.group(1)
            return []
        if etype == "SYSTEM_MESSAGE" and content:
            self._notice(content, created_at)
        return []

    def _notice(self, content: str, at: str | None) -> None:
        if _STOPPED in content:
            for sub in self.running():
                subagents.finish(sub, True, i18n.t("Stopped: Antigravity restarted"), ended_at=at)
            return
        failed = _FAILED.search(content)
        if failed:
            gone = self._by_child.get(failed.group(1))
            if gone is not None and gone["state"] == "running":
                subagents.finish(gone, True, _message_body(content, failed.end()), ended_at=at)
            return
        sender = _SENDER.search(content)
        if sender and sender.group(1) != "system":
            done = self._by_child.get(sender.group(1))
            if done is not None and done["state"] == "running":
                subagents.finish(done, False, _message_body(content, sender.end()), ended_at=at)


class TranscriptFollower:
    """Reads only what was added to a transcript since the last call (the turn's own entries)."""

    def __init__(self, path: Path | None, *, from_start: bool = False) -> None:
        self.path = path
        self._offset = 0
        self._rest = b""
        if path is not None and not from_start:
            try:
                self._offset = path.stat().st_size
            except OSError:
                self._offset = 0

    def read(self) -> list[dict[str, Any]]:
        if self.path is None:
            return []
        try:
            with self.path.open("rb") as fh:
                fh.seek(self._offset)
                chunk = fh.read()
        except OSError:
            return []
        self._offset += len(chunk)
        data = self._rest + chunk
        lines = data.split(b"\n")
        self._rest = lines.pop()  # an unfinished last line waits for the rest
        entries = []
        for raw in lines:
            try:
                entry = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
        return entries
