"""A turn's working copy and its read-only variant: creating the copy, binding it, its draft and the notices that say so.

One of the steps of a turn (REV-057): the turn core asks here instead of knowing how copies work.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
from typing import Any

from . import i18n, team_posts, worktree_include, worktrees
from .config import ConfigManager
from .conversation_copies import Copy, CopyStore
from .knowledge_context import extract_needs_write

logger = logging.getLogger("loro-api")


def sandbox_refusal() -> dict[str, Any]:
    return {"error_kind": "sandbox_fixed", "can_copy": True, "message": i18n.t(
        "The sandbox is on and this conversation started in the project folder, so its changes cannot be kept "
        "apart: the engine ties a conversation to its folder. You can continue in a new conversation that works "
        "in a copy and gets this history, or turn the sandbox off.")}


def read_only_notice() -> dict[str, Any]:
    """The step that says this answer runs beside other work of the project, and what that means."""
    return {"type": "status", "state": "tool", "tool_name": "read_only_turn", "step_index": 9001,
            "step_state": "DONE", "detail": i18n.t(
                "The project is busy with other work, so this answer only reads. It may read files that work "
                "is changing halfway.")}


async def read_only_outcome(ev: dict[str, Any], answer: str, turn_id: str, project: str) -> dict[str, Any]:
    """A read-only turn ends: when the agent said it needs to change files, the clients offer what to do."""
    response = str(ev.get("response") or "") or answer
    clean, needs_write = extract_needs_write(response, turn_id)
    ev = {**ev, "read_only": True}
    if not needs_write:
        return ev
    can_copy = await asyncio.to_thread(worktrees.repo_root, project) is not None
    return {**ev, "response": clean, "needs_write": True, "can_copy": can_copy}


def included_lines(copy: Copy) -> list[str]:
    """What `.worktreeinclude` and `copy.shared` brought into the copy, and what they could not (task 63)."""
    lines = []
    if copy.copied:
        lines.append(i18n.t("Copied into the copy: {}.", ", ".join(copy.copied)))
    if copy.shared:
        lines.append(i18n.t("Shared with the project (what is installed there changes the original too): {}.",
                            ", ".join(copy.shared)))
    if copy.skipped:
        lines.append(i18n.t("Not copied: {}.", ", ".join(
            f"{item[0]} ({worktree_include.reason_text(item[1] if len(item) > 1 else '')})" for item in copy.skipped)))
    return lines


class TurnCopies:
    """The working copies turns run in (CONV-06), as a turn sees them."""

    def __init__(self, cfg_mgr: ConfigManager, copies: CopyStore) -> None:
        self.cfg_mgr = cfg_mgr
        self.copies = copies

    async def new_copy(self, folder: str) -> Copy | None:
        """A working copy of that project, or None when it cannot have one (no Git)."""
        if await asyncio.to_thread(worktrees.repo_root, folder) is None:
            return None
        try:
            return await asyncio.to_thread(self.copies.create, folder)
        except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
            logger.warning("Could not create a working copy", exc_info=True)
            return None

    def copy_notice(self, copy: Copy | None = None) -> dict[str, Any]:
        detail = (i18n.t("Its changes are left in a Git branch for you to review and merge.")
                  if self.cfg_mgr.config.copy_changes == "branch" else
                  i18n.t("Its changes reach the project when you apply them."))
        if copy is not None:
            detail = " ".join([detail, *included_lines(copy)])
        return {"type": "status", "state": "tool", "tool_name": "separate_copy", "step_index": 9000,
                "step_state": "DONE", "detail": detail}

    async def bind_copy(self, copy: Copy, conversation_id: str, engine_id: str) -> None:
        copy.conversation_id, copy.engine = conversation_id, engine_id
        await asyncio.to_thread(self.copies.save, copy)

    async def with_draft(self, ev: dict[str, Any], copy: Copy) -> dict[str, Any]:
        draft = await asyncio.to_thread(self.copies.draft, copy)
        # A post's changes are judged first (its mandate, the auditor): `routes/schedules.py` leaves them in the branch.
        if draft and self.cfg_mgr.config.copy_changes == "branch" and not team_posts.is_sealed(copy.root):
            if await asyncio.to_thread(self.copies.to_branch, copy):
                draft = await asyncio.to_thread(self.copies.in_branch, copy)
            else:  # approving them here still works
                draft = {**draft, "branch_failed": True}
        # The engine travels along: «Review» from another chat opens the conversation with its own engine.
        return {**ev, "sandbox": draft, "engine": ev.get("engine") or copy.engine} if draft else ev

    async def drop_unused(self, copy: Copy) -> None:
        """A turn that never got a conversation and changed nothing leaves no copy behind."""
        if not copy.conversation_id and not await asyncio.to_thread(self.copies.draft, copy):
            await asyncio.to_thread(self.copies.drop, copy)
