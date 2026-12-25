"""Build a bounded, reviewable handoff without asking another model to summarize."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import i18n

_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----.*?-----END (?:[A-Z ]+ )?PRIVATE KEY-----", re.S),
    re.compile(r"(?i)\bBearer\s+[^\s'\"<>]+"),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16}|xox[a-z]-[A-Za-z0-9-]{15,})\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    re.compile(r"(?m)^\s*[A-Z][A-Z0-9_]*(?:TOKEN|KEY|SECRET|PASSWORD|CREDENTIAL)[A-Z0-9_]*\s*=\s*[^\n]+"),
    # Credentials inside URLs, HTTP Basic headers and JSON/YAML-style pairs.
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+@"),
    re.compile(r"(?i)\bBasic\s+[A-Za-z0-9+/=]{12,}"),
    re.compile(r"(?i)[\"']?\b[\w-]*(?:api[_-]?key|token|secret|password|passwd)[\w-]*[\"']?\s*[:=]\s*[\"']?[^\s\"',}]{6,}"),
)
_REDACTED = "[SECRETO OCULTO]"
SOURCE_NAMES = {"agy": "Antigravity", "codex": "Codex", "claude": "Claude Code", "opencode": "OpenCode",
                "orchestrator": "Orquestador"}


@dataclass(frozen=True)
class HandoffPackage:
    text: str
    redacted_count: int
    omitted_user_messages: int
    omitted_assistant_messages: int
    requires_review: bool


def redact_secrets(text: str, *, known_secrets: tuple[str, ...] = ()) -> tuple[str, int]:
    """Best-effort redaction; the caller must still show the final packet for review."""
    count = 0
    for secret in known_secrets:
        if secret and secret in text:
            count += text.count(secret)
            text = text.replace(secret, _REDACTED)
    for pattern in _SECRET_PATTERNS:
        text, matches = pattern.subn(_REDACTED, text)
        count += matches
    return text, count


def build_handoff_package(
    *,
    goal: str,
    source_engine: str,
    source_conversation_id: str,
    user_messages: list[str],
    assistant_messages: list[str],
    checklist: list[str] | None = None,
    attributed_files: list[str] | None = None,
    observed_files: list[str] | None = None,
    last_error: str = "",
    task_state: str = "",
    known_secrets: tuple[str, ...] = (),
    max_chars: int = 12_000,
) -> HandoffPackage:
    """Prioritize the user's objective and corrections; never silently omit them."""
    if max_chars < 1_000:
        raise ValueError("Handoff budget must be at least 1000 characters")
    if not goal.strip() or not source_engine or not source_conversation_id:
        raise ValueError("Goal and source conversation are required")

    def clean(value: str) -> str:
        return redact_secrets(value, known_secrets=known_secrets)[0].strip()

    # Redact all inputs before selecting/truncating, including material later omitted.
    cleaned_goal = clean(goal)
    users = [clean(message) for message in user_messages if message.strip()]
    assistants = [clean(message) for message in assistant_messages if message.strip()]
    steps = [clean(step) for step in (checklist or []) if step.strip()]
    attributed = [clean(path) for path in (attributed_files or []) if path.strip()]
    observed = [clean(path) for path in (observed_files or []) if path.strip()]
    error = clean(last_error)
    saved_state = clean(task_state)

    intro = (
        i18n.t("This is a handover between agents. Check the real state of files and Git before taking anything for granted. What the previous agent said are claims, not verified facts.\nSource: {}, conversation {}.\n", SOURCE_NAMES.get(source_engine, source_engine), source_conversation_id)
    )
    # The source identifier is data too; redact it if it happens to contain a secret.
    intro = clean(intro) + "\n"
    goal_budget = min(3_000, max_chars // 3)
    goal_truncated = len(cleaned_goal) > goal_budget
    if goal_truncated:
        cleaned_goal = cleaned_goal[:goal_budget] + i18n.t("… [goal truncated; review]")
    parts = [intro, i18n.t("Current goal:\n") + cleaned_goal]
    remaining = max_chars - len("\n\n".join(parts))

    omitted_users = 0
    if users:
        selected: list[str] = []
        allowance = max(0, min(remaining // 2, 4_000))
        for message in reversed(users):
            candidate = "- " + message
            if len(candidate) + 1 <= allowance:
                selected.append(candidate)
                allowance -= len(candidate) + 1
            else:
                omitted_users += 1
        if selected:
            parts.append(i18n.t("User corrections and decisions (latest at the end):\n") +
                         "\n".join(reversed(selected)))
        if omitted_users:
            parts.append(i18n.t("[Check: {} user messages left out for space]", omitted_users))

    def add_optional(title: str, lines: list[str] | str, limit: int) -> None:
        content = "\n".join("- " + line for line in lines) if isinstance(lines, list) else lines
        if not content:
            return
        available = max_chars - len("\n\n".join(parts)) - len(title) - 3
        if available <= 0:
            return
        parts.append(title + ":\n" + content[: min(limit, available)])

    add_optional(i18n.t("Observed steps"), steps, 1_200)
    add_optional(i18n.t("Files attributed to the turn"), attributed, 1_200)
    add_optional(i18n.t("Other observed changes; unknown author"), observed, 1_200)
    add_optional(i18n.t("Saved state of the task, written by the previous agent (check it against the code)"), saved_state, 1_600)
    add_optional(i18n.t("Last error or blocker"), error, 1_000)
    # Newest answers get the budget first, but they are shown in chronological order and numbered
    # so the receiving agent reads the story the way it happened.
    omitted_assistants = 0
    first_answer = len(parts)
    for message in reversed(assistants):
        before = len(parts)
        add_optional(i18n.t("Agent answer"), message, 1_500)
        if len(parts) == before:
            omitted_assistants += 1
    kept = parts[first_answer:]
    kept.reverse()
    parts[first_answer:] = [
        block.replace(i18n.t("Agent answer:"), i18n.t("Agent answer ({} of {}, the last is the most recent):", n, len(kept)), 1)
        for n, block in enumerate(kept, start=1)
    ]

    rendered = "\n\n".join(parts)
    # A very long source identifier or mandatory review note may exceed the cap.
    if len(rendered) > max_chars:
        rendered = rendered[:max_chars]
        goal_truncated = True
    # Report what the user actually sees, not secrets in material omitted by the budget.
    redacted_count = rendered.count(_REDACTED)
    return HandoffPackage(
        text=rendered,
        redacted_count=redacted_count,
        omitted_user_messages=omitted_users,
        omitted_assistant_messages=omitted_assistants,
        requires_review=goal_truncated or omitted_users > 0,
    )
