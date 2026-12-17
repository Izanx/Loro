"""Markup the principal writes in its answer: trailing delegate blocks, rating lines and the
Loro blocks cleaned from its visible answer. Only validated blocks of the current turn are taken;
anything doubtful stays visible."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .. import i18n, legacy_markers
from ..engines import strip_proposal_blocks, strip_title_blocks
from ..knowledge_context import extract_title
from .models import MAX_INSTRUCTION, Delegation

_DELEGATE_OPEN = re.compile(r"^\[\[LORO:delegate turn=([0-9a-f]{8,64})(?: executor=([a-z0-9-]+))?\]\]$")
_DELEGATE_CLOSE = "[[/LORO]]"
# Models copy the style of the opening tag and close with «[[/LORO:delegate]]» (Gemini did, and the whole
# delegation was dropped): both closings are the same block.
_DELEGATE_CLOSINGS = frozenset({_DELEGATE_CLOSE, "[[/LORO:delegate]]"})
MALFORMED_DELEGATION_NOTICE = (
    i18n.t("[Loro notice] I could not read your task block. It must open with the exact line [[LORO:delegate turn=<id> executor=<id>]] and close with the exact line [[/LORO]], at the end of your answer. If you meant to delegate, write it again like that; otherwise answer without blocks.")
)


def _extract_delegation_block(response: str, turn_id: str) -> tuple[str, str | None, re.Match[str] | None]:
    """Take a trailing delegate block of this turn; anything doubtful stays visible."""
    response = legacy_markers.normalize(response)
    lines = response.rstrip().split("\n")
    if not lines or lines[-1].strip() not in _DELEGATE_CLOSINGS:
        return response, None, None
    start = len(lines) - 2
    while start >= 0 and not _DELEGATE_OPEN.match(lines[start].strip()):
        if lines[start].strip() in _DELEGATE_CLOSINGS:
            return response, None, None
        start -= 1
    if start < 0:
        return response, None, None
    m = _DELEGATE_OPEN.match(lines[start].strip())
    instruction = "\n".join(lines[start + 1:-1]).strip()
    fences = sum(1 for line in lines[:start] if line.strip().startswith("```"))
    if not m or m.group(1) != turn_id or not instruction or len(instruction) > MAX_INSTRUCTION or fences % 2:
        return response, None, None
    return "\n".join(lines[:start]).rstrip(), instruction, m


def extract_delegation(response: str, turn_id: str) -> tuple[str, str | None]:
    visible, body, _ = _extract_delegation_block(response, turn_id)
    return visible, body


# C-102: the headers that change what a task does or where it may write. `id`, `title` and `reason` are left out: they
# are ordinary words at the start of a line and would raise false alarms.
_STRUCTURAL = {"area": "Área", "dificultad": "Dificultad", "escribe": "Escribe", "capacidades": "Capacidades",
               "ambito": "Ámbito", "continua": "Continúa", "comprobacion": "Comprobación",
               "restricciones": "Restricciones", "espera": "Espera"}
LATE_HEADERS_NOTICE = i18n.mark(
    "[Loro notice] In your task block, the header(s) {} came after the first line of text, so they were read as part of the text and did not apply. Headers go first, one per line, before any text of the task. If the task needs them, write the whole block again with the headers at the top; if you only quoted them as text, say so and I will run it as it is.")


def late_headers(lines: list[str]) -> list[str]:
    """Known headers that start a line after the text began, outside code fences (C-102). Several are listed once."""
    found: list[str] = []
    fenced = False
    for line in lines:
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        label, separator, value = line.strip().strip("*_ ").partition(":")
        plain = "".join(c for c in unicodedata.normalize("NFD", label.strip().strip("*_ "))
                        if not unicodedata.combining(c)).casefold()
        if separator and value.strip() and plain in _STRUCTURAL and _STRUCTURAL[plain] not in found:
            found.append(_STRUCTURAL[plain])
    return found


def extract_delegation_request(response: str, turn_id: str) -> tuple[str, Delegation | None]:
    """Parse only a closing block for this turn; keep malformed blocks visible."""
    response = legacy_markers.normalize(response)
    visible, body, match = _extract_delegation_block(response, turn_id)
    if body is None or match is None:
        return response, None
    fields: dict[str, Any] = {"instruction": body, "executor": match.group(2) or ""}
    labels = {"motivo": "reason", "area": "area", "dificultad": "difficulty",
              "escribe": "writes", "capacidades": "required_capabilities", "ambito": "scope",
              "continua": "continues", "comprobacion": "verification", "restricciones": "constraints",
              # Task 74: the task's id in this turn and the ids of the tasks it waits for.
              "id": "id", "espera": "after", "espera a": "after", "after": "after",
              # ORQ-VISTA-2: a short title for the task views.
              "titulo": "title", "title": "title"}
    lines = body.split("\n")
    content_start = 0
    for line in lines:
        label, separator, value = line.partition(":")
        # Models drop accents or change case ("Area:"): accept them.
        plain = "".join(c for c in unicodedata.normalize("NFD", label.strip()) if not unicodedata.combining(c)).casefold()
        if not separator or plain not in labels:
            break
        key = labels[plain]
        if key in {"required_capabilities", "scope", "after"}:
            fields[key] = [item.strip() for item in value.split(",") if item.strip()]
        elif key == "writes":
            if value.strip().lower() not in {"sí", "si", "no"}:
                return response, None
            fields[key] = value.strip().lower() in {"sí", "si"}
        else:
            fields[key] = value.strip()
        content_start += 1
    fields["instruction"] = "\n".join(lines[content_start:]).strip()
    try:
        delegation = Delegation.from_dict(fields, allow_unknown_area=True)
        delegation.late_headers = late_headers(lines[content_start + 1:])
        return visible, delegation
    except ValueError:
        return response, None


def _strip_orphan_delegate_markup(text: str) -> str:
    """Remove trailing/orphan [[LORO:delegate...]] / [[/LORO...]] tags before showing final text."""
    text = legacy_markers.normalize(text)
    lines = text.split("\n")
    out: list[str] = []
    in_delegate = False
    for line in lines:
        s = line.strip()
        if s.startswith("[[LORO:delegate"):
            in_delegate = True
            continue
        if s in _DELEGATE_CLOSINGS:
            in_delegate = False
            continue
        if not in_delegate:
            out.append(line)
    return "\n".join(out).strip()


def extract_delegation_requests(response: str, turn_id: str) -> tuple[str, list[Delegation]]:
    """All trailing delegate blocks of this turn, in the order written."""
    found: list[Delegation] = []
    visible = legacy_markers.normalize(response)
    while True:
        rest, request = extract_delegation_request(visible, turn_id)
        if request is None:
            break
        found.insert(0, request)
        visible = rest
    return visible, found


RATING_INSTRUCTION = (
    i18n.mark("Rate each task you review (it helps adjust the team; do not mention it to the user): use loro_rate_delegation(delegation_id, rating, reason) with rating bien, regular or mal, or add at the end one line per task: [[LORO:rate <task id> bien|regular|mal]] short reason.")
)
_RATE_LINE = re.compile(r"^\[\[LORO:rate ([0-9a-f]{6,32}) (bien|regular|mal)\]\]\s*(.{0,200})$")
RATINGS = ("bien", "regular", "mal")


def extract_ratings(text: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Rating lines written by the principal (whole lines, outside code); removed from the text."""
    text = legacy_markers.normalize(text)
    kept, found, fence = [], [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            fence = not fence
        m = None if fence else _RATE_LINE.match(line.strip())
        if m:
            found.append((m.group(1), m.group(2), m.group(3).strip()))
        else:
            kept.append(line)
    return "\n".join(kept).rstrip(), found


def clean_principal_answer(text: str, turn_id: str) -> str:
    """C-47: the principal's answer as the plain chat shows it, without the Loro blocks it may end with
    (the name for the conversation and its memory and skill proposals, which are read apart)."""
    text = strip_title_blocks(extract_title(text, turn_id)[0])
    return strip_proposal_blocks(text).rstrip()
