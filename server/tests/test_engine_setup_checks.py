"""The "is it installed, signed in, answering?" checks of the setup page, with stand-in CLIs."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import engine_setup
from loro_api.config import ConfigManager


class EngineCheckTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        engine_setup.login_cache.forget()
        self.cfg = ConfigManager(self.dir / "data").config

    def engine(self, engine_id: str, script: str) -> None:
        fake = self.dir / f"fake-{engine_id}"
        fake.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
        fake.chmod(0o755)
        self.cfg.engine(engine_id).bin = str(fake)

    async def test_a_real_answer_passes(self) -> None:
        for engine_id in ("claude", "codex", "agy"):
            self.engine(engine_id, "echo OK")
            self.assertTrue((await engine_setup.test_engine(engine_id, self.cfg))["ok"], engine_id)

    async def test_error_texts_containing_ok_letters_do_not_pass(self) -> None:
        for message in ("token caducado", "broker no disponible"):
            self.engine("claude", f"echo '{message}'")
            result = await engine_setup.test_engine("claude", self.cfg)
            self.assertFalse(result["ok"], message)
            self.assertIn(message, result["error"])

    async def test_repeating_the_question_is_not_an_answer(self) -> None:
        self.engine("codex", f"echo 'user'; echo '{engine_setup.TEST_PROMPT}'; echo 'stream disconnected'")
        self.assertFalse((await engine_setup.test_engine("codex", self.cfg))["ok"])

    async def test_failure_exit_code_and_missing_program(self) -> None:
        self.engine("claude", "echo OK; exit 1")
        self.assertFalse((await engine_setup.test_engine("claude", self.cfg))["ok"])
        with mock.patch.object(engine_setup, "resolve_engine_bin", return_value=None):
            self.assertFalse((await engine_setup.test_engine("claude", self.cfg))["ok"])

    async def test_a_hung_program_is_stopped(self) -> None:
        self.engine("claude", "sleep 30")
        with mock.patch.object(engine_setup, "TEST_TIMEOUT", 0.3):
            result = await engine_setup.test_engine("claude", self.cfg)
        self.assertEqual((result["ok"], result["error"]), (False, "No respondió a tiempo."))

    async def test_sign_in_state(self) -> None:
        self.engine("claude", 'if [ "$1" = auth ]; then echo \'{"loggedIn": true, "authMethod": "claude.ai"}\'; else echo 2.0; fi')
        status = await engine_setup.engine_status("claude", self.cfg)
        self.assertEqual((status["installed"], status["version"], status["logged_in"], status["account"]),
                         (True, "2.0", True, "cuenta de Claude"))
        for output in ("not json", "[1]", "7"):
            engine_setup.login_cache.forget()
            self.engine("claude", f"echo '{output}'")
            self.assertFalse((await engine_setup.engine_status("claude", self.cfg))["logged_in"], output)
        self.engine("codex", "echo 'Logged in using ChatGPT'")
        self.assertEqual((await engine_setup.engine_status("codex", self.cfg))["account"], "cuenta de ChatGPT")


if __name__ == "__main__":
    unittest.main()
