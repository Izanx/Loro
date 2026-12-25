"""What is working now and what waits for the owner (REV-068): the live activity notice and «Waiting for you».

Before, these helpers lived in the stream, activity, engine and background route modules and the others looked
them up late (`ctx.later`).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import aptitude, executor_permissions, i18n
from .abandoned_runs import AbandonedRuns
from .activity_board import ActivityBoard
from .activity_titles import short_title
from .capability_probe import ProbeStore
from .conversation_copies import CopyStore
from .knowledge_store import KnowledgeStore
from .live_run import pending_kind
from .orchestrator.models import CAPABILITY_LABELS, capability_still_open
from .orchestrator.profiles import ProfileStore, load_profile
from .orchestrator.store import OrchestrationStore
from .prompt_queue import PromptQueue
from .run_journal import RunJournal
from .run_slots import RunSlot, RunSlots
from .scheduler import ResultStore
from .timed_value import TimedValue

AREA_LABELS = {
    "interfaz": i18n.mark("Interfaces"), "codigo-complejo": i18n.mark("Complex code"),
    "codigo-sencillo": i18n.mark("Simple code"), "comandos": i18n.mark("Commands"), "revision": i18n.mark("Review"),
    "pruebas": i18n.mark("Testing"), "documentacion": i18n.mark("Documentation"),
    "investigacion": i18n.mark("Research"), "refactor": i18n.mark("Refactoring"),
}

logger = logging.getLogger("loro-api")

BUSY = "busy"  # why a background report could not start: its project is working on another turn
INBOX_COUNT_CACHE_TTL = 5.0


class ActivityService:
    def __init__(
        self, *, slots: RunSlots, background_jobs: dict[str, list[RunSlot]], board: ActivityBoard,
        prompt_queue: PromptQueue, copies: CopyStore, schedule_results: ResultStore, abandoned_runs: AbandonedRuns,
        run_journal: RunJournal, orchestrations: OrchestrationStore, knowledge_store: KnowledgeStore,
        orchestrator_profile_path: Path, orch_suggestions_cache: TimedValue[int], capability_probes: ProbeStore,
    ) -> None:
        self.slots = slots
        self.background_jobs = background_jobs  # delegations working on their own, by orchestration
        self.board = board
        self.prompt_queue = prompt_queue
        self.copies = copies
        self.schedule_results = schedule_results
        self.abandoned_runs = abandoned_runs
        self.run_journal = run_journal
        self.orchestrations = orchestrations
        self.knowledge_store = knowledge_store
        self.orchestrator_profile_path = orchestrator_profile_path
        self.orch_suggestions_cache = orch_suggestions_cache
        self.capability_probes = capability_probes
        self.delivering: set[str] = set()  # pending reports a task is trying to hand over right now
        self.team_talk: Any = None  # CAP-13: questions the team sent to the owner (team_talk.TeamTalk)
        self.team_board: Any = None  # the executors working in the background, live (team_board.TeamBoard)
        # The row «N memories may be outdated» of the project that is open (the server wires it: it knows the session).
        self.stale_memories: Callable[[], Awaitable[dict[str, Any] | None]] | None = None
        self._inbox_count: tuple[float, int] | None = None
        self._inbox_generation = 0
        self._inbox_count_lock = asyncio.Lock()  # SVR-15: one recount at a time, the rest reuse it

    # ----- what is working -----

    def working(self) -> list[RunSlot]:
        """Turns and background delegations."""
        return [*self.slots.all(), *(job for jobs in self.background_jobs.values() for job in jobs)]

    def every_runtime(self) -> list[dict[str, Any]]:
        return [state for slot in self.working() for state in slot.runtimes()]

    def message(self) -> dict[str, Any]:
        turns = [(slot.conversation_id, slot.engine, bool(slot.pending_permission_id() or slot.runtime.get("questions")))
                 for slot in self.slots.all()]
        turns += [(oid, "orchestrator", any(job.pending_permission_id() for job in jobs))
                  for oid, jobs in self.background_jobs.items()]
        return {"type": "activity", "items": self.board.items(turns)}

    def publish(self) -> None:
        self.prompt_queue.announce(self.message())

    # ----- «Waiting for you» -----

    def forget_count(self) -> None:
        """The badges count again on the next look."""
        self._inbox_generation += 1
        self._inbox_count = None

    def background_team(self, oid: str) -> list[dict[str, Any]]:
        """One short row per executor task working in the background: who, its title and since when (never its prompt)."""
        if self.team_board is None:
            return []
        return [{"executor_id": row.get("executor_id") or row.get("engine") or "", "engine": row.get("engine") or "",
                 "title": short_title(str(row.get("title") or "")), "started_at": row.get("started_at") or "",
                 "pending": bool(row.get("pending")), "finished": bool(row.get("finished"))}
                for row in self.team_board.team(oid)]

    async def inbox_items(self) -> list[dict[str, Any]]:
        """What is waiting for the user (UI-01), without the knowledge proposals: those are counted apart."""
        generation = self._inbox_generation
        items: list[dict[str, Any]] = []
        for slot in self.working():
            # 72: each executor that asks has its own row, in the order its task started; the rest, one per turn.
            executors = executor_permissions.asking(slot.runtimes())
            items.extend(executor_permissions.inbox_item(runtime) for runtime in executors)
            waiting_permission = next((r["pending_permission_id"] for r in slot.runtimes()
                                       if r.get("pending_permission_id") and r not in executors), None)
            kind = pending_kind(waiting_permission, slot.runtime.get("questions"))
            if kind != "none" and (slot.runtime.get("running") or waiting_permission):
                items.append({
                    "kind": kind,
                    "title": i18n.t("An agent is waiting for your decision") if kind == "permission" else i18n.t("An agent has a question"),
                    "detail": short_title(str(slot.runtime.get("prompt") or ""), limit=120),
                    "conversation_id": slot.conversation_id,
                    "engine": slot.engine,
                })
        for oid in self.background_jobs:
            team = self.background_team(oid)
            items.append({
                "kind": "background", "title": i18n.t("Working in the background"),
                "detail": " · ".join(row["title"] for row in team if row["title"])[:120],
                "team": team,
                "conversation_id": oid, "engine": "orchestrator", "run_id": f"background:{oid}",
            })
        for copy in await asyncio.to_thread(self.copies.all):
            if self.slots.project_busy(copy.workdir) or copy.conversation_id in self.background_jobs:
                continue
            # C-21: Git only for a copy whose files may have changed since they were last looked at.
            files = self.copies.known_pending(copy.id)
            if files is None:
                try:
                    _, files = await asyncio.to_thread(self.copies.pending, copy)
                except Exception:  # noqa: BLE001 - a copy with a broken Git must not take «Waiting for you» down (B13)
                    logger.warning("The changes of a copy could not be read", exc_info=True)
                    continue
            if files:
                items.append({
                    "kind": "changes",
                    "title": i18n.t("Changes waiting for your approval"),
                    "detail": f"{Path(copy.project).name} · " + ", ".join(Path(f).name for f in files)[:100],
                    "conversation_id": copy.conversation_id or None,
                    "engine": copy.engine or None,
                })
        items.extend({"kind": "review" if note.get("kind") == "review" else "scheduled", "title": note["title"], "detail": note["detail"],
                      "conversation_id": note["conversation_id"], "engine": note["engine"],
                      "run_id": f"scheduled:{note['id']}", "source": note.get("source") or "",
                      "speech": note.get("speech") or "",
                      # The engine check has no conversation: «Open» takes to the settings where its results are read.
                      **({"target": "automation"} if note.get("kind") == "canary" else {})}
                     for note in await asyncio.to_thread(self.schedule_results.items))
        items.extend(await asyncio.to_thread(self.undelivered_items))
        if self.stale_memories is not None:
            try:
                if row := await self.stale_memories():
                    items.append(row)
            except Exception:  # noqa: BLE001 - a hint must not hide what waits for the owner
                logger.exception("Could not look for outdated memories")
        if self.team_talk is not None:  # CAP-13: a question of the team only the owner can answer
            items.extend(await asyncio.to_thread(self.team_talk.owner_items))
        # The title is added here, so it comes in the language of whoever is asking.
        items.extend({**item, "kind": "abandoned", "title": i18n.t("Cancelled: nobody answered the permission")}
                     for item in await asyncio.to_thread(self.abandoned_runs.items))
        for run in await asyncio.to_thread(self.run_journal.interrupted):
            items.append({
                "kind": "interrupted",
                "title": i18n.t("Turn interrupted by a server restart"),
                "detail": short_title(str(run.get("prompt") or ""), limit=120),
                "conversation_id": run.get("conversation_id"),
                "run_id": run.get("id"),
                "engine": run.get("engine"),
            })
        if generation == self._inbox_generation:
            self._inbox_count = (time.monotonic(), len(items))
        return items

    async def inbox_count(self) -> int:
        """How many rows «Waiting for you» has without the proposals, for the badges; `/status` asks often, so it is cached."""
        def fresh() -> bool:
            return self._inbox_count is not None and time.monotonic() - self._inbox_count[0] < INBOX_COUNT_CACHE_TTL

        if not fresh():
            async with self._inbox_count_lock:
                while not fresh():  # a resolution can invalidate a recount while it waits on Git
                    try:
                        await self.inbox_items()
                    except Exception:
                        logger.exception("Could not count what is waiting")
                        self._inbox_count = (time.monotonic(), 0)
        return self._inbox_count[1] if self._inbox_count else 0

    def undelivered_items(self) -> list[dict[str, Any]]:
        """The background reports that gave up waiting (or were left by a restart), for «Waiting for you»."""
        items = []
        for entry in self.orchestrations.pending_reports():
            report = entry["report"]
            if report.get("id") in self.delivering:
                continue
            reason = report.get("reason")
            why = (i18n.t("The project stayed busy with another turn.") if reason == BUSY
                   else i18n.t("The principal could not start: {}", report.get("error")) if reason == "start_failed"
                   else i18n.t("The server restarted before delivering it."))
            items.append({
                "kind": "undelivered", "title": i18n.t("Report not delivered"),
                "detail": f"{entry['title']} · {why}"[:200], "conversation_id": entry["orchestration_id"],
                "engine": "orchestrator", "run_id": f"undelivered:{entry['orchestration_id']}:{report['id']}",
                "report_id": report["id"],
            })
        return items

    async def dismiss_undelivered(self, run_id: str) -> bool:
        oid, _, report_id = run_id.removeprefix("undelivered:").partition(":")
        if report_id in self.delivering:
            return False
        return await asyncio.to_thread(self.orchestrations.remove_pending_report, oid, report_id)

    async def adjustment_items(self) -> list[dict[str, Any]]:
        """One row per team adjustment Loro proposes (an aptitude change, a capability that passed its test), each with
        the action that decides it, so it can be applied or ignored from «Activity» without opening the settings."""
        try:
            profile = await asyncio.to_thread(load_profile, self.orchestrator_profile_path)
            if profile is None:
                return []
            # Applying it later is refused if another team is active by then.
            team = (await asyncio.to_thread(ProfileStore(self.orchestrator_profile_path).load_state))["active_id"]
            since = (datetime.now(UTC) - timedelta(days=90)).isoformat()
            history = await asyncio.to_thread(self.orchestrations.all_messages_since, since)
            dismissed = await asyncio.to_thread(self.orchestrations.dismissals)
            outcomes = aptitude.outcomes_from_history(history)
            capabilities = await asyncio.to_thread(
                self.capability_probes.suggestions, lambda e: capability_still_open(profile, e))
        except Exception:
            logger.exception("Could not list the team adjustments")
            return []
        rows: list[dict[str, Any]] = []
        for sug in aptitude.suggestions(outcomes, profile.executors, dismissed):
            area = i18n.t(AREA_LABELS.get(sug.area, sug.area))
            rows.append({
                "kind": "proposals", "target": "adjustment", "conversation_id": None,
                "title": i18n.t("Adjust {}: {} {} → {}", sug.executor_id, area, sug.current, sug.proposed),
                "detail": i18n.t("{} % success over {} rated tasks", round(sug.success * 100), sug.rated),
                "action": {"type": "aptitude", "executor_id": sug.executor_id, "area": sug.area, "value": sug.proposed,
                           "profile_id": team},
                "apply_label": i18n.t("Apply"),
            })
        for entry in capabilities:
            label = i18n.t(CAPABILITY_LABELS.get(entry["capability"], entry["capability"]))
            rows.append({
                "kind": "proposals", "target": "adjustment", "conversation_id": None,
                "title": i18n.t("{} passed Loro's test: «{}»", entry["executor_id"], label),
                "detail": (i18n.t("Only in {}. Mark it «Yes»?", Path(entry["project"]).name)
                           if entry["capability"] == "build_and_test" and entry["project"] else i18n.t("Mark it «Yes»?")),
                "action": {"type": "capability", "executor_id": entry["executor_id"], "project": entry["project"],
                           "capability": entry["capability"], "profile_id": team},
                "apply_label": i18n.t("Mark «Yes»"),
            })
        return rows

    async def profile_proposal_count(self) -> int:
        """Teams proposed for the orchestrator and waiting for review (read now, never from the cache)."""
        try:
            return len(await asyncio.to_thread(self.orchestrations.list_profile_proposals, "pending"))
        except Exception:
            logger.exception("Could not count proposed teams")
            return 0

    async def pending_proposals(self, workdir: str | None) -> dict[str, int]:
        """Knowledge and orchestrator proposals waiting for review, counted apart from «Waiting for you»."""
        memories = 0
        skills = 0
        orchestrator = 0
        try:
            memories, skills = await asyncio.to_thread(self.knowledge_store.pending_counts, workdir)
        except Exception:
            logger.exception("Could not count knowledge proposals")
        now_mono = time.monotonic()
        cached = self.orch_suggestions_cache.get(now_mono)
        if cached is not None:
            orchestrator = cached
        else:
            try:
                profile = await asyncio.to_thread(load_profile, self.orchestrator_profile_path)
                if profile is not None:
                    since = (datetime.now(UTC) - timedelta(days=90)).isoformat()
                    history = await asyncio.to_thread(self.orchestrations.all_messages_since, since)
                    dismissed = await asyncio.to_thread(self.orchestrations.dismissals)
                    outcomes = aptitude.outcomes_from_history(history)
                    orchestrator = len(aptitude.suggestions(outcomes, profile.executors, dismissed))
                    orchestrator += len(await asyncio.to_thread(
                        self.capability_probes.suggestions, lambda e: capability_still_open(profile, e)))
            except Exception:
                logger.exception("Could not count orchestrator suggestions")
            self.orch_suggestions_cache.set(now_mono, orchestrator)
        try:  # teams proposed for the orchestrator, reviewed in its settings like the suggestions
            orchestrator += len(await asyncio.to_thread(self.orchestrations.list_profile_proposals, "pending"))
        except Exception:
            logger.exception("Could not count proposed teams")
        return {
            "memories": memories,
            "skills": skills,
            "orchestrator": orchestrator,
            "total": memories + skills + orchestrator,
        }
