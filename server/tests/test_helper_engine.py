"""Block 9: the helper engine. None by default; when set, it does Loro's small jobs, and a job falls back to what it
did before when the helper is missing or short of quota."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from asgi_client import request

from loro_api.adapters.agy import AgyAdapter
from loro_api.config import AutomationSettings, ConfigManager
from loro_api.helper_engine import JOBS, HelperEngine, model_for
from loro_api.server import create_app

MESSAGES = [{"role": "user", "text": "Arregla el login"}, {"role": "assistant", "text": "Hecho."}]


def helper(engine: str = "", model: str = "", available: tuple[str, ...] = ("claude", "codex"),
           left: int | None | Exception = None) -> HelperEngine:
    settings = AutomationSettings(helper_engine=engine, helper_model=model)

    async def quota(_engine: str, _model: str) -> int | None:
        if isinstance(left, Exception):
            raise left
        return left

    return HelperEngine(settings=lambda: settings, available=lambda: set(available), quota=quota)


class ChoiceTests(unittest.TestCase):
    def test_none_by_default(self) -> None:
        self.assertEqual(AutomationSettings().helper_engine, "")
        self.assertEqual(helper().chosen(), ("", ""))
        self.assertEqual(asyncio.run(helper().pick("agy", "m1")), ("agy", "m1"))

    def test_an_engine_with_its_cheapest_model_or_the_owners(self) -> None:
        self.assertEqual(helper("claude").chosen(), ("claude", "haiku"))
        self.assertEqual(helper("codex").chosen(), ("codex", ""))  # no stable cheap name: the engine's default
        self.assertEqual(helper("claude", "sonnet").chosen(), ("claude", "sonnet"))
        self.assertEqual(model_for("opencode", ""), "")

    def test_an_engine_that_is_not_installed_is_none(self) -> None:
        self.assertEqual(helper("agy", available=("claude",)).chosen(), ("", ""))
        self.assertEqual(asyncio.run(helper("agy", available=("claude",)).pick("claude", "x")), ("claude", "x"))

    def test_little_quota_leaves_the_job_to_its_own_engine(self) -> None:
        self.assertEqual(asyncio.run(helper("claude", left=5).pick("agy", "m1")), ("agy", "m1"))
        self.assertEqual(asyncio.run(helper("claude", left=60).pick("agy", "m1")), ("claude", "haiku"))
        self.assertEqual(asyncio.run(helper("claude", left=None).pick("agy", "m1")), ("claude", "haiku"))
        self.assertEqual(asyncio.run(helper("claude", left=RuntimeError("x")).pick("agy", "m1")), ("claude", "haiku"))

    def test_the_setting_is_a_free_text_checked_for_shape(self) -> None:
        self.assertTrue(AutomationSettings.valid({"helper_engine": "claude", "helper_model": ""}))
        self.assertFalse(AutomationSettings.valid({"helper_engine": "a\nb"}))
        settings = AutomationSettings()
        settings.apply({"helper_engine": "codex", "helper_model": "gpt-5-mini"})
        self.assertEqual((settings.helper_engine, settings.helper_model), ("codex", "gpt-5-mini"))


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)
        reader = patch.object(AgyAdapter, "read_messages", AsyncMock(return_value=MESSAGES))
        reader.start()
        self.addCleanup(reader.stop)

    def call(self, method: str, url: str, body: Any = None) -> tuple[int, Any]:
        status, payload, _ = request(self.app, method, url, token=self.token, body=body, ip="203.0.113.7")
        return status, payload

    def test_the_setting_is_saved_and_the_jobs_are_listed(self) -> None:
        status, out = self.call("PUT", "/config", {"automation": {"helper_engine": "claude", "helper_model": "haiku"}})
        self.assertEqual(status, 200)
        self.assertEqual((out["automation"]["helper_engine"], out["automation"]["helper_model"]), ("claude", "haiku"))
        _, config = self.call("GET", "/config")
        self.assertEqual(config["automation_status"]["helper_jobs"], list(JOBS))
        self.assertEqual(self.cfg.config.automation.helper_engine, "claude")

    def test_with_no_helper_the_summary_uses_the_conversations_engine(self) -> None:
        with patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value="Resumen.")) as ask:
            self.call("POST", "/conversations/c1/summary", {"use_model": True})
        self.assertEqual(ask.call_args.args[1], "agy")

    def test_with_a_helper_the_summary_and_the_title_use_it(self) -> None:
        with patch("loro_api.helper_engine.HelperEngine.pick", AsyncMock(return_value=("claude", "haiku"))), \
                patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value="Login arreglado")) as ask:
            _, summary = self.call("POST", "/conversations/c1/summary", {"use_model": True})
            self.assertEqual(ask.call_args.args[1:3], ("claude", "haiku"))
            _, title = self.call("POST", "/conversations/c1/title/regenerate", {"use_model": True})
            self.assertEqual(ask.call_args.args[1:3], ("claude", "haiku"))
        self.assertEqual((summary["summary_source"], title["title"]), ("model", "Login arreglado"))

    def test_a_helper_that_fails_leaves_the_summary_written_by_code(self) -> None:
        with patch("loro_api.helper_engine.HelperEngine.pick", AsyncMock(return_value=("claude", "haiku"))), \
                patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value="")):
            _, out = self.call("POST", "/conversations/c1/summary", {"use_model": True})
        self.assertEqual(out["summary_source"], "local")


class LearnerTests(unittest.TestCase):
    def test_the_learnt_rule_uses_the_helper_when_set(self) -> None:
        from loro_api.server import _learner

        cfg = ConfigManager(data_dir=Path(tempfile.mkdtemp()))
        adapters = type("A", (), {"list_adapters": staticmethod(lambda: [])})()
        learner = _learner(cfg, store=None, knowledge_store=None, adapters=adapters, usage=None,  # type: ignore[arg-type]
                           helper=helper("claude", available=("claude",)))
        self.assertEqual(learner.engine(), ("claude", "haiku"))
        learner = _learner(cfg, store=None, knowledge_store=None, adapters=adapters, usage=None,  # type: ignore[arg-type]
                           helper=helper())
        self.assertEqual(learner.engine(), ("", ""))  # nothing installed, no helper: no engine


if __name__ == "__main__":
    unittest.main()
