"""Classify why an agent turn failed, so clients can offer "continue with another engine".

Two kinds of evidence, strongest first:
1. Structured: the engine's latest quota snapshot says a window has 0 % left.
2. Text: known wording of each CLI's limit errors.

The Claude and agy patterns include observed failures (see the development journal in
docs/design/tareas-relevo-memoria.md). Extend the tests whenever another engine emits a
previously unseen limit message.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal

ErrorKind = Literal["quota", "auth", "other", "unknown"]

_QUOTA_PATTERNS = [
    r"usage limit",                      # Codex / Claude Code ("You've hit your usage limit", "usage limit reached")
    r"limit reached",                    # Claude Code ("5-hour limit reached ∙ resets 3pm")
    r"you(?:'|’)?ve hit your (?:\d+[- ]hour|weekly|daily) limit",  # Claude Code: "You've hit your 5-hour limit"
    r"rate[ _-]?limit(ed)?",             # generic / OpenCode providers
    r"resource[ _-]?exhausted",          # Gemini / agy (gRPC RESOURCE_EXHAUSTED)
    r"(?<![\w./-])quota(?![\w./-])",     # Gemini / agy, generic (not «src/quota.ts» or «my-quota»)
    r"(?:http|status|code|error)\D{0,3}429\b|\b429 too many",  # HTTP Too Many Requests (not «line 429»)
    r"too many requests",
    r"out of (credits|tokens)",
    r"exceed (?:your )?available credits|insufficient credits",  # OpenRouter via OpenCode ("…add credits.")
    r"ai credits balance is too low",    # agy CLI
    r"insufficient[_ ]quota",            # OpenAI API keys
    r"cuota (agotada|excedida)",
    r"l[ií]mite de uso",
]
_AUTH_PATTERNS = [
    r"\b401\b", r"unauthori[sz]ed", r"not logged in", r"please (log|sign) ?in", r"invalid api key",
    r"authentication (failed|required)", r"login required", r"token (has )?expired",
]
# Failures that say what went wrong and are not about quota (a bad flag, an unknown model).
_CONFIG_PATTERNS = [
    r"invalid model", r"conflicts with", r"is not supported", r"unknown (option|flag|model|argument)",
    r"unrecognized (option|argument)", r"no such file", r"not found",
]
_QUOTA_RE = re.compile("|".join(_QUOTA_PATTERNS), re.IGNORECASE)
_AUTH_RE = re.compile("|".join(_AUTH_PATTERNS), re.IGNORECASE)
_CONFIG_RE = re.compile("|".join(_CONFIG_PATTERNS), re.IGNORECASE)
# The maker's safety checks stopped the answer (Codex: «flagged for possible cybersecurity risk»; Anthropic: a refusal).
_SAFETY_RE = re.compile(r"flagged for possible|cyber ?security risk|usage polic(?:y|ies)|safety (?:filter|system|check)s?"
                        r"|stop_reason\W{0,3}refusal", re.IGNORECASE)
SAFETY_CUT = ("The engine's maker stopped this answer with its safety checks; it is not a Loro error. Rephrase the "
              "request, or continue it with another engine.")


def safety_explained(message: str) -> str:
    """The error of a turn the maker's safety checks stopped, with what happened said first in the owner's language."""
    from . import i18n

    said = i18n.t(SAFETY_CUT)
    if not _SAFETY_RE.search(message or "") or (message or "").startswith(said):
        return message
    return f"{said}\n\n{message}"

_FAMILIES = {"claude": "claude", "gpt": "gpt", "gemini": "gemini", "o1": "gpt", "o3": "gpt", "o4": "gpt"}


def _in_scope(quota: dict[str, Any], model: str) -> bool:
    """A window limited to one model family ("opus") only applies when that family is the one asked for.

    An unknown or default model is not assumed to be that family, so such a window never blocks it.
    """
    scope = str(quota.get("model_scope") or "").casefold()
    return not scope or scope in model.casefold()


def _percent(quota: dict[str, Any]) -> int | None:
    """The window's remaining percent, or None when it is missing or out of 0–100."""
    try:
        value = int(quota["remaining_percent"])
    except (KeyError, TypeError, ValueError):
        return None
    return value if 0 <= value <= 100 else None


def _applicable(scoped: list[dict[str, Any]], engine: str, model: str) -> list[dict[str, Any]]:
    """Windows of `scoped` (already filtered to the model's scope) that bear on `model`'s number."""
    applicable = scoped
    # OpenCode only reports the OpenRouter key: it says nothing about models from other providers.
    if engine == "opencode" and not model.casefold().startswith("openrouter/"):
        applicable = [q for q in scoped if not str(q.get("group") or "").startswith("OpenRouter")]
    groups = {str(q.get("group") or "").casefold() for q in scoped}
    if engine == "agy" and len(groups) > 1:
        name = model.casefold()
        family = next((f for prefix, f in _FAMILIES.items() if name.startswith(prefix)), "")
        compact = re.sub(r"[^a-z0-9]", "", name)
        applicable = []
        for quota in scoped:
            group = str(quota.get("group") or "").casefold()
            group_compact = re.sub(r"[^a-z0-9]", "", group)
            if (family and family in group) or (compact and group_compact and (compact in group_compact or group_compact in compact)):
                applicable.append(quota)
    return applicable


