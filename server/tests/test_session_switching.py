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
from loro_api.session_store import project_key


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
        for cid in (first, second, "00000000-0000-0000-0000-00000000000c"):  # Antigravity keeps these three
            (self.home / ".gemini/antigravity-cli/brain" / cid).mkdir(parents=True)
        self.post(engine="agy")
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

    def agy_conversation(self, cid: str) -> Path:
        brain = self.home / ".gemini/antigravity-cli/brain" / cid
        brain.mkdir(parents=True)
        return brain

    def test_a_conversation_opens_only_with_its_own_engine(self) -> None:
        # From Antigravity, a Claude conversation opened without its engine used to be taken as Antigravity's,
        # and every later switch to Antigravity opened it again, empty.
        self.post(engine="agy")
        status, _ = self.post(conversation_id="00000000-0000-0000-0000-0000000000c1")
        self.assertEqual(status, 404)
        self.assertIsNone(self.post()[1]["conversation_id"])
        self.post(engine="claude")
        self.assertIsNone(self.post(engine="agy")[1]["conversation_id"])

    def test_a_remembered_conversation_that_is_not_the_engines_is_dropped(self) -> None:
        cid = "00000000-0000-0000-0000-0000000000a1"
        brain = self.agy_conversation(cid)
        self.post(engine="agy", workdir=str(self.project), new_session=True)
        self.assertEqual(self.post(conversation_id=cid)[1]["conversation_id"], cid)
        self.post(engine="claude")
        brain.rmdir()  # (as a session saved by an older Loro that remembered another engine's conversation)
        self.assertIsNone(self.post(engine="agy")[1]["conversation_id"])
        state = json.loads((self.cfg.data_dir / "state.json").read_text(encoding="utf-8"))
        self.assertNotIn(cid, json.dumps(state.get("engine_conversations")))
        self.assertNotIn(cid, json.dumps(state.get("project_conversations")))

    def test_switching_engine_stays_in_the_project(self) -> None:
        other = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: other.rmdir())
        cid = "00000000-0000-0000-0000-0000000000a2"
        self.agy_conversation(cid)
        self.post(engine="agy", workdir=str(self.project), new_session=True)
        self.post(conversation_id=cid)
        self.post(engine="claude")
        self.post(workdir=str(other), new_session=True)
        # Antigravity's last conversation is in the first project: the session stays here with a new one.
        _, session = self.post(engine="agy")
        self.assertEqual((session["workdir"], session["conversation_id"]), (str(other), None))
        # Back in the first project, it comes back.
        self.post(engine="claude")
        self.post(workdir=str(self.project) + "/", new_session=True)
        _, session = self.post(engine="agy")
        self.assertEqual((session["workdir"], session["conversation_id"]), (str(self.project), cid))


if __name__ == "__main__":
    unittest.main()


class StartedConversationTests(unittest.TestCase):
    """N-32: a chat that works must be found again after going to another engine and back."""

    def note(self, state: dict, engine: str = "claude", workdir: str = "/p", cid: str = "c1") -> bool:
        from loro_api.session_store import SessionStore
        return SessionStore.note_started_conversation(state, engine, workdir, cid)

    def test_a_new_conversation_is_remembered_while_it_works(self) -> None:
        from loro_api.session_store import SessionStore
        state = {"engine": "codex", "workdir": "/p", "conversation_id": None}  # the user already went to Codex
        self.assertTrue(self.note(state))
        self.assertEqual(SessionStore.remembered_in_project(state, "claude", "/p")["conversation_id"], "c1")

    def test_the_folder_is_the_same_through_a_symbolic_link(self) -> None:
        import tempfile

        from loro_api.session_store import SessionStore
        with tempfile.TemporaryDirectory() as tmp:
            real, link = Path(tmp).resolve() / "real", Path(tmp).resolve() / "link"
            real.mkdir()
            link.symlink_to(real, target_is_directory=True)
            state = {"engine": "codex", "workdir": str(link), "conversation_id": None}
            self.assertTrue(self.note(state, workdir=str(real)))  # the turn knows its folder resolved
            self.assertEqual(SessionStore.remembered_in_project(state, "claude", str(link))["conversation_id"], "c1")

    def test_it_replaces_the_older_one_of_that_project_but_not_of_another(self) -> None:
        from loro_api.session_store import SessionStore
        state = {"engine": "codex", "project_conversations": {"claude": {
            project_key("/p"): {"conversation_id": "old"}, project_key("/q"): {"conversation_id": "other"}}}}
        self.assertTrue(self.note(state))
        self.assertEqual(SessionStore.remembered_in_project(state, "claude", "/p")["conversation_id"], "c1")
        self.assertEqual(SessionStore.remembered_in_project(state, "claude", "/q")["conversation_id"], "other")

    def test_it_does_not_take_the_place_of_a_conversation_the_user_has_open_in_that_engine(self) -> None:
        state = {"engine": "claude", "conversation_id": "elsewhere"}
        self.assertFalse(self.note(state))
        self.assertNotIn("project_conversations", state)

    def test_nothing_changes_when_it_is_already_remembered_or_has_no_name(self) -> None:
        state = {"engine": "codex", "project_conversations": {"claude": {project_key("/p"): {"conversation_id": "c1"}}}}
        self.assertFalse(self.note(state))
        self.assertFalse(self.note(state, cid=""))
