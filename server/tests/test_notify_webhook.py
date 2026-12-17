"""Outgoing notices for runs that need the user (AVI-12): the receiver gets a short text, never the conversation."""

import asyncio
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from asgi_client import request

from loro_api import notify_webhook
from loro_api.config import ConfigManager
from loro_api.server import create_app


class _Receiver(BaseHTTPRequestHandler):
    received: list[tuple[str, str]] = []

    def do_POST(self) -> None:  # noqa: N802 - http.server's name
        body = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
        type(self).received.append((self.headers.get("X-Title", ""), body))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_: object) -> None:
        return


class WebhookTests(unittest.TestCase):
    def test_permission_notice_reaches_the_receiver_without_the_conversation(self) -> None:
        _Receiver.received = []
        receiver = HTTPServer(("127.0.0.1", 0), _Receiver)
        threading.Thread(target=receiver.serve_forever, daemon=True).start()
        self.addCleanup(receiver.server_close)
        self.addCleanup(receiver.shutdown)
        url = f"http://127.0.0.1:{receiver.server_address[1]}/hook"

        async def scenario() -> None:
            notify_webhook.notify_event(url, {"type": "permission_request", "prompt": "BORRA TODO"})
            results = await asyncio.wait_for(asyncio.gather(*tuple(notify_webhook._pending)), 6)
            self.assertEqual(results, [True])
        asyncio.run(scenario())
        self.assertEqual(len(_Receiver.received), 1)
        title, body = _Receiver.received[0]
        self.assertEqual(title, "Loro")
        self.assertIn("aprobación", body)
        self.assertNotIn("BORRA TODO", body)

    def test_events_without_a_notice_send_nothing(self) -> None:
        async def scenario() -> None:
            notify_webhook.notify_event("http://127.0.0.1/hook", {"type": "text", "text": "hola"})
            self.assertFalse(notify_webhook._pending)
        asyncio.run(scenario())

    def test_only_web_addresses_are_accepted(self) -> None:
        self.assertTrue(notify_webhook.valid_webhook("https://ntfy.sh/mi-tema"))
        self.assertFalse(notify_webhook.valid_webhook("file:///etc/passwd"))
        self.assertFalse(notify_webhook.valid_webhook("javascript:alert(1)"))


class WebhookSettingTests(unittest.TestCase):
    def test_the_setting_is_saved_and_validated(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        app = create_app(cfg_mgr=cfg)
        token = cfg.config.api_token
        status, _, _ = request(app, "POST", "/api/setup/config", token=token,
                               body={"notify_webhook_url": "file:///etc/passwd"})
        self.assertEqual(status, 400)
        status, _, _ = request(app, "POST", "/api/setup/config", token=token,
                               body={"notify_webhook_url": "https://ntfy.sh/mi-tema"})
        self.assertEqual(status, 200)
        self.assertEqual(cfg.config.notify_webhook_url, "https://ntfy.sh/mi-tema")


if __name__ == "__main__":
    unittest.main()
