"""Scheduled tasks: running them when due and their CRUD."""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
import time
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from .. import (
    audit,
    conversation_copies,
    engine_manifests,
    i18n,
    makers,
    secretary,
    team_posts,
    team_templates,
    team_triggers,
    worktrees,
)
from .. import cross_review as adversary
from ..adapters.base import set_voice_mode
from ..day_after import CHEAP_MODELS, CrossReviewRefused, DayAfter, independent, pick_engine
from ..engine_canary import Canary
from ..knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN
from ..notify_webhook import send as send_notice
from ..request_body import json_object
from ..scheduler import first_line, is_quiet, project_fingerprint, quiet_request
from ..schemas import QuotaResumeRequest, ScheduleRequest, ScheduleToggle
from ..server_shared import logger
from ..task_state import valid_conversation_id, valid_engine_id
from ..team_history import used_tokens
from .context import ServerContext

SECONDS_PER_MINUTE = 60  # a post's time limit is in minutes (a test shortens the minute)
STOP_WAIT_STEPS = 50  # of 0.1 s: how long «stop» waits for the run to end
# Engines whose model list is read from the engine itself: only there can Loro tell a model is gone (Claude's list
# is Loro's own aliases, and a full model id the owner typed would look gone).
LIVE_MODEL_LISTS = ("agy", "codex", "opencode")
MODEL_LIST_KEEP = 3600.0
APPLY_WAIT_ROUNDS = 120  # half seconds a post's own turn may take to let go of its copy before applying by itself
NOT_STARTED_ROUNDS = 20  # rounds of 30 seconds a due task may be refused before it moves on and says so


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    copies = ctx.copies
    ensure_registered_project = ctx.ensure_registered_project
    launch = ctx.runs.launch
    reserve_slot = ctx.runs.reserve_slot
    schedule_results = ctx.schedule_results
    schedules = ctx.schedules
    history = ctx.team_history
    stream_turn_events = ctx.turns.stream_turn_events
    get_adapter = ctx.get_adapter

    async def release_unused_copy(copy: Any, engine: str, keep: bool, name: str = "") -> None:
        """A task runs in its own copy so it never meets the owner's work. If it changed nothing, the copy goes when it
        ends: answering its report afterwards must not take the owner into a separate copy without a word (21-dic).
        Kept when the task goes on in the same conversation every time, or when the engine's conversations belong to
        a folder (they could not be resumed outside the copy)."""
        if copy is None or keep or getattr(getattr(get_adapter(engine), "capabilities", None), "keeps_workdir", False):
            return
        if await asyncio.to_thread(copies.offered, copy) is None:
            saved = await asyncio.to_thread(copies.drop, copy)
            if saved is not None:  # nothing was offered because it could not be read, not because nothing changed
                await asyncio.to_thread(schedule_results.add, i18n.t("The changes of {} could not be read", name or engine),
                                        i18n.t("Nothing was lost: its work is kept in {}", saved), None, engine)

    async def gather_report(task: dict[str, Any]) -> dict[str, Any]:
        """What the secretary's report says, read from what Loro already knows: no engine is asked anything but
        its quota (the same short reading the quota bar makes)."""
        inbox = await ctx.activity.inbox_items()
        tasks = await asyncio.to_thread(schedules.all)
        engines = sorted(available_engines())
        found = await asyncio.gather(*(ctx.usage.quota_remaining(engine, "") for engine in engines),
                                     return_exceptions=True)
        quotas = {engine: value if isinstance(value, int) else None for engine, value in zip(engines, found, strict=True)}
        return secretary.gather(task, inbox, tasks, quotas, engine_manifests.NAMES)

    for cut in schedules.cut_short():
        if team_posts.is_post(cut):  # its card and its history say so (ORQ-11)
            history.ran(cut["id"], model=str(cut.get("model") or ""), outcome="failed",
                        summary=i18n.t("Loro was restarted while it ran"))

    working: set[str] = set()  # the tasks whose turn is going on now: the team's cards show them at work
    running: list[tuple[str, Any]] = []  # (task, slot) from the moment it has one, so the owner can stop it

    async def stop_working(task_id: str) -> bool:
        """Stops the run of a task that is going on, and waits a little for it to end: the list read next says so."""
        mine = [entry for entry in running if entry[0] == task_id]
        if not mine:
            return False
        for _, slot in mine:
            await ctx.runs.cancel_run(slot)
        for _ in range(STOP_WAIT_STEPS):
            if not any(entry is one for one in mine for entry in running):
                break
            await asyncio.sleep(0.1)
        return True

    def update_if_there(task_id: str, **fields: Any) -> None:
        """A task the owner deleted while it worked has nothing left to update: that must not break its turn (B8)."""
        with contextlib.suppress(KeyError):
            schedules.update(task_id, **fields)

    async def tell_report(task: dict[str, Any], text: str, facts: dict[str, Any] | None, cid: str | None) -> None:
        """A post's report: a note in «Waiting for you» (replacing its previous one), kept on its card, and the
        phone notice unless the post turned it off (only that it reported, never what it says)."""
        text = team_posts.report_text(text)
        name = str(task.get("name") or "")
        title = i18n.t("{} reported", name)
        voice = team_posts.report(task.get("report"))["voice"]
        await asyncio.to_thread(schedule_results.add, title, first_line(text), cid, task["engine"],
                                source=str(task["id"]), speech=f"{title}.\n{text.strip()}"[:secretary.REPORT_SPEAK] if voice else "")
        kept = secretary.remembered(text, facts, datetime.now())
        await asyncio.to_thread(update_if_there, task["id"], **kept)
        if cfg_mgr.config.notify_webhook_url and team_posts.report(task.get("report"))["notify"]:
            await send_notice(cfg_mgr.config.notify_webhook_url, title)

    model_lists: dict[str, tuple[float, set[str]]] = {}

    async def model_gone(engine: str, model: str) -> bool:
        """The engine itself lists its models and that one is no longer there (a failure to list says nothing)."""
        if not model or engine not in LIVE_MODEL_LISTS:
            return False
        kept = model_lists.get(engine)
        if kept is None or time.monotonic() - kept[0] > MODEL_LIST_KEEP:
            try:
                listed = await asyncio.wait_for(get_adapter(engine).list_models(cfg_mgr.config), timeout=12)
            except Exception:  # noqa: BLE001 - not knowing is not «gone»
                return False
            kept = (time.monotonic(), {str(item.get("id") or "") for item in listed} - {""})
            model_lists[engine] = kept
        ids = kept[1]
        if len(ids) <= 1:  # only the default: the engine's catalogue could not be read
            return False
        return model not in ids and model.split("@")[0] not in {item.split("@")[0] for item in ids}

    async def keep_model(task: dict[str, Any]) -> dict[str, Any]:
        """A post whose model is gone uses the engine's default and says so; its autonomy, granted to the old
        model, waits until the owner grants it again (a new model inherits only the experience)."""
        model = str(task.get("model") or "")
        if not team_posts.is_post(task) or not await model_gone(task["engine"], model):
            return task
        task = await asyncio.to_thread(schedules.update, task["id"], model="")
        name = str(task.get("name") or "")
        await asyncio.to_thread(
            schedule_results.add, i18n.t("{} changed model", name),
            i18n.t("It used {}, which {} no longer has; it now uses the engine's default model.", model,
                   engine_manifests.NAMES.get(task["engine"], task["engine"])), None, task["engine"])
        zones = team_posts.mandate(task.get("mandate"))["apply_zones"]
        if zones:
            await asyncio.to_thread(history.autonomy_changed, task["id"], zones, zones, model, "model_gone")
        return task

    def may_apply_alone(task: dict[str, Any], files: list[str], done: dict[str, Any] | None) -> bool:
        """Everything the owner asked for applying by itself: a finished turn, every file in a granted folder, the
        model the folders were granted to, and a proof book with nothing unproven and no warning."""
        limits = team_posts.mandate(task.get("mandate"))
        if done is None or limits["write"] != "copy" or not team_posts.in_zones(files, limits["apply_zones"]):
            return False
        if str(task.get("model") or "") != limits["apply_model"]:
            return False
        proof = done.get("proof") or {}
        return all(claim.get("state") == "verified" for claim in proof.get("claims") or []) \
            and not proof.get("warnings")

    def reviewed(copy: Any) -> str:
        """The fingerprint of what the post left in its copy, taken when it is judged (audited or checked)."""
        return conversation_copies.digest(copies.pending(copy)[0])

    def apply_if_still_allowed(task_id: str, copy: Any, files: list[str], done: dict[str, Any], expected: str,
                               ran_model: str, audited: bool) -> tuple[bool, list[str]]:
        """The post as it is now, not as it was when its turn started: removed, paused or with its folders taken
        back, it no longer applies by itself; and only the changes that were judged, nothing added since."""
        current = schedules.get(task_id)
        if current is None or not current.get("enabled", True) or not may_apply_alone(current, files, done):
            return False, []
        # The model that did it and the audit as they were when it ran: changing either midway (REV10-B2) must not let
        # through what another model did, or what nobody audited.
        if str(current.get("model") or "") != ran_model:
            return False, []
        if team_posts.mandate(current.get("mandate"))["audit"] and not audited:
            return False, []
        if not files or worktrees.moved(copy.tree()):  # nothing to bring, or the owner opened another branch
            return False, []
        ok, _message, applied = copies.apply(copy, expected)
        return ok, applied

    async def apply_alone(task: dict[str, Any], copy: Any, cid: str, files: list[str], done: dict[str, Any],
                          expected: str, audited: bool = False) -> bool:
        """Applies what the post left in its copy, as «Apply» would, once its own turn lets go of it."""
        if not await wait_for_copy(copy, copy.project):
            await leave_in_branch(copy)
            return False
        async with apply_lock:
            ok, files = await asyncio.to_thread(apply_if_still_allowed, task["id"], copy, files, done, expected,
                                                str(task.get("model") or ""), audited)
        if not ok:  # a conflict, a mandate taken back, or different changes: they wait for the owner, as any other
            await leave_in_branch(copy)
            return False
        task = schedules.get(task["id"]) or task
        await asyncio.to_thread(history.applied_alone, copy.id, files)
        name = str(task.get("name") or "")
        await asyncio.to_thread(
            schedule_results.add, i18n.t("{} applied its changes by itself", name),
            i18n.t("{} files in {}. They are in the project now, as changes Git shows.", len(files),
                   ", ".join(team_posts.mandate(task.get("mandate"))["apply_zones"])), cid or None, task["engine"])
        ctx.board.resolved(cid)
        ctx.activity.forget_count()
        ctx.activity.publish()
        ctx.prompt_queue.announce({"type": "inbox_update"})
        return True

    async def leave_in_branch(copy: Any) -> None:
        """With «leave the changes in a branch», those of a post go there once judged, never before (ORQ-5)."""
        if cfg_mgr.config.copy_changes == "branch" and await wait_for_copy(copy):
            await asyncio.to_thread(copies.to_branch, copy)

    def later(job: Any) -> None:
        """Something to do once the turn at work lets go of its copy."""
        held: asyncio.Task[Any] = asyncio.create_task(job)
        applying.add(held)
        held.add_done_callback(applying.discard)

    async def wait_for_copy(copy: Any, *others: str) -> bool:
        """The post's own turn lets go of its copy (it holds it until its stream ends), and nobody works in `others`."""
        for _ in range(APPLY_WAIT_ROUNDS):
            if not any(ctx.slots.project_busy(folder) for folder in (copy.workdir, *others)):
                return True
            await asyncio.sleep(0.5)
        return False

    def audit_titles(name: str, maker: str) -> dict[str, str]:
        return {adversary.PASSED: i18n.t("{}: the auditor ({}) found no problems", name, maker),
                adversary.NOTES: i18n.t("{}: the auditor ({}) left notes", name, maker),
                adversary.UNRESOLVED: i18n.t("{}: the auditor ({}) found problems", name, maker),
                adversary.NOT_REVIEWED: i18n.t("{}: the auditor could not review the changes", name)}

    async def unaudited(task: dict[str, Any], copy: Any, cid: str, reviewer: str) -> None:
        """The audit could not run: the changes wait for the owner as any others, and never apply by themselves."""
        await asyncio.to_thread(history.audited, copy.id, adversary.NOT_REVIEWED, reviewer, "", False, "")
        await asyncio.to_thread(schedule_results.add, audit_titles(str(task.get("name") or ""), "")[adversary.NOT_REVIEWED],
                                i18n.t("Its changes wait for you without an audit."), cid or None, task["engine"],
                                kind="review")
        await leave_in_branch(copy)

    async def audit_post(task: dict[str, Any], copy: Any, cid: str, files: list[str], done: dict[str, Any]) -> None:
        try:
            await start_audit(task, copy, cid, files, done)
        except Exception:  # noqa: BLE001 - an audit that cannot start must not lose the post its changes
            logger.warning("The audit of a post could not start", exc_info=True)
            await unaudited(task, copy, cid, "")

    async def start_audit(task: dict[str, Any], copy: Any, cid: str, files: list[str], done: dict[str, Any]) -> None:
        """Block 14: an engine of another maker tries to break what the post left in its copy, read only, before the
        owner sees it. It never fixes anything (the owner decides); only a clean audit lets the post apply by itself.
        With only one maker available, the same one audits in a fresh conversation, and the note says so."""
        name = str(task.get("name") or "")
        author_model = str(task.get("model") or "")
        reviewer = pick_engine(chosen="", changed_by=task["engine"], available=available_engines(), model=author_model)
        slot = None
        if reviewer and await wait_for_copy(copy):
            slot = await reserve_slot(engine=reviewer, workdir=copy.workdir, switch_engine=True, conversation_id="",
                                      mode="plan", detached=True, unattended=True)
        if slot is None:
            await unaudited(task, copy, cid, reviewer)
            return
        try:  # what fails before it launches gives the slot and the seal back (REV10-M3)
            maker = makers.name(reviewer) or engine_manifests.NAMES.get(reviewer, reviewer)
            same = not independent(task["engine"], author_model, reviewer)
            i18n.set_language(task.get("language") or cfg_mgr.config.language)
            set_voice_mode(False)
            stat = i18n.t("{} files", len(files))
            prompt = adversary.adversarial_prompt(str(task["prompt"]), str(done.get("response") or "")[:2500], files, stat)
            team_posts.seal(copy.root, i18n.t("Auditor of {}", str(task.get("name") or "")))  # the auditor may not push either
            expected = await asyncio.to_thread(reviewed, copy)  # what the auditor is about to see is all that may apply
            events = stream_turn_events(
                prompt=prompt, model_override=None, mode_override="plan", effort_override=None, workdir_override=copy.workdir,
                conversation_id_override="", image_ids=[], engine_override=reviewer, journal_kind="review",
                journal_task=task["id"])

            async def follow(stream: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
                known, answer, ended = "", "", False
                try:
                    async for event in stream:
                        found = str(event.get("conversation_id") or "")
                        if found and found != known and not event.get("agent_role"):
                            known = found
                            await asyncio.to_thread(day_after.log.remember, found, "cross")
                        if not event.get("agent_role") and event.get("type") in ("done", "error"):
                            ended = event["type"] == "done"
                            answer = str(event.get("response") or "") if ended else ""
                        yield event
                finally:
                    team_posts.unseal(copy.root)
                    state = audit_state(answer if ended else "")
                    await asyncio.to_thread(history.audited, copy.id, state, reviewer, maker, same, known)
                    detail = first_line(answer) if answer else i18n.t("Its changes wait for you without an audit.")
                    if same and state != adversary.NOT_REVIEWED:
                        detail = i18n.t("Only one maker was available: the same one audited it.") + " " + detail
                    await asyncio.to_thread(schedule_results.add, audit_titles(name, maker)[state], detail,
                                            known or cid or None, reviewer, kind="review")
                    if state == adversary.PASSED and may_apply_alone(task, files, done):
                        later(apply_alone(task, copy, cid, files, done, expected, audited=True))
                    else:
                        later(leave_in_branch(copy))

            launch(slot, follow(events), "review")
        except BaseException:
            ctx.runs.slots.release(slot)
            team_posts.unseal(copy.root)
            raise

    def audit_state(answer: str) -> str:
        """The badge of an audit: «fix» counts only with a problem the auditor proved; anything else is a note."""
        if not answer.strip():
            return adversary.NOT_REVIEWED
        verdict = adversary.parse_verdict(answer)
        if verdict == "fix":
            return adversary.UNRESOLVED if adversary.verified_findings(answer) else adversary.NOTES
        return adversary.state_after(verdict, None, False)

    apply_lock = asyncio.Lock()  # one post applies at a time, checking its mandate right before
    applying: set[asyncio.Task[Any]] = set()  # held, or the loop may drop an apply still waiting
    starting: set[str] = set()  # tasks being started right now: «run now» and the due loop must not both launch one

    async def run_scheduled(task: dict[str, Any], *, check: bool = True, reasons: list[str] | None = None) -> bool:
        if task["id"] in starting:
            return False
        starting.add(task["id"])
        try:
            return await _run_scheduled(task, check=check, reasons=reasons or [])
        finally:
            starting.discard(task["id"])

    async def _run_scheduled(task: dict[str, Any], *, check: bool = True, reasons: list[str]) -> bool:
        """Starts the task in a copy of its project; False when it could not start now.

        66: a task that runs only if the project changed is skipped, without asking the engine, while the
        project is as it was at its last run (`check` is off when the user asks to run it now). A post that
        something woke (`reasons`) acts on that, and its time stays where it was.
        """
        mark = schedules.woke if reasons else schedules.ran
        i18n.set_language(task.get("language") or cfg_mgr.config.language)
        set_voice_mode(False)
        post = team_posts.is_post(task)
        if post:
            task = await keep_model(task)
        if post and check and not reasons and not team_posts.may_run(task, datetime.now()):
            # Its runs for this hour or day are used: it waits for its next time, without asking any engine.
            await asyncio.to_thread(mark, task["id"], "throttled", datetime.now())
            return True
        facts = await gather_report(task) if post and secretary.is_secretary(task) else None
        if facts is not None and not facts["new"]:
            # Nothing new since the last report: written here, with no engine and no quota.
            await tell_report(task, secretary.quiet_report(facts), facts, None)
            await asyncio.to_thread(mark, task["id"], "reported", datetime.now())
            return True
        resume = bool(task.get("resume")) and not post  # 65: goes on in a chat, in its own folder, not in a copy
        if not resume and await asyncio.to_thread(worktrees.repo_root, task["project"]) is None:
            if task["kind"] == "once" and check:  # its disk may be away for a moment: tried again, and said if it never comes
                return False
            await asyncio.to_thread(mark, task["id"], "no_git", datetime.now())
            return False
        fingerprint = ""
        if task.get("only_if_changed") and not reasons:  # what woke it is the change
            fingerprint = await asyncio.to_thread(project_fingerprint, task["project"])
            if check and fingerprint and fingerprint == task.get("last_fingerprint"):
                await asyncio.to_thread(mark, task["id"], "unchanged", datetime.now())
                return True
        # A task that keeps one conversation goes on in it, and in the copy that conversation lives in.
        same = bool(task.get("same_conversation"))
        cid = str(task.get("conversation_id") or "") if same else ""
        if cid and not resume and not await asyncio.to_thread(copies.of_conversation, cid):
            cid = ""  # its copy is gone (applied or discarded): it starts the conversation again
        slot = await reserve_slot(engine=task["engine"], workdir=task["project"], switch_engine=True,
                                  conversation_id=cid, mode=task.get("mode") or "", isolate=not cid,
                                  unattended=True)
        if slot is None:
            return False  # tried again on the next round
        if post and slot.copy is None:
            # A post only ever works in a copy: without one it does not run in the owner's own folder.
            ctx.runs.slots.release(slot)
            return False
        run = (task["id"], slot)
        running.append(run)
        try:  # whatever fails before it launches gives the slot, the seal and the copy back (REV10-M3)
            limits = team_posts.mandate(task.get("mandate")) if post else None
            if post:
                team_posts.seal(slot.copy.root, str(task.get("name") or ""), bool(limits and limits["free_network"]))
            name = str(task.get("name") or "")
            label = first_line(str(task["prompt"]), 70)
            # What already waited in its copy (its own from before, or what the owner asked for in that chat) is not
            # this run's: neither counted against its mandate nor thrown away with it (review 0.9.0, ORQ-3).
            before = await asyncio.to_thread(copies.mark, slot.copy) if post else ""
            stopped: list[bool] = []  # set when the time limit stopped it
            ended: dict[str, dict[str, Any]] = {}  # the turn's own done or error event

            async def stop_at_limit() -> None:
                assert limits is not None
                await asyncio.sleep(limits["max_minutes"] * SECONDS_PER_MINUTE)
                if await ctx.runs.cancel_run(slot):
                    stopped.append(True)
                    await asyncio.to_thread(
                        schedule_results.add, i18n.t("{} stopped at its time limit", name),
                        i18n.t("It had {} minutes. You can raise the limit in Bots.", limits["max_minutes"]),
                        None, task["engine"])

            async def keep_within_mandate() -> tuple[list[str], bool]:
                """What a post changed beyond its mandate is discarded, and the owner is told what and why. Returns the
                files that wait in the copy and whether some were discarded."""
                assert limits is not None
                try:
                    patch, changed = await asyncio.to_thread(copies.since, slot.copy, before)
                except (worktrees.WorktreeError, OSError, subprocess.SubprocessError):
                    # Not read is not «changed nothing»: `release_unused_copy` keeps the copy whole and says where.
                    logger.warning("Could not read what a post changed", exc_info=True)
                    return [], False
                files = slot.copy.in_project(changed)
                if limits["write"] == "none" and files:
                    detail = i18n.t("It may only read, and it changed {} files. They were discarded.", len(files))
                elif len(files) > limits["max_files"]:
                    detail = i18n.t("It changed {} files and may change {} at most. They were discarded.",
                                    len(files), limits["max_files"])
                else:
                    return files, False
                saved = await asyncio.to_thread(copies.undo, slot.copy, before, patch)
                detail += " " + i18n.t("A copy of them is kept in {}.", saved)
                await asyncio.to_thread(schedule_results.add, i18n.t("{} went beyond its mandate", name), detail,
                                        None, task["engine"])
                return [], True

            async def note_run(known: str, files: list[str], beyond: bool, started: float) -> None:
                """The post's line of experience and its model's count; and, when the owner allowed it, its changes
                applied by itself."""
                done, error = ended.get("done"), ended.get("error")
                if beyond:
                    outcome = "beyond"
                elif stopped:
                    outcome = "stopped"
                elif "cancelled" in ended:
                    outcome = "cancelled"  # the owner stopped it: not a failure of the post or of its model
                elif error is not None or done is None:
                    outcome = "failed"
                else:
                    outcome = "waiting" if files else "reported"
                await asyncio.to_thread(
                    history.ran, task["id"], model=str(task.get("model") or ""), outcome=outcome,
                    copy_id=slot.copy.id if outcome == "waiting" else "", conversation_id=known, files=files,
                    proof=(done or {}).get("proof"), minutes=(time.monotonic() - started) / 60,
                    tokens=used_tokens((done or {}).get("usage")),
                    summary=" ".join(str((done or {}).get("response") or (error or {}).get("message") or "").split())[:160])
                if outcome == "waiting" and done is not None and limits is not None and limits["audit"]:
                    # The auditor first; only a clean audit may let it apply by itself.
                    later(audit_post(task, slot.copy, known, files, done))
                elif outcome == "waiting" and done is not None and may_apply_alone(task, files, done):
                    # After this turn lets go of its copy (it holds it until this generator ends).
                    expected = await asyncio.to_thread(reviewed, slot.copy)
                    later(apply_alone(task, slot.copy, known, files, done, expected))
                elif files:
                    later(leave_in_branch(slot.copy))

            async def on_event(event: dict[str, Any], known: str) -> None:
                """A note in «Waiting for you» when the task ends with something to say, or fails."""
                if event.get("agent_role"):
                    return
                if post and event.get("type") == "done" and not is_quiet(str(event.get("response") or "")):
                    await tell_report(task, str(event["response"]), facts, known or None)
                elif event.get("type") == "done" and not is_quiet(str(event.get("response") or "")):
                    title = i18n.t("Scheduled task finished: {}", label)
                    await asyncio.to_thread(
                        schedule_results.add, title, first_line(str(event.get("response") or "")), known or None,
                        task["engine"])
                    # Phone notice: only that it finished, never what the report says.
                    if cfg_mgr.config.notify_webhook_url:
                        await send_notice(cfg_mgr.config.notify_webhook_url, title)
                elif event.get("type") == "error":
                    await asyncio.to_thread(
                        schedule_results.add, i18n.t("Scheduled task failed: {}", name or label),
                        first_line(str(event.get("message") or "")), known or None, task["engine"])

            async def follow_task(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
                """Remembers the task's conversation, leaves its notes and, for a post, holds it to its mandate."""
                known = cid
                started = time.monotonic()
                working.add(task["id"])
                timer = asyncio.create_task(stop_at_limit()) if post else None
                try:
                    async for event in events:
                        if event.get("type") in ("done", "error", "cancelled") and not event.get("agent_role"):
                            ended[str(event["type"])] = event
                        found = str(event.get("conversation_id") or "")
                        if found and found != known:
                            known = found
                            if same:
                                await asyncio.to_thread(update_if_there, task["id"], conversation_id=found)
                        await on_event(event, known)
                        yield event
                finally:
                    working.discard(task["id"])
                    if timer is not None:
                        timer.cancel()
                    # «Started» was only the launch: the card says how it ended.
                    await asyncio.to_thread(
                        update_if_there, task["id"],
                        last_status="stopped" if stopped else "cancelled" if "cancelled" in ended else "failed" if "error" in ended or "done" not in ended else "reported")
                    if post:
                        team_posts.unseal(slot.copy.root)
                        files, beyond = await keep_within_mandate()
                        try:
                            await note_run(known, files, beyond, started)
                        except Exception:  # noqa: BLE001 - the history must never cost the post its changes
                            logger.warning("The history of a post could not be written", exc_info=True)
                    running.remove(run)  # its card and its history already say how it ended
                    await release_unused_copy(slot.copy, task["engine"], keep=same, name=str(task.get("name") or ""))

            hidden = "" if resume else quiet_request()
            prompt = str(task["prompt"])
            model = task.get("model") or None
            if facts is not None:  # the secretary on a day with news: the cheapest model writes it from the facts
                prompt = secretary.model_prompt(facts, prompt)
                model = model or CHEAP_MODELS.get(task["engine"]) or None
            if post:
                woken = f"\n{team_triggers.woken_brief(reasons)}" if reasons else ""
                lived = await asyncio.to_thread(history.brief, task["id"])
                past = f"\n{team_posts.experience_brief(lived)}" if lived else ""
                hidden += f"{CONTEXT_OPEN}\n{team_posts.brief(task)}{woken}{past}\n{CONTEXT_CLOSE}\n\n"
                now = datetime.now()
                await asyncio.to_thread(schedules.update, task["id"], recent_runs=[
                    *team_posts.recent_runs(task, now), now.isoformat(timespec="minutes")])
            events = stream_turn_events(
                prompt=hidden + prompt, model_override=model, mode_override="plan" if facts is not None else task.get("mode"),
                effort_override=task.get("effort") or None, workdir_override=task["project"], conversation_id_override=cid,
                image_ids=[], engine_override=task["engine"], journal_kind="scheduled", journal_task=task["id"],
            )
            # Written before it works: one that could not be written would be launched again each round (ORQ-14).
            with contextlib.suppress(KeyError):
                await asyncio.to_thread(mark, task["id"], "started", datetime.now())
            launch(slot, follow_task(events), "schedule", prompt=str(task["prompt"]))
        except BaseException:
            if run in running:
                running.remove(run)
            ctx.runs.slots.release(slot)
            if post:
                team_posts.unseal(slot.copy.root)
            await asyncio.shield(release_unused_copy(slot.copy, task["engine"], keep=same, name=str(task.get("name") or "")))
            raise
        if fingerprint:  # remembered only once it really started
            await asyncio.to_thread(update_if_there, task["id"], last_fingerprint=fingerprint)
        return True

    # ----- The «day after» review: a large change is read again by a cheaper agent, in a copy -----

    async def reserve_review(engine: str, project: str) -> Any:
        # It speaks in the server's language (the owner may have written from a phone in another one).
        i18n.set_language(cfg_mgr.config.language)
        set_voice_mode(False)
        if await asyncio.to_thread(worktrees.repo_root, project) is None:
            return None
        return await reserve_slot(engine=engine, workdir=project, switch_engine=True, conversation_id="",
                                  mode="plan", isolate=True, unattended=True)

    def stream_review(prompt: str, engine: str, model: str, project: str) -> AsyncIterator[dict[str, Any]]:
        return stream_turn_events(
            prompt=prompt, model_override=model or None, mode_override="plan", effort_override=None,
            workdir_override=project, conversation_id_override="", image_ids=[], engine_override=engine,
            journal_kind="review")

    async def review_notice(title: str) -> None:
        if cfg_mgr.config.notify_webhook_url:  # only that it happened, never what the report says
            await send_notice(cfg_mgr.config.notify_webhook_url, title)

    async def discard_review(conversation_id: str, engine: str) -> None:
        """A review that found nothing leaves no conversation and no copy behind (the owner is never told about it)."""
        for _ in range(120):  # its turn is still releasing its project: wait for that, as deleting a working chat is refused
            if not ctx.slots.of_conversation(conversation_id):
                break
            await asyncio.sleep(0.5)
        else:
            return
        await ctx.runs.get_adapter(engine).delete_conversation(cfg_mgr.config, conversation_id)
        copy = await asyncio.to_thread(copies.of_conversation, conversation_id)
        if copy:
            await asyncio.to_thread(copies.drop, copy)

    def available_engines() -> set[str]:
        return {a.engine_id for a in ctx.adapters.list_adapters() if a.is_available(cfg_mgr.config)}

    day_after = DayAfter(
        data_dir=cfg_mgr.data_dir, settings=lambda: cfg_mgr.config.automation, reserve=reserve_review,
        stream=stream_review, launch=launch,
        add_result=lambda title, detail, cid, engine: schedule_results.add(title, detail, cid, engine, kind="review"),
        notify=review_notice, available=available_engines, quota_remaining=ctx.usage.quota_remaining,
        discard=discard_review,
    )
    ctx.runs.day_after = day_after
    app.state.day_after = day_after

    @app.post("/conversations/{conversation_id}/cross-review")
    async def ask_cross_review(conversation_id: str, request: Request) -> dict[str, Any]:
        """«Ask another engine to try to break it» on the last change of a chat (read only, in a copy)."""
        if not valid_conversation_id(conversation_id):
            raise HTTPException(status_code=400, detail="Invalid conversation")
        body = await json_object(request)
        engine = str(body.get("engine") or "")
        if engine and not valid_engine_id(engine):
            raise HTTPException(status_code=400, detail="Invalid engine")
        model = str(body.get("model") or "")[:200]  # the author's model, so the reviewer is of another maker
        try:
            return await day_after.cross(conversation_id, engine, model)
        except CrossReviewRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    # ----- The compatibility canary: each night, does Loro still understand every engine? -----

    def engine_busy(engine: str) -> bool:
        return any(slot.engine == engine or any(child.get("engine") == engine for child in slot.children)
                   for slot in ctx.slots.all())

    canary = Canary(
        data_dir=cfg_mgr.data_dir, enabled=lambda: cfg_mgr.config.automation.engine_canary, config=lambda: cfg_mgr.config,
        adapter=ctx.runs.get_adapter, available=available_engines, busy=engine_busy, quota_remaining=ctx.usage.quota_remaining,
        add_result=lambda title, detail, engine: schedule_results.add(title, detail, None, engine, kind="canary"),
        notify=review_notice, models=dict(CHEAP_MODELS),
    )
    app.state.engine_canary = canary
    canary_runs: set[asyncio.Task[Any]] = set()  # held, or the loop may drop a check still running

    def start_canary(job: Any) -> None:
        task = asyncio.create_task(job)
        canary_runs.add(task)
        task.add_done_callback(canary_runs.discard)

    @app.get("/engine-canary")
    async def engine_canary_status() -> dict[str, Any]:
        return await asyncio.to_thread(canary.status)

    @app.post("/engine-canary/run")
    async def engine_canary_run() -> dict[str, Any]:
        """«Check now»: runs in the background; the result shows in the status and, if new, in «Waiting for you»."""
        if canary.status()["running"]:
            return {"started": False}
        i18n.set_language(cfg_mgr.config.language)
        start_canary(canary.run())
        return {"started": True}

    app.state.run_due_tasks = None
    app.state.team_triggers = ctx.team_triggers

    not_started: dict[str, int] = {}  # rounds a due task has been refused: busy is waited out, a lasting refusal is told

    triggers = ctx.team_triggers

    async def run_woken_posts() -> None:
        """«Bots»: what happened since the last round (Git, disk, quotas; the owner's turns tell the rest) and
        the posts whose grouping time is over, each once with every reason it gathered."""
        tasks = await asyncio.to_thread(schedules.all)
        i18n.set_language(cfg_mgr.config.language)
        await asyncio.to_thread(triggers.watch_repos, tasks)
        await asyncio.to_thread(triggers.watch_disk, tasks, cfg_mgr.data_dir)
        await triggers.watch_quotas(tasks, available_engines(), engine_manifests.NAMES, ctx.usage.quota_remaining)
        triggers.forget(task["id"] for task in tasks if task.get("enabled"))
        by_id = {task["id"]: task for task in tasks}
        for post_id, reasons in triggers.due():
            task = by_id[post_id]
            if not team_posts.may_run(task, datetime.now()):
                # Its runs are used for now: what woke it waits for the next free one, it is not lost (ORQ-6).
                if task.get("last_status") != "throttled":
                    await asyncio.to_thread(schedules.woke, post_id, "throttled", datetime.now())
                continue
            try:
                if await run_scheduled(task, reasons=reasons):
                    triggers.started(post_id)
                elif triggers.refused(post_id):
                    await asyncio.to_thread(schedules.woke, post_id, "not_started", datetime.now())
                    await asyncio.to_thread(
                        schedule_results.add, i18n.t("Scheduled task could not start: {}", task.get("name") or ""),
                        i18n.t("The project was busy or a copy of it could not be made."), None, task["engine"])
            except Exception:
                triggers.started(post_id)
                logger.warning("A post that something woke could not start", exc_info=True)
                await asyncio.to_thread(schedules.woke, post_id, "error", datetime.now())

    async def run_due_tasks() -> None:
        if cfg_mgr.config.automation.engine_canary and not canary.status()["running"]:
            i18n.set_language(cfg_mgr.config.language)
            start_canary(canary.tick())
        try:
            await run_woken_posts()
        except Exception:  # what watches must not stop the scheduled tasks
            logger.warning("Watching what wakes the posts failed", exc_info=True)
        watch_models = getattr(app.state, "model_compare_watch", None)
        if watch_models is not None:
            try:
                await watch_models()
            except Exception:  # comparing models must not stop the scheduled tasks
                logger.warning("Watching for new models failed", exc_info=True)
        for task in await asyncio.to_thread(schedules.due, datetime.now()):
            try:
                if await run_scheduled(task):
                    not_started.pop(task["id"], None)
                elif (not_started.get(task["id"], 0) + 1) < NOT_STARTED_ROUNDS:
                    not_started[task["id"]] = not_started.get(task["id"], 0) + 1
                else:  # about ten minutes of "cannot start": move on to the next time and say so
                    not_started.pop(task["id"], None)
                    await asyncio.to_thread(schedules.ran, task["id"], "not_started", datetime.now())
                    await asyncio.to_thread(
                        schedule_results.add, i18n.t("Scheduled task could not start: {}", first_line(str(task["prompt"]), 70)),
                        i18n.t("The project was busy or a copy of it could not be made."), None, task["engine"])
            except Exception:
                logger.warning("A scheduled task could not start", exc_info=True)
                await asyncio.to_thread(schedules.ran, task["id"], "error", datetime.now())

    app.state.run_due_tasks = run_due_tasks

    @app.get("/team/templates")
    async def list_team_templates() -> dict[str, Any]:
        """Ready-made posts, in the language of the request: the clients open them in the form, and they are born paused."""
        return {"templates": team_templates.offered()}

    @app.get("/schedules")
    async def list_schedules() -> dict[str, Any]:
        tasks = await asyncio.to_thread(schedules.all)
        open_ = await asyncio.to_thread(history.proposals)  # «More room?» waits on the post's card
        runs = await asyncio.to_thread(history.recent)  # a post's card shows its last runs and what they spent

        def shown(task: dict[str, Any]) -> dict[str, Any]:
            extra: dict[str, Any] = {"proposal": open_[task["id"]]} if task["id"] in open_ else {}
            if team_posts.is_post(task):
                extra["recent_results"] = runs.get(task["id"], [])
            extra["working"] = task["id"] in working
            return {**task, **extra}
        return {"tasks": [shown(task) for task in tasks]}

    def note_free_network(before: dict[str, Any] | None, task: dict[str, Any], request: Request) -> None:
        """Any device with full access may give a post a free network: the owner reads it in the security log (S5)."""
        if team_posts.mandate(task.get("mandate"))["free_network"] \
                and not team_posts.mandate((before or {}).get("mandate"))["free_network"]:
            audit.record("free_network", str(task.get("name") or ""), request.client.host if request.client else "")

    @app.post("/schedules")
    async def create_schedule(req: ScheduleRequest, request: Request) -> dict[str, Any]:
        root = await ensure_registered_project(Path(req.project).expanduser().resolve())
        if req.engine not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid engine")
        if await asyncio.to_thread(worktrees.repo_root, str(root)) is None:
            raise HTTPException(status_code=400, detail=
                "Scheduled tasks need a project with Git, so that what they change waits for your approval.")
        device = str((request.scope.get("loro_auth") or {}).get("device_id") or "")
        fields = {**req.model_dump(), "project": str(root), "language": i18n.language(), "device": device}
        try:
            made = await asyncio.to_thread(schedules.add, fields, datetime.now())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        note_free_network(None, made, request)
        return made

    @app.put("/schedules/{task_id}")
    async def edit_schedule(task_id: str, req: ScheduleRequest, request: Request) -> dict[str, Any]:
        root = await ensure_registered_project(Path(req.project).expanduser().resolve())
        if req.engine not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid engine")
        if await asyncio.to_thread(worktrees.repo_root, str(root)) is None:
            raise HTTPException(status_code=400, detail=
                "Scheduled tasks need a project with Git, so that what they change waits for your approval.")
        fields = {**req.model_dump(), "project": str(root), "language": i18n.language()}
        async with apply_lock:  # serialized with an apply that is deciding right now (REV10-B1)
            before = await asyncio.to_thread(schedules.get, task_id)
            try:
                task = await asyncio.to_thread(schedules.replace, task_id, fields, datetime.now())
            except KeyError as exc:
                raise HTTPException(status_code=404, detail="That task no longer exists") from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        note_free_network(before, task, request)
        if team_posts.is_post(task):  # where it may apply by itself is decided by hand, and kept in its history
            was = team_posts.mandate((before or {}).get("mandate"))
            now = team_posts.mandate(task.get("mandate"))
            if (was["apply_zones"], was["apply_model"]) != (now["apply_zones"], now["apply_model"]):
                await asyncio.to_thread(history.autonomy_changed, task_id, was["apply_zones"], now["apply_zones"],
                                        now["apply_model"], "owner")
        return task

    @app.get("/team/posts/{task_id}/history")
    async def post_history(task_id: str) -> dict[str, Any]:
        """The three histories of a post: experience, performance by model and authorised autonomy."""
        if await asyncio.to_thread(schedules.get, task_id) is None:
            raise HTTPException(status_code=404, detail="That task no longer exists")
        return await asyncio.to_thread(history.of, task_id)

    @app.post("/team/posts/{task_id}/proposal")
    async def answer_proposal(task_id: str, request: Request) -> dict[str, Any]:
        """The owner's answer to «let it apply by itself in this folder». Loro never raises a post's autonomy
        without this."""
        body = await json_object(request)
        task = await asyncio.to_thread(schedules.get, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="That task no longer exists")
        accept = body.get("accept") is True
        proposal = await asyncio.to_thread(history.answered, task_id, accept)
        if not proposal:
            raise HTTPException(status_code=409, detail=i18n.t("That proposal was already answered."))
        if not accept:
            return {"task": task}
        limits = team_posts.mandate(task.get("mandate"))
        before = list(limits["apply_zones"])
        if proposal["zone"] not in before:
            limits["apply_zones"] = [*before, proposal["zone"]][:team_posts.MAX_ZONES]
        limits["apply_model"] = str(task.get("model") or "")
        async with apply_lock:  # REV10-B1
            task = await asyncio.to_thread(schedules.update, task_id, mandate=limits)
        await asyncio.to_thread(history.autonomy_changed, task_id, before, limits["apply_zones"],
                                limits["apply_model"], "proposal")
        return {"task": task}

    @app.patch("/schedules/{task_id}")
    async def toggle_schedule(task_id: str, req: ScheduleToggle) -> dict[str, Any]:
        try:
            async with apply_lock:  # REV10-B1
                task = await asyncio.to_thread(schedules.set_enabled, task_id, req.enabled, datetime.now())
            if not req.enabled:  # off means off: what it was doing stops too
                await stop_working(task_id)
            return task
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="That task no longer exists") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/schedules/{task_id}")
    async def delete_schedule(task_id: str) -> dict[str, bool]:
        async with apply_lock:  # REV10-B1
            await asyncio.to_thread(schedules.delete, task_id)
        await stop_working(task_id)
        await asyncio.to_thread(history.forget, task_id)
        return {"ok": True}

    @app.post("/schedules/resume")
    async def resume_after_quota(req: QuotaResumeRequest, request: Request) -> dict[str, Any]:
        """65: one run in that conversation a minute after its quota comes back (it shows in the task list, so it can be cancelled)."""
        root = await ensure_registered_project(Path(req.project).expanduser().resolve())
        if req.engine not in engine_manifests.ids():
            raise HTTPException(status_code=400, detail="Invalid engine")
        try:
            reset = datetime.fromisoformat(req.reset_at.replace("Z", "+00:00"))
        except (ValueError, OverflowError) as exc:
            raise HTTPException(status_code=400, detail="Invalid reset time") from exc
        now = datetime.now(reset.tzinfo)
        if not now - timedelta(days=1) < reset < now + timedelta(days=30):  # SVR-04: a past date would run at once, a far one never
            raise HTTPException(status_code=400, detail="Invalid reset time")
        local = (reset.astimezone() if reset.tzinfo else reset).replace(tzinfo=None) + timedelta(minutes=1)
        fields = {
            "prompt": i18n.t("The quota is back. Carry on where you left off."), "project": str(root), "engine": req.engine,
            "kind": "once", "at": local.isoformat(timespec="minutes"), "same_conversation": True, "resume": True,
            "conversation_id": req.conversation_id, "language": i18n.language(),
            "device": str((request.scope.get("loro_auth") or {}).get("device_id") or ""),
        }
        for task in await asyncio.to_thread(schedules.all):  # asked twice (web and phone) is still one turn (ORQ-13)
            if task.get("resume") and task.get("enabled") and task.get("conversation_id") == req.conversation_id:
                await asyncio.to_thread(schedules.delete, task["id"])
        try:
            return await asyncio.to_thread(schedules.add, fields, datetime.now())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/schedules/{task_id}/stop")
    async def stop_schedule_now(task_id: str) -> dict[str, bool]:
        """Stops the run that is going on; the task stays as it is for its next time."""
        if await asyncio.to_thread(schedules.get, task_id) is None:
            raise HTTPException(status_code=404, detail="That task no longer exists")
        return {"stopped": await stop_working(task_id)}

    @app.post("/schedules/{task_id}/run")
    async def run_schedule_now(task_id: str) -> dict[str, bool]:
        task = await asyncio.to_thread(schedules.get, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="That task no longer exists")
        if not await run_scheduled(task, check=False):
            raise HTTPException(status_code=409, detail="The task could not start now. Try again later.")
        return {"ok": True}
