"""The helper engine (minimal): who does Loro's small jobs.

One setting in «Automation»: none (the default) or an engine and a model, usually a cheap one. The small jobs are the
ones that word something short from text Loro already has: a commit message, a conversation's summary and name, and the
rule learnt from the owner's corrections. They run read-only and without tools (`one_shot`).

None, an engine that is not installed or one with little quota left: each job does what it did before the setting
existed (the conversation's own engine, or its own choice), so everything works without a helper. Reviews are never
helper jobs: a weak model must not judge the work of a strong one.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from .day_after import CHEAP_MODELS, MIN_QUOTA_PERCENT

JOBS = ("commit_message", "summary", "title", "learnt_rule")  # what the helper does when it is set


def model_for(engine: str, chosen: str) -> str:
    """The owner's model, or the cheapest one the engine names in a stable way ("" = the engine's default)."""
    return chosen or CHEAP_MODELS.get(engine, "")


class HelperEngine:
    def __init__(self, settings: Callable[[], Any], available: Callable[[], set[str]],
                 quota: Callable[[str, str], Awaitable[int | None]]) -> None:
        self.settings, self.available, self.quota = settings, available, quota

    def chosen(self) -> tuple[str, str]:
        """(engine, model) of the helper, or ("", "") when there is none or its engine is not installed."""
        settings = self.settings()
        engine = str(getattr(settings, "helper_engine", "") or "")
        if not engine or engine not in self.available():
            return "", ""
        return engine, model_for(engine, str(getattr(settings, "helper_model", "") or ""))

    async def pick(self, own_engine: str, own_model: str) -> tuple[str, str]:
        """Who does a small job: the helper when it is set, installed and has quota; else the job's own choice."""
        engine, model = self.chosen()
        if not engine:
            return own_engine, own_model
        try:
            left = await self.quota(engine, model)
        except Exception:  # noqa: BLE001 - an unreadable quota never blocks a small job: it is treated as unknown
            left = None
        floor = getattr(self.settings(), "quota_floor", MIN_QUOTA_PERCENT)
        if left is not None and left < floor:
            return own_engine, own_model
        return engine, model
