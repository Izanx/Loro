"""The owner's answer to «it seems to repeat itself»: go on, tell the agent what to try instead, or stop (D4: Loro only
tells, the owner decides)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from ..knowledge_store import KnowledgeError
from ..prompt_queue import QueueRequest
from .context import ServerContext

logger = logging.getLogger("loro-api")
ACTIONS = ("continue", "redirect", "stop")
MAX_TEXT = 2000


class LoopAnswer(BaseModel):
    conversation_id: str = Field(default="", max_length=128)
    action: str = Field(default="", max_length=20)
    text: str = Field(default="", max_length=MAX_TEXT)


def register(app: FastAPI, ctx: ServerContext) -> None:
    runs = ctx.runs
    queue = ctx.prompt_queue
    store = ctx.knowledge_store

    def dead_end(slot: Any, instead: str) -> None:
        """What was tried and did not work, as a PENDING memory «descartado»: the owner approves it or not, like any
        proposal an agent makes. Never active by itself."""
        notice = slot.runtime.get("loop_notice") or {}
        tried = str(notice.get("command") or "")
        if not tried:
            return
        failed = str(slot.runtime.get("loop_tail") or "")
        text = f"Se intentó: {tried}" + (f" · Falló porque: {failed}" if failed else "") + (f" · En su lugar: {instead}" if instead else "")
        try:
            store.add(
                text[:2000], scope="project", project=str(slot.origin), category="descartado",
                origin=f"agent:{slot.engine}", pending=True, source_engine=slot.engine,
                source_conversation_id=str(slot.conversation_id or "") or None,
            )
        except KnowledgeError as exc:  # a similar one is already waiting, or the text looks like a secret
            logger.info("The dead end of a loop was not kept as a proposal: %s", exc)

    async def redirect(slot: Any, text: str) -> str:
        """Hands the owner's words to the agent: into the turn that goes on when the engine listens (Claude, in a turn that
        reads its input), or else the turn is stopped and starts again with them."""
        hear = getattr(ctx.get_adapter(slot.engine), "hear", None)
        if hear is not None and await hear(slot.runtime, f"The owner says: {text}"):
            return "live"
        item = QueueRequest(
            id=uuid.uuid4().hex, prompt=text, engine=slot.engine, workdir=str(slot.origin),
            conversation_id=str(slot.conversation_id or "") or None)
        queue.add(item)
        await queue.send_now(item.id, stop=True)
        return "restarted"

    @app.post("/runs/current/loop")
    async def answer_loop(req: LoopAnswer) -> dict[str, Any]:
        if req.action not in ACTIONS:
            raise HTTPException(status_code=400, detail="Unknown action")
        text = req.text.strip()
        if req.action == "redirect" and not text:
            raise HTTPException(status_code=400, detail="Say what to try instead")
        slot = ctx.slots.of_conversation(req.conversation_id) if req.conversation_id else None
        if slot is None:
            raise HTTPException(status_code=404, detail="No turn is running in that conversation")
        answer: dict[str, Any] = {"ok": True, "action": req.action}
        if req.action != "continue":
            await asyncio.to_thread(dead_end, slot, text)
        slot.runtime["loop_notice"] = None  # answered: the card goes
        slot.runtime.pop("loop_tail", None)
        if req.action == "stop":
            answer["cancelled"] = await runs.cancel_chat(req.conversation_id)
        elif req.action == "redirect":
            answer["delivered"] = await redirect(slot, text)
        return answer



