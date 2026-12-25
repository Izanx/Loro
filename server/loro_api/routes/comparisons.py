"""Comparing models with the owner's own tasks (block 11): each replay in a copy, the reports and the proposals."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import engine_manifests, i18n, model_compare, model_names, worktrees
from ..case_bank import declared_checks, scrub
from ..knowledge_store import project_key
from ..model_compare import ComparisonStore, ModelComparer, Replay, Side
from ..notify_webhook import send as send_notice
from ..scheduler import quiet_request
from .context import ServerContext

logger = logging.getLogger("loro-api")

LIVE_MODEL_LISTS = ("agy", "codex", "opencode")  # engines that list their real models (Claude's is left out: old tasks hold its aliases)
CHECK_SECONDS = 300


class SideRequest(BaseModel):
    engine: str = Field(min_length=1, max_length=64)
    model: str = Field(default="", max_length=200)


class ComparisonRequest(BaseModel):
    project: str = Field(min_length=1, max_length=4096)
    a: SideRequest
    b: SideRequest
    cases: int = Field(default=4, ge=1, le=model_compare.MAX_CASES)


def _git(root: str | Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=120, check=True)
    return done.stdout


def _put_state(root: str, commit: str) -> None:
    """The copy as the project was at `commit`. Ignored files (what the copy brought in to build) stay."""
    _git(root, "checkout", "--quiet", "--force", "--detach", commit)
    _git(root, "clean", "-fdq")


def _changed_files(root: str, commit: str) -> int:
    tracked = {line for line in _git(root, "diff", "--name-only", commit).splitlines() if line}
    untracked = {line for line in _git(root, "ls-files", "--others", "--exclude-standard").splitlines() if line}
    return len(tracked | untracked)


async def _run_checks(folder: str, checks: list[dict[str, str]]) -> list[str]:
    """The names of the checks that failed in `folder`."""
    from ..commands import _run_shell_action  # heavy imports: only when a comparison runs

    failed = []
    for check in checks:
        code, _ = await _run_shell_action(folder, check["command"], CHECK_SECONDS)
        if code != 0:
            failed.append(check["name"])
    return failed


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    store = ComparisonStore(cfg_mgr.data_dir / "model-comparisons.json")
    reference_dir = cfg_mgr.data_dir / "comparisons"
    store.close_interrupted()  # one Loro was stopped in the middle of, and the copies it left (ORQ-8)
    worktrees.discard_orphans(reference_dir)

    def label(side: Side) -> str:
        return f"{engine_manifests.NAMES.get(side.engine, side.engine)} · {model_names.name(side.model) if side.model else i18n.t('default model')}"

    def cases_of(project: str) -> list[dict[str, Any]]:
        return ctx.case_bank.rows("cases", project)

    def projects() -> list[str]:
        return ctx.case_bank.projects()

    def checks_of(project: str) -> list[dict[str, str]]:
        try:
            return declared_checks(Path(project))
        except (OSError, ValueError):
            return []

    async def reference(case: dict[str, Any], project: str, checks: list[dict[str, str]]) -> bool:
        """Whether the case's checks pass on the original result, in a copy of its own (no engine, no quota)."""
        name = f"ref-{uuid.uuid4().hex[:8]}"
        tree = None
        try:
            tree = await asyncio.to_thread(worktrees.create, project, reference_dir, name)
            await asyncio.to_thread(_put_state, str(tree.root), case["after_commit"])
            return not await _run_checks(str(tree.workdir), checks)
        except Exception:  # noqa: BLE001 - a case that cannot be set up is simply not reproducible
            logger.info("A case could not be set up for a comparison", exc_info=True)
            return False
        finally:
            if tree is not None:
                await asyncio.to_thread(worktrees.remove, tree)

    async def forget_conversation(conversation_id: str, engine: str) -> None:
        """A replay leaves no conversation and no copy behind (the report says what it did)."""
        for _ in range(120):
            if not ctx.slots.of_conversation(conversation_id):
                break
            await asyncio.sleep(0.5)
        try:
            await ctx.runs.get_adapter(engine).delete_conversation(cfg_mgr.config, conversation_id)
        except Exception:  # noqa: BLE001
            logger.info("The conversation of a replay could not be removed", exc_info=True)

    replaying: dict[str, Any] = {"slot": None}  # the turn of the replay running now, for «Stop»

    async def abort() -> None:
        slot = replaying["slot"]
        if slot is not None:
            await ctx.runs.cancel_run(slot)

    async def replay(case: dict[str, Any], side: Side, project: str, checks: list[dict[str, str]]) -> Replay:
        i18n.set_language(cfg_mgr.config.language)
        slot = None
        for _ in range(60 * 30):  # the owner may be working: it waits its turn, up to half an hour
            if comparer.stopping:
                return Replay(ok=False, error=i18n.t("you stopped it"))
            if ctx.runs.slots.maintenance.locked():  # an update or a clean-up: no copy is made only to be thrown away
                await asyncio.sleep(1)
                continue
            slot = await ctx.runs.reserve_slot(engine=side.engine, workdir=project, switch_engine=True,
                                               conversation_id="", mode="auto", isolate=True,
                                               unattended=True)
            if slot is not None:
                break
            await asyncio.sleep(1)
        if slot is None:
            return Replay(ok=False, error=i18n.t("The project stayed busy."))
        replaying["slot"] = slot
        if slot.copy is None:  # a replay only ever works in a copy
            ctx.runs.slots.release(slot)
            return Replay(ok=False, error=i18n.t("A copy of the project could not be made."))
        copy = slot.copy
        try:
            await asyncio.to_thread(_put_state, copy.root, case["before_commit"])
        except (OSError, subprocess.SubprocessError):
            ctx.runs.slots.release(slot)
            await asyncio.to_thread(ctx.copies.drop, copy)
            return Replay(ok=False, error=i18n.t("The project as it was before the task could not be recovered."))
        ended: dict[str, Any] = {}
        result: asyncio.Future[Replay] = asyncio.get_running_loop().create_future()
        started = time.monotonic()

        async def stop_at_limit() -> None:
            await asyncio.sleep(model_compare.RUN_MINUTES * 60)
            if await ctx.runs.cancel_run(slot):
                ended["stopped"] = True

        async def follow(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
            known = ""
            timer = asyncio.create_task(stop_at_limit())
            try:
                async for event in events:
                    found = str(event.get("conversation_id") or "")
                    if found and not event.get("agent_role"):
                        known = found
                    if event.get("type") in ("done", "error") and not event.get("agent_role"):
                        ended[str(event["type"])] = event
                    yield event
            finally:
                timer.cancel()
                outcome = Replay(ok=False, seconds=time.monotonic() - started)
                try:
                    done = ended.get("done")
                    usage = (done or {}).get("usage") if isinstance((done or {}).get("usage"), dict) else {}
                    outcome.tokens = int((usage or {}).get("new_tokens") or 0)
                    if done is None or ended.get("stopped"):
                        message = str((ended.get("error") or {}).get("message") or "")
                        outcome.error = i18n.t("Stopped at {} minutes", model_compare.RUN_MINUTES) if ended.get(
                            "stopped") else scrub(message)[:200] or i18n.t("It did not finish.")
                    else:
                        outcome.files = await asyncio.to_thread(_changed_files, copy.root, case["before_commit"])
                        outcome.failed_checks = await _run_checks(copy.workdir, checks)
                        outcome.ok = outcome.files > 0 and not outcome.failed_checks
                        if not outcome.files:
                            outcome.error = i18n.t("It changed nothing.")
                except Exception as error:  # noqa: BLE001 - one bad replay counts as a failure, the rest go on
                    outcome.error = str(error)[:200]
                ended["cid"] = known
                if not result.done():
                    result.set_result(outcome)

        events = ctx.turns.stream_turn_events(
            prompt=quiet_request() + model_compare.replay_prompt(case), model_override=side.model or None,
            mode_override="auto", effort_override=None, workdir_override=project, conversation_id_override="",
            image_ids=[], engine_override=side.engine, journal_kind="compare")
        ctx.runs.launch(slot, follow(events), "compare", prompt=i18n.t("Comparing models"))
        if comparer.stopping:  # «Stop» came while it was being set up
            await ctx.runs.cancel_run(slot)
        try:
            outcome = await result
        finally:
            replaying["slot"] = None
        # The conversation and the copy go once the turn let go of them: nothing of a replay stays behind.
        if ended.get("cid"):
            await forget_conversation(str(ended["cid"]), side.engine)
        else:
            await asyncio.sleep(1)
        await asyncio.to_thread(ctx.copies.drop, copy)
        return outcome

    def posts() -> list[dict[str, Any]]:
        return ctx.schedules.all()

    async def finished(report: dict[str, Any]) -> None:
        """The report's line in «Waiting for you» (the morning report reads it from there), its proposal and the
        per-model history of the posts it measured."""
        i18n.set_language(cfg_mgr.config.language)
        verdict = report.get("verdict") or {}
        if verdict.get("conclusion") in (model_compare.WINS, model_compare.TIE):
            for post in await asyncio.to_thread(posts):
                if not (post.get("name") or "").strip() or project_key(str(post.get("project") or "")) != report["project"]:
                    continue
                for side in report["sides"]:
                    figures = verdict["figures"].get(side["key"])
                    if figures and post.get("engine") == side["engine"]:
                        await asyncio.to_thread(ctx.team_history.measured, str(post["id"]), side["model"],
                                                figures["passed"], figures["runs"])
        proposal = model_compare.proposal_for(report, await asyncio.to_thread(posts))
        if proposal:
            report["proposal"] = proposal
            await asyncio.to_thread(store.save, report)
        title = (i18n.t("New model tried: {}", report["sides"][0]["label"]) if report["origin"] == "new_model"
                 else i18n.t("Model comparison finished"))
        detail = model_compare.headline(report)
        if proposal:
            detail += " " + i18n.t("Loro proposes it for {} posts in Bots.", len(proposal["posts"]))
        await asyncio.to_thread(ctx.schedule_results.add, title, detail, None, report["sides"][0]["engine"],
                                kind="comparison")
        if cfg_mgr.config.notify_webhook_url:
            await send_notice(cfg_mgr.config.notify_webhook_url, title)

    async def list_models(engine: str) -> set[str]:
        listed = await asyncio.wait_for(ctx.get_adapter(engine).list_models(cfg_mgr.config), timeout=12)
        return {str(item.get("id") or "") for item in listed} - {""}

    def live_engines() -> list[str]:
        return [a.engine_id for a in ctx.adapters.list_adapters()
                if a.engine_id in LIVE_MODEL_LISTS and a.is_available(cfg_mgr.config)]

    def model_in_use(engine: str) -> str:
        found = [case for project in projects() for case in cases_of(project)]
        return model_compare.most_used(found, engine)

    comparer = ModelComparer(
        store=store, cases=cases_of, projects=projects, checks=checks_of, replay=replay, reference=reference,
        quota_remaining=ctx.usage.quota_remaining, label=label, finished=finished,
        enabled=lambda: cfg_mgr.config.automation.compare_new_models, settings=lambda: cfg_mgr.config.automation,
        list_models=list_models,
        live_engines=live_engines, model_in_use=model_in_use, abort=abort)
    app.state.model_comparer = comparer

    async def watch() -> None:
        await comparer.watch(time.monotonic(), datetime.now())

    app.state.model_compare_watch = watch

    @app.get("/models/comparisons")
    async def list_comparisons() -> dict[str, Any]:
        reports = await asyncio.to_thread(store.reports)
        for report in reports:  # in the owner's language of now, not the one of the night it ran
            report["headline"] = model_compare.headline(report) if report.get("verdict") else ""
        return {"reports": reports, **comparer.status(),
                "max_cases": model_compare.MAX_CASES, "repetitions": model_compare.REPETITIONS}

    @app.post("/models/comparisons")
    async def start_comparison(req: ComparisonRequest) -> dict[str, Any]:
        project = await ctx.ensure_registered_project(Path(req.project))
        key = project_key(str(project)) or str(project)
        try:
            report = comparer.start(key, Side(req.a.engine, req.a.model), Side(req.b.engine, req.b.model), req.cases)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=i18n.t(str(error))) from error
        return {"report": report}

    @app.post("/models/comparisons/stop")
    async def stop_comparison() -> dict[str, bool]:
        return {"stopped": comparer.stop()}

    @app.post("/models/comparisons/{report_id}/adopt")
    async def adopt_proposal(report_id: str) -> dict[str, Any]:
        """The owner accepts the proposal: the posts it names use the model that won. Nothing changes without this."""
        report = await asyncio.to_thread(store.get, report_id)
        proposal = (report or {}).get("proposal")
        if not report or not proposal or proposal.get("state") != "open":
            raise HTTPException(status_code=404, detail=i18n.t("There is nothing to accept."))
        changed = []
        for item in proposal["posts"]:
            task = await asyncio.to_thread(ctx.schedules.get, item["id"])
            if task and task.get("engine") == proposal["engine"]:
                await asyncio.to_thread(ctx.schedules.update, item["id"], model=proposal["model"])
                changed.append(item["id"])
        proposal["state"] = "adopted"
        await asyncio.to_thread(store.save, report)
        return {"changed": changed}

    @app.post("/models/comparisons/{report_id}/dismiss")
    async def dismiss_proposal(report_id: str) -> dict[str, bool]:
        report = await asyncio.to_thread(store.get, report_id)
        if not report or not report.get("proposal"):
            raise HTTPException(status_code=404, detail=i18n.t("There is nothing to accept."))
        report["proposal"]["state"] = "dismissed"
        await asyncio.to_thread(store.save, report)
        return {"dismissed": True}
