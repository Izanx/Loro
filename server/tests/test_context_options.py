"""What Loro adds to a turn can be trimmed: general, per profile and per conversation."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.context_options import ContextOptions, clean_override, resolve
from loro_api.knowledge_context import build_context
from loro_api.orchestrator import OrchestratorProfile
from loro_api.server import create_app

TURN = "ab" * 16
ENTRY = {"text": "regla larga", "title": "titulo", "category": "entorno", "id": "m1"}
SKILL = {"name": "mi-skill", "description": "hace algo", "id": "s1", "enabled": True, "path": "/x"}


class OptionsTests(unittest.TestCase):
    def test_nothing_set_sends_everything_and_bad_values_are_dropped(self) -> None:
        self.assertEqual(resolve(), ContextOptions())
        self.assertEqual(clean_override({"knowledge": "x", "tools": "none", "title": "no", "proposals": False, "progress": False}),
                         {"tools": "none", "proposals": False, "progress": False})

    def test_the_last_layer_wins(self) -> None:
        got = resolve({"knowledge": "none", "title": False}, {"knowledge": "titles"}, None, {"title": True})
        self.assertEqual((got.knowledge, got.title), ("titles", True))


class ContextBlockTests(unittest.TestCase):
    def block(self, **kw: object) -> str:
        return build_context([ENTRY], [SKILL], turn_id=TURN, mcp=True, **kw)  # type: ignore[arg-type]

    def test_levels_of_knowledge(self) -> None:
        full = self.block()
        self.assertIn("regla larga", full)
        self.assertIn("mi-skill", full)
        memories = self.block(knowledge="memories")
        self.assertIn("regla larga", memories)
        self.assertNotIn("mi-skill", memories)
        titles = self.block(knowledge="titles")
        self.assertNotIn("regla larga", titles)
        self.assertIn("titulo", titles)
        self.assertIn("mi-skill", titles)
        none = self.block(knowledge="none")
        self.assertNotIn("regla larga", none)
        self.assertNotIn("mi-skill", none)

    def test_without_proposals_and_knowledge_there_is_no_block(self) -> None:
        self.assertEqual(self.block(knowledge="none", proposals=False), "")
        self.assertNotIn("loro_propose_memory", self.block(proposals=False))
        self.assertIn("loro_propose_memory", self.block())


class ProgressRequestTests(unittest.TestCase):
    def test_it_is_a_hidden_context_block(self) -> None:
        from loro_api.knowledge_context import progress_request, strip_context

        self.assertEqual(strip_context(progress_request() + "hola"), "hola")


class ProfileTests(unittest.TestCase):
    def test_profile_keeps_valid_overrides_only(self) -> None:
        profile = OrchestratorProfile.from_dict({
            "principal": {"engine": "claude"}, "executor": {"engine": "claude"},
            "principal_context": {"knowledge": "titles", "tools": "bogus"}, "executor_context": {"title": False},
            "team_detail": False,
        })
        self.assertEqual(profile.principal_context, {"knowledge": "titles"})
        self.assertEqual(profile.executor_context, {"title": False})
        self.assertFalse(profile.team_detail)
        self.assertEqual(OrchestratorProfile.from_dict(profile.as_dict()).principal_context, {"knowledge": "titles"})


class EndpointTests(unittest.TestCase):
    def test_general_conversation_and_new_choices(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            token = cfg.config.api_token

            def call(method: str, url: str, body: object = None) -> tuple[int, dict]:
                status, data, _ = request(app, method, url, token=token, body=body)
                return status, data

            self.assertEqual(call("GET", "/context-options")[1]["effective"], ContextOptions().as_dict())
            call("PUT", "/context-options", {"scope": "general", "options": {"knowledge": "titles"}})
            call("PUT", "/context-options", {"scope": "conversation", "conversation_id": "c-1", "options": {"tools": "none"}})
            got = call("GET", "/context-options?conversation_id=c-1")[1]
            self.assertEqual(got["own"], {"tools": "none"})
            self.assertEqual((got["effective"]["knowledge"], got["effective"]["tools"]), ("titles", "none"))
            self.assertEqual(call("GET", "/context-options?conversation_id=c-2")[1]["effective"]["tools"], "all")
            call("PUT", "/context-options", {"scope": "new", "options": {"title": False}})
            self.assertEqual(call("GET", "/context-options")[1]["own"], {"title": False})
            call("PUT", "/context-options", {"scope": "conversation", "conversation_id": "c-1", "options": {}})
            self.assertEqual(call("GET", "/context-options?conversation_id=c-1")[1]["own"], {})
            self.assertEqual(call("PUT", "/context-options", {"scope": "bogus"})[0], 400)


if __name__ == "__main__":
    unittest.main()
