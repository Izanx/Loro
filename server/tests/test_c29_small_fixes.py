"""C-29: small low-severity fixes (REV-003, REV-015, REV-034)."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.devices import SESSION_TTL_SECONDS
from loro_api.server import create_app
from loro_api.server_shared import DownloadRegistry
from loro_api.session_store import forget_conversation


class SmallFixesTests(unittest.TestCase):
    def test_the_web_session_cookie_lasts_as_long_as_the_server_keeps_it(self) -> None:  # REV-003
        with tempfile.TemporaryDirectory() as folder:
            cfg = ConfigManager(Path(folder))
            app = create_app(cfg_mgr=cfg)
            status, _, headers = request(app, "POST", "/auth/session", body={"token": cfg.config.api_token})
            self.assertEqual(status, 200)
            self.assertIn(f"Max-Age={SESSION_TTL_SECONDS}", headers.get("set-cookie", ""))

    def test_the_download_registry_keeps_only_the_latest(self) -> None:  # REV-015
        registry = DownloadRegistry()
        registry.MAX_ENTRIES = 3
        for index in range(5):
            registry[f"id{index}"] = Path(f"/tmp/f{index}")
        self.assertEqual(list(registry), ["id2", "id3", "id4"])

    def test_forgetting_a_conversation_clears_what_the_session_kept_of_it(self) -> None:  # REV-034
        state = {
            "custom_titles": {"a": "A", "b": "B"}, "approved_session_changes": {"a": ["x"], "b": ["y"]},
            "rejected_codex_changes": {"a": ["x"]}, "context_options": {"a": {}},
            "conversation_workdirs": {"claude": {"a": "/p", "b": "/q"}}, "conversation_choices": {"claude": {"a": {}}},
            "pinned_conversations": ["a", "b"], "archived_conversations": ["a"], "kept_conversations": ["b"],
        }
        forget_conversation(state, "a")
        self.assertEqual(state["custom_titles"], {"b": "B"})
        self.assertEqual(state["approved_session_changes"], {"b": ["y"]})
        self.assertEqual(state["conversation_workdirs"], {"claude": {"b": "/q"}})
        self.assertEqual(state["conversation_choices"], {"claude": {}})
        self.assertEqual((state["pinned_conversations"], state["archived_conversations"]), (["b"], []))
        forget_conversation({}, "a")  # an empty session is fine


if __name__ == "__main__":
    unittest.main()
