"""Short, clean titles for the rows of «Activity»: never an internal prompt, never a wall of text."""

from __future__ import annotations

import re

from . import i18n
from .knowledge_context import strip_context

TITLE_LIMIT = 60

_MARKER_RE = re.compile(r"^\s*\[([^\]\n]*)\]\s*")
_LORO_BLOCK_RE = re.compile(r"\[\[/?LORO[^\]]*\]\]")
_REPORTS_RE = re.compile(r"^informes?\b|^reports?\b", re.IGNORECASE)
_REVIEW_RE = re.compile(r"^revisi[oó]n final|^final review", re.IGNORECASE)


def _marker_title(marker: str) -> str:
    """The generic text of one internal prompt marker («[Informes de 1 encargos…]», «[Revisión final…]»)."""
    marker = marker.strip()
    if _REPORTS_RE.match(marker):
        return i18n.t("Task report")
    if _REVIEW_RE.match(marker):
        return i18n.t("Final review")
    return ""


def short_title(text: str, fallback: str = "", limit: int = TITLE_LIMIT) -> str:
    """A title of at most `limit` characters from a stored prompt: its first clean line.

    Loro's blocks and the marks of internal prompts are dropped; when the prompt is only an internal marker,
    a generic text says what it is (`fallback` when it does not even say that)."""
    text = _LORO_BLOCK_RE.sub(" ", strip_context(str(text or "")))
    generic = ""
    for raw in text.splitlines():
        line = re.sub(r"[*_`#>]+", "", raw).strip()
        while (found := _MARKER_RE.match(line)) is not None:
            generic = generic or _marker_title(found.group(1))
            line = line[found.end():].strip()
        if line:
            return _cut(line, limit)
    return _cut(generic or fallback, limit)


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"
