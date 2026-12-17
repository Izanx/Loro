"""Compatibility (C-72): marks written before VoxNode was renamed Loro.

Saved conversations and engine sessions resumed from before the rename still carry the old opening and
closing marks, and an agent may copy them. Every reader turns them into the new ones before looking for
marks; Loro itself only writes `[[LORO:…]]`.
"""

from __future__ import annotations

OLD_OPEN = "[[VOXNODE:"  # compat: opening mark before the rename
OLD_CLOSE = "[[/VOXNODE"  # compat: closing mark before the rename


def normalize(text: str) -> str:
    """The text with the old marks written as the new ones; untouched when it has none."""
    if OLD_OPEN not in text and OLD_CLOSE not in text:
        return text
    return text.replace(OLD_OPEN, "[[LORO:").replace(OLD_CLOSE, "[[/LORO")
