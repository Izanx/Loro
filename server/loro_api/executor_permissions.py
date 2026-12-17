"""Permissions a delegated executor asks for in safe mode (72): they reach the owner, never the principal.

The executor's CLI asks as it does in a chat; its request is tagged with the executor's engine and task and goes
into the orchestration's events (a card in the chat, a row of the team board, «Waiting for you»). Only the owner's
clients answer it, through the same endpoint as any permission. One nobody answers within the abandonment time
is denied, and the executor is told why, so the task goes on without that action instead of hanging.
"""

from __future__ import annotations

import asyncio
from typing import Any

from . import engine_manifests, i18n, live_run
from .server_shared import logger, send_permission_decision

ASKER = "permission_asker"  # the runtime key: who asks, while its executor works
UNANSWERED = "unanswered"  # the `code` of a permission denied because nobody answered in time

# For the agent, not the owner: what it reads when its request is denied this way (CLIs that can hear a reason).
UNANSWERED_EXPLANATION = (
    "Nobody answered this permission request within {} seconds, so Loro denied it. Do not ask again for the "
    "same action: go on without it if you can, and say in your report what you could not do and why it was needed."
)


def tag(ev: dict[str, Any], runtime: dict[str, Any], *, engine: str, orchestration_id: str, delegation_id: str,
        order: int) -> dict[str, Any]:
    """The request as the clients get it, and who asks remembered in the executor's runtime for «Waiting for you»."""
    runtime[ASKER] = {
        "engine": engine, "orchestration_id": orchestration_id, "delegation_id": delegation_id, "order": order,
        "title": str(ev.get("title") or ""), "detail": str(ev.get("detail") or ""),
    }
    return {**ev, "executor_engine": engine, "delegation_id": delegation_id or ev.get("delegation_id") or "",
            "ask_order": order}


def asking(runtimes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The executor runtimes waiting for the owner, in the order their tasks started (72: several at once)."""
    found = [r for r in runtimes if r.get("pending_permission_id") and isinstance(r.get(ASKER), dict)]
    return sorted(found, key=lambda r: int(r[ASKER].get("order") or 0))


def inbox_item(runtime: dict[str, Any]) -> dict[str, Any]:
    """Its row in «Waiting for you», in the language of whoever asks."""
    asker = runtime[ASKER]
    engine = str(asker.get("engine") or "")
    what = str(asker.get("title") or asker.get("detail") or "")
    return {
        "kind": "permission",
        "title": i18n.t("The {} executor asks for permission", engine_manifests.NAMES.get(engine, engine)),
        "detail": what[:120],
        "conversation_id": asker.get("orchestration_id") or None,
        "engine": "orchestrator",
        "executor_engine": engine,
        "delegation_id": asker.get("delegation_id") or "",
        "request_id": str(runtime.get("pending_permission_id") or ""),
    }


async def deny_when_unanswered(runtime: dict[str, Any], request_id: str) -> bool:
    """After the abandonment time, deny the request if it is still the one waiting; True when it did."""
    waited = live_run.ABANDONED_PERMISSION_SECONDS
    await asyncio.sleep(waited)
    if not request_id or runtime.get("pending_permission_id") != request_id:
        return False  # answered, withdrawn or the executor ended
    logger.warning("Denying an executor permission nobody answered for %ss", waited)
    return await send_permission_decision([runtime], False, request_id,
                                          explanation=UNANSWERED_EXPLANATION.format(int(waited)), code=UNANSWERED)
