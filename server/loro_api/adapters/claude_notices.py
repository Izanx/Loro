"""`<task-notification>` blocks of Claude Code: internal metadata, never part of an answer (C-98).

When a subagent ends, Claude Code tells the agent about it with a block like this (seen in a real run):

    <task-notification>
    <task-id>…</task-id><tool-use-id>toolu_…</tool-use-id><output-file>/private/tmp/…</output-file>
    <status>completed</status><summary>…</summary><result>…</result>
    </task-notification>

The block is cut out of any text (whole, or in the pieces a stream delivers). What it says about the subagent is
returned as a notice {"task_id", "tool_use_id", "status", "summary", "result"}; the output file is dropped.
"""

from __future__ import annotations

import re
from typing import Any

OPEN = "<task-notification>"
CLOSE = "</task-notification>"
BLOCK = re.compile(r"[ \t]*<task-notification>(.*?)</task-notification>[ \t]*\n?", re.DOTALL)
TAIL = re.compile(r"[ \t]*\n?")
FIELD = re.compile(r"<([a-z-]+)>(.*?)</\1>", re.DOTALL)


def _notice(body: str) -> dict[str, str]:
    fields = {match.group(1): match.group(2).strip() for match in FIELD.finditer(body)}
    return {
        "task_id": fields.get("task-id", ""),
        "tool_use_id": fields.get("tool-use-id", ""),
        "status": fields.get("status", ""),
        "summary": fields.get("summary", ""),
        "result": fields.get("result", ""),
    }


def split_notices(text: str) -> tuple[str, list[dict[str, str]]]:
    """(the text without its notification blocks, the notices in order)."""
    notices = [_notice(match.group(1)) for match in BLOCK.finditer(text)]
    return BLOCK.sub("", text), notices


def _open_tail(text: str) -> int:
    """How many characters at the end of `text` could be the beginning of OPEN (held back until known)."""
    for size in range(min(len(OPEN) - 1, len(text)), 0, -1):
        if OPEN.startswith(text[-size:]):
            return size
    return 0


class NoticeStream:
    """The same cut for text that arrives in pieces (stream deltas). Text that may be the start of a block is held
    back until the next piece says what it is; a block that never closes is dropped with the end of the message."""

    def __init__(self) -> None:
        self._held = ""
        self._tail = False  # a block just ended: the spaces and the line break after it go with it

    def feed(self, chunk: str) -> tuple[str, list[dict[str, str]]]:
        """(the text that can be shown now, the notices that ended with this piece)."""
        self._held += chunk
        return self._release(final=False)

    def flush(self) -> tuple[str, list[dict[str, str]]]:
        """The message ended: what was held is text (or an unclosed block, which is dropped)."""
        return self._release(final=True)

    def _release(self, final: bool) -> tuple[str, list[dict[str, str]]]:
        buf = self._held
        shown: list[str] = []
        notices: list[dict[str, str]] = []
        while True:
            if self._tail:
                found = TAIL.match(buf)
                size = found.end() if found else 0
                if size == len(buf) and not final and not buf[:size].endswith("\n"):
                    break  # not known yet whether a line break follows: the next piece says
                buf = buf[size:]
                self._tail = False
            start = buf.find(OPEN)
            if start == -1:
                keep = 0 if final else _open_tail(buf)
                shown.append(buf[: len(buf) - keep])
                buf = buf[len(buf) - keep:]
                break
            shown.append(buf[:start])
            end = buf.find(CLOSE, start)
            if end == -1:
                buf = "" if final else buf[start:]
                break
            notices.append(_notice(buf[start + len(OPEN): end]))
            buf = buf[end + len(CLOSE):]
            self._tail = True
        self._held = buf
        return "".join(shown), notices


def notice_failed(notice: dict[str, Any]) -> bool:
    """A subagent ended well only when its notice says `completed`."""
    return str(notice.get("status") or "") != "completed"
