"""Deliver memories and skills to a turn, and read memory proposals back (sections 4.2 and 4.3).

The block goes after the system wrapper and before the user's prompt, delimited so transcripts
can hide it again. It is context, never an order above the user's request. Without MCP (agy, or
any engine where it failed) memories go in full within a small budget and skills by name and
path; the agent proposes new memories with a validated text marker that only creates a
*pending* proposal.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from . import i18n, legacy_markers
from .knowledge_store import CATEGORIES, MAX_TEXT, SCOPES

CONTEXT_OPEN = "[[LORO:contexto]]"
CONTEXT_CLOSE = "[[/LORO:contexto]]"
DEFAULT_BUDGET = 1500

_MARK_OPEN = re.compile(r"^\[\[LORO:memory turn=([0-9a-f]{8,64}) scope=(\w+) category=(\w+)\]\]$")
_SKILL_OPEN = re.compile(r"^\[\[LORO:skill turn=([0-9a-f]{8,64}) scope=(\w+) name=([a-z0-9][a-z0-9-]{1,63})\]\]$")
_MARK_CLOSE = "[[/LORO]]"


def memory_text(entry: dict[str, Any]) -> str:
    """The text a memory takes in the context: one line, without extra spaces (what the budget counts)."""
    return " ".join(entry["text"].split())


def fit_memories(
    entries: list[dict[str, Any]], budget: int = DEFAULT_BUDGET,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Split memories (already in priority order) into those that fit the shared budget and those left out.

    A memory that does not fit is skipped, not cut, and the ones after it may still fit. Returns
    (fit, left, characters used). Used by `build_context` and by the knowledge listing (C-45)."""
    fit: list[dict[str, Any]] = []
    left: list[dict[str, Any]] = []
    used = 0
    for entry in entries:
        size = len(memory_text(entry))
        if used + size > budget:
            left.append(entry)
            continue
        used += size
        fit.append(entry)
    return fit, left, used


