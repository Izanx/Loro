"""The same command failing the same way again and again while the agent edits files in between: a loop.

Pure and without input or output: it reads the events of a turn (those of any engine) and, when it sees the pattern, says
so once. It only informs; nothing here stops or pauses a turn. Only counters are kept per failure, never its output.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

# What changes between two runs of the same failure without meaning anything: times, temporary paths, hashes, addresses.
_NOISE = re.compile(
    r"\b\d+(?:\.\d+)?\s?(?:ms|s|sec|seconds?)\b|0x[0-9a-f]+|\b\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\b"
    r"|/(?:tmp|var/folders|private)/\S+|\b[0-9a-f]{7,40}\b",
    re.IGNORECASE,
)
# Tools that write files, by the names the engines' adapters give them (tool_labels.py: «Editing» and «Writing»), plus the
# step Loro adds for what a shell command changed.
_EDITS = frozenset({
    "edit_file", "replace_file_content", "multi_replace_file_content", "apply_patch",
    "write_file", "write_to_file", "write",
})
_FINISHED = ("DONE", "FAILED", "ERROR")
MAX_KEPT = 500  # distinct failures remembered in one turn: a turn that produces more is not repeating anything


def fingerprint(command: str, output: str) -> str:
    """The same failure looks the same: times, temporary paths, hashes and addresses are noise."""
    tail = "\n".join(output.strip().splitlines()[-30:])
    return hashlib.sha256((" ".join(command.split()) + "\n" + _NOISE.sub("#", tail)).encode()).hexdigest()[:16]


def output_tail(output: str, lines: int = 2, limit: int = 300) -> str:
    """The last lines of an output, for the note a dead end leaves."""
    return " ".join(" ".join(output.strip().splitlines()[-lines:]).split())[:limit]


@dataclass
class LoopSignal:
    kind: str  # "same_failure"
    command: str
    count: int
    edits_between: int
    tail: str = ""  # the last lines of the output of that failure


def _failed(event: dict[str, Any]) -> bool:
    """A step failed when its state says so or the command exited with a code other than 0: OpenCode and Antigravity
    report a finished command with a non-zero exit as done."""
    code = event.get("exit_code")
    return str(event.get("step_state")).upper() in ("FAILED", "ERROR") or (
        isinstance(code, int) and not isinstance(code, bool) and code != 0)


class LoopWatch:
    """Counts identical failures of the same command with edits in between: trying, changing and failing the same way."""

    def __init__(self, attempts: int = 3) -> None:
        self.attempts = attempts
        self._failures: dict[str, int] = {}  # fingerprint -> times seen
        self._edits_since: dict[str, int] = {}  # fingerprint -> file edits since it was last seen
        self._told: set[str] = set()

    def see(self, event: dict[str, Any]) -> LoopSignal | None:
        if event.get("type") != "status" or event.get("agent_role") or str(event.get("step_state")).upper() not in _FINISHED:
            return None
        if str(event.get("tool_name") or "") in _EDITS:
            for key in self._edits_since:
                self._edits_since[key] += 1
            return None
        command = str(event.get("command") or "")
        if not command:
            return None
        if not _failed(event):
            self._failures.clear()  # something passed: progress, start again
            self._edits_since.clear()
            return None
        output = str(event.get("output") or "")
        key = fingerprint(command, output)
        edited = self._edits_since.get(key, 0)
        first = key not in self._failures
        if first and len(self._failures) >= MAX_KEPT:
            self._failures.clear()
            self._edits_since.clear()
        self._failures[key] = self._failures.get(key, 0) + (1 if first or edited else 0)
        self._edits_since[key] = 0
        if self._failures[key] >= self.attempts and key not in self._told:
            self._told.add(key)
            return LoopSignal("same_failure", command[:200], self._failures[key], edited, output_tail(output))
        return None
