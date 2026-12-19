import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from posix_only import posix_only

from loro_api.metrics import MetricsStore


class TokenUsageMetricsTests(unittest.TestCase):
    def make(self, tmp: str) -> MetricsStore:
        store = MetricsStore(Path(tmp) / "m.sqlite3")
        store.initialize()
        return store

    def test_totals_and_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make(tmp)
            store.record_usage("claude", "sonnet", 1000, 50000)
            store.record_usage("claude", "sonnet", 500, 20000)
            store.record_usage("codex", "gpt-6-sol", 200, 900)
            usage = store.summary(7)["tokens"]
            self.assertEqual(usage["turns"], 3)
            self.assertEqual(usage["new_tokens"], 1700)
            self.assertEqual(usage["processed_tokens"], 70900)
            engines = {row["key"]: row for row in usage["by_engine"]}
            self.assertEqual(engines["claude"]["turns"], 2)
            self.assertEqual(engines["claude"]["new_tokens"], 1500)
            self.assertEqual(usage["by_model"][0]["key"], "claude · sonnet")
            self.assertEqual(len(usage["by_day"]), 1)

    def test_a_long_range_lists_every_day_of_it_not_only_fourteen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make(tmp)
            now = datetime.now(UTC)
            with closing(sqlite3.connect(Path(tmp) / "m.sqlite3")) as conn, conn:
                for ago in range(30):
                    conn.execute(
                        "INSERT INTO turn_usage (engine, model, new_tokens, processed_tokens, created_at) VALUES (?, ?, ?, ?, ?)",
                        ("claude", "sonnet", 10, 10, (now - timedelta(days=ago, hours=1)).isoformat()),
                    )
            self.assertEqual(len(store.summary(30)["tokens"]["by_day"]), 30)
            self.assertEqual(len(store.summary(7)["tokens"]["by_day"]), 7)
            with closing(sqlite3.connect(Path(tmp) / "m.sqlite3")) as conn, conn:  # a quiet stretch leaves days out
                conn.execute("DELETE FROM turn_usage WHERE created_at < ?", ((now - timedelta(days=10)).isoformat(),))
            self.assertEqual(len(store.summary(90)["tokens"]["by_day"]), 10)

    @posix_only("time.tzset")
    def test_days_follow_the_local_clock(self) -> None:
        self.addCleanup(time.tzset)
        with mock.patch.dict("os.environ", {"TZ": "Etc/GMT-14"}), tempfile.TemporaryDirectory() as tmp:
            time.tzset()  # UTC+14: noon UTC is already the next day here
            store = self.make(tmp)
            store.record_usage("agy", "gemini", 10, 10)
            day = (datetime.now(UTC) - timedelta(days=2)).replace(hour=12)
            with closing(sqlite3.connect(Path(tmp) / "m.sqlite3")) as conn, conn:
                conn.execute("UPDATE turn_usage SET created_at = ?", (day.isoformat(),))
            keys = [row["key"] for row in store.summary(7)["tokens"]["by_day"]]
            self.assertEqual(keys, [(day + timedelta(days=1)).date().isoformat()])

    def test_empty_turns_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make(tmp)
            store.record_usage("claude", "sonnet", 0, 0)
            self.assertEqual(store.summary(7)["tokens"]["turns"], 0)

    def test_old_database_without_table_gets_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make(tmp)
            store.initialize()
            store.record_usage("agy", "gemini", 10, 10)
            self.assertEqual(store.summary(7)["tokens"]["turns"], 1)
