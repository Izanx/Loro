"""C-15: findings of the release review that touch the server.

- The search across every engine orders by a comparable instant: OpenCode writes UTC with an offset,
  Claude, Codex and Antigravity naive local time.
- The token statistics split by day in the Mac's local time, although rows are stored in UTC.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fakes import ScriptedRegistry
from posix_only import posix_only

from loro_api.config import ConfigManager
from loro_api.metrics import MetricsStore
from loro_api.recency import parse_time
from loro_api.routes.conversation_list import instant_of, newest_first
from loro_api.server import create_app


class LocalZone:
    """Runs a test as if the Mac were in another time zone (POSIX: «Etc/GMT-1» is UTC+1)."""

    def __init__(self, zone: str) -> None:
        self.zone = zone
        self.saved: str | None = None

    def __enter__(self) -> None:
        self.saved = os.environ.get("TZ")
        os.environ["TZ"] = self.zone
        time.tzset()

    def __exit__(self, *_exc: object) -> None:
        if self.saved is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.saved
        time.tzset()


def legacy_key(conversation: dict[str, Any]) -> str:
    """The text key the all-engines search sorted by before C-15: it drops the zone."""
    return str(conversation.get("modified") or "").replace("T", " ")[:16]


class Engine:
    engine_id = "fake"
    display_name = "Fake"
    capabilities = SimpleNamespace(supports_quotas=False, native_search=False, keeps_workdir=False)

    def __init__(self, conversations: list[dict[str, Any]]) -> None:
        self.conversations = conversations

    def is_available(self, _config: object) -> bool:
        return True

    async def list_conversations(self, *_args: object, **_kw: object) -> list[dict[str, Any]]:
        return [dict(c) for c in self.conversations]


def route(app: Any, path: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path and "GET" in getattr(r, "methods", set()))


class SearchOrderTests(unittest.TestCase):
    # At UTC+1, Claude's 09:30 local is 08:30 UTC: older than OpenCode's 09:00 UTC.
    claude = {"id": "claude-1", "title": "local", "modified": "2026-12-10 09:30", "engine": "claude"}
    opencode = {"id": "open-1", "title": "utc", "modified": "2026-12-10T09:00:00+00:00", "engine": "opencode"}

    @posix_only("time.tzset")
    def test_the_old_text_key_put_the_older_local_one_first(self) -> None:
        with LocalZone("Etc/GMT-1"):
            wrong = sorted([self.opencode, self.claude], key=legacy_key, reverse=True)
        self.assertEqual([c["id"] for c in wrong], ["claude-1", "open-1"])

    @posix_only("time.tzset")
    def test_utc_and_local_times_are_ordered_by_their_instant(self) -> None:
        with LocalZone("Etc/GMT-1"):
            ordered = newest_first([self.claude, self.opencode])
        self.assertEqual([c["id"] for c in ordered], ["open-1", "claude-1"])

    @posix_only("time.tzset")
    def test_codex_iso_local_and_a_z_suffix_compare_too(self) -> None:
        codex = {"id": "codex-1", "modified": "2026-12-10T10:10:00"}  # local, 09:10 UTC at UTC+1
        zulu = {"id": "z-1", "modified": "2026-12-10T09:20:00Z"}
        with LocalZone("Etc/GMT-1"):
            ordered = newest_first([codex, zulu, self.claude])
        self.assertEqual([c["id"] for c in ordered], ["z-1", "codex-1", "claude-1"])

    def test_the_instant_already_computed_is_used_and_unreadable_dates_go_last(self) -> None:
        known = {"id": "k", "modified": "garbage", "last_used": 2_000_000_000}
        unknown = {"id": "u", "modified": "garbage"}
        self.assertEqual(instant_of(known), 2_000_000_000)
        self.assertEqual(instant_of(unknown), 0)
        self.assertEqual([c["id"] for c in newest_first([unknown, self.opencode, known])], ["k", "open-1", "u"])

    @posix_only("time.tzset")
    def test_listed_conversations_carry_a_zone_aware_instant(self) -> None:
        engine = Engine([
            {"id": "c-local", "title": "a", "workdir": "/", "modified": "2026-12-10 09:30"},
            {"id": "c-utc", "title": "b", "workdir": "/", "modified": "2026-12-10T09:00:00+00:00"},
        ])
        with LocalZone("Etc/GMT-1"):
            temp = Path(tempfile.mkdtemp())
            with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(engine)):
                app = create_app(ConfigManager(temp / "data"))
            listed = asyncio.run(route(app, "/conversations")(limit=20, engine="fake"))["conversations"]
            by_id = {c["id"]: c["last_used"] for c in listed}
            self.assertEqual(by_id["c-local"], int(datetime(2026, 12, 10, 8, 30, tzinfo=UTC).timestamp()))
            self.assertEqual(by_id["c-utc"], int(datetime(2026, 12, 10, 9, 0, tzinfo=UTC).timestamp()))
            self.assertEqual([c["id"] for c in newest_first(listed)], ["c-utc", "c-local"])


class ClaudeModifiedTimeTests(unittest.TestCase):
    @posix_only("time.tzset")
    def test_claude_utc_timestamps_are_listed_in_local_time(self) -> None:
        """Claude's transcripts say «…Z»: cutting the zone off made them look an hour older in Spain."""
        from loro_api.adapters.claude import _local_minute

        with LocalZone("Etc/GMT-1"):
            self.assertEqual(_local_minute("2026-12-10T10:16:33.331Z"), "2026-12-10 11:16")
            self.assertEqual(parse_time(_local_minute("2026-12-10T10:16:33.331Z")),
                             int(datetime(2026, 12, 10, 10, 16, tzinfo=UTC).timestamp()))
        self.assertEqual(_local_minute("2026-12-10 09:30"), "2026-12-10 09:30")  # already local, no zone
        self.assertEqual(_local_minute("rubbish"), "rubbish")


class UsageByLocalDayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = MetricsStore(Path(tempfile.mkdtemp()) / "metrics.db")
        self.store.initialize()

    def insert(self, created_at: datetime, tokens: int) -> None:
        with self.store._connection() as conn:
            conn.execute(
                "INSERT INTO turn_usage (engine, model, new_tokens, processed_tokens, created_at) VALUES (?, ?, ?, ?, ?)",
                ("claude", "m", tokens, tokens, created_at.isoformat()),
            )

    @posix_only("time.tzset")
    def test_a_turn_after_local_midnight_counts_for_the_next_day(self) -> None:
        day = (datetime.now(UTC) - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
        self.insert(day.replace(hour=12), 10)  # 14:00 local
        self.insert(day.replace(hour=23, minute=30), 5)  # 01:30 local, already the next day
        with LocalZone("Etc/GMT-2"):  # UTC+2
            by_day = {row["key"]: row["new_tokens"] for row in self.store.usage_summary(30)["by_day"]}
        next_day = (day + timedelta(days=1)).date().isoformat()
        self.assertEqual(by_day, {day.date().isoformat(): 10, next_day: 5})

    @posix_only("time.tzset")
    def test_west_of_utc_an_early_utc_turn_counts_for_the_day_before(self) -> None:
        day = (datetime.now(UTC) - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
        self.insert(day.replace(hour=1), 7)  # 20:00 local of the day before
        with LocalZone("Etc/GMT+5"):  # UTC-5
            by_day = {row["key"]: row["new_tokens"] for row in self.store.usage_summary(30)["by_day"]}
        self.assertEqual(by_day, {(day - timedelta(days=1)).date().isoformat(): 7})

    def test_rows_are_still_stored_in_utc(self) -> None:
        self.store.record_usage("claude", "m", 3, 4)
        with self.store._connection() as conn:
            stored = conn.execute("SELECT created_at FROM turn_usage").fetchone()["created_at"]
        self.assertTrue(stored.endswith("+00:00"), stored)


if __name__ == "__main__":
    unittest.main()
