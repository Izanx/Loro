"""Quota windows that already reset must not keep showing 0 % (Android: «Ya se ha reiniciado» with an empty bar)."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.usage import expire_elapsed_windows, write_json
from loro_api.config import ServerConfig


def item(window: str, left: int, reset: datetime | None) -> dict[str, object]:
    return {"group": "Claude", "window": window, "remaining_percent": left, "reset_at": reset.isoformat() if reset else ""}


class ElapsedWindowTests(unittest.TestCase):
    def test_a_window_past_its_reset_is_full_again_without_a_reset_time(self) -> None:
        now = datetime.now(UTC)
        out = expire_elapsed_windows([item("5h", 0, now - timedelta(minutes=5)), item("Semanal", 56, now + timedelta(hours=13))], now)
        self.assertEqual((out[0]["remaining_percent"], out[0]["reset_at"]), (100, ""))
        self.assertEqual((out[1]["remaining_percent"], out[1]["reset_at"] != ""), (56, True))  # still running: untouched

    def test_windows_without_a_reset_time_are_left_alone(self) -> None:
        out = expire_elapsed_windows([item("Límite", 7, None)], datetime.now(UTC))
        self.assertEqual(out[0]["remaining_percent"], 7)

    def test_garbage_in_reset_time_is_ignored(self) -> None:
        bad = {"group": "x", "window": "5h", "remaining_percent": 3, "reset_at": "no es una fecha"}
        self.assertEqual(expire_elapsed_windows([bad], datetime.now(UTC))[0]["remaining_percent"], 3)


class ClaudeSnapshotTests(unittest.TestCase):
    def test_the_saved_snapshot_after_the_reset_reads_as_available(self) -> None:
        """Exactly the screenshot: 5 h window at 100 % used whose reset time passed minutes ago."""
        with tempfile.TemporaryDirectory() as tmp:
            adapter = ClaudeAdapter(Path(tmp))
            now = time.time()
            write_json(adapter.limits_file, {
                "five_hour": {"utilization": 1.0, "resetsAt": now - 300},
                "seven_day": {"utilization": 0.56, "resetsAt": now + 13 * 3600},
            })
            quotas = asyncio.run(adapter.get_usage(ServerConfig()))
            left = {q["window"]: q["remaining_percent"] for q in quotas}
            self.assertEqual(sorted(left.values()), [44, 100])  # before: [0, 44]


if __name__ == "__main__":
    unittest.main()
