"""Changing engine, conversation, project and mode from the app or the web."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request
from fakes import python_program

from loro_api.config import ConfigManager
from loro_api.server import create_app


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        folders = [tempfile.TemporaryDirectory() for _ in range(3)]
        for folder in folders:
            self.addCleanup(folder.cleanup)
        data, self.home, self.project = (Path(f.name).resolve() for f in folders)
        # No real conversations or CLIs of this computer: a fake home and fake engine binaries.
        patcher = mock.patch.dict("os.environ", {"HOME": str(self.home), "USERPROFILE": str(self.home), "CLAUDE_CONFIG_DIR": str(self.home / ".claude")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data)
        for engine in ("claude", "codex", "opencode", "agy"):
            fake = python_program(self.home, f"fake-{engine}", "pass\n")  # (a `.cmd` on Windows: `#!` lines do nothing there)
            self.cfg.config.engine(engine).bin = str(fake)
        self.app = create_app(cfg_mgr=self.cfg)

    def post(self, **body: object) -> tuple[int, dict]:
        status, data, _ = request(self.app, "POST", "/session", token=self.cfg.config.api_token, body=body)
        return status, data.get("session", data)

    def test_a_bad_request_changes_nothing(self) -> None:
        _, before = self.post(workdir=str(self.project))
        for body in ({"engine": "inventado"}, {"workdir": "/no/existe", "new_session": True},
                     {"engine": "claude", "conversation_id": "00000000-0000-0000-0000-0000000000ff"},
                     {"engine": "claude", "conversation_id": "../../etc"}):
            status, _ = self.post(**body)
            self.assertIn(status, (400, 404), body)
        self.assertEqual(self.post()[1], before)

    def test_each_engine_remembers_its_own_model(self) -> None:
        self.assertEqual(self.post(engine="claude", model="opus")[1]["model"], "opus")
        self.assertEqual(self.post(engine="codex", model="gpt-x")[1]["model"], "gpt-x")
        self.assertEqual(self.post(engine="claude")[1]["model"], "opus")
        self.assertEqual(self.post(engine="codex")[1]["model"], "gpt-x")

    def test_each_conversation_keeps_its_model_and_effort(self) -> None:
        first, second = "00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"
        self.post(engine="agy")  # no workdir per conversation: any id opens
        self.post(conversation_id=first)
        self.post(model="model-a", effort="high")
        self.post(conversation_id=second)
        self.post(model="model-b", effort="low")
        _, session = self.post(conversation_id=first)
        self.assertEqual((session["model"], session["effort"]), ("model-a", "high"))
        _, session = self.post(conversation_id=second)
        self.assertEqual((session["model"], session["effort"]), ("model-b", "low"))
        # A model sent together with the conversation wins, and becomes what it remembers.
        self.assertEqual(self.post(conversation_id=first, model="model-c")[1]["model"], "model-c")
        self.post(conversation_id=second)
        self.assertEqual(self.post(conversation_id=first)[1]["model"], "model-c")
        # A conversation with nothing remembered keeps the current choice.
        _, session = self.post(conversation_id="00000000-0000-0000-0000-00000000000c")
        self.assertEqual((session["model"], session["effort"]), ("model-c", "high"))

    def test_invalid_modes_are_ignored_and_opencode_has_no_edit_mode(self) -> None:
        self.assertEqual(self.post(mode="plan")[1]["mode"], "plan")
        self.assertEqual(self.post(mode="sudo", effort="infinito")[1]["mode"], "plan")
        self.post(engine="claude", mode="accept-edits")
        self.assertEqual(self.post(engine="opencode")[1]["mode"], "plan")  # downgraded, never upgraded
        self.assertEqual(self.post(mode="accept-edits")[0], 400)

    def test_new_conversation_resets_the_counters(self) -> None:
        state = json.loads(self.cfg.state_file.read_text(encoding="utf-8")) if self.cfg.state_file.is_file() else {}
        self.post(workdir=str(self.project))
        state = json.loads(self.cfg.state_file.read_text(encoding="utf-8"))
        state.update(conversation_id="abc", turns=9, total_tokens=500)
        self.cfg.state_file.write_text(json.dumps(state), encoding="utf-8")
        _, session = self.post(new_session=True)
        self.assertEqual((session["conversation_id"], session["turns"], session["total_tokens"]), (None, 0, 0))

    def test_an_engine_that_is_not_installed_cannot_be_selected(self) -> None:
        self.post(engine="claude")
        with mock.patch("loro_api.adapters.codex.resolve_codex_bin", return_value=None):
            self.assertEqual(self.post(engine="codex")[0], 400)
        self.assertEqual(self.post()[1]["engine"], "claude")


if __name__ == "__main__":
    unittest.main()
