"""«Branch from here» (CONV-08): the conversation up to a message, as a file the new one starts from."""

from __future__ import annotations

from collections.abc import Sequence

from . import i18n
from .handoff import redact_secrets

MAX_CHARS = 50_000


def branch_context(messages: Sequence[tuple[str, str]], known_secrets: tuple[str, ...] = ()) -> str:
    """What was said up to the branch point, secrets blanked. When it is too long the oldest goes first."""
    intro = i18n.t(
        "This conversation branches from an earlier one: below is what was said up to that point. "
        "Files may have changed since, so check them before taking anything for granted."
    )
    names = {"user": i18n.t("User"), "assistant": i18n.t("Assistant")}
    blocks: list[str] = []
    used = len(intro)
    for role, text in reversed(list(messages)):
        clean = redact_secrets(text, known_secrets=known_secrets)[0].strip()
        if role not in names or not clean:
            continue
        block = f"## {names[role]}\n\n{clean}"
        if used + len(block) > MAX_CHARS:
            if not blocks:
                blocks.append(block[: MAX_CHARS - used] + "…")
            blocks.append(i18n.t("[Older messages left out]"))
            break
        blocks.append(block)
        used += len(block)
    return "\n\n".join([intro, *reversed(blocks)]) + "\n"
