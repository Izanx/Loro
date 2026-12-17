"""C-23 (REV-071): the server alone decides which quota counts. `/usage` and `/usage/all` send that number
(`available_percent`) and its window (`limiting`); the clients only paint them.

Owner's decisions (2026-12-10): the 5 % floor (not the clients' 15 %), the shortest window when several
windows are above it, «unknown» for a model without a group, and OpenCode's OpenRouter filter.
"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from asgi_client import request

from loro_api.adapters.registry import AdapterRegistry
from loro_api.config import ConfigManager
from loro_api.quota_errors import counting_quota, effective_quota_percent, limiting_quota
from loro_api.server import create_app

# The case from the plan: a window at 10 % and a 5 h window at 80 % → the 5 h window counts (80, not 10).
PLAN_CASE = [
    {"group": "Claude", "window": "Semanal", "remaining_percent": 10, "reset_at": ""},
    {"group": "Claude", "window": "5h", "remaining_percent": 80, "reset_at": "2026-12-10T20:00:00+00:00"},
]
# Claude's weekly Opus window, spent, only limits the Opus models.
OPUS_CASE = [
    {"group": "Claude", "window": "5h", "remaining_percent": 80, "reset_at": ""},
    {"group": "Claude", "window": "Semanal", "remaining_percent": 60, "reset_at": ""},
    {"group": "Claude", "window": "Semanal (Opus)", "remaining_percent": 0, "reset_at": "", "model_scope": "opus"},
]
# agy reports two groups: only the model's family counts; an unknown family stays unknown.
AGY_CASE = [
    {"group": "Gemini Models", "window": "Weekly Limit", "remaining_percent": 2},
    {"group": "Gemini Models", "window": "Five Hour Limit", "remaining_percent": 100},
    {"group": "Claude and GPT models", "window": "Weekly Limit", "remaining_percent": 0},
    {"group": "Claude and GPT models", "window": "Five Hour Limit", "remaining_percent": 0},
]


class CountingRuleTests(unittest.TestCase):
    def test_a_short_window_counts_over_a_tighter_long_window_above_the_floor(self) -> None:
        self.assertEqual(effective_quota_percent(PLAN_CASE, "claude", "claude-sonnet-5-5"), 80)
        self.assertEqual(limiting_quota(PLAN_CASE, "claude", "claude-sonnet-5-5")["window"], "5h")

    def test_a_window_at_or_below_the_5_percent_floor_always_counts(self) -> None:
        spent_week = [
            {"group": "Claude", "window": "Semanal", "remaining_percent": 4},
            {"group": "Claude", "window": "5h", "remaining_percent": 90},
        ]
        counted = counting_quota(spent_week, "claude", "claude-sonnet-5-5")
        self.assertEqual((counted["available_percent"], counted["limiting"]["window"]), (4, "Semanal"))

    def test_five_percent_exactly_still_counts_as_the_floor(self) -> None:
        week = [{"group": "Claude", "window": "Semanal", "remaining_percent": 5}, {"group": "Claude", "window": "5h", "remaining_percent": 50}]
        self.assertEqual(effective_quota_percent(week, "claude", "claude-sonnet-5-5"), 5)

    def test_the_scope_of_a_model_window_depends_on_the_model(self) -> None:
        self.assertEqual(counting_quota(OPUS_CASE, "claude", "claude-opus-5-5")["available_percent"], 0)
        sonnet = counting_quota(OPUS_CASE, "claude", "claude-sonnet-5-5")
        self.assertEqual((sonnet["available_percent"], sonnet["limiting"]["window"]), (80, "5h"))

    def test_agy_uses_the_group_of_the_model_family(self) -> None:
        self.assertEqual(counting_quota(AGY_CASE, "agy", "gemini-4-neon-high")["available_percent"], 2)
        self.assertEqual(counting_quota(AGY_CASE, "agy", "claude-opus-5-5")["available_percent"], 0)

    def test_a_model_without_a_group_is_unknown_not_another_groups_number(self) -> None:
        self.assertEqual(counting_quota(AGY_CASE, "agy", "desconocido"), {"available_percent": None, "limiting": None})

    def test_opencode_ignores_openrouter_for_other_providers(self) -> None:
        quotas = [
            {"group": "OpenRouter", "window": "5h", "remaining_percent": 0},
            {"group": "Zen", "window": "5h", "remaining_percent": 70},
        ]
        counted = counting_quota(quotas, "opencode", "anthropic/claude-sonnet")
        self.assertEqual((counted["available_percent"], counted["limiting"]["group"]), (70, "Zen"))

    def test_no_quotas_means_no_number(self) -> None:
        self.assertEqual(counting_quota([], "claude", "claude-sonnet-5-5"), {"available_percent": None, "limiting": None})


class FakeEngine:
    """Stands in for an engine that answers its quota windows."""

    capabilities = SimpleNamespace(supports_quotas=True)

    def __init__(self, engine_id: str, quotas: list[dict[str, Any]]) -> None:
        self.engine_id = engine_id
        self.display_name = engine_id
        self.quotas = quotas

    def is_available(self, cfg: Any) -> bool:
        return True

    async def get_usage(self, cfg: Any) -> list[dict[str, Any]]:
        return self.quotas


class UsageRoutesTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(Path(tmp.name))
        self.engine = FakeEngine("claude", PLAN_CASE)
        # patched before create_app: the routes keep the adapter they were given at startup
        patchers = [
            mock.patch.object(AdapterRegistry, "get_adapter", side_effect=lambda engine_id, *a, **k: self.engine),
            mock.patch.object(AdapterRegistry, "list_adapters", return_value=[self.engine]),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_usage_sends_the_number_and_its_window(self) -> None:
        status, data, _ = request(self.app, "GET", "/usage?engine=claude&refresh=true&model=claude-sonnet-5-5", token=self.key)
        self.assertEqual(status, 200)
        self.assertEqual(data["available_percent"], 80)
        self.assertEqual((data["limiting"]["window"], data["limiting"]["remaining_percent"]), ("5h", 80))

    def test_usage_follows_the_model_asked_for(self) -> None:
        self.engine.quotas = OPUS_CASE
        _, opus, _ = request(self.app, "GET", "/usage?engine=claude&refresh=true&model=claude-opus-5-5", token=self.key)
        self.assertEqual((opus["available_percent"], opus["limiting"]["window"]), (0, "Semanal (Opus)"))
        _, sonnet, _ = request(self.app, "GET", "/usage?engine=claude&refresh=true&model=claude-sonnet-5-5", token=self.key)
        self.assertEqual((sonnet["available_percent"], sonnet["limiting"]["window"]), (80, "5h"))

    def test_usage_all_sends_the_number_and_its_window_for_each_engine(self) -> None:
        status, data, _ = request(self.app, "GET", "/usage/all", token=self.key)
        self.assertEqual(status, 200)
        (engine,) = data["engines"]
        self.assertEqual(engine["available_percent"], 80)
        self.assertEqual((engine["limiting"]["window"], engine["limiting"]["remaining_percent"]), ("5h", 80))
        self.assertEqual(len(engine["quotas"]), 2)


if __name__ == "__main__":
    unittest.main()
