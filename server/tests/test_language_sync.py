"""Tables built at start-up answer in the language of each request, and clients share one choice."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api import commands, i18n, metrics, notify_webhook
from loro_api.config import ConfigManager
from loro_api.server import create_app


class LazyTextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")

    def test_a_table_built_at_start_up_follows_the_request(self) -> None:
        def compact() -> str:
            return next(c["desc"] for c in commands.list_commands_for_engine("agy") if c["cmd"] == "/compact")

        i18n.set_language("en")
        english = (compact(), notify_webhook.notice_for({"type": "done"}), i18n.t(metrics.KINDS[next(iter(metrics.KINDS))]))
        i18n.set_language("es")
        spanish = (compact(), notify_webhook.notice_for({"type": "done"}), i18n.t(metrics.KINDS[next(iter(metrics.KINDS))]))
        for first, second in zip(english, spanish, strict=True):
            self.assertNotEqual(first, second)


class SharedSettingTests(unittest.TestCase):
    def test_clients_read_and_change_the_language_and_the_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            token = cfg.config.api_token
            self.assertEqual({k: v for k, v in request(app, "GET", "/config", token=token)[1].items() if not k.startswith(("keep_awake", "automation_status"))},
                             {"sandbox_turns": False, "language": "es", "copy_changes": "approve", "artifact_kinds": ["md", "html", "txt"],
                              "automation": {"case_bank": True, "stale_memories": True, "loop_watch": True, "loop_attempts": 3, "task_state": True,
                                             "day_after": False, "day_after_engine": "", "day_after_model": "", "cross_review": False, "learn_corrections": False,
                                             "engine_canary": False, "helper_engine": "", "helper_model": "", "compare_new_models": False,
                                                           "big_change_files": 5, "big_change_lines": 150, "quota_floor": 20, "night_from": 2, "night_to": 6}})
            status, data, _ = request(app, "PUT", "/config", token=token, body={"language": "en", "sandbox_turns": True})
            self.assertEqual((status, {k: v for k, v in data.items() if not k.startswith(("keep_awake", "automation_status"))}),
                             (200, {"sandbox_turns": True, "language": "en", "copy_changes": "approve", "artifact_kinds": ["md", "html", "txt"],
                                    "automation": {"case_bank": True, "stale_memories": True, "loop_watch": True, "loop_attempts": 3, "task_state": True,
                                             "day_after": False, "day_after_engine": "", "day_after_model": "", "cross_review": False, "learn_corrections": False,
                                             "engine_canary": False, "helper_engine": "", "helper_model": "", "compare_new_models": False,
                                                           "big_change_files": 5, "big_change_lines": 150, "quota_floor": 20, "night_from": 2, "night_to": 6}}))
            self.assertEqual(request(app, "PUT", "/config", token=token, body={"copy_changes": "solo"})[0], 400)
            self.assertEqual(request(app, "PUT", "/config", token=token, body={"copy_changes": "branch"})[1]["copy_changes"],
                             "branch")
            self.assertEqual(ConfigManager(Path(tmp)).config.copy_changes, "branch")
            request(app, "POST", "/api/setup/config", token=token, body={"sandbox_turns": False})
            self.assertFalse(cfg.config.sandbox_turns)  # the settings page's switch
            self.assertEqual(request(app, "PUT", "/config", token=token, body={"language": "fr"})[0], 400)
            self.assertEqual(request(app, "GET", "/status", token=token)[1]["language"], "en")

    def test_the_web_says_its_language_in_a_cookie(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            token = cfg.config.api_token

            def error(cookie: str) -> str:
                return request(app, "POST", "/queue/nothing/now", token=token, cookie=cookie)[1]["detail"]

            self.assertEqual(error("loro_lang=en"), "That message is no longer queued")
            self.assertEqual(error("loro_lang=es"), "Ese mensaje ya no está en la cola")


if __name__ == "__main__":
    unittest.main()
