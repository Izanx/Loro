"""Continuity of the principal's conversation (C-48): history for a substitute principal, a fresh
conversation with a summary, compaction and the notices that record them."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from .. import i18n
from .models import ENGINE_NAMES, OrchestratorProfile
from .store import OrchestrationStore
from .turns import ChildTurn, RunChild


def history_text(messages: list[dict[str, Any]], limit: int = 14, each: int = 1500) -> str:
    """Recent orchestration history, for a substitute principal or a relay out of the orchestrator."""
    labels = {"user": i18n.t("User"), "principal": "Principal", "delegation": i18n.t("Task for the executor"),
              "report": i18n.t("Executor report"), "error": "Error", NOTICE_ROLE: "Loro",
              "waiting": i18n.t("Task waiting for others")}
    lines = []
    for m in messages[-limit:]:
        text = " ".join(str(m.get("text") or "").split())
        if len(text) > each:
            text = text[:each] + " […]"
        lines.append(f"- {labels.get(m.get('role', ''), m.get('role', ''))}: {text}")
    return "\n".join(lines)


def takeover_prompt(previous: str, reason: str, history: str, current: str) -> str:
    return (
        i18n.t("You continue as the principal agent of a Loro orchestration because {} {}. You have not seen the previous conversation; this is its recent history:\n{}\n\nCheck the real state of the folder before claiming anything and carry on from there. What needs attention now:\n{}", ENGINE_NAMES.get(previous, previous), reason, history, current)
    )


# C-48: what Loro did with the principal's conversation, kept as a message so it shows when reopened.
NOTICE_ROLE = "notice"
FRESH = "fresh"  # the next principal turn starts a new conversation with a summary
COMPACTED = "compacted"


def context_notice(store: OrchestrationStore, oid: str, kind: str, text: str, auto: bool = False) -> dict[str, Any]:
    """Save the notice and return its event (`context_notice`), the same for the live turn and the reopened one."""
    store.add_message(oid, NOTICE_ROLE, text, {"context": kind, "auto": auto})
    return {"type": "context_notice", "context": kind, "message": text, "auto": auto}


def fresh_start_pending(messages: list[dict[str, Any]]) -> bool:
    """A «continue in a new conversation» that the principal has not answered in its new conversation yet."""
    for m in reversed(messages):
        if m.get("role") == NOTICE_ROLE and (m.get("meta") or {}).get("context") == FRESH:
            return True
        if m.get("role") == "principal" or (m.get("role") == NOTICE_ROLE and (m.get("meta") or {}).get("context")):
            return False
    return False


def tasks_text(messages: list[dict[str, Any]], limit: int = 8, each: int = 400) -> str:
    """The orchestration's latest delegations and whether their report arrived: what is done and what is pending."""
    reported = {(m.get("meta") or {}).get("delegation_id") for m in messages if m.get("role") == "report"}
    lines = []
    for m in [m for m in messages if m.get("role") == "delegation"][-limit:]:
        meta = m.get("meta") or {}
        text = " ".join(str(m.get("text") or "").split())
        if len(text) > each:
            text = text[:each] + " […]"
        state = i18n.t("report received") if meta.get("delegation_id") in reported else i18n.t("no report yet")
        lines.append(f"- [{meta.get('executor_id') or meta.get('engine') or ''} · {state}] {text}")
    return "\n".join(lines)


def fresh_conversation_prompt(messages: list[dict[str, Any]], current: str) -> str:
    """C-48: the first turn of the principal in its new conversation; the same idea as a takeover."""
    tasks = tasks_text(messages)
    return i18n.t(
        "[Loro: you continue as the principal agent of this orchestration in a new conversation, because the "
        "previous one had grown too long. You have not seen it; this is its recent history:\n{}\n\nTasks given to "
        "the executors (latest first at the end):\n{}\n\nCheck the real state of the folder before claiming anything "
        "and carry on from there.]\n\n{}",
        history_text(messages), tasks or "-", current,
    )


def principal_context(messages: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """How full the principal's conversation is (meter) and the «long conversation» notice, after its last turn.
    A compaction or a new conversation empties both until the principal answers again."""
    for m in reversed(messages):
        meta = m.get("meta") or {}
        if m.get("role") == NOTICE_ROLE and meta.get("context") in (FRESH, COMPACTED):
            return None, None
        if m.get("role") == "principal" and (meta.get("context_usage") or not meta.get("round")):
            return meta.get("context_usage"), meta.get("compact_hint")
    return None, None


async def compact_principal(
    *,
    orchestration: dict[str, Any],
    profile: OrchestratorProfile,
    store: OrchestrationStore,
    run_child: RunChild,
    save: Callable[..., Awaitable[Any]],
) -> AsyncIterator[dict[str, Any]]:
    """C-48 «Compact»: the engine's own /compact in the principal's conversation, as in the chat.

    Only for engines that can (`context_hints.CAN_COMPACT`); the route checks it and that a conversation exists.
    """
    oid = orchestration["id"]
    yield {"type": "orchestration", "orchestration_id": oid, "title": orchestration["title"],
           "workdir": orchestration.get("workdir") or ""}
    turn = ChildTurn("principal", profile.principal, orchestration.get("principal_conversation_id"), "/compact",
                     uuid.uuid4().hex, 0, profile=profile)
    done, failure = None, None
    async for ev in run_child(turn):
        if ev["type"] == "done":
            done = ev
            continue
        if ev["type"] in {"error", "cancelled"}:
            failure = ev
            break
        if ev["type"] in {"status", "init"}:
            yield {**ev, "agent_role": "principal", "round": 0}
    if failure is not None or done is None:
        message = str((failure or {}).get("message") or i18n.t("The principal agent did not finish its turn."))
        await save(store.add_message, oid, "error", i18n.t("Could not compact the principal's conversation: {}", message),
                   {"role": "principal"})
        yield {**(failure or {"type": "error"}), "message": message, "agent_role": "principal", "orchestration_id": oid}
        return
    if done.get("conversation_id") and done["conversation_id"] != orchestration.get("principal_conversation_id"):
        await save(store.set_conversation, oid, "principal", str(done["conversation_id"]))
    notice = await save(context_notice, store, oid, COMPACTED, i18n.t("The principal's conversation was compacted."))
    yield notice
    yield {"type": "done", "response": notice["message"], "orchestration_id": oid, "conversation_id": oid,
           "rounds": 0, "usage": done.get("usage"), "context_notice": notice}
