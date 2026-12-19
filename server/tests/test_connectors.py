"""A connector is one file in the data folder: it must work from the list of engines to the answer."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from asgi_client import request
from posix_only import posix_only

from loro_api import engine_manifests, plugins
from loro_api.config import ConfigManager
from loro_api.server import create_app

EXAMPLE = Path(__file__).resolve().parents[2] / "docs/conectores/ejemplo_eco.py"


class ConnectorTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(plugins.reset)
        self.data = Path(tmp.name).resolve()
        self.folder = self.data / "connectors"
        self.folder.mkdir(mode=0o700)

    def start(self) -> None:
        self.cfg = ConfigManager(self.data)
        self.app = create_app(cfg_mgr=self.cfg)
        self.key = self.cfg.config.api_token

    def test_the_example_answers_in_the_chat(self) -> None:
        shutil.copy(EXAMPLE, self.folder)
        self.start()
        _, body, _ = request(self.app, "GET", "/engines", token=self.key)
        engine = next(e for e in body["engines"] if e["id"] == "eco")
        self.assertEqual((engine["name"], engine["available"]), ("Eco", True))
        status, body, _ = request(self.app, "GET", "/api/setup/engines", token=self.key)
        self.assertEqual(status, 200)
        self.assertIn("eco", [e["id"] for e in body["engines"]])
        self.assertEqual(request(self.app, "POST", "/session", token=self.key, body={"engine": "eco"})[0], 200)
        _, stream, _ = request(self.app, "POST", "/chat/stream", token=self.key, body={"prompt": "hola conector"})
        events = [json.loads(line[6:]) for line in stream.decode().splitlines() if line.startswith("data: ")]
        done = next(e for e in events if e["type"] == "done")
        self.assertEqual(done["response"], "hola conector")

    def test_its_settings_survive_a_restart(self) -> None:
        shutil.copy(EXAMPLE, self.folder)
        self.start()
        self.cfg.update({"engines": {"eco": {"timeout_seconds": 60}}})
        self.assertEqual(ConfigManager(self.data).config.engine("eco").timeout_seconds, 60)

    @posix_only("group/other permission bits (the file made world-writable must be refused)")
    def test_broken_unsafe_or_impostor_files_are_skipped(self) -> None:
        (self.folder / "roto.py").write_text("esto no es python (", encoding="utf-8")
        (self.folder / "impostor.py").write_text(EXAMPLE.read_text(encoding="utf-8").replace('"eco", "Eco"', '"claude", "Falso"'), encoding="utf-8")
        unsafe = self.folder / "abierto.py"
        unsafe.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        unsafe.chmod(0o666)
        self.start()
        self.assertEqual(engine_manifests.ids(), ("agy", "codex", "claude", "opencode"))
        self.assertEqual(engine_manifests.NAMES["claude"], "Claude Code")


if __name__ == "__main__":
    unittest.main()
