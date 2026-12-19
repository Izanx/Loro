"""54: notes, summary and regenerated title of a conversation, and the notes block at the start of a turn."""

import json
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from asgi_client import request
from posix_only import posix_only

from loro_api.adapters.agy import AgyAdapter
from loro_api.config import ConfigManager
from loro_api.context_options import ContextOptions
from loro_api.conversation_notes import (
    ConversationNotes,
    heuristic_title,
    local_summary,
    notes_block,
)
from loro_api.knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN, strip_context
from loro_api.server import create_app
from loro_api.turn_knowledge import TurnKnowledge

MESSAGES = [
    {"role": "user", "text": "## Arregla el **login** de la app, por favor\nmás detalles aquí"},
    {"role": "assistant", "text": "Hecho: cambié el token."},
    {"role": "user", "text": f"{CONTEXT_OPEN}\nnotas ocultas\n{CONTEXT_CLOSE}\n\nAhora añade tests"},
    {"role": "assistant", "text": "Añadidos tres tests."},
]


class PureTests(unittest.TestCase):
    def test_title_is_the_first_meaningful_line_without_markdown_and_short(self) -> None:
        self.assertEqual(heuristic_title("\n\n## Arregla el **login** de `la app`\notra"), "Arregla el login de la app")
        long = heuristic_title("palabra " * 30)
        self.assertLessEqual(len(long), 61)
        self.assertTrue(long.endswith("…"))
        self.assertEqual(heuristic_title("```\ncode\n```\n   \n"), "")

    def test_local_summary_mentions_start_and_end(self) -> None:
        text = local_summary([{**m, "text": strip_context(m["text"])} for m in MESSAGES])
        self.assertIn("Arregla el login", text)
        self.assertIn("Añadidos tres tests", text)
        self.assertNotIn("notas ocultas", text)

    def test_notes_block_is_hidden_context(self) -> None:
        block = notes_block("usa uv")
        self.assertEqual(strip_context(block + "hola"), "hola")

    @posix_only("0600 permission bits")
    def test_store_is_private_and_forgets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConversationNotes(Path(tmp) / "n.json")
            store.set_notes("c1", "  secreto  ", True)
            self.assertEqual(store.notes_for_turn("c1"), "secreto")
            self.assertEqual(stat.S_IMODE((Path(tmp) / "n.json").stat().st_mode), 0o600)
            store.set_notes("c1", None, False)
            self.assertEqual(store.notes_for_turn("c1"), "")
            self.assertTrue(store.brief()["c1"]["has_notes"])
            self.assertNotIn("secreto", json.dumps(store.brief()))
            store.forget("c1")
            self.assertEqual(store.brief(), {})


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

    def call(self, method: str, url: str, body: Any = None, ip: str = "203.0.113.7") -> tuple[int, Any]:
        status, payload, _ = request(self.app, method, url, token=self.token, body=body, ip=ip)
        return status, payload

    def test_notes_roundtrip_and_limit(self) -> None:
        status, out = self.call("PUT", "/conversations/c1/notes", {"notes": "Usa uv", "include_notes": True})
        self.assertEqual((status, out["notes"], out["include_notes"]), (200, "Usa uv", True))
        self.assertEqual(self.call("GET", "/conversations/c1/notes")[1]["notes"], "Usa uv")
        self.assertEqual(self.call("PUT", "/conversations/c1/notes", {"notes": "x" * 4001})[0], 422)
        self.assertEqual(self.call("PUT", "/conversations/c1/notes", {"notes": "x" * 4000})[0], 200)

    def test_a_readonly_device_cannot_write_notes(self) -> None:
        device = self.cfg.config.api_token  # a device without the right token is refused
        status, _, _ = request(self.app, "PUT", "/conversations/c1/notes", token="wrong" + device, body={"notes": "a"})
        self.assertIn(status, (401, 403))

    def test_summary_is_local_by_default_and_listed(self) -> None:
        status, out = self.call("POST", "/conversations/c1/summary", {})
        self.assertEqual((status, out["summary_source"]), (200, "local"))
        self.assertIn("Arregla el login", out["summary"])
        self.assertNotIn("notas ocultas", out["summary"])
        self.assertEqual(self.call("GET", "/conversations/c1/notes")[1]["summary"], out["summary"])

    def test_summary_with_the_model_uses_one_shot_and_falls_back(self) -> None:
        with patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value="Se arregló el login.")) as ask:
            _, out = self.call("POST", "/conversations/c1/summary", {"use_model": True})
        self.assertEqual((out["summary"], out["summary_source"]), ("Se arregló el login.", "model"))
        self.assertNotIn("notas ocultas", ask.call_args.args[3])
        with patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value="")):
            _, out = self.call("POST", "/conversations/c1/summary", {"use_model": True})
        self.assertEqual(out["summary_source"], "local")

    def test_regenerated_title_is_saved_for_the_conversation(self) -> None:
        status, out = self.call("POST", "/conversations/c1/title/regenerate", {})
        self.assertEqual((status, out["title"], out["source"]), (200, "Arregla el login de la app, por favor", "local"))
        self.assertEqual(json.loads(self.cfg.state_file.read_text(encoding="utf-8"))["custom_titles"]["c1"], out["title"])


class TurnTests(unittest.IsolatedAsyncioTestCase):
    async def test_notes_reach_the_turn_only_when_asked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConversationNotes(Path(tmp) / "n.json")
            knowledge = MagicMock()
            knowledge.context_for_turn.return_value = ("", "key")
            copies = MagicMock()
            copies.project_of.return_value = None
            turn = TurnKnowledge(MagicMock(), MagicMock(), knowledge, MagicMock(), copies, store)
            turn.mcp_grants.open.return_value = None
            options = ContextOptions(title=False, progress=False)
            store.set_notes("c1", "usa uv", False)
            with patch.object(TurnKnowledge, "turn_context", AsyncMock(return_value=options)):
                off = MagicMock(system_wrapper="")
                await turn.prepare(off, "agy", "c1", "/tmp", "hola", "t1")
                self.assertEqual(off.system_wrapper, "")
                store.set_notes("c1", None, True)
                on = MagicMock(system_wrapper="")
                await turn.prepare(on, "agy", "c1", "/tmp", "hola", "t1")
                self.assertIn("usa uv", on.system_wrapper)
                self.assertEqual(strip_context(on.system_wrapper + "hola"), "hola")
                other = MagicMock(system_wrapper="")
                await turn.prepare(other, "agy", "c2", "/tmp", "hola", "t1")
                self.assertEqual(other.system_wrapper, "")


if __name__ == "__main__":
    unittest.main()
