"""Each engine's quota and its recent failures (REV-068): one object every route and turn asks.

Before, these helpers lived in the engine and orchestrator route modules and the others looked them up late
(`ctx.later`). The cache, the failures and who refreshes them are kept here.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from . import i18n
from .adapters import AgentAdapter
from .adapters.claude import DEFAULT_MODEL as CLAUDE_DEFAULT_MODEL
from .adapters.codex import DEFAULT_MODEL as CODEX_DEFAULT_MODEL
from .adapters.opencode import DEFAULT_MODEL as OPENCODE_DEFAULT_MODEL
from .adapters.registry import AdapterRegistry
from .config import ConfigManager
from .local_models import is_local, local_providers
from .metrics import MetricsStore
from .orchestrator.routing import FailureReason
from .orchestrator.usage import usage_meta
from .quota_errors import classify_error, counting_quota, effective_quota_percent, had_side_effects
from .quota_notices import QuotaNotices
from .run_slots import CURRENT_SLOT
from .server_shared import (
    ORCH_QUOTA_PROBE_SECONDS,
    ORCH_QUOTA_STALE_SECONDS,
    USAGE_CACHE_SECONDS,
    USAGE_TIMEOUT_SECONDS,
)

logger = logging.getLogger("loro-api")

Quotas = list[dict[str, Any]]


class UsageService:
    def __init__(self, cfg_mgr: ConfigManager, adapters: AdapterRegistry, metrics: MetricsStore,
                 background_tasks: set[asyncio.Task[None]]) -> None:
        self.cfg_mgr = cfg_mgr
        self.adapters = adapters
        self.metrics = metrics
        self.background_tasks = background_tasks
        # Last good quota snapshot per engine: (monotonic time, quotas).
        self.cache: dict[str, tuple[float, Quotas]] = {}
        # A quota or sign-in failure, by engine (or agy model family): (kind, monotonic time it expires).
        self.failures: dict[str, tuple[str, float]] = {}
        self._refreshing: set[str] = set()
        # C-59: «out of quota» notices for the owner; the server gives it the announcer once the queue exists.
        self.notices = QuotaNotices()

    def default_model_for(self, engine: str) -> str:
        return self.cfg_mgr.config.engine(engine).default_model or {
            "codex": CODEX_DEFAULT_MODEL, "claude": CLAUDE_DEFAULT_MODEL, "opencode": OPENCODE_DEFAULT_MODEL,
        }.get(engine, "")

    # ----- quota -----

    async def _refresh(self, adapter: AgentAdapter) -> None:
        try:
            quotas = await asyncio.wait_for(adapter.get_usage(self.cfg_mgr.config), timeout=USAGE_TIMEOUT_SECONDS)
            self.cache[adapter.engine_id] = (time.monotonic(), quotas)
        except (TimeoutError, RuntimeError, OSError) as exc:  # SVR-15: a launch error must not kill the task
            logger.warning("Could not refresh the limits of %s: %s", adapter.engine_id, exc)
        finally:
            self._refreshing.discard(adapter.engine_id)

    def cached(self, adapter: AgentAdapter) -> Quotas | None:
        """Last known quotas, refreshing old ones in the background: some CLIs take seconds to answer."""
        cached = self.cache.get(adapter.engine_id)
        if cached is None:
            return None
        if time.monotonic() - cached[0] >= USAGE_CACHE_SECONDS and adapter.engine_id not in self._refreshing:
            self._refreshing.add(adapter.engine_id)
            task = asyncio.create_task(self._refresh(adapter))
            self.background_tasks.add(task)
            task.add_done_callback(self.background_tasks.discard)
        return cached[1]

    async def read(self, adapter: AgentAdapter) -> Quotas:
        """Ask the engine now (it may raise RuntimeError) and keep the answer."""
        quotas = await adapter.get_usage(self.cfg_mgr.config)
        self.cache[adapter.engine_id] = (time.monotonic(), quotas)
        return quotas

    async def all(self, refresh: bool = False) -> dict[str, Any]:
        """Quota windows of every installed engine, so clients can show them side by side."""

        async def engine_usage(adapter: AgentAdapter) -> dict[str, Any]:
            item: dict[str, Any] = {"id": adapter.engine_id, "name": adapter.display_name, "quotas": [], "error": ""}
            known = None if refresh else self.cached(adapter)
            if known is not None:
                item["quotas"] = known
                return item
            cached = self.cache.get(adapter.engine_id)
            started = time.monotonic()
            try:
                quotas = await asyncio.wait_for(adapter.get_usage(self.cfg_mgr.config), timeout=USAGE_TIMEOUT_SECONDS)
                self.cache[adapter.engine_id] = (time.monotonic(), quotas)
                item["quotas"] = quotas
            except TimeoutError:
                # A busy CLI can stall its usage command; never let it hold the whole response.
                logger.warning("Usage of %s timed out after %.1fs", adapter.engine_id, time.monotonic() - started)
                if cached:
                    item["quotas"] = cached[1]
                else:
                    item["error"] = i18n.t("It did not answer in time.")
            except (RuntimeError, OSError) as exc:
                logger.warning("Usage of %s failed: %s", adapter.engine_id, exc)
                item["quotas"] = cached[1] if cached else []
                item["error"] = "" if cached else (str(exc) or i18n.t("Could not read the limits."))
            return item

        engines = [
            adapter
            for adapter in self.adapters.list_adapters()
            if adapter.capabilities.supports_quotas and adapter.is_available(self.cfg_mgr.config)
        ]
        items = list(await asyncio.gather(*(engine_usage(adapter) for adapter in engines)))
        for item in items:  # each engine's number is for its default model (`/usage?engine=&model=` gives another)
            engine_id = str(item["id"])
            item.update(counting_quota(item["quotas"], engine_id, self.default_model_for(engine_id)))
        return {"engines": items}

    async def quota_remaining(self, engine: str, model: str, *, refresh: bool = False) -> int | None:
        """The percentage left for that model, for the orchestrator and the queue; None when unknown."""
        adapter = self.adapters.get_adapter(engine)
        if not getattr(getattr(adapter, "capabilities", None), "supports_quotas", False):
            return None
        if engine == "opencode" and is_local(model, local_providers(self.cfg_mgr.config.default_workdir)):
            return None  # a model on this computer has no quota: nothing waits for it and nothing is kept for it
        cached = self.cache.get(engine)
        age = time.monotonic() - cached[0] if cached else None
        # Fresh cache: use it. Otherwise one short probe (callers query all candidates in parallel),
        # falling back to a reading of up to 15 min; unknown stays neutral (never blocks).
        if refresh or cached is None or age is None or age >= USAGE_CACHE_SECONDS:
            try:
                quotas = await asyncio.wait_for(adapter.get_usage(self.cfg_mgr.config), timeout=ORCH_QUOTA_PROBE_SECONDS)
                self.cache[engine] = (time.monotonic(), quotas)
                cached = self.cache[engine]
            except (TimeoutError, RuntimeError, OSError) as exc:
                logger.info("Quota of %s unavailable to the orchestrator: %s", engine, exc or "tiempo agotado")
                if cached is None or age is None or age >= ORCH_QUOTA_STALE_SECONDS:
                    return None
        assert cached is not None
        return effective_quota_percent(cached[1], engine, model or self.default_model_for(engine))

    def cached_counting(self, engine: str, model: str) -> dict[str, Any]:
        """CAP-28: the number that counts for that model, from the cache only (never waits on an engine).

        `available_percent` and `limiting` are None when nothing is cached or no window counts.
        """
        cached = self.cache.get(engine)
        if cached is None:
            return {"available_percent": None, "limiting": None}
        return counting_quota(cached[1], engine, model or self.default_model_for(engine))

    def record_turn_usage(self, engine: str, model: str, usage: Any) -> None:
        unified = usage_meta(usage)
        if unified:
            self.metrics.record_usage(engine, model, unified.get("new_tokens", 0), unified.get("processed_tokens", 0))

    # ----- failures -----

    def describe_failure(
        self, engine_id: str, message: str, tool_events: list[dict[str, Any]], model: str = "",
        orchestration_id: str = "", conversation_id: str = "",
    ) -> dict[str, Any]:
        """Tag a failed turn: why it failed and whether it may already have changed files.

        A quota failure also tells the owner (C-59), whichever turn it was: the conversation is the one of the
        turn (given, or the one of the turn running in this task), or the orchestration when given.
        """
        cached = self.cache.get(engine_id)
        kind = classify_error(message, cached[1] if cached else None, engine=engine_id, model=model)
        if kind == "quota":
            self._tell_owner(engine_id, model, message, cached[1] if cached else None, orchestration_id, conversation_id)
        effects = had_side_effects(tool_events)
        if kind in {"auth", "quota"}:
            self.metrics.record("rechazo_cuota" if kind == "quota" else "sesion_caducada", engine_id, model)
            # A quota rejection only covers the model family that hit it (agy: Gemini vs Claude/GPT).
            key = self.failure_key(engine_id, model) if kind == "quota" else engine_id
            self.failures[key] = (kind, time.monotonic() + (900 if kind == "auth" else 1800))
        # Real CLI wording is what refines quota_errors.py: keep it in the log.
        logger.warning("Agent turn failed (engine=%s, kind=%s, effects=%s): %s", engine_id, kind, effects, message[:300])
        return {"error_kind": kind, "had_effects": effects}

    def _tell_owner(self, engine_id: str, model: str, message: str, quotas: Quotas | None,
                    orchestration_id: str, conversation_id: str) -> None:
        slot = CURRENT_SLOT.get()
        if not conversation_id and not orchestration_id and slot is not None:
            conversation_id = str(slot.conversation_id or "")
        try:
            adapter = self.adapters.get_adapter(engine_id)
            self.notices.publish(
                engine=engine_id, engine_name=str(adapter.display_name if adapter.engine_id == engine_id else engine_id),
                model=model or self.default_model_for(engine_id), message=message, quotas=quotas,
                conversation_id="" if orchestration_id else conversation_id,
                orchestration_id=orchestration_id, workdir=slot.origin if slot is not None else "",
            )
        except Exception:  # a notice must never change how the turn ends
            logger.exception("Could not announce the quota notice of %s", engine_id)

    def failure_key(self, engine_id: str, model: str) -> str:
        if engine_id != "agy":
            return engine_id
        name = (model or self.default_model_for(engine_id)).casefold()
        return "agy:claude-gpt" if name.startswith(("claude", "gpt", "o1", "o3", "o4")) else "agy:gemini"

    def recent_failure(self, engine_id: str, model: str = "") -> FailureReason | None:
        key = next((k for k in (engine_id, self.failure_key(engine_id, model)) if k in self.failures), None)
        item = self.failures.get(key) if key else None
        if item is None or key is None:
            return None
        if item[1] <= time.monotonic():
            self.failures.pop(key, None)
            return None
        if item[0] == "auth":
            return FailureReason(i18n.t("has an expired sign-in (failed less than 15 min ago)"), "auth")
        return FailureReason(i18n.t("ran out of quota less than 30 min ago"), "quota")
