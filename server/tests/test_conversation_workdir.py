import tempfile
import unittest

from loro_api.server import preferred_conversation_workdir


class ConversationWorkdirTests(unittest.TestCase):
    def test_saved_folder_wins_over_drifted_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as drifted:
            state = {"conversation_workdirs": {"claude": {"c1": project}}}
            self.assertEqual(preferred_conversation_workdir(state, "claude", "c1", drifted), project)

    def test_falls_back_to_transcript_when_nothing_saved(self) -> None:
        with tempfile.TemporaryDirectory() as drifted:
            self.assertEqual(preferred_conversation_workdir({}, "claude", "c1", drifted), drifted)

    def test_ignores_saved_folder_that_no_longer_exists(self) -> None:
        with tempfile.TemporaryDirectory() as drifted:
            state = {"conversation_workdirs": {"claude": {"c1": "/no/existe/nunca"}}}
            self.assertEqual(preferred_conversation_workdir(state, "claude", "c1", drifted), drifted)

    def test_other_engine_does_not_leak(self) -> None:
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as drifted:
            state = {"conversation_workdirs": {"codex": {"c1": project}}}
            self.assertEqual(preferred_conversation_workdir(state, "claude", "c1", drifted), drifted)