def remaining_quota_percent(quotas: Iterable[dict[str, Any]], engine: str, model: str) -> int | None:
    """Tightest remaining window that applies to `model`; None when unknown.

    agy reports separate groups ("Gemini Models", "Claude and GPT models"): only the group of
    the model's family applies, and an unknown family stays unknown instead of borrowing another
    group's numbers. A window of a single model family (Claude's weekly Opus) only applies to it.
    """
    scoped = [q for q in quotas or [] if _in_scope(q, model)]
    values = [p for q in _applicable(scoped, engine, model) if (p := _percent(q)) is not None]
    return min(values) if values else None


HARD_FLOOR_PERCENT = 5  # a nearly empty window of any length still blocks


def _window_rank(window: Any) -> float:
    """Length of a window label ("5h", "3d", "Semanal") in hours; unknown labels sort last."""
    text = str(window or "").strip().casefold()
    if text in {"semanal", "weekly"}:
        return 7 * 24.0
    if text in {"diaria", "diario", "daily"}:
        return 24.0
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(m|min|mins|minutes?|h|hrs?|hours?|d|days?)", text)
    if not match:
        return float("inf")
    unit = match.group(2)
    hours = 1 / 60 if unit.startswith("m") else 24 if unit.startswith("d") else 1
    return float(match.group(1)) * hours


def limiting_quota(quotas: Iterable[dict[str, Any]], engine: str, model: str) -> dict[str, Any] | None:
    """The window that decides `model`'s number, as the quota list gives it; None when no window counts.

    This is the one rule for «which quota counts». The shortest window (e.g. Codex's 5 h) says whether
    the agent can work *now*; a long window (weekly) at 7 % must not rule it out while the short one is
    nearly full. A window at or below HARD_FLOOR_PERCENT still blocks, so a really exhausted week is
    never ignored. With several groups (agy) or unlabeled windows the tightest window is the one.
    """
    scoped = [q for q in quotas or [] if _in_scope(q, model)]
    counted = [(p, q) for q in _applicable(scoped, engine, model) if (p := _percent(q)) is not None]
    if not counted:
        return None
    tightest = min(counted, key=lambda pair: pair[0])
    if tightest[0] <= HARD_FLOOR_PERCENT:
        return tightest[1]
    ranked = [(p, q) for p, q in counted if _window_rank(q.get("window")) != float("inf")]
    if not ranked or len({q.get("group") for q in scoped}) > 1:
        return tightest[1]  # unlabeled or multi-group (agy) readings: keep the tightest window
    return min(ranked, key=lambda pair: _window_rank(pair[1].get("window")))[1]


def effective_quota_percent(quotas: Iterable[dict[str, Any]], engine: str, model: str) -> int | None:
    """What the orchestrator uses to rank and gate executors: the percent of `limiting_quota`."""
    window = limiting_quota(quotas, engine, model)
    return _percent(window) if window is not None else None


def counting_quota(quotas: Iterable[dict[str, Any]], engine: str, model: str) -> dict[str, Any]:
    """The fields that `/usage` and `/usage/all` send clients: the number that counts and its window.

    `available_percent` is None when no window counts; `limiting` is a copy of that window (group,
    window, remaining_percent, reset_at), so clients show the server's number and never apply the rule.
    """
    window = limiting_quota(quotas, engine, model)
    return {
        "available_percent": _percent(window) if window is not None else None,
        "limiting": dict(window) if window is not None else None,
    }


def exhausted_reset(quotas: Iterable[dict[str, Any]], engine: str, model: str, now: datetime) -> str:
    """When the model can work again by the quota reading (C-59): the latest future reset among its exhausted
    windows (a 5 h and a weekly at 0 % both have to come back), as given; "" when no exhausted window says it."""
    scoped = [q for q in quotas or [] if _in_scope(q, model)]
    resets: list[tuple[datetime, str]] = []
    for quota in _applicable(scoped, engine, model):
        text = str(quota.get("reset_at") or "")
        if _percent(quota) != 0 or not text:
            continue
        try:
            when = datetime.fromisoformat(text)
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.astimezone()  # a reading without zone is local time
        if when > now:
            resets.append((when, text))
    return max(resets)[1] if resets else ""


def classify_error(
    message: str, quota_snapshot: Iterable[dict[str, Any]] | None = None, *, engine: str = "", model: str = "",
) -> ErrorKind:
    """Return why a turn failed. The error text decides first; the quota snapshot (only the
    windows that apply to the model used) is evidence only when the text says nothing specific."""
    text = message or ""
    if _QUOTA_RE.search(text):
        return "quota"
    if _AUTH_RE.search(text):
        return "auth"
    if _CONFIG_RE.search(text):
        return "other"
    remaining = remaining_quota_percent(quota_snapshot or [], engine, model)
    if remaining is not None and remaining <= 0:
        return "quota"
    return "other" if text.strip() else "unknown"


# Tools whose use means the turn may already have changed something on disk.
EFFECT_TOOLS = {"run_command", "edit_file", "write_file", "write_to_file", "replace_file_content"}


def had_side_effects(events: Iterable[dict[str, Any]]) -> bool:
    """True if the turn ran commands or edited files before ending (used by relays)."""
    return any(
        ev.get("type") == "status" and ev.get("state") == "tool" and ev.get("tool_name") in EFFECT_TOOLS
        for ev in events
    )
