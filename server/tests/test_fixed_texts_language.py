"""Fixed texts of the middleware and the setup routes come in the language of the request (REV-004, REV-007)."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from asgi_client import request
from test_middleware_origin import TOKEN, _Sessions

from loro_api import audit, i18n, middleware
from loro_api.config import ConfigManager
from loro_api.middleware import BearerAuthMiddleware
from loro_api.server import create_app


def rejection(headers: dict[str, str], method: str = "GET") -> str:
    """The detail the middleware answers to a cookie request with these headers."""
    sent: list[dict] = []

    async def inner(scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        pass

    cfg = SimpleNamespace(config=SimpleNamespace(api_token=TOKEN, public_url="", language="es"))
    mw = BearerAuthMiddleware(inner, cfg, _Sessions())  # type: ignore[arg-type]
    scope = {"type": "http", "path": "/status", "method": method, "query_string": b"", "scheme": "http",
             "client": ("203.0.113.7", 5000),
             "headers": [(k.encode(), v.encode()) for k, v in {"cookie": "loro_session=sid123", **headers}.items()]}

    async def send(message: dict) -> None:
        sent.append(message)

    async def receive() -> dict:
        return {"type": "http.request"}

    asyncio.run(mw(scope, receive, send))
    body = next(m["body"] for m in sent if m["type"] == "http.response.body")
    return json.loads(body)["detail"]


class MiddlewareTextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")

    def test_unknown_host_in_both_languages(self) -> None:
        for lang, expected in (("en", "Unrecognised host"), ("es", "Host no reconocido")):
            self.assertEqual(rejection({"host": "evil.attacker.test", "x-loro-lang": lang}), expected)

    def test_foreign_origin_in_both_languages(self) -> None:
        for lang, expected in (("en", "Origin not allowed"), ("es", "Origen no permitido")):
            detail = rejection({"host": "127.0.0.1:8765", "origin": "http://evil.example", "x-loro-lang": lang},
                               method="POST")
            self.assertEqual(detail, expected)

    def test_revoked_sockets_close_with_the_reason_in_the_current_language(self) -> None:
        for lang, expected in (("en", "Access revoked"), ("es", "Acceso revocado")):
            sent: list[dict] = []

            async def send(message: dict, sent: list[dict] = sent) -> None:
                sent.append(message)

            middleware._live_sockets.clear()
            middleware._live_sockets["phone"].add(send)
            self.addCleanup(middleware._live_sockets.clear)

            async def close(lang: str = lang) -> None:
                i18n.set_language(lang)
                await middleware.close_live_connections(["phone"])

            asyncio.run(close())
            self.assertEqual(sent[0]["reason"], expected)


class SetupTextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = ConfigManager(Path(self.tmp.name))

    def post(self, app, url: str, lang: str):  # type: ignore[no-untyped-def]
        return request(app, "POST", url, token=self.cfg.config.api_token, ip="127.0.0.1",
                       headers={"x-loro-lang": lang})

    def test_restart_messages_in_both_languages(self) -> None:
        headless = create_app(cfg_mgr=self.cfg)
        with_tray = create_app(cfg_mgr=self.cfg, on_restart_requested=lambda: None)
        for lang, manual, restarting in (("en", "Manual restart required in headless mode", "Restarting server…"),
                                         ("es", "Reinicio manual requerido en modo headless", "Reiniciando servidor…")):
            self.assertEqual(self.post(headless, "/api/setup/restart", lang)[1]["message"], manual)
            self.assertEqual(self.post(with_tray, "/api/setup/restart", lang)[1]["message"], restarting)

    def test_open_privacy_off_macos_in_both_languages(self) -> None:
        app = create_app(cfg_mgr=self.cfg)
        with mock.patch("loro_api.routes.setup.platform.system", return_value="Linux"):
            for lang, expected in (("en", "Only needed on macOS"), ("es", "Solo necesario en macOS")):
                self.assertEqual(self.post(app, "/api/setup/open-privacy", lang)[1]["detail"], expected)

    def test_secret_audit_detail_in_both_languages(self) -> None:
        other = tempfile.TemporaryDirectory()  # apart from the data folder, which holds credentials
        self.addCleanup(other.cleanup)
        home = Path(other.name).resolve()
        project = home / "demo"
        (project / ".git").mkdir(parents=True)
        self.cfg.config.projects_dirs = [str(project)]
        recorded: list[str] = []
        with mock.patch("pathlib.Path.home", return_value=home), \
                mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)}), \
                mock.patch.object(audit, "record", side_effect=lambda kind, detail="", ip="": recorded.append(detail)):
            app = create_app(cfg_mgr=self.cfg)
            for lang in ("en", "es"):
                status, body, _ = request(app, "POST", "/api/setup/secrets", token=self.cfg.config.api_token,
                                          headers={"x-loro-lang": lang},
                                          body={"project": str(project), "name": "API_KEY", "value": "x-123456"})
                self.assertEqual(status, 200, body)
        self.assertEqual(recorded[-2:], ["API_KEY in demo", "API_KEY en demo"])


class DownloadAndConsoleNameTests(unittest.TestCase):
    """REV-027 (ZIP name), REV-038 (new console name), REV-064 (diagnostic report name), each in both languages."""

    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name).resolve()
        self.project = home / "demo"
        (self.project / ".git").mkdir(parents=True)
        (self.project / "a.txt").write_text("hola\n", encoding="utf-8")
        self.cfg = ConfigManager(home / "data")
        self.cfg.config.projects_dirs = [str(self.project)]
        self.cfg.config.allow_remote_terminal = True
        patches = [mock.patch("pathlib.Path.home", return_value=home),
                   mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)})]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.app = create_app(cfg_mgr=self.cfg)

    def test_zip_of_several_files_is_named_in_the_request_language(self) -> None:
        for lang, name in (("en", "loro-files.zip"), ("es", "loro-archivos.zip")):
            status, _, headers = request(self.app, "POST", "/workspace/archive", token=self.cfg.config.api_token,
                                         headers={"x-loro-lang": lang},
                                         body={"project": str(self.project), "paths": ["a.txt"]})
            self.assertEqual(status, 200)
            self.assertIn(f'filename="{name}"', headers.get("content-disposition", ""))

    def test_diagnostic_report_is_named_in_the_request_language(self) -> None:
        for lang, name in (("en", "loro-diagnostics.txt"), ("es", "loro-diagnostico.txt")):
            with mock.patch("loro_api.routes.maintenance.describe_engines", mock.AsyncMock(return_value=[])):
                status, _, headers = request(self.app, "GET", "/maintenance/diagnostics",
                                             token=self.cfg.config.api_token, headers={"x-loro-lang": lang})
            self.assertEqual(status, 200)
            self.assertIn(f'filename="{name}"', headers.get("content-disposition", ""))

    def test_a_new_console_without_a_name_is_named_in_the_request_language(self) -> None:
        started: list[str] = []

        async def fake_call(operation, root, name):  # type: ignore[no-untyped-def]
            started.append(name)
            return {"id": "t1", "name": name}

        with mock.patch("loro_api.routes.terminal.terminal_supported", return_value=True), \
                mock.patch("loro_api.routes.terminal.workspace_call", side_effect=fake_call):
            for lang, name in (("en", "Console"), ("es", "Consola")):
                status, _, _ = request(self.app, "POST", "/terminal/sessions", token=self.cfg.config.api_token,
                                       headers={"x-loro-lang": lang},
                                       body={"project": str(self.project)})
                self.assertEqual(status, 200)
                self.assertEqual(started[-1], name)
            request(self.app, "POST", "/terminal/sessions", token=self.cfg.config.api_token,
                    headers={"x-loro-lang": "en"}, body={"project": str(self.project), "name": "Build"})
            self.assertEqual(started[-1], "Build")


if __name__ == "__main__":
    unittest.main()
