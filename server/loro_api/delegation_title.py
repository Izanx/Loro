"""ORQ-VISTA-2: the title a task is shown with.

The principal may give a task a short title (`title` in loro_delegate, «Título:» in the text block). Tasks
without one (older ones, or the principal forgot) get a title deduced from the instruction: the first line is
usually the same template for every task («Proyecto Loro, rama…»), so the template lines are skipped and the
task code (C-56, REV-101, CAP-13, ORQ-VISTA-2, «Tarea 74») is put first when the instruction has one.
"""

from __future__ import annotations

import re

TITLE_LIMIT = 80

# Lines that open every instruction the same way (the project, the branch, what to read first, where to work).
_TEMPLATE = re.compile(
    r"^(?:proyecto\s|project\s|rama\b|branch\b|lee antes|read first|read before|trabaja en|work in|"
    r"[~/.]?/|[A-Za-z]:\\)",
    re.IGNORECASE,
)
TASK_CODE = re.compile(
    r"\b(?:C-\d+|REV-\d+|CAP-\d+|ORQ(?:-[A-Z0-9]+)+)\b|\b[Tt](?:area|ask)\s+\d+\b"
)
_MARKS = re.compile(r"[*_`#>]+")


def clip(text: str, limit: int = TITLE_LIMIT) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _content_lines(instruction: str) -> list[str]:
    lines = [_MARKS.sub("", raw).strip(" -•\t") for raw in str(instruction or "").splitlines()]
    return [line for line in lines if line]


def deduce(instruction: str, limit: int = TITLE_LIMIT) -> str:
    """A title from the instruction: its first line with content after the template lines, with the task code
    first if there is one."""
    lines = _content_lines(instruction)
    if not lines:
        return ""
    chosen = next((line for line in lines if not _TEMPLATE.match(line)), lines[0])
    code = TASK_CODE.search(str(instruction or ""))
    if code and code.group(0) not in chosen:
        chosen = f"{code.group(0)} · {chosen}"
    return clip(chosen, limit)


def _leading_code(instruction: str) -> str:
    """The task code the instruction opens with (first line after the template lines), or ''."""
    lines = _content_lines(instruction)
    first = next((line for line in lines if not _TEMPLATE.match(line)), "")
    found = TASK_CODE.match(first)
    return found.group(0) if found else ""


def title_of(instruction: str, explicit: str = "", limit: int = TITLE_LIMIT) -> str:
    """The title the principal gave, or the one deduced from the instruction. An explicit title that leaves out the
    task code the instruction opens with («C-91») gets it in front."""
    given = " ".join(str(explicit or "").split())
    if not given:
        return deduce(instruction, limit)
    code = _leading_code(instruction)
    shown = clip(given, limit)
    # The whole code, as a word of its own (C-91 is not C-910), in the part of the title that stays visible.
    if code and not re.search(rf"(?<![\w-]){re.escape(code)}(?!\w)", shown):
        shown = clip(f"{code} · {given}", limit)
    return shown
