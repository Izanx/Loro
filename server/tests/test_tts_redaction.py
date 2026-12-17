"""Text sent to the online voice never carries keys or the owner's token (VOZ-04)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.server import create_app


class TtsRedactionTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = ConfigManager(data_dir=Path(tmp.name))
        self.cfg.update({"allow_cloud_voice": True})  # the online voice is off until the owner turns it on (REV-013)
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def test_keys_and_the_owner_token_are_not_sent_to_the_voice(self) -> None:
        sent: list[str] = []

        class FakeCommunicate:
            def __init__(self, text: str, **_: object) -> None:
                sent.append(text)

            async def stream(self):  # type: ignore[no-untyped-def]
                yield {"type": "audio", "data": b"mp3"}

        secret = "sk-abcdefghijklmnopqrstuvwx123456"
        text = f"La clave es {secret} y el token {self.token}, todo bien."
        with patch("loro_api.routes.voice.edge_tts.Communicate", FakeCommunicate):
            status, _, _ = request(self.app, "POST", "/tts", token=self.token, body={"text": text})
        self.assertEqual(status, 200)
        self.assertEqual(len(sent), 1)
        self.assertNotIn(secret, sent[0])
        self.assertNotIn(self.token, sent[0])
        self.assertIn("todo bien", sent[0])


if __name__ == "__main__":
    unittest.main()
