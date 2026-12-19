import unittest

from loro_api.quota_errors import classify_error, had_side_effects


class ClassifyErrorTest(unittest.TestCase):
    def test_known_limit_wordings_are_quota(self) -> None:
        for message in (
            "You've hit your usage limit. Upgrade to Pro or try again in 2 hours.",
            "Claude AI usage limit reached|1796468830",
            "5-hour limit reached ∙ resets 3pm",
            "You've hit your 5-hour limit · resets 11:50am (Europe/Madrid)",
            "Your AI credits balance is too low to continue.",
            "429 RESOURCE_EXHAUSTED: Quota exceeded for model",
            "Rate limit exceeded, please retry later",
            "insufficient_quota",
            "Your workspace is out of credits. Ask your workspace owner to refill in order to continue.",
            "This request would exceed your available credits given your current in-flight requests. "
            "Retry after in-flight requests settle, or add credits.",
        ):
            with self.subTest(message=message):
                self.assertEqual(classify_error(message), "quota")

    def test_empty_quota_window_wins_over_text(self) -> None:
        snapshot = [{"window": "5h", "remaining_percent": 0}, {"window": "Semanal", "remaining_percent": 60}]
        self.assertEqual(classify_error("Codex terminó sin completar el turno (1).", snapshot), "quota")

    def test_auth_and_other(self) -> None:
        self.assertEqual(classify_error("Not logged in. Please run codex login"), "auth")
        self.assertEqual(classify_error("La carpeta de trabajo no existe: /tmp/x"), "other")
        self.assertEqual(classify_error(""), "unknown")

    def test_partial_quota_is_not_exhausted(self) -> None:
        snapshot = [{"window": "5h", "remaining_percent": 3}]
        self.assertEqual(classify_error("boom", snapshot), "other")


class SideEffectsTest(unittest.TestCase):
    def test_commands_and_edits_count(self) -> None:
        self.assertTrue(had_side_effects([{"type": "status", "state": "tool", "tool_name": "edit_file"}]))
        self.assertFalse(had_side_effects([{"type": "status", "state": "tool", "tool_name": "view_file"}]))
        self.assertFalse(had_side_effects([{"type": "status", "state": "thinking"}]))


if __name__ == "__main__":
    unittest.main()


class RealAgyCasesTests(unittest.TestCase):
    """Seen on 2026-12-05 with agy: Claude/GPT group at 0 %, Gemini group with quota left."""

    SNAPSHOT = [
        {"group": "Gemini Models", "window": "Weekly Limit", "remaining_percent": 2},
        {"group": "Gemini Models", "window": "Five Hour Limit", "remaining_percent": 100},
        {"group": "Claude and GPT models", "window": "Weekly Limit", "remaining_percent": 0},
        {"group": "Claude and GPT models", "window": "Five Hour Limit", "remaining_percent": 0},
    ]

    def test_config_error_is_not_quota_even_with_an_empty_window(self) -> None:
        from loro_api.quota_errors import classify_error

        msg = 'invalid model selection (--model "claude-sonnet-5-5-low" --effort "medium"): --model claude-sonnet-5-5-low conflicts with --effort=medium'
        self.assertEqual(classify_error(msg, self.SNAPSHOT, engine="agy", model="claude-sonnet-5-5-low"), "other")

    def test_only_the_model_family_window_counts(self) -> None:
        from loro_api.quota_errors import classify_error, remaining_quota_percent

        self.assertEqual(remaining_quota_percent(self.SNAPSHOT, "agy", "claude-sonnet-5-5-low"), 0)
        self.assertEqual(remaining_quota_percent(self.SNAPSHOT, "agy", "gemini-4-neon-high"), 2)
        self.assertIsNone(remaining_quota_percent(self.SNAPSHOT, "agy", "desconocido"))
        self.assertEqual(classify_error("Error inesperado", self.SNAPSHOT, engine="agy", model="claude-opus-5-5-high"), "quota")
        self.assertEqual(classify_error("Error inesperado", self.SNAPSHOT, engine="agy", model="gemini-4-neon-high"), "other")


class EffectiveQuotaTests(unittest.TestCase):
    def test_short_window_ranks_unless_a_window_is_nearly_empty(self) -> None:
        from loro_api.quota_errors import effective_quota_percent

        def snap(short: int, weekly: int) -> list[dict[str, object]]:
            return [{"group": "Codex", "window": "5h", "remaining_percent": short},
                    {"group": "Codex", "window": "Semanal", "remaining_percent": weekly}]

        self.assertEqual(effective_quota_percent(snap(95, 7), "codex", ""), 95)
        self.assertEqual(effective_quota_percent(snap(95, 3), "codex", ""), 3)
        self.assertEqual(effective_quota_percent(snap(0, 80), "codex", ""), 0)
        self.assertEqual(effective_quota_percent([{"group": "Codex", "window": "Límite", "remaining_percent": 40}], "codex", ""), 40)
        self.assertIsNone(effective_quota_percent([], "codex", ""))

    def test_other_window_labels_are_ranked(self) -> None:
        from loro_api.quota_errors import effective_quota_percent

        snap = [{"group": "X", "window": "5 hours", "remaining_percent": 90},
                {"group": "X", "window": "Weekly", "remaining_percent": 7}]
        self.assertEqual(effective_quota_percent(snap, "codex", ""), 90)


class ModelScopedWindowTests(unittest.TestCase):
    """ORCA-MOT-01: Claude's weekly Opus window at 0 % must not stop Sonnet or the default model."""

    snap = [{"group": "Claude", "window": "5h", "remaining_percent": 80},
            {"group": "Claude", "window": "Semanal", "remaining_percent": 60},
            {"group": "Claude", "window": "Semanal (Opus)", "remaining_percent": 0, "model_scope": "opus"}]

    def test_only_the_scoped_family_is_blocked(self) -> None:
        from loro_api.quota_errors import (
            classify_error,
            effective_quota_percent,
            remaining_quota_percent,
        )

        self.assertEqual(remaining_quota_percent(self.snap, "claude", "opus@high"), 0)
        self.assertEqual(effective_quota_percent(self.snap, "claude", "opus"), 0)
        for model in ("sonnet", "sonnet@high", "default", ""):
            self.assertEqual(remaining_quota_percent(self.snap, "claude", model), 60, model)
            self.assertEqual(effective_quota_percent(self.snap, "claude", model), 80, model)
        self.assertEqual(classify_error("exit 1", self.snap, engine="claude", model="sonnet"), "other")
        self.assertEqual(classify_error("exit 1", self.snap, engine="claude", model="opus"), "quota")

    def test_claude_adapter_tags_the_single_model_windows(self) -> None:
        from loro_api.adapters.usage import quota_item

        self.assertEqual(quota_item("Claude", "Semanal (Opus)", 100, None, "opus")["model_scope"], "opus")
        self.assertNotIn("model_scope", quota_item("Claude", "5h", 10, None))


class AgyEffortTests(unittest.TestCase):
    def test_effort_is_only_sent_to_models_that_accept_it(self) -> None:
        from loro_api.adapters.agy import model_accepts_effort

        for model in ("gemini-pro-orchestrator", "gemini-pro-orchestrator-neon", "gemini-pro-orchestrator-argon",
                      "claude-sonnet-5-5-low", "gemini-4-neon-high"):
            self.assertFalse(model_accepts_effort(model), model)
        self.assertTrue(model_accepts_effort("gemini-3-pro"))
