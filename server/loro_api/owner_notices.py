"""Notices for the owner about something an agent left waiting for a decision (C-54).

Memory and skill proposals already reach the chat with the turn's `done`. Anything else an agent proposes
(an orchestrator profile; later, a capability to mark «Yes») travels the same way as one generic notice:
`{"kind", "title", "id"}` in the `done` event's `owner_notices`. The clients write the sentence in their
language from the kind and open the screen where it is reviewed; Activity counts what is still pending.
"""

from __future__ import annotations

from typing import Any

ORCHESTRATOR_PROFILE = "orchestrator_profile"  # reviewed in Set up → orchestrator, «Pending proposals»
KEY = "owner_notices"  # the `done` event field that carries them
TITLE_LIMIT = 120


def owner_notice(kind: str, title: str, ref: str = "") -> dict[str, Any]:
    """One notice: what kind of thing waits (`kind`), its name (`title`) and its id where it is reviewed (`ref`)."""
    return {"kind": kind, "title": " ".join(str(title or "").split())[:TITLE_LIMIT], "id": ref}


def merge_notices(*groups: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Every notice once (same kind and id), in order: a turn may repeat what an earlier one said."""
    seen: set[tuple[str, str, str]] = set()
    merged: list[dict[str, Any]] = []
    for group in groups:
        for notice in group or []:
            if not isinstance(notice, dict):
                continue
            key = (str(notice.get("kind") or ""), str(notice.get("id") or ""), "" if notice.get("id") else str(notice.get("title") or ""))
            if key in seen:
                continue
            seen.add(key)
            merged.append(notice)
    return merged
