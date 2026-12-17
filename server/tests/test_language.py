"""Spanish by default; English changes what Loro says and old conversations stay clean in both."""

import asyncio
import tempfile
import unittest
from pathlib import Path

from asgi_client import request
from fastapi import HTTPException, Request

from loro_api import i18n
from loro_api.adapters.base import instructions_for_turn, strip_wrapper
from loro_api.config import ConfigManager
from loro_api.engines import (
    _clean_user_transcript_content,
    _extract_user_attachments,
    generate_smart_title,
)
from loro_api.live_run import LiveRun
from loro_api.mcp_config import TOOL_TITLES, TOOL_TITLES_EN
from loro_api.server import BUSY_MESSAGE, create_app
from loro_api.tool_labels import _GROUPS, _SPANISH, describe_tool


class LanguageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")

    def test_which_language_wins(self) -> None:
        self.assertEqual(i18n.resolve("es", "", "en-US"), "es")  # the setting, not the browser
        self.assertEqual(i18n.resolve("es", "en", ""), "en")  # a client that asks
        self.assertEqual(i18n.resolve("auto", "", "fr-FR,es;q=0.5"), "en")
        self.assertEqual(i18n.resolve("auto", "", ""), "es")

    def test_instructions_and_their_removal_in_both_languages(self) -> None:
        for lang, start in (("es", "Instrucción:"), ("en", "Instruction:")):
            i18n.set_language(lang)
            wrapped = instructions_for_turn() + "arregla el test"
            self.assertTrue(wrapped.startswith(start))
            i18n.set_language("es")  # read back later, perhaps in the other language
            self.assertEqual(strip_wrapper(wrapped), "arregla el test")
            self.assertEqual(_clean_user_transcript_content(wrapped), "arregla el test")
        attached = "mira [Files/images attached on the server to inspect: /tmp/a.png]"
        text, files = _extract_user_attachments(attached, {})
        self.assertEqual((text.strip(), len(files)), ("mira", 1))
        self.assertNotIn("attached", generate_smart_title(attached))

    def test_every_activity_label_has_english(self) -> None:
        self.assertEqual({label for label, _, _ in _GROUPS}, set(_SPANISH))
        self.assertEqual(set(TOOL_TITLES), set(TOOL_TITLES_EN))
        i18n.set_language("en")
        self.assertEqual(describe_tool("run_command")[0], "Running")

    def test_each_listener_reads_the_run_in_its_own_language(self) -> None:
        async def main() -> list[str]:
            async def events():  # type: ignore[no-untyped-def]
                yield {"type": "status", "state": "tool", "tool_name": "view_file"}

            run = LiveRun(events=events())
            await run.wait_finished()
            labels = []
            for lang in ("en", "es"):
                i18n.set_language(lang)
                labels += [e["label"] async for e in run.follow()]
            return labels

        self.assertEqual(asyncio.run(main()), ["Reading", "Leyendo"])

    def test_errors_come_in_the_language_of_the_request(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            for lang, expected in (("en", "Invalid or expired pairing code"), ("es", "Código de emparejamiento inválido o caducado")):
                status, body, _ = request(app, "POST", "/pair", body={"code": "x"}, headers={"x-loro-lang": lang})
                self.assertEqual(body["detail"], expected, status)

    def test_a_busy_server_says_so_with_a_code_in_any_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            handler = app.exception_handlers[HTTPException]
            for lang, start in (("es", "Hay una tarea"), ("en", "An agent task")):
                async def run(lang: str = lang) -> tuple[bytes, str]:
                    i18n.set_language(lang)
                    scope = {"type": "http", "method": "POST", "path": "/session", "headers": [], "query_string": b""}
                    response = await handler(Request(scope), HTTPException(409, BUSY_MESSAGE))
                    return response.body, response.headers.get("x-loro-error", "")

                body, code = asyncio.run(run())
                self.assertEqual(code, "busy")
                self.assertIn(start, body.decode())

    def test_the_owner_changes_it_in_the_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            status, body, _ = request(app, "POST", "/api/setup/config", token=cfg.config.api_token, body={"language": "en"})
            self.assertEqual((status, body["config"]["language"]), (200, "en"))
            self.assertEqual(ConfigManager(Path(tmp)).config.language, "en")


if __name__ == "__main__":
    unittest.main()
