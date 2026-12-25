"""C-59: a turn that runs out of quota tells the owner, whichever turn it was (chat, queue), with the reset time
only when it is really known, and `/status` says how the last turns ended."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

from fakes import ScriptedAdapter, ScriptedRegistry

from loro_api.config import ConfigManager
from loro_api.prompt_queue import QueueRequest
from loro_api.quota_errors import exhausted_reset
from loro_api.quota_notices import QuotaNotices, reset_from_text
from loro_api.schemas import ChatRequest
from loro_api.server import create_app

NOW = datetime(2026, 12, 10, 17, 20, tzinfo=UTC)  # 18:20 in Madrid


def _route(app: Any, path: str) -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path)


class ResetFromTextTests(unittest.TestCase):
    def test_claude_clock_time_in_its_zone(self) -> None:
        reset = reset_from_text("You've hit your 5-hour limit · resets 7pm (Europe/Madrid)", NOW)
        self.assertEqual(datetime.fromisoformat(reset), datetime(2026, 12, 10, 19, 0, tzinfo=ZoneInfo("Europe/Madrid")))

    def test_a_time_already_gone_today_is_tomorrow(self) -> None:
        reset = reset_from_text("5-hour limit reached ∙ resets 11:50am (Europe/Madrid)", NOW)
        self.assertEqual(datetime.fromisoformat(reset), datetime(2026, 12, 11, 11, 50, tzinfo=ZoneInfo("Europe/Madrid")))

    def test_dates_epochs_and_relative_times(self) -> None:
        weekly = reset_from_text("Weekly limit reached · resets Dec 14, 3pm (Europe/Madrid)", NOW)
        self.assertEqual(datetime.fromisoformat(weekly), datetime(2026, 12, 14, 15, 0, tzinfo=ZoneInfo("Europe/Madrid")))
        self.assertEqual(reset_from_text("Claude AI usage limit reached|1796468830", NOW),
                         datetime.fromtimestamp(1796468830, UTC).isoformat())
        later = reset_from_text("You've hit your usage limit. Upgrade to Pro or try again in 2 hours 30 minutes.", NOW)
        self.assertEqual(datetime.fromisoformat(later), NOW + timedelta(hours=2, minutes=30))
        agy = reset_from_text("RESOURCE_EXHAUSTED: Your quota will reset after 2h30m4s.", NOW)
        self.assertEqual(datetime.fromisoformat(agy), NOW + timedelta(hours=2, minutes=30, seconds=4))

    def test_nothing_is_invented(self) -> None:
        for message in ("Rate limit exceeded (429)", "insufficient_quota", "You've hit your 5-hour limit",
                        "resets 3", "429 RESOURCE_EXHAUSTED: Quota exceeded for model"):
            with self.subTest(message=message):
                self.assertEqual(reset_from_text(message, NOW), "")


class ExhaustedResetTests(unittest.TestCase):
    def test_only_exhausted_future_windows_count_and_the_latest_wins(self) -> None:
        five = (NOW + timedelta(hours=1)).isoformat()
        week = (NOW + timedelta(days=2)).isoformat()
        quotas = [{"window": "5h", "remaining_percent": 0, "reset_at": five},
                  {"window": "Semanal", "remaining_percent": 0, "reset_at": week}]
        self.assertEqual(exhausted_reset(quotas, "claude", "sonnet", NOW), week)
        self.assertEqual(exhausted_reset([{**quotas[1], "remaining_percent": 40}, quotas[0]], "claude", "sonnet", NOW), five)
        self.assertEqual(exhausted_reset([{"window": "5h", "remaining_percent": 20, "reset_at": five}], "claude", "", NOW), "")
        past = (NOW - timedelta(minutes=1)).isoformat()
        self.assertEqual(exhausted_reset([{"window": "5h", "remaining_percent": 0, "reset_at": past}], "claude", "", NOW), "")

    def test_the_text_wins_and_the_reading_fills_in(self) -> None:
        said: list[dict[str, Any]] = []
        notices = QuotaNotices(announce=said.append)
        week = (NOW + timedelta(days=2)).isoformat()
        quotas = [{"window": "Semanal", "remaining_percent": 0, "reset_at": week}]
        notice = notices.publish(engine="codex", engine_name="Codex", model="gpt-5", message="Rate limit exceeded",
                                 quotas=quotas, conversation_id="c1", now=NOW)
        self.assertEqual(notice["reset_at"], week)
        again = notices.publish(engine="codex", engine_name="Codex", model="gpt-5", message="Rate limit exceeded",
                                quotas=quotas, conversation_id="c1", now=NOW)
        self.assertIs(again, notice)
        self.assertEqual(len(said), 1)  # the same engine and conversation are announced once
        self.assertEqual(said[0], {"type": "owner_notice", "notice": notice})
        self.assertEqual((notice["kind"], notice["title"], notice["id"]), ("quota", "Codex", "c1"))


class QuotaNoticeOverTheServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows keeps the databases locked a moment
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.cfg = ConfigManager(data_dir=Path(folder.name) / "data")
        self.cfg.config.default_workdir = folder.name
        self.cfg.config.projects_dirs = [folder.name]
        self.adapter = ScriptedAdapter("claude_real_quota", conversation_id="conv-quota")
        patcher = mock.patch("loro_api.server.create_registry", return_value=ScriptedRegistry(self.adapter))
        patcher.start()
        self.addCleanup(patcher.stop)
        docker = mock.patch("loro_api.routes.engines.get_docker_containers", mock.AsyncMock(return_value=[]))
        docker.start()
        self.addCleanup(docker.stop)
        self.app = create_app(cfg_mgr=self.cfg)
        self.heard = self.app.state.prompt_queue.listen()

    async def notices(self) -> list[dict[str, Any]]:
        found = []
        while not self.heard.empty():
            message = self.heard.get_nowait()
            if message.get("type") == "owner_notice":
                found.append(message["notice"])
        return found

    async def test_a_chat_turn_out_of_quota_tells_every_client_and_status(self) -> None:
        response = await _route(self.app, "/chat/stream")(ChatRequest(prompt="hola", workdir=self.folder))
        chunks = [c.decode() if isinstance(c, bytes) else c async for c in response.body_iterator]
        text = "".join(chunks)
        events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
        self.assertEqual(next(e for e in events if e["type"] == "error")["error_kind"], "quota")

        notices = await self.notices()
        self.assertEqual(len(notices), 1)
        notice = notices[0]
        self.assertEqual((notice["kind"], notice["engine"], notice["conversation_id"]), ("quota", "agy", "conv-quota"))
        self.assertEqual(datetime.fromisoformat(notice["reset_at"]).astimezone(ZoneInfo("Europe/Madrid")).strftime("%H:%M"), "11:50")

        status = await _route(self.app, "/status")()
        self.assertIn("quota_notices", status["features"])
        self.assertEqual(status["quota_notices"][0]["conversation_id"], "conv-quota")
        ended = status["recent_runs"][0]
        self.assertEqual((ended["conversation_id"], ended["outcome"], ended["error_kind"]), ("conv-quota", "error", "quota"))
        self.assertEqual(ended["reset_at"], notice["reset_at"])

    async def test_a_queued_turn_out_of_quota_tells_too(self) -> None:
        self.adapter.scenario = "quota_before"
        self.app.state.prompt_queue.add(QueueRequest(prompt="haz algo", engine="codex", id="q1", workdir=self.folder))
        runs = self.app.state.prompt_queue  # the queue starts the turn by itself; wait until it has ended
        status = _route(self.app, "/status")
        for _ in range(250):
            await asyncio.sleep(0.02)
            if (await status())["recent_runs"] and not runs.store.items():
                break
        notices = await self.notices()
        self.assertEqual([(n["kind"], n["engine"]) for n in notices], [("quota", "codex")])
        self.assertEqual(notices[0]["conversation_id"], "conv-quota")
        self.assertEqual(datetime.fromisoformat(notices[0]["reset_at"]).tzinfo is not None, True)  # "try again in 2 hours"
        self.assertEqual((await status())["recent_runs"][0]["error_kind"], "quota")

    async def test_a_turn_that_finishes_is_not_out_of_quota(self) -> None:
        self.adapter.scenario = "ok"
        response = await _route(self.app, "/chat/stream")(ChatRequest(prompt="hola", workdir=self.folder))
        _ = [c async for c in response.body_iterator]
        self.assertEqual(await self.notices(), [])
        ended = (await _route(self.app, "/status")())["recent_runs"][0]
        self.assertEqual((ended["outcome"], ended["error_kind"], ended["reset_at"]), ("done", "", ""))


if __name__ == "__main__":
    unittest.main()
