"""Asking the owner, with the usual permission card, before one of Loro's own tools acts.

When the owner chose safe mode or «accept edits» the engine asks before it runs commands, but Loro's MCP tools are
pre-approved in the engine (otherwise it could not call them at all). So the tool itself asks: it puts a
`permission_request` in the turn's events (the clients already know that card) and waits for `/chat/permission`.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from . import i18n
from .mcp_grants import McpGrant

ASK_WAIT_SECONDS = 600  # the engine waits for a tool up to ENGINE_TOOL_WAIT_SECONDS; the owner may be away a while
_KEY = "loro_tool_permissions"


async def ask_owner(grant: McpGrant, tool: str, title: str, detail: str) -> tuple[bool, str]:
    """(approved, what the owner said when refusing). Refused when nobody can be asked or nobody answers in time."""
    runtime, live = grant.runtime, grant.live_run
    if runtime is None or live is None:
        return False, i18n.t("Nobody can be asked about it in this turn.")
    request_id = f"loro-{uuid.uuid4().hex[:12]}"
    nonce = uuid.uuid4().hex
    answer: asyncio.Future[tuple[bool, str]] = asyncio.get_running_loop().create_future()
    waited = 0.0
    while runtime.get("pending_permission_id") and waited < ASK_WAIT_SECONDS:  # one card on screen at a time
        await asyncio.sleep(0.5)
        waited += 0.5
    if runtime.get("pending_permission_id"):
        return False, i18n.t("The owner was busy with another request.")
    runtime.setdefault(_KEY, {})[request_id] = answer
    runtime.update(pending_permission_id=request_id, pending_permission_nonce=nonce,
                   status=i18n.t("Waiting for approval…"))
    await live.push({"type": "permission_request", "request_id": request_id, "request_nonce": nonce,
                     "tool_name": tool, "detail": detail[:300], "title": title, "full": detail[:2000],
                     "turn_id": grant.turn_id})
    try:
        approved, why = await asyncio.wait_for(answer, ASK_WAIT_SECONDS)
        code = ""
    except TimeoutError:
        approved, why, code = False, i18n.t("The owner did not answer in time."), "unanswered"
    finally:
        runtime.get(_KEY, {}).pop(request_id, None)
        if runtime.get("pending_permission_id") == request_id:
            runtime.update(pending_permission_id=None, pending_permission_nonce=None)
            if released := runtime.get("permission_answered"):
                released()  # the engine's own requests that waited behind this card go on screen now
    await live.push({"type": "permission_resolved", "request_id": request_id, "approved": approved,
                     **({"code": code} if code else {}), "turn_id": grant.turn_id})
    return approved, why


def answer_tool_permission(runtimes: list[dict[str, Any]], request_id: str, approved: bool, explanation: str) -> bool:
    """A decision for a card made by `ask_owner`: wake the tool that waits for it."""
    for runtime in runtimes:
        waiting = (runtime.get(_KEY) or {}).get(request_id)
        if waiting is not None and not waiting.done():
            waiting.set_result((approved, explanation))
            return True
    return False
