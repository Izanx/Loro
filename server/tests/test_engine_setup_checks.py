"""The "is it installed, signed in, answering?" checks of the setup page, with stand-in CLIs."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import python_program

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
        """`script` is Python: a stand-in CLI that needs neither `sh` nor `echo` (Windows has neither)."""
        self.cfg.engine(engine_id).bin = str(python_program(self.dir, f"fake-{engine_id}", "import sys, time\n" + script + "\n"))

    async def test_a_real_answer_passes(self) -> None:
        for engine_id in ("claude", "codex", "agy"):
            self.engine(engine_id, "print('OK')")
            self.assertTrue((await engine_setup.test_engine(engine_id, self.cfg))["ok"], engine_id)

    async def test_error_texts_containing_ok_letters_do_not_pass(self) -> None:
        for message in ("token caducado", "broker no disponible"):
            self.engine("claude", f"print({message!r})")
            result = await engine_setup.test_engine("claude", self.cfg)
            self.assertFalse(result["ok"], message)
            self.assertIn(message, result["error"])

    async def test_repeating_the_question_is_not_an_answer(self) -> None:
        self.engine("codex", f"print('user'); print({engine_setup.TEST_PROMPT!r}); print('stream disconnected')")
        self.assertFalse((await engine_setup.test_engine("codex", self.cfg))["ok"])

    async def test_failure_exit_code_and_missing_program(self) -> None:
        self.engine("claude", "print('OK'); sys.exit(1)")
        self.assertFalse((await engine_setup.test_engine("claude", self.cfg))["ok"])
        with mock.patch.object(engine_setup, "resolve_engine_bin", return_value=None):
            self.assertFalse((await engine_setup.test_engine("claude", self.cfg))["ok"])

    async def test_a_hung_program_is_stopped(self) -> None:
        self.engine("claude", "time.sleep(30)")
        with mock.patch.object(engine_setup, "TEST_TIMEOUT", 0.3):
            result = await engine_setup.test_engine("claude", self.cfg)
        self.assertEqual((result["ok"], result["error"]), (False, "No respondió a tiempo."))

    async def test_sign_in_state(self) -> None:
        self.engine("claude", 'print(\'{"loggedIn": true, "authMethod": "claude.ai"}\' if sys.argv[1:2] == ["auth"] else "2.0")')
        status = await engine_setup.engine_status("claude", self.cfg)
        self.assertEqual((status["installed"], status["version"], status["logged_in"], status["account"]),
                         (True, "2.0", True, "cuenta de Claude"))
        for output in ("not json", "[1]", "7"):
            engine_setup.login_cache.forget()
            self.engine("claude", f"print({output!r})")
            self.assertFalse((await engine_setup.engine_status("claude", self.cfg))["logged_in"], output)
        self.engine("codex", "print('Logged in using ChatGPT')")
        self.assertEqual((await engine_setup.engine_status("codex", self.cfg))["account"], "cuenta de ChatGPT")


if __name__ == "__main__":
    unittest.main()
