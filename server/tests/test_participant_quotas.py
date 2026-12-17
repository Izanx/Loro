"""CAP-28: the principal and each executor with the quota window that counts for their model."""

import unittest
from typing import Any

from loro_api.orchestrator import OrchestratorProfile
from loro_api.orchestrator.quota_view import participant_quotas


def profile(**extra: Any) -> OrchestratorProfile:
    raw: dict[str, Any] = {
        "principal": {"engine": "claude", "model": "opus"},
        "executors": [
            {"id": "sonnet", "engine": "claude", "model": "sonnet"},
            {"id": "codex", "engine": "codex", "model": "gpt-5"},
        ],
    }
    raw.update(extra)
    return OrchestratorProfile.from_dict(raw)


def counting(readings: dict[str, int | None]):  # type: ignore[no-untyped-def]
    def read(engine: str, model: str) -> dict[str, Any]:
        percent = readings.get(f"{engine}/{model}")
        window = {"window": "5h", "group": "", "remaining_percent": percent, "reset_at": "2026-12-11T00:00:00Z"}
        return {"available_percent": percent, "limiting": window if percent is not None else None}
    return read


class ParticipantQuotaTests(unittest.TestCase):
    def test_each_participant_has_the_window_that_counts(self) -> None:
        out = participant_quotas(profile(), counting({"claude/opus": 80, "claude/sonnet": 40, "codex/gpt-5": 90}))
        self.assertEqual(out["principal"]["percent"], 80)
        self.assertEqual(out["executors"]["sonnet"]["window"], "5h")
        self.assertEqual(out["executors"]["codex"]["reset_at"], "2026-12-11T00:00:00Z")
        self.assertFalse(any(item["below_reserve"] for item in out["executors"].values()))

    def test_below_the_reserve_says_who_takes_over(self) -> None:
        out = participant_quotas(profile(min_executor_remaining_percent=30),
                                 counting({"claude/sonnet": 10, "codex/gpt-5": 90}))
        self.assertTrue(out["executors"]["sonnet"]["below_reserve"])
        self.assertEqual(out["executors"]["sonnet"]["falls_to"], "codex")
        self.assertFalse(out["executors"]["codex"]["below_reserve"])

    def test_nobody_to_take_over_is_none(self) -> None:
        out = participant_quotas(profile(min_executor_remaining_percent=30),
                                 counting({"claude/sonnet": 10, "codex/gpt-5": 5}))
        self.assertIsNone(out["executors"]["sonnet"]["falls_to"])

    def test_unknown_quota_is_never_below_the_reserve(self) -> None:
        out = participant_quotas(profile(min_executor_remaining_percent=30, min_principal_remaining_percent=20), counting({}))
        self.assertIsNone(out["principal"]["percent"])
        self.assertFalse(out["principal"]["below_reserve"])
        self.assertFalse(out["executors"]["sonnet"]["below_reserve"])

    def test_the_principal_reserve_applies_to_the_principal(self) -> None:
        out = participant_quotas(profile(min_principal_remaining_percent=20), counting({"claude/opus": 15}))
        self.assertTrue(out["principal"]["below_reserve"])


if __name__ == "__main__":
    unittest.main()