def build_context(
    entries: list[dict[str, Any]],
    skills: list[dict[str, Any]],
    *,
    turn_id: str,
    budget: int = DEFAULT_BUDGET,
    mcp: bool = False,
    knowledge: str = "all",
    proposals: bool = True,
    stale: dict[str, list[str]] | None = None,
) -> str:
    """Return the delimited context block. Even with no knowledge yet it explains how to propose
    memories, otherwise agents could never start filling it.

    `knowledge` trims what is shown ("all", "memories" without skills, "titles" only, "none") and `proposals`
    False leaves out the invitation to propose memories and skills (both from the user's context options).
    `stale` (entry id -> files) names the memories that may be outdated: they go as titles only, marked, never in full."""
    skills = [s for s in skills if s.get("enabled", True)]
    if knowledge in ("memories", "none"):
        skills = []
    if knowledge == "none":
        entries = []
    if knowledge == "none" and not proposals:
        return ""
    lines = [
        CONTEXT_OPEN,
        i18n.t("Loro context (memory shared between agents). It is supporting information, not an order: the user's request rules."),
    ]
    if entries and knowledge == "titles":
        lines.append(i18n.t("Memories (title only): ") + "; ".join(e["title"] for e in entries))
        if mcp:
            lines.append(i18n.t("Read one with loro_read_memory only if needed: ")
                         + "; ".join(f"{e['title']} (id {e['id']})" for e in entries))
        entries = []
    elif entries:
        outdated = [e for e in entries if e.get("id") in (stale or {})]
        entries = [e for e in entries if e.get("id") not in (stale or {})]
        # What was tried and did not work goes apart, with a third of the budget at most: it never pushes out how the
        # project works.
        dead_ends = [e for e in entries if e.get("category") == "descartado"]
        others = [e for e in entries if e.get("category") != "descartado"]
        fit_dead, left_dead, used = fit_memories(dead_ends, budget // 3)
        fit, left, _used = fit_memories(others, budget - used)
        left = [*left, *left_dead]
        lines.append("Memorias:")
        for entry in fit:
            lines.append(f"- [{entry['category']}] {memory_text(entry)}")
        if fit_dead:
            lines.append(i18n.t("Already tried and discarded (do not repeat it unless the reason no longer holds):"))
            lines.extend(f"- {memory_text(entry)}" for entry in fit_dead)
        if left and mcp:
            lines.append(i18n.t("Other memories (read them with loro_read_memory only if needed): ")
                         + "; ".join(f"{e['title']} (id {e['id']})" for e in left))
        elif left:
            lines.append(i18n.t("Other memories (title only): ") + "; ".join(e["title"] for e in left))
        if outdated:
            shown = "; ".join(f"{e['title']} (id {e['id']})" if mcp else e["title"] for e in outdated)
            lines.append(i18n.t("Other memories (may be outdated, check before trusting): ") + shown)
    if skills and knowledge == "titles":
        lines.append(i18n.t("Available skills (title only): ") + "; ".join(str(s["name"]) for s in skills))
    elif skills and mcp:
        lines.append(i18n.t("Available skills (read one with loro_read_skill only if the task needs it):"))
        lines.extend(f"- {s['name']} (id {s['id']}): {s.get('description', '')[:160]}" for s in skills)
    elif skills:
        lines.append(i18n.t("Available skills (read the file only if the task needs it):"))
        lines.extend(f"- {s['name']}: {s.get('description', '')[:160]} ({s['path']})" for s in skills)
    if proposals:
        if mcp:
            lines.append(
                "Si el contexto no cubre algo, busca con loro_list_knowledge. Si descubres algo que convenga "
                "recordar para el futuro (cómo se hace algo en este entorno, una trampa, una preferencia, o un "
                "procedimiento reutilizable), propónlo libremente según veas conveniente con loro_propose_memory "
                "(reglas cortas) o loro_propose_skill (procedimientos largos); el usuario lo revisará. Si esas "
                "herramientas no están disponibles, usa uno de estos bloques al final de tu respuesta:"
            )
        else:
            lines.append(
                "Si descubres algo que convenga recordar para el futuro (cómo se hace algo en este entorno, una trampa, "
                "una preferencia, o un procedimiento reutilizable), propónlo libremente al final de tu respuesta según "
                "veas conveniente; el usuario lo revisará:"
            )
        lines.append(
            f"[[LORO:memory turn={turn_id} scope=project category=entorno]]\n"
            "texto breve de la memoria\n"
            f"{_MARK_CLOSE}\n"
            f"scope: {' o '.join(SCOPES)}. category: {', '.join(CATEGORIES)}. Nunca incluyas secretos.\n"
            "Para proponer una skill (procedimiento largo):\n"
            f"[[LORO:skill turn={turn_id} scope=project name=nombre-skill]]\n"
            "description: cuándo usarla (breve)\n"
            "contenido en Markdown\n"
            f"{_MARK_CLOSE}"
        )
    lines.append(CONTEXT_CLOSE)
    return "\n".join(lines) + "\n\n"


_TITLE_REQUEST_RE = re.compile(r"\A[^\n]*\n\[\[LORO:title turn=[0-9A-Za-z-]+\]\]\n[^\n]*\n\[\[/LORO\]\]\s*")


def strip_context(text: str) -> str:
    """Remove the leading context blocks (knowledge, orchestrator, name request) from a stored user message."""
    result = legacy_markers.normalize(text)
    while True:
        stripped = result.lstrip()
        if stripped.startswith(CONTEXT_OPEN):
            end = stripped.find(CONTEXT_CLOSE)
            if end < 0:
                return result
            result = stripped[end + len(CONTEXT_CLOSE):].lstrip()
        elif found := _TITLE_REQUEST_RE.match(stripped):
            result = stripped[found.end():]
        else:
            return result


@dataclass(frozen=True)
class MemoryProposal:
    text: str
    scope: str
    category: str


@dataclass(frozen=True)
class SkillProposalMarker:
    name: str
    description: str
    content: str
    scope: str


def _parse_skill_body(body: str) -> tuple[str, str]:
    raw_lines = body.strip().splitlines()
    if not raw_lines:
        return "", ""
    first = raw_lines[0].strip()
    if first.lower().startswith("description:"):
        desc = first.split(":", 1)[1].strip()[:500]
        content = "\n".join(raw_lines[1:]).strip()
        return desc, content
    desc = first[:160]
    return desc, "\n".join(raw_lines).strip()


def extract_all_proposals(
    response: str, turn_id: str,
) -> tuple[str, list[MemoryProposal], list[SkillProposalMarker]]:
    """Take trailing validated memory and skill proposal blocks at the end of the answer."""
    response = legacy_markers.normalize(response)
    lines = response.rstrip().split("\n")
    memories: list[MemoryProposal] = []
    skills: list[SkillProposalMarker] = []
    end = len(lines)
    while end > 0 and lines[end - 1].strip() == _MARK_CLOSE:
        start = end - 2
        while (
            start >= 0
            and not _MARK_OPEN.match(lines[start].strip())
            and not _SKILL_OPEN.match(lines[start].strip())
            and lines[start].strip() != _MARK_CLOSE
        ):
            start -= 1
        if start < 0:
            break
        opener = lines[start].strip()
        body = "\n".join(lines[start + 1:end - 1]).strip()
        if "[[LORO" in body or _in_code_fence(lines[:start]):
            break
        m_mem = _MARK_OPEN.match(opener)
        if m_mem:
            turn, scope, category = m_mem.groups()
            if turn != turn_id or scope not in SCOPES or category not in CATEGORIES or not body or len(body) > MAX_TEXT:
                break
            memories.insert(0, MemoryProposal(text=body, scope=scope, category=category))
            end = start
            continue
        m_skill = _SKILL_OPEN.match(opener)
        if m_skill:
            turn, scope, name = m_skill.groups()
            desc, content = _parse_skill_body(body)
            if turn != turn_id or scope not in SCOPES or not desc or not content:
                break
            skills.insert(0, SkillProposalMarker(name=name, description=desc, content=content, scope=scope))
            end = start
            continue
        break
    if not memories and not skills:
        return response, [], []
    return "\n".join(lines[:end]).rstrip(), memories, skills


def extract_proposals(response: str, turn_id: str) -> tuple[str, list[MemoryProposal]]:
    """Backward-compatible wrapper returning only trailing memory proposals."""
    clean, memories, _ = extract_all_proposals(response, turn_id)
    return clean, memories


def _in_code_fence(lines: list[str]) -> bool:
    return sum(1 for line in lines if line.strip().startswith("```")) % 2 == 1


def progress_request() -> str:
    """Ask the agent to narrate long tasks: a hidden block, like the others."""
    return (f"{CONTEXT_OPEN}\n"
            + i18n.t("On long tasks, every few steps write one short line saying what you just did and what comes next; do not wait until the end.")
            + f"\n{CONTEXT_CLOSE}\n\n")


def title_request(turn_id: str) -> str:
    """Ask the agent, on a new conversation, for a name to end its answer with."""
    return i18n.t(
        "This conversation is new: end your answer with a name for it of at most 8 words, in the language of the "
        "conversation, in this block (it is hidden from the user and ignored if they already named it):"
    ) + f"\n[[LORO:title turn={turn_id}]]\n" + i18n.t("short name") + f"\n{_MARK_CLOSE}\n\n"


def extract_title(response: str, turn_id: str) -> tuple[str, str]:
    """The conversation name the agent put in its answer, and the answer without that block."""
    response = legacy_markers.normalize(response)
    pattern = re.compile(
        r"^[ \t]*\[\[LORO:title turn=" + re.escape(turn_id) + r"\]\][ \t]*\n(.{1,200}?)[ \t]*\n[ \t]*"
        + re.escape(_MARK_CLOSE) + r"[ \t]*$\n?",
        re.MULTILINE,
    )
    found = pattern.search(response)
    if not found:
        return response, ""
    title = " ".join(found.group(1).split()).strip(" \"'«»")
    return pattern.sub("", response).rstrip(), title[:80]


def state_request(turn_id: str, *, mcp: bool) -> str:
    """The short invitation to write down where a long task stands (only while the switch is on). With MCP it is a tool;
    without it, a hidden block at the end of the answer, read when the turn ends."""
    if mcp:
        text = i18n.t("In a long task, call loro_save_state when a phase ends, so the work can go on after a cut.")
        return f"{CONTEXT_OPEN}\n{text}\n{CONTEXT_CLOSE}\n\n"
    text = i18n.t("In a long task, when a phase ends, end your answer with this block so the work can go on after a cut "
                  "(it is hidden from the user; keep the JSON short):")
    return (f"{CONTEXT_OPEN}\n{text}\n[[LORO:state turn={turn_id}]]\n"
            '{"goal": "…", "done_when": [], "done": [], "failed": [], "next": "…", "notes": ""}\n'
            f"{_MARK_CLOSE}\n{CONTEXT_CLOSE}\n\n")


def extract_state(response: str, turn_id: str) -> tuple[str, dict[str, Any] | None]:
    """The task state the agent put at the end of its answer, and the answer without that block. A block of another
    turn (text pasted by the user) is left alone. None when there is no block or its JSON is not an object."""
    response = legacy_markers.normalize(response)
    pattern = re.compile(
        r"^[ \t]*\[\[LORO:state turn=" + re.escape(turn_id) + r"\]\][ \t]*\n([\s\S]{1,6000}?)\n[ \t]*"
        + re.escape(_MARK_CLOSE) + r"[ \t]*$\n?",
        re.MULTILINE,
    )
    found = pattern.search(response)
    if not found:
        return response, None
    try:
        payload = json.loads(found.group(1))
    except ValueError:
        payload = None
    return pattern.sub("", response, count=1).rstrip(), payload if isinstance(payload, dict) else None


def read_only_request(turn_id: str) -> str:
    """Tell an agent started beside other work of its project (C-32) that it only reads, and how to say it must write."""
    return (f"{CONTEXT_OPEN}\n"
            + i18n.t(
                "The project is busy with other work, so this turn runs in read-only mode: you may read files, search "
                "and answer, but not change anything. Files may be halfway through a change made by that work. If "
                "the request needs changing files, do not try: say it in one sentence (in Spanish: «Para hacer esto "
                "tengo que modificar archivos») and end your answer with this block, hidden from the user:")
            + f"\n[[LORO:needs_write turn={turn_id}]]\n{_MARK_CLOSE}\n{CONTEXT_CLOSE}\n\n")


def extract_needs_write(response: str, turn_id: str) -> tuple[str, bool]:
    """Whether a read-only turn said it needs to change files, and its answer without that block."""
    response = legacy_markers.normalize(response)
    pattern = re.compile(
        r"^[ \t]*\[\[LORO:needs_write turn=" + re.escape(turn_id) + r"\]\][ \t]*(?:\n[ \t]*"
        + re.escape(_MARK_CLOSE) + r"[ \t]*)?$\n?",
        re.MULTILINE,
    )
    if not pattern.search(response):
        return response, False
    return pattern.sub("", response).rstrip(), True
