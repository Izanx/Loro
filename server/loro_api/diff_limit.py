"""The size limit of a diff sent to the clients, and the note added when it is cut."""

from __future__ import annotations

from . import i18n

DIFF_LIMIT = 60_000


def truncate_diff(text: str, limit: int = DIFF_LIMIT) -> str:
    """The diff as it is, or its first `limit` characters with a note saying it was cut (REV-032)."""
    return text if len(text) <= limit else text[:limit] + "\n" + i18n.t("... [diff truncated]")
